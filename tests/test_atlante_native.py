import gzip,json,sys,unittest,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_atlante_native import merge_projection
def c(e,id="1",price=.3,kw=22):
    return {"evseId":e,"connectorId":id,"kind":"AC","powerType":"AC","powerKw":kw,"pricePerKwhEur":price,
       "tariffs":[{"identifiers":{"evseId":e,"connectorId":id},"priceComponents":[{"priceDimension":"ENERGY","currency":"EUR","price":{"incl_vat":price}}]}]}
def l(id,country,cs):
    return {"id":id,"countryCode":country,"partyId":"ATL" if country=="FR" else "ATE","operatorName":"Atlante","connectors":cs}
class Native(unittest.TestCase):
    def runtime(self,country,old,new,admitted):
        p=subprocess.run(["node","scripts/verify_atlante_native.cjs"],input=json.dumps({"country":country,"sourceId":"atlante","before":old,"data":new,"admitted":[[list(k),v] for k,v in admitted.items()]}),text=True,capture_output=True,check=True)
        return json.loads(p.stdout)
    def test_fr_missing_discriminator_activates_only_observed(self):
        old={"locations":[l("site","FR",[c("FRATL01"),c("FRATL02")])]}
        fresh={"locations":[l("site","FR",[c("FRATL01",price=.4),c("FRATL03",price=.5)])]}
        out,admitted,proof=merge_projection(old,fresh,"FR")
        self.assertEqual(len(admitted),2)
        self.assertEqual(out["locations"][0]["connectors"][1]["priorUnrankedPricePerKwhEur"],.3)
        self.assertIsNone(out["locations"][0]["connectors"][1]["pricePerKwhEur"])
        self.assertEqual(self.runtime("FR",old,out,admitted)["mergedRules"],2)
    def test_it_held_price_and_moved_alias(self):
        old={"locations":[l("site","IT",[c("ITATE01",price=.3),c("ITATE02")])]}
        fresh={"locations":[l("site","IT",[c("ITATE01",price=.4)]),l("moved","IT",[c("ITATE02",price=.55),c("ITATE03",price=.6)])]}
        out,admitted,proof=merge_projection(old,fresh,"IT")
        self.assertEqual(len(admitted),2)
        self.assertEqual(proof["heldReasons"]["changed_physical_profile"],1)
        self.assertEqual(out["locations"][0]["connectors"][1]["pricePerKwhEur"],.3)
        self.assertEqual(self.runtime("IT",old,out,admitted)["mergedRules"],3)

class Retention(unittest.TestCase):
    def test_only_exact_country_latest_data_carried(self):
        import tempfile
        from retain_atlante_latest import retain
        from stage_atlante_native import ROUTES,REGISTRY,RENEWALS,ADAPTERS
        from stage_verified_uk_pcpr import sha,encode
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            frid,frpath,_=ROUTES["FR"];itid,itpath,_=ROUTES["IT"]
            reg={"sources":[{"id":rid,"countries":[code],"active":True,"adapter":ADAPTERS[code],"path":"../"+path}
                            for code,(rid,path,party) in ROUTES.items()]}
            a={REGISTRY:encode(reg),frpath:b"latest-fr",itpath:b"old-it"}
            oldrow={"id":frid,"countries":["FR"],"disposition":"partial","served":{"artifactId":1,"files":{frpath:sha(a[frpath])},"derived":{"policy":"atlante_exact_country_retained_v1"}}}
            a[RENEWALS]=encode({"sources":[oldrow,{"id":itid,"countries":["IT"]}]})
            b={REGISTRY:a[REGISTRY],frpath:b"stale-fr",itpath:b"new-it",RENEWALS:encode({"sources":[{"id":frid,"countries":["FR"]},{"id":itid,"countries":["IT"]}]})}
            for p,v in b.items():
                target=root/p;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(v)
            changed=retain(root,{p:sha(v) for p,v in a.items()},{p:sha(v) for p,v in b.items()},a.__getitem__)
            self.assertEqual(set(changed),{frpath,RENEWALS})
            self.assertEqual((root/frpath).read_bytes(),a[frpath])
            self.assertEqual((root/itpath).read_bytes(),b[itpath])
            self.assertEqual(json.loads((root/RENEWALS).read_bytes())["sources"][0],oldrow)

class NationalBinding(unittest.TestCase):
    def test_exact_profile_and_operator_absence(self):
        from audit_atlante_native import national_proof
        site=l("site","FR",[c("FRATL01"),c("FRATL02"),c("FRATL03")])
        r=lambda id,name,operator,code,power:[id,name,"address",48.0,2.0,operator,1,[],[[code,"label","AC",power,1,[],[code]]]]
        rows=[r("1","confirmed","Atlante","FRATL01",22),r("2","other","Unrelated","FRATL02",22)]
        accepted,rejected,p=national_proof(rows,[site],"FR")
        self.assertIn(("FRATL01","1"),accepted)
        self.assertIn(("FRATL02","1"),rejected)
        self.assertEqual(p["reasons"],{"national_operator_mismatch":1,"absent_current_national_code":1})
