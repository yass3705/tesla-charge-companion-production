"""Dynamic UK coverage must never relax source or tariff identity."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compile_uk_direct_batch import ionity, source, tariff, wenea


def ionity_feed(n):
    return {"locations": [
        {"uuid": f"station-{i}", "name": f"IONITY {i}", "country": "GB",
         "cpoIdentifier": "IONITY_CPO", "latitude": 51, "longitude": 0,
         "connectors": [{"uuid": f"socket-{i}", "sourceEvseId": f"GB*ION*E{i}",
                         "powerKw": 350, "pricePerKwhGbp": 0.6}]}
        for i in range(n)
    ]}


class DynamicCoverageTest(unittest.TestCase):
    def test_growth_and_large_shrink_are_both_valid(self):
        for size in (1, 84):
            result = ionity(ionity_feed(size), "ionity.json.gz", b"receipt")
            self.assertEqual(result["summary"]["locations"], size)
            self.assertEqual(result["summary"]["tariffs"], size)

    def test_missing_tariff_is_not_zero_and_explicit_zero_is_preserved(self):
        data = ionity_feed(2)
        del data["locations"][0]["connectors"][0]["pricePerKwhGbp"]
        data["locations"][1]["connectors"][0]["pricePerKwhGbp"] = 0
        result = ionity(data, "ionity.json.gz", b"receipt")
        self.assertEqual(result["locations"][0]["evses"][0]["connectors"][0]["tariff_ids"], [])
        self.assertEqual(result["tariffs"][0]["elements"][0]["price_components"][0]["price"], 0)

    def test_runtime_keeps_unambiguous_internal_uid_and_exact_price(self):
        data = ionity_feed(2)
        del data["locations"][0]["connectors"][0]["sourceEvseId"]
        compiled = ionity(data, "ionity.json.gz", b"unfrozen input")
        first = compiled["locations"][0]["evses"][0]
        self.assertNotIn("evse_id", first)
        self.assertEqual(first["uid"], "socket-0")
        second = compiled["locations"][1]["evses"][0]
        self.assertEqual(second["evse_id"], "GB*ION*E1")
        adapter = Path(__file__).resolve().parents[1] / "runtime-overrides" / "assets" / "v9" / "adapters" / "uk-open-feeds.js"
        js = """
            const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
            const adapter = require(process.argv[1]);
            console.log(JSON.stringify(adapter.normalizePayload(input, {sourceId:'uk-production-open-feeds'})));
        """
        rows = json.loads(subprocess.check_output(
            ["node", "-e", js, str(adapter)], input=json.dumps({"sources": [compiled]}).encode(),
        ))
        self.assertEqual(rows[0]["evses"][0]["id"], "socket-0")
        self.assertEqual(rows[0]["offers"][0]["evseIds"], ["socket-0"])
        self.assertEqual(rows[0]["offers"][0]["connectorIds"], ["socket-0"])
        self.assertEqual(rows[0]["offers"][0]["currency"], "GBP")
        self.assertNotIn("GB*ION*Esocket-0", json.dumps(rows[0]))

    def test_empty_identity_duplicate_and_wrong_country_still_fail(self):
        zero = ionity_feed(0)
        duplicate = ionity_feed(1)
        duplicate["locations"] *= 2
        wrong = ionity_feed(1)
        wrong["locations"][0]["country"] = "FR"
        for data in (zero, duplicate, wrong):
            with self.assertRaises(AssertionError):
                ionity(data, "ionity.json.gz", b"receipt")

    def test_orphan_tariff_still_fails(self):
        rows = ionity(ionity_feed(1), "ionity.json.gz", b"receipt")["locations"]
        with self.assertRaisesRegex(AssertionError, "orphan tariff"):
            source("IONITY", "ION", rows, [tariff("ionity-uk:socket-0", 0.6),
                                          tariff("orphan", 0.6)], "ionity.json.gz", b"receipt")

    def test_conflicting_wenea_repeat_still_fails(self):
        def connector(price):
            return {"id": "p", "max_electric_power": 22000,
                    "tcc_direct_price": {"currency": "GBP", "unit": "kWh",
                                         "source": "official", "amount": price}}
        row = {"id": "s", "coordinates": {"latitude": 51, "longitude": 0},
               "evses": [{"evse_id": "GB*WNE*E1", "connectors": [connector(.4), connector(.5)]}]}
        with self.assertRaisesRegex(AssertionError, "conflicting duplicate"):
            wenea({"locations": [row]}, "wenea.json.gz", b"receipt")
