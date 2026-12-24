import copy, unittest
import native_electra_consumer as m
import stage_electra_scoped as core
import stage_electra_native_positive as native
from test_stage_electra_native_positive import TestStage
def fixture():
 return {"total_count":1,"artifacts":[{"name":m.NAME,"workflow_run":{"id":12},"id":22,"expired":False,"digest":"sha256:"+"a"*64}]}
class Select(unittest.TestCase):
 def setUp(self):
  self.f={core.STATIC:"s",native.DYNAMIC:"d"};self.idx={}
 def test_latest_and_noop(self):
  a=fixture();self.assertEqual(m.pick(a,self.idx,self.f),12)
  self.idx[m.MARK]={"sourceRunId":12,"reviewArtifactId":22,"reviewArchiveSha256":"a"*64,"nationalStaticSha256":"s","nationalDynamicSha256":"d"}
  self.assertIsNone(m.pick(a,self.idx,self.f));self.f[native.DYNAMIC]="d2";self.assertEqual(m.pick(a,self.idx,self.f),12)
 def test_ambiguous_stale_expired(self):
  a=fixture();a["total_count"]=2
  with self.assertRaises(ValueError):m.pick(a,self.idx,self.f)
  a=fixture();a["artifacts"][0]["expired"]=True
  with self.assertRaises(ValueError):m.pick(a,self.idx,self.f)
  a=fixture();self.idx[m.MARK]={"sourceRunId":13};self.assertIsNone(m.pick(a,self.idx,self.f))
 def test_same_run_digest(self):
  self.idx[m.MARK]={"sourceRunId":12,"reviewArtifactId":22,"reviewArchiveSha256":"b"*64,"nationalStaticSha256":"s","nationalDynamicSha256":"d"}
  with self.assertRaises(ValueError):m.pick(fixture(),self.idx,self.f)
class Mark(unittest.TestCase):
 def setUp(self):
  self.c=TestStage();self.c.setUp();self.root=self.c.root;self.outer=self.c.outer
  (self.root/core.DATA).write_bytes(core.encode(self.outer)+b"\n")
 def tearDown(self):self.c.tearDown()
 def test_marker_only_no_rate_change(self):
  report={"added":[],"released":[],"withheld":[],"paths":[],"sourceRunId":12,"reviewArtifactId":22,"reviewArchiveSha256":"a"*64,"currentNational":{"runId":9},"publication":False}
  p=m.mark(self.root,report);self.assertEqual(set(p["paths"]),{core.INDEX,core.REVIEW})
  import json
  next=json.loads((self.root/core.DATA).read_bytes());f=next["files"];self.assertEqual(core.read(self.root,f,core.INDEX)[m.MARK]["scope"],"exact_review_not_full_tariff_refresh")
  self.assertEqual({k:v for k,v in f.items() if k not in p["paths"]},{k:v for k,v in self.outer["files"].items() if k not in p["paths"]})
  self.assertEqual(m.mark(self.root,copy.deepcopy(report)),report)
  old=copy.deepcopy(report);old["sourceRunId"]=11
  with self.assertRaises(ValueError):m.mark(self.root,old)
if __name__=="__main__":unittest.main()
