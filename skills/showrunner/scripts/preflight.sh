#!/usr/bin/env bash
# Showrunner preflight: the script-side checks from phases/preflight.md. Run from the coordinator folder.
# Supports --probe for read-only entry-context detection (exits 0 with JSON classification).
# Default mode exits non-zero on any FAIL. WARN lines are told to the owner once and do not stop the coordinator.
#
# 0.3.5: everything project-specific comes from .foreman/project.json (PROJECT_CONFIG.md). Memory is declared there
# (memory.system: none | other) and every memory check warns, never blocks: the ledger is the record.
# 0.3.8: the coordinator runs without claude-mem; check 3 only confirms the folder is excluded from it.
# 0.3.0: FOREMAN_HARNESS (from traycer_get_self, default claude) says which harness this session runs on.
set -u

PROBE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --probe) PROBE=1; shift ;;
    *) printf 'unknown argument: %s\n' "$1" >&2; exit 2 ;;
  esac
done

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd -P)"
FOREMAN_HOME="$(cd "${FOREMAN_HOME:-$PWD}" 2>/dev/null && pwd -P || printf '%s' "${FOREMAN_HOME:-$PWD}")"
PROJECT_FILE="$FOREMAN_HOME/.foreman/project.json"
LEDGER_FILE="$FOREMAN_HOME/.foreman/state.md"
BOOTSTRAP_FILE="$FOREMAN_HOME/.foreman/bootstrap.json"
HARNESS="${FOREMAN_HARNESS:-claude}"
MAIN_MEM_DIR="$HOME/.claude-mem"
fail=0
warned=0

pass()  { printf 'PASS %s: %s\n' "$1" "$2"; }
failc() { printf 'FAIL %s: %s\n' "$1" "$2"; fail=1; }
warnc() { printf 'WARN %s: %s\n' "$1" "$2"; warned=1; }
info()  { printf 'INFO %s: %s\n' "$1" "$2"; }
sess()  { printf 'SESSION %s: %s\n' "$1" "$2"; }
field() { FOREMAN_PROJECT_FILE="$PROJECT_FILE" bash "$SKILL_DIR/scripts/project.sh" "$1" 2>/dev/null; }

# Read raw git remote URL from stdin and print redacted host[:port]/path (no userinfo/query/fragment).
# Preserves local filesystem paths (/, ./, ../) and credential-free file:// URLs safely.
# Exits non-zero on empty or malformed URLs without echoing the input.
redact_origin() {
  python3 -I -c '
import re, sys
from urllib.parse import urlsplit
try:
    raw = sys.stdin.read().strip()
    if not raw:
        sys.exit(1)
    if raw.startswith(("/", "./", "../")):
        if any(ord(c) < 32 or ord(c) == 127 for c in raw):
            sys.exit(1)
        print(raw.split("?", 1)[0].split("#", 1)[0])
        sys.exit(0)
    if raw.lower().startswith("file://"):
        if any(ord(c) < 32 or ord(c) == 127 for c in raw):
            sys.exit(1)
        p = urlsplit(raw)
        if p.username is not None or p.password is not None or "@" in p.netloc:
            sys.exit(1)
        if p.netloc.lower() not in ("", "localhost"):
            sys.exit(1)
        if p.query or p.fragment or "?" in raw or "#" in raw:
            sys.exit(1)
        if not p.path:
            sys.exit(1)
        print(f"file://{p.path}")
        sys.exit(0)
    if "://" in raw:
        if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
            sys.exit(1)
        p = urlsplit(raw)
        if p.scheme.lower() not in ("http", "https", "ssh", "git", "git+http", "git+https", "git+ssh"):
            sys.exit(1)
        if "\\" in p.netloc or p.netloc.count("@") > 1:
            sys.exit(1)
        host_part = p.netloc.split("@", 1)[1] if "@" in p.netloc else p.netloc
        if host_part.endswith(":"):
            sys.exit(1)
        host = p.hostname
        port = p.port
        if not host or any(c.isspace() for c in host) or not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]+", host):
            sys.exit(1)
        if "@" in p.path:
            sys.exit(1)
        if not p.path or p.path == "/":
            sys.exit(1)
        fmt_host = f"[{host}]" if ":" in host else host
        netloc = f"{fmt_host}:{port}" if port is not None else fmt_host
        print(f"{netloc}{p.path}")
    elif ":" in raw.split("/", 1)[0]:
        if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
            sys.exit(1)
        lhs, path = raw.split(":", 1)
        if "\\" in lhs or lhs.count("@") > 1:
            sys.exit(1)
        host = lhs.split("@", 1)[1] if "@" in lhs else lhs
        path = path.split("?", 1)[0].split("#", 1)[0].lstrip("/")
        if not host or not path or "@" in path or "/" in host:
            sys.exit(1)
        if not re.fullmatch(r"[A-Za-z0-9.\-\[\]]+", host):
            sys.exit(1)
        print(f"{host}/{path}")
    else:
        if any(ord(c) < 32 or ord(c) == 127 for c in raw):
            sys.exit(1)
        cleaned = raw.split("?", 1)[0].split("#", 1)[0]
        # Allow bare relative local paths where "/" precedes "@" (e.g. dir/team@site/repo).
        if "@" in cleaned:
            slash_idx = cleaned.find("/")
            at_idx = cleaned.find("@")
            if slash_idx == -1 or at_idx < slash_idx:
                sys.exit(1)
        print(cleaned)
