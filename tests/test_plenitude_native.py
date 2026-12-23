import json,sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_plenitude_native import census,compile_grid,IDS,OPERATOR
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
if __name__=="__main__":unittest.main()
