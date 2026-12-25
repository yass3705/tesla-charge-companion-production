import gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_electra_latest as s
from retain_electra_latest import retain
from stage_electra_scoped import DATA, INDEX, POINTER, PREFIX, REVIEW, STATIC, encode, price, sha

AT, OLD = "2026-12-25T10:40:00Z", "2026-10-19T10:55:35Z"
FREE = dict.fromkeys(("startTime", "endTime", "minDuration", "maxDuration", "minPower", "maxPower"))


def tariff(ident, kwh, *parts, **limits):
    rows = [{"restrictions": {**FREE, **limits}, "priceComponents": [{"type": "ENERGY", "price": kwh}]}]
    return {"chargeTariffId": ident, "currency": "EUR", "currentPricePerKwh": kwh, "elements": rows + [{"restrictions": {**FREE, **r}, "priceComponents": [{"type": t, "price": p}]} for t, p, r in parts]}


SLOW, FAST = tariff("slow", .32), tariff("fast", .55)


def place(ident, lat, codes, *tariffs, plugs=("type2",), cpo="Reveo"):
    return {"id": ident, "name": ident, "city": "Foix", "country": "FR", "coordinates": {"latitude": lat, "longitude": 1.6}, "connectorTypes": list(plugs), "maxPower": 22000, "cpo": {"name": cpo}, "operator": {"name": cpo},
            "evses": [{"id": c, "evseId": c, "status": "AVAILABLE"} for c in codes], "chargeTariffs": list(tariffs)}


def station(ident, lat, *groups):
    return [ident, ident, "Rue 1", lat, 1.6, "REVEO", 1, [], [[f"{ident}-{i}", f"IRVE · {'CCS' if k == 'DC' else 'Type 2'} {kw} kW", k, kw, len(e), [], e] for i, (k, kw, e) in enumerate(groups)]]


BOTH = ("combo-ccs-eu", "type2")
PLACES = [place("a1", 43.0, ["FR*RVE*E1"], SLOW), place("a2", 43.1, ["FR*RVE*E2"], SLOW), place("d1", 43.2, ["FR*RVE*E3"], FAST, plugs=BOTH[:1]), place("d2", 43.3, ["FR*RVE*E4"], FAST, plugs=BOTH[:1]),
          place("mixed", 43.4, ["FR*RVE*E5*1", "FR*RVE*E5*2"], FAST, SLOW, plugs=BOTH), place("rest", 43.5, ["FR*RVE*E6*1", "FR*RVE*E6*2"], SLOW, tariff("new", .6), plugs=BOTH),
          place("levels", 43.6, ["FR*RVE*E7*1", "FR*RVE*E7*2", "FR*RVE*E7*3"], SLOW, tariff("new2", .6), plugs=BOTH), place("open", 43.7, ["FR*RVE*E8*1", "FR*RVE*E8*2"], tariff("x", .3), tariff("y", .4), plugs=BOTH),
          place("odd", 43.8, ["FR*RVE*E9*1", "FR*RVE*E9*2"], SLOW, tariff("cheap", .2), plugs=BOTH), place("far", 44.8, ["FR*RVE*E10"], SLOW), place("gone", 43.9, ["FR*RVE*OLD"], SLOW),
          place("curated", 44.0, ["PRIVATE1"], tariff("c", .41)), place("own", 44.1, ["FR*ELC*E1"], tariff("e", .49, ("TIME", 6, {"minDuration": 3600}), ("PARKING_TIME", 6, {"minDuration": 3600})), cpo="Electra"),
          place("power", 44.2, ["FR*RVE*E11*1", "FR*RVE*E11*2"], tariff("low", .3, maxPower=22), tariff("high", .5, minPower=23), plugs=BOTH)]
