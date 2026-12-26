"""Renew the Swiss charging points and operator tariffs from the SFOE national register (OCPI).

The register replaced its former download in December 2026. It is complete for the operators it lists; stations of
operators it does not list yet stay as served. An operator tariff is linked through its exact (country, party, id)
key only, and a tariff the engine cannot express keeps the price already served.
"""
import argparse, copy, gzip, json, math, re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
from stage_v9_collection import api, candidates, latest_candidates, download, verified_files, sha, utc
from stage_verified_uk_pcpr import encode, row, verified_file
from offer_groups import grouped, single
from stage_official_cards import CH as OFFERS, FEEDS, ID as CARDS, IT_ROW, apply_ch

POLICY = "swiss_national_ocpi_v1"
SOURCE, ARTIFACT, WORKFLOW = "CH:national_ocpi", "swiss-national-ocpi-1", ".github/workflows/swiss-national-ocpi-daily.yml"
STATIC, STATIC_INDEX = "runtime/data/v9/switzerland-static", "runtime/data/v9/switzerland-static/manifest.json"
AVIA = "snapshot-inputs/CH/direct/avia-guest-direct-tariffs.json"
RENEWALS, DATA, POINTER = "snapshot-inputs/source-renewals.json", "data-manifest.json", "current.json"
ROW, OFFER_ROW = "switzerland-national", "switzerland-verified-offers"
REGISTER = "https://api.emobility-prod.prometheon.bfe.admin.ch/ocpi/"
BOX = (45.7, 47.9, 5.9, 10.6)
VAT = 1.081
# Parties that leave the VAT rate empty. Net or gross was settled against their public prices:
# AVIA guest prices, Lidl card, Cariqa/ChargePoint and naturenergie prices are the net figure plus VAT;
# EKZ prints the same figure in its own tariff text; eCarUp and Plenitude equal their public prices.
NET_WITHOUT_RATE, GROSS_WITHOUT_RATE = {"AVI", "LDL", "CPI", "EDH"}, {"ECU", "073", "PLN", "PAR"}
# JOYA bills its time fee on connected time ("+ 0.25 CHF/min from minute 61").
CONNECTED = {"SUI", "GFS", "360", "EWZ", "IOY", "ELC"}
# IWB prints other prices for one-off payment than the register (48/60/64 centimes): its own page wins.
OWN_PAGE_WINS = {"IWB"}
CARD_PROVIDERS = {"MIG": "Migrol / M-Charge", "SHE": "Shell Recharge / evpass", "FAS": "Fastned", "LDL": "Lidl"}
PROVIDERS = {"ECU": "eCarUp", "SUI": "Swisscharge", "GFS": "JOYA", "360": "JOYA (Energie 360)", "EWZ": "ewz", "ELC": "Electra", "POW": "PowerUp by AGROLA", "IOY": "IONITY",
             "PLN": "Plenitude On The Road", "073": "EKZ", "PAR": "Partino", "SIN": "Sintio", "EVL": "Evlink", "AVI": "AVIA VOLT direct", "EDH": "naturenergie", "AGR": "AGROLA",
             "CPI": "ChargePoint", "EVT": "EVTEC"}
OPERATORS = {"GFS": "JOYA", "073": "EKZ", "SIN": "Sintio", "EVL": "Evlink"}
# Same charger, new operator code: GOFAST and MOVE joined JOYA on 1 October 2026, saascharge moved to EKZ.
SUCCESSOR = {"GFT": "GFS", "CCC": "GFS", "CCI": "GFS", "SOC": "GFS", "SCH": "073"}
WEEK = {"MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"}
ATTEMPTS = 3
key = lambda value: re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


class Unsupported(ValueError):
    pass


def party(evse):
    return evse[2:5]


