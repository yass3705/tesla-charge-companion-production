import copy, gzip, json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_zunder_native as z
from retain_zunder_latest import retain
from stage_v9_collection import candidates
from stage_verified_uk_pcpr import encode, sha

PLANS = {"easy": {"monthlyFeeEur": 1.99, "futureChargeCreditPercent": 3.0}, "pro": {"monthlyFeeEur": 11.99, "futureChargeCreditPercent": 5.0}}
FLAT = [{"start": "00:00", "end": "24:00", "noPlan": .59, "easy": .51, "pro": .42}]
BANDS = [{"start": "00:00", "end": "08:00", "noPlan": .51, "easy": .44, "pro": .36}, {"start": "08:00", "end": "18:00", "noPlan": .68, "easy": .59, "pro": .48},
         {"start": "18:00", "end": "22:00", "noPlan": .7, "easy": .6, "pro": .5}, {"start": "22:00", "end": "24:00", "noPlan": .68, "easy": .59, "pro": .48}]
ZONE = {"FR": "Europe/Paris", "ES": "Europe/Madrid", "PT": "Europe/Lisbon"}


def site(ident, name, country, bands=None, plans=PLANS, at="2026-12-24T22:10:00Z"):
    return {"id": ident, "name": name, "country": country, "currency": "EUR", "vatIncluded": True, "timeZone": ZONE[country],
            "plans": plans, "bands": bands or (BANDS if country == "ES" else FLAT), "retrievedAt": at}


def source(stations, held=()):
    return {"schemaVersion": 1, "dataset": "zunder-station-tariffs", "operator": "Zunder", "publicationStatus": "candidate_validated_source",
            "source": {"official": True, "api": "https://www.zunder.com/api"}, "generatedAt": "2026-12-24T22:14:00Z", "stations": stations, "held": list(held),
            "counts": {"valid": len(stations), "held": len(held), "listed": len(stations) + len(held)}}


def fr(ident, name, evse, operator="ZUNDER", lat=45.0):
    return [ident, name, "a", lat, 2.0, operator, 1, [], [["g", "IRVE", "DC", 200, 1, [], evse]], None, "Zunder"]


def es(name, evse, operator="Zunder"):
    return ["u" + evse, name, "a", 40.0, -3.0, operator, 1, [], [[evse, "Zunder", "DC", 200, 1, [], []]], None, None, operator]


def reve(evse, provider="Zunder", price=.699985):
    return {"id": "es:" + evse, "provider": provider, "evseIds": [evse], "pricing": {"componentGroups": [{"kind": "ENERGY", "rules": [{"pricePerKwh": price}]}]}, "metadata": {"reveConnectorId": evse}}


def world():
    stations = ([site(i, f"FR {i}", "FR") for i in range(1, 31)] + [site(i, f"Sitio Ñ {i}", "ES") for i in range(101, 261)] + [site(900, "Porto", "PT")]
                + [site(261, "Municipal", "ES", [{"start": "00:00", "end": "24:00", "noPlan": .35}], {})])
    france = [fr(f"P{i}", f"Zunder/{i}" if i % 2 else f"fr {i}", [f"FRZUNE{i}"]) for i in range(1, 31)] + [fr("OTHER", "FR 2", ["FROTHERE1"], "AUTRE")]
    spain = [es(f"sitio n {i}", f"ES*ZUN*E{i}ER1") for i in range(101, 262) if i != 261] + [es("Municipal", "ES*ZUN*E261ER1"), es("Unknown", "ES*ZUN*E999ER1")]
    tile = {"country": "ES", "directOffers": [reve(f"ES*ZUN*E{i}ER1") for i in range(101, 111)] + [reve("ES*ZUN*E999ER1"), reve("ES*ZUN*E101ER1", "Diputación"), reve("ES*IBD*E1", "Iberdrola", .4)]}
    raw = gzip.compress(json.dumps(tile).encode(), mtime=0)
    offers = {"country": "FR", "directOffers": [{"id": "plenitude", "value": 1}],
              "subscriptionOffers": [{"id": "zunder-easy", "selectionId": "zunder-easy", "countries": ["FR"]}, {"id": "zunder-pro", "selectionId": "zunder-pro", "countries": ["FR"]}, {"id": "other"}]}
    files = {z.FR_STATIC: gzip.compress(json.dumps(france).encode()), z.ES_STATIC: gzip.compress(json.dumps(spain).encode()), z.FR_PATH: encode(offers),
             z.REGISTRY: encode({"sources": [{"id": "spain-reve-offers"}, {"id": z.FR_ROW}]}), z.REVE + "a.json.gz": raw,
             z.REVE + "manifest.json": json.dumps({"offerCount": 13, "tiles": [{"file": "a.json.gz", "sha256": sha(raw), "count": 13}]}).encode()}
    return stations, files


