"""Unit, script-behavior, and doc-contract tests for Showrunner first-run setup (WP-3, #275)."""

from __future__ import annotations

import json
import os
import re
import shlex
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHOWRUNNER = ROOT / "skills" / "showrunner"
PREFLIGHT = SHOWRUNNER / "scripts" / "preflight.sh"
INIT_PROJECT = SHOWRUNNER / "scripts" / "init-project.sh"
EXAMPLE_PROJECT = SHOWRUNNER / "examples" / "example.project.json"


def _write_project_json(folder: Path, overrides: dict | None = None) -> Path:
    data = json.loads(EXAMPLE_PROJECT.read_text(encoding="utf-8"))
    data["name"] = folder.name
    if overrides:
        for key, value in overrides.items():
            parts = key.split(".")
            target = data
            for part in parts[:-1]:
                target = target[part]
            target[parts[-1]] = value
    path = folder / ".foreman" / "project.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _snapshot_tree(root: Path) -> list[tuple[str, bytes]]:
    entries: list[tuple[str, bytes]] = []
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        entries.append((rel, path.read_bytes() if path.is_file() else b"<dir>"))
    return entries


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    for var in [k for k in env if k.startswith("GIT_")]:
        env.pop(var, None)
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_SYSTEM"] = "/dev/null"
    if extra:
        env.update(extra)
    return env


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        env=_clean_env(),
        capture_output=True,
        text=True,
        check=check,
    )


