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
        for path in root.rglob("*") if path.is_file()
    }


class Phase11ProductFeedbackTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")
        config = self.vault / "90-Wiki-Manager/config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                "  product_roots: []\n  feishu_roots: []",
                "  product_roots:\n    - 30-Products\n"
                "  feishu_roots:\n    - 20-Wiki/飞书知识库",
            ),
            encoding="utf-8",
        )
        (self.vault / "30-Products").mkdir()
        (self.vault / "20-Wiki/飞书知识库").mkdir(parents=True)
        self.product = self.vault / "30-Products/知识库项目.md"
        self.product.write_text("# 知识库项目\n\n## 验证结果\n\n自生长知识库需要增量更新。\n", encoding="utf-8")
        concept = self.vault / "20-Wiki/Concepts/自生长知识库.md"
        concept.parent.mkdir(parents=True, exist_ok=True)
        concept.write_text(
            "---\ntype: concept\ntags:\n  - 主题/知识管理\n---\n\n# 自生长知识库\n",
            encoding="utf-8",
        )
        (self.vault / "20-Wiki/飞书知识库/只读.md").write_text("飞书原文", encoding="utf-8")

    def test_preview_is_read_only_and_finds_related_wiki_page(self):
        before = snapshot(self.vault)
        report = json.loads(
            run_script(
                "prepare_product_feedback.py", self.vault,
                "--product", "30-Products/知识库项目.md", "--json",
            ).stdout
        )
        self.assertEqual(report["status"], "preview")
        self.assertEqual(report["product_access"], "read_only")
        self.assertIn("Concepts/自生长知识库.md", [item["path"] for item in report["related_pages"]])
        self.assertEqual(report["related_pages"][0]["path"], "Concepts/自生长知识库.md")
        self.assertEqual(snapshot(self.vault), before)

    def test_write_only_changes_report_and_is_idempotent(self):
        before_product = self.product.read_bytes()
        before_feishu = (self.vault / "20-Wiki/飞书知识库/只读.md").read_bytes()
        first = json.loads(
            run_script(
                "prepare_product_feedback.py", self.vault,
                "--product", "30-Products/知识库项目.md", "--write", "--json",
            ).stdout
        )
        self.assertEqual(first["status"], "updated")
        self.assertEqual(self.product.read_bytes(), before_product)
        self.assertEqual((self.vault / "20-Wiki/飞书知识库/只读.md").read_bytes(), before_feishu)
        second = json.loads(
            run_script(
                "prepare_product_feedback.py", self.vault,
                "--product", "30-Products/知识库项目.md", "--write", "--json",
            ).stdout
        )
        self.assertEqual(second["status"], "unchanged")
        self.assertEqual(second["writes"], [])

        report_path = self.vault / first["report"]
        reviewed = report_path.read_text(encoding="utf-8") + "\n人工结论：不写入。\n"
        report_path.write_text(reviewed, encoding="utf-8")
        protected = json.loads(
            run_script(
                "prepare_product_feedback.py", self.vault,
                "--product", "30-Products/知识库项目.md", "--write", "--json",
            ).stdout
        )
        self.assertEqual(protected["status"], "review-exists")
        self.assertTrue(protected["existing_review_protected"])
        self.assertEqual(report_path.read_text(encoding="utf-8"), reviewed)

    def test_rejects_files_outside_product_roots(self):
        outside = self.vault / "other.md"
        outside.write_text("# outside\n", encoding="utf-8")
        report = json.loads(
            run_script(
                "prepare_product_feedback.py", self.vault,
                "--product", "other.md", "--json", expected=2,
            ).stdout
        )
        self.assertEqual(report["status"], "error")
        self.assertIn("product_roots", report["error"])


if __name__ == "__main__":
    unittest.main()