except Exception:
    sys.exit(1)
'
}

if [ "$PROBE" -eq 1 ]; then
  here="$(pwd -P)"
  common="$(git -C "$here" rev-parse --git-common-dir 2>/dev/null || true)"
  git_dir="$(git -C "$here" rev-parse --git-dir 2>/dev/null || true)"
  abs_common=""
  abs_git_dir=""
  own_git=""
  in_own_git=0
  is_linked_worktree=0
  if [ -n "$common" ]; then
    abs_common="$(cd "$here" && cd "$common" 2>/dev/null && pwd -P || printf '%s' "$common")"
    if [ -n "$git_dir" ]; then
      abs_git_dir="$(cd "$here" && cd "$git_dir" 2>/dev/null && pwd -P || printf '%s' "$git_dir")"
      [ "$abs_common" != "$abs_git_dir" ] && is_linked_worktree=1
    fi
    own_git="$(cd "$FOREMAN_HOME" 2>/dev/null && pwd -P || printf '%s' "$FOREMAN_HOME")/.git"
    [ "$abs_common" = "$own_git" ] && in_own_git=1
  fi
  origin_raw="$(git -C "$here" remote get-url origin 2>/dev/null || true)"
  origin_status="none"
  safe_origin=""
  if [ -n "$origin_raw" ]; then
    if safe_origin="$(printf '%s' "$origin_raw" | redact_origin)" && [ -n "$safe_origin" ]; then
      origin_status="ok"
    else
      origin_status="invalid"
      safe_origin=""
    fi
  fi
  label="$(basename "$FOREMAN_HOME")"
  proj_present=0
  [ -f "$PROJECT_FILE" ] && proj_present=1
  ledger_present=0
  [ -f "$LEDGER_FILE" ] && ledger_present=1
  bootstrap_present=0
  [ -f "$BOOTSTRAP_FILE" ] && bootstrap_present=1
  foreman_dir_present=0
  [ -d "$FOREMAN_HOME/.foreman" ] && foreman_dir_present=1

  printf '%s' "$safe_origin" | python3 -I -c '
import json, os, re, sys

(
    project_file,
    bootstrap_file,
    label,
    here,
    foreman_home,
    proj_present_s,
    ledger_present_s,
    bootstrap_present_s,
    foreman_dir_s,
    common,
    abs_common,
    in_own_git_s,
    is_linked_wt_s,
    origin_status,
) = sys.argv[1:15]
safe_origin = sys.stdin.read()