AC, DC = ("AC", 22.0), ("DC", 50.0)
ROWS = [station("S1", 43.0, (*AC, ["FR*RVE*E1"])), station("S2", 43.1, (*AC, ["FR*RVE*E2"])), station("S3", 43.2, (*DC, ["FR*RVE*E3"])), station("S4", 43.3, (*DC, ["FR*RVE*E4"])),
        *(station(f"S{n}", lat, (*DC, [f"FR*RVE*E{n}*1"]), (*AC, [f"FR*RVE*E{n}*2"])) for n, lat in ((5, 43.4), (6, 43.5), (8, 43.7), (9, 43.8), (11, 44.2))),
        station("S7", 43.6, (*DC, ["FR*RVE*E7*1"]), (*AC, ["FR*RVE*E7*2"]), ("AC", 7.4, ["FR*RVE*E7*3"])), station("S10", 43.8, (*AC, ["FR*RVE*E10"])), station("SC", 44.0, (*AC, ["FR*C*E1"])), station("SE", 44.1, (*DC, ["FR*ELC*E1"]))]


def offer(loc, code, kwh, mode="exact_national_irve_evse"):
    return {"id": f"electra-platform:{loc}:{s.key(code)}", "provider": "Electra", "countries": ["FR"], "currency": "EUR", "priority": 82, "evseIds": [code], "pricing": price(kwh),
            "metadata": {"verified": True, "identityMode": mode, "associationEvidence": {"distanceMeters": 3}, "electraLocationId": loc, "cpo": "Reveo"}}


SERVED = [offer("a1", "FR*RVE*E1", .3), offer("a2", "FR*RVE*E2", .32), offer("curated", "FR*C*E1", .4, "curated_irve_location"), offer("open", "FR*RVE*E8*2", .3), offer("gone", "FR*RVE*OLD", .32), offer("closed", "FR*RVE*E3", .9)]
DOC = {"schemaVersion": 1, "country": "FR", "generatedAt": AT, "locations": PLACES}


