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


class Phase7QueueTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.vault = Path(temporary.name)
        run_script("init_vault.py", self.vault, "--json")
        self.source = self.vault / "00-Inbox/语音记录.md"
        self.source.write_text("# 临时语音\n", encoding="utf-8")

    def test_init_creates_empty_triage_state(self):
        triage = self.vault / "90-Wiki-Manager/State/triage.jsonl"
        self.assertTrue(triage.is_file())
        self.assertEqual(triage.read_text(encoding="utf-8"), "")

    def test_triage_is_preview_first_and_reversible_to_pending(self):
        triage = self.vault / "90-Wiki-Manager/State/triage.jsonl"
        preview = json.loads(
            run_script(
                "triage_sources.py", self.vault, "--source", "00-Inbox/语音记录.md",
                "--set", "deferred", "--json",
            ).stdout
        )
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(triage.read_text(encoding="utf-8"), "")

        run_script(
            "triage_sources.py", self.vault, "--source", "00-Inbox/语音记录.md",
            "--set", "deferred", "--write", "--json",
        )
        scan = json.loads(run_script("scan_changes.py", self.vault, "--json").stdout)
        self.assertEqual(scan["queue_counts"]["deferred"], 1)
        self.assertEqual(scan["queue_counts"]["pending"], 0)

        run_script(
            "triage_sources.py", self.vault, "--source", "00-Inbox/语音记录.md",
            "--set", "pending", "--write", "--json",
        )
        self.assertEqual(triage.read_text(encoding="utf-8"), "")

    def test_changed_deferred_source_returns_to_pending(self):
        run_script(
            "triage_sources.py", self.vault, "--source", "00-Inbox/语音记录.md",
            "--set", "deferred", "--write", "--json",
        )
        self.source.write_text("# 临时语音\n\n新增内容\n", encoding="utf-8")
        scan = json.loads(run_script("scan_changes.py", self.vault, "--json").stdout)
        self.assertEqual(scan["queue_counts"]["pending"], 1)
        self.assertEqual(scan["stale_decisions"], ["00-Inbox/语音记录.md"])

    def test_beginner_status_reports_queue_wiki_and_health(self):
        run_script(
            "triage_sources.py", self.vault, "--source", "00-Inbox/语音记录.md",
            "--set", "deferred", "--write", "--json",
        )
        report = json.loads(run_script("wiki_status.py", self.vault, "--json").stdout)
        self.assertEqual(report["queue"]["deferred"], 1)
        self.assertEqual(report["queue"]["processed"], 0)
        self.assertEqual(report["wiki"]["source_summaries"], 0)
        self.assertEqual(report["health"], {"managed": "clean", "system": "clean"})

    def test_system_lint_reports_missing_triage_state(self):
        (self.vault / "90-Wiki-Manager/State/triage.jsonl").unlink()
        report = json.loads(
            run_script(
                "lint_wiki.py", self.vault, "--scope", "system", "--json", expected=1
            ).stdout
        )
        self.assertIn("triage-state-missing", {item["code"] for item in report["issues"]})


if __name__ == "__main__":
    unittest.main()
