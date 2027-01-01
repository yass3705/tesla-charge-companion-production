import json, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import abroad_official_cards as abroad
import uk_official_cards as uk

grid = lambda *tiers, **more: {"zones": {"all": [{"kind": kind, "over": over, "upTo": to, "prices": prices} for kind, over, to, prices in tiers]}, "plans": {}, "currency": "EUR", **more}
area = lambda price: [{"kind": "AC", "over": 0, "upTo": 44, "prices": {"direct": {"kwh": price}}}]
TARIFFS = {
    "totalenergies_nl": {"zones": {"Zuidwest": area(.38), "Zuidwest: Westland": area(.37), "Friesland": area(.41), "Rotterdam": area(.39), "Amsterdam": area(.45), "Den Haag": [{**area(.71)[0], "kind": "DC", "upTo": 400}]}, "plans": {}, "currency": "EUR"},
    "interparking_be": {**grid(("AC", 0, 22.2, {"direct": {"kwh": .6, "sessionFee": .4, "perMinute": .01}, "pcard": {"kwh": .55}})), "plans": {}},
    "allego_be": grid(("DC", 20, 400, {"direct": {"kwh": .75, "afterUnknown": True}, "plus": {"kwh": .49, "afterUnknown": True}}), plans={"plus": {"monthlyEur": 9.99}}),
    "electrip_it": grid(("AC", 0, 44, {"direct": {"kwh": .75}, "app": {"kwh": .6}}), ("DC", 20, 75, {"direct": {"kwh": .8}, "app": {"kwh": .65}})),
    "chargebrussels_be": grid(("AC", 0, 22.2, {"app": {"kwh": .55, "minimumKwh": 5, "afterUnknown": True}})),
    "iplanet_it": grid(("AC", 0, 22.2, {"app": {"kwh": .6}}), ("DC", 49, 1000, {"direct": {"kwh": .79}, "app": {"kwh": .74}})),
    "fastway_it": grid(("DC", 40, 1000, {"direct": {"kwh": .88, "afterUnknown": True}})),
    "acciona_es": grid(("AC", 0, 22.2, {"direct": {"kwh": .35}}), ("DC", 24, 1000, {"direct": {"kwh": .55}})),
    "totalenergies_gb": {"zones": {"all": [{"kind": "AC", "over": 6.9, "upTo": 22.2, "prices": {"direct": {"hours": [{"from": "07:00", "to": "20:00", "kwh": .68}, {"from": "20:00", "to": "07:00", "kwh": .64}], "afterUnknown": True}}}],
                                   "Camden V1": [{"kind": "AC", "over": 6.9, "upTo": 22.2, "prices": {"direct": {"kwh": .5, "afterUnknown": True}}}], "Camden V2": [{"kind": "AC", "over": 6.9, "upTo": 22.2, "prices": {"direct": {"kwh": .46, "afterUnknown": True}}}]},
                         "plans": {}, "currency": "GBP", "postcodes": {"Camden V1": ["NW6 3AE", "NW3 3EJ"], "Camden V2": ["NW3 5RA", "NW3 3EJ"]}},
    "eranovum_es": grid(("DC", 25, 30, {"app": {"hours": [{"from": "09:00", "to": "16:00", "kwh": .4}, {"from": "16:00", "to": "09:00", "kwh": .42}], "idle": {"graceMinutes": 30, "eurPerMinute": .25}}})),
    "pogo_gb": {**grid(("AC", 0, 44, {"direct": {"kwh": .56}}), ("DC", 20, 400, {"direct": {"kwh": .65}})), "currency": "GBP"},
}
CARDS = {k: {"url": f"https://example.org/{k}", "fetchedAt": "2026-12-26T14:00:00Z", "tariff": t} for k, t in TARIFFS.items()}
rate = lambda *prices, **odd: [{"rateId": "r", "ratePolicy": "adHoc", "currency": "EUR", "taxIncluded": False, "taxRate": 21, "priceType": {"kwh": "pricePerKWh", "flat": "flatRate", "min": "pricePerMinute"}[k], "value": v, **odd} for k, v in prices]


def belgian(operator, code, kind, kw, prices, city="Gent", place=None, postcode="9000"):
    return {"id": "L" + code, "operator": operator, "brand": place or operator, "postcode": postcode, "city": city, "stations": [{"operator": operator, "evses": [
        {"id": code, "currentType": kind.lower(), "connectors": [{"maxPowerW": kw * 1000}], "prices": prices}]}]}


