# Memory actions

The foreman's memory is its record: the ledger, charters, handoff packets and tracker comments. An external memory system is **advisory** on top of that, reached through five actions. Phases name the actions, never a system's tools or endpoints. `.foreman/project.json` → `memory.system` picks the mapping file: `none` (every action is a no-op, nothing is called), `hindsight` (`hindsight.md`), or `other` (no adapter; `memory.note` says what the project uses and the actions are skipped). Read only that one file.

| Action | What it does | Used by |
|---|---|---|
| `remember(kind, id, date, epoch, commit, source, text, …)` | Write one curated note: `kind` is `ruling`, `grant`, `packet`, `correction` or `lesson`; `id` is stable so a later write about the same record replaces it; `epoch` and the ledger `commit` that recorded the event are required | `phases/memory.md` § Remember moments |
| `recall-start` | What a successor reads once after preflight: the standing rulings, how the owner wants the foreman to behave, the cross-project playbook | `phases/self-rotation.md` (successor) |
| `recall-grant(surface, issue)` | Precedent before a grant: earlier grants on this surface, returned packets and recurring defects | `phases/shared-surfaces.md` step 2 |
| `recall-status(since)` | Rulings recorded or superseded since the last status update, as a check on the update's "rulings" section | `phases/status.md` step 5 |
| `health` | Is the system reachable; warn-only | preflight check 3 |

Rules that hold for every system:

- **The ledger wins.** A recalled fact that disagrees with the ledger is reported as a disagreement, never acted on. Current state (pending decisions, held surfaces, pause) is never read from memory.
- **Precedent is not permission.** A recalled grant or decision never authorizes a new change.
- **Never blocks.** A failed or slow call is one WARN to the owner (ledger `memory_health`, at most once per session until it changes) and the phase continues. Writes are asynchronous. Each recall action is one script invocation with one total deadline of 20 seconds across all its HTTP calls; past it, the phase goes on with what came back. A missing `memory.url` or `memory.bank` is a WARN at preflight, never a FAIL.
- **Curated notes only.** The foreman writes one short note per event at the moments in `phases/memory.md`, never transcripts, never agent ids, never credentials.
- **One bank per project, plus `foreman-lessons`.** Nothing from an app repo, an orchestrator or an implementer is written to either.
