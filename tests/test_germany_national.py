import gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_germany_national as g
from build_germany_runtime_tiles import canonical_bytes
from retain_germany_national import retain
from stage_verified_uk_pcpr import encode, sha

AT = "2026-12-25T04:30:00Z"
AC, DC = ("IEC_62196_T2", "AC_3_PHASE", 22000), ("IEC_62196_T2_COMBO", "DC", 150000)


def tariff(*parts, tax="NO"):
    """Each part: (type, price[, from second[, to second]])."""
    rows = [{"price_components": [{"type": t, "price": p, **({"tax_included": tax == "YES", "taxes": [{"name": "VAT", "percentage": "19"}]} if tax else {})}],
             **({"restrictions": dict(zip(("min_duration", "max_duration"), rest))} if rest else {})} for t, p, *rest in parts]
    return {"currency": "EUR", "elements": rows, **({"tax_included": tax} if tax else {})}


def place(ref, lat, operator, *evses, **more):
    return {"original_id": ref, "name": ref, "address": "Weg 1", "city": "Ulm", "postal_code": "89073", "coordinates": [lat, 10.0], "operator": {"name": operator},
            "evses": [{"id": e, "connectors": [{"standard": s, "type": t, "power": kw}]} for e, (s, t, kw) in evses], **more}


def feed(tariffs, places, **links):
    return {"name": "x", "offer": "https://mobilithek.info/offers/1", "licence": "cc-zero", "updatedAt": AT, "tariffs": tariffs, "locations": places,
            "links": [{"tariff": t, "audience": "AD_HOC_PAYMENT", "evses": e} for t, e in links.items()]}


def document():
    return {"retrievedAt": AT, "feeds": {
        "datex2_enbw": feed({"fast": tariff(("ENERGY", .64705882), ("TIME", 12.10084034, 1800)), "slow": tariff(("ENERGY", .57142857), ("TIME", 6.05042017, 7200))},
                            [place("1", 48.0, "ENBW", ("DE*EBW*E1*1", DC), ("DE*EBW*E1*2", AC))], fast=["DE*EBW*E1*1"], slow=["DE*EBW*E1*2"]),
        "datex2_chargecloud": feed({"day": tariff(("ENERGY", .49), ("TIME", 4.8, 14460), ("TIME", 4.8, 14460), ("TIME", 0), ("TIME", 0), tax=None),
                                    "night": tariff(("ENERGY", .49), ("TIME", 6, 14460), ("TIME", 6, 14460), *[("TIME", 0)] * 6, tax=None),
                                    "cap": tariff(("FLAT", 1), ("ENERGY", .45), ("TIME", 0), ("TIME", 4.8, 14400), ("TIME", 0, 27900), tax=None)},
                                   [place("2", 48.1, "Stadtwerke Stuttgart GmbH", ("DE*SWS*E1", AC)), place("3", 48.2, "Stadtwerke Bonn", ("DE*BON*E1", AC)), place("4", 48.5, "ecowerk", ("DE*ECO*E1", AC))],
                                   day=["DE*SWS*E1"], night=["DE*BON*E1"], cap=["DE*ECO*E1"]),
        "datex2_e_clearing_net": feed({"ac": tariff(("ENERGY", .403), ("TIME", 0), ("FLAT", 0)), "dc": tariff(("ENERGY", .504), ("TIME", 0), ("FLAT", 0))},
                                      [place("5", 48.3, "Ladenetz", ("DESWDE1", AC), ("DESWDE2", DC), owner="Stadtwerke Düsseldorf AG")], ac=["DESWDE1", "DESWDE2"], dc=["DESWDE1", "DESWDE2"]),
        "datex2_ecomovement": feed({"two": tariff(("ENERGY", .4), ("ENERGY", .5)), "other": tariff(("ENERGY", .9))},
                                   [place("6", 48.4, "Mer Germany", ("DE*MER*E1", AC)), place("7", 48.0, "ENBW", ("DE*EBW*E1*1", DC)), place("8", 48.6, "Tesla", ("DE*TSL*E1", DC))], two=["DE*MER*E1"], other=["DE*EBW*E1*1", "DE*TSL*E1"])}}


