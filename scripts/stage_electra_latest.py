"""Electra eMSP France: every price served comes from the latest national collection.

A charging point is priced when its exact code is in the current register and Electra locates it within one kilometre of
that station; links qualified earlier are kept. When a location has several tariffs, a charging point gets one only with
proof: power limits written in the tariff, or a tariff id or price used elsewhere in the network on one kind only.
A point whose code differs between the two sources gets its price through the links of electra_links.py.
A point whose tariff cannot be told gets every tariff of its location: the page shows both ends and ranks none.
"""
import argparse, copy, datetime, gzip, io, json, math, os, subprocess, zipfile
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
import stage_electra_scoped as core
from electra_links import RULES, Links, by_order, by_use, energy, explained, family, fingerprint, price_use
from stage_v9_collection import api, candidates, latest_candidates, download, verified_files, sha, utc
from verified_time_fees import KINDS, catalogue, exact_grid, exact_pricing, schedule

POLICY = "electra_latest_national_v6"
LINKED = "linked_irve_station"
MARK = "latestNationalReceipt"
SOURCE, PARTIAL = "FR:electra_platform", "tcc-v9-electra-partial-review"
MEMBER = "source-locations.json.gz"
REGISTRY, RENEWALS = "runtime/data/v9/source-registry.json", "snapshot-inputs/source-renewals.json"
ID = "france-electra-platform"
RESIDUALS = core.PREFIX + "residuals.json.gz"
EV, EV_LINKED = "snapshot-inputs/FR/platforms/electroverse/", "runtime/data/v9/france-electroverse-linked-offers.json"
# Receipts of the earlier partial updates, superseded by a complete one.
SUPERSEDED = ("nativeHomogeneousScopeReceipts", "nativeScheduledHomogeneousReceipts", "nativeHeldScopeRequalificationReceipt", "nativeLocalHeldScopeRequalificationReceipt")
NEAR, PROOF_STATIONS, ATTEMPTS = 1000, 2, 3
SEVERAL, MOST = "one_of_several_tariffs", 4
SESSION_START = {"priceSelectionBasis": "session_start_local_time", "tariffStartLockEvidence": "electra_official_2026-10-10"}
key = core.norm
KIND = lambda connector: "DC" if any(w in connector for w in ("ccs", "chademo", "type4", "combo")) else "AC"
cpo = lambda place: ((place.get("cpo") or {}).get("name") or "")


def metres(a, b, c, d):
    return 111320 * math.hypot(a - c, (b - d) * math.cos(math.radians(a)))


def content(tariff):
    return json.dumps([tariff.get("currency"), tariff.get("currentPricePerKwh"), sorted(json.dumps(e, sort_keys=True) for e in tariff.get("elements") or [])])


def current(tariff, today):
    """The tariff without the periods that are over or still to come."""
    if not any((e.get("restrictions") or {}).get(k) for e in tariff.get("elements") or [] for k in ("startDate", "endDate")):
        return tariff
    dates = lambda e: ((e.get("restrictions") or {}).get("startDate") or "", (e.get("restrictions") or {}).get("endDate") or "9999")
    return {**tariff, "elements": [{**e, "restrictions": {k: v for k, v in (e.get("restrictions") or {}).items() if k not in ("startDate", "endDate")}}
                                   for e in tariff["elements"] if dates(e)[0] <= today < dates(e)[1]]}


def at_once(tariff):
    """EnBW writes that energy is due "from one second" on: that is from the start."""
    limits = [e.get("restrictions") or {} for e in tariff.get("elements") or []]
    if not any(r.get("minDuration") == 1 for r in limits) or any(r.get("maxDuration") == 1 for r in limits):
        return tariff
    return {**tariff, "elements": [{**e, "restrictions": {k: v for k, v in (e.get("restrictions") or {}).items() if k != "minDuration" or v != 1}} for e in tariff["elements"]]}


