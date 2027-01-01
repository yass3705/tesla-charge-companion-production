import copy, gzip, json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import go_electric_italy as go
import stage_official_cards as c
from retain_official_cards import retain
from stage_verified_uk_pcpr import encode, sha

AT, LATER = "2026-12-25T04:20:00Z", "2026-12-26T04:20:00Z"
FX = 0.932306
TARIFFS = {
    "plenitude_it": {"quick": {"pricePerKwh": .65, "graceMinutes": 60, "eurPerMinute": .12, "exemptLocalWindows": [{"start": "23:00", "end": "07:00"}]},
                     "fast": {"pricePerKwh": .85, "graceMinutes": 60, "eurPerMinute": .2}, "fast_plus_ultrafast": {"pricePerKwh": .9, "graceMinutes": 60, "eurPerMinute": .3}},
    "enel_it": {"dayStart": "07:00", "nightStart": "20:00", "basic": {"AC": {"day": .73, "night": .57}, "HPC": {"day": .82, "night": .82}},
                "super": {"AC": {"day": .68, "night": .52}, "HPC": {"day": .77, "night": .77}, "monthlyFeeEur": 4.0}, "explorer": {"AC": {"day": .63, "night": .47}, "monthlyFeeEur": 12.0}},
    "duferco_it": {"quick_fast_le_100kw": {"peak": .74, "offPeak": .56}}, "freetox_it": {"AC": .5, "DC": .65, "HPC": .79}, "neogy_it": {"SOUTH_TYROL_DC": .55},
    "migrol_ch": {"tiers": [{"maxKw": 22, "pricePerKwh": .38}, {"maxKw": 64, "pricePerKwh": .5}]},
    "evpass_ch": {"tiers": [{"maxKw": 22, "pricePerKwh": .65, "sessionFee": 1.5}, {"maxKw": 80, "pricePerKwh": .79}, {"maxKw": 1000, "pricePerKwh": .89}]},
    "fastned_ch": {"direct": .75, "gold": .53}, "lidl_ch": {"direct": {"AC": .5, "DC": .62}, "plus": {"AC": .26, "DC": .42}},
    "move_ch": {"AC": {"fromPricePerKwh": .57}, "DC": {"fromPricePerKwh": .69, "afterMinutes": 60, "perMinute": .25}},
    "move_comfort_ch": {"AC": {"fromPricePerKwh": .46}, "DC": {"fromPricePerKwh": .59, "afterMinutes": 60, "perMinute": .25}}}


def cards(at=AT, **changes):
    return {k: {"url": f"https://example.org/{k}", "fetchedAt": at, "pageSha256": "0" * 64, "tariff": copy.deepcopy(changes.get(k, t)), "runId": 7, "artifactId": 9} for k, t in TARIFFS.items()}


def it(ident, provider, cls, pricing, **extra):
    meta = extra.pop("metadata", {})
    return {"id": f"it:{ident}", "provider": provider, "evseIds": [f"IT*{ident}"], "verifiedScope": "exact_evse", "countries": ["IT"], "currency": "EUR", "priority": 130, "source": "old",
            "sourceId": "italy-verified-offers", "pricing": pricing, "metadata": {"tariffClass": cls, "timeZone": "Europe/Rome", "feePolicy": None, **meta}, **extra}


def hours(day, night):
    return {"type": "rules", "priceSelectionBasis": "session_start_local_time", "rules": [
        {"scope": "timeWindow", "start": "07:00", "end": "21:00", "pricePerKwh": day}, {"scope": "timeWindow", "start": "21:00", "end": "07:00", "pricePerKwh": night}]}


def duferco(low, high):
    week = {"daysOfWeek": [1, 2, 3, 4, 5, 6], "excludeHolidays": True, "mustEndSameLocalDay": True}
    return {"type": "rules", "holidayCalendar": "IT", "postChargeFeeUnknown": True, "rules": [
        {"scope": "allDay", "holidayOnly": True, "pricePerKwh": low, "mustEndSameLocalDay": True}, {"scope": "allDay", "daysOfWeek": [0], "excludeHolidays": True, "pricePerKwh": low, "mustEndSameLocalDay": True},
        *({"scope": "timeWindow", "start": a, "end": b, "pricePerKwh": p, **week} for a, b, p in (("08:00", "12:00", high), ("12:00", "15:00", low), ("15:00", "22:00", high), ("22:00", "08:00", low)))]}


