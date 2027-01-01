# Grant records (0.3.12)

Every GO the foreman gives for a change or a run is one **grant record** in the ledger's top-level `grants` list, whatever its kind (owner, 2026-10-13). The record is the live state: a GO that exists only in chat or in a log line is not a grant, and an agent may not act on it. Anything that checks a GO, such as a migration runner's verifier, reads this list and applies § Start check. The check is cooperative: the ledger is a file in git, not a signed store.

## Kinds

A project uses only the kinds that its own rules (`project.json` surface `rules`, `owner_rules`) make foreman GOs. The rules decide *whether* to grant. This file decides *how the GO is recorded and checked*.

| `kind` | What it permits | Kind-specific fields (all must match at the start check) | Evidence that consumes it |
|---|---|---|---|
| `surface` | One operation on a serialized surface (`phases/shared-surfaces.md`) | `surface` (its `shared_surfaces[].name`); `operation` (what may be done: `edit-files`, `apply`, `deploy`, `schedule-change`, or a verb the surface's rules name); `target` (the canonical database, host or branch it runs against; `""` for `edit-files`); `packet_sha256` when the change is a file (a migration); `tier` when the surface's rules are tiered; `rubric_rev` (the `project.json` commit whose rules were applied). An `edit-files` grant never covers `apply`, and a grant for one target never covers another. | What the surface's `rules` name (a migration version recorded, a deploy ref, a QA note) |
| `merge` | Merging one PR at one head | `repo`, `pr`, `head_sha` (the approved head; any other head is not covered); `merge_method` when project rules fix one | The merge commit and the merged head. A matching patch-id is evidence about the result. It never permits merging a different head. |
| `prod-read` | One run of one read-only script or query against production | `target` (host or database); `script_sha256` (a digest of everything that decides what runs: script text, arguments, input values); `output_policy` when project rules constrain handling (for example "secret scan before any lane reads it") | Run time, exit code, the output digest, and the output policy confirmed |
| `heavy-slot` | One run in the machine-wide test slot | `workdir` (the checkout path), `head_sha` (the revision under test), `command` (or `script_sha256`), `host` when the project runs on more than one machine; `gate` (the load and memory reading at grant, for the record; the slot's own rule is checked again at run time) | Lock taken and released times, the holder read-back, and the result |

## The record

```yaml
grants:
  - {id, kind, holder: <full agent id>, issue, epoch, granted_at,
     expires, finish_by, state: granted|in_progress, started_at,
     <kind-specific fields above, "" when not applicable>}
```

- **`id`:** written `e<epoch>-<code>-<short>`. The `code` is `mg` for merge, `pr` for prod-read, `hs` for heavy-slot, or a short surface code (`mig`, `df`); `kind` is authoritative, not the code. For example, `e10-mg-270` or `e10-pr-631r1`. **An id is never reused in the project**, not even after its grant closes. Before issuing, search `.foreman/state.md` and `.foreman/log/` for it; if it is there, pick another `<short>`. Ids from before 0.3.12 keep their old form.
- **`expires`:** the latest start. After it, the grant cannot start. The default is 24 h for `surface` and `merge`. A `prod-read` or `heavy-slot` grant gets the window the foreman names in the GO.
- **`finish_by`:** for `prod-read` and `heavy-slot`, the time by which the run must have ended and the slot or target been released. `""` for other kinds.
- **One grant per operation or run.** Applying two migrations takes two grants, and running the same script twice takes two grants.
- **Issuing:** run the kind's rules first. Write the record. Write one compact log line (id, kind, holder prefix, issue, and the main binding: head, digest prefix or operation and target). The complete record stays in git history in the issuing ledger commit (`git log -S '<id>' -- .foreman/state.md` finds it). Commit, then reply "go: grant <id> (<kind>) for <issue>" with the binding fields. With a memory adapter, also `remember` kind `grant`, id `grant-<id>`, after the commit (`phases/memory.md`).

## Start check

Nothing is done under a grant until the foreman has acknowledged its start.

1. The holder sends "starting grant <id>" with what it is about to do: the operation and target, the head, or the script digest. For a migration, this comes after its read-only checks are quoted. For a heavy slot, it comes before the holder takes the lock.
2. The foreman checks the record. All of these must hold:
   - exactly one open record has that id;
   - `state: granted`;
   - `epoch` equals the ledger's `foreman_epoch`;
   - the current time is before `expires`;
   - `paused` is null;
   - the sender is `holder`, and the issue and every binding field match what the holder says it will do.
3. Pass: the foreman sets `state: in_progress` and `started_at`, commits, and replies "start ok <id>". Fail: it replies "start refused <id>: <the failed condition>"; an expired or other-epoch `granted` record is closed in the same commit. The holder waits for the reply and does nothing on silence.

**A verifier** (a tool that checks the ledger before it acts) uses two checks, and never the first one twice for the same grant:

- **Begin** (before its first step under this grant): the record is `in_progress` with `started_at` set; `epoch` equals the ledger's `foreman_epoch`; the current time is before `expires`; `paused` is null; and the holder and every binding field match the operation it is asked to run. A grant the verifier has already begun can never pass Begin again: a repeat is a new operation and needs a new grant.
- **Continue** (each later step of the operation it began): the record is still open and `in_progress`, with the same `id`, `holder`, binding fields and `started_at` it saw at Begin. Epoch, `expires` and `paused` are not checked again (§ Continuation). After `finish_by`, or while `paused` is set, Continue allows only the steps that reach a safe point (finish or roll back the step in hand) and report.

Either check refuses a missing record, a missing or malformed field, or any mismatch.

## Lifecycle

**Close.** The holder reports the outcome with the evidence the kind names (table above). The foreman checks it and closes the grant as `consumed`, with the evidence identifiers. A failed check closes it as `revoked`, with the reason. Every state change gets one log line and, with an adapter, the same `remember` id again. A closed record leaves the list (§ Keeping the list small).

**Expiry.** At every `status`, at each release on the same surface, and at every start check, the foreman closes every grant still `granted` past its `expires` as `expired`, commits, and tells the holder in one line. The holder asks again if it still needs the GO. An `in_progress` grant does not expire. A holder still running past `finish_by`, or silent past `expires`, gets one query with `expectReply: true`. If it stays silent another 24 hours, the foreman tells the owner and closes nothing on its own.

**Continuation.** An `in_progress` grant covers only the operation that was acknowledged at its start. That operation may finish, or stop at a safe point, across an expiry, a pause or a foreman rotation, and its outcome is recorded as usual. It never covers a new or repeated operation.

**Across a foreman rotation.** The foreman's handoff packet lists every open grant. The successor's first ledger write increments `foreman_epoch` and, in the same commit, closes every earlier-epoch grant still `granted` as `revoked` ("rotation"). It re-issues a revoked grant only after re-reading the evidence, as a new record with a new id. An `in_progress` grant stays open under § Continuation: the holder finishes or reaches a safe point and reports to the successor. An orchestrator that rotates while holding a `granted` grant lists it in its own packet, and its successor asks the foreman to confirm it before use.

**Paused.** No grant is issued and no start is acknowledged while the tree is paused (`phases/pause.md`). In-progress grants follow § Continuation.

## Keeping the list small

`grants` holds open grants only (`granted`, `in_progress`). When a grant closes (`consumed`, `revoked`, `expired`), the foreman writes its log line and removes the record in the same commit. The log line carries the id, kind, final state and evidence identifiers. That history moves to `.foreman/log/<date>.md` with the rest of the log (`trim-ledger.sh`). The issuing commit (complete record) and the closing line (outcome) together are the grant's durable record. A check that finds no open record for an id refuses: a closed or unknown grant permits nothing.

## Pre-0.3.12 ledgers

A successor whose ledger still has records under `shared_surface_queue[].grants` normalizes them in its first ledger write, the same commit as the epoch bump:

1. Each record gets `kind: surface`, `surface: <the queue entry's name>`, and `holder` copied from the queue entry as a full agent id.
2. `operation` and `target` come from the recorded scope when it states them unambiguously (for example, "files only, no apply" means `edit-files`).
3. Earlier-epoch `granted` records are revoked as in § Across a foreman rotation, from both layouts.
4. Each surviving open record is appended to the top-level `grants` list with its id, state, `started_at`, evidence and any recorded restriction unchanged. An id already present there is merged, not duplicated.
5. Each nested record that is already closed gets one log line (id, final state, evidence) before it is dropped.
6. An `in_progress` record whose holder, operation or target cannot be recovered is not revoked, because work may be running under it. The successor asks the queue entry's holder to state them, records them from the reply, and the holder finishes under § Continuation. A `granted` record with missing bindings is revoked ("reconfirm after 0.3.12").
7. The nested `grants` keys are dropped.

GOs that so far lived only in log lines are not back-filled; each gets a record when it is next issued.