def compile_all(places, former=None):
    """Tariff content -> engine pricing, compiled once by the collector's own code. former: the form served before a rewrite."""
    distinct, today = {}, datetime.date.today().isoformat()
    for p in places:
        for t in p.get("chargeTariffs") or []:
            distinct.setdefault(content(t), at_once(current(t, today)))
    done = subprocess.run(["node", str(Path(__file__).with_name("electra_tariff_compiler.mjs"))], input=json.dumps(list(distinct.values())), text=True, capture_output=True)
    if done.returncode:
        raise ValueError("tariff compiler: " + done.stderr[-800:])
    out = {}
    for (name, tariff), pricing in zip(distinct.items(), json.loads(done.stdout), strict=True):
        if pricing is not None:
            terms = schedule({"chargeTariffs": [tariff]})
            rules = pricing["rules"]
            if terms and any(r["afterMinutesRate"] > 0 for r in rules) and all(r["pricePerKwh"] == terms[0] for r in rules):
                pricing["verifiedTimeBands"] = terms
                for r in rules:
                    if r["afterMinutesRate"] > 0:
                        r["afterMinutesComponent"] = "CONNECTED_TIME"
            else:
                hard = any(r["afterMinutesRate"] > 0 and (len(rules) > 1 or not r["afterMinutesComponent"] or r["chargePerMinute"] or r["idlePerMinute"]) for r in rules)
                limits = [e.get("restrictions") or {} for e in tariff.get("elements") or []]
                fees = any(c["type"] != "ENERGY" and c["price"] for e in tariff.get("elements") or [] for c in e.get("priceComponents") or [])
                earlier = exact_pricing(tariff) if hard else None
                exact = earlier if earlier and "verifiedTimeBands" in earlier else None
                # The collector's form does not say everything: read the published elements in order.
                if not exact and (hard or any(x.get("minDuration") or x.get("maxDuration") or fees and (x.get("startTime") or x.get("endTime") or x.get("dayOfWeek")) for x in limits)):
                    exact = exact_grid(tariff)
                if exact and former is not None:
                    former[name] = [plain(x) for x in (pricing, earlier) if x]
                kinds = [c["type"] for e in tariff.get("elements") or [] for c in e.get("priceComponents") or []]
                # Several energy prices whose order contradicts itself: no price rather than a wrong one.
                pricing = exact or (None if kinds.count("ENERGY") > 1 and not {*kinds} - {*KINDS} and not exact_grid(tariff) else pricing)
        out[name] = pricing
    return out


def register(rows):
    """Code -> (station row, kind, kW), for codes held by one single station."""
    found = defaultdict(list)
    for row in rows:
        for group in row[8]:
            for raw in group[6] or []:
                if key(raw):
                    found[key(raw)].append((row, group, raw))
    out = {}
    for code, hits in found.items():
        if len({r[0] for r, _, _ in hits}) == 1:
            profiles = {(g[2], g[3]) for _, g, _ in hits}
            out[code] = {"row": hits[0][0], "raw": hits[0][2], "profile": next(iter(profiles)) if len(profiles) == 1 else None}
    return out


def learn(places, known):
    """(network, tariff id) -> the one kind of connector it is used on, seen at several single-kind, single-tariff stations."""
    seen = defaultdict(lambda: defaultdict(set))
    for p in places:
        profiles = [(known.get(key(e.get("evseId"))) or {}).get("profile") for e in p.get("evses") or []]
        tariffs = p.get("chargeTariffs") or []
        if len(tariffs) == 1 and profiles and all(profiles) and len({k for k, _ in profiles}) == 1:
            seen[cpo(p), tariffs[0].get("chargeTariffId")][profiles[0][0]].add(p["id"])
    return {t: next(iter(k)) if len(k) == 1 else None for t, k in seen.items() if len(k) > 1 or len(next(iter(k.values()))) >= PROOF_STATIONS}


def limits(tariff):
    """The power range written in every element of the tariff, else None."""
    ranges = []
    for e in tariff.get("elements") or []:
        r = e.get("restrictions") or {}
        if r.get("minPower") is None and r.get("maxPower") is None:
            return None
        ranges.append((r.get("minPower") or 0, r.get("maxPower") or math.inf))
    return (max(a for a, _ in ranges), min(b for _, b in ranges)) if ranges else None


def congested(tariff):
    """The tariff bills congestion, which Electra does on its fast chargers only."""
    return any(c.get("type") == "CONGESTION_TIME" and (c.get("price") or 0) > 0 for e in tariff.get("elements") or [] for c in e.get("priceComponents") or [])