def _run_probe(cwd: Path, *, env_extra: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess[str], dict]:
    env = _clean_env({"FOREMAN_HARNESS": "antigravity"})
    env.pop("FOREMAN_HOME", None)
    if env_extra:
        env.update(env_extra)
    res = subprocess.run(
        ["bash", str(PREFLIGHT), "--probe"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    payload = json.loads(res.stdout) if res.returncode == 0 and res.stdout.strip() else {}
    return res, payload


class PreflightProbeTests(unittest.TestCase):
    def test_probe_configured_and_read_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example-app"
            _write_project_json(folder)
            (folder / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
            _git("-C", str(folder), "init", "-q")
            before = _snapshot_tree(folder)

            res, data = _run_probe(folder)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(data["mode"], "configured")
            self.assertTrue(data["project_file_present"])
            self.assertTrue(data["ledger_present"])
            self.assertTrue(data["has_legacy_foreman_dir"])
            self.assertEqual(data["name"], "example-app")
            self.assertEqual(_snapshot_tree(folder), before)

    def test_probe_init_pending_for_todo_and_missing_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            todo_dir = Path(tmp) / "todo-proj"
            _write_project_json(
                todo_dir,
                {
                    "repo.github": "TODO owner/repo",
                    "orchestrator.harnessId": "TODO (select from active guide)",
                },
            )
            res_todo, data_todo = _run_probe(todo_dir)
            self.assertEqual(res_todo.returncode, 0, res_todo.stderr)
            self.assertEqual(data_todo["mode"], "init_pending")
            self.assertIn("repo.github", data_todo["reason"])
            self.assertIn("orchestrator.harnessId", data_todo["reason"])

            no_ledger_dir = Path(tmp) / "no-ledger"
            _write_project_json(no_ledger_dir)
            res_ledger, data_ledger = _run_probe(no_ledger_dir)
            self.assertEqual(res_ledger.returncode, 0, res_ledger.stderr)
            self.assertEqual(data_ledger["mode"], "init_pending")
            self.assertFalse(data_ledger["ledger_present"])
            self.assertIn("ledger missing", data_ledger["reason"])

    def test_probe_uninitialized_non_git_and_local_git_without_origin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "empty with spaces"
            plain.mkdir()
            res_plain, data_plain = _run_probe(plain)
            self.assertEqual(res_plain.returncode, 0, res_plain.stderr)
            self.assertEqual(data_plain["mode"], "uninitialized")
            self.assertFalse(data_plain["project_file_present"])

            local_git = Path(tmp) / "local-only"
            local_git.mkdir()
            _git("-C", str(local_git), "init", "-q")
            res_git, data_git = _run_probe(local_git)
            self.assertEqual(res_git.returncode, 0, res_git.stderr)
            self.assertEqual(data_git["mode"], "uninitialized")
            self.assertTrue(data_git.get("has_own_git"))

    def test_probe_app_checkout_variants_and_credential_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # (a) App checkout without .foreman/project.json, origin has credentials.
            app = Path(tmp) / "checkout with spaces"
            app.mkdir()
            _git("-C", str(app), "init", "-q")
            _git("-C", str(app), "remote", "add", "origin", "https://test-user:super-secret-token@github.com/example-org/example-app.git")
            res_app, data_app = _run_probe(app)
            self.assertEqual(res_app.returncode, 0, res_app.stderr)
            self.assertEqual(data_app["mode"], "app_checkout")
            self.assertEqual(data_app["origin"], "github.com/example-org/example-app.git")
            combined = res_app.stdout + res_app.stderr
            self.assertNotIn("test-user", combined)
            self.assertNotIn("super-secret-token", combined)

            # (b) Linked git worktree without origin remote or project.json.
            main_repo = Path(tmp) / "main-repo"
            main_repo.mkdir()
            _git("-C", str(main_repo), "init", "-q")
            _git("-C", str(main_repo), "-c", "user.name=tester", "-c", "user.email=tester@localhost", "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "init")
            wt = Path(tmp) / "linked-wt"
            _git("-C", str(main_repo), "worktree", "add", "-q", "-b", "wt", str(wt))
            res_wt, data_wt = _run_probe(wt)
            self.assertEqual(res_wt.returncode, 0, res_wt.stderr)
            self.assertEqual(data_wt["mode"], "app_checkout")
            self.assertTrue(data_wt["in_git_repo"])
            self.assertTrue(data_wt["is_linked_worktree"])
            self.assertNotIn("git_worktree", data_wt)
            self.assertTrue(data_app["in_git_repo"])
            self.assertFalse(data_app["is_linked_worktree"])
            self.assertNotIn("git_worktree", data_app)

            # (c) Folder with project.json whose SCP origin matches repo.github.
            scp_dir = Path(tmp) / "example-app"
            _write_project_json(scp_dir)
            _git("-C", str(scp_dir), "init", "-q")
            _git("-C", str(scp_dir), "remote", "add", "origin", "git@github.com:example-org/example-app.git")
            res_scp, data_scp = _run_probe(scp_dir)
            self.assertEqual(res_scp.returncode, 0, res_scp.stderr)
            self.assertEqual(data_scp["mode"], "app_checkout")
            self.assertEqual(data_scp["origin"], "github.com/example-org/example-app.git")

    def test_probe_invalid_config_cases_and_malformed_origin_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_json = Path(tmp) / "bad-json"
            (bad_json / ".foreman").mkdir(parents=True)
            (bad_json / ".foreman" / "project.json").write_text("{not json", encoding="utf-8")
            res, data = _run_probe(bad_json)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(data["mode"], "invalid_config")

            non_dict = Path(tmp) / "non-dict"
            (non_dict / ".foreman").mkdir(parents=True)
            (non_dict / ".foreman" / "project.json").write_text("[]", encoding="utf-8")
            res_nd, data_nd = _run_probe(non_dict)
            self.assertEqual(res_nd.returncode, 0, res_nd.stderr)
            self.assertEqual(data_nd["mode"], "invalid_config")

            mismatch = Path(tmp) / "actual-name"
            _write_project_json(mismatch, {"name": "other-name"})
            res_mm, data_mm = _run_probe(mismatch)
            self.assertEqual(res_mm.returncode, 0, res_mm.stderr)
            self.assertEqual(data_mm["mode"], "invalid_config")
            self.assertIn("does not match folder", data_mm["reason"])

            bad_kind = Path(tmp) / "bad-kind"
            _write_project_json(bad_kind, {"tracker.kind": "jira"})
            res_bk, data_bk = _run_probe(bad_kind)
            self.assertEqual(res_bk.returncode, 0, res_bk.stderr)
            self.assertEqual(data_bk["mode"], "invalid_config")

            bad_port = Path(tmp) / "bad-port"
            _write_project_json(bad_port)
            _git("-C", str(bad_port), "init", "-q")
            _git("-C", str(bad_port), "remote", "add", "origin", "https://test-user:super-secret-token@github.com:notaport/example-org/example-app.git")
            res_bp, data_bp = _run_probe(bad_port)
            self.assertEqual(res_bp.returncode, 0, res_bp.stderr)
            self.assertEqual(data_bp["mode"], "invalid_config")
            combined = res_bp.stdout + res_bp.stderr
            for forbidden in ("test-user", "super-secret-token", "notaport", "ValueError"):
                self.assertNotIn(forbidden, combined)

            other_home = Path(tmp) / "other-home"
            other_home.mkdir()
            wrong_cwd = Path(tmp) / "wrong-cwd"
            _write_project_json(wrong_cwd)
            res_wc, data_wc = _run_probe(wrong_cwd, env_extra={"FOREMAN_HOME": str(other_home)})
            self.assertEqual(res_wc.returncode, 0, res_wc.stderr)
            self.assertEqual(data_wc["mode"], "invalid_config")
            self.assertIn("FOREMAN_HOME", data_wc["reason"])

    def test_probe_rejects_unknown_argument(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                ["bash", str(PREFLIGHT), "--bogus"],
                cwd=tmp,
                env=_clean_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 2)

    def test_probe_strips_query_fragment_and_keeps_remote_off_python_argv(self) -> None:
        marker = "tok-sentinel-987654"
        cases = [
            (f"git@host.invalid:o/r.git?token={marker}", "app_checkout", "host.invalid/o/r.git"),
            (f"git@host.invalid:o/r.git#{marker}", "app_checkout", "host.invalid/o/r.git"),
            (f"https://user/secret-{marker}@host.invalid/o/r.git?token={marker}", "invalid_config", None),
            (f"https://bad host.invalid/o/r.git?token={marker}", "invalid_config", None),
            (f"git@bad host.invalid:o/r.git?token={marker}", "invalid_config", None),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            argv_log = Path(tmp) / "py_argv.log"
            real_py = subprocess.run(["which", "python3"], env=_clean_env(), capture_output=True, text=True, check=True).stdout.strip()
            wrapper = bin_dir / "python3"
            wrapper.write_text(
                f"#!/bin/sh\nprintf '%s\\n' \"$@\" >> {shlex.quote(str(argv_log))}\nexec {shlex.quote(real_py)} \"$@\"\n",
                encoding="utf-8",
            )
            wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
            env_extra = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}

            for idx, (origin_url, expected_mode, expected_origin) in enumerate(cases):
                with self.subTest(case=idx, expected_mode=expected_mode):
                    argv_log.write_text("", encoding="utf-8")
                    repo = Path(tmp) / f"case-{idx}"
                    repo.mkdir()
                    _git("-C", str(repo), "init", "-q")
                    _git("-C", str(repo), "remote", "add", "origin", origin_url)
                    res, data = _run_probe(repo, env_extra=env_extra)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(data["mode"], expected_mode)
                    if expected_origin is not None:
                        self.assertEqual(data.get("origin"), expected_origin)
                    combined = res.stdout + res.stderr
                    self.assertNotIn(marker, combined)
                    self.assertNotIn(f"secret-{marker}", combined)
                    logged_argv = argv_log.read_text(encoding="utf-8")
                    self.assertTrue(logged_argv.strip(), "argv recorder did not capture Python invocation")
                    self.assertNotIn(marker, logged_argv)
                    self.assertNotIn("host.invalid", logged_argv)

    def test_linked_worktree_outside_path_patterns_blocked_by_origin_slug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main_repo = Path(tmp) / "renamed-unrelated-root"
            main_repo.mkdir()
            _git("-C", str(main_repo), "init", "-q")
            _git("-C", str(main_repo), "remote", "add", "origin", "https://github.com/example-org/example-app.git")
            _git("-C", str(main_repo), "-c", "user.name=tester", "-c", "user.email=tester@localhost", "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "init")
            wt = Path(tmp) / "coord-disguised-wt"
            _git("-C", str(main_repo), "worktree", "add", "-q", "-b", "wt", str(wt))
            _write_project_json(wt, {"repo.path_patterns": ["completely-different-pattern"]})
            (wt / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")

            res_probe, data_probe = _run_probe(wt)
            self.assertEqual(res_probe.returncode, 0, res_probe.stderr)
            self.assertEqual(data_probe["mode"], "app_checkout")
            self.assertTrue(data_probe["in_git_repo"])
            self.assertTrue(data_probe["is_linked_worktree"])

            env = _clean_env({"FOREMAN_HOME": str(wt), "FOREMAN_HARNESS": "claude"})
            res_full = subprocess.run(
                ["bash", str(PREFLIGHT)],
                cwd=wt,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res_full.returncode, 0, res_full.stdout + res_full.stderr)
            self.assertIn("FAIL 1:", res_full.stdout)
            self.assertIn("is the app checkout", res_full.stdout)

    def test_probe_exposes_bootstrap_binding_and_rejects_malformed_bootstrap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            res_init = subprocess.run(
                ["bash", str(INIT_PROJECT), "boot-app", "--root", str(root)],
                env=_clean_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_init.returncode, 0, res_init.stdout + res_init.stderr)
            coord = root / "boot-app"
            binding = {
                "repo": "example-org/boot-app",
                "coordinator_home": str(coord),
                "foreman_agent_id": "bot-1234",
                "bot_title": "Showrunner: boot-app",
                "bound_at": "2027-01-01T00:00:00Z",
            }
            bootstrap_path = coord / ".foreman" / "bootstrap.json"
            bootstrap_path.write_text(json.dumps(binding, indent=2), encoding="utf-8")

            res_probe, data_probe = _run_probe(coord)
            self.assertEqual(res_probe.returncode, 0, res_probe.stderr)
            self.assertEqual(data_probe["mode"], "init_pending")
            self.assertFalse(data_probe["ledger_present"])
            self.assertEqual(data_probe["bootstrap_agent_id"], "bot-1234")
            self.assertEqual(data_probe["bootstrap_repo"], "example-org/boot-app")

            bootstrap_path.write_text("{broken", encoding="utf-8")
            res_bad, data_bad = _run_probe(coord)
            self.assertEqual(res_bad.returncode, 0, res_bad.stderr)
            self.assertEqual(data_bad["mode"], "invalid_config")
            self.assertIn("bootstrap.json", data_bad["reason"])

            # (a) Mismatched coordinator_home -> invalid_config & default FAIL 1
            bad_home = {**binding, "coordinator_home": str(Path(tmp) / "other-coord")}
            bootstrap_path.write_text(json.dumps(bad_home), encoding="utf-8")
            res_bh, data_bh = _run_probe(coord)
            self.assertEqual(res_bh.returncode, 0, res_bh.stderr)
            self.assertEqual(data_bh["mode"], "invalid_config")
            self.assertIn("coordinator_home", data_bh["reason"])
            res_bh_def = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=coord, env=_clean_env({"FOREMAN_HOME": str(coord)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_bh_def.returncode, 0)
            self.assertIn("FAIL 1:", res_bh_def.stdout)

            # (b) bootstrap.repo conflicting with confirmed project.json repo.github -> invalid_config & default FAIL 1
            _write_project_json(coord, {"repo.github": "other-org/other-app"})
            bootstrap_path.write_text(json.dumps(binding), encoding="utf-8")
            res_cf, data_cf = _run_probe(coord)
            self.assertEqual(res_cf.returncode, 0, res_cf.stderr)
            self.assertEqual(data_cf["mode"], "invalid_config")
            self.assertIn("conflicts", data_cf["reason"])
            res_cf_def = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=coord, env=_clean_env({"FOREMAN_HOME": str(coord)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_cf_def.returncode, 0)
            self.assertIn("FAIL 1:", res_cf_def.stdout)

            # (c) missing / empty foreman_agent_id -> invalid_config & default FAIL 1
            _write_project_json(coord, {"repo.github": "example-org/boot-app"})
            for bad_id in (None, "", "   "):
                with self.subTest(bad_id=bad_id):
                    b_missing = {**binding}
                    if bad_id is None:
                        b_missing.pop("foreman_agent_id")
                    else:
                        b_missing["foreman_agent_id"] = bad_id
                    bootstrap_path.write_text(json.dumps(b_missing), encoding="utf-8")
                    res_mi, data_mi = _run_probe(coord)
                    self.assertEqual(res_mi.returncode, 0, res_mi.stderr)
                    self.assertEqual(data_mi["mode"], "invalid_config")
                    self.assertIn("foreman_agent_id", data_mi["reason"])
                    res_mi_def = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=coord, env=_clean_env({"FOREMAN_HOME": str(coord)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_mi_def.returncode, 0)
                    self.assertIn("FAIL 1:", res_mi_def.stdout)
                    self.assertIn("foreman_agent_id", res_mi_def.stdout)

            # (e) Once .foreman/state.md exists, ledger governs -> configured (stale bootstrap.json ignored).
            _write_project_json(coord)
            (coord / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
            bootstrap_path.write_text(json.dumps(bad_home), encoding="utf-8")
            res_led, data_led = _run_probe(coord)
            self.assertEqual(res_led.returncode, 0, res_led.stderr)
            self.assertEqual(data_led["mode"], "configured")

            # (d) project.json repo.github == TODO + linked app worktree whose origin matches bootstrap.repo
            main_repo = Path(tmp) / "renamed-main"
            main_repo.mkdir()
            _git("-C", str(main_repo), "init", "-q")
            _git("-C", str(main_repo), "remote", "add", "origin", "https://github.com/example-org/todo-app.git")
            _git("-C", str(main_repo), "-c", "user.name=tester", "-c", "user.email=tester@localhost", "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "init")
            wt = Path(tmp) / "todo-wt"
            _git("-C", str(main_repo), "worktree", "add", "-q", "-b", "wt", str(wt))
            _write_project_json(wt, {"repo.github": "TODO owner/repo", "repo.path_patterns": ["unrelated-pattern"]})
            (wt / ".foreman" / "bootstrap.json").write_text(
                json.dumps({
                    "repo": "example-org/todo-app",
                    "coordinator_home": str(wt),
                    "foreman_agent_id": "bot-wt",
                    "bot_title": "Showrunner: todo-wt",
                    "bound_at": "2027-01-01T00:00:00Z",
                }),
                encoding="utf-8",
            )
            res_wt_probe, data_wt_probe = _run_probe(wt)
            self.assertEqual(res_wt_probe.returncode, 0, res_wt_probe.stderr)
            self.assertEqual(data_wt_probe["mode"], "app_checkout")
            res_wt_def = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=wt, env=_clean_env({"FOREMAN_HOME": str(wt)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_wt_def.returncode, 0)
            self.assertIn("FAIL 1:", res_wt_def.stdout)
            self.assertIn("is the app checkout", res_wt_def.stdout)

    def test_bootstrap_redacts_conflict_and_enforces_repo_and_todo_slugs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Redact conflict diagnostics when project.json repo.github holds a credential-bearing URL.
            coord = Path(tmp) / "redact-coord"
            cred_user = "cred-user-9911"
            cred_secret = "cred-secret-992233"
            cred_url = f"https://{cred_user}:{cred_secret}@github.com/example-org/example-app.git"
            _write_project_json(coord, {"repo.github": cred_url})
            valid_binding = {
                "repo": "example-org/example-app",
                "coordinator_home": str(coord),
                "foreman_agent_id": "bot-redact",
                "bot_title": "Showrunner: redact-coord",
                "bound_at": "2027-01-01T00:00:00Z",
            }
            (coord / ".foreman" / "bootstrap.json").write_text(json.dumps(valid_binding), encoding="utf-8")

            res_p, data_p = _run_probe(coord)
            self.assertEqual(res_p.returncode, 0, res_p.stderr)
            self.assertEqual(data_p["mode"], "invalid_config")
            self.assertEqual(data_p["reason"], "project.json repo.github must be a valid owner/repo slug")
            for forbidden in (cred_user, cred_secret, cred_url):
                self.assertNotIn(forbidden, res_p.stdout)
                self.assertNotIn(forbidden, res_p.stderr)

            res_d = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=coord, env=_clean_env({"FOREMAN_HOME": str(coord)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_d.returncode, 0)
            self.assertIn("FAIL 1: project.json repo.github must be a valid owner/repo slug", res_d.stdout)
            for forbidden in (cred_user, cred_secret, cred_url):
                self.assertNotIn(forbidden, res_d.stdout)
                self.assertNotIn(forbidden, res_d.stderr)

            # 2a. Missing / null / empty bootstrap.repo in linked app worktree fails closed (invalid_config / FAIL 1).
            main_repo = Path(tmp) / "wt-main"
            main_repo.mkdir()
            _git("-C", str(main_repo), "init", "-q")
            _git("-C", str(main_repo), "-c", "user.name=tester", "-c", "user.email=tester@localhost", "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "init")
            wt = Path(tmp) / "missing-brepo-wt"
            _git("-C", str(main_repo), "worktree", "add", "-q", "-b", "wt", str(wt))
            _write_project_json(wt, {"repo.github": "TODO owner/repo", "repo.path_patterns": ["unrelated"]})
            for case_label, repo_val in (("missing", ...), ("null", None), ("empty", "")):
                with self.subTest(bootstrap_repo=case_label):
                    b_bad = {
                        "coordinator_home": str(wt),
                        "foreman_agent_id": "bot-wt-bad",
                        "bot_title": "Showrunner: missing-brepo-wt",
                        "bound_at": "2027-01-01T00:00:00Z",
                    }
                    if repo_val is not ...:
                        b_bad["repo"] = repo_val
                    (wt / ".foreman" / "bootstrap.json").write_text(json.dumps(b_bad), encoding="utf-8")
                    res_mp, data_mp = _run_probe(wt)
                    self.assertEqual(res_mp.returncode, 0, res_mp.stderr)
                    self.assertEqual(data_mp["mode"], "invalid_config")
                    self.assertNotEqual(data_mp["mode"], "init_pending")
                    res_md = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=wt, env=_clean_env({"FOREMAN_HOME": str(wt)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_md.returncode, 0)
                    self.assertIn("FAIL 1:", res_md.stdout)
                    self.assertNotIn("FAIL 0:", res_md.stdout)

            # 2b. Real slug todo-org/app is NOT treated as a TODO placeholder.
            todo_slug = Path(tmp) / "todo-slug-coord"
            _write_project_json(todo_slug, {"repo.github": "todo-org/app"})
            (todo_slug / ".foreman" / "bootstrap.json").write_text(
                json.dumps({
                    "repo": "other/app",
                    "coordinator_home": str(todo_slug),
                    "foreman_agent_id": "bot-todo-slug",
                    "bot_title": "Showrunner: todo-slug-coord",
                    "bound_at": "2027-01-01T00:00:00Z",
                }),
                encoding="utf-8",
            )
            res_tp, data_tp = _run_probe(todo_slug)
            self.assertEqual(res_tp.returncode, 0, res_tp.stderr)
            self.assertEqual(data_tp["mode"], "invalid_config")
            self.assertEqual(data_tp["reason"], "bootstrap.json repo conflicts with project.json repo.github")
            res_td = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=todo_slug, env=_clean_env({"FOREMAN_HOME": str(todo_slug)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_td.returncode, 0)
            self.assertIn("FAIL 1:", res_td.stdout)
            self.assertNotIn("FAIL 0:", res_td.stdout)

            # 3. Dot-prefixed valid repo name (example-org/.github) passes both validators.
            dot_coord = Path(tmp) / "dot-coord"
            _write_project_json(dot_coord, {"repo.github": "example-org/.github"})
            (dot_coord / ".foreman" / "bootstrap.json").write_text(
                json.dumps({
                    "repo": "example-org/.github",
                    "coordinator_home": str(dot_coord),
                    "foreman_agent_id": "bot-dot",
                    "bot_title": "Showrunner: dot-coord",
                    "bound_at": "2027-01-01T00:00:00Z",
                }),
                encoding="utf-8",
            )
            res_dp, data_dp = _run_probe(dot_coord)
            self.assertEqual(res_dp.returncode, 0, res_dp.stderr)
            self.assertEqual(data_dp["mode"], "init_pending")
            self.assertEqual(data_dp["bootstrap_repo"], "example-org/.github")
            res_dd = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=dot_coord, env=_clean_env({"FOREMAN_HOME": str(dot_coord)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_dd.returncode, 0)
            self.assertNotIn("FAIL 1:", res_dd.stdout)
            self.assertIn("FAIL 8:", res_dd.stdout)

    def test_probe_handles_local_filesystem_paths_with_at_sign(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for idx, origin_url in enumerate(("/tmp/team@site/repo", "file:///tmp/team@site/repo", "dir/team@site/repo")):
                with self.subTest(origin=origin_url):
                    repo = Path(tmp) / f"local-{idx}"
                    repo.mkdir()
                    _git("-C", str(repo), "init", "-q")
                    _git("-C", str(repo), "remote", "add", "origin", origin_url)
                    res, data = _run_probe(repo)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(data["mode"], "app_checkout")
                    self.assertEqual(data["origin"], origin_url)

    def test_batch4_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Existing ledger + incomplete project.json -> invalid_config (never init_pending).
            led_inc = Path(tmp) / "led-inc"
            _write_project_json(led_inc, {"repo.github": "TODO owner/repo"})
            (led_inc / ".foreman" / "state.md").write_text("# ledger\n", encoding="utf-8")
            res, data = _run_probe(led_inc)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(data["mode"], "invalid_config")
            self.assertIn("existing ledger", data["reason"])

            # 2. Missing project.json + existing state.md or valid bootstrap.json -> invalid_config (never uninitialized).
            for fname in ("state.md", "bootstrap.json"):
                with self.subTest(marker_file=fname):
                    dmg = Path(tmp) / f"dmg-{fname.replace('.', '-')}"
                    (dmg / ".foreman").mkdir(parents=True)
                    if fname == "bootstrap.json":
                        payload = json.dumps({
                            "repo": "example-org/dmg-app",
                            "coordinator_home": str(dmg),
                            "foreman_agent_id": "bot-dmg",
                            "bot_title": "Showrunner: dmg",
                            "bound_at": "2027-01-01T00:00:00Z",
                        })
                    else:
                        payload = "# l\n"
                    (dmg / ".foreman" / fname).write_text(payload, encoding="utf-8")
                    res, data = _run_probe(dmg)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(data["mode"], "invalid_config")
                    self.assertNotEqual(data["mode"], "uninitialized")
                    self.assertIn("missing .foreman/project.json", data["reason"])

            # 3. Dangling symlink and directory at .foreman/bootstrap.json -> invalid_config & default FAIL 1.
            for kind in ("dir", "symlink"):
                with self.subTest(bootstrap_kind=kind):
                    bs = Path(tmp) / f"bs-{kind}"
                    _write_project_json(bs)
                    bpath = bs / ".foreman" / "bootstrap.json"
                    if kind == "dir":
                        bpath.mkdir()
                    else:
                        bpath.symlink_to(bs / "does-not-exist")
                    res, data = _run_probe(bs)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(data["mode"], "invalid_config")
                    res_def = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=bs, env=_clean_env({"FOREMAN_HOME": str(bs)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_def.returncode, 0)
                    self.assertIn("FAIL 1:", res_def.stdout)

            # 4. Bracketed IPv6 SCP and underscore SSH host alias.
            for idx, (raw_url, expected) in enumerate((
                ("[2001:db8::1]:owner/repo.git", "[2001:db8::1]/owner/repo.git"),
                ("git@[::1]:owner/repo.git", "[::1]/owner/repo.git"),
                ("git@my_host:owner/repo.git", "my_host/owner/repo.git"),
            )):
                with self.subTest(scp=raw_url):
                    rdir = Path(tmp) / f"scp-{idx}"
                    rdir.mkdir()
                    _git("-C", str(rdir), "init", "-q")
                    _git("-C", str(rdir), "remote", "add", "origin", raw_url)
                    res, data = _run_probe(rdir)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    self.assertEqual(data["mode"], "app_checkout")
                    self.assertEqual(data["origin"], expected)

            # 5. Fork checkout with origin=fork and upstream=app -> app_checkout / FAIL 1.
            fork = Path(tmp) / "example-app"
            _write_project_json(fork)
            (fork / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(fork), "init", "-q")
            _git("-C", str(fork), "remote", "add", "origin", "https://github.com/fork-org/example-app.git")
            _git("-C", str(fork), "remote", "add", "upstream", "https://github.com/example-org/example-app.git")
            res, data = _run_probe(fork)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(data["mode"], "app_checkout")
            self.assertIn("upstream", data["reason"])
            res_fd = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=fork, env=_clean_env({"FOREMAN_HOME": str(fork)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_fd.returncode, 0)
            self.assertIn("FAIL 1:", res_fd.stdout)

            # 6. Inaccessible / broken .git directory -> invalid_config / FAIL 1.
            bad_git = Path(tmp) / "bad-git"
            _write_project_json(bad_git)
            (bad_git / ".git").mkdir()
            res, data = _run_probe(bad_git)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(data["mode"], "invalid_config")
            res_bg = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=bad_git, env=_clean_env({"FOREMAN_HOME": str(bad_git)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_bg.returncode, 0)
            self.assertIn("FAIL 1:", res_bg.stdout)

            # 7. Invalid project.json repo.github URL without bootstrap.json -> invalid_config redacted.
            inv_slug = Path(tmp) / "inv-slug"
            marker = "slug-secret-8844"
            _write_project_json(inv_slug, {"repo.github": f"https://u:{marker}@github.com/o/r.git"})
            res, data = _run_probe(inv_slug)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(data["mode"], "invalid_config")
            self.assertNotIn(marker, res.stdout + res.stderr)

            # 8. Check 3 exclusion hint scopes to exact folder (no /**) when parent is not showrunner/foreman.
            hint_home = Path(tmp) / "showrunner-root" / "hint-app"
            _write_project_json(hint_home)
            (hint_home / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            env_hint = _clean_env({"FOREMAN_HOME": str(hint_home), "CLAUDE_MEM_EXCLUDED_PROJECTS": ""})
            res_h = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=hint_home, env=env_hint, capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_h.returncode, 0, res_h.stdout + res_h.stderr)
            self.assertIn("showrunner-root/hint-app to CLAUDE_MEM_EXCLUDED_PROJECTS", res_h.stdout)
            self.assertNotIn("showrunner-root/hint-app/**", res_h.stdout)
            self.assertNotIn("add ~/foreman/**", res_h.stdout)

    def test_batch5_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Non-git empty folder --probe: empty stderr (no unbound SAFE_REMOTES_LINES) & zero leftover temp files.
            empty = Path(tmp) / "empty-dir"
            empty.mkdir()
            res_e, data_e = _run_probe(empty)
            self.assertEqual(res_e.returncode, 0, res_e.stderr)
            self.assertEqual(res_e.stderr, "")
            self.assertEqual(data_e["mode"], "uninitialized")
            self.assertEqual(list(empty.iterdir()), [])

            # 2. Polluted caller GIT_DIR sentinel never leaks into _clean_env / _git / init-project.sh.
            caller_repo = Path(tmp) / "caller-sentinel"
            caller_repo.mkdir()
            _git("-C", str(caller_repo), "init", "-q")
            before_caller = _snapshot_tree(caller_repo)
            distinct_target = Path(tmp) / "distinct-target"
            distinct_target.mkdir()
            orig_git_dir = os.environ.get("GIT_DIR")
            os.environ["GIT_DIR"] = str(caller_repo / ".git")
            try:
                _git("-C", str(distinct_target), "init", "-q")
                self.assertTrue((distinct_target / ".git").is_dir())
                res_s = subprocess.run(
                    ["bash", str(INIT_PROJECT), "iso-app", "--root", str(Path(tmp) / "iso-root")],
                    env=_clean_env(),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(res_s.returncode, 0, res_s.stdout + res_s.stderr)
                iso_dir = Path(tmp) / "iso-root" / "iso-app"
                self.assertTrue((iso_dir / ".git").is_dir())
            finally:
                if orig_git_dir is None:
                    os.environ.pop("GIT_DIR", None)
                else:
                    os.environ["GIT_DIR"] = orig_git_dir
            self.assertEqual(_snapshot_tree(caller_repo), before_caller, "caller repo mutated!")

            # 3. Multi-URL remote (fork URL first + app URL second) -> app_checkout / FAIL 1.
            multi = Path(tmp) / "example-app"
            _write_project_json(multi)
            (multi / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(multi), "init", "-q")
            _git("-C", str(multi), "remote", "add", "origin", "https://github.com/fork-org/example-app.git")
            _git("-C", str(multi), "remote", "set-url", "--add", "origin", "https://github.com/example-org/example-app.git")
            res_m, data_m = _run_probe(multi)
            self.assertEqual(res_m.returncode, 0, res_m.stderr)
            self.assertEqual(data_m["mode"], "app_checkout")
            res_md = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=multi, env=_clean_env({"FOREMAN_HOME": str(multi)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_md.returncode, 0)
            self.assertIn("FAIL 1:", res_md.stdout)

            # 4. Failing `git remote` / `git remote get-url` -> fail closed invalid_config / FAIL 1.
            for fail_sub in ("remote", "get-url"):
                with self.subTest(git_fail=fail_sub):
                    stub_bin = Path(tmp) / f"bin-{fail_sub}"
                    stub_bin.mkdir()
                    real_git = subprocess.run(
                        ["which", "git"], env=_clean_env(), capture_output=True, text=True, check=True
                    ).stdout.strip()
                    gwrap = stub_bin / "git"
                    gwrap.write_text(
                        f"#!/bin/sh\n"
                        f"if [ \"$1\" = \"-C\" ]; then\n"
                        f"  c1=\"$3\"; c2=\"${{4:-}}\"\n"
                        f"  if [ \"$c1\" = \"remote\" ] && [ -z \"$c2\" ] && [ {shlex.quote(fail_sub)} = \"remote\" ]; then exit 128; fi\n"
                        f"  if [ \"$c1\" = \"remote\" ] && [ \"$c2\" = \"get-url\" ] && [ {shlex.quote(fail_sub)} = \"get-url\" ]; then exit 128; fi\n"
                        f"fi\n"
                        f"exec {shlex.quote(real_git)} \"$@\"\n",
                        encoding="utf-8",
                    )
                    gwrap.chmod(gwrap.stat().st_mode | stat.S_IXUSR)
                    env_stub = {"PATH": f"{stub_bin}{os.pathsep}{os.environ['PATH']}"}
                    res_gf, data_gf = _run_probe(multi, env_extra=env_stub)
                    self.assertEqual(res_gf.returncode, 0, res_gf.stderr)
                    self.assertEqual(data_gf["mode"], "invalid_config")
                    res_gfd = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=multi,
                        env=_clean_env({**env_stub, "FOREMAN_HOME": str(multi)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_gfd.returncode, 0)
                    self.assertIn("FAIL 1:", res_gfd.stdout)

            # 5. Secondary remote with @ in HTTPS/SSH path accepted safely.
            at_ok = Path(tmp) / "at-ok"
            _write_project_json(at_ok)
            (at_ok / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(at_ok), "init", "-q")
            _git("-C", str(at_ok), "remote", "add", "r1", "https://git.example.invalid/team@site/other.git")
            _git("-C", str(at_ok), "remote", "add", "r2", "git@host.example:team@site/other.git")
            res_at, data_at = _run_probe(at_ok)
            self.assertEqual(res_at.returncode, 0, res_at.stderr)
            self.assertEqual(data_at["mode"], "configured")

            # 6. Directory / dangling symlink at .foreman/state.md -> invalid_config / FAIL 1.
            for lkind in ("dir", "symlink"):
                with self.subTest(ledger_kind=lkind):
                    ld = Path(tmp) / f"ld-{lkind}"
                    _write_project_json(ld)
                    lpath = ld / ".foreman" / "state.md"
                    if lkind == "dir":
                        lpath.mkdir()
                    else:
                        lpath.symlink_to(ld / "missing-ledger")
                    res_lp, data_lp = _run_probe(ld)
                    self.assertEqual(res_lp.returncode, 0, res_lp.stderr)
                    self.assertEqual(data_lp["mode"], "invalid_config")
                    res_ld = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=ld, env=_clean_env({"FOREMAN_HOME": str(ld)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_ld.returncode, 0)
                    self.assertIn("FAIL 1:", res_ld.stdout)

            # 7. Explicit JSON null repo.github -> invalid_config (not init_pending).
            null_repo = Path(tmp) / "null-repo"
            _write_project_json(null_repo, {"repo.github": None})
            res_nr, data_nr = _run_probe(null_repo)
            self.assertEqual(res_nr.returncode, 0, res_nr.stderr)
            self.assertEqual(data_nr["mode"], "invalid_config")
            self.assertIn("repo.github", data_nr["reason"])

            # 8. Embedded NUL byte piped to init-project.sh --memory-url-stdin -> rejected + rollback.
            nul_root = Path(tmp) / "nul-root"
            res_nul = subprocess.run(
                ["bash", str(INIT_PROJECT), "nul-app", "--root", str(nul_root), "--memory", "hindsight", "--memory-url-stdin"],
                input=b"https://memory.example.invalid/\x00bank\n",
                env=_clean_env(),
                capture_output=True,
                check=False,
            )
            self.assertNotEqual(res_nul.returncode, 0)
            self.assertFalse((nul_root / "nul-app").exists(), "partial dir leaked on NUL byte")
            self.assertIn(b"redacted", res_nul.stdout + res_nul.stderr)

            # 9. SHOWRUNNER_ROOT="$HOME" Check 3 hint scopes to exact coordinator folder (not ~/**).
            fake_home = (Path(tmp) / "fake-home").resolve()
            home_app = fake_home / "my-app"
            _write_project_json(home_app)
            (home_app / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            env_fh = _clean_env({
                "HOME": str(fake_home),
                "FOREMAN_HOME": str(home_app),
                "CLAUDE_MEM_EXCLUDED_PROJECTS": "",
            })
            res_fh = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=home_app, env=env_fh, capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_fh.returncode, 0, res_fh.stdout + res_fh.stderr)
            self.assertIn("add ~/my-app to CLAUDE_MEM_EXCLUDED_PROJECTS", res_fh.stdout)
            self.assertNotIn("add ~/my-app/**", res_fh.stdout)
            self.assertNotIn("add ~/**", res_fh.stdout)

    def test_batch6_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Live symlink at .foreman/state.md or .foreman/bootstrap.json fails closed (never followed).
            ext_ledger = Path(tmp) / "external-ledger.md"
            ext_ledger.write_text("# external\n", encoding="utf-8")
            sym_led = Path(tmp) / "sym-ledger"
            _write_project_json(sym_led)
            (sym_led / ".foreman" / "state.md").symlink_to(ext_ledger)
            res_sl, data_sl = _run_probe(sym_led)
            self.assertEqual(res_sl.returncode, 0, res_sl.stderr)
            self.assertEqual(data_sl["mode"], "invalid_config")
            res_sld = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=sym_led, env=_clean_env({"FOREMAN_HOME": str(sym_led)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_sld.returncode, 0)
            self.assertIn("FAIL 1:", res_sld.stdout)

            ext_bs = Path(tmp) / "external-bs.json"
            sym_bs = Path(tmp) / "sym-bs"
            _write_project_json(sym_bs)
            ext_bs.write_text(json.dumps({
                "repo": "example-org/example-app",
                "coordinator_home": str(sym_bs),
                "foreman_agent_id": "bot-ext",
            }), encoding="utf-8")
            (sym_bs / ".foreman" / "bootstrap.json").symlink_to(ext_bs)
            res_sb, data_sb = _run_probe(sym_bs)
            self.assertEqual(res_sb.returncode, 0, res_sb.stderr)
            self.assertEqual(data_sb["mode"], "invalid_config")
            res_sbd = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=sym_bs, env=_clean_env({"FOREMAN_HOME": str(sym_bs)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_sbd.returncode, 0)
            self.assertIn("FAIL 1:", res_sbd.stdout)

            # 2. Malformed SCP (extra :) and HTTPS (@ segment with .) fail closed with zero marker disclosure.
            marker = "b6-secret-773311"
            for idx, bad_remote in enumerate((
                f"git:{marker}@host.invalid:o/r.git",
                f"https://first.last/{marker}@host.invalid/o/r.git",
            )):
                with self.subTest(bad_remote=idx):
                    rdir = Path(tmp) / f"bad-r-{idx}"
                    _write_project_json(rdir)
                    (rdir / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
                    _git("-C", str(rdir), "init", "-q")
                    _git("-C", str(rdir), "remote", "add", "origin", bad_remote)
                    res_p, data_p = _run_probe(rdir)
                    self.assertEqual(res_p.returncode, 0, res_p.stderr)
                    self.assertEqual(data_p["mode"], "invalid_config")
                    self.assertNotIn(marker, res_p.stdout + res_p.stderr)
                    res_d = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=rdir, env=_clean_env({"FOREMAN_HOME": str(rdir)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_d.returncode, 0)
                    self.assertIn("FAIL 1:", res_d.stdout)
                    self.assertNotIn(marker, res_d.stdout + res_d.stderr)

            # 3. ssh:// underscore alias + port with @ path segment (redacted in output) and SCP [old] in path.
            valid_at = Path(tmp) / "valid-at"
            _write_project_json(valid_at)
            (valid_at / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(valid_at), "init", "-q")
            _git("-C", str(valid_at), "remote", "add", "origin", "ssh://git@my_alias:2222/team@site/other.git")
            _git("-C", str(valid_at), "remote", "add", "r2", "git@host.example:team[old]/repo.git")
            tmp_probe = Path(tmp) / "empty-tmpdir"
            tmp_probe.mkdir()
            res_va, data_va = _run_probe(valid_at, env_extra={"TMPDIR": str(tmp_probe)})
            self.assertEqual(res_va.returncode, 0, res_va.stderr)
            self.assertEqual(data_va["mode"], "configured")
            self.assertEqual(data_va["origin"], "my_alias:2222/<redacted>/other.git")
            self.assertNotIn("team@site", res_va.stdout + res_va.stderr)
            # Zero temp files written under TMPDIR during --probe.
            self.assertEqual(list(tmp_probe.iterdir()), [])

            # 4. Push-URL-only app checkout (fork fetch URL + app push URL) -> app_checkout / FAIL 1.
            push_wt = Path(tmp) / "example-app"
            _write_project_json(push_wt)
            (push_wt / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(push_wt), "init", "-q")
            _git("-C", str(push_wt), "remote", "add", "origin", "https://github.com/fork-org/example-app.git")
            _git("-C", str(push_wt), "remote", "set-url", "--push", "origin", "https://github.com/example-org/example-app.git")
            res_pw, data_pw = _run_probe(push_wt)
            self.assertEqual(res_pw.returncode, 0, res_pw.stderr)
            self.assertEqual(data_pw["mode"], "app_checkout")
            res_pwd = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=push_wt, env=_clean_env({"FOREMAN_HOME": str(push_wt)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_pwd.returncode, 0)
            self.assertIn("FAIL 1:", res_pwd.stdout)

    def test_batch7_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. url.<app>.insteadOf rewrite targeting example-org/example-app -> app_checkout / FAIL 1.
            io_dir = Path(tmp) / "instead-of"
            _write_project_json(io_dir)
            (io_dir / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(io_dir), "init", "-q")
            _git("-C", str(io_dir), "config", "url.https://host.invalid/example-org/.insteadOf", "work:")
            _git("-C", str(io_dir), "remote", "add", "origin", "work:example-app.git")
            res_iop, data_iop = _run_probe(io_dir)
            self.assertEqual(res_iop.returncode, 0, res_iop.stderr)
            self.assertEqual(data_iop["mode"], "app_checkout")
            res_iod = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=io_dir, env=_clean_env({"FOREMAN_HOME": str(io_dir)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_iod.returncode, 0)
            self.assertIn("FAIL 1:", res_iod.stdout)

            # 2. Fork fetch URL + url.<app>.pushInsteadOf targeting example-org/example-app -> app_checkout / FAIL 1.
            pio_dir = Path(tmp) / "push-instead-of"
            _write_project_json(pio_dir)
            (pio_dir / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(pio_dir), "init", "-q")
            _git("-C", str(pio_dir), "remote", "add", "origin", "https://host.invalid/fork-org/example-app.git")
            _git(
                "-C", str(pio_dir), "config",
                "url.https://host.invalid/example-org/.pushInsteadOf",
                "https://host.invalid/fork-org/",
            )
            res_piop, data_piop = _run_probe(pio_dir)
            self.assertEqual(res_piop.returncode, 0, res_piop.stderr)
            self.assertEqual(data_piop["mode"], "app_checkout")
            res_piod = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=pio_dir, env=_clean_env({"FOREMAN_HOME": str(pio_dir)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_piod.returncode, 0)
            self.assertIn("FAIL 1:", res_piod.stdout)

            # 3. Malformed file://[bad/o/r.git alongside matching app origin -> invalid_config (no traceback) / FAIL 1.
            bad_file = Path(tmp) / "bad-file-url"
            _write_project_json(bad_file)
            (bad_file / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(bad_file), "init", "-q")
            _git("-C", str(bad_file), "remote", "add", "origin", "https://github.com/example-org/example-app.git")
            _git("-C", str(bad_file), "remote", "add", "bad", "file://[bad/o/r.git")
            res_bfp, data_bfp = _run_probe(bad_file)
            self.assertEqual(res_bfp.returncode, 0, res_bfp.stderr)
            self.assertEqual(data_bfp["mode"], "invalid_config")
            self.assertNotIn("Traceback", res_bfp.stdout + res_bfp.stderr)
            res_bfd = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=bad_file, env=_clean_env({"FOREMAN_HOME": str(bad_file)}),
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_bfd.returncode, 1)
            self.assertIn("FAIL 1:", res_bfd.stdout)
            self.assertNotIn("Traceback", res_bfd.stdout + res_bfd.stderr)

            # 4. Live AND dangling symlinks at .foreman/bootstrap.json WITH complete regular .foreman/state.md.
            ext_bs = Path(tmp) / "ext-bs-b7.json"
            for skind in ("live", "dangling"):
                with self.subTest(bootstrap_symlink=skind):
                    sdir = Path(tmp) / f"bs-sym-{skind}"
                    _write_project_json(sdir)
                    (sdir / ".foreman" / "state.md").write_text("# complete ledger\n", encoding="utf-8")
                    if skind == "live":
                        ext_bs.write_text(json.dumps({
                            "repo": "example-org/example-app",
                            "coordinator_home": str(sdir),
                            "foreman_agent_id": "bot-sym",
                        }), encoding="utf-8")
                        target = ext_bs
                    else:
                        target = sdir / "missing-bootstrap.json"
                    (sdir / ".foreman" / "bootstrap.json").symlink_to(target)
                    res_bsp, data_bsp = _run_probe(sdir)
                    self.assertEqual(res_bsp.returncode, 0, res_bsp.stderr)
                    self.assertEqual(data_bsp["mode"], "invalid_config")
                    res_bsd = subprocess.run(
                        ["bash", str(PREFLIGHT)], cwd=sdir, env=_clean_env({"FOREMAN_HOME": str(sdir)}),
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(res_bsd.returncode, 0)
                    self.assertIn("FAIL 1:", res_bsd.stdout)

            # 5. Round-trip Check 3 custom-root hint via CLAUDE_MEM_EXCLUDED_PROJECTS -> PASS 3 and empty stderr.
            fake_home = (Path(tmp) / "fake-home-b7").resolve()
            home_app = fake_home / "my-app"
            _write_project_json(home_app)
            (home_app / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            env_miss = _clean_env({
                "HOME": str(fake_home),
                "FOREMAN_HOME": str(home_app),
                "CLAUDE_MEM_EXCLUDED_PROJECTS": "",
            })
            res_miss = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=home_app, env=env_miss, capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_miss.returncode, 0, res_miss.stdout + res_miss.stderr)
            m_hint = re.search(r"add (\S+) to CLAUDE_MEM_EXCLUDED_PROJECTS", res_miss.stdout)
            self.assertIsNotNone(m_hint, res_miss.stdout)
            env_pass = _clean_env({
                "HOME": str(fake_home),
                "FOREMAN_HOME": str(home_app),
                "CLAUDE_MEM_EXCLUDED_PROJECTS": m_hint.group(1),
            })
            res_pass = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=home_app, env=env_pass, capture_output=True, text=True, check=False,
            )
            self.assertEqual(res_pass.returncode, 0, res_pass.stdout + res_pass.stderr)
            self.assertIn("PASS 3:", res_pass.stdout)
            self.assertEqual(res_pass.stderr, "")

            # 6. Raw URL containing trailing newline inside git config -> rejected fail-closed (invalid_config / FAIL 1).
            tnl_dir = Path(tmp) / "trailing-nl"
            _write_project_json(tnl_dir)
            (tnl_dir / ".foreman" / "state.md").write_text("# l\n", encoding="utf-8")
            _git("-C", str(tnl_dir), "init", "-q")
            _git("-C", str(tnl_dir), "config", "remote.origin.url", "https://host.invalid/other/repo.git\n")
            res_tnlp, data_tnlp = _run_probe(tnl_dir)
            self.assertEqual(res_tnlp.returncode, 0, res_tnlp.stderr)
            self.assertEqual(data_tnlp["mode"], "invalid_config")
            res_tnld = subprocess.run(
                ["bash", str(PREFLIGHT)], cwd=tnl_dir, env=_clean_env({"FOREMAN_HOME": str(tnl_dir)}),
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res_tnld.returncode, 0)
            self.assertIn("FAIL 1:", res_tnld.stdout)

    def test_default_preflight_keeps_legacy_foreman_home_passing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "example-app"
            _write_project_json(folder)
            (folder / ".foreman" / "state.md").write_text("# Foreman ledger\n", encoding="utf-8")
            _git("-C", str(folder), "init", "-q")
            env = _clean_env({"FOREMAN_HOME": str(folder), "FOREMAN_HARNESS": "claude"})
            res = subprocess.run(
                ["bash", str(PREFLIGHT)],
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("PASS 0:", res.stdout)
            self.assertIn("PASS 1:", res.stdout)
            self.assertIn("PASS 8:", res.stdout)
            self.assertIn("PREFLIGHT script side OK", res.stdout)


class InitProjectScriptTests(unittest.TestCase):
    def test_default_neutral_todo_seats_and_showrunner_root_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "roots with spaces"
            env = _clean_env({"SHOWRUNNER_ROOT": str(root)})
            env.pop("FOREMAN_MEMORY_URL", None)
            res = subprocess.run(
                ["bash", str(INIT_PROJECT), "demo-app"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            created = root / "demo-app"
            data = json.loads((created / ".foreman" / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(data["name"], "demo-app")
            self.assertEqual(data["memory"]["system"], "none")
            self.assertTrue(data["orchestrator"]["harnessId"].startswith("TODO"))
            self.assertTrue(data["orchestrator"]["model"].startswith("TODO"))
            self.assertEqual(data["orchestrator"]["workflow"], "/dev")
            self.assertNotIn("claude", data["orchestrator"]["harnessId"].lower())
            self.assertNotIn("opus", data["orchestrator"]["model"].lower())
            self.assertIn("Showrunner: demo-app", res.stdout)

            res_probe, probe = _run_probe(created)
            self.assertEqual(res_probe.returncode, 0, res_probe.stderr)
            self.assertEqual(probe["mode"], "init_pending")
            self.assertIn("orchestrator.harnessId", probe["reason"])
            self.assertIn("orchestrator.model", probe["reason"])

    def test_custom_orchestrator_flags_and_gpgsign_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "coord root"
            fake_gpg = Path(tmp) / "fail-gpg"
            fake_gpg.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            fake_gpg.chmod(fake_gpg.stat().st_mode | stat.S_IXUSR)
            gitconfig = Path(tmp) / "gitconfig"
            gitconfig.write_text(
                f"[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = {fake_gpg}\n",
                encoding="utf-8",
            )
            env = _clean_env({"GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1"})
            res = subprocess.run(
                [
                    "bash",
                    str(INIT_PROJECT),
                    "custom-app",
                    "--root",
                    str(root),
                    "--orchestrator-harness",
                    "antigravity",
                    "--orchestrator-model",
                    "gemini-helium",
                    "--orchestrator-workflow",
                    "/custom-dev",
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            created = root / "custom-app"
            data = json.loads((created / ".foreman" / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(
                data["orchestrator"],
                {"harnessId": "antigravity", "model": "gemini-helium", "workflow": "/custom-dev"},
            )
            log = _git("-C", str(created), "log", "--oneline", "-n", "1")
            self.assertIn("init: coordinator folder for custom-app", log.stdout)

    def test_refuses_existing_dir_without_clobbering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            existing = root / "keep-me"
            existing.mkdir(parents=True)
            sentinel = existing / "sentinel.txt"
            sentinel.write_text("preserve\n", encoding="utf-8")
            res = subprocess.run(
                ["bash", str(INIT_PROJECT), "keep-me", "--root", str(root)],
                env=_clean_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("already exists", res.stderr)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "preserve\n")

    def test_rolls_back_partial_dir_on_git_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            bad_git = bin_dir / "git"
            bad_git.write_text("#!/bin/sh\nexit 42\n", encoding="utf-8")
            bad_git.chmod(bad_git.stat().st_mode | stat.S_IXUSR)
            env = _clean_env({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
            res = subprocess.run(
                ["bash", str(INIT_PROJECT), "rollback-app", "--root", str(root)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 42, res.stdout + res.stderr)
            self.assertFalse((root / "rollback-app").exists(), "partial dir was not cleaned up")

    def test_memory_url_stdin_and_env_keep_url_off_python_argv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            argv_log = Path(tmp) / "py_argv.txt"
            real_py = subprocess.run(["which", "python3"], env=_clean_env(), capture_output=True, text=True, check=True).stdout.strip()
            wrapper = bin_dir / "python3"
            wrapper.write_text(
                f"#!/bin/sh\nprintf '%s\\n' \"$@\" >> {shlex.quote(str(argv_log))}\nexec {shlex.quote(real_py)} \"$@\"\n",
                encoding="utf-8",
            )
            wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
            env = _clean_env({"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
            secret_url = "https://memory.example.invalid/project-bank"

            # (a) --memory-url-stdin
            res_stdin = subprocess.run(
                ["bash", str(INIT_PROJECT), "stdin-app", "--root", str(root), "--memory", "hindsight", "--memory-url-stdin"],
                input=secret_url + "\n",
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_stdin.returncode, 0, res_stdin.stdout + res_stdin.stderr)
            logged_stdin = argv_log.read_text(encoding="utf-8")
            self.assertTrue(logged_stdin.strip())
            self.assertNotIn(secret_url, logged_stdin)
            data_stdin = json.loads((root / "stdin-app" / ".foreman" / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(data_stdin["memory"]["url"], secret_url)

            # (b) FOREMAN_MEMORY_URL env var
            argv_log.write_text("", encoding="utf-8")
            env_url = dict(env, FOREMAN_MEMORY_URL=secret_url)
            res_env = subprocess.run(
                ["bash", str(INIT_PROJECT), "env-app", "--root", str(root), "--memory", "hindsight"],
                env=env_url,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_env.returncode, 0, res_env.stdout + res_env.stderr)
            logged_env = argv_log.read_text(encoding="utf-8")
            self.assertTrue(logged_env.strip())
            self.assertNotIn(secret_url, logged_env)

            # (c) legacy --memory-url warns without echoing URL and keeps URL off python argv
            argv_log.write_text("", encoding="utf-8")
            res_leg = subprocess.run(
                ["bash", str(INIT_PROJECT), "leg-app", "--root", str(root), "--memory", "hindsight", "--memory-url", secret_url],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_leg.returncode, 0, res_leg.stdout + res_leg.stderr)
            self.assertIn("deprecated", res_leg.stderr)
            self.assertNotIn(secret_url, res_leg.stdout + res_leg.stderr)
            logged_leg = argv_log.read_text(encoding="utf-8")
            self.assertTrue(logged_leg.strip())
            self.assertNotIn(secret_url, logged_leg)

    def test_memory_url_rejects_credentials_and_malformed_urls_and_rolls_back(self) -> None:
        marker = "mem-marker-445566"
        bad_urls = [
            f"https://test-user:super-secret-token-{marker}@memory.example.invalid/bank",
            f"https://memory.example.invalid/bank?api_key={marker}",
            f"https://memory.example.invalid/bank#{marker}",
            "https://memory.example.invalid:/bank",
            "https://memory.example.invalid:notaport/bank",
            " https://memory.example.invalid/bank",
            "https://memory.example.invalid/bank\t",
            "https://bad..host/path",
            "https://./path",
            "https://-/path",
            "https://memory.example.invalid/bank\nextra",
            "https://memory.example.invalid/b\u00e4nk",
            "ftp://memory.example.invalid/bank",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            for idx, bad_url in enumerate(bad_urls):
                with self.subTest(bad_url=idx):
                    name = f"bad-url-{idx}"
                    res = subprocess.run(
                        ["bash", str(INIT_PROJECT), name, "--root", str(root), "--memory", "hindsight", "--memory-url-stdin"],
                        input=bad_url + "\n",
                        env=_clean_env(),
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(res.returncode, 0)
                    self.assertFalse((root / name).exists(), "partial dir leaked on invalid URL")
                    combined = res.stdout + res.stderr
                    self.assertIn("redacted", combined)
                    for secret in ("test-user", "super-secret-token", marker, "notaport", bad_url):
                        self.assertNotIn(secret, combined)

            # Valid bracketed IPv6 and terminal root dot controls succeed.
            for cname, valid_url in (
                ("ipv6-ok", "https://[::1]:8443/bank"),
                ("root-dot-ok", "https://memory.example.invalid./bank"),
            ):
                with self.subTest(control=cname):
                    res_ok = subprocess.run(
                        ["bash", str(INIT_PROJECT), cname, "--root", str(root), "--memory", "hindsight", "--memory-url-stdin"],
                        input=valid_url + "\n",
                        env=_clean_env(),
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
                    data_ok = json.loads((root / cname / ".foreman" / "project.json").read_text(encoding="utf-8"))
                    self.assertEqual(data_ok["memory"]["url"], valid_url)

    def test_rejects_invalid_names_and_retired_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            for bad_name in ("-leading-dash", "UpperCase", "bad_name", "../escape"):
                with self.subTest(name=bad_name):
                    res = subprocess.run(
                        ["bash", str(INIT_PROJECT), bad_name, "--root", str(root)],
                        env=_clean_env(),
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotEqual(res.returncode, 0)
            res_mem = subprocess.run(
                ["bash", str(INIT_PROJECT), "ok-name", "--root", str(root), "--memory", "claude-mem"],
                env=_clean_env(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res_mem.returncode, 0)
            self.assertIn("retired", res_mem.stderr)


class FirstRunDocContractTests(unittest.TestCase):
    def test_entry_routing_and_alias_window_contracts(self) -> None:
        skill_md = (SHOWRUNNER / "SKILL.md").read_text(encoding="utf-8")
        preflight_md = (SHOWRUNNER / "phases" / "preflight.md").read_text(encoding="utf-8")
        init_md = (SHOWRUNNER / "phases" / "init.md").read_text(encoding="utf-8")
        runtime_md = (SHOWRUNNER / "runtime-compatibility.md").read_text(encoding="utf-8")
        install_md = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")

        for token in (
            "--probe",
            "Receipt-only Turn-1 readiness check",
            "before writing `.foreman/init-decisions.md` or any other file",
            "bootstrap.foreman_agent_id",
            "defer Check 7 (tracker milestones) until tracker identity is confirmed",
            "first authorized `status` pass when absent",
            "write nothing to `.dev.json`",
            "standalone `/dev`",
            "Showrunner: <name>",
            "Foreman:",
        ):
            self.assertIn(token, skill_md)

        for mode in ("configured", "init_pending", "app_checkout", "uninitialized", "invalid_config"):
            self.assertIn(f"`{mode}`", preflight_md)
        self.assertIn("Receipt-only Turn-1 readiness check", preflight_md)
        self.assertIn("defer Check 7 until tracker identity is confirmed", preflight_md)
        self.assertIn("bootstrap.repo", preflight_md)
        self.assertIn("in_git_repo", preflight_md)
        self.assertIn("is_linked_worktree", preflight_md)
        self.assertIn("bootstrap_agent_id", preflight_md)
        self.assertIn("Showrunner:", preflight_md)
        self.assertIn("Foreman:", preflight_md)
        self.assertIn("without forced rename", preflight_md)

        for token in (
            "~/showrunner/<name>",
            "~/foreman/<name>",
            ".foreman/bootstrap.json",
            "before writing `.foreman/init-decisions.md` or any other file",
            "bootstrap.foreman_agent_id",
            "Check 8 (missing ledger)",
            "bootstrap_agent_id",
            "A verified memory boundary is required before manual opening too",
            "Active-bot reconciliation",
            "traycer_list_agents(detail=\"full\")",
            "traycer_request_input",
            "traycer_create_bot",
            "traycer_configure_agent",
            'routing: "hold"',
            "idle status, and 0 turns",
            "Defer Check 7 (tracker milestones) until tracker identity is confirmed",
            "traycer_reply",
            'reading: "must_read"',
            "~/.traycer",
            "Antigravity",
            "Architect",
            "zero** backlog scans",
            "zero** dashboard generation",
            "zero** tracker issue/comment writes",
            "zero** armed timers",
            "zero** orchestrator launches",
        ):
            self.assertIn(token, init_md, f"init.md missing contract token: {token}")

        github_md = (SHOWRUNNER / "trackers" / "github.md").read_text(encoding="utf-8")
        self.assertIn('"Showrunner status"', github_md)
        self.assertIn('"Foreman status"', github_md)
        self.assertIn("first authorized `status` pass", github_md)

        init_sh = INIT_PROJECT.read_text(encoding="utf-8")
        self.assertIn("verify memory isolation/exclusion for $DIR BEFORE opening it", init_sh)

        for token in (
            "Non-Traycer decline is stateless",
            "verified memory boundary is required before manual opening too",
            "unexpectedly active or has `>0` turns before briefing",
            ".foreman/bootstrap.json",
            "traycer_create_bot",
            'routing: "hold"',
            "~/.traycer",
            "Antigravity",
            "setup-only readiness check",
            "zero bot leak",
        ):
            self.assertIn(token, runtime_md, f"runtime-compatibility.md missing token: {token}")

        status_md = (SHOWRUNNER / "phases" / "status.md").read_text(encoding="utf-8")
        self.assertIn('"Showrunner status"', status_md)
        self.assertIn('"Foreman status"', status_md)
        self.assertIn("first authorized `status`", status_md)

        install_skill_md = (SHOWRUNNER / "INSTALL.md").read_text(encoding="utf-8")
        self.assertIn("~/showrunner/<name>", install_skill_md)
        self.assertIn("SHOWRUNNER_ROOT", install_skill_md)
        self.assertIn("~/foreman/<name>", install_skill_md)
        self.assertIn("Showrunner: <name>", install_skill_md)
        self.assertIn("Foreman: <name>", install_skill_md)
        self.assertIn("before opening it manually", install_skill_md)

        self.assertIn("brief_sent_at", init_md)
        self.assertIn("traycer_get_transcript", init_md)
        self.assertIn("re-verify memory isolation/exclusion", init_md)
        self.assertIn("repeat candidate discovery", init_md)
        self.assertIn("if a ledger exists with incomplete", skill_md)
        self.assertIn('preflight.sh --probe` returns `mode: "init_pending"` with a matching `bootstrap_agent_id`', skill_md)
        self.assertIn("refuses** to overwrite or re-seed an existing `.foreman/state.md`", skill_md)
        self.assertIn("Entry precondition — refuse to overwrite an existing ledger", init_md)
        self.assertIn("Create-time precondition", init_md)
        self.assertIn("At entry AND on the resumed turn after owner answers", init_md)
        self.assertIn('user.name="showrunner" -c user.email="showrunner@localhost"', init_md)
        self.assertIn("add .foreman/project.json", init_md)
        self.assertIn("add .foreman/bootstrap.json", init_md)
        self.assertIn("only resume incomplete post-ledger setup artifacts after confirming incumbent custody", init_md)
        self.assertIn("**all** configured git remotes", preflight_md)
        self.assertIn("separate from post-init configured Antigravity first-turn checklist", runtime_md)
        self.assertIn("ensure `tracker.status_label` exists first", status_md)
        self.assertIn("ensure `tracker.status_label` exists first", github_md)
        self.assertIn("host pre-turn workspace rebind and memory isolation", install_md)

        self.assertIn("~/showrunner/<name>", install_md)
        self.assertIn("~/foreman/<name>", install_md)
        self.assertIn(".dev.json", install_md)

    def test_modified_docs_quote_script_invocations_and_have_no_leaks(self) -> None:
        bash_cmd_re = re.compile(r'(bash\s+"?\$\{?CLAUDE_SKILL_DIR\}?/scripts/[^\n`]+?)(?=[`,;\n]|$)')
        stamped_root = "/tmp/config with spaces/skills/dev-showrunner"
        leak_patterns = (
            re.compile(r"dev-skill", re.IGNORECASE),
            re.compile(r"\.ts\.net\b", re.IGNORECASE),
            re.compile(r"(?<![\w.])/Users/\w|(?<![\w.])/home/\w|C:\\Users\\\w"),
            re.compile(r"[\u3400-\u9fff]"),
        )
        targets = (
            SHOWRUNNER / "SKILL.md",
            SHOWRUNNER / "phases" / "preflight.md",
            SHOWRUNNER / "phases" / "init.md",
            SHOWRUNNER / "runtime-compatibility.md",
        )
        checked = 0
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for pattern in leak_patterns:
                self.assertIsNone(pattern.search(text), f"leak match {pattern.pattern} in {path}")
            # Join shell line continuations before matching/splitting commands.
            joined = re.sub(r"\\\n[ \t]*", " ", text)
            for match in bash_cmd_re.finditer(joined):
                raw_cmd = match.group(1).strip().split("|", 1)[0].strip()
                normalized = raw_cmd.replace("${CLAUDE_SKILL_DIR}", stamped_root).replace(
                    "$CLAUDE_SKILL_DIR", stamped_root
                )
                argv = shlex.split(normalized)
                self.assertEqual(argv[0], "bash", f"{path}: {raw_cmd}")
                self.assertTrue(
                    argv[1].startswith(f"{stamped_root}/scripts/"),
                    f"{path}: unquoted path split in {argv!r}",
                )
                checked += 1
        self.assertGreater(checked, 0, "expected at least one script invocation in modified docs")

        # Negative control: fenced code block with unquoted script invocation is detected by the regex.
        fenced_bad = "```bash\nbash ${CLAUDE_SKILL_DIR}/scripts/preflight.sh --probe\n```\n"
        bad_matches = list(bash_cmd_re.finditer(fenced_bad))
        self.assertEqual(len(bad_matches), 1)
        bad_argv = shlex.split(bad_matches[0].group(1).replace("${CLAUDE_SKILL_DIR}", stamped_root))
        self.assertFalse(bad_argv[1].startswith(f"{stamped_root}/scripts/"))

        # Positive control: quoted multiline fenced Bash command with backslash continuation parses intact.
        fenced_good = (
            "```bash\n"
            'bash "${CLAUDE_SKILL_DIR}/scripts/init-project.sh" \\\n'
            "  demo-app \\\n"
            '  --root "/tmp/some root"\n'
            "```\n"
        )
        good_joined = re.sub(r"\\\n[ \t]*", " ", fenced_good)
        good_matches = list(bash_cmd_re.finditer(good_joined))
        self.assertEqual(len(good_matches), 1)
        good_argv = shlex.split(good_matches[0].group(1).replace("${CLAUDE_SKILL_DIR}", stamped_root))
        self.assertEqual(good_argv[0], "bash")
        self.assertEqual(good_argv[1], f"{stamped_root}/scripts/init-project.sh")
        self.assertEqual(good_argv[2:], ["demo-app", "--root", "/tmp/some root"])


if __name__ == "__main__":
    unittest.main()
