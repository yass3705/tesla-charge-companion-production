"""Serve the newest extracted Electroverse price in France.

Three effects, all from tcc/ev-fr-latest-candidates/v1 (scripts/ev_fr_latest_candidates.mjs):
1. an offer already served keeps its identity, and takes the newer price of its own Electroverse units;
2. charging points without any visible Electroverse offer get one through the authorised links, in a separate file;
3. an offer hidden since the register renamed or changed its station is shown again when Electroverse still places it there.
The native exact path keeps its own offers, except where its compiler mixes the elements of a price list: such a list comes
here as an ordered list (exact_grid), which takes over even at the same extraction date.
"""
import argparse, copy, datetime as dt, gzip, json, math, subprocess
from collections import Counter, defaultdict
from pathlib import Path
from ev_fr_preserve_native import PREFIX, REVIEW, STATIC, normalized, offer_tiles
from stage_v9_collection import sha, utc
from stage_verified_uk_pcpr import encode, verified_file

POLICY = "ev_fr_latest_v1"
PATH = "runtime/data/v9/france-electroverse-linked-offers.json"
EVIDENCE = "snapshot-inputs/FR/electroverse-linked-evidence.json.gz"
REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
DATA, POINTER = "data-manifest.json", "current.json"
ID, MARK = "france-electroverse-linked", "servedIdentityLatestPrice"
RULES = ("exact-code-same-operator", "exact-code-corroborated-operator", "code-suffix-same-station", "station-single-price", "operator-single-price", "station-power-price", "station-numbers")
ROUTE = {"id": ID, "label": "France Electroverse tariffs linked to national charging points", "adapter": "direct-offer-json",
         "path": PATH.removeprefix("runtime/"), "countries": ["FR"], "capabilities": ["tariff"], "priority": {"tariff": 80},
         "refresh": "every-collection", "active": True, "optional": True,
         "policy": "Only charging points without a visible Electroverse offer; links authorised by the project owner; one unambiguous price."}
WEEK = dt.timedelta(days=7)
# Rewriting the served tiles makes the native path review its lots again: small batches wait up to one day.
BATCH, EVERY = 300, dt.timedelta(hours=20)
SAME_PLACE = 100
# These offers extended the price of other units of the station to a code: a reading of the code itself is a better proof.
EXTENDED = "strict_station_homogeneous_price_broadcast"
NATIVE = ("identityEvidence", "tariffUpdateEvidence", "operatorAliasEvidence", "groupTariffEvidence")


def engine(mode, **values):
    done = subprocess.run(["node", "scripts/verify_ev_fr_latest.cjs", mode], input=json.dumps(values), text=True, capture_output=True)
    if done.returncode:
        raise ValueError("engine check: " + done.stderr[-1500:])
    return json.loads(done.stdout)


def served_at(offer):
    m = offer.get("metadata") or {}
    return m.get("checkedAt") or m.get("fetchedAt")


