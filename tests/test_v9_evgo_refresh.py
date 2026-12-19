import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import v9_evgo_refresh as evgo
import stage_v9_collection as stage
from source_inventory_drift import compare_inventory


def payload(at, points):
    return {"schema_version": 4, "source_host": "cp.evgo.ma", "generated_at": at,
            "stations": [{"locationId": 10, "latitude": 33.6, "longitude": -7.6,
                          "evses": [{"operational_class": "unknown", **point} for point in points]}],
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

    def test_small_volume_changes_and_same_count_identity_replacement(self):
        old = {str(i): {str(i * 2), str(i * 2 + 1)} for i in range(17)}
        grown = {**old, "22": {"66", "67"}}
        report = compare_inventory(old, grown)
        self.assertEqual(report["decision"], "accept_with_warning")
        self.assertEqual(report["metrics"]["stations"]["delta"], 1)
        self.assertEqual(report["metrics"]["evse"]["delta"], 2)

        one_missing = dict(old)
        del one_missing["3"]
        self.assertEqual(compare_inventory(old, one_missing)["decision"], "accept_with_warning")

        many_replaced = {str(i + 100): points for i, points in enumerate(old.values())}
        result = compare_inventory(old, many_replaced)
        self.assertEqual(result["metrics"]["stations"]["delta"], 0)
        self.assertEqual(result["decision"], "accept_with_warning")
        self.assertEqual(compare_inventory(old, {})["decision"], "preserve_last_good")

    def test_large_verified_change_is_allowed_but_empty_preserves_evgo(self):
        old = payload("2026-12-10T00:00:00Z", [{"id": str(i)} for i in range(15)])
        new = payload("2026-12-11T04:48:08Z", [{"id": "0"}])
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            baseline = root / "baseline.json"
            expected = json.dumps(old).encode()
            baseline.write_bytes(expected)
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
            self.assertEqual(report["inventoryDrift"]["decision"], "accept_with_warning")
            empty = dict(new, stations=[], summary={"station_count": 0, "evse_count": 0})
            empty_body = json.dumps(empty).encode()
            path.write_bytes(empty_body)
            receipt["dataSha256"] = evgo.sha(empty_body)
            (candidate / "source-receipt.json").write_text(json.dumps(receipt))
            chosen, report = evgo.select(baseline, candidate)
            self.assertEqual(chosen, expected)
            self.assertEqual(report["state"], "preserved_last_good")

    def test_reference_cannot_silently_become_free(self):
        with self.assertRaisesRegex(ValueError, "must not be relabelled"):
            evgo.coverage(payload("2026-12-11T04:48:08Z", [{"id":"25","tariffId":"2","isFree":True,"priceMAD":0}]))


if __name__ == "__main__":
    unittest.main()
