#!/usr/bin/env bash
# Print one field of .foreman/project.json (dotted path; lists print one item per line).
#   bash scripts/project.sh tracker.kind
#   bash scripts/project.sh repo.path_patterns
# Exits 2 if the file is missing, 3 if the field is missing or empty. Never prints anything else.
set -eu
FILE="${FOREMAN_PROJECT_FILE:-$PWD/.foreman/project.json}"
[ -f "$FILE" ] || exit 2
python3 -I - "$FILE" "${1:?field}" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for part in sys.argv[2].split("."):
    if not isinstance(d, dict) or part not in d:
        sys.exit(3)
    d = d[part]
if d in (None, "", [], {}):
    sys.exit(3)
if isinstance(d, list):
    for x in d:
        print(json.dumps(x) if isinstance(x, (dict, list)) else x)
elif isinstance(d, dict):
    print(json.dumps(d))
else:
    print(d)
PY
