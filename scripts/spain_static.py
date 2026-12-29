"""The charging points of Spain, renewed from the last whole reading of the national register (Data Lab, reve-inventory.yml).

The served list came from the first import, in September 2026: EDP has since changed all its codes (ES*GFX to ES*EDP) and
thousands of points were unknown. Same rows as before for national-compact-v4; the opening hours, then written 24 hours a
day everywhere, are now those of the register, and stay unknown when it says nothing. No status comes from here.
A place the reading did not see, though the register still gives a status for one of its points, is kept: the pages of a
three-day reading move while they are read.
"""
import gzip, io, json, math, re, unicodedata, zipfile
from collections import Counter, defaultdict
from stage_reve_public_delta import REPO, api, document
from stage_v9_collection import sha, utc

NAME, WORKFLOW = "tcc-reve-inventory-complete", ".github/workflows/reve-inventory.yml"
FOLDER = "runtime/data/v9/spain-static/"
INDEX, ALL = FOLDER + "manifest.json", FOLDER + "all.json.gz"
OFFERS = "runtime/data/v9/spain-reve-offers/"
# Mainland, Balearic Islands, Ceuta and Melilla; Canary Islands.
SPAIN = [(35.1, 43.9, -9.4, 4.4), (27.5, 29.5, -18.3, -13.3)]
# The register writes "Spain" for one of the two companies of this network, and four regional companies for Eranovum.
NETWORKS = [(r"Spain - .*iberdrola-bppulse", "Iberdrola | bp pulse"), (r"ERANOVUM\b", "Eranovum E-Mobility")]
LEAST, SEEN = .9, .97
plain = lambda value: re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()).strip()
packed = lambda value: gzip.compress(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0)


def newest():
    """(state, places) of the last finished reading, or None."""
    for a in sorted(document(f"actions/artifacts?name={NAME}&per_page=20")["artifacts"], key=lambda a: -a["id"]):
        origin = a["workflow_run"]
        if a["expired"] or origin["head_branch"] != "main" or origin["repository_id"] != origin["head_repository_id"]:
            continue
        run = document(f"actions/runs/{origin['id']}")
        if (run["path"], run["repository"]["full_name"], run["event"] in ("schedule", "workflow_dispatch")) != (WORKFLOW, REPO, True):
            continue
        raw = api(f"actions/artifacts/{a['id']}/zip")
        if "sha256:" + sha(raw) != a["digest"]:
            raise ValueError("Spanish list: archive differs from its digest")
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            state, places = json.loads(z.read("state.json")), json.loads(gzip.decompress(z.read("places.json.gz")))
        if not state["finishedAt"] or state["queue"] or utc(state["finishedAt"]) > utc(a["created_at"]):
            raise ValueError("Spanish list: reading not finished")
        return state, places
    return None


def hours(given):
    """[[day, from, to]] with Sunday 0; [] when the register says nothing, or nothing clear."""
    if not given:
        return []
    if given.get("twentyfourseven"):
        return [[d, "00:00", "24:00"] for d in range(7)]
    rows = set()
    for r in given.get("regular_hours") or []:
        day, a, b = r.get("weekday"), r.get("period_begin") or "", r.get("period_end") or ""
        b = "24:00" if b in ("00:00", "23:59") else b
        if day not in range(1, 8) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", a) or not re.fullmatch(r"(([01]\d|2[0-3]):[0-5]\d)|24:00", b) or a == b:
            return []
        if a < b:
            rows.add((day % 7, a, b))
        else:  # Open past midnight.
            rows |= {(day % 7, a, "24:00"), ((day + 1) % 7, "00:00", b)}
    return [list(r) for r in sorted(rows)]


def where(place):
    street, town = (place.get("address") or "").strip(" ,"), " ".join(x for x in ((place.get("postal_code") or "").strip(), (place.get("city") or "").strip()) if x)
    return street if not place.get("city") or f" {plain(place['city'])} " in f" {plain(street)} " else ", ".join(x for x in (street, town) if x)


def compiled(places):
    """(rows of the site, what is held)."""
    rows, held = [], Counter()
    for p in sorted(places, key=lambda p: p["id"]):
        lat, lon = float(p["coordinates"]["latitude"]), float(p["coordinates"]["longitude"])
        if lat == int(lat) and lon == int(lon) or not any(a <= lat <= b and c <= lon <= d for a, b, c, d in SPAIN):
            held["places outside Spain, or without a real position"] += 1
            continue
        # The name on the charger, as the register shows it, then its web address.
        owner = p.get("owner") or p.get("cpo_name") or ""
        name = next((shown for start, shown in NETWORKS if re.match(start, owner, re.I)), owner.rsplit(" - ", 1)[0].strip())
        points = {}
        for e in p["evses"]:
            power = max([(c.get("max_electric_power") or 0) / 1000 for c in e["connectors"]] or [0])
            if not e.get("evse_id") or not name or power <= 0:
                held["points without code, operator or power"] += 1
                continue
            direct = any(c.get("power_type") == "DC" or re.search("T2_COMBO|CHADEMO", c.get("standard") or "") for c in e["connectors"])
            points[e["evse_id"]] = [e["evse_id"], f"{name} · {e['evse_id']}", "DC" if direct else "AC", round(power, 3), 1, [], []]
        if points:
            rows.append([p["id"], p.get("name") or "", where(p), lat, lon, name, len(points), hours(p.get("opening_times")), list(points.values()), p.get("last_updated"), "UNKNOWN", name])
    return rows, held


