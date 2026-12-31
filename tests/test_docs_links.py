"""Tests that repository-relative Markdown links in README.md and docs/ resolve.

Covers Issue #258:
- Walks README.md and every docs/**/*.md.
- Fails naming the file and target for any repository-relative link whose
  target does not exist within the repository.
- Skips and lists external links (scheme:), pure anchors (#...), and
  out-of-repository paths starting with ~ or /.
"""

from __future__ import annotations

import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

FENCE_RE = re.compile(r"^(```+|~~~+)(.*)$")
# Match inline code spans first so literal `[text](target)` examples in code
# are skipped while links with inline-code text like [`file`](path.md) match.
TOKEN_RE = re.compile(r"`[^`\n]+`|\[[^\]]*\]\(([^)\n]+)\)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def iter_doc_files(root: Path) -> list[Path]:
    files: list[Path] = []
    readme = root / "README.md"
    if readme.is_file():
        files.append(readme)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        files.extend(sorted(docs_dir.rglob("*.md")))
    return files


def normalize_target(raw: str) -> str:
    target = raw.strip()
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")].strip()
    if not target:
        return ""
    return target.split(None, 1)[0]


def extract_links(text: str) -> list[str]:
    targets: list[str] = []
    in_fence = False
    fence_char = ""
    fence_len = 0

    for line in text.splitlines():
        match = FENCE_RE.match(line.strip())
        if match:
            run, rest = match.group(1), match.group(2).strip()
            if not in_fence:
                in_fence = True
                fence_char = run[0]
                fence_len = len(run)
                continue
            if run[0] == fence_char and len(run) >= fence_len and rest == "":
                in_fence = False
                continue
        if in_fence:
            continue
        for token in TOKEN_RE.finditer(line):
            raw = token.group(1)
            if raw is None:
                continue
            target = normalize_target(raw)
            if target:
                targets.append(target)
    return targets


def classify_target(target: str) -> tuple[str | None, str]:
    """Return (skip_reason, relative_path_part)."""
    if target.startswith("#"):
        return "anchor", ""
    if SCHEME_RE.match(target):
        return "external", ""
    if target.startswith(("~", "/")):
        return "out_of_repo", ""
    path_part = target.split("#", 1)[0].split("?", 1)[0].strip()
    if not path_part:
        return "anchor", ""
    return None, path_part


def check_docs_links(
    root: Path,
) -> tuple[list[tuple[str, str]], list[tuple[str, str, str]]]:
    resolved_root = root.resolve()
    broken: list[tuple[str, str]] = []
    skipped: list[tuple[str, str, str]] = []

    for doc in iter_doc_files(root):
        rel_file = doc.relative_to(root).as_posix()
        text = doc.read_text(encoding="utf-8")
        for target in extract_links(text):
            reason, path_part = classify_target(target)
            if reason is not None:
                skipped.append((rel_file, target, reason))
                continue
            resolved = (doc.parent / path_part).resolve()
            try:
                resolved.relative_to(resolved_root)
            except ValueError:
                broken.append((rel_file, target))
                continue
            if not resolved.exists():
                broken.append((rel_file, target))

    return broken, skipped


def format_skipped(skipped: list[tuple[str, str, str]]) -> str:
    return "\n".join(
        f"SKIP [{reason}]: {rel_file} -> {target}"
        for rel_file, target, reason in skipped
    )


def format_broken(broken: list[tuple[str, str]]) -> str:
    lines = ["Broken repository-relative Markdown links:"]
    lines.extend(f"  - {rel_file} -> {target}" for rel_file, target in broken)
    return "\n".join(lines)


class DocsLinksTests(unittest.TestCase):
    def test_readme_links_to_namespace_migration(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        install = (ROOT / "docs/install.md").read_text(encoding="utf-8")
        self.assertIn("(docs/install.md#migrate-to-the-dev-suite)", readme)
        self.assertIn("### Migrate to the dev suite", install)
        self.assertIn("claude plugin uninstall dev-skill@kha-marketplace", install)
        self.assertIn("claude plugin install dev@kha-marketplace", install)

    def _assert_docs_links_resolve(self, root: Path) -> list[tuple[str, str, str]]:
        broken, skipped = check_docs_links(root)
        if skipped:
            print(format_skipped(skipped))
        if broken:
            self.fail(format_broken(broken))
        return skipped

    def test_docs_relative_links_resolve(self) -> None:
        self._assert_docs_links_resolve(ROOT)

    def test_docs_links_reports_broken_target(self) -> None:
        with tempfile.TemporaryDirectory() as outer:
            outer_path = Path(outer)
            escaped = outer_path / "outside.md"
            escaped.write_text("# outside\n", encoding="utf-8")
            root = outer_path / "repo"
            docs = root / "docs"
            docs.mkdir(parents=True)
            (root / "README.md").write_text(
                "See [missing](docs/does-not-exist.md) and "
                "[frag](docs/also-missing.md#section).\n",
                encoding="utf-8",
            )
            (docs / "guide.md").write_text(
                "Escape [out](../../outside.md).\n",
                encoding="utf-8",
            )

            with self.assertRaises(AssertionError) as ctx:
                self._assert_docs_links_resolve(root)

            message = str(ctx.exception)
            self.assertIn("README.md", message)
            self.assertIn("docs/does-not-exist.md", message)
            self.assertIn("docs/also-missing.md#section", message)
            self.assertIn("docs/guide.md", message)
            self.assertIn("../../outside.md", message)

    def test_docs_links_skips_out_of_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            docs = root / "docs"
            docs.mkdir()
            (docs / "note.md").write_text("# Note\n", encoding="utf-8")
            (root / "README.md").write_text(
                "\n".join(
                    [
                        "[home](~/secret/notes.md)",
                        "[abs](/etc/hosts)",
                        "[web](https://example.com/page)",
                        "[mail](mailto:test@example.com)",
                        "[here](#overview)",
                        "[ok](docs/note.md#top)",
                        "[`note`](docs/note.md \"Note title\")",
                        "Inline example `[fake](missing-inline.md)`.",
                        "```markdown",
                        "[fence](missing-fence.md)",
                        "```",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                skipped = self._assert_docs_links_resolve(root)

            skipped_targets = [target for _, target, _ in skipped]
            for expected in (
                "~/secret/notes.md",
                "/etc/hosts",
                "https://example.com/page",
                "mailto:test@example.com",
                "#overview",
            ):
                self.assertIn(expected, skipped_targets)
                self.assertIn(expected, buf.getvalue())
            self.assertNotIn("missing-inline.md", buf.getvalue())
            self.assertNotIn("missing-fence.md", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