BELGIUM = [
    belgian("Interparking", "BE-IPK-E1", "AC", 11, rate(("flat", .3305), ("min", .0082), ("kwh", .4959))),
    belgian("Interparking", "BE-IPK-E2", "AC", 11, rate(("flat", .3306), ("min", .0083), ("kwh", .2397))),  # Cheaper than the free card.
    belgian("Interparking", "BE-IPK-E3", "AC", 11, []),
    belgian("Allego", "BEALLEGO1", "DC", 150, rate(("min", 0), ("min", .2066), ("kwh", .62))),
    belgian("IONITY", "BEIOYE1", "DC", 350, rate(("kwh", .6198), ("min", .0826))),
    belgian("CenEnergy", "BE-CEN-E1", "AC", 22, rate(("flat", .5), ("kwh", .65))),
    belgian("Shell Recharge", "BE-SHE-E1", "AC", 22, rate(("kwh", .4628), ("min", 0))),
    belgian("Plain", "BE-PLA-E1", "AC", 22, rate(("kwh", .4))),  # Already served by the adapter of the register.
    belgian("MobilityPlus", "BE-MOB-E1", "AC", 22, rate(("kwh", .5), ("min", .01))),
    belgian("Eneco", "BE-ENE-E1", "AC", 22, rate(("flat", 0))),
    belgian("Eneco", "BE-ENE-E2", "AC", 22, rate(("kwh", .3), ("kwh", .5))),
    belgian("TotalEnergies", "BE-TCB-E1", "AC", 22, [], place="67 Av. Mostinck", postcode="1150"), belgian("TotalEnergies", "BE-TCB-E2", "AC", 22, [], place="STOCK MOW 2", postcode="1000"), belgian("TotalEnergies", "BE-TCB-E3", "AC", 22, []),
    belgian("Foreign", "BE-FOR-E1", "AC", 22, rate(("kwh", .3), ("flat", 1), taxRate=6)),
]
dutch = lambda n, address, kind="AC", kw=11, rules=(), operator="TotalEnergies": [f"NL:{n}", "x", address, 1, 2, operator, 1, "unknown", [["p", "l", kind, kw, 1, list(rules)]], "d", ""]
FILES = {
    "snapshot-inputs/BE/manifest.json": {"pages": [{"canonicalPath": "data/belgium/pages/nap-belgium-000000.json.gz"}]},
    "snapshot-inputs/BE/pages/nap-belgium-000000.json.gz": {"locations": BELGIUM},
    "snapshot-inputs/NL/runtime/all.json.gz": [dutch(1, "1 A, 2611 AB, Delft"), dutch(2, "1 A, 2671 AB, Naaldwijk"), dutch(3, "1 A, 8911 AB, Leeuwarden"), dutch(4, "1 A, 3011 AB, Rotterdam"), dutch(5, "1 A, 3511 AB, Utrecht"),
                                               dutch(6, "1 A, 2611 AB, Delft", rules=[1]), dutch(7, "1 A, 2511 AB, Den Haag"), dutch(8, "somewhere"), dutch(9, "1 A, 1011 AB, Amsterdam", operator="Other"), dutch(10, "1 A, 1012 AB, Amsterdam")],
    abroad.DATA + "italy-static/all.json.gz": [["i", "n", "a", 1, 2, "Electrip Italy S.r.l.", 1, [], [["g", "l", "AC", 22, 2, [], ["IT*ELE*E1", "IT*ELE*E2"]], ["h", "l", "DC", 100, 1, [], ["IT*ELE*E3"]]]],
                                             ["j", "n", "a", 1, 2, "IPLANET SPA", 1, [], [["k", "l", "DC", 150, 1, [], ["IT*IPE*E1"]], ["m", "l", "DC", 22.13, 1, [], ["IT*IPE*E2"]]]], ["o", "n", "a", 1, 2, "FastWay Spa SB", 1, [], [["p", "l", "DC", 60, 1, [], ["IT*FWY*E1"]]]]],
    abroad.DATA + "spain-static/all.json.gz": [["s", "n", "a", 1, 2, "Eranovum E-Mobility", 1, [], [["ES*ERA*E1", "l", "DC", 30, 1, [["priced"]], []], ["ES*ERA*E2", "l", "DC", 40, 1, [], []], ["ES*ER4*E3", "l", "DC", 30, 1, [], []]]],
                                             ["t", "n", "a", 1, 2, "ACCIONA Recarga", 1, [], [["ES*ARE*E1", "l", "AC", 22, 1, [["priced"]], []], ["ES*ARE*E2", "l", "DC", 50, 1, [], []]]]],
}
build = lambda country, taken=frozenset(): abroad.build(country, CARDS, FILES.__getitem__, taken)
short = lambda doc: {(o["provider"], tuple(o.get("evseIds") or o["stationIds"])): o["pricing"]["rules"][0]["pricePerKwh"] for part in ("directOffers", "subscriptionOffers") for o in doc[part]}


