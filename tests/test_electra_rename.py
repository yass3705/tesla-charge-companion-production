import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import requalify_electra_rename as r
import stage_electra_scoped as m

def fixture():
    ids=sorted(r.TARGET); old_name="Atlante - Previous venue";new_name="Atlante - Current venue"
    refs={k:"FR*ATL*E"+k[len("FRATLE"):-1]+"*"+k[-1] for k in ids}
    coords=[47.1,-1.4];tariff={"currency":"EUR","chargeTariffId":"t","currentPricePerKwh":.61,
       "elements":[{"restrictions":None,"priceComponents":[{"type":"ENERGY","price":.61}]}]}
    members=[{"pdc":k,"irveStation":r.SID,"irveName":old_name,"irveAddress":"Rue Example",
              "irveCoordinates":coords,"irveOperator":"ATLANTE FRANCE","connector":"combo-ccs-eu",
              "powerKw":600,"sourceEvseId":refs[k],"status":"missing","confirmedNonActive":False,
              "irveActive":True,"availabilityNotPublished":True} for k in ids]
    receipt={"scope":m.SCOPE,"schemaVersion":1,"locationId":r.LOC,"stationId":r.SID,"groupCount":4,
             "connector":"combo-ccs-eu","powerKw":600,"memberProofs":members,"eligibleMembers":ids,
             "sourceArtifactId":17670985073,"sourceRunId":51341324432,
             "sourceGzipSha256":"b92e3ebf606623bd2d0655ba9354811fe856c92ce1edd81369c5502b449a084b",
             "sourceName":"Current venue","sourceCoordinates":coords,"address":"Rue Example",
             "tariff":tariff,"tariffId":"t"}
    rows={k:{"nom_enseigne":old_name,"nom_station":old_name,"id_station_itinerance":r.SID,
              "condition_acces":"Accès libre","nom_operateur":"Atlante France","prise_type_combo_ccs":"true",
              "puissance_nominale":"600.0","coordonneesXY":"[47.1,-1.4]","date_maj":"2026-12-01",
              "id_station_local":"","adresse_station":"Rue Example","tarification":"old"} for k in ids}
    after=copy.deepcopy(rows)
    for x in after.values(): x.update(nom_enseigne=new_name,nom_station=new_name,date_maj="2026-12-24")
    old_static=[[r.SID,old_name,"Rue Example",*coords,"ATLANTE FRANCE",4,[],[["dc","CCS 600 kW","DC",600,4,[],ids]],"2026-12-01"]]
    new_static=copy.deepcopy(old_static);new_static[0][1]=new_name
    dynamic={"enServicePdcIds":ids,"records":[]}
    source={"id":r.LOC,"name":"Current venue","country":"FR","cpo":{"name":"Atlante"},"operator":{"name":"Atlante France"},
            "address":"Rue Example","coordinates":{"latitude":coords[0],"longitude":coords[1]},
            "connectorTypes":["combo-ccs-eu"],"maxPower":600000,"chargeTariffs":[tariff],
            "evses":[{"id":k,"evseId":refs[k],"physicalReference":refs[k],"status":"AVAILABLE"} for k in ids]}
    return [receipt,rows,after,source,old_static,new_static,dynamic,copy.deepcopy(dynamic)]

class Tests(unittest.TestCase):
    def test_exact_rename_preserves_price_and_strict_group(self):
        args=fixture();out=r.requalify(*args);rate,ids=m.verified_group(out,*m.national(args[5]))
        self.assertEqual(rate,.61);self.assertEqual(set(ids),r.TARGET)
        self.assertEqual(out["tariff"],args[0]["tariff"])
        self.assertFalse(out["labelRequalification"]["geometryChanged"])
        self.assertFalse(out["labelRequalification"]["tariffDateRenewed"])
        with self.assertRaises(ValueError):m.verified_group(args[0],*m.national(args[5]))

    def test_raw_identity_and_source_restrictions_fail_closed(self):
        k=sorted(r.TARGET)[0]
        for field in ("adresse_station","coordonneesXY","id_station_local","nom_operateur","tarification"):
            args=fixture();args[2][k][field]="changed"
            with self.subTest(field=field),self.assertRaises(ValueError):r.requalify(*args)
        for field,value in (("name","Unverified future name"),("maxPower",500000),("connectorTypes",["type2"])):
            args=fixture();args[3][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):r.requalify(*args)
        args=fixture();args[3]["evses"][0]["physicalReference"]="wrong"
        with self.assertRaises(ValueError):r.requalify(*args)
        args=fixture();args[3]["evses"][0]["status"]="OUTOFORDER"
        with self.assertRaises(ValueError):r.requalify(*args)
        args=fixture();args[7]["records"].append({"id_pdc_itinerance":k,"etat_pdc":"hors_service"})
        with self.assertRaises(ValueError):r.requalify(*args)
        args=fixture();args[7]["enServicePdcIds"].remove(k)
        with self.assertRaises(ValueError):r.requalify(*args)

if __name__=="__main__":unittest.main()
