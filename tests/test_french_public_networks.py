import copy, json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import french_official_cards as f
import french_public_networks as n
import stage_official_cards as c
from fr_latest_direct_sources import Held, Register

AT = "2026-12-26T04:20:00Z"
day = lambda minutes, rate, **more: {"afterMinutes": minutes, "eurPerMinute": rate, "from": "07:00", "to": "22:00", **more}
tier = lambda kind, a, b, **prices: {"kind": kind, "over": a, "upTo": b, "prices": prices}
TARIFFS = {
    "reveo_fr": {"zones": {"12": [tier("AC", 0, 50, direct={"kwh": .4, "late": [day(120, .1)], "maximum": 75}, abonnement={"kwh": .32, "late": [day(180, .075)], "maximum": 75})],
                           "46": [tier("AC", 0, 50, direct={"kwh": .4, "late": [day(180, .1)]}), tier("DC", 50.5, 400, direct={"kwh": .59, "late": [day(30, .12)]})]}, "plans": {"abonnement": {"monthlyEur": 1.5}}},
    "mobive_fr": {"zones": {"33 64": [tier("DC", 21, 39, direct={"kwh": .5, "startedKwh": True, "late": [{"afterMinutes": 90, "eurPerMinute": .12}], "maximum": 90}, abonnement={"kwh": .4, "startedKwh": True, "late": [day(90, .1)]})]},
                  "plans": {"abonnement": {"annualEur": 18}}},
    "ouestcharge_fr": {"zones": {"22": [tier("AC", 0, 22.2, direct={"kwh": .4, "sessionFee": 1, "late": [day(300, .2, maximumEur=50)]}), tier("DC", 40, 51, direct={"kwh": .55, "sessionFee": 1, "late": [{"afterMinutes": 60, "eurPerMinute": .2, "maximumEur": 50}]})]}, "plans": {}},
    "morbihan_fr": {"zones": {"all": [tier("AC", 0, 49, direct={"kwh": .4, "perMinute": .025, "late": [{"afterMinutes": 480, "eurPerMinute": 5 / 60, "stepMinutes": 60}]})]}, "plans": {}},
    "te80_fr": {"zones": {"station with a 22 kW point": [tier("AC", 0, 22, direct={"kwh": .45, "late": [{"afterMinutes": 120, "eurPerMinute": .012, "from": "09:00", "to": "19:00"}, {"afterMinutes": 120, "eurPerMinute": .003, "from": "19:00", "to": "09:00"}]})],
                          "station up to 7 kW": [tier("AC", 0, 7.5, direct={"kwh": .45})], "fast station": [tier("DC", 49, 50, direct={"kwh": .55})]}, "plans": {}},
    "ardenne_fr": {"zones": {"all": [tier("AC", 0, 7.5, direct={"perMinute": 1.1 / 60})]}, "plans": {}},
    "aube_fr": {"zones": {"all": [tier("AC", 0, 60, direct={"kwh": .5, "unitWh": 6000})]}, "plans": {}},
    "evadea_fr": {"zones": {"motorway": [tier("DC", 0, 99.9, direct={"kwh": .48, "startedKwh": True, "idle": {"graceMinutes": 5, "blockMinutes": 15, "blockEur": 6}})],
                            "elsewhere": [tier("DC", 29.9, 59.9, direct={"kwh": .47, "startedKwh": True, "idle": {"graceMinutes": 5, "blockMinutes": 15, "blockEur": 5}})]}, "plans": {}},
    "sey_fr": {"zones": {"all": [tier("DC", 29, 37, direct={"kwh": .46, "late": [{"afterMinutes": 0, "eurPerMinute": 4 / 60, "from": "08:00", "to": "20:00"}, {"afterMinutes": 0, "eurPerMinute": 1 / 60, "from": "20:00", "to": "08:00"}]}, bank={"kwh": .46, "late": [{"afterMinutes": 0, "eurPerMinute": 4 / 60}]})]}, "plans": {}},
    "syder_fr": {"zones": {"all": [tier("AC", 0, 50, direct={"kwh": .35, "idle": {"graceMinutes": 30, "eurPerMinute": 4 / 60, "exempt": ["22:00", "07:00"]}})]}, "plans": {}},
    "soregies_fr": {"zones": {"all": [tier("AC", 0, 22.2, direct={"hours": [{"from": a, "to": b, "kwh": p} for a, b, p in (("12:00", "17:00", .36), ("17:00", "22:00", .41), ("22:00", "07:00", .36), ("07:00", "12:00", .41))], "sessionFee": .99, "late": [{"afterMinutes": 420, "eurPerMinute": .01}]})]}, "plans": {}},
    "sigeif_fr": {"zones": {"all": [tier("AC", 0, 22.2, direct={"kwh": .39, "late": [{"afterMinutes": 180, "eurPerMinute": .05, "nightCap": {"from": "20:00", "to": "08:00", "eur": 4}}]})]}, "plans": {}},
    "tarnais_fr": {"zones": {"all": [tier("DC", 50.5, 400, direct={"hours": [{"from": "07:00", "to": "21:00", "kwh": .55}, {"from": "21:00", "to": "07:00", "kwh": .38}], "late": [{"afterMinutes": 45, "eurPerMinute": .4}]})]}, "plans": {}},
    "larecharge_fr": {"zones": {"all": [tier("AC", 10.9, 22.2, direct={"late": [{"afterMinutes": 0, "eurPerMinute": .1, "from": "07:00", "to": "22:00"}, {"afterMinutes": 0, "eurPerMinute": .025, "from": "22:00", "to": "07:00"}], "maximum": 50})]}, "plans": {}},
    "qwello_fr": {"points": [{"prices": {"direct": {"kwh": .3, "late": [{"afterMinutes": 0, "eurPerMinute": .02, "nightCap": {"eur": 3.6, "from": "21:00", "to": "07:00"}}]}}, "evses": ["FRQWCE1", "FRQWCE2", "FRQWCE9"]},
                             {"prices": {"direct": {"kwh": .12}}, "evses": ["FRQWCE3"]}], "plans": {}},
    "modulo_fr": {"zones": {"all": [tier("AC", 0, 25, direct={"kwh": .4, "late": [{"afterMinutes": 240, "eurPerMinute": .07, "from": "08:00", "to": "20:00"}]})]}, "plans": {}},
}
CARDS = {k: {"url": f"https://example.org/{k}", "fetchedAt": AT, "tariff": t, "runId": 1, "artifactId": 2} for k, t in TARIFFS.items()}


