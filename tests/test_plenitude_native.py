import json,sys,unittest,copy,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_plenitude_native import census,compile_grid,IDS,OPERATOR,old_rows,PATH,RENEWALS,REGISTRY,RID,POLICY
from stage_verified_uk_pcpr import sha,encode
from retain_plenitude_latest import retain
def fixture():
    rows=[];csv=["nom_operateur,id_pdc_itinerance,id_station_itinerance,puissance_nominale,prise_type_2,prise_type_combo_ccs"]
    for i,kind,power,rawpower,access in [(1,"DC",50,50,"conditional"),(2,"DC",150,150,"open"),(3,"DC",75,75,"open"),(4,"DC",1.2,1200,"open"),(5,"AC",38,38,"open"),(6,"AC",22,22,"conditional"),(7,"DC",50,50,"restricted")]:
        pdc=f"FRPLNE{i}";sid=f"FRPLNP{i}"; row=[sid,"site","addr",45,2,OPERATOR,1,[],[["group","IRVE · "+("CCS" if kind=="DC" else "Type 2"),kind,power,1,[],[pdc]]]]
        rows.append(row);csv.append(f"{OPERATOR},{pdc},{sid},{rawpower},{'true' if kind=='AC' else 'false'},{'true' if kind=='DC' else 'false'}")
    return rows,("\n".join(csv)+"\n").encode(),{f"FRPLNP{i}":a for i,a in enumerate(["conditional","open","open","open","open","conditional","restricted"],1)}
class Tests(unittest.TestCase):
    def test_exact_profiles_and_raw_mismatch(self):
        proof,m=census(*fixture())
        self.assertEqual(proof["qualified"],{"DC_under75":1,"DC_over75":1,"AC":1})
        self.assertEqual(proof["held"],{"DC_boundary75":1,"raw_compact_power_mismatch":1,"AC_outside_published_class":1,"access_unresolved":1})
        self.assertEqual(proof["accessConditions"],{"conditional":2,"open":1})
        self.assertEqual(m["AC"],["FRPLNE6"])
    def test_compile_scope_preserves_unrelated(self):
        old={"directOffers":[{"id":i,"provider":"Plenitude direct","countries":["FR"],"currency":"EUR"} for i in IDS]+[{"id":"other","value":33}],"subscriptionOffers":[{"id":"untouched"}]}
        grid={"graceMinutes":60,"energy":[.45,.55,.55],"postChargeRates":[.12,.2,.3],"acExemptLocalWindows":[{"start":"23:00","end":"07:00"}]}
        out=compile_grid(old,grid,{"artifactId":1},{"DC_under75":["FRPLNE1"],"DC_over75":["FRPLNE2"]})
        self.assertEqual(len(out["directOffers"]),3);self.assertEqual(out["directOffers"][0],{"id":"other","value":33})
        self.assertEqual(out["subscriptionOffers"],old["subscriptionOffers"])
        self.assertEqual(out["directOffers"][1]["pricing"]["postChargeFee"],{"graceMinutes":60,"eurPerMinute":.2})
        self.assertEqual(out["directOffers"][1]["evseIds"],["FRPLNE1"])
        self.assertEqual(out["directOffers"][1]["networkAliases"],[])
        self.assertTrue(out["directOffers"][1]["directOperatorOnly"])
    def test_retention_selective(self):
        oldbase={"directOffers":[{"id":i,"provider":"Plenitude direct","countries":["FR"],"currency":"EUR"} for i in IDS]+[{"id":"other","value":33}],"subscriptionOffers":[{"id":"old"}]}
        grid={"graceMinutes":60,"energy":[.45,.55,.55],"postChargeRates":[.12,.2,.3],"acExemptLocalWindows":[{"start":"23:00","end":"07:00"}]}
        old=compile_grid(oldbase,grid,{"artifactId":1},{"DC_under75":["FRPLNE1"],"DC_over75":["FRPLNE2"]})
        prior={"policy":POLICY,"rulesSha256":sha(encode(old_rows(old)))}
        reg={"sources":[{"id":RID,"countries":["FR"],"adapter":"direct-offer-json","active":True,"path":PATH.removeprefix("runtime/")}]}
        fresh=copy.deepcopy(oldbase);fresh["directOffers"][-1]["value"]=66;fresh["subscriptionOffers"]=[{"id":"new"}]
        oldfiles={PATH:encode(old),REGISTRY:encode(reg),RENEWALS:encode({"sources":[{"id":RID,"operatorReceipts":{"plenitude":prior}},{"id":"other","new":False}]})}
        newfiles={PATH:encode(fresh),REGISTRY:encode(reg),RENEWALS:encode({"sources":[{"id":RID},{"id":"other","new":True}]})}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for p,b in newfiles.items():
                target=root/p;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b)
            changes=retain(root,{p:sha(b) for p,b in oldfiles.items()},{p:sha(b) for p,b in newfiles.items()},oldfiles.__getitem__)
            self.assertEqual(set(changes),{PATH,RENEWALS})
            got=json.loads((root/PATH).read_bytes());self.assertEqual(got["directOffers"][0],{"id":"other","value":66})
            self.assertEqual(got["subscriptionOffers"],[{"id":"new"}])
            self.assertEqual(old_rows(got),old_rows(old))
            ledger=json.loads((root/RENEWALS).read_bytes());self.assertEqual(ledger["sources"][1],{"id":"other","new":True})
if __name__=="__main__":unittest.main()