def attribute(place, profiles, kinds):
    """profile -> (tariff, proof) for each kind and power of connector present at the location."""
    groups = {}
    for t in place.get("chargeTariffs") or []:
        groups.setdefault(content(t), []).append(t)
    if len(groups) == 1:
        only = next(iter(groups.values()))[0]
        return {p: (only, "single_tariff") for p in {*profiles, None}}
    out = {}
    if cpo(place) == "Electra" and len(groups) == 2:
        fast, slow = sorted((g[0] for g in groups.values()), key=congested, reverse=True)
        if congested(fast) and not congested(slow):
            return {p: (fast if p[0] == "DC" else slow, "congestion_fee_on_fast_chargers_only") for p in profiles if p}
    bounds = {c: limits(g[0]) for c, g in groups.items()}
    if groups and all(bounds.values()):
        for p in {p for p in profiles if p}:
            fits = [c for c, (low, high) in bounds.items() if low <= p[1] <= high]
            if len(fits) == 1:
                out[p] = groups[fits[0]][0], "power_limits"
        return out
    present = {k for k in (KIND(c) for c in place.get("connectorTypes") or []) if k} | {p[0] for p in profiles if p}
    proved, open_ = defaultdict(list), []
    for c, g in groups.items():
        use = {kinds.get((cpo(place), t.get("chargeTariffId"))) for t in g}
        if len(use) == 1 and None not in use:
            proved[use.pop()].append(c)
        else:
            open_.append(c)
    if len(open_) == 1 and len(groups) == 2 and len(present) == 2 and len(proved) == 1:
        # Every kind present needs a tariff, so the other kind has the remaining one. The first kind could use both when
        # it has several power levels: it then gets none.
        [first] = proved
        if len({p[1] for p in profiles if p and p[0] == first}) > 1:
            proved[first] = []
        [other] = present - {first}
        proved[other], proof = open_, {first: "tariff_used_on_one_kind_only", other: "remaining_tariff_of_the_other_kind"}
    elif open_:
        return out
    else:
        proof = dict.fromkeys(present, "tariff_used_on_one_kind_only")
    price = {k: groups[c[0]][0].get("currentPricePerKwh") for k, c in proved.items() if len(c) == 1}
    if len(price) == 2 and (price["DC"] or 0) < (price["AC"] or 0):
        return out  # Fast charging cheaper than slow charging: more likely a wrong proof than a real price list.
    for kind in price:
        out.update({p: (groups[proved[kind][0]][0], proof[kind]) for p in profiles if p and p[0] == kind})
    return out


def possible(place, profile, kinds, compiled):
    """The two to four different prices that this point can have, when nothing tells which one applies; else none."""
    prices = [(t, compiled.get(content(t))) for t in place.get("chargeTariffs") or []]
    if not all(pricing and energy(pricing) > 0 for _, pricing in prices):
        return []
    if profile:
        ranges = [(t, c, limits(t) or (0, math.inf)) for t, c in prices]
        prices = [(t, c) for t, c, (low, high) in ranges if low <= profile[1] <= high]
    distinct = lambda found: {json.dumps(plain(c)): t for t, c in sorted(found, key=lambda x: str(x[0].get("chargeTariffId")), reverse=True)}
    out = distinct([(t, c) for t, c in prices if not profile or kinds.get((cpo(place), t.get("chargeTariffId"))) in (None, profile[0])])
    if len(out) < 2:
        out = distinct(prices)
    return [out[k] for k in sorted(out)] if 2 <= len(out) <= MOST else []


def congestion(pricing):
    """Electra asks this fee on direct current only, after 80 % and when the station is full; the amounts are those of the tariff itself."""
    bands = [b for r in pricing["rules"] for b in r.get("ocpiCongestionDurationBands") or [] if b[2] and b[2] > 0]
    if not bands:
        return None
    start, end, rate = bands[0]
    return {"requiresSaturation": True, "startsAtSoc": 80, "graceMinutes": start / 60, "rateEurPerMinute": rate, "capEur": round((end - start) / 60 * rate, 2) if end else None, "dcOnly": True}


