import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_driveco_public_offers import parking_fee

row = lambda price, duration=0, grace=900, interval=1: {"duration": duration, "interval": interval, "price": price, "gracePeriodBeforeOSF": grace}
END = row(0, 15, 0)


class ParkingFee(unittest.TestCase):
    def test_only_the_confirmed_shapes_are_read(self):
        for matrix, price in (([row(.2)], .2), ([row(.2), END], .2), ([row(.3)], .3)):
            self.assertEqual(parking_fee(matrix), {"graceMinutes": 15, "eurPerMinute": price})
        for matrix in ([], [row(.1), END], [row(.3), END], [row(.2, grace=0)], [row(.2, interval=15)], [row(.2), row(.1, 15, 0)], [row(.2), END, END]):
            self.assertIsNone(parking_fee(matrix), matrix)


if __name__ == "__main__":
    unittest.main()
