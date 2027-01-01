# Shared-surface queue

The serialized surfaces are listed in `project.json` → `shared_surfaces`, each with its own `rules`; they are the same for every charter in the project, and the ledger's `shared_surface_queue` holds one entry per surface. Never more than one holder per surface. Read a surface's `rules` before granting it: they say what release means and any extra approval it needs (in the first project, applying a migration also needs the owner's go, and the standing preview branch has its own reset and QA rules).

**Announce.** An orchestrator messages the foreman before touching a surface: surface, issue key, what it will do, expected duration.

**Grant or hold.**

1. Read `shared_surface_queue` in the ledger and the surface's `rules`.
1a. Memory (0.3.10, adapter only): `recall-grant(surface, issue)` once; precedent informs the conditions asked for, never the decision, and never replaces the evidence the `rules` name.
2. Surface free: record `holder` (agent id), `issue` and `announced_at` in the surface's queue entry, and one **grant record** of kind `surface`, with its `operation` and `target`, in the ledger's `grants` list (`phases/grants.md`; 0.3.7, moved to one list in 0.3.12). Commit; reply "go: <surface> held by <agent8> for <issue>, grant <id>". One grant per change: a holder applying two migrations gets two grants under one hold.
3. Surface held: reply "held by <agent8> for <issue> since <time>; you are next" and append the requester to `waiting`. Do not grant.
4. A surface whose `rules` require the owner's approval (for example a production migration apply): relay the change and its summary to the owner as a card in the decisions queue (0.3.11) and grant only after the owner says go.

**Start, expiry and rotation** of every grant follow `phases/grants.md` (0.3.12).

**Release.** Each grant under the hold is closed first (`phases/grants.md` § Lifecycle). A hold is released only when no grant under it is still open (`granted` or `in_progress`). The holder reports completion with the evidence its `rules` name (for example a migration version recorded, a deploy ref, a PR number, a QA note). The foreman clears the holder and commits. The first waiter is then handled as a new request at step 1: it gets "go" only with a new grant record and its id. If the surface's rules or the owner's approval are not yet met, it gets "surface free; ask again when ready" (0.3.12). A holder silent for 24 hours gets one query with `expectReply: true`; silent 24 hours more, the foreman tells the owner and does not clear the lock on its own.

**Problems on a surface** (an expired login on a preview, a failed deploy) are reported to the foreman at once by the lane, and the foreman tells the owner in its next reply; nobody waits silently.

**Record.** Every grant and release is a ledger entry. Evidence that proves a charter exit criterion is also noted in the charter.
