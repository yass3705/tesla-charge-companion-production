import json
from pathlib import Path
import tempfile
import unittest

from prepare_reve_ui_handoff import OFFERS, STATIC, prepare, read, read_live, require_current, sha
from package_v9_public_data import engine_fingerprint

TIP = "4ffd2aa5a11ef733066bb8d91abe85854fb8e41e"
REVISION = "142156306aaec1f6281071ed9e334e88cd3a1733"
MANIFEST = "d646827389002f6be3f6015367687a26a811593675e7c17265cf2606ea75abaa"


class HandoffTest(unittest.TestCase):
    def test_pinned_public_pointer(self):
        pointer, manifest, pair = read_live(TIP)
        self.assertEqual((pointer["revision"], pointer["manifestSha256"]), (REVISION, MANIFEST))
        self.assertGreater(len(pair), 100)
        self.assertGreater(manifest["reveOverlay"]["runId"], 0)
        for group in (STATIC, OFFERS):
            path = group + "manifest.json"
            self.assertEqual(sha(read(REVISION, path)), pair[path])

    def test_rehash_and_fail_closed_when_pointer_advances(self):
        sn, offer = STATIC + "manifest.json", OFFERS + "manifest.json"
        current = b'{"schemaVersion":1,"offerCount":99}'
        baseline = {sn: b'{"schemaVersion":1}', offer: b'{"schemaVersion":1,"offerCount":1}',
                    "runtime/assets/v9/a.js": b"a", "v9-production-shell/bridge.js": b"b"}
        manifest = {"policy": "fail-closed", "files": [
            {"path": p, "bytes": len(b), "sha256": sha(b)} for p, b in baseline.items()]}
        engine = engine_fingerprint(manifest)
        previous = {"schemaVersion": 1, "engine": "f" * 64, "reveOverlay": {
            "runId": 10, "artifactId": 20, "generation": "b" * 64},
            "files": {sn: sha(baseline[sn]), offer: sha(current)}}
        data = json.dumps(previous).encode()
        pointer = {"schemaVersion": 1, "revision": REVISION, "manifestSha256": sha(data)}
        payload = {"current.json": json.dumps(pointer).encode(), "data-manifest.json": data, offer: current}
        def fetch(rev, key):
            return payload[key]

        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "build"
            receipt = Path(work) / "receipt.json"
            for p, b in baseline.items():
                target = root / p
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b)
            (root / "manifest.json").write_text(json.dumps(manifest))
            conf = root / "v9-production-shell/shell-config.json"
            conf.write_text(json.dumps({"publicDataEngine": engine}))
            self.assertEqual(prepare(root, receipt, TIP, fetch)["engine"], engine)
            self.assertEqual((root / offer).read_bytes(), current)
            self.assertEqual((root / sn).read_bytes(), baseline[sn])
            self.assertEqual(require_current(receipt, TIP, fetch)["reveOverlay"]["runId"], 10)
            with self.assertRaisesRegex(ValueError, "advanced"):
                require_current(receipt, "a" * 40, fetch)
            changed = json.loads((root / "manifest.json").read_bytes())
            for row in changed["files"]:
                if row["path"] == sn:
                    new = b'{"schemaVersion":2}'
                    (root / sn).write_bytes(new)
                    row["sha256"] = sha(new)
            (root / "manifest.json").write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "identity differs"):
                prepare(root, receipt, TIP, fetch)


if __name__ == "__main__":
    unittest.main()
