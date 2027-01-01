import json, subprocess, sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import network_plans as plans

tier = lambda kind, over, to, **prices: {"kind": kind, "over": over, "upTo": to, "prices": {k: {"kwh": v, "afterUnknown": True} for k, v in prices.items()}}
late = {"afterMinutes": 60, "perMinute": .1, "startedBetween": ["06:00", "22:00"], "maximum": 50}
abroad = lambda direct, app, motion, power, **more: {"currency": "EUR", "direct": direct, "app": app, "plans": {"motion": {"kwh": motion, "monthly": 5.99}, "power": {"kwh": power, "monthly": 11.99}}, "late": late, **more}
TARIFFS = {"ionity_abroad_fr": {"DE": abroad(.72, .68, .51, .41), "CH": abroad(.8, .76, .57, .46, currency="CHF", late={**late, "perMinute": .09, "maximum": 46.5}), "GB": abroad(.83, .79, .59, .47), "NL": abroad(.76, .72, .54, .43)},
           "ionity_fr": {"plans": {"motion": {"monthlyEur": 5.99}, "power": {"monthlyEur": 11.99}}},
           "fastned_fr": {"FR": {"goldMonthly": 5.99}, "DE": {"direct": .69, "app": .621, "gold": .49}, "NL": {"direct": .77, "app": .693, "gold": .54}, "IT": {"direct": .83, "gold": .58}},
           "allego_de": {"zones": {"all": [tier("DC", 50, 400, plus=.39, direct=.76), tier("DC", 20, 50, plus=.39, direct=.66), tier("AC", 0, 22.2, direct=.6)]}},
           "allego_fr": {"zones": {"all": [tier("DC", 50, 400, plus=.39, direct=.59), tier("AC", 0, 22.2, plus=.39, direct=.39)]}}}
