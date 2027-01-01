#!/usr/bin/env bash
# Keep the foreman ledger small (0.3.6). Moves all but the newest N "## Log" entries of .foreman/state.md into
# .foreman/log/<YYYY-MM-DD>.md (one file per day, appended, oldest first). Never deletes an entry; never touches the
# frontmatter (condensing it is the foreman's judgment). Does not commit: the foreman commits after running it.
#
#   bash $SKILL_DIR/scripts/trim-ledger.sh            # dry run from $FOREMAN_HOME: prints what would move
#   bash $SKILL_DIR/scripts/trim-ledger.sh --apply
#   bash $SKILL_DIR/scripts/trim-ledger.sh --keep 30 --apply
set -euo pipefail

KEEP=30
APPLY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --keep) KEEP="${2:-}"; shift "$(( $# > 1 ? 2 : 1 ))" ;;
    --apply) APPLY=1; shift ;;
    *) echo "unknown argument: $1"; exit 1 ;;
  esac
done
case "$KEEP" in ''|*[!0-9]*) echo "--keep must be a whole number of at least 1 (got: $KEEP)"; exit 1 ;; esac
[ "$KEEP" -ge 1 ] || { echo "--keep must be at least 1 (got: $KEEP)"; exit 1; }
LEDGER="${FOREMAN_HOME:-$PWD}/.foreman/state.md"
[ -f "$LEDGER" ] || { echo "no ledger at $LEDGER"; exit 1; }

python3 -I - "$LEDGER" "$KEEP" "$APPLY" <<'PY'
import os, re, sys
ledger, keep, apply = sys.argv[1], int(sys.argv[2]), sys.argv[3] == "1"
text = open(ledger).read()
marker = "\n## Log\n"
if marker not in text:
    print("no '## Log' section; nothing to do"); sys.exit(0)
head, log = text.split(marker, 1)
lines = log.split("\n")
# An entry starts with "- "; continuation lines (indented or blank) belong to the entry above.
entries, pre = [], []
for ln in lines:
    if ln.startswith("- "):
        entries.append([ln])
    elif entries:
        entries[-1].append(ln)
    else:
        pre.append(ln)
if len(entries) <= keep:
    print("log has %d entries (keep %d); nothing to move. Ledger %d bytes." % (len(entries), keep, len(text.encode()))); sys.exit(0)
move, stay = entries[:-keep], entries[-keep:]
by_day = {}
for e in move:
    m = re.match(r"- (\d{4}-\d{2}-\d{2})", e[0])
    by_day.setdefault(m.group(1) if m else "undated", []).append(e)
new_text = head + marker + "\n".join(pre + [l for e in stay for l in e]).rstrip("\n") + "\n"
moved_bytes = sum(len("\n".join(e).encode()) + 1 for e in move)
print("move %d of %d entries (%d bytes) to %s; keep newest %d. Ledger %d -> %d bytes." % (
    len(move), len(entries), moved_bytes, os.path.join(os.path.dirname(ledger), "log/"), len(stay),
    len(text.encode()), len(new_text.encode())))
for day, es in sorted(by_day.items()):
    print("  %s.md  +%d entries" % (day, len(es)))
if not apply:
    print("dry run; re-run with --apply"); sys.exit(0)
logdir = os.path.join(os.path.dirname(ledger), "log")
os.makedirs(logdir, exist_ok=True)
for day, es in sorted(by_day.items()):
    path = os.path.join(logdir, day + ".md")
    new = not os.path.exists(path)
    with open(path, "a") as f:
        if new:
            f.write("# Foreman ledger log, %s\n\nMoved out of state.md by trim-ledger.sh; append-only.\n\n" % day)
        f.write("\n".join(l for e in es for l in e).rstrip("\n") + "\n")
tmp = ledger + ".tmp"
with open(tmp, "w") as f:
    f.write(new_text)
os.replace(tmp, ledger)
print("applied; commit with: git -C <FOREMAN_HOME> add -A && git -C <FOREMAN_HOME> commit -qm 'trim ledger log'")
PY
