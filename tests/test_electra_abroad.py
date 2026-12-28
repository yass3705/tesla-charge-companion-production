import gzip, io, json, sys, tempfile, unittest, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import abroad_lane as lane
import stage_electra_abroad as s
from retain_electra_abroad import retain
from stage_v9_collection import sha

AT = "2026-12-27T17:00:00Z"
COVERAGE = {"initialTotal": 9, "terminalTotal": 9, "uniqueLocations": 9, "duplicates": 0, "pagesRead": 2, "pagesExpected": 2}


def tariff(ident, kwh, currency="EUR", *more):
    return {"chargeTariffId": ident, "currency": currency, "currentPricePerKwh": kwh, "elements": [{"restrictions": {}, "priceComponents": [{"type": "ENERGY", "price": kwh}]}, *more]}


def place(ident, lat, codes, *tariffs, plugs=("type2",), country="BE", cpo="Reveo", lon=4.0):
    return {"id": ident, "name": ident, "country": country, "coordinates": {"latitude": lat, "longitude": lon}, "connectorTypes": list(plugs), "maxPower": 22000, "cpo": {"name": cpo}, "operator": None,
            "evses": [{"id": c, "evseId": c} for c in codes], "chargeTariffs": list(tariffs)}


def point(ident, lat, *evses, lon=4.0, operator="Reveo"):
    return [ident, ident, "Rue 1", lat, lon, operator, [[e, list(aliases), [plug]] for e, plug, *aliases in evses]]


def offers(tiles):
    return [o for t in tiles.values() for o in t]


AC, DC = ("AC", 22), ("DC", 150)


