#!/usr/bin/env bash
# Create a new foreman folder for a project (0.3.8). Run once, from any terminal or agent, before the first foreman
# session in that folder.
#
#   bash scripts/init-project.sh <name> [--memory none|hindsight|other] [--memory-url <https://host>] [--root <dir>]
#
# Creates <root>/<name>/ (default root ~/foreman) as a local git repo with:
#   .foreman/project.json   skeleton: name, schema and memory filled, every other required field "TODO"
# The foreman runs without claude-mem (owner, 2026-10-09): keep ~/foreman/** in CLAUDE_MEM_EXCLUDED_PROJECTS of the
# main claude-mem settings (once per machine; preflight check 3 warns if it is missing). No routing file is written.
# 0.3.10: --memory hindsight fills memory.url/bank/lessons_bank; the bank itself is created by `/dev:showrunner init`
# (scripts/memory-hindsight.sh import-bank), never here, because the credential lives in the session, not this script.
# Refuses if the folder exists. Never touches any other folder. The ledger is seeded later by `/dev:showrunner init`.
set -eu

NAME="${1:?usage: init-project.sh <name> [--memory none|hindsight|other] [--memory-url <url>] [--root <dir>]}"
shift
MEMORY="none"
MEMORY_URL="${FOREMAN_MEMORY_URL:-}"
ROOT="$HOME/foreman"
while [ $# -gt 0 ]; do
  case "$1" in
    --memory) MEMORY="${2:?}"; shift 2 ;;
    --memory-url) MEMORY_URL="${2:?}"; shift 2 ;;
    --root) ROOT="${2:?}"; shift 2 ;;
    *) echo "unknown argument: $1"; exit 1 ;;
  esac
done
case "$NAME" in *[!a-z0-9-]*|"") echo "name must be lowercase letters, digits and dashes (it is the folder and ledger label)"; exit 1 ;; esac
case "$MEMORY" in none|other) ;; hindsight) [ -n "$MEMORY_URL" ] || { echo "--memory hindsight needs --memory-url <https://host> (or FOREMAN_MEMORY_URL)"; exit 1; } ;; claude-mem) echo "--memory claude-mem was retired in 0.3.8: the foreman runs without claude-mem (use none)"; exit 1 ;; *) echo "--memory must be none, hindsight or other"; exit 1 ;; esac

DIR="$ROOT/$NAME"
[ -e "$DIR" ] && { echo "refusing: $DIR already exists"; exit 1; }

mkdir -p "$DIR/.foreman"
python3 -I - "$DIR/.foreman/project.json" "$NAME" "$MEMORY" "$MEMORY_URL" <<'PY'
import json, sys
path, name, memory, memory_url = sys.argv[1:5]
d = {
  "schema": 1,
  "name": name,
  "repo": {"github": "TODO owner/repo", "default_branch": "main", "path_patterns": ["TODO repo folder name"]},
  "tracker": {"kind": "TODO linear or github", "project_id": "TODO (linear only)", "repo": "TODO (github only)",
              "milestones": ["TODO"], "launch_label": "", "status_label": "foreman-status"},
  "traycer": {"epic_id": "TODO", "artifacts_root": "orchestration-workflow-foreman"},
  "memory": ({"system": "hindsight", "url": memory_url, "bank": "foreman-" + name, "lessons_bank": "foreman-lessons", "note": ""} if memory == "hindsight"
             else {"system": memory, "note": "TODO name the system and how foreman notes stay apart" if memory == "other" else ""}),
  "orchestrator": {"harnessId": "claude", "model": "opus", "workflow": "/dev"},
  "owner_voice": "owner-voice.md",
  "shared_surfaces": [{"name": "CLAUDE.md / AGENTS.md", "rules": ""}],
  "evidence_rules": [],
  "hazards_summary": "",
  "brief_rules": [],
  "owner_only": []
}
json.dump(d, open(path, "w"), indent=2)
print("wrote", path)
PY

git -C "$DIR" init -q
git -C "$DIR" add -A
git -C "$DIR" -c user.name="foreman" -c user.email="foreman@localhost" commit -qm "init: foreman folder for $NAME"
MEMLINE=""
[ "$MEMORY" = "hindsight" ] && MEMLINE="  3. init also creates the memory bank foreman-$NAME by importing memory/hindsight-project-bank.json (dry run first); HINDSIGHT_API_KEY must be in the session environment."
cat <<TXT
created $DIR
next:
  1. Start a new agent session in $DIR (Traycer: a new chat with that folder as its only workspace).
  2. Run /dev:showrunner init there (or via manual dev-showrunner skill). It asks for the TODO fields, validates them, seeds the ledger and checks the tracker.
${MEMLINE}
TXT
