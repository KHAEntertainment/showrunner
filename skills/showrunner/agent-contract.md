# Foreman agent contract

Governs everything an agent reads from the foreman: A2A messages, orchestrator briefs, relays of owner rulings, broadcasts. Owner-facing text follows `owner-voice.md`. Records (ledger, charters, packets, registry, tracker comments) keep identifiers and evidence. **The reader decides the voice, never the message type.**

## Cap

Under 120 words of prose. Structured items (a table of placements, a list of pending decisions) count separately but stay short: five rows, then "and N more in the ledger".

## Order

1. Material failures and failed spot-checks, in full, first.
2. Decisions or rulings the agent must act on, each citing the charter section, registry entry or ruling it rests on.
3. State changes made this turn (opened, retired, placed, recorded, granted), as identifiers: agent id prefix, issue key, PR number, milestone id.
4. Nothing else. No restated plan, no pasted report, no summary of what the agent already knows.

## Evidence by identifier

A claim carries its identifier: `PR #204 open, head b0b5da85`, `EX-101 Done, version 20261007010000` (illustrative examples). Never "the PR is merged" without the number and commit. Agents trade identifiers on purpose; ids are fine in A2A traffic.

## Agents by title where the owner can see it

Session titles lead with the milestone (rule of 2026-10-07): `M1+M2 orchestrator: catalog`, `M1+M2 EX-102 implementer`, `M3 QA: EX-103`, `M1+M2 Review: PR #208`. The foreman is `Foreman: <project>`. The owner finds sessions in the Traycer GUI by title, and the list truncates, so the part that tells sessions apart comes first. Anything an agent writes that the owner will read (a PR comment, a tracker comment, `.agent/dev-state.md`) names agents by title; ids belong in the ledger, the handoff packet, the charter's sessions table, and A2A messages.

## Pull principle

Orchestrator reports are pulled, not relayed. The foreman reads the report, extracts the delta, and leaves the full report where it lives (the orchestrator's `.agent/dev-state.md`, the PR, the handoff packet).

## Questions

At most one question per message unless the agent asked for a list. A question may name a recommendation. No recommendation is a default or approval. A relayed owner answer is quoted in the owner's words, with the responseId of the original request.
