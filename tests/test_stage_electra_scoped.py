import copy,gzip,json,tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import stage_electra_scoped as m
def fixture(root):
    root.mkdir(exist_ok=True)
    (root/m.PREFIX).mkdir(parents=True)
    (root/m.STATIC).parent.mkdir(parents=True)
    f={}
    tariff={"chargeTariffId":"t","currency":"EUR","currentPricePerKwh":.54,"elements":[{"restrictions":None,"priceComponents":[{"type":"ENERGY","price":.54}]}]}
    members=[{"pdc":k,"irveStation":"s","irveName":"n","irveAddress":"a","irveOperator":"OP","irveCoordinates":[46.,5.],"sourceEvseId":k,"connector":"combo-ccs-eu","powerKw":600,"status":"missing","confirmedNonActive":False,"irveActive":True,"availabilityNotPublished":True} for k in ("FRAE1","FRAE2")]
    receipt={"scope":m.SCOPE,"schemaVersion":1,"sourceArtifactId":17670985073,"sourceRunId":51341324432,"sourceGzipSha256":"b92e3ebf606623bd2d0655ba9354811fe856c92ce1edd81369c5502b449a084b","sourceGeneratedAt":"2026-12-23T13:55:55Z","locationId":"l","stationId":"s","memberProofs":members,"eligibleMembers":["FRAE1","FRAE2"],"groupCount":2,"connector":"combo-ccs-eu","powerKw":600,"tariffId":"t","tariff":tariff,"sourceCoordinates":[46.,5.],"operator":"OP","cpo":"OP"}
    rows=[["s","n","a",46.,5.,"OP",None,None,[[None,"IRVE · CCS 600 kW","DC",600,None,None,["FRAE1","FRAE2"]]],{"enServicePdcIds":["FRAE1","FRAE2"]}]]
    m.write(root,f,m.STATIC,rows)
    tile="t_92_10.json.gz"
    b=m.write(root,f,m.PREFIX+tile,{"schemaVersion":1,"country":"FR","emspOffers":[]})
    idx={"country":"FR","schemaVersion":1,"tileSizeDegrees":0.5,"stats":{},"tiles":[{"file":tile,"count":0,"bytes":len(b),"sha256":m.sha(b)}]}
    m.write(root,f,m.INDEX,idx)
    m.write(root,f,m.REVIEW,{"platforms":{"electra":{"manifestSha256":f[m.INDEX],"evaluatedOffers":0,"transitions":{"same_station":0},"review":[]},"electroverse":{"unchanged":True}}})
    return {"files":f,"engine":"e"},receipt
class Tests(unittest.TestCase):
    def test_exact_and_retain(self):
        with tempfile.TemporaryDirectory() as t:
            oldroot=Path(t)/"old";newroot=Path(t)/"new";old,r=fixture(oldroot);new,_=fixture(newroot)
            oldbase=copy.deepcopy(old)
            result=m.apply(oldroot,old,[r]);self.assertEqual(result["added"],2);self.assertEqual(set(result["paths"]),{m.INDEX,m.REVIEW,m.PREFIX+"t_92_10.json.gz"})
            self.assertEqual(m.apply(oldroot,old,[r])["added"],0)
            p=m.preserve(oldroot,newroot,old,new);self.assertEqual(p["added"],2)
            review=m.read(newroot,new["files"],m.REVIEW);self.assertTrue(review["platforms"]["electroverse"]["unchanged"])
            self.assertEqual(oldbase["files"][m.STATIC],new["files"][m.STATIC])
    def test_reject_ambiguous_changed_or_nonactive(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/"x";o,r=fixture(root)
            for transform in (lambda x:x["memberProofs"][0].update(powerKw=400),lambda x:x["memberProofs"][0].update(confirmedNonActive=True),lambda x:x["tariff"]["elements"][0]["priceComponents"].append({"type":"PARKING_TIME","price":15}),lambda x:x.update(groupCount=3),lambda x:x["eligibleMembers"].append("FAKE")):
                c=copy.deepcopy(r);transform(c)
                with self.assertRaises((ValueError,KeyError)):m.apply(root,o,[c])
            self.assertEqual(m.read(root,o["files"],m.INDEX)["tiles"][0]["count"],0)
    def test_prefix_alias_proves_group_without_physical_mapping(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/"a";oldroot=Path(t)/"b";outer,_=fixture(root);other,_=fixture(oldroot)
            ids=["FRZUNEFR0001ER01","FRZUNEFR0001ER02"]
            for b,o in ((root,outer),(oldroot,other)):
                rows=m.read(b,o["files"],m.STATIC);rows[0][5]="ZUNDER";rows[0][8][0][3]=400;rows[0][8][0][6]=ids;rows[0][9]["enServicePdcIds"]=ids;m.write(b,o["files"],m.STATIC,rows)
            r={"scope":m.ALIAS_SCOPE,"sourceArtifactId":17670985073,"sourceRunId":51341324432,"sourceGzipSha256":"b92e3ebf606623bd2d0655ba9354811fe856c92ce1edd81369c5502b449a084b","sourceGeneratedAt":"2026-12-23T13:55:55Z","physicalCorrespondenceInferred":False,"availabilityInferred":False,"codeEvidenceClass":"country_prefix_only_exact_full_set_not_physical_claim","sourceOperator":"Zunder","irveOperator":"ZUNDER","operator":"Zunder","cpo":"Zunder","locationId":"z","stationId":"s","sourceCoordinates":[46.,5.],"irveCoordinates":[46.,5.],"irveName":"n","irveAddress":"a","distanceM":0.0,"sourceGroupCount":2,"connector":"combo-ccs-eu","powerKw":400,"tariff":{"chargeTariffId":"z","currency":"EUR","currentPricePerKwh":.70,"elements":[{"restrictions":None,"priceComponents":[{"type":"ENERGY","price":.70}]}]},"countryPrefixNormalizedSet":ids,"sourceUnits":[{"id":"u1","evseId":"ES*ZUN*EFR0001ER01","physicalReference":"000101"},{"id":"u2","evseId":"ES*ZUN*EFR0001ER02","physicalReference":"000102"}],"eligibleMembers":ids,"memberProofs":[{"pdc":k,"irveRawCode":k,"status":"missing","connector":"combo-ccs-eu","powerKw":400,"irveActive":True,"availabilityNotPublished":True} for k in ids]}
            bad=copy.deepcopy(r);bad["sourceUnits"][0]["evseId"]="ES*ZUN*EFR0001ER03"
            with self.assertRaises(ValueError):m.apply(root,outer,[bad])
            self.assertEqual(m.apply(root,outer,[r])["added"],2)
            _,ts=m.tiles(root,outer["files"]);offers=ts["t_92_10.json.gz"]["emspOffers"]
            self.assertTrue(all(o["metadata"]["physicalCorrespondenceInferred"] is False and "sourceEvseId" not in o["metadata"] and "sourceStatus" not in o["metadata"] for o in offers))
            self.assertEqual(m.preserve(root,oldroot,outer,other)["added"],2)
    def test_retention_holds_changed_identity(self):
        with tempfile.TemporaryDirectory() as t:
            oldroot=Path(t)/"old";newroot=Path(t)/"new";old,r=fixture(oldroot);new,_=fixture(newroot)
            m.apply(oldroot,old,[r]);rows=m.read(newroot,new["files"],m.STATIC);rows[0][8][0][3]=200;m.write(newroot,new["files"],m.STATIC,rows)
            p=m.preserve(oldroot,newroot,old,new);self.assertEqual(p["added"],0);self.assertEqual(len(p["held"]),1)
if __name__=="__main__":unittest.main()
