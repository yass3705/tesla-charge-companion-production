import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import v9_evgo_refresh as evgo


def payload(at, points):
    return {"schema_version": 4, "source_host": "cp.evgo.ma", "generated_at": at,
            "stations": [{"locationId": 10, "evses": points}],
            "summary": {"station_count": 1, "evse_count": len(points)}}


class EvgoTests(unittest.TestCase):
    def test_explicit_new_tariff_reference_is_not_free(self):
        old = payload("2026-08-31T21:06:19Z", [{"id": "25", "isFree": True, "priceMAD": 0}])
        new = payload("2026-12-11T04:48:08Z", [{"id": "25", "tariffId": "2", "isFree": False, "priceMAD": None}])
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            baseline = root / "baseline.json"
            baseline.write_text(json.dumps(old))
            candidate = root / "candidate"
            path = candidate / evgo.REL
            path.parent.mkdir(parents=True)
            body = json.dumps(new).encode()
            path.write_bytes(body)
            receipt = {"source": evgo.SOURCE, "sourceRetrievedAt": new["generated_at"],
                       "dataSha256": evgo.sha(body), "publication": False}
            (candidate / "source-receipt.json").write_text(json.dumps(receipt))
            chosen, report = evgo.select(baseline, candidate)
            self.assertEqual(chosen, body)
            self.assertEqual(report["state"], "accepted_preview")
            path.write_text("{}")
            self.assertEqual(evgo.select(baseline, candidate)[1]["state"], "preserved_last_good")

    def test_reference_cannot_silently_become_free(self):
        with self.assertRaisesRegex(ValueError, "must not be relabelled"):
            evgo.coverage(payload("2026-12-11T04:48:08Z", [{"id":"25","tariffId":"2","isFree":True,"priceMAD":0}]))


if __name__ == "__main__":
    unittest.main()
