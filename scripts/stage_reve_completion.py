"""Prices of the Spanish register that the served file never took in (project owner, 27 December 2026).

The hourly REVE step only renews the offers of the first import. That import left out every charging point with several
cables (CCS and CHAdeMO: one price line each) and those whose code was not known at the time: most 50 kW points of Repsol.
This step adds them, with the same conversion, when every cable of the point has one same price. An offer already served
is never touched, nor a point that another direct source prices. The hourly step then renews what is added here.
Before that, the charging points themselves are renewed when the register has been read again (spain_static.py).
"""
import argparse, gzip, json, math, re
from collections import Counter, defaultdict
from pathlib import Path
import spain_official_cards as repsol
import spain_static
from abroad_lane import key, points_of
from reve_partial_runtime import FILES, NAME, convert, tariff_zone
from stage_ev_fr_latest import engine
from stage_reve_public_delta import document, prove_run, verified_archive
from stage_v9_collection import sha, utc
from stage_verified_uk_pcpr import encode, verified_file

DATA, POINTER, REGISTRY = "data-manifest.json", "current.json", "runtime/data/v9/source-registry.json"
FOLDER = "runtime/data/v9/spain-reve-offers/"
INDEX = FOLDER + "manifest.json"
# Lowest price without subscription that an operator publishes anywhere in Spain, taxes included. A register line where
# energy alone is paid, always under it, contradicts the operator: no price is shown (project owner, 29 December 2026:
# 501 Endesa points at 0.09 + VAT, 150 and 300 kW included, where the official list says 0.30 to 0.55, or 0.21 at night).
LOWEST_PUBLISHED = {"ENDESA X WAY, S.L.": (0.21, "https://www.endesaxway.com/content/dam/endesa-x-way/pdfs/TarifarioEE_2026_03.01.pdf")}
SERVICES = ("electra", "electroverse", "spain-reve-offers")


def generations():
    """The newest verified checkpoint, over the last one of the cycle before; one of them has read every price page."""
    listed = [a for page in (1, 2) for a in document(f"actions/artifacts?name={NAME}&per_page=100&page={page}")["artifacts"] if a["expired"] is False]
    listed.sort(key=lambda a: -a["workflow_run"]["id"])
    found, tried = [], 0
    for a in listed:
        ident = a["workflow_run"]["id"]
        if found and ident >= found[0][1]["cycleId"]:
            continue
        tried += 1
        proof = prove_run(ident)
        if proof:
            _, blobs, receipt = verified_archive(proof[1])
            found.append((blobs, receipt, json.loads(blobs[FILES[2]])))
        if len(found) == 2 or tried == 6:
            break
    whole = [state["nextTariffPage"] > state["tariffTotalPages"] for _, _, state in found]
    if not any(whole):
        raise ValueError(f"no reading of every Spanish price page: {[(s['nextTariffPage'], s['tariffTotalPages']) for _, _, s in found]}")
    tariffs, statuses = {}, {}
    for blobs, *_ in reversed(found):
        tariffs.update(json.loads(gzip.decompress(blobs[FILES[0]])))
        statuses.update(json.loads(gzip.decompress(blobs[FILES[1]])))
    return tariffs, statuses, [{**{k: r[k] for k in ("runId", "artifactId", "sourceRetrievedAt", "cycleId")}, **{k: state[k] for k in ("nextTariffPage", "tariffTotalPages", "nextStatusPage", "statusTotalPages")}} for _, r, state in found]


def priced(tariffs, statuses):
    """national code -> price lines of all its cables; only codes tied to one internal point, both ways."""
    ahead, back, rows = defaultdict(set), defaultdict(set), defaultdict(list)
    for s in statuses.values():
        if s.get("id") and s.get("evse_id"):
            ahead[s["id"]].add(s["evse_id"])
            back[s["evse_id"]].add(s["id"])
    for connector, row in tariffs.items():
        if row.get("connector_id") == connector:
            rows[row["evse_id"]].append(row)
    return {next(iter(ahead[i])): sorted(found, key=lambda r: r["connector_id"]) for i, found in rows.items()
            if len(ahead[i]) == 1 and back[next(iter(ahead[i]))] == {i}}


def contradicted(operator, pricing):
    """True when the register price is under everything the operator publishes for a driver without subscription."""
    if operator not in LOWEST_PUBLISHED:
        return False
    rules = [(g["kind"], r) for g in pricing.get("componentGroups") or [] for r in g["rules"]]
    energy = [r.get("pricePerKwh") or 0 for kind, r in rules if kind == "ENERGY"]
    others = [v for kind, r in rules if kind != "ENERGY" for f in ("sessionFeeEur", "chargingTimePerMinuteEur", "idlePerMinute") if (v := r.get(f))]
    return bool(energy) and not others and 0 < max(energy) < LOWEST_PUBLISHED[operator][0]


