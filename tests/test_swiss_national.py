import copy, gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_swiss_national as s
from retain_swiss_national import retain
from stage_verified_uk_pcpr import encode, sha

AT, NOW = "2026-12-25T03:40:00Z", s.utc("2026-12-25T03:40:00Z")
FX = .932306


def element(rest=None, **prices):
    return {"price_components": [{"type": k, "price": v, "vat": 8.1, "step_size": 1} for k, v in prices.items()], "restrictions": rest}


def tariff(code, ident, *elements, **extra):
    return {"country_code": "CH", "party_id": code, "id": ident, "currency": "CHF", "elements": list(elements), **extra}


def bare(t):
    for e in t["elements"]:
        for c in e["price_components"]:
            c["vat"] = None
    return t


ALL_DAY = {"start_time": "00:00", "end_time": "23:59", "min_duration": 0, "max_duration": 86400, "day_of_week": sorted(s.WEEK)}
TARIFFS = [tariff("GFS", "J", element(FLAT=0), element({"min_duration": 0, "max_duration": 3600}, TIME=0), element(TIME=13.88, ENERGY=.64)),
           tariff("ECU", "E", element(ENERGY=.35, TIME=2, PARKING_TIME=2), tax_included="YES", type="AD_HOC_PAYMENT"),
           tariff("MIG", "M", element(ENERGY=.444), type="AD_HOC_PAYMENT"), tariff("MIG", "MC", element(ENERGY=.4)),
           tariff("IOY", "I", element(ENERGY=.7382), element({"start_time": "06:00", "end_time": "22:00", "min_duration": 3600, "max_duration": 33600}, TIME=5.16)),
           bare(tariff("AVI", "A", element(ENERGY=.4163))), tariff("IWB", "W", element(ENERGY=.54)), tariff("SHE", "S", element(ALL_DAY, ENERGY=.8141), type="REGULAR"),
           tariff("ECU", "Z", element(ENERGY=0), tax_included="YES")]


def place(code, ref, lat, *evses, **extra):
    return {"country_code": "CH", "party_id": code, "id": ref, "publish": True, "name": f"{code} {ref}", "address": "Weg 1", "postal_code": "3000", "city": "Bern", "coordinates": {"latitude": str(lat), "longitude": "7.4"},
            "evses": [{"evse_id": e, "status": st, "connectors": [{"standard": std, "power_type": "DC" if "COMBO" in std else "AC_3_PHASE", "max_electric_power": kw, "tariff_ids": ids}]} for e, st, std, kw, ids in evses], **extra}


AC, DC = "IEC_62196_T2", "IEC_62196_T2_COMBO"
DOC = {"retrievedAt": AT, "tariffs": TARIFFS, "locations": [
    place("GFS", "1", 47.0, ("CH*GFS*E*Nico*1", "AVAILABLE", DC, 300000, ["J"])), place("GFS", "2", 47.1, ("CH*GFS*E*Jost", "AVAILABLE", DC, 150000, ["J"])),
    place("ECU", "3", 46.9, ("CH*ECUE1", "AVAILABLE", AC, 22000, ["E"]), ("CH*ECUE2", "AVAILABLE", AC, 22000, ["Z"]), ("CH*ECUE3", "PLANNED", AC, 22000, ["E"])),
    place("MIG", "4", 46.8, ("CH*MIG*E1", "AVAILABLE", AC, 22000, ["M", "MC"]), ("CH*MIG*E2", "AVAILABLE", AC, 22000, ["M", "MC"])),
    place("IOY", "5", 46.7, ("CH*IOY*E1", "CHARGING", DC, 350000, ["I"])), place("AVI", "6", 46.6, ("CH*AVI*E1", "AVAILABLE", AC, 22000, ["A"])),
    place("IWB", "7", 47.5, ("CH*IWB*E1", "AVAILABLE", AC, 22000, ["W"])), place("SHE", "8", 46.5, ("CH*SHE*E1*1", "AVAILABLE", AC, 22000, ["S"])), place("GFS", "9", 41.0, ("CH*GFS*E*Rome", "AVAILABLE", AC, 22000, ["J"]))]}