def place(code, where, *groups, operator="X", brand="Y"):
    return [code, code, where, 47.0, 2.0, operator, "", [], [["g", "s", kind, power, 1, [], [evse]] for kind, power, evse in groups], "", brand]


ROWS = [place("a", "1 rue 12000 RODEZ, 12202", ("AC", 22.1, "FR*S12*E1")), place("b", "46000 CAHORS", ("AC", 22, "FRRVEE2"), ("DC", 150, "FRRVEE3")), place("b2", "46000 CAHORS", ("AC", 22, "FRRVEE4")),
        place("c", "12000 RODEZ, 46001", ("AC", 22, "FRRVEE5")), place("d", "33000 BORDEAUX", ("DC", 36, "FRMBIE1")), place("e", "22000 SAINT-BRIEUC", ("AC", 22, "FRS22E1"), ("DC", 50, "FRS22E2"), ("DC", 50, "FRS22E3")),
        place("f", "56000 VANNES", ("AC", 18, "FRS56E1")), place("g", "80000 AMIENS", ("AC", 22, "FRS80E1")), place("h", "80000 AMIENS", ("AC", 7.4, "FRS80E2")), place("i", "08000", ("AC", 7.4, "FRFR1E1"), brand="Ardenne Métropole global"),
        place("j", "08000", ("AC", 7.4, "FRFR1E2"), brand="Reims"), place("k", "10000 TROYES", ("AC", 22, "FRS10E1")), place("l", "A31 - Aire de Dijon 21490 BROGNON", ("DC", 50, "FREVAE1")), place("m", "4 Rue Renan 22700 PERROS", ("DC", 50, "FREVAE2")),
        place("n", "78000", ("DC", 36, "FRY03E1")), place("o", "69000", ("AC", 22, "FRS69E1")), place("p", "86000", ("AC", 22, "FRSRGE1"), operator="SORÉGIES"), place("q", "86000", ("AC", 22, "FRSRGE2"), operator="INDELEC"),
        place("r", "92000", ("AC", 7.4, "FRSIGE1")), place("s", "81000 ALBI", ("DC", 96, "FRS81E1"), ("AC", 36, "FRS81E2")), place("t", "13000", ("AC", 22, "FRM13E1")), place("u", "37000", ("AC", 17, "FRS37E1"), operator="MODULO ENERGIES"),
        place("q", "35150", ("AC", 22, "FRQWCE1"), ("AC", 22, "FRQWCE2"), ("AC", 22, "FRQWCE3")),
        place("v", "Rue de la Gare 88000 Épinal", ("AC", 17, "FRS88E1"), operator="MODULO ENERGIES"), place("w", "51100 REIMS", ("AC", 17, "FRS51E1"), operator="MODULO ENERGIES")]
