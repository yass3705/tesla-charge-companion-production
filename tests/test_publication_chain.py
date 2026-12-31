import json, re, sys, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import publication_chain as chain

NOW = datetime(2027, 1, 5, 12, tzinfo=timezone.utc)
CONFIG = json.loads(chain.CONFIG.read_text())["publications"]


def run(hours, conclusion="success", event="schedule", title="one", actor=1, status="completed", branch="main", minutes=2):
    start = NOW - timedelta(hours=hours)
    form = "%Y-%m-%dT%H:%M:%SZ"
    return {"created_at": start.strftime(form), "updated_at": (start + timedelta(minutes=minutes)).strftime(form), "event": event,
            "status": status, "conclusion": conclusion, "display_title": title, "actor": {"id": actor}, "head_branch": branch}


class Due(unittest.TestCase):
    def due(self, own, readings, **more):
        return chain.is_due({"after": [{"workflow": "w", **more.pop("source", {})}], **more}, own, {"w": readings}, NOW)

    def test_only_a_reading_finished_since_the_last_publication(self):
        self.assertTrue(self.due([run(5)], [run(2)]))
        self.assertTrue(self.due([], [run(2)]))
        self.assertFalse(self.due([run(1)], [run(2)]))
        self.assertFalse(self.due([run(5)], []))
        # The publication started while the reading was still running: it cannot have seen it.
        self.assertTrue(self.due([run(1.9)], [run(2, minutes=30)]))

    def test_a_partial_reading_counts_but_not_a_cancelled_or_foreign_one(self):
        self.assertTrue(self.due([run(5)], [run(2, "failure")]))
        for other in (run(2, "cancelled"), run(2, None, status="in_progress"), run(2, event="pull_request"), run(2, branch="b")):
            self.assertFalse(self.due([run(5)], [other]))

    def test_titles(self):
        self.assertFalse(self.due([run(5)], [run(2, title="other")], source={"titles": ["one"]}))
        self.assertTrue(self.due([run(5)], [run(2, title="V9 daily 17 4 * * *")], source={"titles": ["V9 daily 17 4 * * *"]}))
        self.assertTrue(self.due([run(5)], [run(2, title="V9 daily 17 4 * * *")], source={"titles": ["V9 daily *"]}))
        self.assertFalse(self.due([run(5)], [run(2, title="V9 REVE bounded stream")], source={"titles": ["V9 daily *"]}))

    def test_never_beside_itself_nor_too_often(self):
        self.assertFalse(self.due([run(0.1, None, status="in_progress")], [run(2)]))
        self.assertFalse(self.due([run(3)], [run(2)], gapHours=4))
        self.assertTrue(self.due([run(5)], [run(2)], gapHours=4))

    def test_a_failure_waits_and_a_cancelled_one_is_done_again(self):
        self.assertFalse(self.due([run(5), run(1, "failure")], [run(2)]))
        self.assertTrue(self.due([run(5), run(3.5, "failure")], [run(4)]))
        self.assertTrue(self.due([run(5), run(1, "cancelled")], [run(2)]))

    def test_a_trial_by_hand_is_not_a_publication(self):
        self.assertTrue(self.due([run(5), run(1, event="workflow_dispatch", actor=7)], [run(2)]))
        self.assertFalse(self.due([run(5), run(1, event="workflow_dispatch", actor=chain.BOT)], [run(2)]))

    def test_the_page_goes_first(self):
        hand = dict(event="workflow_dispatch")
        self.assertFalse(chain.page_change([], [], NOW))
        self.assertTrue(chain.page_change([run(0.1, None, status="in_progress", **hand)], [], NOW))
        self.assertTrue(chain.page_change([run(0.5, **hand)], [], NOW))
        self.assertTrue(chain.page_change([run(0.5, **hand)], [run(0.1, None, status="queued", **hand)], NOW))
        self.assertFalse(chain.page_change([run(0.5, **hand)], [run(0.2, **hand)], NOW))
        self.assertFalse(chain.page_change([run(2, **hand)], [], NOW))
        self.assertFalse(chain.page_change([run(0.5, event="pull_request")], [], NOW))


class Passes(unittest.TestCase):
    def go(self, results=None, page=(), idle=True):
        started = []
        names = [{"workflow": n, "after": [{"workflow": "w"}]} for n in ("a.yml", "b.yml", "c.yml")]

        def runs_of(repo, workflow, since, query=""):
            if repo == chain.LAB:
                return [run(2)]
            return list(page) if workflow in chain.PAGE else []

        def publish(p):
            started.append(p["workflow"])
            return (results or {}).get(p["workflow"], "success")

        real = datetime
        clock = mock.Mock(wraps=real)
        clock.now.return_value = NOW
        with mock.patch.multiple(chain, runs_of=runs_of, publish=publish, settle=lambda *a: idle, datetime=clock,
                                 CONFIG=mock.Mock(read_text=lambda: json.dumps({"publications": names}))), \
                mock.patch.object(chain.time, "sleep"), mock.patch.object(sys, "argv", ["x", "--start"]):
            chain.main()
        return started

    def test_one_after_the_other_even_after_a_failure(self):
        self.assertEqual(self.go({"a.yml": "failure"}), ["a.yml", "b.yml", "c.yml"])

    def test_nothing_while_the_page_moves_or_others_publish(self):
        self.assertEqual(self.go(page=[run(0.1, None, status="in_progress", event="workflow_dispatch")]), [])
        self.assertEqual(self.go(idle=False), [])


class Wiring(unittest.TestCase):
    def workflow(self, name):
        return yaml.safe_load((ROOT / ".github/workflows" / name).read_text())

    def test_every_publication_accepts_this_start_and_shares_the_lock(self):
        for p in CONFIG:
            w, asked = self.workflow(p["workflow"]), p.get("input", "publish")
            self.assertEqual(w[True]["workflow_dispatch"]["inputs"][asked]["type"], "boolean", p["workflow"])
            others = [n for n, i in w[True]["workflow_dispatch"]["inputs"].items() if i.get("required") and "default" not in i]
            self.assertEqual(others, [], p["workflow"])
            jobs = [j for j in w["jobs"].values() if (j.get("concurrency") or {}).get("group") == "v9-public-data-publication"]
            self.assertEqual(len(jobs), 1, p["workflow"])
            self.assertTrue(re.search(rf"\|\| (github.event_name == 'workflow_run' \|\| )?inputs\.{asked} == true", jobs[0]["if"]), p["workflow"])

    def test_no_double_and_known_input(self):
        self.assertEqual(len({p["workflow"] for p in CONFIG}), len(CONFIG))
        for p in CONFIG:
            self.assertLessEqual(set(p), {"workflow", "after", "gapHours", "input"})
            self.assertTrue(p["after"])
        # The full rebuild asked this way must never put the page online.
        rebuild = next(p for p in CONFIG if p["workflow"].startswith("deploy-"))
        self.assertEqual(rebuild["input"], "refresh_data")

    def test_the_wait_is_checked_before_the_next_pass(self):
        jobs = self.workflow("publication-chain.yml")["jobs"]
        self.assertEqual(jobs["wait"]["environment"], "reve-spain-delta-wait")
        self.assertIn(">= 600", jobs["wait"]["steps"][0]["run"])
        self.assertIn("needs.wait.result == 'success'", jobs["next"]["if"])


if __name__ == "__main__":
    unittest.main()
