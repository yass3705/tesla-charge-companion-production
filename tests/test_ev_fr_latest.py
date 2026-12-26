import copy, datetime as dt, gzip, json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stage_ev_fr_latest as latest
from stage_ev_fr_latest import DATA, EVIDENCE, MARK, PATH, POINTER, PREFIX, REGISTRY, RENEWALS, REVIEW, STATIC, encode, sha

NOW = dt.datetime(2026, 12, 25, tzinfo=dt.timezone.utc)
TILE = PREFIX + "t_90_4.json.gz"


def price(kwh):
    return {"type": "rules", "rules": [{"scope": "allDay", "start": "00:00", "end": "24:00", "billing": "kwh", "currency": "EUR", "pricePerKwh": kwh}]}


def offer(code, pks, kwh=.56, **meta):
    return {"id": "o-" + code, "provider": "Electroverse", "countries": ["FR"], "currency": "EUR", "verifiedScope": "exact_evse", "evseIds": [code],
            "pricing": price(kwh), "metadata": {"electroverseLocationPk": "9", "electroverseEvsePks": pks, "fetchedAt": "2026-10-04T00:00:00Z", **meta}}


def unit(pk, tariff, site="9", at="2026-12-24T00:00:00Z"):
    return [pk, site, at, "r" * 64, [["c" + pk, "IEC_62196_T2", tariff], ["d" + pk, "DOMESTIC_F", None]]]


def linked(code, tariff=1, at="2026-12-24T00:00:00Z"):
    return {"code": code, "ids": [code], "rule": "station-single-price", "price": tariff, "site": "9", "units": ["1"], "observedAt": at, "receipt": "r" * 64}


def tree(root, offers, review=None, register=(), **extra):
    inner = {"country": "FR", "tiles": [{"file": "t_90_4.json.gz"}]}
    blob = gzip.compress(encode({"country": "FR", "emspOffers": offers}), mtime=0)
    inner["tiles"][0].update(sha256=sha(blob), count=len(offers), bytes=len(blob))
    files = {TILE: blob, PREFIX + "manifest.json": encode(inner), STATIC: gzip.compress(encode(list(register)), mtime=0), REGISTRY: encode({"sources": []}),
             RENEWALS: encode({"sources": []}), **extra}
    files[REVIEW] = gzip.compress(encode({"platforms": {"electroverse": {"manifestSha256": sha(files[PREFIX + "manifest.json"]), "review": review or []}}}), mtime=0)
    for p, b in files.items():
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_bytes(b)
    manifest = {"engine": "e", "files": {p: sha(b) for p, b in files.items()}}
    seal(root, manifest)
    return manifest


def seal(root, manifest=None):
    if manifest:
        (root / DATA).write_bytes(encode(manifest))
    (root / POINTER).write_bytes(encode({"revision": "a" * 40, "manifestSha256": sha((root / DATA).read_bytes())}))


def tiles(root):
    return {o["id"]: o for o in json.loads(gzip.decompress((root / TILE).read_bytes()))["emspOffers"]}