class Abroad(unittest.TestCase):
    def test_one_offer_per_place_and_price_on_the_points_of_tcc(self):
        places = [place("a", 50.0, ["BE*VIA*E1*1", "BE*VIA*E1*2", "BE*VIA*E9"], tariff("t", .5)), place("far", 51.0, ["BE*VIA*E2"], tariff("t", .5)), place("none", 50.5, ["BE*VIA*E3"], tariff("t", .5))]
        points = [point("S1", 50.0, ("uuid-1", AC, "BE-VIA-E1-1"), ("uuid-2", AC, "BE-VIA-E1-2")), point("S2", 50.2, ("BE.VIA.E2", AC))]
        tiles, summary = s.compiled("BE", places, points, AT)
        [o] = offers(tiles)
        self.assertEqual((o["evseIds"], o["countries"], o["currency"], o["metadata"]["identityMode"]), (["uuid-1", "uuid-2"], ["BE"], "EUR", "exact_national_evse"))
        self.assertEqual((summary["points"], summary["codes"], summary["codesInInventory"]), (2, 5, 3))
        self.assertEqual(s.france.engine_check(tiles)["exact"], 1)

    def test_the_price_keeps_its_currency_even_with_time_fees(self):
        fee = {"restrictions": {"minDuration": 3600}, "priceComponents": [{"type": "TIME", "price": 6}, {"type": "PARKING_TIME", "price": 6}]}
        places = [place("a", 50.0, ["CHCCIE1"], tariff("t", .5, "CHF", fee), country="CH"), place("mixed", 50.1, ["CHCCIE2"], tariff("t", .5, "CHF"), tariff("u", .5), country="CH")]
        tiles, summary = s.compiled("CH", places, [point("S", 50.0, ("CH*CCI*E1", AC)), point("T", 50.1, ("CH*CCI*E2", AC))], AT)
        [o] = offers(tiles)
        self.assertEqual((o["currency"], {r["currency"] for r in o["pricing"]["rules"]}, summary["heldPlacesByCurrency"]), ("CHF", {"CHF"}, 1))
        self.assertIn("verifiedTimeBands", o["pricing"])

    def test_dutch_points_are_shown_by_power(self):
        raw = [{"stationId": "NL:X:1", "evses": [{"evseId": f"NLXXXE{n}*1", "connectors": [{"powerType": "DC" if n > 3 else "AC_3_PHASE", "standard": "IEC_62196_T2", "powerKw": 150 if n > 3 else 11.04}]} for n in range(1, 6)]}]
        self.assertEqual(lane.dutch_points(raw)["NL:X:1"][0], ("NLXXXE1*1", {("AC", 11.0)}))
        points = [point("NL:national:NL:X:1", 52.0, ("dotnl-0-ac-11_0", ("AC", 11)), ("dotnl-1-ac-11_0", ("AC", 11)), ("dotnl-2-dc-150_0", ("DC", 150)))]
        same = [place("a", 52.0, ["NLXXXE1*1", "NLXXXE2*1"], tariff("t", .4), country="NL"), place("b", 52.0, ["NLXXXE4*1"], tariff("f", .7), country="NL", plugs=("combo-ccs-eu",)),
                place("c", 52.0, ["NLXXXE5*1"], tariff("g", .8), country="NL", plugs=("combo-ccs-eu",))]
        tiles, summary = s.compiled("NL", same, points, AT, lane.dutch_points(raw))
        slow = [o for o in offers(tiles) if o["connectorKinds"] == ["AC"]]
        self.assertEqual([(o["stationIds"], o["minPowerKw"], o["maxPowerKw"], "evseIds" in o, o["pricing"]["rules"][0]["pricePerKwh"]) for o in slow], [(["NL:national:NL:X:1"], 11, 11, False, .4)])
        fast = [o for o in offers(tiles) if o["connectorKinds"] == ["DC"]]  # two prices on one line: both are shown
        self.assertEqual((sorted(o["pricing"]["rules"][0]["pricePerKwh"] for o in fast), {o["metadata"]["tariffAttributionEvidence"] for o in fast}), ([.7, .8], {s.france.SEVERAL}))
        self.assertEqual((summary["points"], summary["pointsWithSeveralPrices"]), (2, 1))

    def test_a_tariff_that_nothing_tells_apart_is_never_chosen(self):
        places = [place("a", 40.0, ["ESXXXE1", "ESXXXE2"], tariff("x", .3), tariff("y", .5), country="ES", plugs=("type2", "combo-ccs-eu"))]
        tiles, _ = s.compiled("ES", places, [point("S", 40.0, ("ES*XXX*E1", AC), ("ES*XXX*E2", DC))], AT)
        self.assertEqual({o["metadata"]["tariffAttributionEvidence"] for o in offers(tiles)}, {s.france.SEVERAL})
        self.assertEqual({tuple(o["evseIds"]) for o in offers(tiles)}, {("ES*XXX*E1", "ES*XXX*E2")})

    def test_the_fee_of_a_full_station_is_the_one_of_the_tariff(self):
        own = tariff("t", .54, "EUR", *({"restrictions": {**({"minDuration": a} if a else {}), "maxDuration": b}, "priceComponents": [{"type": "CONGESTION_TIME", "price": fee}]} for a, b, fee in ((0, 300, 0), (300, 12300, 30))))
        tiles, _ = s.compiled("BE", [place("a", 50.0, ["BE*ELC*E11"], own, cpo="Electra", plugs=("combo-ccs-eu",))], [point("S", 50.0, ("BE*ELC*E11", DC))], AT)
        [rule] = offers(tiles)[0]["pricing"]["rules"]
        policy = rule["electraCongestionPolicy"]
        self.assertEqual((rule["ocpiCongestionDurationBands"][1], policy["graceMinutes"], policy["rateEurPerMinute"], policy["capEur"], policy["dcOnly"]), ([300, 12300, .5], 5, .5, 100, True))

    def test_energy_due_from_one_second_hides_nothing_of_the_grid(self):
        element = lambda kind, price, start: {"restrictions": {"minDuration": start}, "priceComponents": [{"type": kind, "price": price}]}
        grid = {"chargeTariffId": "t", "currency": "EUR", "currentPricePerKwh": .79, "elements": [element("ENERGY", .79, 1), element("TIME", 14.28, 1800), element("PARKING_TIME", 14.28, 1800)]}
        tiles, summary = s.compiled("DE", [place("a", 50.0, ["DEEBWE11"], grid, country="DE", cpo="EnBW", plugs=("combo-ccs-eu",))], [point("S", 50.0, ("DE*EBW*E11", DC))], AT)
        [rule] = offers(tiles)[0]["pricing"]["rules"]
        self.assertEqual((rule["pricePerKwh"], rule["afterMinutesRate"], rule["afterMinutesThreshold"], rule["afterMinutesComponent"], summary["unreadGrids"]), (.79, .238, 30, "CONNECTED_TIME", []))
        self.assertEqual(s.france.engine_check(tiles)["longStay"], {})

    def test_local_time(self):
        self.assertEqual((s.zone("GB", 52), s.zone("ES", 28), s.zone("ES", 40), s.zone("DE", 50)), ("Europe/London", "Atlantic/Canary", "Europe/Madrid", "Europe/Berlin"))

    def test_only_a_whole_reading(self):
        good = {"schemaVersion": 1, "dataset": "electra-platform-abroad", "coverage": COVERAGE}
        self.assertTrue(s.usable(good))
        for bad in ({"pagesRead": 1}, {"duplicates": 9}, {"uniqueLocations": 4}, {"terminalTotal": None}):
            self.assertFalse(s.usable({**good, "coverage": {**COVERAGE, **bad}}))

    def archive(self, **more):
        bodies = {f"{c}.ndjson.gz": gzip.compress(b"".join(json.dumps({"id": i}).encode() + b"\n" for i in ("one", "twice", "twice", "seen"))) for c in s.COUNTRIES}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("manifest.json", json.dumps({"schemaVersion": 1, "dataset": "electra-platform-abroad", "generatedAt": AT, "coverage": COVERAGE, "duplicatedIds": ["seen"], "files": {n: sha(b) for n, b in bodies.items()}, **more}))
            for n, b in bodies.items():
                z.writestr(n, b)
        raw = out.getvalue()
        return raw, {"id": 5, "size_in_bytes": len(raw), "digest": "sha256:" + sha(raw), "workflow_run": {"id": 7}}

    def test_archive_is_verified_and_a_place_listed_twice_is_left_out(self):
        raw, art = self.archive()
        self.assertEqual([p["id"] for p in s.reading(raw, art)[1]["DE"]], ["one"])
        with self.assertRaises(ValueError):
            s.reading(raw + b"x", art)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = json.loads(z.read("manifest.json"))["files"]
        raw, art = self.archive(files={n: d for n, d in files.items() if n != "LU.ndjson.gz"})
        self.assertEqual(set(s.reading(raw, art)[1]), set(s.COUNTRIES) - {"LU"})  # Read before the country was added.
        raw, art = self.archive(files={f"{c}.ndjson.gz": "0" * 64 for c in s.COUNTRIES})
        with self.assertRaises(ValueError):
            s.reading(raw, art)

    def test_global_build_keeps_the_served_prices(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            target, source, name = Path(a), Path(b), s.LANE.folder("CH") + "manifest.json"
            receipts = {"CH": {"sourceRetrievedAt": AT, "runId": 7, "artifactId": 5}}
            empty = {"sources": [{"id": "x"}]}
            old, new = {}, {}
            served = [json.loads(json.dumps(empty)) for _ in range(2)]
            s.LANE.connect(*served, receipts)
            for root, files, docs in ((target, old, served), (source, new, [empty, empty])):
                for p, doc in zip((lane.REGISTRY, lane.RENEWALS, *([name] if root == target else [])), (*docs, {"tiles": []})):
                    (root / p).parent.mkdir(parents=True, exist_ok=True)
                    (root / p).write_bytes(lane.encode(doc))
                    files[p] = sha(lane.encode(doc))
            self.assertEqual(retain(target, source, {"files": old}, {"files": new})["keptFiles"], 1)
            self.assertEqual(new, old)
            self.assertEqual([r["id"] for r in json.loads((source / lane.REGISTRY).read_bytes())["sources"]], ["x", "electra-abroad-ch"])
            self.assertIsNone(retain(source, source, {"files": {lane.RENEWALS: sha(lane.encode(empty))}}, {"files": new}) if (source / lane.RENEWALS).write_bytes(lane.encode(empty)) else None)


if __name__ == "__main__":
    unittest.main()
