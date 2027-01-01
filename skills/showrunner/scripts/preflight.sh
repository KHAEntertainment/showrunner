#!/usr/bin/env bash
# Showrunner preflight: the script-side checks from phases/preflight.md. Run from the coordinator folder.
# Supports --probe for read-only entry-context detection (exits 0 with JSON classification; zero temp files).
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

# Shared Python probe & remote-boundary helper (zero temp files, no Bash here-docs).
# Modes:
#   probe <project_file> <bootstrap_file> <ledger_file> <label> <here> <foreman_home>
#   check-bootstrap <bootstrap_file> <project_file> <here>
#   check-git-remotes <dir> <foreman_home> <slug>
run_preflight_py() {
  python3 -I -c '
import ipaddress, json, os, re, subprocess, sys

GIT_ENV = dict(os.environ, LC_ALL="C", LANG="C")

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

def has_todo(v):
    if isinstance(v, str):
        return is_todo_str(v)
    if isinstance(v, list):
        return any(has_todo(x) for x in v)
    if isinstance(v, dict):
        return any(has_todo(x) for x in v.values())
    return False

def origin_matches_slug(url_text, slug):
    lo = url_text.rstrip("/").lower()
    if lo.endswith(".git"):
        lo = lo[:-4]
    ls = slug.lower()
    return lo == ls or lo.endswith("/" + ls)

def check_and_redact_path_at(path):
    # Return (ok, redacted_path). Reject any @-containing segment with "." after "@".
    segs = path.split("/")
    out = []
    for seg in segs:
        if "@" in seg:
            after_at = seg.split("@", 1)[1]
            if "." in after_at:
                return False, ""
            out.append("<redacted>")
        else:
            out.append(seg)
    return True, "/".join(out)

def parse_remote_url(raw):
    """Return (match_url, display_url) or None if invalid/malformed."""
    from urllib.parse import urlsplit
    if not raw or any(ord(c) < 32 or ord(c) == 127 for c in raw):
        return None
    raw = raw.strip()
    if not raw:
        return None
    # Local filesystem paths
    if raw.startswith(("/", "./", "../")):
        cleaned = raw.split("?", 1)[0].split("#", 1)[0]
        return cleaned, cleaned
    if raw.lower().startswith("file://"):
        try:
            p = urlsplit(raw)
        except ValueError:
            return None
        if p.username is not None or p.password is not None or "@" in p.netloc:
            return None
        if p.netloc.lower() not in ("", "localhost"):
            return None
        if p.query or p.fragment or "?" in raw or "#" in raw or not p.path:
            return None
        val = f"file://{p.path}"
        return val, val
    # Scheme URLs (http/https/ssh/git/git+*)
    if "://" in raw:
        if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
            return None
        try:
            p = urlsplit(raw)
            port = p.port
        except Exception:
            return None
        if p.scheme.lower() not in ("http", "https", "ssh", "git", "git+http", "git+https", "git+ssh"):
            return None
        if "\\" in p.netloc or p.netloc.count("@") > 1:
            return None
        host_part = p.netloc.split("@", 1)[1] if "@" in p.netloc else p.netloc
        if host_part.endswith(":"):
            return None
        host = p.hostname
        if not host or any(c.isspace() for c in host) or not re.fullmatch(r"[A-Za-z0-9._\-:\[\]]+", host):
            return None
        if host.startswith("-"):
            return None
        if not p.path or p.path == "/":
            return None
        if "@" in p.path:
            if "." not in host and "_" not in host and ":" not in host and host.lower() != "localhost":
                return None
            ok_p, disp_path = check_and_redact_path_at(p.path)
            if not ok_p:
                return None
        else:
            disp_path = p.path
        fmt_host = f"[{host}]" if ":" in host else host
        netloc = f"{fmt_host}:{port}" if port is not None else fmt_host
        return f"{netloc}{p.path}", f"{netloc}{disp_path}"
    # SCP syntax: [user@]host:path OR [user@][ipv6]:path
    if ":" in raw.split("/", 1)[0]:
        if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
            return None
        if "\\" in raw.split("/", 1)[0]:
            return None
        # Check optional user@ before deciding if host starts with "[".
        user_at = re.match(r"^([^@:/\\]+@)?", raw)
        after_user = raw[user_at.end():] if user_at else raw
        if after_user.startswith("["):
            # Bracketed IPv6 SCP
            auth_part = raw[:user_at.end()] if user_at else ""
            if auth_part.count("@") > 1:
                return None
            end = after_user.find("]")
            if end == -1 or after_user[end + 1:end + 2] != ":":
                return None
            ipv6_text = after_user[1:end]
            try:
                ipaddress.IPv6Address(ipv6_text)
            except ValueError:
                return None
            path = after_user[end + 2:].split("?", 1)[0].split("#", 1)[0].lstrip("/")
            if not path or ":" in path:
                return None
            ok_p, disp_path = check_and_redact_path_at(path)
            if not ok_p:
                return None
            return f"[{ipv6_text}]/{path}", f"[{ipv6_text}]/{disp_path}"
        auth_part, path = raw.split(":", 1)
        if auth_part.count("@") > 1 or "/" in auth_part:
            return None
        host = auth_part.split("@", 1)[1] if "@" in auth_part else auth_part
        path = path.split("?", 1)[0].split("#", 1)[0].lstrip("/")
        if not host or not path or ":" in path or host.startswith("-"):
            return None
        if not re.fullmatch(r"[A-Za-z0-9._-]+", host):
            return None
        ok_p, disp_path = check_and_redact_path_at(path)
        if not ok_p:
            return None
        return f"{host}/{path}", f"{host}/{disp_path}"
    # Bare relative local path (allow "/" before "@", e.g. dir/team@site/repo)
    if any(ord(c) < 32 or ord(c) == 127 for c in raw):
        return None
    cleaned = raw.split("?", 1)[0].split("#", 1)[0]
    if "@" in cleaned:
        slash_idx = cleaned.find("/")
        at_idx = cleaned.find("@")
        if slash_idx == -1 or at_idx < slash_idx:
            return None
    return cleaned, cleaned

def probe_git(directory):
    """Return (state, git_common, abs_common, is_linked_wt)."""
    try:
        r = subprocess.run(
            ["git", "-C", directory, "rev-parse", "--git-common-dir"],
            env=GIT_ENV, capture_output=True, text=True, check=False,
        )
    except Exception:
        return "error", "", "", False
    if r.returncode == 0 and r.stdout.strip():
        common = r.stdout.strip()
        abs_common = os.path.realpath(os.path.join(directory, common))
        is_linked = False
        try:
            rg = subprocess.run(
                ["git", "-C", directory, "rev-parse", "--git-dir"],
                env=GIT_ENV, capture_output=True, text=True, check=False,
            )
            if rg.returncode == 0 and rg.stdout.strip():
                abs_gd = os.path.realpath(os.path.join(directory, rg.stdout.strip()))
                is_linked = abs_gd != abs_common
        except Exception:
            pass
        return "ok", common, abs_common, is_linked
    dotgit = os.path.join(directory, ".git")
    if os.path.lexists(dotgit):
        return "error", "", "", False
    err_low = (r.stderr + r.stdout).lower()
    if "not a git repository" in err_low:
        return "none", "", "", False
    return "error", "", "", False

def collect_remotes(directory):
    """Return (status, list_of_(rname, match_url, display_url)). status: ok | none | invalid."""
    try:
        rr = subprocess.run(
            ["git", "-C", directory, "remote"],
            env=GIT_ENV, capture_output=True, text=True, check=False,
        )
    except Exception:
        return "invalid", []
    if rr.returncode != 0:
        return "invalid", []
    names = [line for line in rr.stdout.split("\n") if line]
    if not names:
        return "none", []
    cfg_env = {k: v for k, v in GIT_ENV.items() if k != "GIT_CONFIG"}
    results = []
    seen = set()
    for rname in names:
        raw_vals = []
        eff_vals = []
        # Read NUL-delimited config values directly (with GIT_CONFIG unset) to catch embedded/trailing control bytes intact.
        for key in (f"remote.{rname}.url", f"remote.{rname}.pushurl"):
            try:
                rc = subprocess.run(
                    ["git", "-C", directory, "config", "--null", "--get-all", key],
                    env=cfg_env, capture_output=True, check=False,
                )
            except Exception:
                return "invalid", []
            if rc.returncode not in (0, 1):
                return "invalid", []
            if rc.returncode == 0 and rc.stdout:
                for chunk in rc.stdout.split(b"\x00"):
                    if not chunk:
                        continue
                    try:
                        raw_vals.append(chunk.decode("utf-8"))
                    except UnicodeDecodeError:
                        return "invalid", []
        # Also read effective fetch/push URLs from git remote get-url to catch insteadOf/pushInsteadOf rewrites.
        for extra in (["--all", "--", rname], ["--push", "--all", "--", rname]):
            try:
                ru = subprocess.run(
                    ["git", "-C", directory, "remote", "get-url", *extra],
                    env=GIT_ENV, capture_output=True, text=True, check=False,
                )
            except Exception:
                return "invalid", []
            if ru.returncode != 0:
                return "invalid", []
            out_txt = ru.stdout[:-1] if ru.stdout.endswith("\n") else ru.stdout
            if out_txt:
                eff_vals.extend(out_txt.split("\n"))
        for raw in raw_vals + eff_vals:
            parsed = parse_remote_url(raw)
            if parsed is None:
                return "invalid", []
            match_url, disp_url = parsed
            key_pair = (rname, match_url)
            if key_pair not in seen:
                seen.add(key_pair)
                results.append((rname, match_url, disp_url))
    return ("ok", results) if results else ("none", [])

def validate_bootstrap(bootstrap_file, here):
    if os.path.islink(bootstrap_file) or not os.path.isfile(bootstrap_file):
        return False, "bootstrap.json must be a regular file", None
    try:
        with open(bootstrap_file, encoding="utf-8") as bf:
            bdata = json.load(bf)
    except Exception as e:
        return False, f"bootstrap.json is not valid JSON: {type(e).__name__}", None
    if not isinstance(bdata, dict):
        return False, "bootstrap.json root must be an object", None
    bid = bdata.get("foreman_agent_id")
    if not isinstance(bid, str) or not bid.strip():
        return False, "bootstrap.json foreman_agent_id must be a non-empty string", None
    ch = bdata.get("coordinator_home")
    if not isinstance(ch, str) or not ch.strip():
        return False, "bootstrap.json coordinator_home must be a non-empty string", None
    try:
        canon_ch = os.path.realpath(ch)
        canon_here = os.path.realpath(here)
    except (OSError, ValueError):
        return False, "bootstrap.json coordinator_home could not be resolved", None
    if canon_ch != canon_here:
        return False, "bootstrap.json coordinator_home does not match current directory", None
    brepo = bdata.get("repo")
    if not valid_repo_slug(brepo):
        return False, "bootstrap.json repo must be a valid owner/repo slug", None
    return True, "", {"foreman_agent_id": bid, "repo": brepo}

cmd = sys.argv[1]

if cmd == "probe":
    project_file, bootstrap_file, ledger_file, label, here, foreman_home = sys.argv[2:8]
    proj_present = os.path.isfile(project_file)
    ledger_is_symlink = os.path.islink(ledger_file)
    ledger_exists = ledger_is_symlink or os.path.exists(ledger_file)
    ledger_present = (not ledger_is_symlink) and os.path.isfile(ledger_file)
    bootstrap_is_symlink = os.path.islink(bootstrap_file)
    bootstrap_present = bootstrap_is_symlink or os.path.exists(bootstrap_file)
    foreman_dir = os.path.isdir(os.path.join(foreman_home, ".foreman"))

    git_state, _common, abs_common, is_linked_wt = probe_git(here)
    in_git_repo = git_state == "ok"
    own_git = os.path.realpath(foreman_home) + os.sep + ".git"
    in_own_git = in_git_repo and (abs_common == own_git)
    remote_status, remotes = ("none", []) if not in_git_repo else collect_remotes(here)

    origin_disp = ""
    for rname, _murl, durl in remotes:
        if rname == "origin" and not origin_disp:
            origin_disp = durl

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
    if remote_status == "ok" and origin_disp:
        out["origin"] = origin_disp

    def emit():
        print(json.dumps(out))
        sys.exit(0)

    if here != foreman_home:
        out["mode"] = "invalid_config"
        out["reason"] = "cwd does not match FOREMAN_HOME"
        emit()
    if git_state == "error":
        out["mode"] = "invalid_config"
        out["reason"] = "git repository check failed (inaccessible or dubious ownership)"
        emit()
    if ledger_exists and not ledger_present:
        out["mode"] = "invalid_config"
        out["reason"] = "ledger path (.foreman/state.md) is not a regular file"
        emit()
    if bootstrap_is_symlink:
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json must be a regular file"
        emit()

    bootstrap_repo = ""
    if bootstrap_present and not ledger_present:
        ok, err, binfo = validate_bootstrap(bootstrap_file, here)
        if not ok:
            out["mode"] = "invalid_config"
            out["reason"] = err
            emit()
        bootstrap_repo = binfo["repo"]
        out["bootstrap_repo"] = bootstrap_repo
        out["bootstrap_agent_id"] = binfo["foreman_agent_id"]

    if not proj_present:
        if ledger_exists or bootstrap_present:
            out["mode"] = "invalid_config"
            out["reason"] = "existing coordinator home is missing .foreman/project.json"
            emit()
        if remote_status == "invalid":
            out["mode"] = "invalid_config"
            out["reason"] = "could not safely parse non-empty git remote URL (redacted)"
            emit()
        if in_git_repo and (remotes or not in_own_git):
            out["mode"] = "app_checkout"
            out["reason"] = "git repository checkout without .foreman/project.json"
            emit()
        out["mode"] = "uninitialized"
        out["reason"] = "no .foreman/project.json in this folder"
        if in_git_repo:
            out["has_own_git"] = True
        emit()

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

    name = get("name")
    if isinstance(name, str) and name:
        out["name"] = name

    repo_obj = get("repo")
    has_repo_github_key = isinstance(repo_obj, dict) and "github" in repo_obj
    slug = repo_obj.get("github") if has_repo_github_key else None
    confirmed_slug = ""
    if has_repo_github_key:
        if not isinstance(slug, str):
            out["mode"] = "invalid_config"
            out["reason"] = "project.json repo.github must be a valid owner/repo slug"
            emit()
        if slug and not is_todo_str(slug):
            if not valid_repo_slug(slug):
                out["mode"] = "invalid_config"
                out["reason"] = "project.json repo.github must be a valid owner/repo slug"
                emit()
            confirmed_slug = slug

    if bootstrap_repo and confirmed_slug and bootstrap_repo.lower() != confirmed_slug.lower():
        out["mode"] = "invalid_config"
        out["reason"] = "bootstrap.json repo conflicts with project.json repo.github"
        emit()
    effective_slug = confirmed_slug or bootstrap_repo

    if remote_status == "invalid":
        out["mode"] = "invalid_config"
        out["reason"] = "could not safely parse non-empty git remote URL (redacted)"
        emit()

    if in_git_repo:
        if remote_status == "ok" and effective_slug:
            for rname, murl, durl in remotes:
                if origin_matches_slug(murl, effective_slug):
                    out["mode"] = "app_checkout"
                    out["reason"] = f"git remote {rname} ({durl}) matches configured repository"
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
        if ledger_present:
            out["mode"] = "invalid_config"
            out["reason"] = "existing ledger (.foreman/state.md) with incomplete project.json: " + ", ".join(missing)
            emit()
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

elif cmd == "check-bootstrap":
    bootstrap_file, project_file, here = sys.argv[2:5]
    ok, err, binfo = validate_bootstrap(bootstrap_file, here)
    if not ok:
        print(f"FAIL {err}")
        sys.exit(0)
    brepo = binfo["repo"]
    if os.path.isfile(project_file):
        try:
            pdata = json.load(open(project_file, encoding="utf-8"))
        except Exception:
            pdata = None
        if isinstance(pdata, dict):
            repo_obj = pdata.get("repo")
            if isinstance(repo_obj, dict) and "github" in repo_obj:
                slug = repo_obj.get("github")
                if not isinstance(slug, str):
                    print("FAIL project.json repo.github must be a valid owner/repo slug")
                    sys.exit(0)
                if slug and not is_todo_str(slug):
                    if not valid_repo_slug(slug):
                        print("FAIL project.json repo.github must be a valid owner/repo slug")
                        sys.exit(0)
                    if brepo.lower() != slug.lower():
                        print("FAIL bootstrap.json repo conflicts with project.json repo.github")
                        sys.exit(0)
    gstate, _common, _abs_common, _linked = probe_git(here)
    if gstate == "error":
        print("FAIL git repository check failed (inaccessible or dubious ownership)")
        sys.exit(0)
    if gstate == "ok":
        rstatus, remotes = collect_remotes(here)
        if rstatus == "invalid":
            print("FAIL could not safely parse non-empty git remote URL (redacted)")
            sys.exit(0)
        for rname, murl, durl in remotes:
            if origin_matches_slug(murl, brepo):
                print(f"FAIL the foreman folder is the app checkout ({rname} {durl} is {brepo})")
                sys.exit(0)
    print("OK")

elif cmd == "check-git-remotes":
    directory, foreman_home, slug = sys.argv[2:5]
    gstate, _common, abs_common, _linked = probe_git(directory)
    if gstate == "error":
        print("FAIL git repository check failed (inaccessible or dubious ownership)")
        sys.exit(0)
    if gstate == "none":
        print("PASS not a git repo")
        sys.exit(0)
    own = os.path.realpath(foreman_home) + os.sep + ".git"
    rstatus, remotes = collect_remotes(directory)
    if rstatus == "invalid":
        print("FAIL could not safely parse non-empty git remote URL (redacted)")
        sys.exit(0)
    if remotes:
        if not slug:
            print("WARN repo.github could not be read by scripts/project.sh although check 0 passed; the app-checkout guard did not run")
        else:
            for rname, murl, durl in remotes:
                if origin_matches_slug(murl, slug):
                    print(f"FAIL the foreman folder is the app checkout ({rname} {durl} is {slug})")
                    sys.exit(0)
    elif abs_common == own and not slug:
        print("WARN repo.github could not be read by scripts/project.sh although check 0 passed; the app-checkout guard did not run (origin: none)")
    if abs_common == own:
        if not remotes:
            print(f"PASS git common dir is {abs_common} (own repo, no origin remote)" if slug else "SKIP")
        else:
            print(f"PASS git common dir is {abs_common} (own repo)" if slug else "SKIP")
    else:
        print(f"CHECK_PATTERNS {abs_common}")
' "$@"
}

