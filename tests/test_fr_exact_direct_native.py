import sys,unittest,copy,json,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_fr_exact_direct_native import merge,exact,bind_national
S="FR:zephyre"
def doc(ids,price=.3):
 return {"country":"FR","mode":"verified_zephyre_direct","subscriptionOffers":[],"sourceEvidence":{"exactEvseIds":len(ids)},
   "directOffers":[{"id":"zephyre-direct-profile-01","selectionId":"zephyre-direct-profile-01","provider":"Zephyre direct",
      "operatorAliases":["Zephyre","Zephyre SAS","FR*ZP1","FRZP1"],"countries":["FR"],"currency":"EUR","priority":132,
      "directOperatorOnly":True,"verifiedScope":"exact_evse","evseIds":ids,"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","pricePerKwh":price}]},
      "metadata":{"currentType":"AC","exactEvseCount":len(ids)}}]}
class Native(unittest.TestCase):
 def test_missing_preserved_explicit_withdrawal_and_new_exact(self):
  old=doc(["FR*ZP1*EA","FR*ZP1*EB","FR*ZP1*EC"])
  new=doc(["FR*ZP1*EA","FR*ZP1*ED"],.4)
  merged,p=merge(old,new,S,{"FRZP1EC"})
  m=exact(merged,S)
  self.assertEqual(set(m),{"FRZP1EA","FRZP1EB","FRZP1ED"})
  self.assertEqual(m["FRZP1EA"][1]["pricing"]["rules"][0]["pricePerKwh"],.4)
  self.assertEqual(m["FRZP1EB"][1]["pricing"]["rules"][0]["pricePerKwh"],.3)
  self.assertEqual(p["withdrawnExactNotDirectEVSEs"],1)
  self.assertEqual(p["heldEVSEs"],1)
  r=subprocess.run(["node","scripts/verify_fr_exact_direct_native.cjs"],input=json.dumps({"before":old,"fresh":new,"merged":merged,"withdrawn":["FRZP1EC"]}),text=True,capture_output=True,check=True)
  self.assertEqual(json.loads(r.stdout)["mergedExact"],3)
 def test_national_active_code_constraint(self):
  src=doc(["FR*ZP1*EA","FR*ZP1*EB","FR*ZP1*EC"])
  row=lambda id,operator,code,kind:[id,"name","addr",48,2,operator,1,[],[[code,"label",kind,22,1,[],[code]]]]
  rows=[row("1","Zephyre","FR*ZP1*EA","AC"),row("2","other","FR*ZP1*EB","AC"),row("3","Zephyre","FR*ZP1*EC","DC")]
  out,withdrawn,p=bind_national(rows,src,set(),S)
  self.assertEqual(set(exact(out,S)),{"FRZP1EA"})
  self.assertEqual(p["reasons"],{"national_operator_mismatch":1,"national_connector_type_mismatch":1})

 def test_repeat_same_station_config_is_not_second_physical_identity(self):
  src=doc(["FR*ZP1*EA"])
  cfg=lambda id:[id,"label","AC",22,1,[],["FR*ZP1*EA"]]
  rows=[["1","name","addr",48,2,"Zephyre",1,[],[cfg("cfg1"),cfg("cfg2")]]]
  out,withdrawn,p=bind_national(rows,src,set(),S)
  self.assertEqual(p["currentNationalExact"],1)
  self.assertEqual(p["sharedSamePhysicalStation"],1)
  rows.append(["2","name2","addr2",48,2,"Zephyre",1,[],[cfg("cfg3")]])
  with self.assertRaises(ValueError):bind_national(rows,src,set(),S)

 def test_literal_composite_alias_preserves_exact_runtime_scope(self):
  src=doc(["FR*ZP1*EA"])
  row=["1","name","addr",48,2,"ZEPHYRE | FR*ZP1",1,[],[["cfg","label","AC",22,1,[],["FR*ZP1*EA"]]]]
  out,withdrawn,p=bind_national([row],src,set(),S)
  self.assertIn("ZEPHYRE | FR*ZP1",out["directOffers"][0]["operatorAliases"])
  merged,_=merge(src,out,S,set())
  r=subprocess.run(["node","scripts/verify_fr_exact_direct_native.cjs"],input=json.dumps({"before":src,"fresh":out,"merged":merged,"withdrawn":[],"nationalRows":p["_runtimeRows"]}),text=True,capture_output=True,check=True)
  self.assertEqual(json.loads(r.stdout)["actualRuntimeNationalMatches"],1)
