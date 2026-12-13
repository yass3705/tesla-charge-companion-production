"""Recover a single connected clock only from identical TIME and PARKING_TIME."""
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
