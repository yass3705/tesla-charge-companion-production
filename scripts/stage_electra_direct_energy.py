#!/usr/bin/env python3
"""Direct prices of Electra's own stations, from the last published Electra reading.

Electra asks the same grid from drivers who pay it directly and from its own app. Its last reading is already matched to
the national register, connector by connector, by stage_electra_latest.py: this script turns those prices into direct
offers. The snapshot of October only serves the connectors the last reading says nothing about.
"""
import argparse
import collections
import copy
import gzip
import json
from pathlib import Path
from stage_v9_collection import sha

SOURCE_ID = "france-electra-direct-exact"
PLATFORM = "snapshot-inputs/FR/platforms/electra/"
INDEX = PLATFORM + "manifest.json"
READING = "latestNationalReceipt"
OLD = "snapshot-inputs/FR/direct/electra_exact_france.json"
OFFERS = "snapshot-inputs/FR/direct/electra_exact_direct_offers.json"
STATIC = "runtime/data/v9/france-static/all.json.gz"
ACCESS = "runtime/data/v9/france-static/manifest.json"
DYNAMIC = "runtime/data/v9/france-irve-dynamic-status.json.gz"
REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
SCOPE_FAMILY = "electra_direct_energy_scope_"
SCOPE_MARKER = SCOPE_FAMILY + "v2"
OPERATOR = "Electra"
SEVERAL = "one_of_several_tariffs"  # given by stage_electra_latest.py: the price of the point is not told


def norm(x):
    return "".join(c for c in str(x).upper() if c not in " *-")