class Electra(unittest.TestCase):
    def build(self, **more):
        places, dates = s.merge([({**DOC, **more}, None)])
        made, residual, summary = s.compile_electra(places, dates, ROWS, SERVED)
        return {o["evseIds"][0]: o for t in made.values() for o in t}, residual, summary, made

    def test_latest_prices(self):
        by, residual, summary, made = self.build()
        self.assertEqual({e: o["pricing"]["rules"][0]["pricePerKwh"] for e, o in by.items()}, {
            "FR*RVE*E1": .32, "FR*RVE*E2": .32, "FR*RVE*E3": .55, "FR*RVE*E4": .55, "FR*RVE*E5*1": .55, "FR*RVE*E5*2": .32, "FR*RVE*E6*1": .6, "FR*RVE*E6*2": .32, "FR*RVE*E7*1": .6,
            "FR*RVE*E8*2": .3, "FR*C*E1": .41, "FR*ELC*E1": .49, "FR*RVE*E11*1": .5, "FR*RVE*E11*2": .3})
        self.assertEqual(summary["changes"], {"new": 10, "price updated": 2, "same price": 2, "withdrawn": 2})
        self.assertEqual((by["FR*C*E1"]["metadata"]["identityMode"], by["FR*C*E1"]["metadata"]["checkedAt"]), ("curated_irve_location", AT))
        own = by["FR*ELC*E1"]["pricing"]
        self.assertEqual((own["priceSelectionBasis"], own["verifiedTimeBands"], own["rules"][0]["afterMinutesComponent"]), ("session_start_local_time", [.49, [[0, 1440, 3600, 6, None]], 0], "CONNECTED_TIME"))
        why = {e["evseId"]: e["reason"] for r in residual for e in r["evses"]}
        self.assertEqual((why["FR*RVE*E10"], why["FR*RVE*OLD"], why["FR*RVE*E9*1"], why["FR*RVE*E7*2"]), ("code_found_far_away", "not_in_register", "several_tariffs_without_proof", "several_tariffs_without_proof"))
        self.assertEqual(s.engine_check(made)["incomplete"], 0)

    def test_later_partial_reading(self):
        full = {**DOC, "generatedAt": OLD}
        coverage = {"initialTotal": 5000, "pagesExpected": 50, "pagesRead": 50, "duplicates": 1, "terminalTotal": 5000, "uniqueLocations": 4999}
        late = {"country": "FR", "generatedAt": AT, "coverage": coverage, "locations": [place("a1", 43.0, ["FR*RVE*E1"], tariff("slow", .35))]}
        self.assertTrue(s.usable(late))
        self.assertFalse(s.usable({**late, "coverage": {**coverage, "pagesRead": 49}}) or s.usable({**late, "coverage": {**coverage, "duplicates": 90}}) or s.usable(DOC))
        places, dates = s.merge([(late, None), (full, None)])
        self.assertEqual((len(places), dates["a1"], dates["a2"]), (len(PLACES), AT, OLD))

    def tree(self, root, tiles):
        listed = [{"id": n, "file": n + ".json.gz", "count": len(o), "sha256": sha(gzip.compress(encode({"schemaVersion": 1, "country": "FR", "emspOffers": o}), mtime=0))} for n, o in tiles.items()]
        gz = lambda x: gzip.compress(encode(x), mtime=0)
        index = encode({"schemaVersion": 1, "country": "FR", "tileSizeDegrees": .5, "stats": {}, "tiles": listed, "nativeHomogeneousScopeReceipts": [{}]})
        files = {**{f"{PREFIX}{n}.json.gz": gz({"schemaVersion": 1, "country": "FR", "emspOffers": o}) for n, o in tiles.items()}, INDEX: index, PREFIX + s.MEMBER: gz({}), s.RESIDUALS: gz({}), STATIC: gz(ROWS),
                 REVIEW: gz({"platforms": {"electroverse": {"review": [1]}, "electra": {"manifestSha256": sha(index), "review": [{"offerId": SERVED[1]["id"]}]}}}), s.RENEWALS: encode({"sources": [{"id": s.ID}, {"id": "x"}]}),
                 s.REGISTRY: encode({"sources": [{"id": "x"}, {"id": s.ID, "tariffCollectedAt": OLD, "verifiedZeroEnergyLocations": [], "verifiedTimeFees": {}}]})}
        for p, b in files.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_bytes(b)
        manifest = {"engine": "e" * 64, "files": {p: sha(b) for p, b in files.items()}}
        self.sign(root, encode(manifest))
        return manifest

    def sign(self, root, raw):
        (root / DATA).write_bytes(raw)
        (root / POINTER).write_bytes(encode({"revision": "a" * 40, "manifestSha256": sha(raw)}))

    def test_publication_then_global_rebuild(self):
        art = {"id": 9, "workflow_run": {"id": 7}}
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two, mock.patch.object(s, "newest", return_value=[(DOC, art)]):
            root, rebuilt = Path(one), Path(two)
            self.tree(root, {"t_86_3": SERVED, "t_10_3": []})
            _, report = s.compiled(root, "e" * 64)
            self.assertEqual((report["decision"], report["summary"]["shownBefore"], report["summary"]["hiddenBefore"]), ("accepted", 5, 1))
            served = json.loads((root / DATA).read_bytes())
            for p, digest in served["files"].items():
                self.assertEqual(sha((root / p).read_bytes()), digest, p)
            self.assertNotIn(PREFIX + "t_10_3.json.gz", served["files"])
            review = s.core.read(root, served["files"], REVIEW)["platforms"]
            self.assertEqual((review["electroverse"], review["electra"]["review"], review["electra"]["manifestSha256"]), ({"review": [1]}, [], served["files"][INDEX]))
            self.sign(root, (root / DATA).read_bytes())
            self.assertEqual(s.compiled(root, "e" * 64)[1]["decision"], "unchanged")
            again = self.tree(rebuilt, {"t_86_3": SERVED, "t_10_3": []})
            self.assertEqual(retain(root, rebuilt, served, again)["retrievedAt"], AT)
            electra = lambda m: {p: d for p, d in m["files"].items() if p.startswith(PREFIX)}
            self.assertEqual(electra(again), electra(served))
            for p, digest in again["files"].items():
                self.assertEqual(sha((rebuilt / p).read_bytes()), digest, p)
            self.assertEqual(s.core_row(s.core.read(rebuilt, again["files"], s.REGISTRY))["tariffCollectedAt"], AT)
            self.assertIsNone(retain(root, rebuilt, served, again))


if __name__ == "__main__":
    unittest.main()
