import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from electroverse_grids import Unread, read

TODAY = "2026-12-25"
TEXT = {"ConsumptionRate": "Consumption rate: €{} kWh", "ConnectionFee": "Connection fee: €{}", "TimeRate": "Time rate: €{}/min", "ParkingTimeRate": "Time rate: €{}/min"}
SHORT = {"energy": "ConsumptionRate", "fixed": "ConnectionFee", "charge": "TimeRate", "park": "ParkingTimeRate"}


def parts(**given):
    return [{"__typename": SHORT[k], "formattedValue": TEXT[SHORT[k]].format(v)} for k, v in given.items()]


def element(hours=None, stay=None, dates=None, days=None, kind="WEEKDAY_BASED", **given):
    types = [t for t, v in (("TIME_BASED", hours), ("DURATION_BASED", stay), ("DATE_BASED", dates), (kind, days)) if v]
    return {"restrictionTypes": types, "timeRestrictions": hours and {"startTime": hours[0], "endTime": hours[1]},
            "durationRestrictions": stay and {"minDurationSeconds": stay[0], "maxDurationSeconds": stay[1]},
            "dateRestrictions": dates and {"startDate": dates[0], "endDate": dates[1]}, "weekdayRestrictions": days and {"daysOfWeek": days}, "priceComponents": parts(**given)}


def grid(*restrictions, **general):
    now = {**dict.fromkeys(SHORT, "0.00"), **general}
    return read({"components": parts(**now), "restrictions": list(restrictions)}, TODAY)["grid"]


class Lists(unittest.TestCase):
    def test_an_element_with_a_restriction_replaces_the_general_one_whole(self):
        # Izivia: 2 euros at night, 6 cents a minute by day and then no fixed fee.
        rows = grid(element(("08:00:00", "20:00:00"), energy="0.38", charge="0.06"), element(energy="0.38", fixed="2.00"), energy="0.38", fixed="2.00")
        first = lambda kind: next(r for r in rows if r[0] == kind and r[2] == 480)
        self.assertEqual((first(1)[1], first(2)[1]), (0, 3.6))
        self.assertIn([1, 2, 0, 1440, 0], rows)

    def test_an_element_for_a_long_stay_counts_from_its_limit(self):
        rows = grid(element(("08:00:00", "20:00:00"), (0, 3600), charge="0.06"), element(("08:00:00", "20:00:00"), (3600, None), charge="0.12"), element(charge="0.03"), charge="0.03")
        self.assertEqual([r[1] for r in rows if r[0] == 2], [3.6, 7.2, 1.8])
        self.assertIn([2, 7.2, 480, 1200, 3600], rows)

    def test_a_late_element_with_fees_only_keeps_the_energy_price(self):
        rows = grid(element(stay=(7200, None), charge="0.10", park="0.10"), element(energy="0.40"), energy="0.40")
        self.assertEqual([r for r in rows if r[0] == 0], [[0, .4, 0, 1440, 0]])

    def test_periods_and_weekdays(self):
        over, now = element(dates=("2026-01-01", "2026-12-25"), energy="0.10"), element(dates=("2026-12-25", "2027-01-01"), energy="0.50")
        self.assertEqual(grid(over, now, energy="0.50"), [[0, .5, 0, 1440, 0]])
        rows = grid(element(days=["SATURDAY", "SUNDAY"], kind="WEEKEND_BASED", energy="0.30"), element(energy="0.40"), energy="0.40")
        self.assertEqual(rows[0], [0, .3, 0, 1440, 0, None, [0, 6]])

    def test_what_is_not_understood_has_no_price(self):
        strange = element(energy="0.40")
        strange["priceComponents"][0]["formattedValue"] = "Consumption rate: from €0.40 kWh"
        unknown = {**element(energy="0.40"), "powerRestrictions": {"minKw": 50}}
        for broken in (strange, unknown, element(charge="0.00")):
            with self.assertRaises(Unread):
                grid(broken, energy="0.40")


if __name__ == "__main__":
    unittest.main()
