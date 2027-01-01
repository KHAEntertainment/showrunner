# Tracker mapping: Linear

`project.json` → `tracker`: `{ "kind": "linear", "project_id": "<uuid>", "milestones": ["M1", ...], "launch_label": "<label or empty>" }`.

Use the harness's Linear connector (tool names vary by harness: `list_issues`, `save_issue` and so on behind some prefix). If no connector answers, use the `linear` CLI (2.6.x verified 2026-10-08; set `NO_COLOR=1`; add `--json` where offered).

| Action | Linear connector | `linear` CLI fallback |
|---|---|---|
| `milestones` | `list_milestones(project)` (`get_milestone` by id is not valid; list instead) | `linear milestone list --project <id>` |
| `list_issues(milestone)` | `list_issues(project, milestone, open states, first: 50)` | `linear issue query --project <id> --milestone <id or name> -s backlog -s unstarted -s started --json` |
| `list_issues(none)` | No "no milestone" filter exists: list the project with summary fields and keep `projectMilestone == null` | Same: query the project with `--json`, filter on an empty milestone |
| `get_issue(key)` | `get_issue(id: key)` | `linear issue view <key>` |
| `place(key, milestone)` | `save_issue(id: key, milestone: <id>)` with only those two fields (verified 2026-10-07: the description is left intact) | `linear issue update <key> --milestone <id>` |
| `relate(key, blocked_by)` | `save_issue` relations (get the issue first; relations replace) | Ask the owner or the orchestrator to add it in Linear; the CLI has no relation flag in 2.6.0 |
| `comment(key, text)` | `save_comment(issue: key, body)` | `linear issue comment add <key>` |
| `post_status(text, health)` | `save_status_update` on the project, health `onTrack` / `atRisk` / `offTrack` | `linear project-update create <project id>` |
| `launch_issues` | `list_issues(project, label: <launch_label>, open states)` | `linear issue query --project <id> -l <launch_label> --json` |
| `file_issue(title, body, labels)` | `save_issue(team: <the project's team, from get_project>, project: <id>, title, description: body, labels)`, no milestone | `linear issue create --team <key> --project <id> --title <t> --description-file <f>` |
| `close(key)` | `save_issue(id: key, state: "Done")` with only those two fields | `linear issue update <key> -s done` |
| `update_body(key, text)` | `get_issue(id: key)` first, then `save_issue(id: key, description: text)` with only those two fields (0.3.11) | `linear issue view <key>` first; write the full new description to a temp file; then `linear issue update <key> --description-file <f>` |
