"""Stations of the countries read from their open lists (Data Lab, open_national_lists.py): Luxembourg and Portugal.

One reading a day gives the places, the points, their current, power and opening hours. No status comes from here; the
prices of the Portuguese register are kept beside, as written, for abroad_official_cards.py which knows how to read them. A point without a power, or whose code is already used elsewhere, is held and counted; nothing is guessed.
"""
import argparse, gzip, json, math, re
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
from abroad_lane import points_of
from stage_v9_collection import api, candidates, latest_candidates, download, verified_files, sha, utc
from stage_verified_uk_pcpr import encode, family, verified_file

POLICY = "open_national_v1"
WORKFLOW = ".github/workflows/open-national-daily.yml"
REGISTRY, RENEWALS = "runtime/data/v9/source-registry.json", "snapshot-inputs/source-renewals.json"
DATA, POINTER = "data-manifest.json", "current.json"
# country: (folder, identity of the source, name in the footer, [(south, north, west, east)], smallest number of stations)
COUNTRIES = {
    "LU": ("luxembourg-static", "luxembourg-national", "Listes nationales du Luxembourg (data.public.lu)", [(49.44, 50.19, 5.73, 6.54)], 600),
    # Mainland, Madeira, Azores.
    "PT": ("portugal-static", "portugal-national", "Registre national du Portugal (MOBI.E)", [(36.8, 42.3, -9.7, -6.1), (32.3, 33.3, -17.4, -16.1), (36.8, 39.9, -31.5, -24.8)], 7000),
}
SOURCE = lambda country: f"{country}:open_national"
FOLDER = lambda country: f"runtime/data/v9/{COUNTRIES[country][0]}/"
ROW = lambda country: COUNTRIES[country][1]
PRICES = lambda country: FOLDER(country) + "register-prices.json.gz"
# The Portuguese register writes companies; the page shows the name on the charger.
TRADE = [(r"EDP Comercial", "EDP"), (r"Galp ?(Power|geste|\\|)", "Galp"), (r"Powerdot", "Powerdot"), (r"Atlante", "Atlante"), (r"Modelo Continente", "Continente"), (r"Iberdrola", "Iberdrola"), (r"Repsol", "Repsol"),
         (r"Helexia", "Helexia"), (r"Mota-Engil", "Mota-Engil Renewing"), (r"Prio\b", "Prio"), (r"IONITY", "IONITY"), (r"EMEL", "EMEL"), (r"DTE\b", "DTE"), (r"Enable Mobility", "Enable Mobility"), (r"Moeve|Cepsa", "Moeve"), (r"Tesla", "Tesla")]
NAMELESS = "Opérateur non précisé"
squeezed = lambda value: re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def operator(place, country="LU"):
    """Chargy writes in the name of a place whether it is a fast one, or one of a partner."""
    if place["operator"] == "Chargy":
        found = re.match(r"(superchargy|chargy ok)\b", place["name"], re.I)
        return {"superchargy": "SuperChargy", "chargy ok": "Chargy OK"}[found[1].lower()] if found else "Chargy"
    if country == "PT":
        name = place["operator"].strip()
        short = re.sub(r"[ ,]+(Unipessoal,? ?)?(Lda|S\.? ?A|E\.M\.,? S\.A|EM|LTDA)\.?$", "", name, flags=re.I).strip(" ,")
        return next((shown for start, shown in TRADE if re.match(start, name, re.I)), short) or NAMELESS
    return place["operator"]


def shown(country, places):
    """{place: (operator, name)} for the page. In Portugal a place can be without operator, or named by its code alone: the three
    letters of the operator in the codes of its points settle the first, the operator and the town replace the second."""
    first = lambda place: operator(place, country)
    if country != "PT":
        return {id(p): (first(p), p["name"]) for p in places}
    letters = lambda place: next((m[1] for p in place["points"] if (m := re.match(r"PT\*?([A-Z0-9]{3})\*?E", p.get("code") or ""))), None)
    names = defaultdict(Counter)
    for place in places:
        if place["operator"].strip():
            names[letters(place)][first(place)] += 1
    names.pop(None, None)
    out = {}
    for place in places:
        known = names.get(letters(place))
        who = known.most_common(1)[0][0] if known else first(place)
        coded = place["name"] in ("", place["id"]) or re.fullmatch(r"[A-Z0-9]+([-_ ]?[A-Z]*\d+)+", place["name"])
        out[id(place)] = who, f"{who} {place['city']}".strip() if coded and who != NAMELESS else place["name"]
    return out


def where(place):
    town = f"{place['postcode'].removeprefix('L-').strip()} {place['city']}".strip()
    return place["address"] if town and town in place["address"] else ", ".join(x for x in (place["address"], town) if x)


