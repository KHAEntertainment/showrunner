"""Tests for scripts/check_contract_digests.py (Issue #233).

Temp-dir fixtures only: every test builds its own tree under a temporary
directory and never writes to the repository. No test launches the test suite
or any subprocess; the checker is imported and called in-process. The one test
that touches the real repository tree only reads it.
"""

import contextlib
import hashlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_contract_digests", ROOT / "scripts" / "check_contract_digests.py")
CCD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CCD)

CONTRACTS = Path("docs/v2.2/contracts")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def aggregate(paths_and_bytes):
    """Independent implementation of the index.md aggregate method."""
    lines = b""
    for repo_path in sorted(paths_and_bytes):
        lines += f"{digest(paths_and_bytes[repo_path])}  {repo_path}\n".encode("utf-8")
    return hashlib.sha256(lines).hexdigest()


class TreeBuilder:
    """A minimal contracts tree: fixtures, their table rows, one aggregate."""

    def __init__(self, root):
        self.root = root
        self.files = {}

    def add(self, name, data=b"fixture bytes"):
        repo_path = (CONTRACTS / "fixtures" / name).as_posix()
        self.files[repo_path] = data
        return repo_path

    def write_index(self, row_paths, row_digests, agg=None):
        rows = []
        for repo_path in row_paths:
            table_path = repo_path.replace(CONTRACTS.as_posix() + "/", "")
            recorded = row_digests[repo_path] if repo_path in row_digests \
                else digest(self.files[repo_path])
            rows.append(f"| `{table_path}` | `{recorded}` |")
        recorded_agg = agg if agg is not None else aggregate(self.files)
        text = ("# fixtures\n\n## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + "\n".join(rows) + "\n\n"
                f"**Aggregate digest ({len(row_paths)} fixtures, 2099-01-01, #0):** "
                f"`{recorded_agg}`. Method: as stated.\n")
        index = self.root / CONTRACTS / "index.md"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(text, encoding="utf-8")

    def write_files(self):
        for repo_path, data in self.files.items():
            target = self.root / repo_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

    def write_raw(self, text):
        index = self.root / CONTRACTS / "index.md"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(text, encoding="utf-8")


def build_tree(root, tamper_row=None, tamper_aggregate=False, drop_file=None, extra_file=None):
    """A tree whose table matches disk, optionally broken in one named way."""
    builder = TreeBuilder(root)
    builder.add("sc-1/one.json", b"one")
    builder.add("sc-2/two.json", b"two")
    builder.add("sc-3/three.json", b"three")
    row_digests = {}
    listed = sorted(builder.files)
    if drop_file is not None:
        row_digests[drop_file] = digest(builder.files[drop_file])
        del builder.files[drop_file]  # listed in the table, absent from disk
    if extra_file is not None:
        builder.add(extra_file, b"unlisted")  # on disk, absent from the table
    if tamper_row is not None:
        row_digests[tamper_row] = "0" * 64
    builder.write_files()
    builder.write_index(
        row_paths=listed,
        row_digests=row_digests,
        agg="0" * 64 if tamper_aggregate else None)
    return builder


def rows_block(paths_and_bytes, digests=None):
    lines = []
    for repo_path in sorted(paths_and_bytes):
        table_path = repo_path.replace(CONTRACTS.as_posix() + "/", "")
        recorded = (digests or {}).get(repo_path, digest(paths_and_bytes[repo_path]))
        lines.append(f"| `{table_path}` | `{recorded}` |")
    return "\n".join(lines)


def aggregate_line(value):
    return f"**Aggregate digest (3 fixtures, 2099-01-01, #0):** `{value}`. Method: as stated."


def run_main(root):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = CCD.main(["check_contract_digests", str(root)])
    return code, buf.getvalue()


