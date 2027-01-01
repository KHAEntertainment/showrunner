#!/usr/bin/env bash
# Hindsight memory adapter for the foreman (0.3.10). REST only, so it works on every seat (Claude, Codex, OpenCode,
# Pi) without MCP configuration. Advisory by design: any failure prints one line and exits 1; the caller warns the
# owner once (ledger `memory_health`) and continues. The ledger is the record of truth; this never blocks a phase.
#
#   bash scripts/memory-hindsight.sh health
#   bash scripts/memory-hindsight.sh bank-exists [--lessons]              # exit 0 exists, 1 missing, 2 could not tell
#   bash scripts/memory-hindsight.sh import-bank [--lessons] [--dry-run]
#   bash scripts/memory-hindsight.sh remember --kind ruling|grant|packet|correction|lesson --id <document_id> \
#        --date YYYY-MM-DD --epoch N --commit <ledger sha> --source "<where recorded>" --text "<note>" \
#        [--issue KEY ...] [--surface <slug>] [--tier LOW|MEDIUM|HIGH] [--status standing|superseded|one-off] [--lessons]
#   bash scripts/memory-hindsight.sh recall --query "<question>" [--budget low|mid] [--tag <tag> ...] [--lessons]
#   bash scripts/memory-hindsight.sh model <mental-model-id> [--lessons]
#   bash scripts/memory-hindsight.sh recall-start                          # the three models, one call
#   bash scripts/memory-hindsight.sh recall-grant --surface <slug> --issue KEY --query "<what the change does>"
#
# Every invocation has one total deadline (MEMORY_DEADLINE_SEC, default 20 s), enforced by an interval timer
# (SIGALRM) that interrupts whatever is in progress, including a slow response body: the output printed so far is
# kept (stdout is unbuffered), "MEMORY deadline reached" is added and the exit code is 1. Unknown flags are rejected.
#
# Reads memory.url, memory.bank and memory.lessons_bank from .foreman/project.json (scripts/project.sh).
# Credential: HINDSIGHT_API_KEY in the environment (Enigma, global scope), sent as a bearer token. It is never
# printed, never written to disk or to the ledger. `health` needs no key.
set -u
SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd -P)"
FOREMAN_HOME="${FOREMAN_HOME:-$PWD}"
export FOREMAN_PROJECT_FILE="${FOREMAN_PROJECT_FILE:-$FOREMAN_HOME/.foreman/project.json}"
cmd="${1:-}"; [ -n "$cmd" ] || { sed -n '2,15p' "$0"; exit 1; }
shift
MEMORY_SKILL_DIR="$SKILL_DIR" python3 -u -I - "$cmd" "$@" <<'PY'
import json, os, signal, subprocess, sys, time, urllib.request, urllib.error

cmd, args = sys.argv[1], sys.argv[2:]
skill = os.environ["MEMORY_SKILL_DIR"]
BUDGET = float(os.environ.get("MEMORY_DEADLINE_SEC", "20"))
DEADLINE = time.monotonic() + BUDGET
def remaining(): return DEADLINE - time.monotonic()

# Hard deadline: an interval timer interrupts the main thread wherever it is (a blocking read included) by
# raising in the handler; the top-level handler below keeps what was printed and exits 1.
class DeadlineReached(Exception): pass
def _alarm(signum, frame): raise DeadlineReached()
signal.signal(signal.SIGALRM, _alarm)
signal.setitimer(signal.ITIMER_REAL, BUDGET)
def _hook(t, v, tb):
    if t is DeadlineReached:
        print("MEMORY deadline reached (%.0f s); partial output above" % BUDGET); sys.exit(1)
    print("MEMORY internal error: %s" % t.__name__); sys.exit(1)
sys.excepthook = _hook

