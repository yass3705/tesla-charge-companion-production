import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from offer_groups import MOST, grouped, single


def offer(name, evse, price=.5, **more):
    return {"id": name, "provider": "P", "evseIds": [evse] if isinstance(evse, str) else evse, "pricing": {"pricePerKwh": price}, "metadata": {}, **more}


class Groups(unittest.TestCase):
    def test_points_at_one_tariff_share_an_offer_and_come_back_unchanged(self):
        rows = [offer(f"it:direct:IT*A*E{i}", f"IT*A*E{i}") for i in range(3)] + [offer("it:direct:IT*A*E9", "IT*A*E9", .6), offer("ch:CH-B-E1:direct", "CH*B*E1"), offer("ch:CH-B-E2:direct", "CH*B*E2"),
                offer("ch:reg:CHCEX", "CH*C*Ex"), offer("ch:reg:CHCEY", "CH*C*Ey"), offer("shared", ["A", "B"]), offer("fixed-name", "C"), {k: v for k, v in offer("network", []).items()}]
        doc = {"country": "IT", "directOffers": rows, "subscriptionOffers": [offer("sub:IT*A*E1", "IT*A*E1", monthlyFeeEur=5)]}
        served = grouped(doc)
        self.assertEqual(sorted(len(o["evseIds"]) for o in served["directOffers"]), [0, 1, 1, 2, 2, 2, 3])
        order = lambda d: {p: sorted(d[p], key=lambda o: o["id"]) for p in ("directOffers", "subscriptionOffers")}
        self.assertEqual(order(single(served)), order(doc))
        self.assertEqual(grouped(single(served)), served)
        # An offer changed for one point leaves its group, and only that one.
        back = single(served)
        next(o for o in back["directOffers"] if o["evseIds"] == ["IT*A*E1"])["pricing"]["pricePerKwh"] = .7
        self.assertEqual({o["pricing"]["pricePerKwh"]: o["evseIds"] for o in grouped(back)["directOffers"] if "it:direct" in o["id"]}, {.5: ["IT*A*E0", "IT*A*E2"], .6: ["IT*A*E9"], .7: ["IT*A*E1"]})

    def test_lists_stay_short(self):
        served = grouped({"directOffers": [offer(f"d:E{i}", f"E{i}") for i in range(2 * MOST + 1)]})["directOffers"]
        self.assertEqual([len(o["evseIds"]) for o in served], [MOST, MOST, 1])
        self.assertEqual(len({o["id"] for o in served}), 3)


if __name__ == "__main__":
    unittest.main()
