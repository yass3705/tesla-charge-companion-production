"""Zunder direct, Easy and Pro prices, one official price per station (France and Spain).

Input: the exact Data Lab archive of the operator's station price API. A station is joined only by its
published Zunder id or by an identical name used for one single site in the same country; everything else gets no price.
The two former flat plan prices for all of France and the outdated national-registry copies of the same
Spanish EVSEs are replaced. Portugal is archived but not served: TCC has no Portuguese station base.
"""
import argparse, copy, gzip, json, math, re, subprocess, unicodedata
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from stage_v9_collection import api, candidates, latest_candidates, download, verified_files, sha, utc
from stage_verified_uk_pcpr import encode, row, verified_file

SOURCE = "EU:zunder_stations"
WORKFLOW = ".github/workflows/zunder-station-tariffs.yml"
MEMBER = "data/operator_direct/zunder_station_tariffs.json"
POLICY = "zunder_station_exact_v1"
FR_PATH = "runtime/data/v9/france-direct-offers.json"
ES_PATH = "runtime/data/v9/spain-zunder-offers.json"
STATIONS = "snapshot-inputs/ES/direct/zunder-stations.json"
FR_STATIC = "runtime/data/v9/france-static/all.json.gz"
ES_STATIC = "runtime/data/v9/spain-static/all.json.gz"
REVE = "runtime/data/v9/spain-reve-offers/"
REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
DATA, POINTER = "data-manifest.json", "current.json"
FR_ROW, ES_ROW = "france-canonical-direct-offers", "spain-zunder-direct-exact"
ES_SOURCE = {"id": ES_ROW, "label": "Spain Zunder official station tariffs", "adapter": "direct-offer-json",
             "path": ES_PATH.removeprefix("runtime/"), "countries": ["ES"], "capabilities": ["tariff", "subscription"],
             "priority": {"tariff": 135}, "refresh": "daily-or-on-demand", "active": True, "optional": True,
             "policy": "Official Zunder price page, one price per station, joined by identical unique station name; exact EVSE only."}
PLANS = {"noPlan": None, "easy": "zunder-easy", "pro": "zunder-pro"}
LABEL = {"noPlan": "Zunder", "easy": "Zunder Easy", "pro": "Zunder Pro"}
LEGACY = {"zunder-easy", "zunder-pro"}
KEEP_HELD = timedelta(days=7)
SAME_SITE_METRES = 50
MIN_STATIONS = {"FR": 25, "ES": 150}