def renewed(offer, units, tariffs, usable, now):
    """The offer with the newest price of its own source units, or the reason why it stays as it is.
    No age limit: whatever its age, a newer extraction is closer to today's price than the served one."""
    m = offer.get("metadata") or {}
    native = any(m.get(k) for k in NATIVE)
    pks = [str(p) for p in m.get("electroverseEvsePks") or [m.get("electroverseEvsePk")] if p is not None]
    found = [units[p] for p in pks if p in units]
    if not pks or not found:
        return None, "native_path" if native else "not_extracted_again"
    whole = lambda c: c[2] is not None and tariffs[c[2]]["type"] == "exact_grid"
    if native and not any(whole(c) for u in found for c in u[4]):
        return None, "native_path"
    if len(found) != len(pks) or any(u[1] != str(m.get("electroverseLocationPk")) for u in found) or offer.get("subscriptionId"):
        return None, "source_units_changed"
    observed, receipt = found[0][2], found[0][3]
    # An offer without any date comes from the first collections: every dated extraction is newer.
    if served_at(offer) and utc(observed) < utc(served_at(offer)):
        return None, "already_latest"
    if utc(observed) > now:
        return None, "extraction_date_invalid"
    only = {str(p) for p in m.get("connectorPks") or []}
    plugs = [c for u in found for c in u[4] if (c[0] in only if only else not str(c[1]).startswith("DOMESTIC"))]
    if only and {c[0] for c in plugs} != only:
        return None, "source_units_changed"
    prices = {c[2] for c in plugs}
    if len(prices) != 1 or prices & {None} or not prices <= usable:
        return None, "new_price_unsettled"
    pricing = tariffs[prices.pop()]
    same_day = served_at(offer) and utc(observed) == utc(served_at(offer))
    if pricing["type"] != "exact_grid" and (native or same_day):
        return None, "native_path" if native else "already_latest"
    if pricing == offer["pricing"]:
        return None, "same_price"
    meta = {k: v for k, v in m.items() if k not in ("tariffHash", *NATIVE)}
    meta.update(fetchedAt=observed, checkedAt=observed, **{MARK: {"lotReceipt": receipt, "previousObservedAt": served_at(offer)}})
    return {**offer, "pricing": pricing, "metadata": meta}, "renewed"


def relinked(offer, links, tariffs, usable, now, gone=True):
    """The offer with the newest price of its charging points, when the supplier replaced the units it was read from:
    every point is linked at one single newer price, to the same supplier site as before or, on another card, by its own
    exact code. The price of a power replaces another proof only when the units of that proof are `gone`."""
    m = offer.get("metadata") or {}
    found = [links.get(normalized(e)) for e in offer["evseIds"]]
    if not found or not all(found) or offer.get("subscriptionId"):
        return None
    if not gone and any(l["rule"] == RULES[5] for l in found):
        return None
    if len({l["price"] for l in found}) != 1 or not all(l["rule"] in RULES[:2] or l["rule"] != RULES[4] and l["site"] == str(m.get("electroverseLocationPk")) for l in found):
        return None
    link = min(found, key=lambda l: utc(l["observedAt"]))
    if link["price"] not in usable or utc(link["observedAt"]) > now or served_at(offer) and utc(link["observedAt"]) < utc(served_at(offer)):
        return None
    pricing = tariffs[link["price"]]
    kept = any(m.get(k) for k in NATIVE) or served_at(offer) and utc(link["observedAt"]) == utc(served_at(offer))
    if pricing == offer["pricing"] or kept and pricing["type"] != "exact_grid":
        return None
    meta = {k: v for k, v in m.items() if k not in ("tariffHash", *NATIVE)}
    meta.update(fetchedAt=link["observedAt"], checkedAt=link["observedAt"], **{MARK: {"lotReceipt": link["receipt"], "previousObservedAt": served_at(offer), "link": link["rule"]}})
    return {**offer, "pricing": pricing, "metadata": meta}


def metres(a, b, c, d):
    return 111320 * math.hypot(a - c, (b - d) * math.cos(math.radians(a)))


def confirmed(rows, tiles, positions, units, register, settled):
    """Hidden offer id -> current station, when the supplier's own position is that station, the plug is of the same kind
    and the price is the newest extracted one."""
    where = defaultdict(set)
    for row in register:
        for group in row[8]:
            for raw in group[6] or []:
                where[normalized(raw)].add((row[0], row[3], row[4], group[2]))
    offers = {o["id"]: o for t in tiles.values() for o in t["emspOffers"]}
    out = {}
    for r in rows:
        meta = (offers.get(r["offerId"]) or {}).get("metadata") or {}
        site = str(meta.get("electroverseLocationPk"))
        found = [where.get(normalized(e)) or set() for e in r["evseIds"]]
        places = {p[:3] for f in found for p in f}
        if r["offerId"] not in settled or site not in positions or not found or not all(found) or len(places) != 1 or [next(iter(places))[0]] != r["currentStationIds"]:
            continue
        station, lat, lon = places.pop()
        pks = [str(p) for p in meta.get("electroverseEvsePks") or [meta.get("electroverseEvsePk")] if p is not None]
        plugs = [c for p in pks if p in units and units[p][1] == site for c in units[p][4] if not str(c[1]).startswith("DOMESTIC")]
        kinds = {"DC" if any(w in str(c[1]).upper() for w in ("COMBO", "CCS", "CHADEMO")) else "AC" for c in plugs}
        if metres(*positions[site], lat, lon) <= SAME_PLACE and kinds and all(kinds & {p[3] for p in f} for f in found):
            out[r["offerId"]] = station
    return out


