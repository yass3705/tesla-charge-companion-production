import unittest,sys,json,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_bump_native import scope,merge
def doc(ids,price):
 return {"country":"FR","mode":"operator-direct-exact-evse","generatedAt":"2026-02-01T00:00:00Z","sourceEvidence":{"sourceGeneratedAt":"2026-02-01T00:00:00Z"},"subscriptionOffers":[],"directOffers":[{"id":"test","selectionId":"test","provider":"Bump direct","countries":["FR"],"currency":"EUR","directOperatorOnly":True,"verifiedScope":"exact_evse","operatorAliases":["Bump"],"evseIds":ids,"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","pricePerKwh":price}]},"metadata":{}}]}
class Native(unittest.TestCase):
 def test_station_alias_and_retention(self):
  old=doc(["FRBMPE1","FRBMPE2"],.3);new=doc(["FRBMPE1","FRBMPE3"],.5)
  raw={"stations":[{"stationId":"FRBMPSold","name":"Bump test","address":"123 Long Rue, 75001 Paris","latitude":48,"longitude":2,"points":[{"idPdcItinerance":k,"powerKw":22,"components":{"energyEurPerKwh":.5}} for k in ("FRBMPE1","FRBMPE3")]}]}
  rows=[["FRBMPPnew","Bump test","123 Long Rue 75001 Paris, 75056",48,2,"BUMP",2,[],[["cfg","IRVE AC22","AC",22,2,[],["FRBMPE1","FRBMPE3"]]]]]
  filtered,proof,matches,points=scope(rows,raw,new);self.assertEqual(proof["verifiedStationAliases"],2)
  merged,p=merge(old,filtered,{"sourceRetrievedAt":"2026-03-01T00:00:00Z"});self.assertEqual(p["retained"],1);self.assertEqual(p["new"],1)
  r=subprocess.run(["node","scripts/verify_bump_native.cjs"],input=json.dumps({"before":old,"fresh":filtered,"merged":merged,"nationalRows":matches,"sourcePoints":points}),text=True,capture_output=True)
  self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout)["actualRuntimeNationalMatches"],2)

 def test_current_minimum_and_deferred_fee_held_not_mispriced(self):
  old=doc(["FRBMPE1"],.2);new=doc(["FRBMPE1"],.2);new["directOffers"][0]["pricing"].update({"minimumTotalEur":.5});new["directOffers"][0]["pricing"]["rules"][0].update({"afterMinutesRate":.025,"afterMinutesThreshold":30,"afterMinutesComponent":"TIME"})
  row=["FRBMPPnew","Bump test","123 Rue",48,2,"BUMP",1,[],[["cfg","IRVE AC22","AC",22,1,[],["FRBMPE1"]]]]
  point={"rules":[{"kind":"minimum_total","amountEur":.5},{"kind":"energy","eurPerKwh":.2},{"kind":"charging_duration_surcharge","afterMinutes":30,"eurPerMinute":.025}]}
  r=subprocess.run(["node","scripts/verify_bump_native.cjs"],input=json.dumps({"mode":"qualify","before":old,"fresh":new,"nationalRows":{"FRBMPE1":row},"sourcePoints":{"FRBMPE1":point}}),text=True,capture_output=True)
  self.assertEqual(r.returncode,0,r.stderr);q=json.loads(r.stdout);self.assertEqual(q["heldKeys"],["FRBMPE1"]);self.assertEqual(q["withheldOld"],["FRBMPE1"]);self.assertEqual(q["reasons"],{"after_minutes_additional_terms_unverified":1})
  held=doc([], .2);held["directOffers"]=[];merged,p=merge(old,held,{"sourceRetrievedAt":"2026-03-01T00:00:00Z"},q["withheldOld"]);self.assertEqual(p["withheldContradictedOld"],1);self.assertEqual(merged["directOffers"],[]);self.assertEqual(len(merged["heldHistoricalDirectOffers"]),1)
