#!/usr/bin/env python3
"""Validate the distributable /dev Claude Code Skill."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


REQUIRED = {
    "SKILL.md",
    "backends/contract.md",
    "backends/claude-native.md",
    "backends/traycer.md",
    "phases/phase1.md",
    "phases/phase1.5.md",
    "phases/phase1-prototyping.md",
    "phases/phase2.md",
    "phases/phase3.md",
    "phases/phase3.5.md",
    "phases/external-review.md",
    "phases/phase4.md",
    "phases/phase5.md",
    "phases/repository-context.md",
    "phases/goal.md",
    "reply-contract.md",
    "research.md",
    "agents/report-back.md",
    "agents/worker-new.md",
    "agents/worker-fix.md",
    "agents/qa-agent.md",
    "agents/reviewer.md",
    "agents/researcher.md",
    "agents/worker-prototype-frontend.md",
    "agents/worker-prototype-backend.md",
    "templates/PROJECT_CONTEXT_TEMPLATE.md",
    "templates/DEV_STATE_TEMPLATE.md",
    "templates/TECHNICAL_PLAN_TEMPLATE.md",
    "scripts/detect_execution_backend.py",
    "scripts/traycer_cli.py",
    "scripts/inspect_external_reviews.py",
    "scripts/dev_config.py",
    "scripts/resolve_repository.py",
    "scripts/workspace_debt.py",
    "scripts/inventory_reconcile.py",
    "scripts/locate_pinned_skill.py",
    "scripts/goal_run.py",
    "scripts/goal_authority.py",
    "scripts/goal_recovery.py",
    "scripts/verify_goal_completion.py",
    "graft.md",
}


# Issue #134: one execution owner per check. Pinned per file because the
# global `required_policy` matches the concatenated Skill, so one lane keeping
# "One executor per check." would hide a sibling dropping it. The QA lane keeps
# the pre-existing "reading is not running" sentence beside it.
CHECK_OWNERSHIP_PINS = {
    "agents/qa-agent.md": (
        "One executor per check.",
        "Reading the gate is not running it.",
        "leaves its verdict pending under the existing wait bounds, with no automatic local fallback",
        "never read as a pass",
    ),
    "agents/report-back.md": (
        "One executor per check.",
        "never as a pass",
    ),
    "phases/phase4.md": (
        "**One executor per check.**",
        "Pending CI never triggers local execution",
        "A local pass never replaces required CI or erases a known failure.",
        "A `pull_request` checkout tests GitHub's temporary merge commit",
    ),
    "templates/DEV_STATE_TEMPLATE.md": (
        "## CI evidence record schema (Issue #134)",
        "`tested_subject` is `{sha, kind, head, base_oid}` and is never the same field as `headRefOid`.",
    ),
}

# Issue #97: swap-time report-back evidence. Pinned per file, as the rest of the
# report-back enforcement is: `contract.md` states the backend-neutral
# constraints, `traycer.md` the rule itself, `report-back.md` the first-line
# response ID the rule depends on, and the ledger template the fields that let
# a new lead detect a swap. Each token is one the rule loses its fail-closed
# shape without: dropping "never upgrades a truncated read" would let a cut
# read become a verdict, and dropping the sender or dispatch-time condition
# would let any message that quotes the id satisfy correlation.
SWAP_EVIDENCE_PINS = {
    "backends/traycer.md": (
        "**Swap-time evidence (after a lead change only).**",
        "It adds no row, termination value, or cause to the mapping",
        "A worker entry with no `dispatched_by` fails this condition",
        "the swap rule never upgrades a truncated read",
        "never the title and never an id mentioned in the body",
        "was sent after the recorded `dispatched_at`",
        "verbatim and in full; a prefix, a different id, or a paraphrase does not match",
        "because a cut read cannot establish absence",
        "Different means a **lead swap**, not an identity failure",
        "a swap never relaxes any Preflight step 3 check",
    ),
    "backends/contract.md": (
        "**Swap-time evidence is adapter-defined, narrow, and fails closed.**",
        "It never upgrades a read that ended `stalled`, `page_cap`, or `time_bound`",
        "and anything less stays `absent`",
        "It adds no row, termination value, or cause to the mapping",
    ),
    "agents/report-back.md": (
        "on the **first line**",
        "(for example `Response ID: <id>`), above the seven sections.",
        "A missing or mismatched correlation ID fails the lane closed.",
        "and a missing or mismatched ID still fails the lane closed",
    ),
    "templates/DEV_STATE_TEMPLATE.md": (
        "`communication_response_id`, `dispatched_by`, `dispatched_at`, `report_back`",
        "`dispatched_by` and `dispatched_at` are additive under `schema_version: 2`",
        "**The swap-time evidence rule adds no row.**",
    ),
}


# The Execution Routing Policy section defers to the agent selection guide and
# exists to stay empty of routes. It is pinned structurally: the section must
# contain its approved content and nothing else, so any added line fails
# whatever words it uses.
#
# It is deliberately NOT a denylist of harness or model names. A denylist can
# only reject the names someone thought of — `traycer`, `cursor`, or a route
# phrased with no harness name at all ("all lanes use the lead route") walk
# straight through one. Enumeration over prose is unbounded, and this section
# is small and fixed, so the whole body is the guard.
#
# Whitespace is normalised before comparing, so reflowing or rewrapping the
# section is not a failure. Editing its wording IS a failure until this constant
# is updated in the same commit — that is the point: the section cannot change
# without the change being deliberate and reviewed.
ROUTING_HEADING = "## Execution Routing Policy"
ROUTING_SECTION_BODY = (
    "The agent selection guide governs role routing. This file records only "
    "project-specific exceptions, and there are none. Do not restate the "
    "guide's model or harness choices here, even to agree with them: a route "
    "recorded in this section outranks the guide in the adapter's resolution "
    "order, so anything written here silently overrides newer policy, and a "
    "copy made today becomes a stale override the moment the guide changes. "
    "That is why this section stays empty. One constraint does belong here, "
    "because it is a property of this project rather than a routing "
    "preference: **the lead runs on the harness that invokes `/dev`: Claude "
    "Code on either backend, or Codex, OpenCode, or Antigravity under the "
    "Traycer backend only (ADR-013).** Worker, QA, and reviewer assignments "
    "are provider-neutral and may run on whichever harness and model the "
    "selection guide selects for them."
)


# Machine-specific absolute home-directory paths, matched by pattern rather
# than a literal username. A literal (the maintainer's own name) is itself a
# machine-specific leak once stored in this file, so the guard must not carry
# one. The name class includes spaces and apostrophes because real account
# names do ("Jane Doe", "O'Connor"), on top of the usual word characters,
# dots, and hyphens.
#
# Boundaries. Left: the mac and linux patterns need a literal leading `/` that
# is not preceded by a word character or dot, so `file:///Users/x` and
# `//Users/x` are caught while a mid-URL `https://host/Users/svc/status`
# (`/Users` follows `t`) and unrooted prose like `Users/alice/` or `home/ docs/`
# are not. The Windows pattern has no left boundary: a `C:\Users\` literal is
# never a URL segment, so `xC:\Users\bob\` is still caught as it always was.
# Right (#116): a negative lookahead -- the name must not be followed by a
# word character -- so the match ends at any character that cannot continue a
# name. Every tail (`*`, `|`, `#`, `@`, and Unicode punctuation like `…` and
# `—`) ends the span and the leak is reported, where the old allow-list
# lookahead rejected exactly those tails, failed the match outright and hid
# the leak. The greedy name class already consumes every word character, so
# the lookahead always holds at the full name; a bare `/Users/name` at end of
# line, in backticks, or before a full stop is still caught, `the /Users/
# folder` stays excluded because the name class cannot start on a space, and
# template placeholders stay excluded: `<name>` cannot match the name class,
# `C:\path\to\...` never reaches the `C:\Users\` pattern, and `$HOME` is not
# a literal path.
_NAME = r"\w[\w.' -]*"
_RIGHT = r"(?!\w)"
HOME_PATH_PATTERNS = (
    (re.compile(rf"(?<![\w.])/Users/{_NAME}{_RIGHT}"), "macOS home directory"),
    (re.compile(rf"(?<![\w.])/home/{_NAME}{_RIGHT}"), "Linux home directory"),
    (re.compile(rf"C:\\Users\\{_NAME}{_RIGHT}"), "Windows home directory"),
)

# Directories outside the Skill payload that still ship in the repository and
# so still leak a machine-specific path if one is left in them: `en/` and
# `zh/` are legacy/translated command mirrors and `docs/` holds the reference
# docs, none of them part of the distributable Skill under `skills/dev/`. All
# are `.gitattributes export-ignore`d, so the release-archive CI run extracts
# a tree without them -- tolerate that rather than failing closed on a
# directory that legitimately does not ship there.
EXTRA_MARKDOWN_DIRS = ("en", "zh", "docs")


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def normalize(text: str) -> str:
    """Collapse whitespace, so reflowing prose is not a policy change."""
    return " ".join(text.split())


def routing_section(text: str) -> str | None:
    """Return the Execution Routing Policy section body, or None if absent."""
    match = re.search(
        rf"^{re.escape(ROUTING_HEADING)}$(.*?)(?=^## |\Z)", text, re.M | re.S
    )
    return match.group(1) if match else None


# Issue #69: wording that must live inside external-review.md's Result Routing
# section itself (checked section-scoped in main), not merely anywhere in the file.
RESULT_ROUTING_PINS = (
    "whose only open seats are filled by a completed, current-head substitution routes as `clear`, provided no finding, the substitute's included, is blocking or awaiting disposition",
    "a substitute at an older head does not count",
    "A completed, current-head substitute review with a blocking finding routes as `blocking`, not as any other `pending`.",
)


def markdown_section(text: str, heading: str) -> str | None:
    """Return a top-level (`## …`) section body by exact heading, or None if absent.

    Used by per-section policy checks where a token must appear in a named
    structural location (Session State Anchor, Global Rules), not merely
    somewhere in the file. `routing_section` is the original use; this helper
    generalises the same regex for any heading.
    """
    match = re.search(
        rf"^{re.escape(heading)}$(.*?)(?=^## |\Z)", text, re.M | re.S
    )
    return match.group(1) if match else None


# Issue #138 (F2): the frontmatter used to be validated by substring search
# over the WHOLE SKILL.md document, so inserting `invalid_yaml: [` inside the
# frontmatter passed. These helpers extract the delimited block and parse it
# with stdlib only (ADR-005: no PyYAML). The real skills/dev/SKILL.md
# frontmatter is flat `key: value` lines — unquoted scalars, double-quoted
# scalars (one of which contains a balanced `[...]`), and no multi-line
# continuations. Rather than emulate YAML, the parser accepts exactly that
# subset plus full-line and inline comments, and fails closed on anything
# else: tabs, indented continuation lines, and backslash escapes are refused
# even where YAML would allow them (review round 2 on Issue #138 showed each
# hand-rolled YAML rule grows its own bypasses). Values are lexed by
# `_lex_frontmatter_value`, which stores the unquoted, comment-stripped
# scalar; policy checks read that cleaned value, never the raw line.
# A value must be separated from its key by a space (`name:dev` is a plain
# scalar in YAML, not a mapping entry); a key may also end the line.
_FRONTMATTER_KEY = re.compile(r"^([A-Za-z0-9_-]+):(?:[ ]+(.*))?$")
# YAML indicators that may not START a plain (unquoted) scalar. A value like
# `invalid_yaml: [` is flow syntax this parser deliberately does not support;
# mid-value brackets in prose stay fine because only the first character is
# checked here.
_PLAIN_INDICATORS = "[]{}&*!|>%@`"


def extract_frontmatter(text: str) -> tuple[str | None, list[str]]:
    """Split SKILL.md into its frontmatter block.

    Returns `(block, errors)`. `block` is the text between the opening `---`
    line and the next line that is exactly `---`, or None when the delimiters
    are missing. The closing-delimiter rule matches `check_version_sync.py`'s
    FRONTMATTER regex (`\\A---\\n…\\n---`), so the two scripts agree on what
    counts as frontmatter.
    """
    errors: list[str] = []
    if not text.startswith("---\n"):
        fail(errors, "SKILL.md must begin with YAML frontmatter")
        return None, errors
    lines = text.split("\n")
    closing = None
    for index in range(1, len(lines)):
        if lines[index] == "---":
            closing = index
            break
    if closing is None:
        fail(errors, "SKILL.md frontmatter missing closing `---` delimiter")
        return None, errors
    return "\n".join(lines[1:closing]), errors


def _strip_inline_comment(value: str) -> str:
    """Cut a ` #` inline comment (space before `#`) and trailing spaces.

    Only used for plain scalars and for the tail after a closing quote —
    quoted content never reaches this, so a `#` inside quotes survives. Tabs
    never reach it either: `parse_frontmatter_block` refuses them first.
    """
    cut = value.find(" #")
    return (value[:cut] if cut != -1 else value).rstrip(" ")


def _lex_frontmatter_value(raw: str) -> tuple[str, str | None]:
    """Lex one flat frontmatter value; returns `(cleaned, error)`.

    Exactly three shapes, matching the real SKILL.md frontmatter:
    - `# …` or empty → comment → empty value.
    - `"…"` (backslash escapes) or `'…'` (`''` escapes): the unquoted content
      is the value; only whitespace or an inline comment may follow the
      closing quote; brackets inside are never balance-checked. Unterminated
      → error.
    - plain scalar: may not start with a YAML indicator (`[`, `{`, `]`, `}`,
      `&`, `*`, `!`, `|`, `>`, `%`, `@`, backtick) or with `- ` / `? ` (a
      block sequence entry or complex key), and may not contain `: ` (that
      would be a nested mapping); a ` #` comment is stripped.
    """
    if not raw:
        return "", None
    if raw[0] == "#":
        return "", None
    if raw[0] in ('"', "'"):
        quote = raw[0]
        out: list[str] = []
        index = 1
        closed = False
        while index < len(raw):
            char = raw[index]
            if quote == '"':
                if char == "\\":
                    return "", "uses a backslash escape, which is not supported"
                if char == '"':
                    index += 1
                    closed = True
                    break
            elif char == "'":
                if index + 1 < len(raw) and raw[index + 1] == "'":
                    out.append("'")
                    index += 2
                    continue
                index += 1
                closed = True
                break
            out.append(char)
            index += 1
        if not closed:
            return "", "has an unterminated quote"
        rest = raw[index:]
        if rest.strip() and not (
            rest[0] in " \t" and rest.lstrip().startswith("#")
        ):
            return "", "has unexpected content after the closing quote"
        return "".join(out), None
    if raw[0] in _PLAIN_INDICATORS:
        return "", "has an unsupported flow/indicator value"
    if raw in ("-", "?") or raw[:2] in ("- ", "? "):
        return "", "has an unsupported block indicator value"
    cleaned = _strip_inline_comment(raw)
    if ": " in cleaned or cleaned.endswith(":"):
        return "", "has an unsupported plain value (contains ': ' or ends with ':')"
    return cleaned, None


def parse_frontmatter_block(block: str, errors: list[str]) -> dict[str, str]:
    """Parse a flat `key: value` frontmatter block into a dict.

    Fails closed (appending to `errors`, never raising) on: a tab anywhere in
    the block, an indented (continuation) line, a non-blank, non-comment line
    that is not `key: value`, a duplicate top-level key, and any value the
    lexer rejects (unterminated quote, backslash escape, junk after a closing
    quote, flow/indicator start, `: ` in a plain scalar). Stored values are
    the unquoted, comment-stripped scalars.
    """
    if "\t" in block:
        fail(errors, "SKILL.md frontmatter contains a tab, which is not supported")
        return {}
    raw_values: dict[str, str] = {}
    for raw in block.split("\n"):
        if not raw.strip():
            continue
        if raw.lstrip()[0] == "#":
            continue
        if raw[0] == " ":
            fail(
                errors,
                "SKILL.md frontmatter continuation lines are not supported: "
                f"{raw.strip()!r}",
            )
            continue
        match = _FRONTMATTER_KEY.match(raw)
        if not match:
            fail(
                errors,
                f"SKILL.md frontmatter line is not a key: value pair: {raw.strip()!r}",
            )
            continue
        key, value = match.group(1), (match.group(2) or "").strip()
        if key in raw_values:
            fail(errors, f"SKILL.md frontmatter duplicate key: {key}")
            continue
        raw_values[key] = value
    parsed: dict[str, str] = {}
    for key, raw_value in raw_values.items():
        cleaned, error = _lex_frontmatter_value(raw_value)
        if error is not None:
            fail(errors, f"SKILL.md frontmatter key `{key}` {error}")
            continue
        parsed[key] = cleaned
    return parsed


# Issue #150: bounded remediation. Pinned per file (not against the
# concatenated Skill) so one lane keeping a sentence cannot hide a sibling
# dropping it. Each sentence sits on one line in its source file. The phase3.5
# pins are scoped to the `### QA fails` section, where the gate belongs.
BOUNDED_REMEDIATION_PINS = {
    "phases/phase4.md": (
        "## Bounded remediation",
        "Batch 3 requested without a diagnosis entry → dispatch refused by this SOP.",
        "A fix batch beyond the episode's bound is refused until a diagnosis entry covers it",
        "A diagnosis authorizes only the named additional batch count, never unlimited rounds.",
        "A cap never clears a blocker and never escalates by itself.",
        "carries the same `defect_episode_ref` and continues the episode's count",
        "Only material findings drive a fix batch.",
        "`consecutive_rate_limits` is never counted as a fix batch",
    ),
    "templates/DEV_STATE_TEMPLATE.md": (
        "## Defect episode record schema (Issue #150)",
        "`defect_episodes` is additive under `schema_version: 2`",
        "plus the sum of `authorized_additional_batches` over `diagnoses`",
        "A diagnosis never authorizes an open-ended number of batches.",
        "a positive integer for the first three values, and 0 for `owner_decision`",
        "Every PR in the same episode carries the same `defect_episode_ref`",
    ),
}
BOUNDED_REMEDIATION_QA_FAILS_PINS = (
    "following **Bounded remediation** in `${CLAUDE_SKILL_DIR}/phases/phase4.md`",
    "Batch 3 requested without a diagnosis entry → dispatch refused by this SOP",
    "Only unresolved material findings and `fail` outcomes drive a batch",
)


def check_bounded_remediation(skill_dir: Path, errors: list[str]) -> None:
    for relative, tokens in BOUNDED_REMEDIATION_PINS.items():
        target = skill_dir / relative
        if not target.is_file():
            continue
        target_text = target.read_text(encoding="utf-8")
        for token in tokens:
            if token not in target_text:
                fail(errors, f"{relative} missing required policy: {token}")
    qa_phase = skill_dir / "phases" / "phase3.5.md"
    if qa_phase.is_file():
        match = re.search(
            r"^### QA fails$(.*?)(?=^##+ |\Z)",
            qa_phase.read_text(encoding="utf-8"),
            re.M | re.S,
        )
        if match is None:
            fail(errors, "phases/phase3.5.md missing required section: QA fails")
        else:
            for token in BOUNDED_REMEDIATION_QA_FAILS_PINS:
                if token not in match.group(1):
                    fail(
                        errors,
                        f"phases/phase3.5.md `### QA fails` missing required policy: {token}",
                    )


# Issue #149: the size-only QA trigger is replaced by deterministic risk tiers.
# `phases/phase3.5.md` (Risk Tiers) is the one place the rule is stated; the
# Phase 0 router in `SKILL.md` mirrors each tier's Phase 3.5 value and marks
# every path `3.5 (per risk tier)`. The check below compares the two documents
# with each other (so they cannot drift, #107) and with the pinned policy (so
# both cannot agree on the wrong rule).
TIER_NAMES = {"T0": "nonbehavioral", "T1": "ordinary", "T2": "elevated", "T3": "critical"}
TIER_PHASE35 = {"T0": "skip", "T1": "run", "T2": "run", "T3": "run"}
ROUTER_PATH_MARKER = "3.5 (per risk tier)"
TIER_ROUTER_HEADING = "## Phase 0 — Entry Router"
TIER_TRIGGER_HEADING = "## Risk Tiers"
RETIRED_TRIGGER_TOKENS = (
    "Quantitative Trigger",
    "quantitative triggers",
    "Added or modified diff lines",
    "Modified files ≥ 3",
    "Database schema change | Yes",
)
TIER_RULE_PINS = (
    "The rule applies to every router path, Emergency Hotfix included.",
    "There is no per-path exemption.",
    "The lead never lowers a floor",
    "Discovery raises the tier.",
)
_TIER_CELL = re.compile(r"^(T\d)\s+(\w+)$")


def _table_cells(line: str) -> list[str] | None:
    line = line.strip()
    if not (line.startswith("|") and line.endswith("|")):
        return None
    return [cell.strip() for cell in line.strip("|").split("|")]


def parse_tier_table(section: str) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Map tier id -> (name, Phase 3.5 value) from the tier rows of a section.

    A tier row is a table row whose first cell is `T<digit> <name>`; its last
    cell begins with the Phase 3.5 value (`skip` or `run`). Duplicate ids are
    reported, never overwritten.
    """
    rows: dict[str, tuple[str, str]] = {}
    problems: list[str] = []
    for line in section.splitlines():
        cells = _table_cells(line)
        if not cells or len(cells) < 2:
            continue
        match = _TIER_CELL.match(cells[0])
        if not match:
            continue
        tier, name = match.groups()
        words = cells[-1].split()
        value = words[0].lower() if words else ""
        if tier in rows:
            problems.append(f"tier {tier} appears more than once")
            continue
        rows[tier] = (name, value)
    return rows, problems