def write_tiles(root, files, inner, tiles, changed, shown=()):
    """Rewrite changed tiles, unhide confirmed offers, and renew every digest that binds them. Returns the new bytes by path."""
    out = {}
    for t in inner["tiles"]:
        if t["file"] in changed:
            raw = gzip.compress(encode(tiles[t["file"]]), mtime=0)
            t.update(count=len(tiles[t["file"]]["emspOffers"]), bytes=len(raw), sha256=sha(raw))
            out[PREFIX + t["file"]] = raw
    review = json.loads(gzip.decompress(verified_file(root, {"files": files}, REVIEW)))
    platform = review["platforms"]["electroverse"]
    if platform["manifestSha256"] != files[PREFIX + "manifest.json"]:
        raise ValueError("IRVE review does not bind the Electroverse manifest")
    out[PREFIX + "manifest.json"] = encode(inner)
    platform["manifestSha256"] = sha(out[PREFIX + "manifest.json"])
    if shown:
        platform["review"] = [r for r in platform["review"] if [shown.get(r["offerId"])] != r["currentStationIds"]]
    out[REVIEW] = gzip.compress(encode(review), mtime=0)
    return out


def overlay(links, tariffs, usable, served, before, now):
    """One offer per rule, price and extraction day; a link older than a week stays only if it was already served."""
    groups, evidence, held = defaultdict(list), {}, Counter()
    for l in links:
        proof = [l["rule"], l["site"], l["receipt"], l["observedAt"]]
        if l["code"] in served:
            held["already_served"] += 1
        elif l["price"] not in usable:
            held["price_not_calculable"] += 1
        elif utc(l["observedAt"]) > now or (now - utc(l["observedAt"]) > WEEK and before.get(l["code"]) != proof):
            held["extraction_too_old"] += 1
        else:
            groups[l["rule"], l["price"], l["observedAt"][:10]].append(l)
            evidence[l["code"]] = proof
    offers = []
    for (rule, price, day), found in groups.items():
        pricing = tariffs[price]
        offers.append({"id": f"electroverse-linked:{rule}:{sha(encode([pricing, day]))[:16]}", "provider": "Electroverse", "countries": ["FR"],
                       "currency": "EUR", "priority": 80, "verifiedScope": "exact_evse", "evseIds": sorted({i for l in found for i in l["ids"]}),
                       "pricing": pricing, "metadata": {"verified": True, "identityMode": rule, "timeZone": "Europe/Paris",
                                                        "checkedAt": min(l["observedAt"] for l in found), "source": "Electroverse national journal"}})
    return sorted(offers, key=lambda o: o["id"]), evidence, dict(held)


def add_route(registry):
    rows = [r for r in registry["sources"] if r.get("id") != ID]
    if any(r.get("path") == ROUTE["path"] for r in rows):
        raise ValueError("linked Electroverse path already routed")
    return {**registry, "sources": [*rows, ROUTE]}


def footer(renewals, evidence):
    rows = [r for r in renewals["sources"] if r["id"] != ID]
    rows.append({"id": ID, "countries": ["FR"], "disposition": "accepted", "served": {
        "source": "Electroverse France", "sourceRetrievedAt": min(v[3] for v in evidence["links"].values()), "runId": None, "artifactId": None, "state": "accepted"}})
    return {**renewals, "sources": rows}


def codes(tiles, hidden=()):
    """Charging points with an offer that the application shows: a hidden offer never keeps a proven link away."""
    return {normalized(e) for t in tiles.values() for o in t["emspOffers"] if o.get("id") not in hidden for e in o.get("evseIds") or []}


