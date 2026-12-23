import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stage_v9_collection as stage


SOURCE = "FR:freshmile_official"
NAME = "tcc-v9-collection-FR_freshmile_official"
HEAD = "a" * 40


def art(ident):
    return {"id": ident, "created_at": "2026-12-23T12:00:00Z", "name": NAME,
            "expired": False, "size_in_bytes": 100, "digest": "sha256:" + "b" * 64,
            "workflow_run": {"id": ident, "head_branch": "main", "head_sha": HEAD,
                             "repository_id": 1, "head_repository_id": 1}}


def meta(ident):
    return {"id": ident, "status": "completed", "path": stage.WORKFLOW,
            "head_branch": "main", "head_sha": HEAD, "event": "schedule",
            "repository": {"id": 1}}


def page(total, items):
    return {"total_count": total, "artifacts": items}


class RetryArtifactListing(unittest.TestCase):
    def invoke(self, responses):
        with patch.object(stage, "api", side_effect=responses) as api, patch.object(stage.time, "sleep") as sleep:
            found = next(stage.latest_candidates(SOURCE), None)
            return found, api.call_count, sleep.call_count, api.call_args_list

    def test_incomplete_listing_restarts(self):
        found, calls, sleeps, args = self.invoke([page(1, []), page(1, [art(1)]), meta(1)])
        self.assertEqual(found["id"], 1)
        self.assertEqual((calls, sleeps), (3, 1))
        self.assertEqual(args[0], args[1])

    def test_partial_pages_are_never_mixed(self):
        initial = [art(i) for i in range(1, 101)]
        final = [art(200)]
        found, calls, sleeps, args = self.invoke([page(101, initial), page(101, []), page(1, final), meta(200)])
        self.assertEqual(found["id"], 200)
        self.assertEqual((calls, sleeps), (4, 1))
        self.assertEqual(args[0], args[2])

    def test_duplicate_and_count_drift(self):
        initial = [art(i) for i in range(1,101)]
        for next_page in [page(101, [art(100)]), page(102, [art(101), art(102)])]:
            with self.subTest(next_page=next_page):
                found, _, sleeps, _ = self.invoke([page(101, initial), next_page, page(1,[art(999)]), meta(999)])
                self.assertEqual(found["id"],999)
                self.assertEqual(sleeps,1)

    def test_malformed_json_or_fields(self):
        found, calls, sleeps, _ = self.invoke([json.JSONDecodeError("bad","",0), {"artifacts":[]}, page(1,[art(7)]), meta(7)])
        self.assertEqual(found["id"],7)
        self.assertEqual((calls,sleeps),(4,2))

    def test_persistent_malformed_stops(self):
        with patch.object(stage,"api",return_value=page(1,[])) as api, patch.object(stage.time,"sleep") as sleep:
            with self.assertRaises(stage.IncompleteArtifactListing):
                stage.latest_candidates(SOURCE)
            self.assertEqual((api.call_count,sleep.call_count),(3,2))

    def test_http_errors_never_retry(self):
        for code in (401,403,429,500):
            with self.subTest(code=code), patch.object(stage,"api",side_effect=urllib.error.HTTPError("https://api.github.com",code,"",{},None)) as api, patch.object(stage.time,"sleep") as sleep:
                with self.assertRaises(urllib.error.HTTPError):
                    stage.latest_candidates(SOURCE)
                self.assertEqual(api.call_count,1)
                sleep.assert_not_called()

    def test_bounds_and_run_guard_are_not_retried(self):
        with patch.object(stage,"api",return_value=page(2001,[])) as api, patch.object(stage.time,"sleep") as sleep:
            with self.assertRaisesRegex(ValueError,"safety bound"):
                stage.latest_candidates(SOURCE)
            self.assertEqual(api.call_count,1)
            sleep.assert_not_called()
        wrong = meta(1)
        wrong["head_branch"] = "other"
        found,calls,sleeps,_ = self.invoke([page(1,[art(1)]),wrong])
        self.assertIsNone(found)
        self.assertEqual((calls,sleeps),(2,0))

    def test_empty_complete_list_is_not_retried(self):
        found,calls,sleeps,_ = self.invoke([page(0,[])])
        self.assertIsNone(found)
        self.assertEqual((calls,sleeps),(1,0))


if __name__ == "__main__":
    unittest.main()
