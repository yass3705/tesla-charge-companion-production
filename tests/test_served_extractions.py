import datetime as dt, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_served_extractions import kind, state

NOW = dt.datetime(2026, 12, 25, 12, tzinfo=dt.timezone.utc)
SOURCE = {"id": "s", "countries": ["GB"], "disposition": "accepted", "served": {"runId": 7, "artifactId": 1}}


def artifact(name, at, branch="main", expired=False):
    return {"name": name, "created_at": at, "expired": expired, "workflow_run": {"head_branch": branch}}


def api(mine, *others, runs=()):
    def call(path):
        if path == "actions/artifacts/1":
            return mine
        if path == "actions/runs/7":
            return {"id": 7, "workflow_id": 9}
        if path.startswith("actions/workflows/9/runs?branch=main&status=success"):
            return {"workflow_runs": [{"id": i} for i in runs]}
        return {"artifacts": [mine, *others]}
    return call


class Served(unittest.TestCase):
    def test_a_newer_extraction_is_due_then_late(self):
        mine, old, new = artifact("a", "2026-12-23T09:00:00Z"), artifact("a", "2026-12-24T09:00:00Z"), artifact("a", "2026-12-24T09:00:00Z")
        self.assertEqual(state(SOURCE, api(mine), NOW)[0], "last_extraction")
        self.assertEqual(state(SOURCE, api(mine, new), NOW)[0], "integration_due")
        self.assertEqual(state(SOURCE, api(mine, old), NOW + dt.timedelta(hours=10))[0], "late")

    def test_other_branches_expired_files_and_other_collections_do_not_count(self):
        others = [artifact("a", "2026-12-24T00:00:00Z", "review/x"), artifact("a", "2026-12-24T00:00:00Z", expired=True), artifact("b", "2026-12-24T00:00:00Z")]
        self.assertEqual(state(SOURCE, api(artifact("a", "2026-12-20T09:00:00Z"), *others), NOW)[0], "last_extraction")

    def test_a_name_with_its_run_is_followed_from_run_to_run(self):
        self.assertEqual(kind("daily-IT-7-1"), kind("daily-IT-8-1"))
        self.assertEqual(state(SOURCE, api(artifact("daily-IT-7-1", "2026-12-20T09:00:00Z"), artifact("daily-IT-8-1", "2026-12-22T09:00:00Z"), runs=[8, 7]), NOW)[0], "late")

    def test_without_a_receipt_nothing_is_called_up_to_date(self):
        self.assertEqual(state({**SOURCE, "served": {"sourceRetrievedAt": "2026-10-04"}}, api({}), NOW), ("no_receipt", "2026-10-04"))
        self.assertEqual(state({**SOURCE, "disposition": "disabled"}, api({}), NOW)[0], "off")

        def refused(path):
            raise ValueError("404")
        self.assertEqual(state(SOURCE, refused, NOW)[0], "receipt_unreadable")


if __name__ == "__main__":
    unittest.main()
