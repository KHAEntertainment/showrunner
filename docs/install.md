# Installation

Every way to install, update, and invoke `/dev`. For the short version, see the
[Quick start](../README.md#quick-start) in the README.

## Requirements

- Claude Code. Agent Teams are required only for Claude-native *parallel* topology.
- Git and an authenticated GitHub CLI (`gh`)
- [RTK](https://github.com/rtk-ai/rtk) — `brew install rtk`, or see the RTK README for other platforms
- Python 3 (used by the Skill at runtime, and by the manual installer's preflight validation)
- **Optional** Traycer CLI/Host for managed multi-harness execution; Traycer children use the Chat/GUI surface in v1. Without it, the skill runs Claude-native with no loss of core workflow.
- **Optional** [Graft](https://github.com/trailhq/Graft) (`@nanonets/graft@0.18.0`) for pinned code-graph evidence at gates; accessed via `rtk proxy graft` per [`skills/dev/graft.md`](../skills/dev/graft.md). Not installed by the Skill; each developer runs `graft init` locally if desired. Without it, gates record `graph_evidence: unavailable` and fall back to manual tracing — no loss of core workflow.
- Agent Teams run in-process and do not require tmux or iTerm

## Plugin install (recommended)

```bash
claude plugin marketplace add KHAEntertainment/marketplace
claude plugin install dev@kha-marketplace
```

Restart Claude Code, then invoke:

```text
/dev [optional project or feature description]
```

Plain `/dev` needs Claude Code 2.1.265 or later. The plugin also answers to its
full name, `/dev:dev`: use that on older Claude Code versions, or when
another `/dev` command is installed, for example a manual install (see
[Running both at once](#running-both-at-once)).

That is the whole plugin install. To update the plugin later:

```bash
claude plugin marketplace update kha-marketplace   # refresh the catalog
claude plugin update dev@kha-marketplace     # update the installed plugin
```

Both steps are needed — refreshing the catalog does not update an installed
plugin. Restart Claude Code afterwards to apply the update.

All of these commands are also available inside a session as `/plugin …`.

> The `dev` entry belongs in the central KHA Entertainment catalog,
> [`KHAEntertainment/marketplace`](https://github.com/KHAEntertainment/marketplace)
> (catalog name `kha-marketplace`), next to the other KHA plugins. The entry
> pins a release tag, so the plugin resolves only from a tagged release and
> moves forward when the entry is bumped after a release. See
> [Releasing](RELEASING.md) for how a release is cut and published.

No SSH key is required — the marketplace entry fetches over HTTPS.

### Migrate to the dev suite

The plugin ID changed. Updating the old plugin alone leaves it on the old
release. Keep the same scope throughout (add `--scope project` or
`--scope local` to the plugin commands if that was your original scope).

1. Run `claude plugin list --json` and record the `enabled` value for
   `dev-skill@kha-marketplace`.
2. Refresh the catalog and install the new ID. If installation fails, keep the
   old copy and check whether the catalog has published the new name.

   ```bash
   claude plugin marketplace update kha-marketplace
   claude plugin install dev@kha-marketplace
   ```

3. If the old copy was disabled, run `claude plugin disable dev@kha-marketplace`.
4. Run `claude plugin uninstall dev-skill@kha-marketplace`. Keep the
   `kha-marketplace` catalog. Until you remove the old copy both plugins can
   supply `/dev`.
5. Run `claude plugin list --json` again. Check for one `dev@kha-marketplace`
   entry with the original enabled state and no remaining `dev-skill` copy.
   Restart Claude Code. When enabled, try `/dev`, `/dev:readme-authoring`
   (formerly `/dev-skill:readme`), and `/dev:showrunner` (owner-intent alias
   `/showrunner`).

**Legacy catalog through v2.1.1.** If your old ID is
`dev-skill@khaentertainment-dev-skill`, use that ID in steps 1 and 4.
If needed, run `claude plugin marketplace add KHAEntertainment/marketplace`
before step 2. After uninstalling the old ID, remove only its retired catalog
with `claude plugin marketplace remove khaentertainment-dev-skill`.

Need an air-gapped machine, an isolated evaluation target, or a lead on Codex,
OpenCode, or Antigravity? See [Manual installation](#manual-installation).

## Invocation

Type it yourself at any time:

```text
/dev [optional project or feature description]
```

On Claude Code older than 2.1.265, a plugin install needs the full name,
`/dev:dev`. For README work, invoke `/dev:readme-authoring`. For milestone
tracking and quality-control coordination, invoke `/dev:showrunner` (or
`/showrunner` where accepted as an owner-intent alias). Under Traycer 2.0, when host pre-turn workspace rebind and memory isolation are
verified, running `/dev:showrunner` from a project checkout confirms setup via
card, creates a separate coordinator home (`~/showrunner/<name>` by default;
reuses existing `~/foreman/<name>` homes), launches and rebinds one
`Showrunner: <name>` bot (`routing: "hold"`), posts a clickable link, and sends
a setup-only readiness check (zero backlog scans, tracker writes, timers, or
orchestrator launches). Without Traycer tools, `/dev:showrunner` declines
cleanly without modifying `.dev.json` and leaves standalone `/dev` operational.
Internal `.foreman/` and `foreman_*` config/ledger keys remain retained aliases
until `#243`.

The Skill is also model-invocable, so an explicit request survives the
plan-to-implementation transition. If you say during planning that you want the
dev skill — or the full Issue-to-PR workflow — once implementation starts, the
agent can invoke it for you after you accept the plan and before the first
implementation edit. You do not have to interrupt implementation to type the
command.

Explicit workflow intent is the trigger, not the subject matter. An ordinary
coding, debugging, refactoring, or review request with no stated `/dev` or
Issue-to-PR intent does not activate the Skill.

> Frontmatter is read when the Skill is loaded. A Claude Code session that was
> already running when you installed or updated the plugin keeps the previous
> invocation behavior until you reload the plugin or restart the session — the
> same reload the update steps above require. After a manual install, restart
> Claude Code before checking invocation behavior.

## Manual installation

The plugin above is the recommended path. Install manually when evaluating a change
against an isolated target, on a machine that cannot reach the marketplace, or
when the lead will run from Codex, OpenCode, or Antigravity (see
[Running the lead from Codex, OpenCode, or Antigravity](backends.md#running-the-lead-from-codex-opencode-or-antigravity)).

Run every command in this section from the root of a clone of this repository.

Both installers copy the complete suite from one commit (or from an extracted
release archive). Each folder gets its own absolute `${CLAUDE_SKILL_DIR}` replacement so the
README skill can run its own `scripts/readme_check.py` and Showrunner can run
its own `scripts/*.sh` helpers.

| Plugin command | Manual directory | Discovery link |
| --- | --- | --- |
| `/dev` or `/dev:dev` | `~/.claude/skills/dev` | `~/.agents/skills/dev` |
| `/dev:readme-authoring` | `~/.claude/skills/dev-readme-authoring` | `~/.agents/skills/dev-readme-authoring` |
| `/dev:showrunner` (alias `/showrunner`) | `~/.claude/skills/dev-showrunner` | `~/.agents/skills/dev-showrunner` |

Codex and Antigravity (`antigravity`, Traycer chat/GUI) discover the stamped
`~/.agents/skills/dev` link created by a default manual install. Antigravity
runs with `H1`'s ledger-checkpoint fallback (`continuity: fallback`); no
`KHAEntertainment/handoff` plugin exists for Antigravity.

### Running both at once

When both copies are installed, the manual command takes `/dev`. Use
`/dev:dev` to select the plugin. The two copies update independently.
To switch to the plugin, preview `./install.sh --uninstall --dry-run`, then
run `./install.sh --uninstall` (PowerShell `.\install.ps1 -Uninstall`).
This moves the manual skills into timestamped backups and removes matching
discovery links. It leaves other links and legacy commands alone.

### Validate before installing

```bash
python3 scripts/validate_skill.py
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v
bash -n install.sh
shellcheck install.sh tests/test-install.sh
bash tests/test-install.sh
./install.sh --dry-run
```

### Isolated installation

Use an explicit target while another Claude Code session is active or while evaluating the Skill:

```bash
./install.sh --target "/tmp/claude-dev-test/skills/dev"
```

`--target` or `-Target` selects **dev only**, leaves siblings alone and skips
all discovery links, including on uninstall. For an isolated **full suite**,
use `./install.sh --config-dir /tmp/claude-dev-test --no-agents-link` or
`.\install.ps1 -ConfigDir .\scratch -NoAgentsLink` with a fresh directory.

An explicit target does not migrate `~/.claude/commands/dev.md` or `~/.claude/commands/dev/` unless `--migrate-legacy` is also supplied.

### Live installation

When ready to swap the global `/dev` implementation:

```bash
./install.sh --dry-run
./install.sh
```

The default installation:

1. Validates the staged suite before replacing any skill.
2. Stamps each staged copy with its final absolute path.
3. Moves existing skills and legacy commands to `~/.claude/backups/dev/<timestamp>/`.
4. Moves all three skills into place and restores the backups if installation fails.
5. Creates or refreshes all three discovery links. `--no-agents-link` or `-NoAgentsLink` skips them. Existing files, directories and links to other live targets are preserved. Dangling links are replaced.

Restart Claude Code after the swap, then invoke:

```text
/dev [optional project or feature description]
```

The restart is not optional if you are checking invocation behavior: a session
that was already running keeps the previously loaded frontmatter, including
whether the Skill is model-invocable.

Compatibility forms `--lang en` and `--lang=en` are accepted. Chinese installation is intentionally rejected before any filesystem mutation.

To restore a backup, move `skill` back to `~/.claude/skills/dev`,
`dev-readme-authoring` back to `~/.claude/skills/dev-readme-authoring`, and
`dev-showrunner` back to `~/.claude/skills/dev-showrunner`
if present. Restore any saved legacy commands separately.

### PowerShell 7+

Requires PowerShell 7 or later (`pwsh`). Windows PowerShell 5.1 is not supported: `install.ps1` declares `#Requires -Version 7`, so 5.1 fails immediately with a version error rather than midway through the install.

```powershell
.\install.ps1 -DryRun
.\install.ps1
```

Use `-Target C:\path\to\skills\dev` for an isolated dev-only target.
