import json,sys,unittest,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_belib_tariff_grid import project,verify_grid
def grid():
 rows={}
 for r in ("visitor","nonResident","day","night2000To2300","night2300To0800"):
  cells={}
  for cls in ("moto","flex","boost","boostPlus"):
   if cls in ("moto","flex"):
    cells[cls]={"eurPerKwh":.35,**({"connectedTimeComponentEur":0} if r.startswith("night") else {"eurPer15MinConnected":.58 if r=="visitor" else .37})}
   elif cls=="boost": cells[cls]={"eurPer15MinConnected":2.3 if r=="visitor" else 2}
   else:cells[cls]={"eurPerMinuteConnected":.42 if r=="visitor" else .38}
  rows[r]=cells
 return {"effectiveFrom":"2026-12-07","rows":rows,"longConnection":{"thresholdHours":14,"eurPerHourAfterThreshold":10,"basis":"connection_time","scope":"published Belib tariff sheet; not further narrowed on sheet"}}
def proof():
 return {"charging":grid(),"booking":{"effectiveFrom":"2025-06-02","blocksMinutes":15,"motoEur":1,"flexEur":1,"boostEur":1,"boostPlusEur":1},"sourceRetrievedAt":"2026-12-23T12:00:00Z",
    "pdfs":{"charging":{"pdfSha256":"a"*64},"booking":{"pdfSha256":"b"*64}},"runId":1,"artifactId":2,"archiveSha256":"c"*64}
def doc():
 offer={"id":"belib-visitor-flex:sample","selectionId":"belib-visitor-flex","provider":"Belib direct","countries":["FR"],"currency":"EUR","verifiedScope":"exact_evse","directOperatorOnly":False,
 "stationIds":[],"evseIds":["FRV75E0001"],"connectorKinds":["AC"],"metadata":{"chargerClass":"flex","publishedPowerKw":7,"network":"Belib","connectionBillingExact":True,"timeZone":"Europe/Paris"},
 "pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","pricePerKwh":.33,"connectedTimeBlockMinutes":15,"connectedTimeBlockEur":.57,"connectedTimeBlockRounding":"started_block"}],
     "longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10,"basis":"connection_time"}}}
 return {"country":"FR","directOffers":[offer],"subscriptionOffers":[]}
class Grid(unittest.TestCase):
 def test_grid_reads_dynamically_exact_scope(self):
  before=doc();new,counts=project(before,proof())
  self.assertEqual(new["directOffers"][0]["pricing"]["rules"][0]["pricePerKwh"],.35)
  self.assertEqual(new["directOffers"][0]["pricing"]["rules"][0]["connectedTimeBlockEur"],.58)
  self.assertEqual(new["directOffers"][0]["evseIds"],before["directOffers"][0]["evseIds"])
  self.assertEqual(counts["changedOffers"],1)
 def test_invalid_tariff_component_or_target_rejected(self):
  p=proof();del p["charging"]["rows"]["visitor"]["flex"]["eurPerKwh"]
  with self.assertRaises(ValueError):project(doc(),p)
  x=doc();x["directOffers"][0]["evseIds"]=["OTHER"]
  with self.assertRaises(ValueError):project(x,proof())

class Recurring(unittest.TestCase):
 def test_held_or_mismatched_future_pdf_never_imported(self):
  from stage_belib_native import scheduled_pdf_payload
  with self.assertRaises(ValueError):scheduled_pdf_payload({"schemaVersion":1,"status":"held"}, {})
