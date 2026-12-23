import copy
import unittest
import pathlib,sys,gzip,json,io,zipfile,tempfile,hashlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
from stage_electra_direct_energy import tariff_grid,select_scopes,compile_overlay,historical_city_matches,native_archive,apply_candidate,OFFERS,RENEWALS,REGISTRY,SOURCE_ID,SCOPE_MARKER,sha,dump
from retain_electra_direct_energy import retain

def grid():
    return {"currency":"EUR","chargeTariffId":"t","currentPricePerKwh":.54,"elements":[
       {"restrictions":{"startTime":"00:00","endTime":"20:00"},"priceComponents":[{"type":"ENERGY","price":.64}]},
       {"restrictions":{"startTime":"20:00","endTime":"00:00"},"priceComponents":[{"type":"ENERGY","price":.54}]},
       {"restrictions":{"minDuration":0,"maxDuration":300},"priceComponents":[{"type":"CONGESTION_TIME","price":0}]},
       {"restrictions":{"minDuration":300,"maxDuration":12300},"priceComponents":[{"type":"CONGESTION_TIME","price":30}]}]}

def fixtures():
    loc={"id":"own","country":"FR","name":"Electra test","address":"11 avenue Jean Jaurès","postalCode":"78390","city":"Bois-d'Arcy",
         "coordinates":{"latitude":48.799557,"longitude":2.039009},"connectorTypes":["combo-ccs-eu","type4"],
         "cpo":{"name":"Electra"},"operator":{"name":"Electra"},"evses":[
         {"evseId":"FR*ELC*E99GL","status":"AVAILABLE"},{"evseId":"FR*ELC*E5MTY","status":"INOPERATIVE"}],"chargeTariffs":[grid()]}
    raw={"country":"FR","locations":[loc]}
    s={"id":"own","country":"FR","lat":48.799557,"lon":2.039009,"city":"Bois-d'Arcy","postalCode":"78390"}
    old={"stations":[{"station":s,"status":200,"location":{"id":"own"}}],"panMatches":[
        {"publicId":"own","panStationId":"FRX1"},{"publicId":"own","panStationId":"FRX2"}]}
    rows=[["FRX1","Electra test","11 avenue Jean Jaurès, 78390 Bois-d'Arcy",48.79956,2.03901,"ELECTRA",2,[],[
      ["dc","IRVE · CCS 400 kW","DC",400,2,[],["FRELCE99GL","FRELCE5MTY"]]],"2026-12-09","Electra"],
      ["FRX2","Electra alias","11 avenue Jean Jaurès, 78390 Bois-d'Arcy",48.79956,2.03901,"ELECTRA",1,[],[
      ["ac","IRVE · Type 2 22 kW","AC",22,1,[],["FRELCEOTHER"]]],"2026-03-04","Electra"]]
    access={"FRX1":"conditional","FRX2":"conditional"}; dynamic={"enServicePdcIds":["FRELCE99GL","FRELCE5MTY"],"records":[]}
    def offer(sid):return {"id":"old:"+sid,"provider":"Electra","kind":"direct","stationIds":[sid],
         "metadata":{"publicLocationId":"own","panStationId":sid,"collectedAt":"2026-10-20"}}
    prior={"offers":[offer("FRX1"),offer("FRX2")],"directOffers":[offer("FRX1"),offer("FRX2")],"stats":{}}
    return raw,old,rows,access,dynamic,prior

