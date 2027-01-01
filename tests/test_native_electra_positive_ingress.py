import copy,unittest
import native_electra_positive_ingress as i
class TestLineage(unittest.TestCase):
 def setUp(self):
  self.r={"id":1,"repository":{"id":1339783323},"workflow_id":425938005,"event":"schedule","head_branch":"main","run_attempt":1,"status":"completed","head_sha":"abc"}
  self.s={"id":2,"name":"reviewed-renewal (FR:electra_platform)","conclusion":"success","run_id":1,"head_sha":"abc","status":"completed"}
  self.k={**self.s,"id":3,"name":"electra-homogeneous-native-review"}
  self.q={"sourceRunId":1,"sourceJobId":2,"publication":False,"mode":"review_only"}
 def test_lineage(self):i.qualify_meta(self.r,self.k,self.s,self.q)
 def test_manual_rerun_wrong_repo_rejected(self):
  for key,val in (("event","workflow_dispatch"),("run_attempt",2),("status","in_progress"),("repository",{"id":2}),("workflow_id",3)):
   r={**self.r,key:val}
   with self.assertRaises(ValueError):i.qualify_meta(r,self.k,self.s,self.q)
 def test_daily_timer_accepted(self):
  """The Data Lab's own timer starts the national readings with GitHub's own account; a person's start stays refused."""
  timer={**self.r,"event":"workflow_dispatch","actor":{"id":41898282}}
  self.assertTrue(i.sch.run_identity(timer))
  for r in ({**timer,"actor":{"id":302232195}},{**timer,"run_attempt":2},{**timer,"head_branch":"x"},{**timer,"actor":None}):self.assertFalse(i.sch.run_identity(r))
 def test_wrong_job_or_binding(self):
  for key,val in (("run_id",5),("head_sha","bad"),("status","in_progress"),("conclusion","failure")):
   j={**self.k,key:val}
   with self.assertRaises(ValueError):i.qualify_meta(self.r,j,self.s,self.q)
  for key,val in (("sourceRunId",5),("sourceJobId",3),("publication",True),("mode","fixture")):
   q={**self.q,key:val}
   with self.assertRaises(ValueError):i.qualify_meta(self.r,self.k,self.s,q)
if __name__=="__main__":unittest.main()