class Zunder(unittest.TestCase):
    def build(self, change=None, prior=None, earlier=None):
        stations, files = world()
        if change:
            change(stations, files)
        return z.compile_all(z.read_source(source(stations)), earlier, prior or {}, files.__getitem__, {"artifactId": 1}), files

    def test_station_prices_replace_flat_and_registry_copies(self):
        (files, proof, served), before = self.build()
        self.assertEqual((proof["FR"]["stations"], proof["ES"]["stations"], proof["PT"]["served"]), (30, 161, False))
        doc = json.loads(files[z.FR_PATH])
        self.assertEqual([o["id"] for o in doc["directOffers"] if not z.is_zunder(o)], ["plenitude"])
        self.assertEqual([o["id"] for o in doc["subscriptionOffers"] if not z.is_zunder(o)], ["other"])
        plans = {o["subscriptionId"]: o for o in served["france"]["subscriptionOffers"]}
        self.assertEqual({k: o["pricing"]["rules"][0]["pricePerKwh"] for k, o in plans.items()}, {"zunder-easy": .51, "zunder-pro": .42})
        self.assertNotIn("FROTHERE1", sum((o["evseIds"] for o in served["france"]["directOffers"]), []))
        spanish = json.loads(files[z.ES_PATH])
        self.assertEqual([[r["start"] for r in o["pricing"]["rules"]] for o in spanish["subscriptionOffers"]], [["00:00", "08:00", "18:00", "22:00"]] * 2)
        self.assertNotIn("ES*ZUN*E261ER1", sum((o["evseIds"] for o in spanish["subscriptionOffers"]), []))
        self.assertIn("ES*ZUN*E261ER1", sum((o["evseIds"] for o in spanish["directOffers"]), []))
        tile = json.loads(gzip.decompress(files[z.REVE + "a.json.gz"]))["directOffers"]
        self.assertEqual([(o["provider"], o["evseIds"][0]) for o in tile], [("Zunder", "ES*ZUN*E999ER1"), ("Diputación", "ES*ZUN*E101ER1"), ("Iberdrola", "ES*IBD*E1")])
        manifest = json.loads(files[z.REVE + "manifest.json"])
        self.assertEqual((manifest["offerCount"], manifest["tiles"][0]["count"], manifest["tiles"][0]["sha256"]), (3, 3, sha(files[z.REVE + "a.json.gz"])))
        run = subprocess.run(["node", str(ROOT / "scripts/verify_zunder_native.cjs")], input=json.dumps(served), text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["evses"]["ES"], {"direct": 161, "zunder-easy": 160, "zunder-pro": 160})
        again, _, _ = z.compile_all(z.read_source(source(world()[0])), None, {}, lambda p: files.get(p) or before[p], {"artifactId": 1})
        self.assertTrue(all(files[p] == b for p, b in again.items()))

    def test_ambiguous_names_and_evses_get_no_price(self):
        def far(stations, files):
            rows = json.loads(gzip.decompress(files[z.FR_STATIC])); rows += [fr("P2b", "FR 2", ["FRZUNE2b"], lat=46.0), fr("X", "x", ["FRZUNE3"], "AUTRE")]
            files[z.FR_STATIC] = gzip.compress(json.dumps(rows).encode())
        (_, proof, served), _ = self.build(far)
        ids = sum((o["evseIds"] for o in served["france"]["directOffers"]), [])
        self.assertFalse({"FRZUNE2", "FRZUNE2b", "FRZUNE3"} & set(ids))
        self.assertEqual(proof["FR"]["held"], {"station_without_published_price": 2, "ambiguous_evse": 1})
        def near(stations, files):
            rows = json.loads(gzip.decompress(files[z.FR_STATIC])) + [fr("P2b", "FR 2", ["FRZUNE2b"])]
            files[z.FR_STATIC] = gzip.compress(json.dumps(rows).encode())
        (_, _, served), _ = self.build(near)
        self.assertTrue({"FRZUNE2", "FRZUNE2b"} <= set(served["france"]["directOffers"][0]["evseIds"]))

    def test_unsafe_sources_and_coverage_loss_are_refused(self):
        with self.assertRaisesRegex(ValueError, "coverage"):
            self.build(prior={"scopeProof": {"ES": {"stations": 300}}})
        for field, value in (("currency", "GBP"), ("vatIncluded", False), ("timeZone", "Europe/London"), ("bands", BANDS[1:]), ("bands", [{**FLAT[0], "noPlan": 0}])):
            bad = world()[0]; bad[0] = {**bad[0], field: value}
            with self.assertRaises(ValueError):
                z.read_source(source(bad))

    def test_failed_station_keeps_its_recent_price_only(self):
        doc = source([site(1, "a", "FR")], [{"id": 2}, {"id": 3}])
        prior = {"stations": [site(2, "b", "FR", at="2026-12-20T08:00:00Z"), site(3, "c", "FR", at="2026-12-10T08:00:00Z"), site(4, "gone", "FR")]}
        self.assertEqual([s["id"] for s in z.merge_held(doc, prior)[0]], [1, 2])

    def test_only_its_own_workflow_is_trusted(self):
        record = {"id": 5, "name": "tcc-v9-collection-EU_zunder_stations", "expired": False, "created_at": "2026-12-24T22:14:00Z", "digest": "sha256:" + "a" * 64, "size_in_bytes": 9,
                  "workflow_run": {"id": 7, "head_branch": "main", "repository_id": 1, "head_repository_id": 1, "head_sha": "b" * 40}}
        run = lambda path: lambda _: {"id": 7, "status": "completed", "path": path, "head_branch": "main", "head_sha": "b" * 40, "event": "schedule", "repository": {"id": 1}}
        self.assertEqual(len(list(candidates([record], z.SOURCE, run(z.WORKFLOW), workflow=z.WORKFLOW))), 1)
        self.assertEqual(list(candidates([record], z.SOURCE, run(z.WORKFLOW))), [])
        self.assertEqual(list(candidates([record], z.SOURCE, run(".github/workflows/v9-scheduled.yml"), workflow=z.WORKFLOW)), [])

    def test_global_build_keeps_prices_and_other_updates(self):
        (files, _, served), before = self.build()
        receipt = {"policy": z.POLICY, "rulesSha256": sha(encode(served["france"])), "files": {p: sha(files[p]) for p in (z.ES_PATH, z.STATIONS)}}
        old = {**before, **files, z.RENEWALS: encode({"sources": [{"id": z.FR_ROW, "operatorReceipts": {"zunder": receipt}}]})}
        fresh_offers = json.loads(before[z.FR_PATH]); fresh_offers["directOffers"][0]["value"] = 2
        fresh = {**before, z.FR_PATH: encode(fresh_offers), z.RENEWALS: encode({"sources": [{"id": z.FR_ROW, "operatorReceipts": {"plenitude": {}}}]})}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for p, b in fresh.items():
                (root / p).parent.mkdir(parents=True, exist_ok=True); (root / p).write_bytes(b)
            report = retain(root, {p: sha(b) for p, b in old.items()}, {p: sha(b) for p, b in fresh.items()}, old.__getitem__)
            self.assertEqual(set(report), {z.FR_PATH, z.ES_PATH, z.STATIONS, z.REGISTRY, z.RENEWALS})
            got = json.loads((root / z.FR_PATH).read_bytes())
            self.assertEqual(z.zunder_rows(got), served["france"])
            self.assertEqual(got["directOffers"][0]["value"], 2)
            self.assertEqual((root / z.ES_PATH).read_bytes(), files[z.ES_PATH])
            self.assertEqual(json.loads((root / z.REGISTRY).read_bytes())["sources"][-1], z.ES_SOURCE)
            self.assertEqual(set(json.loads((root / z.RENEWALS).read_bytes())["sources"][0]["operatorReceipts"]), {"plenitude", "zunder"})
            broken = {**old, z.ES_PATH: b"{}"}
            with self.assertRaises(ValueError):
                retain(root, {p: sha(b) for p, b in broken.items()}, {p: sha((root / p).read_bytes()) for p in fresh}, broken.__getitem__)


if __name__ == "__main__":
    unittest.main()
