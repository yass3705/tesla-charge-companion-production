import json, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compile_uk_direct_batch as batch
import uk_official_cards as uk

TARIFFS = {"osprey_gb": {"contactless": {"ultraRapid": .84, "rapid": .79}, "app": [{"from": "07:00", "to": "20:00", "kwh": .75}, {"from": "20:00", "to": "07:00", "kwh": .69}]},
           "fastned_fr": {"GB": {"direct": .79, "app": .711, "gold": .55, "goldMonthly": 4.99}}}
cards = lambda: {k: {"url": f"https://example.org/{k}", "fetchedAt": "2026-12-25T04:20:00Z", "tariff": t, "runId": 7, "artifactId": 9} for k, t in TARIFFS.items()}
place = lambda ident, *powers: {"id": ident, "coordinates": {"latitude": "51.8", "longitude": "-1.2"}, "address": "High Street", "evses": [
    {"status": "AVAILABLE", "connectors": [{"standard": s, "maxElectricPower": p}]} for s, p in powers]}
CCS, CHADEMO, T2 = "IEC_62196_T2_COMBO", "CHADEMO", "IEC_62196_T2"
OSPREY = {"locations": [place("slow", (CCS, 50), (CHADEMO, 50), (T2, 16)), place("fast", (CCS, 300), (CCS, 150), (CHADEMO, 50)), place("between", (CCS, 75)), place("mixed", (CCS, 50), (CCS, 300))]}
FASTNED = {"locations": [{"stationId": "fastned:angel", "name": "Angel", "country": "GB", "latitude": 54.9, "longitude": -1.5, "chargingPoints": 2, "maxPowerKw": 50, "connectorTypes": ["CCS", "CHADEMO"]}]}
SNAPSHOT = {"sources": [batch.osprey(OSPREY, "osprey.json", b"x"), batch.fastned(FASTNED, "fastned.json", b"y")]}


class British(unittest.TestCase):
    def test_points_come_from_the_public_map(self):
        osprey, fastned = SNAPSHOT["sources"]
        self.assertEqual((osprey["summary"]["connectors"], fastned["summary"]["connectors"]), (10 - 1, 2))
        self.assertEqual([(e["evse_id"], e["status"], e["connectors"][0]["power_type"]) for e in osprey["locations"][0]["evses"]], [("slow#1", "UNKNOWN", "DC"), ("slow#2", "UNKNOWN", "DC"), ("slow#3", "UNKNOWN", "AC")])
        with self.assertRaises(AssertionError):
            batch.fastned({"locations": [{**FASTNED["locations"][0], "chargingPoints": 0}]}, "f", b"y")

    def test_contactless_price_only_where_the_speed_is_clear(self):
        doc, done, _ = uk.build(cards(), SNAPSHOT)
        self.assertEqual(done, {"osprey_gb": 4, "fastned_fr:GB": 1})
        self.assertEqual({o["id"][17:]: o["stationIds"] for o in doc["directOffers"] + doc["subscriptionOffers"]}, {
            "osprey-app": ["between", "fast", "mixed", "slow"], "osprey-contactless-ultrarapid": ["fast"], "osprey-contactless-rapid": ["slow"],
            "fastned-standard": ["fastned:angel"], "fastned-app": ["fastned:angel"], "fastned-gold": ["fastned:angel"]})
        ran = subprocess.run(["node", str(ROOT / "scripts/verify_official_cards.cjs")], input=json.dumps({"cards": cards(), "samples": uk.samples(doc, cards())}), text=True, capture_output=True)
        self.assertEqual((ran.returncode, ran.stdout.strip()), (0, '{"osprey_gb":3,"fastned_fr":3}'), ran.stderr[-600:])

    def test_stations_without_points_get_nothing(self):
        doc, _, _ = uk.build(cards(), {"sources": [{"name": "Osprey Charging", "locations": [{"id": "a", "evses": []}]}]})
        self.assertEqual(doc["directOffers"], [])


if __name__ == "__main__":
    unittest.main()
