# Tracker mapping: GitHub

`project.json` → `tracker`: `{ "kind": "github", "repo": "<owner/repo>", "milestones": ["M1", ...], "launch_label": "<label or empty>", "status_label": "foreman-status" }`.

Everything goes through `rtk gh` (gh 2.101 verified 2026-10-08), the same CLI `/dev` uses. Milestones are referred to by title; GitHub milestone titles must match `tracker.milestones` exactly.

| Action | Command |
|---|---|
| `milestones` | `rtk gh api 'repos/<repo>/milestones?state=all' --paginate --jq '.[] \| {number,title,state,open_issues}'` |
| `list_issues(milestone)` | `rtk gh issue list --repo <repo> --milestone "<title>" --state open --limit 100 --json number,title,state,labels,milestone,updatedAt` |
| `list_issues(none)` | `rtk gh issue list --repo <repo> --search "no:milestone" --state open --limit 100 --json number,title,labels,updatedAt` (a real "no milestone" filter, unlike Linear) |
| `get_issue(key)` | `rtk gh issue view <n> --repo <repo> --json number,title,body,state,labels,milestone` |
| `place(key, milestone)` | `rtk gh issue edit <n> --repo <repo> --milestone "<title>"` |
| `relate(key, blocked_by)` | Issue dependencies: `rtk gh api -X POST repos/<repo>/issues/<n>/dependencies/blocked_by -F issue_id=<database id of the blocker>` (get the id with `gh api repos/<repo>/issues/<blocker> --jq .id`). If the API refuses, add a line "Blocked by #<blocker>" as a comment and say so in the reply; never report a relation that was not created |
| `comment(key, text)` | `rtk gh issue comment <n> --repo <repo> --body-file <file>` |
| `post_status(text, health)` | One standing issue with label `status_label`: reuse an existing `"Showrunner status"` or legacy `"Foreman status"` issue (during `#243`'s alias window); when neither exists, ensure `tracker.status_label` exists first (creating the label if missing) before creating `"Showrunner status"` once on the first authorized `status` pass (never during first-run setup-only readiness check). Each update is a new comment whose first line is `Health: <on track / at risk / off track>`; the issue body holds a link to the latest comment |
| `launch_issues` | `rtk gh issue list --repo <repo> --label "<launch_label>" --state open --json number,title,milestone` |
| `file_issue(title, body, labels)` | Not used: on a GitHub tracker the GitHub issue is already the record, so there is nothing to bridge |
| `close(key)` | `rtk gh issue close <n> --repo <repo> --reason completed` |
| `update_body(key, text)` | `get_issue` first; write the full new body (old body with only the status block replaced) to a temp file; then `rtk gh issue edit <n> --repo <repo> --body-file <file>` (0.3.11) |

Keys are written `#<n>` in replies and records. The verified-not-assumed rule applies with extra force here: the dependencies endpoint is newer than most of `gh`, so check the response of every `relate`.