proj_present = proj_present_s == "1"
ledger_present = ledger_present_s == "1"
bootstrap_present = bootstrap_present_s == "1"
foreman_dir = foreman_dir_s == "1"
in_own_git = in_own_git_s == "1"
is_linked_wt = is_linked_wt_s == "1"
in_git_repo = bool(common)

out = {
    "mode": "",
    "reason": "",
    "cwd": here,
    "project_file_present": proj_present,
    "ledger_present": ledger_present,
    "has_legacy_foreman_dir": foreman_dir,
    "in_git_repo": in_git_repo,
    "is_linked_worktree": is_linked_wt,
}
if origin_status == "ok" and safe_origin:
    out["origin"] = safe_origin

def emit():
    print(json.dumps(out))
    sys.exit(0)

if here != foreman_home:
    out["mode"] = "invalid_config"
    out["reason"] = "cwd does not match FOREMAN_HOME"
    emit()

def origin_matches_slug(origin_text, slug):
    lo_origin = origin_text.rstrip("/").lower()
    if lo_origin.endswith(".git"):
        lo_origin = lo_origin[:-4]
    lo_slug = slug.lower()
    return lo_origin == lo_slug or lo_origin.endswith("/" + lo_slug)

def valid_repo_slug(slug):
    if not isinstance(slug, str) or slug.count("/") != 1:
        return False
    owner, repo = slug.split("/", 1)
    return (
        bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", owner))
        and bool(re.fullmatch(r"[A-Za-z0-9._-]+", repo))
        and repo not in (".", "..")
    )

def is_todo_str(s):
    u = s.strip().upper()
    return u == "TODO" or u.startswith("TODO ") or u.startswith("TODO:")

bootstrap_repo = ""
# When .foreman/state.md does NOT exist yet, validate .foreman/bootstrap.json strictly.
# Once .foreman/state.md exists, the ledger governs.
if bootstrap_present and not ledger_present:
    try:
        with open(bootstrap_file, encoding="utf-8") as bf:
            bdata = json.load(bf)
    except Exception as e:
        out["mode"] = "invalid_config"
        out["reason"] = f"bootstrap.json is not valid JSON: {type(e).__name__}"
        emit()
    if not isinstance(bdata, dict):
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json root must be an object"
        emit()
    bid = bdata.get("foreman_agent_id")
    if not isinstance(bid, str) or not bid.strip():
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json foreman_agent_id must be a non-empty string"
        emit()
    coord_home = bdata.get("coordinator_home")
    if not isinstance(coord_home, str) or not coord_home.strip():
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json coordinator_home must be a non-empty string"
        emit()
    if os.path.realpath(coord_home) != os.path.realpath(here):
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json coordinator_home does not match current directory"
        emit()
    brepo = bdata.get("repo")
    if not valid_repo_slug(brepo):
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json repo must be a valid owner/repo slug"
        emit()
    bootstrap_repo = brepo
    out["bootstrap_repo"] = brepo
    out["bootstrap_agent_id"] = bid

if not proj_present:
    if origin_status == "invalid":
        out["mode"] = "invalid_config"
        out["reason"] = "could not safely parse non-empty origin remote URL (redacted)"
        emit()
    if in_git_repo and (origin_status == "ok" or not in_own_git):
        out["mode"] = "app_checkout"
        out["reason"] = "git repository checkout without .foreman/project.json"
        emit()
    out["mode"] = "uninitialized"
    out["reason"] = "no .foreman/project.json in this folder"
    if in_git_repo:
        out["has_own_git"] = True
    emit()

# project.json is present
try:
    with open(project_file, encoding="utf-8") as f:
        d = json.load(f)
except Exception as e:
    out["mode"] = "invalid_config"
    out["reason"] = f"project.json is not valid JSON: {type(e).__name__}"
    emit()

