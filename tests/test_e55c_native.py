import unittest,sys,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_e55c_native import point_map,merge,runtime,scope
def row(ids,rate=.1):
 profile={"profileId":"profile","currency":"EUR","taxIncluded":True,"adHocDirectVerified":True,"sourceMethods":["ROAMING_EMPS"],"classificationBasis":"national_sole_E55C_ROAMING_EMPS","rules":[{"scope":"allDay","billingDimensions":["flat"],"flatEur":.5}]+[{"scope":"timeWindow","start":a,"end":b,"billingDimensions":["charging_time","parking_time"],"chargingTimeEurPerMinute":rate,"parkingTimeEurPerMinute":rate} for a,b in (("07:00","23:00"),("23:00","07:00"))]}
 return {"dataset":"electric55-operated-stations-france","country":"FR","operator":"Electric 55 Charging (E55C)","source":{"directTariff":{"nationalOwnEmspOnlyVerified":True,"checkedAt":"2026-01-01T01:00:00Z"}},"tccIntegration":{"operatorDirectTariffsReady":True},"stats":{"stationCount":1,"chargePointCount":len(ids),"chargePointCountWithMachineReadablePricing":len(ids)},"directTariffProfiles":[profile],"stations":[{"stationId":"FR55CP1","coordinates":{"latitude":48,"longitude":2},"chargePoints":[{"evseId":"FR55CE"+x,"localEvseId":"FR*55C*E"+x,"connectors":["TYPE_2"],"kind":"AC","powerKw":22,"pricing":{"status":"resolved_e55c_scan_pay","profileId":"profile"},"directAccess":{"available":True}} for x in ids]}]}
def nat(ids):
 return [["FR55CP1","name","addr",48,2,"ELECTRIC 55 CHARGING",len(ids),[],[["cfg","IRVE AC22","AC",22,len(ids),[],["FR55CE"+x for x in ids]]]]]
class Native(unittest.TestCase):
 def test_new_and_retained_exact(self):
  old=row(["1","2"]);fresh=row(["1","3"],.2)
  before=runtime(old);new=runtime(fresh);accepted,p=scope(nat(["1","3"]),fresh,new)
  merged,proof=merge(old,fresh,before,new,accepted,{"sourceRetrievedAt":"2026-01-02T00:00:00Z","artifactId":1})
  self.assertEqual(proof["new"],1);self.assertEqual(proof["retained"],1);self.assertEqual(proof["after"],3)
  m=runtime(merged)
  self.assertEqual(m["FR55CE2"]["pricing"],before["FR55CE2"]["pricing"])
  self.assertEqual(m["FR55CE3"]["pricing"],new["FR55CE3"]["pricing"])
 def test_held_profile_and_no_unrelated(self):
  old=row(["1"]);fresh=row(["1","3"]);before=runtime(old);new=runtime(fresh);accepted,p=scope(nat(["1"]),fresh,new)
  merged,proof=merge(old,fresh,before,new,accepted,{"sourceRetrievedAt":"2026-01-02T00:00:00Z","artifactId":1})
  self.assertEqual(proof["heldCurrent"],1);self.assertNotIn("FR55CE3",runtime(merged))