ITALY = {"schemaVersion": 1, "country": "IT", "generatedAt": "2026-09-01T00:00:00Z", "policy": {}, "directOffers": [
    it("PQ", "Plenitude On The Road", "quick", {"type": "kwh", "pricePerKwh": .53}, metadata={"timeZone": None, "feePolicy": {"graceMinutes": 60, "eurPerMinute": .12}}),
    it("PF", "Plenitude On The Road", "fast", {"type": "kwh", "pricePerKwh": .6}), it("PU", "Plenitude On The Road", "fast_plus_ultrafast", {"type": "kwh", "pricePerKwh": .65}),
    it("EA", "Enel X Way", "AC", hours(.67, .58)), it("EH", "Enel X Way", "HPC", hours(.82, .82)), it("DU", "Duferco Mobility", "quick_fast_le_100kw", duferco(.52, .74)),
    it("FA", "Free To X", "AC", {"type": "kwh", "pricePerKwh": .5, "postChargeFeeUnknown": True}),
    it("FD", "Free To X", "DC_PROMO_LE64", {"type": "kwh", "pricePerKwh": .5, "postChargeFeeUnknown": True}, validFrom="2026-07-15", validThrough="2026-09-30", validityBasis="whole_session_local_date"),
    it("NE", "Neogy", "SOUTH_TYROL_DC", {"type": "kwh", "pricePerKwh": .55, "postChargeFee": {"graceMinutes": 60, "eurPerMinute": .15, "trigger": "once_vehicle_is_charged"}}),
    it("A2", "A2A e-moving", None, {"type": "kwh", "pricePerKwh": .65})],
    "subscriptionOffers": [it("EAS", "Enel On Your Way", "AC", hours(.62, .53), selectionId="enel_plug_and_go_super", monthlyFeeEur=5, operatorIds=["Enel X Way"])],
    "emspOffers": [it("EWE", "Enel On Your Way", "HPC", {"type": "rules", "priceSelectionBasis": "session_start_local_time", "postChargeFeeUnknown": True, "rules": [{"scope": "allDay", "pricePerKwh": .86}]})]}


def ch(ident, provider, kind, kw, chf, late=None, session=None, **extra):
    rule = {"scope": "allDay", "pricePerKwh": round(chf / FX, 8)}
    if late:
        rule.update(connectedTimeFreeMinutes=60.0, connectedTimePerMinuteAfterFreeEur=round(late / FX, 8))
    if session is not None:
        rule["sessionFeeEur"] = round(session / FX, 8)
    return {"id": f"ch:{ident}", "provider": provider, "countries": ["CH"], "currency": "EUR", "evseIds": [f"CH*{ident}"], "verifiedScope": "exact_evse_power", "pricing": {"type": "rules", "rules": [rule]},
            "priority": 130, "source": "x", "metadata": {"originalCurrency": "CHF", "fxChfPerEur": FX, "fxDate": "2026-10-14"}, "connectorKinds": [kind], "minPowerKw": kw - .01, "maxPowerKw": kw + .01, **extra}


SWISS = {"schemaVersion": 1, "country": "CH", "generatedAt": "2026-10-15T00:00:00Z", "policy": {}, "emspOffers": [], "directOffers": [
    ch("M1", "Migrol / M-Charge", "AC", 22, .38), ch("M2", "Migrol / M-Charge", "DC", 50, .48), ch("S1", "Shell Recharge / evpass", "AC", 22, .65, session=1.5), ch("S2", "Shell Recharge / evpass", "DC", 150, .89, session=0),
    ch("F1", "Fastned", "DC", 300, .75), ch("L1", "Lidl", "AC", 22, .5), ch("L2", "Lidl", "AC", 43, .62), ch("V1", "MOVE", "AC", 22, .57, late=.25), ch("V2", "MOVE", "DC", 50, .69, late=.25), ch("G1", "GOFAST", "AC", 22, .69, late=.1)],
    "subscriptionOffers": [ch("F1g", "Fastned", "DC", 300, .53, selectionId="fastned-gold"), ch("L1p", "Lidl", "AC", 22, .26, selectionId="lidl-plus-ch"), ch("V1c", "MOVE", "AC", 22, .46, late=.25, selectionId="move:comfort", monthlyFeeEur=5.25)]}