def offer(p, here, tariff, pricing, proof, dates, mode, evidence, ident=None):
    pricing = copy.deepcopy(pricing)
    if cpo(p) == "Electra":
        pricing.update(SESSION_START)
        if policy := congestion(pricing):
            for r in pricing["rules"]:
                r["electraCongestionPolicy"] = policy
    return {"id": ident or f"electra-platform:{p['id']}:{key(here['raw'])}", "provider": "Electra", "countries": ["FR"], "currency": pricing["rules"][0]["currency"], "priority": 82, "evseIds": [here["raw"]], "pricing": pricing,
            "metadata": {"verified": True, "verifiedScope": "station" if mode == LINKED else "exact_evse", "identityMode": mode, "associationEvidence": evidence, "electraLocationId": p["id"], "nationalEvseId": here["raw"], "cpo": cpo(p) or None,
                         "operator": (p.get("operator") or {}).get("name"), "source": "Electra eMSP GraphQL", "tariffId": tariff.get("chargeTariffId"), "tariffAttributionEvidence": proof, "checkedAt": dates[p["id"]]}}


def add(tiles, made, here):
    tiles[f"t_{math.floor(here['row'][3] * 2)}_{math.floor(here['row'][4] * 2)}"].append(made)


def duplicates(places, known, count, earlier, compiled):
    """code -> the one location that prices it, when several locations list the code and all of them ask the same prices."""
    listed = defaultdict(list)
    for p in places:
        for code in {key(e.get("evseId")) for e in p.get("evses") or []}:
            if count[code] > 1 and code in known:
                listed[code].append(p)
    out = {}
    for code, found in listed.items():
        prices = {tuple(sorted({str(fingerprint(t, compiled, content, plain)) for t in p.get("chargeTariffs") or []})) for p in found}
        row = known[code]["row"]
        near = [(code not in earlier.get(p["id"], {}), metres(g["latitude"], g["longitude"], row[3], row[4]), p["id"]) for p in found if isinstance((g := p.get("coordinates") or {}).get("latitude"), (int, float)) and isinstance(g.get("longitude"), (int, float))]
        if len(prices) == 1 and near and min(near)[1] <= NEAR:
            out[code] = min(near)[2]
    return out


