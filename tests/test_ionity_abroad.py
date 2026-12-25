import gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import retain_ionity_abroad as keep
import stage_ionity_abroad as s
from stage_v9_collection import sha
from stage_verified_uk_pcpr import encode

FEE = {"from": "06:00", "to": "22:00", "minDuration": 60, "pricePerMinuteGross": {"amount": "0.10", "currency": "EUR"}, "maxAmount": {"amount": "50.02", "currency": "EUR"}}
FIELD = {"DE": "pricePerKwhEur", "IT": "pricePerKwhEur", "GB": "pricePerKwhGbp"}


def reading(country, price, at, fee=None, sites=2, plugs=2):
    return {"dataset": f"ionity-direct-operated-stations-{country.lower()}", "country": country, "operator": "IONITY", "generatedAt": at, "locations": [
        {"uuid": f"{country}{n}", "cpoIdentifier": "IONITY_CPO", "country": country, "name": f"IONITY {n}", "latitude": (51.0 if country == "GB" else 45.0) + n, "longitude": -1.0 if country == "GB" else 9.0, "connectors": [
            {"uuid": f"{country}{n}-{i}", "number": i, "sourceEvseId": "", "type": "CCS", "kind": "DC", "powerKw": 350.0, FIELD[country]: price, "blockingFee": fee, "directTariffObservation": {"observedFields": {"blockingFee": fee}}}
            for i in range(1, plugs + 1)]} for n in range(sites)]}


class Fake(s.Archives):
    docs, number = {}, 7

    def newest(self, source):
        return [{"id": self.number}]

    def members(self, source, art, names):
        found = {n: s.pack(self.docs[n]) for n in names}
        return found, {"source": source, "runId": 9, "artifactId": art["id"], "dataSha256": sha(b"".join(found.values()))}, "2026-12-25T12:30:00Z"


def tree(folder):
    old = {c: s.pack(reading(c, .8, "2026-10-12T08:00:00Z")) for c in ("DE", "GB")}
    british = s.british(s.unpack(old["GB"]), "x", old["GB"])
    other = {"name": "Other", "locations": [], "tariffs": [], "summary": {"connectors": 0}}
    files = {s.RAW["DE"]: old["DE"], s.RAW["GB"]: old["GB"], s.GERMANY: s.pack({"sites": [{"id": str(n), "operator": "IONITY GmbH", "coordinates": {"latitude": 45.0 + n, "longitude": 9.0}} for n in range(2)]}),
             s.BRITAIN: s.pack({"sources": [other, british], "summary": {"totalLocations": 10, "totalEvses": 20, "totalConnectors": 20}}),
             s.CODES: encode({"matches": [{"ionityLocationUuid": "IT0", "resolvedEvses": [{"evseId": "IT*IOY*E100001"}, {"evseId": "IT*IOY*E100002"}]}],
                              "unresolvedPanStations": []}),
             s.POINTS: s.pack([["p", "", "", 45.0, 9.0, "IONITY", 2, [], [["IT*IOY*E100001"], ["IT*IOY*E100002"]]], ["q", "", "", 46.0001, 9.0, "IONITY", 1, [], [["IT*IOY*E200001"], ["IT*ENX*E200002"]]]]),
             s.REGISTRY: encode({"sources": [{"id": s.OLD, "adapter": "italy-ionity-exact-v1", "active": True}]}), s.RENEWALS: encode({"sources": [{"id": "x", "countries": ["FR"]}]})}
    write(folder, files)


def write(folder, files):
    manifest = encode({"engine": "e", "files": {p: sha(b) for p, b in files.items()}})
    for p, b in {**files, s.DATA: manifest, s.POINTER: encode({"revision": "r", "manifestSha256": sha(manifest)})}.items():
        (folder / p).parent.mkdir(parents=True, exist_ok=True)
        (folder / p).write_bytes(b)


