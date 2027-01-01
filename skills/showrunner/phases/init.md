# init — set up Showrunner for a new project

Two entry modes share this phase (routed by `bash "${CLAUDE_SKILL_DIR}/scripts/preflight.sh" --probe`):

- **First-run bootstrap** (`app_checkout` or `uninitialized`): invoked directly from a project checkout or uninitialized folder under Traycer 2.0. Setup confirms configuration, verifies pre-turn isolation, creates the separate coordinator home, launches and rebinds one `Showrunner: <name>` bot before turn 1, replies with a clickable link, and delivers a short setup-only readiness check.
- **Existing coordinator home** (`init_pending`, or manual fallback after pre-turn isolation cannot be verified): runs inside an already-created coordinator folder. Preflight is expected to fail check 0 (`TODO` fields) and check 8 (no ledger) until this phase finishes; those two failures are the only ones `init` may proceed past.

## First-run bootstrap (from an app checkout or uninitialized folder)

1. **Non-Traycer / standalone check.** If `traycer_get_self` or Traycer bot/agent tools are absent, decline cleanly in owner voice (the multi-orchestrator Showrunner coordinator requires Traycer; standalone `/dev` is the working path), write nothing to `.dev.json`, leave standalone `/dev` operational, and stop.
2. **Candidate identity & idempotent discovery (read-only).**
   - Resolve candidate project slug (`name`), repo (`owner/repo`), default branch, and Traycer task (`epic_id`).
   - Resolve the configurable coordinator home root: `${SHOWRUNNER_ROOT:-$HOME/showrunner}` (never hardcode a user home directory path).
   - Check **both** `<default-root>/<name>` (`~/showrunner/<name>`) AND legacy `~/foreman/<name>` (plus any owner-specified root or `$FOREMAN_HOME`), inspecting any `.foreman/project.json`, `.foreman/state.md`, and recorded `foreman_agent_id`.
   - Cross-check `traycer_list_agents(detail="full")`:
     - **One verified matching home + live/idle coordinator bot** (`Showrunner: <name>` or legacy `Foreman: <name>`): link idempotently by replying in the original project chat (`traycer_reply`, `reading: "must_read"`) with the existing coordinator's title and clickable Traycer link, leaving the project chat intact. Create **zero** duplicate bots and do **not** advance `foreman_epoch`.
     - **Multiple candidate homes, mismatched `repo.github`, missing/ambiguous `foreman_agent_id`, or uncertain ownership:** stop closed and ask the owner with `traycer_request_input` (`<=4` fields). Never guess or spawn a second writer.
3. **Pre-turn isolation gate (before creating folders or bots).** Follow `runtime-compatibility.md` § Read-only route evidence and § First-run coordinator bootstrap:
   - Confirm the target host supports creating an idle bot (`traycer_create_bot`) and rebinding its workspace (`traycer_configure_agent` with `routing: "hold"`) before any native client process, hooks, or MCP bind.
   - Verify effective memory routing for the target coordinator home (`memory.system: "none"` by default unless an approved scoped profile is explicitly selected; never guess a bank or mutate global memory config).
   - If any guarantee cannot be verified, **stop closed with zero bot leak**, state the exact missing guarantee in owner voice, and give the one-step manual launch fallback:
     `bash "${CLAUDE_SKILL_DIR}/scripts/init-project.sh" <name> --root <root>` followed by opening a new Traycer chat with that folder as its only workspace and running `/dev:showrunner init`.
4. **Setup confirmation card (`traycer_request_input`, `<=4` fields per card).**
   - Present the proposed coordinator home path, project/tracker identity, orchestrator seat and workflow (from the active selection guide or explicit owner choice — never hardcoded `claude`/`opus`), and `memory.system` (`none` by default).
   - Wait for the explicit owner answer; a recommendation never counts as approval, and pending means wait.
