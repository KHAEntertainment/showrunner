"""Package hygiene and producer-to-consumer contract tests for skills/showrunner (WP-2, #199)."""

from __future__ import annotations

import copy
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOWRUNNER = ROOT / "skills" / "showrunner"
DEV_DIR = ROOT / "skills" / "dev"
DEV_SCRIPTS = DEV_DIR / "scripts"
EXAMPLE_PROJECT = SHOWRUNNER / "examples" / "example.project.json"
AUTHORITY_FIXTURES = ROOT / "tests" / "fixtures" / "authority"

if str(DEV_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(DEV_SCRIPTS))

import goal_authority as ga  # noqa: E402
import goal_recovery as rc  # noqa: E402
import goal_run as gr  # noqa: E402


def _parse_utc(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must be timezone-qualified")
    return parsed.astimezone(timezone.utc)


def _check_and_project_merge_grant(
    grant: dict,
    ledger: dict,
    *,
    expected_holder: str,
    expected_issue: str,
    expected_repo: str,
    expected_pr: int,
    expected_head_sha: str,
    now: str,
) -> tuple[bool, str, dict | None]:
    """Apply Showrunner phases/grants.md Begin checks before projecting to Dev."""
    if ledger.get("paused") is not None:
        return False, "paused", None
    if grant.get("kind") != "merge":
        return False, "wrong_kind", None
    if grant.get("state") != "in_progress":
        return False, "wrong_state", None
    started_at = grant.get("started_at")
    if not isinstance(started_at, str) or not started_at.strip():
        return False, "missing_started_at", None
    if grant.get("holder") != expected_holder:
        return False, "wrong_holder", None
    if grant.get("issue") != expected_issue:
        return False, "wrong_issue", None
    if grant.get("repo") != expected_repo:
        return False, "wrong_repo", None
    if grant.get("epoch") != ledger.get("foreman_epoch"):
        return False, "wrong_epoch", None
    if grant.get("pr") != expected_pr:
        return False, "wrong_pr", None
    if grant.get("head_sha") != expected_head_sha:
        return False, "wrong_head_sha", None
    now_dt = _parse_utc(now)
    expires = grant.get("expires")
    if not expires or now_dt >= _parse_utc(expires):
        return False, "expired", None
    return True, "ok", {"pr": grant["pr"], "head": grant["head_sha"]}


class ShowrunnerPackageHygieneTests(unittest.TestCase):
    def test_expected_file_inventory_and_dropped_legacy_scripts(self) -> None:
        files = sorted(p.relative_to(SHOWRUNNER) for p in SHOWRUNNER.rglob("*") if p.is_file())
        self.assertEqual(len(files), 42, f"expected 42 vendored files, got {len(files)}")
        self.assertFalse((SHOWRUNNER / "scripts" / "install-skill.sh").exists())
        self.assertFalse((SHOWRUNNER / "scripts" / "link-harnesses.sh").exists())
        example_files = sorted(p.name for p in (SHOWRUNNER / "examples").iterdir() if p.is_file())
        self.assertEqual(example_files, ["example.project.json"])

    def test_frontmatter_and_owner_invocation_alias(self) -> None:
        text = (SHOWRUNNER / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        frontmatter = text.split("\n---\n", 1)[0]
        self.assertIn("\nname: showrunner\n", frontmatter)
        self.assertIn("\ndisable-model-invocation: false\n", frontmatter)
        self.assertIn("/dev:showrunner", text)
        self.assertIn("/showrunner", text)
        self.assertIn("#243", text)
        self.assertIn("orchestrator.workflow", text)

    def test_no_structural_leaks_dev_skill_cjk_or_home_paths(self) -> None:
        dev_skill_re = re.compile(r"dev-skill", re.IGNORECASE)
        tailnet_re = re.compile(r"\.ts\.net\b", re.IGNORECASE)
        home_re = re.compile(r"(?<![\w.])/Users/\w|(?<![\w.])/home/\w|C:\\Users\\\w")
        uuid_re = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
        nil_uuid = "00000000-0000-0000-0000-000000000000"
        cjk_re = re.compile(r"[\u3400-\u9fff]")

        for path in sorted(SHOWRUNNER.rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(SHOWRUNNER)
            self.assertIsNone(dev_skill_re.search(text), f"dev-skill ref in {rel}")
            self.assertIsNone(tailnet_re.search(text), f"tailnet host in {rel}")
            self.assertIsNone(home_re.search(text), f"home path in {rel}")
            self.assertIsNone(cjk_re.search(text), f"CJK text in {rel}")
            non_nil_uuids = [u for u in uuid_re.findall(text) if u.lower() != nil_uuid]
            self.assertEqual(non_nil_uuids, [], f"non-nil UUID(s) in {rel}: {non_nil_uuids}")

    def test_markdown_skill_dir_references_normalized_and_quoted_for_spaces(self) -> None:
        legacy_re = re.compile(r"\$SKILL_DIR|<SKILL_DIR>|\$\{SKILL_DIR\}")
        ref_re = re.compile(r"\$\{CLAUDE_SKILL_DIR\}/([^`\s)'\"]+)")
        bash_cmd_re = re.compile(r'(bash\s+"?\$\{CLAUDE_SKILL_DIR\}/scripts/[^\n`]+?)(?=[`,;]|$)')
        stamped_root = "/tmp/config with spaces/skills/dev-showrunner"
        checked_commands = 0

        for path in sorted(SHOWRUNNER.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(SHOWRUNNER)
            self.assertIsNone(legacy_re.search(text), f"legacy SKILL_DIR ref in {rel}")
            for ref in ref_re.findall(text):
                self.assertTrue((SHOWRUNNER / ref).is_file(), f"{rel} references missing {ref}")
            for match in bash_cmd_re.finditer(text):
                raw_cmd = match.group(1).strip()
                # Strip markdown table cell terminator and trailing prose words after script args.
                raw_cmd = raw_cmd.split("|", 1)[0].strip()
                stamped_cmd = raw_cmd.replace("${CLAUDE_SKILL_DIR}", stamped_root)
                argv = shlex.split(stamped_cmd)
                self.assertGreaterEqual(len(argv), 2, f"{rel}: {raw_cmd}")
                self.assertEqual(argv[0], "bash", f"{rel}: {raw_cmd}")
                self.assertTrue(
                    argv[1].startswith(f"{stamped_root}/scripts/"),
                    f"{rel}: unquoted path split in {argv!r}",
                )
                checked_commands += 1

        self.assertGreater(checked_commands, 0, "expected at least one bash script invocation")

    def test_rc2_reply_safeguards_and_routing_hold_preserved(self) -> None:
        runtime = (SHOWRUNNER / "runtime-compatibility.md").read_text(encoding="utf-8")
        open_ms = (SHOWRUNNER / "phases" / "open-milestone.md").read_text(encoding="utf-8")
        required_tokens = (
            "A bot is directly addressable by the owner; a worker reports to its assigning coordinator.",
            "Before creation**, check the target host, approved launch folder and role route.",
            "traycer_configure_agent",
            'routing: "hold"',
            "even when the workspace folder already matches",
            "Only after verifying those records does it send explicit acceptance",
            "traycer_reply",
            "must_read",
            "turn=goes_on",
            "turn=ends",
            "traycer_request_input",
            "traycer_request_update",
            "answeredInChat",
            "The default is manual intake on every harness.",
            "verify predecessor cancellation even when the successor is manual.",
        )
        for token in required_tokens:
            self.assertIn(token, runtime, f"missing RC2+reply safeguard: {token}")

        self.assertIn('routing: "hold"', open_ms)
        self.assertIn("even when the workspace folder already matches", open_ms)
        self.assertIn("traycer_configure_agent", open_ms)

    def test_user_prompts_use_dev_showrunner_not_legacy_foreman(self) -> None:
        for rel in (
            "scripts/init-project.sh",
            "scripts/preflight.sh",
            "phases/init.md",
            "templates/FEATURE_PLAN.md",
        ):
            text = (SHOWRUNNER / rel).read_text(encoding="utf-8")
            self.assertNotIn("/foreman init", text, rel)
            self.assertNotIn("/foreman intake", text, rel)
            self.assertIn("/dev:showrunner", text, rel)


class ShowrunnerProjectScriptTests(unittest.TestCase):
    def run_project_sh(self, field: str, project_file: Path | None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        env["FOREMAN_PROJECT_FILE"] = (
            str(project_file)
            if project_file is not None
            else str(SHOWRUNNER / "examples" / "does-not-exist.json")
        )
        return subprocess.run(
            ["bash", str(SHOWRUNNER / "scripts" / "project.sh"), field],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_example_project_json_sanitized_and_readable(self) -> None:
        data = json.loads(EXAMPLE_PROJECT.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "example-app")
        self.assertEqual(data["repo"]["github"], "example-org/example-app")
        self.assertEqual(data["orchestrator"]["workflow"], "/dev")
        self.assertEqual(data["memory"]["system"], "none")
        self.assertEqual(data["traycer"]["epic_id"], "00000000-0000-0000-0000-000000000000")

        res_workflow = self.run_project_sh("orchestrator.workflow", EXAMPLE_PROJECT)
        self.assertEqual(res_workflow.returncode, 0, res_workflow.stderr)
        self.assertEqual(res_workflow.stdout.strip(), "/dev")

        res_surfaces = self.run_project_sh("shared_surfaces", EXAMPLE_PROJECT)
        self.assertEqual(res_surfaces.returncode, 0, res_surfaces.stderr)
        self.assertIn("database/migrations", res_surfaces.stdout)

    def test_project_sh_missing_file_and_field_exit_codes(self) -> None:
        self.assertEqual(self.run_project_sh("orchestrator.workflow", None).returncode, 2)
        self.assertEqual(self.run_project_sh("does.not.exist", EXAMPLE_PROJECT).returncode, 3)

    def test_preflight_redacts_origin_url_credentials_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example-app"
            (folder / ".foreman").mkdir(parents=True)
            (folder / ".foreman" / "project.json").write_text(
                EXAMPLE_PROJECT.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (folder / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(folder),
                    "remote",
                    "add",
                    "origin",
                    "https://test-user:super-secret-token@github.com/example-org/example-app.git",
                ],
                check=True,
            )
            env = dict(os.environ, FOREMAN_HOME=str(folder), FOREMAN_HARNESS="claude")
            res = subprocess.run(
                ["bash", str(SHOWRUNNER / "scripts" / "preflight.sh")],
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            combined = res.stdout + res.stderr
            self.assertNotEqual(res.returncode, 0, combined)
            self.assertIn("is the app checkout", combined)
            self.assertIn("github.com/example-org/example-app.git", combined)
            self.assertNotIn("test-user", combined)
            self.assertNotIn("super-secret-token", combined)

    def test_preflight_fails_closed_on_malformed_origin_port(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example-app"
            (folder / ".foreman").mkdir(parents=True)
            (folder / ".foreman" / "project.json").write_text(
                EXAMPLE_PROJECT.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (folder / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(folder),
                    "remote",
                    "add",
                    "origin",
                    "https://test-user:super-secret-token@github.com:notaport/example-org/example-app.git",
                ],
                check=True,
            )
            env = dict(os.environ, FOREMAN_HOME=str(folder), FOREMAN_HARNESS="claude")
            res = subprocess.run(
                ["bash", str(SHOWRUNNER / "scripts" / "preflight.sh")],
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            combined = res.stdout + res.stderr
            self.assertNotEqual(res.returncode, 0, combined)
            self.assertIn("FAIL 1:", combined)
            self.assertNotIn("PASS 1:", combined)
            self.assertNotIn("no origin remote", combined)
            for forbidden in ("test-user", "super-secret-token", "notaport", "ValueError"):
                self.assertNotIn(forbidden, combined)

    def test_preflight_origin_slug_requires_owner_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example-app"
            (folder / ".foreman").mkdir(parents=True)
            (folder / ".foreman" / "project.json").write_text(
                EXAMPLE_PROJECT.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (folder / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(folder),
                    "remote",
                    "add",
                    "origin",
                    "https://github.com/not-example-org/example-app.git",
                ],
                check=True,
            )
            env = dict(os.environ, FOREMAN_HOME=str(folder), FOREMAN_HARNESS="claude")
            res = subprocess.run(
                ["bash", str(SHOWRUNNER / "scripts" / "preflight.sh")],
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            combined = res.stdout + res.stderr
            self.assertEqual(res.returncode, 0, combined)
            self.assertIn("PASS 1:", combined)
            self.assertNotIn("is the app checkout", combined)

    def test_preflight_normalizes_scp_ssh_origins(self) -> None:
        cases = [
            ("git@github.com:example-org/example-app.git", False, "FAIL 1:"),
            ("github.com:example-org/example-app.git", False, "FAIL 1:"),
            ("github.com:not-example-org/example-app.git", True, "PASS 1:"),
        ]
        for origin_url, should_pass, expected_marker in cases:
            with self.subTest(origin=origin_url), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / "example-app"
                (folder / ".foreman").mkdir(parents=True)
                (folder / ".foreman" / "project.json").write_text(
                    EXAMPLE_PROJECT.read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                (folder / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
                subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True)
                subprocess.run(
                    ["git", "-C", str(folder), "remote", "add", "origin", origin_url],
                    check=True,
                )
                env = dict(os.environ, FOREMAN_HOME=str(folder), FOREMAN_HARNESS="claude")
                res = subprocess.run(
                    ["bash", str(SHOWRUNNER / "scripts" / "preflight.sh")],
                    cwd=folder,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                combined = res.stdout + res.stderr
                if should_pass:
                    self.assertEqual(res.returncode, 0, combined)
                    self.assertNotIn("is the app checkout", combined)
                else:
                    self.assertNotEqual(res.returncode, 0, combined)
                    self.assertIn("is the app checkout", combined)
                self.assertIn(expected_marker, combined)


class ProducerToConsumerContractTests(unittest.TestCase):
    def _managed_entry(self, **overrides):
        sha_src = "sha256:" + "1" * 64
        sha_app = "sha256:" + "2" * 64
        entry = {
            "version": "assignment-v1",
            "repo": "example-org/example-app",
            "run": "run-showrunner-wp2",
            "mode": "managed",
            "kind": "plan",
            "lead": {"agent_id": "bot-orch-1", "harness": "claude", "model": "opus"},
            "plan_ref": {
                "origin": "docs/plan.md",
                "source_revision": sha_src,
                "approved_revision": sha_app,
                "approval": {
                    "authority": {"agent_id": "owner-1", "harness": "claude", "model": "opus"},
                    "evidence": {
                        "reference": "example-org/example-app@0123456789abcdef0123456789abcdef01234567",
                        "digest": "sha256:" + "c" * 64,
                    },
                },
                "producer": {"session": "sess-1", "harness": "claude"},
            },
            "source": f"docs/plan.md@{sha_app}",
            "approval_revision": sha_app,
            "fixed_issues": ["example-org/example-app#199"],
            "coordinator": {"agent_id": "showrunner-bot-1", "harness": "claude", "model": "opus"},
            "charter_revision": "sha256:" + "d" * 64,
            "contract_refs": ["contract-registry/index.md#cr-1"],
        }
        entry.update(overrides)
        return entry

    def test_managed_arm_and_frozen_scope_guard(self) -> None:
        missing = gr.arm(
            self._managed_entry(coordinator=None, charter_revision=None, contract_refs=None)
        )
        self.assertEqual(missing.outcome, "invalid")
        self.assertEqual(missing.reason, "managed_missing_bindings")

        armed = gr.arm(self._managed_entry())
        self.assertTrue(armed.may_proceed, armed.reason)
        self.assertEqual(armed.value.assignment.mode, "managed")
        self.assertEqual(armed.value.assignment.coordinator["agent_id"], "showrunner-bot-1")

        downgrade = gr.guard_frozen_scope(armed.value, mode="standalone")
        self.assertEqual(downgrade.outcome, "invalid")
        self.assertEqual(downgrade.reason, "managed_to_standalone")

    def test_merge_grant_begin_checks_and_projection_to_decide_merge(self) -> None:
        grants_doc = (SHOWRUNNER / "phases" / "grants.md").read_text(encoding="utf-8")
        for token in ("`merge`", "`head_sha`", "`state: in_progress`"):
            self.assertIn(token, grants_doc)

        grant = json.loads((AUTHORITY_FIXTURES / "grant-valid.json").read_text(encoding="utf-8"))["grant"]
        request_base = json.loads(
            (AUTHORITY_FIXTURES / "merge-request-valid.json").read_text(encoding="utf-8")
        )["request"]
        record = json.loads(
            (AUTHORITY_FIXTURES / "conformance-different-family.json").read_text(encoding="utf-8")
        )["record"]
        head = record["head"]
        now = "2099-01-01T12:00:00Z"
        ledger = ga.MergeLedger(run_id=grant["run_id"])
        gates = ga.check_gates(
            record,
            current_head=head,
            destination_result={"status": "ready"},
            open_asks=[],
            external_review="clear",
            ci_required_checks="pass",
        )
        self.assertTrue(gates.may_proceed, gates.detail)

        # Independently supplied Showrunner kind: merge producer grant fixture
        # (literal bindings matching FOREMAN_STATE_TEMPLATE.md / phases/grants.md).
        active_ledger = {"foreman_epoch": 5, "paused": None}
        paused_ledger = {
            "foreman_epoch": 5,
            "paused": {
                "since": "2027-01-01T00:00:00Z",
                "by": "owner",
                "reason": "hold",
                "scope": "all",
            },
        }
        showrunner_grant = {
            "id": "e5-mg-11",
            "kind": "merge",
            "holder": "bot-orch-1",
            "issue": "OWNER/synthetic-repo#1",
            "repo": "OWNER/synthetic-repo",
            "pr": 11,
            "head_sha": "sha256:00000000000000000000000000000000000000000000000000000000000000a1",
            "epoch": 5,
            "state": "in_progress",
            "granted_at": "2099-01-01T00:00:00Z",
            "started_at": "2099-01-01T00:05:00Z",
            "expires": "2099-01-02T00:00:00Z",
            "finish_by": "",
        }
        check_kwargs = dict(
            expected_holder="bot-orch-1",
            expected_issue="OWNER/synthetic-repo#1",
            expected_repo="OWNER/synthetic-repo",
            expected_pr=11,
            expected_head_sha="sha256:00000000000000000000000000000000000000000000000000000000000000a1",
            now="2099-01-01T12:00:00Z",
        )

        # (a) Raw unprojected Showrunner grant (head_sha instead of head) fails decide_merge.
        raw_req = copy.deepcopy(request_base)
        raw_req["foreman_grant"] = copy.deepcopy(showrunner_grant)
        res_raw = ga.decide_merge(grant, ledger, raw_req, now, gates, ga.MODE_MANAGED)
        self.assertEqual((res_raw.outcome, res_raw.reason), ("invalid", "foreman_grant_missing"))

        # (b) Valid open grant passing Begin checks projects cleanly to accept.
        ok, reason, projected = _check_and_project_merge_grant(
            showrunner_grant, active_ledger, **check_kwargs
        )
        self.assertTrue(ok, reason)
        req_ok = copy.deepcopy(request_base)
        req_ok["foreman_grant"] = projected
        res_ok = ga.decide_merge(grant, ledger, req_ok, now, gates, ga.MODE_MANAGED)
        self.assertEqual(res_ok.outcome, "accept", res_ok.reason)

        # (c) Every Begin-check failure is rejected before projection.
        bad_cases = [
            ("missing_started_at", {**showrunner_grant, "started_at": ""}, active_ledger),
            ("exact_expiry", {**showrunner_grant, "expires": "2099-01-01T12:00:00Z"}, active_ledger),
            ("wrong_issue", {**showrunner_grant, "issue": "OWNER/synthetic-repo#999"}, active_ledger),
            ("wrong_head_sha", {**showrunner_grant, "head_sha": "sha256:" + "e" * 64}, active_ledger),
            ("wrong_holder", {**showrunner_grant, "holder": "other-bot"}, active_ledger),
            ("wrong_repo", {**showrunner_grant, "repo": "other-org/other-repo"}, active_ledger),
            ("wrong_epoch", {**showrunner_grant, "epoch": 4}, active_ledger),
            ("wrong_state", {**showrunner_grant, "state": "issued"}, active_ledger),
            ("expired", {**showrunner_grant, "expires": "2099-01-01T11:59:59Z"}, active_ledger),
            ("paused", showrunner_grant, paused_ledger),
        ]
        for expected_reason, candidate, coord_ledger in bad_cases:
            with self.subTest(case=expected_reason):
                ok_bad, bad_reason, proj_bad = _check_and_project_merge_grant(
                    candidate, coord_ledger, **check_kwargs
                )
                self.assertFalse(ok_bad)
                expected = "expired" if expected_reason == "exact_expiry" else expected_reason
                self.assertEqual(bad_reason, expected)
                self.assertIsNone(proj_bad)

    def test_status_marks_cover_all_six_foreman_marks(self) -> None:
        status_doc = (SHOWRUNNER / "phases" / "status.md").read_text(encoding="utf-8").lower()
        status_phrases = {
            "workflow phase reported": "workflow phase reported since the last status",
            "acceptance lane": "acceptance lane",
            "independent review": "independent review",
            "post-merge record for every merge": "post-merge verification record present for every merge",
            "seat receipts current": "seat receipts",
            "lane upkeep": "lane upkeep",
        }
        self.assertEqual(set(status_phrases), set(ga.FOREMAN_MARKS))
        for mark, phrase in status_phrases.items():
            self.assertIn(phrase, status_doc, f"status.md missing conformance mark: {mark}")

        record = json.loads(
            (AUTHORITY_FIXTURES / "conformance-different-family.json").read_text(encoding="utf-8")
        )["record"]
        family_map = {
            (e["harness"], e["model"]): e["family"]
            for e in json.loads((AUTHORITY_FIXTURES / "sc4-family-map.json").read_text(encoding="utf-8"))["entries"]
        }
        res = ga.evaluate_conformance(record, family_map=family_map)
        self.assertTrue(res.may_proceed, res.detail)

    def test_recovery_rejects_second_writer_and_managed_fallback(self) -> None:
        checkpoint = rc.build_checkpoint_reference(
            run="run-showrunner-wp2",
            session="sess-1",
            event="evt-1",
            adapter="showrunner",
            version="0.3.15",
            note_revision="sha256:" + "0" * 64,
            freshness="2099-01-02T00:00:00Z",
            authoritative_refs=["docs/plan.md"],
            coverage="top_level",
        ).value
        obligations = rc.Obligations(
            children=("child-1",),
            owed_replies=("reply-1",),
            original_request="request-1",
            responsible_party="lead-1",
            evidence=("ev-1",),
            consumed_allowances=("allow-1",),
            worker_count=1,
            defect_episode=1,
            fix_batch_count=0,
            owner_escalation=False,
        )
        base = dict(
            checkpoint=checkpoint,
            note_status=rc.NOTE_CURRENT,
            checkpoint_available=True,
            outstanding_waits=(),
            protected_restrictions=(),
            event_identity="evt-1",
            event_kind=rc.EVENT_KIND_COMPACTION,
            ledger=rc.EventLedger(),
            obligations_before=obligations,
            obligations_after=obligations,
            current_source="docs/plan.md@rev-1",
            approved_source="docs/plan.md@rev-1",
            charter_revision="charter-r1",
            approved_charter_revision="charter-r1",
            current_heads=("head-1",),
            recorded_heads=("head-1",),
            invalidation=(),
            policy=rc.BoundsPolicy(),
            counters=rc.RunCounters(),
            approval_time="2099-01-01T00:00:00Z",
            now="2099-01-01T10:00:00Z",
            authority_bindings=("lead-1",),
        )
        res_writer = rc.admit_recovery(rc.RecoveryInput(**{**base, "sole_writer": False}))
        self.assertEqual((res_writer.outcome, res_writer.reason), ("invalid", "second_writer"))

        res_fallback = rc.admit_recovery(rc.RecoveryInput(**{**base, "managed_fallback": True}))
        self.assertEqual((res_fallback.outcome, res_fallback.reason), ("invalid", "managed_to_standalone"))

    def test_context_reset_clock_alignment_for_seat_swaps(self) -> None:
        retire_md = (SHOWRUNNER / "phases" / "retire.md").read_text(encoding="utf-8")
        brief_md = (SHOWRUNNER / "templates" / "ORCHESTRATOR_BRIEF.md").read_text(encoding="utf-8")
        for doc in (retire_md, brief_md):
            self.assertIn("goal_run.context_resets", doc)
            self.assertIn("context-resetting seat swap", doc)
            self.assertIn("preserves context", doc) if doc is brief_md else self.assertIn("context-preserving", doc)

        # Context-resetting seat swap counts once; duplicate notice adds nothing.
        reset_res = rc.account_event(rc.EventLedger(), "swap-reset-1", rc.EVENT_KIND_COMPACTION)
        self.assertEqual(reset_res.outcome, "accept")
        self.assertEqual(reset_res.detail["result"], "counted_once")
        self.assertTrue(reset_res.detail["counted"])
        dup_res = rc.account_event(reset_res.value, "swap-reset-1", rc.EVENT_KIND_COMPACTION)
        self.assertEqual(dup_res.outcome, "accept")
        self.assertEqual(dup_res.detail["result"], "counted_once")
        self.assertFalse(dup_res.detail["counted"])
        self.assertTrue(dup_res.detail["duplicate"])

    def test_dev_phase_docs_link_to_showrunner_managed_bridge(self) -> None:
        goal_md = (DEV_DIR / "phases" / "goal.md").read_text(encoding="utf-8")
        phase4_md = (DEV_DIR / "phases" / "phase4.md").read_text(encoding="utf-8")
        self.assertIn("/dev:showrunner", goal_md)
        self.assertIn("goal_run.context_resets", goal_md)
        self.assertIn("Showrunner's audit phase", goal_md)
        for token in (
            "foreman_grant",
            "FOREMAN_HOME/.foreman/state.md",
            "../showrunner/phases/grants.md",
            "../dev-showrunner/phases/grants.md",
            "holder",
            "issue",
            "repo",
            "epoch",
            "paused",
            "started_at",
            "now < expires",
            "head_sha",
            "check_gates",
            "foreman_mark",
        ):
            self.assertIn(token, phase4_md)
        self.assertIn("never close or reopen\n   managed Issues directly", phase4_md)


if __name__ == "__main__":
    unittest.main()
