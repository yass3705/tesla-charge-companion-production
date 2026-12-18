import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import qualify_v9_france_refresh as q


class QualifyTests(unittest.TestCase):
    def test_identity_states(self):
        for old, new, expected in [
            ({"A"}, {"A"}, "same_station"), ({"A"}, {"B"}, "relocated_unique"),
            (set(), {"A"}, "new_unique"), (set(), set(), "still_unmatched"),
            ({"A"}, set(), "lost_unique"), ({"A"}, {"A", "B"}, "ambiguous"),
        ]:
            with self.subTest(expected):
                self.assertEqual(q.transition(old, new), expected)

    @patch.object(q, "source_report", side_effect=[OSError(), {"state": "checked"}])
    @patch.object(q, "national")
    def test_one_platform_does_not_block_the_other(self, national, _source_report):
        manifest = {"allSha256": "hash", "sourceRetrievedAt": "2026-12-10T12:00:00Z",
                    "stationCount": 1, "pdcCount": 2}
        national.return_value = manifest, {}
        receipt = {**manifest, "publication": False, "source": "FR:irve_national"}
        proof = q.qualify(receipt, Path("old"), Path("new"), Path("datalab"))
        self.assertEqual(proof["platforms"]["electra"]["state"], "verification_failed")
        self.assertEqual(proof["platforms"]["electroverse"]["state"], "checked")
        self.assertTrue(proof["servedNationalUnchanged"])
        with self.assertRaisesRegex(ValueError, "does not match"):
            q.qualify({**receipt, "allSha256": "wrong"}, Path("old"), Path("new"), Path("datalab"))


class ReviewedTransitions(unittest.TestCase):
    def test_station_and_sibling_collision_guards(self):
        import json
        a = ["A", "name", "street", 49, 0, "operator", 2, [], [["ac", "T2", "AC", 22, 2, [], ["X", "Y"]]]]
        b = ["B", *a[1:]]
        def digest(row):
            return q.sha(json.dumps(row, separators=(",", ":")).encode())
        old = {"X": {"A"}, "Y": {"A"}}
        new = {"X": {"B"}, "Y": {"B"}}
        with patch.object(q, "RENUMBERED", {"A": ("B", 2, digest(a), digest(b))}):
            self.assertEqual(len(q.verified_moves({"A": a}, {"B": b}, old, new)), 2)
            for idx in range(1, 9):
                changed = b.copy()
                changed[idx] = None
                self.assertFalse(q.verified_moves({"A": a}, {"B": changed}, old, new))
            self.assertFalse(q.verified_moves({"A": a}, {"B": b}, old, dict(new, Y={"B", "C"})))


if __name__ == "__main__":
    unittest.main()
