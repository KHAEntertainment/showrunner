# Memory mapping: Hindsight

`project.json` → `memory`: `{ "system": "hindsight", "url": "https://<host>", "bank": "foreman-<name>", "lessons_bank": "foreman-lessons", "note": "" }`. One bank per project (the bank is Hindsight's isolation boundary: a per-bank endpoint exposes no `bank_id`), plus the shared lessons bank. Banks are created by importing the manifests in this folder (`hindsight-project-bank.json` per project, `hindsight-lessons-bank.json` once); `scripts/init-project.sh --memory hindsight` prints the two commands and `phases/init.md` runs them.

Every action is one call of `scripts/memory-hindsight.sh` (REST; works on every seat, no MCP configuration). Credential: `HINDSIGHT_API_KEY` in the environment, supplied by Enigma by name; the script never prints or stores it. The host must be reachable (Tailscale up); unreachable is a WARN, never a stop.

| Action | Call | Notes |
|---|---|---|
| `health` | `bash "${CLAUDE_SKILL_DIR}/scripts/memory-hindsight.sh" health` | `GET /health`, 5 s timeout, no key needed. Host-level only: it does not say whether a bank exists; `bank-exists [--lessons]` does (`GET /v1/default/banks`: exit 0 exists, 1 missing, 2 could not tell) |
| `remember` | `bash "${CLAUDE_SKILL_DIR}/scripts/memory-hindsight.sh" remember --kind <kind> --id <id> --date <YYYY-MM-DD> --epoch <foreman_epoch> --commit <ledger sha> --source "<where recorded>" --text "<note>" [--issue KEY]… [--surface <slug>] [--tier …] [--status …] [--lessons]` | `POST /v1/default/banks/<bank>/memories`, `async: true`. `--id` is the `document_id` (a second write with the same id replaces the first, so a grant's lifecycle is one record). Tags `kind:`, `issue:`, `surface:`, `epoch:`; metadata `kind`, `source`, `record_id`, `project`, `epoch`, `ledger_commit`, `tier`, `status`. `--lessons` writes to the lessons bank |
| `recall-start` | `bash "${CLAUDE_SKILL_DIR}/scripts/memory-hindsight.sh" recall-start` | One invocation reads the three mental models (`standing-rulings`, `foreman-conduct`, `foreman-playbook` from the lessons bank) under one 20 s deadline; a missing model is named, not fatal. Models refresh at most hourly after writes, so a brand-new bank shows "(empty: not refreshed yet)" |
| `recall-grant(surface, issue)` | `bash "${CLAUDE_SKILL_DIR}/scripts/memory-hindsight.sh" recall-grant --surface <slug> --issue <KEY> --query "<what the change does>"` | One invocation: the `grant-precedent` model, then one `POST …/memories/recall` (`types: world, experience`, since observations carry no `document_id`; `tags_match: any` so untagged notes still return), under one 20 s deadline. Whatever came back by then is all the phase gets; the grant decision never waits longer |
| `recall-status(since)` | `bash "${CLAUDE_SKILL_DIR}/scripts/memory-hindsight.sh" recall --query "rulings recorded or superseded since <date>" --budget low` | One call, low budget |

Record ids (`--id`): `ruling-<issue>-<date>`, `grant-<grant id>`, `packet-<slug>-<agent8>`, `correction-<date>-<n>`, `lesson-<date>-<n>`.

Cost: every `remember` runs the server's extraction model (about 1,700 tokens); each mental model refreshes at most once an hour after new writes. At two foremen and about 30 writes a day, about 3 M tokens a month on the memory host's model. Nothing runs on this machine.

Seeding a bank from history (optional, owner's call): write the notes, wait for the first refresh, then refresh each model once more (`POST …/mental-models/<id>/refresh`), because models refreshed together on an empty bank describe each other as empty.
