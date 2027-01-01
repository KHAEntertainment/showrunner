Foreman status update, written by `phases/status.md` and published with the tracker's `post_status` action (health: on track / at risk / off track). Replace every `<placeholder>`. Keep it readable without the ledger. **"Needs the owner" and "Since last update" are in owner voice** (`owner-voice.md`): issues and milestones named with their titles, decisions as cards. The tables stay in record voice.

---

**Foreman status <YYYY-MM-DD>** · health: <on track / at risk / off track> · written by <foreman session title> · last update <date>

Agents are named by session title throughout; ids are in the foreman ledger.

**Needs the owner** (0.3.11: the cards are in the decisions queue, `<link to decisions/index.md>`; nothing escalated has a default)

- <id>: <the question in plain words> · <key, title> · asked <date>
- …

**Blockers**
- <surface held by <session title> for <key> since <date> / failed audit <key>: <reason> / <session title> past retirement date with no packet>

**Milestones**

| Milestone | Orchestrator (session title) | Open / In progress / Done | Exit criteria with evidence | Retirement due | Note |
|---|---|---|---|---|---|
| M1 <name> | <"M1+M2 orchestrator: catalog"> or — | <n / n / n> | <k of N> | <date> | <one line> |
| … | | | | | |

**Launch blockers open:** <n> (<keys by milestone>)

**Workflow conformance** (per live orchestrator; `no`, `missing` and `unknown` name the issue and reason)

| Orchestrator (session title) | Workflow phase reported | Acceptance lane | Independent review | Post-merge record for every merge | Seat receipts current (0.3.11) |
|---|---|---|---|---|---|
| <title> (M<N>) | <yes / no: key> | <valid skip / satisfied / missing / unknown: key, tier, applicability/reason, record ref + subject/head> | <valid skip / satisfied / missing / unknown: key, tier, source/substitution ref + head> | <yes / no: PR #> | <yes / no: lane title, what is missing> |

Read the tier and applicability from Dev; do not re-derive them. Explain valid skips. `unknown` is never satisfied. A satisfied process mark does not mean the underlying checks passed or grant merge/completion authority; name failed results and unresolved findings separately.

**Lane upkeep:** <session titles and reasons for merged-PR lanes still live, done lanes idle >4 h, waiting lanes >24 h and what they wait on, unclassified lanes, archived or disputed milestone owners, retained relays and workers with missing or unverified reporting parents; or none>.

**Since last update**
- What now works: <one line per win, in plain words>
- Opened / retired: <session titles, packet links>
- Audits: <verified n, failed n, unverifiable n> (details on the issues)
- Intake: <n placed, n unplaced>; scope changes: <key added to M<N> charter>
- Contracts: <C-NNN recorded / built>

**Next status:** <date or "on next milestone transition">
