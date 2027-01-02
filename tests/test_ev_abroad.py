import gzip, json, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_ev_abroad as s
from stage_v9_collection import sha

AT, DAY = "2026-12-28T10:00:00Z", "2026-12-28"
AC, DC = ("AC", 22), ("DC", 150)


def plug(kwh, sign="€", currency="EUR", standard="IEC_62196_T2", power=22, restrictions=(), free=False):
    parts = [("ConsumptionRate", f"Consumption rate: {sign}{kwh} kWh"), ("ConnectionFee", f"Connection fee: {sign}0.00"), ("TimeRate", f"Time rate: {sign}0.00/min"), ("ParkingTimeRate", f"Parking time rate: {sign}0.00/min")]
    return {"pk": 1, "kilowatts": power, "isChargingFree": free, "standard": {"name": standard}, "priceComponents": [{"__typename": k, "formattedValue": v} for k, v in parts], "complexPricingDetail": {"currency": currency, "restrictions": list(restrictions)}}


def site(ident, lat, units, operator="Reveo", at=AT, country="BE", lon=4.0):
    return {ident: {"id": ident, "observedAt": at, "detail": {"name": "Site " + ident, "countryCode": country, "city": "Ville", "operator": {"name": operator}, "coordinates": {"latitude": lat, "longitude": lon},
            "evses": {"edges": [{"node": {"pk": f"{ident}-{i}", "physicalReference": ref, "status": "AVAILABLE", "connectors": {"edges": [{"node": p}]}}} for i, (ref, p) in enumerate(units)]}}}}


def point(ident, lat, *evses, lon=4.0, operator="Reveo"):
    return [ident, ident, "Rue 1", lat, lon, operator, [[e, list(aliases), [p]] for e, p, *aliases in evses]]


def offers(tiles):
    return [o for t in tiles.values() for o in t]