def dump(x):
    return (json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def read(root, files, name):
    b = (root / name).read_bytes()
    if sha(b) != files[name]:
        raise ValueError("signed object differs: " + name)
    return json.loads(gzip.decompress(b) if name.endswith(".gz") else b)


def route_ok(registry):
    found = [s for s in registry.get("sources", []) if s.get("id") == SOURCE_ID]
    if len(found) != 1:
        raise ValueError("missing exact direct runtime source")
    row = found[0]
    if row.get("adapter") != "direct-offer-json" or row.get("path") != "../" + OFFERS or row.get("countries") != ["FR"] or row.get("active") is not True:
        raise ValueError("changed direct runtime source")
    return row


def select_scopes(platform_offers, rows):
    """[(national station, tariff, price, connectors of one kind)] for the connectors Electra operates."""
    place, stations = {}, {}
    for s in rows:
        stations[s[0]] = s
        for g in s[8]:
            for p in g[6]:
                place.setdefault(norm(p), []).append((s[0], g[2], p))
    prices = collections.defaultdict(dict)
    counts = collections.Counter()
    for o in platform_offers:
        if o["metadata"].get("cpo") != OPERATOR or o["metadata"].get("tariffAttributionEvidence") == SEVERAL:
            continue
        for code in o["evseIds"]:
            found = place.get(norm(code), [])
            if len(found) != 1 or stations[found[0][0]][5] != "ELECTRA":
                counts["not one connector of an Electra station"] += 1
                continue
            sid, kind, raw = found[0]
            key = sha(dump(o["pricing"]))
            prices[sid, kind].setdefault(key, (o, []))[1].append(raw)
            counts["read"] += 1
    out = []
    for (sid, kind), found in sorted(prices.items()):
        listed = {norm(p) for _, codes in found.values() for p in codes}
        rest = [p for g in stations[sid][8] if g[2] == kind for p in g[6] if norm(p) not in listed and len(place[norm(p)]) == 1]
        for o, codes in found.values():
            # Electra sets its prices by station and kind of connector: one that its list leaves out has the price of the others.
            same = rest if len(found) == 1 else []
            counts["same station and kind"] += len(same)
            out.append({"station": sid, "kind": kind, "offer": o, "pdcs": sorted({*codes, *same}), "byStation": sorted(same)})
    return out, dict(counts)


def bills_congestion(offer):
    rules = [r for g in offer["pricing"].get("componentGroups") or [offer["pricing"]] for r in g.get("rules") or []]
    return any((r.get("congestionTimePerMinute") or 0) > 0 or any(b[2] > 0 for b in r.get("ocpiCongestionDurationBands") or []) for r in rules)


def compile_overlay(prior, selection, rows, receipt):
    """The prices of the last reading, and what the former offers still say about the other connectors."""
    if prior.get("offers") != prior.get("directOffers"):
        raise ValueError("legacy aliases diverged")
    stations = {s[0]: s for s in rows}
    fresh = {norm(p) for r in selection for p in r["pdcs"]}
    if len(fresh) != sum(len(r["pdcs"]) for r in selection):
        raise ValueError("connector priced twice")
    kept = []
    for o in prior["offers"]:
        meta = o.get("metadata", {})
        sid = meta.get("panStationId")
        if meta.get("scopePolicy") == SCOPE_MARKER:
            continue
        if sid not in stations:
            kept.append(o)
            continue
        listed = o.get("evseIds") or [p for g in stations[sid][8] for p in g[6]]
        rest = sorted({p for p in listed if norm(p) not in fresh})
        if len(rest) == len(set(listed)):
            kept.append(o)
        elif rest:
            kept.append({**copy.deepcopy(o), "evseIds": rest, "verifiedScope": "exact_evse", "metadata": {**meta, "retainedPreviousScope": True}})
    # Two former grids at one station: Electra bills congestion on its fast chargers only, which tells them apart.
    former = collections.defaultdict(list)
    for i, o in enumerate(kept):
        former[o.get("metadata", {}).get("panStationId")].append(i)
    for found in former.values():
        if len(found) == 2 and not any(kept[i].get("connectorKinds") for i in found) and bills_congestion(kept[found[0]]) != bills_congestion(kept[found[1]]):
            for i in found:
                kept[i] = {**kept[i], "connectorKinds": ["DC" if bills_congestion(kept[i]) else "AC"]}
    made = []
    for r in selection:
        o, sid = r["offer"], r["station"]
        meta = o["metadata"]
        made.append({"id": f"electra-direct-exact:{sid}:{meta['tariffId']}:{r['kind'].lower()}:{meta['electraLocationId'][:8]}",
                     "provider": OPERATOR, "kind": "direct", "offerKind": "direct", "subscriptionId": None, "countries": ["FR"], "currency": o["currency"], "sourceId": SOURCE_ID,
                     "stationIds": [sid, "national:FR:" + sid, "irve-station:" + sid], "evseIds": r["pdcs"], "verifiedScope": "exact_evse", "connectorKinds": [r["kind"]],
                     "directOperatorOnly": True, "operatorIds": ["electra"], "pricing": copy.deepcopy(o["pricing"]), "priority": 135,
                     "metadata": {"verified": True, "verifiedScope": "exact_evse", "identityMode": "exact_national_irve_pdc", "source": "Electra direct — dernière grille lue", "collectedAt": meta["checkedAt"],
                                  "publicLocationId": meta["electraLocationId"], "panStationId": sid, "tariffId": meta["tariffId"], "tariffAttributionEvidence": meta["tariffAttributionEvidence"],
                                  **({"pricedByStationAndKind": r["byStation"]} if r["byStation"] else {}), "scopePolicy": SCOPE_MARKER}})
    out = kept + made
    if len({o["id"] for o in out}) != len(out):
        raise ValueError("duplicate offer identity")
    payload = copy.deepcopy(prior)
    payload["offers"] = payload["directOffers"] = out
    payload["stats"]["offers"] = len(out)
    payload["stats"]["nativeExactEnergyScopes"] = {"stationScopes": len(made), "pdcs": len(fresh), "formerOffers": len(kept), "receipt": receipt}
    return payload


def reading(index):
    """What the published platform prices come from."""
    r = index[READING]
    return {"artifactId": r["artifacts"][0], "runId": r["runId"], "generatedAt": r["retrievedAt"], "platformPolicy": r["policy"]}


def apply_candidate(base, manifest, renewals, receipt, candidate, report):
    if report.get("decision") != "qualified" or report.get("publication") is not False or report.get("candidateSha256") != sha(dump(candidate)) or report.get("pdcCount", 0) <= 0:
        raise ValueError("unqualified exact energy candidate")
    # Keep every other public file and ledger entry unmodified.
    old = next(r for r in renewals["sources"] if r.get("id") == SOURCE_ID)
    row = {"id": SOURCE_ID, "countries": ["FR"], "disposition": "partial",
           "selection": {"artifactId": receipt["artifactId"], "runId": receipt["runId"], "collection": "FR:electra_platform", "runtimeSource": SOURCE_ID, "sourceRetrievedAt": receipt["generatedAt"], "disposition": "staged"},
           "served": {**receipt, "source": "FR:electra_platform", "sourceRetrievedAt": receipt["generatedAt"], "state": "partial", "files": {OFFERS: sha(dump(candidate))},
                      "derived": {"policy": SCOPE_MARKER, "stationScopes": report["stationScopes"], "pdcCount": report["pdcCount"], "counts": report["counts"], "platform": report["platform"], "register": report["register"]}}}
    renewals["sources"][renewals["sources"].index(old)] = row
    for name, obj in ((OFFERS, candidate), (RENEWALS, renewals)):
        b = dump(obj)
        (base / name).write_bytes(b)
        manifest["files"][name] = sha(b)
    (base / "data-manifest.json").write_bytes(dump(manifest))
    return {"decision": "applied", "source": SOURCE_ID, "receipt": receipt, "pdcCount": report["pdcCount"], "stationScopes": report["stationScopes"], "files": [OFFERS, RENEWALS, "data-manifest.json"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    pointer, manifest_bytes = json.loads((args.base / "current.json").read_bytes()), (args.base / "data-manifest.json").read_bytes()
    if sha(manifest_bytes) != pointer["manifestSha256"]:
        raise ValueError("wrong signed parent manifest")
    manifest = json.loads(manifest_bytes)
    files = manifest["files"]
    if manifest["engine"] != args.engine:
        raise ValueError("engine mismatch")
    route_ok(read(args.base, files, REGISTRY))
    renewals, index, prior = (read(args.base, files, p) for p in (RENEWALS, INDEX, OFFERS))
    [ledger] = [r for r in renewals["sources"] if r.get("id") == SOURCE_ID]
    served = (ledger.get("served") or {}).get("derived") or {}
    receipt, state = reading(index), {"platform": files[INDEX], "register": files[STATIC]}
    args.out.mkdir(parents=True, exist_ok=True)
    if served.get("policy") == SCOPE_MARKER and all(served.get(k) == v for k, v in state.items()):
        report = {"decision": "already_processed", "receipt": receipt, "publication": False}
    else:
        rows = read(args.base, files, STATIC)
        offers = [o for t in index["tiles"] for o in read(args.base, files, PLATFORM + t["file"])["emspOffers"]]
        selection, counts = select_scopes(offers, rows)
        former = (prior["stats"].get("nativeExactEnergyScopes") or {}).get("pdcs", 0)
        pdcs = sum(len(r["pdcs"]) for r in selection)
        if pdcs < .9 * former:
            raise ValueError(f"far fewer prices than served: {pdcs} after {former}")
        candidate = compile_overlay(prior, selection, rows, receipt)
        report = {"decision": "qualified", "source": SOURCE_ID, "receipt": receipt, "parentRevision": pointer["revision"], "engine": args.engine, "counts": counts, "stationScopes": len(selection), "pdcCount": pdcs,
                  "formerOffers": len(candidate["offers"]) - len(selection), "publication": False, "candidateSha256": sha(dump(candidate)), **state}
        (args.out / "candidate.json").write_bytes(dump(candidate))
        if args.apply:
            report = apply_candidate(args.base, manifest, renewals, receipt, candidate, report)
    (args.out / "report.json").write_bytes(dump(report))
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
