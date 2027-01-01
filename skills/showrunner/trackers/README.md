# Tracker actions

The foreman talks to an issue tracker through eleven actions. The phase files name these actions, never a tracker's tools. `.foreman/project.json` → `tracker.kind` picks the mapping file: `linear.md` or `github.md`. Read only that one file.

| Action | What it does | Used by |
|---|---|---|
| `milestones` | List the project's milestones with id and title | preflight check 7, status, init |
| `list_issues(milestone \| none, open only, summary fields)` | Issues in one milestone, or with no milestone | status, intake, watchdog |
| `get_issue(key)` | One issue with description and acceptance criteria | audit, intake, request |
| `place(key, milestone)` | Set an issue's milestone, leaving everything else intact | intake |
| `relate(key, blocked_by)` | Record "key is blocked by blocked_by" | intake, request |
| `comment(key, text)` | Add a comment (rulings, audit outcomes, decisions) | audit, receive-report, request, retire |
| `post_status(text, health)` | Publish the foreman status update with health on track / at risk / off track | status |
| `launch_issues` | Open issues carrying the project's launch label, by milestone | status |
| `file_issue(title, body, labels)` | Create an issue with **no milestone** (0.3.6) | intake (GitHub bridge, Linear trackers only) |
| `close(key)` | Move an issue to its done state (0.3.6) | audit (merged-but-open sweep only) |
| `update_body(key, text)` | Replace an issue's body with `text`, read first so only the status block changes (0.3.11) | audit (part-shipped body refresh only) |

Rules that hold for every tracker:

- Scans request summary fields only (key, title, state, milestone, labels, updated). Deep-read one issue at a time.
- Before any write that replaces a whole field or body, read it first; a write must never drop content it did not mean to change.
- A failed call is reported as failed, never as an empty result. "No issues" and "could not list issues" are different answers.
- The foreman never creates milestones. It closes an issue only when an audit verified it (the merged-but-open sweep in `phases/audit.md`) and never reopens one on its own. It edits an issue body only in the audit's part-shipped refresh (0.3.11), and only the status block.
- The foreman files an issue only through the GitHub bridge in `phases/intake.md`; plans file their own issues.
