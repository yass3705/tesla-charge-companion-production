import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from reve_spain_delta_timer import (BOT, ENV, OWNER, PATH, REPO, check_admission, check_environment, check_rearm)


def run(id_, actor, status="completed", conclusion="success"):
    return {"id": id_, "workflow_id": 100, "path": PATH, "event": "workflow_dispatch",
            "head_branch": "main", "run_attempt": 1, "head_repository": {"full_name": REPO},
            "run_number": id_, "actor": {"login": actor}, "status": status, "conclusion": conclusion,
            "updated_at": "1970-01-01T00:00:00Z"}


class TimerTests(unittest.TestCase):
    def setUp(self):
        self.parent = run(10, OWNER)
        self.child = run(11, BOT, "in_progress", None)
        self.jobs = [{"name": "Re-arm exact successor", "conclusion": "success"}]
        self.refresh = [{"name": name, "conclusion": outcome} for name, outcome in (
            ("admit", "success"), ("Native GitHub timer (15 minutes)", "success"),
            ("refresh / delta", "success"), ("refresh / publish", "skipped"))]

    def test_seed_and_exact_bot_successor(self):
        check_admission(self.parent, [self.parent], 0, 100, [], 0)
        check_admission(self.child, [self.child, self.parent], 10, 100, self.jobs, 901)
        check_rearm(self.child, [self.child, self.parent], 1, 901, self.refresh)

    def test_missing_or_misconfigured_native_environment_fails_closed(self):
        for config in ({}, {"name": ENV}, {"name": ENV, "protection_rules": [
                {"type": "wait_timer", "wait_timer": 0}]}):
            with self.assertRaises(ValueError):
                check_environment(config)
        check_environment({"name": ENV, "protection_rules": [{"type": "wait_timer", "wait_timer": 15}]})
        with self.assertRaises(ValueError):
            check_rearm(self.child, [self.child], 1, 900, self.refresh)

    def test_existing_waiting_timer_does_not_seed_or_rearm_twice(self):
        parent = {**self.parent, "status": "waiting", "conclusion": None}
        with self.assertRaisesRegex(ValueError, "already waiting"):
            check_admission(self.child, [self.child, parent], 10, 100, self.jobs, 901)
        with self.assertRaisesRegex(ValueError, "Another timer exists"):
            check_rearm(parent, [self.child, parent], 1, 901, self.refresh)

    def test_stale_parent_wrong_actor_and_nonmain_do_not_admit(self):
        cases = ({**self.child, "actor": {"login": OWNER}}, {**self.child, "head_branch": "other"},
                 {**self.child, "run_attempt": 2})
        for case in cases:
            with self.assertRaises(ValueError):
                check_admission(case, [case, self.parent], 10, 100, self.jobs, 901)
        with self.assertRaises(ValueError):
            check_admission(run(12, BOT), [run(12, BOT), self.child, self.parent], 10, 100, self.jobs, 901)
        with self.assertRaises(ValueError):
            check_admission(self.child, [self.child, self.parent], 10, 100, [], 901)

    def test_one_refresh_failure_can_rearm_but_repeated_failure_stops(self):
        failed_jobs = [{**j, "conclusion":"failure"} if j["name"] == "refresh / delta" else j
                       for j in self.refresh]
        check_rearm(self.child, [self.parent, self.child], 1, 901, failed_jobs)
        failed_child = {**self.child, "status":"completed", "conclusion":"failure"}
        grandchild = run(12, BOT, "in_progress", None)
        check_admission(grandchild, [grandchild, failed_child], 11, 100,
                        failed_jobs+self.jobs, 901)
        with self.assertRaisesRegex(ValueError, "Repeated failed"):
            check_rearm(grandchild, [grandchild, failed_child], 1, 901, failed_jobs)
        check_rearm(grandchild, [grandchild, failed_child], 1, 901, self.refresh)
        with self.assertRaises(ValueError):
            check_admission(grandchild, [grandchild, failed_child], 11, 100, self.jobs, 901)
        for missing in ("admit", "Native GitHub timer (15 minutes)", "refresh / publish"):
            with self.assertRaises(ValueError):
                check_rearm(self.child, [self.parent, self.child], 1, 901,
                            [j for j in self.refresh if j["name"] != missing])
        cancelled = [{**j,"conclusion":"cancelled"} if j["name"] == "refresh / delta" else j
                     for j in self.refresh]
        with self.assertRaises(ValueError):
            check_rearm(self.child, [self.parent, self.child], 1, 901, cancelled)

    def test_timer_and_cron_share_exact_writer_and_baseline_compare_and_swap(self):
        source = (ROOT / ".github/workflows/reve-spain-data-delta.yml").read_text()
        timer = (ROOT / ".github/workflows/reve-spain-delta-timer.yml").read_text()
        self.assertIn("uses: ./.github/workflows/reve-spain-data-delta.yml", timer)
        self.assertNotIn("v9-public-data-publication", timer)
        self.assertEqual(source.count("group: v9-public-data-publication"), 1)
        self.assertIn('reve-only "$BASELINE"', source)
        # Run the real publisher against a local Git fixture representing a writer
        # that already advanced v9-public-data. No network or data publication.
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            git = folder / "git"
            git.write_text("#!/bin/bash\ncase \"$3\" in\n"
                           "rev-parse) printf '%040d\\n' 42;;\n"
                           "init|config|ls-remote|fetch|reset) exit 0;;\n"
                           "*) exit 99;;\nesac\n")
            git.chmod(0o755)
            environ = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}",
                       "GITHUB_REPOSITORY": REPO, "GITHUB_REF": "refs/heads/main"}
            result = subprocess.run(
                ["bash", str(ROOT / "scripts/publish_v9_public_data.sh"), str(folder), "reve-only", "a" * 40],
                env=environ, capture_output=True, text=True, check=True,
            )
            self.assertIn("Public data changed before REVE delta publication", result.stdout)


if __name__ == "__main__":
    unittest.main()
