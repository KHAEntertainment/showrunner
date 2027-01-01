#!/usr/bin/env bash
# Create a new Showrunner coordinator folder (0.3.8+). Run automatically by /dev:showrunner first-run bootstrap
# or once from a terminal as a manual fallback before opening a coordinator session in that folder.
#
#   bash scripts/init-project.sh <name> [--memory none|hindsight|other] [--memory-url-stdin] [--root <dir>]
#        [--orchestrator-harness <id>] [--orchestrator-model <model>] [--orchestrator-workflow <wf>]
#
# Creates <root>/<name>/ (default root ${SHOWRUNNER_ROOT:-$HOME/showrunner}) as a local git repo with:
#   .foreman/project.json   skeleton: name, schema, memory and workflow filled; unspecified fields are "TODO"
#                           (orchestrator harness/model default to neutral TODO until confirmed by guide or owner)
# The coordinator runs without claude-mem (owner, 2026-10-09): keep coordinator roots in CLAUDE_MEM_EXCLUDED_PROJECTS
# of the main claude-mem settings (once per machine; preflight check 3 warns if missing). No routing file is written.
# 0.3.10: --memory hindsight fills memory.url/bank/lessons_bank; pass the URL via --memory-url-stdin or
# FOREMAN_MEMORY_URL (legacy --memory-url is deprecated and warns without echoing the URL). The bank itself is
# created by `/dev:showrunner init` (scripts/memory-hindsight.sh import-bank), never here.
# Refuses if the folder exists. Removes any partially created folder if initialization fails.
set -eu

USAGE='usage: init-project.sh <name> [--memory none|hindsight|other] [--memory-url-stdin] [--root <dir>] [--orchestrator-harness <id>] [--orchestrator-model <model>] [--orchestrator-workflow <wf>]'
NAME="${1:?$USAGE}"
shift
MEMORY="none"
MEMORY_URL="${FOREMAN_MEMORY_URL:-}"
MEMORY_URL_STDIN=0
ROOT="${SHOWRUNNER_ROOT:-$HOME/showrunner}"
ORCH_HARNESS="TODO (select from active guide or owner choice)"
ORCH_MODEL="TODO (select from active guide or owner choice)"
ORCH_WORKFLOW="/dev"

while [ $# -gt 0 ]; do
  case "$1" in
    --memory) MEMORY="${2:?missing value for --memory}"; shift 2 ;;
    --memory-url-stdin) MEMORY_URL_STDIN=1; shift ;;
    --memory-url)
      MEMORY_URL="${2:?missing value for --memory-url}"
      printf 'WARN: --memory-url is deprecated; pass the URL via --memory-url-stdin or FOREMAN_MEMORY_URL\n' >&2
      shift 2
      ;;
    --root) ROOT="${2:?missing value for --root}"; shift 2 ;;
    --orchestrator-harness) ORCH_HARNESS="${2:?missing value for --orchestrator-harness}"; shift 2 ;;
    --orchestrator-model) ORCH_MODEL="${2:?missing value for --orchestrator-model}"; shift 2 ;;
    --orchestrator-workflow) ORCH_WORKFLOW="${2:?missing value for --orchestrator-workflow}"; shift 2 ;;
    *) printf 'unknown argument: %s\n' "$1" >&2; exit 1 ;;
  esac
done

case "$NAME" in
  -*|*[!a-z0-9-]*|"")
    printf 'name must be lowercase letters, digits and dashes, and must not start with a dash\n' >&2
    exit 1
    ;;
esac
[ -n "$ROOT" ] || { printf '--root must not be empty\n' >&2; exit 1; }
[ -n "$ORCH_HARNESS" ] || { printf '--orchestrator-harness must not be empty\n' >&2; exit 1; }
[ -n "$ORCH_MODEL" ] || { printf '--orchestrator-model must not be empty\n' >&2; exit 1; }
[ -n "$ORCH_WORKFLOW" ] || { printf '--orchestrator-workflow must not be empty\n' >&2; exit 1; }

case "$MEMORY" in
  none|other) ;;
  hindsight)
    if [ "$MEMORY_URL_STDIN" -eq 0 ] && [ -z "$MEMORY_URL" ]; then
      printf '%s\n' '--memory hindsight needs --memory-url-stdin (or FOREMAN_MEMORY_URL)' >&2
      exit 1
    fi
    ;;
  claude-mem)
    printf '%s\n' '--memory claude-mem was retired in 0.3.8: the coordinator runs without claude-mem (use none)' >&2
    exit 1
    ;;
  *)
    printf '%s\n' '--memory must be none, hindsight or other' >&2
    exit 1
    ;;
esac

DIR="$ROOT/$NAME"
[ -e "$DIR" ] && { printf 'refusing: %s already exists\n' "$DIR" >&2; exit 1; }

CREATED_DIR=0
cleanup() {
  rc=$?
  if [ "$rc" -ne 0 ] && [ "$CREATED_DIR" -eq 1 ]; then
    rm -rf -- "$DIR"
  fi
}
trap cleanup EXIT

mkdir -p -- "$ROOT"
mkdir -- "$DIR"
CREATED_DIR=1
mkdir -- "$DIR/.foreman"