class TestCheckContractDigests(unittest.TestCase):
    def test_passes_on_a_consistent_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            build_tree(Path(tmp))
            self.assertEqual(CCD.check(Path(tmp)), [])

    def test_row_mismatch_fails_naming_file_and_both_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo_path = (CONTRACTS / "fixtures/sc-2/two.json").as_posix()
            wrong = "0" * 64
            build_tree(root, tamper_row=repo_path)
            problems = CCD.check(root)
            lines = [p for p in problems if "digest mismatch" in p and repo_path in p]
            self.assertEqual(len(lines), 1, problems)
            self.assertIn(wrong, lines[0])
            self.assertIn(digest(b"two"), lines[0])

    def test_aggregate_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrong = "0" * 64
            build_tree(root, tamper_aggregate=True)
            problems = CCD.check(root)
            self.assertTrue(
                any("aggregate digest mismatch" in p and wrong in p for p in problems),
                problems)

    def test_missing_listed_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = (CONTRACTS / "fixtures/sc-3/three.json").as_posix()
            build_tree(root, drop_file=missing)
            problems = CCD.check(root)
            self.assertTrue(any(missing in p and "missing" in p for p in problems), problems)

    def test_unlisted_fixture_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            unlisted = (CONTRACTS / "fixtures/sc-9/nine.json").as_posix()
            build_tree(root, extra_file=unlisted)
            problems = CCD.check(root)
            self.assertTrue(any(unlisted in p and "not listed" in p for p in problems),
                            problems)

    def test_later_heading_aggregate_does_not_mask_a_stale_canonical_aggregate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            stale = "0" * 64
            correct = aggregate(builder.files)
            builder.write_raw(
                "# fixtures\n\n## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(stale) + "\n\n"
                "## Historical example\n\n" + aggregate_line(correct) + "\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn("aggregate digest mismatch", out)
            self.assertIn(stale, out)
            self.assertIn(correct, out)
            self.assertNotIn("OK:", out)

    def test_duplicate_aggregate_in_section_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            correct = aggregate(builder.files)
            builder.write_raw(
                "# fixtures\n\n## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(correct) + "\n" + aggregate_line(correct) + "\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn(str(CONTRACTS / "index.md"), out)
            self.assertIn("aggregate digest declared more than once", out)
            self.assertNotIn("aggregate digest mismatch", out)
            self.assertNotIn("OK:", out)

    def test_row_under_later_heading_is_not_treated_as_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            three = (CONTRACTS / "fixtures/sc-3/three.json").as_posix()
            listed = {p: d for p, d in builder.files.items() if p != three}
            builder.write_raw(
                "# fixtures\n\n## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(listed) + "\n\n"
                + aggregate_line(aggregate(builder.files)) + "\n\n"
                "## Historical example\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                f"| `fixtures/sc-3/three.json` | `{'0' * 64}` |\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn(three, out)
            self.assertIn("not listed", out)
            self.assertNotIn("digest mismatch", out)

    def test_lookalike_heading_section_does_not_mask_a_stale_canonical_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            stale = "0" * 64
            correct = aggregate(builder.files)
            builder.write_raw(
                "# fixtures\n\n## Fixture digest index (historical)\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(correct) + "\n\n"
                "## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(stale) + "\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn("aggregate digest mismatch", out)
            self.assertIn(stale, out)
            self.assertIn(correct, out)
            self.assertNotIn("OK:", out)

    def test_duplicate_canonical_heading_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            correct = aggregate(builder.files)
            builder.write_raw(
                "# fixtures\n\n## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(correct) + "\n\n"
                "## Fixture digest index\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(correct) + "\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn(str(CONTRACTS / "index.md"), out)
            self.assertIn("digest table heading declared more than once", out)
            self.assertNotIn("aggregate digest mismatch", out)
            self.assertNotIn("OK:", out)

    def test_lookalike_heading_only_reports_no_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            builder.write_raw(
                "# fixtures\n\n## Fixture digest index (historical)\n\n"
                "| Fixture | SHA-256 |\n| --- | --- |\n"
                + rows_block(builder.files) + "\n\n"
                + aggregate_line(aggregate(builder.files)) + "\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn("no rows under '## Fixture digest index'", out)
            self.assertNotIn("OK:", out)

    def test_real_repository_tree_passes(self):
        self.assertEqual(CCD.check(ROOT), [])

    def _fenced_section(self, files, agg, fence="```", info="markdown"):
        return (
            f"{fence}{info}\n"
            "## Fixture digest index\n\n"
            "| Fixture | SHA-256 |\n| --- | --- |\n"
            + rows_block(files) + "\n\n"
            + aggregate_line(agg) + "\n"
            f"{fence}\n"
        )

    def _canonical_section(self, files, agg, digests=None):
        return (
            "## Fixture digest index\n\n"
            "| Fixture | SHA-256 |\n| --- | --- |\n"
            + rows_block(files, digests=digests) + "\n\n"
            + aggregate_line(agg) + "\n"
        )

    def test_empty_index_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            builder.write_raw("")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn("no rows under '## Fixture digest index'", out)
            self.assertNotIn("OK:", out)

    def test_section_removed_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            builder.write_raw("# fixtures\n\nSome prose without a digest table.\n")
            code, out = run_main(root)
            self.assertEqual(code, 1)
            self.assertIn("no rows under '## Fixture digest index'", out)
            self.assertNotIn("OK:", out)

    def test_fenced_example_only_fails_for_backtick_and_tilde(self):
        for fence in ("```", "~~~"):
            with self.subTest(fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        + self._fenced_section(builder.files, correct, fence=fence)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 1)
                    self.assertIn("no rows under '## Fixture digest index'", out)
                    self.assertNotIn("OK:", out)

    def test_fenced_example_before_real_section_passes_for_backtick_and_tilde(self):
        stale = "0" * 64
        for fence in ("```", "~~~"):
            with self.subTest(fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        + self._fenced_section(builder.files, stale, fence=fence)
                        + "\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)
                    self.assertIn(correct, out)
                    self.assertNotIn(stale, out)

    def test_four_char_fence_ignores_shorter_and_info_closing_lines(self):
        for ch in ("`", "~"):
            with self.subTest(char=ch):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{ch * 4}markdown\n"
                        "## Fixture digest index\n"
                        f"{ch * 3}\n"
                        "## Fixture digest index\n"
                        f"{ch * 4}not-a-close\n"
                        "## Fixture digest index\n"
                        f"{ch * 5}   \t\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)

    def test_nested_opposite_fence_char_does_not_close_early(self):
        cases = (("```", "~~~"), ("~~~", "```"))
        for outer, inner in cases:
            with self.subTest(outer=outer, inner=inner):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{outer}markdown\n"
                        f"{inner}\n"
                        "## Fixture digest index\n"
                        f"{inner}\n"
                        "## Fixture digest index\n"
                        f"{outer}\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)

    def test_indented_fences_follow_three_space_limit(self):
        for spaces in (0, 1, 2, 3):
            with self.subTest(leading_spaces=spaces):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    pad = " " * spaces
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{pad}```markdown\n"
                        "## Fixture digest index\n"
                        f"{pad}```\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)

        for prefix in ("    ", "\t"):
            with self.subTest(non_fence_prefix=repr(prefix)):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    # Four spaces or a tab do not open a fenced code block.
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{prefix}```markdown\n"
                        + self._canonical_section(builder.files, correct)
                        + f"{prefix}```\n"
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)

                    # Four spaces or a tab do not close an open fenced code block.
                    builder.write_raw(
                        "# fixtures\n\n"
                        "```markdown\n"
                        f"{prefix}```\n"
                        + self._canonical_section(builder.files, correct)
                        + "```\n"
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 1)
                    self.assertIn("no rows under '## Fixture digest index'", out)

    def test_inline_backticks_do_not_open_fence(self):
        for line in ("```code```", "   ```foo`bar", "```a``` and ```b```"):
            with self.subTest(line=line):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        f"# fixtures\n\n{line}\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)

        # CommonMark allows tildes in a tilde opening fence info string.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builder = build_tree(root)
            correct = aggregate(builder.files)
            builder.write_raw(
                "# fixtures\n\n"
                "~~~code~~~\n"
                "## Fixture digest index\n"
                "~~~\n\n"
                + self._canonical_section(builder.files, correct)
            )
            code, out = run_main(root)
            self.assertEqual(code, 0, out)

    def test_unclosed_fence_runs_to_eof(self):
        for fence in ("```", "~~~"):
            with self.subTest(where="before_section", fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{fence}markdown\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 1)
                    self.assertIn("no rows under '## Fixture digest index'", out)

            with self.subTest(where="inside_section", fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        "## Fixture digest index\n\n"
                        "| Fixture | SHA-256 |\n| --- | --- |\n"
                        + rows_block(builder.files) + "\n\n"
                        f"{fence}markdown\n"
                        + aggregate_line(correct) + "\n"
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 1)
                    self.assertIn("no aggregate digest row under '## Fixture digest index'", out)

    def test_fenced_block_inside_real_section_is_ignored(self):
        for fence in ("```", "~~~"):
            with self.subTest(fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    fake_digest = "0" * 64
                    builder.write_raw(
                        "# fixtures\n\n"
                        "## Fixture digest index\n\n"
                        "| Fixture | SHA-256 |\n| --- | --- |\n"
                        + rows_block(builder.files) + "\n\n"
                        f"{fence}markdown\n"
                        "# Not a real heading\n"
                        f"| `fixtures/sc-9/fake.json` | `{fake_digest}` |\n"
                        + aggregate_line(fake_digest) + "\n"
                        f"{fence}\n\n"
                        + aggregate_line(correct) + "\n"
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)
                    self.assertIn(correct, out)

    def test_failure_modes_preserved_with_fenced_examples(self):
        stale = "0" * 64
        two = (CONTRACTS / "fixtures/sc-2/two.json").as_posix()
        three = (CONTRACTS / "fixtures/sc-3/three.json").as_posix()
        unlisted = (CONTRACTS / "fixtures/sc-9/nine.json").as_posix()

        with self.subTest(case="duplicate_real_heading"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    + self._fenced_section(builder.files, correct, fence="```")
                    + "\n"
                    + self._canonical_section(builder.files, correct)
                    + "\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn("digest table heading declared more than once", out)

        with self.subTest(case="missing_listed_fixture"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root, drop_file=three)
                original = (root / CONTRACTS / "index.md").read_text(encoding="utf-8")
                builder.write_raw(
                    self._fenced_section(builder.files, aggregate(builder.files), fence="~~~")
                    + "\n" + original
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn(three, out)
                self.assertIn("missing", out)

        with self.subTest(case="unlisted_fixture"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root, extra_file=unlisted)
                original = (root / CONTRACTS / "index.md").read_text(encoding="utf-8")
                builder.write_raw(
                    self._fenced_section(builder.files, aggregate(builder.files), fence="```")
                    + "\n" + original
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn(unlisted, out)
                self.assertIn("not listed", out)

        with self.subTest(case="row_mismatch"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root, tamper_row=two)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    + self._fenced_section(builder.files, correct, fence="```")
                    + "\n"
                    + self._canonical_section(builder.files, correct, digests={two: stale})
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn(two, out)
                self.assertIn("digest mismatch", out)
                self.assertIn(stale, out)
                self.assertIn(digest(b"two"), out)

        with self.subTest(case="aggregate_mismatch"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    + self._fenced_section(builder.files, correct, fence="~~~")
                    + "\n"
                    + self._canonical_section(builder.files, stale)
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn("aggregate digest mismatch", out)
                self.assertIn(stale, out)
                self.assertIn(correct, out)

        with self.subTest(case="duplicate_aggregate"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    + self._fenced_section(builder.files, correct, fence="```")
                    + "\n"
                    + self._canonical_section(builder.files, correct)
                    + aggregate_line(correct) + "\n"
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn("aggregate digest declared more than once", out)

        with self.subTest(case="mutated_fixture_bytes"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                mutated_files = dict(builder.files)
                mutated_files[two] = b"tampered two"
                expected_mutated_agg = aggregate(mutated_files)
                original = (root / CONTRACTS / "index.md").read_text(encoding="utf-8")
                builder.write_raw(
                    self._fenced_section(builder.files, stale, fence="~~~")
                    + "\n" + original
                )
                (root / two).write_bytes(b"tampered two")
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn(two, out)
                self.assertIn("digest mismatch", out)
                self.assertIn(digest(b"two"), out)
                self.assertIn(digest(b"tampered two"), out)
                self.assertIn("aggregate digest mismatch", out)
                self.assertIn(correct, out)
                self.assertIn(expected_mutated_agg, out)

    def test_non_commonmark_line_separators_do_not_split_fence(self):
        stale = "0" * 64
        for sep in ("\u2028", "\u0085", "\f"):
            for fence in ("```", "~~~"):
                with self.subTest(sep=repr(sep), fence=fence, mode="fenced_only"):
                    with tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        builder = build_tree(root)
                        correct = aggregate(builder.files)
                        builder.write_raw(
                            "# fixtures\n\n"
                            f"{fence}md\n"
                            f"{fence}{sep}still-code\n"
                            + self._canonical_section(builder.files, correct)
                            + f"{fence}\n"
                        )
                        code, out = run_main(root)
                        self.assertEqual(code, 1, out)
                        self.assertIn("no rows under '## Fixture digest index'", out)

                with self.subTest(sep=repr(sep), fence=fence, mode="invalid_real_after"):
                    with tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        builder = build_tree(root)
                        correct = aggregate(builder.files)
                        builder.write_raw(
                            "# fixtures\n\n"
                            f"{fence}md\n"
                            f"{fence}{sep}still-code\n"
                            + self._canonical_section(builder.files, correct)
                            + f"{fence}\n\n"
                            + self._canonical_section(builder.files, stale)
                        )
                        code, out = run_main(root)
                        self.assertEqual(code, 1, out)
                        self.assertIn("aggregate digest mismatch", out)
                        self.assertIn(stale, out)
                        self.assertIn(correct, out)

    def test_html_comment_blocks_suppress_fences_and_preserve_real_section(self):
        stale = "0" * 64
        for fence in ("```", "~~~"):
            with self.subTest(case="multiline_comment_before_section", fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        "<!--\n"
                        f"{fence}\n"
                        "## Fixture digest index\n"
                        "-->\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)

            with self.subTest(case="single_line_comment_before_section", fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"<!-- {fence} -->\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)

            with self.subTest(case="comment_opener_inside_fence", fence=fence):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{fence}markdown\n"
                        "<!-- unclosed inside code example\n"
                        "## Fixture digest index\n"
                        f"{fence}\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(case="unclosed_comment_hides_section"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "<!--\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 1)
                self.assertIn("no rows under '## Fixture digest index'", out)

        with self.subTest(case="comment_inside_real_section_ignored"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "## Fixture digest index\n\n"
                    "| Fixture | SHA-256 |\n| --- | --- |\n"
                    + rows_block(builder.files) + "\n\n"
                    "<!--\n"
                    "# Not a real heading\n"
                    f"| `fixtures/sc-9/fake.json` | `{stale}` |\n"
                    + aggregate_line(stale) + "\n"
                    "-->\n\n"
                    + aggregate_line(correct) + "\n"
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

    def test_fenced_example_inside_list_item(self):
        stale = "0" * 64
        items = [
            ("unordered_tilde", "- ", "~~~", "text", "  "),
            ("ordered_backtick", "1. ", "```", "md", "   "),
            ("ordered_two_digit", "10. ", "```", "md", "    "),
        ]
        for label, marker, fence, info, close_pad in items:
            with self.subTest(label=label, real="valid"):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{marker}{fence}{info}\n"
                        f"{close_pad}## Fixture digest index\n"
                        f"{close_pad}{aggregate_line(stale)}\n"
                        f"{close_pad}{fence}\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)
                    self.assertNotIn(stale, out)

            with self.subTest(label=label, real="invalid"):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        f"{marker}{fence}{info}\n"
                        f"{close_pad}## Fixture digest index\n"
                        f"{close_pad}{fence}\n\n"
                        + self._canonical_section(builder.files, stale)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 1, out)
                    self.assertIn("aggregate digest mismatch", out)
                    self.assertIn(stale, out)
                    self.assertIn(correct, out)

        with self.subTest(label="dedent_closes_list_item_fence"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "- ~~~text\n"
                    "  ## Fixture digest index\n"
                    "\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(label="tab_inside_list_item_does_not_dedent_early"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "- ~~~text\n"
                    "\t## Fixture digest index\n"
                    "  ~~~\n\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(label="five_spaces_after_marker_is_not_a_fence"):
            self.assertEqual(
                list(CCD._unfenced_lines("-     ```md\nnext\n")),
                ["-     ```md", "next", ""],
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "-     ```md\n\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(label="tab_after_list_marker_opens_fence"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "## Fixture digest index\n\n"
                    "| Fixture | SHA-256 |\n| --- | --- |\n"
                    + rows_block(builder.files) + "\n\n"
                    "-\t~~~md\n"
                    f"    {aggregate_line(correct)}\n"
                    "    ~~~\n"
                )
                code, out = run_main(root)
                self.assertEqual(code, 1, out)
                self.assertIn("no aggregate digest row under '## Fixture digest index'", out)

        with self.subTest(label="tab_indented_closer_inside_list_item"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "- ~~~md\n"
                    "\t~~~\n"
                    "  ~~~\n"
                    "  text\n"
                    "  ~~~\n\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(label="continuation_list_fence_after_blank_line_hides_aggregate"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "## Fixture digest index\n\n"
                    "| Fixture | SHA-256 |\n| --- | --- |\n"
                    + rows_block(builder.files) + "\n\n"
                    "10. Example\n\n"
                    "    ~~~md\n"
                    f"    {aggregate_line(correct)}\n"
                    "    ~~~\n"
                )
                code, out = run_main(root)
                self.assertEqual(code, 1, out)
                self.assertIn("no aggregate digest row under '## Fixture digest index'", out)

        with self.subTest(label="continuation_list_fence_closed_and_unclosed_before_real"):
            for include_closer in (True, False):
                with self.subTest(include_closer=include_closer):
                    with tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        builder = build_tree(root)
                        correct = aggregate(builder.files)
                        closer = "    ~~~\n" if include_closer else ""
                        builder.write_raw(
                            "# fixtures\n\n"
                            "- Example\n\n"
                            "  ~~~md\n"
                            "  text\n"
                            f"{closer}\n"
                            + self._canonical_section(builder.files, correct)
                        )
                        code, out = run_main(root)
                        self.assertEqual(code, 0, out)
                        self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(label="html_comment_inside_list_item_suppresses_fence"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "# fixtures\n\n"
                    "- <!--\n"
                    "  ~~~\n"
                    "  -->\n\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

        for label, marker, fence, pad in (
            ("unordered_after_rows", "- ", "~~~", "  "),
            ("ordered_ten_after_rows", "10. ", "```", "    "),
        ):
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        "# fixtures\n\n"
                        "## Fixture digest index\n\n"
                        "| Fixture | SHA-256 |\n| --- | --- |\n"
                        + rows_block(builder.files) + "\n\n"
                        f"{marker}{fence}md\n"
                        f"{pad}{aggregate_line(stale)}\n"
                        f"{pad}{fence}\n"
                        f"{pad}{aggregate_line(correct)}\n"
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)
                    self.assertIn(correct, out)
                    self.assertNotIn(stale, out)

    def test_ascii_only_ordered_markers_and_paragraph_interruption(self):
        with self.subTest(case="non_ascii_arabic_digit_marker"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "١. ~~~md\n"
                    "   ~~~\n"
                    + self._canonical_section(builder.files, correct)
                    + "~~~\n"
                )
                code, out = run_main(root)
                self.assertEqual(code, 1, out)
                self.assertIn("no rows under '## Fixture digest index'", out)

        with self.subTest(case="ordered_two_cannot_interrupt_paragraph"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "Instructions\n"
                    "2. ~~~md\n"
                    "   ~~~\n"
                    + self._canonical_section(builder.files, correct)
                    + "~~~\n"
                )
                code, out = run_main(root)
                self.assertEqual(code, 1, out)
                self.assertIn("no rows under '## Fixture digest index'", out)

        with self.subTest(case="ordered_one_can_interrupt_paragraph"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "Instructions\n"
                    "1. ~~~md\n"
                    "   ~~~\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

    def test_raw_html_blocks_suppress_comments_and_fences(self):
        for tag in ("textarea", "pre", "script", "style"):
            with self.subTest(tag=tag):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    builder = build_tree(root)
                    correct = aggregate(builder.files)
                    builder.write_raw(
                        f"<{tag}>\n"
                        "<!-- literal text\n"
                        "~~~\n"
                        f"</{tag}>\n\n"
                        + self._canonical_section(builder.files, correct)
                    )
                    code, out = run_main(root)
                    self.assertEqual(code, 0, out)
                    self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(case="same_line_raw_html_does_not_suppress_next_line"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "<PRE>~~~</PRE>\n\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)

        with self.subTest(case="raw_html_inside_list_item"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                builder = build_tree(root)
                correct = aggregate(builder.files)
                builder.write_raw(
                    "- <textarea>\n"
                    "  <!-- literal\n"
                    "  </textarea>\n\n"
                    + self._canonical_section(builder.files, correct)
                )
                code, out = run_main(root)
                self.assertEqual(code, 0, out)
                self.assertIn("OK: 3 fixtures match", out)


if __name__ == "__main__":
    unittest.main()
