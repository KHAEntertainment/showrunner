---
title: "Template: orchestrator handoff packet"
kind: spec
comments: none
---

# Orchestrator handoff packet template

Written by an orchestrator when a retirement trigger fires, read by the foreman and then by the successor. The test it must pass: **a successor who reads only the charter and this packet can restate the next action and every owed reply in its first message, without asking anyone.**

The shape is lifted from session handoffs that already worked in the first project. The additions are the mandatory evidence column, the owed-replies list, and the acknowledgement step.

## Fill rules

| Rule | Detail |
| --- | --- |
| **When** (staged rule, 2026-10-07) | **Armed** at the second context reset (compaction or context-resetting seat swap; a context-preserving switch counts zero) or day 7: tell the foreman, open no new lanes, file no new issues, finish what is in flight, start this packet as a draft. **Retire** at the next clean point after arming, when exit criteria all have evidence, or when the owner or foreman says so: finish the packet and hand off. **Hard stop** at the fourth context reset (compaction or context-resetting seat swap) or day 10: write and hand off at once, in-flight lanes in 3b. A clean point means no lane mid-implementation, no PR between approved and merged, no shared surface held, no unconsumed grant (0.3.7), no production step between backup and verification; a review round is in flight until its verdict is recorded. |
| **Where** | `<artifacts_root>/handoffs/<milestone-slug>-<agent-id-prefix>/index.md`. Link it from the charter's section 9. |
| **Evidence, not memory** | Every "done" claim in section 2 carries a PR number, commit, tracker state, or query result that the successor can re-check. A claim without evidence goes in section 3 as "in play", not in section 2. |
| **Rulings flushed first** | Before writing section 5, confirm every ruling received this session is already in the charter's section 7 and as a tracker comment. Section 5 is a copy for convenience, not the record. |
| **Verbatim** | Pending owner questions and owed replies are quoted, not paraphrased. |
| **Workers and jobs** | Record each open worker’s actual parent, reporting path, outstanding threads and dependencies in §3b. List shells, log paths, schedules and restart or cancellation details in §3g. Keep any required relay reachable. |
| **Freeze** | No further execution. Answer verification requests, close owned jobs safely, acknowledge release and forward only specifically agreed reports. |

## Protocol around the packet

1. Orchestrator writes the packet and sends the foreman an A2A message with `expectReply: true` containing the link.
2. Foreman reads it and **spot-checks two claims** from section 2 against evidence (one PR state, one tracker or database state). A failed spot-check sends the packet back.
3. The coordinator prepares a pending milestone bot per `phases/open-milestone.md` steps 2–7. Send charter, packet, registry and workflow references for readback only.
4. The successor restates identity, folder, next action, §3a replies and the two latest applicable charter rulings, then ends its turn. The coordinator verifies the readback.
5. Request and receive explicit outgoing release, verify owned shell and schedule closeout and confirm worker reporting continuity. If a parent remains necessary, record a verified report-only relay and keep its archive pending. An unverified route blocks transfer.
6. Record and verify a single accepted owner in ledger and charter before sending explicit custody acceptance. Hold execution without separate authority. No grant is transferred by this acknowledgement.
7. Confirm archival only after all relay dependencies end and closeout is verified. Record failures and outstanding dependencies in §7. The coordinator’s own replacement follows `phases/self-rotation.md`, including owner-only startup and archival.

Copy everything below this line into the new artifact and replace every `<placeholder>`.

