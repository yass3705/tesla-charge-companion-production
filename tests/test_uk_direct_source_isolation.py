import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import compile_uk_direct_batch as uk


class SourceIsolationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.new = self.root / "current"
        self.last = self.root / "last"
        self.new.mkdir()
        self.last.mkdir()
        self.replacements = {}
        self.hashes = {}

    def put(self, root, file, payload):
        raw = json.dumps(payload).encode()
        raw = gzip.compress(raw, mtime=0) if file.endswith(".gz") else raw
        (root / file).write_bytes(raw)
        if root == self.last:
            self.hashes[file] = hashlib.sha256(raw).hexdigest()
        return raw

    @staticmethod
    def compiler(data, name, raw, secondary=None):
        if not data["valid"]:
            raise AssertionError("Invalid source")
        return {"sourceAudit": {}, "payload": data, "secondary": secondary}

    def run_source(self, *files, fallback=True):
        return uk.compile_with_last_good(
            self.new, files, self.compiler, self.last if fallback else None,
            self.hashes, self.replacements)

    def test_isolate_failed_source_and_continue_with_healthy_one(self):
        self.put(self.new, "broken.json", {"valid": False})
        old = self.put(self.last, "broken.json", {"valid": True, "generation": "previous"})
        healthy = self.put(self.new, "healthy.json", {"valid": True, "generation": "current"})
        rejected = self.run_source("broken.json")
        accepted = self.run_source("healthy.json")
        self.assertEqual(rejected["sourceAudit"]["renewal"]["status"], "preserved_last_good")
        self.assertEqual(accepted["sourceAudit"]["renewal"]["status"], "accepted")
        self.assertEqual(self.replacements, {"broken.json": old})
        self.assertEqual((self.new/"healthy.json").read_bytes(), healthy)

    def test_legacy_call_remains_strict(self):
        self.put(self.new, "bad.json", {"valid": False})
        self.put(self.last, "bad.json", {"valid": True})
        with self.assertRaises(AssertionError):
            self.run_source("bad.json", fallback=False)

    def test_tampered_last_good_fails_closed(self):
        self.put(self.new, "bad.json.gz", {"valid": False})
        old = self.put(self.last, "bad.json.gz", {"valid": True})
        (self.last/"bad.json.gz").write_bytes(old + b"bad")
        with self.assertRaisesRegex(ValueError, "Unverified"):
            self.run_source("bad.json.gz")
        self.assertEqual(self.replacements, {})

    def test_multipart_source_uses_one_generation(self):
        self.put(self.new, "tariff.json.gz", {"valid": False})
        self.put(self.new, "location.json.gz", {"generation": "new"})
        a = self.put(self.last, "tariff.json.gz", {"valid": True})
        b = self.put(self.last, "location.json.gz", {"generation": "old"})
        result = self.run_source("tariff.json.gz", "location.json.gz")
        self.assertEqual(result["secondary"], {"generation": "old"})
        self.assertEqual(result["sourceAudit"]["locationSourceSha256"], hashlib.sha256(b).hexdigest())
        self.assertEqual(self.replacements, {"tariff.json.gz": a, "location.json.gz": b})

    def test_missing_current_file_uses_verified_last_good(self):
        self.put(self.last, "missing.json", {"valid": True})
        r = self.run_source("missing.json")
        self.assertEqual(r["sourceAudit"]["renewal"]["reason"], "source_input_invalid")

    def test_invalid_fallback_is_not_published(self):
        self.put(self.last, "missing.json", {"valid": False})
        with self.assertRaises(AssertionError):
            self.run_source("missing.json")
        self.assertEqual(self.replacements, {})

    def test_unexpected_error_is_not_swallowed(self):
        self.put(self.new, "ok.json", {"valid": True})
        with patch.object(self, "compiler", side_effect=RuntimeError("bug")):
            with self.assertRaises(RuntimeError):
                self.run_source("ok.json")

    def test_be_ev_address_in_named_parts(self):
        site = {"siteId": 1, "isBeevOperated": True, "name": "The Seam", "formattedAddress": {"mainPart": "Car Park (Lower)", "secondaryPart": "Barnsley, ", "postCode": "S70 2EQ"}, "coordinates": {"lat": 53.5, "long": -1.4}, "chargePoints": []}
        rows = uk.beev({"sites": [site, {**site, "siteId": 2, "formattedAddress": None}]}, "x", b"")["locations"]
        self.assertEqual([[r["address"], r["city"], r["postal_code"]] for r in rows], [["Car Park (Lower)", "Barnsley", "S70 2EQ"], ["", "", ""]])


if __name__ == "__main__":
    unittest.main()