class ElectraDirect(unittest.TestCase):
    def test_reversible_legacy_utf8_city_repair(self):
        self.assertTrue(historical_city_matches('BÃ©ziers','Béziers'))
        self.assertFalse(historical_city_matches('BÃ©ziers','Paris'))
    def test_exact_schedule_and_fee_retention(self):
        p,fee=tariff_grid(grid())
        self.assertEqual(p["priceSelectionBasis"],"session_start_local_time")
        self.assertEqual(p["componentGroups"][0]["rules"][1]["end"],"24:00")
        self.assertEqual(fee,[[0,300,0],[300,12300,30]])
    def test_closed_on_overlap_missing_extra_fee_and_wrap(self):
        for mutation in (lambda t:t["elements"].append(t["elements"][1]),
                         lambda t:t["elements"].pop(1),
                         lambda t:t["elements"][0]["priceComponents"].append({"type":"TIME","price":3}),
                         lambda t:t["elements"][1]["restrictions"].update(endTime="04:00")):
            t=grid();mutation(t)
            with self.assertRaises(ValueError):tariff_grid(t)
    def test_exact_dc_scope_preserves_old_ac_and_outage(self):
        raw,old,rows,access,dyn,prior=fixtures()
        sel,counts=select_scopes(raw,old,rows,access,dyn)
        self.assertEqual(counts["exact_active_dc"],1)
        self.assertEqual(sel[0]["pdcs"],["FRELCE99GL"])
        candidate,applied=compile_overlay(prior,sel,rows,{"archiveSha256":"a"*64,"generatedAt":"2026-12-23"})
        self.assertEqual(len(applied),1)
        new=[o for o in candidate["offers"] if o["metadata"].get("electraDirectCongestionUnverified")][0]
        self.assertEqual(new["evseIds"],["FRELCE99GL"])
        self.assertEqual(new["connectorKinds"],["DC"])
        self.assertEqual(new["metadata"]["rawCongestionBandsEURPerHour"],[[0,300,0],[300,12300,30]])
        assert not new["metadata"].get("incompletePricingReason")
        historical=[o for o in candidate["offers"] if o["id"]=="old:FRX1"][0]
        self.assertEqual(historical["evseIds"],["FRELCE5MTY"])
        self.assertEqual(historical["metadata"]["collectedAt"],"2026-10-20")
        self.assertEqual(next(o for o in candidate["offers"] if o["id"]=="old:FRX2"),prior["offers"][1])
        self.assertNotIn("evseIds",prior["offers"][0])
    def test_scope_holds(self):
        for mutation in (lambda r,o,s,a,d:r["locations"][0].update(operator={"name":"Allego"}),
                         lambda r,o,s,a,d:r["locations"][0]["chargeTariffs"].append(grid()),
                         lambda r,o,s,a,d:d["records"].append({"id_pdc_itinerance":"FRELCE99GL","etat_pdc":"hors_service"}),
                         lambda r,o,s,a,d:r["locations"][0].update(address="Rue différente"),
                         lambda r,o,s,a,d:s[0][8][0][6].append("FRELCE99GL"),
                         lambda r,o,s,a,d:a.update(FRX1="private"),
                         lambda r,o,s,a,d:d.update(enServicePdcIds=[])):
            raw,old,rows,acc,dyn,_=fixtures();mutation(raw,old,rows,acc,dyn)
            sel,_=select_scopes(raw,old,rows,acc,dyn)
            self.assertEqual(sel,[])
    def test_complete_native_archive_proof(self):
        raw,*_=fixtures();raw["generatedAt"]="2026-12-23T12:00:00Z";raw["schemaVersion"]=1
        obs=gzip.compress(dump(raw))
        proof={"sourceArchive":{"file":"source-locations.json.gz","locationCount":1,"evseCount":2,"sha256":sha(obs)},
               "sourceBusinessFieldProof":{"querySha256":"5ac1fb47408f6b12c5187b850a20ccb4df74dba81c5c7d7091e72e22bd56edef"}}
        payload={"data/platforms/electra/france/source-locations.json.gz":obs,"data/platforms/electra/france/manifest.json":dump(proof)}
        prefix="objects/FR_electra_platform/"+"a"*64+"/"
        primary=prefix+"data/platforms/electra/france/manifest.json"
        m={"schema_version":1,"status":"complete","sources":[{"source":"FR:electra_platform","status":"ok",
          "artifact_set_sha256":"a"*64,"files":[{"path":p,"bytes":len(b),"sha256":sha(b)} for p,b in payload.items()],"artifact":primary,"sha256":sha(payload["data/platforms/electra/france/manifest.json"])}]}
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            z.writestr("manifest.json",dump(m))
            for p,b in payload.items():z.writestr(prefix+p,b)
        data=stream.getvalue(); artifact={"name":"tcc-v9-collection-FR_electra_platform","id":123,"size_in_bytes":len(data),"digest":"sha256:"+sha(data),"created_at":"2026-12-23T12:01:00Z",
                    "workflow_run":{"id":100,"repository_id":1339783323,"head_repository_id":1339783323,"head_sha":"b"*40}}
        job={"id":12,"conclusion":"success","steps":[{"name":"Retain validated source package","conclusion":"success"}]}
        decoded,receipt=native_archive(artifact,job,data)
        assert not receipt["partialSource"];self.assertEqual(decoded["locations"],raw["locations"])
        with self.assertRaises(ValueError):native_archive(artifact,{**job,"conclusion":"failure"},data)
        with self.assertRaises(ValueError):native_archive(artifact,job,data[:-1])
    def test_apply_and_global_retention_no_other_source_mutation(self):
        raw,old,rows,acc,dyn,prior=fixtures();sel,counts=select_scopes(raw,old,rows,acc,dyn)
        receipt={"runId":7,"jobId":8,"artifactId":9,"archiveSha256":"a"*64,"generatedAt":"2026-12-23T12:00:00Z","partialSource":True}
        candidate,applied=compile_overlay(prior,sel,rows,receipt)
        ledger={"sources":[{"id":SOURCE_ID,"countries":["FR"],"disposition":"runtime_reference_without_current_receipt"},{"id":"unrelated","served":{"state":"accepted"}}]}
        registry={"sources":[{"id":SOURCE_ID,"adapter":"direct-offer-json","path":"../"+OFFERS,"countries":["FR"],"active":True}]}
        report={"decision":"qualified","publication":False,"candidateSha256":sha(dump(candidate)),"pdcCount":1,"stationScopes":1,"counts":counts}
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td)
            for name,obj in ((OFFERS,prior),(RENEWALS,ledger),(REGISTRY,registry)):
                (root/name).parent.mkdir(parents=True,exist_ok=True);(root/name).write_bytes(dump(obj))
            before={"files":{name:sha((root/name).read_bytes()) for name in (OFFERS,RENEWALS,REGISTRY)}}
            after=copy.deepcopy(before); apply_candidate(root,after,copy.deepcopy(ledger),receipt,candidate,report)
            self.assertEqual(after["files"][REGISTRY],before["files"][REGISTRY])
            retained_bytes={n:(root/n).read_bytes() for n in (OFFERS,RENEWALS,REGISTRY)}
            current_ledger=json.loads(retained_bytes[RENEWALS])
            self.assertEqual(current_ledger["sources"][1],ledger["sources"][1])
            self.assertEqual(current_ledger["sources"][0]["served"]["derived"]["policy"],SCOPE_MARKER)
            # Simulate another older global build on the same supported route.
            for name,obj in ((OFFERS,prior),(RENEWALS,{"sources":[ledger["sources"][0],{"id":"unrelated","served":{"state":"newer"}}]})):
                (root/name).write_bytes(dump(obj));before["files"][name]=sha(dump(obj))
            result=retain(root,after["files"],before["files"],retained_bytes.__getitem__)
            self.assertEqual(set(result),{OFFERS,RENEWALS})
            self.assertEqual((root/OFFERS).read_bytes(),retained_bytes[OFFERS])
            node=json.loads((root/RENEWALS).read_bytes())
            self.assertEqual(node["sources"][0],current_ledger["sources"][0])
            self.assertEqual(node["sources"][1]["served"]["state"],"newer")
if __name__=="__main__":unittest.main()
