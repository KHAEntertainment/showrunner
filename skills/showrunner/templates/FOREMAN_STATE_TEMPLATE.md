---
foreman_agent_id: ""
started_at: ""
harness: ""
model: ""     # 0.3.11: with harness and profile, the seat last recorded from traycer_get_self
profile: ""
compactions: 0
seat_swaps: 0
# 0.3.11 (owner, 2026-10-13): null, or {at, reason, finish: [{item, completes_when}]} once compactions + seat_swaps reaches 2 (phases/self-rotation.md § Armed). A successor starts at null.
armed: null
# 0.3.11, provisional: null, or {to: "<harness/model>", by: owner, reason: "<owner's words>"} for an owner-planned test swap; cleared when it happens (not counted).
planned_swap: null
# 0.3.11: optional. Agent id of a strategy session that gets the successor's startup report; empty means the owner gets it in the startup reply.
strategy_contact: ""
audits_reviewed_by_owner: 0
last_status_update_at: ""
last_intake_at: ""
watchdog:
  mode: manual
  schedule_id: ""
  schedule_owner: ""
  schedule_evidence: ""   # verification, cancellation and authorized re-arm details
  interval: ""
  started: ""
  armed_on: ""
  seen: []
# Linear trackers only (0.3.6, phases/intake.md § GitHub bridge).
github_bridge:
  last_scan: ""   # UTC timestamp the last full scan started; the bridge watermark
  bridged: []   # 0.3.7: {n, key, created}
  left: []      # 0.3.7: {n, created}
# One entry per name in project.json tracker.milestones; tracker_id from the tracker's `milestones` action.
milestones:
  - id: <M1>
    tracker_id: <milestone id or number>
    charter: <artifacts_root>/charters/<slug>/index.md
    orchestrator_agent_id: ""
    # Existing role_claim values are historical only. Keep the incumbent id until verified transfer.
    pending_successor: ""
    custody_ack: ""   # acceptance and release evidence references
    opened_at: ""
    last_report_at: ""
    compactions_reported: 0
    armed_at: ""
    retirement_due: ""
    last_audit_at: ""
    to_audit: []
    archive_pending: ""   # a retired orchestrator not yet archived, with the reason (0.3.6)
# One entry per project.json shared_surfaces[].name; a surface's rules stay in project.json.
shared_surface_queue:
  - surface: <shared_surfaces[0].name>
    holder: null
    issue: null
    announced_at: null
    waiting: []
# 0.3.12: every open GO of every kind (surface, merge, prod-read, heavy-slot), one record each; closed records leave with their log line (phases/grants.md).
# {id: e<epoch>-<code>-<short> (never reused), kind, holder, issue, epoch, granted_at, expires (latest start), finish_by, state: granted|in_progress, started_at, + kind fields: surface/operation/target/packet_sha256/tier/rubric_rev | repo/pr/head_sha/merge_method | target/script_sha256/output_policy | workdir/head_sha/command/host/gate}
grants: []
pending_owner_decisions: []   # each: {id, agent, responseId, requestId, fieldId, asked_at, last_shown_at}. 0.3.11: ids only; the question, options and answer live in <artifacts_root>/decisions/index.md (owner-voice.md § Decisions queue)
owner_rules: []   # 0.3.11: project-wide standing rulings as pointers, each {id, summary}; full text in <artifacts_root>/rulings/index.md (SKILL.md § Ledger discipline)
memory_health: ""   # 0.3.10: "ok <UTC>" or "unreachable <UTC>"; told to the owner once per change
# 0.3.7: null, or {since, by: owner, reason: "<owner's words>", scope: tree}. Only the owner lifts it (phases/pause.md).
paused: null
# 0.3.7: incremented by each new foreman as its first ledger write; grants carry the epoch they were issued in (phases/grants.md § Lifecycle).
foreman_epoch: 1
---

# Foreman ledger

Sole writer: the foreman. Small on purpose (under 24 KB; SKILL.md § Ledger discipline): live state above, the newest 30 log entries below, older entries in `.foreman/log/<date>.md`. Everything substantive is in the tracker or a Traycer artifact. One dated line per event, at most 300 characters, naming where the detail lives; commit after every change. Fields added by later skill versions read as zero or empty when missing.

## Log

- <YYYY-MM-DD HH:MMZ> <event: init / opened / retired / granted / released / audit / intake / status / compaction / seat swap / ruling-check>
- Seat change line (0.3.11), one per change: `seat: <old harness/model/profile> -> <new> via <fallback notice / planned / unknown>; interrupted: <done / not done / unknown, with evidence>`