def router_path_cells(section: str) -> dict[str, str]:
    """Map each router request type to its Path cell (rows with a bold type)."""
    paths: dict[str, str] = {}
    for line in section.splitlines():
        cells = _table_cells(line)
        if cells and len(cells) == 3 and cells[0].startswith("**") and cells[0].endswith("**"):
            paths[cells[0].strip("*")] = cells[2]
    return paths


def check_risk_tiers(skill_dir: Path) -> list[str]:
    """Return errors when the router and the Phase 3.5 trigger disagree (Issue #149)."""
    errors: list[str] = []
    entry = skill_dir / "SKILL.md"
    trigger = skill_dir / "phases" / "phase3.5.md"
    if not entry.is_file() or not trigger.is_file():
        return errors  # the required-manifest check already reports the missing file
    entry_text = entry.read_text(encoding="utf-8")
    trigger_text = trigger.read_text(encoding="utf-8")

    for token in RETIRED_TRIGGER_TOKENS:
        for name, text in (("SKILL.md", entry_text), ("phases/phase3.5.md", trigger_text)):
            if token in text:
                fail(errors, f"{name} still carries the retired size-only QA trigger: {token!r}")

    trigger_section = markdown_section(trigger_text, TIER_TRIGGER_HEADING)
    router_section = markdown_section(entry_text, TIER_ROUTER_HEADING)
    if trigger_section is None:
        fail(errors, f"phases/phase3.5.md must contain a `{TIER_TRIGGER_HEADING}` section")
        return errors
    if router_section is None:
        fail(errors, f"SKILL.md must contain a `{TIER_ROUTER_HEADING}` section")
        return errors

    for pin in TIER_RULE_PINS:
        if pin not in normalize(trigger_section):
            fail(errors, f"phases/phase3.5.md Risk Tiers must state: {pin}")

    trigger_rows, trigger_problems = parse_tier_table(trigger_section)
    router_rows, router_problems = parse_tier_table(router_section)
    for problem in trigger_problems:
        fail(errors, f"phases/phase3.5.md Risk Tiers: {problem}")
    for problem in router_problems:
        fail(errors, f"SKILL.md router tier table: {problem}")

    expected = set(TIER_NAMES)
    for label, rows in (("phases/phase3.5.md Risk Tiers", trigger_rows), ("SKILL.md router tier table", router_rows)):
        missing = sorted(expected - set(rows))
        extra = sorted(set(rows) - expected)
        if missing:
            fail(errors, f"{label} is missing tier(s): {', '.join(missing)}")
        if extra:
            fail(errors, f"{label} has unknown tier(s): {', '.join(extra)}")
        for tier, (name, value) in sorted(rows.items()):
            if tier in TIER_NAMES and name != TIER_NAMES[tier]:
                fail(errors, f"{label}: tier {tier} must be named {TIER_NAMES[tier]!r}, not {name!r}")
            if value not in ("skip", "run"):
                fail(errors, f"{label}: tier {tier} Phase 3.5 value must be `skip` or `run`, not {value!r}")

    for tier in sorted(expected & set(trigger_rows) & set(router_rows)):
        if trigger_rows[tier][1] != router_rows[tier][1]:
            fail(
                errors,
                f"SKILL.md router and phases/phase3.5.md disagree on {tier}: "
                f"router says {router_rows[tier][1]!r}, Phase 3.5 says {trigger_rows[tier][1]!r}",
            )
    for label, rows in (("phases/phase3.5.md", trigger_rows), ("SKILL.md router", router_rows)):
        for tier, value in TIER_PHASE35.items():
            if tier in rows and rows[tier][1] in ("skip", "run") and rows[tier][1] != value:
                fail(errors, f"{label}: tier {tier} must be `{value}` for Phase 3.5, not `{rows[tier][1]}`")

    paths = router_path_cells(router_section)
    if not paths:
        fail(errors, "SKILL.md router table has no request-type rows to check")
    for request_type, path in sorted(paths.items()):
        if path.count(ROUTER_PATH_MARKER) != 1 or path.count("3.5") != 1:
            fail(
                errors,
                f"SKILL.md router path for {request_type!r} must state Phase 3.5 exactly once as "
                f"`{ROUTER_PATH_MARKER}`; the tier decides, not the path: {path!r}",
            )
    return errors