def windows(rest, now):
    """(applies today, day window, duration window) of one tariff element; anything else is refused."""
    left = {k: v for k, v in (rest or {}).items() if v not in (None, [], {})}
    first, last = left.pop("start_date", None), left.pop("end_date", None)
    day = now.date().isoformat()
    if (first and day < first) or (last and day >= last):
        return None
    if set(left.pop("day_of_week", WEEK)) != WEEK:
        raise Unsupported("weekday")
    if left.get("min_power", 0) >= 9999:
        return None
    # A price that starts within the first kilowatt-hour covers every real session.
    if left.get("min_kwh", 2) <= 1:
        del left["min_kwh"]
    for name in ("min_power", "min_current"):
        if left.get(name) == 0:
            del left[name]
    clock = [int(t[:2]) * 60 + int(t[3:5]) for t in (left.pop("start_time", "00:00"), left.pop("end_time", "24:00"))]
    if clock[1] == 0 or clock[1] == 1439:
        clock[1] = 1440
    low, high = left.pop("min_duration", 0), left.pop("max_duration", None)
    if left:
        raise Unsupported("restriction " + sorted(left)[0])
    if high is not None and high >= 86400:
        high = None
    return tuple(clock), (low, high)


def segments(tariff, kind, now):
    """First matching element wins, as in OCPI. Returns [startMinute, endMinute, fromSecond, toSecond, price]."""
    out, covered, partial = [], [], False
    for element in tariff["elements"]:
        prices = [c for c in element["price_components"] if c["type"] == kind]
        if not prices:
            continue
        if len(prices) != 1:
            raise Unsupported("component repeated")
        scope = windows(element.get("restrictions"), now)
        if scope is None:
            continue
        (a, b), (low, high) = scope
        free = [(low, math.inf if high is None else high)]
        for x, y in covered:
            free = [p for s, e in free for p in ((s, min(e, x)), (max(s, y), e)) if p[0] < p[1]]
        if free and partial:
            raise Unsupported(kind + " after a time window")
        price = prices[0]["price"]
        if (a, b) == (0, 1440):
            covered.append((low, math.inf if high is None else high))
        else:
            partial = True
        out += [[a, b, s, None if e == math.inf else e, price] for s, e in free if price > 0]
    return out


def tax(tariff, code):
    rates = {c.get("vat") for e in tariff["elements"] for c in e["price_components"]}
    if tariff.get("tax_included") == "YES":
        return 1
    if len(rates) != 1:
        raise Unsupported("tax rates")
    rate = rates.pop()
    if rate is None:
        if code in NET_WITHOUT_RATE:
            return VAT
        if code in GROSS_WITHOUT_RATE:
            return 1
        raise Unsupported("tax basis unproven")
    if rate != 8.1:
        raise Unsupported("tax rate")
    return VAT


