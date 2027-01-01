# Goal Run — bounded execution over a frozen Issue set

---

Enter this file only from the Phase 0 **Goal Run** row: the user explicitly approved a goal, and its plan, PRD, Issue or milestone resolves to a nonempty fixed set of qualified Issues (`OWNER/REPO#N`). One loop owns the run. Each frozen Issue still goes through its own normal path, and Phase 3.5 runs per risk tier, exactly as the Phase 0 router says.

## Runtime requirement

This procedure calls `${CLAUDE_SKILL_DIR}/scripts/goal_run.py`. If the installed runtime has no `goal_run.py`, stop: tell the user this Dev install cannot run goal runs, and offer the ordinary Phase 0 rows instead. Never imitate the module by hand.

`goal_run.py` is pure. It reads no clock, writes no file, and grants no authority. The lead supplies every time (`now`, `approval_time`, `next_wake_at`) as strict UTC ISO 8601 (`Z` or `+00:00`), persists every result, and enforces who may decide what. Call it from the resolved `execution.skill_dir`:

```bash
rtk proxy python3 - <<'PY'
import sys
sys.path.insert(0, "<execution.skill_dir>/scripts")  # substitute the resolved path
import goal_run
# build inputs from the ledger, call the function, print the Result fields
PY
```

Every call returns a `Result` with `outcome`, `reason`, `value` and `detail`. `ok` only means "not `invalid`" and is never permission.

- **Calls whose success outcome is `accept`** (`arm`, `normalize_entry`, `apply_policy`, `guard_frozen_scope`, `account_dispatch`, `extend_limit`, `classify_input`, `classify_question`, `make_handback`): proceed only when `may_proceed` is true.
- **`evaluate_limits` gates continuation by its own outcomes:** `complete` means continue; `incomplete` means stop the affected scope and report the limit named by `reason`; `invalid` (for example a malformed `approval_time`) stops the run. Its `may_proceed` is always false, so read `outcome`.
- **`parse_turn_end_marker`** returns `accept` only for a matching `WAKE`; `claim_requires_gv` and `protected_stop` are handled as step 4 says.

## Ledger fields this phase writes

The lead is the sole writer of `.agent/dev-state.md`. This phase writes the `goal_run` block and the existing top-level `next_action`. The first six bullets are `goal_run` fields (documented in `${CLAUDE_SKILL_DIR}/templates/DEV_STATE_TEMPLATE.md`, Goal run record schema); `completion_results` (the seventh bullet) is a top-level ledger key:

- the frozen scope: every key of `Assignment.to_dict()` (`run`, `mode`, `repo`, `fixed_issues`, `source`, `approval_revision`, `lead`, `plan_ref`, `coordinator`, `charter_revision`, `contract_refs`);
- `approval_time`, `next_wake_at`, `paused`;
- `policy`: the `BoundsPolicy` fields (`run_time_hours`, `dispatch_cap_per_issue`, `gv_retries`, `spend_cap`);
- `counters`: the `RunCounters` fields (`dispatch_counts`, `dispatch_request_ids`, `request_issues`, `spend`) plus the ledger-only `usage_measured` and `gv_retries_used`;
- the grant and gate records (step 7): `grant`, `merge_ledger`, `gate_evidence` and `delegated_records`, each `null` until used;
- `context_resets` (the lifecycle clock count, see Lifecycle clocks) and the five recovery records `obligations`, `custody`, `event_ledger`, `recovery_receipts` and `unknown_effects` (see Recovery and resume). Each of the six is optional: absent or `null` is valid;
- the top-level `completion_results`: the completion verifier results the lead records (step 4). It is optional until the first result is recorded.

When the goal has more than one fixed Issue, the lead also writes the top-level `parent_acceptance` record (schema: `${CLAUDE_SKILL_DIR}/templates/DEV_STATE_TEMPLATE.md`, "Parent acceptance is a separate record"); GV reports `missing_parent_acceptance` without it and cannot complete the goal.

Two rules govern that record and the pull request records beside it, only for a goal with more than one fixed Issue; a goal with one fixed Issue and the ordinary workflow keep their existing rules unchanged.

