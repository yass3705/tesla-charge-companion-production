"""Tests for an isolated last-served EVGO handoff."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
import preserve_last_served_evgo as keep
import stage_v9_collection as stage
import qualify_evgo_public_tip as lock

TIP = "81c47255000ec7006da233e3153a8f64f2859377"
ENGINE = "fa78c1ce5b1c38a460d00cfaf352d82161b46f42386c8c911346944c180d6cf6"
DATA_LAB = "yass3705/tesla-charge-companion-data-lab"
RUN = 50447749771
ARTIFACT = 17293660615
ARTIFACT_DIGEST = "sha256:ee700f8ede53542beefc8de51ce6d7d296e363cc917e9c454fd47ffa22ed74fa"


def raw(obj):
    return json.dumps(obj, sort_keys=True).encode()


def payload(at, points=(1,)):
    return {"schema_version":4,"source_host":"cp.evgo.ma","generated_at":at,
            "summary":{"station_count":1,"evse_count":len(points)},
            "stations":[{"locationId":3,"evses":[{"id":x} for x in points]}]}


def receipt(data, at):
    return {"source":keep.SOURCE,"sourceRetrievedAt":at,"publication":False,
            "dataSha256":keep.sha(data),"state":"accepted_preview","runId":9,
            "artifactId":901,"sourceCommit":"d"*40,"archiveSha256":"e"*64}


class Isolation(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root = Path(self.home.name)
        self.slot = self.root / "MA_evgo"
        self.other = self.root / "FR_irve"
        self.other.write_bytes(b"untouched")
        self.at = "2026-12-18T08:52:59Z"
        self.raw = raw(payload(self.at))
        self.rec = receipt(self.raw,self.at)
        bound = {keep.PUBLIC_DATA:self.raw,keep.PUBLIC_RECEIPT:raw(self.rec),
                 keep.RENEWALS:raw({"sources":[{"id":keep.SOURCE_ID,"countries":["MA"],
                   "served":{**self.rec,"state":"accepted"},"disposition":"accepted"}]}),
                 keep.REGISTRY:raw({"sources":[{"id":keep.SOURCE_ID,"countries":["MA"],"active":True,
                   "profile":"evgo-production-local","adapter":"morocco-public-v1",
                   "path":"../"+keep.PUBLIC_DATA}]})}
        self.pin = "1"*40
        self.rev = "2"*40
        self.engine = "3"*64
        m = raw({"schemaVersion":1,"engine":self.engine,"files":{k:keep.sha(v) for k,v in bound.items()}})
        self.objects = {(self.rev,k):v for k,v in bound.items()}
        self.objects[self.rev,"data-manifest.json"] = m
        self.objects[self.pin,"current.json"] = raw({"schemaVersion":1,"revision":self.rev,"manifestSha256":keep.sha(m)})

    def store(self, doc):
        data = raw(doc)
        p = self.slot / keep.REL
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(data)
        (self.slot/"source-receipt.json").write_bytes(raw(receipt(data,doc["generated_at"])))
        return data

    def preserve(self):
        result=keep.preserve(self.slot,self.pin,self.engine,fetch=lambda r,f:self.objects[r,f])
        self.assertEqual(self.other.read_bytes(),b"untouched")
        return result

    def test_absence_or_malformed_archive_preserves_exact_public_bytes(self):
        for corrupt in (False,True):
            if corrupt:
                (self.slot/keep.REL).write_bytes(b"broken")
            self.assertEqual(self.preserve()["state"],"preserved_last_good")
            self.assertEqual((self.slot/keep.REL).read_bytes(),self.raw)
            proof=json.loads((self.slot/"source-receipt.json").read_bytes())
            self.assertEqual((proof["sourceRetrievedAt"],proof["runId"],proof["publicRevision"]),
                             (self.at,9,self.rev))

    def test_older_and_equal_time_conflict_do_not_regress(self):
        for date, reason in (("2026-12-17T00:00:00Z","older_than_last_served"),
                             (self.at,"same_time_different_bytes")):
            self.store(payload(date,(2,3)))
            self.assertEqual(self.preserve()["reason"],reason)
            self.assertEqual((self.slot/keep.REL).read_bytes(),self.raw)

    def test_growth_allowed(self):
        new = self.store(payload("2026-12-19T00:00:00Z",(1,2)))
        self.assertEqual(self.preserve()["state"],"keep_staged")
        self.assertEqual((self.slot/keep.REL).read_bytes(),new)

    def test_tampered_public_and_wrong_engine_do_not_replace_candidate(self):
        new = self.store(payload("2026-12-19T00:00:00Z",(1,2)))
        for key in ("data-manifest.json",keep.PUBLIC_DATA,keep.PUBLIC_RECEIPT):
            original = self.objects[self.rev,key]
            self.objects[self.rev,key] = b"bad"
            with self.assertRaisesRegex(ValueError,"digest_mismatch"):
                self.preserve()
            self.objects[self.rev,key] = original
        self.engine = "4"*64
        with self.assertRaisesRegex(ValueError,"engine_mismatch"):
            self.preserve()
        self.assertEqual((self.slot/keep.REL).read_bytes(),new)

    def test_exact_tip_lock_rejects_rebinding_and_checks_built_source(self):
        observed = lambda: (self.pin,self.engine)
        lock_file = self.root / "evgo.lock.json"
        report = lock.prepare(self.slot,lock_file,observed=observed,fetch=lambda r,f:self.objects[r,f])
        self.assertEqual(report["publicTip"],self.pin)
        self.assertEqual(report["selectedDataSha256"],keep.sha(self.raw))
        built = self.root / "built"
        for path, data in ((keep.PUBLIC_DATA,self.raw),
                           (keep.PUBLIC_RECEIPT,(self.slot/"source-receipt.json").read_bytes())):
            dst=built/path
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(data)
        self.assertTrue(lock.check(built,lock_file,observed=observed)["snapshotMatches"])
        with self.assertRaisesRegex(ValueError,"public_tip_or_engine_changed"):
            lock.check(built,lock_file,observed=lambda:("5"*40,self.engine))
        (built/keep.PUBLIC_DATA).write_bytes(b"unexpected preexisting pinned payload")
        with self.assertRaisesRegex(ValueError,"builder_did_not_use_qualified_evgo"):
            lock.check(built,lock_file,observed=observed)


def replay_live():
    def gh(path):
        return subprocess.check_output(["gh","api","repos/"+DATA_LAB+"/"+path])
    live, live_receipt, _, live_revision = keep.read_public(TIP,ENGINE)
    assert live_receipt["runId"] == 50260737007
    assert (json.loads(live)["summary"]["station_count"],json.loads(live)["summary"]["evse_count"]) == (17,43)
    metadata = json.loads(gh("actions/artifacts/"+str(ARTIFACT)))
    assert metadata["digest"] == ARTIFACT_DIGEST
    selected = stage.choose([metadata],keep.SOURCE,lambda rid:json.loads(gh("actions/runs/"+str(rid))))
    assert selected["workflow_run"]["id"] == RUN
    with tempfile.TemporaryDirectory() as work:
        root=Path(work)
        slot=root/"MA_evgo"
        other=root/"FR_irve"
        other.write_bytes(b"unrelated unchanged")
        result=keep.preserve(slot,TIP,ENGINE)
        assert result["state"]=="preserved_last_good" and (slot/keep.REL).read_bytes()==live
        archive=gh("actions/artifacts/"+str(ARTIFACT)+"/zip")
        new_slot=root/"MA_evgo_new"
        changed=stage.materialize(archive,keep.SOURCE,metadata,new_slot,evgo_baseline=json.loads(live))
        assert changed["runId"] == RUN
        new=(new_slot/keep.REL).read_bytes()
        assert keep.preserve(new_slot,TIP,ENGINE)["state"]=="keep_staged"
        summary=json.loads(new)["summary"]
        assert (summary["station_count"],summary["evse_count"]) == (18,45)
        assert (new_slot/keep.REL).read_bytes()==new and other.read_bytes()==b"unrelated unchanged"
        print(json.dumps({"publicRevision":live_revision,"oldStations":17,"oldEvse":43,
                           "newStations":18,"newEvse":45,"sourceArchive":ARTIFACT,
                           "unrelatedUnchanged":True,"publication":False},sort_keys=True))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--replay",action="store_true")
    args=p.parse_args()
    res=unittest.main(argv=[sys.argv[0]],exit=False).result
    if not res.wasSuccessful():
        sys.exit(1)
    if args.replay:
        replay_live()
