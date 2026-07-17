import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"


def run_script(name, *args, expected=0):
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / name), *map(str, args)],
        text=True, capture_output=True, check=False,
    )
    if result.returncode != expected:
        raise AssertionError(
            f"{name} returned {result.returncode}, expected {expected}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*") if path.is_file()
    }


class Phase8UnifiedUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")

    def test_init_creates_beginner_homepage(self):
        homepage = self.vault / "首页.md"
        self.assertTrue(homepage.is_file())
        self.assertIn("更新我的知识库", homepage.read_text(encoding="utf-8"))

    def test_prepare_is_read_only_and_reports_semantic_work(self):
        source = self.vault / "00-Inbox/新资料.md"
        source.write_text("# 新资料\n", encoding="utf-8")
        before = snapshot(self.vault)
        report = json.loads(
            run_script("update_wiki.py", self.vault, "--json").stdout
        )
        self.assertEqual(report["stage"], "prepare")
        self.assertFalse(report["writes"])
        self.assertTrue(report["semantic_action_required"])
        self.assertIn("freshness", report)
        self.assertEqual(snapshot(self.vault), before)

    def test_prepare_rejects_write(self):
        report = json.loads(
            run_script(
                "update_wiki.py", self.vault, "--write", "--json", expected=2
            ).stdout
        )
        self.assertEqual(report["status"], "error")

    def test_validation_respects_configured_context_files(self):
        config = self.vault / "90-Wiki-Manager/config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                "  route_mode: builtin\n  excluded_roots: []",
                "  route_mode: configured\n"
                "  writing_files:\n"
                "    - Writing-Style.md\n"
                "  query_files: []\n"
                "  personal_files: []\n"
                "  lint_files: []\n"
                "  excluded_roots: []",
            ),
            encoding="utf-8",
        )
        for name in ("Profile.md", "Audience.md", "Preferences.md"):
            (self.vault / "30-Context" / name).unlink()
        report = json.loads(
            run_script("validate_structure.py", self.vault, "--json").stdout
        )
        self.assertTrue(report["valid"])

    def test_finalize_has_preview_and_explicit_write_modes(self):
        preview = json.loads(
            run_script(
                "update_wiki.py", self.vault, "--stage", "finalize", "--json"
            ).stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["writes"])
        written = json.loads(
            run_script(
                "update_wiki.py", self.vault, "--stage", "finalize", "--write", "--json"
            ).stdout
        )
        self.assertEqual(written["status"], "completed")
        self.assertTrue(written["writes"])


if __name__ == "__main__":
    unittest.main()