class Abroad(unittest.TestCase):
    def test_belgian_register_is_read_whole_or_not_at_all(self):
        doc, done, held, _ = build("BE")
        self.assertEqual(short(doc), {
            ("Interparking", ("BE-IPK-E1",)): .6, ("Interparking", ("BE-IPK-E2",)): .29, ("Interparking direct", ("BE-IPK-E3",)): .6, ("Interparking Pcard+ (gratuite)", ("BE-IPK-E1", "BE-IPK-E3")): .55,
            ("TotalEnergies (application ChargeEurope)", ("BE-TCB-E1",)): .55, ("Allego", ("BEALLEGO1",)): .75, ("Allego Plus", ("BEALLEGO1",)): .49, ("IONITY", ("BEIOYE1",)): .75, ("CenEnergy", ("BE-CEN-E1",)): .7865, ("Shell Recharge", ("BE-SHE-E1",)): .56, ("MobilityPlus", ("BE-MOB-E1",)): .605})
        self.assertEqual(done, {"register_be": 7, "interparking_be": 2, "allego_be": 1, "chargebrussels_be": 1})
        self.assertEqual({k: v for k, v in held.items() if k.startswith("register")}, {"register Eneco: register_without_energy_price": 1,
                                                                                         "register Eneco: several_prices_without_their_hours": 1, "register Foreign: register_price_not_understood": 1})
        rule = {o["provider"]: o["pricing"] for o in doc["directOffers"]}
        self.assertEqual((rule["CenEnergy"]["rules"][0]["sessionFeeEur"], rule["Interparking direct"]["rules"][0]["pricePerMinute"], rule["Allego"]["rules"][0].get("pricePerMinute")), (.605, .01, None))
        self.assertEqual(rule["TotalEnergies (application ChargeEurope)"]["rules"][0]["minimumSessionEur"], 2.75)
        self.assertEqual(rule["Allego"]["minuteFeeUnknown"], {"fromMinute": 0, "eurPerMinute": .25})  # Not the usual words of Allego.
        self.assertEqual(rule["MobilityPlus"]["rules"][0]["pricePerMinute"], .0121)
        self.assertEqual([r.get("connectedTimeFreeMinutes") for r in rule["IONITY"]["rules"]], [None, 60, None])
        self.assertEqual([o["monthlyFeeEur"] for o in doc["subscriptionOffers"]], [9.99])

    def test_luxembourg_by_network_and_by_day(self):
        chargy = lambda *p: grid(("AC", 0, 50, {"direct": {"kwh": p[0]}, "app": {"kwh": p[1]}}), ("DC", 50, 1000, {"direct": {"kwh": p[2]}, "app": {"kwh": p[3]}}))
        tariffs = {"chargy_lu": {**chargy(.568, .528, .62, .6185), "from": "2026-10-01", "next": {"from": "2027-01-01", **chargy(.59, .564, .6, .596)}},
                   "lidl_lu": grid(("AC", 0, 44, {"direct": {"kwh": .5}, "app": {"kwh": .45}})), "q8_lu": grid(("DC", 20, 1000, {"direct": {"kwh": .68}})), "aral_lu": grid(("DC", 20, 1000, {"app": {"kwh": .65}}))}
        cards = {k: {"url": f"https://example.org/{k}", "fetchedAt": "2026-12-28T14:00:00Z", "tariff": t} for k, t in tariffs.items()}
        rows = [[n, n, "a", 49.6, 6.1, who, 1, [], [[code, "l", kind, kw, 1, [], [code]]]] for n, (who, code, kind, kw) in enumerate((
            ("Chargy", "CP1-1", "AC", 22), ("Chargy OK", "CP2-1", "AC", 22), ("SuperChargy", "CP3-1", "DC", 400), ("Lidl", "LU*LDL*E1", "AC", 22), ("Q8 electric", "LU*Q8E*E1", "DC", 400), ("Aral pulse", "LU*BPE*E1", "DC", 300), ("SWIO", "LU*SWO*E1", "AC", 22)))]
        on = lambda day: abroad.build("LU", cards, {abroad.COUNTRIES["LU"][1]: rows}.__getitem__, frozenset(), day)
        doc, done, held, proofs = on("2026-12-31")
        same = {("Lidl direct", ("LU*LDL*E1",)): .5, ("Lidl Plus (application)", ("LU*LDL*E1",)): .45, ("Q8 electric direct", ("LU*Q8E*E1",)): .68, ("Aral pulse (application)", ("LU*BPE*E1",)): .65}
        # The page gives no price without an account for the partners' stations.
        self.assertEqual(short(doc), {**same, ("Chargy direct", ("CP1-1",)): .568, ("enodrive (application)", ("CP1-1", "CP2-1")): .528, ("Chargy direct", ("CP3-1",)): .62, ("enodrive (application)", ("CP3-1",)): .6185})
        self.assertEqual((done, held, {o["metadata"]["timeZone"] for o in doc["directOffers"]}), ({"chargy_lu": 3, "lidl_lu": 1, "q8_lu": 1, "aral_lu": 1}, {}, {"Europe/Luxembourg"}))
        self.assertEqual(short(on("2027-01-01")[0]), {**same, ("Chargy direct", ("CP1-1",)): .59, ("enodrive (application)", ("CP1-1", "CP2-1")): .564, ("Chargy direct", ("CP3-1",)): .6, ("enodrive (application)", ("CP3-1",)): .596})

    def test_portuguese_register_is_shown_with_tax_when_it_holds_the_whole_price(self):
        kwh, minute, start = "pricePerDeliveryUnit", "pricePerChargingTime", "flatRate"
        points = {"PT*GLP*E1": ("Galp", "AC", 22, {kwh: .6}), "PT*GLP*E2": ("Galp", "AC", 22, {start: .26, minute: .04}), "PT*EDP*E1": ("EDP", "AC", 22, {minute: .03, kwh: .24}), "PT*HLX*E1": ("Helexia", "DC", 150, {kwh: .53, minute: .12}),
                  "PT*ENA*E1": ("Enable Mobility", "DC", 150, {kwh: .42, minute: .16}), "PT*PWD*E1": ("Powerdot", "DC", 60, {kwh: .55}), "PT*PWD*E2": ("Powerdot", "AC", 22, {kwh: .39}), "PT*ATL*E1": ("Atlante", "DC", 60, {kwh: .49}),
                  "PT*ATL*E2": ("Atlante", "DC", 160, {kwh: .57}), "PT*MCH*E1": ("Continente", "DC", 60, {kwh: .37}), "PT*MCH*E2": ("Continente", "AC", 22, {kwh: .37}), "PT*KLC*E1": ("KLC", "DC", 60, {kwh: .5}),
                  "PT*ION*E1": ("IONITY", "DC", 350, {kwh: .51}), "PT*ION*E2": ("IONITY", "DC", 350, {})}
        places = [[code, code, "a", *((32.6, -16.9) if code == "PT*GLP*E1" else (38.7, -9.1)), who, 1, [], [[code, "l", kind, kw, 1, [], [code]]]] for code, (who, kind, kw, _) in points.items()]
        written = {code: [[kind, fee, "2026-12-01T00:00:00.000Z", ""] for kind, fee in p.items()] for code, (*_, p) in points.items() if p}
        written["PT*ION*E1"] = [[kwh, .4, "2026-01-01T00:00:00.000Z", "2026-12-31T00:00:00.000Z"], *written["PT*ION*E1"], [kwh, .9, "2027-02-01T00:00:00.000Z", ""]]
        tariffs = {"continente_pt": grid(("AC", 0, 22, {"app": {"kwh": .35}}), ("DC", 0, 120, {"app": {"kwh": .41}})), "atlante_pt": {**grid(), "next": {"from": "2027-01-01", **grid(("DC", 49, 1000, {"app": {"kwh": .6}}))}}}
        cards = {k: {"url": f"https://example.org/{k}", "fetchedAt": "2026-12-28T14:00:00Z", "tariff": t} for k, t in tariffs.items()}
        files = {abroad.COUNTRIES["PT"][1]: places, abroad.PRICES_PT: written}
        doc, done, held, proofs = abroad.build("PT", cards, files.__getitem__, frozenset(), "2026-12-31")
        same = {("Galp direct", ("PT*GLP*E1",)): .73, ("Helexia direct", ("PT*HLX*E1",)): .65, ("Enable Mobility direct", ("PT*ENA*E1",)): .52, ("Powerdot direct", ("PT*PWD*E1",)): .68, ("Atlante direct", ("PT*ATL*E2",)): .7, ("IONITY direct", ("PT*ION*E1",)): .63,
                ("Continente direct", ("PT*MCH*E1",)): .46, ("Continente Plug&Charge (application)", ("PT*MCH*E1",)): .41, ("Continente Plug&Charge (application)", ("PT*MCH*E2",)): .35}
        self.assertEqual(short(doc), same)
        self.assertEqual((done["register_pt"], done["continente_pt"], {o["provider"] for o in doc["directOffers"] if o["pricing"].get("postChargeFeeUnknown")}), (7, 2, {"Helexia direct", "Enable Mobility direct"}))
        self.assertEqual({k: v for k, v in held.items() if k.startswith("register")}, {"register Galp: share_of_the_operator_only": 1, "register EDP: share_of_the_operator_only": 1, "register Powerdot: other_amount_on_the_page_of_the_operator": 1,
                         "register Atlante: other_amount_on_the_page_of_the_operator": 1, "register Continente: other_amount_on_the_page_of_the_operator": 1, "register KLC: whole_price_not_confirmed": 1})
        self.assertEqual({o["metadata"].get("source") for o in doc["directOffers"] if "Continente" in o["provider"]}, {"Registre national du Portugal et site Continente"})
        self.assertEqual(short(abroad.build("PT", cards, files.__getitem__, frozenset(), "2027-01-01")[0]), {**same, ("myAtlante (application)", ("PT*ATL*E1", "PT*ATL*E2")): .6})
        ran = subprocess.run(["node", str(ROOT / "scripts/verify_official_cards.cjs")], input=json.dumps({"cards": {"continente_pt": cards["continente_pt"]}, "samples": proofs}), text=True, capture_output=True)
        self.assertEqual(ran.returncode, 0, ran.stderr[-900:])

    def test_minutes_of_the_belgian_register(self):
        def said(operator, *prices):
            raw = [{"priceGroupIndex": i, "priceType": p["priceType"], "value": p["value"], **({"timeBasedApplicability": {"fromMinute": at}} if at is not None else {})} for i, (p, at) in enumerate(
                (rate((kind, value))[0], at) for kind, value, at in prices)]
            for p in raw:
                p["priceType"] = {"value": p["priceType"]}
            evse = {"prices": rate(*((kind, value) for kind, value, _ in prices)), "statusRaw": {"energyRateUpdate": [{"energyPrice": raw}]}}
            terms = abroad.register_terms({"operator": operator, "prices": abroad.register_prices(evse)})
            abroad.engine_terms(terms, "Europe/Brussels")
            return {k: v for k, v in terms.items() if k != "kwh"}
        kwh, twice = ("kwh", .5, None), lambda price, at: [("min", price, at)] * 2
        self.assertEqual(said("PluginCompany", kwh, ("kwh", .5, 60), *twice(.1, 60)), {"late": [{"afterMinutes": 60, "eurPerMinute": .121}]})
        self.assertEqual(said("50five", kwh, *twice(.03, None)), {"perMinute": .0363})
        self.assertEqual(said("TotalEnergies", kwh, *twice(0, None), *twice(.3306, 30)), {"late": [{"afterMinutes": 30, "eurPerMinute": .4}]})
        self.assertEqual(said("ENGIE Vianeo", kwh, ("min", 0, 0), ("min", .01, 240)), {"minuteUnknown": {"afterMinutes": 240, "eurPerMinute": .0121}})
        self.assertEqual(said("MobilityPlus", kwh, ("min", .1835, None)), {"minuteUnknown": {"afterMinutes": 0, "eurPerMinute": .222}})
        self.assertEqual(said("Allego", kwh, ("min", 0, 0), ("min", .2066, 45), ("min", 0, 345)), {"late": [{"afterMinutes": 45, "eurPerMinute": .25, "untilMinutes": 345, "phase": "idle"}]})
        self.assertEqual(said("Allego", kwh, *twice(0, 0), *twice(.0413, 360), *twice(0, 1800)), {"late": [{"afterMinutes": 360, "eurPerMinute": .05, "untilMinutes": 1800, "from": "07:00", "to": "23:00"}]})
        self.assertEqual(said("Allego", kwh, ("min", 0, None), ("min", .0413, 300)), {"late": [{"afterMinutes": 300, "eurPerMinute": .05, "untilMinutes": 1740, "from": "07:00", "to": "23:00"}]})
        self.assertEqual(said("PluginCompany", *twice(.12, None)), {"perMinute": .1452})
        for prices in ([kwh, ("kwh", .7, 60)], [("kwh", .5, 60)], [("min", .12, None)], [kwh, ("min", .1, None), ("min", .2, 60)], [("kwh", 1.4, None)]):
            with self.assertRaises(abroad.Held, msg=str(prices)):
                said("PluginCompany", *prices)

    def test_the_city_page_says_which_minutes_the_register_means_in_antwerp(self):
        """0.73 EUR/kWh and 0.25 EUR/min in both places: the page adds that they start ten minutes after charging."""
        cards = {"antwerp_be": {**CARDS["interparking_be"], "tariff": grid(("DC", 50, 150, {"direct": {"kwh": .73, "idle": {"graceMinutes": 10, "eurPerMinute": .25}}}))}}
        kwh, minute = .73 / 1.21, .25 / 1.21
        same, dearer = rate(("kwh", kwh), ("min", minute)), rate(("kwh", .79 / 1.21), ("min", minute))
        places = [belgian("TotalEnergies", "BE-TCB-E1", "DC", 150, same, "Antwerpen", postcode="2600"), belgian("TotalEnergies", "BE-TCB-E2", "DC", 150, dearer, "Antwerpen", postcode="2600"),
                  belgian("TotalEnergies", "BE-TCB-E3", "DC", 150, same, "Brecht", postcode="2960"), belgian("TotalEnergies", "BE-TCB-E4", "AC", 22, same, "Antwerpen", postcode="2600")]
        files = {**FILES, "snapshot-inputs/BE/pages/nap-belgium-000000.json.gz": {"locations": places}}
        doc, done, _, _ = abroad.build("BE", cards, files.__getitem__, frozenset())
        by = {e: o["pricing"] for o in doc["directOffers"] for e in o["evseIds"]}
        self.assertEqual((by["BE-TCB-E1"]["postChargeFee"], by["BE-TCB-E1"].get("minuteFeeUnknown")), ({"graceMinutes": 10, "eurPerMinute": .25}, None))
        self.assertTrue(all("minuteFeeUnknown" in by[e] for e in ("BE-TCB-E2", "BE-TCB-E3", "BE-TCB-E4")))
        self.assertEqual(done["antwerp_be"], 1)

    def test_dutch_areas_come_from_the_address(self):
        doc, done, held, _ = build("NL")
        self.assertEqual(short(doc), {("TotalEnergies direct", ("NL:national:NL:1",)): .38, ("TotalEnergies direct", ("NL:national:NL:2",)): .37, ("TotalEnergies direct", ("NL:national:NL:3",)): .41,
                                      ("TotalEnergies direct", ("NL:national:NL:4",)): .39, ("TotalEnergies direct", ("NL:national:NL:10",)): .45})
        self.assertEqual({k.split(": ")[1]: v for k, v in held.items()}, {"area_without_published_tariff": 1, "already_priced_by_the_operator": 1, "power_outside_grid": 1, "town_not_settled": 1})
        self.assertTrue(all(o["connectorKinds"] == ["AC"] for o in doc["directOffers"]))

    def test_exact_points_of_italy_and_spain(self):
        doc, _, held, _ = build("IT", {"ITELEE2"})
        self.assertEqual(short(doc), {("Electrip direct", ("IT*ELE*E1",)): .75, ("Electrip (inscription gratuite)", ("IT*ELE*E1",)): .6,
                                      ("IPlanet (carte bancaire)", ("IT*IPE*E1",)): .79, ("IPlanet (application)", ("IT*IPE*E1",)): .74, ("FastWay direct", ("IT*FWY*E1",)): .88})  # E2 has its price in another file.
        self.assertEqual(held, {"electrip_it: already_priced_by_the_operator": 2, "electrip_it: power_outside_grid": 1, "iplanet_it: power_outside_grid": 1})
        self.assertEqual(short(build("ES")[0]), {("ACCIONA Recarga", ("ES*ARE*E2",)): .55, ("Eranovum (application)", ("ES*ER4*E3",)): .4})  # E1 is priced by the register.
        self.assertEqual(short(build("ES", {"ESER4E3", "ESAREE2"})[0]), {})

    def test_ways_to_pay_at_one_point_share_one_page(self):
        doc = build("BE")[0]
        pages = {o["provider"]: o["metadata"].get("source") for o in doc["directOffers"] if o["evseIds"][0].startswith("BE-IPK-E1")}
        self.assertEqual(pages, {n: "Registre national belge et site Interparking" for n in ("Interparking", "Interparking Pcard+ (gratuite)")})
        doc["directOffers"][-1]["metadata"]["source"] = "elsewhere"
        doc["directOffers"][-1]["evseIds"] = ["BE-IPK-E1"]
        with self.assertRaisesRegex(ValueError, "different pages"):
            abroad.one_page(doc)

    def test_a_rebuild_keeps_the_application_away_from_the_points_of_the_spanish_register(self):
        import gzip, tempfile
        from unittest import mock
        import stage_official_cards as c, test_official_cards as base, test_spain_official_cards as register
        from retain_official_cards import retain
        card = {"eranovum_es": {**CARDS["eranovum_es"], "runId": 7, "artifactId": 9}}
        static = abroad.COUNTRIES["ES"][1]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def tree(points, listed=("ES*ERA*E1", "ES*ERA*E3")):
                files = base.Cards().tree(root)
                files.update({static: gzip.compress(json.dumps([["s", "n", "a", 1, 2, "Eranovum E-Mobility", 1, [], [[e, "l", "DC", 30, 1, [], []] for e in listed]]]).encode(), mtime=0),
                              uk.REGISTRY: c.encode({"sources": []}), **register.tree(a=[register.offer(p, .35, "Eranovum") for p in points])})
                for p, b in files.items():
                    (root / p).parent.mkdir(parents=True, exist_ok=True)
                    (root / p).write_bytes(b)
                raw = c.encode({"engine": "e" * 64, "files": {p: c.sha(b) for p, b in files.items()}})
                (root / c.DATA).write_bytes(raw)
                (root / c.POINTER).write_bytes(c.encode({"revision": "a" * 40, "manifestSha256": c.sha(raw)}))
                return files
            before = tree(["ERA*E1"])
            with mock.patch.object(c, "newest", return_value=({**base.cards(), **card}, [9])), mock.patch.object(c.go, "newest", return_value=None):
                c.evaluate(root, "e" * 64, c.evaluate(root, "e" * 64), True)
            path = abroad.COUNTRIES["ES"][0]
            served = {p: (root / p).read_bytes() for p in {*before, path}}
            self.assertEqual([o["evseIds"] for o in json.loads(served[path])["directOffers"]], [["ES*ERA*E3"]])
            rebuilt = tree([])  # A global build starts without the newest offers of the register: they come back at its end.
            digests = lambda files: {p: c.sha(b) for p, b in files.items()}
            retain(root, digests(served), digests(rebuilt), served.__getitem__)
            self.assertEqual((root / path).read_bytes(), served[path])
            rebuilt = tree([], ("ES*ERA*E1", "ES*ERA*E9"))  # Nor with the same stations, when the register could not be read.
            retain(root, digests(served), digests(rebuilt), served.__getitem__, spanish_served=True)
            self.assertEqual((root / path).read_bytes(), served[path])

    def test_a_rebuild_settles_the_spanish_offers_that_are_served(self):
        import tempfile
        from unittest import mock
        import stage_official_cards as c, test_official_cards as base, test_spain_official_cards as register
        from retain_official_cards import retain
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def tree(price):
                files = {**base.Cards().tree(root), **register.tree(a=[register.offer("A", price)])}
                for p, b in files.items():
                    (root / p).parent.mkdir(parents=True, exist_ok=True)
                    (root / p).write_bytes(b)
                raw = c.encode({"engine": "e" * 64, "files": {p: c.sha(b) for p, b in files.items()}})
                (root / c.DATA).write_bytes(raw)
                (root / c.POINTER).write_bytes(c.encode({"revision": "a" * 40, "manifestSha256": c.sha(raw)}))
                return files
            before = tree(.3)
            with mock.patch.object(c, "newest", return_value=({**base.cards(), register.s.ID: register.CARD}, [9])), mock.patch.object(c.go, "newest", return_value=None):
                c.evaluate(root, "e" * 64, c.evaluate(root, "e" * 64), True)
            served = {p: (root / p).read_bytes() for p in before}
            tile = register.s.FOLDER + "offers_40_-3.json.gz"
            self.assertNotEqual(served[tile], before[tile])
            digests = lambda files: {p: c.sha(b) for p, b in files.items()}
            rebuilt = digests(tree(.5234))  # The register could not be read: the build holds older offers, at other amounts.
            with self.assertRaisesRegex(ValueError, "no Repsol"):
                retain(root, digests(served), rebuilt, served.__getitem__)
            self.assertNotIn(tile, retain(root, digests(served), rebuilt, served.__getitem__, spanish_served=True))

    def test_every_price_in_the_real_engine(self):
        proofs = [p for c in abroad.COUNTRIES for p in build(c)[3]]
        evse = lambda code, kind, kw: {"evse_id": code, "connectors": [{"power_type": kind, "max_electric_power": kw * 1000}]}
        doc, done, held = uk.build(CARDS, {"sources": [{"name": "PoGo Charge", "locations": [{"id": 1, "evses": [evse("GB*POG*E1", "DC", 50), evse("GB*POG*E2", "AC_3_PHASE", 22), evse("GB*POG*E3", "AC", 200)]}]}]})
        self.assertEqual((done, held, short(doc)), ({"pogo_gb": 2}, {"pogo_gb: power_outside_grid": 1}, {("PoGo", ("GB*POG*E1",)): .65, ("PoGo", ("GB*POG*E2",)): .56}))
        proofs += uk.samples(doc, CARDS)
        london = lambda n, city, postcode: {"id": n, "city": city, "postal_code": postcode, "evses": [evse(f"GB*BPL*E{n}", "AC", 22)]}
        doc, done, held = uk.build(CARDS, {"sources": [{"name": "TotalEnergies", "locations": [london(*x) for x in ((1, "Islington", "N1 1AA"), (2, "Camden", "NW6 3AE"), (3, "Camden", "NW3 5RA"), (4, "Camden", "NW3 3EJ"), (5, "Camden", "N1C 4BN"), (6, "Birmingham", "B1 1AA"))]}]})
        self.assertEqual(short(doc), {("TotalEnergies direct", ("GB*BPL*E1",)): .68, ("TotalEnergies direct", ("GB*BPL*E2",)): .5, ("TotalEnergies direct", ("GB*BPL*E3",)): .46})
        self.assertEqual(held, {"totalenergies_gb: station_not_settled_in_the_lists_of_camden": 2, "totalenergies_gb: parking_fee_beside": 1})
        proofs += uk.samples(doc, CARDS)
        run = lambda: subprocess.run(["node", str(ROOT / "scripts/verify_official_cards.cjs")], input=json.dumps({"cards": CARDS, "samples": proofs}), text=True, capture_output=True)
        ran = run()
        self.assertEqual(ran.returncode, 0, ran.stderr[-900:])
        self.assertEqual(sum(json.loads(ran.stdout).values()), len(proofs))
        next(p for p in proofs if p["offer"]["provider"] == "IONITY")["terms"].pop("startedBetween")
        self.assertNotEqual(run().returncode, 0)

    def test_routes_replace_themselves(self):
        once = abroad.add_routes({"sources": [{"id": "other"}]}, ["BE", "NL"])
        self.assertEqual(abroad.add_routes(once, ["BE", "NL"]), once)
        self.assertEqual([(s["id"], s.get("path")) for s in once["sources"]], [("other", None), ("be-official-tariff-cards", "data/v9/belgium-official-offers.json"), ("nl-official-tariff-cards", "data/v9/netherlands-official-offers.json")])


if __name__ == "__main__":
    unittest.main()
