import copy, gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "tests"))
import french_official_cards as f
import stage_official_cards as c
import uk_official_cards as uk
import test_uk_official_cards as british
import test_official_cards as base
from fr_latest_direct_sources import Register, energy
from retain_official_cards import retain
from stage_verified_uk_pcpr import encode, sha

AT = base.AT
TARIFFS = {
    "shell_fr": {"dcOver50": .61, "ac": .39, "bankDcOver50": .65, "bankAc": .39, "cardSessionFeeEur": .35},
    "fastned_fr": {"FR": {"direct": .62, "app": .558, "gold": .44, "goldMonthly": 6.99}},
    "bppulse_fr": {"upTo44": .43, "from45To149": .46, "from150To400": .6}, "iecharge_fr": {"pricePerKwh": .26},
    "pluginn_fr": {"direct": .59, "basic": .46, "intense": .39, "afterMinutes": 45, "eurPerMinute": .3}, "izivia_mamp_fr": {"ac22": .39, "dc24": .44},
    "totalenergies_fr": {"upTo50": .55, "over50": .65, "afterMinutes": 45, "eurPerMinute": .5, "keptAt": .59, "keptStations": ["Blagnac Rocade", "de Portet Ouest"]},
    "totalenergies_promo_fr": {"usual": .65, "afternoon": {"start": "14:00", "end": "18:00", "pricePerKwh": .49}, "night": {"start": "22:00", "end": "06:00", "pricePerKwh": .39}, "always": .49,
                               "afterMinutes": 45, "eurPerMinute": .5, "stationLists": {str(n): d for n, d in enumerate(f.LISTS)}},
    "totalenergies_zen_fr": {"monthlyEur": 3.9, "discountPercent": 15, "fromKw": 50}}


def cards(at=AT, **changes):
    return {k: {"url": f"https://example.org/{k}", "fetchedAt": at, "pageSha256": "0" * 64, "tariff": copy.deepcopy(changes.get(k, t)), "runId": 7, "artifactId": 9} for k, t in TARIFFS.items()}


def place(ident, name, operator, brand, kind, kw, *codes, lat=48.8, lon=2.3):
    return [ident, name, "1 rue, 75000 Paris", lat, lon, operator, "", [], [["g", "s", kind, kw, len(codes), [], list(codes)]], "", brand]


SHELL, TE = ("SHELL RECHARGE", "Shell Recharge"), ("TOTALENERGIES MARKETING FRANCE", "TotalEnergies Marketing France")
STATIC = [
    place("S1", "A", *SHELL, "DC", 150, "FRSRCE1"), place("S2", "B", *SHELL, "AC", 22, "FRSRCE2"), place("S3", "C", *SHELL, "DC", 50, "FRSRCE3"),
    place("S4", "D", "SHELL RECHARGE", "Ubitricity", "AC", 22, "FRUBIE4"),
    place("FRHPCPNF000001", "RELAIS ORDINAIRE", *TE, "DC", 150, "FRHPCENF000001A"), place("FRHPCPNF000002", "RELAIS LENT", *TE, "DC", 24, "FRHPCENF000002A"),
    place("FRHPCPNF000003", "RELAIS BLAGNAC ROCADE", *TE, "DC", 150, "FRHPCENF000003A"), place("FRHPCPNF062247", "RELAIS RUNGIS", *TE, "DC", 150, "FRHPCENF062247A"),
    place("FRHPCPNF051024", "RELAIS BEAU SITE", *TE, "DC", 150, "FRHPCENF051024A"), place("FRHPCPNF059983", "RELAIS LA DEFENSE", *TE, "DC", 150, "FRHPCENF059983A"),
    place("FRHPCPNF001019", "RELAIS PORTET OUEST", *TE, "DC", 150, "FRHPCENF001019A"), place("FRHPCPNF000009", "RELAIS AJACCIO", *TE, "DC", 150, "FRHPCENF000009A", lat=41.9, lon=8.7),
    place("IE1", "Triel", "NW IECHARGE", "NW IECharge", "DC", 320, "FRIENE1"), place("FN1", "Aire", "FASTNED", "Fastned", "DC", 300, "FRFASE1"),
    place("BP1", "Relais", "BP PULSE", "bp pulse", "DC", 300, "FRBPPE1"),
    place("X", "Parking", "TOTALENERGIES CHARGING SERVICES", "Une ville", "AC", 22, "FRTCBE1")]


