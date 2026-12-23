import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_fr_official_scope import contract
class Evidence(unittest.TestCase):
 def test_generic_not_tariff(self):
  p={"schemaVersion":"1.0.0","dataset":"etotem-official-france","operator":"e-Totem","country":"FR","publicationStatus":"candidate_validated_source","sourceEvidence":{"sources":[{"key":str(i),"httpStatus":200} for i in range(5)],"relevantTariffFingerprintSha256":"a"*64},"classification":{"singleGuaranteedNationalCpoDirectTariff":False,"stationOrNetworkLevelLookupRequiredForExactCpoDirect":True},"operatorDirect":{"nationalLibertyOffer":{"exactCurrentNationwideEurPerKwh":None}},"mobilityProviderLayer":{"classification":"eTotem_eMSP_and_partner_network_access"}}
  r=contract(p,"FR:etotem_official");self.assertFalse(r["tariffDateRenewed"]); self.assertEqual(r["pricesUpdated"],0)
  p["operatorDirect"]["nationalLibertyOffer"]["exactCurrentNationwideEurPerKwh"]=.3
  with self.assertRaises(ValueError):contract(p,"FR:etotem_official")
