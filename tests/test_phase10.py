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


class Phase10CoverageAndRoutingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")

    def write_wiki(self, relative, page_type, title, tags, body=""):
        path = self.vault / "20-Wiki" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        tag_lines = "\n".join(f'  - "{tag}"' for tag in tags)
        path.write_text(
            f"---\ntype: {page_type}\ntags:\n{tag_lines}\n---\n\n# {title}\n\n{body}\n",
            encoding="utf-8",
        )
        return path

    def configure_routes(self):
        config = self.vault / "90-Wiki-Manager/config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                "  product_roots: []\n  feishu_roots: []",
                "  product_roots:\n    - 30-Products\n"
                "  feishu_roots:\n    - Feishu",
            ),
            encoding="utf-8",
        )
        (self.vault / "30-Products").mkdir()
        (self.vault / "Feishu").mkdir()

    def test_coverage_preview_is_read_only_then_write_is_idempotent(self):
        before = snapshot(self.vault)
        preview = json.loads(
            run_script("audit_knowledge_coverage.py", self.vault, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(preview["writes"])
        self.assertEqual(snapshot(self.vault), before)
        written = json.loads(
            run_script("audit_knowledge_coverage.py", self.vault, "--write", "--json").stdout
        )
        self.assertEqual(written["status"], "updated")
        report = self.vault / "90-Wiki-Manager/Reports/知识覆盖报告.md"
        self.assertTrue(report.is_file())
        repeat = json.loads(
            run_script("audit_knowledge_coverage.py", self.vault, "--write", "--json").stdout
        )
        self.assertEqual(repeat["status"], "unchanged")

    def test_topic_candidates_require_concept_and_source_evidence(self):
        self.write_wiki(
            "Concepts/自生长知识库.md", "concept", "自生长知识库",
            ["类型/概念", "主题/知识管理"], "关联 [[Sources/资料甲]]。",
        )
        self.write_wiki(
            "Sources/资料甲.md", "source-summary", "资料甲",
            ["类型/来源", "主题/知识管理"], "支持自生长知识库。",
        )
        self.write_wiki(
            "Sources/资料乙.md", "source-summary", "资料乙",
            ["类型/来源", "主题/知识管理"], "Obsidian 知识管理。",
        )
        before = snapshot(self.vault)
        report = json.loads(
            run_script("build_topic_candidates.py", self.vault, "--json").stdout
        )
        self.assertEqual(report["status"], "preview")
        self.assertEqual(report["count"], 1)
        self.assertEqual(report["candidates"][0]["theme"], "主题/知识管理")
        self.assertEqual(snapshot(self.vault), before)

    def test_topic_candidates_skip_themes_with_existing_topic(self):
        self.write_wiki(
            "Concepts/知识管理.md", "concept", "知识管理",
            ["类型/概念", "主题/知识管理"],
        )
        self.write_wiki(
            "Sources/来源甲.md", "source-summary", "来源甲",
            ["类型/来源", "主题/知识管理"],
        )
        self.write_wiki(
            "Sources/来源乙.md", "source-summary", "来源乙",
            ["类型/来源", "主题/知识管理"],
        )
        self.write_wiki(
            "Topics/知识管理怎么运行.md", "topic", "知识管理怎么运行",
            ["类型/专题", "主题/知识管理"],
        )
        report = json.loads(
            run_script("build_topic_candidates.py", self.vault, "--json").stdout
        )
        self.assertEqual(report["count"], 0)
        self.assertEqual(report["covered_count"], 1)
        self.assertEqual(report["covered_themes"][0]["theme"], "主题/知识管理")

    def test_search_routes_are_opt_in_read_only_and_strong_for_multi_term_queries(self):
        self.configure_routes()
        (self.vault / "30-Products/只有Codex.md").write_text("# 只有 Codex\n", encoding="utf-8")
        (self.vault / "30-Products/Codex与Obsidian.md").write_text(
            "# Codex 与 Obsidian\n\n协作流程。\n", encoding="utf-8"
        )
        (self.vault / "Feishu/课程索引.md").write_text(
            "# 飞书课程索引\n", encoding="utf-8"
        )
        before = snapshot(self.vault)
        default = json.loads(
            run_script("search_wiki.py", self.vault, "飞书课程", "--json").stdout
        )
        self.assertEqual(default["results"], [])
        feishu = json.loads(
            run_script("search_wiki.py", self.vault, "飞书课程", "--scope", "feishu", "--json").stdout
        )
        self.assertEqual(feishu["results"][0]["path"], "Feishu/课程索引.md")
        products = json.loads(
            run_script("search_wiki.py", self.vault, "Codex Obsidian", "--scope", "products", "--json").stdout
        )
        paths = [item["path"] for item in products["results"]]
        self.assertIn("30-Products/Codex与Obsidian.md", paths)
        self.assertNotIn("30-Products/只有Codex.md", paths)
        self.assertEqual(snapshot(self.vault), before)

    def test_unified_prepare_reports_coverage_and_topic_candidates_without_writes(self):
        before = snapshot(self.vault)
        report = json.loads(run_script("update_wiki.py", self.vault, "--json").stdout)
        self.assertIn("knowledge_coverage", report)
        self.assertIn("topic_candidates", report)
        self.assertFalse(report["writes"])
        self.assertEqual(snapshot(self.vault), before)


if __name__ == "__main__":
    unittest.main()
