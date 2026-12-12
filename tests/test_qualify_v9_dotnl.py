import gzip
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from qualify_v9_dotnl import ROOT, RUNTIME, qualify
from stage_v9_collection import sha


class DotNLTests(unittest.TestCase):
    def make_inputs(self, country, timezone="Europe/Amsterdam", postal="1234AB", wrong_tile=False):
        stamp = "2026-12-10T12:00:00Z"
        row = ["NL:EX:1", "Name", "", 52, 5, "Operator", 1, [], [["config", "", "AC", 22, 1, [["price"]]]]]
        zipped = lambda value: gzip.compress(json.dumps(value).encode(), mtime=0)
        all_bytes = zipped([row])
        tile = zipped([["wrong", *row[1:]]]) if wrong_tile else all_bytes
        manifest = {"schemaVersion": 3, "dataset": "netherlands-non-tesla-runtime",
                    "scope": {"countryCode": "NL", "teslaExcluded": True},
                    "generatedAt": stamp, "effectiveTariffDate": "2026-12-10", "allFile": "all.json.gz",
                    "allSha256": sha(all_bytes), "allBytes": len(all_bytes), "stationCount": 1,
                    "configurationCount": 1, "pricedConfigurationCount": 1, "tileCount": 1,
                    "tiles": [{"file": "t_104_10.json.gz", "count": 1, "sha256": sha(tile), "bytes": len(tile)}]}
        normalized = {"generatedAt": stamp, "stations": [{"stationId": row[0], "countryCode": "NL",
                       "country": country, "timeZone": timezone, "postalCode": postal}]}
        return {ROOT + "normalized.json.gz": zipped(normalized), RUNTIME + "all.json.gz": all_bytes,
                RUNTIME + "t_104_10.json.gz": tile, RUNTIME + "manifest.json": json.dumps(manifest)}, stamp

    def test_clean_scope_is_not_publication(self):
        report = qualify(*self.make_inputs("NLD"))
        self.assertEqual(report["state"], "ready_for_preview_regression")
        self.assertFalse(report["publication"])

    def test_foreign_or_conflicting_location_stays_unqualified(self):
        for args, reason in [(("BEL",), "declaredOutsideNL"),
                             (("NLD", "Europe/Brussels", "3800"), "conflictingCountryEvidence")]:
            with self.subTest(args=args):
                report = qualify(*self.make_inputs(*args))
                self.assertEqual(report["state"], "country_scope_review_required")
                self.assertEqual(report["countryFindings"], {reason: 1})

    def test_valid_tile_digest_is_not_enough(self):
        with self.assertRaisesRegex(ValueError, "tile differs"):
            qualify(*self.make_inputs("NLD", wrong_tile=True))
