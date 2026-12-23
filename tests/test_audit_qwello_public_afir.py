import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_qwello_public_afir import qualify
from copy import deepcopy
def m(v,p):return {"significand":v,"power":p}
row={"id":["FRQWCE4HG5P11","FRQWCE4HG5P12"],"city":"Amanlis","location":"Pl. Centrale","country":"FRA","currency":"EUR","tariff":{"version":"V2","gracePeriodMinutes":0,"chunks":[{"title":"Rate 1","costPerMinute":m(2,-2),"costPerKwh":m(3,-1),"time":{"start":420,"end":1260}},{"title":"Rate 2","costPerMinute":m(2,-2),"costPerKwh":m(3,-1),"time":{"start":1260,"end":420},"maxCostTime":m(36,-1)}]}}
st=["FRQWCP1484944320957271647","Qwello France SAS/a73ba551-5901-49f9-87f9-e5384b07efaa","Pl. Centrale, Amanlis 35150 France",48.00574,-1.47618,"QWELLO GMBH | FR*QWC",2,[],[["irve-0-ac-22","IRVE · Type 2 22 kW","AC",22.0,2,[],["FRQWCE4HG5P11","FRQWCE4HG5P12"]]],"2026-11-13","Qwello"]
sm={"siteAccess":{st[0]:"open"}}
d={"enServicePdcIds":["FRQWCE4HG5P12"],"records":[{"id_pdc_itinerance":"FRQWCE4HG5P11","etat_pdc":"hors_service"}]}
import unittest
class ExactScope(unittest.TestCase):
 def test_positive_and_outage_negative(self):
  r=qualify([row],sm,[st],d);self.assertEqual(r["decisions"],{"national_activity_unproved":1,"exact_scope_candidate":1});self.assertEqual(r["exactCandidates"][0]["sourceEvseId"],"FRQWCE4HG5P12");self.assertFalse(r["exactCandidates"][0]["publicationEligible"])
 def test_address_mismatch(self):
  x=deepcopy(row);x["location"]="different address";self.assertEqual(qualify([x],sm,[st],d)["decisions"],{"operator_or_address_unproved":2})
 def test_unrecognized_fee(self):
  x=deepcopy(row);x["tariff"]["chunks"][1]["unknown"]=1;self.assertEqual(qualify([x],sm,[st],d)["decisions"]["unrepresented_or_incomplete_pricing"],1)
 def test_ambiguous_id(self):
  self.assertEqual(qualify([row],sm,[st,st],d)["decisions"],{"absent_or_ambiguous_national_id":2})
if __name__=="__main__":unittest.main()