def compiled(country, doc):
    """(rows of the site, what is held, prices written for a point). Same input, same rows."""
    rows, held, used, prices, at = [], Counter(), {}, {}, doc["retrievedAt"]
    called = shown(country, doc["places"])
    for place in sorted(doc["places"], key=lambda p: (p["part"], p["id"])):
        name, title = called[id(place)]
        if name.upper().startswith("TESLA"):  # Superchargers have their own source.
            held["Tesla places"] += 1
            continue
        if not name or not place["id"] or not any(a <= place["lat"] <= b and c <= place["lon"] <= d for a, b, c, d in COUNTRIES[country][3]):
            held["places without operator or outside the country"] += 1
            continue
        plugs = []
        for point in place["points"]:
            code, known = point.get("code") or point.get("number"), [p for p in point["plugs"] if p[2] > 0]
            if not code or not known:
                held["points without power" if code else "points without code"] += 1
            elif squeezed(code) in used:
                held["points written twice"] += 1
            else:
                used[squeezed(code)] = place["id"]
                _, kind, power = max(known, key=lambda p: p[2])  # Several plugs on one point: one car at a time, the fastest is told.
                if point.get("prices"):
                    prices[code] = point["prices"]
                plugs.append([code, f"{name} · {code}", kind, power, 1, [], [code]])
        if not plugs:
            held["places without a point left"] += 1
            continue
        rows.append([place["id"], title or name, where(place), round(place["lat"], 6), round(place["lon"], 6), name, len(plugs), place["hours"] or [], plugs, at, "unknown", name])
    if len({r[0] for r in rows}) != len(rows):
        raise ValueError("two places with one identity")
    kept = {code for r in rows for code, *_ in r[8]}
    return rows, dict(sorted(held.items())), {code: p for code, p in sorted(prices.items()) if code in kept}