def hidden_offers(review):
    return {r["offerId"] for r in json.loads(gzip.decompress(review))["platforms"]["electroverse"]["review"]}


def evaluate(base, engine_id, found, apply=False, now=None, check=engine):
    now = now or dt.datetime.now(dt.timezone.utc)
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    files = manifest["files"]
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine_id:
        raise ValueError("parent manifest or engine")
    if found.get("schema") != "tcc/ev-fr-latest-candidates/v1" or found.get("publication") is not False:
        raise ValueError("candidate scope")
    if found["staticSha256"] != files[STATIC]:
        return {"decision": "register_changed", "publication": False}
    read = lambda p: verified_file(base, manifest, p)
    previous = json.loads(gzip.decompress(read(EVIDENCE))) if EVIDENCE in files else {"links": {}}
    tariffs = found["tariffs"]
    usable = set(check("tariffs", tariffs=tariffs)["usable"])

    inner, tiles = offer_tiles(base, files)
    units, linked = {u[0]: u for u in found["units"]}, {l["code"]: l for l in found["links"]}
    counts, fresh, energy, settled = Counter(), defaultdict(dict), 0, set()
    for name, tile in tiles.items():
        for i, offer in enumerate(tile["emspOffers"]):
            own = (offer.get("metadata") or {}).get("identityMode") == EXTENDED and all(
                linked.get(normalized(e), {}).get("rule") in RULES[:2] for e in offer["evseIds"])
            new, why = (None, "own_code_read") if own else renewed(offer, units, tariffs, usable, now)
            if why in ("own_code_read", "not_extracted_again", "source_units_changed", "new_price_unsettled", "native_path"):
                new = relinked(offer, linked, tariffs, usable, now, why in ("not_extracted_again", "source_units_changed"))
                why = "relinked" if new else why
            counts[why] += 1
            if why in ("renewed", "same_price", "already_latest", "native_path"):
                settled.add(offer["id"])
            if new:
                fresh[name][i] = new
                energy += {r["pricePerKwh"] for r in new["pricing"]["rules"] if "pricePerKwh" in r} != {r["pricePerKwh"] for r in offer["pricing"]["rules"] if "pricePerKwh" in r}
    hidden = json.loads(gzip.decompress(read(REVIEW)))["platforms"]["electroverse"]["review"]
    shown = confirmed(hidden, tiles, found.get("positions") or {}, units, json.loads(gzip.decompress(read(STATIC))), settled)
    waiting = counts["renewed"] + counts["relinked"] + len(shown)
    last = previous.get("tilesRenewedAt")
    due = waiting >= BATCH or (waiting and (not last or now - utc(last) >= EVERY))
    out = {}
    if due:
        for name, rows in fresh.items():
            for i, new in rows.items():
                tiles[name]["emspOffers"][i] = new
        out.update(write_tiles(base, files, inner, tiles, set(fresh), shown))
        last = now.isoformat(timespec="seconds").replace("+00:00", "Z")

    offers, links, held = overlay(found["links"], tariffs, usable, codes(tiles, {r["offerId"] for r in hidden} - (set(shown) if due else set())), previous["links"], now)
    if not offers or (previous["links"] and len(links) < .5 * len(previous["links"])):
        raise ValueError(f"linked coverage dropped: {len(links)}, {len(previous['links'])} before")
    document = {"schemaVersion": 1, "country": "FR", "generatedAt": max(v[3] for v in links.values()), "emspOffers": offers}
    proof = check("offers", document=document)
    evidence = {"policy": POLICY, "generation": found["generation"], "journal": found["journal"], "tilesRenewedAt": last,
                "offersSha256": sha(encode(document)), "links": links, "shown": {**previous.get("shown", {}), **(shown if due else {})}}
    out.update({PATH: encode(document), EVIDENCE: gzip.compress(encode(evidence), mtime=0),
                REGISTRY: encode(add_route(json.loads(read(REGISTRY)))), RENEWALS: encode(footer(json.loads(read(RENEWALS)), evidence))})
    changed = {p: b for p, b in out.items() if files.get(p) != sha(b)}
    report = {"publication": False, "tiles": {"decision": "renewed" if due else "waiting" if waiting else "none", "offers": dict(counts), "energyPriceChanged": energy, "hidden": len(hidden), "shownAgain": len(shown)},
              "links": {"chargingPoints": len(links), "byRule": dict(Counter(v[0] for v in links.values())), "offers": len(offers), "held": held},
              "runtimeProof": proof, "journal": found["journal"], "parentRevision": pointer["revision"], "changedPaths": len(changed)}
    if not due and PATH not in changed:
        return {"decision": "unchanged", **report}
    files.update({p: sha(b) for p, b in changed.items()})
    if apply:
        for p, b in changed.items():
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            (base / p).write_bytes(b)
        (base / DATA).write_bytes(encode(manifest))
    return {"decision": "accepted", **report}