if not isinstance(d, dict):
    out["mode"] = "invalid_config"
    out["reason"] = "project.json root must be an object"
    emit()

def get(path):
    x = d
    for p in path.split("."):
        if not isinstance(x, dict) or p not in x:
            return None
        x = x[p]
    return x

def has_todo(v):
    if isinstance(v, str):
        return is_todo_str(v)
    if isinstance(v, list):
        return any(has_todo(x) for x in v)
    if isinstance(v, dict):
        return any(has_todo(x) for x in v.values())
    return False

name = get("name")
if isinstance(name, str) and name:
    out["name"] = name

# Check app-checkout boundary before reporting init_pending/configured.
if origin_status == "invalid":
    out["mode"] = "invalid_config"
    out["reason"] = "could not safely parse non-empty origin remote URL (redacted)"
    emit()

slug = get("repo.github")
confirmed_slug = slug if isinstance(slug, str) and slug and not has_todo(slug) else ""
if bootstrap_repo and confirmed_slug and bootstrap_repo.lower() != confirmed_slug.lower():
    out["mode"] = "invalid_config"
    out["reason"] = "bootstrap.json repo conflicts with project.json repo.github"
    emit()
effective_slug = confirmed_slug or bootstrap_repo

if in_git_repo:
    # Always check origin slug independently of own-.git vs linked-worktree or repo.path_patterns.
    if origin_status == "ok" and effective_slug:
        if origin_matches_slug(safe_origin, effective_slug):
            out["mode"] = "app_checkout"
            out["reason"] = f"folder origin ({safe_origin}) matches configured repository"
            emit()
    if not in_own_git:
        pats = get("repo.path_patterns")
        if isinstance(pats, list):
            for pat in pats:
                if isinstance(pat, str) and pat and not has_todo(pat) and pat in abs_common:
                    out["mode"] = "app_checkout"
                    out["reason"] = f"git common dir resolves into the app repo ({pat})"
                    emit()

structural_problems = []
kind = get("tracker.kind")
if kind not in (None, "") and not has_todo(kind) and kind not in ("linear", "github"):
    structural_problems.append("tracker.kind must be linear or github")
ms = get("memory.system")
if ms not in (None, "") and not has_todo(ms) and ms not in ("claude-mem", "none", "other", "hindsight"):
    structural_problems.append("memory.system must be none, hindsight or other")
if name != label:
    structural_problems.append(f"name {name!r} does not match folder {label!r}")
if structural_problems:
    out["mode"] = "invalid_config"
    out["reason"] = "; ".join(structural_problems)
    emit()

required = [
    "schema", "name", "repo.github", "repo.default_branch", "repo.path_patterns",
    "tracker.kind", "tracker.milestones", "traycer.epic_id", "traycer.artifacts_root",
    "memory.system", "orchestrator.harnessId", "orchestrator.model",
    "orchestrator.workflow", "shared_surfaces",
]
if kind == "linear":
    required.append("tracker.project_id")
elif kind == "github":
    required += ["tracker.repo", "tracker.status_label"]

missing = [r for r in required if get(r) in (None, "", [], {}) or has_todo(get(r))]
if missing:
    out["mode"] = "init_pending"
    out["reason"] = "missing or TODO fields: " + ", ".join(missing)
    emit()

if not ledger_present:
    out["mode"] = "init_pending"
    out["reason"] = "ledger missing (.foreman/state.md)"
    emit()

out["mode"] = "configured"
out["reason"] = f"project.json and ledger complete for {label!r}"
emit()
' "$PROJECT_FILE" "$BOOTSTRAP_FILE" "$label" "$here" "$FOREMAN_HOME" "$proj_present" "$ledger_present" "$bootstrap_present" "$foreman_dir_present" "$common" "$abs_common" "$in_own_git" "$is_linked_worktree" "$origin_status"
  exit $?
