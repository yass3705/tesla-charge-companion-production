import unittest
from scripts.audit_electra_france_residuals import audit, grid, pdc


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.offer = {"id":"source","country":"FR","evses":[{"evseId":"FR*BMP*E123"}],
                      "chargeTariffs":[{"currency":"EUR","elements":[{"restrictions":None,
                      "priceComponents":[{"type":"ENERGY","price":0.32}]}]}]}
        self.residual = {"reason":"no_national_evse","electraLocationId":"source","evses":self.offer["evses"]}
        self.irve = ["one",None,None,None,None,None,None,None,[[None,None,None,None,None,None,["FRBMPE123"]]]]

    def test_candidate_not_offer(self):
        r = audit([self.irve],[self.offer],[self.residual])
        self.assertFalse(r["publicationAllowed"])
        self.assertEqual(len(r["candidates"]),1)
        self.assertNotIn("price",r["candidates"][0])

    def test_ambiguity_fails_closed(self):
        self.assertEqual(audit([self.irve, ["two", *self.irve[1:]]],[self.offer],[self.residual])["candidates"],[])
        self.assertEqual(audit([self.irve],[self.offer,self.offer],[self.residual])["candidates"],[])
        self.assertEqual(audit([self.irve],[self.offer, dict(self.offer,id="other")],[self.residual])["candidates"],[])

    def test_invalid_tariffs_and_id(self):
        self.assertEqual(pdc("FR/BMP/E123"),"")
        band=self.offer["chargeTariffs"][0]["elements"][0]
        band["restrictions"]={"start_time":"20:00"}
        self.assertFalse(grid(self.offer))
        band["restrictions"]=None
        band["priceComponents"][0]["price"]=0
        self.assertFalse(grid(self.offer))
        band["priceComponents"][0]["price"]=True
        self.assertFalse(grid(self.offer))


if __name__ == "__main__":
    unittest.main()