class Latest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "served"
        self.root.mkdir()
        self.candidate = Path(work.name) / "global"
        self.candidate.mkdir()

    def found(self, units, links, tariffs=(.56, .59, .40)):
        return {"schema": "tcc/ev-fr-latest-candidates/v1", "publication": False, "generation": "g", "journal": "j", "staticSha256": sha(gzip.compress(encode([]), mtime=0)),
                "tariffs": [price(p) for p in tariffs], "units": units, "links": links}

    def run_it(self, found, now=NOW, apply=True):
        out = latest.evaluate(self.root, "e", found, apply, now)
        if apply:
            seal(self.root)
        return out

    def test_a_served_offer_takes_the_newest_price_of_its_own_units(self):
        tree(self.root, [offer("FRA1", ["1", "2"]), offer("FRA2", ["3"]), offer("FRA3", ["4"]), offer("FRA4", ["5"]), offer("FRA5", ["6"]),
                         offer("FRA6", ["1"], identityEvidence="historical-exact-verified"), offer("FRA7", ["7"], fetchedAt="2026-12-24T12:00:00Z")])
        units = [unit("1", 1), unit("2", 1), unit("3", 0), unit("4", None), unit("5", 1, site="other"), unit("7", 1)]
        report = self.run_it(self.found(units, [linked("FRB1"), linked("FRA1")]))
        self.assertEqual(report["tiles"]["offers"], {"renewed": 1, "same_price": 1, "new_price_unsettled": 1, "source_units_changed": 1, "not_extracted_again": 1, "native_path": 1, "already_latest": 1})
        now = tiles(self.root)
        self.assertEqual(now["o-FRA1"]["pricing"], price(.59))
        self.assertEqual((now["o-FRA1"]["metadata"]["checkedAt"], now["o-FRA1"]["metadata"][MARK]["previousObservedAt"]), ("2026-12-24T00:00:00Z", "2026-10-04T00:00:00Z"))
        self.assertTrue(all(now["o-FRA" + i]["pricing"] == price(.56) for i in "234567"))
        # Two units of one offer with two prices stay as served.
        self.assertEqual(latest.renewed(offer("X", ["1", "3"]), {u[0]: u for u in units}, [price(.56), price(.59)], {0, 1}, NOW)[1], "new_price_unsettled")
        # A served point is never doubled by a link.
        served = json.loads((self.root / PATH).read_bytes())["emspOffers"]
        self.assertEqual([o["evseIds"] for o in served], [["FRB1"]])
        # Every digest follows, and a second pass changes nothing.
        files = json.loads((self.root / DATA).read_bytes())["files"]
        self.assertTrue(all(sha((self.root / p).read_bytes()) == h for p, h in files.items()))
        self.assertEqual(json.loads(gzip.decompress((self.root / REVIEW).read_bytes()))["platforms"]["electroverse"]["manifestSha256"], files[PREFIX + "manifest.json"])
        self.assertEqual(self.run_it(self.found(units, [linked("FRB1"), linked("FRA1")]))["decision"], "unchanged")

    def test_a_list_served_as_a_whole_replaces_a_mixed_one_even_the_same_day(self):
        # Free parking minutes by day, 6 euro cents a minute at night: the established compiler charged them all day long.
        whole = {"type": "exact_grid", "rules": price(.4)["rules"], "grid": [[0, .4, 0, 1440, 0], [2, 3.6, 1200, 480, 0]]}
        native = {"identityEvidence": "historical-exact-verified", "fetchedAt": "2026-12-24T00:00:00Z"}
        tree(self.root, [offer("FRA1", ["1"], .4, **native), offer("FRA2", ["2"], .4, fetchedAt="2026-12-24T00:00:00Z"), offer("FRA3", ["3"], .4, **native),
                         offer("FRA4", ["4"], .4, fetchedAt="2026-12-24T12:00:00Z"), offer("FRA5", [], .4, **native), offer("FRA6", ["6"], .4, fetchedAt="2026-12-24T00:00:00Z")])
        found = self.found([unit("1", 1), unit("2", 1), unit("3", 0), unit("4", 1), unit("6", 0)], [linked("FRB1"), linked("FRA5")])
        found["tariffs"][1] = whole
        report = self.run_it(found)
        self.assertEqual((report["tiles"]["offers"], report["tiles"]["energyPriceChanged"]), ({"renewed": 2, "native_path": 1, "already_latest": 2, "relinked": 1}, 0))
        now = tiles(self.root)
        self.assertEqual([i for i in "123456" if now["o-FRA" + i]["pricing"] == whole], ["1", "2", "5"])
        # The native proof described the replaced price: it goes with it.
        self.assertFalse(any(k in now["o-FRA" + i]["metadata"] for i in "15" for k in latest.NATIVE))
        self.assertEqual(self.run_it(found)["decision"], "unchanged")

    def test_an_undated_offer_is_older_than_any_extraction(self):
        undated = offer("FRA1", ["1"])
        del undated["metadata"]["fetchedAt"]
        tree(self.root, [undated])
        report = self.run_it(self.found([unit("1", 1)], [linked("FRB1")]))
        self.assertEqual((report["tiles"]["offers"], tiles(self.root)["o-FRA1"]["pricing"]), ({"renewed": 1}, price(.59)))
        # A global build brings the undated price back: the newer one stays.
        manifest = tree(self.candidate, [undated])
        latest.retain(self.root, self.candidate, json.loads((self.root / DATA).read_bytes()), manifest)
        self.assertEqual(tiles(self.candidate)["o-FRA1"]["pricing"], price(.59))

    def test_replaced_units_take_the_linked_price_of_the_same_site(self):
        recent = {"fetchedAt": "2026-12-24T12:00:00Z"}
        tree(self.root, [offer("FRA1", ["old"]), offer("FRA2", ["old"], electroverseLocationPk="8"), offer("FRA3", ["old"], **recent), offer("FRA4", ["old"]),
                         offer("FRA5", ["old"], identityEvidence="historical-exact-verified")])
        found = self.found([], [linked("FRB1"), linked("FRA1"), linked("FRA2"), linked("FRA3"), linked("FRA5")])
        # 2 was read on another site, 3 is newer than the link, 4 has no link, 5 belongs to the native path.
        self.assertEqual(self.run_it(found)["tiles"]["offers"], {"relinked": 1, "not_extracted_again": 3, "native_path": 1})
        now = tiles(self.root)
        self.assertEqual([now[f"o-FRA{i}"]["pricing"] for i in range(1, 6)], [price(.59)] + [price(.56)] * 4)
        self.assertEqual(now["o-FRA1"]["metadata"][MARK]["link"], "station-single-price")
        self.assertEqual(self.run_it(found)["decision"], "unchanged")

    def test_a_replacement_card_renews_an_old_price_only_with_the_exact_code(self):
        # Four points of supplier site 9, now read on site 10: only the point's own code proves the newer price.
        tree(self.root, [offer(f"FRA{i}", ["old"]) for i in range(1, 5)])
        rules = ["exact-code-same-operator", "exact-code-corroborated-operator", "station-single-price", "operator-single-price"]
        found = self.found([], [linked("FRB1")] + [{**linked(f"FRA{i}"), "rule": r, "site": "10"} for i, r in enumerate(rules, 1)])
        self.assertEqual(self.run_it(found)["tiles"]["offers"], {"relinked": 2, "not_extracted_again": 2})
        self.assertEqual([tiles(self.root)[f"o-FRA{i}"]["pricing"] for i in range(1, 5)], [price(.59)] * 2 + [price(.56)] * 2)

    def test_the_price_of_a_power_never_replaces_units_that_are_still_read(self):
        # FRA1 was read from unit 1, still there without a settled price; the unit of FRA2 is gone.
        tree(self.root, [offer("FRA1", ["1"]), offer("FRA2", ["old"])])
        found = self.found([unit("1", None)], [linked("FRB1")] + [{**linked(c), "rule": "station-power-price"} for c in ("FRA1", "FRA2")])
        self.assertEqual(self.run_it(found)["tiles"]["offers"], {"new_price_unsettled": 1, "relinked": 1})
        self.assertEqual([tiles(self.root)[f"o-FRA{i}"]["pricing"] for i in (1, 2)], [price(.56), price(.59)])

    def test_a_price_extended_from_other_units_yields_to_the_reading_of_the_code(self):
        extended = {"identityMode": latest.EXTENDED}
        tree(self.root, [offer("FRA1", ["1"], **extended), offer("FRA2", ["1"], **extended), offer("FRA3", ["1"])])
        exact = [{**linked(f"FRA{i}"), "rule": "exact-code-same-operator", "site": "10"} for i in (1, 3)]
        # The units it was extended from still have the old price, read later: they say nothing about the code itself.
        found = self.found([unit("1", 0, at="2026-12-24T12:00:00Z")], [linked("FRB1")] + exact)
        self.assertEqual(self.run_it(found)["tiles"]["offers"], {"relinked": 1, "same_price": 2})
        self.assertEqual([tiles(self.root)[f"o-FRA{i}"]["pricing"] for i in (1, 2, 3)], [price(.59), price(.56), price(.56)])
        self.assertEqual(self.run_it(found)["decision"], "unchanged")

    def test_a_hidden_offer_does_not_keep_a_link_away(self):
        hidden = [{"offerId": "o-FRA1", "evseIds": ["FRA1"], "reason": "relocated_unique", "priorStationIds": ["old"], "currentStationIds": ["S1"]}]
        tree(self.root, [offer("FRA1", ["9"]), offer("FRA2", ["2"])], hidden)
        self.run_it(self.found([], [linked("FRA1"), linked("FRA2")]))
        served = lambda root: [e for o in json.loads((root / PATH).read_bytes())["emspOffers"] for e in o["evseIds"]]
        self.assertEqual(served(self.root), ["FRA1"])
        # A global build keeps it while the offer stays hidden, and drops it as soon as the offer is visible again.
        old = json.loads((self.root / DATA).read_bytes())
        manifest = tree(self.candidate, [offer("FRA1", ["9"]), offer("FRA2", ["2"])], hidden)
        self.assertEqual(latest.retain(self.root, self.candidate, old, manifest)["links"], 1)
        self.assertEqual(served(self.candidate), ["FRA1"])
        manifest = tree(self.candidate, [offer("FRA1", ["9"]), offer("FRA2", ["2"])])
        self.assertEqual(latest.retain(self.root, self.candidate, old, manifest)["links"], 0)

    def test_small_tile_batches_wait_but_not_more_than_a_day(self):
        tree(self.root, [offer("FRA1", ["1"]), offer("FRA2", ["2"])])
        self.run_it(self.found([unit("1", 1)], [linked("FRB1")]))
        more = self.found([unit("1", 1), unit("2", 1)], [linked("FRB1")])
        self.assertEqual(self.run_it(more, NOW + dt.timedelta(hours=2))["tiles"]["decision"], "waiting")
        self.assertEqual(self.run_it(more, NOW + dt.timedelta(hours=21))["tiles"]["decision"], "renewed")

    def test_old_links_stay_only_when_already_served(self):
        tree(self.root, [offer("FRA1", ["1"])])
        self.run_it(self.found([], [linked("FRB1"), linked("FRB2"), linked("FRB4")]))
        later = NOW + dt.timedelta(days=9)
        report = self.run_it(self.found([], [linked("FRB1"), linked("FRB2"), linked("FRB4"), linked("FRB3")]), later)
        self.assertEqual(report["links"]["held"], {"extraction_too_old": 1})
        with self.assertRaisesRegex(ValueError, "coverage dropped"):
            self.run_it(self.found([], [linked("FRB3", at="2027-01-02T00:00:00Z")]), later)

    def test_incomplete_price_and_changed_register_are_refused(self):
        tree(self.root, [offer("FRA1", ["1"])])
        broken = self.found([unit("1", 1)], [linked("FRB1", 1), linked("FRB2", 2)])
        broken["tariffs"][1] = {"type": "unknown"}
        report = self.run_it(broken)
        self.assertEqual((report["tiles"]["offers"], report["links"]["chargingPoints"]), ({"new_price_unsettled": 1}, 1))
        self.assertEqual(self.run_it({**broken, "staticSha256": "0" * 64}, apply=False)["decision"], "register_changed")

    def test_a_hidden_offer_is_shown_again_only_where_the_supplier_places_it(self):
        station = lambda sid, code, lat=48.0, kind="AC": [sid, "", "", lat, 2.0, "", "", "", [["", "", kind, "", "", "", [code]]]]
        register = [station("S1", "FRA1"), station("S2", "FRA2"), station("S3", "FRA3", kind="DC"), station("S4", "FRA4"), station("S5", "FRA5")]
        hidden = lambda i, now: {"offerId": f"o-FRA{i}", "evseIds": [f"FRA{i}"], "reason": "relocated_unique", "priorStationIds": ["old"], "currentStationIds": now}
        review = [hidden(1, ["S1"]), hidden(2, ["S2"]), hidden(3, ["S3"]), hidden(4, []), hidden(5, ["S5"])]
        offers = [offer(f"FRA{i}", [str(i)], electroverseLocationPk=site) for i, site in ((1, "9"), (2, "8"), (3, "9"), (4, "9"), (5, "7"))]
        tree(self.root, offers, review, register)
        found = self.found([unit("1", 0), unit("2", 0, site="8"), unit("3", 0), unit("4", 0), unit("5", 0, site="7")], [linked("FRB1")])
        found.update(staticSha256=sha((self.root / STATIC).read_bytes()), positions={"9": [48.0001, 2.0], "8": [48.01, 2.0]})
        # 2 is a kilometre away, 3 is another kind of plug, 4 has no station in the register, 5 has no supplier position.
        report = self.run_it(found)
        self.assertEqual((report["tiles"]["hidden"], report["tiles"]["shownAgain"]), (5, 1))
        left = lambda root: [r["offerId"] for r in json.loads(gzip.decompress((root / REVIEW).read_bytes()))["platforms"]["electroverse"]["review"]]
        self.assertEqual(left(self.root), ["o-FRA2", "o-FRA3", "o-FRA4", "o-FRA5"])
        self.assertEqual(self.run_it(found)["decision"], "unchanged")
        # A global build hides it again: kept visible at the same station, hidden when the register moves it once more.
        old = json.loads((self.root / DATA).read_bytes())
        for now, expected in ((["S1"], ["o-FRA2"]), (["S9"], ["o-FRA1", "o-FRA2"])):
            manifest = tree(self.candidate, offers, [hidden(1, now), hidden(2, ["S2"])], register)
            latest.retain(self.root, self.candidate, old, manifest)
            self.assertEqual(left(self.candidate), expected)

    def test_global_build_keeps_both(self):
        tree(self.root, [offer("FRA1", ["1"]), offer("FRA2", ["2"])])
        self.run_it(self.found([unit("1", 1), unit("2", 1)], [linked("FRB1"), linked("FRB2")]))
        old = json.loads((self.root / DATA).read_bytes())
        # The global build brings the October prices back, one newer offer, and its own offer for FRB2.
        manifest = tree(self.candidate, [offer("FRA1", ["1"]), offer("FRA2", ["2"], .40, checkedAt="2026-12-25T00:00:00Z"), offer("FRB2", ["8"])])
        self.assertEqual(latest.retain(self.root, self.candidate, old, manifest), {"tiles": 1, "links": 1})
        now = tiles(self.candidate)
        self.assertEqual([now[i]["pricing"] for i in ("o-FRA1", "o-FRA2")], [price(.59), price(.40)])
        self.assertEqual([o["evseIds"] for o in json.loads((self.candidate / PATH).read_bytes())["emspOffers"]], [["FRB1"]])
        self.assertTrue(all(sha((self.candidate / p).read_bytes()) == h for p, h in manifest["files"].items()))
        self.assertIsNone(latest.retain(self.root, self.candidate, {**old, "engine": "other"}, manifest))


if __name__ == "__main__":
    unittest.main()