fi

# When .foreman/bootstrap.json exists and .foreman/state.md does NOT exist yet, validate bootstrap binding
# and check any bootstrap.repo origin boundary before Check 0 exits early on TODO fields.
# Once .foreman/state.md exists, the ledger governs.
here_default="$(pwd -P)"
BOOTSTRAP_REPO=""
if [ -f "$BOOTSTRAP_FILE" ] && [ ! -f "$LEDGER_FILE" ]; then
  b_verdict="$(python3 -I - "$BOOTSTRAP_FILE" "$PROJECT_FILE" "$here_default" <<'PY'
import json, os, re, sys
bf, pf, here = sys.argv[1:4]
try:
    bdata = json.load(open(bf, encoding="utf-8"))
except Exception as e:
    print(f"FAIL bootstrap.json is not valid JSON: {type(e).__name__}"); sys.exit(0)
if not isinstance(bdata, dict):
    print("FAIL bootstrap.json root must be an object"); sys.exit(0)
bid = bdata.get("foreman_agent_id")
if not isinstance(bid, str) or not bid.strip():
    print("FAIL bootstrap.json foreman_agent_id must be a non-empty string"); sys.exit(0)
ch = bdata.get("coordinator_home")
if not isinstance(ch, str) or not ch.strip():
    print("FAIL bootstrap.json coordinator_home must be a non-empty string"); sys.exit(0)
if os.path.realpath(ch) != os.path.realpath(here):
    print("FAIL bootstrap.json coordinator_home does not match current directory"); sys.exit(0)
def valid_repo_slug(slug):
    if not isinstance(slug, str) or slug.count("/") != 1:
        return False
    owner, repo = slug.split("/", 1)
    return (
        bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", owner))
        and bool(re.fullmatch(r"[A-Za-z0-9._-]+", repo))
        and repo not in (".", "..")
    )

def is_todo_str(s):
    u = s.strip().upper()
    return u == "TODO" or u.startswith("TODO ") or u.startswith("TODO:")

brepo = bdata.get("repo")
if not valid_repo_slug(brepo):
    print("FAIL bootstrap.json repo must be a valid owner/repo slug"); sys.exit(0)
if os.path.isfile(pf):
    try:
        pdata = json.load(open(pf, encoding="utf-8"))
    except Exception:
        pdata = None
    if isinstance(pdata, dict):
        repo_obj = pdata.get("repo")
        slug = repo_obj.get("github") if isinstance(repo_obj, dict) else None
        if isinstance(slug, str) and slug and not is_todo_str(slug):
            if brepo.lower() != slug.lower():
                print("FAIL bootstrap.json repo conflicts with project.json repo.github"); sys.exit(0)
print(f"OK {brepo}")
PY
)"
  case "$b_verdict" in
    OK) ;;
    "OK "*) BOOTSTRAP_REPO="${b_verdict#OK }" ;;
    *)
      failc 1 "${b_verdict#FAIL }"
      printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
      ;;
  esac
  if [ -n "$BOOTSTRAP_REPO" ]; then
    b_common="$(git -C "$here_default" rev-parse --git-common-dir 2>/dev/null || true)"
    if [ -n "$b_common" ]; then
      b_origin="$(git -C "$here_default" remote get-url origin 2>/dev/null || true)"
      if [ -n "$b_origin" ]; then
        if ! b_safe="$(printf '%s' "$b_origin" | redact_origin)" || [ -z "$b_safe" ]; then
          failc 1 "could not safely parse non-empty origin remote URL (redacted)"
          printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
        fi
        b_lo_origin="$(printf '%s' "$b_safe" | tr '[:upper:]' '[:lower:]' | sed -e 's:/*$::' -e 's:\.git$::')"
        b_lo_slug="$(printf '%s' "$BOOTSTRAP_REPO" | tr '[:upper:]' '[:lower:]')"
        if case "$b_lo_origin" in "$b_lo_slug"|*"/$b_lo_slug") true ;; *) false ;; esac; then
          failc 1 "the foreman folder is the app checkout (origin $b_safe is $BOOTSTRAP_REPO)"
          printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
        fi
      fi
    fi
  fi
