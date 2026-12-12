import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import v9_evgo_refresh as evgo
import stage_v9_collection as stage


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

    def test_stage_uses_latest_compatible_archive(self):
        old = payload("2026-12-10T00:00:00Z", [{"id": "25"}])
        generations = {
            2: payload("2026-12-11T04:48:08Z", [{"id": "26", "tariffId": "2", "priceMAD": 0}]),
            1: payload("2026-12-11T02:48:08Z", [{"id": "25"}, {"id": "27"}]),
        }

        def verified_files(data, source, artifact):
            generation = generations[artifact["id"]]
            status = {"source_host": "cp.evgo.ma", "generated_at": generation["generated_at"]}
            return {"created_at": "2026-12-11T10:00:00Z"}, {
                evgo.REL: json.dumps(generation).encode(),
                "reports/morocco/evgo/latest-status-overlay.json": json.dumps(status).encode(),
            }

        archives = [
            {"id": ident, "workflow_run": {"id": ident, "head_sha": "a" * 40}}
            for ident in (2, 1)
        ]
        with tempfile.TemporaryDirectory() as work, patch.object(stage, "verified_files", verified_files):
            out = Path(work) / "staged"
            receipt = stage.stage_available(archives, evgo.SOURCE, out, fetch=lambda _: b"zip",
                                            evgo_baseline=old)
            self.assertEqual(receipt["artifactId"], 1)
            self.assertEqual(receipt["rejectedNewerArchives"], [{"artifactId": 2, "reason": "ValueError"}])
            self.assertEqual(json.loads((out / evgo.REL).read_bytes()), generations[1])

    def test_reference_cannot_silently_become_free(self):
        with self.assertRaisesRegex(ValueError, "must not be relabelled"):
            evgo.coverage(payload("2026-12-11T04:48:08Z", [{"id":"25","tariffId":"2","isFree":True,"priceMAD":0}]))


if __name__ == "__main__":
    unittest.main()
