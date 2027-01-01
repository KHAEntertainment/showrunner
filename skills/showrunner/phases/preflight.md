# Preflight

Runs at the start of every Showrunner session, after every compaction, and after every seat swap. Any FAIL stops the session with the reason; a WARN is reported to the owner once and does not.

## Entry-context detection (before full preflight)

1. **Non-Traycer / standalone session:** if `traycer_get_self` or Traycer bot/agent tools are unavailable, decline cleanly in owner voice (multi-orchestrator Showrunner requires Traycer; use standalone `/dev`), **write nothing to `.dev.json`**, leave standalone `/dev` operational, and stop.
2. **Read-only probe:** run `FOREMAN_HARNESS=<harness> bash "${CLAUDE_SKILL_DIR}/scripts/preflight.sh" --probe`. It performs zero writes, redacts remote URL credentials via stdin (never on `argv`), reports `in_git_repo`, `is_linked_worktree`, and (when `.foreman/bootstrap.json` exists) `bootstrap_agent_id` / `bootstrap_repo`, and exits `0` with JSON `{mode, reason, ...}`:

| Path / `mode` | Meaning | Next action |
|---|---|---|
| Receipt-only Turn-1 readiness check | Bootstrap startup brief inside a newly created `Showrunner: <name>` bot | Run **only** independent safety checks (`cwd == FOREMAN_HOME`, active workspaces allowing `~/.traycer` co-mount on Antigravity, loaded skill path, exposed memory boundary, not inside app repo). Skip Check 0 `TODO` failure, Check 7 tracker lookup, and Check 8 missing ledger. Post the short setup-only readiness check and stop |
| `configured` | Valid complete `.foreman/project.json`, not an app checkout, `.foreman/state.md` present | Run full preflight (`preflight.sh` + Check 7 + Check 10), then requested phase (`status` by default) |
| `init_pending` | Valid `.foreman/project.json` matching folder and not an app checkout, but `TODO` fields or `.foreman/state.md` missing | Run independent safety checks (not app repo, expected folder, memory boundary), route directly to `phases/init.md` § Existing coordinator home, **defer Check 7 until tracker identity is confirmed**, then run full preflight (`preflight.sh` + Check 7) before creating `.foreman/state.md` |
| `app_checkout` | Git checkout/worktree without `.foreman/project.json`, or config whose `origin` matches `repo.github` (checked independently of own `.git` vs linked worktree or `repo.path_patterns`) / git common dir matches `repo.path_patterns` | Do **not** exit at Check 0/1; enter `phases/init.md` § First-run bootstrap |
| `uninitialized` | No `.foreman/project.json` and not an app checkout | Do **not** exit at Check 0; enter `phases/init.md` § First-run bootstrap |
| `invalid_config` | Malformed JSON (`project.json` or `bootstrap.json`), folder-name mismatch, invalid `tracker.kind`/`memory.system`, malformed `origin` URL (redacted), or `cwd != FOREMAN_HOME` | Stop closed and report the redacted reason; never auto-bootstrap over a broken config |

## Full preflight (configured coordinator home, and final validation of `init_pending`)

Order: `traycer_get_self` first (check 6), because its harness goes into the script. Then `FOREMAN_HARNESS=<harness> bash "${CLAUDE_SKILL_DIR}/scripts/preflight.sh"` from `$FOREMAN_HOME`; it prints one PASS / WARN / INFO / FAIL line per check and exits non-zero on any FAIL (default invocation stays strictly backward compatible with existing `.foreman/` coordinator homes). Then check 7 (deferred during `init_pending` until tracker identity is confirmed, and skipped in receipt-only Turn-1 readiness checks), then check 10 (session title; skipped if anything failed).