# Issue #154: the T1 lane set. One qualified independent review satisfies the
# T1 review lane, and the QA lane runs for T1 only when a declared acceptance
# check applies. The pins below keep the documents from drifting back to the
# P2 interim (separate QA and reviewer on every T1 PR) and keep the qualified
# review outcomes stated. The policy parser accepts a multi-source
# `Required reviewers` list (AC-4).
T1_LANE_HEADING = "## Qualified review for T1"
T1_LANE_PINS: dict[str, tuple[str, ...]] = {
    "phases/external-review.md": (
        "one qualified independent review",
        "CI is not a review",
        "Family difference alone is not independence",
        "Provider review is never runtime acceptance",
        "| Qualified and complete at head",
        "Not dispatched",
        "`internal_review_status: not_dispatched`",
        "Rate-limited past the breakpoint",
        "never `clear`",
        "does not extend the substitution rule",
        "each source is tracked to completion at the current head",
        "names the governing requirement",
        "removes a source from completion tracking only",
        "still triaged by the lead",
    ),
}
T1_PHRASE_PINS: dict[str, tuple[str, ...]] = {
    "phases/phase3.5.md": (
        "only when a declared acceptance check applies",
        "T2 and T3 keep their current protections unchanged",
    ),
    "phases/phase4.md": ("Qualified review for T1", "`internal_review_status: not_dispatched`"),
    "backends/contract.md": ("a QA lane only when a declared acceptance check applies",),
    "templates/PROJECT_CONTEXT_TEMPLATE.md": (
        "one qualified independent review source by default",
        "List more than one only when project policy requires it",
    ),
}
T1_RETIRED_PHRASES: dict[str, tuple[str, ...]] = {
    "phases/phase3.5.md": ("Until it lands, T1 keeps the current lanes", "T1 keeps the current lanes"),
    "backends/contract.md": ("Worker → PR → QA → Review is unchanged",),
}
DEFAULT_TRUSTED_REVIEWERS = (
    "coderabbit",
    "kilo",
    "github-copilot",
    "gemini-code-assist",
    "greptile",
    "sourcery",
    "qodo",
)


def check_t1_lane_set(skill_dir: Path) -> list[str]:
    """Return errors when the T1 lane set (Issue #154) is missing or the P2 interim returned."""
    errors: list[str] = []
    texts: dict[str, str] = {}
    for relative in {*T1_LANE_PINS, *T1_PHRASE_PINS, *T1_RETIRED_PHRASES}:
        path = skill_dir / relative
        if not path.is_file():
            return errors  # the required-manifest check already reports the missing file
        texts[relative] = path.read_text(encoding="utf-8")

    for relative, tokens in T1_LANE_PINS.items():
        section = markdown_section(texts[relative], T1_LANE_HEADING)
        if section is None:
            fail(errors, f"{relative} must contain a `{T1_LANE_HEADING}` section")
            continue
        for token in tokens:
            if token not in normalize(section):
                fail(errors, f"{relative} `{T1_LANE_HEADING}` must state: {token}")
    for relative, tokens in T1_PHRASE_PINS.items():
        for token in tokens:
            if token not in normalize(texts[relative]):
                fail(errors, f"{relative} must state: {token}")
    for relative, tokens in T1_RETIRED_PHRASES.items():
        for token in tokens:
            if token in texts[relative]:
                fail(errors, f"{relative} still carries the retired P2 interim wording: {token!r}")
    return errors


def _policy_value(policy_text: str, label: str) -> str | None:
    match = re.search(rf"^- \*\*{re.escape(label)}\*\*:[ \t]*(.*)$", policy_text, re.MULTILINE)
    return match.group(1).strip() if match else None


def _policy_names(value: str) -> list[str]:
    """Split a comma-separated reviewer list; a trailing parenthetical note is not an entry."""
    value = re.sub(r"\s*\(.*$", "", value)
    return [name.strip().strip("`").lower() for name in value.split(",") if name.strip().strip("`")]


def parse_required_reviewers(policy_text: str) -> list[str] | None:
    """Return the `Required reviewers` entries, [] for `none`, or None when the line is absent."""
    value = _policy_value(policy_text, "Required reviewers")
    if value is None:
        return None
    names = _policy_names(value)
    return [] if names == ["none"] else names


def check_required_reviewer_policy(policy_text: str) -> list[str]:
    """Return errors for an invalid `Required reviewers` line; a multi-source list is valid (AC-4)."""
    errors: list[str] = []
    value = _policy_value(policy_text, "Required reviewers")
    if value is None:
        return errors
    names = _policy_names(value)
    if not names:
        fail(errors, "External Review Policy `Required reviewers` is empty; write `none` or list reviewers")
        return errors
    if "none" in names and len(names) > 1:
        fail(errors, "External Review Policy `Required reviewers` mixes `none` with named reviewers")
        return errors
    if names == ["none"]:
        return errors
    seen: set[str] = set()
    for name in names:
        if name in seen:
            fail(errors, f"External Review Policy `Required reviewers` lists {name!r} more than once")
        seen.add(name)
    trusted_value = _policy_value(policy_text, "Trusted reviewers")
    trusted = set(_policy_names(trusted_value)) if trusted_value else set(DEFAULT_TRUSTED_REVIEWERS)
    additional = _policy_value(policy_text, "Additional reviewer identities") or ""
    mapped = set(DEFAULT_TRUSTED_REVIEWERS) | {m.lower() for m in re.findall(r"([\w.-]+)=", additional)}
    for name in sorted(seen - (trusted & mapped)):
        fail(
            errors,
            f"External Review Policy `Required reviewers` entry {name!r} is not trusted or has no identity mapping",
        )
    return errors


# Issue #155: evidence fields at the shared profile `completion-evidence-v1`
# and the honest resource policy. The pins keep the policy sentences in place;
# the structural checks keep the template's worked example block-style (the
# ledger reader only flow-checks top-level values), keep the profile version
# unchanged, keep goal completion off the PR record, and keep the report-back
# transport at exactly seven sections.
EVIDENCE_PROFILE = "completion-evidence-v1"
EVIDENCE_HEADING = "## Evidence record schema (Issue #155)"
EVIDENCE_PROFILE_PINS = {
    "templates/DEV_STATE_TEMPLATE.md": (
        EVIDENCE_HEADING,
        "The evidence fields are additive under `schema_version: 2`.",
        "This template does not change that profile's meanings or its version",
        "**Criteria edited after approval mark the affected outcomes `inconclusive`.**",
        "**A reuse without a stated basis or justification is `inconclusive` at the merge sha**",
        "**The PR record carries no goal-completion field.**",
        "No `verified` boolean existed in this ledger before `assurance`, so it replaces none.",
        "**Parent acceptance is a separate record.**",
        "`definition_ref` (`ref`, the workflow file and job, and `rev`, its blob revision",
    ),
    "backends/contract.md": (
        "## Resource policy",
        "**no hard local guarantee is claimed.**",
        "**CI is the default executor for full suites.**",
        "**A local heavy run is serial and one per host.**",
        "Launch it under `nice -n 10` and a `timeout`, with the test runner's worker cap set",
        "**A local heavy run is recorded.**",
        "**Obsolete-run cancellation applies to tests only.**",
    ),
    "agents/report-back.md": (
        "or writes `Test changes: none`.",
        "or `Demonstration: unverified` when nothing was demonstrated.",
        "the transport contract stays exactly these seven sections",
    ),
    "phases/phase4.md": (
        "□ Test changes against intent",
        "on a mismatch every affected criterion outcome is `inconclusive`",
        "A reuse without a stated basis is `inconclusive` at the merge sha.",
        "Reuse never replaces the full required gate rerun in step 1 when the trees differ.",
    ),
    "agents/worker-new.md": ("a **Test changes and why** section",),
    "agents/worker-fix.md": ("a **Test changes and why** section",),
    "templates/PROJECT_CONTEXT_TEMPLATE.md": ("## Acceptance Checks (optional)",),
}
REPORT_BACK_SECTIONS = (
    "Outputs",
    "Commands + exit codes",
    "Deviations",
    "Quality-gate self-assessment",
    "Acceptance criteria",
    "Evidence",
    "Scope / ownership",
)


def _block_yaml_violation(line: str) -> str | None:
    """Return why one example line is outside the ledger's YAML subset, or None."""
    indent = len(line) - len(line.lstrip(" "))
    if indent % 2:
        return "odd indentation"
    body = line.strip()
    if body.startswith("- "):
        body = body[2:].strip()
    key, sep, value = body.partition(": ")
    value = (value if sep else body).strip()
    if not value or value[0] in "\"'":
        return None
    value = value.split(" #", 1)[0].strip()
    if value[0] in "{[" and value not in ("{}", "[]"):
        return "flow syntax"
    if value[0] in "&*":
        return "anchor syntax"
    if value[0] == "!":
        return "tag syntax"
    return None


