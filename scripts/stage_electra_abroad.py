"""Electra eMSP in the other countries of TCC, from the same weekly reading as France (project owner, 27 December 2026).

The rules are those of France (stage_electra_latest.py): the exact code within one kilometre, else the links of
electra_links.py; several tariffs are told apart with a proof, else every one of them is shown and none is ranked. Prices
are only attached to charging points that TCC already shows. Two differences: a price keeps the currency that Electra
gives, and the Dutch inventory shows its points by power: one of these lines has a price when all its points agree.
A country that fails keeps its served prices and never blocks the others.
"""
import copy, gzip, io, json, math, zipfile
from collections import Counter, defaultdict
from itertools import islice
import stage_electra_latest as france
from abroad_lane import COUNTRIES, Lane, command, key, publish, register, scope, zone
from stage_v9_collection import api, candidates, download, latest_candidates, sha

SOURCE, NAME = "FR:electra_platform", "tcc-v9-electra-abroad"
LANE = Lane("electra-abroad", "Electra eMSP", "electra_abroad_v2", 82, "weekly", "Weekly Electra reading; exact charging point code, else the authorised station links; only points of the national inventories.")
CURRENCIES = {"EUR", "CHF", "GBP"}
MODES = {"exact_national_irve_evse": "exact_national_evse", france.LINKED: "linked_national_station"}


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
        for country in [c for c in COUNTRIES if c + ".ndjson.gz" in manifest["files"]]:  # A country just added is not in older readings.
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
                                     "tariffId": m["tariffId"], "tariffAttributionEvidence": m["tariffAttributionEvidence"] if alone else france.SEVERAL, "checkedAt": stamp, "collectedAt": stamp, "timeZone": zone(country, *found[0][2][:2]),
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
                   "heldPlacesByCurrency": held, "unpriced": not any(p["chargeTariffs"] for p in places), "currencies": Counter(money[p["id"]] for p in places if p["chargeTariffs"]), "energyPrices": prices_of(o for t in tiles.values() for o in t), "unreadGrids": unread(places, [o for t in tiles.values() for o in t]), "detail": summary["detail"]}


def evaluate(base, engine, assets, selection=None):
    art, source, places = newest(selection and selection["artifactId"])
    receipt = {"source": SOURCE, "sourceRetrievedAt": source["generatedAt"], "runId": art["workflow_run"]["id"], "artifactId": art["id"]}
    report = publish(LANE, base, engine, assets, {c: (art["id"], receipt) for c in places}, lambda country, points, lines: compiled(country, places[country], points, source["generatedAt"], lines), france.engine_check)
    return {**report, "artifactId": art["id"]}


if __name__ == "__main__":
    command(evaluate, __doc__)