**Parent.** Every pull request record's `parent_ref` names the goal's one parent — the same qualified value, `OWNER/REPO#N`, on every record — and `parent_acceptance.parent` equals that value. The parent is an existing Issue the owner names when approving the goal; if the owner names none, the lead stops and asks (ruling-goal-parent-2026-11-24).

**One criteria revision.** Such a goal has one criteria revision, `parent_acceptance.criteria_ref`, and every pull request record's `criteria_ref` equals it. It is the `sha256:` digest of the approved acceptance text of all the goal's fixed Issues, in frozen order, as one text. Every criterion id in `criteria_ids` is prefixed with its Issue number — `12-AC-1` for Issue #12 — and qualified by that revision (`12-AC-1@<prefix of the digest>`), and ids are unique across the goal (ruling-goal-criteria-revision-2026-11-24).

After every write, run `rtk proxy python3 "${CLAUDE_SKILL_DIR}/scripts/dev_state.py" --validate .agent/dev-state.md`. A failure names the field (`goal_run.<field>: <reason>`); repair the ledger before any further step.

## 1. Arm

1. Build the entry from the approved goal: `repo`, `run`, `mode` (`standalone` or `managed`), `lead`, `plan_ref`, `source` (`path@revision`), `approval_revision`, and `fixed_issues`. Managed mode adds `coordinator`, `charter_revision` and `contract_refs` — bound to the Showrunner coordinator (`/dev:showrunner`, internal `.foreman/state.md` and `foreman_*` ledger keys retained until `#243`), its milestone charter revision, and its contract registry refs; Showrunner reads `goal_run.context_resets` from Dev's ledger without Dev copying Showrunner's clock, and managed-mode Issue closure and reopening belong to Showrunner's audit phase (Dev still records post-merge verification evidence in `.agent/dev-state.md` for that audit). For a milestone entry, pass the Issue list resolved once at approval as `resolved_issues`; a milestone query is never a moving target.
2. Call `arm(entry, resolved_issues, deliverable_type, project_policy, goal, coordinator)`. `project_policy` is the run-bounds defaults from `PROJECT_CONTEXT.md` (omit for the D3 defaults), `goal` is the owner's narrowing at approval, and `coordinator` is a managed coordinator's tightening. `arm` runs `normalize_entry` and `apply_policy` itself.
3. On outcome `invalid`, do not start. Report the `reason` code to the user and stop. Refusal codes include `empty_issue_set`, `cross_repo_issue`, `bare_ambiguous_issue_id`, `duplicate_issue`, `non_pr_goal`, `managed_missing_bindings`, `approval_revision_mismatch`, `source_revision_missing`, `source_revision_mismatch`, `machine_specific_path`, `missing_resolved_issues`, `goal_widening`, `coordinator_loosening`, `coordinator_in_standalone` and `invalid_policy_value`.
4. On `accept`, `value` is an `ArmedRun`. In one ledger write, record `assignment.to_dict()`, `policy`, `approval_time`, `next_wake_at: null`, `paused: false`, and the initial counters: empty `dispatch_counts`, `dispatch_request_ids` and `request_issues`; `usage_measured: true` only when the harness reports usage, with `spend` as a number, otherwise `usage_measured: false` and `spend: unknown`; `gv_retries_used: 0`.
5. If `spend_cap` is set and usage is not measured, the approval message tells the user the cap cannot be enforced (D3).

## 2. Frozen scope and mode guard

The Issue set and the mode are frozen at arming. Before acting on anything that would change either, call `guard_frozen_scope(scope, mode, fixed_issues)` with the frozen `Assignment` or `ArmedRun` as `scope`. On `invalid` (`managed_to_standalone`, `standalone_to_managed`, `mode_change`, `scope_growth`), refuse the change and keep the frozen scope. A request outside the frozen set becomes a handback (step 6); it never grows `fixed_issues` and never silently downgrades the mode.

Each frozen Issue then follows its full normal Phase 0 row, in the order recorded at arming, including Phase 1.5 where that row has it, under the existing approved-plan and no-reask rules (the lead never re-asks a locked decision). A goal run skips no phase that an Issue's row requires: Phase 3.5 runs per risk tier, then Phase 4 and Phase 5.

## 3. Bounds (D3)

Rebuild a `RunCounters` from `counters` (each `dispatch_request_ids` list back to a set) before each call, and write the counters back after it.

