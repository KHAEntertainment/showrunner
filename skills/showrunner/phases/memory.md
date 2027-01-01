# memory — remember moments and recall points (0.3.10)

Applies only when `memory.system` names an adapter in `memory/` (today: `hindsight`). With `none` or `other`, every step here is skipped and nothing else changes. Actions are in `memory/README.md`; the mapping is `memory/<system>.md`. The ledger is the record; memory is advisory and never blocks.

## Remember moments (one short note each, `remember`)

| Moment | `kind` | `--id` | What the note says |
|---|---|---|---|
| A ruling is recorded (charter § 7, `owner_rules`, or a tracker comment): from the owner directly, through a relay, or reported by an orchestrator | `ruling` | `ruling-<issue or topic>-<date>` | The owner's words or the rule in one sentence, the issue keys, what it supersedes (then `--status superseded` on the old note's id, re-written) |
| A grant of any kind is issued (`phases/grants.md`), and again at `in_progress`, `consumed`, `revoked` or `expired` | `grant` | `grant-<grant id>` (same id each time) | Kind, surface or PR or target, issue, tier, the conditions met before GO, the current state and outcome |
| A packet is returned or accepted (`phases/retire.md` step 2–3), or the foreman writes its own (`phases/self-rotation.md` step 2) | `packet` | `packet-<slug>-<agent8>` | Accepted or returned; the failing claim or defect; what fixed it |
| The owner corrects how the foreman behaves (voice, relay wording, pause handling, asking cadence, what never to raise), or the foreman finds a defect in a packet or a safety job | `correction` | `correction-<date>-<n>` | The correction, the incident behind it, whether it is standing |
| A correction recurs, or the owner or the strategy session names a lesson | `lesson` | `lesson-<date>-<n>`, `--lessons` | The generalized lesson and the incident, no project state |

Rules: the note is written after the ledger commit that records the event, from the same facts, in one sentence or two, and carries that commit and the ledger's `foreman_epoch` (both required by `remember`); agent ids, credentials and transcript text never go in. A write is asynchronous; the foreman does not wait for it.

## Recall points (three, no others)

1. **Successor start** (`recall-start`): after preflight, the ledger and the latest status update, a successor reads the standing rulings, the conduct corrections and the playbook once, and notes in its first ledger entry that it did. A disagreement between a recalled ruling and the charter is reported to the owner as a disagreement; the charter stands.
2. **Before a grant** (`recall-grant`): in `phases/shared-surfaces.md` step 1a, before writing the grant record. One invocation, 20 seconds total; whatever came back by then is all the foreman reads, and an empty or failed recall changes nothing about the grant. Precedent informs the conditions the foreman asks for; it never substitutes for the evidence the surface's `rules` name, never authorizes, and never delays the decision past the deadline.
3. **At status** (`recall-status`): in `phases/status.md` step 5, to check that every ruling recorded since the last update appears in the update. A ruling memory has but the ledger does not is a defect in the record, named in the update, not in memory.

## Health

Preflight check 3 runs `health` and warns if the system is unreachable. The warning is told to the owner once; the ledger's `memory_health` holds `ok <time>` or `unreachable <time>`, and the next change is told again. While unreachable, remember calls are skipped and listed in the ledger log line of the event (`memory: skipped`), not retried later: the record is complete without them.