CARDS = {k: {"url": f"https://example.org/{k}", "fetchedAt": "2027-01-01T22:00:00Z", "tariff": t} for k, t in TARIFFS.items()}
rules = lambda price, **fees: {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": price, **fees}]}
offer = lambda provider, pricing, *codes, **more: {"id": codes[0], "provider": provider, "evseIds": list(codes), "pricing": pricing, "currency": "EUR", **more}
app = lambda cpo, pricing, *codes, **more: {**offer("Electra", pricing, *codes), "metadata": {"cpo": cpo}, **more}
hourly = {"type": "rules", "priceSelectionBasis": "session_start_local_time", "rules": [{"scope": "timeWindow", "start": a, "end": b, "pricePerKwh": p, "idlePerMinute": .5} for a, b, p in (("00:00", "12:00", .54), ("12:00", "24:00", .75))]}
TILES = {"DE": [app("Electra", hourly, "DEELC1"), app("IONITY", rules(.76), "DEIOY1"), app("Powerdot", rules(.65), "DEPOW1")], "FR": [app("Electra", rules(.54), "FRELC1"), app("Fastned", rules(.61), "FRFAS1")],
         "NL": [{**app("Electra", rules(.54), "x"), "evseIds": [], "stationIds": ["NL:national:E"], "connectorKinds": ["DC"], "minPowerKw": 400, "maxPowerKw": 400}], "CH": [{**app("Electra", rules(.64), "CHELC1"), "currency": "CHF"}]}
site = lambda ident, operator, *plugs: [ident, "n", "a", 1, 2, operator, 1, [], [["p", "l", kind, kw, 1, [["timeWindow", "00:00", "24:00", "kwh", "EUR", price]]] for kind, kw, price in plugs]]
FILES = {plans.GERMANY: {"directOffers": [offer("IONITY", rules(.72), "DEIOY1"), offer("IONITY", rules(.76), "DEIOY2"), offer("Fastned", rules(.69), "DEFAS1"), offer("Allego", rules(.76, connectedTimeFreeMinutes=45, connectedTimePerMinuteAfterFreeEur=.25), "DEALL1", "DEALL2"), offer("Allego", rules(.6), "DEALL3")]},
         plans.GERMAN_PLACES: {"sites": [{"nativeConnectorProfiles": {"DEALL1": {"kind": "DC", "powerKw": 300}, "DEALL2": {"kind": "AC", "powerKw": 22}, "DEALL3": {"kind": "AC", "powerKw": 22}}}]},
         plans.SWISS: {"directOffers": [offer("IONITY", rules(.8), "CHIOY1", currency="CHF")]},
         plans.FRANCE: {"directOffers": [offer("ENGIE Vianeo direct", rules(.48, connectedTimeFreeMinutes=840, connectedTimePerMinuteAfterFreeEur=.13), "FRVIA1"), offer("ENGIE Vianeo direct", rules(.3), "FRVIA2"), offer("IONITY Direct", rules(.62), "FRIOY1"), offer("Allego direct", rules(.59), "FRALL1")]},
         plans.FRENCH_PLACES: [["s", "n", "a", 1, 2, "Allego", 1, [], [["g", "l", "DC", 150, 1, [], ["FRALL1"]]]]],
         "snapshot-inputs/NL/runtime/all.json.gz": [site("I", "IONITY", ("DC", 350, .760243), ("DC", 400, .823163)), site("F", "Fastned", ("DC", 300, .770044))],
         plans.uk.STATIC: {"sources": [{"name": "IONITY", "tariffs": [{"id": "t", "elements": [{"price_components": [{"type": "ENERGY", "price": .83}]}]}], "locations": [{"evses": [{"uid": "u1", "connectors": [{"tariff_ids": ["t"]}]}]}]}]}}
for country, tile in TILES.items():
    folder = plans.APP_FRANCE if country == "FR" else f"{plans.APP_ABROAD}{country}/"
    FILES.update({folder + "manifest.json": {"tiles": [{"file": "t.json.gz"}]}, folder + "t.json.gz": {"emspOffers": tile}})
build = lambda country, cards=CARDS: plans.build(country, cards, FILES.__getitem__)


def prices(doc):
    return {(o["subscriptionId"], x): sorted(set(plans.energies(o["pricing"]))) for o in doc["subscriptionOffers"] for x in o.get("evseIds") or [f"{s} {o['minPowerKw']}" for s in o["stationIds"]]}


class NetworkPlans(unittest.TestCase):
    def test_germany_every_plan_beside_its_own_direct_price(self):
        doc, done, held, _ = build("DE")
        self.assertEqual(prices(doc), {("ionity-app", "DEIOY1"): [.68], ("ionity-motion", "DEIOY1"): [.51], ("ionity-power", "DEIOY1"): [.41], ("fastned-gold", "DEFAS1"): [.49], ("allego-plus", "DEALL1"): [.39],
                                       **{(f"pluginn-chargepass-{who}", e): [p] for who, p in (("basic", .774), ("intense", .44)) for e in ("DEIOY1", "DEIOY2")},
                                       ("electra-plus-essential", "DEELC1"): [.44, .65], ("electra-plus-smart", "DEELC1"): [.34, .55], ("electra-plus-smart", "DEIOY1"): [.684]})
        self.assertEqual(held, {"ionity: price_above_the_lowest_of_the_country": 1, "allego-plus: not_the_national_price": 2})
        found = {o["subscriptionId"]: o for o in doc["subscriptionOffers"]}
        self.assertEqual({k: o["monthlyFeeEur"] for k, o in found.items()}, {"ionity-app": 0, "ionity-motion": 5.99, "ionity-power": 11.99, "fastned-gold": 5.99, "allego-plus": 9.99, "pluginn-chargepass-basic": 0,
                                                                          "pluginn-chargepass-intense": 5.99, "electra-plus-essential": 1.99, "electra-plus-smart": 4.99})
        self.assertEqual(found["allego-plus"]["pricing"]["rules"][0]["connectedTimePerMinuteAfterFreeEur"], .25)  # The operator's late fee stays.
        self.assertEqual(done["plans:DE:ionity-power"], 1)

    def test_france_only_adds_what_the_cards_do_not_write(self):
        doc, _, held, _ = build("FR")
        self.assertEqual(prices(doc), {("engie-vianeo-max", "FRVIA1"): [.33], ("allego-plus", "FRALL1"): [.39], ("pluginn-chargepass-basic", "FRIOY1"): [.647], ("pluginn-chargepass-intense", "FRIOY1"): [.44], ("electra-plus-smart", "FRFAS1"): [.549]})
        self.assertEqual(held, {"engie-vianeo-max: no_saving": 1})
        self.assertEqual(next(o for o in doc["subscriptionOffers"] if o["subscriptionId"] == "engie-vianeo-max")["pricing"]["rules"][0]["connectedTimePerMinuteAfterFreeEur"], .13)

    def test_portugal_has_its_own_plan(self):
        points = [["a", "n", "a", lat, lon, "Galp", 1, [], [["g", "l", "DC", kw, 1, [], [code]]]] for code, kw, lat, lon in (("PT1", 50, 38.7, -9.1), ("PT2", 22, 38.7, -9.1), ("PT3", 50, 32.6, -16.9))]
        with patch.object(plans.abroad, "points", lambda country, load: [{"evse": r[8][0][6][0], "kind": "DC", "kw": r[8][0][3], "at": (r[3], r[4]), "operator": r[5], "priced": False} for r in points]), \
                patch.object(plans, "offered", lambda docs, country: []):
            doc, _, held, proofs = build("PT")
        self.assertEqual(prices(doc), {("atlante-go-portugal", "PT1"): [.54]})
        self.assertEqual((doc["subscriptionOffers"][0]["monthlyFeeEur"], held, len(proofs)), (7.99, {"atlante-go-portugal: other_tax": 1}, 1))

    def test_currencies_and_places_without_codes(self):
        swiss, british, dutch = (build(c)[0] for c in ("CH", "GB", "NL"))
        self.assertEqual({o["currency"] for o in swiss["subscriptionOffers"]} | {r.get("currency", "CHF") for o in swiss["subscriptionOffers"] for r in o["pricing"]["rules"]}, {"CHF"})
        self.assertEqual({o["currency"] for o in british["subscriptionOffers"]}, {"GBP"})
        found = prices(dutch)
        self.assertEqual((found["ionity-power", "NL:national:I 350"], found["fastned-gold", "NL:national:F 300"], found["electra-plus-smart", "NL:national:E 400"]), ([.43], [.54], [.34]))
        self.assertNotIn(("ionity-power", "NL:national:I 400"), found)

    def test_words_the_engine_reads_otherwise_are_held(self):
        self.assertIsNone(plans.at_price({"type": "exact_grid", "grid": [], "rules": [{"pricePerKwh": .5}]}, lambda p: p / 2))
        self.assertIsNone(plans.at_price(rules(0), lambda p: p / 2))
        self.assertIsNone(plans.at_price({**rules(.5), "verifiedTimeBands": [.6, [], 0]}, lambda p: .3))
        self.assertEqual(plans.at_price({**rules(.5), "verifiedTimeBands": [.5, [], 0]}, lambda p: .3), {**rules(.3), "verifiedTimeBands": [.3, [], 0]})

    def test_one_identifier_in_every_country(self):
        doc = {"subscriptionOffers": [{"selectionId": i, "metadata": {}, "monthlyFeeEur": None} for i in ("atlante_go", "move-mobility:Move comfort", "socar-/-move-charging-backend:Move comfort", "fastned-gold", "lidl-plus-ch")]}
        plans.one_name(doc, CARDS)
        self.assertEqual([(o["selectionId"], o["monthlyFeeEur"]) for o in doc["subscriptionOffers"]], [("atlante-go", None), ("move-comfort", None), ("move-comfort", None), ("fastned-gold", 5.99), ("lidl-plus-ch", None)])
        once = json.dumps(doc)
        plans.one_name(doc, CARDS)
        self.assertEqual(json.dumps(doc), once)

    def test_the_real_engine_gives_the_published_prices(self):
        proofs = [p for c in ("DE", "FR", "CH", "GB", "NL") for p in build(c)[3]]
        run = subprocess.run(["node", "scripts/verify_official_cards.cjs"], cwd=ROOT, input=json.dumps({"cards": {}, "samples": proofs}), text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr[-1500:])
        self.assertEqual(json.loads(run.stdout), {"register_plans": len(proofs)})
        wrong = json.loads(json.dumps(proofs))
        next(p for p in wrong if "saving" in p)["saving"] += .01
        self.assertNotEqual(subprocess.run(["node", "scripts/verify_official_cards.cjs"], cwd=ROOT, input=json.dumps({"cards": {}, "samples": wrong}), text=True, capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