if [ "$PROBE" -eq 1 ]; then
  here="$(pwd -P)"
  label="$(basename "$FOREMAN_HOME")"
  run_preflight_py probe "$PROJECT_FILE" "$BOOTSTRAP_FILE" "$LEDGER_FILE" "$label" "$here" "$FOREMAN_HOME"
  exit $?
fi

# Reject damaged ledger path (symlink or directory) or any bootstrap.json symlink unconditionally.
if [ -L "$LEDGER_FILE" ] || { [ -e "$LEDGER_FILE" ] && [ ! -f "$LEDGER_FILE" ]; }; then
  failc 1 "ledger path (.foreman/state.md) is not a regular file"
  printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
fi
if [ -L "$BOOTSTRAP_FILE" ]; then
  failc 1 "bootstrap.json must be a regular file"
  printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
fi

# When .foreman/bootstrap.json exists (including dir or symlink) and .foreman/state.md does NOT exist yet,
# validate bootstrap binding and check any bootstrap.repo remote boundary before Check 0 exits early on TODO fields.
# Once .foreman/state.md exists, the ledger governs.
here_default="$(pwd -P)"
if { [ -L "$BOOTSTRAP_FILE" ] || [ -e "$BOOTSTRAP_FILE" ]; } && [ ! -f "$LEDGER_FILE" ]; then
  if ! b_verdict="$(run_preflight_py check-bootstrap "$BOOTSTRAP_FILE" "$PROJECT_FILE" "$here_default")"; then
    failc 1 "bootstrap binding check failed (redacted)"
    printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
  fi
  if [ "$b_verdict" != "OK" ]; then
    failc 1 "${b_verdict#FAIL }"
    printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
  fi