fi

# 0. Project config present, valid, complete, and named after this folder
label="$(basename "$FOREMAN_HOME")"
if [ ! -f "$PROJECT_FILE" ]; then
  failc 0 "no $PROJECT_FILE; run scripts/init-project.sh <name>, then /dev:showrunner init (or manual dev-showrunner skill) in that folder"
  printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
fi
verdict="$(python3 -I - "$PROJECT_FILE" "$label" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception as e:
    print("FAIL not valid JSON: %s" % e); sys.exit(0)
def get(path):
    x = d
    for p in path.split("."):
        if not isinstance(x, dict) or p not in x: return None
        x = x[p]
    return x
required = ["schema", "name", "repo.github", "repo.default_branch", "repo.path_patterns", "tracker.kind",
            "tracker.milestones", "traycer.epic_id", "traycer.artifacts_root", "memory.system",
            "orchestrator.harnessId", "orchestrator.model", "orchestrator.workflow", "shared_surfaces"]
kind = get("tracker.kind")
if kind == "linear": required.append("tracker.project_id")
elif kind == "github": required += ["tracker.repo", "tracker.status_label"]
def todo(v):
    if isinstance(v, str):
        u = v.strip().upper()
        return u == "TODO" or u.startswith("TODO ") or u.startswith("TODO:")
    if isinstance(v, list): return any(todo(x) for x in v)
    if isinstance(v, dict): return any(todo(x) for x in v.values())
    return False
missing = [r for r in required if get(r) in (None, "", [], {}) or todo(get(r))]
problems = []
if missing: problems.append("missing or TODO: " + ", ".join(missing))
if kind not in ("linear", "github"): problems.append("tracker.kind must be linear or github")
ms = get("memory.system")
if ms not in ("claude-mem", "none", "other", "hindsight"): problems.append("memory.system must be none, hindsight or other (claude-mem is retired and read as none)")
# memory.url / memory.bank are checked by check 3 (warn only): memory never blocks (owner, 2026-10-08)
if get("name") != sys.argv[2]: problems.append("name %r does not match folder %r" % (get("name"), sys.argv[2]))
print(("FAIL " + "; ".join(problems)) if problems else "PASS project.json complete for %r (tracker %s, memory %s)" % (sys.argv[2], kind, get("memory.system")))
PY
)"
case "$verdict" in PASS*) pass 0 "${verdict#PASS }" ;; *) failc 0 "${verdict#FAIL }" ;; esac
[ "$fail" -ne 0 ] && { printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1; }

# 1. Not inside the app repo
common="$(git -C "$PWD" rev-parse --git-common-dir 2>/dev/null || true)"
if [ -z "$common" ]; then
  pass 1 "not a git repo"
