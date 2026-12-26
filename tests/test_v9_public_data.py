import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from package_v9_public_data import package, sha
from write_v9_public_data import lost_offers, writer


class PublicDataTests(unittest.TestCase):
    def make_site(self, root):
        rows = []
        paths = (
            "v9-production-shell/bridge.js",
            "runtime/assets/v9/runtime-engine.js",
            "runtime/data/v9/source-registry.json",
            "runtime/data/v9/vehicle-profiles.json",
            "data/exchange_rates.json",
            "snapshot-inputs/source-renewals.json",
            "snapshot-inputs/FR/platforms/electroverse-source/tariff_cache/manifest.json",
        )
        for name in paths:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
            rows.append({"path": name, "bytes": path.stat().st_size, "sha256": sha(path)})
        (root / "manifest.json").write_text(json.dumps({
            "policy": "fail-closed", "snapshotId": "test", "files": rows,
        }))

    def test_a_served_price_list_never_vanishes_in_silence(self):
        lists = dict.fromkeys(("runtime/data/v9/germany-offers.json", "runtime/data/v9/italy-offers.json", "runtime/data/v9/italy-static/a.json"), "x")
        self.assertEqual(lost_offers(lists, {"runtime/data/v9/italy-offers.json": "y"}), ["runtime/data/v9/germany-offers.json"])
        self.assertEqual(lost_offers(lists, lists), [])

    def test_only_verified_data_is_exported(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            self.make_site(root)
            output = root / "publication"
            result = package(root, output)
            self.assertEqual(len(result["engine"]), 64)
            self.assertEqual(len(result["files"]), 4)
            self.assertFalse((output / "runtime/assets").exists())
            self.assertFalse((output / "snapshot-inputs/FR").exists())
            self.assertEqual(json.loads((output / "data-manifest.json").read_bytes()), result)

    def test_later_steps_read_the_kept_national_inventory(self):
        """A build carries its own Italian points; the published ones stay, and so must their bytes in the build."""
        with tempfile.TemporaryDirectory() as work:
            name, footer = "runtime/data/v9/italy-static/all.json.gz", "snapshot-inputs/source-renewals.json"
            live, build = Path(work) / "live", Path(work) / "build"
            receipt = {"sourceId": "italy-pun", "sourceSha": "a" * 64, "artifactId": 1, "run": 2, "mode": "complete", "checkedAt": "2026-12-26T00:00:00Z"}
            for root, body in ((live, b"published"), (build, b"older")):
                for path, raw in ((name, body), (footer, b'{"sources":[{"id":"italy-pun","countries":["IT"]}]}')):
                    (root / path).parent.mkdir(parents=True)
                    (root / path).write_bytes(raw)
                manifest = {"engine": "e", "snapshotId": body.decode(), "files": {p: sha(root / p) for p in (name, footer)}}
                if root is live:
                    manifest["nativeDailyReceipts"] = {"IT": receipt}
                (root / "data-manifest.json").write_text(json.dumps(manifest))
            writer(live, build)
            self.assertEqual([(root / name).read_bytes() for root in (live, build)], [b"published"] * 2)

    def test_tampered_bytes_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            self.make_site(root)
            (root / "data/exchange_rates.json").write_text("[]")
            with self.assertRaisesRegex(ValueError, "differ"):
                package(root, root / "publication")