def pricing(tariff, code, now):
    """Native Swiss francs, VAT included, in a shape the served engine evaluates exactly."""
    if tariff["currency"] != "CHF":
        raise Unsupported("currency")
    if tariff.get("min_price") or tariff.get("max_price"):
        raise Unsupported("minimum or maximum")
    factor = tax(tariff, code)
    gross = lambda value, digits: round(value * factor, digits if factor != 1 else 4)
    energy, flat, time, parking = (segments(tariff, k, now) for k in ("ENERGY", "FLAT", "TIME", "PARKING_TIME"))
    whole = lambda rows: all(r[:4] == [0, 1440, 0, None] for r in rows) and len(rows) < 2
    if not whole(energy) or not whole(flat):
        raise Unsupported("variable energy or flat price")
    if not energy and not flat and not time:
        raise Unsupported("no positive price")  # Never announce a free session from an empty tariff.
    if any(c["type"] == "ENERGY" and c.get("step_size", 1) > 100 for e in tariff["elements"] for c in e["price_components"]):
        raise Unsupported("energy step")
    kwh, fee = gross(energy[0][4], 2) if energy else 0, gross(flat[0][4], 2) if flat else 0
    rule = {"scope": "allDay", "pricePerKwh": kwh}
    if time and parking and time != parking or parking and not time and len(parking) > 1:
        raise Unsupported("different charging and parking fees")
    late = time or parking
    if not late:
        return {"type": "rules", "rules": [{**rule, **({"sessionFeeEur": fee} if fee else {})}]}
    clock = "PARKING_TIME" if not time else "CONNECTED_TIME" if parking or code in CONNECTED else "TIME"
    per_minute = lambda hourly: gross(hourly / 60, 3)
    if len(late) == 1 and late[0][:2] == [0, 1440] and late[0][3] is None:
        start, rate = late[0][2] / 60, per_minute(late[0][4])
        if clock == "CONNECTED_TIME":
            rule.update({"pricePerMinute": rate} if not start else {"connectedTimeFreeMinutes": start, "connectedTimePerMinuteAfterFreeEur": rate})
            return {"type": "rules", "rules": [{**rule, **({"sessionFeeEur": fee} if fee else {})}]}
        rule.update(afterMinutesRate=rate, afterMinutesThreshold=start, afterMinutesComponent=clock)
        return {"type": "rules", "rules": [{**rule, **({"sessionFeeEur": fee} if fee else {})}]}
    if clock != "CONNECTED_TIME":
        raise Unsupported("fee windows on a single phase")
    bands = [[a, b, low, round(per_minute(hourly) * 60, 4), *([] if high is None else [high])] for a, b, low, high, hourly in late]
    rule.update(afterMinutesRate=bands[0][3] / 60, afterMinutesThreshold=bands[0][2] / 60)
    return {"type": "rules", "rules": [rule], "verifiedTimeBands": [kwh, bands, fee]}


def current(connector):
    return "DC" if connector["power_type"] == "DC" or re.search("COMBO|CHADEMO", connector.get("standard") or "") else "AC"


def kilowatts(connector):
    """Published power, or the plain alternating-current product; a direct-current maximum says nothing about the charger."""
    if connector.get("max_electric_power"):
        return connector["max_electric_power"] / 1000
    if current(connector) == "DC":
        return 0
    volts, amps = connector.get("max_voltage") or 0, connector.get("max_amperage") or 0
    phases = 1 if connector["power_type"] == "AC_1_PHASE" else 3 if volts < 300 else math.sqrt(3)
    return volts * amps * phases / 1000


def register(doc, power=None):
    """Exact EVSE -> its location, kind, power and own tariffs. An identity published twice is left out."""
    power = power or {}
    tariffs = {(t["country_code"], t["party_id"], t["id"]): t for t in doc["tariffs"]}
    found, twice = {}, set()
    for place in doc["locations"]:
        lat, lon = (float(place["coordinates"][k]) for k in ("latitude", "longitude"))
        if place.get("publish") is False or not (BOX[0] <= lat <= BOX[1] and BOX[2] <= lon <= BOX[3]):
            continue
        for evse in place["evses"]:
            ident = key(evse.get("evse_id"))
            if len(ident) < 6 or evse.get("status") in ("REMOVED", "PLANNED"):
                continue
            kinds = {current(c) for c in evse["connectors"]}
            kw = max(map(kilowatts, evse["connectors"]), default=0) or power.get(ident, 0)
            if len(kinds) != 1 or not 1 <= kw <= 2000:
                continue
            if ident in found:
                twice.add(ident)
            found[ident] = {"id": evse["evse_id"], "place": place, "lat": lat, "lon": lon, "kind": kinds.pop(), "kw": round(kw, 2), "party": place["party_id"],
                            "tariffs": [[tariffs[k] for q in c.get("tariff_ids") or [] if (k := (place["country_code"], place["party_id"], q)) in tariffs] for c in evse["connectors"]]}
    for ident in twice:
        del found[ident]
    return found


def quote(evse, now):
    """The one price a driver without a contract pays, or None when the register has none."""
    prices = []
    for group in evse["tariffs"]:
        chosen = [t for t in group if t.get("type") == "AD_HOC_PAYMENT"] or [t for t in group if t.get("type") in (None, "REGULAR")]
        if not chosen:
            return None
        prices += [pricing(t, evse["party"], now) for t in chosen]
    if any(p != prices[0] for p in prices):
        raise Unsupported("connectors differ")
    return prices[0] if prices else None


