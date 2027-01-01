# `.foreman/project.json`

One skill, many coordinator folders. Each coordinator folder (`~/foreman/<name>/`) carries `.foreman/project.json` with everything project-specific; the skill reads it and never names a project. Worked example: `examples/example.project.json`. Read a field from a script with `bash "${CLAUDE_SKILL_DIR}/scripts/project.sh" <dotted.path>`.

| Field | Required | Meaning |
|---|---|---|
| `schema` | yes | `1` |
| `name` | yes | Must equal the foreman folder's name |
| `repo.github` | yes | `owner/repo` of the app repo; the foreman reads it through `rtk gh`, never a checkout |
| `repo.default_branch` | yes | Usually `main` |
| `repo.path_patterns` | yes | Strings that identify the app repo's checkouts and worktrees on disk; preflight refuses to run inside one. The coordinator folder's own `.git` is exempt (0.3.6), so a bare repo name such as `example-app` is fine even when the coordinator folder has the same name |
| `tracker.kind` | yes | `linear` or `github`; picks `trackers/<kind>.md` |
| `tracker.project_id` | Linear | The Linear project id |
| `tracker.repo` | GitHub | `owner/repo` holding the issues and milestones (often the same as `repo.github`) |
| `tracker.milestones` | yes | Expected milestone names in order, e.g. `["M1", "M2"]`; preflight check 7 compares |
| `tracker.launch_label` | no | Label marking launch-blocking issues; empty means no launch section in status |
| `tracker.status_label` | GitHub | Label of the standing "Foreman status" issue |
| `traycer.epic_id` | yes | Traycer epic holding charters, packets and the registry |
| `traycer.artifacts_root` | yes | Artifact directory under the epic, e.g. `orchestration-workflow-foreman`; holds `charters/`, `handoffs/`, `contract-registry/`, `milestone-cut/`, and (0.3.11) `decisions/` and `rulings/` |
| `memory.system` | yes | `none` (default), `hindsight`, or `other` (see below); `claude-mem` is retired (0.3.8) and read as `none` with a warning |
| `memory.url`, `memory.bank`, `memory.lessons_bank` | hindsight | The memory host, this project's bank (`foreman-<name>`) and the shared lessons bank (`foreman-lessons`); `memory/hindsight.md` |
| `memory.note` | no | For `other`: which system, and how foreman notes are kept out of the app project's memory |
| `orchestrator.harnessId`, `.model` | yes | Default orchestrator seat; the agent selection guide may override per dispatch |
| `orchestrator.workflow` | yes | What orchestrators run, e.g. `/dev`; the brief's invocation line uses it |
| `owner_voice` | no | Voice file for owner-facing text; default `owner-voice.md` in the skill |
| `shared_surfaces[]` | yes | `{ name, rules }` per serialized surface; the ledger queue and charter section 6 are generated from it |
| `evidence_rules[]` | no | Free text the audit applies on top of the general rules |
| `hazards_summary` | no | One paragraph pasted into every orchestrator brief |
| `brief_rules[]` | no | Extra project rules pasted into every orchestrator brief (e.g. a preview gate) |
| `owner_only[]` | no | Topics the foreman never raises |

## Memory: the foreman runs without claude-mem (owner, 2026-10-09; 0.3.8)

The dual claude-mem worker (0.3.0–0.3.7: `~/.claude-mem-foreman`, port 37801, mode `code--foreman`) was retired on 2026-10-09: cloud sync mirrored every project into it and its vector store consumed the machine. The foreman's memory is its record: the ledger, charters, handoff packets and tracker comments. Everything it rules or orders reaches an orchestrator in writing.

- `none` (default): `$FOREMAN_HOME` must be excluded from claude-mem (`CLAUDE_MEM_EXCLUDED_PROJECTS` in `~/.claude-mem/settings.json`, a comma-separated glob list: `**` any path, `*` one segment, `?` one character; `~/foreman/**` covers every foreman folder). Preflight check 3 warns if the effective value (environment first, then settings) does not match the folder. The skill never edits that file; the owner or housekeeping does.
- `hindsight` (0.3.10): the adapter in `memory/hindsight.md`, used through the five actions in `memory/README.md` at the moments in `phases/memory.md`: explicit writes, three recall points, never a capture hook. `memory.url` and `memory.bank` are needed for the adapter to do anything (missing: preflight check 3 warns and memory is off; never a FAIL); `memory.lessons_bank` defaults to `foreman-lessons`. The bank is created by importing `memory/hindsight-project-bank.json` (`init` does it). Credential `HINDSIGHT_API_KEY` comes from the environment by name. Advisory only: the ledger wins on conflict, and preflight check 3's `health` warns, never blocks.
- `other`: a memory system with no adapter yet. `memory.note` names it; the memory actions are skipped.
- `claude-mem`: retired. Preflight reads it as `none` and warns once; change the field.
- **Optional adapter or service failures warn.** An unverified or incorrect native role route blocks dispatch. Follow `runtime-compatibility.md` § Read-only route evidence before launching any agent. Preflight checks 0, 1, 2 and 8 still block.
