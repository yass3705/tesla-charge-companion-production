"""Recover a single connected clock only from identical TIME and PARKING_TIME."""
import json
import math
import re


def minute(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00", value):
        raise ValueError("invalid clock")
    return int(value[:2])*60 + int(value[3:])


def schedule(location):
    tariffs = location.get("chargeTariffs") or []
    # Several connector IDs may reference the same commercial terms. Compare
    # tariff headers and independently validate each complete set of terms.
    if len(tariffs) > 1:
        def terms(t):
            return {k:v for k,v in t.items() if k not in ("chargeTariffId", "elements")}
        if any(terms(t) != terms(tariffs[0]) for t in tariffs[1:]):
            return
        versions = [schedule({"chargeTariffs":[t]}) for t in tariffs]
        return versions[0] if all(v == versions[0] for v in versions) else None
    if not tariffs or tariffs[0].get("currency") != "EUR":
        return
    energy, flat, bands = [], [], {}
    for element in tariffs[0]["elements"]:
        limits = {k:v for k,v in (element.get("restrictions") or {}).items() if v not in (None, [], "")}
        if set(limits) - {"startTime", "endTime", "minDuration", "maxDuration"}:
            return
        start = minute(limits.get("startTime", "00:00"))
        end = minute(limits.get("endTime", "24:00")) or 1440
        if start == end or start == 1440:
            return
        seconds = limits.get("minDuration", 0)
        if not isinstance(seconds, int) or seconds < 0:
            return
        maximum = limits.get("maxDuration")
        if maximum is not None and (not isinstance(maximum, int) or maximum <= seconds):
            return
        for part in element["priceComponents"]:
            kind, price = part["type"], part["price"]
            if set(part) - {"type","price"} or not math.isfinite(price) or price < 0:
                return
            if kind == "ENERGY" and not limits:
                energy.append(price)
            elif kind == "FLAT" and not limits:
                flat.append(price)
            elif kind in ("TIME","PARKING_TIME"):
                pair = bands.setdefault((start,end,seconds,maximum), {})
                if kind in pair:
                    return
                pair[kind] = price
            else:
                return
    if len(flat) > 1 or len(energy) != 1 or energy[0] <= 0 or not any(key[2] for key in bands):
        return
    if tariffs[0].get("currentPricePerKwh") not in (None, energy[0]):
        return
    slots, occupied = [], []
    for (start,end,seconds,maximum), pair in bands.items():
        if len(pair) != 2 or pair["TIME"] != pair["PARKING_TIME"]:
            return
        minutes = range(start,end if end>start else end+1440)
        indices = {n % 1440 for n in minutes}
        until = maximum if maximum is not None else math.inf
        if any(previous & indices and seconds < hi and lo < until for previous,lo,hi in occupied):
            return
        occupied.append((indices, seconds, until))
        slots.append([start,end,seconds,pair["TIME"],maximum])
    return [energy[0], slots, sum(flat)]


def catalogue(archive):
    profiles, index, seen = [], {}, set()
    for location in archive["locations"]:
        key = location.get("id")
        if not key or key in seen:
            index.pop(key, None)
            continue
        seen.add(key)
        try:
            terms = schedule(location)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if terms:
            if terms not in profiles:
                profiles.append(terms)
            index[key] = profiles.index(terms)
    return {"profiles":profiles, "locations":index}


def charge_pass(payload, evidence):
    """Reuse only Plug Inn's operator/network scope, separate member fees."""
    fee = evidence["fees"]["overstayOrParkingDuration"]
    member = evidence["mobilityService"]
    direct = next((o for o in payload["directOffers"] if o["id"] == "pluginn-direct"), None)
    if not direct or evidence["country"] != "FR" or not fee["appliesToPublishedPlugInnTariffs"]:
        return []
    [rule] = direct["pricing"]["rules"]
    if (rule.get("afterMinutesComponent") != "CONNECTED_TIME" or
            rule["afterMinutesThreshold"] != fee["thresholdMinutes"] or
            rule["afterMinutesRate"] != fee["eurPerMinuteAfterThreshold"]):
        return []
    result = []
    for plan in ("basic", "intense"):
        identity = "pluginn-chargepass-" + plan
        if any(o.get("id") == identity for o in payload.get("subscriptionOffers", [])):
            continue
        rate, monthly = member[plan]["plugInnEurPerKwh"], member[plan]["monthlyFeeEur"]
        if not (math.isfinite(rate) and rate > 0 and math.isfinite(monthly) and monthly >= 0):
            continue
        result.append({**direct, "id":identity, "selectionId":identity,
                       "provider":"Plug Inn Charge Pass " + plan.title(),
                       "defaultSelected":False, "monthlyFeeEur":monthly,
                       "metadata":{"collectedAt": evidence["generatedAt"], "timeZone":"Europe/Paris"},
                       "pricing":{**direct["pricing"], "rules":[{**rule, "pricePerKwh":rate}]}})
    return result


def cells(tariff):
    """(clock segments, duration limits, price(dimension, segment, tier)): the first element that applies gives the price."""
    if tariff.get("currency") != "EUR":
        return
    elements = []
    for element in tariff.get("elements") or []:
        limits = {k: v for k, v in (element.get("restrictions") or {}).items() if v not in (None, [], "")}
        if set(limits) - {"startTime", "endTime", "minDuration", "maxDuration"}:
            return
        start, end = minute(limits.get("startTime", "00:00")) % 1440, minute(limits.get("endTime", "24:00")) or 1440
        low, high = limits.get("minDuration") or 0, limits.get("maxDuration")
        if start == end or type(low) is not int or low < 0 or high is not None and (type(high) is not int or high <= low):
            return
        prices = {}
        for part in element.get("priceComponents") or []:
            kind, price = part.get("type"), part.get("price")
            if set(part) - {"type", "price"} or kind not in ("ENERGY", "FLAT", "TIME", "PARKING_TIME") or kind in prices or type(price) not in (int, float) or not math.isfinite(price) or price < 0:
                return
            prices[kind] = price
        elements.append((start, end, low, math.inf if high is None else high, prices, set()))
    clock = sorted({0, *(x % 1440 for e in elements for x in e[:2])})
    tiers = sorted({0, *(x for e in elements for x in e[2:4] if x < math.inf)})
    table = {}
    for a in clock:
        for t in tiers:
            for kind in ("ENERGY", "FLAT", "TIME", "PARKING_TIME"):
                for start, end, low, high, prices, used in elements:
                    if kind in prices and (start <= a < end if start < end else a >= start or a < end) and low <= t < high:
                        table[kind, a, t] = prices[kind]
                        used.add(kind)
                        break
    # An element that never applies means that the order is not the one read here.
    if any(set(prices) - used for *_, prices, used in elements):
        return
    return clock, tiers, lambda kind, a, t: table.get((kind, a, t), 0)


def exact_pricing(tariff):
    """Engine pricing of a tariff whose fees depend on the connection time, or None. What the served engine cannot compute
    exactly (long sessions of some grids) matches no rule: it stays without a total, never with an approximate one."""
    try:
        grid = cells(tariff)
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    if not grid:
        return
    clock, tiers, price = grid
    if any(price(k, a, t) != price(k, a, 0) for k in ("ENERGY", "FLAT") for a in clock for t in tiers):
        return
    energies, flats = {price("ENERGY", a, 0) for a in clock}, {price("FLAT", a, 0) for a in clock}
    if 0 in energies and len(energies) > 1 or tariff.get("currentPricePerKwh") not in (None, *energies):
        return
    if energies == {0} and any(not price("FLAT", a, 0) and not price("TIME", a, t) for a in clock for t in tiers):
        return  # no energy price and a free moment: the grid is incomplete, not free
    fees = {a: [(price("TIME", a, t), price("PARKING_TIME", a, t)) for t in tiers] for a in clock}
    joined = lambda same: spans(clock, same)
    text = lambda n: f"{n // 60:02}:{n % 60:02}"
    def rule(start, end, energy, flat, charge=0, idle=0, **more):
        return {"scope": "allDay" if (start, end) == (0, 1440) else "timeWindow", "start": text(start), "end": text(end), "billing": "minute" if not energy and charge else "kwh", "currency": "EUR",
                "pricePerKwh": energy, "chargePerMinute": round(charge / 60, 6), "connectionFee": flat, "idlePerMinute": round(idle / 60, 6), "congestionTimePerMinute": 0, "congestionStartSoc": 80,
                "congestionThresholdSource": "default_soc80", "ocpiCongestionDurationBands": [], "afterMinutesRate": 0, "afterMinutesThreshold": 0, "afterMinutesComponent": None, "days": None, "ocpiDurationBands": [], **more}
    if len(energies) == len(flats) == 1 and all(x == y for row in fees.values() for x, y in row):
        bands = [[start, end, t, fees[a][i][0], (tiers + [None])[i + 1]] for i, t in enumerate(tiers) for a, start, end in joined(lambda a: fees[a][i]) if fees[a][i][0]]
        if not bands:
            return
        [energy], [flat], first = energies, flats, bands[0]
        return {"type": "rules", "rules": [rule(0, 1440, energy, flat, afterMinutesRate=round(first[3] / 60, 6), afterMinutesThreshold=round(first[2] / 60), afterMinutesComponent="CONNECTED_TIME")],
                "verifiedTimeBands": [energy, bands, flat]}
    rules = []
    for i, low in enumerate(tiers):
        limits = {**({"minDurationMinutes": low / 60} if low else {}), **({"maxDurationMinutes": tiers[i + 1] / 60} if i + 1 < len(tiers) else {})}
        for a, start, end in joined(lambda a: (price("ENERGY", a, 0), price("FLAT", a, 0), fees[a][:i + 1])):
            row, base = fees[a][:i + 1], (start, end, price("ENERGY", a, 0), price("FLAT", a, 0))
            free = next((n for n, x in enumerate(row) if any(x)), 0)
            if len(set(row)) == 1:
                rules.append(rule(*base, *row[0], **limits))
            elif len(set(row[free:])) == 1 and row[i][0] == row[i][1]:
                rules.append(rule(*base, **limits, connectedTimeFreeMinutes=tiers[free] / 60, connectedTimePerMinuteAfterFreeEur=round(row[i][0] / 60, 6)))
            elif not i:
                return
    return {"type": "rules", "rules": rules, "ocpiFirstMatch": True}


def spans(clock, same):
    """(a clock point, start, end) of the consecutive segments that share one value, across midnight too."""
    starts = [a for i, a in enumerate(clock) if same(a) != same(clock[i - 1])]
    if not starts:
        return [(clock[0], 0, 1440)]
    return [(a, a, (starts + starts)[i + 1] or 1440) for i, a in enumerate(starts)]


KINDS = ("ENERGY", "FLAT", "TIME", "PARKING_TIME")
WEEK = ("SUNDAY", "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY")


def ordered_rules(rows):
    """Engine pricing of an ordered price list, or None. rows: (kind, price, start, end, from, until, days), kinds as in
    KINDS, fees per hour, minutes of the day, seconds since plug-in. The first row that applies gives the price of its kind."""
    clock = sorted({0, *(x % 1440 for r in rows for x in r[2:4])})
    tiers = sorted({0, *(x for r in rows for x in r[4:6] if x is not None)})
    table, used = {}, set()
    for d in range(7):
        for a in clock:
            for t in tiers:
                for kind in range(4):
                    for n, (k, price, start, end, low, high, days) in enumerate(rows):
                        if k == kind and (start <= a < end if start < end else a >= start or a < end) and low <= t and (high is None or t < high) and (days is None or d in days):
                            table[kind, d, a, t] = price
                            used.add(n)
                            break
    if len(used) < len(rows):
        return  # a row that never applies: the order is not the one read here
    price = lambda kind, d, a, t: table.get((kind, d, a, t), 0)
    energies = {table.get((0, d, a, t)) for d in range(7) for a in clock for t in tiers}
    if len(energies) > 1 and None in energies:
        return
    if energies <= {None, 0} and any(not price(1, d, a, 0) and not price(2, d, a, 0) for d in range(7) for a in clock):
        return  # no energy price and nothing to pay at plug-in: the list is incomplete, not free
    priced = {r[0] for r in rows if r[1]}
    grid = [[*r[:5]] + ([] if r[5] is None and r[6] is None else [r[5]] if r[6] is None else [r[5], sorted(r[6])]) for r in rows if r[0] in priced]
    # What the driver reads: one line per price, its hours and the time after which it starts.
    text, rules, groups = lambda n: f"{n // 60:02}:{n % 60:02}", [], {}
    for d in range(7):
        groups.setdefault(json.dumps([price(k, d, a, t) for k in range(4) for a in clock for t in tiers]), []).append(d)
    for days in groups.values():
        d = days[0]
        def rule(start, end, **more):
            rules.append({"scope": "allDay" if (start, end) == (0, 1440) else "timeWindow", "start": text(start), "end": text(end), "currency": "EUR", "days": days if len(groups) > 1 else None, **more})
        for a, start, end in spans(clock, lambda a: (price(0, d, a, 0), price(1, d, a, 0))):
            rule(start, end, billing="kwh" if price(0, d, a, 0) else "minute", pricePerKwh=price(0, d, a, 0), connectionFee=price(1, d, a, 0))
        for i, t in enumerate(tiers):
            fee = lambda a, t: (price(2, d, a, t), price(3, d, a, t))
            for a, start, end in spans(clock, lambda a: None if i and fee(a, t) == fee(a, tiers[i - 1]) else fee(a, t)):
                if i and fee(a, t) == fee(a, tiers[i - 1]) or not any(fee(a, t)):
                    continue
                charge, idle = (round(x / 60, 6) for x in fee(a, t))
                parts = [("CONNECTED_TIME", "connectedTimePerMinuteEur", charge)] if charge == idle else [("TIME", "chargePerMinute", charge), ("PARKING_TIME", "idlePerMinute", idle)]
                for component, field, value in parts:
                    if value:
                        rule(start, end, billing="minute", **({"afterMinutesRate": value, "afterMinutesThreshold": round(t / 60, 2), "afterMinutesComponent": component} if t else {field: value}))
        for kind in (0, 1):
            for a, start, end in spans(clock, lambda a: tuple(price(kind, d, a, t) for t in tiers)):
                for t, before in zip(tiers[1:], tiers):
                    # The fixed fee is due once: only a higher one, reached later, is worth a line.
                    if price(kind, d, a, t) != price(kind, d, a, before) and (kind == 0 or price(1, d, a, t) > price(1, d, a, 0)):
                        rule(start, end, billing="kwh", ocpiDurationBands=[[KINDS[kind], t, None, price(kind, d, a, t)]])
    return {"type": "exact_grid", "rules": rules, "grid": grid}


def exact_grid(tariff):
    """The tariff as an ordered price list that the engine reads at each moment, or None when a term is not understood."""
    rows = []
    try:
        if tariff.get("currency") != "EUR":
            return
        for element in tariff.get("elements") or []:
            limits = {k: v for k, v in (element.get("restrictions") or {}).items() if v not in (None, [], "")}
            if set(limits) - {"startTime", "endTime", "minDuration", "maxDuration", "dayOfWeek"}:
                return
            start, end = minute(limits.get("startTime", "00:00")) % 1440, minute(limits.get("endTime", "24:00")) or 1440
            end += end % 60 == 59  # "21:59" then "22:00": the last minute is included
            low, high = limits.get("minDuration") or 0, limits.get("maxDuration")
            days = [WEEK.index(d) for d in limits.get("dayOfWeek") or WEEK]
            if start == end or type(low) is not int or low < 0 or high is not None and (type(high) is not int or high <= low) or len(set(days)) != len(days):
                return
            kinds = []
            for part in element.get("priceComponents") or []:
                price = part["price"]
                if set(part) - {"type", "price"} or part["type"] in kinds or type(price) not in (int, float) or not math.isfinite(price) or price < 0:
                    return
                kinds.append(part["type"])
                # A fixed fee waived for the first two minutes only spares failed starts.
                rows.append((KINDS.index(part["type"]), price, start, end, 0 if part["type"] == "FLAT" and low <= 120 else low, high, None if len(days) == 7 else tuple(days)))
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    pricing = ordered_rules(rows) if rows else None
    if pricing and tariff.get("currentPricePerKwh") in (None, *(r.get("pricePerKwh") for r in pricing["rules"])):
        return pricing
