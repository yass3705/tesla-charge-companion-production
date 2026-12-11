import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from qualify_v9_france_lbb import left_join


class LBBCases(unittest.TestCase):
    def test_strict_scope_preserves_the_tariff_components(self):
        offer = {"id": "public", "labornebleueEvseIds": ["FR*SIP*E1"], "kind": "AC",
                 "powerKw": 11.04, "offerType": "operator_direct", "labornebleueOwnNetworkOnly": True,
                 "labornebleueVerified": True, "pricing": {"rules": [{"start": "20:00", "end": "08:00"}]}}
        station = {"stationId": "FRSIPP1", "sourceNetworkLabel": "La borne bleue", "sourceOperatorLabel": "Operator"}
        national = ["FRSIPP1", "", "", 48, 2, "Operator", 1, 0,
                    [["config", "", "AC", 11.0, 1, [], ["FRSIPE1"]]], "", "La borne bleue"]
        bad_power = {**offer, "id": "badpower", "powerKw": 22.0}
        bad_id = {**offer, "id": "badid", "labornebleueEvseIds": ["FRSIPE1", "FRSIPE2"]}
        good_subscription = {**offer, "id": "subscriber", "subscriptionId": "season"}
        candidate, held, total = left_join({"stations": [
            {**station, "configurations": [offer, bad_power, bad_id, good_subscription]},
            {**station, "stationId":"FRSIPP2", "configurations":[{**offer, "id":"other-station"}]},
        ]}, [national])
        self.assertEqual(candidate[0]["configurations"], [offer, good_subscription])
        self.assertEqual(held, {"power_or_current_changed": 1, "missing_or_ambiguous_evse": 1, "station_changed": 1})
        self.assertEqual(total, 5)