class Abroad(unittest.TestCase):
    def test_exact_code_of_the_same_operator(self):
        sites = {**site("1", 50.0, [("BE*VIA*E11", plug(.5)), ("BE*VIA*E12", plug(.5)), ("BE*VIA*E99", plug(.5))]), **site("2", 50.5, [("BE*VIA*E13", plug(.4))], operator="Autre")}
        points = [point("S", 50.0, ("uuid-1", AC, "BE-VIA-E11"), ("uuid-2", AC, "BE-VIA-E12")), point("T", 50.5, ("BE*VIA*E13", AC))]
        tiles, summary = s.compiled("BE", sites, True, points, today=DAY)
        o, other = sorted(offers(tiles), key=lambda o: o["evseIds"], reverse=True)
        self.assertEqual((other["evseIds"], other["metadata"]["identityMode"]), (["BE*VIA*E13"], "local-code-same-place"))  # The same code at the same place, whatever the two names.
        self.assertEqual((o["evseIds"], o["currency"], o["pricing"]["rules"][0]["pricePerKwh"], o["metadata"]["identityMode"], o["metadata"]["timeZone"]), (["uuid-1", "uuid-2"], "EUR", .5, "exact-code-same-operator", "Europe/Brussels"))
        self.assertEqual((summary["points"], summary["held"]["operator_pair_not_confirmed"], s.check(tiles)), (3, 1, {"prices": 2}))

    def test_swiss_and_british_prices_keep_their_currency(self):
        for country, currency, sign, code in (("CH", "CHF", "CHF ", "CH*CCI*E11"), ("CH", "CHF", "CHF", "CH*CCI*E11"), ("GB", "GBP", "£", "GB*CCI*E11")):
            tiles, _ = s.compiled(country, site("1", 47.0, [(code, plug(.55, sign, currency))], country=country), True, [point("S", 47.0, (code, AC))], today=DAY)
            [o] = offers(tiles)
            self.assertEqual((o["currency"], {r["currency"] for r in o["pricing"]["rules"]}, o["pricing"]["rules"][0]["pricePerKwh"]), (currency, {currency}, .55))

    def test_an_amount_in_another_currency_than_announced_has_no_price(self):
        tiles, summary = s.compiled("CH", site("1", 47.0, [("CH*CCI*E11", plug(.55, "€", "CHF")), ("CH*CCI*E12", plug(.5, "kr", "DKK")), ("CH*CCI*E13", plug(0, "CHF", "CHF", free=True))], country="CH"), True, [point("S", 47.0, ("CH*CCI*E11", AC), ("CH*CCI*E12", AC), ("CH*CCI*E13", AC))], today=DAY)
        self.assertEqual((offers(tiles), set(summary["priceUnread"])), ([], {"foreign_sign", "currency DKK", "free_or_unknown"}))

    def test_dutch_lines(self):
        lines = {"NL:X:1": [("NLXXXE1", {("AC", 11.0)}), ("NLXXXE2", {("AC", 11.0)}), ("NLXXXE3", {("DC", 150.0)})]}
        points = [point("NL:national:NL:X:1", 52.0, ("dotnl-0-ac-11_0", ("AC", 11)), ("dotnl-1-ac-11_0", ("AC", 11)), ("dotnl-2-dc-150_0", ("DC", 150)))]
        sites = site("1", 52.0, [("NL*XXX*E1", plug(.4, power=11)), ("NL*XXX*E2", plug(.4, power=11)), ("NL*XXX*E3", plug(.7, standard="IEC_62196_T2_COMBO", power=150))], country="NL")
        tiles, summary = s.compiled("NL", sites, True, points, lines, today=DAY)
        self.assertEqual(sorted((o["connectorKinds"][0], o["minPowerKw"], o["pricing"]["rules"][0]["pricePerKwh"], "evseIds" in o) for o in offers(tiles)), [("AC", 11, .4, False), ("DC", 150, .7, False)])
        self.assertEqual((summary["points"], summary["pointsWithSeveralPrices"]), (3, 0))

    def test_a_network_price_waits_for_the_whole_reading(self):
        sites, points = {}, []
        for i in range(120):
            lat = 50 + i * .01
            sites |= site(str(i), lat, [(f"BE*VIA*E{100 + i}", plug(.5))])
            points.append(point(f"S{i}", lat, (f"BE*VIA*E{100 + i}", AC)))
        points.append(point("Near", 50.0025, ("BE*VIA*E999", AC)))
        self.assertEqual([s.compiled("BE", sites, whole, points, today=DAY)[1]["points"] for whole in (False, True)], [120, 121])

    def prices(self, country, sites, *points):
        tiles, summary = s.compiled(country, {k: v for x in sites for k, v in x.items()}, True, list(points), today=DAY)
        self.assertEqual(len({o["id"] for o in offers(tiles)}), len(offers(tiles)))
        return {(e, *o.get("connectorKinds", [])): o["pricing"]["rules"][0]["pricePerKwh"] for o in offers(tiles) for e in o["evseIds"]}, summary

    def test_plugs_named_one_by_one_give_each_current_of_the_charger_its_price(self):
        ccs = lambda kwh, power, **k: plug(kwh, standard="IEC_62196_T2_COMBO", power=power, **k)
        units = [("BEEVR0023-1", ccs(.69, 150)), ("BEEVR0023-2", plug(.59, power=43)), ("BEEVR0024-1", ccs(.64, 50))]
        charger = lambda code, *plugs: ["S" + code, code, "Rue 1", 50.0, 4.0, "Be.EV", [[code, [], list(plugs)]]]
        found, summary = self.prices("BE", [site("1", 50.0, units, operator="Be.EV")], charger("BE*BEV*EBEEVR0023", ("DC", 150), ("AC", 43)), charger("BE*BEV*EBEEVR0024", ("DC", 50)))
        self.assertEqual(found, {("BE*BEV*EBEEVR0023", "DC"): .69, ("BE*BEV*EBEEVR0023", "AC"): .59, ("BE*BEV*EBEEVR0024",): .64})
        self.assertEqual(summary["points"], 2)

    def test_the_same_code_after_the_operator_prefix(self):
        units = [("H000196-1", plug(.7, standard="IEC_62196_T2_COMBO", power=110)), ("H000196-3", plug(.51))]
        rows = [point("S", 42.78, ("IT*PLN*EH000196*1", ("DC", 110)), ("IT*PLN*EH000196*3", ("DC", 22.144)), operator="BEC")]
        found, _ = self.prices("IT", [site("1", 42.78, units, operator="Plentitude", country="IT")], *rows)
        self.assertEqual(found, {("IT*PLN*EH000196*1",): .7, ("IT*PLN*EH000196*3",): .51})  # The register calls a 22 kW Type 2 socket "DC".
        found, _ = self.prices("IT", [site("1", 42.78, [("EVO*E25BZ1420C*1", plug(.57, standard="IEC_62196_T2_COMBO", power=90))], operator="Enel", country="IT")], point("S", 42.78, ("IT*ENX*E25BZ1420C*1", DC), operator="ENEL X WAY"))
        self.assertEqual(found, {("IT*ENX*E25BZ1420C*1",): .57})
        # Elsewhere, on two units, on two points, or for a plug that the charger does not have: no price.
        for sites, rows in (([site("1", 42.79, units, operator="Plentitude", country="IT")], rows),
                            ([site(i, 42.78, [("H000196-1", plug(.7, standard="IEC_62196_T2_COMBO", power=110))], operator="Plentitude", country="IT") for i in "12"], rows),
                            ([site("1", 42.78, units[:1], operator="Plentitude", country="IT")], rows + [point("T", 42.78, ("IT*XYZ*EH000196*1", ("DC", 110)))]),
                            ([site("1", 42.78, units[:1], operator="Plentitude", country="IT")], [point("S", 42.78, ("IT*PLN*EH000196*1", AC), operator="BEC")])):
            self.assertEqual(self.prices("IT", sites, *rows)[0], {})

    def test_one_price_for_the_operator_of_the_place(self):
        fast = lambda kwh: plug(kwh, standard="IEC_62196_T2_COMBO", power=50)
        here = lambda *units, name="RicaricaEV", lat=42.81: site("1", lat, list(units), operator=name, country="IT")
        rows = point("S", 42.81, ("ITGESE876027880", ("DC", 50)), ("ITGESE876027881", ("DC", 50)), operator="Go Electric")
        both = {("ITGESE876027880",): .84, ("ITGESE876027881",): .84}
        # The operator prefix of the code proves the operator that the supplier names otherwise.
        self.assertEqual(self.prices("IT", [here(("Left", plug(.73)), ("IT*GES*ETVE", fast(.84)), ("IT*GES*ETYY", fast(.84)))], rows)[0], both)
        self.assertEqual(self.prices("IT", [here(("A", fast(.84)), ("B", fast(.84)))], rows)[0], {})  # another operator
        self.assertEqual(self.prices("IT", [here(("A", fast(.84)), ("B", fast(.9)), name="Go Electric")], rows)[0], {})  # two prices
        self.assertEqual(self.prices("IT", [here(("A", fast(.84)), name="Go Electric", lat=42.812)], rows)[0], {})  # 220 m away

    def test_one_page_for_two_neighbouring_stations(self):
        # South Lambeth Road: the page stands at the 50 kW station, 90 m from the 150 kW one that it also holds.
        fast = lambda kwh, power=150: plug(kwh, standard="IEC_62196_T2_COMBO", power=power)
        slow = [("Charger 1 - L", fast(.7, 50)), ("Charger 1 - R", fast(.7, 50))]
        page = lambda *units, lat=42.8108: site("1", lat, [*units, *slow], operator="Go Electric", country="IT")
        far = point("S", 42.81, ("ITGESE876027880", DC), ("ITGESE876027881", DC), operator="Go Electric")
        near = point("N", 42.8108, ("ITGESE876027882", ("DC", 50)), ("ITGESE876027883", ("DC", 50)), operator="Go Electric")
        two = ("Charger 1 - L", fast(.8)), ("Charger 1 - R", fast(.8))
        nearby = {("ITGESE876027882",): .7, ("ITGESE876027883",): .7}
        self.assertEqual(self.prices("IT", [page(*two)], far, near)[0], {**nearby, ("ITGESE876027880",): .8, ("ITGESE876027881",): .8})
        self.assertEqual(self.prices("IT", [page(two[0])], far, near)[0], nearby)  # one plug shown for two declared
        self.assertEqual(self.prices("IT", [page(two[0], ("Charger 1 - R", fast(.9)))], far, near)[0], nearby)  # two prices
        third = point("T", 42.8112, ("ITGESE876027884", DC), operator="Go Electric")
        self.assertEqual(self.prices("IT", [page(*two)], far, near, third)[0], nearby)  # another station of that power

    def test_a_working_card_replaces_the_abandoned_one(self):
        fast = lambda kwh: plug(kwh, standard="IEC_62196_T2_COMBO", power=50)
        old, new = site("1", 51.0, [("GB*SSM*ESEC27800*1", fast(.5))], operator="Evolt", country="BE"), site("2", 51.0, [("SEC27800*1", fast(.79))], operator="Evolt", country="BE")
        row = point("S", 51.0, ("GB*SSM*ESEC27800*1", ("DC", 50)), operator="Evolt")
        status = lambda card, state: card[next(iter(card))]["detail"]["evses"]["edges"][0]["node"].update(status=state)
        self.assertEqual(self.prices("BE", [old, new], row)[0], {("GB*SSM*ESEC27800*1",): .5})
        status(old, "OUTOFORDER")
        self.assertEqual(self.prices("BE", [old, new], row)[0], {("GB*SSM*ESEC27800*1",): .79})
        status(new, "OUTOFORDER")
        self.assertEqual(self.prices("BE", [old, new], row)[0], {("GB*SSM*ESEC27800*1",): .5})

    def journal(self, bare, name, done, rows, **more):
        with tempfile.TemporaryDirectory() as work:
            git = lambda *a: subprocess.run(["git", "-C", work, "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
            git("init", "-q")
            raw = gzip.compress(json.dumps({"verified": rows}).encode())
            (Path(work) / "lots").mkdir()
            (Path(work) / "lots/00001.json.gz").write_bytes(raw)
            (Path(work) / "state.json").write_text(json.dumps({"schema": "ev-abroad/v1", "reading": name, "finishedAt": done, "files": {"lots/00001.json.gz": sha(raw)}, **more}))
            git("add", "-A")
            git("commit", "-qm", "x")
            git("push", "-q", bare, "HEAD:" + s.PREFIX + name)

    def test_the_reading_in_progress_is_completed_by_the_previous_one(self):
        with tempfile.TemporaryDirectory() as bare:
            subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
            row = lambda i, at: site(i, 50.0, [("BE*VIA*E11", plug(.5))], at=at)[i]
            self.journal(bare, "BE-20261228", 1, [row("1", "2026-12-28T10:00:00Z"), row("2", "2026-12-28T10:00:00Z")])
            self.journal(bare, "BE-20270104", None, [row("1", "2027-01-04T10:00:00Z")])
            self.journal(bare, "FR-20270104", None, [])
            with mock.patch.object(s, "LAB", bare):
                found = s.branches()
                names, sites, whole = s.joined("BE", found["BE"])
            self.assertEqual((list(found), [n.split(":")[0] for n in names], whole), (["BE"], ["BE-20270104", "BE-20261228"], True))
            self.assertEqual({k: v["observedAt"][:10] for k, v in sites.items()}, {"1": "2027-01-04", "2": "2026-12-28"})

    def test_a_whole_reading_reopened_for_its_missing_sites_stays_whole(self):
        with tempfile.TemporaryDirectory() as bare:
            subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
            row = site("1", 50.0, [("BE*VIA*E11", plug(.5))])["1"]
            self.journal(bare, "BE-20270101", None, [row], widened=1)
            with mock.patch.object(s, "LAB", bare):
                names, sites, whole = s.joined("BE", s.branches()["BE"])
            self.assertEqual((len(names), len(sites), whole), (1, 1, True))


if __name__ == "__main__":
    unittest.main()