HPC = ["IT*F2X*E1"]
rate = lambda doc, ident: next(o for part in ("directOffers", "subscriptionOffers", "emspOffers") for o in doc[part] if o["id"].endswith(ident))


def settled(when=None):
    docs = {c.IT: copy.deepcopy(ITALY), c.CH: copy.deepcopy(SWISS)}
    for path, doc in docs.items():
        c.update(path, doc, when or cards(), HPC)
    return docs


class Cards(unittest.TestCase):
    def test_prices_and_untouched_operators(self):
        docs = settled()
        italy, swiss = docs[c.IT], docs[c.CH]
        self.assertEqual(rate(italy, ":PF")["pricing"], {"type": "kwh", "pricePerKwh": .85, "postChargeFee": {"graceMinutes": 60, "eurPerMinute": .2, "trigger": "once_vehicle_is_charged"}})
        self.assertEqual([(r["start"], r["end"], r["pricePerKwh"]) for r in rate(italy, ":EA")["pricing"]["rules"]], [("07:00", "20:00", .73), ("20:00", "07:00", .57)])
        self.assertEqual((rate(italy, ":EAS")["monthlyFeeEur"], rate(italy, ":EWE")["pricing"]["rules"]), (4.0, [{"scope": "allDay", "pricePerKwh": .82}]))
        promo = rate(italy, ":FD")
        self.assertEqual((promo["pricing"]["pricePerKwh"], "validThrough" in promo), (.65, False))
        self.assertEqual(rate(italy, "IT*F2X*E1")["pricing"]["pricePerKwh"], .79)
        self.assertEqual(rate(italy, ":A2"), rate(ITALY, ":A2"))
        self.assertEqual(rate(swiss, ":G1"), rate(SWISS, ":G1"))
        # Same official price: not one byte of the offer changes.
        for same in (":M1", ":S1", ":S2", ":F1", ":L1", ":L2", ":V2", ":F1g", ":L1p"):
            self.assertEqual(rate(swiss, same), rate(SWISS, same))
        self.assertAlmostEqual(rate(swiss, ":M2")["pricing"]["rules"][0]["pricePerKwh"] * FX, .5, 6)

    def test_a_slow_plug_beside_a_fast_one_keeps_the_slow_price(self):
        site = ["S", "Station", "Via 1", 42.7, 10.2, "BEC", 2, [], [["IT*PF", "x", "DC", 22.144, 1, [], ["IT*PF"]], ["IT*PU", "x", "DC", 110, 1, [], []]]]
        slow = c.slow_points([site])
        doc = copy.deepcopy(ITALY)
        c.update(c.IT, doc, cards(), HPC, slow)
        self.assertEqual((slow, [rate(doc, i)["pricing"]["pricePerKwh"] for i in (":PF", ":PU")]), ({"IT*PF": "DC"}, [.65, .9]))
        # An Enel socket priced as direct current while the register still called it "DC".
        plan = {"DC": {"day": .79, "night": .63}, "AC": {"day": .73, "night": .57}}
        doc, now = copy.deepcopy(ITALY), cards(enel_it={**TARIFFS["enel_it"], "basic": {**TARIFFS["enel_it"]["basic"], **plan}})
        rate(doc, ":EA")["metadata"]["tariffClass"] = "DC"
        for current, price in (("DC", .79), ("AC", .73)):
            c.update(c.IT, doc, now, HPC, {"IT*EA": current})
            self.assertEqual(rate(doc, ":EA")["pricing"]["rules"][0]["pricePerKwh"], price)

    def test_move_time_supplement_is_direct_current_only(self):
        swiss = settled()[c.CH]
        self.assertEqual(set(rate(swiss, ":V1")["pricing"]["rules"][0]), {"scope", "pricePerKwh"})
        self.assertEqual(set(rate(swiss, ":V1c")["pricing"]["rules"][0]), {"scope", "pricePerKwh"})
        both = cards()
        both["move_ch"]["tariff"]["AC"]["perMinute"] = .1
        with self.assertRaisesRegex(ValueError, "supplement scope"):
            settled(both)

    def test_repeatable_and_closed_scope(self):
        docs = settled()
        again = copy.deepcopy(docs)
        for path, doc in again.items():
            c.update(path, doc, cards(), HPC)
        self.assertEqual(again, docs)
        broken = copy.deepcopy(ITALY)
        broken["directOffers"] = [o for o in broken["directOffers"] if o["provider"] != "Neogy"]
        with self.assertRaisesRegex(ValueError, "no served offer"):
            c.update(c.IT, broken, cards(), HPC)
        broken = copy.deepcopy(ITALY)
        rate(broken, ":DU")["pricing"]["rules"].pop()
        with self.assertRaisesRegex(ValueError, "Duferco"):
            c.update(c.IT, broken, cards(), HPC)

    def test_unread_card_keeps_its_last_reading_and_older_never_wins(self):
        fresh = cards(LATER)
        del fresh["enel_it"]
        merged = c.merged(cards(), fresh)
        self.assertEqual((merged["enel_it"]["fetchedAt"], merged["neogy_it"]["fetchedAt"]), (AT, LATER))
        self.assertEqual(c.merged(merged, cards()), merged)
        self.assertNotIn("enbw_de", c.merged({}, {"enbw_de": fresh["neogy_it"]}))

    def test_a2a_fee_starts_an_hour_after_the_charge(self):
        terms = {"application": "daily_local_time_window", "dailyStart": "07:00", "dailyEnd": "23:00", "graceAfterEnergyEndMinutes": 60, "localTimeZone": "Europe/Rome", "rateEurPerMin": .09}
        fee = lambda **new: c.a2a_fee(row := it("A2", "A2A e-moving", None, {"type": "kwh", "pricePerKwh": .65, "postChargeFee": {"eurPerMinute": .09, "graceMinutes": 0}},
                                                 metadata={"occupancyPolicy": {**terms, **new}})) or row["pricing"].get("postChargeFee")
        self.assertEqual(fee(), {"eurPerMinute": .09, "graceMinutes": 60, "trigger": "once_vehicle_is_charged", "exemptLocalWindows": [{"start": "23:00", "end": "07:00"}]})
        self.assertEqual(fee(application="24_7", rateEurPerMin=.18), {"eurPerMinute": .18, "graceMinutes": 60, "trigger": "once_vehicle_is_charged"})
        self.assertIsNone(fee(rateEurPerMin=0.0))
        with self.assertRaisesRegex(ValueError, "A2A"):
            fee(application="weekdays")

    def test_points_alike_share_the_national_price(self):
        slow = lambda n: it(f"AM2*E{n}", "A2A e-moving", None, {"type": "kwh", "pricePerKwh": .65}, metadata={"occupancyPolicy": {}})
        fast = lambda n, price=.72: it(f"A2M*E{n}", "A2A e-moving", None, {"type": "kwh", "pricePerKwh": price})
        site = lambda *points: ["s", "", "", 45, 9, "A2A", 1, [], [[e, "", kind, kw, 1, [], []] for e, kind, kw in points]]
        doc = {"directOffers": [slow(n) for n in range(30)] + [fast(n) for n in range(100, 130)] + [fast(200), fast(201, .9)], "subscriptionOffers": [], "emspOffers": []}
        static = [site(*((f"IT*AM2*E{n}", "AC", 7) for n in range(31)), *((f"IT*A2M*E{n}", "DC", 50) for n in range(100, 131)), *((f"IT*A2M*E{n}", "DC", 150) for n in (200, 201, 202)),
                       ("IT*A2M*E300", "AC", 22.144), ("IT*XXX*E1", "DC", 50))]
        self.assertEqual(c.alike(doc, static), 3)
        made = {o["evseIds"][0]: o["pricing"] for o in doc["directOffers"] if o["id"].startswith(c.ALIKE)}
        self.assertEqual(made, {"IT*AM2*E30": {"type": "kwh", "pricePerKwh": .65}, "IT*A2M*E130": {"type": "kwh", "pricePerKwh": .72},
                                "IT*A2M*E300": {"type": "kwh", "pricePerKwh": .65, "postChargeFeeUnknown": True}})
        again = copy.deepcopy(doc)
        self.assertEqual((c.alike(again, static), again), (3, doc))

    def test_register_selection(self):
        place = lambda operator, kind, kw, *evses: ["i", "n", "a", 1, 2, operator, 1, [], [["g", "s", kind, kw, len(evses), [], list(evses)]]]
        rows = [place("Free To X S.p.A.", "DC", 300, "B", "A"), place("Free To X S.p.A.", "DC", 150, "C"), place("Free To X S.p.A.", "AC", 300, "D"), place("Other", "DC", 300, "E")]
        self.assertEqual(c.ftx_hpc(rows), ["A", "B"])

    def test_real_engine(self):
        proof = c.engine_check(settled(), cards())
        self.assertEqual(set(proof), set(TARIFFS))
        wrong = settled()
        rate(wrong[c.IT], ":PQ")["pricing"]["pricePerKwh"] = .53
        with self.assertRaisesRegex(ValueError, "engine check"):
            c.engine_check(wrong, cards())
        with self.assertRaisesRegex(ValueError, "long stay"):  # The former AC supplement would be caught.
            c.engine_check({c.CH: SWISS}, {k: v for k, v in cards().items() if k == "move_ch"})

    def tree(self, root, engine="e" * 64):
        renewals = {"sources": [{"id": c.IT_ROW, "countries": ["IT"], "disposition": "runtime_reference_without_current_receipt"}, {"id": c.CH_ROW, "countries": ["CH"], "disposition": "runtime_reference_without_current_receipt"}]}
        static = [["i", "n", "a", 1, 2, "Free To X S.p.A.", 1, [], [["g", "s", "DC", 300, 1, [], HPC]]], ["j", "n", "a", 1, 2, "Go Electric Stations", 1, [], [["ITGESE1", "s", "AC", 22, 1, [], []]]]]
        files = {c.IT: encode(ITALY), c.CH: encode(SWISS), c.RENEWALS: encode(renewals), c.STATIC: gzip.compress(json.dumps(static).encode(), mtime=0)}
        for p, b in files.items():
            (root / p).parent.mkdir(parents=True, exist_ok=True)
            (root / p).write_bytes(b)
        raw = encode({"engine": engine, "files": {p: sha(b) for p, b in files.items()}})
        (root / c.DATA).write_bytes(raw)
        (root / c.POINTER).write_bytes(encode({"revision": "a" * 40, "manifestSha256": sha(raw)}))
        return files

    def test_go_electric_words_and_weekly_reading(self):
        tariff = lambda prices, parking=None, **more: {"currency": "EUR", "charge": {"paymentRequired": True, "preAuth": 80, "prices": prices, **({"restrictions": {"parking": parking}} if parking else {}), **more}}
        day = {"startTime": "07:00", "endTime": "23:00"}
        read = {"G1": tariff({"energy": .65}), "G2": tariff({"energy": .65, "time": .01, "session": .5, "parking": .1}, {**day, "trigger": "onNoEnergyDelivery"}),
                "G3": tariff({"energy": .39, "time": .01, "parking": .05}, {**day, "trigger": "onAfterTime", "afterTime": 10800}), "G4": tariff({"energy": .7, "parking": .08}, {"trigger": "onAfterTime", "afterTime": 14400}),
                "G5": tariff({}, paymentRequired=False), "G6": tariff({"energy": .5, "surprise": 1}), "G7": tariff({"energy": .5, "parking": .1}), "ELSEWHERE": tariff({"energy": .5})}
        old = lambda e: it(e, go.PROVIDER, None, {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": .1}]})
        doc = {"directOffers": [old("X1"), old("G1") | {"evseIds": ["G1"]}, old("G9") | {"evseIds": ["G9"]}]}
        samples, count = go.apply(doc, read, {f"G{n}" for n in range(10)})
        price = {o["evseIds"][0]: o["pricing"] for o in doc["directOffers"] if o["provider"] == go.PROVIDER}
        self.assertEqual(count, {"points": 6, "read": 4, "notUsable": 4})
        self.assertEqual((price["G1"], price["G9"]["rules"][0]["pricePerKwh"]), ({"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": .65}]}, .1))
        self.assertEqual(price["G2"]["postChargeFee"], {"eurPerMinute": .1, "graceMinutes": 0, "exemptLocalWindows": [{"start": "23:00", "end": "07:00"}]})
        self.assertEqual(c.engine_check({go.ID: samples}, {}), {go.ID: 4})
        samples[2]["terms"]["late"][0]["eurPerMinute"] = .06
        with self.assertRaisesRegex(ValueError, "engine check"):
            c.engine_check({go.ID: samples}, {})
        again = {"directOffers": [old("G1") | {"evseIds": ["G1"]}]}
        self.assertEqual((go.keep(again, doc)[1], again["directOffers"]), ({"points": 6}, [o for o in doc["directOffers"] if o["provider"] == go.PROVIDER]))

    def test_publication_then_global_rebuild(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(go, "newest", return_value=None):
            root = Path(folder)
            before = self.tree(root)
            with mock.patch.object(c, "newest", return_value=(cards(), [9])):
                chosen = c.evaluate(root, "e" * 64)
                self.assertEqual((chosen["decision"], chosen["publication"]), ("accepted", False))
                self.assertEqual((root / c.IT).read_bytes(), before[c.IT])  # Selecting writes nothing.
                with self.assertRaisesRegex(ValueError, "archives changed"):
                    c.evaluate(root, "e" * 64, {**chosen, "archives": [8]}, True)
                c.evaluate(root, "e" * 64, chosen, True)
                with self.assertRaises(ValueError):
                    c.evaluate(root, "f" * 64)
            manifest = json.loads((root / c.DATA).read_bytes())
            served = {p: (root / p).read_bytes() for p in before}
            self.assertEqual({p: sha(b) for p, b in served.items()}, manifest["files"])
            renewals = json.loads(served[c.RENEWALS])
            self.assertEqual([(r["disposition"], r["served"]["sourceRetrievedAt"]) for r in renewals["sources"]], [("accepted", AT)] * 2)
            (root / c.POINTER).write_bytes(encode({"revision": "b" * 40, "manifestSha256": sha((root / c.DATA).read_bytes())}))
            with mock.patch.object(c, "newest", return_value=(cards(), [9])):
                self.assertEqual(c.evaluate(root, "e" * 64)["decision"], "unchanged")
            with mock.patch.object(c, "newest", return_value=(cards(LATER), [10])):  # Same prices read again: only the date moves.
                self.assertEqual(c.evaluate(root, "e" * 64)["changedPaths"], [c.RENEWALS])
            self.tree(root)  # A global build brings the old files back.
            digests = lambda files: {p: sha(b) for p, b in files.items()}
            report = retain(root, digests(served), digests(before), served.__getitem__)
            self.assertEqual(set(report), {c.IT, c.CH, c.RENEWALS})
            for path in (c.IT, c.CH):
                self.assertEqual(json.loads((root / path).read_bytes()), json.loads(served[path]))
            self.assertEqual(json.loads((root / c.RENEWALS).read_bytes()), renewals)
            self.tree(root)
            self.assertEqual(retain(root, digests(before), digests(before), before.__getitem__), {})

    def test_go_electric_is_published_with_the_cards_and_survives_a_rebuild(self):
        price = lambda root: [o["pricing"]["rules"][0]["pricePerKwh"] for o in c.single(json.loads((root / c.IT).read_bytes()))["directOffers"] if o["provider"] == go.PROVIDER]
        read = lambda kwh, at: ({"ITGESE1": {"currency": "EUR", "charge": {"paymentRequired": True, "prices": {"energy": kwh}}}}, {"retrievedAt": at, "runId": 5, "artifactId": 6})
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(c, "newest", return_value=(cards(), [9])):
            root = Path(folder)
            before = self.tree(root)
            with mock.patch.object(go, "newest", return_value=read(.65, AT)) as newest:
                chosen = c.evaluate(root, "e" * 64)
                self.assertEqual((chosen["goElectric"], chosen["runtimeProof"][go.ID], chosen["offers"][go.ID]["read"]), (6, 1, 1))
                c.evaluate(root, "e" * 64, chosen, True)
                newest.assert_called_with(6)
            self.assertEqual(price(root), [.65])
            served = {p: (root / p).read_bytes() for p in before}
            (root / c.POINTER).write_bytes(encode({"revision": "b" * 40, "manifestSha256": sha((root / c.DATA).read_bytes())}))
            with mock.patch.object(go, "newest", return_value=read(.70, "2020-01-01T00:00:00Z")):  # Older than the served one.
                self.assertEqual(c.evaluate(root, "e" * 64)["decision"], "unchanged")
            self.tree(root)
            digests = lambda files: {p: sha(b) for p, b in files.items()}
            retain(root, digests(served), digests(before), served.__getitem__)
            self.assertEqual(price(root), [.65])
            with self.assertRaisesRegex(ValueError, "digest"):
                retain(root, digests(served), digests(before), {**served, c.IT: b"{}"}.__getitem__)


if __name__ == "__main__":
    unittest.main()