def check_evidence_profile(skill_dir: Path, errors: list[str]) -> None:
    for relative, tokens in EVIDENCE_PROFILE_PINS.items():
        target = skill_dir / relative
        if not target.is_file():
            continue
        target_text = " ".join(target.read_text(encoding="utf-8").split())
        for token in tokens:
            if " ".join(token.split()) not in target_text:
                fail(errors, f"{relative} missing required evidence policy: {token}")

    template = skill_dir / "templates" / "DEV_STATE_TEMPLATE.md"
    if template.is_file():
        section = markdown_section(template.read_text(encoding="utf-8"), EVIDENCE_HEADING)
        blocks = re.findall(r"^```yaml\n(.*?)^```", section or "", re.M | re.S)
        if len(blocks) != 1:
            fail(errors, "DEV_STATE_TEMPLATE.md evidence record schema needs one worked yaml example")
        for block in blocks:
            for number, line in enumerate(block.splitlines(), start=1):
                if not line.strip() or line.strip().startswith("#"):
                    continue
                problem = _block_yaml_violation(line)
                if problem:
                    fail(
                        errors,
                        f"DEV_STATE_TEMPLATE.md evidence example line {number}: {problem} "
                        "(the ledger is block-style YAML)",
                    )
            versions = re.findall(r"^\s*(?:- )?profile_version:\s*(\S+)", block, re.M)
            if not versions or any(version != EVIDENCE_PROFILE for version in versions):
                fail(
                    errors,
                    f"DEV_STATE_TEMPLATE.md evidence example must use profile_version {EVIDENCE_PROFILE}",
                )
            pr_record = block.split("\nparent_acceptance:", 1)[0]
            if "goal_completion" in pr_record:
                fail(errors, "DEV_STATE_TEMPLATE.md PR record must carry no goal-completion field")

    report_back = skill_dir / "agents" / "report-back.md"
    if report_back.is_file():
        section = markdown_section(
            report_back.read_text(encoding="utf-8"), "## Required sections (all lanes)"
        )
        names = tuple(re.findall(r"^\d+\. \*\*(.+?)\*\*", section or "", re.M))
        if names != REPORT_BACK_SECTIONS:
            fail(
                errors,
                "agents/report-back.md must keep exactly the seven required sections: "
                + "; ".join(REPORT_BACK_SECTIONS),
            )


# Issue #163: the README skill is a sibling of /dev. Unlike the dev skill, it
# is not validated by --skill-dir (which stays pinned to skills/dev); it is
# discovered through the `skills` array in .claude-plugin/plugin.json, so that
# deleting the directory while it is still listed still fails, and a stray
# skills/* directory that is not listed is an error too. The dev skill keeps
# every one of its own checks above; this block only adds coverage for the
# listed skills that --skill-dir does not already validate.
README_SKILL_REQUIRED = (
    "SKILL.md",
    "assets/README-template.md",
    "references/anti-slop.md",
    "scripts/readme_check.py",
)

SHOWRUNNER_SKILL_REQUIRED = (
    "SKILL.md",
    "runtime-compatibility.md",
    "PROJECT_CONFIG.md",
    "agent-contract.md",
    "owner-voice.md",
    "examples/example.project.json",
    "phases/audit.md",
    "phases/grants.md",
    "phases/init.md",
    "phases/intake.md",
    "phases/memory.md",
    "phases/open-milestone.md",
    "phases/pause.md",
    "phases/preflight.md",
    "phases/receive-report.md",
    "phases/request.md",
    "phases/retire.md",
    "phases/self-rotation.md",
    "phases/shared-surfaces.md",
    "phases/status.md",
    "scripts/init-project.sh",
    "scripts/memory-hindsight.sh",
    "scripts/preflight.sh",
    "scripts/project.sh",
    "scripts/trim-ledger.sh",
    "templates/FOREMAN_STATE_TEMPLATE.md",
    "templates/ORCHESTRATOR_BRIEF.md",
)