def field(path):
    r = subprocess.run(["bash", os.path.join(skill, "scripts/project.sh"), path], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""

def fail(msg):
    print("MEMORY " + msg); sys.exit(1)

url = field("memory.url").rstrip("/")
bank = field("memory.bank")
lessons_bank = field("memory.lessons_bank") or "foreman-lessons"
if not url: fail("unconfigured: memory.url missing in project.json")

def parse(args, flags_with_value, flags_bool, repeat=(), positional=0):
    out = {k: [] for k in repeat}; i = 0; rest = []
    while i < len(args):
        a = args[i]
        if a in flags_bool: out[a] = True; i += 1
        elif a in flags_with_value or a in repeat:
            if i + 1 >= len(args): fail("missing value for %s" % a)
            (out[a].append(args[i+1]) if a in repeat else out.__setitem__(a, args[i+1])); i += 2
        elif a.startswith("-"): fail("unknown flag %s" % a)
        else: rest.append(a); i += 1
    if len(rest) > positional: fail("unexpected argument %s" % rest[positional])
    out["_rest"] = rest
    return out

def request(method, path, body=None, timeout=20, auth=True, soft404=False):
    left = remaining()
    if left <= 0.05: fail("deadline reached before %s %s" % (method, path))
    timeout = min(timeout, left)
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if auth:
        key = os.environ.get("HINDSIGHT_API_KEY", "")
        if not key: fail("HINDSIGHT_API_KEY is not in the environment (Enigma supplies it); nothing sent")
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw else {})
    except DeadlineReached:
        raise
    except urllib.error.HTTPError as e:
        if soft404 and e.code == 404: return 404, {}
        fail("%s %s -> HTTP %d" % (method, path, e.code))
    except Exception as e:
        fail("%s %s unreachable (%s)" % (method, path, type(e).__name__))

def target(o): return lessons_bank if o.get("--lessons") else bank

if cmd == "health":
    parse(args, (), ())
    s, _ = request("GET", "/health", timeout=5, auth=False)
    print("MEMORY ok: %s answers /health (bank %s)" % (url, bank)); sys.exit(0)

elif cmd == "bank-exists":
    o = parse(args, (), ("--lessons",))
    b = target(o)
    try:
        s_, r = request("GET", "/v1/default/banks?limit=200")
    except SystemExit:
        print("MEMORY bank %s: could not tell (list failed)" % b); sys.exit(2)
    rows = r.get("banks") if isinstance(r, dict) else r
    if not isinstance(rows, list): print("MEMORY bank %s: could not tell (unexpected list shape)" % b); sys.exit(2)
    ids = {x.get("bank_id") or x.get("id") for x in rows if isinstance(x, dict)}
    if b in ids: print("MEMORY bank %s exists" % b); sys.exit(0)
    print("MEMORY bank %s missing (listed %d banks)" % (b, len(ids))); sys.exit(1)

elif cmd == "import-bank":
    o = parse(args, (), ("--lessons", "--dry-run"))
    manifest = os.path.join(skill, "memory", "hindsight-lessons-bank.json" if o.get("--lessons") else "hindsight-project-bank.json")
    body = json.load(open(manifest))
    b = target(o)
    q = "?dry_run=true" if o.get("--dry-run") else ""
    s, r = request("POST", "/v1/default/banks/%s/import%s" % (b, q), body)
    print("MEMORY %s bank %s: models created %s updated %s, directives created %s updated %s" % (
        "dry-run" if q else "imported", b, r.get("mental_models_created"), r.get("mental_models_updated"),
        r.get("directives_created"), r.get("directives_updated")))

elif cmd == "remember":
    o = parse(args, ("--kind", "--id", "--date", "--source", "--text", "--surface", "--tier", "--status", "--epoch", "--commit"),
              ("--lessons",), repeat=("--issue",))
    for k in ("--kind", "--id", "--date", "--epoch", "--commit", "--source", "--text"):
        if not o.get(k): fail("remember needs %s" % k)
    if o["--kind"] not in ("ruling", "grant", "packet", "correction", "lesson"): fail("bad --kind")
    b = target(o)
    issues = o["--issue"]
    content = "%s %s%s: %s | source: %s" % (o["--kind"], o["--date"], (" " + " ".join(issues)) if issues else "", o["--text"], o["--source"])
    tags = ["kind:" + o["--kind"]] + ["issue:" + k for k in issues]
    if o.get("--surface"): tags.append("surface:" + o["--surface"])
    tags.append("epoch:" + o["--epoch"])
    meta = {"kind": o["--kind"], "source": o["--source"], "record_id": o["--id"], "project": bank,
            "epoch": o["--epoch"], "ledger_commit": o["--commit"]}
    for k, m in (("--tier", "tier"), ("--status", "status"), ("--surface", "surface")):
        if o.get(k): meta[m] = o[k]
    item = {"content": content, "document_id": o["--id"], "timestamp": o["--date"] + "T00:00:00Z",
            "context": "Foreman ledger note, kind: %s, project: %s" % (o["--kind"], bank), "tags": tags, "metadata": meta}
    s, r = request("POST", "/v1/default/banks/%s/memories" % b, {"items": [item], "async": True})
    print("MEMORY remembered %s in %s (async%s)" % (o["--id"], b, (", op " + str(r.get("operation_id"))) if r.get("operation_id") else ""))