1. **Every dispatch.** Before starting any agent for an Issue (worker, QA, reviewer, fix worker or substitute), call `account_dispatch(counters, issue, request_id)` with the backend's request or response id. A repeated `request_id` counts once. `request_id_conflict` is `invalid`: stop and report.
2. **Every dispatch and step boundary.** Call `evaluate_limits(policy, counters, approval_time, now, dependencies)`. `dependencies` maps an Issue to the Issues it depends on. This outcome, not `ok` or `may_proceed`, decides whether the next dispatch or step may start:
   - `complete`: continue.
   - `invalid`: stop the run and repair the input it names; start nothing.
   - `incomplete`: a limit is reached, named by `reason` (`run_time_exceeded`, `spend_cap_exceeded`, `dispatch_cap_exceeded`). Follow D3. Finish or roll back the step in hand to a safe point. Start no new work and make no merges for the affected scope: the whole run, or for `dispatch_cap_exceeded` only the `incomplete_issues` (the `continue_issues` go on). Save the counters, and report the run or Issue as incomplete, naming the limit.
   - Unknown `spend` never stops a run. Run time and dispatches bound it instead, and the report says so (`spend_cap_enforceable` is false).
3. **Extensions.** Only the owner extends a limit. Apply the owner's new value with `extend_limit(policy, field, new_value)`, write the returned policy, and leave `counters` untouched. A compaction, wake, restart or lead change never renews a limit or resets a counter.

Existing limits stay in force alongside D3: fix batches per defect episode, external review waits and rate-limit retries, and the local heavy-run rule.

## 4. Turn end

The last nonempty line of a turn may carry one marker: `HARD-STOP: H<1-5> — <reason>`, `WAKE: <UTC time> — <action>` or `GOAL-COMPLETE: <source>` (an em dash before the argument). Parse it with `parse_turn_end_marker(text, expected_source, next_wake_at, next_action, paused, now)`, passing the persisted `next_wake_at`, top-level `next_action` and `paused`, and the frozen `source` as `expected_source`.

- `claim_requires_gv`: a completion **claim**, never proof. Nothing is complete because of it. Run the completion verifier (**Completion verification** below). Only its `verified` result is goal success.
- `protected_stop`: escalate to the user immediately with the `detail` level and reason. H1–H4 are protected stops: "proceed unless stopped" never applies to them. H5 is an unrecoverable failure after the finite permitted retries: report the run incomplete and do not retry.
- `accept`: a `WAKE` that matches the persisted `next_wake_at` and `next_action`. Continue with that action. A wake renews nothing and creates no scheduling capability the harness lacks.
- `invalid` (`no_marker`, `marker_not_last`, `multiple_markers`, `malformed_marker`, `wrong_source`, `wake_mismatch`, `wake_during_pause`, `wake_time_not_utc`): the marker verifies nothing and schedules nothing. Record the reason, mark nothing complete, and continue only under the existing gates.

Sleep only after persisting both `next_wake_at` and `next_action`. A pause is recorded as `paused: true`; a wake never overrides it.

### Completion verification

The lead, and only the lead, runs the verifier. No worker, QA or reviewer lane runs it for the lead. Run it at each of these three triggers:

- a `GOAL-COMPLETE` claim (`claim_requires_gv`);
- a resume or recovery of a run that had claimed completion or recorded a result;
- immediately before reporting completion.

It is read-only: it never merges, closes, reopens or writes.

```bash
rtk proxy python3 "${CLAUDE_SKILL_DIR}/scripts/verify_goal_completion.py" --ledger .agent/dev-state.md --purpose final --marker "<last line of the turn>" --approved-revision "<approval_revision>" --invoker-role lead --invoker-id "<lead id>" --invoker-harness "<harness>"
```

Pass `--marker` only when there is a marker; at a resume or before reporting, leave it out. Add `--supersedes <result_id>` once for each earlier result of the same run and purpose. The printed record then carries `supersedes`; never edit it by hand. Read the exit code:

- **0, `verified`:** the only goal success. Record it, then report completion.
- **1, `not_complete`:** never success, and not the end of the run. Read the reason codes, dispatch fixes within the run's bounds (step 3), then run the verifier again at the next trigger.
- **3, `inconclusive`:** never success. The verifier already retries each read itself; the lead never loops it. The lead reports the claim as `inconclusive`, naming the failed read or reason, and stops claiming completion.
- **2** (usage, internal or arming error): never success. It prints an error or an arming rejection, not a completion result, so never record exit 2 output. Repair the cause it names.
- **4, `evidence_ready`:** only from `--purpose readiness`, and never a final result. A readiness run reports whether evidence is ready; it never completes a goal.
- any other exit code, or a crash, is a failure: never success, and never recorded.

After a fix, run the verifier again only at one of these three triggers. A renewed `GOAL-COMPLETE` claim counts. A stored result is never reused across a state change.

Closing Issues follows the run's normal duties, never the verifier. In a managed run, the foreman's audit closes merged Issues that stay open. In a standalone run, the Phase 4 post-merge closure and verification steps apply.

The lead alone records each result that exit 0, 1 or 3 printed (or, for readiness, exit 4, 1 or 3). The verifier prints JSON, and the ledger refuses flow syntax, so do not paste the printed text. Write the record as a block YAML entry of the top-level `completion_results`, with `producer.recorded_by: lead`. Convert the representation only: keep every field and value exactly as printed, adding, dropping or editing nothing, and copy the `outcome`, the reason codes and the criteria lines verbatim. Write each string literally between double quotes with no escapes, because the ledger reader decodes none. Every value must be written so that it reads back identically. A value that cannot be written that way (for example one containing a line break) is not recorded: do not record it; report it. Then run `rtk proxy python3 "${CLAUDE_SKILL_DIR}/scripts/dev_state.py" --validate .agent/dev-state.md`, and read the entry back and compare it with the printed record. A validator failure or any difference means the result is not recorded: repair the entry before any further step.

A goal's criteria never use a `human` evaluator in v2.2: there is no GitHub `/accept` and no owner account. The verifier returns `evaluator_unsupported` for such a criterion, and it never verifies. The owner signs off in chat, outside the verifier.

## 5. Inputs and questions

At every step boundary, check for user messages. A user message can stop or revise pending work; acknowledge it before continuing.

Classify each correlated input with `classify_input(payload)`, which needs an explicit `kind` (`context`, `work` or `question`):

- `context_only`: context for the run. A context-only input cannot add an Issue or change acceptance; `context_only_scope_change` is `invalid`, so ask the user.
- `authorized_work`: still passes `guard_frozen_scope` before it is acted on.
- `lead_resolvable` (an `engineering` question): the lead decides and records the gate, decision, reasoning, evidence pointer and reversal path (D7.2 control record).
- `user_owned` (`product`, `scope`, `acceptance`, or any missing or unknown kind; `classify_question` fails closed to the user): ask the user one question at a time, with a recommendation. Work that depends on it waits; independent work continues.

## 6. Handback

Return an out-of-scope request to the lead with `make_handback(request_ref, reason)`. The record carries `reference`, `reason` and `disposition` (`pending` until the lead disposes of it). A handback never grows `fixed_issues` and never escalates to the owner on its own.

## 7. Merges and gate disposition (D2, D7.2)

Merges stay protected. The only exception is a D2 bounded grant: the lead fills it in and shows it in the approval message, the owner's approval with their words is the authority, and it is recorded in `grant`. `${CLAUDE_SKILL_DIR}/scripts/goal_authority.py` checks it for each merge. Phase 4 **Merge Order** (Goal runs: bounded merge grant) is the procedure; in short:

1. **Before any merge:** `check_gates` on the PR's current head, recorded in `gate_evidence`, then `decide_merge(grant, ledger, request, now, gates, mode)`. Only `accept` merges without per-push confirmation, bound to the head. `confirm_each` falls back to per-push confirmation; `blocked` and `invalid` stop that merge. With no grant, every merge uses per-push confirmation. APPROVE alone never merges.
2. **After a merge:** `record_merge`, written to `merge_ledger`. A post-merge failure: `record_post_merge_failure` halts every remaining automatic merge until `clear_halt` with a triage ref. A user stop: `revoke_grant`, recorded before the next merge. A restart or compaction of the same run keeps the grant (`carry_grant`); it never renews.
3. **Gate disposition:** every gate keeps its disposition in the gate inventory (`GATE_INVENTORY`, `dispose_gate`). The lead decides only the gates D7.2 delegates (technical ASK and COMMENT dispositions, external-review re-requests), each with a control record in `delegated_records` checked by `validate_delegated_record`. "Proceed unless stopped" (`proceed_unless_stopped`) applies only to delegated gates; it refuses a protected gate (`invalid` / `protected_gate`), and the lead asks the user. Product questions, external-review bypass, unknown reviewer identities and every other protected gate stay with the user. A gate whose value depends on an unresolved owner decision is never delegated.