def price_of(rows, retrieved, zone):
    """(price common to every cable, reason why there is none)"""
    if any(len(r["tariffs"]) != 1 for r in rows):
        return None, "several_prices_on_one_cable"
    try:
        made = [convert(r["tariffs"][0], retrieved, zone) for r in rows]
        if any(utc(r["last_tariff_updated"]) > retrieved for r in rows):
            return None, "dated_after_the_reading"
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return None, "unread"
    if None in made or any(m.get("validThrough", "9999") < retrieved.date().isoformat() for m in made):
        return None, "unread"
    if any(m != made[0] for m in made):
        return None, "cables_with_different_prices"
    if not any(r.get(f) for g in made[0]["pricing"]["componentGroups"] for r in g["rules"] for f in ("pricePerKwh", "chargingTimePerMinuteEur")):
        return None, "no_charge_price"  # A lone zero is not a proof that charging is free.
    return made[0], None


def complete(read, points, tariffs, statuses, retrieved, taken):
    """(changed files with their index, report)"""
    index = json.loads(read(INDEX))
    tiles = {t["file"]: (t, json.loads(gzip.decompress(read(FOLDER + t["file"])))) for t in index["tiles"]}
    removed, changed = Counter(), set()
    for name, (tile, doc) in tiles.items():
        kept = [o for o in doc["directOffers"] if not contradicted(o["provider"], o["pricing"])]
        if len(kept) != len(doc["directOffers"]):
            removed.update(o["provider"] for o in doc["directOffers"] if contradicted(o["provider"], o["pricing"]))
            doc["directOffers"] = kept
            tile["count"] = len(kept)
            changed.add(name)
    served = taken | {key(e) for _, doc in tiles.values() for o in doc["directOffers"] for e in o["evseIds"]}
    card = {o["metadata"]["officialCard"]["tariffClass"]: o["metadata"]["officialCard"] for _, doc in tiles.values() for o in doc["directOffers"] if o["provider"] == repsol.PROVIDER and o["metadata"].get("officialCard")}
    found, seen = priced(tariffs, statuses), Counter(e[0] for p in points for e in p[6])
    why, added, whose, samples = Counter(), [], defaultdict(Counter), {}
    for _, _, _, lat, lon, operator, evses in points:
        cell = (math.floor(lat), math.floor(lon))
        zone = tariff_zone({"minLat": lat, "maxLat": lat, "minLon": lon, "maxLon": lon})
        for code, _, plugs in evses:
            if key(code) in served:
                continue
            rows = found.get(code)
            if rows is None or seen[code] > 1 or not operator or re.search("zunder", operator, re.I):
                reason = "no price line" if rows is None else "held"
                why[reason] += 1
                whose[reason][operator] += 1
                continue
            price, reason = price_of(rows, retrieved, zone)
            if price is not None and contradicted(operator, price["pricing"]):
                price, reason = None, "under_the_official_price_list"
            if price is None:
                why[reason] += 1
                whose[reason][operator] += 1
                if reason == "unread":
                    samples.setdefault(operator, [code, rows[0]["last_tariff_updated"], rows[0]["tariffs"]])
                continue
            first = max(rows, key=lambda r: utc(r["last_tariff_updated"]))
            offer = {"countries": ["ES"], "currency": "EUR", "directOperatorOnly": True, "evseIds": [code], "id": "es:reve:direct:" + rows[0]["connector_id"],
                     "metadata": {"channel": "operator_direct", "identityScope": "evse", "reveConnectorId": rows[0]["connector_id"], **({"reveConnectorIds": [r["connector_id"] for r in rows]} if len(rows) > 1 else {}),
                                  "sourceRetrievedAt": retrieved.isoformat().replace("+00:00", "Z"), "sourceTariffUpdatedAt": first["last_tariff_updated"]},
                     **price, "priority": 130, "provider": operator, "source": "REVE Spain official national registry", "sourceId": "spain-reve-offers", "stationIds": [], "verifiedScope": "exact_evse"}
            if operator == repsol.PROVIDER and card:
                repsol.settle(offer, {"tariff": {k: c["pricePerKwh"] for k, c in card.items()}, "url": next(iter(card.values()))["url"]})
            added.append((cell, lat, lon, offer, json.dumps([offer["pricing"], max((p for _, p in plugs), default=0)], sort_keys=True)))
    distinct = list(dict.fromkeys(row[4] for row in added))
    prices, powers = zip(*map(json.loads, distinct)) if distinct else ((), ())
    good = {distinct[n] for n in engine("tariffs", tariffs=prices, powers=powers)["usable"]} if distinct else set()
    operators, cables = Counter(), Counter()
    for (a, b), lat, lon, offer, priced_at in added:
        if priced_at not in good:
            why["not_calculable"] += 1
            continue
        name = f"offers_{a}_{b}.json.gz"
        if name not in tiles:
            tiles[name] = ({"file": name, "count": 0, "minLat": lat, "maxLat": lat, "minLon": lon, "maxLon": lon}, {"country": "ES", "directOffers": []})
        tile, doc = tiles[name]
        doc["directOffers"].append(offer)
        tile.update(count=tile["count"] + 1, minLat=min(tile["minLat"], lat), maxLat=max(tile["maxLat"], lat), minLon=min(tile["minLon"], lon), maxLon=max(tile["maxLon"], lon))
        changed.add(name)
        operators[offer["provider"]] += 1
        cables[len(offer["metadata"].get("reveConnectorIds") or [1])] += 1
    out = {}
    for name in changed:
        tile, doc = tiles[name]
        out[FOLDER + name] = repsol.packed(doc)
        tile["sha256"] = sha(out[FOLDER + name])
    if out:
        index["tiles"] = [tiles[name][0] for name in sorted(tiles)]
        index["offerCount"] = sum(t["count"] for t in index["tiles"])
        out[INDEX] = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
    return out, {"added": sum(operators.values()), "removedUnderOfficialList": dict(removed), "offers": index["offerCount"], "byOperator": dict(operators.most_common(30)), "byCables": dict(cables), "without": dict(why),
                 "withoutByOperator": {k: dict(v.most_common(9)) for k, v in whose.items()}, "unreadSamples": {o: samples[o] for o, _ in whose["unread"].most_common(3)}}


