"""Package hygiene and producer-to-consumer contract tests for skills/showrunner (WP-2, #199)."""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOWRUNNER = ROOT / "skills" / "showrunner"
DEV_DIR = ROOT / "skills" / "dev"
DEV_SCRIPTS = DEV_DIR / "scripts"
EXAMPLE_PROJECT = SHOWRUNNER / "examples" / "example.project.json"
AUTHORITY_FIXTURES = ROOT / "tests" / "fixtures" / "authority"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gr = _load("goal_run", DEV_SCRIPTS / "goal_run.py")
ga = _load("goal_authority", DEV_SCRIPTS / "goal_authority.py")
rc = _load("goal_recovery", DEV_SCRIPTS / "goal_recovery.py")


class ShowrunnerPackageHygieneTests(unittest.TestCase):
    def test_expected_file_inventory_and_dropped_legacy_scripts(self) -> None:
        files = sorted(p.relative_to(SHOWRUNNER) for p in SHOWRUNNER.rglob("*") if p.is_file())
        self.assertEqual(len(files), 42, f"expected 42 vendored files, got {len(files)}")
        self.assertFalse((SHOWRUNNER / "scripts" / "install-skill.sh").exists())
        self.assertFalse((SHOWRUNNER / "scripts" / "link-harnesses.sh").exists())
        self.assertFalse((SHOWRUNNER / "examples" / "mitemasu.project.json").exists())
        self.assertTrue(EXAMPLE_PROJECT.is_file())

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

    def test_no_private_names_dev_skill_cjk_or_home_paths(self) -> None:
        banned_re = re.compile(
            r"mitemasu|bnpl|tail214dbb|KHA-428|anime-track-pro|foreman-showrunner|dev-skill",
            re.IGNORECASE,
        )
        home_re = re.compile(r"(?<![\w.])/Users/\w|(?<![\w.])/home/\w|C:\\Users\\\w")
        cjk_re = re.compile(r"[\u3400-\u9fff]")

        for path in sorted(SHOWRUNNER.rglob("*")):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(SHOWRUNNER)
            self.assertIsNone(banned_re.search(text), f"banned token in {rel}")
            self.assertIsNone(home_re.search(text), f"home path in {rel}")
            self.assertIsNone(cjk_re.search(text), f"CJK text in {rel}")

    def test_markdown_skill_dir_references_normalized_and_resolve(self) -> None:
        legacy_re = re.compile(r"\$SKILL_DIR|<SKILL_DIR>|\$\{SKILL_DIR\}")
        ref_re = re.compile(r"\$\{CLAUDE_SKILL_DIR\}/([^`\s)'\"]+)")
        for path in sorted(SHOWRUNNER.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(SHOWRUNNER)
            self.assertIsNone(legacy_re.search(text), f"legacy SKILL_DIR ref in {rel}")
            for ref in ref_re.findall(text):
                target = SHOWRUNNER / ref
                self.assertTrue(target.is_file(), f"{rel} references missing {ref}")

    def test_rc2_reply_safeguards_preserved(self) -> None:
        runtime = (SHOWRUNNER / "runtime-compatibility.md").read_text(encoding="utf-8")
        required_tokens = (
            "A bot is directly addressable by the owner; a worker reports to its assigning coordinator.",
            "Before creation**, check the target host, approved launch folder and role route.",
            "traycer_configure_agent",
            "routing",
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


class ShowrunnerProjectScriptTests(unittest.TestCase):
    def run_project_sh(self, field: str, project_file: Path | None) -> subprocess.CompletedProcess[str]:
        env = dict(os.environ)
        if project_file is not None:
            env["FOREMAN_PROJECT_FILE"] = str(project_file)
        else:
            env["FOREMAN_PROJECT_FILE"] = str(SHOWRUNNER / "examples" / "does-not-exist.json")
        return subprocess.run(
            ["bash", str(SHOWRUNNER / "scripts" / "project.sh"), field],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_example_project_json_sanitized_and_readable(self) -> None:
        data = json.loads(EXAMPLE_PROJECT.read_text(encoding="utf-8"))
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

    def test_merge_grant_bridge_matches_showrunner_grant_schema(self) -> None:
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

        # Missing or wrong head grant fails closed in managed mode.
        res_missing = ga.decide_merge(grant, ledger, copy.deepcopy(request_base), now, gates, ga.MODE_MANAGED)
        self.assertEqual((res_missing.outcome, res_missing.reason), ("invalid", "foreman_grant_missing"))

        showrunner_grant = {
            "id": "e1-mg-11",
            "kind": "merge",
            "pr": request_base["pr"],
            "head_sha": head,
            "state": "in_progress",
        }
        req_with_grant = copy.deepcopy(request_base)
        req_with_grant["foreman_grant"] = {
            "pr": showrunner_grant["pr"],
            "head": showrunner_grant["head_sha"],
        }
        res_ok = ga.decide_merge(grant, ledger, req_with_grant, now, gates, ga.MODE_MANAGED)
        self.assertEqual(res_ok.outcome, "accept", res_ok.reason)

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

    def test_dev_phase_docs_link_to_showrunner_managed_bridge(self) -> None:
        goal_md = (DEV_DIR / "phases" / "goal.md").read_text(encoding="utf-8")
        phase4_md = (DEV_DIR / "phases" / "phase4.md").read_text(encoding="utf-8")
        self.assertIn("/dev:showrunner", goal_md)
        self.assertIn("context_resets", goal_md)
        self.assertIn("foreman_grant", phase4_md)
        self.assertIn("phases/grants.md", phase4_md)
        self.assertIn("foreman_mark", phase4_md)


if __name__ == "__main__":
    unittest.main()
