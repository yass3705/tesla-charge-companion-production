import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from check_v9_operator_parity import validate_uk_offer_terms


class CommercialParityTests(unittest.TestCase):
    def test_change_in_timestamp_only(self):
        old = {"id":"a", "scope":{"connector":"one"}, "rawOffer":{"last_updated":"earlier","fee":3}}
        fresh = copy.deepcopy(old)
        fresh["rawOffer"]["last_updated"] = "later"
        validate_uk_offer_terms([old],[fresh])
        fresh["rawOffer"]["fee"] = None
        with self.assertRaises(ValueError):
            validate_uk_offer_terms([old],[fresh])
        fresh["rawOffer"]["fee"] = 3
        fresh["scope"]["connector"] = "two"
        with self.assertRaises(ValueError):
            validate_uk_offer_terms([old],[fresh])