## Lifecycle clocks

This section states the owner's settled D7.1 (SDP l.518–533) as procedure. It enforces nothing by itself and grants no authority.

**Counting rule.** One count per completed context-reset transition. A compaction counts once. A harness, model or provider change counts once only when it resets context; its summary or restart notice adds nothing. A change that preserves context counts zero. Uncertain evidence stays `unknown`, never 0. Increment `context_resets.count` only when `account_event` returns `counted_once` and `counted: true`. A duplicate notice of one compaction also returns `counted_once`, but with `counted: false` and `duplicate: true`, so it adds nothing.

**Managed mode.** The run follows Foreman's orchestrator clock: prepare, retire at a clean point, hard stop. Foreman owns those values; Dev does not copy or override them. Dev records its own reset count in the ledger under `context_resets`, where Foreman reads it. The ledger holds no Foreman clock value.

**Standalone mode.** There is no mandatory clock. The lead records each count in the ledger under `context_resets`, reports the total in its status and final reports, and at the second count tells the user once that the owner's rule recommends preparing a handover; it then continues unless the user says otherwise. No count stops a standalone run by itself. The two-compaction rule means prepare to hand over, never a hard stop.

**The two idle timers stay separate.** #112 archives a Dev inventory agent after 60 minutes idle with no open request; the lead does it at its turn boundary on the report of `scripts/inventory_reconcile.py` (report-only), by § 7.3 of `reply-contract.md`, tested in `tests/test_inventory_reconcile.py`, and nothing here acts on it. Foreman's timer closes out a finished lane after 4 hours. They mean different things, neither replaces the other, and they share only the inventory observation. Neither acts on agents its owner did not spawn.

The D3 `run_time_hours` bound and the `WAKE` / `next_wake_at` marker are Dev's own bounds and scheduling. They are not Foreman's clock.

## Where the existing Dev gates govern

A goal run grants no release, credential or other Tier C authority, and no merge authority beyond a D2 bounded grant checked by `decide_merge` (step 7). Delegation never renews an exhausted budget. For the following, existing Dev gates govern:

- **Recovery and resume** after a restart, compaction or lead change: see **Recovery and resume** below.
- **GV:** completion stays a claim until the verifier returns `verified` (**Completion verification**, step 4); the existing gates still govern each frozen Issue.

## Recovery and resume

On a restart, compaction or lead change in a goal run, before any action:

1. **Restate owed replies first.** List every owed reply from the ledger's `obligations.owed_replies` before admitting recovery or acting on anything else.
2. Build a `RecoveryInput` from the ledger and call `admit_recovery` once. It runs one ordered evaluator: it recovers the checkpoint, classifies the handoff note with `classify_note` (a stale note never overrides a pause), counts the event once with `account_event`, and preserves the obligations with `preserve_obligations` (a duplicate event or lead handoff keeps the original request, responsible party, evidence and consumed allowances unchanged). A failure names its step and no later step runs. Accounting, note classification and obligation preservation are internal stages of that one call — never re-account the same delivery.
3. Persist what `admit_recovery` returned: the recovery receipt (into `recovery_receipts`) and the updated `EventLedger` it returned (into `event_ledger`). Nothing is renewed: counters persist and grants follow the existing `carry_grant` step (step 7).
4. `reconcile_unknown_effect` inspects the destination before any repeat; an unresolved outcome stays `unknown` and blocks its dependents, and is never replayed.
5. `reuse_evidence` with `pending_ci=True` never treats pending CI as a local-fallback trigger.
6. Write the recovery records (`obligations`, `custody`, `event_ledger`, `recovery_receipts`, `unknown_effects`) back to the ledger and re-run `${CLAUDE_SKILL_DIR}/scripts/dev_state.py --validate`.

Two automatic fix batches, then lead diagnosis, remain the bound; recovery grants no extra retry allowance and never resets the defect episode.
