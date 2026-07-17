import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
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


class Phase5Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vault = self.root / "Vault"
        self.vault.mkdir()
        run_script("init_vault.py", self.vault, "--json")

    def make_v1(self):
        config = self.vault / "90-Wiki-Manager/config.yaml"
        config.write_text(
            config.read_text(encoding="utf-8").replace("schema_version: 2", "schema_version: 1", 1),
            encoding="utf-8",
        )
        for relative in (
            "90-Wiki-Manager/version.json",
            "90-Wiki-Manager/State/migrations.jsonl",
            "90-Wiki-Manager/Rules/migration.md",
        ):
            path = self.vault / relative
            if path.exists():
                path.unlink()

    def test_new_vault_has_versioned_schema_and_rule_manifest(self):
        config = (self.vault / "90-Wiki-Manager/config.yaml").read_text(encoding="utf-8")
        self.assertIn("schema_version: 2", config)
        version = json.loads((self.vault / "90-Wiki-Manager/version.json").read_text(encoding="utf-8"))
        self.assertEqual(version["schema_version"], 2)
        self.assertEqual(version["manager_version"], "1.4.0")
        self.assertIn("migration.md", version["rule_hashes"])
        self.assertTrue((self.vault / "90-Wiki-Manager/State/migrations.jsonl").is_file())
        report = json.loads(run_script("check_upgrade.py", self.vault, "--json").stdout)
        self.assertEqual(report["status"], "current")
        self.assertEqual(report["local_rule_changes"], [])

    def test_upgrade_check_detects_legacy_managed_vault_without_writes(self):
        self.make_v1()
        before = digest(self.vault / "90-Wiki-Manager/config.yaml")
        report = json.loads(run_script("check_upgrade.py", self.vault, "--json", expected=1).stdout)
        self.assertEqual(report["status"], "upgrade-available")
        self.assertEqual(report["from_schema"], 1)
        self.assertEqual(report["to_schema"], 2)
        self.assertEqual(digest(self.vault / "90-Wiki-Manager/config.yaml"), before)

    def test_migration_preview_is_read_only_then_write_creates_backup(self):
        self.make_v1()
        config = self.vault / "90-Wiki-Manager/config.yaml"
        before = config.read_bytes()
        backup = self.root / "migration.zip"
        preview = json.loads(
            run_script("migrate_vault.py", self.vault, "--backup", backup, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(config.read_bytes(), before)
        self.assertFalse(backup.exists())

        result = json.loads(
            run_script("migrate_vault.py", self.vault, "--backup", backup, "--write", "--json").stdout
        )
        self.assertEqual(result["status"], "migrated")
        self.assertTrue(backup.is_file())
        self.assertIn("schema_version: 2", config.read_text(encoding="utf-8"))
        migrations = (self.vault / "90-Wiki-Manager/State/migrations.jsonl").read_text(encoding="utf-8")
        self.assertIn('"from_schema": 1', migrations)
        current = json.loads(run_script("check_upgrade.py", self.vault, "--json").stdout)
        self.assertEqual(current["status"], "current")

    def test_rule_drift_is_reported_without_overwriting_local_rule(self):
        rule = self.vault / "90-Wiki-Manager/Rules/query.md"
        rule.write_text(rule.read_text(encoding="utf-8") + "\n本地自定义规则。\n", encoding="utf-8")
        before = rule.read_bytes()
        report = json.loads(run_script("check_upgrade.py", self.vault, "--json", expected=1).stdout)
        self.assertEqual(report["status"], "local-changes")
        self.assertIn("query.md", report["local_rule_changes"])
        self.assertEqual(rule.read_bytes(), before)

    def test_lint_reports_version_and_rule_drift(self):
        version = self.vault / "90-Wiki-Manager/version.json"
        version.unlink()
        report = json.loads(run_script("lint_wiki.py", self.vault, "--json", expected=1).stdout)
        self.assertIn("version-missing", {item["code"] for item in report["issues"]})

    def test_managed_backup_preview_and_archive_manifest(self):
        raw = self.vault / "10-Sources/原始资料.md"
        raw.write_text("不要放入管理备份", encoding="utf-8")
        backup = self.root / "managed.zip"
        preview = json.loads(
            run_script("backup_vault.py", self.vault, "--scope", "managed", "--output", backup, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(backup.exists())
        result = json.loads(
            run_script("backup_vault.py", self.vault, "--scope", "managed", "--output", backup, "--write", "--json").stdout
        )
        self.assertEqual(result["status"], "created")
        with zipfile.ZipFile(backup) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("OWM-BACKUP-MANIFEST.json"))
        self.assertIn("90-Wiki-Manager/config.yaml", names)
        self.assertIn("20-Wiki/index.md", names)
        self.assertNotIn("10-Sources/原始资料.md", names)
        self.assertEqual(manifest["scope"], "managed")
        self.assertGreater(len(manifest["files"]), 5)

    def test_restore_is_preview_first_and_does_not_delete_extra_files(self):
        backup = self.root / "managed.zip"
        run_script("backup_vault.py", self.vault, "--output", backup, "--write", "--json")
        readme = self.vault / "90-Wiki-Manager/README.md"
        original = readme.read_bytes()
        readme.write_text("损坏内容", encoding="utf-8")
        extra = self.vault / "90-Wiki-Manager/State/extra.txt"
        extra.write_text("保留", encoding="utf-8")
        preview = json.loads(
            run_script("restore_backup.py", self.vault, backup, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(readme.read_text(encoding="utf-8"), "损坏内容")
        result = json.loads(
            run_script("restore_backup.py", self.vault, backup, "--write", "--json").stdout
        )
        self.assertEqual(result["status"], "restored")
        self.assertEqual(readme.read_bytes(), original)
        self.assertTrue(extra.is_file())

    def test_restore_rejects_tampered_archive_before_writing(self):
        backup = self.root / "managed.zip"
        run_script("backup_vault.py", self.vault, "--output", backup, "--write", "--json")
        tampered = self.root / "tampered.zip"
        with zipfile.ZipFile(backup) as source, zipfile.ZipFile(tampered, "w") as target:
            for name in source.namelist():
                data = source.read(name)
                if name == "90-Wiki-Manager/README.md":
                    data = b"tampered"
                target.writestr(name, data)
        readme = self.vault / "90-Wiki-Manager/README.md"
        before = readme.read_bytes()
        run_script("restore_backup.py", self.vault, tampered, "--write", "--json", expected=2)
        self.assertEqual(readme.read_bytes(), before)

    def test_repair_preview_then_restores_only_deterministic_files(self):
        raw = self.vault / "10-Sources/原始资料.md"
        raw.write_text("原文不能改变", encoding="utf-8")
        raw_before = raw.read_bytes()
        readme = self.vault / "90-Wiki-Manager/README.md"
        index = self.vault / "20-Wiki/index.md"
        readme.unlink()
        index.unlink()
        backup = self.root / "repair.zip"
        preview = json.loads(
            run_script("repair_vault.py", self.vault, "--backup", backup, "--json").stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertFalse(readme.exists())
        self.assertFalse(index.exists())
        self.assertFalse(backup.exists())
        result = json.loads(
            run_script("repair_vault.py", self.vault, "--backup", backup, "--write", "--json").stdout
        )
        self.assertEqual(result["status"], "repaired")
        self.assertTrue(readme.is_file())
        self.assertTrue(index.is_file())
        self.assertTrue(backup.is_file())
        self.assertEqual(raw.read_bytes(), raw_before)

    def test_repair_does_not_overwrite_modified_rule(self):
        rule = self.vault / "90-Wiki-Manager/Rules/query.md"
        rule.write_text("用户规则", encoding="utf-8")
        before = rule.read_bytes()
        result = json.loads(run_script("repair_vault.py", self.vault, "--json").stdout)
        self.assertNotIn("90-Wiki-Manager/Rules/query.md", result["create"])
        self.assertEqual(rule.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
