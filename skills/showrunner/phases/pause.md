# pause and resume (owner, 2026-10-09; 0.3.7)

A pause is a ledger state, not a mood. It exists because on 2026-10-09 a foreman resumed its whole tree overnight after a host restart. A monitor woke it, it saw the host was back, and the relayed pause order had wrongly carried an "after the restart, resume" condition. It then repeated one pending decision in 67 replies while the owner slept.

## Who can pause and resume

- **Pause:** the owner, directly or through a relay that quotes the owner's words.
- **Resume:** only the owner. A message from the owner in this chat that says resume, or a relay that quotes the owner's own words saying resume.
- **Nothing else lifts a pause:** the host coming back, a cron firing, a shell relaunching, a monitor's output, an orchestrator's report, a timer, a load drop, an "after X, resume" condition. If a relayed pause adds a resume condition that is not in the owner's quoted words, ignore the condition.

## `pause`

1. Write `paused: {since: <UTC>, by: owner, reason: "<the owner's words>", scope: tree}` to the ledger frontmatter. Commit.
2. Record every owned work-producing schedule in the ledger before cancellation, including its id, owner, cadence, approval and re-arm instructions. Cancel each and verify its absence per `runtime-compatibility.md` § Watchdog. Keep uncertain cancellations pending and report them. Manual mode has nothing to cancel.
3. Record each work shell’s id, purpose, restart command and log path. Stop it without deleting logs and verify the result. Keep observation-only production safety monitors running. Report unresolved stops.
4. Tell each live orchestrator in one line, quoting the owner: hold every lane, start nothing new, let an in-flight run finish or stop it at a safe point, record the pause point in its workflow state, and resume only on the owner's words relayed by the foreman.
5. Reply to the owner once: paused, what is still running and why, anything that could not pause.

## While paused (checked first on every turn, whatever woke the foreman)

- **Allowed:**
  - Read incoming reports and log them in the ledger, committing at most once an hour.
  - Answer an agent in one line: "Paused by the owner since <time>. Hold."
  - Keep receiving reports from production-safety monitors.
  - Rotate when due (`rotate`): the handoff packet, the rotation notice and the successor's preflight are record-keeping, not work. The successor stays paused.
  - An explicit owner command while paused: `status` and `audit` run read-only and reply once (no cards; pending decisions wait); `open`, `retire`, `request` and `intake` are refused in one line ("Paused since <time>; say resume and I run it") unless the same message says resume.
- **Not allowed:** grants or GO of any surface or slot, dispatches, merges, applies, deploys, test-slot handovers, status posts, intake placements, review runs, and re-asking the owner anything.
- **One exception, a real production alert** (a failed job, data at risk, an outage): tell the owner once, plainly, with what was seen. Act on it only as far as an existing safety rule already requires of the holder.
- A ruling received while paused is acknowledged in one line. It is recorded and applied first at resume, unless the owner says to apply it now.

## `resume`

1. Clear `paused`. Commit.
2. Record and apply any rulings received while paused, in the order received.
3. Restart the shells recorded at pause once, only if still authorized and confirmed stopped. Re-arm only previously approved, supported schedules after confirming cancellation and checking for duplicates. Otherwise retain manual intake. Tell the owner in one line about any preflight warnings logged while paused, plus any failed or withheld restart. Honor rotation and grant limits.
4. Tell each orchestrator "resume", quoting the owner. Then continue in ledger order.