5. **Create the coordinator home.** Run:
   `bash "${CLAUDE_SKILL_DIR}/scripts/init-project.sh" <name> --root <root> --memory <none|hindsight|other> --orchestrator-harness <harness> --orchestrator-model <model> --orchestrator-workflow <workflow>`
   (For `hindsight`, pass the URL via `--memory-url-stdin` or `FOREMAN_MEMORY_URL`; never pass URLs or credentials on `argv`.) The script preserves `.foreman/` directory compatibility during `#243`'s alias window, uses `git -c commit.gpgsign=false` so initial commits succeed on GPG-signing hosts, and removes any partially created directory on failure.
6. **Create, rebind, verify, then brief one coordinator bot.**
   - Call `traycer_create_bot` **once** with title `Showrunner: <name>` and a bounded description.
   - Read `traycer_list_agents(detail="full")` and verify **idle status and 0 turns**.
   - Call `traycer_configure_agent` **once** with `routing: "hold"`, sole project workspace set to the created coordinator home, and all explicit `harnessId`, `model`, `profile`, `reasoningEffort`, `permissionMode`, and current `serviceTier` / `fastMode` settings preserved as applicable.
   - Re-read `traycer_list_agents(detail="full")` and confirm exact workspace, bot kind, task, host, seat, and `routing: "hold"` **before** sending the startup brief. Any mismatch blocks briefing immediately (zero active coordinator writer leak).
   - Send the setup receipt and Turn-1 readiness brief to the new coordinator bot.
7. **Reply in the original project chat.** Call `traycer_reply` (`reading: "must_read"`) with the new coordinator bot's title (`Showrunner: <name>`) and clickable Traycer chat link, leaving the project chat intact.

### Coordinator Turn-1 verification & short readiness check

Inside the newly created `Showrunner: <name>` coordinator bot, on turn 1:

