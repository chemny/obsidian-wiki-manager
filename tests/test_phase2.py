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


class Phase2Tests(unittest.TestCase):
    def make_vault(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def test_inspect_empty_directory(self):
        vault = self.make_vault()
        result = run_script("inspect_vault.py", vault, "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["mode"], "new")
        self.assertFalse(report["has_obsidian_config"])
        self.assertEqual(report["top_level"], [])

    def test_dry_run_does_not_write(self):
        vault = self.make_vault()
        result = run_script("init_vault.py", vault, "--dry-run", "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "dry-run")
        self.assertGreater(len(report["actions"]), 0)
        self.assertEqual(list(vault.iterdir()), [])

    def test_initialize_blank_vault_and_validate(self):
        vault = self.make_vault()
        result = run_script("init_vault.py", vault, "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "initialized")

        expected = [
            "AGENTS.md",
            "CLAUDE.md",
            "00-Inbox/Clippings",
            "10-Sources",
            "20-Wiki/Sources",
            "20-Wiki/Concepts",
            "20-Wiki/Topics",
            "20-Wiki/index.md",
            "30-Context/Profile.md",
            "90-Wiki-Manager/config.yaml",
            "90-Wiki-Manager/Rules/architecture.md",
            "90-Wiki-Manager/State/sources.jsonl",
            "90-Wiki-Manager/State/operations.md",
            "90-Wiki-Manager/Templates/concept.md",
        ]
        for relative in expected:
            self.assertTrue((vault / relative).exists(), relative)

        validation = run_script("validate_structure.py", vault, "--json")
        self.assertTrue(json.loads(validation.stdout)["valid"])

    def test_repeated_initialization_is_idempotent(self):
        vault = self.make_vault()
        run_script("init_vault.py", vault, "--json")
        result = run_script("init_vault.py", vault, "--json")
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "unchanged")
        self.assertEqual(report["actions"], [])
        self.assertEqual(report["conflicts"], [])

    def test_existing_vault_is_mapped_without_moving_sources(self):
        vault = self.make_vault()
        (vault / ".obsidian").mkdir()
        (vault / "Clippings").mkdir()
        (vault / "资料库").mkdir()
        (vault / "Wiki").mkdir()
        source = vault / "资料库" / "原始笔记.md"
        source.write_text("用户原始资料\n", encoding="utf-8")

        inspection = json.loads(
            run_script("inspect_vault.py", vault, "--json").stdout
        )
        self.assertEqual(inspection["mode"], "existing")
        self.assertIn("Clippings", inspection["candidates"]["clippings"])
        self.assertIn("资料库", inspection["candidates"]["sources"])
        self.assertIn("Wiki", inspection["candidates"]["wiki"])

        run_script("init_vault.py", vault, "--json")
        config = (vault / "90-Wiki-Manager" / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("clippings: Clippings", config)
        self.assertIn("- 资料库", config)
        self.assertIn("wiki: Wiki", config)
        self.assertEqual(source.read_text(encoding="utf-8"), "用户原始资料\n")
        self.assertFalse((vault / "20-Wiki").exists())

    def test_wiki_subdirectory_is_not_mapped_as_raw_source(self):
        vault = self.make_vault()
        (vault / "资料库").mkdir()
        (vault / "Wiki" / "Sources").mkdir(parents=True)

        run_script("init_vault.py", vault, "--json")
        config = (vault / "90-Wiki-Manager" / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("- 资料库", config)
        self.assertNotIn("- Wiki/Sources", config)

    def test_nested_custom_paths_are_created(self):
        vault = self.make_vault()
        run_script(
            "init_vault.py",
            vault,
            "--inbox",
            "输入/Inbox",
            "--clippings",
            "输入/Inbox/Clippings",
            "--source",
            "资料/长期",
            "--wiki",
            "知识/Wiki",
            "--context",
            "个人/Context",
            "--json",
        )
        self.assertTrue((vault / "输入" / "Inbox" / "Clippings").is_dir())
        self.assertTrue((vault / "资料" / "长期").is_dir())
        self.assertTrue((vault / "知识" / "Wiki" / "index.md").is_file())
        self.assertTrue((vault / "个人" / "Context" / "Profile.md").is_file())
        validation = run_script("validate_structure.py", vault, "--json")
        self.assertTrue(json.loads(validation.stdout)["valid"])

    def test_writable_wiki_cannot_overlap_read_only_sources(self):
        vault = self.make_vault()
        run_script(
            "init_vault.py",
            vault,
            "--source",
            "Knowledge",
            "--wiki",
            "Knowledge/Wiki",
            "--json",
            expected=2,
        )
        self.assertEqual(list(vault.iterdir()), [])

    def test_symlink_cannot_escape_vault(self):
        vault = self.make_vault()
        outside_directory = tempfile.TemporaryDirectory()
        self.addCleanup(outside_directory.cleanup)
        outside = Path(outside_directory.name)
        try:
            (vault / "Linked").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("当前系统不支持测试目录符号链接")

        run_script(
            "init_vault.py",
            vault,
            "--inbox",
            "Linked/Inbox",
            "--json",
            expected=2,
        )
        self.assertFalse((outside / "Inbox").exists())

    def test_conflicting_adapter_aborts_before_writing(self):
        vault = self.make_vault()
        original = "用户自己的规则\n"
        (vault / "AGENTS.md").write_text(original, encoding="utf-8")

        dry_run = json.loads(
            run_script("init_vault.py", vault, "--dry-run", "--json").stdout
        )
        self.assertTrue(dry_run["conflicts"])

        run_script("init_vault.py", vault, "--json", expected=2)
        self.assertEqual((vault / "AGENTS.md").read_text(encoding="utf-8"), original)
        self.assertEqual(
            sorted(item.name for item in vault.iterdir()),
            ["AGENTS.md"],
        )

    def test_path_traversal_is_rejected(self):
        vault = self.make_vault()
        outside = vault.parent / "outside-inbox"
        run_script(
            "init_vault.py",
            vault,
            "--inbox",
            "../outside-inbox",
            "--json",
            expected=2,
        )
        self.assertFalse(outside.exists())
        self.assertEqual(list(vault.iterdir()), [])

    def test_new_mode_rejects_nonempty_directory(self):
        vault = self.make_vault()
        (vault / "existing.md").write_text("existing", encoding="utf-8")
        run_script(
            "init_vault.py",
            vault,
            "--mode",
            "new",
            "--json",
            expected=2,
        )
        self.assertEqual(
            (vault / "existing.md").read_text(encoding="utf-8"),
            "existing",
        )

    def test_validation_reports_missing_required_file(self):
        vault = self.make_vault()
        run_script("init_vault.py", vault, "--json")
        (vault / "20-Wiki" / "index.md").unlink()
        result = run_script(
            "validate_structure.py", vault, "--json", expected=1
        )
        report = json.loads(result.stdout)
        self.assertFalse(report["valid"])
        self.assertIn("20-Wiki/index.md", report["missing"])


if __name__ == "__main__":
    unittest.main()
