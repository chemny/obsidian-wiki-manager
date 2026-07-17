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


class Phase12FreshnessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")

    def write_page(self, name, frontmatter, body):
        path = self.vault / "20-Wiki/Concepts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\ntype: concept\n{frontmatter}---\n\n# {path.stem}\n\n{body}\n", encoding="utf-8")
        return path

    def test_preview_classifies_overdue_unverified_and_stable_without_writes(self):
        self.write_page(
            "到期页面.md",
            "freshness: volatile\nlast_verified: 2026-01-01\nreview_after: 2026-02-01\n",
            "API 字段和价格。",
        )
        self.write_page(
            "未验证页面.md", "", "模型名称具有时效性，使用前重新验证。"
        )
        self.write_page(
            "稳定页面.md", "freshness: stable\n", "稳定方法论。"
        )
        before = snapshot(self.vault)
        report = json.loads(
            run_script("audit_freshness.py", self.vault, "--as-of", "2026-07-17", "--json").stdout
        )
        self.assertEqual(report["status"], "preview")
        self.assertEqual(report["count"], 2)
        self.assertEqual(report["counts"]["High"], 1)
        self.assertEqual(report["counts"]["Medium"], 1)
        self.assertEqual(snapshot(self.vault), before)

    def test_write_only_updates_report_and_is_idempotent(self):
        self.write_page("时效页面.md", "", "平台规则具有时效性。")
        first = json.loads(
            run_script(
                "audit_freshness.py", self.vault, "--as-of", "2026-07-17", "--write", "--json"
            ).stdout
        )
        self.assertEqual(first["status"], "updated")
        self.assertEqual(first["wiki_pages_modified"], 0)
        second = json.loads(
            run_script(
                "audit_freshness.py", self.vault, "--as-of", "2026-07-17", "--write", "--json"
            ).stdout
        )
        self.assertEqual(second["status"], "unchanged")
        self.assertEqual(second["writes"], [])


if __name__ == "__main__":
    unittest.main()
