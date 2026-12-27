import copy
import gzip
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import stage_electra_direct_energy as d
from retain_electra_direct_energy import retain

READ = "2026-12-25T10:49:01.679Z"


def pricing(kwh, congestion=False):
    band = {"ocpiCongestionDurationBands": [[0, 300, 0], [300, 12300, .5]]} if congestion else {}
    return {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": kwh, "congestionTimePerMinute": 0, **band}]}


def platform(tariff, codes, price, cpo="Electra", place="0a650b39-b871"):
    return {"id": f"electra-platform:{place}:{tariff}", "currency": "EUR", "evseIds": codes, "pricing": price,
            "metadata": {"cpo": cpo, "tariffId": tariff, "electraLocationId": place, "checkedAt": READ, "tariffAttributionEvidence": "single_tariff"}}


def station(sid, ac, dc, operator="ELECTRA"):
    groups = [["ac", "AC", "AC", 22, len(ac), [], ac], ["dc", "DC", "DC", 400, len(dc), [], dc]]
    return [sid, sid, "", 48.8, 2.0, operator, len(ac) + len(dc), [], groups, "2026-12-24", "Electra"]


def former(sid, tariff="t0", congestion=False, **more):
    rule = {"scope": "allDay", "pricePerKwh": .61, "congestionTimePerMinute": .4 if congestion else None}
    return {"id": f"electra-direct-exact:{sid}:{tariff}", "provider": "Electra", "kind": "direct", "stationIds": [sid], "sourceId": d.SOURCE_ID,
            "pricing": {"type": "component_groups", "componentGroups": [{"kind": "a", "rules": [rule]}]}, "metadata": {"panStationId": sid, "collectedAt": "2026-10-20"}, **more}


def world():
    rows = [station("FRX1", ["FR*ELC*EA1", "FRELCEA2"], ["FRELCED1", "FRELCED2"]), station("FRX2", [], ["FRELCED9"]), station("FRX3", ["FRELCEA7"], ["FRELCED7"]), station("FRLIDL", [], ["FRLIDE1"], "LIDL")]
    offers = [platform("t", ["FRELCEA1", "FRELCED1"], pricing(.54, True)), platform("u", ["FRLIDE1"], pricing(.4), cpo="Lidl"), platform("w", ["FRLIDE1", "FRUNKNOWN1"], pricing(.4))]
    # A point given every tariff of its location has no price of its own.
    for tariff, price in (("y", .3), ("z", .5)):
        offers.append(platform(tariff, ["FRELCEA7"], pricing(price)))
        offers[-1]["metadata"]["tariffAttributionEvidence"] = "one_of_several_tariffs"
    old = [former("FRX1"), former("FRX2"), former("FRX3", "slow"), former("FRX3", "fast", True)]
    prior = {"offers": old, "directOffers": copy.deepcopy(old), "stats": {}}
    return rows, offers, prior


def tree(root, rows, offers, prior):
    """A signed public revision that holds just what the script reads."""
    index = {"tiles": [{"file": "t_1.json.gz"}], d.READING: {"artifacts": [9], "runId": 7, "retrievedAt": READ, "policy": "electra_latest_national_v5"}}
    ledger = {"sources": [{"id": d.SOURCE_ID, "countries": ["FR"], "disposition": "runtime_reference_without_current_receipt"}, {"id": "unrelated", "served": {"state": "accepted"}}]}
    registry = {"sources": [{"id": d.SOURCE_ID, "adapter": "direct-offer-json", "path": "../" + d.OFFERS, "countries": ["FR"], "active": True}]}
    files = {d.OFFERS: d.dump(prior), d.RENEWALS: d.dump(ledger), d.REGISTRY: d.dump(registry), d.INDEX: d.dump(index), d.STATIC: gzip.compress(d.dump(rows)), d.PLATFORM + "t_1.json.gz": gzip.compress(d.dump({"emspOffers": offers}))}
    for name, body in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(body)
    sign(root, {"engine": "e", "files": {n: d.sha(b) for n, b in files.items()}})
    return files


def sign(root, manifest):
    (root / "data-manifest.json").write_bytes(d.dump(manifest))
    (root / "current.json").write_bytes(d.dump({"revision": "a" * 40, "manifestSha256": d.sha(d.dump(manifest))}))


def run(root, *more):
    done = subprocess.run([sys.executable, str(ROOT / "scripts/stage_electra_direct_energy.py"), "--base", str(root), "--out", str(root / "out"), "--engine", "e", *more], capture_output=True, text=True)
    return done, json.loads((root / "out/report.json").read_bytes()) if done.returncode == 0 else None


class ElectraDirect(unittest.TestCase):
    def test_prices_of_electra_connectors_only(self):
        rows, offers, _ = world()
        chosen, counts = d.select_scopes(offers, rows)
        self.assertEqual([(r["station"], r["kind"], r["pdcs"], r["byStation"]) for r in chosen], [("FRX1", "AC", ["FR*ELC*EA1", "FRELCEA2"], ["FRELCEA2"]), ("FRX1", "DC", ["FRELCED1", "FRELCED2"], ["FRELCED2"])])
        self.assertEqual(counts, {"read": 2, "same station and kind": 2, "not one connector of an Electra station": 2})

    def test_two_prices_of_one_kind_are_never_extended(self):
        rows, _, _ = world()
        rows[0][8][1][6].append("FRELCED3")
        chosen, _ = d.select_scopes([platform("t", ["FRELCED1"], pricing(.54)), platform("v", ["FRELCED2"], pricing(.49))], rows)
        self.assertEqual(sorted((r["pdcs"], r["byStation"]) for r in chosen), [(["FRELCED1"], []), (["FRELCED2"], [])])

    def test_connector_registered_twice_gets_nothing(self):
        rows, offers, _ = world()
        rows[1][8][1][6].append("FRELCED1")
        chosen, _ = d.select_scopes(offers, rows)
        self.assertEqual([(r["station"], r["kind"]) for r in chosen], [("FRX1", "AC")])

    def test_former_prices_keep_the_other_connectors(self):
        rows, offers, prior = world()
        prior["offers"][0]["evseIds"] = ["FRELCED1", "FRELCED2", "FRGONE"]
        prior["directOffers"] = copy.deepcopy(prior["offers"])
        before = copy.deepcopy(prior)
        chosen, _ = d.select_scopes(offers, rows)
        made = d.compile_overlay(prior, chosen, rows, {"artifactId": 9})
        self.assertEqual(prior, before)
        by = {o["id"]: o for o in made["offers"]}
        self.assertEqual(by["electra-direct-exact:FRX1:t0"]["evseIds"], ["FRGONE"])
        self.assertEqual(by["electra-direct-exact:FRX2:t0"], before["offers"][1])
        # Two former grids at one station: the one that bills congestion belongs to the fast chargers.
        self.assertEqual((by["electra-direct-exact:FRX3:slow"]["connectorKinds"], by["electra-direct-exact:FRX3:fast"]["connectorKinds"]), (["AC"], ["DC"]))
        fresh = by["electra-direct-exact:FRX1:t:dc:0a650b39"]
        self.assertEqual((fresh["pricing"], fresh["evseIds"], fresh["connectorKinds"], fresh["operatorIds"]), (pricing(.54, True), ["FRELCED1", "FRELCED2"], ["DC"], ["electra"]))
        self.assertEqual((fresh["metadata"]["collectedAt"], fresh["metadata"]["pricedByStationAndKind"]), (READ, ["FRELCED2"]))
        self.assertNotIn("electraDirectCongestionUnverified", fresh["metadata"])
        # A later run replaces its own offers instead of adding to them.
        self.assertEqual(d.compile_overlay(made, chosen, rows, {"artifactId": 9})["offers"], made["offers"])

    def test_publication_and_next_run(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            files = tree(root, *world())
            done, report = run(root)
            self.assertEqual((report["decision"], report["publication"], report["pdcCount"], report["stationScopes"]), ("qualified", False, 4, 2), done.stderr)
            self.assertEqual({n: (root / n).read_bytes() for n in files}, files)
            self.assertEqual(run(root, "--apply")[1]["decision"], "applied")
            manifest = json.loads((root / "data-manifest.json").read_bytes())
            self.assertEqual({n for n in files if manifest["files"][n] != d.sha(files[n])}, {d.OFFERS, d.RENEWALS})
            sources = json.loads((root / d.RENEWALS).read_bytes())["sources"]
            self.assertEqual(sources[1], {"id": "unrelated", "served": {"state": "accepted"}})
            self.assertEqual((sources[0]["served"]["derived"]["policy"], sources[0]["served"]["artifactId"]), (d.SCOPE_MARKER, 9))
            sign(root, manifest)
            self.assertEqual(run(root)[1]["decision"], "already_processed")
            # A reading that lost most prices stops there.
            rows, offers, _ = world()
            body = gzip.compress(d.dump({"emspOffers": offers[1:]}))
            (root / d.PLATFORM / "t_1.json.gz").write_bytes(body)
            index = {**json.loads(files[d.INDEX]), "changed": True}
            (root / d.INDEX).write_bytes(d.dump(index))
            manifest["files"].update({d.PLATFORM + "t_1.json.gz": d.sha(body), d.INDEX: d.sha(d.dump(index))})
            sign(root, manifest)
            done, _ = run(root)
            self.assertIn("far fewer prices", done.stderr)

    def test_altered_input_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            tree(root, *world())
            (root / d.STATIC).write_bytes(gzip.compress(b"[]"))
            self.assertIn("signed object differs", run(root)[0].stderr)

    def test_global_build_keeps_the_served_prices(self):
        for policy in ("v1", "v2"):
            with tempfile.TemporaryDirectory() as folder:
                root = pathlib.Path(folder)
                rows, offers, prior = world()
                files = tree(root, rows, offers, prior)
                run(root, "--apply")
                served = {n: (root / n).read_bytes() for n in (d.OFFERS, d.RENEWALS, d.REGISTRY)}
                ledger = json.loads(served[d.RENEWALS])
                ledger["sources"][0]["served"]["derived"]["policy"] = d.SCOPE_FAMILY + policy
                served[d.RENEWALS] = d.dump(ledger)
                signed = {n: d.sha(b) for n, b in served.items()}
                # The global build comes with the former prices and a newer line for another source.
                incoming = {"sources": [json.loads(files[d.RENEWALS])["sources"][0], {"id": "unrelated", "served": {"state": "newer"}}]}
                (root / d.OFFERS).write_bytes(files[d.OFFERS])
                (root / d.RENEWALS).write_bytes(d.dump(incoming))
                candidate = {n: d.sha((root / n).read_bytes()) for n in served}
                self.assertEqual(set(retain(root, signed, candidate, served.__getitem__)), {d.OFFERS, d.RENEWALS})
                self.assertEqual((root / d.OFFERS).read_bytes(), served[d.OFFERS])
                kept = json.loads((root / d.RENEWALS).read_bytes())["sources"]
                self.assertEqual((kept[0], kept[1]["served"]["state"]), (ledger["sources"][0], "newer"))


if __name__ == "__main__":
    unittest.main()
