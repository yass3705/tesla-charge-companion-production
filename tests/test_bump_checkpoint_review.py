import unittest
from stage_bump_checkpoint_review import precise_tariff
class TestTariff(unittest.TestCase):
 def base(self):
  return {"currency":"EUR","isTariffChangingInTime":False,"energyEurPerKwh":0.4599996,"minPriceEur":0.5,"timeEurPerHour":None,"flatFeeEur":None,"parkingText":None,"quickPriceType":"ENERGY","quickPriceEur":0.4599996,"long":"Consumption: 0,46 € Inc. VAT / kWh\n\nMinimum billing amount: 0,50 € Inc. VAT / session"}
 def test_display_matches_api(self):self.assertEqual(precise_tariff(self.base()),(.46,.5))
 def test_additional_terms(self):
  v=self.base();v["long"]+="\nExtra parking €0.10";self.assertIsNone(precise_tariff(v))
 def test_raw_mismatch(self):
  v=self.base();v["energyEurPerKwh"]=.5;self.assertIsNone(precise_tariff(v))
 def test_fee(self):
  v=self.base();v["flatFeeEur"]=.1;self.assertIsNone(precise_tariff(v))
if __name__=="__main__":unittest.main()
