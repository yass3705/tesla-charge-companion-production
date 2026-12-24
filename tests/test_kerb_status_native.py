"""Offline and signed-parent status-only contract fixtures."""
import copy
import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest
import sys
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import stage_kerb_status_native as m
from retain_kerb_status_latest import retain

OLD="2026-10-20T07:44:14+00:00"
NEW="2026-12-24T09:00:00+00:00"
ENGINE="e"*64


def g(v):return gzip.compress(m.encode(v),mtime=0)


def fixture():
    offer={"id":"connected-kerb:c","provider":"Connected Kerb","currency":"GBP","directOperatorOnly":True,
           "stationIds":["l"],"evseIds":["GB*CK0*E1"],"verifiedScope":"exact_evse",
           "pricing":{"type":"rules","timeZone":"UTC","rules":[{"scope":"allDay","start":"00:00","end":"24:00","pricePerKwh":0.53}]},
           "metadata":{"connectorId":"c","pricingScope":"cpo_direct_standard_guest"}}
    loc={"id":"l","name":"Example","country_code":"GB","party_id":"CK0","country":"GBR","publish":True,
         "address":"A","coordinates":{"latitude":52,"longitude":0},"last_updated":OLD,"evses":[{
         "uid":"uid1","evse_id":"GB*CK0*E1","last_updated":OLD,"status":"AVAILABLE","physical_reference":"1",
         "connectors":[{"id":"c","status":"AVAILABLE","last_updated":OLD,"standard":"IEC_62196_T2",
                        "power_type":"AC_1_PHASE","max_voltage":230,"max_amperage":32,
                        "validatedV9Offer":offer,"tariff_ids":["t"]}]}]}
    data={"collectedAt":OLD,"operatorBaselineCollectedAt":OLD,"sources":[{"id":"connected-kerb-guest",
          "name":"Connected Kerb","pricingScope":"cpo_direct_standard_guest","tariffs":[],"locations":[loc]}]}
    fresh=copy.deepcopy(loc);fresh["last_updated"]=NEW
    e=fresh["evses"][0];e["status"]="OUTOFORDER";e["last_updated"]=NEW
    c=e["connectors"][0];c["status"]="FAULTED";c["last_updated"]=NEW;c.pop("validatedV9Offer");c["tariff_ids"]=["different"]
    return data,{"source":"Connected Kerb operator API","collectedAt":NEW,"locations":[fresh]}


def artifact(incoming):
    report={"provider":"Connected Kerb","country":"GB","collectedAt":incoming["collectedAt"],
            "counts":{"locations":len(incoming["locations"])},"secretValuePersisted":False}
    audit={"provider":"Connected Kerb","snapshotCollectedAt":incoming["collectedAt"],"rawLocationRows":len(incoming["locations"]),
           "distinctLocationIds":len({l["id"] for l in incoming["locations"]}),"substantiveConflictingLocationIds":[]}
    files={m.RAW:g(incoming),m.REPORT:m.encode(report),m.AUDIT:m.encode(audit)}
    fingerprint="f"*64; prefix="objects/GB_connected_kerb_operator/"+fingerprint+"/"
    records=[{"path":k,"bytes":len(v),"sha256":m.sha(v)} for k,v in files.items()]
    manifest={"schema_version":1,"status":"complete","created_at":NEW,"sources":[{"source":m.SOURCE,"status":"ok",
        "artifact_set_sha256":fingerprint,"files":records,"artifact":prefix+m.RAW,"sha256":m.sha(files[m.RAW])}]}
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("manifest.json",m.encode(manifest))
        for k,v in files.items():z.writestr(prefix+k,v)
    raw=buf.getvalue()
    meta={"id":5,"size_in_bytes":len(raw),"digest":"sha256:"+m.sha(raw),"workflow_run":{"id":8,"head_sha":"a"*40},"created_at":NEW}
    job={"id":9,"name":"independent-residual-renewal (GB:connected_kerb_operator, GB_connected_kerb_operator, 50)",
         "status":"completed","conclusion":"success","run_attempt":2,"run_id":8,"head_sha":"a"*40,
         "head_branch":"main","started_at":NEW,"completed_at":"2026-12-24T09:00:01Z"}
    return raw,m.bind_job(meta,{"total_count":1,"jobs":[job]})


def put(root,path,body):
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)


def base(root,data):
    registry={"sources":[{"id":m.RID,"active":True,"adapter":"uk-open-feeds-v1","countries":["GB"],"path":"../"+m.PATH}]}
    doc={"sources":[{"id":m.RID,"countries":["GB"],"disposition":"runtime_reference_without_current_receipt"},
                    {"id":"other","disposition":"accepted","served":{"x":1}}]}
    files={m.REGISTRY:m.encode(registry),m.RENEWALS:m.encode(doc),m.PATH:g(data),m.MIDHOPE:b"retained", "unrelated":b"unchanged"}
    manifest={"engine":ENGINE,"snapshotId":"s","files":{k:m.sha(v) for k,v in files.items()}}
    for k,v in files.items():put(root,k,v)
    put(root,m.DATA,m.encode(manifest))
    put(root,m.POINTER,m.encode({"revision":"a"*40,"manifestSha256":m.sha(m.encode(manifest))}))
    return files,manifest


