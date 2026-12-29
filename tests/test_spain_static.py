import copy, gzip, json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import spain_static as s
from stage_v9_collection import sha


def place(ident, *codes, at=("40.4", "-3.7"), owner="EDP Charge - https://espana.edp.com/es", hours={"twentyfourseven": True}, power=50000, **more):
    return {"id": ident, "name": "Aparcamiento", "address": "Calle Mayor, 1,", "postal_code": "28013", "city": "Madrid", "cpo_name": "EDP CLIENTES SAU", "owner": owner, "last_updated": "2026-12-28T10:00:00Z",
            "coordinates": {"latitude": at[0], "longitude": at[1]}, "opening_times": hours,
            "evses": [{"evse_id": c, "connectors": [{"standard": "IEC_62196_T2", "power_type": "AC_3_PHASE", "max_electric_power": 22000}, {"standard": "CHADEMO", "power_type": "DC", "max_electric_power": power}]} for c in codes], **more}


def offer(code):
    return {"id": "es:reve:direct:" + code, "provider": "EDP Charge", "evseIds": [code]}


class SpanishPoints(unittest.TestCase):
    def setUp(self):
        old = [["a", "Aparcamiento", "Calle Mayor, 1", 40.4, -3.7, "EDP Charge", 1, [[0, "00:00", "24:00"]], [["ES*GFX*E1", "EDP Charge · ES*GFX*E1", "AC", 22, 1, [], []]], "x", "OPERATIONAL", "EDP Charge"],
               ["m", "", "Plaza", 41.4, 2.1, "Qwello", 2, [[0, "00:00", "24:00"]], [["ES*AEQ*E1", "l", "AC", 22, 1, [], []], ["ES*AEQ*E2", "l", "AC", 22, 1, [], []]], "x", "OPERATIONAL", "Qwello"],
               ["z", "", "Lejos", 36.5, -6.2, "Repsol", 1, [], [["ES*REP*E9", "l", "AC", 22, 1, [], []]], "x", "OPERATIONAL", "Repsol"]]
        self.files = s.written(old, "2026-09-27T09:00:00Z")
        body = gzip.compress(json.dumps({"country": "ES", "directOffers": [offer("ES*GFX*E1"), offer("ES*EDP*E3")]}).encode())
        self.files[s.OFFERS + "offers_40_-4.json.gz"] = body
        self.files[s.OFFERS + "manifest.json"] = json.dumps({"offerCount": 2, "tiles": [{"file": "offers_40_-4.json.gz", "count": 2, "sha256": sha(body)}]}).encode()
        self.state = {"startedAt": "2026-12-27T19:00:00Z", "finishedAt": "2026-12-29T09:00:00Z", "queue": []}
        self.places = {p["id"]: p for p in (place("a", "ES*EDP*E1", "ES*EDP*E2"), place("b", "ES*EDP*E3", hours=None, at=("40.5", "-3.6")))}
        self.statuses = {c: {"evse_id": c} for c in ("ES*EDP*E1", "ES*EDP*E2", "ES*EDP*E3", "ES*AEQ*E1")}
        self.addCleanup(setattr, s, "SEEN", s.SEEN)
        s.SEEN = .7

    def run_on(self):
        return s.renewed(self.files.__getitem__, (self.state, self.places), self.statuses)

    def test_new_codes_come_old_ones_leave_and_a_place_not_read_stays(self):
        out, report = self.run_on()
        rows = {r[0]: r for r in json.loads(gzip.decompress(out[s.ALL]))}
        self.assertEqual({k: [e[0] for e in r[8]] for k, r in rows.items()}, {"a": ["ES*EDP*E1", "ES*EDP*E2"], "b": ["ES*EDP*E3"], "m": ["ES*AEQ*E1"]})
        self.assertEqual(rows["a"][2:9], ["Calle Mayor, 1, 28013 Madrid", 40.4, -3.7, "EDP Charge", 2, [[d, "00:00", "24:00"] for d in range(7)],
                                         [[c, "EDP Charge · " + c, "DC", 50, 1, [], []] for c in ("ES*EDP*E1", "ES*EDP*E2")]])
        self.assertEqual((rows["b"][7], rows["m"][6:8]), ([], [1, []]))
        self.assertEqual((report["added"], report["gone"], report["keptPlaces"], report["pricesWithoutPoint"]), (3, 3, 1, {"EDP Charge": 1}))
        index = json.loads(out[s.INDEX])
        self.assertEqual((index["stationCount"], index["uniqueEvseIds"], [t["file"] for t in index["tiles"]]), (3, 4, ["tile_40_-4.json.gz", "tile_41_2.json.gz"]))
        self.assertIsNone(out[s.FOLDER + "tile_36_-7.json.gz"])
        self.assertTrue(all(sha(out[s.FOLDER + t["file"]]) == t["sha256"] for t in index["tiles"]))
        # The price of the code that left goes with it, the other stays.
        [tile] = json.loads(out[s.OFFERS + "manifest.json"])["tiles"]
        self.assertEqual((tile["count"], json.loads(gzip.decompress(out[s.OFFERS + tile["file"]]))["directOffers"]), (1, [offer("ES*EDP*E3")]))

    def test_nothing_changes_without_a_newer_whole_reading(self):
        self.assertEqual(s.renewed(self.files.__getitem__, None, self.statuses)[0], {})
        self.state["finishedAt"] = "2026-09-20T00:00:00Z"
        self.assertEqual(self.run_on()[1]["decision"], "unchanged")
        self.state["finishedAt"] = "2026-12-29T09:00:00Z"
        self.statuses.update({f"ES*IBD*E{n}": {"evse_id": f"ES*IBD*E{n}"} for n in range(9)})
        out, report = self.run_on()
        self.assertEqual((out, report["decision"], report["reason"]), ({}, "kept", "short reading"))

    def test_hours(self):
        at = lambda *rows: {"regular_hours": [{"weekday": d, "period_begin": a, "period_end": b} for d, a, b in rows]}
        self.assertEqual(s.hours(at((7, "09:00", "14:59"), (1, "09:00", "23:59"), (1, "09:00", "23:59"))), [[0, "09:00", "14:59"], [1, "09:00", "24:00"]])
        self.assertEqual(s.hours(at((6, "18:00", "02:00"))), [[0, "00:00", "02:00"], [6, "18:00", "24:00"]])
        for unclear in (None, {}, at((8, "09:00", "10:00")), at((1, "9h", "10:00")), at((1, "09:00", "10:00"), (2, "09:00", "09:00"))):
            self.assertEqual(s.hours(unclear), [])

    def test_the_name_of_the_network(self):
        told = lambda owner, cpo=None: s.compiled([place("a", "ES*ABC*E1", owner=owner, cpo_name=cpo)])[0][0][5]
        self.assertEqual([told("Spain - iberdrola-bppulse.es"), told("ERANOVUM E-MOBILITY 4, S.L.U."), told("Family Cash"), told("Hotel - Spa - https://x.es"), told(None, "Chargepoint")],
                         ["Iberdrola | bp pulse", "Eranovum E-Mobility", "Family Cash", "Hotel - Spa", "Chargepoint"])

    def test_a_place_outside_spain_or_without_power_is_held(self):
        rows, held = s.compiled([place("i", "IT*ABC*E1", at=("45.4", "9.2")), place("c", "ES*EDP*E4", at=("28.1", "-15.4")), place("n", "ES*EDP*E5", owner="", cpo_name=""), place("o", "ES*IBD*E6", at=("40", "0"))])
        self.assertEqual(([r[0] for r in rows], dict(held)), (["c"], {"places outside Spain, or without a real position": 2, "points without code, operator or power": 1}))


if __name__ == "__main__":
    unittest.main()
