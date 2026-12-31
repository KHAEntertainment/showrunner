"""Tests that CI job names cited in PROJECT_CONTEXT.md exist in workflows.

Covers Issue #259:
- Reads the check-ownership table in PROJECT_CONTEXT.md (Verification Gate
  section) and extracts every backticked job name cited after "job"/"jobs"
  (including "job:"/"jobs:") across every column of its data rows, ignoring
  "job"/"jobs" words inside inline code spans.
- Extracts job-level `name:` entries (4-space indentation under `jobs:`) from
  `.github/workflows/*.yml` using the standard library only.
- Compares job names on their non-empty fixed prefix before the first
  expression only when every `${{ ... }}` substitution is a direct
  `matrix.*` / `matrix[...]` reference (no stray/malformed markers);
  non-matrix, mixed, and malformed expressions require an exact match.
  Suffixes and actual matrix expansion are intentionally not checked.
- Fails non-vacuously if the table, citations, or workflow job names are absent.
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

SECTION_HEADING_RE = re.compile(r"^##\s+Verification Gate\s*$", re.MULTILINE)
NEXT_SECTION_RE = re.compile(r"^##\s+", re.MULTILINE)
SEPARATOR_ROW_RE = re.compile(r"^[\s|:-]+$")
# Prose (outside backticks) ending with "job"/"jobs" (or "job:"/"jobs:")
# immediately introduces a backticked job name; consecutive names may be
# separated by commas and/or "and"/"or".
JOB_PREFIX_RE = re.compile(r"\bjobs?(?::\s*|\s+)$", re.IGNORECASE)
JOB_LIST_SEP_RE = re.compile(
    r"^\s*(?:,\s*(?:(?:and|or)\s+)?|(?:and|or)\s+)$",
    re.IGNORECASE,
)
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
EXPR_RE = re.compile(r"\$\{\{.*?\}\}")
MATRIX_EXPR_RE = re.compile(
    r"^\$\{\{\s*matrix(?:\.[A-Za-z0-9_.-]+|\[[^\]]+\])\s*\}\}$"
)
# Workflow job-level name: entries are indented by exactly 4 spaces under jobs:.
JOB_NAME_RE = re.compile(r"^ {4}name:\s*(.+?)\s*$")


def _split_markdown_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", stripped)]


def _tokenize_inline_code(text: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    for match in BACKTICK_RE.finditer(text):
        if match.start() > pos:
            tokens.append(("text", text[pos : match.start()]))
        tokens.append(("code", match.group(1)))
        pos = match.end()
    if pos < len(text):
        tokens.append(("text", text[pos:]))
    return tokens


def _extract_ownership_table_cells(markdown: str) -> list[str]:
    heading = SECTION_HEADING_RE.search(markdown)
    if heading is None:
        raise ValueError("Missing '## Verification Gate' section in PROJECT_CONTEXT.md")

    rest = markdown[heading.end() :]
    next_heading = NEXT_SECTION_RE.search(rest)
    section = rest[: next_heading.start()] if next_heading else rest

    marker_idx = section.find("**Check ownership**")
    search_text = section[marker_idx:] if marker_idx != -1 else section

    table_lines: list[str] = []
    for line in search_text.splitlines():
        if line.lstrip().startswith("|"):
            table_lines.append(line)
        elif table_lines:
            break

    if len(table_lines) < 2:
        raise ValueError("Missing check-ownership table in Verification Gate section")

    cells: list[str] = []
    for line in table_lines[1:]:
        if SEPARATOR_ROW_RE.match(line):
            continue
        cells.extend(_split_markdown_row(line))
    return cells


def _extract_cited_job_names_from_cell(cell: str) -> list[str]:
    tokens = _tokenize_inline_code(cell)
    cited: list[str] = []
    idx = 0
    while idx + 1 < len(tokens):
        kind, value = tokens[idx]
        next_kind, next_value = tokens[idx + 1]
        if kind == "text" and next_kind == "code" and JOB_PREFIX_RE.search(value):
            name = next_value.strip()
            if name:
                cited.append(name)
            idx += 2
            while idx + 1 < len(tokens):
                sep_kind, sep_value = tokens[idx]
                item_kind, item_value = tokens[idx + 1]
                if (
                    sep_kind == "text"
                    and item_kind == "code"
                    and JOB_LIST_SEP_RE.match(sep_value)
                ):
                    item_name = item_value.strip()
                    if item_name:
                        cited.append(item_name)
                    idx += 2
                else:
                    break
            continue
        idx += 1
    return cited


def extract_cited_job_names(markdown: str) -> list[str]:
    cited: list[str] = []
    for cell in _extract_ownership_table_cells(markdown):
        cited.extend(_extract_cited_job_names_from_cell(cell))
    return cited


def extract_workflow_job_names(workflows_dir: Path) -> list[str]:
    if not workflows_dir.is_dir():
        raise FileNotFoundError(f"Workflows directory not found: {workflows_dir}")

    names: list[str] = []
    for workflow in sorted(workflows_dir.glob("*.yml")):
        in_jobs = False
        for line in workflow.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line[0].isspace():
                in_jobs = line.split("#", 1)[0].strip() == "jobs:"
                continue
            if not in_jobs:
                continue
            match = JOB_NAME_RE.match(line)
            if not match:
                continue
            name = match.group(1).strip()
            if len(name) >= 2 and name[0] == name[-1] and name[0] in ("'", '"'):
                name = name[1:-1]
            if name:
                names.append(name)
    return names


def job_name_matches(cited: str, defined: str) -> bool:
    """Match a cited job name against a workflow job `name:`.

    Prefix matching applies only when every `${{ ... }}` expression in
    `defined` is a direct `matrix.*` / `matrix[...]` reference (with balanced
    markers) and the prefix before the first expression is non-empty. Suffixes
    and actual matrix expansion are intentionally not checked (out of scope
    for Issue #259).
    """
    expressions = list(EXPR_RE.finditer(defined))
    if expressions:
        if (
            len(expressions) != defined.count("${{")
            or len(expressions) != defined.count("}}")
            or not all(MATRIX_EXPR_RE.match(expr.group(0)) for expr in expressions)
        ):
            return cited == defined
        prefix = defined[: expressions[0].start()]
        return bool(prefix) and cited.startswith(prefix)
    return cited == defined


def find_missing_jobs(root: Path) -> tuple[list[str], list[str], list[str]]:
    project_context = root / "PROJECT_CONTEXT.md"
    if not project_context.is_file():
        raise FileNotFoundError(f"PROJECT_CONTEXT.md not found: {project_context}")

    cited = extract_cited_job_names(project_context.read_text(encoding="utf-8"))
    defined = extract_workflow_job_names(root / ".github" / "workflows")
    missing = list(
        dict.fromkeys(
            name
            for name in cited
            if not any(job_name_matches(name, candidate) for candidate in defined)
        )
    )
    return cited, defined, missing


def _write_fixture(root: Path, project_context: str, workflows: dict[str, str]) -> None:
    (root / "PROJECT_CONTEXT.md").write_text(project_context, encoding="utf-8")
    workflows_dir = root / ".github" / "workflows"
    workflows_dir.mkdir(parents=True, exist_ok=True)
    for filename, content in workflows.items():
        (workflows_dir / filename).write_text(content, encoding="utf-8")


class CiJobNamesTests(unittest.TestCase):
    def _assert_ownership_table_jobs_exist(
        self, root: Path
    ) -> tuple[list[str], list[str]]:
        cited, defined, missing = find_missing_jobs(root)
        self.assertTrue(
            cited,
            "No CI job names extracted from PROJECT_CONTEXT.md Verification Gate "
            "check-ownership table",
        )
        self.assertTrue(
            defined,
            "No CI job names extracted from .github/workflows/*.yml",
        )
        if missing:
            lines = ["CI job names cited in PROJECT_CONTEXT.md missing from workflows:"]
            lines.extend(f"  - {name}" for name in missing)
            self.fail("\n".join(lines))
        return cited, defined

    def test_ownership_table_jobs_exist(self) -> None:
        self._assert_ownership_table_jobs_exist(ROOT)

    def test_unknown_job_name_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                "\n".join(
                    [
                        "## Verification Gate",
                        "",
                        "**Check ownership**",
                        "",
                        "| Gate commands | Executor (owner) | Evidence consumers cite |",
                        "| --- | --- | --- |",
                        "| `cmd` | CI workflow, job `Skill validation` | run |",
                        "| `other` | CI workflow, job `Renamed validation job` | run |",
                    ]
                )
                + "\n",
                {
                    "ci.yml": "\n".join(
                        [
                            "name: Verification Gate",
                            "jobs:",
                            "  skill:",
                            "    name: Skill validation",
                            "    steps:",
                            "      - name: Renamed validation job",
                        ]
                    )
                    + "\n"
                },
            )

            with self.assertRaises(AssertionError) as ctx:
                self._assert_ownership_table_jobs_exist(root)

            self.assertIn("Renamed validation job", str(ctx.exception))

    def test_matrix_job_prefix_matches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                "\n".join(
                    [
                        "## Verification Gate",
                        "",
                        "**Check ownership**",
                        "",
                        "| Gate commands | Executor (owner) | Evidence consumers cite |",
                        "| --- | --- | --- |",
                        "| `bash tests/test-install.sh` | Release Gate, job `Bash installer (ubuntu-latest)` | run |",
                    ]
                )
                + "\n",
                {
                    "release-gate.yml": "\n".join(
                        [
                            "name: Release Gate",
                            "jobs:",
                            "  installer:",
                            "    name: Bash installer (${{ matrix.os }})",
                        ]
                    )
                    + "\n"
                },
            )

            cited, _ = self._assert_ownership_table_jobs_exist(root)
            self.assertEqual(cited, ["Bash installer (ubuntu-latest)"])
            self.assertFalse(
                job_name_matches("Other installer (ubuntu-latest)", "Bash installer (${{ matrix.os }})")
            )
            self.assertFalse(job_name_matches("Anything", "${{ matrix.os }}"))
            self.assertFalse(job_name_matches("Skill", "Skill validation"))

    def test_non_matrix_expression_does_not_prefix_match(self) -> None:
        self.assertFalse(
            job_name_matches("Skill validation", "Skill ${{ github.event_name }}")
        )
        self.assertFalse(
            job_name_matches("Skill validation", "Skill ${{ vars.TARGET }}")
        )
        self.assertFalse(
            job_name_matches("Skill validation", "Skill ${{ inputs.env }}")
        )
        self.assertFalse(
            job_name_matches("Skill validation", "Skill ${{ matrix.os")
        )
        self.assertFalse(
            job_name_matches(
                "Skill validation",
                "Skill ${{ matrix.os }} (${{ github.event_name }})",
            )
        )
        self.assertFalse(
            job_name_matches(
                "Skill validation",
                "Skill ${{ github.event_name }} (${{ matrix.os }})",
            )
        )
        self.assertFalse(
            job_name_matches("Skill validation", "Skill ${{ matrix.os }} ${{ unclosed")
        )
        self.assertFalse(
            job_name_matches("Skill validation", "Skill ${{ matrix.os }} }}")
        )
        self.assertTrue(
            job_name_matches(
                "Skill linux (amd64)",
                "Skill ${{ matrix.os }} (${{ matrix.arch }})",
            )
        )
        self.assertTrue(
            job_name_matches("Skill ubuntu", "Skill ${{ matrix['os'] }}")
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                "\n".join(
                    [
                        "## Verification Gate",
                        "",
                        "**Check ownership**",
                        "",
                        "| Gate commands | Executor (owner) | Evidence consumers cite |",
                        "| --- | --- | --- |",
                        "| `cmd` | CI workflow, job `Skill validation` | run |",
                        "| `mix` | CI workflow, job `Mixed check` | run |",
                    ]
                )
                + "\n",
                {
                    "ci.yml": "\n".join(
                        [
                            "name: Verification Gate",
                            "jobs:",
                            "  skill:",
                            "    name: Skill ${{ github.event_name }}",
                            "  mixed:",
                            "    name: Mixed ${{ matrix.os }} (${{ github.event_name }})",
                        ]
                    )
                    + "\n"
                },
            )

            with self.assertRaises(AssertionError) as ctx:
                self._assert_ownership_table_jobs_exist(root)

            reported_missing = [
                line.removeprefix("  - ")
                for line in str(ctx.exception).splitlines()[1:]
            ]
            self.assertEqual(reported_missing, ["Skill validation", "Mixed check"])

    def test_multiple_jobs_and_citations_ignore_other_inline_code(self) -> None:
        markdown = "\n".join(
            [
                "## Verification Gate",
                "",
                "**Check ownership**",
                "",
                "| Gate commands | Executor (owner) | Evidence consumers cite |",
                "| --- | --- | --- |",
                "| `cmd` with job `Gate column job` | PR CI: flag `ignored-flag`; jobs `Alpha`, `Beta`, and `Gamma` or `Delta`; tag `vX.Y.Z`; Release Gate: job `Epsilon`; label `run-installer-tests` | run `ignored-cite`, job `Evidence column job` |",
                "| `check job` `code-job-arg` and `run job ` `code-job-space` | The `job` runner uses `not-a-job`; `job:` `code-colon-arg`; `jobs:` `code-colons-arg` | run |",
                "| `colon` | job: `Alpha` and job: `Colon single missing`; jobs: `Beta`, `Colon list missing` | job: see `ignored-after-colon` |",
            ]
        ) + "\n"

        expected = [
            "Gate column job",
            "Alpha",
            "Beta",
            "Gamma",
            "Delta",
            "Epsilon",
            "Evidence column job",
            "Alpha",
            "Colon single missing",
            "Beta",
            "Colon list missing",
        ]
        extracted = extract_cited_job_names(markdown)
        self.assertEqual(len(extracted), 11)
        self.assertEqual(extracted, expected)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                markdown,
                {
                    "ci.yml": "\n".join(
                        [
                            "name: CI",
                            "jobs:",
                            "  a:",
                            "    name: Alpha",
                            "  b:",
                            "    name: \"Beta\"",
                            "  g:",
                            "    name: 'Gamma'",
                            "  d:",
                            "    name: Delta",
                        ]
                    )
                    + "\n"
                },
            )

            with self.assertRaises(AssertionError) as ctx:
                self._assert_ownership_table_jobs_exist(root)

            # Pin the complete missing set so breaking quote unwrapping on
            # "Beta" or 'Gamma' (or leaking ignored code spans) fails here.
            reported_missing = [
                line.removeprefix("  - ")
                for line in str(ctx.exception).splitlines()[1:]
            ]
            self.assertEqual(
                reported_missing,
                [
                    "Gate column job",
                    "Epsilon",
                    "Evidence column job",
                    "Colon single missing",
                    "Colon list missing",
                ],
            )

    def test_synchronized_renamed_table_and_workflows_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                "\n".join(
                    [
                        "## Verification Gate",
                        "",
                        "**Check ownership**",
                        "",
                        "| Gate commands | Executor (owner) | Evidence consumers cite |",
                        "| --- | --- | --- |",
                        "| `cmd` | CI workflow, job `Renamed check` | run |",
                        "| `pkg` | Release workflow, jobs `Renamed matrix (linux)`, `Renamed matrix (macos)` | run |",
                    ]
                )
                + "\n",
                {
                    "ci.yml": "\n".join(
                        [
                            "name: CI",
                            "jobs:",
                            "  check:",
                            "    name: Renamed check",
                            "  matrix:",
                            "    name: Renamed matrix (${{ matrix.os }})",
                        ]
                    )
                    + "\n"
                },
            )

            cited, defined = self._assert_ownership_table_jobs_exist(root)
            self.assertEqual(
                cited,
                ["Renamed check", "Renamed matrix (linux)", "Renamed matrix (macos)"],
            )
            self.assertEqual(
                defined,
                ["Renamed check", "Renamed matrix (${{ matrix.os }})"],
            )

    def test_empty_citations_fails_non_vacuously(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_fixture(
                root,
                "\n".join(
                    [
                        "## Verification Gate",
                        "",
                        "**Check ownership**",
                        "",
                        "| Gate commands | Executor (owner) | Evidence consumers cite |",
                        "| --- | --- | --- |",
                        "| `cmd` | The worker, locally | exit code |",
                    ]
                )
                + "\n",
                {
                    "ci.yml": "name: CI\njobs:\n  skill:\n    name: Skill validation\n"
                },
            )

            with self.assertRaises(AssertionError) as ctx:
                self._assert_ownership_table_jobs_exist(root)

            self.assertIn("No CI job names extracted", str(ctx.exception))

    def test_missing_inputs_fail_clearly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                find_missing_jobs(root)

            (root / "PROJECT_CONTEXT.md").write_text(
                "\n".join(
                    [
                        "## Verification Gate",
                        "",
                        "**Check ownership**",
                        "",
                        "| Gate commands | Executor (owner) | Evidence consumers cite |",
                        "| --- | --- | --- |",
                        "| `cmd` | CI workflow, job `Skill validation` | run |",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(FileNotFoundError):
                find_missing_jobs(root)

            workflows_dir = root / ".github" / "workflows"
            workflows_dir.mkdir(parents=True)
            (workflows_dir / "ci.yml").write_text("name: CI\njobs:\n  skill:\n    runs-on: ubuntu-latest\n", encoding="utf-8")
            with self.assertRaises(AssertionError) as ctx:
                self._assert_ownership_table_jobs_exist(root)
            self.assertIn("No CI job names extracted from .github/workflows", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
