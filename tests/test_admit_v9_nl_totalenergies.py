import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from admit_v9_nl_totalenergies import POLICIES,project


class DutchScopeTests(unittest.TestCase):
    def setUp(self):
        self.master={"source":{"id":"NL:dotnl_static"},"countries":[{"code":"NL"}],
            "cpos":[{"id":"operator","country":"NL","sourceOperatorId":"GFX"}],
            "stations":[{"id":"station","country":"NL","cpoId":"operator","sourceStationId":"s"}],
            "evses":[{"id":"evse","country":"NL","stationId":"station","sourceEvseId":"NL*X*E1","officialEvseId":"NL*X*E1","cpoId":"operator"}],
            "connectors":[{"id":"plug","evseId":"evse","sourceConnectorId":"1","officialConnectorId":"1","rawSourceFields":{}}],
            "offers":[]}
        self.proof={"country":"NL","dataset":"test","generatedAt":"2026-10-19T00:00:00Z","partyId":"GFX",
            "policy":dict.fromkeys(POLICIES,True),"matches":[{"evseId":"NL*X*E1","connectorId":"1","tariffKey":"t","match":"exact_evse_and_connector","sourceLocationId":"loc","sourceProductKey":"product"}],
            "tariffs":{"t":{"tariffKey":"t","countryCode":"NL","partyId":"GFX","sourceKind":"official_cpo_payg_portal","sourceMetadata":dict.fromkeys(("cpoOnly","emspExcluded","roamingExcluded","fixedPriceOnly","priceTtc"),True)}}}

    def test_isolate_absent_ambiguous_mismatch_and_existing_national_rate(self):
        for reason in ("national_identity_missing","national_identity_ambiguous","national_operator_mismatch","national_tariff_preserved"):
            with self.subTest(reason=reason):
                master=copy.deepcopy(self.master)
                if reason=="national_identity_missing":master["connectors"]=[]
                elif reason=="national_identity_ambiguous":
                    master["connectors"].append(dict(master["connectors"][0],id="second"))
                elif reason=="national_operator_mismatch":master["cpos"][0]["sourceOperatorId"]="OTHER"
                else:master["connectors"][0]["rawSourceFields"]["tariffKeys"]=["national"]
                doc,rejected=project(master,self.proof,"a"*64,"b"*64)
                self.assertEqual(doc["offers"],[])
                self.assertEqual(rejected[0]["reason"],reason)

    def test_duplicate_supplier_scope_fails_closed(self):
        self.proof["matches"]*=2
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            project(self.master,self.proof,"a"*64,"b"*64)
