"""Electra eMSP in the other countries of TCC, from the same weekly reading as France (project owner, 27 December 2026).

The rules are those of France (stage_electra_latest.py): the exact code within one kilometre, else the links of
electra_links.py; several tariffs are told apart with a proof, else every one of them is shown and none is ranked. Prices
are only attached to charging points that TCC already shows. Two differences: a price keeps the currency that Electra
gives, and the Dutch inventory shows its points by power: one of these lines has a price when all its points agree.
A country that fails keeps its served prices and never blocks the others.
"""
import argparse, copy, gzip, io, json, math, re, shutil, subprocess, tempfile, zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
import stage_electra_latest as france
from stage_v9_collection import api, candidates, download, latest_candidates, sha, utc, verified_files
from stage_verified_uk_pcpr import encode, verified_file

POLICY, SOURCE, NAME = "electra_abroad_v1", "FR:electra_platform", "tcc-v9-electra-abroad"
COUNTRIES = ("BE", "CH", "DE", "ES", "GB", "IT", "NL")
DATA, POINTER = "data-manifest.json", "current.json"
REGISTRY, RENEWALS = "runtime/data/v9/source-registry.json", "snapshot-inputs/source-renewals.json"
ROOT, ID = "runtime/data/v9/electra-abroad/", "electra-abroad"
DUTCH, DUTCH_RECEIPT = "data/national/netherlands_dotnl/normalized.json.gz", "snapshot-inputs/NL/source-receipt.json"
CURRENCIES = {"EUR", "CHF", "GBP"}
MODES = {"exact_national_irve_evse": "exact_national_evse", france.LINKED: "linked_national_station"}
CODE = re.compile(r"[A-Z]{2}[A-Z0-9]{3}[A-Z0-9]{2,}")
key = lambda x: re.sub("[^A-Z0-9]", "", str(x or "").upper())
source_id = lambda country: f"{ID}-{country.lower()}"
folder = lambda country: f"{ROOT}{country}/"


def route(country):
    root = folder(country).removeprefix("runtime/")
    return {"id": source_id(country), "label": f"Electra eMSP {country}", "adapter": "direct-offer-sharded-v1", "manifest": root + "manifest.json", "root": root, "countries": [country],
            "capabilities": ["tariff"], "priority": {"tariff": 82}, "refresh": "weekly", "active": True, "optional": True,
            "policy": "Weekly Electra reading; exact charging point code, else the authorised station links; only points of the national inventories."}


def usable(manifest):
    """Every page of the list was read, and the list moved by a few places only meanwhile: the rule of the French reading."""
    c = manifest.get("coverage") or {}
    drift = max(2, math.ceil((c.get("initialTotal") or 0) * .001))
    return (manifest.get("schemaVersion") == 1 and manifest.get("dataset") == "electra-platform-abroad" and c.get("pagesExpected", 0) > 0 and c.get("pagesRead") == c.get("pagesExpected")
            and c.get("duplicates", 99999) <= drift and isinstance(c.get("terminalTotal"), int) and abs(c.get("uniqueLocations", 0) - c["terminalTotal"]) <= drift)


