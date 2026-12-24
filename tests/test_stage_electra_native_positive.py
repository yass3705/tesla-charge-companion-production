import copy,tempfile,unittest
from pathlib import Path
import stage_electra_native_positive as s
import native_electra_homogeneous_review as n
import stage_electra_scoped as core
from test_stage_electra_scoped import fixture

class TestStage(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)/"data";self.outer,_=fixture(self.root)
  f=self.outer["files"]
  rows=core.read(self.root,f,core.STATIC);rows[0][1]="Grande station";rows[0][2]="123 rue de Paris";core.write(self.root,f,core.STATIC,rows)
  core.write(self.root,f,s.DYNAMIC,{"enServicePdcIds":["FRAE1","FRAE2"],"records":[]})
  self.doc={"country":"FR","schemaVersion":1,"generatedAt":"2026-12-28T07:10:00Z","locations":[{"id":"l","country":"FR","name":"Grande station","address":"123 rue de Paris","city":"Lyon","operator":{"name":"OP"},"cpo":{"name":"OP"},"coordinates":{"latitude":46.,"longitude":5.},"evses":[{"evseId":"FRAE1","physicalReference":"local1"},{"evseId":"FRAE2","physicalReference":"local2"}],"connectorTypes":["combo-ccs-eu"],"maxPower":600000,"chargeTariffs":[{"chargeTariffId":"t","currency":"EUR","currentPricePerKwh":.54,"elements":[{"restrictions":None,"priceComponents":[{"type":"ENERGY","price":.54}]}]}]}]}
  self.access={k:{"conditionAcces":"Accès libre","restrictionGabarit":""} for k in ("FRAE1","FRAE2")}
  self.receipt={"mode":"review_only","publication":False,"sourceRunId":1,"sourceArtifactId":2,"publicManifestSha256":"a","sourceArchiveSha256":"b","nationalArchiveSha256":"c","candidateCount":2}
 def tearDown(self):self.tmp.cleanup()
 def review(self):
  r=n.audit(self.root,self.doc,self.access,self.outer)
  result=copy.deepcopy({**r,"coverage":"full_candidate","sourceArchiveSha":"b","manifestSha":"a","nationalArchiveSha":"c","sourceGzipSha":"d","sourceGeneratedAt":self.doc["generatedAt"]});self.receipt["reviewSha256"]=core.sha(core.encode(result)+b"\n");return result
 def stage(self,orig,latest=None):
  return s.stage(self.root,self.outer,self.doc,self.access,orig,self.receipt,latest or n.audit(self.root,self.doc,self.access,self.outer))
 def test_add_scoped_idempotent(self):
  orig=self.review();self.assertEqual(len(orig["candidates"]),2)
  res=self.stage(orig);self.assertEqual(len(res["added"]),2)
  idx,t=core.tiles(self.root,self.outer["files"]);self.assertEqual(len(idx[s.KEY]),2)
  self.assertTrue(all(o["metadata"]["noAvailabilityInference"] and o["metadata"]["physicalCorrespondenceInferred"] is False for o in t["t_92_10.json.gz"]["emspOffers"]))
  self.assertEqual(self.stage(orig)["paths"],[])
  r=core.read(self.root,self.outer["files"],core.REVIEW);self.assertTrue(r["platforms"]["electroverse"]["unchanged"])
 def test_stale_review_and_refusal(self):
  orig=self.review();self.access.pop("FRAE2")
  self.assertEqual(len(self.stage(orig)["added"]),1)
  other=copy.deepcopy(orig);other["coverage"]="retrospective_fixture_only"
  with self.assertRaises(ValueError):self.stage(other)
 def test_tampered_review(self):
  orig=self.review();orig["candidates"][0]["tariff"]["currentPricePerKwh"]=0.01
  with self.assertRaises(ValueError):self.stage(orig)
 def test_hold_release_not_reprice(self):
  orig=self.review();self.stage(orig)
  f=self.outer["files"];idx,ts=core.tiles(self.root,f);offer=ts["t_92_10.json.gz"]["emspOffers"][0]
  r=core.read(self.root,f,core.REVIEW);r["platforms"]["electra"]["review"]=[{"offerId":offer["id"],"reason":"connector_or_operator_changed","currentStationIds":["s"],"previousStationIds":["s"],"evseIds":["FRAE1"]}];core.write(self.root,f,core.REVIEW,r)
  orig=self.review();self.receipt["candidateCount"]=1
  res=self.stage(orig);self.assertEqual(len(res["released"]),1);self.assertEqual(res["added"],[])
  self.assertEqual(core.tiles(self.root,f)[1]["t_92_10.json.gz"]["emspOffers"][0],offer)
 def test_unrelated_hold_not_released(self):
  orig=self.review();self.stage(orig)
  f=self.outer["files"];_,ts=core.tiles(self.root,f);offer=ts["t_92_10.json.gz"]["emspOffers"][0]
  r=core.read(self.root,f,core.REVIEW);r["platforms"]["electra"]["review"]=[{"offerId":offer["id"],"reason":"fee_unclear","currentStationIds":["s"],"previousStationIds":["s"],"evseIds":["FRAE1"]}];core.write(self.root,f,core.REVIEW,r)
  orig=self.review();self.receipt["candidateCount"]=1
  res=self.stage(orig);self.assertEqual(res["paths"],[]);self.assertEqual(len(res["withheld"]),1)
 def test_price_conflict_preserves_all(self):
  orig=self.review();self.stage(orig)
  self.doc["locations"][0]["chargeTariffs"][0]["currentPricePerKwh"]=.60
  self.doc["locations"][0]["chargeTariffs"][0]["elements"][0]["priceComponents"][0]["price"]=.60
  self.assertEqual(self.stage(orig)["paths"],[])
 def test_reprice_only_newer_complete_grid(self):
  orig=self.review();self.stage(orig)
  self.doc["generatedAt"]="2026-12-29T07:10:00Z"
  self.doc["locations"][0]["chargeTariffs"][0]["currentPricePerKwh"]=.60
  self.doc["locations"][0]["chargeTariffs"][0]["elements"][0]["priceComponents"][0]["price"]=.60
  q=self.review();self.assertEqual({x["member"]["status"] for x in q["candidates"]},{"repricing"})
  res=self.stage(q);self.assertEqual(len(res["repriced"]),2);self.assertEqual(res["added"],[])
  self.assertEqual(self.stage(q)["paths"],[])
  _,ts=core.tiles(self.root,self.outer["files"]);self.assertTrue(all(o["pricing"]==core.price(.60) for o in ts["t_92_10.json.gz"]["emspOffers"]))
 def test_reprice_refuses_old_or_complex_grid(self):
  orig=self.review();self.stage(orig)
  self.doc["locations"][0]["chargeTariffs"][0]["currentPricePerKwh"]=.60
  self.doc["locations"][0]["chargeTariffs"][0]["elements"][0]["priceComponents"][0]["price"]=.60
  self.assertEqual(n.audit(self.root,self.doc,self.access,self.outer)["candidates"],[])
  self.doc["generatedAt"]="2026-12-29T07:10:00Z"
  self.doc["locations"][0]["chargeTariffs"][0]["elements"][0]["priceComponents"].append({"type":"PARKING_TIME","price":15})
  self.assertEqual(n.audit(self.root,self.doc,self.access,self.outer)["candidates"],[])
 def test_invalid_recompute(self):
  orig=self.review();self.assertRaises(ValueError,self.stage,orig,{"candidates":[]})
if __name__=="__main__":unittest.main()