1. **Boundary verification:** compare actual `pwd -P`, active workspaces (allowing Traycer's `~/.traycer` host-support co-mount on Antigravity), loaded skill path, and exposed memory state against the setup receipt. Any mismatch blocks immediately with **zero writes** and reports the mismatch via `traycer_reply` (`reading: "must_read"`).
2. **Short setup-only readiness check:** deliver **one** concise message (`traycer_reply`, `reading: "must_read"`) from setup facts only:
   - Project name
   - Any setup blocker (or `none`)
   - One suggested next step (optionally noting that an Architect session can help structure larger multi-milestone hierarchies when applicable — never as a dependency)
   Then wait.
3. **Strict startup prohibition:** first run must finish with **zero** backlog scans, **zero** dashboard generation, **zero** tracker issue/comment writes (defer standing GitHub status-issue creation until the first authorized `status` or explicit tracker-init step), **zero** armed timers, and **zero** orchestrator launches.

## Existing coordinator home (`init_pending` or manual fallback)

1. **Identity.** `traycer_get_self` (id, harness). Read `.foreman/project.json` and `PROJECT_CONFIG.md`.
2. **Confirm the six groups below.** Use `owner-voice.md` and the request lifecycle in `runtime-compatibility.md`. Record confirmed values once. Skip questions already explicitly settled by the owner.
   1. The app repo (`owner/repo`), its default branch, and the folder names its checkouts and worktrees use on this machine.
   2. The tracker: Linear (project id) or GitHub (repo); the milestone names in order; the launch label, if any. Delete the skeleton's field for the tracker not chosen (`tracker.repo` for Linear, `tracker.project_id` for GitHub).
   3. The Traycer epic for charters, packets and the contract registry, and the artifacts folder name (default `orchestration-workflow-foreman`).
   4. The serialized shared surfaces for this stack (files or operations only one agent may touch at a time), each with any rules. Suggest from the repo's `CLAUDE.md` or `AGENTS.md` (read through `rtk gh`, never a checkout).
   5. Evidence rules and the hazards paragraph for orchestrator briefs (the repo's operational hazards section is the usual source), any extra brief rules, and topics the coordinator must never raise.
   6. What orchestrators run (`/dev` or another workflow) and their default seat (from the active selection guide or explicit owner choice); memory system if it changed.

   **Pre-filled config.** Present current values and ask whether to keep or change them. Use at most four fields per request. If the epic or artifacts folder is unresolved, settle group 3 first. Record its durable question in `$FOREMAN_HOME/.foreman/init-decisions.md` before asking and keep the request and field IDs there. Once the destination is confirmed, merge that entry and its answer into the setup decisions queue by decision ID without duplicating it. Use the confirmed queue for remaining questions and their request and field IDs. Reuse it at step 6.
   **Pending means wait.** Stop before dependent steps, including 2a, until every required group is settled. An asynchronous return, elapsed time or dismissal grants no permission. Resume on the answer event without polling or duplicating prompts. Only on refusal or tool unavailability use one linked `init-config-confirm` entry for unresolved fields. Reconcile uncertain delivery first. Preserve prefilled values as proposals only. Do not guess a TODO or treat withdrawal as acceptance.
2a. **Memory (0.3.8, 0.3.10).** `memory.system` is `none`, `hindsight` or `other`; `claude-mem` is set to `none` and the owner told why in one line. If `.claude/settings.json` in this folder still carries `CLAUDE_MEM_DATA_DIR`, `CLAUDE_MEM_WORKER_PORT` or `CLAUDE_MEM_MODE` (a folder made before 0.3.8), remove those three keys and commit. If preflight check 3 warns, record the legacy exclusion warning; do not recreate a retired memory provider or change host settings to silence it. **Adapter (0.3.10):** if `memory.system` is `hindsight`, run `bash "${CLAUDE_SKILL_DIR}/scripts/memory-hindsight.sh" import-bank --dry-run`, then without `--dry-run` (it creates the project bank if missing and is idempotent); the lessons bank exists once per host, so run `bank-exists --lessons`: exit 0 means it exists (do nothing); exit 1 with "missing" means run `import-bank --lessons --dry-run` and then `import-bank --lessons`; exit 2 ("could not tell") means skip it and WARN. A failure here is a WARN, not a stop.
3. **Validate.** Run preflight. Check 0 must pass; fix and ask again until it does. Check 7: run the tracker's `milestones` action (`trackers/<kind>.md`) and compare with `tracker.milestones`. An expected milestone missing from the tracker is written as a card in the decisions queue (create or rename it in the tracker, or change the list; 0.3.11) and blocks until resolved; extra tracker milestones are only noted. The coordinator never creates milestones.
4. **Ledger.** Create `.foreman/state.md` from `templates/FOREMAN_STATE_TEMPLATE.md`: `foreman_agent_id`, `started_at`, `harness`, `model`, `profile` (0.3.11); `strategy_contact` only if the owner names a strategy session; one `milestones` entry per name with its tracker id from step 3; one `shared_surface_queue` entry per `shared_surfaces[].name`. Commit.
5. **Tracker setup.** GitHub only (only when explicitly completing tracker-init or on the first authorized `status`, never during the first-run setup-only readiness check): create the standing "Showrunner status" issue (existing "Foreman status" issues stay intact during `#243`'s alias window) with `tracker.status_label` (create the label if missing, after telling the owner). Linear needs nothing.
6. **Artifacts.** Under `<traycer epic>/artifacts/<artifacts_root>/`, create `contract-registry/index.md` (empty index table) if missing, and (0.3.11) `decisions/index.md` and `rulings/index.md`, each with spec frontmatter (`kind: spec`, title "Decisions queue: <name>" / "Standing rulings: <name>") and an empty body, if missing. Charters, packets and the milestone cut come later.
7. **Scheduling.** Record manual intake by default. Only arm an explicitly approved, supported backend after the ownership and duplicate checks in `runtime-compatibility.md` § Watchdog. Report the actual mode.
8. **Reply in owner voice.** First line: "Showrunner is set up for <name>." Then what works now (status, intake), what does not yet (no milestone is open: each needs a charter written with the owner; optionally note that an Architect session can help structure larger multi-milestone hierarchies, never as a dependency), and one next action: "Run `/dev:showrunner intake` to place the tracker's unplaced issues, or open the first milestone's charter."

`init` never opens a milestone, never writes a charter alone, and never files issues (the GitHub bridge runs at the first `intake`, not here).
