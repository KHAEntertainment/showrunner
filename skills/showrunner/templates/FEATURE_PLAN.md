---
kind: spec
title: "Template: feature plan closing section (FEATURE_PLAN.md)"
---

# Feature plan closing section template

The last section of every plan artifact a planning session produces. It turns a plan into tracker issues the foreman can place with `intake` (outline § 9a) and later audit against. The test it must pass: **the foreman can place every issue from this section alone, without reading the rest of the plan, and an orchestrator can accept or reject a done claim from the acceptance criteria alone.**

Ships as `templates/FEATURE_PLAN.md` in the Showrunner (`/dev:showrunner`; manual `/dev-showrunner`) skill. Added 2026-10-07.

## Fill rules

| Rule | Detail |
|---|---|
| **Who** | The planning session (owner plus a strategy session, `/traycer-tech-plan`, `/traycer-ticket-breakdown`). Never the foreman, never an orchestrator for work outside its own milestone. |
| **When** | After the plan is settled with the owner and before the session ends. A plan without this section is a draft, not a plan. |
| **One row per issue** | Each row is one tracker issue. If a row needs "and then", split it. An epic row is allowed only as a parent for rows below it. |
| **Acceptance criteria are evidence** | Each criterion names what a reader checks: a query and its expected result, a PR behavior a test proves, a page state. "Works correctly" is not a criterion. The foreman's audit re-reads these against the merged code. |
| **Writes, not technology** | The "Writes" column lists the tables, functions, cron jobs or directories the issue changes. The likely milestone follows from it per the overlap rules in `milestone-cut`; the foreman decides, the planner guesses. |
| **Contract needed** | Yes when the issue needs new columns, an RPC, or a library another milestone owns. The planner describes the need in one line; the foreman writes the registry entry. |
| **File, then fill the keys** | The planning session files the issues itself in the tracker (Linear `save_issue`, or `gh issue create`): title, description with the criteria and a link to this artifact, parent if any, **no milestone**. Then it fills the Key column. Rows without a key are not done. |
| **Hand off** | Tell the owner: "<N> issues filed from `<artifact>`, ready for `/dev:showrunner intake`." Then stop. The planning session does not place, schedule, or dispatch. |
| **Hazards** | Issue descriptions inherit `CLAUDE.md` Operational Hazards; do not repeat them. Do repeat any owner ruling made during planning, as a dated line in the description and as a tracker comment once filed. |

## Protocol after this section is filled

1. Planning session files the issues and fills the keys.
2. Owner runs `/dev:showrunner intake` (plugin install; `/dev-showrunner intake` on a default manual install). The foreman places each key, adds blocked-by relations, writes `proposed` registry entries where the Contract column says yes, and reports back.
3. Any row the foreman cannot place comes back to the owner as one question each; the planner is not re-opened for it.
4. Rulings made during planning that affect a live charter are appended to that charter's section 7 by the foreman at intake.

Copy everything below this line into the end of the plan artifact and replace every `<placeholder>`.

---

```markdown
## Issues to file

Plan: `<this artifact path>` · Planned <YYYY-MM-DD> by <owner + session id> · Filed <YYYY-MM-DD> · Intake: <pending / done YYYY-MM-DD>

Owner rulings made during planning (each also a tracker comment once filed):

- <YYYY-MM-DD> "<ruling, verbatim>" (applies to <row ids>)

| # | Key | Title | Parent | Acceptance criteria (what a reader checks) | Writes | Likely milestone | Blocked by | Contract needed |
|---|---|---|---|---|---|---|---|---|
| 1 | <<key> / —> | <imperative, under 80 chars> | <epic key or —> | <1. … 2. … each with the check and expected result> | <tables / functions / cron / dirs> | <M<N> (guess)> | <keys or —> | <no / yes: needs <column/RPC/library> from M<N>> |
| 2 | | | | | | | | |

Filed: <N> of <N>. Not filed because: <— / reason per row>.

Handoff line sent to the owner: "<N> issues filed from `<artifact>`, ready for `/dev:showrunner intake`."
```
