import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from package_v9_public_data import package, sha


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

    def test_tampered_bytes_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            self.make_site(root)
            (root / "data/exchange_rates.json").write_text("[]")
            with self.assertRaisesRegex(ValueError, "differ"):
                package(root, root / "publication")
