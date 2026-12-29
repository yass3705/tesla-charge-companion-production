import copy, gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fr_latest_direct_sources as s
import freshmile_tariffs as fm
import izivia_map as z
import qualicharge_networks as q
import stage_fr_latest_direct as f
from retain_fr_latest_direct import retain
from stage_verified_uk_pcpr import encode, sha

AT = "2026-12-24T10:00:00Z"
FEE = {"basis": "connected_without_energy_consumption", "graceMinutes": 15}
SDEY = {"dataset": "sdey-official-yonne", "country": "FR", "generatedAt": AT, "membership": {"departmentalSubscription": {
            "eurPerMonth": 2.99, "normalBelow25KwEurPerKwh": .35, "rapidAbove25KwEurPerKwh": .4, "ultraRapidAbove100KwEurPerKwh": .5}},
        "operatorDirect": {name: {"eurPerKwh": price, "connectedWithoutConsumptionFee": {**FEE, "eurPerMinute": fee}} for name, price, fee in
                           (("normalBelow25Kw", .4, .3), ("rapidAbove25Kw", .5, .4), ("ultraRapidAbove100Kw", .6, .5))}}
TDE90 = {"dataset": "tde90-belfort-official-france", "country": "FR", "generatedAt": AT, "operatorDirect": {
    "accelerated22Kw": {"eurPerKwh": .6, "connectionTimeFee": {"freeMinutes": 180, "eurPerMinuteAfter": .02, "basis": "connection_time", "nightWindow": "19:00-09:00", "nightTimeFeeWaived": True}},
    "rapid50Kw": {"eurPerKwh": .6, "connectionTimeFee": {"freeMinutes": 90, "eurPerMinuteAfter": .03, "basis": "connection_time"}}}}
INDIGO = {"dataset": "indigo-recharge-official-france", "country": "FR", "generatedAt": AT, "operatorDirect": {
    "publicTariff": {"eurPerKwh": .55, "sessionFeeEur": .99, "overstay": {"eurPerMinute": .1, "startsAfterHours": 10}}, "explicitCityExceptions": {"cities": list(s.EXCEPTION_CITIES)}}}
OZECAR = {"generatedAt": AT, "records": [
    {"evseKey": "FROZEE1", "rankableDirect": True, "directTariff": [{"value": .55, "unit": "kwh"}, {"value": 1.5, "unit": None}]},
    {"evseKey": "FROZEE2", "rankableDirect": True, "directTariff": [{"value": .55, "unit": "kwh"}, {"value": .1, "unit": "min"}]},
    {"evseKey": "FROZEE9", "rankableDirect": True, "directTariff": [{"value": .55, "unit": "kwh"}]}]}


def evse(ident, price=.59, fee=None):
    return {"evseId": ident, "directEurPerKwh": price, "rankableDirect": True, "feeModelExact": True, "feePolicy": fee, "specialTariff": None}


ALLEGO = {"generatedAt": AT, "matchPolicy": {"exactEvseIdFirst": True, "operatorMustBeAllego": True}, "stations": [{"evses": [
    evse("FRALLEGO1", fee={"type": "idle_after_charging", "ratePerMinuteEur": .248, "notBeforeSessionMinute": 45, "onlyAfterChargingStops": True}),
    evse("FRALLEGO2", .39, {"type": "connection_overstay", "ratePerMinuteEur": .05, "startAfterSessionMinutes": 300, "endAfterSessionMinutes": 960, "activeTimeWindows": [{"start": "07:00", "end": "23:00"}]}),
    evse("FRALLEGO3", fee={"type": "new_fee"})]}]}


def loadmotion(at, price):
    return {"schemaVersion": 1, "country": "FR", "mode": "verified_loadmotion_direct", "generatedAt": at, "subscriptionOffers": [], "directOffers": [
        {"id": f"loadmotion-{t}", "provider": t, "currency": "EUR", "countries": ["FR"], "verifiedScope": "exact_evse", "evseIds": [f"FRLM{t}"], "metadata": {"tenant": t},
         "pricing": {"type": "rules", "rules": [{"scope": "allDay", "start": "00:00", "end": "24:00", "pricePerKwh": price}]}} for t in ("yes55", "loadstations", "reveo", "mobisdec")]}


def place(ident, operator, brand, *groups, lat=47.0, lon=4.0):
    return [ident, ident, "a", lat, lon, operator, 1, [], [["g", "IRVE", kind, power, len(e), [], e] for kind, power, e in groups], None, brand]


ROWS = [place("S1", "CITEOS", "371__SDEY", ("AC", 22, ["FR*BFC*E1"]), ("DC", 50, ["FR*BFC*E2"]), ("DC", 100, ["FR*BFC*E3"]), ("DC", 150, ["FR*BFC*E4"])),
        place("S2", "CITEOS", "371__SDEY", ("DC", 25, ["FR*BFC*E5"]), ("AC", 22, ["FR*BFC*E6"]), ("DC", 50, ["FR*BFC*E6"])),
        place("T1", "CITEOS", "376__TDE90", ("AC", 22, ["FRBFCT1"]), ("DC", 50, ["FRBFCT2"]), ("DC", 24, ["FRBFCT3"])),
        place("I1", "GROUPE INDIGO", "GROUPE INDIGO", ("AC", 7.4, ["FRPKG1"])), place("I2", "GROUPE INDIGO", "GROUPE INDIGO", ("AC", 7.4, ["FRPKG2"]), lat=47.39, lon=.69),
        place("O", "OZECAR", "o", ("AC", 22, ["FROZEE1", "FROZEE2"])), place("A", "Allego", "a", ("DC", 150, ["FR*ALLEGO1", "FRALLEGO2", "FRALLEGO3"]))]
DOCS = {"sdey_official_yonne.json": SDEY, "tde90_belfort_official.json": TDE90, "indigo_recharge_official_france.json": INDIGO,
        "ozecar-france-current.json.gz": OZECAR, "allego_direct_stations_france.json.gz": ALLEGO, "france-loadmotion-offers.json": loadmotion("2026-12-21T09:00:00Z", .5)}
USED = {k: f.SOURCES[k] for k in ("sdey", "tde90", "indigo", "ozecar", "allego")}


class Fake(f.Archives):
    docs, ids = DOCS, {}

    def newest(self, source):
        return [{"id": i} for i in self.ids.get(source, [1])]

    def members(self, source, art, names):
        files = {n: json.dumps(self.docs.get((art["id"], n)) or self.docs[n]).encode() for n in names}
        return files, {"source": source, "runId": 9, "artifactId": art["id"], "dataSha256": sha(b"".join(files.values()))}, "2026-12-24T23:00:00Z"


def tree(folder):
    files = {f.STATIC: gzip.compress(json.dumps(ROWS).encode()), f.REGISTRY: encode({"sources": [{"id": f.LM_ID}]}), f.LM_PATH: encode(loadmotion("2026-09-24T21:00:00Z", .4)),
             f.RENEWALS: encode({"schemaVersion": 1, "sources": [{"id": f.RECEIPT, "countries": ["FR"]}, {"id": f.LM_ID, "countries": ["FR"]}]})}
    manifest = encode({"engine": "e", "files": {p: sha(b) for p, b in files.items()}})
    files.update({f.DATA: manifest, f.POINTER: encode({"revision": "r", "manifestSha256": sha(manifest)})})
    write(folder, files)


def write(folder, files):
    for p, b in files.items():
        (folder / p).parent.mkdir(parents=True, exist_ok=True)
        (folder / p).write_bytes(b)


