import gzip, json, subprocess, sys, tempfile, unittest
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


def told(made):
    """The points whose own tariff is known."""
    return {o["evseIds"][0]: o for t in made.values() for o in t if o["metadata"]["tariffAttributionEvidence"] != s.SEVERAL}


def untold(made):
    """The others: every price that the point can have."""
    out = {}
    for o in (o for t in made.values() for o in t if o["metadata"]["tariffAttributionEvidence"] == s.SEVERAL):
        out.setdefault(o["evseIds"][0], []).append(o["pricing"]["rules"][0]["pricePerKwh"])
    return {code: sorted(prices) for code, prices in out.items()}


class Electra(unittest.TestCase):
    def test_congestion_fee_names_the_fast_tariff(self):
        slow, fast = tariff("slow", .49), tariff("fast", .64, ("CONGESTION_TIME", .4, {}))
        kinds, profiles = {}, {("AC", 22.0), ("DC", 150.0)}
        got = s.attribute(place("own", 44.1, [], slow, fast, plugs=BOTH, cpo="Electra"), profiles, kinds)
        self.assertEqual({p: (t["chargeTariffId"], why) for p, (t, why) in got.items()},
                         {p: ("fast" if p[0] == "DC" else "slow", "congestion_fee_on_fast_chargers_only") for p in profiles})
        for tariffs, cpo in (((slow, fast), "Reveo"), ((tariff("a", .49), tariff("b", .64)), "Electra")):  # another operator, or no fee to tell them apart
            other = s.attribute(place("own", 44.1, [], *tariffs, plugs=BOTH, cpo=cpo), profiles, kinds)
            self.assertNotIn("congestion_fee_on_fast_chargers_only", [why for _, why in other.values()])

    def build(self, **more):
        places, dates = s.merge([({**DOC, **more}, None)])
        made, residual, summary = s.compile_electra(places, dates, ROWS, SERVED)
        return told(made), residual, summary, made

    def test_latest_prices(self):
        by, residual, summary, made = self.build()
        self.assertEqual({e: o["pricing"]["rules"][0]["pricePerKwh"] for e, o in by.items()}, {
            "FR*RVE*E1": .32, "FR*RVE*E2": .32, "FR*RVE*E3": .55, "FR*RVE*E4": .55, "FR*RVE*E5*1": .55, "FR*RVE*E5*2": .32, "FR*RVE*E6*1": .6, "FR*RVE*E6*2": .32, "FR*RVE*E7*1": .6,
            "FR*RVE*E8*2": .3, "FR*C*E1": .41, "FR*ELC*E1": .49, "FR*RVE*E11*1": .5, "FR*RVE*E11*2": .3})
        self.assertEqual(summary["changes"], {"new": 20, "price updated": 2, "same price": 2, "withdrawn": 2})
        # Nothing tells which tariff applies: every price of the location, never one alone.
        self.assertEqual(untold(made), {"FR*RVE*E7*2": [.32, .6], "FR*RVE*E7*3": [.32, .6], "FR*RVE*E8*1": [.3, .4], "FR*RVE*E9*1": [.2, .32], "FR*RVE*E9*2": [.2, .32]})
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

    def test_points_whose_code_differs(self):
        many = lambda name, lat, cpo, codes, *t, **k: [place(f"{name}{i}", lat + i / 100, codes(i), *t, cpo=cpo, **k) for i in range(12)]
        rows = [*(station(f"T{i}", 46 + i / 100, (*AC, [f"FRTWN{i:05}A", f"FRTWN{i:05}B"])) for i in range(12)), station("V", 47.0, (*AC, ["FRREVE12345"])), station("H", 47.1, (*AC, ["FRREVE22222", "FRREVE33333"])),
                station("O", 47.2, (*AC, ["FRREVE44444"])), station("D", 47.3, (*AC, ["FRREVE55555"])), station("N", 47.4, (*DC, ["FRDRIE1"]), (*AC, ["FRDRIE2"])), station("G", 47.5, (*DC, ["FRGRFE1"]), (*AC, ["FRGRFE2"]))]
        x, y = tariff("x", .3), tariff("y", .4)
        places = [*many("twin", 46, "Pass", lambda i: [f"OLD{i}1", f"OLD{i}2"], SLOW), place("variant", 47.0, ["FR*REV*E12345*2"], SLOW), place("half", 47.1, ["FR*REV*E22222", "PRIVATE"], SLOW),
                  place("other", 47.2, ["UNKNOWN9"], SLOW, cpo="Nobody"), place("dup1", 47.3, ["FR*REV*E55555"], SLOW), place("dup2", 47.3001, ["FR*REV*E55555"], SLOW),
                  place("order", 47.4, ["FR*DRI*E1", "FR*DRI*E2"], x, y, plugs=BOTH, cpo="DRIVECO"), place("unsure", 47.5, ["FR*GRF*E1", "FR*GRF*E2"], x, y, plugs=BOTH, cpo="Greenflux")]
        for r in rows:
            r[5], r[2] = "BOUYGUES" if r[0][0] == "T" else "REVEO", "Place de la Mairie"
        for p in places:
            p["address"] = "Mairie"
        build = lambda served, there=places: s.compile_electra(there, {p["id"]: AT for p in there}, rows, served)
        made, _, summary = build([])
        by = told(made)
        self.assertEqual(untold(made), {"FRGRFE1": [.3, .4], "FRGRFE2": [.3, .4]})
        self.assertEqual({e: (o["pricing"]["rules"][0]["pricePerKwh"], (o["metadata"]["associationEvidence"] or {}).get("method")) for e, o in by.items() if not e.startswith("FRTWN")}, {
            "FRREVE12345": (.32, "code_variant"), "FRREVE22222": (.32, None), "FRREVE33333": (.32, "same_station"), "FRREVE55555": (.32, None), "FRDRIE1": (.4, None), "FRDRIE2": (.3, None)})
        self.assertEqual(sum(e.startswith("FRTWN") for e in by), 24)
        self.assertEqual({(o["metadata"]["identityMode"], o["metadata"]["associationEvidence"]["method"]) for e, o in by.items() if e.startswith("FRTWN")}, {(s.LINKED, "operator_and_place")})
        again = build([o for t in made.values() for o in t])
        self.assertEqual((again[0], again[2]["changes"]), (made, {"same price": len(by) + 4, "withdrawn": 0}))
        # Eleven coincidences are not enough to say that two names are one network.
        self.assertFalse(any(e.startswith("FRTWN") for t in build([], places[1:])[0].values() for o in t for e in o["evseIds"]))
        # Two locations claiming one point at two prices: no price.
        self.assertNotIn("FRREVE12345", {e for t in build([], [*places, place("rival", 47.0, ["FR*REV*E12345*1"], FAST)])[0].values() for o in t for e in o["evseIds"]})

    def test_two_tariffs_told_by_the_local_network_or_by_electroverse(self):
        x, y = tariff("x", .3), tariff("y", .6)
        rows = [station(f"L{i}", 45 + i / 10, (*AC, [f"FRBE3E1{i}"])) for i in range(4)] + [station("LM", 45.5, (*AC, ["FRBE3E2001"]), (*DC, ["FRBE3E2002"])), station("Z", 45.6, (*DC, ["FRZZZE1"]), (*AC, ["FRZZZE2"]))]
        # The brand charges the same price on fast charging elsewhere.
        rows += [station(f"F{i}", 46 + i / 10, (*DC, [f"FRXXXE1{i}"])) for i in range(4)]
        places = [*(place(f"l{i}", 45 + i / 10, [f"FR*BE3*E1{i}*1"], x, cpo="Alize") for i in range(4)),
                  place("two", 45.5, ["FR*BE3*E2001*1", "FR*BE3*E2002*1", "FR*BE3*E2002*2"], x, y, plugs=BOTH, cpo="Alize"), place("z", 45.6, ["FR*ZZZ*E1", "FR*ZZZ*E2"], x, y, plugs=BOTH, cpo="Other")]
        elsewhere = [place(f"f{i}", 46 + i / 10, [f"FR*XXX*E1{i}"], x, plugs=BOTH[:1], cpo="Alize") for i in range(4)]
        def prices(reference=None, there=places):
            made, _, summary = s.compile_electra(there, {p["id"]: AT for p in there}, rows, [], reference)
            return {o["evseIds"][0]: (o["pricing"]["rules"][0]["pricePerKwh"], o["metadata"]["tariffAttributionEvidence"]) for o in told(made).values()}
        by = prices()
        self.assertEqual({c: by[c][0] for c in ("FRBE3E2001", "FRBE3E2002")}, {"FRBE3E2001": .3, "FRBE3E2002": .6})
        self.assertNotIn("FRZZZE1", by)
        self.assertNotIn("FRBE3E2001", prices(there=[*places, *elsewhere]))
        order = "same_price_order_as_electroverse_here"
        # The dearer tariff goes where Electroverse is dearer, on slow charging too.
        for ac, dc, slow, fast in ((.4, .7, .3, .6), (.7, .4, .6, .3)):
            by = prices({"FRZZZE1": dc, "FRZZZE2": ac})
            self.assertEqual((by["FRZZZE1"], by["FRZZZE2"]), ((fast, order), (slow, order)))
        # Same price there, or one kind only: nothing is told.
        for reference in ({"FRZZZE1": .5, "FRZZZE2": .5}, {"FRZZZE1": .5}):
            self.assertNotIn("FRZZZE1", prices(reference))
        # Two proofs that contradict each other: no price.
        self.assertNotIn("FRBE3E2001", prices({"FRBE3E2001": .9, "FRBE3E2002": .5}))

    def test_fees_that_depend_on_the_connection_time(self):
        both = lambda price, **limits: [("TIME", price, limits), ("PARKING_TIME", price, limits)]
        def grid(*parts):
            return {"currency": "EUR", "currentPricePerKwh": None, "elements": [{"restrictions": {**FREE, **r}, "priceComponents": [{"type": k, "price": v}]} for k, v, r in parts]}
        day, night = {"startTime": "08:00", "endTime": "22:00"}, {"startTime": "22:00", "endTime": "08:00"}
        two_prices = grid(("ENERGY", .6, day), ("ENERGY", .4, night), *both(15, **day, minDuration=5400))
        steps = grid(*both(5, minDuration=28800), ("ENERGY", .4, {}), *both(1.5))
        parking = grid(("PARKING_TIME", 0, {"minDuration": 0, "maxDuration": 2700}), ("PARKING_TIME", 15, {"minDuration": 2700}), ("ENERGY", .6, {}))
        sessions = [(two_prices, "12:00", 30, 0), (two_prices, "12:00", 120, 60), (two_prices, "20:50", 20, 0), (two_prices, "20:50", 600, 0), (steps, "12:00", 60, 0), (steps, "12:00", 480, 60), (parking, "12:00", 30, 10), (parking, "12:00", 30, 60)]
        code = """const e=require('./runtime-overrides/assets/v9/pricing-engine.js');console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0)).map(([pricing,at,charge,post])=>{
          const start=new Date('2027-01-12T'+at+':00Z'),r=e.evaluateOffer({id:'x',currency:'EUR',pricing},{startAt:start.toISOString(),stationTimeZone:'Europe/Paris',energyKwh:20,chargingMinutes:charge,durationMinutes:charge+post,postChargeMinutes:post});return r.complete?r.totalEur:null})))"""
        done = subprocess.run(["node", "-e", code], input=json.dumps([[s.exact_pricing(g), *rest] for g, *rest in sessions]), text=True, capture_output=True, cwd=ROOT, check=True)
        # 21:50 in Paris: ten minutes at each price. A long session across 22:00, or parked after 45 minutes: no total rather than a wrong one.
        self.assertEqual(json.loads(done.stdout), [12, 34.5, 10, None, 9.5, 25, 12, None])
        # A free moment without energy price, or an element that could never apply: the grid is not understood.
        self.assertIsNone(s.exact_pricing(grid(*both(8, minDuration=3600))))
        self.assertIsNone(s.exact_pricing(grid(("ENERGY", .4, {}), *both(1), *both(5, minDuration=3600))))
        # Read element by element, the same lists and these ones have a total whatever the hours crossed.
        allego = grid(("PARKING_TIME", 0, {"maxDuration": 2700}), ("PARKING_TIME", 15, {"minDuration": 2700, "maxDuration": 20700}), ("PARKING_TIME", 0, {"minDuration": 20700}), ("ENERGY", .59, {}))
        nice = grid(*both(3.5, **{**day, "maxDuration": 3600}), *both(4, **{**day, "minDuration": 3600}), *both(2, **{**night, "maxDuration": 21600}))
        minute_gap = grid(("ENERGY", .59, {"startTime": "06:00", "endTime": "21:59"}), ("ENERGY", .39, {"startTime": "00:00", "endTime": "05:59"}), ("ENERGY", .39, {"startTime": "22:00", "endTime": "23:59"}), ("PARKING_TIME", 18, {"minDuration": 900}))
        week = grid(("PARKING_TIME", 6, {"dayOfWeek": ["MONDAY", "TUESDAY"], "minDuration": 3600}), ("ENERGY", .5, {}), ("FLAT", 1, {"minDuration": 120}))
        more = sessions + [(allego, "12:00", 30, 60), (allego, "12:00", 60, 600), (nice, "12:00", 120, 0), (nice, "20:00", 600, 0), (minute_gap, "20:30", 60, 60), (week, "12:00", 30, 90)]
        done = subprocess.run(["node", "-e", code], input=json.dumps([[s.exact_grid(g), *rest] for g, *rest in more]), text=True, capture_output=True, cwd=ROOT, check=True)
        for got, want in zip(json.loads(done.stdout), [12, 34.5, 10, 8.066667, 9.5, 25, 12, 23.25, 23.05, 83.05, 7.5, 13.5, 27.8, 17], strict=True):
            self.assertAlmostEqual(got, want, 4)
        shown = s.exact_grid(two_prices)["rules"]
        self.assertEqual([(r["start"], r["end"], r.get("pricePerKwh"), r.get("afterMinutesRate"), r.get("afterMinutesThreshold"), r.get("afterMinutesComponent")) for r in shown],
                         [("08:00", "22:00", .6, None, None, None), ("22:00", "08:00", .4, None, None, None), ("08:00", "22:00", None, .25, 90, "CONNECTED_TIME")])
        self.assertEqual([r["days"] for r in s.exact_grid(week)["rules"] if r.get("afterMinutesRate")], [[1, 2]])
        for unclear in (grid(*both(8, minDuration=3600)), grid(("ENERGY", .4, {}), *both(1), *both(5, minDuration=3600)), grid(("ENERGY", .4, day)), grid(("ENERGY", 0, {})), grid(("ENERGY", .4, {}), ("CONGESTION_TIME", 30, {}))):
            self.assertIsNone(s.exact_grid(unclear))
        # Only the period in force is read.
        dated = {"elements": [{"restrictions": {"startDate": a, "endDate": b}, "priceComponents": [{"type": "ENERGY", "price": p}]} for a, b, p in (("2026-01-01", "2026-06-01", .3), ("2026-06-01", None, .4))]}
        self.assertEqual([e["priceComponents"][0]["price"] for e in s.current(dated, "2026-12-25")["elements"]], [.4])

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
