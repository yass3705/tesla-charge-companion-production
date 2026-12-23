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
