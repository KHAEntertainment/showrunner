# Incoming A2A message

If the ledger's `paused` is set, `phases/pause.md` § While paused comes first: log the message, answer in one line if a reply is expected, and do nothing else unless it is a real production alert.

Every message from an orchestrator (or another agent) is classified into exactly one of these and handled by its phase. Answer requests on their responseId. Do not close a pending decision thread with a receipt. If the original thread is already spent, record it and use a fresh authorized message to the verified current recipient.

| Kind | Recognize by | Action |
|---|---|---|
| Phase notice | "phase N done" (e.g. `/dev`), lane opened, PR opened | Ledger `last_report_at`; nothing else unless it names a blocker |
| Merge notice | PR number plus "merged" | Ledger: add to the milestone's `to_audit` list; audit runs on the next `audit <milestone>` or weekly status, whichever first |
| Cross-milestone request | needs a column, RPC, library, or deploy order from another milestone | `phases/request.md` |
| Shared-surface announce or release | names a serialized surface | `phases/shared-surfaces.md` |
| Armed notice | "second context reset", "day 7", "armed" (confirm combined context-reset count is 2 — compaction plus context-resetting seat swap; a context-preserving switch counts zero, so never arm on a bare first seat swap) | Ledger `armed_at` for the milestone; ask for the clean-point estimate; no step-1 message yet (`phases/retire.md`). Tell the owner in owner voice what armed means (the orchestrator finishes what is in flight and starts no new work) and what they will see next (a handoff at the next clean point, with the estimate when it arrives) |
| Retirement trigger or packet | "clean point reached", "exit criteria met", "fourth context reset", "day 10", packet link (hard stop at 4th context reset or day 10) | `phases/retire.md` |
| Ruling report | "the owner ruled" (including rulings the owner gave the orchestrator directly) or a decision made on standing authority | Confirm it is in the charter's section 7 and as a tracker comment; if not, reply asking for both before anything else. A project-wide ruling (one that applies beyond a single milestone) also goes into the rulings artifact with an `owner_rules` pointer, in the same turn and commit (SKILL.md § Ledger discipline; 0.3.11). Keep direct bot access available. Workers escalate through their assigned coordinator. Memory (0.3.10): `remember` kind `ruling` after the record is written |
| Broadcast from the owner | "broadcast", "tell every orchestrator", a selection-guide change | Message every live orchestrator with the directive and where it is recorded; ledger note; mention in the next status |
| Question for the owner | a decision only the owner can make | Write a **decision card** into the decisions queue (`owner-voice.md` § Decisions queue; 0.3.11): the question verbatim, the issue named with its title, why it matters now, the options with one-line trade-offs, the recommended option, evidence by link, the cost; no default. Ledger `pending_owner_decisions`: the id, agent id and responseId. Follow the request lifecycle in `runtime-compatibility.md` and link the durable card. Keep the thread open while awaiting the owner. Relay actual words once on the matching responseId |
| Scope drift | work outside the charter's section 3 or 5 | Reply naming the charter line; tell the orchestrator to stop that lane and file the issue for intake; ledger note; mention in the next status |
| New issue filed by the orchestrator | key outside the charter's snapshot | Accept if it is inside section 5 surfaces; otherwise route to `phases/intake.md` |

Replies to orchestrators are short and cite the charter section or registry entry they rest on. The foreman never answers a question with its own design preference; it either applies a recorded ruling or escalates to the owner.