else
  abs="$(cd "$PWD" && cd "$common" 2>/dev/null && pwd -P || printf '%s' "$common")"
  own="$(cd "$FOREMAN_HOME" 2>/dev/null && pwd -P)/.git"
  hit=""
  origin_failed=0
  # Check origin slug against repo.github independently of own-.git vs linked-worktree or repo.path_patterns.
  origin="$(git -C "$PWD" remote get-url origin 2>/dev/null || true)"
  slug="$(field repo.github)"
  if [ -n "$origin" ]; then
    if ! safe_origin="$(printf '%s' "$origin" | redact_origin)" || [ -z "$safe_origin" ]; then
      failc 1 "could not safely parse non-empty origin remote URL (redacted)"
      origin_failed=1
    else
      lo_origin="$(printf '%s' "$safe_origin" | tr '[:upper:]' '[:lower:]' | sed -e 's:/*$::' -e 's:\.git$::')"
      lo_slug="$(printf '%s' "$slug" | tr '[:upper:]' '[:lower:]')"
      if [ -z "$slug" ]; then
        warnc 1 "repo.github could not be read by scripts/project.sh although check 0 passed; the app-checkout guard did not run (origin: $safe_origin)"
      elif case "$lo_origin" in "$lo_slug"|*"/$lo_slug") true ;; *) false ;; esac; then
        failc 1 "the foreman folder is the app checkout (origin $safe_origin is $slug)"
        origin_failed=1
      fi
    fi
  elif [ "$abs" = "$own" ] && [ -z "$slug" ]; then
    warnc 1 "repo.github could not be read by scripts/project.sh although check 0 passed; the app-checkout guard did not run (origin: none)"
  fi

  if [ "$origin_failed" -eq 1 ]; then
    :
  elif [ "$abs" = "$own" ]; then
    if [ -z "$origin" ]; then
      [ -n "$slug" ] && pass 1 "git common dir is $abs (own repo, no origin remote)"
    else
      [ -n "$slug" ] && pass 1 "git common dir is $abs (own repo)"
    fi
  else
    while IFS= read -r pat; do
      [ -n "$pat" ] && case "$abs" in *"$pat"*) hit="$pat" ;; esac
    done <<EOF
$(field repo.path_patterns)
EOF
    if [ -n "$hit" ]; then
      failc 1 "git common dir resolves into the app repo ($hit): $abs"
    else
      pass 1 "git common dir is $abs (not the app repo)"
    fi
  fi
fi

# 2. Running in the foreman folder
here="$(pwd -P)"
if [ "$here" = "$FOREMAN_HOME" ]; then pass 2 "cwd is $here"; else failc 2 "cwd is $here, expected $FOREMAN_HOME"; fi

# 3. Memory (0.3.8): the foreman runs without claude-mem. Warn, never block.
mem="$(field memory.system)"
# 0.3.10: adapter health, warn only (Bash 3.2 compatible: no ;;&). The exclusion check below still applies.
if [ "$mem" = "hindsight" ]; then
  if [ -z "$(field memory.url)" ] || [ -z "$(field memory.bank)" ]; then
    warnc 3 "memory.system is hindsight but memory.url or memory.bank is empty: memory is off for this session (set both in project.json)"
  elif v="$(FOREMAN_HOME="$FOREMAN_HOME" bash "$SKILL_DIR/scripts/memory-hindsight.sh" health 2>&1)"; then
    pass 3 "${v#MEMORY }"
  else
    warnc 3 "${v#MEMORY }; memory is advisory, record memory_health: unreachable in the ledger and continue"
  fi
fi
case "$mem" in
  other)
    info 3 "memory.system is other: $(field memory.note || echo 'no memory.note given'); advisory only, the ledger wins" ;;
  claude-mem|none|hindsight)
    [ "$mem" = "claude-mem" ] && warnc 3 "memory.system claude-mem was retired in 0.3.8 (read as none); set it to none in project.json"
    # Effective exclusion list: the environment overrides settings.json in claude-mem 13.35; entries are globs
    # (~ expanded, ** = any path, * = one segment, ? = one character), anchored, matched against the full path and its basename.
    v="$(CLAUDE_MEM_SETTINGS="$MAIN_MEM_DIR/settings.json" python3 -I - "$FOREMAN_HOME" <<'PY'
import json, os, re, sys
home = os.path.expanduser("~"); fh = sys.argv[1]
val = os.environ.get("CLAUDE_MEM_EXCLUDED_PROJECTS"); src = "environment"
if val is None:
    src = "settings"
    try:
        s = json.load(open(os.environ["CLAUDE_MEM_SETTINGS"]))
        s = s.get("env", s) if isinstance(s.get("env"), dict) else s
        val = s.get("CLAUDE_MEM_EXCLUDED_PROJECTS", "") or ""
    except Exception:
        val = ""; src = "no settings file"
