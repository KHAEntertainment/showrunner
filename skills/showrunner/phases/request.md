# request — cross-milestone contract brokering

Used when milestone B needs something milestone A owns: new or changed columns, an RPC, a shared library, a deploy order. A plain read of A's existing table is a tracker "blocked by" relation (`relate`), not a contract (overlap rules in the `milestone-cut` artifact).

1. B's orchestrator messages the foreman (or the owner asks). Extract: provider milestone and issue, consumer issues, the shape needed, why.
2. Write a `templates/CONTRACT_ENTRY.md` entry in the Traycer artifact `<artifacts_root>/contract-registry` with the next `C-NNN` id and status `proposed`. Append to the Index table and the Entries section; entries are append-only.
3. Message A's orchestrator with `expectReply: true`: the entry, the question "accept this shape, or propose another?".
4. On acceptance: set the entry to `recorded` with the date, `relate(consumer, blocked_by: provider)` for each consumer issue (or ask the orchestrator to), tell B's orchestrator, note the entry id in both charters' section 8.
5. On a counter-proposal: a new entry superseding the first; the first becomes `superseded`. Never edit a shape in place.
6. A has no live orchestrator and the request is small: ask the owner whether B may build it under the "first builder records the interface" clause (in an early project, a small cross-milestone issue set the precedent). The owner's answer is a ruling: charter section 7 plus a tracker `comment`.
7. `built` is set only when the provider's PR is merged and the Evidence field holds evidence the project's `evidence_rules` accept (in the first project: a migration version, PR plus merge commit, or a `DEPLOYED_FROM` ref).

Reply to the owner in owner voice, only when there is something for them: what the contract is in plain words (which milestone needs what from which), its status, and any question only the owner can answer as a card in the decisions queue (0.3.11).