fi

# 0. Project config present, valid, complete, and named after this folder
label="$(basename "$FOREMAN_HOME")"
if [ ! -f "$PROJECT_FILE" ]; then
  failc 0 "no $PROJECT_FILE; run scripts/init-project.sh <name>, then /dev:showrunner init (or manual dev-showrunner skill) in that folder"
  printf 'PREFLIGHT FAILED. Stop; report the failing check to the owner; do not proceed.\n'; exit 1
fi
verdict="$(python3 -I - "$PROJECT_FILE" "$label" <<'PY'
import json, re, sys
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
def valid_repo_slug(slug):
    if not isinstance(slug, str) or slug.count("/") != 1:
        return False
    owner, repo = slug.split("/", 1)
    return (
        bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", owner))
        and bool(re.fullmatch(r"[A-Za-z0-9._-]+", repo))
        and repo not in (".", "..")
    )
def todo(v):
    if isinstance(v, str):
        u = v.strip().upper()
        return u == "TODO" or u.startswith("TODO ") or u.startswith("TODO:")
    if isinstance(v, list): return any(todo(x) for x in v)
    if isinstance(v, dict): return any(todo(x) for x in v.values())
    return False
required = ["schema", "name", "repo.github", "repo.default_branch", "repo.path_patterns", "tracker.kind",
            "tracker.milestones", "traycer.epic_id", "traycer.artifacts_root", "memory.system",
            "orchestrator.harnessId", "orchestrator.model", "orchestrator.workflow", "shared_surfaces"]