def rx(g):
    g = g.strip()
    if g == "~" or g.startswith("~/"): g = home + g[1:]
    out, i = "", 0
    while i < len(g):
        if g.startswith("**", i): out += ".*"; i += 2
        elif g[i] == "*": out += "[^/]*"; i += 1
        elif g[i] == "?": out += "[^/]"; i += 1
        else: out += re.escape(g[i]); i += 1
    return re.compile("^" + out + "$")
pats = [p for p in val.split(",") if p.strip()]
hit = any(r.match(fh) or r.match(os.path.basename(fh)) for r in map(rx, pats))
n = len(pats)
ent = "%d glob entr%s" % (n, "y" if n == 1 else "ies")
print(("PASS folder excluded from claude-mem (%s, from %s)" if hit else
       "WARN folder NOT excluded from claude-mem (%s, from %s): add ~/foreman/** to CLAUDE_MEM_EXCLUDED_PROJECTS in the main claude-mem settings") % (ent, src))
PY
)"
    case "$v" in PASS*) pass 3 "${v#PASS }" ;; *) warnc 3 "${v#WARN }" ;; esac
    s="$FOREMAN_HOME/.claude/settings.json"
    if [ -f "$s" ] && grep -qE '"CLAUDE_MEM_(DATA_DIR|WORKER_PORT|MODE)"' "$s"; then
      warnc 3 ".claude/settings.json still routes to the retired foreman worker; remove CLAUDE_MEM_DATA_DIR, CLAUDE_MEM_WORKER_PORT and CLAUDE_MEM_MODE from it and commit"
    fi
    ;;
esac

# 6, 7: session-side
sess 6 "traycer_get_self returns an agent id, harness, model and profile (this run: $HARNESS); a change from the ledger is a seat swap (SKILL.md § Seat swaps)"
case "$(field tracker.kind)" in
  linear) sess 7 "tracker milestones (Linear project $(field tracker.project_id)) returns: $(field tracker.milestones | paste -sd, -)" ;;
  github) sess 7 "tracker milestones (GitHub $(field tracker.repo)) returns: $(field tracker.milestones | paste -sd, -)" ;;
esac

# 8. Ledger present
if [ -f "$FOREMAN_HOME/.foreman/state.md" ]; then
  pass 8 "ledger present: $FOREMAN_HOME/.foreman/state.md"
else
  failc 8 "ledger missing; run /dev:showrunner init (or manual dev-showrunner skill; it seeds the ledger from templates/FOREMAN_STATE_TEMPLATE.md)"
fi

# 9. Ledger size (0.3.6): warn, never block
if [ -f "$FOREMAN_HOME/.foreman/state.md" ]; then
  v="$(python3 -I -c '
import sys
t = open(sys.argv[1]).read()
size = len(t.encode())
log = t.split("\n## Log\n", 1)[1] if "\n## Log\n" in t else ""
entries = [l for l in log.splitlines() if l.startswith("- ")]
long_ = sum(1 for l in entries if len(l) > 400)
ok = size <= 32 * 1024  # long entries are reported, not warned: trimming cannot shorten entries written before the rule
print(("PASS " if ok else "WARN ") + "ledger %d KB, %d log entries, %d over 400 chars" % (size // 1024, len(entries), long_))
' "$FOREMAN_HOME/.foreman/state.md")"
  case "$v" in PASS*) pass 9 "${v#PASS }" ;; *) warnc 9 "${v#WARN }; apply the size rule (scripts/trim-ledger.sh)" ;; esac
fi

if [ "$warned" -ne 0 ]; then
  printf 'WARNINGS above: tell the owner once in owner voice; they do not stop the foreman.\n'
fi
if [ "$fail" -ne 0 ]; then
  printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'
  exit 1
fi
printf 'PREFLIGHT script side OK. Complete the SESSION checks (6, 7) before acting.\n'
