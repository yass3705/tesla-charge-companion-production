import sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_evgo_lbb_native import evgo_merge,merge_lbb,lbb_index
def evse(i,status="available"):
    return {"id":i,"status":status,"isAvailable":status=="available","operational_class":"available" if status=="available" else "occupied_or_active_session","isFree":False,"tariffId":"2","priceMAD":None}
def evgo(stations):
    return {"summary":{"station_count":len(stations),"evse_count":sum(len(s["evses"]) for s in stations)},"stations":[{"latitude":33,"longitude":-7,**s} for s in stations]}
def offer(i,keys,rate=1,station="S"):
    return {"id":i,"currency":"EUR","verifiedScope":"exact_evse","stationIds":[station],"evseIds":keys,"connectorKinds":["AC"],"pricing":{"rate":rate}}
def lbb(rows):return {"directOffers":rows,"subscriptionOffers":copy.deepcopy(rows)}
class Tests(unittest.TestCase):
    def test_evgo_fresh(self):
        old=evgo([{"locationId":1,"evses":[evse(1),evse(2)]}])
        new=evgo([{"locationId":1,"evses":[evse(1,"charging"),evse(2)]}])
        got,proof=evgo_merge(old,new)
        self.assertEqual(got,new);self.assertEqual(proof["statusChanges"],1);self.assertFalse(proof["tariffDateRenewed"])
    def test_evgo_hold(self):
        old=evgo([{"locationId":1,"evses":[evse(1),evse(2)]}])
        new=evgo([{"locationId":1,"evses":[evse(1),evse(3)]}])
        got,proof=evgo_merge(old,new)
        self.assertEqual(got["summary"]["evse_count"],3);self.assertEqual(proof["heldEVSEs"],1)
        self.assertEqual(got["stations"][0]["evses"][-1]["operational_class"],"unknown")
        self.assertEqual(proof["newEVSEs"],1)
    def test_evgo_move(self):
        old=evgo([{"locationId":1,"evses":[evse(1)]}]);new=evgo([{"locationId":2,"evses":[evse(1)]}])
        with self.assertRaises(ValueError):evgo_merge(old,new)
    def test_no_false_free(self):
        old=evgo([{"locationId":1,"evses":[evse(1)]}]);new=copy.deepcopy(old)
        new["stations"][0]["evses"][0]["priceMAD"]=0
        with self.assertRaises(ValueError):evgo_merge(old,new)
    def test_lbb_incremental_retention(self):
        old=lbb([offer("same",["FR1","FR2"])])
        fresh=lbb([offer("same",["FR2","FR3"],2)])
        got,p=merge_lbb(old,fresh)
        idx=lbb_index(got["directOffers"])
        self.assertEqual(set(idx),{"FR1","FR2","FR3"})
        self.assertEqual(idx["FR1"]["pricing"],{"rate":1})
        self.assertEqual(p["directOffers"]["changedPrices"],1)
        self.assertEqual(p["directOffers"]["heldEVSEs"],1)
    def test_lbb_scope_collision(self):
        with self.assertRaises(ValueError):merge_lbb(lbb([offer("a",["FR1"])]),lbb([offer("b",["FR1"],station="wrong")]))
    def test_lbb_duplicate_scope(self):
        with self.assertRaises(ValueError):lbb_index([offer("a",["FR1"]),offer("b",["FR1"])])
if __name__=="__main__":unittest.main()