def generic(ident, provider, price, **extra):
    return {"id": ident, "provider": provider, "currency": "EUR", "countries": ["FR"], "operatorAliases": [provider], "networkAliases": [], "directOperatorOnly": True,
            "pricing": {"type": "rules", "rules": [{"scope": "allDay", "currency": "EUR", "pricePerKwh": price, **extra}]}}


LATE = {"afterMinutesThreshold": 60, "afterMinutesRate": .3, "afterMinutesComponent": "CONNECTED_TIME"}
MAIN = {"schemaVersion": 1, "directOffers": [generic("fastned-standard", "FASTNED", .61), generic("fastned-app", "FASTNED", .549), generic("bp-pulse-standard-0-44", "BP PULSE", .43),
        generic("bp-pulse-rapid-45-149", "BP PULSE", .46), generic("bp-pulse-ultra-150-400", "BP PULSE", .59), generic("iecharge-direct", "IECHARGE", .25), generic("pluginn-direct", "PLUG INN", .59, **LATE),
        generic("shell-recharge-card-fast", "SHELL RECHARGE", .64), generic("someone-else", "OTHER", .7)],
        "subscriptionOffers": [{**generic("fastned-gold", "FASTNED", .43), "monthlyFeeEur": 5.99}, generic("pluginn-chargepass-basic", "PLUG INN", .46, **LATE),
                               generic("pluginn-chargepass-intense", "PLUG INN", .39, **LATE), generic("totalenergies-charge-plus-zen", "TOTALENERGIES", .49)]}
IZIVIA = {"directOffers": [{"id": "m1", "provider": "IZIVIA MAMP direct", "currency": "EUR", "countries": ["FR"], "evseIds": ["FRMAMPE1"], "pricing": {"type": "kwh", "pricePerKwh": .38},
                            "metadata": {"officialTariffClass": "22kW AC", "officialPricePerKwhEur": .38}}]}


def settled(given=None):
    main, izivia, register = copy.deepcopy(MAIN), copy.deepcopy(IZIVIA), Register(STATIC)
    done, held = f.update(f.MAIN, main, given or cards(), register)
    done.update(f.update(f.IZIVIA, izivia, given or cards(), register)[0])
    return main, izivia, done, held


def rates(doc, code, part="directOffers"):
    return {o["provider"]: o["pricing"]["rules"] for o in doc[part] if code in o.get("evseIds", [])}