def metres(a, b, c, d):
    return math.hypot((a - c) * 111200, (b - d) * 111200 * math.cos(math.radians(a)))


def withdrawn(doc, found):
    return {key(e.get("evse_id")) for l in doc["locations"] for e in l["evses"] if e.get("status") == "REMOVED"} - set(found)


def inventory(old_rows, found, at, removed=frozenset()):
    """New rows for every register location; old rows only for charging points the register does not cover."""
    known = {key(e): r for r in old_rows for g in r[8] for e in g[6]}
    names = defaultdict(Counter)
    for ident, r in known.items():
        if ident in found:
            names[found[ident]["party"]][r[5]] += 1
    served, seen = Counter(), Counter()
    for ident, r in known.items():
        served[r[5]] += 1
        seen[r[5]] += ident in found
    near = defaultdict(list)
    for ident, e in found.items():
        if ident not in known:
            near[round(e["lat"], 3), round(e["lon"], 3)].append(e)

    def replaced(ident, r, kind):
        code = party(ident)
        new = SUCCESSOR.get(code, code)
        if code == "GFT" and ident.replace("GFT", "GFS", 1) in found:
            return "same charger, new code"
        if ident in removed:
            return "removed by its operator"
        if served[r[5]] and seen[r[5]] / served[r[5]] >= .8:
            return "no longer in the register"
        cells = ((round(r[3] + i / 1000, 3), round(r[4] + j / 1000, 3)) for i in (-1, 0, 1) for j in (-1, 0, 1))
        if any(e["party"] == new and e["kind"] == kind and metres(r[3], r[4], e["lat"], e["lon"]) <= 15 for c in cells for e in near.get(c, ())):
            return "same place, new code"

    rows, used, gone = [], set(), {}
    places = defaultdict(list)
    for ident, e in found.items():
        places[e["place"]["country_code"], e["party"], e["place"]["id"]].append((ident, e))
    for (country, code, ref), items in sorted(places.items()):
        items.sort(key=lambda x: x[0])
        first = items[0][1]
        place = first["place"]
        operator = OPERATORS.get(code) or (names[code].most_common(1)[0][0] if names[code] else (place.get("operator") or {}).get("name") or code)
        ident = next((known[i][0] for i, _ in items if i in known and known[i][0] not in used), f"{country}*{code}:{ref}")
        used.add(ident)
        address = " ".join(x for x in (place.get("address"), None if (place.get("postal_code") or "#") in (place.get("address") or "") else place.get("postal_code"),
                                       None if (place.get("city") or "#") in (place.get("address") or "") else place.get("city")) if x)
        network = (place.get("suboperator") or place.get("operator") or {}).get("name") or operator
        always = [[d, "00:00", "24:00"] for d in range(7)] if (place.get("opening_times") or {}).get("twentyfourseven") else []
        rows.append([ident, " ".join((place.get("name") or address or operator).split()), " ".join(address.split()), first["lat"], first["lon"], operator, len(items), always,
                     [[e["id"], f"{operator} · {e['id']}", e["kind"], e["kw"], 1, [], [e["id"]]] for _, e in items], at, "UNKNOWN", network])
    for r in old_rows:
        if not (BOX[0] <= r[3] <= BOX[1] and BOX[2] <= r[4] <= BOX[3]):
            gone.update({key(e): "outside Switzerland" for g in r[8] for e in g[6]})
            continue
        keep = []
        for g in r[8]:
            left = []
            for e in g[6]:
                why = None if key(e) in found else replaced(key(e), r, g[2])
                if why:
                    gone[key(e)] = why
                elif key(e) not in found:
                    left.append(e)
            if left:
                keep.append([*g[:4], len(left), g[5], left])
        if keep:
            rows.append([r[0] + (":former" if r[0] in used else ""), *r[1:6], len(keep), r[7], keep, *r[9:]])
    return rows, gone