run_init_python() {
  python3 -I -c '
import ipaddress, json, re, sys
from urllib.parse import urlsplit

path, name, memory, orch_harness, orch_model, orch_workflow = sys.argv[1:7]
try:
    raw_bytes = sys.stdin.buffer.read()
except Exception:
    print("failed to read memory URL from stdin (redacted)", file=sys.stderr)
    sys.exit(1)
if b"\x00" in raw_bytes:
    print("invalid memory URL (redacted)", file=sys.stderr)
    sys.exit(1)
try:
    memory_url = raw_bytes.decode("utf-8")
except UnicodeDecodeError:
    print("invalid memory URL (redacted)", file=sys.stderr)
    sys.exit(1)
if memory_url.endswith("\r\n"):
    memory_url = memory_url[:-2]
elif memory_url.endswith("\n"):
    memory_url = memory_url[:-1]

def valid_hostname(netloc, host):
    if netloc.startswith("["):
        if "]" not in netloc:
            return False
        end = netloc.index("]")
        ipv6_text = netloc[1:end]
        tail = netloc[end + 1:]
        if tail and not re.fullmatch(r":[0-9]+", tail):
            return False
        try:
            ipaddress.IPv6Address(ipv6_text)
        except ValueError:
            return False
        return True
    if netloc.endswith(":") or "[" in netloc or "]" in netloc:
        return False
    try:
        ipaddress.IPv4Address(host)
        return True
    except ValueError:
        pass
    if len(host) > 253 or host.startswith("."):
        return False
    if host.endswith("."):
        host = host[:-1]
    if not host or host.endswith("."):
        return False
    labels = host.split(".")
    label_re = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
    return all(label_re.fullmatch(lbl) for lbl in labels)

if memory == "hindsight":
    if not memory_url:
        print("--memory hindsight needs --memory-url-stdin (or FOREMAN_MEMORY_URL)", file=sys.stderr)
        sys.exit(1)
    if any(ord(c) >= 128 or c.isspace() or ord(c) < 32 or ord(c) == 127 for c in memory_url) or "\\" in memory_url:
        print("invalid memory URL (redacted)", file=sys.stderr)
        sys.exit(1)
    if "?" in memory_url or "#" in memory_url:
        print("memory URL must not contain query or fragment (redacted)", file=sys.stderr)
        sys.exit(1)
    try:
        p = urlsplit(memory_url)
        _ = p.port
    except Exception:
        print("invalid memory URL (redacted)", file=sys.stderr)
        sys.exit(1)
    if p.query or p.fragment or p.scheme.lower() not in ("http", "https") or not p.hostname:
        print("invalid memory URL (redacted)", file=sys.stderr)
        sys.exit(1)
    if p.username is not None or p.password is not None or "@" in p.netloc or "@" in p.path:
        print("memory URL must not embed credentials (redacted)", file=sys.stderr)
        sys.exit(1)
    if not valid_hostname(p.netloc, p.hostname):
        print("invalid memory URL (redacted)", file=sys.stderr)
        sys.exit(1)

d = {
  "schema": 1,
  "name": name,
  "repo": {"github": "TODO owner/repo", "default_branch": "main", "path_patterns": ["TODO repo folder name"]},
  "tracker": {"kind": "TODO linear or github", "project_id": "TODO (linear only)", "repo": "TODO (github only)",
              "milestones": ["TODO"], "launch_label": "", "status_label": "foreman-status"},
  "traycer": {"epic_id": "TODO", "artifacts_root": "orchestration-workflow-foreman"},
  "memory": ({"system": "hindsight", "url": memory_url, "bank": "foreman-" + name, "lessons_bank": "foreman-lessons", "note": ""} if memory == "hindsight"
             else {"system": memory, "note": "TODO name the system and how coordinator notes stay apart" if memory == "other" else ""}),
  "orchestrator": {"harnessId": orch_harness, "model": orch_model, "workflow": orch_workflow},
  "owner_voice": "owner-voice.md",
  "shared_surfaces": [{"name": "CLAUDE.md / AGENTS.md", "rules": ""}],
  "evidence_rules": [],
  "hazards_summary": "",
  "brief_rules": [],
  "owner_only": []
}
with open(path, "w", encoding="utf-8") as f:
  json.dump(d, f, indent=2)
print("wrote", path)
' "$DIR/.foreman/project.json" "$NAME" "$MEMORY" "$ORCH_HARNESS" "$ORCH_MODEL" "$ORCH_WORKFLOW"
}

if [ "$MEMORY_URL_STDIN" -eq 1 ]; then
  run_init_python
else
  printf '%s' "$MEMORY_URL" | run_init_python
fi

git -C "$DIR" init -q
git -C "$DIR" add -A
git -C "$DIR" -c commit.gpgsign=false -c user.name="showrunner" -c user.email="showrunner@localhost" commit -qm "init: coordinator folder for $NAME"
CREATED_DIR=0

MEMLINE=""
[ "$MEMORY" = "hindsight" ] && MEMLINE="  3. init also creates the memory bank foreman-$NAME by importing memory/hindsight-project-bank.json (dry run first); HINDSIGHT_API_KEY must be in the session environment."
cat <<TXT
created $DIR
next:
  1. When bootstrapped automatically by /dev:showrunner, Traycer opens and rebinds the Showrunner: $NAME bot here.
  2. Manual fallback (only when memory isolation/exclusion is verified for $DIR and automated pre-turn host rebind proof is absent): verify memory isolation/exclusion for $DIR BEFORE opening it, then open a new Traycer chat with $DIR as its only workspace and run /dev:showrunner init (or manual dev-showrunner skill).
${MEMLINE}
TXT
