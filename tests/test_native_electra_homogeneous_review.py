import copy,unittest
import native_electra_homogeneous_review as n
import native_electra_review_scheduled as sch
class TestCoverage(unittest.TestCase):
 def doc(self):
  return {"country":"FR","schemaVersion":1,"mode":"partial_non_publishable","checkpointReason":"identity_drift_partial","coverage":{"initialTotal":100000,"minObserved":100000,"maxObserved":100002,"terminalTotal":100002,"uniqueLocations":100001,"pagesRead":1001,"pagesExpected":1001,"duplicates":1,"completedOffsets":list(range(0,100100,100))}}
 def test_valid(self):
  self.assertEqual(n.coverage(self.doc(),"electra_identity_drift_partial"),"partial_exact_scope_only")
 def test_refusal(self):
  for cat in ("electra_access_denied","electra_rate_limited","electra_transport_timeout",None):
   with self.assertRaises(ValueError):n.coverage(self.doc(),cat)
 def test_midcycle(self):
  d=self.doc();d["coverage"]["pagesRead"]-=1
  with self.assertRaises(ValueError):n.coverage(d,"electra_identity_drift_partial")
 def test_gap(self):
  d=self.doc();d["coverage"]["completedOffsets"][2]=100
  with self.assertRaises(ValueError):n.coverage(d,"electra_identity_drift_partial")
 def test_checkpoint_reason(self):
  d=self.doc();d["checkpointReason"]="coverage_incomplete"
  with self.assertRaises(ValueError):n.coverage(d,"electra_identity_drift_partial")
  self.assertEqual(n.coverage(d,"electra_identity_drift_partial",retrospective=True),"retrospective_fixture_only")
 def test_typed_provenance(self):
  d={"failureCategory":"electra_identity_drift_partial","provisionalCheckpoint":{"smallIdentityDrift":True,"checkpointReason":"identity_drift_partial","sha256":"x"}}
  self.assertTrue(sch.typed_partial(d,"x"))
  self.assertFalse(sch.typed_partial(d,"y"))
  d["providerRefusal"]="electra_access_denied";self.assertFalse(sch.typed_partial(d,"x"))
 def test_access_duplicates(self):
  raw=b"id_pdc_itinerance,condition_acces,nom_station,restriction_gabarit,observations\nFRA,Acces reserve,a,,\nFRA,Acc\xc3\xa8s libre,a,,\nFRB,Acc\xc3\xa8s libre,Truck,,\nFRC,Acc\xc3\xa8s libre,Station,Aucune,\n"
  self.assertEqual(set(n.access_rows(raw)),{"FRC"})
if __name__=="__main__":unittest.main()