def old(ident, lat, operator, *points):
    return [ident, "Old " + ident, "Weg 1", lat, 7.4, operator, len(points), [], [[e, "x", kind, 22.0, 1, [], [e]] for e, kind in points], "2026-10-15T00:00:00Z", "UNKNOWN", operator]


OLD = [old("CH*GFT:a", 47.0, "GoFast", ("CH*GFT*E*Nico*1", "DC")), old("CH*CCC:b", 47.1, "Move", ("CH*CCC*E1", "DC")), old("CH*CCC:c", 47.2, "Move", ("CH*CCC*E2", "DC")),
       old("CH*MIG:d", 46.8, "M-Charge", ("CH*MIG*E1", "AC")), old("CH*IWB:e", 47.5, "IWB", ("CH*IWB*E1", "AC")), old("CH*AVI:f", 46.6, "AVIA", ("CH*AVI*E1", "AC")), old("CH*REP:g", 46.0, "PLUG N ROLL", ("CH*REP*E1", "AC"))]


def direct(evse, provider, chf):
    return {"id": "ch:" + evse, "provider": provider, "countries": ["CH"], "currency": "EUR", "evseIds": [evse], "verifiedScope": "exact_evse_power", "priority": 130, "source": "x", "connectorKinds": ["AC"], "minPowerKw": 21.99,
            "maxPowerKw": 22.01, "metadata": {"originalCurrency": "CHF", "fxChfPerEur": FX, "fxDate": "2026-10-14"}, "pricing": {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": round(chf / FX, 8)}]}}


PRICES = {"schemaVersion": 1, "country": "CH", "emspOffers": [], "subscriptionOffers": [direct("CH*CCC*E1", "MOVE", .59), direct("CH*CCC*E2", "MOVE", .59)],
          "directOffers": [direct("CH*GFT*E*Nico*1", "GOFAST", .69), direct("CH*CCC*E2", "MOVE", .69), direct("CH*MIG*E1", "Migrol / M-Charge", .5), direct("CH*IWB*E1", "IWB", .48), direct("CH*REP*E1", "PLUG N ROLL", .5)]}
GUEST = {"connectors": [{"evseId": "CH*AVI*E1", "connectorType": "TYPE2", "powerKw": 22, "price": {"currency": "CHF", "pricePerKwhInclVat": .5, "tariffHasTimeBasedPrice": False}}]}
CARDS = {"evpass_ch": {"tariff": {"tiers": [{"maxKw": 22, "pricePerKwh": .65, "sessionFee": 1.5}]}}}


def compiled(doc=DOC):
    return s.compile_swiss(doc, OLD, PRICES, GUEST, CARDS)


def of(prices, evse, part="directOffers"):
    return [o for o in prices[part] if s.key(o["evseIds"][0]) == s.key(evse)]


class Swiss(unittest.TestCase):
    def test_prices(self):
        _, prices, guest, summary = compiled()
        rule = lambda evse: of(prices, evse)[0]["pricing"]["rules"][0]
        self.assertEqual(rule("CH*GFS*E*Jost"), {"scope": "allDay", "pricePerKwh": .69, "connectedTimeFreeMinutes": 60, "connectedTimePerMinuteAfterFreeEur": .25})
        self.assertEqual(rule("CH*ECUE1"), {"scope": "allDay", "pricePerKwh": .35, "pricePerMinute": .0333})
        self.assertEqual(of(prices, "CH*IOY*E1")[0]["pricing"]["verifiedTimeBands"], [.8, [[360, 1320, 3600, 5.58, 33600]], 0])
        self.assertAlmostEqual(rule("CH*MIG*E2")["pricePerKwh"] * FX, .48, 6)  # The price without a contract, not the member price.
        self.assertAlmostEqual(rule("CH*MIG*E1")["pricePerKwh"] * FX, .5, 6)  # Its own card already settles it.
        self.assertAlmostEqual(rule("CH*IWB*E1")["pricePerKwh"] * FX, .48, 6)
        self.assertEqual([round(rule("CH*SHE*E1*1")[k] * FX, 4) for k in ("pricePerKwh", "sessionFeeEur")], [.65, 1.5])
        self.assertEqual(guest["connectors"][0]["price"]["pricePerKwhInclVat"], .45)
        self.assertEqual(of(prices, "CH*ECUE2"), [])  # A tariff of zero is not announced as free.
        self.assertEqual(summary["prices"]["unsupported ECU: no positive price"], 1)

    def test_a_register_price_ends_with_the_register(self):
        _, before, _, _ = compiled()
        places = [{**l, "evses": [{**e, "connectors": [{**e["connectors"][0], "tariff_ids": []}]} for e in l["evses"]]} if l["id"] == "2" else l for l in DOC["locations"]]
        later = {**DOC, "locations": places}
        _, prices, _, summary = s.compile_swiss(later, OLD, before, GUEST, CARDS)
        self.assertEqual((len(of(before, "CH*GFS*E*Jost")), of(prices, "CH*GFS*E*Jost"), len(of(prices, "CH*REP*E1")), summary["prices"]["former register prices withdrawn"]), (1, [], 1, 1))
        s.engine_check([o for o in prices["directOffers"] if o["source"] == s.REGISTER and o["currency"] == "CHF"], later, prices)

    def test_prices_follow_the_spelling_of_the_register(self):
        places = [{**l, "evses": [{**e, "evse_id": e["evse_id"].replace("MIG*E", "MIG*E*")} for e in l["evses"]]} for l in DOC["locations"]]
        rows, prices, _, summary = compiled({**DOC, "locations": places})
        served = {e for r in rows for g in r[8] for e in g[6]}
        self.assertEqual([o["evseIds"] for o in of(prices, "CH*MIG*E1") + of(prices, "CH*MIG*E2")], [["CH*MIG*E*1"], ["CH*MIG*E*2"]])
        self.assertTrue({"CH*MIG*E*1", "CH*MIG*E*2"} <= served)
        self.assertEqual((summary["prices"]["points spelled as the register now does"], compiled()[3]["prices"]["points spelled as the register now does"]), (1, 0))

    def test_inventory(self):
        rows, prices, _, summary = compiled()
        points = {s.key(e): r for r in rows for g in r[8] for e in g[6]}
        self.assertEqual(summary["retired"], {"same charger, new code": 1, "same place, new code": 1})
        self.assertTrue({"CHCCCE2", "CHREPE1", "CHECUE1", "CHGFSENICO1"} <= set(points))
        self.assertFalse({"CHGFTENICO1", "CHCCCE1", "CHECUE3", "CHGFSEROME"} & set(points))
        self.assertEqual((points["CHMIGE2"][0], points["CHMIGE2"][5], points["CHCCCE2"]), ("CH*MIG:d", "M-Charge", OLD[2]))
        self.assertEqual((of(prices, "CH*GFT*E*Nico*1"), of(prices, "CH*CCC*E1", "subscriptionOffers"), len(of(prices, "CH*CCC*E2", "subscriptionOffers"))), ([], [], 1))

    def test_refusals(self):
        refuse = lambda text, t, code="SUI": self.assertRaisesRegex(s.Unsupported, text, s.pricing, t, code, NOW)
        refuse("weekday", tariff("SUI", "x", element({"day_of_week": ["MONDAY"]}, ENERGY=.5)))
        refuse("variable", tariff("SUI", "x", element({"start_time": "08:00", "end_time": "20:00"}, ENERGY=.5)))
        refuse("different", tariff("SUI", "x", element(ENERGY=.5, TIME=1, PARKING_TIME=3)))
        refuse("unproven", bare(tariff("911", "x", element(ENERGY=.73))), "911")
        refuse("currency", {**tariff("SUI", "x", element(ENERGY=.5)), "currency": "USD"})
        dated = tariff("SIN", "x", element({"start_date": "2026-01-01", "end_date": "2026-12-01"}, ENERGY=.3), element({"start_date": "2026-12-01"}, ENERGY=.35))
        self.assertEqual(s.pricing(dated, "SIN", NOW)["rules"][0]["pricePerKwh"], .38)
        gone = place("MIG", "90", 46.8, *((f"CH*{x}", "REMOVED", AC, 22000, []) for x in ("MIG*E1", "CCC*E2", "IWB*E1", "REP*E1")))
        with self.assertRaisesRegex(ValueError, "too small"):  # An emptied register never empties the map.
            compiled({**DOC, "locations": [DOC["locations"][0], gone]})

    def test_real_engine(self):
        _, prices, _, _ = compiled()
        made = [o for o in prices["directOffers"] if o["source"] == s.REGISTER and o["currency"] == "CHF"]
        self.assertEqual(s.engine_check(made, DOC, prices), {"prices": 3})
        of(prices, "CH*IOY*E1")[0]["pricing"]["verifiedTimeBands"][1] = [[0, 1440, 3600, 5.58]]
        with self.assertRaisesRegex(ValueError, "engine check"):
            s.engine_check(made, DOC, prices)

    def tree(self, root):
        tiles, _ = s.tiles(OLD, "2026-10-15T00:00:00Z")
        files = {**tiles, s.OFFERS: encode(PRICES), s.AVIA: encode(GUEST), s.RENEWALS: encode({"sources": [{"id": i, "countries": [i[:2]]} for i in (s.ROW, s.OFFER_ROW, s.IT_ROW)]})}
        for p, b in files.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_bytes(b)
        raw = encode({"engine": "e" * 64, "files": {p: sha(b) for p, b in files.items()}})
        (root / s.DATA).write_bytes(raw)
        (root / s.POINTER).write_bytes(encode({"revision": "a" * 40, "manifestSha256": sha(raw)}))
        return files

    def test_publication_then_global_rebuild(self):
        art = {"id": 9, "workflow_run": {"id": 7}}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(s, "newest", return_value=(DOC, art)):
            root = Path(folder)
            before = self.tree(root)
            chosen = s.evaluate(root, "e" * 64, s.engine_check)
            self.assertEqual((chosen["decision"], (root / s.OFFERS).read_bytes()), ("accepted", before[s.OFFERS]))
            with self.assertRaises(ValueError):
                s.evaluate(root, "f" * 64, s.engine_check)
            s.evaluate(root, "e" * 64, s.engine_check, chosen, True)
            manifest = json.loads((root / s.DATA).read_bytes())
            served = {p: (root / p).read_bytes() for p in manifest["files"]}
            self.assertEqual({p: sha(b) for p, b in served.items()}, manifest["files"])
            (root / s.POINTER).write_bytes(encode({"revision": "b" * 40, "manifestSha256": sha((root / s.DATA).read_bytes())}))
            self.assertEqual(s.evaluate(root, "e" * 64, s.engine_check)["decision"], "unchanged")
            self.tree(root)
            digests = lambda files: {p: sha(b) for p, b in files.items()}
            report = retain(root, digests(served), digests(before), served.__getitem__)
            self.assertEqual({p: (root / p).read_bytes() for p in served}, served)
            self.assertIn(s.OFFERS, report)
            self.tree(root)
            self.assertEqual(retain(root, digests(before), digests(before), before.__getitem__), {})
            with self.assertRaisesRegex(ValueError, "digest"):
                retain(root, digests(served), digests(before), {**served, s.OFFERS: b"{}"}.__getitem__)


if __name__ == "__main__":
    unittest.main()
