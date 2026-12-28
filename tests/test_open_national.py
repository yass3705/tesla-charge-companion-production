import copy, gzip, json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_open_national as s

ENGINE = "e" * 40
POINT = lambda code, power=22.0, kind="AC", key="code": {key: code, "plugs": [["", kind, power]]}


def place(ident, name="Place", operator="SWIO", points=(), part="others", lat=49.6, **more):
    return {"part": part, "id": ident, "name": name, "address": "1, rue X", "postcode": "L-1234", "city": "Ville", "lat": lat, "lon": 6.1, "operator": operator, "hours": None, "points": list(points), **more}


def document(places, at="2026-12-28T19:00:00Z"):
    return {"schemaVersion": 1, "country": "LU", "attribution": "data.public.lu", "retrievedAt": at, "places": places}


MANY = [place(f"p{i:03}", points=[POINT(f"LU*SWO*E{i}")]) for i in range(700)]


class OpenNational(unittest.TestCase):
    def base(self, folder, registry=(), renewals=()):
        files = {s.REGISTRY: s.encode({"sources": [{"id": "tesla-global"}, *registry]}), s.RENEWALS: s.encode({"sources": [{"id": "other"}, *renewals]})}
        return self.write(folder, files)

    def write(self, folder, files):
        for p, b in files.items():
            (folder / p).parent.mkdir(parents=True, exist_ok=True)
            (folder / p).write_bytes(b)
        manifest = {"engine": ENGINE, "files": {p: s.sha(b) for p, b in files.items()}}
        (folder / s.DATA).write_bytes(s.encode(manifest))
        (folder / s.POINTER).write_bytes(s.encode({"revision": "a" * 40, "manifestSha256": s.sha(s.encode(manifest))}))
        return manifest

    def run_on(self, folder, places, at="2026-12-28T19:00:00Z", lost=0):
        doc = document(places, at)
        seen = lambda assets, base, country: [["LU:national:" + r[0], r[1], r[2], r[3], r[4], r[5], r[8][lost:]] for r in json.loads(gzip.decompress((base / s.FOLDER("LU") / "all.json.gz").read_bytes()))]
        return s.evaluate(folder, ENGINE, Path("."), read=lambda country, pinned: (doc, {"id": 7, "workflow_run": {"id": 8}}) if country == "LU" else None, seen=seen)

    def test_rows(self):
        rows, held, _ = s.compiled("LU", document([
            place("A", "SuperChargy - Aire", "Chargy", [POINT("CP1-1", 400.0, "DC", "number")], "chargy", postcode="8309"),
            place("B", "Chargy Ok - Mairie", "Chargy", [POINT("CP2-1", key="number")], "chargy"), place("C", "VdL - Glacis", "Chargy", [POINT("CP3-1", key="number")], "chargy"),
            place("D", points=[POINT("LU*SWO*E1"), POINT("LUSWOE1"), POINT("LU*SWO*E2", 0), {"code": "LU*SWO*E3", "plugs": [["", "AC", 22.0], ["", "DC", 50.0]]}], hours=[[1, "06:00", "20:00"]]),
            place("E", points=[POINT("LU*SWO*E4", 0)]), place("F", operator="Tesla", points=[POINT("LU*TSL*E1")]), place("G", lat=48.0, points=[POINT("LU*SWO*E5")])]))
        self.assertEqual([(r[0], r[5], r[6]) for r in rows], [("A", "SuperChargy", 1), ("B", "Chargy OK", 1), ("C", "Chargy", 1), ("D", "SWIO", 2)])
        self.assertEqual(rows[0][:9], ["A", "SuperChargy - Aire", "1, rue X, 8309 Ville", 49.6, 6.1, "SuperChargy", 1, [], [["CP1-1", "SuperChargy · CP1-1", "DC", 400.0, 1, [], ["CP1-1"]]]])
        self.assertEqual((rows[3][2], rows[3][7], [c[0:4:3] for c in rows[3][8]]), ("1, rue X, 1234 Ville", [[1, "06:00", "20:00"]], [["LU*SWO*E1", 22.0], ["LU*SWO*E3", 50.0]]))
        self.assertEqual(held, {"Tesla places": 1, "places without a point left": 1, "places without operator or outside the country": 1, "points without power": 2, "points written twice": 1})

    def test_portugal(self):
        price = [["pricePerDeliveryUnit", .6, "2026-12-01T00:00:00.000Z", ""]]
        far = lambda ident, operator, lat, lon, *points: {**place(ident, operator=operator, lat=lat, points=list(points)), "lon": lon, "postcode": "1100-148"}
        rows, held, prices = s.compiled("PT", {**document([
            far("A", "Galp Power OPC", 38.7, -9.1, {**POINT("PT*GLP*E1", 60.0, "DC"), "prices": price}, {**POINT("PT*GLP*E2", 0), "prices": price}), far("B", "", 32.6, -16.9, POINT("PT*XXX*E1")),
            far("C", "EMACOM - Telecomunicações da Madeira, Unipessoal, Lda", 32.6, -16.9, POINT("PT*EMA*E1")), far("D", "DTE, Instalacoes Especiais", 37.7, -25.6, POINT("PT*DTE*E1")),
            far("E", "Tesla", 38.7, -9.1, POINT("PT*TSL*E1")), far("F", "KLC", 40.4, -3.7, POINT("PT*KLC*E1"))]), "country": "PT"})
        self.assertEqual([(r[0], r[5]) for r in rows], [("A", "Galp"), ("B", s.NAMELESS), ("C", "EMACOM - Telecomunicações da Madeira"), ("D", "DTE")])
        self.assertEqual((rows[0][2], prices), ("1, rue X, 1100-148 Ville", {"PT*GLP*E1": price}))
        self.assertEqual(held, {"Tesla places": 1, "places without operator or outside the country": 1, "points without power": 1})
        code = lambda who, name, evse, city="Porto": {**far("id " + name, who, 41.1, -8.6, POINT(evse)), "name": name, "city": city}
        found = s.shown("PT", places := [code("Modelo Continente Hipermercados, S.A.", "0001PL0011", "PT*CNT*E0001PL0011*1"), code("", "0001PL0014", "PT*CNT*E0001PL0014*1", ""), code("Galp Power OPC", "Lidl Braga", "PT*GLP*E1"),
                                         code("High Green Power", "HGP 1", "PT*HGP*E1"), *(code("HighGreenPower", f"Hotel {n}", "PT*HGP*E2") for n in "AB"), code("", "PVZ-00012", "PT*ZZZ*E1")])
        self.assertEqual([found[id(p)] for p in places], [("Continente", "Continente Porto"), ("Continente", "Continente"), ("Galp", "Lidl Braga"), ("HighGreenPower", "HighGreenPower Porto"), ("HighGreenPower", "Hotel A"), ("HighGreenPower", "Hotel B"), (s.NAMELESS, "PVZ-00012")])
        made = s.written("PT", rows, {"retrievedAt": "x", "attribution": "y"}, prices)
        self.assertEqual(json.loads(gzip.decompress(made[s.PRICES("PT")])), prices)
        import abroad_official_cards as cards
        self.assertEqual((s.PRICES("PT"), s.FOLDER("PT") + "all.json.gz"), (cards.PRICES_PT, cards.COUNTRIES["PT"][1]))
        self.assertTrue(set(cards.PORTUGAL) <= {n for _, n in s.TRADE} | {"REMO"})
        self.assertEqual([s.operator({"operator": o}, "PT") for o in ("Galp | Mobiletric", "Galpgeste", "Powerdot, S.A", "Atlante Infra Portugal, S.A", "Modelo Continente Hipermercados, S.A.", "Prio.E Mobility Solutions, Lda", "Loulé Concelho Global, EM", "REMO")],
                         ["Galp", "Galp", "Powerdot", "Atlante", "Continente", "Prio", "Loulé Concelho Global", "REMO"])

    def test_publication_then_a_newer_shorter_and_older_list(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            self.base(folder)
            first = self.run_on(folder, MANY)
            self.assertEqual((first["decision"], first["countries"]["LU"]["stations"], first["countries"]["LU"]["seenBySite"]), ("accepted", 700, {"stations": 700, "points": 700}))
            registry, renewals, manifest = (json.loads((folder / p).read_bytes()) for p in (s.REGISTRY, s.RENEWALS, s.DATA))
            self.assertEqual([r["id"] for r in registry["sources"]], ["tesla-global", "luxembourg-national"])
            self.assertEqual((registry["sources"][1]["adapter"], registry["sources"][1]["countries"]), ("national-compact-v4", ["LU"]))
            self.assertEqual(renewals["sources"][1]["served"]["sourceRetrievedAt"], "2026-12-28T19:00:00Z")
            index = json.loads((folder / s.FOLDER("LU") / "manifest.json").read_bytes())
            self.assertEqual((index["schemaVersion"], index["stationCount"], [t["file"] for t in index["tiles"]]), (4, 700, ["tile_49_6.json.gz"]))
            for p, digest in manifest["files"].items():
                self.assertEqual(s.sha((folder / p).read_bytes()), digest)
            again = lambda: (folder / s.POINTER).write_bytes(s.encode({"revision": "a" * 40, "manifestSha256": s.sha((folder / s.DATA).read_bytes())}))
            again()
            self.assertEqual(self.run_on(folder, MANY)["decision"], "unchanged")
            short = self.run_on(folder, MANY[:620], "2026-12-29T19:00:00Z")
            self.assertEqual((short["decision"], short["countries"]["LU"]["decision"]), ("unchanged", "kept"))
            moved = [{**p, "lat": 50.1} for p in MANY]
            self.assertIn(s.FOLDER("LU") + "tile_49_6.json.gz", self.run_on(folder, moved, "2026-12-29T19:00:00Z")["changedPaths"])
            self.assertFalse((folder / s.FOLDER("LU") / "tile_49_6.json.gz").exists())

    def test_the_site_must_read_every_point(self):
        with tempfile.TemporaryDirectory() as work:
            self.base(Path(work))
            with self.assertRaisesRegex(ValueError, "the site reads"):
                self.run_on(Path(work), MANY, lost=1)

    def test_a_global_build_keeps_the_stations(self):
        with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as built:
            target, source = Path(work), Path(built)
            self.base(target)
            self.run_on(target, MANY)
            old, new = json.loads((target / s.DATA).read_bytes()), self.base(source)
            self.assertEqual(s.retain(target, source, old, new), {"keptFiles": 3, "countries": ["LU"]})
            self.assertEqual({p: d for p, d in new["files"].items()}, old["files"])
            for p, digest in new["files"].items():
                self.assertEqual(s.sha((source / p).read_bytes()), digest)
            broken = copy.deepcopy(old)
            broken["files"][s.FOLDER("LU") + "all.json.gz"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "unverified"):
                s.retain(target, source, broken, self.base(source))
            self.assertIsNone(s.retain(source, target, self.base(source), self.base(target)))


if __name__ == "__main__":
    unittest.main()