def written(rows, at):
    files, listed, grid = {ALL: packed(rows)}, [], defaultdict(list)
    for r in rows:
        grid[math.floor(r[3]), math.floor(r[4])].append(r)
    for (la, lo), rs in sorted(grid.items()):
        name, lats, lons = f"tile_{la}_{lo}.json.gz", [r[3] for r in rs], [r[4] for r in rs]
        files[FOLDER + name] = packed(rs)
        listed.append({"file": name, "count": len(rs), "minLat": min(lats), "maxLat": max(lats), "minLon": min(lons), "maxLon": max(lons), "sha256": sha(files[FOLDER + name])})
    seen = Counter(e[0] for r in rows for e in r[8])
    files[INDEX] = json.dumps({"schemaVersion": 4, "country": "ES", "source": "REVE", "generatedAt": at, "allFile": "all.json.gz", "allSha256": sha(files[ALL]), "stationCount": len(rows), "physicalEvseOccurrences": sum(seen.values()),
                               "uniqueEvseIds": len(seen), "ambiguousEvseIds": sum(n > 1 for n in seen.values()), "tiles": listed}, indent=2).encode()
    return files


def pruned(read, rows):
    """Served prices whose point has left the register, or moved to another tile: they reach nobody. A moved one is made again."""
    at = defaultdict(set)
    for r in rows:
        for e in r[8]:
            at[e[0]].add(f"offers_{math.floor(r[3])}_{math.floor(r[4])}.json.gz")
    index, out, gone = json.loads(read(OFFERS + "manifest.json")), {}, Counter()
    for tile in index["tiles"]:
        doc = json.loads(gzip.decompress(read(OFFERS + tile["file"])))
        kept = [o for o in doc["directOffers"] if any(tile["file"] in at.get(e, ()) for e in o["evseIds"])]
        if len(kept) != len(doc["directOffers"]):
            gone.update(o["provider"] for o in doc["directOffers"])
            gone.subtract(o["provider"] for o in kept)
            out[OFFERS + tile["file"]] = gzip.compress(json.dumps({**doc, "directOffers": kept}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(), 9, mtime=0)
            tile.update(count=len(kept), sha256=sha(out[OFFERS + tile["file"]]))
    if out:
        index["offerCount"] = sum(t["count"] for t in index["tiles"])
        out[OFFERS + "manifest.json"] = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
    return out, gone


def renewed(read, reading, statuses):
    """({path: bytes or None when gone}, report). Nothing changes when the reading is not newer, or looks short."""
    if not reading:
        return {}, {"decision": "unchanged", "reason": "no finished reading"}
    (state, places), served = reading, json.loads(read(INDEX))
    if utc(state["finishedAt"]) <= utc(served["generatedAt"]):
        return {}, {"decision": "unchanged", "readAt": state["finishedAt"]}
    before = json.loads(gzip.decompress(read(ALL)))
    rows, held = compiled(places.values())
    codes, live, known = {e[0] for r in rows for e in r[8]}, {s["evse_id"] for s in statuses.values() if s.get("evse_id")}, {p["id"] for p in places.values()}
    seen = len(codes & live) / max(1, len(live))
    kept = []
    for r in before:
        points = [e for e in r[8] if e[0] in live - codes] if r[0] not in known else []
        if points:
            kept.append([*r[:6], len(points), [], points, *r[9:]])  # Its hours were never read.
    rows = sorted(rows + kept, key=lambda r: r[0])
    was, now = Counter(e[0] for r in before for e in r[8]), Counter(e[0] for r in rows for e in r[8])
    letters = lambda found: dict(Counter(c.split("*")[1] if c.count("*") > 1 else c[:5] for c in found).most_common(15))
    report = {"decision": "renewed", "readAt": state["finishedAt"], "stations": len(rows), "points": sum(now.values()), "stationsBefore": len(before), "pointsBefore": sum(was.values()), "keptPlaces": len(kept), "keptPoints": sum(r[6] for r in kept),
              "statusCodesSeen": round(seen, 4), "added": len(now.keys() - was.keys()), "gone": len(was.keys() - now.keys()), "addedByLetters": letters(now.keys() - was.keys()), "goneByLetters": letters(was.keys() - now.keys()),
              "withHours": sum(bool(r[7]) for r in rows), "notAlwaysOpen": sum(bool(r[7]) and any(h[1:] != ["00:00", "24:00"] for h in r[7]) or 0 < len(r[7]) < 7 for r in rows), "held": dict(held)}
    if len(rows) < LEAST * len(before) or sum(now.values()) < LEAST * sum(was.values()) or seen < SEEN:
        return {}, {**report, "decision": "kept", "reason": "short reading"}
    out = written(rows, state["finishedAt"])
    out.update({FOLDER + t["file"]: None for t in served["tiles"] if FOLDER + t["file"] not in out})
    prices, gone = pruned(read, rows)
    return {**out, **prices}, {**report, "pricesWithoutPoint": dict((+gone).most_common(15))}
