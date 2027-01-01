# Installing Showrunner (`/dev:showrunner`)

Showrunner ships inside the `dev` plugin suite (`KHAEntertainment/showrunner`) alongside `/dev` and `/dev:readme-authoring`. Use the repository plugin install or manual installer (`install.sh` / `install.ps1`) — never replace an installed copy under a running coordinator session, because it re-reads its phase files on every command.

## Plugin install (Claude Code)

```bash
claude plugin marketplace add KHAEntertainment/marketplace
claude plugin install dev@kha-marketplace
```

Invoke as `/dev:showrunner`.

## Manual install (multi-harness)

Run from the root of a checkout of `KHAEntertainment/showrunner`:

- **POSIX / macOS / Linux:** `./install.sh` (installs `dev`, `dev-readme-authoring`, and `dev-showrunner` under `~/.claude/skills/` and links each under `~/.agents/skills/`).
- **Windows / PowerShell 7+:** `.\install.ps1` (same 3-skill suite and discovery links).

Each installed copy has `${CLAUDE_SKILL_DIR}` stamped to its own absolute path so non-Claude harnesses resolve scripts and templates identically.

For an authorized Antigravity trial, verify discovery from the actual Traycer launch context. A same-name personal skill in `~/.gemini/config/skills/` takes precedence over `~/.agents/skills/`. Check workspace `.agents/skills/`, configured extra paths and plugins for other copies too. Compare the resolved entry point and file hashes to the installed suite. A discovery link or catalogue match alone proves neither activation nor the selected version. Report a shadowed or evicted skill and stop, without deleting or replacing anything. Confirm literal arguments and explicit owner intent. See [Antigravity skill discovery](https://antigravity.google/docs/skills/) and [Claude skill loading](https://code.claude.com/docs/en/skills).

## Initializing a project folder

1. `bash <installed-showrunner-dir>/scripts/init-project.sh <name>` (default `--memory none`). This creates `~/showrunner/<name>/` (legacy `~/foreman/<name>/` homes remain reused during `#243`'s alias window) with a `.foreman/project.json` skeleton (worked example: `examples/example.project.json`).
2. **Verify memory isolation/exclusion for `~/showrunner/<name>` (and legacy `~/foreman/<name>` if reused) before opening it manually** (make sure `~/showrunner/**` / `~/foreman/**` is excluded from legacy `claude-mem` settings if present, and confirm the active memory boundary is verified — never open an unverified coordinator home).
3. Start a new Traycer chat by opening the selected, verified coordinator path (default `~/showrunner/<name>`, or your chosen `SHOWRUNNER_ROOT` / legacy `~/foreman/<name>`) as its only workspace, title `Showrunner: <name>` (existing `Foreman: <name>` homes stay accepted during `#243`'s alias window), and run `/dev:showrunner init` (plugin install) or `/dev-showrunner init` (default manual install; `/showrunner init` is also accepted as an owner-intent alias). It asks for the project's details, validates, and seeds the ledger.

## Retiring a project's legacy `/foreman-start` loader (0.3.13)

From 0.3.13, Showrunner loads when Traycer sends it as a selected skill (`SKILL.md` § Owner invocation), so a project-local `.claude/skills/foreman-start` loader is no longer needed.

1. Retire it only between sessions, at that project's next rotation, after the outgoing coordinator has stopped and before the owner starts the successor.
2. `git rm -r .claude/skills/foreman-start` in `$FOREMAN_HOME`, then commit with a message naming the migration.
3. The owner starts the successor with `/dev:showrunner`. If the harness still refuses the load, restore the loader with `git revert` and report the refusal; do not start the workflow by hand.