def check_listed_skills(repo_root: Path, errors: list[str], *, require_manifest: bool = False) -> None:
    plugin_json = repo_root / ".claude-plugin" / "plugin.json"
    if not plugin_json.is_file():
        # Standalone dev fixtures have no plugin. A suite must have one.
        if (
            require_manifest
            or (repo_root / "skills/readme-authoring").exists()
            or (repo_root / "skills/showrunner").exists()
        ):
            fail(errors, "missing .claude-plugin/plugin.json for suite")
        return
    try:
        data = json.loads(plugin_json.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(errors, f"cannot parse .claude-plugin/plugin.json: {exc}")
        return

    if not isinstance(data, dict) or data.get("name") != "dev":
        fail(errors, ".claude-plugin/plugin.json must name the dev plugin")
        return
    listed = data.get("skills")
    if not isinstance(listed, list):
        fail(errors, ".claude-plugin/plugin.json `skills` is not a list")
        return

    skills_root = repo_root / "skills"
    listed_dirs = set()
    for entry in listed:
        if not isinstance(entry, str) or not re.fullmatch(r"\./skills/[a-z0-9][a-z0-9-]*", entry):
            fail(errors, f"invalid plugin skill path: {entry!r}")
            continue
        if entry in listed_dirs:
            fail(errors, f"duplicate plugin skill: {entry}")
            continue
        listed_dirs.add(entry)
        skill_dir = repo_root / entry
        if skill_dir.is_symlink() or not skill_dir.is_dir():
            fail(errors, f"listed skill is missing: {entry}")
            continue
        if skill_dir.name == "dev":
            continue  # main validates the dev entry and all its required files
        entry_file = skill_dir / "SKILL.md"
        if not entry_file.is_file():
            fail(errors, f"{entry} is missing SKILL.md")
            continue
        text = entry_file.read_text(encoding="utf-8")
        frontmatter_text, frontmatter_errors = extract_frontmatter(text)
        errors.extend(frontmatter_errors)
        parsed = (
            parse_frontmatter_block(frontmatter_text, errors)
            if frontmatter_text is not None
            else {}
        )
        for field in ("name", "description"):
            if not parsed.get(field, "").strip():
                fail(errors, f"{entry} SKILL.md frontmatter missing or empty: {field}")
        if parsed.get("name") != skill_dir.name:
            fail(errors, f"{entry} SKILL.md name must match directory {skill_dir.name}")
        for markdown in sorted(skill_dir.rglob("*.md")):
            label = str(markdown.relative_to(repo_root))
            check_skill_markdown(skill_dir, markdown, label, errors)
        if skill_dir.name == "readme-authoring":
            for relative in README_SKILL_REQUIRED:
                if not (skill_dir / relative).is_file():
                    fail(errors, f"skills/readme-authoring missing required file: {relative}")
        elif skill_dir.name == "showrunner":
            for relative in SHOWRUNNER_SKILL_REQUIRED:
                if not (skill_dir / relative).is_file():
                    fail(errors, f"skills/showrunner missing required file: {relative}")

    if skills_root.is_dir():
        for child in sorted(p for p in skills_root.iterdir() if p.is_dir()):
            if f"./skills/{child.name}" not in listed_dirs:
                fail(errors, f"skills/{child.name}/ exists but is not listed in .claude-plugin/plugin.json")
    for required in ("./skills/dev", "./skills/readme-authoring", "./skills/showrunner"):
        if required not in listed_dirs:
            fail(errors, f"required suite skill not listed: {required}")


def check_skill_markdown(skill_dir: Path, markdown: Path, label: str, errors: list[str]) -> str:
    content = markdown.read_text(encoding="utf-8")
    if re.search(r"[\u3400-\u9fff]", content):
        fail(errors, f"{label} contains Chinese text")
    for ref in re.findall(r"\$\{CLAUDE_SKILL_DIR\}/([^`\s)'\"]+)", content):
        if Path(ref).is_absolute() or ".." in Path(ref).parts or not (skill_dir / ref).is_file():
            fail(errors, f"{label} references missing file: {ref}")
    scan_home_paths(content, label, errors)
    return content


def scan_home_paths(content: str, label: str, errors: list[str]) -> None:
    for pattern, description in HOME_PATH_PATTERNS:
        match = pattern.search(content)
        if match:
            fail(errors, f"{label} contains a machine-specific absolute path ({description}): {match.group(0)}")


def main() -> int:
    parser = argparse.ArgumentParser()
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--suite-root", type=Path, help="validate a staged manifest and skills together")
    target.add_argument(
        "--skill-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "skills" / "dev",
    )
    args = parser.parse_args()
    skill_dir = (args.suite_root / "skills" / "dev" if args.suite_root else args.skill_dir).resolve()
    errors: list[str] = []

    # Anchored on this script's own location, not `--skill-dir`: every call
    # site stages the Skill elsewhere but always runs this validator from the
    # project or archive root, where `en/`, `zh/`, `docs/`, and the root-level
    # markdown ship (when they ship at all -- see EXTRA_MARKDOWN_DIRS above).
    repo_root = Path(__file__).resolve().parents[1]

    for relative in sorted(REQUIRED):
        if not (skill_dir / relative).is_file():
            fail(errors, f"missing required file: {relative}")

    entry = skill_dir / "SKILL.md"
    if entry.is_file():
        text = entry.read_text(encoding="utf-8")
        # Issue #138 (F2): required fields are checked against the PARSED
        # frontmatter keys, not by substring search over the whole document —
        # a `version:` line in the body used to satisfy the old check.
        frontmatter_text, frontmatter_errors = extract_frontmatter(text)
        errors.extend(frontmatter_errors)
        parsed: dict[str, str] = (
            parse_frontmatter_block(frontmatter_text, errors)
            if frontmatter_text is not None
            else {}
        )
        if parsed.get("name") != "dev":
            fail(errors, "SKILL.md frontmatter missing: name: dev")
        for field in (
            "version:",
            "description:",
            "argument-hint:",
            "when_to_use:",
        ):
            if field.rstrip(":") not in parsed:
                fail(errors, f"SKILL.md frontmatter missing: {field}")

        # The Skill must stay model-invocable so an explicit user request made
        # during planning survives into implementation. Require the explicit
        # `false` rather than an omitted field, so a regression is visible in
        # the diff instead of hiding in a default.
        if parsed.get("disable-model-invocation") != "false":
            fail(
                errors,
                "SKILL.md must set `disable-model-invocation: false` explicitly; "
                "model invocation is required for the plan-to-implementation handoff",
            )
        when_to_use = parsed.get("when_to_use", "").strip().strip('"').strip("'")
        for phrase in ("explicitly", "after plan approval", "Do not invoke"):
            if phrase not in when_to_use:
                fail(
                    errors,
                    f"SKILL.md `when_to_use` must keep the explicit-intent trigger: {phrase}",
                )

    combined_parts: list[str] = []
    for markdown in sorted(skill_dir.rglob("*.md")):
        label = str(markdown.relative_to(skill_dir))
        combined_parts.append(check_skill_markdown(skill_dir, markdown, label, errors))

    combined = "\n".join(combined_parts)
    forbidden = {
        "~/.claude/commands/dev": "legacy command path",
        "TeamCreate": "obsolete Agent Teams setup tool",
        "TeamDelete": "obsolete Agent Teams cleanup tool",
    }
    for token, description in forbidden.items():
        if token in combined:
            fail(errors, f"found {description}: {token}")

    # The home-path guard also covers markdown that ships in the repository
    # outside the Skill payload -- `en/` and `zh/` are legacy/translated
    # command mirrors, `docs/` holds the reference docs, and root-level
    # markdown ships too. A leak there is exactly
    # as public as one inside `skills/dev/`, and the other forbidden tokens
    # above legitimately appear in these mirrors (e.g. documenting the legacy
    # `~/.claude/commands/dev` path itself), so only the home-path check
    # widens; the rest of `forbidden` stays scoped to the payload.
    #
    # Only when `--skill-dir` resolves inside `repo_root`, though: that is
    # what tells apart validating this source tree from validating a staged,
    # archived, or otherwise external tree. `install.sh`'s git-staging mode
    # runs the SOURCE checkout's validator (so `repo_root` is the source
    # repository) against a STAGED copy of the payload elsewhere (a preflight
    # checkout, a git-archive extraction, or the final stage directory) --
    # none of which is `repo_root` or under it. Scanning the source's own
    # `en/`, `zh/`, or root markdown in that case would fail an install over
    # content that was never staged and never ships as part of it. The
    # release-archive CI run stays covered: it runs the ARCHIVE's own
    # validator against the ARCHIVE's own `skills/dev`, so `--skill-dir` is
    # under that same `repo_root`.
    try:
        skill_dir.relative_to(repo_root)
        validating_source_tree = True
    except ValueError:
        validating_source_tree = False

    if validating_source_tree and not args.suite_root:
        for extra_name in EXTRA_MARKDOWN_DIRS:
            extra_dir = repo_root / extra_name
            if not extra_dir.is_dir():
                continue
            for markdown in sorted(extra_dir.rglob("*.md")):
                scan_home_paths(markdown.read_text(encoding="utf-8"), str(markdown.relative_to(repo_root)), errors)
        for markdown in sorted(repo_root.glob("*.md")):
            scan_home_paths(markdown.read_text(encoding="utf-8"), str(markdown.relative_to(repo_root)), errors)

    required_policy = (
        "Never write or modify implementation or test code directly",
        ".agent/dev-state.md",
        "pre-created, verified branch/worktree",
        "RTK",
        "coderabbit",
        "kilo",
        "github-copilot",
        "copilot-pull-request-reviewer[bot]",
        "headRefOid",
        "Default wait minutes",
        "Allow automatic review requests",
        "--trusted-reviewer",
        "false_positive",
        "review evidence alone never establishes satisfaction",
        "incomplete",
        "TRAYCER_AGENT_ID",
        "TRAYCER_EPIC_ID",
        "claude-native",
        "rtk proxy traycer",
        # Issue #89: every Traycer CLI step goes through the wrapper, which is
        # what supplies a session identity the harness did not export. A bare
        # `traycer` call loses that identity, so the route and its prohibition
        # are pinned together. `rtk proxy traycer` stays pinned because
        # `test_no_baseline_policy_token_is_ever_removed` forbids dropping a
        # baseline token; the payload now carries it as the forbidden form.
        "rtk proxy python3 ${CLAUDE_SKILL_DIR}/scripts/traycer_cli.py",
        "Never invoke `traycer` directly",
        "backend_source: supplied",
        ".agent/traycer.env",
        "never inferred",
        "identity_verification",
        "are not evidence of the caller's identity",
        # Issue #274: Traycer 2.0 removed `--surface` from `agent create`.
        # `--surface gui` stays pinned because
        # `test_no_baseline_policy_token_is_ever_removed` forbids dropping a
        # baseline token; `traycer.md` now carries it as the forbidden retired
        # flag rather than an executable option.
        "--surface gui",
        "--expect-reply",
        "--workspace-entry",
        "--carry-uncommitted",
        # Issue #274: Traycer 2.0 defaults an omitted `--profile` to `ambient`
        # (recorded as `traycer_ambient_default`). `traycer_last_used` stays
        # pinned because `test_no_baseline_policy_token_is_ever_removed` forbids
        # dropping a baseline token; `traycer.md` and the template retain it
        # solely as the legacy Traycer 1.x `profile_source` ledger label.
        "traycer_last_used",
        "schema_version",
        "communication_response_id",
        "head changed",
        "distinct agent ID",
        "lead is the sole ledger writer",
        "A trusted reviewer's status check alone never satisfies this gate.",
        # Reuse-first ladder and its safety carve-out. The carve-out is pinned
        # as a full sentence: a ladder that survives without it reads as
        # licence to delete guards in the name of minimality.
        "Reuse-first ladder",
        "lowest rung",
        "Minimizing scope must never mean removing a guard.",
        "speculative abstraction",
        # Completion-evidence discipline. `qa-agent.md` holds the canonical
        # definition of "verified"; `report-back.md` cross-references it.
        "Tool Capability Boundary",
        "executed command's actual output",
        # Issue #134: the retired `re-run the full Verification Gate` pin said
        # every lane reruns the suite by role. It is replaced, not dropped:
        # the gate result is obtained again after a fix, from each check's one
        # executor, and a lane cites CI evidence rather than repeating it.
        "obtain the full Verification Gate result again",
        "One executor per check.",
        "Check Ownership and CI Evidence",
        "never read as a pass",
        "Pending CI never triggers local execution",
        "A local pass never replaces required CI or erases a known failure.",
        "A `pull_request` checkout tests GitHub's temporary merge commit",
        # QA outcomes: absence of signal must not read as a positive result.
        # Each token pins one path by which a lane that measured nothing could
        # otherwise return a passing conclusion.
        "qa_error: no acceptance criteria",
        "qa_error: no verification executed",
        "No test framework detected",
        "Limitations are load-bearing",
        # Issue #135: the numeric gate (score >= 80, with its coverage term) is
        # retired and replaced, not dropped. Every criterion and gate check gets
        # one explicit outcome; "not executed" is carried by `inconclusive`, so
        # a criterion that could not be evaluated can no longer pass.
        "A criterion that cannot be evaluated is `inconclusive`.",
        "A required check or criterion cannot be `not_applicable`.",
        "pass / fail / inconclusive / not_applicable",
        "independent reviewer",
        "A worker demonstration satisfies only a criterion whose assigned evaluator is the demonstration",
        "Determine the outcomes.",
        "Materiality decides whether a finding blocks, not its label.",
        # The score line is a diagnostic. These pin that it is optional and
        # never decides; the validator deliberately does not require the line.
        "The health score is optional.",
        "Its absence is valid",
        "it never decides the conclusion",
        # The prototype lanes' opposing principle. Pinned positively: a guard
        # that only asserts a ladder is absent cannot be told apart from a
        # vacuous one, and no token list can enumerate every paraphrase. With
        # this pinned, adding reuse-first guidance to a prototype prompt means
        # first deleting a sentence that says the opposite.
        "Exploration favors breadth over minimality.",
        # QA must execute the whole gate, not read it. Without this the lane
        # could run the test suite, never run lint or type checks, and pass
        # with nothing recording that they had not run.
        "Account for the full Verification Gate.",
        "Reading the gate is not running it.",
        # A convenience entry point that omits a recorded command reports
        # success over something that never ran - the same defect one layer up.
        "may be used only when it is known to run every recorded command",
        # Report-back enforcement at the adapter layer. The same defect class
        # one transport down: a lane that never replied is not a lane that had
        # nothing to say. Each token pins one way the enforcement could be
        # softened back into prompt-level etiquette.
        "Absence of a report is not a report.",
        "the same verdict, not a lesser case",
        "report_back: incomplete",
        # Without this, seven empty headings satisfy a presence check.
        "A heading with no content under it is a missing section",
        # The role-specific close-outs are the obvious escape hatch: a QA lane
        # posting its PR comment and replying nothing must not read as reported.
        "never substitute for the seven required sections",
        # The empty-heading rule closed one hole and opened a smaller one: what
        # counts as content was itself a judgment, so two leads could reach
        # different verdicts on the same reply. This is the mechanical floor.
        "at least one line containing a non-whitespace character",
        # "Read until the transport declares completion" is unbounded, so the
        # `truncated` cause was unreachable in the exact state it exists for.
        "Paging must be bounded",
        # Termination decides whether section inspection is permitted;
        # completed reads still need correlation and section evidence.
        "Termination decides whether section inspection is permitted",
        # The cause taxonomy was right and ran too late: an empty read reached
        # the shape branch as `malformed`, or stalled as `truncated`, when what
        # happened was that nothing arrived. Precedence is part of the
        # taxonomy - two adapters deriving it independently is how they drift.
        "An empty read is never evidence of a reply's shape.",
        # The other half of that sentence used to say "or of its transport",
        # which the termination field falsified: the condition that ended an
        # empty read is exactly transport evidence, and is why it is recorded.
        "What an empty read *is* evidence of is its own transport",
        # Three adapters instructed recording a verdict and cause into a ledger
        # with no field for either, so every lead would have invented a shape.
        # The cause is the half that selects the remedy; a verdict without one
        # records that something failed and discards what to do about it.
        "A `report_back: incomplete` with a null cause is an invalid record.",
        # And the clean lane records too, or "reported and verified" and "never
        # checked" are the same absence - this contract's own failure mode.
        "A lane is never `complete` by never having been looked at.",
        # The cause is lossy on purpose - three conditions collapse to
        # `truncated` - so the condition itself is kept for diagnosis. The
        # verdict and cause use the full mapping of observed inputs.
        "report_back_termination",
        "derive the verdict and cause from the full mapping",
        # The ledger recorded `report_back_termination: null` for an absent
        # lane on the reasoning that no read had run - while `contract.md` said
        # nothing can be known to be absent without looking. Two documents, one
        # head, contradicting each other on the one row the drift guard did not
        # cover. Absence is a result of reading, and a cut read establishes none.
        "Absence is established by reading, not instead of reading",
        "has not established absence",
        # Issue #54: the lead-to-user reply contract. Pinned verbatim so the
        # cap, its scope over prose only, and the third-party-agnostic
        # composition note cannot be paraphrased away from the approved plan.
        "aim under 100 words",
        "The cap counts prose, not required structured artifacts.",
        "never claims a task-requirements override",
        # Issue #57: Graft adapter pinned optional evidence. Pinned verbatim so the
        # evidence-or-recorded-unavailability gate, the graft init ban, the approved
        # queries list, the degraded-path requirement, and the ledger fields cannot
        # be paraphrased away from the approved plan.
        "Never an execution backend.",
        "never `graft init` in managed projects",
        "graph_evidence: unavailable",
    )
    for token in required_policy:
        if token not in combined:
            fail(errors, f"missing required custom policy: {token}")

    # `required_policy` is matched against every Skill markdown file
    # concatenated, so a token surviving in one file satisfies it for all.
    # That is too weak wherever the invariant is "each of these files carries
    # this in its own right": deleting the sentence from one lane still passes
    # while a sibling lane holds it up. The doc-assertion tests check per file,
    # but `.gitattributes` export-ignores `tests`, so CI's archive validation
    # runs this script without them and the validator is the only guard there.
    per_file_policy = {
        "agents/worker-new.md": (
            "Reuse-first ladder",
            "Minimizing scope must never mean removing a guard.",
            "${CLAUDE_SKILL_DIR}/graft.md",
            "rtk proxy graft callers",
            "rtk proxy graft grep",
            "graph_evidence: unavailable",
            "trace callers manually",
            "search manually with `rg`",
            # Issue #34: challenging the assignment extends the ladder's
            # posture to the envelope itself. Same token in every lane prompt
            # so one file dropping it cannot hide behind a sibling holding it.
            "Challenging the specification is in scope",
            "specification defect found before implementation beats a faithful implementation of a flawed spec",
        ),
        "agents/worker-fix.md": (
            "Reuse-first ladder",
            "Minimizing scope must never mean removing a guard.",
            "${CLAUDE_SKILL_DIR}/graft.md",
            "rtk proxy graft grep",
            "graph_evidence: unavailable",
            "search manually with `rg`",
            "Challenging the specification is in scope",
            "specification defect found before implementation beats a faithful implementation of a flawed spec",
        ),
        "agents/worker-prototype-frontend.md": (
            "Exploration favors breadth over minimality.",
        ),
        "agents/worker-prototype-backend.md": (
            "Exploration favors breadth over minimality.",
        ),
        # Report-back enforcement is per-file by nature: `contract.md` is
        # backend-neutral, so both adapters must carry it in their own right.
        # A combined match would let one adapter hold it up for the other.
        "backends/contract.md": (
            "Absence of a report is not a report.",
            "report_back: incomplete",
            "never substitute for the seven required sections",
            "at least one line containing a non-whitespace character",
            "Paging must be bounded",
            "Termination decides whether section inspection is permitted",
            "An empty read is never evidence of a reply's shape.",
            "no correlated reply after `completed` is `absent`",
            "A verified report is recorded too, not only a failed one.",
            "Record the terminating condition, and derive the verdict and cause from the full mapping.",
            "still ran a bounded read",
            # Issue #58: Child-harness capability checklist. Pinned per file so
            # deleting any of these from `contract.md` fails the validator
            # rather than the doc-assertion tests alone (`tests/` is
            # export-ignored; archive extractions have no test layer).
            "## Child-harness capability checklist",
            "receive-capable GUI surface",
            "Tooling on PATH",
            "Shared-filesystem read of resolved Skill files",
            "Replies in seven-section shape on arrival surface",
            "remedy is a different route, never a trimmed prompt",
            # Issue #38 / #215: ADR-009 read-only guard rule (amended 2026-11-05)
            # recorded here so the delegated lanes read it at the point of use.
            # Must not name the rejected credential layer from ADR-008 as a control.
            "No static AST guard is adopted in this repository.",
            "asserts the absence of mutating tokens, mutating phrases and bare pushes",
            # Issue #89: a lead that is not Claude Code has no native path, and
            # its harness is read from Traycer rather than assumed.
            "A lead whose harness is not Claude Code selects `traycer` or records `incomplete` and stops.",
            "`claude-native` is never available to it",
            "`lead.harness` is recorded from the Traycer agent list, never inferred.",
            "backend_source: supplied",
            "Sources are never mixed",
            "Never invoke `traycer` directly, and never through a bare `rtk proxy traycer`.",
            "with neither environment identifier present",
            "A partial environment (exactly one identifier) is a host defect",
            "the file never recovers it",
            # Issue #34: the open-questions element in the envelope list, plus
            # the two clauses that keep it honest — never mandatory (a
            # manufactured question trains the lane to skim), and the
            # expectation it puts on the receiving lane. Scoped to this file so
            # the list itself cannot lose the element while the clause below
            # survives elsewhere.
            "acceptance criteria, the lead's open questions, plan-approval requirement",
            "not a required field",
            "must not manufacture uncertainty",
            "specification defect found before implementation beats a faithful implementation of a flawed spec",
            # Issue #125 (round 2): the provider-neutral assignment envelope
            # carries the lead's effective `GH_CONFIG_DIR` (literal
            # "default" when unset) so the lane's pre-write
            # `check-gh-account` verifies the same login the lead used.
            "literal `\"default\"` when unset",
            "check-gh-account",
        ),
        # The ledger is the other half of Issue #3's "recorded in
        # .agent/dev-state.md": a contract pointing at a field that does not
        # exist is not a recorded verdict.
        "templates/DEV_STATE_TEMPLATE.md": (
            "report_back_cause",
            "A `report_back: incomplete` with a null cause is an invalid record.",
            "A lane is never `complete` by never having been looked at.",
            "report_back_termination",
            "termination, reply correlation, and section presence",
            "Every bounded read records how it ended",
            # Issue #85: ledger profile and validator (ADR-015).
            "ledger_profile:",
            "No anchors",
            "No tags",
            "no flow syntax",
            # Issue #85: SOP references to validator.
            "If validation fails",
            "report the named error to the user",
            # Issue #89: the ledger must be able to say which source the
            # identity came from.
            "`supplied` (the detector chose `traycer` from identifiers in `.agent/traycer.env`)",
            "identity_verification",
            "`self_source_and_worktree_match`",
            "additive under `schema_version: 2`",
            # Issue #33: a bypass recorded against a PR number alone lets the
            # same debt be re-hidden behind a later, partially-reviewed head.
            "the exact unreviewed commit range",
            "<reviewed-head>..<merged-head>",
            # Reviewer-converged fix (CodeRabbit + internal review): when no
            # review ever completed on the PR there is no reviewed head, so
            # the range degenerates to empty unless the base-head form is
            # pinned as the other required case.
            "<base-head>..<merged-head>",
            # Issue #26: the ledger field that actually records whether a
            # closed Issue's acceptance criteria were checked against merged
            # code, and the sentence that forecloses auto-closure as a
            # substitute for checking.
            "Post-merge verification record schema",
            "merge_sha",
            "gate_result",
            "criteria_verdict",
            "Auto-closure by a merge keyword is never evidence of completion",
            # Issue #48: the ledger half of the rate-limit breakpoint — the
            # count, the no-family home, the substitution record, the families
            # that keep distinctness re-checkable, and that it is not bypass
            # debt. Fields are pinned one by one, never by list adjacency.
            "`consecutive_rate_limits`",
            "`external_reviewer_unavailable`",
            "`external_review_substitutions`",
            "external_reviewer_unavailable: rate_limited",
            "only a completed review or an explicit non-rate-limit decline from that reviewer resets it to 0",
            "it is the ledger record of the still-`pending` gate",
            "the model families of the substitute, the implementation worker, the QA lane, and the internal reviewer",
            "A substitution is a completed review, not an `approved_bypasses` or `review_debt` entry.",
            # Issue #73: the snapshot side of lane close-out. Every clause
            # pins one way the gauge could be softened away from its
            # fail-closed contract.
            "Inventory record schema",
            "the inventory **is** the scope boundary",
            "cleanup acts only on inventory rows",
            "landed-eligible-and-approved",
            "Removing a worktree still goes through",
            "review-tier rows",
            "Workspace-debt gauge record",
            "`python3 ${CLAUDE_SKILL_DIR}/scripts/workspace_debt.py`",
            "Two `unavailable`",
            "A zero count",
            # Issue #112: the idle-timeout inventory fields. Each clause pins
            # one way the idle archive could be softened: a clock the lead
            # does not keep, an open request cleared before it is answered,
            # or an absent field read as "none".
            "### Idle-timeout fields (Issue #112)",
            "`archived-idle-timeout`",
            "The lead writes it on every send",
            "on every reply received from it",
            "removed only when that request is answered",
            "row is blocked from archiving (`open_requests_unknown`)",
            "it is idle for more than 60 minutes, `open_requests` is `[]`",
            "(`open_requests_malformed`)",
            "is blocked (`shell_unmatched`)",
        ),
        # Issue #33: the gate's own bypass path had become the routine path
        # because a review invalidated by the author's own fix-commit push
        # read as "unavailable". These tokens pin the scope narrowing and the
        # commit-range requirement in the file that states the policy itself.
        "phases/external-review.md": (
            # Issue #82: the ask-once contract. The contract is the
            # single piece of SOP prose that keeps the unknown-bot
            # surface from becoming a re-ask every PR, and it has
            # three discrete outcomes whose wording names the
            # recording site. Each token below is a single
            # per-outcome load-bearing sentence: deleting the
            # trust → ... line, or the ignore → ... line, or the
            # decide later → ... line, fails the validator closed
            # rather than degrading silently. The pair
            # (`Pending reviewer decisions`, "not re-asked") is the
            # no-re-ask rule the contract needs to function; the
            # `once per repository` sentence is the rule's scope.
            "Ask once about unknown review bots, record the answer",
            "asks the user **once per repository**",
            "trust → `Additional reviewer identities`",
            "ignore → `Ignored reviewers`",
            "decide later → a `Pending reviewer decisions` line",
            "A login already listed under `Pending reviewer decisions` is **not re-asked**",
            "The lead never adds an identity without the user's answer",
            "never for a review that arrived and was invalidated by the author's own response",
            "obligates a re-request at the new head, not a bypass",
            "the exact unreviewed commit range",
            "<base-head>..<merged-head>",
            # Issue #48: the rate-limited retry loop's only automatic exit was
            # the deadline choices. These pin the threshold, the per-reviewer
            # count and what resets it, the backend-neutral fallback chain,
            # the family-distinct substitute (never the internal reviewer's
            # seat), the seat and required-check limits, and the new-head
            # path. The Result Routing clause that lets a completed
            # substitution reach `clear` (without it the substitute cannot
            # reach APPROVE) is pinned in its own section below.
            "After 3 consecutive rate-limited responses to review requests on the same PR",
            "send that reviewer no further retries",
            "external_reviewer_unavailable: rate_limited",
            "The count is kept per PR per reviewer, across heads and wait episodes",
            "Only a completed review or an explicit non-rate-limit decline from that reviewer resets the count",
            "an acknowledgement or a processing or in-progress reply neither resets nor increments it",
            # An in-place edit reporting a new event is a new response;
            # counting it once would freeze a single-comment reviewer at 1.
            "An in-place edit that reports a new rate-limit event counts as a new rate-limited response",
            "a reviewer that reports each rate limit by editing a single summary comment still reaches the threshold",
            "a new event is a new head, a new limit window or reset time, or a response to a new review request (a retry, or the re-request the Head-Commit Invariant obligates)",
            "Only a re-render of the same event (same head, same window, no new request) does not count again.",
            # Issue #69: whether an unrequested rate-limit at a new head counts.
            "An automatic rate-limit report at a new head, with no explicit request from the lead, counts once toward the threshold",
            "so a rate-limited response to it counts as well",
            "The breakpoint is an exit from the retry loop, not a bypass",
            "The review fallback chain is the ordered set of available reviewer routes the lead can dispatch on the selected backend",
            "on Traycer, the agent selection guide's review routes",
            "on Claude-native, any distinct-family reviewer the lead can actually dispatch",
            # Issue #69: the fresh-identity requirement was unpinned; a
            # substitute that reuses an existing seat adds no diversity.
            "The substitute is a fresh identity whose model family differs from the implementation worker, the QA lane, and the internal reviewer",
            "never reuses the internal reviewer's seat",
            "never falls back to the bypass or to a same-family reviewer",
            "the lead never bypasses unilaterally",
            "deadline choice 2 (an explicit re-request) and choice 3 (a user-approved bypass) remain available",
            "apply the Head-Commit Invariant to it as to any review",
            "satisfies the external gate as a review, not a bypass",
            "creates no review debt",
            "It fills only the rate-limited reviewer's seat",
            "every other expected reviewer still gates",
            "still dispatch the substitute as review evidence; it does not fill that seat",
            "the breakpoint does not unblock merge",
            "this SOP never overrides GitHub branch protection",
            "the substitution record, not the inspector, fills its seat",
            "so distinctness stays re-checkable",
            "reconcile its findings normally",
            "the substitution record stands",
            "The count carries across heads for the same PR and reviewer.",
            "that re-request is not a retry",
            "After a breakpoint has fired on that PR for that reviewer, the count is already at or above the threshold",
            "dispatches a fresh substitute for the new head without a second retry cycle",
            # The Result Routing clause itself is pinned by a section-scoped
            # check (RESULT_ROUTING_PINS below): the "no finding, the
            # substitute's included, is blocking or awaiting disposition"
            # wording also appears in the Rate-limit breakpoint section, so
            # whole-file matching could not tell if the routing line were
            # deleted.
            #
            # Issue #82 / round-3 coverage pins (QA M6): the four new
            # Known-identities bullets in the Default Policy. Each
            # bullet is one load-bearing per-reviewer contract line
            # naming the login, the check (if any), and the
            # push-re-review behavior. Deleting any one bullet
            # (or the `github-actions[bot]` non-addition) fails
            # the validator closed. QA mutation M6 previously
            # deleted all four and passed every suite.
            "**Gemini Code Assist** — review (`gemini-code-assist[bot]`). Comment-only (no published check-run app)",
            "**Greptile** — review (`greptile-apps[bot]`) and check (app slug `greptile-apps`)",
            "**Sourcery** — review (`sourcery-ai[bot]`) and check (app slug `sourcery-ai`)",
            "**Qodo** — review (`qodo-code-review[bot]`, `qodo-free-for-open-source-projects[bot]`)",
            "`github-actions[bot]` is shared by every workflow and is not a stable identity",
            # Issue #82: the ask-once contract is pinned above;
            # the four Known-identities bullets above are the
            # M6 coverage fix.
        ),
        # Issue #33: without a named retro line, repeated bypass across
        # rounds was only ever visible per-PR, never as a pattern.
        "phases/phase5.md": (
            "External-Review Bypasses",
            "reported explicitly, including `0`",
            # Issue #69: substitutions are reported next to bypasses, kept
            # separate because a substitution is a completed review.
            "also report the count of rate-limit breakpoint substitutions this round",
            "Keep it separate from the bypass count: a substitution is a completed review, not a bypass",
            # Issue #26: the retro reads post-merge verification records
            # rather than re-running the check phase4.md already performed.
            "### Post-Merge Verification",
            "post-merge verification records",
        ),
        # Issue #26: nothing re-examined merged code against the closed
        # Issue's acceptance criteria, and a merge keyword's auto-closure was
        # read as completion evidence. These tokens pin the unconditional
        # step, its non-gate status, and the sentence that names the hazard.
        "phases/phase4.md": (
            "Post-Merge Verification (unconditional)",
            "This is not a merge gate",
            "the merge commit's tree hash",
            # Issue #134: the comparison is against the actual tested subject
            # (GitHub's merge ref under a pull_request checkout), not the head.
            "the tree hash of the **actual tested subject**",
            "obtain the full recorded Verification Gate result",
            "A scoped recheck never replaces the full gate here.",
            "Auto-closure by a merge keyword is never evidence of completion",
            "merge_sha",
            "gate_result",
            "criteria_verdict",
            "${CLAUDE_SKILL_DIR}/graft.md",
            "rtk proxy graft callers",
            "graph_evidence: unavailable",
            "trace dependents manually",
            "Graph output = static evidence, never execution confirmation",
            # Issue #48: the rating is decided here, so a completed current-head
            # substitution must route as `clear` here too, not only in the gate.
            "whose only open seats are filled by a completed, current-head substitution routes as `clear`",
            # Issue #69: triage must name a completed substitute's findings.
            "and every finding of a completed current-head substitute review",
            "per **Rate-limit breakpoint** in the external-review gate",
            "no finding, the substitute's included, is blocking or awaiting disposition",
            "a substitute at an older head does not count",
            "a completed, current-head substitute review with a blocking finding → REQUEST CHANGES",
            "Any other `pending`, or `incomplete`, external review → do not merge",
            "a `pending` routed as `clear` by a completed, current-head substitution counts",
            # Issue #73: lane close-out step 5 in Post-Merge Verification.
            # Each clause pins one way the close-out could be softened
            # away from the user-approved-amendment contract.
            "Lane close-out (unconditional)",
            "the inventory",
            "anything off the inventory",
            "Archive the lane's worker, QA, and reviewer agents",
            "landed-eligible",
            "`python3 ${CLAUDE_SKILL_DIR}/scripts/workspace_debt.py`",
            "Quote the gauge and write the cleanup line",
            "never quote a zero from a null",
        ),
        "phases/phase1.md": (
            "### B.0 Document-first mode (Situation A only)",
            "**Extract before asking.**",
            "Each item cites the document section it came from",
            "Present the proposed list and the gap list together, and **state both counts**",
            "Then ask only the gaps, one question at a time",
            "The B.3 stress-test runs for every module",
            'the Step C gate still requires the user to press "satisfied" before the next module',
            "the user can reopen any of them at the Step C gate",
            "**The document is never rewritten.**",
            "**with their citations**",
        ),
        "phases/phase2.md": (
            "${CLAUDE_SKILL_DIR}/graft.md",
            "rtk proxy graft callers",
            "graph_evidence: unavailable",
            "trace dependents manually",
        ),
        "SKILL.md": (
            "the lead reconciles the merged tree and re-confirms the closed Issue's acceptance criteria",
            # Issue #89: the Execution Backend section names the supplied source.
            "backend_source: supplied",
            "never available to a lead whose harness is not Claude Code",
            "${CLAUDE_SKILL_DIR}/reply-contract.md",
        ),
        # Issue #54: the reply contract's own pinned sentences, held in the one
        # file that defines them rather than only in the combined-text check
        # above, so deleting this file's content and leaving the tokens
        # elsewhere cannot pass silently.
        "reply-contract.md": (
            "aim under 100 words",
            "The cap counts prose, not required structured artifacts.",
            "never claims a task-requirements override",
            "Phase 1's progress breadcrumb",
            "Phase 3's Backend-Neutral Task Board",
            "Phase 4's review rating",
            "Phase 5's retro and technical-debt-sweep templates",
            # Issue #73: the cleanup-line contract. Each clause pins the
            # structured shape so the line never degrades to prose.
            "Cleanup line and consolidation offer",
            "Cleanup: retired",
            "Still open:",
            "Not mine:",
            "Threshold: debt",
            "Consolidation:",
            "Approve the deletion batch?",
            # Issue #112: the idle-timeout procedure. Each clause pins one
            # fail-closed or report-only rule the lead follows at its turn
            # boundary.
            "### 7.3 Idle timeout at turn boundaries (Issue #112)",
            "rtk proxy python3 ${CLAUDE_SKILL_DIR}/scripts/inventory_reconcile.py",
            "The script is **report-only**: it never archives, stops, deletes or messages anything.",
            "act on nothing this turn",
            "an unavailable report is never read as zero findings",
            "idle for **more than** 60 minutes (exactly 60 is not due)",
            "It never marks the agent's work done and never deletes its worktree.",
            "naming every open request",
            "Never archive or stop it.",
            "The lead writes it on every send to that agent and on every reply received from it.",
            "it removes the entry only when that request is answered",
            "`lead.agent_id` and `execution.traycer_agent_id` must both equal `--lead-agent-id`",
            "the lead acts on nothing and reports it",
            "Foreman's 4-hour close-out of a finished lane stays separate from this 60-minute idle archive (SDP D7.1 item 4)",
            "`counts.agents: not_applicable`",
            "counts as `archived` for § 7's `Still open` exclusion",
            "never marked `cleaned` or `removed` here",
            "with a non-blank `id` and `what`",
        ),
        # Each adapter must state its own bound; `contract.md` requires one to
        # exist but cannot supply a page size or a timeout for a transport it
        # does not know. An adapter naming no bound has not implemented observe.
        "backends/traycer.md": (
            # Issue #89: the wrapper route, the identity file format and its
            # acquisition rule, and the preflight self-check that catches a
            # wrong supplied pair mechanically.
            "rtk proxy python3 ${CLAUDE_SKILL_DIR}/scripts/traycer_cli.py",
            "Never invoke `traycer` directly",
            ".agent/traycer.env",
            "export TRAYCER_AGENT_ID=",
            "export TRAYCER_EPIC_ID=",
            "git-ignored or excluded",
            "never guesses an id",
            "Never derive an id from a path guess, a directory name, or another agent's record.",
            "ask the user once and stop until answered",
            # The CLI derives its self marker and caller block from the supplied
            # identifiers, so neither can catch a wrong pair. Pinned as a
            # statement, with the two independent checks that replace them.
            "are not evidence of the caller's identity",
            "**(a) Self-source comparison.**",
            "This is mandatory whenever the source exists, including when the id came from the user's message.",
            "**(b) Row corroboration.**",
            "`folderPaths`",
            "`harnessId`",
            "its `harnessId` must be the harness the lead itself knows it is running on",
            "the identity is wrong, and the lead deletes or corrects `.agent/traycer.env` before anything else",
            "(b) alone is the floor and the ledger records that",
            "When neither can be made, the result is `incomplete`.",
            "(b) cannot distinguish two agents that share one worktree and one harness",
            # The two checks reduce the chance of accepting a wrong pair; they
            # do not eliminate it, and the prose must not promise more.
            "establishes the agent id when a self-identity source exists",
            "corroborates it and is the weaker of the two",
            "reduce, and do not eliminate, the chance of accepting a wrong pair",
            "row corroboration accepts a wrong id that belongs to an agent sharing the lead's worktree and harness",
            "Read-only QA and review lanes that share a checkout with the lead are the realistic way this happens.",
            "A lead verified by `worktree_match` alone says so to the user in its first status reply.",
            "the Preflight step 3 identity checks",
            "identity_verification",
            # A partial environment is a host defect, not something the lead
            # repairs by editing its own environment.
            "a partial environment cannot be recovered by the file",
            "reports the partial environment to the user as a host defect",
            "It never sets or unsets `TRAYCER_AGENT_ID` or `TRAYCER_EPIC_ID` itself to make the file apply.",
            "verified live for Codex and OpenCode leads",
            "report_back: incomplete",
            "Quality-gate self-assessment",
            "Bound that read.",
            "Classify `absent` before anything else.",
            # Issue #48: the no-heuristics rule stays; the breakpoint is carved
            # out as an SOP exit so the two do not read as a contradiction.
            "Do not add cost, rate-limit, or performance routing heuristics.",
            "is a documented SOP exit, not a routing heuristic",
            # Issue #112: the listing has no idle signal; the reconcile and
            # its procedure are named here so the pointer cannot drift.
            "**Idle timeout (Issue #112).**",
            "`agent list --json` carries no last-activity timestamp",
            "${CLAUDE_SKILL_DIR}/scripts/inventory_reconcile.py",
        ),
        "backends/claude-native.md": (
            "seven required sections",
            "Bound the read",
            "Classify `absent` before anything else",
        ),
        # Issue #34: these two keys are declared a second time above the
        # report-back enforcement block; a dict literal keeps the last
        # declaration, so this entry is the one that runs. The open-questions
        # tokens live here for that reason — a pin in the shadowed entry would
        # pass a validator that never reads it.
        "agents/report-back.md": (
            "never substitute for the seven required sections",
            # The upstream half of Deviations: flagged before the departure,
            # not only after it.
            "including departures from the specification as written",
            "*before* departing from it",
        ),
        "agents/qa-agent.md": (
            "seven required sections",
            "${CLAUDE_SKILL_DIR}/graft.md",
            "rtk proxy graft callers",
            "graph_evidence: unavailable",
            "trace manually with `rg`",
            "Graph output = static evidence, never execution confirmation",
            # Issue #34: the QA lane reads the specification first, so it is
            # the lane most likely to find it wrong. Its sentence grades
            # against the criteria as written and still reports the
            # disagreement — the objection waives nothing.
            "Challenging the specification is in scope",
            "specification defect found before the next round beats a faithful pass over a flawed spec",
            "the objection waives nothing",
        ),
        "graft.md": (
            "Never an execution backend.",
            "never `graft init` in managed projects",
            "graph_evidence: unavailable",
        ),
        # Issue #82: the template's External Review Policy
        # section is the recording site for a freshly created
        # `PROJECT_CONTEXT.md`. The `Pending reviewer decisions`
        # line and the ask-once outcomes must be present so
        # initializing repos carry the contract forward. The QA
        # round 1 M4 mutation showed deleting the template line
        # (or any one outcome) passed both the validator and
        # the unit suite, so each token is pinned here.
        "templates/PROJECT_CONTEXT_TEMPLATE.md": (
            "External Review Policy (optional)",
            "**Pending reviewer decisions**: none",
            "`Ignored reviewers` takes precedence over every other setting",
        ),
        # Issue #75: multi-account routing is a verification-only layer, so
        # each token pins one way the layer could otherwise drift back into
        # silent credential persistence or auto-routing. The skill describes
        # the recommended routing layer; it never performs it.
        # Issue #75 (round 2): the `gh` credential helper does NOT select a
        # token per remote path; the account comes from the `gh` config in
        # effect. Tokens below pin that boundary so the false claim cannot
        # be re-introduced.
        "phases/repository-context.md": (
            "## Multiple GitHub accounts on one host",
            "The skill never chooses the account and never\npersists host or credential state.",
            "reported back in the\nsame turn they are made",
            "no\naccount is switched automatically, no token is duplicated silently",
            "asks the user to approve the host\nchanges that follow",
            "credential.https://github.com.useHttpPath=true",
            "credential.https://github.com/<ORG>.username=<login>",
            # The account comes from the `gh` config in effect (or the
            # project GH_CONFIG_DIR), NOT from `credential` username keys.
            "the one held by\n  the `gh` config in effect for that shell",
            "no separate per-path token lookup",
            "does **not**\n  select the account under the `gh` helper",
            "fails closed instead of silently\n  pushing as the wrong account",
            "git-credential-manager",
            "GH_CONFIG_DIR` to a project-scoped config directory",
            "(or `\"default\"`)",
            "Seeding\n  that directory by piping a token from an existing login is credential\n  persistence",
            "includeIf \"gitdir:/path/to/work\"",
            "Absence\nof a test is not a pass",
            "carried\ninto the worker, QA, and reviewer assignment envelopes",
            "`dev_config.py create --no-exclude`",
            # Round 2: Phase 2's new-project bootstrap does `gh repo create --clone`,
            # not `git init`; wording pinned on the `once Phase 2's bootstrap has\nproduced a repository`
            # form rather than a literal `git init` step.
            "Once Phase 2's bootstrap has\nproduced a repository",
            "Cross-reference #37, the SSH half",
            "this section\n  is the HTTPS and `gh` CLI half, and the two land or cross-reference\n  together.",
        ),
    }
    for relative, tokens in SWAP_EVIDENCE_PINS.items():
        per_file_policy[relative] = per_file_policy.get(relative, ()) + tokens
    for relative, tokens in CHECK_OWNERSHIP_PINS.items():
        per_file_policy[relative] = per_file_policy.get(relative, ()) + tokens
    for relative, tokens in sorted(per_file_policy.items()):
        target = skill_dir / relative
        if target.is_file():
            target_text = target.read_text(encoding="utf-8")
            for token in tokens:
                if token not in target_text:
                    fail(errors, f"{relative} missing required policy: {token}")

    # Issue #69: the Result Routing clear-condition shares its wording with the
    # Rate-limit breakpoint section, so per_file_policy's whole-file matching
    # would still pass after the routing line itself was deleted. Pin it inside
    # the `## Result Routing` section, so the validator fails on its own (the
    # export-ignored `tests/` are absent from archive validation).
    external_review = skill_dir / "phases" / "external-review.md"
    if external_review.is_file():
        routing_body = markdown_section(
            external_review.read_text(encoding="utf-8"), "## Result Routing"
        )
        if routing_body is None:
            fail(errors, "phases/external-review.md missing required section: Result Routing")
        else:
            routing_text = " ".join(routing_body.split())
            for token in RESULT_ROUTING_PINS:
                if token not in routing_text:
                    fail(
                        errors,
                        f"phases/external-review.md Result Routing missing required policy: {token}",
                    )

    # Issue #54: SKILL.md must hook the reply contract in BOTH required
    # sections (Session State Anchor + Global Rules), not merely anywhere in
    # the file. per_file_policy above is unscoped substring matching, so a
    # reference living in only one location still passes it. This check is
    # scoped per section so the validator itself fails when either hook is
    # missing, including when tests/ is absent (the export-ignored half of
    # the test-driven guarantee).
    skill_md = skill_dir / "SKILL.md"
    if skill_md.is_file():
        skill_text = skill_md.read_text(encoding="utf-8")
        anchor = markdown_section(
            skill_text, "## ⚓ Session State Anchor (execute on every user message)"
        )
        global_rules = markdown_section(skill_text, "## Global Rules")
        reply_token = "${CLAUDE_SKILL_DIR}/reply-contract.md"
        if anchor is None:
            fail(errors,
                "SKILL.md missing required section: Session State Anchor")
        elif reply_token not in anchor:
            fail(errors,
                 f"SKILL.md Session State Anchor missing required hook: {reply_token}")
        if global_rules is None:
            fail(errors,
                "SKILL.md missing required section: Global Rules")
        elif reply_token not in global_rules:
            fail(errors,
                 f"SKILL.md Global Rules missing required hook: {reply_token}")

    # Issue #54: the reply contract governs only the Tech Lead's own replies
    # to the user — never a delegated lane's prompt. The test suite enforces
    # this on a flat `agents/` glob, but `tests/` is export-ignored (see
    # `.gitattributes`) so archive extractions carry no test, and the gate
    # was only structurally guaranteed in-repo. Mirror the invariant at the
    # validator level so the archive's check is the same as the in-repo one.
    # Recursive so a future nested layout cannot smuggle a reference past
    # either layer. Each offending file is named in its own error so the
    # author does not have to grep to find the offender.
    # Matches the bare `reply-contract.md` token (same as the test) — both
    # the variable form `${CLAUDE_SKILL_DIR}/reply-contract.md` and a bare
    # filename reference are equivalent expressions of the same forbidden
    # cross-reference.
    agents_dir = skill_dir / "agents"
    if agents_dir.is_dir():
        for path in sorted(agents_dir.rglob("*")):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if "reply-contract.md" in text:
                fail(
                    errors,
                    f"agents/{path.relative_to(agents_dir)} references "
                    f"reply-contract.md; the contract governs only the lead's "
                    "replies, never a delegated lane's prompt",
                )

    detector = skill_dir / "scripts" / "detect_execution_backend.py"
    if detector.is_file():
        detector_text = detector.read_text(encoding="utf-8")
        if "shutil.which" in detector_text or "command -v" in detector_text:
            fail(errors, "backend detector must not probe binary presence")

    # `required_policy` above is matched against the Skill's own markdown, so it
    # structurally cannot pin a sentence in the repo-root `PROJECT_CONTEXT.md`.
    # Routing policy lives there and outranks the agent selection guide in the
    # adapter's resolution order, so a silent revert re-overrides newer policy
    # with a stale route. Anchored on `repo_root` (this script's own location,
    # not `--skill-dir`) for the same reason as the home-path scan above:
    # every call site stages the Skill elsewhere but always runs this
    # validator from the project or archive root, where the file ships.
    # Absence fails closed — an unreadable policy is not a satisfied one.
    project_context = repo_root / "PROJECT_CONTEXT.md"
    if not project_context.is_file():
        fail(errors, "missing required file: PROJECT_CONTEXT.md")
    else:
        project_text = project_context.read_text(encoding="utf-8")
        # Issue #82 / #117: the project's own
        # `PROJECT_CONTEXT.md` External Review Policy must
        # carry the `Pending reviewer decisions` line so the
        # ask-once contract has a recording site. Without
        # this pin, removing the line from the live policy
        # would drop the decide-later outcome and the
        # no-re-ask rule would have no place to land; the
        # QA round 1 M5 mutation showed the absence.
        if "**Pending reviewer decisions**" not in project_text:
            fail(
                errors,
                "PROJECT_CONTEXT.md External Review Policy must "
                "carry the `Pending reviewer decisions` line "
                "(Issue #82 ask-once contract)",
            )
        if "**Pending reviewer decisions**: none" not in project_text:
            fail(
                errors,
                "PROJECT_CONTEXT.md External Review Policy must "
                "carry the `Pending reviewer decisions: none` line "
                "(Issue #82 ask-once contract; a value other than "
                "`none` is a runtime decision recorded per-login "
                "below the line, never a replacement for it)",
            )
        # Round-3 coverage pin (QA M8): the External Review
        # Policy values are load-bearing (Issue #117):
        # `Required reviewers: kilo` (Kilo is the reviewer of
        # record) and `Ignored reviewers: coderabbit` (CodeRabbit
        # is summary/walkthrough-only, not review evidence).
        # QA mutation M8 previously reverted the section to
        # `Required: none` / `Ignored: none` and passed every
        # suite. Pin each value so a silent revert fails closed.
        # Issue #154 (AC-4): `kilo` must be among the required
        # reviewers; a multi-source list is a valid policy, so the
        # pin is membership in the parsed list, not the exact line.
        if "kilo" not in (parse_required_reviewers(project_text) or []):
            fail(
                errors,
                "PROJECT_CONTEXT.md External Review Policy must "
                "set `Required reviewers: kilo` (Issue #117: Kilo "
                "is the reviewer of record)",
            )
        errors.extend(check_required_reviewer_policy(project_text))
        if "**Ignored reviewers**: coderabbit" not in project_text:
            fail(
                errors,
                "PROJECT_CONTEXT.md External Review Policy must "
                "set `Ignored reviewers: coderabbit` (Issue #117: "
                "CodeRabbit is summary/walkthrough-only)",
            )
        # Round-3 coverage pin (QA M7): the CHANGELOG.custom.md
        # `Unreleased (v2.1.2)` entry must record the Issue
        # #82/#117 switch (added reviewers, ask-once contract,
        # Kilo summary evidence path). QA mutation M7 previously
        # deleted the whole v2.1.2 Kilo/CodeRabbit entry and
        # passed every suite. The entry is one of the few
        # user-facing places the behavior change is recorded, so
        # losing it silently is a real regression.
        #
        # Tolerant of absence: the file is a release-notes
        # document, so a fixture/archival tree that does not
        # carry it is not a defect (same tolerance pattern as
        # `EXTRA_MARKDOWN_DIRS` for `en/`, `zh/`). The check
        # applies only when the file is present, which is the
        # shape a real source tree has.
        changelog = repo_root / "CHANGELOG.custom.md"
        if changelog.is_file():
            changelog_text = changelog.read_text(encoding="utf-8")
            # D1 (release-aware): the section is the release
            # record for v2.1.2. While unreleased it is headed
            # `## Unreleased (v2.1.2)`; at release time the
            # heading becomes `## v2.1.2 — YYYY-MM-DD`, matching
            # the house style of the earlier releases. The
            # parenthesized date form is still accepted so an
            # alternate release note shape does not break the
            # pin. The 8 #82/#117 tokens are still required
            # inside whichever heading is present.
            unreleased_match = re.search(
                r"^## (?:Unreleased \(v2\.1\.2\)|v2\.1\.2(?: — \d{4}-\d{2}-\d{2}| \(\d{4}-\d{2}-\d{2}\))?)"
                r"$(.*?)(?=^## |\Z)",
                changelog_text,
                re.M | re.S,
            )
            if unreleased_match is None:
                fail(
                    errors,
                    "CHANGELOG.custom.md must have an "
                    "`## Unreleased (v2.1.2)` section (or a "
                    "released `## v2.1.2 — YYYY-MM-DD` heading)",
                )
            else:
                unreleased_body = unreleased_match.group(1)
                for token in (
                    "gemini-code-assist",
                    "greptile",
                    "sourcery",
                    "qodo",
                    "Ask-once contract",
                    "Kilo summary evidence",
                    "kilo` is required",
                    "coderabbit` is ignored",
                ):
                    if token not in unreleased_body:
                        fail(
                            errors,
                            f"CHANGELOG.custom.md Unreleased (v2.1.2) "
                            f"section missing required token: {token}",
                        )
        section = routing_section(project_text)
        if section is None:
            fail(errors, f"PROJECT_CONTEXT.md missing section: {ROUTING_HEADING}")
        elif normalize(section) != ROUTING_SECTION_BODY:
            fail(
                errors,
                f"PROJECT_CONTEXT.md `{ROUTING_HEADING}` must contain its approved "
                "content and nothing else; this section exists to specify no "
                "routes, so any added or altered line fails regardless of wording. "
                "If the edit is intentional, update ROUTING_SECTION_BODY in "
                "scripts/validate_skill.py in the same commit.",
            )

    check_bounded_remediation(skill_dir, errors)
    errors.extend(check_risk_tiers(skill_dir))
    errors.extend(check_t1_lane_set(skill_dir))
    check_evidence_profile(skill_dir, errors)

    state_template = skill_dir / "templates" / "DEV_STATE_TEMPLATE.md"
    if state_template.is_file():
        state_text = state_template.read_text(encoding="utf-8")
        if not state_text.startswith("---\n") or "\n---\n" not in state_text[4:]:
            fail(errors, "DEV_STATE_TEMPLATE.md must contain YAML frontmatter")

    # Only when validating the source or archive root's own skill tree: an
    # install stages the dev payload elsewhere and passes `--skill-dir` at
    # that staged copy, so the sibling skills under `repo_root/skills/` are the
    # SOURCE checkout's, not the payload's, and an uncommitted deletion there
    # must not block installing a valid staged payload.
    if args.suite_root:
        check_listed_skills(args.suite_root, errors, require_manifest=True)
    elif validating_source_tree:
        check_listed_skills(repo_root, errors)

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    print(f"OK: validated {skill_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
