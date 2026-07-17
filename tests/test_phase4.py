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


class Phase4Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")

    def write_page(self, relative, content):
        path = self.vault / "20-Wiki" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_context_routes_only_task_required_files(self):
        normal = json.loads(
            run_script("resolve_context.py", self.vault, "--task", "query", "--json").stdout
        )
        self.assertEqual(normal["selected"], [])

        writing = json.loads(
            run_script("resolve_context.py", self.vault, "--task", "writing", "--json").stdout
        )
        self.assertEqual(
            writing["selected"],
            [
                "30-Context/Profile.md",
                "30-Context/Writing-Style.md",
                "30-Context/Audience.md",
            ],
        )
        personal = json.loads(
            run_script("resolve_context.py", self.vault, "--task", "personal", "--json").stdout
        )
        self.assertEqual(
            personal["selected"],
            ["30-Context/Profile.md", "30-Context/Preferences.md"],
        )

    def test_context_external_runtime_brief_is_single_interface(self):
        brief = self.vault / "runtime-profile-brief.yaml"
        brief.write_text("profile: test\n", encoding="utf-8")
        config = self.vault / "90-Wiki-Manager" / "config.yaml"
        text = config.read_text(encoding="utf-8")
        text = text.replace(
            "  mode: local\n  runtime_brief: null",
            "  mode: runtime_brief\n  runtime_brief: runtime-profile-brief.yaml",
        )
        config.write_text(text, encoding="utf-8")
        report = json.loads(
            run_script("resolve_context.py", self.vault, "--task", "writing", "--json").stdout
        )
        self.assertEqual(report["selected"], ["runtime-profile-brief.yaml"])
        self.assertEqual(report["mode"], "runtime_brief")

    def test_search_ranks_title_alias_and_body_without_writes(self):
        self.write_page(
            "Concepts/大型语言模型.md",
            "---\ntype: concept\naliases: [LLM, 大模型]\n---\n\n"
            "# 大型语言模型\n\n> 语言建模系统\n\n知识库持续积累。\n",
        )
        self.write_page(
            "Topics/知识积累.md",
            "---\ntype: topic\n---\n\n# 知识积累\n\n讨论如何持续维护 Wiki。\n",
        )
        before = snapshot(self.vault)
        by_alias = json.loads(
            run_script("search_wiki.py", self.vault, "LLM", "--json").stdout
        )
        self.assertEqual(by_alias["results"][0]["path"], "20-Wiki/Concepts/大型语言模型.md")
        by_body = json.loads(
            run_script("search_wiki.py", self.vault, "持续维护", "--json").stdout
        )
        self.assertEqual(by_body["results"][0]["path"], "20-Wiki/Topics/知识积累.md")
        self.assertEqual(snapshot(self.vault), before)

    def test_validate_citations_reports_missing_and_ambiguous_links(self):
        self.write_page("Concepts/A/重复.md", "---\ntype: concept\n---\n# 重复\n")
        self.write_page("Concepts/B/重复.md", "---\ntype: concept\n---\n# 重复\n")
        answer = self.write_page(
            "Topics/待校验.md",
            "---\ntype: topic\n---\n# 待校验\n\n"
            "[[Concepts/A/重复]] [[重复]] [[不存在]] [[]]\n",
        )
        report = json.loads(
            run_script(
                "validate_citations.py",
                self.vault,
                "--file",
                answer.relative_to(self.vault),
                "--json",
                expected=1,
            ).stdout
        )
        self.assertEqual(report["counts"]["valid"], 1)
        self.assertEqual(report["counts"]["ambiguous"], 1)
        self.assertEqual(report["counts"]["missing"], 1)
        self.assertEqual(report["counts"]["empty"], 1)

    def valid_topic_draft(self):
        concept = self.write_page(
            "Concepts/证据.md",
            "---\ntype: concept\n---\n\n# 证据\n\n## 来源\n\n- [[Sources/资料]]\n",
        )
        self.write_page(
            "Sources/资料.md",
            "---\ntype: source-summary\nsource_path: 10-Sources/资料.md\nsource_hash: abc\n---\n\n# 资料\n",
        )
        draft = self.vault / "topic-draft.md"
        draft.write_text(
            "---\ntype: topic\nquery: 为什么要积累知识？\n"
            "context_used: [30-Context/Profile.md]\n---\n\n"
            "# 为什么要积累知识\n\n> 为了复用结论。\n\n"
            "## 分析\n\n持续积累降低重复劳动。\n\n"
            "## 引用资料\n\n- [[Concepts/证据]]\n\n"
            "## 相关概念\n\n- [[Concepts/证据]]\n",
            encoding="utf-8",
        )
        return draft, concept

    def test_record_query_requires_explicit_write_and_rejects_duplicate(self):
        draft, _ = self.valid_topic_draft()
        target = self.vault / "20-Wiki" / "Topics" / "知识积累.md"
        operations = self.vault / "90-Wiki-Manager" / "State" / "operations.md"
        before_log = operations.read_bytes()
        preview = json.loads(
            run_script(
                "record_query.py", self.vault, "--draft", draft, "--target", "知识积累.md", "--json"
            ).stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(target.exists())
        self.assertEqual(operations.read_bytes(), before_log)

        written = json.loads(
            run_script(
                "record_query.py", self.vault, "--draft", draft, "--target", "知识积累.md", "--write", "--json"
            ).stdout
        )
        self.assertEqual(written["status"], "created")
        self.assertTrue(target.is_file())
        run_script(
            "record_query.py", self.vault, "--draft", draft, "--target", "知识积累.md", "--write", "--json", expected=2
        )

    def test_record_query_rejects_invalid_citation(self):
        draft, _ = self.valid_topic_draft()
        draft.write_text(
            draft.read_text(encoding="utf-8").replace("[[Concepts/证据]]", "[[不存在]]"),
            encoding="utf-8",
        )
        run_script(
            "record_query.py", self.vault, "--draft", draft, "--target", "失败.md", "--write", "--json", expected=2
        )
        self.assertFalse((self.vault / "20-Wiki/Topics/失败.md").exists())

    def test_impact_analysis_follows_summary_concept_topic_chain(self):
        source = self.vault / "10-Sources" / "资料.md"
        source.write_text("新内容", encoding="utf-8")
        summary = self.write_page(
            "Sources/资料.md",
            "---\ntype: source-summary\nsource_path: 10-Sources/资料.md\nsource_hash: old\n---\n# 资料\n",
        )
        concept = self.write_page(
            "Concepts/概念.md",
            "---\ntype: concept\n---\n# 概念\n\n## 来源\n- [[Sources/资料]]\n",
        )
        topic = self.write_page(
            "Topics/专题.md",
            "---\ntype: topic\n---\n# 专题\n\n## 引用资料\n- [[Concepts/概念]]\n",
        )
        report = json.loads(
            run_script(
                "analyze_impact.py",
                self.vault,
                "--source",
                "10-Sources/资料.md",
                "--change-type",
                "revision",
                "--json",
            ).stdout
        )
        self.assertEqual(report["change_type"], "revision")
        self.assertIn(summary.relative_to(self.vault).as_posix(), report["affected"])
        self.assertIn(concept.relative_to(self.vault).as_posix(), report["affected"])
        self.assertIn(topic.relative_to(self.vault).as_posix(), report["affected"])

    def test_record_update_is_preview_first_and_logs_only_on_write(self):
        page = self.write_page(
            "Concepts/更新.md",
            "---\ntype: concept\n---\n# 更新\n\n## 来源\n- [[Sources/资料]]\n",
        )
        self.write_page("Sources/资料.md", "---\ntype: source-summary\n---\n# 资料\n")
        operations = self.vault / "90-Wiki-Manager/State/operations.md"
        before = operations.read_bytes()
        preview = json.loads(
            run_script(
                "record_update.py", self.vault, "--kind", "revision", "--page", page.relative_to(self.vault), "--note", "新证据修订", "--json"
            ).stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(operations.read_bytes(), before)
        result = json.loads(
            run_script(
                "record_update.py", self.vault, "--kind", "revision", "--page", page.relative_to(self.vault), "--note", "新证据修订", "--write", "--json"
            ).stdout
        )
        self.assertEqual(result["status"], "recorded")
        self.assertIn("update:revision", operations.read_text(encoding="utf-8"))

    def test_lint_reports_seeded_problems_and_never_modifies_vault(self):
        source = self.vault / "10-Sources" / "资料.md"
        source.write_text("当前内容", encoding="utf-8")
        self.write_page(
            "Sources/资料.md",
            "---\ntype: source-summary\nsource_path: 10-Sources/资料.md\nsource_hash: stale\n---\n# 资料\n",
        )
        self.write_page(
            "Concepts/无来源.md",
            "---\ntype: concept\naliases: [重复别名]\n---\n# 无来源\n\n[[不存在]]\n",
        )
        self.write_page(
            "Concepts/另一个.md",
            "---\ntype: concept\naliases: [重复别名]\n---\n# 另一个\n\n## 来源\n- [[Sources/资料]]\n",
        )
        self.write_page(
            "Topics/无引用.md",
            "---\ntype: topic\n---\n# 无引用\n\n只有结论。\n",
        )
        before = snapshot(self.vault)
        report = json.loads(run_script("lint_wiki.py", self.vault, "--json", expected=1).stdout)
        codes = {issue["code"] for issue in report["issues"]}
        self.assertIn("broken-link", codes)
        self.assertIn("stale-source-summary", codes)
        self.assertIn("concept-without-source", codes)
        self.assertIn("topic-without-citation", codes)
        self.assertIn("alias-conflict", codes)
        self.assertEqual(snapshot(self.vault), before)


if __name__ == "__main__":
    unittest.main()