kind = get("tracker.kind")
if kind == "linear": required.append("tracker.project_id")
elif kind == "github": required += ["tracker.repo", "tracker.status_label"]
missing = [r for r in required if get(r) in (None, "", [], {}) or todo(get(r))]
problems = []
if missing: problems.append("missing or TODO: " + ", ".join(missing))
repo_obj = get("repo")
if isinstance(repo_obj, dict) and "github" in repo_obj:
    slug = repo_obj.get("github")
    if not isinstance(slug, str):
        problems.append("repo.github must be a valid owner/repo slug")
    elif slug and not todo(slug) and not valid_repo_slug(slug):
        problems.append("repo.github must be a valid owner/repo slug")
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
slug="$(field repo.github)"
if ! g_verdict="$(run_preflight_py check-git-remotes "$PWD" "$FOREMAN_HOME" "$slug")"; then
  failc 1 "remote boundary check failed (redacted)"
else
  case "$g_verdict" in
    PASS*) pass 1 "${g_verdict#PASS }" ;;
    WARN*) warnc 1 "${g_verdict#WARN }" ;;
    FAIL*) failc 1 "${g_verdict#FAIL }" ;;
    SKIP) ;;
    "CHECK_PATTERNS "*)
      abs="${g_verdict#CHECK_PATTERNS }"
      hit=""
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
      ;;
    *) failc 1 "remote boundary check failed (redacted)" ;;
  esac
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
parent = os.path.dirname(fh)
if os.path.basename(parent) in ("showrunner", "foreman"):
    scope = parent
    hint = ("~" + scope[len(home):] + "/**") if (scope == home or scope.startswith(home + os.sep)) else os.path.join(scope, "**")
else:
    hint = ("~" + fh[len(home):]) if (fh == home or fh.startswith(home + os.sep)) else fh
if hit:
    print("PASS folder excluded from claude-mem (%s, from %s)" % (ent, src))
else:
    print("WARN folder NOT excluded from claude-mem (%s, from %s): add %s to CLAUDE_MEM_EXCLUDED_PROJECTS in the main claude-mem settings" % (ent, src, hint))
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