def compile_electra(places, dates, rows, served, reference=None):
    """(offers by tile, residual locations, summary) from the collected locations, the register and the served offers."""
    former = {}
    known, compiled = register(rows), compile_all(places, former)
    there = {}
    for row in rows if reference else ():
        for group in row[8]:
            for raw in group[6] or []:
                if key(raw) in reference:
                    there.setdefault(row[0], defaultdict(set))[group[2]].add(reference[key(raw)])
    kinds = learn(places, known)
    linked = Links(places, rows, known, key, KIND, cpo).all()
    use = price_use(places, known, compiled, content, plain, key, cpo, linked)
    earlier = defaultdict(dict)
    for o in served:
        if len(o["evseIds"]) == 1 and o["metadata"].get("identityMode") != LINKED and o["metadata"].get("tariffAttributionEvidence") != SEVERAL:
            earlier[o["metadata"].get("electraLocationId")][key(o["evseIds"][0])] = o
    count = Counter(key(e.get("evseId")) for p in places for e in {key(e.get("evseId")): e for e in p.get("evses") or []}.values())
    tiles, residual, stats = defaultdict(list), [], Counter()
    changes, before_ids = Counter(), {o["id"]: o for o in served}
    keeper = duplicates(places, known, count, earlier, compiled)
    proposals, untold = defaultdict(list), {}
    for p in places:
        geo, old = p.get("coordinates") or {}, earlier.get(p["id"], {})
        codes = {key(e.get("evseId")): e for e in p.get("evses") or [] if key(e.get("evseId"))}
        targets, pending = {}, []
        for code in {**codes, **{c: None for c in old}}:
            here, before = known.get(code), old.get(code)
            if here is None:
                why = "not_in_register"
            elif before is None and count[code] > 1 and code in keeper:
                if keeper[code] != p["id"]:
                    stats["same code and price at a neighbouring location"] += 1
                    continue
                targets[code] = here
                continue
            elif before is None and count[code] > 1:
                why = "code_at_several_locations"
            elif code not in codes and before["metadata"].get("identityMode") != "curated_irve_location":
                why = "no_longer_listed"
            elif before is None and not (all(isinstance(geo.get(k), (int, float)) for k in ("latitude", "longitude")) and metres(geo["latitude"], geo["longitude"], here["row"][3], here["row"][4]) <= NEAR):
                why = "code_found_far_away"
            else:
                targets[code] = here
                continue
            pending.append((code, why))
        if p["id"] in linked:
            pending = [(c, "code_unknown_but_station_linked" if why == "not_in_register" else why) for c, why in pending]
        profiles = {h["profile"] for h in targets.values()}
        # An unknown connector at the location makes the attribution of several tariffs unsafe, unless its link tells it.
        links = {c: known[c] for c in linked.get(p["id"], {})}
        clear = explained({c for c in codes if c not in known}, linked.get(p["id"], {}), known)
        whole = {known[c]["profile"] if c in known else clear.get(c) for c in codes if c in known or clear.get(c) or c not in clear} | profiles
        whole |= {h["profile"] for h in links.values()}
        present = {KIND(c) for c in p.get("connectorTypes") or []} | {x[0] for x in whole if x}
        here_too = {c for c in {*targets, *links}}
        stations, seen = {known[c]["row"][0] for c in here_too}, defaultdict(set)
        for station in stations:
            for kind, prices in there.get(station, {}).items():
                seen[kind] |= prices
        ordered, used = by_order(p, whole, present, seen, compiled, content, plain), by_use(p, whole, present, use, compiled, content, plain, cpo, family(here_too))
        if any(plain(compiled[content(used[x][0])]) != plain(compiled[content(ordered[x][0])]) for x in {*used} & {*ordered}):
            stats["two proofs disagree"] += 1
            ordered = used = {}
        chosen = {**ordered, **used, **attribute(p, whole, kinds)}
        for code, here in links.items():
            tariff, proof = chosen.get(here["profile"]) or (None, None)
            rule, distance = linked[p["id"]][code]
            proposals[code].append((rule, distance, p["id"], p, tariff if tariff and compiled.get(content(tariff)) else None, proof))
        for code, here in targets.items():
            before = old.get(code)
            tariff, proof = chosen.get(here["profile"]) or (None, None)
            pricing = compiled.get(content(tariff)) if tariff else None
            if pricing is None and before is not None and not tariff:
                # Several tariffs: the earlier link stays valid while its exact price is still one of them.
                same = [t for t in p.get("chargeTariffs") or [] if plain(before["pricing"]) in (plain(compiled.get(content(t))), *former.get(content(t), ()))]
                if same:
                    tariff, proof, pricing = same[0], before["metadata"].get("tariffAttributionEvidence") or "earlier_link_same_price", compiled[content(same[0])]
            if pricing is None:
                if not tariff and code in codes:
                    untold[code] = (p, possible(p, here["profile"], kinds, compiled), "exact_national_irve_evse", None)
                pending.append((code, "no_tariff" if not p.get("chargeTariffs") else "unsupported_tariff" if tariff else "several_tariffs_without_proof"))
                continue
            curated = before is not None and code not in codes
            mode = ("curated_irve_location", before["metadata"].get("associationEvidence")) if curated else ("exact_national_irve_evse", None)
            add(tiles, offer(p, here, tariff, pricing, proof, dates, *mode, ident=before and before["id"]), here)
            stats["proof " + proof] += 1
            changes["new" if before is None else "same price" if plain(before["pricing"]) == plain(pricing) else "price updated"] += 1
        if pending:
            for _, why in pending:
                stats["held " + why] += 1
            reason = Counter(w for _, w in pending).most_common(1)[0][0]
            residual.append({"electraLocationId": p["id"], "name": p.get("name"), "city": p.get("city"), "postalCode": p.get("postalCode"), "coordinates": p.get("coordinates"), "cpo": cpo(p) or None, "reason": reason,
                             "evses": [{"evseId": (codes.get(c) or {}).get("evseId") or c, "reason": w} for c, w in sorted(pending)]})
    priced = {key(o["evseIds"][0]) for t in tiles.values() for o in t}
    for code, found in sorted(proposals.items()):
        if code in priced:
            continue
        found = sorted((f for f in found if f[4]), key=lambda f: f[:3])
        best = [f for f in found if f[0] == found[0][0]]
        if not found:
            stats["linked, tariff not proved"] += 1
            first = sorted(proposals[code], key=lambda f: f[:3])
            if code not in untold and len({f[2] for f in first if f[0] == first[0][0]}) == 1:
                rule, distance, _, p = first[0][:4]
                untold[code] = (p, possible(p, known[code]["profile"], kinds, compiled), LINKED, {"method": RULES[rule], "distanceMeters": round(distance)})
        elif len({fingerprint(f[4], compiled, content, plain) for f in best}) > 1:
            stats["linked, locations disagree on the price"] += 1
        else:
            rule, distance, _, p, tariff, proof = best[0]
            made = offer(p, known[code], tariff, compiled[content(tariff)], proof, dates, LINKED, {"method": RULES[rule], "distanceMeters": round(distance)})
            add(tiles, made, known[code])
            stats["link " + RULES[rule]] += 1
            old = before_ids.get(made["id"])
            changes["new" if old is None else "same price" if plain(old["pricing"]) == plain(made["pricing"]) else "price updated"] += 1
    priced = {key(o["evseIds"][0]) for t in tiles.values() for o in t}
    for code, (p, tariffs, mode, evidence) in sorted(untold.items()):
        if code in priced or not tariffs:
            continue
        stats["every tariff of the location"] += 1
        for tariff in tariffs:
            made = offer(p, known[code], tariff, compiled[content(tariff)], SEVERAL, dates, mode, evidence, f"electra-platform:{p['id']}:{code}:{tariff.get('chargeTariffId')}")
            add(tiles, made, known[code])
            old = before_ids.get(made["id"])
            changes["new" if old is None else "same price" if plain(old["pricing"]) == plain(made["pricing"]) else "price updated"] += 1
    ids = Counter(o["id"] for t in tiles.values() for o in t)
    if any(n > 1 for n in ids.values()):
        raise ValueError("offer id used twice")
    changes["withdrawn"] = len({o["id"] for o in served} - set(ids))
    return tiles, residual, {"offers": sum(ids.values()), "changes": dict(sorted(changes.items())), "detail": dict(sorted(stats.items())), "learnedTariffs": Counter(str(k) for k in kinds.values())}