class Abroad(unittest.TestCase):
    def setUp(self):
        hold = tempfile.TemporaryDirectory()
        self.addCleanup(hold.cleanup)
        self.base = Path(hold.name) / "a"
        tree(self.base)
        at = "2026-12-25T12:00:00Z"
        docs = {s.MEMBERS["DE"]: reading("DE", .69, at), s.MEMBERS["GB"]: reading("GB", .74, at, sites=3), s.MEMBERS["IT"]: reading("IT", .85, at, FEE)}
        for name, value in (("docs", docs), ("number", 7)):
            patch = mock.patch.object(Fake, name, value)
            patch.start(), self.addCleanup(patch.stop)
        patch = mock.patch.object(s, "Archives", Fake)
        patch.start(), self.addCleanup(patch.stop)

    def run_once(self):
        chosen = s.evaluate(self.base, "e")
        if chosen["decision"] == "accepted":
            s.evaluate(self.base, "e", json.loads(json.dumps(chosen)), True)
            (self.base / s.POINTER).write_bytes(encode({"revision": "r", "manifestSha256": sha((self.base / s.DATA).read_bytes())}))
        return chosen

    def test_the_three_countries_are_renewed_in_place(self):
        report = self.run_once()
        self.assertEqual({c: r["decision"] for c, r in report["countries"].items()}, {"DE": "renewed", "IT": "renewed", "GB": "renewed"})
        self.assertEqual(report["runtimeProof"], {"germany": {"sites": 2, "before": 2, "held": {}}, "britain": {"sites": 3, "prices": 6}, "italy": {"offers": 1, "evses": 3}})
        self.assertEqual(report["held"], {"evse_not_identified": 1})
        [offer] = json.loads((self.base / s.ITALY).read_bytes())["directOffers"]
        self.assertEqual(offer["evseIds"], ["IT*IOY*E100001", "IT*IOY*E100002", "IT*IOY*E200001"])
        self.assertEqual([(r["start"], r.get("connectedTimeAfterFreeMaximumEur")) for r in offer["pricing"]["rules"]], [("00:00", None), ("06:00", 50.02), ("22:00", None)])
        self.assertEqual({r["id"]: r["active"] for r in json.loads((self.base / s.REGISTRY).read_bytes())["sources"]}, {s.OLD: False, s.ID: True})
        whole = s.unpack((self.base / s.BRITAIN).read_bytes())
        self.assertEqual(([x["name"] for x in whole["sources"]], whole["summary"]), (["Other", "IONITY"], {"totalLocations": 11, "totalEvses": 22, "totalConnectors": 22}))
        self.assertEqual(self.run_once()["decision"], "unchanged")

    def test_a_country_that_fails_keeps_its_prices(self):
        Fake.docs[s.MEMBERS["DE"]] = reading("DE", .69, "2026-12-25T12:00:00Z", FEE)
        Fake.docs[s.MEMBERS["GB"]] = reading("GB", .74, "2026-12-25T12:00:00Z", sites=1)
        report = self.run_once()
        self.assertEqual({c: r["decision"] for c, r in report["countries"].items()}, {"DE": "kept", "IT": "renewed", "GB": "kept"})
        self.assertIn("now charges a blocking fee", report["countries"]["DE"]["refused"][0]["reason"])
        self.assertIn("coverage dropped: 2, 4 before", report["countries"]["GB"]["refused"][0]["reason"])

    def test_a_global_build_keeps_them(self):
        self.run_once()
        root = self.base.parent / "b"
        tree(root)
        files = lambda base: json.loads((base / s.DATA).read_bytes())["files"]
        changed = keep.retain(root, files(self.base), files(root), lambda p: (self.base / p).read_bytes())
        self.assertEqual({p: r["sha256"] for p, r in changed.items()}, {p: files(self.base)[p] for p in changed})
        self.assertEqual(set(changed), {s.RAW["DE"], s.RAW["IT"], s.RAW["GB"], s.BRITAIN, s.ITALY, s.REGISTRY, s.RENEWALS})
        bare = self.base.parent / "c"
        tree(bare)
        self.assertEqual(keep.retain(bare, files(bare), files(bare), lambda p: (bare / p).read_bytes()), {})


if __name__ == "__main__":
    unittest.main()
