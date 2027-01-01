"""AC-09: compare actual manual payloads to the suite declared by the plugin."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SuiteParityTests(unittest.TestCase):
    def test_plugin_layout(self):
        manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "dev")
        self.assertCountEqual(
            manifest["skills"],
            ["./skills/dev", "./skills/readme-authoring", "./skills/showrunner"],
        )
        self.assertCountEqual(
            manifest["skills"], [f"./skills/{p.name}" for p in (ROOT / "skills").iterdir() if p.is_dir()]
        )

    def check_installer(self, command):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            # Use the tarball fallback, independent of HEAD and host settings.
            source = home / "source"
            for folder in ("skills", ".claude-plugin"):
                shutil.copytree(ROOT / folder, source / folder, ignore=shutil.ignore_patterns("__pycache__"))
            (source / "scripts").mkdir()
            for file in ("PROJECT_CONTEXT.md", "scripts/validate_skill.py", command[-1]):
                shutil.copy2(ROOT / file, source / file)
            stub = home / ("rtk.cmd" if os.name == "nt" else "rtk")
            stub.write_text("exit 99\n")
            stub.chmod(0o755)
            config = home / "config with spaces"
            env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(config),
                       PATH=str(home) + os.pathsep + os.environ["PATH"])
            env.pop("DEV_INSTALL_FAIL_AT", None)
            result = subprocess.run(command, cwd=source, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            manifest = json.loads((source / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
            expected = set()
            for path in manifest["skills"]:
                name = Path(path).name
                dest = config / "skills" / (name if name == "dev" else "dev-" + name)
                expected.add(dest.name)
                self.assertTrue((home / ".agents/skills" / dest.name).samefile(dest))
                src = source / path
                files = {p.relative_to(src) for p in src.rglob("*") if p.is_file()}
                self.assertEqual({p.relative_to(dest) for p in dest.rglob("*") if p.is_file()}, files)
                for relative in sorted(files):
                    stamped = (src / relative).read_bytes().replace(b"${CLAUDE_SKILL_DIR}", str(dest).encode())
                    self.assertEqual((dest / relative).read_bytes(), stamped, relative)
            self.assertEqual({p.name for p in (config / "skills").iterdir()}, expected)

    @unittest.skipUnless(shutil.which("bash") and os.name != "nt", "requires POSIX Bash")
    def test_bash_suite(self):
        self.check_installer(["bash", "install.sh"])

    @unittest.skipUnless(shutil.which("pwsh"), "requires PowerShell 7")
    def test_powershell_suite(self):
        self.check_installer(["pwsh", "-NoProfile", "-File", "install.ps1"])
