import copy, shutil, tempfile, unittest
from pathlib import Path
import stage_electra_scoped as core
import stage_electra_native_positive as native
import retain_electra_native_positive as r
from test_stage_electra_native_positive import TestStage

class Retain(unittest.TestCase):
 def setUp(self):
  self.case=TestStage();self.case.setUp()
  self.old=self.case.root;self.outer=self.case.outer
  self.new=self.old.parent/"new";shutil.copytree(self.old,self.new);self.next=copy.deepcopy(self.outer)
  self.case.stage(self.case.review())
 def tearDown(self):self.case.tearDown()
 def retain(self):return r.retain(self.old,self.new,self.outer,self.next)
 def offers(self,root,outer):return core.tiles(root,outer["files"])[1]["t_92_10.json.gz"]["emspOffers"]
 def test_roundtrip(self):
  p=self.retain();self.assertEqual(p["added"],2);self.assertEqual(self.offers(self.old,self.outer),self.offers(self.new,self.next))
  self.assertEqual(self.retain()["paths"],[])
  self.assertTrue(core.read(self.new,self.next["files"],core.REVIEW)["platforms"]["electroverse"]["unchanged"])
 def test_changed_power(self):
  f=self.next["files"];rows=core.read(self.new,f,core.STATIC);rows[0][8][0][3]=200;core.write(self.new,f,core.STATIC,rows)
  p=self.retain();self.assertEqual(p["added"],0);self.assertEqual(len(p["held"]),2)
  self.assertEqual(len(core.read(self.new,f,core.INDEX)[native.KEY]),2)
 def test_unrelated_static_update(self):
  f=self.next["files"];rows=core.read(self.new,f,core.STATIC);rows.append(["other","Other","Elsewhere",47.,5.,"OP",None,None,[]]);core.write(self.new,f,core.STATIC,rows)
  self.assertEqual(self.retain()["added"],2)
 def test_new_nonactive(self):
  f=self.next["files"];core.write(self.new,f,native.DYNAMIC,{"enServicePdcIds":["FRAE1"],"records":[{"id_pdc_itinerance":"FRAE2"}]})
  self.assertEqual(self.retain()["added"],1)
 def test_current_price_conflict_preserved(self):
  f=self.next["files"];idx,ts=core.tiles(self.new,f)
  o=copy.deepcopy(self.offers(self.old,self.outer)[0]);o["pricing"]=core.price(.6);ts["t_92_10.json.gz"]["emspOffers"].append(o)
  b=core.write(self.new,f,core.PREFIX+"t_92_10.json.gz",ts["t_92_10.json.gz"]);idx["tiles"][0].update(count=1,bytes=len(b),sha256=core.sha(b));core.write(self.new,f,core.INDEX,idx)
  p=core.read(self.new,f,core.REVIEW);p["platforms"]["electra"]["manifestSha256"]=f[core.INDEX];core.write(self.new,f,core.REVIEW,p)
  self.assertEqual(self.retain()["added"],1)
  self.assertEqual(self.offers(self.new,self.next)[0],o)
 def replace_rows(self,root,outer,offers):
  f=outer["files"];idx,ts=core.tiles(root,f);ts["t_92_10.json.gz"]["emspOffers"]=offers
  b=core.write(root,f,core.PREFIX+"t_92_10.json.gz",ts["t_92_10.json.gz"]);idx["tiles"][0].update(count=len(offers),bytes=len(b),sha256=core.sha(b));core.write(root,f,core.INDEX,idx)
  p=core.read(root,f,core.REVIEW);p["platforms"]["electra"]["manifestSha256"]=f[core.INDEX];core.write(root,f,core.REVIEW,p)
 def test_older_identical_recreated_row(self):
  o=copy.deepcopy(self.offers(self.old,self.outer)[0]);o["metadata"].pop("scopedReceiptSha256");o["metadata"]["checkedAt"]="2026-12-01T10:00:00Z"
  self.replace_rows(self.new,self.next,[o])
  p=self.retain();self.assertEqual(p["added"],1);self.assertEqual(p["restoredProof"],1)
  self.assertEqual(self.offers(self.old,self.outer),self.offers(self.new,self.next))
 def test_newer_identical_recreated_row(self):
  o=copy.deepcopy(self.offers(self.old,self.outer)[0]);o["metadata"].pop("scopedReceiptSha256");o["metadata"]["checkedAt"]="2026-12-29T10:00:00Z"
  self.replace_rows(self.new,self.next,[o]);p=self.retain();self.assertEqual(p["restoredProof"],0)
  self.assertEqual(self.offers(self.new,self.next)[0],o)
 def test_hold_release_retention(self):
  f=self.outer["files"];offer=self.offers(self.old,self.outer)[0];hold={"offerId":offer["id"],"reason":"connector_or_operator_changed","currentStationIds":["s"],"previousStationIds":["s"],"evseIds":["FRAE1"]}
  p=core.read(self.old,f,core.REVIEW);p["platforms"]["electra"]["review"]=[hold];core.write(self.old,f,core.REVIEW,p)
  orig=self.case.review();self.case.receipt["candidateCount"]=1;self.case.stage(orig)
  self.replace_rows(self.new,self.next,copy.deepcopy(self.offers(self.old,self.outer)))
  nf=self.next["files"];p=core.read(self.new,nf,core.REVIEW);p["platforms"]["electra"]["review"]=[hold];core.write(self.new,nf,core.REVIEW,p)
  self.assertEqual(self.retain()["released"],1)
  self.assertEqual(core.read(self.new,nf,core.REVIEW)["platforms"]["electra"]["review"],[])
 def test_reprice_retains_only_exact_prior_or_missing(self):
  original=copy.deepcopy(self.offers(self.old,self.outer))
  self.case.doc["generatedAt"]="2026-12-29T07:10:00Z"
  t=self.case.doc["locations"][0]["chargeTariffs"][0];t["currentPricePerKwh"]=.60;t["elements"][0]["priceComponents"][0]["price"]=.60
  q=self.case.review();self.case.stage(q)
  self.replace_rows(self.new,self.next,[original[0]])
  result=self.retain();self.assertEqual(result["added"],1);self.assertEqual(result["restoredProof"],1)
  self.assertEqual(self.offers(self.new,self.next),self.offers(self.old,self.outer))
 def test_tampered_prior_proof(self):
  f=self.outer["files"];idx=core.read(self.old,f,core.INDEX);idx[native.KEY][0]["candidate"]["tariff"]["currentPricePerKwh"]=.01;core.write(self.old,f,core.INDEX,idx)
  with self.assertRaises(ValueError):self.retain()
 def test_no_resurrection_without_last_good_row(self):
  f=self.outer["files"];idx,ts=core.tiles(self.old,f);ts["t_92_10.json.gz"]["emspOffers"].pop()
  b=core.write(self.old,f,core.PREFIX+"t_92_10.json.gz",ts["t_92_10.json.gz"]);idx["tiles"][0].update(count=1,bytes=len(b),sha256=core.sha(b));core.write(self.old,f,core.INDEX,idx)
  p=core.read(self.old,f,core.REVIEW);p["platforms"]["electra"]["manifestSha256"]=f[core.INDEX];core.write(self.old,f,core.REVIEW,p)
  self.assertEqual(self.retain()["added"],1)
if __name__=="__main__":unittest.main()
