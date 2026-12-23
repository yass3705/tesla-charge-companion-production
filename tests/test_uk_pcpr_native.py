"""Offline native British source admission, isolation and retention tests."""
import gzip, io, json, shutil, tempfile, unittest, zipfile, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_verified_uk_pcpr import evaluate, paths, ROUTES, REGISTRY, RENEWALS, DATA, POINTER, encode, sha
from qualify_v9_ocpi_collection import inputs
from retain_uk_pcpr_latest import retain

SOURCE="GB:gridserve_pcpr"
ID=ROUTES[SOURCE][0]
RUNTIME,AUDIT=paths(SOURCE)
DF,AF=inputs(SOURCE)
ENGINE="e"*64
REV="a"*40
OTHER="snapshot-inputs/FR/nochange.json"

def bundle(stamp,connector_ids=("1","2"),unpriced=(),party="GRD"):
    data={"country":"GB","collectedAt":stamp,"sources":[{"id":"gridserve-pcpr-direct","locations":[{
        "id":"site","evses":[{"evse_id":"point","status":"AVAILABLE","connectors":[
            {"id":k,"tariff_ids":[] if k in unpriced else ["T"]} for k in connector_ids]}],
        "country_code":"GB","party_id":party,"publish":True,"operator":{"name":"Gridserve"}}],
        "tariffs":[{"id":"T","currency":"GBP","party_id":"GRD"}]}]}
    audit={"collectedAt":stamp,"validatedForV9":True,"status":"validated_public_connector_exact",
           "publicLocations":1,"distinctExactTariffIds":1,"publicConnectors":len(connector_ids),
           "exactPricedConnectors":len(connector_ids)-len(unpriced),"unpricedPublicConnectors":len(unpriced)}
    return {DF:gzip.compress(encode(data),mtime=0),AF:encode(audit)}

def archive(files,run=2,artifact_id=12):
    fingerprint="f"*64
    prefix="objects/GB_gridserve_pcpr/"+fingerprint+"/"
    records=[{"path":k,"bytes":len(v),"sha256":sha(v)} for k,v in files.items()]
    m={"schema_version":1,"status":"complete","created_at":"2026-12-24T00:00:00Z",
       "sources":[{"source":SOURCE,"status":"ok","artifact_set_sha256":fingerprint,
                   "files":records,"artifact":prefix+DF,"sha256":sha(files[DF])}]}
    data=io.BytesIO()
    with zipfile.ZipFile(data,"w") as z:
        z.writestr("manifest.json",encode(m))
        for k,v in files.items():z.writestr(prefix+k,v)
    raw=data.getvalue()
    meta={"id":artifact_id,"size_in_bytes":len(raw),"digest":"sha256:"+sha(raw),
          "workflow_run":{"id":run,"head_sha":"c"*40}}
    return meta,raw

def write(base,name,raw):
    p=base/name
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(raw)
    return sha(raw)

def setup(base,files,run=1,artifact_id=11,stamp="2026-12-22T00:00:00Z"):
    receipt={"source":SOURCE,"runId":run,"artifactId":artifact_id,"sourceRetrievedAt":stamp,
             "state":"accepted","files":{k:sha(v) for k,v in files.items()}}
    doc={"sources":[{"id":ID,"countries":["GB"],"disposition":"accepted","served":receipt}]}
    reg={"sources":[{"id":ID,"countries":["GB"],"active":True,"adapter":"uk-open-feeds-v1","path":"../"+RUNTIME}]}
    m={"engine":ENGINE,"schemaVersion":1,"files":{
       RUNTIME:write(base,RUNTIME,files[DF]),AUDIT:write(base,AUDIT,files[AF]),
       REGISTRY:write(base,REGISTRY,encode(reg)),RENEWALS:write(base,RENEWALS,encode(doc)),
       OTHER:write(base,OTHER,b"unchanged")}}
    digest=write(base,DATA,encode(m))
    write(base,POINTER,encode({"revision":REV,"manifestSha256":digest}))
    return m["files"]

def fake_adapter(source,files):
    return {"scope":"test"}

