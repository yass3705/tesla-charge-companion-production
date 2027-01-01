import copy, gzip, json, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import spain_official_cards as s
from stage_verified_uk_pcpr import sha

CARD = {"url": "https://example.org/repsol", "fetchedAt": "2026-12-25T04:20:00Z", "tariff": {"normal": .36, "rapid": .48, "ultraRapid": .62}, "runId": 7, "artifactId": 9}
offer = lambda ident, price, provider=s.PROVIDER: {"id": f"es:{ident}", "provider": provider, "evseIds": [f"ES*{ident}"], "countries": ["ES"], "currency": "EUR", "directOperatorOnly": True, "verifiedScope": "exact_evse",
                                                   "metadata": {"reveConnectorId": ident}, "pricing": {"type": "component_groups", "timeZone": "Europe/Madrid", "componentGroups": [{"kind": "ENERGY", "rules": [{"scope": "allDay", "pricePerKwh": price, "energyStepWh": 1}]}]}}


def tree(**tiles):
    files, rows = {}, []
    for number, offers in enumerate(tiles.values()):
        body = gzip.compress(json.dumps({"country": "ES", "directOffers": offers}).encode(), mtime=0)
        files[s.FOLDER + f"offers_4{number}_-3.json.gz"] = body
        rows.append({"file": f"offers_4{number}_-3.json.gz", "sha256": sha(body), "count": len(offers)})
    return {**files, s.INDEX: json.dumps({"country": "ES", "tiles": rows}).encode()}


class Repsol(unittest.TestCase):
    def test_register_class_official_amount(self):
        files = tree(a=[offer("A", .3), offer("B", .4), offer("C", .46), offer("D", .333), offer("E", .3, "Another")], b=[offer("F", .3, "Another")])
        changed, done, samples = s.build(CARD, files.__getitem__)
        self.assertEqual((set(changed), done, len(samples)), ({s.INDEX, s.FOLDER + "offers_40_-3.json.gz"}, 3, 3))
        price = lambda rows: [o["pricing"]["componentGroups"][0]["rules"][0]["pricePerKwh"] for o in rows]
        rows = json.loads(gzip.decompress(changed[s.FOLDER + "offers_40_-3.json.gz"]))["directOffers"]
        self.assertEqual(price(rows), [.36, .48, .62, .333, .3])
        after = {**files, **changed}
        self.assertEqual(s.build(CARD, after.__getitem__)[0], {})
        dearer = s.build({**CARD, "tariff": {**CARD["tariff"], "normal": .4}}, after.__getitem__)[0]
        self.assertEqual(price(json.loads(gzip.decompress(dearer[s.FOLDER + "offers_40_-3.json.gz"]))["directOffers"]), [.4, .48, .62, .333, .3])
        ran = subprocess.run(["node", str(ROOT / "scripts/verify_official_cards.cjs")], input=json.dumps({"cards": {s.ID: CARD}, "samples": samples}), text=True, capture_output=True)
        self.assertEqual((ran.returncode, ran.stdout.strip()), (0, '{"repsol_es":3}'), ran.stderr[-500:])

    def test_new_register_price_wins_over_the_old_card(self):
        row = offer("A", .3)
        self.assertTrue(s.settle(row, CARD))
        row["pricing"]["componentGroups"][0]["rules"][0]["pricePerKwh"] = .3751  # The register was renewed, with tax.
        self.assertFalse(s.settle(row, CARD))
        self.assertNotIn("officialCard", row["metadata"])

    def test_the_older_offers_do_not_say_all_day(self):
        row = offer("A", .3)
        del row["pricing"]["componentGroups"][0]["rules"][0]["scope"]
        self.assertTrue(s.settle(copy.deepcopy(row), CARD))
        for limit in ({"start": "08:00", "end": "20:00"}, {"daysOfWeek": [1]}, {"scope": "timeWindow"}):
            other = copy.deepcopy(row)
            other["pricing"]["componentGroups"][0]["rules"][0].update(limit)
            self.assertFalse(s.settle(other, CARD))

    def test_damaged_tile_or_no_point(self):
        files = tree(a=[offer("A", .3)])
        broken = {**files, s.FOLDER + "offers_40_-3.json.gz": gzip.compress(b"{}")}
        with self.assertRaisesRegex(ValueError, "index"):
            s.build(CARD, broken.__getitem__)
        with self.assertRaisesRegex(ValueError, "no Repsol"):
            s.build(CARD, tree(a=[offer("A", .3, "Another")]).__getitem__)


if __name__ == "__main__":
    unittest.main()