class French(unittest.TestCase):
    def test_brand_offers_take_the_card_price(self):
        main, izivia, done, _ = settled()
        offers = {o["id"]: o for part in ("directOffers", "subscriptionOffers") for o in main[part]}
        price = lambda i: offers[i]["pricing"]["rules"][0]["pricePerKwh"]
        self.assertEqual([price(i) for i in ("fastned-standard", "fastned-gold", "bp-pulse-ultra-150-400", "iecharge-direct", "someone-else")], [.62, .44, .6, .26, .7])
        self.assertEqual((offers["fastned-gold"]["monthlyFeeEur"], offers["pluginn-direct"]["pricing"]["rules"][0]["afterMinutesThreshold"]), (6.99, 45))
        self.assertEqual(izivia["directOffers"][0]["pricing"]["pricePerKwh"], .39)
        self.assertEqual(set(done), set(TARIFFS))
        self.assertEqual(settled()[0], main)
        again = copy.deepcopy(main)
        f.update(f.MAIN, again, cards(), Register(STATIC))
        self.assertEqual(again, main)

    def test_a_brand_keeps_the_name_of_the_register(self):
        main, _, _, held = settled()
        offer = next(o for o in main["directOffers"] if o["id"] == "iecharge-direct")
        self.assertEqual(offer["operatorAliases"], ["IECHARGE", "NW IECharge"])
        # The register has every brand but Plug Inn: the report says it, the others are quiet.
        self.assertEqual([k for k in held if "brand_absent" in k], ["pluginn_fr: brand_absent_from_register"])

    def test_shell_is_exact_and_leaves_other_posts_alone(self):
        main, _, _, held = settled()
        self.assertEqual({k: (v[0]["pricePerKwh"], v[0].get("sessionFeeEur")) for k, v in rates(main, "FRSRCE1").items()}, {"Shell Recharge direct": (.61, .35), "Shell Recharge carte bancaire": (.65, None)})
        self.assertEqual({v[0]["pricePerKwh"] for v in rates(main, "FRSRCE2").values()}, {.39})
        self.assertEqual((rates(main, "FRSRCE3"), rates(main, "FRUBIE4")), ({}, {}))
        self.assertNotIn("shell-recharge-card-fast", [o["id"] for o in main["directOffers"]])
        self.assertEqual(held["power_outside_grid"], 1)

    def test_totalenergies_stations(self):
        main = settled()[0]
        direct = lambda code: [(r.get("start"), r["pricePerKwh"], r["connectedTimeFreeMinutes"], r["connectedTimePerMinuteAfterFreeEur"]) for r in rates(main, code)["TotalEnergies direct"]]
        zen = lambda code: [r["pricePerKwh"] for r in rates(main, code, "subscriptionOffers").get("Charge+ Zen", [])]
        self.assertEqual([direct(f"FRHPCENF{n}A")[0][1:] for n in ("000001", "000002", "000003", "062247")], [(.65, 45, .5), (.55, 45, .5), (.59, 45, .5), (.49, 45, .5)])
        self.assertEqual([x[:2] for x in direct("FRHPCENF051024A")], [("14:00", .49), ("18:00", .65)])
        self.assertEqual([x[:2] for x in direct("FRHPCENF059983A")], [("22:00", .39), ("06:00", .65)])
        self.assertEqual((zen("FRHPCENF000001A"), zen("FRHPCENF000002A"), zen("FRHPCENF000009A"), zen("FRHPCENF051024A")), ([.5525], [], [], [.4165, .5525]))
        self.assertEqual((rates(main, "FRHPCENF001019A"), rates(main, "FRTCBE1")), ({}, {}))  # Two official prices, then another tariff.

    def test_unknown_station_list_shows_no_reduced_price(self):
        promo = copy.deepcopy(TARIFFS["totalenergies_promo_fr"])
        promo["stationLists"]["0"] = "f" * 64
        main, _, _, held = settled(cards(totalenergies_promo_fr=promo))
        self.assertEqual((rates(main, "FRHPCENF062247A"), held["new_station_list_to_read"]), ({}, 4))
        self.assertTrue(rates(main, "FRHPCENF000001A"))
        main, _, _, held = settled(cards(totalenergies_promo_fr={**TARIFFS["totalenergies_promo_fr"], "usual": .7}))
        self.assertEqual((rates(main, "FRHPCENF051024A"), held["official_pages_disagree"]), ({}, 4))

    def test_ionity_plans_follow_the_direct_price_of_each_plug(self):
        grid = {"direct": .55, "app": .52, "plans": {"motion": {"kwh": .39, "monthlyEur": 5.99}, "power": {"kwh": .31, "monthlyEur": 11.99}},
                "late": {"afterMinutes": 60, "eurPerMinute": .1, "startedBetween": ["06:00", "22:00"], "maximumEur": 50}}
        rule = lambda price, a, b, **late: {"scope": "timeWindow", "start": a, "end": b, "currency": "EUR", "pricePerKwh": price, **late}
        late = {"connectedTimeFreeMinutes": 60, "connectedTimePerMinuteAfterFreeEur": .1, "connectedTimeAfterFreeMaximumEur": 49.98}
        terms = lambda price, **change: {"type": "rules", "timeZone": "Europe/Paris", "priceSelectionBasis": "session_start_local_time",
                                         "rules": [rule(price, "00:00", "06:00"), rule(price, "06:00", "22:00", **{**late, **change}), rule(price, "22:00", "24:00")]}
        codes = {"FRIOYE400101": terms(.55), "FRIOYE400201": terms(.62), "FRIOYE400151": terms(.35), "FRIOYE400102": terms(.55, connectedTimeFreeMinutes=45), "FRIOYE400103": energy(.55)}
        served = [{"directOffers": [{"id": f"latest-ionity-direct-{n}", "evseIds": [code], "pricing": p} for n, (code, p) in enumerate(codes.items())] + [{"id": "latest-powerdot-direct-1", "evseIds": ["FRPD1E1"], "pricing": terms(.55)}]}]
        rows = [place(f"I{n}", f"IONITY {n}", "IONITY", "IONITY", "DC", 350, code) for n, code in enumerate([*codes, "FRIOYE400199"])]

        def written(tariff):
            doc, every = copy.deepcopy(MAIN), {"ionity_fr": {"url": "https://example.org/i", "fetchedAt": AT, "tariff": tariff}}
            _, held = f.update(f.MAIN, doc, every, Register(rows), f.taken_by(served), f.ionity_points(served))
            return doc, every, held
        doc, every, held = written(grid)
        found = {code: {name: {r["pricePerKwh"] for r in rules} for name, rules in rates(doc, code, "subscriptionOffers").items()} for code in (*codes, "FRIOYE400199", "FRPD1E1")}
        low, high = {"IONITY GO (application)": {.52}, "IONITY Motion": {.39}, "IONITY Power": {.31}}, {"IONITY GO (application)": {.59}, "IONITY Motion": {.44}, "IONITY Power": {.35}}
        self.assertEqual(found, {"FRIOYE400101": low, "FRIOYE400201": high, "FRIOYE400151": {}, "FRIOYE400102": {}, "FRIOYE400103": low, "FRIOYE400199": {}, "FRPD1E1": {}})
        self.assertEqual(held, {"ionity_fr: direct_price_outside_both_grids": 1, "ionity_fr: blocking_fee_differs_from_the_page": 1})
        self.assertEqual({(o["subscriptionId"], o["monthlyFeeEur"]) for o in doc["subscriptionOffers"] if "ionity" in o["id"]}, {("ionity-app", 0), ("ionity-motion", 5.99), ("ionity-power", 11.99)})
        self.assertEqual(rates(doc, "FRIOYE400201", "subscriptionOffers")["IONITY Motion"][1]["connectedTimeAfterFreeMaximumEur"], 49.98)
        self.assertEqual(c.engine_check({c.FR: doc}, every), {"ionity_fr": 9})
        # Another grid on the page: the motorway prices of the press no longer stand. Another direct price: nothing is left, without stopping the other cards.
        moved, _, held = written({**grid, "plans": {**grid["plans"], "power": {"kwh": .32, "monthlyEur": 11.99}}})
        self.assertEqual((rates(moved, "FRIOYE400101", "subscriptionOffers")["IONITY Power"][0]["pricePerKwh"], rates(moved, "FRIOYE400201", "subscriptionOffers")), (.32, {}))
        gone, every, held = written({**grid, "direct": .56})
        self.assertEqual(([o for o in gone["subscriptionOffers"] if "ionity" in o["id"]], held["ionity_fr" + f.NOTHING], c.engine_check({c.FR: gone}, every)), ([], 1, {}))

    def test_partial_reading_keeps_the_rest(self):
        some = {k: v for k, v in cards().items() if k in ("bppulse_fr", "totalenergies_fr")}
        main = copy.deepcopy(MAIN)
        f.update(f.MAIN, main, some, Register(STATIC))
        self.assertIn("shell-recharge-card-fast", [o["id"] for o in main["directOffers"]])
        self.assertIn("totalenergies-charge-plus-zen", [o["id"] for o in main["subscriptionOffers"]])
        # The TotalEnergies grid waits for its two companion pages, without stopping the other cards.
        self.assertEqual(set(c.merged({}, some)), {"bppulse_fr"})
        self.assertEqual(set(c.merged({}, cards())), set(TARIFFS))
        broken = copy.deepcopy(MAIN)
        broken["directOffers"].pop(0)
        with self.assertRaisesRegex(ValueError, "missing"):
            f.update(f.MAIN, broken, cards(), Register(STATIC))

    def test_real_engine(self):
        main, izivia, done, _ = settled()
        proof = c.engine_check({c.FR: main, c.IZIVIA: izivia}, cards())
        self.assertEqual(set(proof), set(TARIFFS) - {"totalenergies_promo_fr", "totalenergies_zen_fr"})
        next(o for o in main["directOffers"] if o["provider"] == "TotalEnergies direct")["pricing"]["rules"][0]["connectedTimeFreeMinutes"] = 60
        with self.assertRaisesRegex(ValueError, "engine check"):
            c.engine_check({c.FR: main, c.IZIVIA: izivia}, cards())

    def test_publication_then_global_rebuild(self):
        every = {**base.cards(), **cards(), **british.cards()}
        every["fastned_fr"]["tariff"] = {**TARIFFS["fastned_fr"], **british.cards()["fastned_fr"]["tariff"]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def tree():
                files = base.Cards().tree(root)
                old = json.loads(files[c.RENEWALS])
                files.update({c.FR: encode(MAIN), c.IZIVIA: encode(IZIVIA), c.FR_STATIC: gzip.compress(json.dumps(STATIC).encode(), mtime=0), **{p: encode({"directOffers": []}) for p in f.ELSEWHERE}, c.RENEWALS: encode(old),
                              uk.STATIC: gzip.compress(json.dumps(british.SNAPSHOT).encode(), mtime=0), uk.REGISTRY: encode({"sources": [{"id": "uk-production-open-feeds"}]})})
                for p, b in files.items():
                    (root / p).parent.mkdir(parents=True, exist_ok=True)
                    (root / p).write_bytes(b)
                raw = encode({"engine": "e" * 64, "files": {p: sha(b) for p, b in files.items()}})
                (root / c.DATA).write_bytes(raw)
                (root / c.POINTER).write_bytes(encode({"revision": "a" * 40, "manifestSha256": sha(raw)}))
                return files
            before = tree()
            with mock.patch.object(c, "newest", return_value=(every, [9])), mock.patch.object(c.go, "newest", return_value=None):
                c.evaluate(root, "e" * 64, c.evaluate(root, "e" * 64), True)
            served = {p: (root / p).read_bytes() for p in {*before, uk.MAIN}}
            self.assertEqual([s["id"] for s in json.loads(served[uk.REGISTRY])["sources"]], ["uk-production-open-feeds", uk.ROW])
            row = next(r for r in json.loads(served[c.RENEWALS])["sources"] if r["id"] == c.FR_ROW)
            self.assertEqual((row["countries"], row["served"]["sourceRetrievedAt"]), (["FR"], AT))
            tree()
            digests = lambda files: {p: sha(b) for p, b in files.items()}
            report = retain(root, digests(served), digests(before), served.__getitem__)
            self.assertEqual(set(report), {c.IT, c.CH, c.FR, c.IZIVIA, c.RENEWALS, uk.MAIN, uk.REGISTRY})
            for p in (c.FR, c.IZIVIA, c.RENEWALS, uk.MAIN, uk.REGISTRY):
                self.assertEqual((root / p).read_bytes(), served[p])


if __name__ == "__main__":
    unittest.main()