def powers(rows):
    return {key(e): g[3] for r in rows for g in r[8] for e in g[6]}


def split_ids(old_rows, found):
    """A served station the register now splits keeps its id for the old charging points only when none moved."""
    out = []
    for r in old_rows:
        flags = {key(e) in found for g in r[8] for e in g[6]}
        out.append([r[0] + ":former", *r[1:]] if len(flags) == 2 else r)
    return out


def offer(ident, evse, price, fx):
    base = {"id": f"ch:national-register:{ident}", "connectorKinds": [evse["kind"]], "countries": ["CH"], "evseIds": [evse["id"]], "maxPowerKw": round(evse["kw"] + .01, 2),
            "minPowerKw": round(evse["kw"] - .01, 2), "priority": 130, "source": REGISTER, "verifiedScope": "exact_evse_power"}
    code = evse["party"]
    if code in CARD_PROVIDERS:  # Same shape as the offers the operator's own card keeps up to date.
        [rule] = price["rules"]
        if set(rule) - {"scope", "pricePerKwh"}:
            raise Unsupported("card operator with a fee")
        return {**base, "provider": CARD_PROVIDERS[code], "currency": "EUR", "pricing": {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": round(rule["pricePerKwh"] / fx["fxChfPerEur"], 8)}]},
                "metadata": {**fx, "originalCurrency": "CHF", "originalPricePerKwh": rule["pricePerKwh"]}}
    return {**base, "provider": PROVIDERS[code], "currency": "CHF", "pricing": price, "metadata": {"originalCurrency": "CHF", "timeZone": "Europe/Zurich"}}


def offers(doc, avia, found, gone, now, cards):
    """Direct prices from the register; card operators and unsupported tariffs keep the served price."""
    fx = next({k: o["metadata"][k] for k in ("fxChfPerEur", "fxDate")} for o in doc["directOffers"] if o["metadata"].get("fxChfPerEur"))
    report = Counter()
    dead = lambda o: bool(o.get("evseIds")) and all(key(e) in gone for e in o["evseIds"])
    for part in ("directOffers", "subscriptionOffers", "emspOffers"):
        before = len(doc[part])
        doc[part] = [o for o in doc[part] if not dead(o)]
        report[f"{part} of retired points"] = before - len(doc[part])
    served = {key(e) for o in doc["directOffers"] for e in o.get("evseIds") or []}
    guest = defaultdict(list)
    for c in avia["connectors"]:
        guest[key(c["evseId"])].append(c)
    fresh = {}
    for ident, evse in found.items():
        code = evse["party"]
        if code in OWN_PAGE_WINS or code in CARD_PROVIDERS and ident in served:
            report["operator's own page kept"] += 1
            continue
        if code not in PROVIDERS and code not in CARD_PROVIDERS:
            report["operator without a proven price basis"] += any(evse["tariffs"])
            continue
        try:
            price = quote(evse, now)
            if price is None:
                report["no price in the register"] += 1
                continue
            made = offer(ident, evse, price, fx)
        except Unsupported as why:
            report[f"unsupported {code}: {why}"] += 1
            continue
        if ident in guest:
            simple = price["type"] == "rules" and len(price["rules"]) == 1 and set(price["rules"][0]) == {"scope", "pricePerKwh"}
            for c in guest[ident]:
                c["price"]["tariffHasTimeBasedPrice"] = not simple
                if simple and c["price"]["pricePerKwhInclVat"] != price["rules"][0]["pricePerKwh"]:
                    c["price"].update(pricePerKwhInclVat=price["rules"][0]["pricePerKwh"], pricePerKwhExclVat=round(price["rules"][0]["pricePerKwh"] / VAT, 4), priceCategories=[])
                    report["AVIA guest prices updated"] += 1
            if simple:
                continue
        fresh[ident] = made
    # A price that came from the register goes with it: the newest reading has no usable price for this point any more.
    ended = lambda o: o.get("source") == REGISTER and o["currency"] == "CHF" and not any(key(e) in fresh for e in o["evseIds"])
    report["former register prices withdrawn"] = sum(map(ended, doc["directOffers"]))
    doc["directOffers"] = [o for o in doc["directOffers"] if not ended(o) and not (o.get("evseIds") and all(key(e) in fresh for e in o["evseIds"]))] + [fresh[i] for i in sorted(fresh)]
    mine = {k: c for k, c in cards.items() if k in FEEDS[OFFERS]}
    apply_ch(doc, mine)  # Migrol, evpass, Fastned and Lidl: their own card settles the new points too.
    report.update({"register prices": len(fresh), "newly priced points": len(set(fresh) - served - {i for i in guest if i in fresh})})
    return dict(sorted(report.items()))


def respell(prices, rows):
    """The runtime matches exact codes: every offer follows the spelling now served for the same charging point."""
    now, changed = {key(e): e for r in rows for g in r[8] for e in g[6]}, set()
    for part in ("directOffers", "subscriptionOffers", "emspOffers"):
        for o in prices[part]:
            if o.get("evseIds"):
                changed.update(key(e) for e in o["evseIds"] if now.get(key(e), e) != e)
                o["evseIds"] = list(dict.fromkeys(now.get(key(e), e) for e in o["evseIds"]))
    return len(changed)


def tiles(rows, at):
    out, listed = {}, []
    grid = defaultdict(list)
    for r in sorted(rows, key=lambda r: r[0]):
        grid[math.floor(r[3]), math.floor(r[4])].append(r)
    for (la, lo), rs in sorted(grid.items()):
        name = f"tile_{la}_{lo}.json.gz"
        out[f"{STATIC}/{name}"] = gzip.compress(json.dumps(rs, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0)
        listed.append({"file": name, "minLat": la, "maxLat": la + 1, "minLon": lo, "maxLon": lo + 1, "stationCount": len(rs)})
    index = {"schemaVersion": 4, "country": "CH", "generatedAt": at, "source": REGISTER, "stationCount": len(rows), "evseCount": sum(len(r[8]) for r in rows), "tiles": listed}
    out[STATIC_INDEX] = encode(index)
    return out, index


def compile_swiss(doc, old_rows, served_offers, avia, cards):
    at = doc["retrievedAt"]
    found = register(doc, powers(old_rows))
    rows, gone = inventory(split_ids(old_rows, found), found, at, withdrawn(doc, found))
    prices, guest = copy.deepcopy(served_offers), copy.deepcopy(avia)
    report = offers(prices, guest, found, gone, utc(at), cards)
    report["points spelled as the register now does"] = respell(prices, rows)
    points = Counter(key(e) for r in rows for g in r[8] for e in g[6])
    if len({r[0] for r in rows}) != len(rows) or max(points.values()) > 1:
        raise ValueError("station or charging point published twice")
    before = {key(e) for r in old_rows for g in r[8] for e in g[6]}
    summary = {"registerPoints": len(found), "servedPoints": len(points), "added": len(set(points) - before), "retired": dict(Counter(gone.values())),
               "keptOutsideRegister": len(set(points) - set(found)), "prices": report}
    # A partial register must never empty the map.
    priced = lambda d: len({key(e) for o in d["directOffers"] for e in o.get("evseIds") or []})
    if len(points) < .85 * len(before) or priced(prices) < .85 * priced(served_offers):
        raise ValueError(f"register too small for the served data: {summary}")
    return rows, prices, guest, summary


def newest(pinned):
    find = dict(artifact_name=ARTIFACT, workflow=WORKFLOW)
    if pinned is None:
        found = islice(latest_candidates(SOURCE, **find), ATTEMPTS)
    else:
        found = candidates([api(f"/artifacts/{int(pinned)}")], SOURCE, lambda run: api(f"/runs/{int(run)}"), **find)
    for art in found:
        manifest, files = verified_files(download(art["id"]), SOURCE, art)
        doc = json.loads(gzip.decompress(files["national.json.gz"]))
        if utc(doc["retrievedAt"]) > utc(manifest["created_at"]):
            raise ValueError("register read after its archive")
        return doc, art
    raise ValueError("no Swiss register archive")


def footer(renewals, state):
    target = row(renewals, ROW)
    target.update(disposition="accepted", served={"source": "Registre national suisse (OFEN, ich-tanke-strom.ch)", "sourceRetrievedAt": state["retrievedAt"], "runId": state["runId"],
                                                  "artifactId": state["artifactId"], "state": "accepted"})
    target["operatorReceipts"] = {ROW: state}


def evaluate(base, engine, check, selection=None, apply=False):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    renewals = json.loads(read(RENEWALS))
    prior = row(renewals, ROW).get("operatorReceipts", {}).get(ROW)
    doc, art = newest(selection and selection["artifactId"])
    if prior and prior.get("policy") == POLICY and utc(doc["retrievedAt"]) <= utc(prior["retrievedAt"]):
        return {"decision": "unchanged", "publication": False, "artifactId": art["id"]}
    old = [r for t in json.loads(read(STATIC_INDEX))["tiles"] for r in json.loads(gzip.decompress(read(f"{STATIC}/{t['file']}")))]
    cards = (row(renewals, IT_ROW).get("operatorReceipts", {}).get(CARDS) or {"cards": {}})["cards"]
    rows, prices, guest, summary = compile_swiss(doc, old, single(json.loads(read(OFFERS))), json.loads(read(AVIA)), cards)
    files, index = tiles(rows, doc["retrievedAt"])
    proof = check([o for o in prices["directOffers"] if o["source"] == REGISTER and o["currency"] == "CHF"], doc, prices)
    files.update({OFFERS: encode(grouped(prices)), AVIA: encode(guest)})
    state = {"policy": POLICY, "retrievedAt": doc["retrievedAt"], "runId": art["workflow_run"]["id"], "artifactId": art["id"], "summary": summary,
             "files": {p: sha(b) for p, b in files.items()}}
    footer(renewals, state)
    files[RENEWALS] = encode(renewals)
    if any(len(b) > 95_000_000 for b in files.values()):
        raise ValueError("file too large to publish")
    manifest["files"].update({p: sha(b) for p, b in files.items()})
    if apply:
        for p, b in files.items():
            (base / p).write_bytes(b)
        (base / DATA).write_bytes(encode(manifest))
    return {"decision": "accepted", "publication": False, "artifactId": art["id"], "stations": index["stationCount"], "summary": summary, "runtimeProof": proof,
            "parentRevision": pointer["revision"], "changedPaths": sorted(files)}


def engine_check(made, doc, prices):
    import subprocess
    found, now = register(doc, {key(e): o["maxPowerKw"] for o in made for e in o["evseIds"]}), utc(doc["retrievedAt"])
    seen = {}
    for o in made:
        seen.setdefault(json.dumps(o["pricing"], sort_keys=True), o)
    samples = []
    for o in seen.values():
        evse = found[key(o["evseIds"][0])]
        group = next(g for g in evse["tariffs"] if g)
        t = ([x for x in group if x.get("type") == "AD_HOC_PAYMENT"] or group)[0]
        samples.append({"offer": o, "tariff": t, "factor": tax(t, evse["party"]), "connected": evse["party"] in CONNECTED, "kind": evse["kind"], "kw": evse["kw"], "today": now.date().isoformat()})
    done = subprocess.run(["node", "scripts/verify_swiss_national.cjs"], input=json.dumps(samples), text=True, capture_output=True)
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
        print("\n".join((DATA, RENEWALS, OFFERS, AVIA, STATIC)))
        return
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    print(json.dumps(evaluate(a.base, a.engine, engine_check, chosen, a.mode == "apply"), sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