```markdown
---
kind: spec
title: "Handoff: M<N> <milestone short name> · agent <id prefix> · <YYYY-MM-DD>"
---

# Handoff: M<N> <milestone short name>

Agent `<full id>` · Responsibility "<charter role>" · Opened <date> · Armed <date or —> because: <second context reset (compaction or context-resetting seat swap) / day 7 / —> · Retiring <date> because: <clean point after arming / exit criteria / hard stop: fourth context reset or day 10 / owner / foreman>

**Read first:** [charter](<relative link>). This packet assumes it.

## 1. Goal, in one line

<What this session was for, as the charter states it, plus any narrowing the owner applied during the session.>

## 2. Done and verified

Only claims with evidence the successor can re-check. Anything else belongs in section 3.

| Claim | Evidence | Verified how |
|---|---|---|
| <<key> merged> | <PR #, merge commit, tracker status Done> | <post-merge verification record in the workflow state file (`.agent/dev-state.md` for /dev) dated …> |
| <e.g. migration applied to production> | <evidence the project's evidence_rules accept, e.g. a recorded migration version> | <query run on … returned …> |
| <…> | <…> | <…> |

## 3. In play

### 3a. Owed replies

Messages someone is waiting on. Quote the ask.

| Who | Response id | What they asked (verbatim) | Due |
|---|---|---|---|
| <agent id / owner> | <id or —> | "<…>" | <now / after X> |

If none: **Replies owed: none.**

### 3b. Open lanes

| Lane | Agent id | Issue | Worktree | Branch | State | Last report-back |
|---|---|---|---|---|---|---|
| <worker / QA / reviewer> | <id> | <<key>> | <path> | <branch> | <active / blocked / pr_created / review> | <complete / pending / incomplete + cause> |

For each lane also record the actual parent, last verified report path and time, response threads, and any relay or replacement still needed.

### 3c. Open PRs

| PR | Issue | Head | QA | Internal review | External review | Merge rule |
|---|---|---|---|---|---|---|
| <#> | <<key>> | <sha> | <pass / pending> | <approve / request changes / pending> | <state> | <"DO NOT MERGE until …" or "mergeable"> |

### 3d. Pending owner decisions

Quote the question as last put to the owner.

- "<…>" (asked <date>, on <issue>)

### 3e. Shared-surface state

- Migrations in flight: <none / version … announced to foreman on …>
- Function deploy pending: <none / ref …>
- Cron changes pending: <none / …>
- Grants not yet consumed (0.3.7; every kind from 0.3.12): <none / grant id, kind, issue, state>. A foreman packet lists every open record in the ledger's `grants`; an orchestrator packet lists the ones it holds.

### 3f. Scratch and worktrees

- Session scratchpad: `<path>`
- Worktrees this session created: <list with clean/dirty state>
- Uncommitted work: <none / path + what it is>

### 3g. Running processes

Shells and servers this session owns (`traycer_list_shells`). All are stopped before archiving, never deleted: the logs stay as the record. The successor restarts what it needs.

| Shell id | What it is for | Restart command | Log path | Needed by successor |
|---|---|---|---|---|
| <id> | <dev server / watcher / monitor> | `<command>` | <log directory from `traycer_list_shells`> | <yes / no> |

If none: **Shells: none.**

Owned schedules: <id, owner, cadence, purpose, stop method, cancellation evidence, approved restart conditions or none>. State manual mode explicitly. Unknown cancellation blocks archival.

## 4. Tried and ruled out

Things the successor would otherwise try again. One line each, with why.

- <…>

## 5. Standing rulings received this session

Copied from the charter's section 7 for convenience. The charter and the tracker comments are the record.

| Date | Issue | Ruling |
|---|---|---|
| <…> | <…> | "<…>" |

## 6. Next steps, in order

Numbered. The first one is what the successor does before anything else.

1. <…>
2. <…>

## 7. Successor acknowledgement

Filled in by the foreman after the successor's first reply.

- Successor agent: <id>
- Restated next action: <matches / mismatch: …>
- Restated owed replies: <matches / mismatch: …>
- Spot-checks: <claim → result>, <claim → result>
- Workers, actual parents and verified reporting paths, including relay dependencies and unresolved threads: <details or none>
- Shells stopped (kept, not deleted), with log paths: <ids and paths, or none>
- Release acknowledgement, verification time, recorded owner and ledger revision, acceptance delivery and schedule cancellation evidence: <details or pending>
- Predecessor archive: <confirmed date or pending reason and dependencies>
```