def plain(pricing):
    """What the driver pays, whatever extra evidence the pricing carries."""
    return pricing and [[r.get(k) or 0 for k in ("scope", "start", "end", "pricePerKwh", "chargePerMinute", "connectionFee", "idlePerMinute", "congestionTimePerMinute", "afterMinutesRate", "afterMinutesThreshold", "ocpiCongestionDurationBands", "minDurationMinutes", "maxDurationMinutes", "connectedTimeFreeMinutes", "connectedTimePerMinuteAfterFreeEur")] + [r.get("days"), pricing.get("verifiedTimeBands") or pricing.get("grid")] for r in pricing["rules"]]


def usable(doc):
    """A partial reading is used only when every page was read and the list moved by a few locations meanwhile."""
    c = doc.get("coverage") or {}
    drift = max(2, math.ceil((c.get("initialTotal") or 0) * .001))
    return (doc.get("country") == "FR" and c.get("pagesExpected", 0) > 0 and c.get("pagesRead") == c.get("pagesExpected") and c.get("duplicates", 99999) <= drift
            and isinstance(c.get("terminalTotal"), int) and abs(c.get("uniqueLocations", 0) - c["terminalTotal"]) <= drift)


def partial(art):
    raw = download(art["id"])
    if len(raw) != art["size_in_bytes"] or "sha256:" + sha(raw) != art["digest"]:
        raise ValueError("Archive size or digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        [name] = [n for n in z.namelist() if n.endswith("partial-" + MEMBER)]
        return json.loads(gzip.decompress(z.read(name)))


def newest(pinned):
    """Latest complete collection, plus a later reading of the whole list if one exists: [(document, artifact)], newest first."""
    def pick(source, ids, **kind):
        if ids is None:
            return islice(latest_candidates(source, **kind), ATTEMPTS)
        return candidates([api(f"/artifacts/{int(i)}") for i in ids], source, lambda run: api(f"/runs/{int(run)}"), **kind)
    def complete(a):
        files = verified_files(download(a["id"]), SOURCE, a)[1]
        [name] = [n for n in files if n.rsplit("/", 1)[-1] == MEMBER]
        return json.loads(gzip.decompress(files[name]))
    full, art = next((complete(a), a) for a in pick(SOURCE, pinned and pinned[-1:]))
    out = [(full, art)]
    for a in pick(SOURCE, pinned and pinned[:-1], artifact_name=PARTIAL):
        doc = partial(a)
        if usable(doc) and utc(doc["generatedAt"]) > utc(full["generatedAt"]):
            out.insert(0, (doc, a))
            break
    return out


def merge(readings):
    """Each location as last read. One missing from the later, not quite complete reading keeps its previous state."""
    places, dates = {}, {}
    for doc, _ in readings:
        ids = Counter(p["id"] for p in doc["locations"])
        for p in doc["locations"]:
            if ids[p["id"]] == 1 and p["id"] not in places and p.get("country") == "FR":
                places[p["id"]], dates[p["id"]] = p, doc["generatedAt"]
    return list(places.values()), dates


def electroverse(base, files):
    """Code -> energy price served through Electroverse, only used to order the two tariffs of a station."""
    hidden = {r["offerId"] for r in core.read(base, files, core.REVIEW)["platforms"]["electroverse"]["review"] if isinstance(r, dict)}
    out = {}
    for path in [p for p in files if p == EV_LINKED or p.startswith(EV + "t_")]:
        for o in core.read(base, files, path)["emspOffers"]:
            if o["id"] not in hidden and (price := energy(o["pricing"])) > 0:
                out.update({key(e): price for e in o["evseIds"]})
    return out


def registry_fields(source, archive):
    zero = [p["id"] for p in archive["locations"] if len(p.get("chargeTariffs") or []) == 1 and any(c.get("type") == "ENERGY" and c.get("price") == 0 for e in p["chargeTariffs"][0].get("elements") or [] for c in e.get("priceComponents") or [])]
    source.update(tariffCollectedAt=archive["generatedAt"], verifiedZeroEnergyLocations=zero, verifiedTimeFees=catalogue(archive))


def compiled(base, engine, selection=None):
    pointer, raw = json.loads((base / core.POINTER).read_bytes()), (base / core.DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    files = manifest["files"]
    before = dict(files)
    index, tiles = core.tiles(base, files)
    readings = newest(selection and selection["artifacts"])
    stamp, artifacts = readings[0][0]["generatedAt"], [a["id"] for _, a in readings]
    prior = index.get(MARK)
    review = core.read(base, files, core.REVIEW)
    platform = review["platforms"]["electra"]
    renewed = json.loads((base / RENEWALS).read_bytes())
    national = next((r.get("served") for r in renewed["sources"] if r["id"] == "france-national"), None)
    if prior and prior["policy"] == POLICY and utc(stamp) <= utc(prior["retrievedAt"]) and prior["register"] == files[core.STATIC]:
        return None, {"decision": "unchanged", "publication": False, "artifacts": artifacts}
    places, dates = merge(readings)
    served = [o for t in tiles.values() for o in t["emspOffers"]]
    hidden = {r["offerId"] for r in platform["review"]}
    made, residual, summary = compile_electra(places, dates, core.read(base, files, core.STATIC), served, electroverse(base, files))
    shown = sum(o["id"] not in hidden for o in served)
    summary["shownBefore"], summary["hiddenBefore"], summary["evseShown"] = shown, len(served) - shown, len({key(o["evseIds"][0]) for t in made.values() for o in t if o["metadata"]["tariffAttributionEvidence"] != SEVERAL})
    if summary["offers"] < .9 * shown:
        raise ValueError(f"far fewer prices than served: {summary}")
    archive = {"schemaVersion": 1, "country": "FR", "generatedAt": stamp, "source": "Electra GraphQL compatible France locations", "locations": places}
    listed = []
    for path in [p for p in files if p.startswith(core.PREFIX + "t_")]:
        if path[len(core.PREFIX):-8] not in made:
            del files[path]
            (base / path).unlink()
    for name, offers in sorted(made.items()):
        body = core.write(base, files, f"{core.PREFIX}{name}.json.gz", {"schemaVersion": 1, "country": "FR", "emspOffers": sorted(offers, key=lambda o: o["id"])})
        a, b = map(int, name[2:].split("_"))
        listed.append({"id": name, "file": name + ".json.gz", "minLat": a / 2, "maxLat": (a + 1) / 2, "minLon": b / 2, "maxLon": (b + 1) / 2, "count": len(offers), "bytes": len(body), "sha256": sha(body)})
    core.write(base, files, core.PREFIX + MEMBER, archive)
    core.write(base, files, RESIDUALS, {"schemaVersion": 1, "country": "FR", "generatedAt": stamp, "locations": residual})
    newest_run = readings[0][1]["workflow_run"]["id"]
    receipt = {"policy": POLICY, "retrievedAt": stamp, "completeAt": readings[-1][0]["generatedAt"], "artifacts": artifacts, "runId": newest_run, "register": files[core.STATIC], "summary": summary}
    for name in SUPERSEDED:
        index.pop(name, None)
    index.update(generatedAt=stamp, tiles=listed, tileCount=len(listed), rejected={k[5:]: n for k, n in summary["detail"].items() if k.startswith("held ")}, **{MARK: receipt})
    index["stats"].update(publishedOffers=summary["offers"], publishedEvseIds=summary["evseShown"], publishedLocations=len({o["metadata"]["electraLocationId"] for t in made.values() for o in t}), sourceLocationCount=len(places),
                          sourceEvseCount=sum(len(p.get("evses") or []) for p in places), retainedUnmatchedLocations=len(residual))
    core.write(base, files, core.INDEX, index)
    # Every served offer was just checked against the current register: nothing is left to hide.
    review["platforms"]["electra"] = {"evaluatedOffers": summary["offers"], "manifestSha256": files[core.INDEX], "rawTariffAdmission": False, "review": [], "state": "verified_on_current_register", "transitions": {}, "verifiedRenumberings": 0}
    core.write(base, files, core.REVIEW, review)
    registry = json.loads((base / REGISTRY).read_bytes())
    registry_fields(core_row(registry), archive)
    core.write(base, files, REGISTRY, registry)
    footer(renewed, receipt)
    core.write(base, files, RENEWALS, renewed)
    manifest["files"] = dict(sorted(files.items()))
    (base / core.DATA).write_bytes(core.encode(manifest))
    changed = sorted(p for p in {*before, *files} if before.get(p) != files.get(p))
    if any(not p.startswith(core.PREFIX) and p not in (core.REVIEW, REGISTRY, RENEWALS) for p in changed) or any((base / p).stat().st_size > 95_000_000 for p in changed if p in files):
        raise ValueError("publication scope")
    return made, {"decision": "accepted", "publication": False, "artifacts": artifacts, "retrievedAt": stamp, "summary": summary, "parentRevision": pointer["revision"], "changedPaths": len(changed), "national": national and national.get("sourceRetrievedAt")}


def core_row(registry):
    [source] = [s for s in registry["sources"] if s["id"] == ID]
    return source


def footer(renewals, receipt):
    entry = {"id": ID, "countries": ["FR"], "disposition": "accepted", "served": {"source": "Electra eMSP", "sourceRetrievedAt": receipt["retrievedAt"], "runId": receipt["runId"], "artifactId": receipt["artifacts"][0], "state": "accepted"}}
    renewals["sources"] = [*(r for r in renewals["sources"] if r["id"] != ID), entry]


def engine_check(made):
    """Every distinct price goes through the served engine; plain energy prices are compared to the cent."""
    seen = {}
    for offers in made.values():
        for o in offers:
            seen.setdefault(json.dumps(o["pricing"], sort_keys=True), o)
    done = subprocess.run(["node", "scripts/verify_electra_latest.cjs"], input=json.dumps(list(seen.values())), text=True, capture_output=True)
    if done.returncode:
        raise ValueError("engine check: " + done.stderr[-1500:])
    return json.loads(done.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply", "paths"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    if a.mode == "paths":
        print("\n".join((core.DATA, RENEWALS, REGISTRY, core.REVIEW, core.STATIC, core.PREFIX.rstrip("/"), EV.rstrip("/"), EV_LINKED)))
        return
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    made, report = compiled(a.base, a.engine, chosen)
    if made:
        report["runtimeProof"] = engine_check(made)
    print(json.dumps(report, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
