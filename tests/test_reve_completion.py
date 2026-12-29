import gzip, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_reve_completion as s
from reve_partial_runtime import overlay_verified
from stage_v9_collection import sha, utc

AT = utc("2026-12-26T07:00:00Z")
ENERGY = lambda price, **more: [{"price_components": [{"type": "ENERGY", "price": price, "step_size": 1}], **more}]


def line(connector, inner, *elements, updated="2025-12-01T00:00:03Z"):
    return {connector: {"connector_id": connector, "evse_id": inner, "last_tariff_updated": updated, "tariffs": [{"currency": "EUR", "elements": e} for e in elements]}}


def codes(**known):
    return {i: {"id": i, "evse_id": code} for i, code in known.items()}


def point(code, kw=50, kind="DC", lat=38.9, operator=s.repsol.PROVIDER):
    return ["ES:" + code, code, "Calle", lat, -6.3, operator, [[code, [], [[kind, kw]]]]]


def tree(*offers):
    body = gzip.compress(json.dumps({"country": "ES", "directOffers": list(offers)}).encode(), mtime=0)
    tile = {"file": "offers_38_-7.json.gz", "sha256": sha(body), "count": len(offers), "minLat": 38.8, "maxLat": 38.85, "minLon": -6.5, "maxLon": -6.4}
    return {s.FOLDER + tile["file"]: body, s.INDEX: json.dumps({"country": "ES", "offerCount": len(offers), "tiles": [tile]}).encode()}


SERVED = {"id": "es:reve:direct:old", "provider": s.repsol.PROVIDER, "evseIds": ["ES*REP*E1*1"], "pricing": {"type": "component_groups", "componentGroups": [{"kind": "ENERGY", "rules": [{"scope": "allDay", "pricePerKwh": .48}]}]},
          "metadata": {"reveConnectorId": "old", "officialCard": {"pricePerKwh": .48, "registerPricePerKwh": .4, "tariffClass": "rapid", "url": "https://example.org"}}}