class Latest(unittest.TestCase):
    def setUp(self):
        hold = tempfile.TemporaryDirectory()
        self.addCleanup(hold.cleanup)
        self.base = Path(hold.name)
        tree(self.base)
        for target, value in (("SOURCES", USED), ("Archives", Fake)):
            patch = mock.patch.object(f, target, value)
            patch.start(), self.addCleanup(patch.stop)

    def run_once(self, apply=True, docs=None, ids=None):
        with mock.patch.object(Fake, "docs", docs or DOCS), mock.patch.object(Fake, "ids", ids or {}):
            chosen = f.evaluate(self.base, "e")
            if apply and chosen["decision"] == "accepted":
                f.evaluate(self.base, "e", chosen, True)
                (self.base / f.POINTER).write_bytes(encode({"revision": "r", "manifestSha256": sha((self.base / f.DATA).read_bytes())}))
        return chosen

    def prices(self):
        doc = json.loads((self.base / f.PATH).read_bytes())
        return {(o.get("subscriptionId") or "direct", e): o["pricing"]["rules"][0]["pricePerKwh"] for part in ("directOffers", "subscriptionOffers") for o in doc[part] for e in o["evseIds"]}

    def test_every_source_is_served_on_exact_codes_and_unsettled_cases_are_held(self):
        report = self.run_once()
        got = self.prices()
        self.assertEqual({k[1]: v for k, v in got.items() if k[0] == "direct"}, {
            "FR*BFC*E1": .4, "FR*BFC*E2": .5, "FR*BFC*E3": .5, "FR*BFC*E4": .6, "FRBFCT1": .6, "FRBFCT2": .6, "FRPKG1": .55, "FROZEE1": .55, "FR*ALLEGO1": .59, "FRALLEGO2": .39})
        self.assertEqual({k[1]: v for k, v in got.items() if k[0] == "sdey-abonnement"}, {"FR*BFC*E1": .35, "FR*BFC*E2": .4, "FR*BFC*E3": .4, "FR*BFC*E4": .5})
        held = {k: v.get("held") for k, v in report["sources"].items()}
        self.assertEqual(held["sdey"], {"power_between_bands": 1, "connectors_in_different_bands": 1})
        self.assertEqual((held["indigo"], held["tde90"], held["allego"]), ({"city_with_its_own_tariff": 1}, {"power_outside_grid": 1}, {"unknown_fee": 1}))
        self.assertEqual(held["ozecar"], {"time_component_not_settled": 1, "evse_absent_from_register": 1})
        self.assertEqual(json.loads((self.base / f.LM_PATH).read_bytes())["directOffers"][0]["pricing"]["rules"][0]["pricePerKwh"], .5)
        footer = {r["id"]: r for r in json.loads((self.base / f.RENEWALS).read_bytes())["sources"]}
        self.assertEqual(footer[f.LM_ID]["served"]["sourceRetrievedAt"], "2026-12-21T09:00:00Z")
        self.assertEqual(self.run_once()["decision"], "unchanged")

    def test_new_price_replaces_the_served_one_and_a_broken_source_keeps_its_own(self):
        self.run_once()
        newer = copy.deepcopy(SDEY)
        newer["generatedAt"] = "2026-12-24T18:00:00Z"
        newer["operatorDirect"]["normalBelow25Kw"]["eurPerKwh"] = .45
        broken = {**TDE90, "generatedAt": "2026-12-24T18:00:00Z", "dataset": "renamed"}
        docs = {**DOCS, (2, "sdey_official_yonne.json"): newer, (2, "tde90_belfort_official.json"): broken}
        report = self.run_once(docs=docs, ids={"FR:sdey": [2, 1], "FR:tde90_belfort": [2, 1]})
        self.assertEqual((report["sources"]["sdey"]["decision"], report["sources"]["tde90"]["decision"]), ("renewed", "kept"))
        self.assertIn("contract changed", report["sources"]["tde90"]["refused"][0]["reason"])
        self.assertEqual((self.prices()["direct", "FR*BFC*E1"], self.prices()["direct", "FRBFCT1"]), (.45, .6))

    def test_coverage_loss_and_older_extractions_are_refused(self):
        self.run_once()
        small = {**ALLEGO, "stations": [{"evses": [evse("FRALLEGO1")]}]}
        old = {**SDEY, "generatedAt": "2026-12-01T10:00:00Z"}
        report = self.run_once(docs={**DOCS, (2, "allego_direct_stations_france.json.gz"): small, (2, "sdey_official_yonne.json"): old},
                               ids={"FR:allego_register": [2], "FR:sdey": [2]})
        self.assertEqual(report["decision"], "unchanged")
        self.assertIn("coverage dropped", report["sources"]["allego"]["refused"][0]["reason"])
        self.assertIn("older", report["sources"]["sdey"]["refused"][0]["reason"])

    def test_a_vanished_loadmotion_network_keeps_its_served_prices(self):
        doc = loadmotion("2026-12-21T09:00:00Z", .5)
        doc["directOffers"] = [o for o in doc["directOffers"] if o["metadata"]["tenant"] != "loadstations"]
        report = self.run_once(docs={**DOCS, "france-loadmotion-offers.json": doc})
        self.assertEqual(report["sources"]["loadmotion"]["keptNetworks"], ["loadstations"])
        served = json.loads((self.base / f.LM_PATH).read_bytes())["directOffers"]
        self.assertEqual({o["metadata"]["tenant"]: o["pricing"]["rules"][0]["pricePerKwh"] for o in served}, {"loadstations": .4, "mobisdec": .5, "reveo": .5, "yes55": .5})

    def test_brand_wide_loadmotion_offers_give_way_to_the_official_pages(self):
        served, doc = loadmotion("2026-09-24T21:00:00Z", .4), loadmotion("2026-12-21T09:00:00Z", .5)
        for d in (served, doc):
            d["directOffers"] += [{**d["directOffers"][n], "id": f"loadmotion-wide-{n}", "evseIds": [], "operatorAliases": ["SDE65"]} for n in range(4)]
        merged, kept = s.loaded(doc, served)
        self.assertEqual((kept, sorted(o["metadata"]["tenant"] for o in merged["directOffers"] if not o["evseIds"])), ([], ["loadstations", "yes55"]))

    def compiled(self, name, files, rows):
        out = s.Result(s.Register(rows))
        fees = s.SOURCES[name][2]({k: json.dumps(v).encode() for k, v in files.items()}, out)
        out.close()
        return {c: {k: json.loads(v[0]) for k, v in codes.items()} for c, codes in out.prices.items()}, dict(out.held), fees

    def test_ionity_terminals_follow_their_site_and_number(self):
        plug = lambda n, price, code="", fee=None: {"number": n, "sourceEvseId": code, "pricePerKwhEur": price, "blockingFee": fee, "directTariffObservation": {"observedFields": {"blockingFee": fee}}}
        site = lambda name, lat, lon, *plugs: {"uuid": name, "name": "IONITY " + name, "latitude": lat, "longitude": lon, "connectors": list(plugs)}
        doc = {"dataset": "ionity-direct-operated-stations-fr", "country": "FR", "operator": "IONITY", "generatedAt": AT, "locations": [
            site("Est", 47.0, 4.0, plug(1, .39), plug(51, .35), plug(2, .39, "FR*IOY*E400103"), plug(3, .39, fee=1)), site("Ouest", 47.0, 4.002, plug(1, .55)),
            site("Loin", 45.0, 4.0, plug(1, .39))]}
        rows = [place("Y1", "IONITY", "i", ("DC", 350, ["FR*IOY*E400101", "FRIOYE400102", "FRIOYE400103"]), ("AC", 43, ["FRIOYE400151"])),
                place("Y2", "IONITY", "i", ("DC", 350, ["FRIOYE400201"]), lon=4.002)]
        prices, held, _ = self.compiled("ionity", {"ionity_direct_stations_france.json.gz": doc}, rows)
        self.assertEqual({k: v["rules"][0]["pricePerKwh"] for k, v in prices["direct"].items()}, {"FRIOYE400101": .39, "FRIOYE400151": .35, "FRIOYE400201": .55})
        self.assertEqual(held, {"declared_code_differs": 1, "blocking_fee_not_settled": 1, "site_not_unique_in_register": 1})

    def test_ionity_blocking_fee_depends_on_the_plug_in_hour(self):
        euro = lambda v: {"amount": v, "currency": "EUR", "currencySymbol": "€", "displayCurrencyAsSuffix": True}
        fee = {"from": "06:00", "to": "22:00", "minDuration": 60, "pricePerMinuteGross": euro("0.10"), "maxAmount": euro("49.98")}
        plug = lambda n, f: {"number": n, "sourceEvseId": "", "pricePerKwhEur": .39, "blockingFee": f, "directTariffObservation": {"observedFields": {"blockingFee": f}}}
        doc = {"dataset": "ionity-direct-operated-stations-fr", "country": "FR", "operator": "IONITY", "generatedAt": AT, "locations": [
            {"uuid": "e", "name": "IONITY Est", "latitude": 47.0, "longitude": 4.0, "connectors": [plug(1, fee), plug(2, {**fee, "days": 1}), plug(3, {**fee, "maxAmount": {"amount": "49.98", "currency": "CHF"}})]}]}
        prices, held, _ = self.compiled("ionity", {"ionity_direct_stations_france.json.gz": doc}, [place("Y1", "IONITY", "i", ("DC", 350, ["FRIOYE400101", "FRIOYE400102", "FRIOYE400103"]))])
        self.assertEqual(held, {"blocking_fee_not_settled": 2})
        got = prices["direct"]["FRIOYE400101"]
        self.assertEqual([(r["start"], r["end"], r["pricePerKwh"], r.get("connectedTimePerMinuteAfterFreeEur"), r.get("connectedTimeFreeMinutes"), r.get("connectedTimeAfterFreeMaximumEur")) for r in got["rules"]],
                         [("00:00", "06:00", .39, None, None, None), ("06:00", "22:00", .39, .1, 60, 49.98), ("22:00", "24:00", .39, None, None, None)])
        offer = {"id": "latest-ionity-direct-x", "provider": "IONITY direct", "currency": "EUR", "countries": ["FR"], "verifiedScope": "exact_evse",
                 "directOperatorOnly": True, "evseIds": ["FRIOYE400101"], "pricing": got, "metadata": {"timeZone": "Europe/Paris"}}
        lm = loadmotion(AT, .5)
        ran = f.subprocess.run(["node", "scripts/verify_fr_latest_direct.cjs"], cwd=ROOT, text=True, capture_output=True,
                               input=json.dumps({"latest": {"country": "FR", "directOffers": [offer], "subscriptionOffers": []}, "loadmotion": lm, "previousLoadmotion": lm}))
        self.assertEqual(ran.returncode, 0, ran.stderr[-1500:])

    def test_powerdot_connector_number_is_the_last_digit(self):
        def plug(number, *elements, **other):
            return {"connectorNumber": number, "tariff": {"currencyCode": "EUR", "isVatIncluded": True, "subscriptionActive": None,
                    "elements": [{"priceComponents": [{"type": k, "pricePerUnit": v}], "restrictions": r} for k, v, r in elements], **other}}
        kwh = ("ENERGY", .62, None)
        doc = {"dataset": "powerdot-direct-france", "generatedAt": AT, "source": {"sourceType": "direct_cpo_public_adhoc_api", "roaming": False}, "chargers": [
            {"evseIds": [f"FRPD1EAAABBBC{n}" for n in range(1, 8)], "connectors": [
                plug(1, kwh), plug(2, kwh, ("TIME", .05, {"minDurationSec": 1800})), plug(3, kwh, isVatIncluded=False), plug(4, kwh, ("TIME", .05, {"maxPowerKw": 50})),
                plug(5, kwh), plug(5, ("ENERGY", .7, None)), plug(6, ("TIME", .1, None))]}]}
        prices, held, _ = self.compiled("powerdot", {"powerdot-france.json.gz": doc}, [place("P", "POWERDOT", "p", ("DC", 150, [f"FRPD1EAAABBBC{n}" for n in range(1, 8)]))])
        got = {k: v["rules"][0] for k, v in prices["direct"].items()}
        self.assertEqual(set(got), {"FRPD1EAAABBBC1", "FRPD1EAAABBBC2"})
        self.assertEqual((got["FRPD1EAAABBBC2"]["afterMinutesRate"], got["FRPD1EAAABBBC2"]["afterMinutesThreshold"], got["FRPD1EAAABBBC2"]["afterMinutesComponent"]), (.05, 30, "TIME"))
        self.assertEqual(held, {"not_a_public_price": 1, "price_not_settled": 2, "connector_not_identified": 2})

    IZIVIA = ("L'heure de début de charge sera utilisé pour connaitre la tarification tout le long de la session de recharge.<br><br>Prix maximum facturé : 50€.<br><br>Sur tous les jours de la semaine :<br>"
              "• 0,30€/kWh (entre 9h - 11h) ;<br>• 0,35€/kWh (entre 11h - 15h) ;<br>• 0,30€/kWh (entre 15h - 17h) ;<br>• 0,35€/kWh (entre 17h - 9h) ;<br>"
              "• + 0€/min sur 60 min, puis 0,30€/min jusqu'à la fin du créneau (entre 0h - 23h59) ;<br><br>Toute tranche d'énergie entamée est due.<br>Toute tranche de temps entamée est due.")

    def test_izivia_fast_hours_and_ceiling(self):
        station = lambda n, text: {"status": "direct_price_published", "directRawPricing": [text], "pdcIds": [f"FRIZFEFAST{n}1", f"FRIZFEFAST{n}2"]}
        doc = {"dataset": "izivia-fast-direct-france", "country": "FR", "generatedAt": AT, "summary": {"network": "IZIVIA FAST"}, "stations": [
            station(1, self.IZIVIA), station(2, self.IZIVIA.replace("Prix maximum", "Prix minimum")), station(3, self.IZIVIA.replace("11h - 15h", "12h - 15h"))]}
        codes = [f"FRIZFEFAST{n}{k}" for n in (1, 2, 3) for k in (1, 2)]
        prices, held, _ = self.compiled("izivia-fast", {"izivia-fast-france.json.gz": doc}, [place("Z", "IZIVIA", "z", ("DC", 150, codes))])
        self.assertEqual((set(prices["direct"]), held), ({"FRIZFEFAST11", "FRIZFEFAST12"}, {"wording_not_recognised": 2, "hours_not_covered": 2}))
        got = prices["direct"]["FRIZFEFAST11"]
        self.assertEqual([(r["start"], r["end"], r["pricePerKwh"]) for r in got["rules"]],
                         [("00:00", "09:00", .35), ("09:00", "11:00", .3), ("11:00", "15:00", .35), ("15:00", "17:00", .3), ("17:00", "24:00", .35)])
        self.assertEqual((got["maximumTotalEur"], got["priceSelectionBasis"], got["rules"][0]["connectedTimeFreeMinutes"], got["rules"][0]["connectedTimePerMinuteAfterFreeEur"]),
                         (50, "session_start_local_time", 60, .3))
        offer = {"id": "latest-izivia-fast-direct-x", "provider": "IZIVIA FAST direct", "currency": "EUR", "countries": ["FR"], "verifiedScope": "exact_evse",
                 "directOperatorOnly": True, "evseIds": ["FRIZFEFAST11"], "pricing": got, "metadata": {"timeZone": "Europe/Paris"}}
        lm = loadmotion(AT, .5)
        ran = f.subprocess.run(["node", "scripts/verify_fr_latest_direct.cjs"], cwd=ROOT, text=True, capture_output=True,
                               input=json.dumps({"latest": {"country": "FR", "directOffers": [offer], "subscriptionOffers": []}, "loadmotion": lm, "previousLoadmotion": lm}))
        self.assertEqual(ran.returncode, 0, ran.stderr[-1500:])

    def test_interparking_free_card_is_a_separate_plan(self):
        doc = {"operator": "Interparking France", "country": "FR", "retrievedAt": AT, "directTariff": {"activationFeeEur": 0, "connectionFeeEur": 0, "eurPerKwh": .5},
               "pcardTariff": {"eurPerKwh": .45, "monthlyFeeEur": 0, "activationFeeEur": 0, "connectionFeeEur": 0}}
        prices, _, fees = self.compiled("interparking", {"interparking_tariff_rules_france.json": doc}, [place("K", "INTERPARKING FRANCE", "k", ("AC", 22, ["FRITPE1"]))])
        self.assertEqual(({c: v["FRITPE1"]["rules"][0]["pricePerKwh"] for c, v in prices.items()}, fees), ({"direct": .5, "pcard": .45}, {"pcard": 0}))
        # The same car parks, run by another company under the codes FRIPK.
        other = lambda code, name: [code, name, *place(code, "TOTALENERGIES MARKETING FRANCE", code, ("AC", 22, [code + "E1"]))[2:]]
        prices, _, _ = self.compiled("interparking", {"interparking_tariff_rules_france.json": doc}, [other("FRIPK", "INTERPARKING - Nice Grimaldi"), other("FRIPKX", "Parking")])
        self.assertEqual(set(prices["direct"]), {"FRIPKE1"})

    def test_older_file_of_the_same_operator_is_switched_off_only_when_covered(self):
        register = s.Register([place("O", "OZECAR", "o", ("AC", 22, [f"FROZEE{n}" for n in range(100, 130)]))])
        older = {"directOffers": [{"evseIds": [f"FR*OZE*E{n}" for n in range(100, 130)] + ["FRGONE12345"]}]}
        offers = lambda last: [{"evseIds": [f"FROZEE{n}" for n in range(100, last)]}]
        with mock.patch.dict(f.REPLACES, {"ozecar": {"old-ozecar": "old.json"}}):
            read = lambda p: json.dumps(older).encode()
            self.assertEqual(f.replaced("ozecar", offers(129), register, read), {"previouslyPriced": 30, "noLongerPriced": 1, "sample": ["FROZEE129"]})
            with self.assertRaisesRegex(ValueError, "would lose 10 of 30"):
                f.replaced("ozecar", offers(120), register, read)
            registry = {"sources": [{"id": "old-ozecar", "active": True}, {"id": "other", "active": True}]}
            self.assertEqual([r["active"] for r in f.add_route(registry, {"ozecar": {}})["sources"]], [False, True, True])
            self.assertEqual([r["active"] for r in f.add_route(registry, {})["sources"]], [True, True, True])

    def test_freshmile_and_leclerc_wordings(self):
        stay = " La tarification continue tant que le véhicule reste branché"
        both = "Le prix dépend de l'énergie délivrée et du temps de branchement "

        def read(text):
            pricing = fm.tariff(text, s)
            return {k: v for k, v in pricing["rules"][0].items() if k not in s.DAY}, {k: v for k, v in pricing.items() if k not in ("type", "timeZone", "rules")}
        started = {"energyRounding": "started_kwh"}
        self.assertEqual(read("Le prix dépend de l'énergie délivrée 0,24 € par kWh entamé"), ({"pricePerKwh": .24, **started}, {}))
        self.assertEqual(read(both + "0,29 € par kWh entamé et, après 1 heure 30 de branchement, 0,10 € supplémentaires par minute" + stay),
                         ({"pricePerKwh": .29, **started, "connectedTimeFreeMinutes": 90, "connectedTimePerMinuteAfterFreeEur": .1}, {}))
        self.assertEqual(read(both + "0,20 € par kWh et 0,025 € par minute" + stay)[0], {"pricePerKwh": .2, "pricePerMinute": .025})
        self.assertEqual(read("Le prix dépend de l'énergie délivrée et du temps de charge 0,20 € par kWh entamé et 0,025 € par minute")[0], {"pricePerKwh": .2, **started, "chargingTimePerMinuteEur": .025})
        self.assertEqual(read("Le prix dépend du temps de branchement 1,20 € par heure facturé à la minute" + stay)[0], {"pricePerKwh": 0, "pricePerMinute": .02})
        self.assertEqual(read("Le prix dépend de la consommation d'énergie. Forfait de 1 € par session + 0,45 € par kWh")[0], {"pricePerKwh": .45, "sessionFeeEur": 1.0})
        self.assertEqual(read(both + "0,45 € par kWh entamé. Entre 6h et 22h, 0,045 € par minute supplémentaire après 3h de branchement." + stay)[1], {"verifiedTimeBands": [.45, [[360, 1320, 10800, 2.7, None]], 0]})
        self.assertEqual(read(both + "0,24 € par kWh entamé De 7h à 21h, une fois la charge terminée, 0,06 € par minute" + stay)[1],
                         {"postChargeFee": {"eurPerMinute": .06, "graceMinutes": 0, "exemptLocalWindows": [{"start": "21:00", "end": "07:00"}]}})
        self.assertEqual(read(both + "0,39 € par kWh entamé Après 2 heures 30 de branchement, 0,35 € par minute sans consommation d’énergie" + stay)[0],
                         {"pricePerKwh": .39, **started, "afterMinutesRate": .35, "afterMinutesThreshold": 150, "afterMinutesComponent": "PARKING_TIME"})
        for held in ("Gratuit", both + "De 8h à 20h : 0,25 € par kWh entamé De 20h à 8h : 0,24 € par kWh entamé", both + "0,50 € par kWh entamé et 0,05 € par minute puis, après une heure de branchement, 0,20 € par minute" + stay,
                     both + "0,50 € par kWh entamé Après 2h de branchement, 2€ toutes les 15 minutes" + stay, both + "0,30 € par kWh entamé et, après 3 heures de branchement, 0,10 € par minute",
                     "Forfait de 2 € par 6 kWh", "0,30 € par kWh entamé, hors abonnement", "Le prix dépend de l'énergie délivrée 0,30 € par kWh entamé pour les clients du magasin", ""):
            with self.assertRaises(s.Held, msg=held):
                fm.tariff(held, s)

    def test_freshmile_points_are_split_by_brand_and_never_priced_twice(self):
        text = "Le prix dépend de l'énergie délivrée {} € par kWh entamé"
        tariff = lambda price, **more: {"name": "n", "description": text.format(price), "currency": "EUR", "is_free": False, "is_preferential": False, "is_hidden": False, **more}
        point = lambda code, *tariffs: {"evseId": code, "connectors": [{"powerKw": 22, "tariff": t} for t in tariffs]}
        doc = {"dataset": "freshmile-stations-france", "country": "FR", "generatedAt": AT, "scope": {"directOperatorOnly": True, "account": False},
               "tariffs": {"4": tariff("0,10", description="Gratuit"), "1": tariff("0,22"), "2": tariff("0,38"), "3": tariff("0,10", is_hidden=True)},
               "stations": [{"points": [point("FRLE2EA1", "1"), point("FRLE2EA2", "1", "2"), point("FRLE2EA3", "3", "4"), point("FRFR1EB1", "2", "2"), point("FRFR1EB2", "2"), point("FRFR1EB3", None), point("FRFR1EB9", "1")]}]}
        register = s.Register([place("L", "E.LECLERC", "l", ("AC", 22, ["FR*LE2*EA1", "FRLE2EA2", "FRLE2EA3"]), ("DC", 50, ["FRFR1EB1", "FRFR1EB2", "FRFR1EB3"]))], ["FR*FR1*EB2"])
        files, seen = {"freshmile-stations-france.json.gz": gzip.compress(json.dumps(doc).encode())}, {}
        for name in ("leclerc", "freshmile"):
            out = s.Result(register)
            s.SOURCES[name][2](files, out)
            seen[name] = {c: json.loads(p[0])["rules"][0]["pricePerKwh"] for c, p in out.prices["direct"].items()}, dict(out.held)
        self.assertEqual(seen["leclerc"], ({"FRLE2EA1": .22}, {"connectors_priced_differently": 1, "announced_free": 1}))
        self.assertEqual(seen["freshmile"], ({"FRFR1EB1": .38}, {"already_priced_from_the_operator_page": 1, "no_tariff": 1, "evse_absent_from_register": 1}))

    def declared(self, name, tariffs, rows, elsewhere=()):
        """{code: pricing} and held reasons for tariffs written as (party, id, elements, codes, more)."""
        doc = {"dataset": "qualicharge-tariffs-france", "country": "FR", "generatedAt": AT, "tariffs": [
            {"party": party, "id": ident, "since": "2026-12-01T00:00:00Z", "elements": elements, "evses": codes, **more} for party, ident, elements, codes, more in tariffs]}
        out = s.Result(s.Register(rows, elsewhere))
        s.SOURCES[name][2]({q.FILE: json.dumps(doc).encode()}, out)
        out.close()
        return {c: json.loads(p[0]) for c, p in out.prices["direct"].items()}, dict(out.held)

    def test_declared_prices_of_the_state_register(self):
        part = lambda kind, price, step=1: {"type": kind, "price": price, "step_size": step}
        element = lambda *parts, **limits: {"price_components": list(parts), **({"restrictions": limits} if limits else {})}
        kwh = lambda price, step=1: element(part("ENERGY", price, step))
        idle = lambda price, step=1, **limits: element(part("PARKING_TIME", price, step), **limits)
        row = lambda *codes: [place("S", "X", "x", ("DC", 150, list(codes)))]
        # Without VAT unless it says so; 0.552 is the 0.55 of the operator's page; a zero price never shows.
        found, held = self.declared("vianeo", [
            ("VIA", "a", [element(part("FLAT", 0.0), part("ENERGY", .48), part("PARKING_TIME", 0.0), part("TIME", 0.0))], ["FRVIAE1"], {"taxIncluded": "YES"}),
            ("VIA", "b", [element(part("ENERGY", .6), part("TIME", 0.0)), element(part("TIME", .13), min=840, min_duration=840)], ["FRVIAE2"], {"taxIncluded": "YES"}),
            ("VIA", "c", [element(part("ENERGY", .4), part("TIME", .03))], ["FRVIAE3"], {"taxIncluded": "YES"}), ("VIA", "d", [kwh(.4)], ["FRVIAE9"], {}),
            ("VIA", "e", [kwh(.4)], ["FRVIAE4"], {}), ("VIA", "f", [kwh(0.0)], ["FRVIAE5"], {})], row("FR*VIA*E1", "FRVIAE2", "FRVIAE3", "FRVIAE4", "FRVIAE5"), ["FRVIAE4"])
        self.assertEqual({c: p["rules"][0]["pricePerKwh"] for c, p in found.items()}, {"FRVIAE1": .48, "FRVIAE2": .6})
        self.assertEqual((found["FRVIAE2"]["rules"][0]["connectedTimeFreeMinutes"], found["FRVIAE2"]["rules"][0]["connectedTimePerMinuteAfterFreeEur"]), (840, .13))
        self.assertEqual(held, {"fee_not_settled": 1, "no_energy_price": 1, "evse_absent_from_register": 1, "already_priced_by_the_operator": 1})
        found, _ = self.declared("r3", [("MON", "x", [kwh(.46)], ["FRR3ME1"], {}), ("MON", "y", [kwh(.45833333)], ["FRR3ME1"], {})], row("FRR3ME1"))
        self.assertEqual(found["FRR3ME1"]["rules"][0]["pricePerKwh"], .55)
        # DRIVECO: 15 free minutes after the charge, a night price, the newest of two declarations.
        night = [element(part("ENERGY", .4916), start_time="06:00:00", end_time="21:59:00"), idle(0.0, max_duration=900), idle(15.0, min_duration=900),
                 element(part("ENERGY", .325), start_time="00:00:00", end_time="05:59:00"), element(part("ENERGY", .325), start_time="22:00:00", end_time="23:59:00")]
        found, _ = self.declared("driveco", [("DRV", "old", [kwh(.4916)], ["FRDRVE1"], {}), ("DRV", "new", night, ["FRDRVE1"], {"since": "2026-12-20T00:00:00Z"})], row("FRDRVE1"))
        self.assertEqual([(r["start"], r["end"], r["pricePerKwh"]) for r in found["FRDRVE1"]["rules"]], [("00:00", "06:00", .39), ("06:00", "22:00", .59), ("22:00", "24:00", .39)])
        self.assertEqual(found["FRDRVE1"]["postChargeFee"], {"eurPerMinute": .3, "graceMinutes": 15})
        gap = [night[0], night[3]]
        self.assertEqual(self.declared("driveco", [("DRV", "gap", gap, ["FRDRVE1"], {})], row("FRDRVE1")), ({}, {"price_hours_not_settled": 1}))
        # Monta: hours without a fee, a last minute that stands for a ceiling of 20 euros.
        found, _ = self.declared("geeve", [("MON", "g", [kwh(.45833333), idle(15.0, min_duration=2700, max_duration=6700), idle(0.0, min_duration=6700)], ["FRGYME1"], {})], row("FRGYME1"))
        self.assertEqual(found["FRGYME1"]["postChargeFee"], {"eurPerMinute": .3, "graceMinutes": 45, "maximumEur": 20})
        found, _ = self.declared("sowatt", [("MON", "s", [kwh(.45), idle(0.0, start_time="22:00:00", end_time="06:00:00"), idle(2.5, min_duration=900)], ["FRSWSE1"], {})], row("FRSWSE1"), ["FRSWSE1"])
        self.assertEqual((found["FRSWSE1"]["rules"][0]["pricePerKwh"], found["FRSWSE1"]["postChargeFee"]["exemptLocalWindows"]), (.54, [{"start": "22:00", "end": "06:00"}]))
        # e-Totem: the price of the full power, by started quarter of an hour; a fee that stops at night after 40 minutes is held.
        fee = [idle(0.0, 900, max_duration=600), idle(3.3334, 900), kwh(.3334, 1000)]
        found, held = self.declared("etotemfr", [("ETI", "FRETI-NANTES-BOOST-AC-TPE-QRCODE-CARTE", fee, ["FRETIE1"], {}), ("ETI", "FRETI-NANTES-ECO-AC-TPE-QRCODE-CARTE", [kwh(.25, 1000)], ["FRETIE1"], {}),
            ("ETI", "FRETI-3M-NORMAL-AC-TPE-QRCODE-CARTE", [kwh(.375, 1000), idle(0.0, 900, start_time="08:00:00", end_time="20:00:00", max_duration=600), idle(3.334, 900, start_time="08:00:00", end_time="20:00:00"),
             idle(3.334, 900, start_time="20:00:00", end_time="08:00:00", max_duration=2400)], ["FRETIE2"], {}),
            ("ETI", "FRETI-VIAS-BOOST-AC-TPE-QRCODE-CARTE", [kwh(.325), kwh(.29)], ["FRETIE3"], {})], row("FRETIE1", "FRETIE2", "FRETIE3"))
        self.assertEqual((found["FRETIE1"]["rules"][0]["pricePerKwh"], found["FRETIE1"]["postChargeFee"]), (.4, {"graceMinutes": 10, "blockMinutes": 15, "blockEur": 1.0, "rounding": "started_block"}))
        self.assertEqual(held, {"fee_after_charging_not_settled": 1, "several_prices_without_condition": 1})
        # The same fee while charging and after counts the minutes of the stay.
        both = [element(part("ENERGY", .33334, 1000), min_duration=0, max_duration=7200), element(part("ENERGY", .33334, 1000), part("PARKING_TIME", 2.5), part("TIME", 2.5), min_duration=7200), kwh(.33334, 1000)]
        found, _ = self.declared("vaucluse", [("S84", "v", both, ["FRS84E1"], {})], row("FRS84E1"))
        rule = found["FRS84E1"]["rules"][0]
        self.assertEqual((rule["pricePerKwh"], rule["energyRounding"], rule["connectedTimeFreeMinutes"], rule["connectedTimePerMinuteAfterFreeEur"]), (.4, "started_kwh", 120, .05))

    def test_a_ceiling_at_night_waits_for_the_engine_that_knows_it(self):
        part = lambda price, **limits: {"restrictions": limits, "price_components": [{"type": "PARKING_TIME", "price": price, "step_size": 900}]}
        day, night = {"start_time": "08:00:00", "end_time": "20:00:00"}, {"start_time": "20:00:00", "end_time": "08:00:00"}
        tariff = {"party": "ETI", "id": "FRETI-3M-BOOST-AC-TPE-QRCODE-CARTE", "elements": [{"price_components": [{"type": "ENERGY", "price": .375, "step_size": 1000}]}, part(0, **day, max_duration=600), part(3.334, **day),
                  part(0, **night, max_duration=600), part(3.334, **night, max_duration=2400), part(0, **night)]}
        tools = (s.hold, s.energy, s.after, s.parked, s.money)
        with mock.patch.object(q, "engine_caps_nights", lambda: True):
            self.assertEqual(q.price(tariff, 22, tools)["postChargeFee"], {"graceMinutes": 10, "blockMinutes": 15, "blockEur": 1, "rounding": "started_block", "nightCap": {"start": "20:00", "end": "08:00", "eur": 2}})
            tariff["elements"][4]["restrictions"]["start_time"] = "21:00:00"
            with self.assertRaises(s.Held):
                q.price(tariff, 22, tools)
            tariff["elements"][4]["restrictions"]["start_time"] = "20:00:00"
        with mock.patch.object(q, "engine_caps_nights", lambda: False), self.assertRaises(s.Held):
            q.price(tariff, 22, tools)

    def test_izivia_map_wordings(self):
        tools = (s.hold, s.energy, s.after, s.parked, s.money)
        read = lambda text: z.wording(text, tools)
        rule = lambda text: read(text)["rules"][0]
        qpark = rule("1,20€/session + 0,55€/kWh. Tout kWh entamé est du.")
        self.assertEqual((qpark["sessionFeeEur"], qpark["pricePerKwh"], qpark["energyRounding"]), (1.2, .55, "started_kwh"))
        day = read("1€/charge + 0,3€/kWh + entre 8h et 20h : majoration 2€/h après 2h de charge <br>Toutes minutes /kWh entamés est dus")
        self.assertEqual(day["verifiedTimeBands"], [.3, [[480, 1200, 7200, 2.0, None]], 1.0])
        self.assertEqual(day["verifiedTimeBands"][1], read("0,3€/kWh + entre 8h et 20h : 0€/h pendant 2h puis 2€/h")["verifiedTimeBands"][1])
        night = rule("0,39€/kWh + Frais de stationnement : 0€/min pendant 3h puis 0,05€/min (entre 20h-8h : max 4€ de frais de stationnement). <br>Toute énergie ou minute entamée est due.")
        self.assertEqual((night["afterMinutesThreshold"], night["afterMinutesCap"], night["afterMinutesCapStart"], night["afterMinutesCapEnd"]), (180, 4, "20:00", "08:00"))
        self.assertEqual(read("0.5€/kWh + 0.3€/min après la fin de la charge")["postChargeFee"], {"eurPerMinute": .3, "graceMinutes": 0})
        capped = read("0.55€/kWh + 1€/5min post-charge. Facturation max : 50€. Toute durée ou énergie entamée est due.")
        self.assertEqual((capped["postChargeFee"]["blockMinutes"], capped["postChargeFee"]["blockEur"], capped["maximumTotalEur"]), (5, 1, 50))
        ikea = read("0,45€/kWh ET <br> en semaine : 0€/h pendant 3h, puis 1€/h pendant 1h, puis 3€/h <br> samedi et dimanche : 0€/h pendant 3h, puis 8€/h <br>Toutes énergie/heures entamées sont dues")
        self.assertEqual([(r["days"], [b[1:] for b in r["ocpiDurationBands"] if b[0] == "TIME"]) for r in ikea["rules"]],
                         [([1, 2, 3, 4, 5], [[10800, 14400, .016667], [14400, None, .05]]), ([6, 0], [[10800, None, .133333]])])
        qpark = rule("Sur tous les jours de la semaine :<br>• Part fixe : 1,2€ (entre 0h - 23h59) ;<br>• + 0,54996€/kWh (entre 0h - 23h59) ;<br><br>Toute tranche d'énergie entamée est due.")
        self.assertEqual((qpark["sessionFeeEur"], qpark["pricePerKwh"], qpark["energyRounding"]), (1.2, .54996, "started_kwh"))
        new = read("Lundi, mardi, mercredi, jeudi, vendredi :<br>• 0,45€/kWh (entre 0h - 23h59) ;<br>• + 0€/h sur 180 min, puis 1€/h sur 60 min, puis 3€/h jusqu'à la fin du créneau (entre 0h - 23h59) ;<br><br>Samedi, dimanche :<br>• 0,45€/kWh (entre 0h - 23h59) ;<br>• + 0€/h sur 180 min, puis 8€/h jusqu'à la fin du créneau (entre 0h - 23h59) ;<br><br>Toute tranche d'énergie entamée est due.<br>Toute tranche de temps entamée est due.")
        self.assertEqual(new, ikea, "the two ways IKEA is written")
        late = read("Prix maximum facturé : 50,004€.<br><br>Sur tous les jours de la semaine :<br>• 0,52€/kWh (entre 0h - 23h59) ;<br>• + 0€/min sur 1 min, puis 2€/5min jusqu'à la fin du créneau (entre 0h - 23h59) si branchement après la fin de la charge ;<br><br>Toute tranche d'énergie entamée est due.<br>Toute tranche de temps entamée est due.")
        self.assertEqual((late["maximumTotalEur"], late["postChargeFee"]), (50, {"graceMinutes": 1, "blockMinutes": 5, "blockEur": 2, "rounding": "started_block"}))
        self.assertEqual([b for b in rule("0,40€TTC/kWh + 0,04€TTC/min pendant 3h puis 0.35€/min. Toute durée entamée est due.")["ocpiDurationBands"] if b[0] == "TIME"], [["TIME", 0, 10800, .04], ["TIME", 10800, None, .35]])
        stay = rule("0€ pendant 30min puis 2€/h pendant 1h30 puis 4€/h")
        self.assertEqual(([b[1:] for b in stay["ocpiDurationBands"] if b[0] == "TIME"], "pricePerKwh" in stay), ([[1800, 7200, .033333], [7200, None, .066667]], False))
        # One network, four ways of writing: day, minutes after the charge, a night with 20 kWh inside.
        shops = [read(t) for t in ("Entre 8h et 20h : 0,36€/kWh puis 3€/h post-charge. Tous kWh ou minute entamés sont dus. Entre 20h et 8h : forfait de connexion de 6€ et à partir de 20kWh, supplément de 0,30€/kWh.",
                                   "08h-20h : 0.36€/kWh + 0.05€/min en post charge. <br>20h-08h : forfait de 6€ + 0.30€/kWh au-delà de 20kWh. <br>Tout kWh et minute entamés sont dus.",
                                   "<br>- Entre 8h et 20h : 0,36 €/kWh puis 0,05 €/min post-charge. <br>- Entre 20h et 8h : forfait de connexion de 6€ et à partir de 20kWh, supplément de 0,30 €/kWh. <br>Toute minute et kWh entamée est due.",
                                   "Prix maximum facturé : 50,00€.<br><br>• Entre 8h - 20h :<br>0,36€/kWh <br>+ 0,05€/min jusqu'à la fin du créneau si branchement après la fin de la charge<br><br>• Entre 20h - 8h : <br>0€/kWh sur 20 kWh, puis 0,3€/kWh jusqu'à la fin du créneau<br>+ Part fixe : 6€<br><br>Toute tranche d'énergie entamée est due.<br>Toute tranche de temps entamée est due.")]
        self.assertEqual(shops[3].pop("maximumTotalEur"), 50)
        self.assertEqual(shops[1:], shops[:1] * 3)
        self.assertEqual([(r["start"], r["pricePerKwh"], r.get("minimumSessionEur")) for r in shops[0]["rules"]], [("08:00", .36, None), ("20:00", .3, 6)])
        self.assertEqual(shops[0]["postChargeFee"], {"eurPerMinute": .05, "graceMinutes": 0, "exemptLocalWindows": [{"start": "20:00", "end": "08:00"}]})
        night = "Entre 8h et 20h : 0,38€/kWh. Entre 20h et 8h : forfait de connexion de {}€ et, à partir de 20kWh, supplément de 0,38€/kWh."
        self.assertEqual([(r.get("sessionFeeEur"), r["pricePerKwh"], r.get("maxEnergyKwh")) for r in read(night.format("7,8"))["rules"][1:]], [(7.8, 0, 20), (.2, .38, None)])
        self.assertEqual(len(read(night.format("5"))["rules"]), 2, "a flat price under the kWh inside: no total past them")
        self.assertEqual(z.fits("* Borne 22kW AC / 24kW DC : <br>- Entre", 24)[0], True)
        for text in ("Moissy Cramayel et Val d'Europe <br>* Borne 22kW AC : <br>- Entre 8h et 20h : 0,38 €/kWh", "2€/h", "0€ pendant 30min puis 2€/h <br> De 20h à 8h : Facturation max à 4€", "0,539€/kWh <br> (Dont 15% de frais de service)", "0,03€/min", "0,3€/kWh + 2€", "Gratuit", "0,3€/kWh puis 0,2€/kWh", "0,45€/kWh ET en semaine : 1€/h puis 2€/h pendant 1h samedi et dimanche : 2€/h"):
            with self.assertRaises(s.Held, msg=text):
                read(text)

    def test_izivia_map_station_is_the_one_of_the_code(self):
        spot = lambda number, name, *texts, lat=47.0, family="OTHR": {"id": number, "family": family, "number": number, "name": name, "lat": lat, "lon": 4.0, "texts": list(texts)}
        rows = [place("A", "IZIVIA", "x", ("AC", 22, ["FR*OTH*E*OTHR*416*1*1"]), ("DC", 50, ["FROTHEOTHR41621"])), place("B", "IZIVIA", "x", ("AC", 22, ["FROTHEOTHR511"]), lat=47.0005), place("C", "IZIVIA", "x", ("AC", 22, ["FROTHEOTHR711"]))]
        rows[0][1], rows[1][1], rows[2][1] = "INTERMARCHE - BIDART", "HYPER U", "NOWHERE"
        doc = {"dataset": "izivia-map-france", "country": "FR", "generatedAt": AT, "places": [
            spot("416", "Intermarché - Bidart", "Borne normale 7kW ou 22 kW : 0,39€/kWh", "Borne rapide 50kW ou plus : 0,49€/kWh"), spot("41", "Another", "0,2€/kWh"), spot("5", "Hyper U", "0,3€/kWh"), spot("7", "Nowhere", "0,3€/kWh", lat=47.1)]}
        out = s.Result(s.Register(rows))
        s.SOURCES["iziviamap"][2]({z.FILE: json.dumps(doc).encode()}, out)
        self.assertEqual({c: json.loads(p[0])["rules"][0]["pricePerKwh"] for c, p in out.prices["direct"].items()}, {"FROTHEOTHR41611": .39, "FROTHEOTHR41621": .49, "FROTHEOTHR511": .3})
        self.assertEqual(dict(out.held), {"station_not_found_on_the_map": 1})

    def test_izivia_map_chargers_priced_one_by_one(self):
        slow, fast = "• 0,35€/kWh<br>• + 0€/min sur 1 min, puis 0,08334€/min jusqu'à la fin du créneau si branchement après la fin de la charge", "0,54€/kWh"
        def site(number, ac, dc, *, family="FRAI", names=None):
            """A station with so many slow and fast chargers of two plugs, and the count of chargers the map gives to each price."""
            code = lambda n, plug: f"FRIGFE{family}{number}{n}{plug}"
            row = place(f"{family}{number}", "IZIVIA", "x", ("AC", 22, [code(n, p) for n in range(1, ac + 1) for p in (1, 2)]), ("DC", 150, [code(ac + n, p) for n in range(1, dc + 1) for p in (1, 2)]))
            row[1] = f"GF {number}"
            of = lambda n, first=0: [str(first + i) for i in range(n)]
            a, b = names or (ac, dc)
            return row, {"family": family, "number": str(number), "name": f"GF {number}", "lat": row[3], "lon": row[4], "id": f"m{family}{number}", "texts": [], "chargers": [[of(a), [slow]], [of(b, 100), [fast]]]}

        def prices(*sites):
            doc = {"dataset": "izivia-map-france", "country": "FR", "generatedAt": AT, "places": [p for _, p in sites]}
            out = s.Result(s.Register([r for r, _ in sites]))
            s.SOURCES["iziviamap"][2]({z.FILE: json.dumps(doc).encode()}, out)
            return {c: json.loads(p[0])["rules"][0]["pricePerKwh"] for c, p in out.prices["direct"].items()}, out.held
        uneven = [site(n, 2, 1) for n in (10, 20, 30)]
        # A different count of chargers settles it; as many of each need the same prices proven at three other stations.
        got, _ = prices(uneven[0], site(40, 2, 2))
        self.assertEqual(got, {"FRIGFEFRAI1011": .35, "FRIGFEFRAI1012": .35, "FRIGFEFRAI1021": .35, "FRIGFEFRAI1022": .35, "FRIGFEFRAI1031": .54, "FRIGFEFRAI1032": .54})
        got, held = prices(*uneven, site(40, 2, 2), site(50, 2, 1, names=(3, 1)), site(60, 1, 1, family="LFRE"))
        self.assertEqual([got.get(c) for c in ("FRIGFEFRAI4011", "FRIGFEFRAI4041", "FRIGFEFRAI5011", "FRIGFEFRAI5031")], [.35, .54, .35, .54])
        self.assertEqual(dict(held), {"chargers_priced_one_by_one_not_told_apart": 4})
        # Two kinds of pass name the same chargers: one price counts once, two prices are held.
        twice, other = site(20, 2, 1), site(30, 2, 1)
        twice[1]["chargers"].append([["0", "1"], [slow]])
        twice[1]["chargers"][1][0] = other[1]["chargers"][1][0] = ["9"]
        other[1]["chargers"].append([["0"], ["0,4€/kWh"]])
        self.assertEqual((len(prices(twice)[0]), prices(twice)[0]["FRIGFEFRAI2031"], len(prices(other)[0])), (6, .54, 0))
        # Stations that contradict each other: neither the count nor the neighbours are believed.
        got, held = prices(*uneven, *(site(n, 1, 2, names=(2, 1)) for n in (70, 80, 90)))
        self.assertEqual((got, dict(held)), ({}, {"chargers_priced_one_by_one_not_told_apart": 36}))
        tools = (s.hold, s.energy, s.after, s.parked, s.money)
        self.assertEqual(z.wording("1€/charge + 0,4€/kWh <br> De 08h à 20h : supplément de 0€/h pendant 2h puis 2€/h <br>Tout temps/kWh entamé est dû", tools),
                         z.wording("1€/charge + 0,40 €/kWh + entre 8h et 20h : 0€/h pendant 2h puis 2€/h <br>Tout temps/kWh entamé est dû", tools))
        self.assertEqual(z.wording(slow, tools)["postChargeFee"], {"eurPerMinute": .08334, "graceMinutes": 1})
        lines = "Sur tous les jours de la semaine :<br>• Part fixe : 6€ (entre 20h - 8h) ;<br>• + 0,38€/kWh (entre 8h - 20h) ;<br>• + 0€/kWh sur 20 kWh, puis 0,3€/kWh jusqu'à la fin du créneau (entre 20h - 8h) ;<br>• + 0,05€/min jusqu'à la fin du créneau (entre 8h - 20h) si branchement après la fin de la charge ;<br><br>Toute tranche d'énergie entamée est due.<br>Toute tranche de temps entamée est due."
        self.assertEqual(z.wording(lines, tools), z.wording("Entre 8h et 20h : 0,38€/kWh puis 3€/h post-charge. Tous kWh ou minute entamés sont dus. Entre 20h et 8h : forfait de connexion de 6€ et à partir de 20kWh, supplément de 0,30€/kWh.", tools))

    def test_register_texts_need_the_tax_included(self):
        rows = [place(f"R{i}", "WE-GO", "x", ("AC", 22, [f"FR*WGO*E{i}"])) for i in range(9)]
        said = [("0,204 € TTC/kWh (0,17 € HT)", "2026-11-02"), ("0.45€TTC/kWh", "2026-11-02"), ("0,66 € TTC par kWh", "2026-11-02"), ("0,25 €/kWh", "2026-11-02"),
                ("0,30 € TTC/kWh (0,30 € HT)", "2026-11-02"), ("0,30 € TTC/kWh + 1 €", "2026-11-02"), ("0,30 € TTC/kWh", "2024-01-02"), ("0,30 € TTC/kWh", "2026-11-02")]
        doc = {"dataset": "irve-price-texts-france", "country": "FR", "generatedAt": AT,
               "rows": [{"text": t, "oldest": d, "newest": d, "evses": [f"FRWGOE{i}"]} for i, (t, d) in enumerate(said)] + [{"text": "0,40 € TTC/kWh", "oldest": "2026-11-02", "newest": "2026-11-02", "evses": ["FRWGOE7", "FRXXXE1"]}]}
        out = s.Result(s.Register(rows, ["FRWGOE2"]))
        s.SOURCES["irvetexts"][2]({s.irve_price_texts.FILE: json.dumps(doc).encode()}, out)
        self.assertEqual({c: json.loads(p[0])["rules"][0]["pricePerKwh"] for c, p in out.prices["direct"].items()}, {"FRWGOE0": .204, "FRWGOE1": .45})
        self.assertEqual(dict(out.held), {"already_priced_by_the_operator": 1, "price_without_the_word_ttc": 1, "tax_does_not_add_up": 1, "wording_not_understood": 1, "old_declaration": 1, "several_wordings": 1})

    def test_a_third_party_page_yields_to_every_other_price(self):
        doc = {"directOffers": [{"id": "latest-allego-direct-1", "evseIds": ["A"]}, {"id": "latest-iziviamap-direct-1", "evseIds": ["A", "B"]}, {"id": "latest-irvetexts-direct-1", "evseIds": ["B", "C"]}], "subscriptionOffers": []}
        f.outrank(doc)
        self.assertEqual([o["evseIds"] for o in doc["directOffers"]], [["A"], ["B"], ["C"]])

    def test_the_declared_price_outranks_the_older_reading_of_the_same_operator(self):
        doc = {"directOffers": [{"id": "latest-waat-direct-1", "evseIds": ["A", "B"]}, {"id": "latest-waat-direct-2", "evseIds": ["C"]}, {"id": "latest-waatfr-direct-1", "evseIds": ["B", "C"]}], "subscriptionOffers": []}
        f.outrank(doc)
        self.assertEqual({o["id"]: o["evseIds"] for o in doc["directOffers"]}, {"latest-waat-direct-1": ["A"], "latest-waatfr-direct-1": ["B", "C"]})
        self.assertEqual(f.drop_shared(doc), 0)

    def test_daily_workflow_is_approved_and_bound_to_the_operator_job(self):
        import stage_v9_collection as c
        art = {"id": 1, "name": "tcc-v9-collection-FR_x", "expired": False, "created_at": AT, "digest": "sha256:" + "0" * 64, "size_in_bytes": 1,
               "workflow_run": {"id": 5, "head_branch": "main", "repository_id": 1, "head_repository_id": 1, "head_sha": "a" * 40}}
        meta = {"id": 5, "status": "completed", "head_branch": "main", "head_sha": "a" * 40, "event": "workflow_dispatch", "repository": {"id": 1}}
        found = lambda path, **k: len(list(c.candidates([art], "FR:x", lambda _: {**meta, "path": path}, **k)))
        self.assertEqual([found(c.WORKFLOW), found(c.DAILY), found(".github/workflows/other.yml"), found(c.DAILY, workflow=c.WORKFLOW)], [1, 1, 0, 0])
        jobs = [{"name": "bump", "conclusion": "success"}, {"name": "zewatt", "conclusion": "failure"}]
        self.assertEqual(c.daily_job({"path": c.DAILY, "event": "schedule"}, jobs, "bump"), jobs[0])
        self.assertIsNone(c.daily_job({"path": c.WORKFLOW, "event": "schedule"}, jobs, "bump"))
        with self.assertRaises(ValueError):
            c.daily_job({"path": c.DAILY, "event": "schedule"}, jobs, "zewatt")

    def test_wrong_prices_are_refused(self):
        for bad in (0, 3, "0.4", True):
            with self.assertRaises(ValueError):
                s.kwh(bad)

    def test_global_build_keeps_the_prices(self):
        tree_before = {p: (self.base / p).read_bytes() for p in (f.REGISTRY, f.RENEWALS, f.LM_PATH)}
        self.run_once()
        old = {p: (self.base / p).read_bytes() for p in (f.PATH, f.LM_PATH, f.REGISTRY, f.RENEWALS)}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root, tree_before)
            digests = lambda files: {p: sha(b) for p, b in files.items()}
            report = retain(root, digests(old), digests(tree_before), old.__getitem__)
            self.assertEqual(set(report), set(old))
            self.assertEqual({p: (root / p).read_bytes() for p in old}, old)
            fresher = {**tree_before, f.LM_PATH: encode(loadmotion("2026-12-25T01:00:00Z", .6))}
            write(root, fresher)
            retain(root, digests(old), digests(fresher), old.__getitem__)
            self.assertEqual((root / f.LM_PATH).read_bytes(), fresher[f.LM_PATH])
            with self.assertRaises(ValueError):
                retain(root, digests({**old, f.PATH: b"{}"}), digests(fresher), {**old, f.PATH: b"{}"}.__getitem__)


if __name__ == "__main__":
    unittest.main()