def retain(target, source, old, manifest):
    """Keep both effects when a global build replaces the public data. target: served tree; source: candidate tree."""
    before, after = old["files"], manifest["files"]
    if old["engine"] != manifest["engine"] or not all(p in before for p in (PATH, EVIDENCE)) or not all(
            p in after for p in (PREFIX + "manifest.json", REVIEW, REGISTRY, RENEWALS)):
        return None
    kept = lambda p: verified_file(target, old, p)
    document, evidence = json.loads(kept(PATH)), json.loads(gzip.decompress(kept(EVIDENCE)))
    if evidence.get("policy") != POLICY or evidence["offersSha256"] != sha(kept(PATH)):
        raise ValueError("linked Electroverse proof unbound")
    prior = {o["id"]: o for t in offer_tiles(target, before)[1].values() for o in t["emspOffers"] if (o.get("metadata") or {}).get(MARK)}
    inner, tiles = offer_tiles(source, after)
    changed = set()
    for name, tile in tiles.items():
        for i, offer in enumerate(tile["emspOffers"]):
            mine = prior.get(offer.get("id"))
            if (mine and mine["evseIds"] == offer["evseIds"] and (not served_at(offer) or utc(served_at(offer)) < utc(served_at(mine)))
                    and not any((offer.get("metadata") or {}).get(k) for k in NATIVE)):
                tile["emspOffers"][i] = mine
                changed.add(name)
    # An offer confirmed at a station stays visible as long as the rebuilt register keeps it at that station.
    shown = evidence.get("shown", {})
    out = write_tiles(source, after, inner, tiles, changed, shown) if changed or shown else {}
    taken = codes(tiles, hidden_offers(out.get(REVIEW) or verified_file(source, manifest, REVIEW)))
    for offer in document["emspOffers"]:
        offer["evseIds"] = [e for e in offer["evseIds"] if normalized(e) not in taken]
    document["emspOffers"] = [o for o in document["emspOffers"] if o["evseIds"]]
    evidence["links"] = {k: v for k, v in evidence["links"].items() if k not in taken}
    if evidence["links"]:
        evidence["offersSha256"] = sha(encode(document))
        read = lambda p: json.loads(verified_file(source, manifest, p))
        out.update({PATH: encode(document), EVIDENCE: gzip.compress(encode(evidence), mtime=0),
                    REGISTRY: encode(add_route(read(REGISTRY))), RENEWALS: encode(footer(read(RENEWALS), evidence))})
    for p, b in out.items():
        (source / p).parent.mkdir(parents=True, exist_ok=True)
        (source / p).write_bytes(b)
        after[p] = sha(b)
    return {"tiles": len(changed), "links": len(evidence["links"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "apply"))
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    a = parser.parse_args()
    found = json.loads(gzip.decompress(a.candidates.read_bytes()))
    print(json.dumps(evaluate(a.base, a.engine, found, a.mode == "apply"), sort_keys=True))


if __name__ == "__main__":
    main()
