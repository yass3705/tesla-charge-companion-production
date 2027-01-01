"""Offline regression: exact newer receipt, no stale/foreign writes."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from stage_it_de_native_publication import apply, canonical
from native_country_source_renewals import REPORT

COUNTRY = "DE"
SOURCE = "germany-production-snapshot"
ALL = "snapshot-inputs/DE/all.json.gz"
UNRELATED = "snapshot-inputs/MA/example.json"
ENGINE = "e" * 64
REV = "a" * 40
HASH = "f" * 64

class SlowPlugs(unittest.TestCase):
    """The Italian register calls 22 kW Type 2 sockets "DC"."""
    def test_only_a_slow_type_2_socket_becomes_alternating_current(self):
        from it_de_daily_additions import current_of
        plug = lambda current, kw, standard="IEC_62196_T2": current_of({"powerType": current, "maxPowerKw": kw, "standard": standard})
        self.assertEqual([plug("DC", 22.144), plug("DC", 22, "IEC_62196_T2_COMBO"), plug("DC", 50), plug("AC_3_PHASE", 22), plug(None, 22)], ["AC", "DC", "DC", "AC", None])

    def test_the_served_point_is_corrected_and_nothing_else_may_change(self):
        from qualify_it_de_daily import it
        from stage_it_de_native_publication import immutable_rows
        row = lambda *groups: ["S", "Station", "Via 1", 42.7, 10.2, "BEC", len(groups), [], [list(g) for g in groups], "t", "OPERATIONAL", "BEC"]
        group = lambda code, kind, kw: [code, code, kind, kw, 1, [], []]
        served = [row(group("IT*PLN*E1", "DC", 22.144), group("IT*PLN*E2", "DC", 110), group("IT*PLN*E3", "DC", 22.144))]
        raw = lambda code, standard, kw: {"evseId": code, "stationId": "S", "operator": "BEC", "coordinates": [42.7, 10.2], "coordinatesWithinItalyBounds": True, "sourceStatus": "AVAILABLE",
                                         "publicationVisible": True, "realTime": True, "connectors": [{"standard": standard, "powerType": "DC", "maxPowerKw": kw}]}
        evses = [raw("IT*PLN*E1", "IEC_62196_T2", 22.144), raw("IT*PLN*E2", "IEC_62196_T2_COMBO", 110), raw("IT*PLN*E3", "IEC_62196_T2_COMBO", 22.144)]
        files = {"national.json.gz": gzip.compress(json.dumps({"evses": evses, "stations": [], "generatedAt": "t"}).encode()), "active.json": json.dumps({e["evseId"]: "AVAILABLE" for e in evses}).encode(), "missing.json": b"[]"}
        receipt = {"removalsAllowed": False, "total": 3, "missing": 0, "expected": 3, "dispositions": {"active": 3}, "mode": "complete", "sourceSha": sha(files["national.json.gz"])}
        found = it(receipt, files, served)[0]
        self.assertEqual({k: v["kind"] for k, v in found.items()}, {"IT*PLN*E1": "AC", "IT*PLN*E2": "DC", "IT*PLN*E3": "DC"})
        with tempfile.TemporaryDirectory() as work:
            def rows(*groups):
                p = Path(work) / "all.json.gz"
                p.write_bytes(gzip.compress(json.dumps([row(*groups)]).encode()))
                return immutable_rows("IT", p)
            before = rows(group("A", "DC", 22.144), group("B", "DC", 110))
            self.assertEqual(before, rows(group("A", "AC", 22.144), group("B", "DC", 110)))
            self.assertNotEqual(before, rows(group("A", "AC", 22.144), group("B", "AC", 110)))

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def write(root, path, raw):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw)
    return sha(raw)

def obj(root, path, value):
    return write(root, path, canonical(value))

def receipt(run, stamp, date="2026-12-08"):
    return {"sourceId": SOURCE, "run": run, "artifactId": run + 100,
            "sourceSha": HASH, "checkedAt": stamp, "registerDate": date, "mode":"complete"}

def fixture(root, new=3, stamp="2026-12-23T12:40:00Z", date="2026-12-08", parent_override=None):
    base, candidate = root / "live", root / "candidate"
    old = receipt(2, "2026-12-22T12:00:00Z")
    nxt = receipt(new, stamp, date)
    data = {"sites":[{"id":"one","sourceStationIds":["bnetza:1"],"declaredChargePoints":2,
                     "operator":"A","nationalObservation":{"origin":old}}]}
    d = write(base, ALL, gzip.compress(canonical(data), mtime=0))
    u = obj(base, UNRELATED, {"sentinel":True})
    footer = obj(base, REPORT, {"sources":[{"id":SOURCE,"countries":["DE"],"disposition":"accepted"}]})
    manifest = {"schemaVersion":1,"engine":ENGINE,"snapshotId":"test",
                "files":{ALL:d,UNRELATED:u,REPORT:footer},"nativeDailyReceipts":{"DE":old}}
    pointer = {"schemaVersion":1,"revision":REV,"manifestSha256":obj(base,"data-manifest.json",manifest)}
    obj(base,"current.json",pointer)
    data["sites"][0]["nationalObservation"]["origin"]=nxt
    manifest["files"][ALL] = write(candidate,ALL,gzip.compress(canonical(data), mtime=0))
    proposed = obj(candidate,"data-manifest.json",manifest)
    obj(candidate,"current.json",{**pointer,"manifestSha256":proposed})
    obj(candidate,"candidate-proof.json",{"parent":parent_override or pointer,"publication":False,
        "observations":{"DE":{"source":nxt}},"changed":[ALL]})
    return base,candidate,old,nxt

class NativeReceiptCases(unittest.TestCase):
    def test_same_bytes_fresh_retrieval_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            base,candidate,old,nxt=fixture(Path(root))
            untouched=(base/UNRELATED).read_bytes()
            report=apply(base,candidate,COUNTRY,ENGINE)
            self.assertEqual(report["source"],nxt)
            m=json.loads((base/"data-manifest.json").read_bytes())
            self.assertEqual(m["nativeDailyReceipts"]["DE"],nxt)
            served=json.loads((base/REPORT).read_bytes())["sources"][0]["served"]
            self.assertEqual((served["sourceRetrievedAt"],served["registerDate"]),(nxt["checkedAt"],nxt["registerDate"]))
            self.assertEqual((base/UNRELATED).read_bytes(),untouched)
            self.assertEqual(m["files"][ALL],sha((base/ALL).read_bytes()))
            self.assertEqual(m["files"][REPORT],sha((base/REPORT).read_bytes()))
    def test_stale_run(self):
        with tempfile.TemporaryDirectory() as root:
            base,candidate,*_=fixture(Path(root),new=1)
            before=(base/"data-manifest.json").read_bytes()
            self.assertIsNone(apply(base,candidate,COUNTRY,ENGINE))
            self.assertEqual((base/"data-manifest.json").read_bytes(),before)
    def test_same_run_not_new(self):
        with tempfile.TemporaryDirectory() as root:
            base,candidate,*_=fixture(Path(root),new=2)
            self.assertIsNone(apply(base,candidate,COUNTRY,ENGINE))
    def test_same_bytes_cannot_change_effective_date(self):
        with tempfile.TemporaryDirectory() as root:
            base,candidate,*_=fixture(Path(root),date="2026-12-22")
            with self.assertRaisesRegex(ValueError,"effective register date"):
                apply(base,candidate,COUNTRY,ENGINE)
    def test_stale_parent_candidate_not_relabelled(self):
        with tempfile.TemporaryDirectory() as root:
            base,candidate,*_=fixture(Path(root),parent_override={"revision":"b"*40})
            with self.assertRaisesRegex(ValueError,"candidate proof parent"):
                apply(base,candidate,COUNTRY,ENGINE)
    def test_workflow_requalifies_exact_artifact(self):
        wf=(Path(__file__).resolve().parents[1]/".github/workflows/v9-national-native-consumer.yml").read_text()
        self.assertIn('if [[ "$expected" != "$actual" ]]; then',wf)
        self.assertIn('actions/artifacts/$id/zip',wf)
        self.assertIn('python scripts/qualify_it_de_daily.py "$fresh/base"',wf)
        self.assertIn('python scripts/build_it_de_daily_candidate.py "$fresh/base"',wf)
        self.assertIn('group: v9-public-data-publication',wf)
        self.assertIn('git -C "$work" push origin HEAD:refs/heads/v9-public-data',wf)
        self.assertNotIn('--force',wf)

class HiddenPoints(unittest.TestCase):
    """The map tile of a German station may leave out exactly the points hidden by stage_germany_national."""
    def build(self, tile_evse, tile_declared):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);base,proof,out=(root/n for n in ("base","proof","out"))
            site={"id":"one","sourceStationIds":["bnetza:1"],"declaredChargePoints":3,"evseIds":["A","B"],"coordinates":{"latitude":50.1,"longitude":8.1}}
            tiles="snapshot-inputs/DE/tiles/"
            pack=lambda v:gzip.compress(canonical(v),mtime=0)
            files={ALL:write(base,ALL,pack({"sites":[site],"stats":{}})),
                   tiles+"t_1_1.json.gz":write(base,tiles+"t_1_1.json.gz",pack([{**site,"evseIds":tile_evse,"declaredChargePoints":tile_declared}])),
                   tiles+"manifest.json":obj(base,tiles+"manifest.json",{"tileSizeDegrees":1,"stationCount":1,"tiledStationCount":1,"tiles":[{"file":"t_1_1.json.gz","count":1}]})}
            pointer={"schemaVersion":1,"revision":REV,"manifestSha256":obj(base,"data-manifest.json",{"files":files})}
            obj(base,"current.json",pointer)
            origin=receipt(3,"2026-12-25T12:00:00Z")
            country={**origin,"parentRevision":REV,"removed":[],"tariffUpdates":[],"observations":{"one":{"equipmentIds":["1"],"declaredPoints":3}},
                     "additions":{"newStations":[],"newObservations":{},"held":{}}}
            obj(proof,"receipt.json",{"publication":False,"parent":pointer,"countries":{"DE":{**origin,"proofSha":obj(proof,"DE.json",country)}}})
            script=Path(__file__).resolve().parents[1]/"scripts/build_it_de_daily_candidate.py"
            done=subprocess.run([sys.executable,script,base,proof,out],capture_output=True,text=True)
            return done, json.loads(gzip.decompress((out/tiles/"t_1_1.json.gz").read_bytes()))[0] if done.returncode==0 else None
    def test_hidden_point_stays_hidden_and_only_that(self):
        done,row=self.build(["A"],2)
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertEqual((row["evseIds"],row["declaredChargePoints"],row["nationalObservation"]["declaredPoints"]),(["A"],2,3))
        self.assertEqual(self.build(["A","B"],3)[0].returncode,0)
        for evse,declared in ((["A"],3),(["A","B"],2),(["A","C"],3),(["A"],1)):
            self.assertIn("uncertain DE",self.build(evse,declared)[0].stderr)

if __name__=="__main__":
    unittest.main()