class TestKerb(unittest.TestCase):
    def test_exact_status_only_runtime(self):
        old,new=fixture()
        out,d=m.derive(g(old),new)
        self.assertEqual(d["statusChanged"],1)
        self.assertEqual(d["pricesUpdated"],0)
        self.assertFalse(d["tariffDateRenewed"])
        self.assertEqual(m.scrub(old),m.scrub(json.loads(gzip.decompress(out))))
        proof=m.verify_runtime(g(old),out,d)
        self.assertEqual(proof,{"stations":1,"preservedOffers":1,"changedRuntimeEvseStatuses":1})

    def test_hold_duplicates_identity_contradictions_timestamp_and_access(self):
        for kind in ("duplicate","identity","nonpublic","connector_power","status_conflict","stale","unknown_country","missing","changed_address","timestamp_equal_changed"):
            with self.subTest(kind=kind):
                old,fresh=fixture();l=fresh["locations"][0];e=l["evses"][0];c=e["connectors"][0]
                if kind=="duplicate":fresh["locations"].append(copy.deepcopy(l))
                if kind=="identity":e["uid"]="other"
                if kind=="nonpublic":l["publish"]=False
                if kind=="connector_power":c["max_amperage"]=20
                if kind=="status_conflict":c["status"]="AVAILABLE"
                if kind=="stale":e["last_updated"]="2026-01-01T00:00:00Z"
                if kind=="unknown_country":l["country_code"]="FR"
                if kind=="missing":fresh["locations"]=[]
                if kind=="changed_address":l["address"]="wrong"
                if kind=="timestamp_equal_changed":e["last_updated"]=OLD
                with self.assertRaises(ValueError):m.derive(g(old),fresh)

    def test_archive_digest_scope_and_exact_parent_writer(self):
        old,fresh=fixture();raw,meta=artifact(fresh)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);files,manifest=base(root,old)
            dry=m.evaluate(root,ENGINE,raw,meta)
            self.assertEqual(dry["decision"],"accepted");self.assertFalse(dry["publication"])
            for p,b in files.items():self.assertEqual((root/p).read_bytes(),b)
            actual=m.evaluate(root,ENGINE,raw,meta,apply=True)
            self.assertEqual(actual,dry)
            after=json.loads((root/m.DATA).read_bytes())
            self.assertEqual(after["files"].keys(),manifest["files"].keys())
            self.assertEqual({k:v for k,v in after["files"].items() if k not in dry["changedPaths"]},
                             {k:v for k,v in manifest["files"].items() if k not in dry["changedPaths"]})
            rows=json.loads((root/m.RENEWALS).read_bytes());r=m.row(rows,m.RID)
            self.assertEqual(r["served"]["derived"]["tariffSourceRetrievedAt"],OLD)
            self.assertEqual(r["disposition"],"partial")
            self.assertEqual(rows["sources"][1],{"id":"other","disposition":"accepted","served":{"x":1}})
            with self.assertRaises(ValueError):m.prepare(raw+b"x",meta)

    def test_archive_job_proof_window_and_retries(self):
        old,fresh=fixture();raw,meta=artifact(fresh)
        self.assertEqual(meta["_runAttempt"],2)
        job={"id":9,"name":"independent-residual-renewal (GB:connected_kerb_operator, x)",
             "status":"completed","conclusion":"success","run_attempt":2,"run_id":8,"head_sha":"a"*40,
             "head_branch":"main","started_at":NEW,"completed_at":"2026-12-24T09:00:01Z"}
        for change in ({"head_sha":"b"*40},{"conclusion":"failure"},{"started_at":"2026-12-24T09:00:02Z"},
                       {"run_id":9},{"run_attempt":0}):
            with self.assertRaises(ValueError):m.bind_job(meta,{"total_count":1,"jobs":[{**job,**change}]})
        self.assertEqual(m.bind_job(meta,{"total_count":1,"jobs":[job]}),meta)

    def test_global_retention(self):
        old,fresh=fixture();raw,meta=artifact(fresh)
        with tempfile.TemporaryDirectory() as d,tempfile.TemporaryDirectory() as new:
            root=Path(d);restart=Path(new);files,manifest=base(root,old)
            m.evaluate(root,ENGINE,raw,meta,apply=True)
            prior_manifest=json.loads((root/m.DATA).read_bytes())
            _,rebuilt=base(restart,old)
            report=retain(restart,prior_manifest["files"],rebuilt["files"],lambda p:(root/p).read_bytes())
            self.assertEqual(set(report),{m.PATH,m.RENEWALS})
            self.assertEqual((restart/m.PATH).read_bytes(),(root/m.PATH).read_bytes())
            self.assertEqual((restart/m.MIDHOPE).read_bytes(),files[m.MIDHOPE])


if __name__=="__main__":unittest.main()
