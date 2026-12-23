import copy
import unittest
import pathlib,sys
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
from stage_electra_direct_energy import tariff_grid,select_scopes,compile_overlay,historical_city_matches

def grid():
    return {"currency":"EUR","chargeTariffId":"t","currentPricePerKwh":.54,"elements":[
       {"restrictions":{"startTime":"00:00","endTime":"20:00"},"priceComponents":[{"type":"ENERGY","price":.64}]},
       {"restrictions":{"startTime":"20:00","endTime":"00:00"},"priceComponents":[{"type":"ENERGY","price":.54}]},
       {"restrictions":{"minDuration":0,"maxDuration":300},"priceComponents":[{"type":"CONGESTION_TIME","price":0}]},
       {"restrictions":{"minDuration":300,"maxDuration":12300},"priceComponents":[{"type":"CONGESTION_TIME","price":30}]}]}

def fixtures():
    loc={"id":"own","country":"FR","name":"Electra test","address":"11 avenue Jean Jaurès","postalCode":"78390","city":"Bois-d'Arcy",
         "coordinates":{"latitude":48.799557,"longitude":2.039009},"connectorTypes":["combo-ccs-eu","type4"],
         "cpo":{"name":"Electra"},"operator":{"name":"Electra"},"evses":[
         {"evseId":"FR*ELC*E99GL","status":"AVAILABLE"},{"evseId":"FR*ELC*E5MTY","status":"INOPERATIVE"}],"chargeTariffs":[grid()]}
    raw={"country":"FR","locations":[loc]}
    s={"id":"own","country":"FR","lat":48.799557,"lon":2.039009,"city":"Bois-d'Arcy","postalCode":"78390"}
    old={"stations":[{"station":s,"status":200,"location":{"id":"own"}}],"panMatches":[
        {"publicId":"own","panStationId":"FRX1"},{"publicId":"own","panStationId":"FRX2"}]}
    rows=[["FRX1","Electra test","11 avenue Jean Jaurès, 78390 Bois-d'Arcy",48.79956,2.03901,"ELECTRA",2,[],[
      ["dc","IRVE · CCS 400 kW","DC",400,2,[],["FRELCE99GL","FRELCE5MTY"]]],"2026-12-09","Electra"],
      ["FRX2","Electra alias","11 avenue Jean Jaurès, 78390 Bois-d'Arcy",48.79956,2.03901,"ELECTRA",1,[],[
      ["ac","IRVE · Type 2 22 kW","AC",22,1,[],["FRELCEOTHER"]]],"2026-03-04","Electra"]]
    access={"FRX1":"conditional","FRX2":"conditional"}; dynamic={"enServicePdcIds":["FRELCE99GL","FRELCE5MTY"],"records":[]}
    def offer(sid):return {"id":"old:"+sid,"provider":"Electra","kind":"direct","stationIds":[sid],
         "metadata":{"publicLocationId":"own","panStationId":sid,"collectedAt":"2026-10-20"}}
    prior={"offers":[offer("FRX1"),offer("FRX2")],"directOffers":[offer("FRX1"),offer("FRX2")],"stats":{}}
    return raw,old,rows,access,dynamic,prior

class ElectraDirect(unittest.TestCase):
    def test_reversible_legacy_utf8_city_repair(self):
        self.assertTrue(historical_city_matches('BÃ©ziers','Béziers'))
        self.assertFalse(historical_city_matches('BÃ©ziers','Paris'))
    def test_exact_schedule_and_fee_retention(self):
        p,fee=tariff_grid(grid())
        self.assertEqual(p["priceSelectionBasis"],"session_start_local_time")
        self.assertEqual(p["componentGroups"][0]["rules"][1]["end"],"24:00")
        self.assertEqual(fee,[[0,300,0],[300,12300,30]])
    def test_closed_on_overlap_missing_extra_fee_and_wrap(self):
        for mutation in (lambda t:t["elements"].append(t["elements"][1]),
                         lambda t:t["elements"].pop(1),
                         lambda t:t["elements"][0]["priceComponents"].append({"type":"TIME","price":3}),
                         lambda t:t["elements"][1]["restrictions"].update(endTime="04:00")):
            t=grid();mutation(t)
            with self.assertRaises(ValueError):tariff_grid(t)
    def test_exact_dc_scope_preserves_old_ac_and_outage(self):
        raw,old,rows,access,dyn,prior=fixtures()
        sel,counts=select_scopes(raw,old,rows,access,dyn)
        self.assertEqual(counts["exact_active_dc"],1)
        self.assertEqual(sel[0]["pdcs"],["FRELCE99GL"])
        candidate,applied=compile_overlay(prior,sel,rows,{"archiveSha256":"a"*64,"generatedAt":"2026-12-23"})
        self.assertEqual(len(applied),1)
        new=[o for o in candidate["offers"] if o["metadata"].get("electraDirectCongestionUnverified")][0]
        self.assertEqual(new["evseIds"],["FRELCE99GL"])
        self.assertEqual(new["connectorKinds"],["DC"])
        self.assertEqual(new["metadata"]["rawCongestionBandsEURPerHour"],[[0,300,0],[300,12300,30]])
        assert not new["metadata"].get("incompletePricingReason")
        historical=[o for o in candidate["offers"] if o["id"]=="old:FRX1"][0]
        self.assertEqual(historical["evseIds"],["FRELCE5MTY"])
        self.assertEqual(historical["metadata"]["collectedAt"],"2026-10-20")
        self.assertEqual(next(o for o in candidate["offers"] if o["id"]=="old:FRX2"),prior["offers"][1])
        self.assertNotIn("evseIds",prior["offers"][0])
    def test_scope_holds(self):
        for mutation in (lambda r,o,s,a,d:r["locations"][0].update(operator={"name":"Allego"}),
                         lambda r,o,s,a,d:r["locations"][0]["chargeTariffs"].append(grid()),
                         lambda r,o,s,a,d:d["records"].append({"id_pdc_itinerance":"FRELCE99GL","etat_pdc":"hors_service"}),
                         lambda r,o,s,a,d:r["locations"][0].update(address="Rue différente"),
                         lambda r,o,s,a,d:s[0][8][0][6].append("FRELCE99GL"),
                         lambda r,o,s,a,d:a.update(FRX1="private"),
                         lambda r,o,s,a,d:d.update(enServicePdcIds=[])):
            raw,old,rows,acc,dyn,_=fixtures();mutation(raw,old,rows,acc,dyn)
            sel,_=select_scopes(raw,old,rows,acc,dyn)
            self.assertEqual(sel,[])
if __name__=="__main__":unittest.main()