def reading(raw, art):
    """(manifest, country -> places) of one verified archive."""
    if len(raw) != art["size_in_bytes"] or "sha256:" + sha(raw) != art["digest"]:
        raise ValueError("Archive size or digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifest = json.loads(z.read("manifest.json"))
        if not usable(manifest):
            raise ValueError(f"reading not complete: {manifest.get('coverage')}")
        places = {}
        for country in COUNTRIES:
            body = z.read(country + ".ndjson.gz")
            if sha(body) != manifest["files"][country + ".ndjson.gz"]:
                raise ValueError("place file differs: " + country)
            rows = [json.loads(line) for line in gzip.decompress(body).splitlines() if line]
            ids, twice = Counter(p["id"] for p in rows), set(manifest.get("duplicatedIds") or [])
            places[country] = [p for p in rows if ids[p["id"]] == 1 and p["id"] not in twice]
    return manifest, places


def newest(artifact=None):
    found = islice(latest_candidates(SOURCE, artifact_name=NAME), 3) if artifact is None else candidates([api(f"/artifacts/{int(artifact)}")], SOURCE, lambda run: api(f"/runs/{int(run)}"), artifact_name=NAME)
    refused = []
    for art in found:
        try:
            return art, *reading(download(art["id"]), art)
        except (ValueError, KeyError) as error:
            refused.append(f"{art['id']}: {error}")
    raise ValueError(f"no usable Electra reading: {refused}")


def dutch(artifact):
    """station -> [(code, {(kind, kW)})]: the points behind the lines of the served Dutch inventory."""
    art = api(f"/artifacts/{int(artifact)}")
    payload = verified_files(download(art["id"]), "NL:dotnl", art)[1]
    return dutch_points(json.loads(gzip.decompress(payload[DUTCH]))["stations"])


def dutch_points(stations):
    fast = lambda c: str(c.get("powerType")).upper() == "DC" or any(w in str(c.get("standard")).upper() for w in ("CHADEMO", "COMBO", "CCS"))
    return {s["stationId"]: [(e.get("evseId"), {("DC" if fast(c) else "AC", round(max(.1, float(c.get("powerKw") or 11)), 1)) for c in e.get("connectors") or []}) for e in s.get("evses") or []] for s in stations}


def register(points, codes, lines=None):
    """(rows in the form of the French register, code -> what the site calls this point). codes: those that Electra gives."""
    rows, target, unnamed = [], {}, 0
    for ident, name, address, lat, lon, operator, evses in points:
        groups = defaultdict(list)
        if lines is not None:
            shown = defaultdict(list)
            for evse, _, plugs in evses:
                for kind, power in plugs:
                    shown[kind, round(power, 1)].append(evse)
            for raw, plugs in lines.get(ident.removeprefix("NL:national:"), ()):
                if CODE.fullmatch(key(raw)) and len(plugs) == 1 and (plug := next(iter(plugs))) in shown:
                    groups[plug].append(key(raw))
                    target[key(raw)] = ((ident, *plug), tuple(sorted(set(shown[plug]))))
        else:
            for evse, aliases, plugs in evses:
                named = [k for k in map(key, (evse, *aliases)) if CODE.fullmatch(k)]
                raw = next((k for k in named if k in codes), named[0] if named else None)
                if raw is None:  # a point without an international code can still be linked through its station
                    unnamed += 1
                    raw = f"TCC{unnamed}"
                target[raw] = (None, (evse,))
                for kind, power in {(k, p) for k, p in plugs if p > 0}:
                    groups[kind, power].append(raw)
        if groups:
            rows.append([ident, name, address, lat, lon, operator, None, None, [[None, None, k, p, len(found), [], found] for (k, p), found in sorted(groups.items())]])
    return rows, target


def in_euros(places):
    """The same places written in euros, as the compiler expects, with the true currency of each one."""
    out, money, held = [], {}, 0
    for p in places:
        found = {str(t.get("currency") or "EUR").upper() for t in p.get("chargeTariffs") or []}
        if len(found) > 1 or found - CURRENCIES:
            held += 1
            continue
        money[p["id"]] = next(iter(found), "EUR")
        clean = [{**e, "evseId": key(e.get("evseId"))} for e in p.get("evses") or []]
        out.append({**p, "evses": clean, "chargeTariffs": [{**t, "currency": "EUR"} for t in p.get("chargeTariffs") or []]})
    return out, money, held


ZONES = {"BE": "Europe/Brussels", "CH": "Europe/Zurich", "DE": "Europe/Berlin", "ES": "Europe/Madrid", "GB": "Europe/London", "IT": "Europe/Rome", "NL": "Europe/Amsterdam"}


def zone(country, lat):
    """Local time, which the price grids need and which the page does not know in every country."""
    return "Atlantic/Canary" if country == "ES" and lat < 30 else ZONES[country]


def scope(station, evses):
    """Dutch lines have the same names in every station ("dotnl-0-ac-11_0"): such a price is told by station, current and power."""
    return {"stationIds": [station[0]], "connectorKinds": [station[1]], "minPowerKw": station[2], "maxPowerKw": station[2]} if station else {"evseIds": evses}


def free(place):
    """The only tariff of the place says that energy is free."""
    tariffs = place.get("chargeTariffs") or []
    return len(tariffs) == 1 and any(c.get("type") == "ENERGY" and c.get("price") == 0 for e in tariffs[0].get("elements") or [] for c in e.get("priceComponents") or [])


def gathered(country, made, target, rows, money, places, stamp):
    """One offer per place and price, for all its points. made: the offers of the French compiler, one per point."""
    where = {raw: (r[3], r[4]) for r in rows for g in r[8] for raw in g[6]}
    by_place, points, stats = {p["id"]: p for p in places}, defaultdict(list), Counter()
    for offers in made.values():
        for o in offers:
            points[target[o["evseIds"][0]]].append(o)
    groups = defaultdict(list)
    price = lambda o: json.dumps([money[o["metadata"]["electraLocationId"]], france.plain(o["pricing"])])
    for (station, evses), offers in points.items():
        told = [o for o in offers if o["metadata"]["tariffAttributionEvidence"] != france.SEVERAL]
        chosen = {price(o): o for o in sorted(told or offers, key=lambda o: o["id"], reverse=True)}
        if len(chosen) > france.MOST:
            stats["held more than four prices"] += 1
            continue
        at = where[offers[0]["evseIds"][0]]
        alone = len(chosen) == 1 and bool(told)
        stats["points with one price" if alone else "points with several prices"] += len(evses)
        groups[station, alone, math.floor(at[0] * 4), math.floor(at[1] * 4), tuple(sorted((o["metadata"]["electraLocationId"], k) for k, o in chosen.items()))].append((evses, chosen, at))
    tiles = defaultdict(list)
    for (station, alone, a, b, _), found in groups.items():
        evses = sorted({e for x, _, _ in found for e in x})
        for o in found[0][1].values():
            m, pricing = o["metadata"], copy.deepcopy(o["pricing"])
            for r in pricing["rules"]:
                r["currency"] = money[m["electraLocationId"]]
            made_one = {"id": f"electra-emsp:{country}:{m['electraLocationId']}:{sha(json.dumps([station, evses, m['tariffId']]).encode())[:12]}", "provider": "Electra", "countries": [country],
                        "currency": money[m["electraLocationId"]], "priority": 82, **scope(station, evses), "pricing": pricing,
                        "metadata": {"verified": True, "verifiedScope": "station_power" if station else m["verifiedScope"], "identityMode": MODES[m["identityMode"]], "electraLocationId": m["electraLocationId"], "cpo": m["cpo"], "source": m["source"],
                                     "tariffId": m["tariffId"], "tariffAttributionEvidence": m["tariffAttributionEvidence"] if alone else france.SEVERAL, "checkedAt": stamp, "collectedAt": stamp, "timeZone": zone(country, found[0][2][0]),
                                     **({"associationEvidence": m["associationEvidence"]} if m.get("associationEvidence") else {}),
                                     **({"verifiedZeroEnergy": True} if free(by_place[m["electraLocationId"]]) else {})}}
            tiles[f"t_{a}_{b}"].append(made_one)
    ids = Counter(o["id"] for t in tiles.values() for o in t)
    if any(n > 1 for n in ids.values()):
        raise ValueError("offer id used twice")
    return tiles, stats


def prices_of(offers, count=12):
    """Per operator, the energy prices most often asked: what a reader compares with the official price pages."""
    seen = defaultdict(Counter)
    for o in offers:
        seen[o["metadata"]["cpo"]]["/".join(str(x) for x in sorted({r["pricePerKwh"] for r in o["pricing"]["rules"] if r.get("pricePerKwh")}))] += 1
    return {str(cpo): dict(found.most_common(3)) for cpo, found in sorted(seen.items(), key=lambda x: -sum(x[1].values()))[:count]}


def unread(places, offers):
    """Published grids that a long stay cannot bill, as Electra writes them."""
    wanted = {(o["metadata"]["electraLocationId"], o["metadata"]["tariffId"]): o["metadata"]["cpo"] for o in offers if any(r.get("afterMinutesRate") and not r.get("afterMinutesComponent") for r in o["pricing"].get("rules") or [])}
    seen = {}
    for p in places:
        for t in p["chargeTariffs"]:
            if cpo := wanted.get((p["id"], t.get("chargeTariffId"))):
                seen.setdefault((cpo, json.dumps(t.get("elements"))), None)
    return [[cpo, json.loads(e)] for cpo, e in list(seen)[:4]]


def compiled(country, places, points, stamp, lines=None):
    """(offers by tile, summary) of one country."""
    places, money, held = in_euros(places)
    rows, target = register(points, {e["evseId"] for p in places for e in p["evses"]}, lines)
    made, _, summary = france.compile_electra(places, dict.fromkeys((p["id"] for p in places), stamp), rows, [])
    tiles, stats = gathered(country, made, target, rows, money, places, stamp)
    known = {raw for r in rows for g in r[8] for raw in g[6]}
    codes = {e["evseId"] for p in places for e in p["evses"] if e["evseId"]}
    return tiles, {"places": len(places), "codes": len(codes), "codesInInventory": len(codes & known), "offers": sum(map(len, tiles.values())), "points": stats["points with one price"], "pointsWithSeveralPrices": stats["points with several prices"],
                   "heldPlacesByCurrency": held, "currencies": Counter(money[p["id"]] for p in places if p["chargeTariffs"]), "energyPrices": prices_of(o for t in tiles.values() for o in t), "unreadGrids": unread(places, [o for t in tiles.values() for o in t]), "detail": summary["detail"]}


def pack(doc):
    return gzip.compress(encode(doc), 9, mtime=0)


def files_of(country, tiles, summary, receipt):
    files, listed = {}, []
    for name, offers in sorted(tiles.items()):
        body = pack({"schemaVersion": 1, "country": country, "emspOffers": sorted(offers, key=lambda o: o["id"])})
        a, b = map(int, name[2:].split("_"))
        files[f"{folder(country)}{name}.json.gz"] = body
        listed.append({"id": name, "file": name + ".json.gz", "minLat": a / 4, "maxLat": (a + 1) / 4, "minLon": b / 4, "maxLon": (b + 1) / 4, "count": len(offers), "bytes": len(body), "sha256": sha(body)})
    files[folder(country) + "manifest.json"] = encode({"schemaVersion": 1, "country": country, "generatedAt": receipt["sourceRetrievedAt"], "offerCount": summary["offers"], "tiles": listed, "receipt": receipt, "summary": summary})
    return files


def connect(registry, renewals, receipts):
    """The registry rows and the date shown at the bottom of the page."""
    mine = {source_id(c) for c in receipts}
    registry["sources"] = [*(r for r in registry["sources"] if r["id"] not in mine), *(route(c) for c in sorted(receipts))]
    oldest = min(receipts.values(), key=lambda r: utc(r["sourceRetrievedAt"]))
    renewals["sources"] = [*(r for r in renewals["sources"] if r["id"] != ID), {"id": ID, "countries": sorted(receipts), "disposition": "accepted", "operatorReceipts": {ID: {"policy": POLICY, "countries": receipts}},
                           "served": {"source": "Electra eMSP hors de France", "sourceRetrievedAt": oldest["sourceRetrievedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}}]


def served_receipts(renewals):
    state = next((r for r in renewals["sources"] if r["id"] == ID), {}).get("operatorReceipts", {}).get(ID) or {}
    return state.get("countries", {}), state.get("policy")


def points_of(assets, base, country):
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "points.json"
        done = subprocess.run(["node", "--max-old-space-size=3500", "scripts/abroad_points.cjs", str(assets), str(base), country, str(out)], text=True, capture_output=True)
        if done.returncode:
            raise ValueError("inventory: " + done.stderr[-800:])
        return json.loads(out.read_bytes())


def reached(assets, base, country):
    done = subprocess.run(["node", "--max-old-space-size=3500", "scripts/abroad_points.cjs", str(assets), str(base), country, "--lane", source_id(country)], text=True, capture_output=True)
    if done.returncode:
        raise ValueError("lane: " + done.stderr[-800:])
    return json.loads(done.stdout)


def evaluate(base, engine, assets, selection=None):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    renewals, registry = json.loads(read(RENEWALS)), json.loads(read(REGISTRY))
    receipts, policy = served_receipts(renewals)
    receipts = dict(receipts) if policy == POLICY else {}
    art, source, places = newest(selection and selection["artifactId"])
    stamp, report, before = source["generatedAt"], {}, dict(manifest["files"])
    if any(utc(r["sourceRetrievedAt"]) > utc(stamp) for r in receipts.values()):
        return {"decision": "unchanged", "publication": False, "reason": "older than the served reading"}
    with ThreadPoolExecutor(3) as pool:
        inventories = dict(zip(COUNTRIES, pool.map(lambda c: points_of(assets, base, c), COUNTRIES)))
    changed = []
    for country in COUNTRIES:
        prior = receipts.get(country)
        inventory = sha(json.dumps(inventories[country], sort_keys=True).encode())
        if prior and prior["artifactId"] == art["id"] and prior["inventorySha256"] == inventory:
            report[country] = {"decision": "unchanged"}
            continue
        try:
            lines = dutch(json.loads(read(DUTCH_RECEIPT))["artifactId"]) if country == "NL" else None
            tiles, summary = compiled(country, places[country], inventories[country], stamp, lines)
            if not summary["currencies"] and not prior:
                report[country] = {"decision": "no_price", "places": summary["places"], "reason": "Electra shows these places without any price"}
                continue
            if not summary["points"] or prior and summary["points"] < .9 * prior["points"]:
                raise ValueError(f"far fewer prices than served: {summary}")
            summary["engine"] = france.engine_check(tiles)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            report[country] = {"decision": "kept", "reason": f"{type(error).__name__}: {error}"[:1500]}
            continue
        receipts[country] = {"source": SOURCE, "sourceRetrievedAt": stamp, "runId": art["workflow_run"]["id"], "artifactId": art["id"], "inventorySha256": inventory, "points": summary["points"]}
        old = [p for p in manifest["files"] if p.startswith(folder(country))]
        for p in old:
            del manifest["files"][p]
        shutil.rmtree(base / folder(country), ignore_errors=True)
        for p, body in files_of(country, tiles, summary, receipts[country]).items():
            if len(body) > 20_000_000:
                raise ValueError("tile too large: " + p)
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            (base / p).write_bytes(body)
            manifest["files"][p] = sha(body)
        changed.append(country)
        report[country] = {"decision": "renewed", **summary}
    if not changed:
        return {"decision": "unchanged", "publication": False, "artifactId": art["id"], "countries": report}
    connect(registry, renewals, receipts)
    for p, doc in ((REGISTRY, registry), (RENEWALS, renewals)):
        (base / p).write_bytes(encode(doc))
        manifest["files"][p] = sha(encode(doc))
    manifest["files"] = dict(sorted(manifest["files"].items()))
    (base / DATA).write_bytes(encode(manifest))
    moved = sorted(p for p in {*before, *manifest["files"]} if before.get(p) != manifest["files"].get(p))
    if any(not p.startswith(ROOT) and p not in (REGISTRY, RENEWALS) for p in moved):
        raise ValueError("publication scope")
    # Read again by the engine of the site: every price must reach the points it was made for.
    with ThreadPoolExecutor(3) as pool:
        for country, seen in zip(changed, pool.map(lambda c: reached(assets, base, c), changed)):
            told = report[country]["points"] + report[country]["pointsWithSeveralPrices"]
            if not .98 * told <= seen["points"] <= 1.02 * told:
                raise ValueError(f"{country}: {seen} instead of {told} points")
            report[country]["seenBySite"] = seen
    return {"decision": "accepted", "publication": False, "artifactId": art["id"], "retrievedAt": stamp, "countries": report, "changedPaths": len(moved), "parentRevision": pointer["revision"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply"))
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    print(json.dumps(evaluate(a.base, a.engine, a.assets, chosen), sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
