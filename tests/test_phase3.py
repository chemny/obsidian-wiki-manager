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


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Phase3Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")

    def scan(self):
        result = run_script("scan_changes.py", self.vault, "--json")
        return json.loads(result.stdout)

    def make_source(self, relative="00-Inbox/示例.md", content="# 示例\n\n内容\n"):
        path = self.vault / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def make_wiki_page(self, relative, title, summary="", source=None):
        path = self.vault / "20-Wiki" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        quote = f"> {summary}\n" if summary else ""
        if relative.startswith("Sources/"):
            page_type = "source-summary"
        elif relative.startswith("Concepts/"):
            page_type = "concept"
        elif relative.startswith("Topics/"):
            page_type = "topic"
        else:
            page_type = "test"
        source_fields = ""
        if source is not None:
            source_fields = (
                f"source_path: {source.relative_to(self.vault).as_posix()}\n"
                f"source_hash: {digest(source)}\n"
            )
        path.write_text(
            f"---\ntype: {page_type}\n{source_fields}---\n\n"
            f"# {title}\n\n{quote}",
            encoding="utf-8",
        )
        return path

    def record_processed(self, source, summary=None, *wiki_pages):
        relative = source.relative_to(self.vault).as_posix()
        summary = summary or self.make_wiki_page(
            f"Sources/{source.stem}.md", source.stem, "来源摘要", source
        )
        arguments = [
            self.vault,
            "--source",
            relative,
            "--summary",
            summary.relative_to(self.vault).as_posix(),
            "--expected-hash",
            digest(source),
            "--json",
        ]
        for page in wiki_pages:
            arguments.extend(
                ["--wiki-page", page.relative_to(self.vault).as_posix()]
            )
        return json.loads(run_script("record_ingest.py", *arguments).stdout)

    def test_scan_detects_supported_files_and_ignores_noise(self):
        clipping = self.make_source("00-Inbox/Clippings/网页剪藏.md")
        report = self.vault / "10-Sources" / "报告.pdf"
        report.write_bytes(b"%PDF-test")
        (self.vault / "10-Sources" / "图片.png").write_bytes(b"image")
        self.make_source("10-Sources/.草稿.md")

        scan = self.scan()
        paths = {item["path"] for item in scan["items"]}
        self.assertIn(clipping.relative_to(self.vault).as_posix(), paths)
        self.assertIn("10-Sources/报告.pdf", paths)
        self.assertNotIn("10-Sources/图片.png", paths)
        self.assertNotIn("10-Sources/.草稿.md", paths)
        self.assertEqual(scan["counts"]["new"], 2)

    def test_scan_honors_configured_extensions(self):
        config_path = self.vault / "90-Wiki-Manager" / "config.yaml"
        config = config_path.read_text(encoding="utf-8")
        before_scan, _ = config.split("\nscan:\n", 1)
        config_path.write_text(
            before_scan + "\nscan:\n  extensions:\n    - .md\n",
            encoding="utf-8",
        )
        self.make_source("00-Inbox/保留.md")
        (self.vault / "10-Sources" / "忽略.pdf").write_bytes(b"%PDF")
        scan = self.scan()
        self.assertEqual(
            [item["path"] for item in scan["items"]],
            ["00-Inbox/保留.md"],
        )

    def test_record_processed_then_scan_is_unchanged(self):
        source = self.make_source()
        original = source.read_bytes()
        concept = self.make_wiki_page("Concepts/测试概念.md", "测试概念")
        result = self.record_processed(source, None, concept)

        self.assertEqual(result["status"], "processed")
        self.assertEqual(source.read_bytes(), original)
        state_lines = (
            self.vault
            / "90-Wiki-Manager"
            / "State"
            / "sources.jsonl"
        ).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(state_lines), 1)
        state = json.loads(state_lines[0])
        self.assertEqual(state["path"], "00-Inbox/示例.md")
        self.assertEqual(state["hash"], digest(source))
        self.assertIn("20-Wiki/Concepts/测试概念.md", state["wiki_pages"])

        scan = self.scan()
        self.assertEqual(scan["counts"]["unchanged"], 1)
        self.assertEqual(scan["counts"]["new"], 0)

    def test_record_dry_run_does_not_update_state_or_log(self):
        source = self.make_source()
        summary = self.make_wiki_page("Sources/示例.md", "示例", source=source)
        state_path = (
            self.vault
            / "90-Wiki-Manager"
            / "State"
            / "sources.jsonl"
        )
        log_path = (
            self.vault
            / "90-Wiki-Manager"
            / "State"
            / "operations.md"
        )
        before_log = log_path.read_bytes()

        result = run_script(
            "record_ingest.py",
            self.vault,
            "--source",
            "00-Inbox/示例.md",
            "--summary",
            "20-Wiki/Sources/示例.md",
            "--expected-hash",
            digest(source),
            "--dry-run",
            "--json",
        )
        self.assertEqual(json.loads(result.stdout)["status"], "dry-run")
        self.assertEqual(state_path.read_text(encoding="utf-8"), "")
        self.assertEqual(log_path.read_bytes(), before_log)

    def test_scan_detects_changed_source(self):
        source = self.make_source()
        self.record_processed(source)
        source.write_text("# 示例\n\n修改后的内容\n", encoding="utf-8")
        scan = self.scan()
        self.assertEqual(scan["counts"]["changed"], 1)
        changed = next(item for item in scan["items"] if item["status"] == "changed")
        self.assertEqual(changed["path"], "00-Inbox/示例.md")

    def test_scan_detects_unambiguous_move(self):
        source = self.make_source("10-Sources/旧名称.md")
        self.record_processed(source)
        moved = self.vault / "10-Sources" / "新名称.md"
        source.rename(moved)

        scan = self.scan()
        self.assertEqual(scan["counts"]["moved"], 1)
        item = next(item for item in scan["items"] if item["status"] == "moved")
        self.assertEqual(item["path"], "10-Sources/新名称.md")
        self.assertEqual(item["moved_from"], "10-Sources/旧名称.md")
        self.assertEqual(scan["counts"]["missing"], 0)

    def test_moved_source_can_be_committed_without_duplicate_state(self):
        source = self.make_source("10-Sources/旧名称.md")
        summary = self.make_wiki_page(
            "Sources/旧名称.md", "旧名称", "摘要", source
        )
        self.record_processed(source, summary)
        moved = self.vault / "10-Sources" / "新名称.md"
        source.rename(moved)
        self.make_wiki_page("Sources/旧名称.md", "旧名称", "摘要", moved)

        run_script(
            "record_ingest.py",
            self.vault,
            "--source",
            "10-Sources/新名称.md",
            "--summary",
            "20-Wiki/Sources/旧名称.md",
            "--expected-hash",
            digest(moved),
            "--moved-from",
            "10-Sources/旧名称.md",
            "--json",
        )
        state_path = (
            self.vault
            / "90-Wiki-Manager"
            / "State"
            / "sources.jsonl"
        )
        entries = [json.loads(line) for line in state_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([entry["path"] for entry in entries], ["10-Sources/新名称.md"])
        self.assertEqual(self.scan()["counts"]["unchanged"], 1)

    def test_duplicate_content_is_not_guessed_as_move(self):
        source = self.make_source("10-Sources/旧文件.md")
        self.record_processed(source)
        content = source.read_bytes()
        source.unlink()
        (self.vault / "10-Sources" / "复制一.md").write_bytes(content)
        (self.vault / "10-Sources" / "复制二.md").write_bytes(content)

        scan = self.scan()
        self.assertEqual(scan["counts"]["moved"], 0)
        self.assertEqual(scan["counts"]["new"], 2)
        self.assertEqual(scan["counts"]["missing"], 1)

    def test_scan_detects_missing_source(self):
        source = self.make_source("10-Sources/会消失.md")
        self.record_processed(source)
        source.unlink()
        scan = self.scan()
        self.assertEqual(scan["counts"]["missing"], 1)
        missing = next(item for item in scan["items"] if item["status"] == "missing")
        self.assertEqual(missing["path"], "10-Sources/会消失.md")

    def test_failed_record_remains_visible(self):
        source = self.make_source()
        run_script(
            "record_ingest.py",
            self.vault,
            "--source",
            "00-Inbox/示例.md",
            "--status",
            "failed",
            "--error",
            "解析失败",
            "--expected-hash",
            digest(source),
            "--json",
        )
        scan = self.scan()
        self.assertEqual(scan["counts"]["failed"], 1)
        failed = next(item for item in scan["items"] if item["status"] == "failed")
        self.assertEqual(failed["error"], "解析失败")

    def test_expected_hash_prevents_stale_commit(self):
        source = self.make_source()
        summary = self.make_wiki_page("Sources/示例.md", "示例", source=source)
        run_script(
            "record_ingest.py",
            self.vault,
            "--source",
            "00-Inbox/示例.md",
            "--summary",
            summary.relative_to(self.vault).as_posix(),
            "--expected-hash",
            "0" * 64,
            "--json",
            expected=2,
        )
        state = (
            self.vault
            / "90-Wiki-Manager"
            / "State"
            / "sources.jsonl"
        ).read_text(encoding="utf-8")
        self.assertEqual(state, "")

    def test_summary_must_be_inside_wiki_sources(self):
        source = self.make_source()
        invalid = self.vault / "30-Context" / "Profile.md"
        run_script(
            "record_ingest.py",
            self.vault,
            "--source",
            "00-Inbox/示例.md",
            "--summary",
            invalid.relative_to(self.vault).as_posix(),
            "--expected-hash",
            digest(source),
            "--json",
            expected=2,
        )

    def test_summary_metadata_must_match_source(self):
        source = self.make_source()
        summary = self.make_wiki_page("Sources/示例.md", "示例")
        run_script(
            "record_ingest.py",
            self.vault,
            "--source",
            "00-Inbox/示例.md",
            "--summary",
            summary.relative_to(self.vault).as_posix(),
            "--expected-hash",
            digest(source),
            "--json",
            expected=2,
        )

    def test_rebuild_index_preview_write_and_idempotency(self):
        source_page = self.make_wiki_page(
            "Sources/资料甲.md", "资料甲", "第一份来源"
        )
        concept_b = self.make_wiki_page("Concepts/B概念.md", "B概念", "第二")
        concept_a = self.make_wiki_page("Concepts/A概念.md", "A概念", "第一")
        topic = self.make_wiki_page("Topics/综合.md", "综合分析", "综合")
        originals = {
            page: page.read_bytes()
            for page in (source_page, concept_b, concept_a, topic)
        }
        index_path = self.vault / "20-Wiki" / "index.md"
        before = index_path.read_bytes()

        preview = json.loads(
            run_script("rebuild_index.py", self.vault, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(index_path.read_bytes(), before)

        updated = json.loads(
            run_script("rebuild_index.py", self.vault, "--write", "--json").stdout
        )
        self.assertEqual(updated["status"], "updated")
        content = index_path.read_text(encoding="utf-8")
        self.assertIn("[[Sources/资料甲|资料甲]]", content)
        self.assertLess(content.index("[[Concepts/A概念"), content.index("[[Concepts/B概念"))
        self.assertIn("[[Topics/综合|综合分析]]", content)

        unchanged = json.loads(
            run_script("rebuild_index.py", self.vault, "--write", "--json").stdout
        )
        self.assertEqual(unchanged["status"], "unchanged")
        for page, original in originals.items():
            self.assertEqual(page.read_bytes(), original)

    def test_rebuild_index_requires_adopt_for_unmanaged_index(self):
        index_path = self.vault / "20-Wiki" / "index.md"
        index_path.write_text("# 用户自己的索引\n", encoding="utf-8")
        self.make_wiki_page("Concepts/概念.md", "概念")

        run_script(
            "rebuild_index.py",
            self.vault,
            "--write",
            "--json",
            expected=2,
        )
        self.assertEqual(
            index_path.read_text(encoding="utf-8"),
            "# 用户自己的索引\n",
        )
        result = json.loads(
            run_script(
                "rebuild_index.py",
                self.vault,
                "--write",
                "--adopt",
                "--json",
            ).stdout
        )
        self.assertEqual(result["status"], "updated")
        self.assertIn("<!-- OWM:INDEX:START -->", index_path.read_text(encoding="utf-8"))

    def test_full_ingest_cycle(self):
        source = self.make_source(
            "00-Inbox/Clippings/示例Wiki.md",
            "# LLM Wiki\n\n知识应该持续积累。\n",
        )
        original = source.read_bytes()
        first_scan = self.scan()
        item = next(
            entry
            for entry in first_scan["items"]
            if entry["path"] == "00-Inbox/Clippings/示例Wiki.md"
        )
        self.assertEqual(item["status"], "new")

        summary = self.make_wiki_page(
            "Sources/示例Wiki.md",
            "示例 LLM Wiki",
            "持续构建由 AI 维护的 Wiki",
            source,
        )
        concept = self.make_wiki_page(
            "Concepts/LLM Wiki.md",
            "LLM Wiki",
            "由 AI 增量维护的持久知识层",
        )
        topic = self.make_wiki_page(
            "Topics/知识积累.md",
            "知识如何持续积累",
            "从原始资料编译为持久 Wiki",
        )
        arguments = [
            self.vault,
            "--source",
            source.relative_to(self.vault).as_posix(),
            "--summary",
            summary.relative_to(self.vault).as_posix(),
            "--wiki-page",
            concept.relative_to(self.vault).as_posix(),
            "--wiki-page",
            topic.relative_to(self.vault).as_posix(),
            "--expected-hash",
            item["hash"],
            "--json",
        ]
        dry_run = json.loads(
            run_script("record_ingest.py", *arguments, "--dry-run").stdout
        )
        self.assertEqual(dry_run["status"], "dry-run")
        committed = json.loads(run_script("record_ingest.py", *arguments).stdout)
        self.assertEqual(committed["status"], "processed")

        preview = json.loads(
            run_script("rebuild_index.py", self.vault, "--json").stdout
        )
        self.assertTrue(preview["changed"])
        run_script("rebuild_index.py", self.vault, "--write", "--json")
        final_scan = self.scan()
        self.assertEqual(final_scan["counts"]["unchanged"], 1)
        self.assertEqual(source.read_bytes(), original)

        index = (self.vault / "20-Wiki" / "index.md").read_text(encoding="utf-8")
        self.assertIn("[[Sources/示例Wiki|示例 LLM Wiki]]", index)
        self.assertIn("[[Concepts/LLM Wiki|LLM Wiki]]", index)
        self.assertIn("[[Topics/知识积累|知识如何持续积累]]", index)


if __name__ == "__main__":
    unittest.main()