def elsewhere(read, registry):
    """Charging points that another direct source of the country prices."""
    codes = set()
    for source in registry["sources"]:
        if source.get("active") and "ES" in (source.get("countries") or []) and "tariff" in source["capabilities"] and not source["id"].startswith(SERVICES) and source.get("path"):
            codes |= {key(e) for o in json.loads(read("runtime/" + source["path"])).get("directOffers") or [] for e in o.get("evseIds") or []}
    return codes


def evaluate(base, engine_id, assets, apply=False, inventory=spain_static.newest, prices=generations, seen=points_of):
    """`base` is a working copy: the renewed points are written in it before their prices are made."""
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine_id:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)

    def write(files):
        for p, body in files.items():
            if body is None:
                (base / p).unlink()
                del manifest["files"][p]
            else:
                (base / p).write_bytes(body)
                manifest["files"][p] = sha(body)
    tariffs, statuses, receipts = prices()
    # The marker of the hourly prices makes every full publication keep the two Spanish folders together.
    static, inventory_report = spain_static.renewed(read, inventory(), statuses) if manifest.get("reveOverlay") else ({}, {"decision": "unchanged", "reason": "no hourly marker"})
    write(static)
    points = seen(assets, base, "ES")
    if static:
        rows = json.loads(gzip.decompress(read(spain_static.ALL)))
        wanted, found = {r[0] for r in rows if not re.match("tesla", r[5], re.I)}, {p[0].removeprefix("ES:national:") for p in points if p[0].startswith("ES:national:")}
        if wanted != found:
            raise ValueError(f"the site does not read the renewed Spanish list: {len(wanted - found)} missing, {len(found - wanted)} unexpected, such as {sorted(wanted ^ found)[:3]}")
    out, report = complete(read, points, tariffs, statuses, max(utc(r["sourceRetrievedAt"]) for r in receipts), elsewhere(read, json.loads(read(REGISTRY))))
    if apply and (out or static):
        write(out)
        manifest["files"] = dict(sorted(manifest["files"].items()))
        (base / DATA).write_bytes(encode(manifest))
    return {"decision": "accepted" if out or static else "unchanged", "publication": False, "readings": receipts, "parentRevision": pointer["revision"], "inventory": inventory_report, **report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply"))
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--assets", type=Path, required=True)
    a = parser.parse_args()
    print(json.dumps(evaluate(a.base, a.engine, a.assets, a.mode == "apply"), sort_keys=True, ensure_ascii=False))
