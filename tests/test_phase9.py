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


class Phase9EnrichmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")
        self.wiki = self.vault / "20-Wiki"
        self.first = self.write_page(
            "Concepts/自生长知识库.md",
            "---\ntype: concept\naliases: []\ncreated: 2020-01-01\nupdated: 2020-01-01\n---\n\n# 自生长知识库\n\n知识库与 Obsidian 工作流。\n",
        )
        self.second = self.write_page(
            "Concepts/知识管理方法.md",
            "---\ntype: concept\naliases: []\n---\n\n# 知识管理方法\n\n知识库整理方法。\n",
        )

    def write_page(self, relative, content):
        path = self.wiki / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def proposal(self, **overrides):
        item = {
            "page": "Concepts/自生长知识库.md",
            "tags": ["类型/概念", "主题/知识管理"],
            "relations": [
                {"target": "Concepts/知识管理方法", "type": "相关方法"}
            ],
        }
        item.update(overrides)
        path = self.vault / "proposal.json"
        path.write_text(json.dumps({"pages": [item]}, ensure_ascii=False), encoding="utf-8")
        return path

    def test_init_installs_taxonomy_and_enrichment_rule(self):
        self.assertTrue((self.vault / "90-Wiki-Manager/tag-taxonomy.json").is_file())
        self.assertTrue((self.vault / "90-Wiki-Manager/Rules/enrichment.md").is_file())

    def test_relation_context_is_read_only(self):
        before = snapshot(self.vault)
        report = json.loads(
            run_script("build_relation_context.py", self.vault, "--json").stdout
        )
        self.assertFalse(report["writes"])
        first = next(item for item in report["pages"] if item["page"] == "Concepts/自生长知识库.md")
        self.assertIn("类型/概念", first["suggested_tags"])
        self.assertIn("主题/知识管理", first["suggested_tags"])
        self.assertEqual(snapshot(self.vault), before)

    def test_apply_is_preview_first_atomic_and_idempotent(self):
        proposal = self.proposal()
        before = snapshot(self.vault)
        preview = json.loads(
            run_script("apply_enrichment.py", self.vault, "--proposal", proposal, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(snapshot(self.vault), before)
        written = json.loads(
            run_script("apply_enrichment.py", self.vault, "--proposal", proposal, "--write", "--json").stdout
        )
        self.assertEqual(written["status"], "updated")
        text = self.first.read_text(encoding="utf-8")
        self.assertIn('  - "类型/概念"', text)
        self.assertIn("[[Concepts/知识管理方法|知识管理方法]] — 相关方法", text)
        self.assertIn("知识库与 Obsidian 工作流。", text)
        self.assertNotIn("updated: 2020-01-01", text)
        repeat = json.loads(
            run_script("apply_enrichment.py", self.vault, "--proposal", proposal, "--write", "--json").stdout
        )
        self.assertEqual(repeat["status"], "unchanged")

    def test_rejects_unknown_tag_missing_target_and_outside_wiki(self):
        unknown = self.proposal(tags=["类型/概念", "主题/不存在"])
        run_script("apply_enrichment.py", self.vault, "--proposal", unknown, "--json", expected=2)
        missing = self.proposal(relations=[{"target": "Concepts/不存在", "type": "相关方法"}])
        run_script("apply_enrichment.py", self.vault, "--proposal", missing, "--json", expected=2)
        outside = self.proposal(page="../00-Inbox/资料.md")
        run_script("apply_enrichment.py", self.vault, "--proposal", outside, "--json", expected=2)

    def test_lint_reports_missing_tags_and_relation_block(self):
        report = json.loads(
            run_script("lint_wiki.py", self.vault, "--scope", "managed", "--json", expected=1).stdout
        )
        codes = {item["code"] for item in report["issues"]}
        self.assertIn("tags-missing", codes)
        self.assertIn("relations-block-missing", codes)


if __name__ == "__main__":
    unittest.main()
