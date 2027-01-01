# intake — place milestone-less issues

Planning happens outside the foreman. A planning session saves its plan as a Traycer artifact ending with the `templates/FEATURE_PLAN.md` section, files the issues itself with **no milestone**, and tells the owner the plan is ready. The empty milestone is the signal that intake owes a placement. The foreman never writes issues from a plan: whoever holds the design context writes the acceptance criteria the foreman later audits. Tracker actions as in `trackers/README.md`.

1. `list_issues(none)`, open states, summary fields. Keep the list in the reply, not in context. On a Linear tracker, run the GitHub bridge (below) first, so bridged issues are placed in the same pass.
2. For each issue, place it by **what it writes**, per the overlap rules in the `milestone-cut` artifact: tables belong to their writer, read-only RPCs to their consumer, an LLM in the loop does not make it "AI". `place(key, milestone)`, changing nothing else.
3. `relate(key, blocked_by)` for each provider issue the plan names. If the issue needs new columns, an RPC, or a library another milestone owns, run `phases/request.md` to write a `proposed` registry entry.
4. The milestone has a live orchestrator: append the key to the charter's section 3 and `traycer_send_message` the orchestrator one line (no `expectReply`): "Intake: <key> added to your section 3, <one-line summary>, priority <P>". No live orchestrator: the issue waits in the milestone backlog; nothing else happens.
5. The issue fits no milestone: propose a new milestone to the owner as a card in the decisions queue (name, owned surfaces, dependencies; `owner-voice.md` § Decisions queue, 0.3.11). A new milestone's charter is written with the owner and opened only when its dependencies land. The foreman never creates a milestone on its own.
6. Owner rulings recorded in the plan's closing section that touch a live charter: append to that charter's section 7, dated, and confirm the tracker comment exists (`comment` if not).
7. Ledger: `last_intake_at`, keys placed, scope changes made. Commit.

Reply in owner voice: first line says what, if anything, the owner must decide; placed issues as key, title and milestone (with the milestone's title), one line each, five then "and N more"; contracts proposed in one line; each unplaced issue written as a card in the decisions queue and named in the reply by id, plain question and link (0.3.11).

## GitHub bridge (Linear trackers only; owner, 2026-10-08; 0.3.6)

`/dev` files GitHub issues as its working record while the work starts from Linear. Linear's GitHub Issues sync stays **off** (it would duplicate every issue); only PR linking is on. The foreman is the only bridge, and it bridges only what matters:

1. `rtk gh issue list --repo <repo.github> --state open --search "created:>=<github_bridge.last_scan>" --limit 100 --json number,title,body,labels,createdAt`, where `last_scan` is a UTC timestamp (`2026-10-08T18:00:00+00:00`, the form GitHub search accepts), not a date. The first run looks back to the project's `init` date. Drop every issue already in `github_bridge.bridged` or `left`: it was handled by an earlier scan.
2. For each GitHub issue, look for a **Linear parent**: a Linear key in its title, body or labels, or a Linear issue whose description or attachments link this GitHub issue.
3. **Has a parent:** it is a sub-issue or triage item of that Linear issue. File nothing; `comment(<parent>, "GitHub #<n> (<title>) is tracked under this issue")` once, unless the parent already links or mentions it (description, attachments, or an earlier comment). Record `#n → <parent>` in `bridged` either way.
4. **No parent, and new or major:** `file_issue` with title `<area>: <what>`, a body of one plain paragraph plus the GitHub link, and the GitHub labels that exist in Linear; then place it as in step 2 above. New or major means new scope, a user-facing bug, a production or data-integrity fault, or more than one PR of work.
5. **No parent, minor** (a follow-up nit, a test flake, a doc typo inside work a live orchestrator owns): file nothing; tell that orchestrator in one line, list it in the reply as "left on GitHub", and record `#n` in `left`. A key already in `left` was dropped in step 1, so the orchestrator hears about it once.
6. Ledger: `github_bridge: { last_scan: <UTC time this scan started>, bridged: [{n, key, created}], left: [{n, created}] }`, where `created` is the GitHub issue's `createdAt` (0.3.7). Append to `bridged` and `left`; drop entries whose `created` is more than 7 days before `last_scan`, which the watermark already excludes.

The quiet watchdog runs steps 1–2 only and reports candidates in its one reply; it never files, comments, or advances `last_scan`.

Scheduling is the milestone, not a date. The orchestrator orders work inside its milestone; the owner sets priority and decides which milestones are open.

## Watchdog: `intake --quiet` (added 2026-10-07)

Quiet intake is manual by default in this candidate. Use `runtime-compatibility.md` Watchdog for an explicitly approved scheduler, including capability, ownership, cancellation and restart checks. This phase never installs a background service or assumes a harness provides Claude scheduling.

**Paused or read-only.** Follow `phases/pause.md` first. A stale scheduled wake does no intake or settlement. Never advance the seen set while paused or on incomplete reads. A manual status call returns to its caller for one report.

Each quiet run does exactly this, nothing more:

0. **Decisions pickup (0.3.11).** If `pending_owner_decisions` is not empty, re-read the decisions queue and pick up any entry the owner answered (SKILL.md anchor). This is the interval half of the pickup; limit writes to decision handling, request settlement and `watchdog.seen`. Check prior delivery before relaying an answer. Defer paused decisions until an authorized resume.
1. `list_issues(none)`, open states, summary fields only. On a Linear tracker, also bridge steps 1–2 (above); unbridged GitHub issues count as new keys (`gh#<n>`).
2. Compare the set of keys with `watchdog.seen` in the ledger.
3. **Unchanged:** update nothing beyond step 0. Standalone quiet runs stay silent. When invoked by status, return to status and finish its report.
4. **Changed:** write the new set to `watchdog.seen`, commit, and include the delta in the calling status report or, for a standalone run, send one owner reply. Include each new issue with key, title and one plain line of what it is, and where it would go (milestone and its title) with the reason in a clause. When every placement is obvious, end with "Say yes and I run intake." Only an issue whose placement is genuinely unclear gets a card in the decisions queue (0.3.11), named in the reply by id and link. Removed keys (placed elsewhere or closed) are listed in one clause, not asked about.
5. **Never place, relate, or widen a charter from a quiet run.** Placement happens only on an explicit `intake` from the owner or the strategy session.

If any tracker read fails, keep the last good seen set and watermark. A manual check, including one called by status, reports the failure immediately and marks counts unknown. Only a verified scheduled run may defer the warning until three consecutive failures. Never invent a next tick in manual mode.
