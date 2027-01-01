---
title: "Template: milestone charter"
kind: spec
comments: none
---

# Milestone charter template

One charter per tracker milestone. It is the orchestrator's contract: what the milestone is for, what it may touch, what it must not touch, and every owner ruling that applies to it. A successor orchestrator must be able to start from this document plus the handoff packet and nothing else.

## Fill rules

| Rule | Detail |
| --- | --- |
| **Who writes** | The foreman creates it when the milestone opens. The orchestrator appends to **Standing rulings** and **Contracts** as they happen. Nobody else edits it. |
| **Where** | Traycer artifact `<artifacts_root>/charters/<milestone-slug>/index.md`. The tracker milestone's description carries the first paragraph and a link here. |
| **Rulings rule** | An owner ruling is written into section 7 **before the next dispatch**, in the owner's words, with the date and the issue it applies to. The same ruling also goes as a comment on the tracker issue. A ruling that exists only in chat does not exist. |
| **Never delete** | Rulings and contracts are appended, never rewritten. A reversed ruling gets a new dated line that supersedes the old one. |
| **Size** | Under 200 lines. If it grows past that, the milestone is too big or the rulings belong in `CLAUDE.md` hazards. |

Copy everything below this line into the new artifact and replace every `<placeholder>`.

```markdown
---
kind: spec
title: "Charter: M<N> · <milestone name>"
---

# Charter: M<N> · <milestone name>

Tracker milestone: `<milestone id>` · Opened <YYYY-MM-DD> · Foreman: <agent id or "none yet">

## 1. Goal

<One paragraph. What is true about the product when this milestone is done that is not true today. Written for the owner, not for an agent.>

## 2. Exit criteria

Each criterion names the evidence that proves it. "Issue closed" is not evidence; a merged PR plus a verified acceptance criterion is.

| # | Criterion | Evidence that proves it |
|---|---|---|
| 1 | <e.g. KEY-12 backfill complete> | <e.g. PR #… merged; coverage query on `<table>` returns ≥ N rows; post-merge verification record in the workflow state file> |
| 2 | <…> | <…> |

## 3. In scope

The tracker issues in this milestone as of opening. The live list in the tracker wins; this is the snapshot the orchestrator was briefed with.

<<key>, <key>, …>

New issues the orchestrator files go into this milestone only if they fall inside section 5. Anything else is filed, assigned to the right milestone, and reported to the foreman.

## 4. Out of scope

Things a reasonable person might assume belong here and do not. Name the milestone that owns each one.

- <e.g. Title-page UI (KEY-56) → M5>
- <…>

## 5. Owned surfaces

The orchestrator may change these without asking anyone. Another milestone may not change them without a contract (section 8).

| Kind | Surfaces |
|---|---|
| Tables | <`table_a`, `table_b`, …> |
| Functions / services | <`ingest-job`, `enrich-job`, …> |
| Cron jobs | <job names or ids> |
| Directories | <`functions/ingest-job/`, `src/lib/<area>/`, …> |
| Read-only RPCs | <RPCs this milestone owns because it is their consumer> |

## 6. Serialized shared surfaces

Any milestone may touch these, one at a time, after announcing to the foreman and getting "go". Copied from `.foreman/project.json` → `shared_surfaces` when the charter is created; the same for every charter in the project, so do not edit it per milestone.

- <shared_surfaces[].name>: <its rules, if any>

## 7. Standing owner rulings

Append-only. Newest at the bottom. Each line: date, issue, the ruling in the owner's words, and where else it is recorded.

| Date | Issue | Ruling | Also recorded |
|---|---|---|---|
| <YYYY-MM-DD> | <<key>> | "<verbatim or near-verbatim>" | <tracker comment link / CLAUDE.md section / artifact> |

Rulings inherited from `CLAUDE.md` Operational Hazards apply to every milestone and are not repeated here.

## 8. Contracts

### 8a. Provided to other milestones

What this milestone guarantees to others. Changing a provided contract requires telling the consumer through the foreman first.

| Contract | Consumer | Shape | Status | Registry entry |
|---|---|---|---|---|
| <e.g. `items.origin` is the source of truth for origin> | <M2> | <column, type, nullability, semantics> | <recorded / proposed> | <link> |

### 8b. Consumed from other milestones

What this milestone depends on and may not modify.

| Contract | Owner | What we read | Tracker relation |
|---|---|---|---|
| <e.g. `items` columns read by the embedder> | <M1> | <columns> | <<key> blocked by KEY-yyy> |

## 9. Sessions

| Role | Agent id | Custody state and evidence | Opened | Retired | Handoff packet |
|---|---|---|---|---|---|
| Orchestrator | <id> | <pending / accepted / released, evidence link> | <date> | <date or —> | <link or —> |

## 10. Retirement triggers for the current orchestrator

Any one of these starts the handoff protocol (see the handoff packet template):

- Exit criteria in section 2 all have evidence.
- The staged rule below reaches **Retire** or **Hard stop**.
- The owner says so.

Staged rule (owner, 2026-10-07):

| Stage | When | The orchestrator does |
|---|---|---|
| **Armed** | Second context reset (compaction or context-resetting seat swap), or day 7 (a context-preserving switch counts zero) | Tells the foreman. Opens no new lanes, files no new issues. Finishes what is in flight. Starts the packet draft. |
| **Retire** | Next clean point after arming; or exit criteria all have evidence; or the owner or foreman says so | Writes the packet and hands off. |
| **Hard stop** | Fourth context reset (compaction or context-resetting seat swap), or day 10 (a context-preserving switch counts zero) | Retires at once; in-flight lanes are handed over in packet section 3b. |

**Clean point:** no worker lane mid-implementation (every dispatched lane has reported back or is parked with its state recorded), no PR between approved and merged, no shared surface held, no unconsumed grant (0.3.7), no production step between backup and verification. A review round counts as in flight until its verdict is recorded.

## 11. Links

- Overlap rules and placement: `<artifacts_root>/milestone-cut`
- Workflow design: `<artifacts_root>`
- Latest handoff packet: <link or "none yet">
- Contract registry: <link or "none yet">
```
