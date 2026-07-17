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
        text=True,
        capture_output=True,
        check=False,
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
        for path in root.rglob("*")
        if path.is_file()
    }


class Phase6SearchCompatibilityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")
        config = self.vault / "90-Wiki-Manager/config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8")
            + "\nsearch:\n"
            + "  additional_roots:\n"
            + "    - Legacy\n"
            + "  excluded_roots:\n"
            + "    - Legacy/Protected\n",
            encoding="utf-8",
        )
        (self.vault / "Legacy/Protected").mkdir(parents=True)
        (self.vault / "Legacy/历史方法.md").write_text(
            "# 历史方法\n\n渐进式知识管理。\n", encoding="utf-8"
        )

    def test_searches_readonly_root_and_reports_access_without_writes(self):
        before = snapshot(self.vault)
        report = json.loads(
            run_script("search_wiki.py", self.vault, "渐进式知识管理", "--json").stdout
        )
        self.assertEqual(report["results"][0]["path"], "Legacy/历史方法.md")
        self.assertEqual(report["results"][0]["access"], "readonly")
        self.assertIn("Legacy/Protected", report["excluded_roots"])
        self.assertEqual(snapshot(self.vault), before)

    def test_excluded_subtree_is_not_read(self):
        (self.vault / "Legacy/Protected/凭证.md").write_bytes(b"\xff\xfe\x00")
        report = json.loads(
            run_script("search_wiki.py", self.vault, "凭证", "--json").stdout
        )
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["results"], [])

    def test_configured_context_routes_only_real_files(self):
        context = self.vault / "30-Context/写作风格.md"
        context.write_text("# 写作风格\n", encoding="utf-8")
        config = self.vault / "90-Wiki-Manager/config.yaml"
        text = config.read_text(encoding="utf-8").replace(
            "  route_mode: builtin\n"
            "  excluded_roots: []",
            "  route_mode: configured\n"
            "  writing_files:\n"
            "    - 写作风格.md\n"
            "  query_files: []\n"
            "  personal_files: []\n"
            "  lint_files: []\n"
            "  excluded_roots:\n"
            "    - Private",
        )
        config.write_text(text, encoding="utf-8")
        writing = json.loads(
            run_script("resolve_context.py", self.vault, "--task", "writing", "--json").stdout
        )
        self.assertEqual(writing["selected"], ["30-Context/写作风格.md"])
        self.assertEqual(writing["route_mode"], "configured")
        for task in ("query", "personal", "lint"):
            report = json.loads(
                run_script("resolve_context.py", self.vault, "--task", task, "--json").stdout
            )
            self.assertEqual(report["selected"], [])

    def test_lint_scopes_separate_managed_legacy_and_system(self):
        legacy = self.vault / "Legacy/历史方法.md"
        legacy.write_text(
            legacy.read_text(encoding="utf-8") + "\n[[Legacy/不存在]]\n",
            encoding="utf-8",
        )
        before = snapshot(self.vault)

        managed = json.loads(
            run_script("lint_wiki.py", self.vault, "--scope", "managed", "--json").stdout
        )
        self.assertEqual(managed["scope"], "managed")
        self.assertEqual(managed["legacy_roots"], [])
        self.assertFalse(any(item["scope"] != "managed" for item in managed["issues"]))

        legacy_report = json.loads(
            run_script(
                "lint_wiki.py", self.vault, "--scope", "legacy", "--json", expected=1
            ).stdout
        )
        legacy_codes = {item["code"] for item in legacy_report["issues"]}
        self.assertIn("legacy-broken-qualified-link", legacy_codes)
        self.assertNotIn("invalid-page-type", legacy_codes)
        self.assertEqual(legacy_report["legacy_roots"], ["Legacy"])
        self.assertEqual(legacy_report["excluded_roots"], ["Legacy/Protected"])

        system = json.loads(
            run_script("lint_wiki.py", self.vault, "--scope", "system", "--json").stdout
        )
        self.assertEqual(system["status"], "clean")
        self.assertEqual(snapshot(self.vault), before)

    def test_scan_excludes_exact_navigation_files_without_modifying_them(self):
        navigation = self.vault / "00-Inbox/00-Inbox.md"
        candidate = self.vault / "00-Inbox/真实资料.md"
        navigation.write_text("# Inbox 导航\n", encoding="utf-8")
        candidate.write_text("# 真实资料\n", encoding="utf-8")
        config = self.vault / "90-Wiki-Manager/config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                "  excluded_files: []",
                "  excluded_files:\n    - 00-Inbox/00-Inbox.md",
            ),
            encoding="utf-8",
        )
        before = snapshot(self.vault)
        report = json.loads(
            run_script("scan_changes.py", self.vault, "--json").stdout
        )
        paths = {item["path"] for item in report["items"]}
        self.assertNotIn("00-Inbox/00-Inbox.md", paths)
        self.assertIn("00-Inbox/真实资料.md", paths)
        self.assertEqual(report["excluded_files"], ["00-Inbox/00-Inbox.md"])
        self.assertEqual(snapshot(self.vault), before)


if __name__ == "__main__":
    unittest.main()
