import copy, gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fr_latest_direct_sources as s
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
                               ids={"FR:allego_stations": [2], "FR:sdey": [2]})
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