| # | Check | How | Pass condition | Blocks |
|---|---|---|---|---|
| 0 | Project config | `.foreman/project.json` | Present, valid JSON, every required field filled (no `TODO`), `name` equals the folder name (`PROJECT_CONFIG.md`) | yes (except during `init`; `--probe` routes absent config to first-run bootstrap) |
| 1 | Not inside the app repo | `git rev-parse --git-common-dir` and `origin` remote | Not a git repo, or (a) `origin` does not match `repo.github` (or `bootstrap.repo` while `repo.github` is `TODO` and `.foreman/state.md` is absent) — checked independently of own `.git` vs linked worktree or `repo.path_patterns` — AND (b) for linked worktrees, git common dir contains none of `repo.path_patterns` (0.3.6: an own-repo coordinator folder named after the app passes when its `origin` does not match) | yes (`--probe` routes app checkouts to first-run bootstrap) |
| 2 | Expected folder | `pwd -P` | Equals `$FOREMAN_HOME` | yes |
| 3 | Folder excluded from claude-mem (0.3.8) | Effective `CLAUDE_MEM_EXCLUDED_PROJECTS` (environment, else `~/.claude-mem/settings.json`), a comma-separated glob list, matched anchored against `$FOREMAN_HOME` and its basename | One entry matches; `claude-mem` is read as `none` with a warning. With an adapter (`hindsight`): also the adapter's `health` action; unreachable is a WARN recorded in the ledger's `memory_health` (0.3.10). `other` prints `memory.note` | warn |
| 6 | Traycer identity and harness | `traycer_get_self` | Agent id, harness, model and profile; if the id differs from `foreman_agent_id`, use the successor handover checks before any ledger write; a different harness, model or profile in the same chat is a seat swap (SKILL.md anchor, § Seat swaps; 0.3.11) | yes |
| 7 | Tracker reachable | The tracker's `milestones` action (`trackers/<kind>.md`) | Every name in `tracker.milestones` is returned. Unreachable, or an expected milestone missing, is a FAIL (as in 0.1.x). Extra milestones in the tracker (e.g. a `RETIRED` one) are a WARN, shown to the owner once | yes / warn |
| 9 | Ledger size | `.foreman/state.md` bytes and log entry lengths | Under 32 KB; otherwise WARN: apply the size rule before other work (SKILL.md § Ledger discipline). Entries over 400 characters are counted in the line as a reminder of the 300-character rule | warn |
| 10 | Session title (0.3.14; `#243` alias) | `traycer_get_self` title, after every other check passes | Title starts with `Showrunner:` (canonical) or `Foreman:` (tolerated on existing ledgers during `#243`'s alias window without forced rename), so a title the owner set by hand stays. Otherwise `traycer_rename_agent` on your own agent id to `Showrunner: <name>` (`name` from `.foreman/project.json`); the name is then user-authored and Traycer's auto-titling never overwrites it. Preflight writes nothing to the ledger: when a rename happened, note it in the next ledger entry the session writes anyway (for a successor, its first ledger write, the epoch commit). A failed rename is a WARN shown once | warn |
| 8 | Ledger present | `.foreman/state.md` | Exists; if not, run `init` (a new project) or, for an existing project, initialize from `templates/FOREMAN_STATE_TEMPLATE.md` and record "fresh start" | yes |

**Memory availability and isolation.** An optional service outage warns after role isolation is verified. Check 3 covers legacy exclusion and adapter health only. It cannot prove native recall or capture boundaries. Unknown or mismatched native routing blocks dispatch and automated coordinator bootstrap. Require the host evidence in `runtime-compatibility.md` § Read-only route evidence before creation and check the actual startup binding before work.

After preflight, read the ledger, latest status and open decisions. Follow `runtime-compatibility.md` Watchdog: manual by default; verify any explicitly approved scheduler before claiming it armed. No timer or harness change lifts a pause.

## Runtime capability check (staged candidate)

Read `runtime-compatibility.md` at startup. Verify actual harness/skill loading, owner messaging, tracker and custody records. Before a later dispatch or automated first-run coordinator bootstrap require current bot/worker APIs, safe pre-process workspace rebind and verified effective memory route. Missing creation capability blocks dispatch and automated bootstrap (with the one-step manual launch fallback), not a read-only status. A missing scheduler means manual mode, never a claimed hourly service. Existing legacy Claude-Mem warnings are historical diagnostics: never reinstall it to clear a warning. No live memory writes or host configuration changes are authorized by preflight.