def norm(value):
    plain = "".join(c for c in unicodedata.normalize("NFKD", value or "") if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", plain.lower()).strip()


def key(evse):
    return re.sub(r"[^A-Z0-9]", "", str(evse).upper())


def is_zunder(offer):
    return str(offer.get("id", "")).startswith("zunder-")


def read_source(doc):
    counts = doc["counts"]
    if (doc.get("schemaVersion") != 1 or doc.get("dataset") != "zunder-station-tariffs" or doc.get("operator") != "Zunder"
            or doc.get("publicationStatus") != "candidate_validated_source" or doc["source"].get("official") is not True
            or not doc["source"]["api"].startswith("https://www.zunder.com/") or counts["valid"] != len(doc["stations"])
            or counts["held"] != len(doc["held"]) or counts["listed"] != counts["valid"] + counts["held"]
            or len({s["id"] for s in doc["stations"]}) != len(doc["stations"])):
        raise ValueError("Zunder source contract changed")
    zones = {"FR": {"Europe/Paris"}, "ES": {"Europe/Madrid", "Atlantic/Canary"}, "PT": {"Europe/Lisbon"}}
    for s in doc["stations"]:
        cursor = "00:00"
        if s["currency"] != "EUR" or s["vatIncluded"] is not True or s["timeZone"] not in zones[s["country"]] or not set(s["plans"]) <= {"easy", "pro"}:
            raise ValueError("Zunder station contract changed")
        for band in s["bands"]:
            prices = [band["noPlan"], *(band[p] for p in s["plans"])]
            if band["start"] != cursor or band["end"] <= band["start"] or any(type(x) not in (int, float) or not 0.05 <= x <= 1.5 for x in prices):
                raise ValueError("Zunder price band invalid")
            cursor = band["end"]
        if cursor != "24:00" or any(not 0 < p["monthlyFeeEur"] < 100 for p in s["plans"].values()):
            raise ValueError("Zunder day or plan invalid")
    return doc


def merge_held(doc, prior):
    """A station whose answer failed today keeps its last verified price for at most seven days."""
    if not prior:
        return doc["stations"], 0
    today, have = utc(doc["generatedAt"]), {s["id"] for s in doc["stations"]}
    held = {h["id"] for h in doc["held"]} - have
    kept = [s for s in prior["stations"] if s["id"] in held and timedelta(0) <= today - utc(s["retrievedAt"]) <= KEEP_HELD]
    return sorted([*doc["stations"], *kept], key=lambda s: s["id"]), len(kept)


def one_site(rows):
    """The register may list the AC and DC points of one site as two stations at the same place."""
    lat, lon = rows[0][3], rows[0][4]
    return all(math.hypot(r[3] - lat, (r[4] - lon) * math.cos(math.radians(lat))) * 111_195 <= SAME_SITE_METRES for r in rows)


def join(stations, country, rows, owned):
    """Exact joins: French register name `Zunder/<id>`, or one identical name on both sides."""
    mine = {s["id"]: s for s in stations if s["country"] == country}
    by_name, seen = defaultdict(list), Counter(key(e) for r in rows for g in r[8] for e in evses(g))
    for s in mine.values():
        by_name[norm(s["name"])].append(s["id"])
    targets, names, held = [r for r in rows if owned(r)], defaultdict(list), Counter()
    for r in targets:
        names[norm(r[1])].append(r)
    joined = defaultdict(set)
    for r in targets:
        match = re.fullmatch(r"Zunder/(\d+)", r[1] or "")
        if match:
            ident = int(match[1]) if int(match[1]) in mine else None
        else:
            hits = by_name.get(norm(r[1]), [])
            ident = hits[0] if len(hits) == 1 and one_site(names[norm(r[1])]) else None
        if ident is None:
            held["station_without_published_price"] += 1
            continue
        for g in r[8]:
            for e in evses(g):
                if seen[key(e)] != 1:
                    held["ambiguous_evse"] += 1
                else:
                    joined[ident].add(e)
    owners = Counter(key(e) for group in joined.values() for e in group)
    if any(n != 1 for n in owners.values()):
        raise ValueError("One EVSE joined to two Zunder stations")
    return {k: sorted(v) for k, v in joined.items() if v}, dict(held)


def evses(group):
    """French compact groups list their EVSEs; Spanish ones are named after a single EVSE."""
    if group[6]:
        return group[6]
    return [group[0]] if re.fullmatch(r"ES\*[A-Z0-9]{3}\*E.+", str(group[0])) else []


def offers(stations, joined, country, receipt):
    """One offer per distinct day grid: identical stations share it, every EVSE stays listed."""
    direct, plans = [], []
    known = {s["id"]: s for s in stations}
    for channel, subscription in PLANS.items():
        groups = defaultdict(list)
        for ident in sorted(joined):
            s = known[ident]
            if channel != "noPlan" and channel not in s["plans"]:
                continue
            fee = s["plans"][channel]["monthlyFeeEur"] if subscription else None
            credit = s["plans"][channel].get("futureChargeCreditPercent") if subscription else None
            grid = json.dumps([s["timeZone"], fee, credit, [[b["start"], b["end"], b[channel]] for b in s["bands"]]])
            groups[grid].append(ident)
        for grid, idents in sorted(groups.items()):
            zone, fee, credit, bands = json.loads(grid)
            flat = len({b[2] for b in bands}) == 1
            rules = ([{"scope": "allDay", "start": "00:00", "end": "24:00", "pricePerKwh": bands[0][2], "currency": "EUR"}] if flat else
                     [{"scope": "timeRange", "start": a, "end": b, "pricePerKwh": p, "currency": "EUR"} for a, b, p in bands])
            offer = {"id": f"zunder-{country.lower()}-{channel.lower()}-{sha(grid.encode())[:12]}", "provider": LABEL[channel], "currency": "EUR",
                     "countries": [country], "priority": 135, "source": "data-lab/zunder_station_tariffs.json", "defaultSelected": False,
                     "directOperatorOnly": False, "networkAliases": [], "operatorAliases": [], "connectorKinds": [],
                     "verifiedScope": "exact_evse", "evseIds": sorted(e for i in idents for e in joined[i]),
                     "pricing": {"type": "rules", "timeZone": zone, "rules": rules},
                     "metadata": {"timeZone": zone, "nativeSourceReceipt": receipt, "zunderStationIds": idents,
                                  "checkedAt": min(known[i]["retrievedAt"] for i in idents),
                                  "bandCrossing": "each kWh at the price of its own hour (operator rule not published)"}}
            if subscription:
                offer.update(subscriptionId=subscription, selectionId=subscription, monthlyFeeEur=fee)
                offer["metadata"]["futureChargeCreditPercent"] = credit
                plans.append(offer)
            else:
                direct.append(offer)
    return direct, plans


def zunder_rows(doc):
    return {k: [o for o in doc[k] if is_zunder(o)] for k in ("directOffers", "subscriptionOffers")}


def replace_france(doc, direct, plans):
    out = copy.deepcopy(doc)
    for o in out["subscriptionOffers"]:
        if is_zunder(o) and (o.get("countries") != ["FR"] or (o.get("selectionId") or o["id"]) not in LEGACY):
            raise ValueError("Unexpected incumbent Zunder offer")
    out["directOffers"] = [o for o in out["directOffers"] if not is_zunder(o)] + direct
    out["subscriptionOffers"] = [o for o in out["subscriptionOffers"] if not is_zunder(o)] + plans
    return out


def drop_reve(read, covered):
    """Remove only the national-registry copies of the EVSEs that now have the operator's own price."""
    manifest = json.loads(read(REVE + "manifest.json"))
    files, tiles, dropped = {}, [], Counter()
    for tile in manifest["tiles"]:
        raw = read(REVE + tile["file"])
        if sha(raw) != tile["sha256"]:
            raise ValueError("REVE tile digest differs")
        payload = json.loads(gzip.decompress(raw))
        kept = []
        for o in payload["directOffers"]:
            ids = {key(e) for e in o["evseIds"]}
            if o.get("provider") == "Zunder" and ids and ids <= covered:
                dropped[json.dumps(sorted({r.get("pricePerKwh") for g in o["pricing"].get("componentGroups", []) for r in g["rules"]}, key=str))] += 1
            else:
                kept.append(o)
        if len(kept) != len(payload["directOffers"]):
            body = gzip.compress(json.dumps({**payload, "directOffers": kept}, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
            files[REVE + tile["file"]] = body
            tile = {**tile, "sha256": sha(body), "count": len(kept)}
        tiles.append(tile)
    if files:
        files[REVE + "manifest.json"] = json.dumps({**manifest, "tiles": tiles, "offerCount": sum(t["count"] for t in tiles)},
                                                  sort_keys=True, separators=(",", ":")).encode()
    return files, dict(dropped)


def add_route(registry):
    rows = [r for r in registry["sources"] if r.get("id") != ES_ROW]
    if any(r.get("path") == ES_SOURCE["path"] for r in rows):
        raise ValueError("Zunder Spain path already routed")
    return {**registry, "sources": [*rows, ES_SOURCE]}


def bounded(name, now, before):
    if now < MIN_STATIONS[name] or (before and now < 0.8 * before):
        raise ValueError(f"Zunder {name} coverage dropped: {now} stations, {before or 0} before")


def compile_all(doc, prior_stations, prior, read, receipt):
    stations, kept = merge_held(doc, prior_stations)
    france, spain = (json.loads(gzip.decompress(read(p))) for p in (FR_STATIC, ES_STATIC))
    fr, fr_held = join(stations, "FR", france, lambda r: "ZUNDER" in str(r[5]).upper())
    es, es_held = join(stations, "ES", spain, lambda r: str(r[5]).strip().lower() == "zunder")
    previous = prior.get("scopeProof", {})
    for name, joined in (("FR", fr), ("ES", es)):
        bounded(name, len(joined), previous.get(name, {}).get("stations"))
    old = json.loads(read(FR_PATH))
    new = replace_france(old, *offers(stations, fr, "FR", receipt))
    direct, plans = offers(stations, es, "ES", receipt)
    spanish = {"schemaVersion": 1, "country": "ES", "generatedAt": doc["generatedAt"], "directOffers": direct, "subscriptionOffers": plans}
    files, dropped = drop_reve(read, {key(e) for group in es.values() for e in group})
    files[FR_PATH], files[ES_PATH] = encode(new), encode(spanish)
    files[STATIONS] = encode({"schemaVersion": 1, "generatedAt": doc["generatedAt"], "receipt": receipt, "stations": stations})
    files[REGISTRY] = encode(add_route(json.loads(read(REGISTRY))))
    proof = {"FR": {"stations": len(fr), "evses": sum(map(len, fr.values())), "held": fr_held},
             "ES": {"stations": len(es), "evses": sum(map(len, es.values())), "held": es_held, "replacedRegistryPrices": dropped},
             "PT": {"stations": sum(s["country"] == "PT" for s in stations), "served": False, "reason": "no_portuguese_station_base"},
             "keptFromEarlierDay": kept}
    return files, proof, {"france": zunder_rows(new), "spain": spanish}


def evaluate(base, engine, art, prior_selection=None, apply=False):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    renewals = json.loads(read(RENEWALS))
    owner = row(renewals, FR_ROW)
    prior = owner.get("operatorReceipts", {}).get("zunder", {})
    archive = download(art["id"])
    collection, payload = verified_files(archive, SOURCE, art)
    doc = read_source(json.loads(payload[MEMBER]))
    if utc(doc["generatedAt"]) > utc(collection["created_at"]):
        raise ValueError("invalid retrieval timestamp")
    receipt = {"source": SOURCE, "runId": art["workflow_run"]["id"], "artifactId": art["id"], "sourceCommit": art["workflow_run"]["head_sha"],
               "archiveSha256": sha(archive), "dataSha256": sha(payload[MEMBER]), "sourceRetrievedAt": doc["generatedAt"], "publication": False}
    if prior_selection is not None and prior_selection.get("receipt") != receipt:
        raise ValueError("source archive changed")
    bases = {p: manifest["files"][p] for p in (FR_STATIC, ES_STATIC)}
    if prior and (utc(doc["generatedAt"]) < utc(prior["sourceRetrievedAt"]) or (prior["artifactId"] == art["id"] and prior["bases"] == bases)):
        return {"source": SOURCE, "decision": "unchanged_or_older", "receipt": receipt, "publication": False}
    earlier = json.loads(read(STATIONS)) if STATIONS in manifest["files"] else None
    # The offers cite the archive; its size stays out of every single offer.
    short = {k: receipt[k] for k in ("source", "runId", "artifactId", "dataSha256")}
    files, scope, served = compile_all(doc, earlier, prior, read, short)
    result = subprocess.run(["node", "scripts/verify_zunder_native.cjs"], input=json.dumps(served), text=True, capture_output=True, check=True)
    proof = json.loads(result.stdout)
    owner.setdefault("operatorReceipts", {})["zunder"] = {**receipt, "policy": POLICY, "bases": bases, "scopeProof": scope, "runtimeProof": proof,
                                                          "files": {p: sha(files[p]) for p in (ES_PATH, STATIONS)}, "rulesSha256": sha(encode(served["france"]))}
    files[RENEWALS] = encode(renewals)
    files = {p: b for p, b in files.items() if manifest["files"].get(p) != sha(b)}
    manifest["files"].update({p: sha(b) for p, b in files.items()})
    if apply:
        for p, b in files.items():
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            (base / p).write_bytes(b)
        (base / DATA).write_bytes(encode(manifest))
    return {"source": SOURCE, "decision": "accepted", "receipt": receipt, "publication": False, "scopeProof": scope, "runtimeProof": proof,
            "parentRevision": pointer["revision"], "changedPaths": sorted(files)}


def pick(ordered):
    return next(ordered, None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply", "paths"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    if a.mode == "paths":
        print("\n".join((DATA, REGISTRY, RENEWALS, FR_PATH, FR_STATIC, ES_STATIC, REVE.rstrip("/"))))
        return
    if a.mode == "select":
        art = pick(latest_candidates(SOURCE, workflow=WORKFLOW))
        r = evaluate(a.base, a.engine, art) if art else {"source": SOURCE, "decision": "no_current_verified_archive", "publication": False}
    else:
        chosen = json.loads(a.selection.read_bytes())
        if chosen["source"] != SOURCE or chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
        record = api("/artifacts/" + str(int(chosen["receipt"]["artifactId"])))
        art = pick(candidates([record], SOURCE, lambda run: api("/runs/" + str(int(run))), workflow=WORKFLOW))
        r = evaluate(a.base, a.engine, art, prior_selection=chosen, apply=True)
    print(json.dumps(r, sort_keys=True))


if __name__ == "__main__":
    main()