OLD = {"directOffers": [{"id": "sigeif-7-22", "provider": "SIGEIF direct"}, {"id": "other", "provider": "Other"}], "subscriptionOffers": []}


def served(taken=frozenset(), cards=CARDS):
    doc = copy.deepcopy(OLD)
    done, held = f.exact(doc, cards, Register(ROWS), taken)
    return doc, done, held


def price(doc, code, part="directOffers"):
    return {o["provider"]: o["pricing"] for o in doc[part] if code in o.get("evseIds", [])}


class Networks(unittest.TestCase):
    def test_every_network_is_exact(self):
        doc, done, held = served()
        self.assertEqual(set(done), set(TARIFFS))
        self.assertEqual([o["id"] for o in doc["directOffers"] if not o["id"].startswith(f.MINE)], ["other"])
        for code in ("FRRVEE2", "FRRVEE5", "FRFR1E2", "FRSRGE2", "FRS81E2", "FRS88E1", "FRS51E1"):
            self.assertEqual(price(doc, code), {}, code)
        self.assertEqual(held, {"reveo_fr: normal_socket_on_a_fast_station": 1, "reveo_fr: department_not_settled": 1, "qwello_fr: absent_from_the_register": 1, "tarnais_fr: power_outside_grid": 1, "modulo_fr: town_with_its_own_card": 1})
        self.assertEqual({k: price(doc, "FREVAE" + k)["e-Vadea direct"]["postChargeFee"]["blockEur"] for k in "12"}, {"1": 6, "2": 5})
        self.assertEqual((len(price(doc, "FRS80E1")["Territoire d'Énergie Somme direct"]["rules"]), len(price(doc, "FRS80E2")["Territoire d'Énergie Somme direct"]["rules"])), (3, 1))
        self.assertEqual(set(price(doc, "FRY03E1")), {"SEY Ma Borne direct", "SEY Ma Borne carte bancaire"})
        fees = {o["provider"]: o["monthlyFeeEur"] for o in doc["subscriptionOffers"]}
        self.assertEqual(fees, {"Révéo Abonné": 1.5, "Mobive Abonné": 1.5})
        again = copy.deepcopy(doc)
        f.exact(again, CARDS, Register(ROWS), frozenset())
        self.assertEqual(again, doc)

    def test_a_point_already_priced_by_its_operator_is_left_alone(self):
        doc, _, held = served(f.taken_by([{"directOffers": [{"evseIds": ["FR*S22*E2"]}]}]))
        self.assertEqual((price(doc, "FRS22E2"), held["ouestcharge_fr: already_priced_by_the_operator"]), ({}, 1))

    def test_real_engine_counts_the_published_terms(self):
        doc, _, _ = served()
        proof = c.engine_check({c.FR: doc}, CARDS)
        self.assertEqual(set(proof), set(TARIFFS))
        for change in (lambda p: p["rules"][0].update(pricePerKwh=.3), lambda p: p.update(maximumTotalEur=60)):
            wrong = copy.deepcopy(doc)
            change(next(o for o in wrong["directOffers"] if o["provider"] == "Révéo direct" and "FR*S12*E1" in o["evseIds"])["pricing"])
            with self.assertRaisesRegex(ValueError, "equals no published price"):
                c.engine_check({c.FR: wrong}, CARDS)

    def test_unknown_terms_are_refused(self):
        with self.assertRaisesRegex(ValueError, "not understood"):
            n.pricing({"kwh": .4, "surprise": 1})
        with self.assertRaisesRegex(ValueError, "not understood"):
            n.pricing({"sessionFee": 1})
        with self.assertRaisesRegex(ValueError, "not understood"):
            n.pricing({"late": [day(60, .1)], "sessionFee": 1})
        self.assertEqual(n.pricing({"kwh": .4, "sessionFee": 1, "late": [day(300, .2, maximumEur=50)]})["verifiedTimeBands"], [.4, [[420, 1320, 18000, 12, None]], 1, 50])
        with self.assertRaises(Held):
            n.pricing({"kwh": .4, "late": [day(300, .2, maximumEur=50), day(60, .1)]})
        with self.assertRaises(Held):
            n.pricing({"kwh": .4, "late": [day(60, .1)], "idle": {"graceMinutes": 1, "eurPerMinute": .1}})

    def test_grids_of_the_second_wave(self):
        """Prices by the hour, day of the week and minute, fees that only count after charging, and the places with their own card."""
        week, idle = [1, 2, 3, 4, 5], [{"afterMinutes": 240, "eurPerMinute": .05, "phase": "idle"}]
        tariffs = {
            "lidl_fr": {"zones": {"all": [tier("DC", 20, 400, direct={"kwh": .39, "afterUnknown": True})]}, "plans": {}},
            "saemes_fr": {"zones": {"all": [tier("AC", 0, 22.2, direct={"hours": [{"from": "08:00", "to": "20:00", "kwh": .5, "perMinute": .02, "days": week}, {"from": "08:00", "to": "20:00", "kwh": .4, "days": [0, 6]}, {"from": "20:00", "to": "08:00", "kwh": .3}]})]}, "plans": {}},
            "emotum_fr": {"zones": {"all": [tier("DC", 100, 400, direct={"kwh": .75}, abonnement={"kwh": .49})]}, "plans": {"abonnement": {"monthlyEur": 10}}},
            "sowatt_fr": {"zones": {"all": [tier("AC", 0, 22.2, direct={"kwh": .4, "late": idle})]}, "plans": {}},
            "dream_fr": {"zones": {"all": [tier("DC", 20, 400, direct={"kwh": .5, "idle": {"graceMinutes": 0, "hours": [{"from": "08:00", "to": "20:00", "eurPerMinute": .2}, {"from": "20:00", "to": "08:00", "eurPerMinute": .05}]}})]}, "plans": {}},
            "easycharge_fr": {"zones": {f"{where}, {speed} station": [tier("AC", 0, 60, direct={"kwh": cost})] for where, speed, cost in (("usual", "normal", .41), ("usual", "fast", .51), ("71", "normal", .42), ("05", "normal", .43))}, "plans": {}},
            "metropolis_fr": {"zones": {"all": [tier("AC", 0, 60, direct={"kwh": .44}, abonnement={"kwh": .33})], "Neuilly": [tier("AC", 0, 60, direct={"kwh": .45})], "Express": [tier("DC", 99, 400, direct={"kwh": .6})]}, "plans": {"abonnement": {"monthlyEur": 9}}},
            "moduloepinal_fr": {"zones": {"all": [tier("AC", 0, 25, direct={"kwh": .29})]}, "plans": {}},
            "indigo_fr": {"zones": {"usual": [tier("AC", 0, 22.2, carte={"kwh": .45, "sessionFee": .49, "late": [{"afterMinutes": 600, "eurPerMinute": .05}]})], "own": [tier("AC", 0, 22.2, carte={"kwh": .3, "perMinute": .03})]}, "plans": {}},
            "effia_fr": {"zones": {"all": [tier("AC", 0, 400, direct={"kwh": .4, "sessionFee": 1.5})]}, "stations": ["Parking gare d'Étampes P+R - EFFIA"], "plans": {}},
            "cagmetz_fr": {"zones": {"all": [tier("AC", 0, 25, direct={"startedKwh": True, "hours": [{"from": "08:00", "to": "20:00", "kwh": .4}, {"from": "20:00", "to": "08:00", "kwh": .3}]})]}, "plans": {}}}
        cards = {k: {"url": "https://example.org", "fetchedAt": AT, "tariff": t, "runId": 1, "artifactId": 2} for k, t in tariffs.items()}
        rows = [place("t", "36 rue Friant 75014 Paris", ("DC", 240, "FREMOE1"), ("AC", 22, "FREMOE2")), place("u", "20000 AJACCIO", ("DC", 240, "FREMOE3")), place("a", "95000", ("DC", 150, "FRLDLE1")), place("b", "75000", ("AC", 22, "FRSAEE1")), place("c", "38000", ("AC", 22, "FRSWSE1")), place("d", "59000", ("DC", 150, "FRDREE1")), place("e", "69000 LYON", ("AC", 22, "FRECHE1")),
                place("f", "69000 LYON", ("AC", 43, "FRECHE2"), ("DC", 50, "FRECHE3")), place("g", "71100 CHALON", ("AC", 22, "FRECHE4")), place("h", "71003 MACON", ("AC", 22, "FRECHE5")), place("i", "05000 GAP", ("AC", 22, "FRECHE6")), place("j", "05100 BRIANCON", ("AC", 22, "FRECHE7")),
                place("k", "92200 NEUILLY", ("AC", 22, "FRMGPE1")), place("l", "93000", ("AC", 22, "FRMGPE2")), place("m", "93000", ("DC", 150, "FRMGPE3")), place("n", "92200 NEUILLY", ("DC", 150, "FRMGPE4")),
                place("o", "88000 Épinal", ("AC", 17, "FRS88E1"), operator="MODULO ENERGIES"), place("p", "88100 SAINT-DIE", ("AC", 17, "FRS88E2"), operator="MODULO ENERGIES"), ["s", "Parking Gare d'Etampes P+R - EFFIA", *place("s", "91150", ("AC", 7.4, "FRP01E1"), brand="EFFIA STATIONNEMENT")[2:]], ["t", "Parking de Dijon - DIVIAPARK", *place("t", "21000", ("AC", 7.4, "FRP01E2"), brand="EFFIA STATIONNEMENT")[2:]],
                place("q", "57000 METZ", ("AC", 22, "FRCAGE1"), brand="Ville de Metz"), place("r", "57000", ("AC", 22, "FRCAGE2"), brand="Another")]
        for n, lat in enumerate((47.3941, 47.44, 47.5), 1):  # In Tours, next to it, and away from it.
            rows.append([f"z{n}", "INDIGO", "37000", lat, .6848, *place("z", "", ("AC", 7.4, f"FRPKGE{n}"), operator="GROUPE INDIGO")[5:]])
        doc = copy.deepcopy(OLD)
        done, held = f.exact(doc, cards, Register(rows), f.taken_by([{"directOffers": [{"evseIds": ["FRPKGE3"]}]}]))
        found = {code: next((p["rules"][0]["pricePerKwh"] for p in [*price(doc, code).values(), *price(doc, code, "subscriptionOffers").values()]), None) for _, _, _, _, _, _, _, _, groups, *_ in rows for g in groups for code in g[6]}
        self.assertEqual(found, {"FREMOE1": .75, "FREMOE2": None, "FREMOE3": None, "FRLDLE1": .39, "FRSAEE1": found["FRSAEE1"], "FRSWSE1": .4, "FRDREE1": .5, "FRECHE1": .41, "FRECHE2": .51, "FRECHE3": None, "FRECHE4": .42, "FRECHE5": None, "FRECHE6": .43, "FRECHE7": None, "FRMGPE1": .45, "FRMGPE2": .44, "FRMGPE3": .6,
                                 "FRMGPE4": None, "FRS88E1": .29, "FRS88E2": None, "FRPKGE1": .3, "FRPKGE2": None, "FRPKGE3": .45, "FRP01E1": .4, "FRP01E2": None, "FRCAGE1": .4, "FRCAGE2": None})
        self.assertEqual(held, {"emotum_fr: power_outside_grid": 1, "indigo_fr: next_to_a_town_with_its_own_price": 1, "effia_fr: car_park_not_in_the_list": 1, "easycharge_fr: power_outside_grid": 1, "easycharge_fr: commune_with_its_own_tariff": 2, "metropolis_fr: express_station_in_neuilly": 1})
        self.assertEqual(list(price(doc, "FRLDLE1")), ["Lidl sans l'application (carte bancaire)"])
        self.assertEqual([(o["provider"], o["monthlyFeeEur"]) for o in doc["subscriptionOffers"]], [("E-Motum Abonné", 10), ("INDIGO Recharge À la Carte", 0), ("INDIGO Recharge À la Carte", 0), ("Métropolis Recharge Abonné", 9)])
        proof = c.engine_check({c.FR: doc}, cards)
        self.assertEqual(set(proof), set(tariffs))
        cards["sowatt_fr"]["tariff"]["zones"]["all"][0]["prices"]["direct"]["late"][0]["eurPerMinute"] = .1
        with self.assertRaisesRegex(ValueError, "equals no published price"):
            c.engine_check({c.FR: doc}, cards)

    def test_prices_of_the_time_plugged_in(self):
        """Lyon, Nice, WiiiZ and Haute-Marne, on the points whose zone is known, against the published terms."""
        day = lambda start, end, *tiers: {"from": start, "to": end, "tiers": [list(t) for t in tiers]}
        night = {"from": "20:00", "to": "08:00", "flat": 6, "extraKwh": {"over": 15, "eurPerKwh": .38}}
        dark = {"from": "23:00", "to": "07:00", "flat": 3}
        late = [{"afterMinutes": 180, "eurPerMinute": .16, "from": "08:30", "to": "20:00", "phase": "idle"}]
        fast = tier("DC", 49, 51, direct={"kwh": .4})
        tariffs = {
            "grandlyon_fr": {"zones": {"all": [tier("AC", 0, 24.1, direct={"stay": [day("08:00", "20:00", (0, .1, 1)), night]})]}, "plans": {}},
            "wiiiz_fr": {"zones": {"urban": [tier("AC", 0, 22.2, direct={"stay": [day("07:00", "23:00", (0, 3, 60), (60, 2, 30)), dark]}), fast],
                                   "other": [tier("AC", 0, 22.2, direct={"stay": [day("07:00", "23:00", (0, 3, 60), (60, 3, 60), (240, 2, 30)), dark]}), fast]}, "plans": {}},
            "nice_fr": {"zones": {"all": [tier("AC", 0, 22.2, direct={"stay": [day("08:00", "20:00", (0, 3.5, 60), (60, 4, 60), (180, 5, 60), (300, 7, 60)), {**day("20:00", "08:00", (0, 2, 60)), "cap": 12}], "stayFromPlugIn": True})]}, "plans": {}},
            "sded52_fr": {"zones": {"all": [tier("AC", 0, 22.2, direct={"kwh": .49, "startedKwh": True, "idle": {"graceMinutes": 0, "connectedMinutes": 150, "blockMinutes": 15, "blockEur": 2, "exempt": ["21:00", "08:00"]}})]}, "plans": {}},
            "cagpompey_fr": {"zones": {"all": [tier("AC", 0, 29.9, direct={"startedKwh": True, "hours": [{"from": "08:30", "to": "20:00", "kwh": .27, "perMinute": .025}, {"from": "20:00", "to": "08:30", "kwh": .25}], "late": late}),
                                               tier("DC", 30, 400, direct={"kwh": .45, "startedKwh": True, "perMinute": .025, "late": late})]}, "plans": {}}}
        cards = {k: {"url": "https://example.org", "fetchedAt": AT, "tariff": t, "runId": 1, "artifactId": 2} for k, t in tariffs.items()}
        rows = [place("a", "69000 LYON", ("AC", 22, "FRGLYE1")), place("b", "06000", ("AC", 22, "FRWIZEABNN1")), place("c", "06000", ("AC", 22, "FRWIZEZZZZ1"), ("DC", 50, "FRWIZEZZZZ2")),
                place("d", "06000 NICE", ("AC", 22, "FRM06ENICE1")), ["e", "Nice - Vauban  P+R", *place("e", "66 rue Roquebillière 06300 Nice", ("AC", 22, "FRM06ENICE2"))[2:]],
                place("f", "52000", ("AC", 22, "FRS52E1")), place("g", "54340", ("AC", 22, "FRCAGE1"), ("DC", 60, "FRCAGE2"), brand="AIP Pompey")]
        doc = copy.deepcopy(OLD)
        _, held = f.exact(doc, cards, Register(rows), frozenset())
        self.assertEqual({k: v for k, v in held.items() if not k.endswith(f.NOTHING)}, {"wiiiz_fr: zone_not_settled": 1, "nice_fr: park_and_ride": 1})
        kind = lambda code: next((p["type"] for p in price(doc, code).values()), None)
        self.assertEqual([kind(c) for c in ("FRGLYE1", "FRWIZEABNN1", "FRWIZEZZZZ1", "FRWIZEZZZZ2", "FRM06ENICE1", "FRM06ENICE2", "FRS52E1", "FRCAGE1", "FRCAGE2")],
                         ["stay_schedule", "stay_schedule", None, "rules", "stay_schedule", None, "rules", "rules", "rules"])
        self.assertEqual(set(c.engine_check({c.FR: doc}, cards)), set(tariffs))
        for key, change in (("grandlyon_fr", lambda t: t["stay"][1].update(flat=7)), ("nice_fr", lambda t: t["stay"][0]["tiers"][1].__setitem__(1, 4.5)), ("sded52_fr", lambda t: t["idle"].update(connectedMinutes=120))):
            other = copy.deepcopy(cards)
            change(next(iter(other[key]["tariff"]["zones"].values()))[0]["prices"]["direct"])
            with self.subTest(key), self.assertRaisesRegex(ValueError, "equals no published price"):
                c.engine_check({c.FR: doc}, other)
        with self.assertRaisesRegex(ValueError, "not understood"):
            n.pricing({"stay": [night], "kwh": .4})

    def test_stations_whose_class_only_the_kept_list_settles(self):
        hour, normal = {"afterMinutes": 840, "eurPerMinute": .2 / 60, "stepMinutes": 60}, [day(180, .08, to="21:00"), {"afterMinutes": 180, "eurPerMinute": .02, "from": "21:00", "to": "07:00"}]
        parking = lambda eur: {"kwh": .38, "late": [{"afterMinutes": 1440, "eurPerMinute": round(eur / 1440, 6), "stepMinutes": 1440}]}
        whole = lambda kwh, late: {"kwh": kwh, "startedKwh": True, "late": late}
        tariffs = {
            "passpass_fr": {"zones": {"normal": [tier("AC", 0, 44, direct=whole(.38, normal))], "normal and rapid": [tier("AC", 0, 44, direct=whole(.38, normal)), tier("DC", 20, 200, direct=whole(.51, [{"afterMinutes": 90, "eurPerMinute": .4}]), abonne=whole(.44, [{"afterMinutes": 90, "eurPerMinute": .2}]))],
                                      "long stay": [tier("AC", 0, 44, direct=whole(.38, [hour]))]}, "plans": {"abonne": {"monthlyEur": 0}}},
            "lyonairport_fr": {"zones": {"P2": [tier("AC", 0, 7.5, direct=parking(5))], "P5": [tier("AC", 0, 7.5, direct=parking(1))]}, "plans": {}},
            "gmob_fr": {"zones": {"all": [tier("DC", 20, 30, direct={"kwh": .58, "late": [{"afterMinutes": 120, "eurPerMinute": .1}]})]}, "plans": {}},
            "montsaintmichel_fr": {"zones": {"all": [tier("AC", 7, 22.2, direct={"kwh": .45, "afterUnknown": True})]}, "plans": {}},
            "metpark_fr": {"zones": {"all": [tier("AC", 0, 7.5, abonnement={"hours": [{"from": "08:00", "to": "20:00", "kwh": .4}, {"from": "20:00", "to": "08:00", "kwh": .35}], "idle": {"graceMinutes": 30, "eurPerMinute": .04, "exempt": ["20:00", "08:00"]}})]}, "plans": {"abonnement": {"monthlyEur": 5}}}}
        cards = {k: {"url": "https://example.org", "fetchedAt": AT, "tariff": t, "runId": 1, "artifactId": 2} for k, t in tariffs.items()}
        lists = json.loads((ROOT / "config/french-tariff-zones.json").read_text())["passpass_fr"]["zones"]
        named = lambda code, name, evse, kw, brand="Y": [code, name, *place(code, "x", ("AC", kw, evse), brand=brand)[2:]]
        rows = [place(lists["normal"][0], "x", ("AC", 22, "FRH01E1")), place(lists["normal and rapid"][0], "x", ("DC", 25, "FRH01E2")), place(lists["long stay"][0], "x", ("AC", 7, "FRH01E3")), place("FRH01P99999999", "x", ("AC", 22, "FRH01E4")),
                named("FRHXWP05682", "Aéroport de Lyon - P2", "FRHXWEADLP20011", 7), named("FRHXWP03054", "Aéroport de Lyon - P5 Libre-Service", "FRHXWEADLP5LS0011", 7), named("FRHXWP05687", "Aéroport de Lyon - PR3", "FRHXWEADLPR30011", 7),
                place("m", "x", ("AC", 2.3, "FRETIE50042A311"), ("AC", 22, "FRETIE50042A11")), named("b", "METPARK | TotalEnergies | Parking Arena", "FRHXWEMETARE0011", 7),
                place("g", "x", ("DC", 24, "FRGOBEIES1"), brand="SYNDICAT MIXTE D'ELECTRICITE DE LA GUADELOUPE (SY.MEG)"), place("h", "x", ("DC", 24, "FRGOBEIES2"), brand="SUPERMARCHE")]
        doc = copy.deepcopy(OLD)
        _, held = f.exact(doc, cards, Register(rows), frozenset())
        self.assertEqual({k: v for k, v in held.items() if not k.endswith(f.NOTHING)}, {"passpass_fr: station_class_not_settled": 1, "lyonairport_fr: station_class_not_settled": 1, "montsaintmichel_fr: power_outside_grid": 1})
        self.assertEqual({o["subscriptionId"]: (o["evseIds"], o["monthlyFeeEur"]) for o in doc["subscriptionOffers"] if o["subscriptionId"].startswith(("passpass", "charge-metpark"))},
                         {"passpass-electrique-abonne": (["FRH01E2"], 0), "charge-metpark": (["FRHXWEMETARE0011"], 5)})
        self.assertEqual([len(price(doc, code)) for code in ("FRH01E1", "FRH01E2", "FRH01E3", "FRH01E4", "FRHXWEADLP20011", "FRHXWEADLP5LS0011", "FRHXWEADLPR30011", "FRETIE50042A311", "FRETIE50042A11", "FRHXWEMETARE0011", "FRGOBEIES1", "FRGOBEIES2")],
                         [1, 1, 1, 0, 1, 1, 0, 0, 1, 0, 1, 0])
        self.assertEqual(set(c.engine_check({c.FR: doc}, cards)), set(tariffs))


if __name__ == "__main__":
    unittest.main()