class Completion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = tempfile.mkdtemp()  # The modules of the site, as they are packaged.
        for part in ("runtime-owned", "runtime-overrides"):
            shutil.copytree(ROOT / part / "assets/v9", cls.engine, dirs_exist_ok=True)
        os.environ["TCC_DEPLOYED_ENGINE_DIR"] = cls.engine

    @classmethod
    def tearDownClass(cls):
        del os.environ["TCC_DEPLOYED_ENGINE_DIR"]
        shutil.rmtree(cls.engine)

    def run_on(self, tariffs, statuses, points, taken=()):
        files = tree(SERVED)
        out, report = s.complete(files.__getitem__, points, tariffs, statuses, AT, {s.key(t) for t in taken})
        offers = [o for p, b in out.items() if p != s.INDEX for o in json.loads(gzip.decompress(b))["directOffers"] if o["id"] != SERVED["id"]]
        return out, report, offers

    def test_two_cables_at_one_price_are_one_repsol_price(self):
        out, report, [o] = self.run_on({**line("a", "in", ENERGY(.4)), **line("b", "in", ENERGY(.4))}, codes(**{"in": "ES*REP*E2*1"}), [point("ES*REP*E2*1")])
        self.assertEqual((o["evseIds"], o["pricing"]["componentGroups"][0]["rules"][0]["pricePerKwh"], o["metadata"]["reveConnectorIds"], o["metadata"]["officialCard"]["tariffClass"]), (["ES*REP*E2*1"], .48, ["a", "b"], "rapid"))
        index = json.loads(out[s.INDEX])
        [tile] = index["tiles"]
        self.assertEqual((index["offerCount"], tile["count"], tile["maxLat"], tile["maxLon"], tile["sha256"]), (2, 2, 38.9, -6.3, sha(out[s.FOLDER + tile["file"]])))
        # The hourly step reads the result, keeps it, and renews it only when every cable has the new price.
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for p, b in out.items():
            (folder / Path(p).name).write_bytes(b)
        receipt = {"sourceRetrievedAt": "2026-12-28T00:00:00Z", "runId": 1, "generation": "a", "artifactId": 2}
        later = "2026-12-27T00:00:00Z"
        one, two = line("a", "in", ENERGY(.5), updated=later), line("b", "in", ENERGY(.5), updated=later)
        for tariffs, count in (({}, "absent_preserved"), (one, "absent_preserved"), ({**one, **line("b", "in", ENERGY(.6), updated=later)}, "tariff_review_preserved"), ({**one, **two}, "material_updated")):
            self.assertEqual(overlay_verified(folder, tariffs, codes(**{"in": "ES*REP*E2*1"}), receipt)[1]["counts"].get(count), 2 if tariffs in ({}, one) else 1, count)

    def test_nothing_is_guessed(self):
        two = codes(x="ES*ABC*E1", y="ES*ABC*E2", z="ES*ABC*E3", v="ES*ABC*E4", w="ES*ABC*E5", t="ES*ABC*E6", u="ES*ABC*E6")
        tariffs = {**line("x1", "x", ENERGY(.4)), **line("x2", "x", ENERGY(.5)), **line("y1", "y", ENERGY(.4), ENERGY(.5)), **line("z1", "z", ENERGY(0)), **line("v1", "v", ENERGY(.4)),
                   **line("w1", "w", ENERGY(.4)), **line("t1", "t", ENERGY(.4)), **line("n1", "nameless", ENERGY(.4))}
        points = [point(f"ES*ABC*E{n}", operator="Abc") for n in (1, 2, 3, 4, 6, 7)] + [point("ES*ABC*E5", operator="Zunder")]
        out, report, _ = self.run_on(tariffs, two, points, taken=["ES*ABC*E4"])
        self.assertEqual((out, report["without"]), ({}, {"cables_with_different_prices": 1, "several_prices_on_one_cable": 1, "no_charge_price": 1, "no price line": 2, "held": 1}))

    def test_a_register_price_under_the_operators_own_list_is_not_shown(self):
        endesa = "ENDESA X WAY, S.L."
        vat = lambda price: [{"price_components": [{"type": "ENERGY", "price": price, "vat": 21, "step_size": 1}]}]
        served = lambda n, price, **more: {"id": f"es:reve:direct:{n}", "provider": endesa, "evseIds": [f"ES*ESX*E{n}"], "metadata": {"reveConnectorId": str(n)},
                                           "pricing": {"type": "component_groups", "componentGroups": [{"kind": "ENERGY", "rules": [{"scope": "allDay", "pricePerKwh": price}]}, *more.get("groups", [])]}}
        files = tree(served(1, .1089), served(2, .5687), served(3, .1089, groups=[{"kind": "FLAT", "rules": [{"scope": "allDay", "sessionFeeEur": 5}]}]), {**served(4, .1089), "provider": "Ajuntament de Canet de Mar"})
        tariffs = {**line("1", "a", vat(.09)), **line("5", "b", vat(.09)), **line("6", "c", vat(.29))}
        points = [point(f"ES*ESX*E{n}", operator=endesa) for n in (1, 2, 5, 6)]
        out, report = s.complete(files.__getitem__, points, tariffs, codes(a="ES*ESX*E1", b="ES*ESX*E5", c="ES*ESX*E6"), AT, set())
        [doc] = [json.loads(gzip.decompress(b)) for p, b in out.items() if p != s.INDEX]
        self.assertEqual(sorted(e for o in doc["directOffers"] for e in o["evseIds"]), ["ES*ESX*E2", "ES*ESX*E3", "ES*ESX*E4", "ES*ESX*E6"])
        self.assertEqual((report["removedUnderOfficialList"], report["without"]["under_the_official_price_list"], report["offers"]), ({endesa: 1}, 2, 4))
        again, _ = s.complete({**files, **out}.__getitem__, points, tariffs, codes(a="ES*ESX*E1", b="ES*ESX*E5", c="ES*ESX*E6"), AT, set())
        self.assertEqual(again, {})

    def test_a_day_that_ends_at_midnight(self):
        day = ENERGY(.372, restrictions={"start_time": "00:00", "end_time": "00:00"})
        _, _, [o] = self.run_on(line("a", "in", day), codes(**{"in": "ES*PAV*92*1"}), [point("ES*PAV*92*1", operator="PAVAPARK")])
        self.assertEqual(o["pricing"]["componentGroups"][0]["rules"], [{"scope": "allDay", "pricePerKwh": .372, "energyStepWh": 1}])

    def test_one_price_per_power_and_hour(self):
        grid = [{"price_components": [{"type": "ENERGY", "price": price, "step_size": 1}], "restrictions": {"max_power": kw, "start_time": a, "end_time": b}} for kw, prices in ((22, (.3, .35)), (450, (.4, .5)))
                for a, b, price in (("00:00", "06:59", prices[0]), ("07:00", "22:59", prices[1]), ("23:00", "23:59", prices[0]))]
        _, report, [o] = self.run_on(line("a", "in", grid), codes(**{"in": "ES*ESX*E1"}), [point("ES*ESX*E1", 22, "AC", 41.5, "ENDESA X WAY, S.L.")])
        self.assertEqual((report["added"], o["pricing"]["ocpiFirstMatch"]), (1, True))


if __name__ == "__main__":
    unittest.main()