def site(ident, lat, operator, evses=(), points=2, kw=150.0):
    return {"id": ident, "countryCode": "DE", "operator": operator, "coordinates": {"latitude": lat, "longitude": 10.0}, "evseIds": list(evses), "sourceStationIds": ["bnetza:" + ident], "declaredChargePoints": points,
            "maxConnectionPowerKw": kw, "service": {"state": "unknown"}, "pricing": {"rankable": False}}


STORED = {"countryCode": "DE", "dataset": "x", "sites": [site("a", 48.0, "EnBW mobility+ AG und Co.KG"), site("b", 48.0001, "Allego GmbH"), site("c", 48.1002, "Stadtwerke Stuttgart GmbH", points=1, kw=22.0),
          site("d", 48.2, "Stadt Bonn", ["DEBONE1"], 1, 22.0), site("e", 48.3, "Stadtwerke Düsseldorf AG"), site("f", 48.4015, "Mer Germany GmbH")]}


class Germany(unittest.TestCase):
    def test_prices_go_to_exact_points(self):
        sites, made, summary = g.compile_germany(document(), STORED)
        by = {e: o for o in made["directOffers"] for e in o["evseIds"]}
        rule = lambda e: by[e]["pricing"]["rules"][0]
        self.assertEqual(rule("DE*EBW*E1*1"), {"scope": "allDay", "pricePerKwh": .77, "connectedTimeFreeMinutes": 30, "connectedTimePerMinuteAfterFreeEur": .24})
        self.assertEqual((rule("DE*EBW*E1*2")["pricePerKwh"], by["DE*EBW*E1*2"]["connectorKinds"], by["DE*EBW*E1*2"]["provider"]), (.68, ["AC"], "EnBW"))
        self.assertEqual(rule("DE*SWS*E1"), {"scope": "allDay", "pricePerKwh": .49, "connectedTimeFreeMinutes": 240, "connectedTimePerMinuteAfterFreeEur": .08})
        self.assertEqual((by["DEBONE1"]["pricing"]["postChargeFeeUnknown"], rule("DEBONE1")), (True, {"scope": "allDay", "pricePerKwh": .49}))
        self.assertEqual(by["DE*ECO*E1"]["pricing"]["verifiedTimeBands"], [.45, [[0, 1440, 14400, 4.8, 27900]], 1])
        self.assertEqual([(rule(e)["pricePerKwh"], by[e]["provider"]) for e in ("DESWDE1", "DESWDE2")], [(.48, "Stadtwerke Düsseldorf AG"), (.6, "Stadtwerke Düsseldorf AG")])
        self.assertFalse({"DE*MER*E1", "DE*TSL*E1"} & set(by))
        self.assertEqual(g.engine_check(made, document()), {"prices": 7})
        by["DE*SWS*E1"]["pricing"]["rules"][0]["pricePerKwh"] = .39
        with self.assertRaises((ValueError, StopIteration)):
            g.engine_check(made, document())

    def test_stations(self):
        sites, _, summary = g.compile_germany(document(), STORED)
        by = {s["id"]: s for s in sites}
        self.assertEqual((by["a"]["evseIds"], by["a"]["nativeConnectorProfiles"]["DE*EBW*E1*2"]), (["DE*EBW*E1*1", "DE*EBW*E1*2"], {"kind": "AC", "powerKw": 22}))
        self.assertEqual((by["b"], by["d"]["evseIds"], by["f"]), (STORED["sites"][1], ["DEBONE1"], STORED["sites"][5]))
        self.assertEqual(summary["locations"], {"charging point already served": 1, "new station": 1, "same operator 100 to 250 m away: left out": 1, "same operator, same place": 3})
        [new] = [s for s in sites if s["id"].startswith("afir:")]
        self.assertEqual((new["operator"], new["evseIds"]), ("ecowerk", ["DE*ECO*E1"]))
        again, _, second = g.compile_germany(document(), {**STORED, "sites": sites})
        self.assertEqual((again, second["newStations"]), (sites, 0))

    def test_the_plug_of_a_point_holds_at_both_stations_that_list_it(self):
        twice = {**STORED, "sites": [*STORED["sites"], site("twin", 49.0, "Other", ["DE*EBW*E1*2", "DE*OLD*E1"])]}
        by = {s["id"]: s for s in g.compile_germany(document(), twice)[0]}
        named = [s for s in by.values() if "DE*EBW*E1*2" in s["evseIds"]]
        self.assertTrue(named and all(s["nativeConnectorProfiles"]["DE*EBW*E1*2"] == {"kind": "AC", "powerKw": 22} for s in named))
        self.assertNotIn("DE*OLD*E1", by["twin"]["nativeConnectorProfiles"])

    def test_refusals(self):
        refuse = lambda text, t, uid="datex2_ecomovement": self.assertRaisesRegex(g.Unsupported, text, g.pricing, t, uid)
        refuse("no energy price", tariff(("FLAT", 0), ("TIME", 0)))
        refuse("depends on the hour", tariff(("ENERGY", .3), ("ENERGY", .5)))
        refuse("tax basis", tariff(("ENERGY", .5), tax=None))
        refuse("without type", tariff(("ENERGY", .5), (None, 7.2)))
        refuse("implausible", tariff(("ENERGY", 45)))
        refuse("currency", {**tariff(("ENERGY", .5)), "currency": "CHF"})
        self.assertTrue(g.pricing(tariff(("ENERGY", .5), ("TIME", 6, 14400), ("TIME", 0, 14400)), "datex2_wirelane")["postChargeFeeUnknown"])
        _, made, _ = g.compile_germany(document(), STORED)
        small = document()
        del small["feeds"]["datex2_chargecloud"], small["feeds"]["datex2_enbw"]
        with self.assertRaisesRegex(ValueError, "too small"):
            g.compile_germany(small, STORED, made)

    def test_own_page_replaces_a_feed_that_contradicts_it(self):
        MID = ("IEC_62196_T2_COMBO", "DC", 50000)
        def doc(at):
            names = ["DE*ARA*E1", "DE*ARA*E2", "DE*ARA*E3"]
            return {"retrievedAt": at, "feeds": {"datex2_ecomovement": feed({"feed": tariff(("ENERGY", .81))}, [place("9", 48.7, "Aral pulse", *zip(names, (DC, MID, AC)))], feed=names),
                                                 "datex2_chargecloud": feed({"high": tariff(("ENERGY", .82), tax=None), "plain": tariff(("ENERGY", .5), tax=None)},
                                                                            [place("10", 48.8, "Westfalen AG", ("DE*WES*E1", AC)), place("11", 48.9, "mblty", ("DE*MBL*E1", AC))], plain=["DE*WES*E1"], high=["DE*MBL*E1"])}}
        card = {"aral_de": {"tariff": {"dcOver50": .79, "dcUpTo50": .69, "ac": .59, "next": {"from": "2027-01-01", "dcOver50": .76, "dcUpTo50": .66, "ac": .56}}}}
        for at, expected in ((AT, [.79, .69, .59]), ("2027-01-01T04:00:00Z", [.76, .66, .56])):
            _, made, summary = g.compile_germany(g.own_pages(doc(at), card), STORED)
            self.assertEqual({e: o["pricing"]["rules"] for o in made["directOffers"] for e in o["evseIds"]},
                             {f"DE*ARA*E{i + 1}": [{"scope": "allDay", "pricePerKwh": p}] for i, p in enumerate(expected)})
            self.assertEqual(summary["prices"]["no price, datex2_chargecloud: tax basis unproven for this operator"], 2)
            self.assertEqual(g.engine_check(made, g.own_pages(doc(at), card)), {"prices": 3})
        self.assertEqual(g.compile_germany(g.own_pages(doc(AT), {}), STORED)[1]["directOffers"], [])

    def test_prices_that_already_include_the_tax(self):
        doc = {"retrievedAt": AT, "feeds": {"datex2_chargecloud": feed({"net": tariff(("ENERGY", .7616), tax=None), "share": tariff(("ENERGY", .3977), tax=None), "high": tariff(("ENERGY", .81), tax=None)},
               [place("1", 48.7, "Mainova", ("DE*MAI*E1", DC), ("DE*MAI*E2", DC)), place("2", 48.8, "MENNEKES", ("DE*MEN*E1", AC))], net=["DE*MAI*E1"], high=["DE*MAI*E2"], share=["DE*MEN*E1"])}}
        _, made, _ = g.compile_germany(doc, STORED)
        self.assertEqual({e: o["pricing"]["rules"][0]["pricePerKwh"] for o in made["directOffers"] for e in o["evseIds"]}, {"DE*MAI*E1": .7616, "DE*MEN*E1": .3977})

    def test_caps_hours_and_the_next_feed(self):
        capped = tariff(("ENERGY", .48), ("TIME", 30, 5400), tax="YES")
        capped["elements"][1]["price_components"][0]["price_cap"] = 10
        windowed = tariff(("ENERGY", .5), ("TIME", 0, 0, 14400), ("TIME", 6, 14400), tax="YES")
        windowed["elements"][2]["restrictions"].update(start_time="08:00", end_time="22:00")
        endless = tariff(("ENERGY", .52), ("TIME", 6, 14400), tax="YES")
        endless["elements"][1]["price_components"][0]["price_cap"] = 120000
        doc = {"retrievedAt": AT, "feeds": {
            "datex2_ewe": feed({"no": tariff(("ENERGY", .5), tax=None)}, [place("1", 48.7, "Werk Eins", ("DE*WEE*E1", DC), ("DE*WEE*E2", DC))], no=["DE*WEE*E2"]),
            "mobilithek_eround": feed({"c": capped, "w": windowed, "e": endless}, [place("2", 48.7, "Werk Eins", ("DE*WEE*E1", DC), ("DE*WEE*E2", DC)), place("3", 48.9, "Werk Zwei", ("DE*WZW*E1", AC))], c=["DE*WEE*E1"], w=["DE*WEE*E2"], e=["DE*WZW*E1"])}}
        _, made, summary = g.compile_germany(doc, STORED)
        by = {e: o for o in made["directOffers"] for e in o["evseIds"]}
        self.assertEqual(by["DE*WEE*E1"]["pricing"]["verifiedTimeBands"], [.48, [[0, 1440, 5400, 30, 6600]], 0])
        self.assertEqual((by["DE*WEE*E2"]["pricing"]["verifiedTimeBands"], by["DE*WEE*E2"]["source"]), ([.5, [[480, 1320, 14400, 6]], 0], "mobilithek_eround"))
        self.assertEqual(by["DE*WZW*E1"]["pricing"]["rules"][0]["connectedTimeFreeMinutes"], 240)
        self.assertEqual((summary["newStations"], g.engine_check(made, doc)), (2, {"prices": 3}))
        low = tariff(("ENERGY", .5), tax="YES")
        low["elements"][0]["price_components"][0]["price_cap"] = 15
        with self.assertRaisesRegex(g.Unsupported, "capped"):
            g.pricing(low, "mobilithek_eround")

    def test_hours_of_the_blocking_fee_come_from_the_operator_page(self):
        name = "Energie und Wasserversorgung Bonn/Rhein-Sieg GmbH (EnW Bonn/Rhein-Sieg)"
        def doc():
            fee = lambda price, start: tariff(("ENERGY", .49), ("TIME", price, start), ("TIME", price, start), *[("TIME", 0)] * 6, tax=None)
            return {"retrievedAt": AT, "feeds": {"datex2_chargecloud": feed({"slow": fee(6, 14460), "fast": fee(6, 3660), "other": fee(12, 14460)},
                [place("1", 48.7, name, ("DE*BNN*E1", AC), ("DE*BNN*E2", DC), ("DE*BNN*E3", AC)), place("2", 48.8, "Stadtwerke Bonnefeld", ("DE*BNF*E1", AC)), place("3", 48.9, "Berliner Stadtwerke GmbH", ("DE*BSW*E1", AC))],
                slow=["DE*BNN*E1", "DE*BNF*E1", "DE*BSW*E1"], fast=["DE*BNN*E2"], other=["DE*BNN*E3"])}}
        card = {"swbbonn_de": {"tariff": {"late": [{"kinds": ["AC", "DC"], "afterMinutes": 240, "eurPerMinute": .1, "from": "08:00", "to": "22:00"}]}},
                "berlinerstadtwerke_de": {"tariff": {"late": [{"kinds": ["AC"], "afterMinutes": 240, "eurPerMinute": .1, "from": "06:00", "to": "22:00"}]}}}
        read = g.fee_hours(doc(), card)
        _, made, _ = g.compile_germany(read, STORED)
        by = {e: o["pricing"] for o in made["directOffers"] for e in o["evseIds"]}
        self.assertEqual((by["DE*BNN*E1"]["verifiedTimeBands"], by["DE*BSW*E1"]["verifiedTimeBands"]), ([.49, [[480, 1320, 14400, 6]], 0], [.49, [[360, 1320, 14400, 6]], 0]))
        # Another start, another amount or another operator: the fee stays unknown.
        self.assertEqual({e for e, p in by.items() if p.get("postChargeFeeUnknown")}, {"DE*BNN*E2", "DE*BNN*E3", "DE*BNF*E1"})
        self.assertEqual(g.engine_check(made, read), {"prices": 3})
        _, made, _ = g.compile_germany(g.fee_hours(doc(), {}), STORED)
        self.assertTrue(all(o["pricing"]["postChargeFeeUnknown"] for o in made["directOffers"]))

    def test_a_printed_absence_of_blocking_fee_is_kept(self):
        self.assertTrue(g.page_tariff({"pricePerKwh": .84}, "ewego_adhoc_de", "flat")["late_fee_not_printed"])
        self.assertNotIn("late_fee_not_printed", g.page_tariff({"pricePerKwh": .84, "noLateFee": True}, "ewego_adhoc_de", "flat"))

    def test_operator_pages_fill_what_no_feed_prices(self):
        cards = {"aldisued_de": {"tariff": {"upTo22": .29, "upTo50": .44, "from150": .47}}, "ewego_adhoc_de": {"tariff": {"pricePerKwh": .84}},
                 "newenergie_de": {"tariff": {t: {"pricePerKwh": p, "afterMinutes": m, "eurPerMinute": .15} for t, p, m in (("ac", .65, 240), ("dcUpTo50", .65, 90), ("dcOver50", .79, 60))}}}
        two = {**site("two", 49.2, "ALDI SÜD Immobilienverwaltungs-GmbH", ["DEALDE3"]), "sourceStationIds": ["bnetza:1", "bnetza:2"]}
        stored = {**STORED, "sites": [site("s", 49.0, "ALDI SÜD Immobilienverwaltungs-GmbH", ["DEALDE1"]), site("t", 49.1, "ALDI SÜD Immobilienverwaltungs-GmbH", ["DEALDE2"], kw=22.0), two,
                                      site("n", 49.3, "NEW Niederrhein GmbH", ["DENEWE1"], kw=22.0), site("m", 49.4, "NEW Niederrhein GmbH", ["DENEWE2"]), site("x", 49.5, "Allego GmbH", ["DEALDE9"])]}
        doc = {"retrievedAt": AT, "feeds": {"datex2_ewe": feed({"t": tariff(("ENERGY", .7), tax="YES")}, [place("1", 49.6, "DE*EWE", ("DE*EWE*E1", DC), ("DE*EWE*E2", DC))], t=["DE*EWE*E2"])}}
        sites, made, _ = g.compile_germany(doc, stored, None, cards)
        by = {e: (o["pricing"]["rules"][0]["pricePerKwh"], o["connectorKinds"], o["source"]) for o in made["directOffers"] for e in o["evseIds"]}
        self.assertEqual(by, {"DEALDE1": (.47, [], g.PAGE), "DEALDE2": (.29, [], g.PAGE), "DENEWE1": (.65, ["AC"], g.PAGE), "DE*EWE*E1": (.84, ["DC"], g.PAGE), "DE*EWE*E2": (.7, ["DC"], "datex2_ewe")})
        kept = {s["id"]: s for s in sites}
        self.assertEqual((kept["s"], len(sites)), (stored["sites"][0], 7))
        self.assertEqual(g.engine_check(made, doc), {"prices": 5})

    def test_pages_with_a_first_day_a_change_and_a_price_by_the_hour_of_plugging_in(self):
        terms = lambda kwh: {"direct": {"kwh": kwh, "afterUnknown": True}, "app": {"kwh": .1, "afterUnknown": True}}
        cards = {k: {"tariff": t} for k, t in {
            "aldinord_de": {"from": "2027-01-01", "upTo22": .27, "upTo50": .42, "from150": .45},
            "leipzig_de": {"ac": .54, "dcUpTo50": .64, "dcOver50": .64, "next": {"from": "2027-01-01", "ac": .517, "dcUpTo50": .617, "dcOver50": .617}},
            "eze_de": {"flat": {"pricePerKwh": .38, "startHours": [{"start": "04:00", "end": "20:00", "eurPerMinute": .02}, {"start": "20:00", "end": "04:00", "eurPerMinute": .01}]}},
            "entega_de": {"ac": {"pricePerKwh": .49, "eurPerMinute": .05, "afterMinutes": 240}},
            "allego_de": {"zones": {"all": [{"kind": "DC", "over": 50, "upTo": 400, "prices": terms(.76)}, {"kind": "DC", "over": 20, "upTo": 50, "prices": terms(.66)}]}}}.items()}
        stored = {**STORED, "sites": [site("n", 49.0, "ALDI Nord Deutschland Stiftung & Co. KG", ["DEALNE1"]), site("l", 49.1, "Stadtwerke Leipzig GmbH", ["DE961E1"], kw=22.0), site("e", 49.2, "eze.network GmbH", ["DEEZEE1"], kw=22.0),
                                      site("g", 49.3, "Entega Plus GmbH", ["NLLMSE1"], kw=7.36), site("o", 49.4, "Ecotap", ["NLLMSE2"], kw=7.36), site("a", 49.5, "Allego GmbH", ["DEALLE1"], kw=22.0)]}
        def read(day):
            doc = {"retrievedAt": day + "T08:00:00Z", "feeds": {"datex2_ewe": feed({}, [place("1", 49.6, "Allego GmbH", ("DE*ALL*E2", DC))])}}
            _, made, _ = g.compile_germany(doc, stored, None, cards)
            self.assertEqual(g.engine_check(made, doc), {"prices": len(made["directOffers"])})
            return {e: o["pricing"] for o in made["directOffers"] for e in o["evseIds"]}
        before, after = read("2026-12-31"), read("2027-01-01")
        kwh = lambda prices: {e: p["rules"][0]["pricePerKwh"] for e, p in prices.items()}
        self.assertEqual(kwh(before), {"DE961E1": .54, "DEEZEE1": .38, "NLLMSE1": .49, "DE*ALL*E2": .76})  # No regular Allego price, nothing for another operator.
        self.assertEqual(kwh(after), {**kwh(before), "DE961E1": .517, "DEALNE1": .45})
        self.assertEqual((before["DEEZEE1"]["priceSelectionBasis"], [r["pricePerMinute"] for r in before["DEEZEE1"]["rules"]]), ("session_start_local_time", [.02, .01]))
        self.assertTrue(before["DE*ALL*E2"]["postChargeFeeUnknown"] and before["DE961E1"]["postChargeFeeUnknown"])

    def test_qwello_points_carry_their_own_price(self):
        night = {"kwh": .59, "late": [{"afterMinutes": 0, "eurPerMinute": .02, "nightCap": {"eur": 3.6, "from": "21:00", "to": "07:00"}}]}
        cards = {"qwello_de": {"tariff": {"points": [{"prices": {"direct": night}, "evses": ["DEQRMEAAAA11"]}, {"prices": {"direct": {"kwh": .59, "perMinute": .02}}, "evses": ["DEQRMEBBBB11"]}]}}}
        stored = {**STORED, "sites": [site("q", 49.0, "Qwello Deutschland GmbH", ["DE*QRM*EAAAA11", "DE*QRM*EBBBB11", "DE*QRM*ECCCC11"], kw=22.0)]}
        doc = {"retrievedAt": AT, "feeds": {}}
        _, made, _ = g.compile_germany(doc, stored, None, cards)
        by = {e: o["pricing"]["rules"][0] for o in made["directOffers"] for e in o["evseIds"]}
        self.assertEqual({e: (r["pricePerKwh"], r.get("pricePerMinute"), r.get("afterMinutesCap")) for e, r in by.items()}, {"DE*QRM*EAAAA11": (.59, None, 3.6), "DE*QRM*EBBBB11": (.59, .02, None)})
        self.assertEqual(g.engine_check(made, doc), {"prices": 2})
        with self.assertRaisesRegex(ValueError, "not understood"):
            g.point_tariff({"kwh": .5, "sessionFee": 1})

    def test_each_car_park_has_the_price_of_its_own_page(self):
        pages = json.loads((ROOT / "config/contipark-parks.json").read_text())["pages"]
        cards = {"contipark_de": {"tariff": {"parks": [{"page": pages["30210"], "postcode": "80331", "street": "Oberanger 27", "pricePerKwh": .55, "upToKw": 11}, {"page": pages["1900"], "postcode": "80331", "street": "Rindermarkt 16", "pricePerKwh": .6, "upToKw": 11}]}}}
        park = lambda ident, lat, evses, code, kw=11.0: {**site(ident, lat, "Servipark Deutschland GmbH", evses, kw=kw), "address": {"postalCode": code}}
        stored = {**STORED, "sites": [park("a", 49.0, ["DECTPE302100011"], "80331"), park("b", 49.1, ["DE*CTP*E1900*001*1"], "80331"), park("c", 49.2, ["DECTPE19000021"], "10115"),
                                      park("d", 49.3, ["DECTPE19000031"], "80331", 150.0), park("e", 49.4, ["DECTPE999990011"], "80331"), park("f", 49.5, ["DECTPE302200011"], "45128")]}
        doc = {"retrievedAt": AT, "feeds": {}}
        _, made, _ = g.compile_germany(doc, stored, None, cards)
        self.assertEqual({e: (o["pricing"]["rules"][0]["pricePerKwh"], o["pricing"]["postChargeFeeUnknown"]) for o in made["directOffers"] for e in o["evseIds"]}, {"DECTPE302100011": (.55, True), "DE*CTP*E1900*001*1": (.6, True)})
        self.assertEqual(g.engine_check(made, doc), {"prices": 2})

    def test_points_out_of_order_without_a_price_are_hidden_and_come_back(self):
        def doc(*states):
            spot = place("1", 49.0, "Werk", *((f"DE*WRK*E{n}", AC) for n in range(len(states))))
            for evse, state in zip(spot["evses"], states):
                evse["state"] = state
            return {"retrievedAt": AT, "feeds": {"datex2_ewe": feed({"t": tariff(("ENERGY", .5), tax="YES")}, [spot], t=["DE*WRK*E0"])}}
        stored = {**STORED, "sites": [site("w", 49.0, "Werk GmbH", ["DEWRKE1"], 3)]}
        def shown(reading, kept):
            sites, made, summary = g.compile_germany(reading, kept)
            return sites, g.usable(sites, g.points(reading, g.utc(AT)), made)[0], summary["hidden"]
        sites, seen, hidden = shown(doc("OUTOFORDER", "INOPERATIVE", "AVAILABLE"), stored)
        self.assertEqual((seen[0]["evseIds"], seen[0]["declaredChargePoints"], hidden), (["DE*WRK*E0", "DE*WRK*E2"], 2, {"points": 1}))
        self.assertEqual(len(sites[0]["evseIds"]), 3)
        _, back, hidden = shown(doc("AVAILABLE", "AVAILABLE", "AVAILABLE"), {**STORED, "sites": sites})
        self.assertEqual((back, hidden), (sites, {}))
        alone = {**STORED, "sites": [site("w", 49.0, "Werk GmbH", ["DEWRKE1"], 1)]}
        reading = doc("AVAILABLE", "OUTOFORDER")
        reading["feeds"]["datex2_ewe"]["locations"][0]["evses"].pop(0)
        self.assertEqual(shown(reading, alone)[1:], ([], {"points": 1, "stations": 1}))

    def tree(self, root):
        files = {g.ALL: gzip.compress(canonical_bytes(STORED)), **g.tiles(STORED["sites"], {"schemaVersion": 1, "tileSizeDegrees": .5}), g.RENEWALS: encode({"sources": [{"id": "x", "countries": ["DE"]}]}), g.REGISTRY: encode({"sources": [{"id": "x"}]})}
        for p, b in files.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_bytes(b)
        raw = encode({"engine": "e" * 64, "nativeDailyReceipts": {"DE": {}}, "files": {p: sha(b) for p, b in files.items()}})
        (root / g.DATA).write_bytes(raw)
        (root / g.POINTER).write_bytes(encode({"revision": "a" * 40, "manifestSha256": sha(raw)}))
        return files

    def test_publication_then_global_rebuild(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(g, "tariff_cards", return_value=({}, [])), \
                mock.patch.object(g, "newest", return_value=(document(), {"id": 9, "workflow_run": {"id": 7}})):
            root = Path(folder)
            old = self.tree(root)
            (files, manifest, _, _), report = g.compiled(root, "e" * 64)
            self.assertEqual(report["decision"], "accepted")
            self.assertTrue({g.ALL, g.INDEX, g.OFFERS, g.REGISTRY, g.RENEWALS} <= set(files))
            self.assertEqual(json.loads(files[g.REGISTRY])["sources"][-1], g.ROUTE)
            rebuilt = {**{p: sha(b) for p, b in old.items()}, g.ALL: manifest["files"][g.ALL]}
            with mock.patch("retain_germany_national.POLICY", "another_rule_v1"):
                self.assertEqual(retain(root, manifest["files"], rebuilt, files.get), {})
            with mock.patch("retain_germany_national.POLICY", "germany_national_afir_v99"):  # A newer version never drops what is served.
                kept = retain(root, manifest["files"], rebuilt, files.get)
            self.assertEqual(set(kept), {g.OFFERS, g.REGISTRY, g.RENEWALS})
            self.assertEqual((root / g.OFFERS).read_bytes(), files[g.OFFERS])
            with self.assertRaisesRegex(ValueError, "digest|not kept"):
                retain(root, manifest["files"], {p: sha(b) for p, b in old.items()}, files.get)
            for p, b in files.items():
                (root / p).write_bytes(b)
            raw = encode(manifest)
            (root / g.DATA).write_bytes(raw)
            (root / g.POINTER).write_bytes(encode({"revision": "b" * 40, "manifestSha256": sha(raw)}))
            self.assertEqual(g.compiled(root, "e" * 64)[1]["decision"], "unchanged")
            page = {"aral_de": {"tariff": {"dcOver50": .79, "dcUpTo50": .69, "ac": .59}, "artifactId": 1}}
            with mock.patch.object(g, "tariff_cards", return_value=(page, [])):  # A page read after the register is published without waiting for it.
                self.assertEqual(g.compiled(root, "e" * 64)[1]["decision"], "accepted")
            prior = {"policy": g.POLICY, "retrievedAt": AT, "cards": page}
            self.assertTrue(g.settled(prior, {"retrievedAt": AT}, {"aral_de": {**page["aral_de"], "artifactId": 2}}))
            self.assertFalse(g.settled(prior, {"retrievedAt": AT}, {}))


if __name__ == "__main__":
    unittest.main()
