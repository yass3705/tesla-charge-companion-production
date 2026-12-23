import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_fr_official_scope import contract
class Evidence(unittest.TestCase):
 def test_generic_not_tariff(self):
  p={"schemaVersion":"1.0.0","dataset":"etotem-official-france","operator":"e-Totem","country":"FR","publicationStatus":"candidate_validated_source","sourceEvidence":{"sources":[{"key":str(i),"httpStatus":200} for i in range(5)],"relevantTariffFingerprintSha256":"a"*64},"classification":{"singleGuaranteedNationalCpoDirectTariff":False,"stationOrNetworkLevelLookupRequiredForExactCpoDirect":True},"operatorDirect":{"nationalLibertyOffer":{"exactCurrentNationwideEurPerKwh":None}},"mobilityProviderLayer":{"classification":"eTotem_eMSP_and_partner_network_access"}}
  r=contract(p,"FR:etotem_official");self.assertFalse(r["tariffDateRenewed"]); self.assertEqual(r["pricesUpdated"],0)
  p["operatorDirect"]["nationalLibertyOffer"]["exactCurrentNationwideEurPerKwh"]=.3
  with self.assertRaises(ValueError):contract(p,"FR:etotem_official")

 def test_global_retention_only_component_receipt_no_tariff(self):
  import tempfile,json
  from stage_fr_official_scope import REGISTRY,RENEWALS,COMPONENT,paths
  from retain_fr_official_scope import retain
  from stage_verified_uk_pcpr import sha,encode
  rid,path=paths("FR:etotem_official")
  registry={"sources":[{"id":rid,"countries":["FR"],"active":True,"adapter":"direct-offer-json","path":path.removeprefix("runtime/")}]}
  proof={"decision":"current_official_scope_only_no_exact_tariff_reconfirmation","pricesUpdated":0,"tariffDateRenewed":False,"sourceRetrievedAt":"2026-12-22T00:00:00Z"}
  prior={REGISTRY:encode(registry),RENEWALS:encode({"sources":[{"id":rid,"disposition":"runtime_reference_without_current_receipt","componentReceipts":{COMPONENT:proof}}]}),path:b"prior-prices"}
  candidate={REGISTRY:encode(registry),RENEWALS:encode({"sources":[{"id":rid,"disposition":"runtime_reference_without_current_receipt"}]}),path:b"independent-new-prices"}
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   for name,data in candidate.items():
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
   out=retain(root,{k:sha(v) for k,v in prior.items()},{k:sha(v) for k,v in candidate.items()},lambda k:prior[k])
   self.assertEqual(set(out),{RENEWALS});self.assertEqual((root/path).read_bytes(),candidate[path]);self.assertEqual(json.loads((root/RENEWALS).read_bytes())["sources"][0]["componentReceipts"][COMPONENT],proof)