class Ingress(unittest.TestCase):
    def test_exact_fresh_source_adds_without_other_writes(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            previous=setup(base,bundle("2026-12-22T00:00:00Z"))
            data=bundle("2026-12-23T00:00:00Z",("1","2","3"))
            meta,raw=archive(data)
            r=evaluate(base,SOURCE,ENGINE,meta,raw,publish=True,runtime_verify=fake_adapter)
            assert r["decision"]=="accepted"
            self.assertEqual(r["census"]["addedConnectors"],1)
            self.assertEqual((base/RUNTIME).read_bytes(),data[DF])
            self.assertEqual((base/OTHER).read_bytes(),b"unchanged")
            now=json.loads((base/DATA).read_bytes())["files"]
            self.assertEqual(set(now),set(previous))
            self.assertEqual({k for k in now if now[k]!=previous[k]},{RUNTIME,AUDIT,RENEWALS})
            self.assertEqual(json.loads((base/RENEWALS).read_bytes())["sources"][0]["served"]["artifactId"],12)
    def test_loss_of_previous_price_or_identity_holds_only_this_route(self):
        for ids,unpriced in [(("1",),()),(("1","2"),("2",))]:
            with tempfile.TemporaryDirectory() as d:
                base=Path(d)
                setup(base,bundle("2026-12-22T00:00:00Z"))
                before=(base/DATA).read_bytes()
                meta,raw=archive(bundle("2026-12-23T00:00:00Z",ids,unpriced))
                r=evaluate(base,SOURCE,ENGINE,meta,raw,publish=True,runtime_verify=fake_adapter)
                self.assertEqual(r["decision"],"hold_missing_previous_scope")
                self.assertEqual((base/DATA).read_bytes(),before)
    def test_stale_or_other_operator_does_not_write(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            setup(base,bundle("2026-12-22T00:00:00Z"))
            meta,raw=archive(bundle("2026-12-21T00:00:00Z"))
            r=evaluate(base,SOURCE,ENGINE,meta,raw,publish=True,runtime_verify=fake_adapter)
            self.assertEqual(r["decision"],"unchanged_or_older")
            meta,raw=archive(bundle("2026-12-23T00:00:00Z",party="ZZZ"))
            with self.assertRaisesRegex(ValueError,"operator mismatch"):
                evaluate(base,SOURCE,ENGINE,meta,raw,publish=True,runtime_verify=fake_adapter)
    def test_tampering_and_wrong_engine_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            setup(base,bundle("2026-12-22T00:00:00Z"))
            meta,raw=archive(bundle("2026-12-23T00:00:00Z"))
            with self.assertRaisesRegex(ValueError,"Archive size or digest"):
                evaluate(base,SOURCE,ENGINE,meta,raw+b"!",runtime_verify=fake_adapter)
            with self.assertRaisesRegex(ValueError,"Serving runtime"):
                evaluate(base,SOURCE,"b"*64,meta,raw,runtime_verify=fake_adapter)
    def test_global_retains_latest_if_candidate_old_or_loses_previous(self):
        for run,stamp,ids in [(1,"2026-12-22T00:00:00Z",("1","2")),
                              (3,"2026-12-24T00:00:00Z",("1",))]:
            with tempfile.TemporaryDirectory() as d:
                prior,build=Path(d)/"old",Path(d)/"new"
                old=setup(prior,bundle("2026-12-23T00:00:00Z",("1","2","3")),2,12,"2026-12-23T00:00:00Z")
                new=setup(build,bundle(stamp,ids),run,run+10,stamp)
                result=retain(build,old,new,lambda p:(prior/p).read_bytes())
                self.assertEqual(set(result),{RUNTIME,AUDIT,RENEWALS})
                self.assertEqual((build/RUNTIME).read_bytes(),(prior/RUNTIME).read_bytes())
                self.assertEqual((build/OTHER).read_bytes(),b"unchanged")
    def test_global_accepts_newer_complete_superset(self):
        with tempfile.TemporaryDirectory() as d:
            prior,build=Path(d)/"old",Path(d)/"new"
            old=setup(prior,bundle("2026-12-22T00:00:00Z"))
            new=setup(build,bundle("2026-12-23T00:00:00Z",("1","2","3")),2,12,"2026-12-23T00:00:00Z")
            result=retain(build,old,new,lambda p:(prior/p).read_bytes())
            self.assertEqual(result,{})
if __name__=="__main__": unittest.main()

class ResidualMerge(unittest.TestCase):
    def raw(self,sites,tariffs):
        return gzip.compress(encode({"country":"GB","sources":[{"id":"blink","locations":sites,"tariffs":tariffs}]}),mtime=0)
    def site(self,id,lat,cs=("1",),address=None,tariff="A",power=22000):
        return {"id":id,"operator":{"name":"Blink Charging"},"address":address or id,"city":"London","country":"GB",
                "coordinates":{"latitude":lat,"longitude":0},"evses":[{"evse_id":id+"-point","connectors":[{"id":c,"standard":"IEC_62196_T2","max_electric_power":power,"tariff_ids":[tariff]} for c in cs]}]}
    def test_independent_site_updates_and_physical_alias_hold(self):
        from stage_verified_uk_pcpr import merge_unconfirmed_omissions,keys
        prev=self.raw([self.site("removed",1,("1","2")),self.site("intact",2)], [{"id":"A","price":1}])
        fresh=self.raw([self.site("removed",1),self.site("intact",2,("1","2")),self.site("alias",1,address="removed"),self.site("new",3)], [{"id":"A","price":1}])
        merged,proof=merge_unconfirmed_omissions("GB:blink_pcpr",prev,fresh)
        self.assertEqual(proof["freshSites"],2)
        self.assertEqual(proof["heldSites"],1)
        self.assertEqual(proof["netNewConnectors"],2)
        self.assertTrue(keys(prev)[0]<=keys(merged)[0])
        self.assertNotIn(("alias","alias-point","1"),keys(merged)[0])
    def test_shared_id_price_change_cannot_relabel_held_sites(self):
        from stage_verified_uk_pcpr import merge_unconfirmed_omissions,keys
        prev=self.raw([self.site("held",1),self.site("intact",2),self.site("separate",4,tariff="B")],
                      [{"id":"A","price":1},{"id":"B","price":1}])
        fresh=self.raw([self.site("intact",2),self.site("separate",4,("1","2"),tariff="B")],
                       [{"id":"A","price":2},{"id":"B","price":2}])
        merged,proof=merge_unconfirmed_omissions("GB:blink_pcpr",prev,fresh)
        self.assertEqual(proof["freshSites"],1)
        self.assertEqual(proof["heldSites"],2)
        rates={t["id"]:t["price"] for t in json.loads(gzip.decompress(merged))["sources"][0]["tariffs"]}
        self.assertEqual(rates,{"A":1,"B":2})