def written(country, rows, doc, prices):
    """The tiles of the map, the whole list and their index."""
    pack = lambda rs: gzip.compress(json.dumps(rs, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0)
    files, listed, grid = {FOLDER(country) + "all.json.gz": pack(rows)}, [], defaultdict(list)
    if prices:
        files[PRICES(country)] = pack(prices)
    for r in rows:
        grid[math.floor(r[3]), math.floor(r[4])].append(r)
    for (la, lo), rs in sorted(grid.items()):
        name = f"tile_{la}_{lo}.json.gz"
        files[FOLDER(country) + name] = pack(rs)
        listed.append({"file": name, "minLat": la, "maxLat": la + 1, "minLon": lo, "maxLon": lo + 1, "stationCount": len(rs)})
    files[FOLDER(country) + "manifest.json"] = encode({"schemaVersion": 4, "country": country, "generatedAt": doc["retrievedAt"], "source": doc["attribution"], "stationCount": len(rows),
                                                       "evseCount": sum(r[6] for r in rows), "allFile": "all.json.gz", "tiles": listed})
    return files


def connect(registry, renewals, country, state):
    """The source in the registry, and its date at the bottom of the page."""
    root, name = FOLDER(country).removeprefix("runtime/"), ROW(country)
    registry["sources"] = [*(s for s in registry["sources"] if s["id"] != name), {
        "active": True, "adapter": "national-compact-v4", "capabilities": ["inventory", "connectors", "access"], "countries": [country], "excludeOperatorIds": ["tesla"], "id": name, "label": COUNTRIES[country][2],
        "manifest": root + "manifest.json", "root": root, "priority": {"access": 60, "connectors": 65, "identity": 60, "status": 0, "tariff": 0}, "refresh": "daily-public-national-snapshot"}]
    renewals["sources"] = [*(r for r in renewals["sources"] if r["id"] != name), {
        "id": name, "countries": [country], "disposition": "accepted", "operatorReceipts": {name: state},
        "served": {"source": COUNTRIES[country][2], "sourceRetrievedAt": state["retrievedAt"], "runId": state["runId"], "artifactId": state["artifactId"], "state": "accepted"}}]


def served_state(renewals, country):
    return next((r for r in renewals["sources"] if r["id"] == ROW(country)), {}).get("operatorReceipts", {}).get(ROW(country))


def newest(country, pinned=None):
    find = dict(artifact_name=f"open-national-{country}-1", workflow=WORKFLOW)
    found = islice(latest_candidates(SOURCE(country), **find), 3) if pinned is None else candidates([api(f"/artifacts/{int(pinned)}")], SOURCE(country), lambda run: api(f"/runs/{int(run)}"), **find)
    for art in found:
        manifest, files = verified_files(download(art["id"]), SOURCE(country), art)
        doc = json.loads(gzip.decompress(files["national.json.gz"]))
        if doc["country"] != country or utc(doc["retrievedAt"]) > utc(manifest["created_at"]):
            raise ValueError("list of another country, or read after its archive")
        return doc, art
    return None


def evaluate(base, engine, assets, selection=None, read=newest, seen=points_of):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    registry, renewals = (json.loads(verified_file(base, manifest, p)) for p in (REGISTRY, RENEWALS))
    report, files, gone = {}, {}, set()
    for country, (_, _, _, _, least) in COUNTRIES.items():
        pinned = selection and selection["countries"].get(country, {}).get("artifactId")
        found = read(country, pinned) if selection is None or pinned else None
        prior = served_state(renewals, country)
        if not found or prior and prior["policy"] == POLICY and utc(found[0]["retrievedAt"]) <= utc(prior["retrievedAt"]):
            report[country] = {"decision": "unchanged"}
            continue
        doc, art = found
        rows, held, prices = compiled(country, doc)
        points = sum(r[6] for r in rows)
        if len(rows) < max(least, .9 * (prior or {}).get("stations", 0)) or points < .9 * (prior or {}).get("points", 0):
            report[country] = {"decision": "kept", "reason": f"only {len(rows)} stations and {points} points"}
            continue
        state = {"policy": POLICY, "retrievedAt": doc["retrievedAt"], "runId": art["workflow_run"]["id"], "artifactId": art["id"], "stations": len(rows), "points": points, "held": held}
        made = written(country, rows, doc, prices)
        gone |= {p for p in manifest["files"] if p.startswith(FOLDER(country))} - set(made)
        files.update(made)
        connect(registry, renewals, country, state)
        report[country] = {"decision": "renewed", "artifactId": art["id"], "stations": len(rows), "points": points, "withHours": sum(bool(r[7]) for r in rows), "held": held, "pricesWritten": len(prices), "nameless": sum(r[5] == NAMELESS for r in rows), "operators": dict(Counter(r[5] for r in rows).most_common(20))}
    if not files:
        return {"decision": "unchanged", "publication": False, "countries": report}
    files.update({REGISTRY: encode(registry), RENEWALS: encode(renewals)})
    if any(len(b) > 95_000_000 for b in files.values()):
        raise ValueError("file too large to publish")
    for p in gone:
        (base / p).unlink()
        del manifest["files"][p]
    for p, b in files.items():
        (base / p).parent.mkdir(parents=True, exist_ok=True)
        (base / p).write_bytes(b)
        manifest["files"][p] = sha(b)
    manifest["files"] = dict(sorted(manifest["files"].items()))
    (base / DATA).write_bytes(encode(manifest))
    # Read again by the engine of the site: every station and every point must be there.
    for country, row in report.items():
        if row["decision"] == "renewed":
            found = [s for s in seen(assets, base, country) if s[0].startswith(f"{country}:national:")]
            row["seenBySite"] = {"stations": len(found), "points": sum(len(s[6]) for s in found)}
            if row["seenBySite"] != {"stations": row["stations"], "points": row["points"]}:
                raise ValueError(f"{country}: the site reads {row['seenBySite']} instead of {row['stations']} stations and {row['points']} points")
    return {"decision": "accepted", "publication": False, "countries": report, "parentRevision": pointer["revision"], "changedPaths": sorted({*files, *gone})}


def retain(target, source, old, manifest):
    """Keep these stations when a global build, which does not make them, is published."""
    before, files = old["files"], manifest["files"]
    if any(p not in f for p in (RENEWALS, REGISTRY) for f in (before, files)):
        return None

    def served(p):
        raw = (target / p).read_bytes()
        if sha(raw) != before[p] or ".." in p:
            raise ValueError(f"open national retention: unverified {p}")
        return raw
    states = {c: s for c in COUNTRIES if (s := served_state(json.loads(served(RENEWALS)), c)) and family(s["policy"]) == family(POLICY)}
    if not states:
        return None
    docs, kept = {}, 0
    for p in (REGISTRY, RENEWALS):
        raw = (source / p).read_bytes()
        if sha(raw) != files[p]:
            raise ValueError(f"open national retention: unverified {p}")
        docs[p] = json.loads(raw)
    for country, state in states.items():
        for p in [p for p in files if p.startswith(FOLDER(country)) and p not in before]:
            del files[p]
        for p in [p for p in before if p.startswith(FOLDER(country))]:
            (source / p).parent.mkdir(parents=True, exist_ok=True)
            (source / p).write_bytes(served(p))
            files[p] = before[p]
            kept += 1
        connect(docs[REGISTRY], docs[RENEWALS], country, state)
    for p, doc in docs.items():
        (source / p).write_bytes(encode(doc))
        files[p] = sha(encode(doc))
    return {"keptFiles": kept, "countries": sorted(states)}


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
