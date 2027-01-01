#!/usr/bin/env python3
"""Read the contracts fixture digest index and verify it against the tree.

Issue #233: the Verification Gate recomputes the SHA-256 of every fixture file
listed in the ``docs/v2.2/contracts/index.md`` "Fixture digest index" table and
compares it with the recorded value; a mismatch fails the job and names the
file and both digests. The aggregate row is covered the same way, computed by
the method index.md states: SHA-256 of the ``sha256sum``-style lines
``<hex>  <repository path>`` (two spaces, one line per
``docs/v2.2/contracts/fixtures/**/*.json`` file, each ending in a newline),
sorted by repository path in byte order.

The check is read-only: it reads the table and the fixture files, writes
nothing, installs nothing, uses only the standard library and makes no network
calls. It also fails on a listed file that is missing from the tree and on a
fixture file the table does not list.

Exit 0 with a one-line OK when everything matches; exit 1 with one line per
problem otherwise.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACTS_DIR = Path("docs") / "v2.2" / "contracts"
FIXTURES_DIR = CONTRACTS_DIR / "fixtures"
INDEX_PATH = CONTRACTS_DIR / "index.md"
TABLE_HEADING = "## Fixture digest index"

ROW_RE = re.compile(r"^\| `(?P<path>fixtures/[^`]+)` \| `(?P<digest>[0-9a-f]{64})` \|")
AGGREGATE_RE = re.compile(r"\*\*Aggregate digest \([^)]*\):\*\* `(?P<digest>[0-9a-f]{64})`")
LINE_SPLIT_RE = re.compile(r"\r\n?|\n")
HTML_COMMENT_OPEN_RE = re.compile(r"^ {0,3}<!--")
FENCE_OPEN_RE = re.compile(r"^ {0,3}(?P<run>`{3,}|~{3,})(?P<info>.*)$")
LIST_FENCE_OPEN_RE = re.compile(
    r"^(?P<prefix> {0,3}(?:[-*+]|\d{1,9}[.)]) {1,4})(?P<run>`{3,}|~{3,})(?P<info>.*)$"
)
FENCE_CLOSE_RE = re.compile(r"^(?P<indent> *)(?P<run>`{3,}|~{3,})[ \t]*$")


def _leading_cols(line: str) -> int:
    """Return the visual column of the first non-space/tab character (tab stop 4)."""
    col = 0
    for ch in line:
        if ch == " ":
            col += 1
        elif ch == "\t":
            col += 4 - (col % 4)
        else:
            break
    return col


def _unfenced_lines(text: str):
    """Yield lines outside CommonMark fenced code blocks and HTML comments.

    Uses CommonMark §2.1 line splitting (LF, CR, or CRLF only) so characters
    such as U+2028, U+0085, and form feed cannot split a closing fence line.
    Outside a fence, CommonMark §4.6 type 2 HTML comment blocks (up to 3
    leading spaces before ``<!--`` through a line containing ``-->``) are
    ignored so fence-like markers inside comments cannot open a fence; ``<!--``
    inside an already-open fence is ordinary code. Fenced code blocks follow
    CommonMark rules (3+ backticks or tildes, up to 3 leading spaces or after
    a list-item marker, no backticks in a backtick opening info string, closing
    fence >= opening length of the same character with optional trailing spaces
    or tabs only, unclosed fence runs to EOF)."""
    fence_char = ""
    fence_len = 0
    fence_min_indent = 0
    in_html_comment = False
    for line in LINE_SPLIT_RE.split(text):
        if fence_char:
            if (
                fence_min_indent > 0
                and line.strip(" \t") != ""
                and _leading_cols(line) < fence_min_indent
            ):
                fence_char = ""
                fence_len = 0
                fence_min_indent = 0
            else:
                close = FENCE_CLOSE_RE.match(line)
                if close:
                    indent = len(close.group("indent"))
                    run = close.group("run")
                    if (
                        fence_min_indent <= indent <= fence_min_indent + 3
                        and run[0] == fence_char
                        and len(run) >= fence_len
                    ):
                        fence_char = ""
                        fence_len = 0
                        fence_min_indent = 0
                continue
        if in_html_comment:
            if "-->" in line:
                in_html_comment = False
            continue
        if HTML_COMMENT_OPEN_RE.match(line):
            if "-->" not in line:
                in_html_comment = True
            continue
        opening = FENCE_OPEN_RE.match(line)
        min_indent = 0
        if not opening:
            opening = LIST_FENCE_OPEN_RE.match(line)
            if opening:
                min_indent = len(opening.group("prefix"))
        if opening:
            run = opening.group("run")
            info = opening.group("info")
            if run[0] == "~" or "`" not in info:
                fence_char = run[0]
                fence_len = len(run)
                fence_min_indent = min_indent
                continue
        yield line


def parse_table(text: str):
    """Return ([(table path, recorded digest)], [declared aggregate digests], heading count).

    Markdown fenced code blocks (backtick and tilde, per CommonMark rules) are
    ignored both outside and inside the canonical section. Parsing is scoped to
    the "## Fixture digest index" section: only an unfenced line exactly equal
    to that heading (after stripping trailing whitespace) starts it — lookalikes
    such as "## Fixture digest index (historical)" are ordinary headings — and
    the section ends at the next unfenced Markdown heading line (any line
    starting with ``#``). Rows and aggregate lines outside the section or
    inside fenced code blocks are ignored. The section is parsed only when the
    canonical heading occurs exactly once; more than one is reported by the
    caller rather than resolved here."""
    lines = list(_unfenced_lines(text))
    heading_count = sum(1 for line in lines if line.rstrip() == TABLE_HEADING)
    rows = []
    aggregates = []
    if heading_count == 1:
        in_section = False
        for line in lines:
            if not in_section:
                if line.rstrip() == TABLE_HEADING:
                    in_section = True
                continue
            if line.startswith("#"):
                break
            row = ROW_RE.match(line)
            if row:
                rows.append((row.group("path"), row.group("digest")))
            agg = AGGREGATE_RE.search(line)
            if agg:
                aggregates.append(agg.group("digest"))
    return rows, aggregates, heading_count


def fixture_files(root: Path):
    """Every ``docs/v2.2/contracts/fixtures/**/*.json`` file, as repository paths."""
    base = root / FIXTURES_DIR
    return sorted(
        (p.relative_to(root).as_posix() for p in base.rglob("*.json")),
    )


def file_digest(root: Path, repo_path: str) -> str:
    return hashlib.sha256((root / repo_path).read_bytes()).hexdigest()


def aggregate_digest(root: Path, repo_paths) -> str:
    """The index.md l.94 aggregate method over the given repository paths."""
    lines = b""
    for repo_path in sorted(repo_paths):
        lines += f"{file_digest(root, repo_path)}  {repo_path}\n".encode("utf-8")
    return hashlib.sha256(lines).hexdigest()


def check(root: Path):
    """Return a list of problem lines; empty means the table matches the tree."""
    index = root / INDEX_PATH
    if not index.is_file():
        return [f"{INDEX_PATH.as_posix()}: digest table file missing"]
    rows, aggregates, heading_count = parse_table(index.read_text(encoding="utf-8"))
    if heading_count > 1:
        return [f"{INDEX_PATH.as_posix()}: digest table heading declared more than once"]
    if not rows:
        return [f"{INDEX_PATH.as_posix()}: no rows under '{TABLE_HEADING}'"]
    if not aggregates:
        return [f"{INDEX_PATH.as_posix()}: no aggregate digest row under '{TABLE_HEADING}'"]

    problems = []
    listed = set()
    for table_path, recorded in rows:
        repo_path = (CONTRACTS_DIR / table_path).as_posix()
        listed.add(repo_path)
        target = root / repo_path
        if not target.is_file():
            problems.append(f"{repo_path}: listed in the digest table but missing from the tree")
            continue
        computed = file_digest(root, repo_path)
        if computed != recorded:
            problems.append(
                f"{repo_path}: digest mismatch: recorded {recorded}, computed {computed}")

    for repo_path in fixture_files(root):
        if repo_path not in listed:
            problems.append(f"{repo_path}: fixture on disk but not listed in the digest table")

    if len(aggregates) > 1:
        problems.append(f"{INDEX_PATH.as_posix()}: aggregate digest declared more than once")
        return problems
    aggregate = aggregates[0]
    computed_aggregate = aggregate_digest(root, fixture_files(root))
    if computed_aggregate != aggregate:
        problems.append(
            f"{INDEX_PATH.as_posix()}: aggregate digest mismatch: "
            f"recorded {aggregate}, computed {computed_aggregate}")
    return problems


def main(argv) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else REPO_ROOT
    problems = check(root)
    if problems:
        for line in problems:
            print(line)
        return 1
    rows, aggregates, _ = parse_table((root / INDEX_PATH).read_text(encoding="utf-8"))
    print(f"OK: {len(rows)} fixtures match {INDEX_PATH.as_posix()} (aggregate {aggregates[0]})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