elif cmd == "recall":
    o = parse(args, ("--query", "--budget"), ("--lessons",), repeat=("--tag",))
    if not o.get("--query"): fail("recall needs --query")
    if o.get("--budget", "mid") not in ("low", "mid"): fail("--budget must be low or mid")
    body = {"query": o["--query"], "budget": o.get("--budget", "mid"), "types": ["world", "experience"], "max_tokens": 1500}
    if o["--tag"]: body["tags"] = o["--tag"]; body["tags_match"] = "any"
    s, r = request("POST", "/v1/default/banks/%s/memories/recall" % target(o), body)
    res = r.get("results", [])
    if not res: print("MEMORY recall: no results"); sys.exit(0)
    for x in res[:8]:
        print("- [%s] %s" % (x.get("document_id") or x.get("type"), (x.get("text") or "").strip().replace("\n", " ")[:400]))

elif cmd == "model":
    o = parse(args, (), ("--lessons",), positional=1)
    if not o["_rest"]: fail("model needs an id")
    s, r = request("GET", "/v1/default/banks/%s/mental-models/%s" % (target(o), o["_rest"][0]))
    c = (r.get("content") or "").strip()
    print("MEMORY model %s (refreshed %s)\n%s" % (r.get("id"), r.get("last_refreshed_at"), c if c else "(empty: not refreshed yet)"))

elif cmd == "recall-start":
    parse(args, (), ())
    partial = False
    for b, mid in ((bank, "standing-rulings"), (bank, "foreman-conduct"), (lessons_bank, "foreman-playbook")):
        if remaining() <= 0.05: partial = True; break
        s_, r = request("GET", "/v1/default/banks/%s/mental-models/%s" % (b, mid), timeout=8, soft404=True)
        if s_ == 404: print("MEMORY model %s: not found in %s" % (mid, b)); continue
        c = (r.get("content") or "").strip()
        print("MEMORY model %s (refreshed %s)\n%s\n" % (mid, r.get("last_refreshed_at"), c if c else "(empty: not refreshed yet)"))
    if partial: print("MEMORY deadline reached; partial recall-start"); sys.exit(1)

elif cmd == "recall-grant":
    o = parse(args, ("--surface", "--issue", "--query", "--budget"), ())
    for k in ("--surface", "--issue", "--query"):
        if not o.get(k): fail("recall-grant needs %s" % k)
    s_, r = request("GET", "/v1/default/banks/%s/mental-models/grant-precedent" % bank, timeout=8, soft404=True)
    c = (r.get("content") or "").strip() if s_ != 404 else ""
    print("MEMORY model grant-precedent\n%s\n" % (c if c else "(empty or not found)"))
    if remaining() <= 0.05: print("MEMORY deadline reached; partial recall-grant"); sys.exit(1)
    body = {"query": "%s %s: %s" % (o["--surface"], o["--issue"], o["--query"]), "budget": o.get("--budget", "mid"),
            "types": ["world", "experience"], "max_tokens": 1500, "tags": ["surface:" + o["--surface"], "issue:" + o["--issue"]], "tags_match": "any"}
    s_, r = request("POST", "/v1/default/banks/%s/memories/recall" % bank, body, timeout=12)
    res = r.get("results", [])
    if not res: print("MEMORY recall: no results"); sys.exit(0)
    for x in res[:8]:
        print("- [%s] %s" % (x.get("document_id") or x.get("type"), (x.get("text") or "").strip().replace("\n", " ")[:400]))

else:
    fail("unknown command %s" % cmd)
PY
