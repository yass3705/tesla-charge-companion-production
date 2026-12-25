"""Electroverse price lists that the established compiler does not read: prices per minute, dated periods, weekdays, long stays.

stdin: {"today": "YYYY-MM-DD", "lists": [{"components": [...], "restrictions": [...]}]}; stdout: one engine pricing, or the
reason why there is none, per list. An element with a restriction comes before the general one and replaces it whole: a fee
it leaves out is not due. Proof, readings of 21-25 December 2026: Electroverse also gives the price at the time of the
reading; wherever replacing the whole element or one component at a time differ, it is the whole element (3,256 plugs, 21
operators, no exception), and 196,463 other plugs agree with both. After a time limit, an element with late fees only keeps
the energy price that applied before."""
import json
import re
import sys
from collections import Counter
from verified_time_fees import WEEK, minute, ordered_rules

KIND = {"ConsumptionRate": 0, "ConnectionFee": 1, "TimeRate": 2, "ParkingTimeRate": 3}
AMOUNT = {"ConsumptionRate": r"Consumption rate: €([\d.]+) kWh", "ConnectionFee": r"Connection fee: €([\d.]+)", "TimeRate": r"Time rate: €([\d.]+)/min",
          "ParkingTimeRate": r"(?:Parking time rate|Time rate): €([\d.]+)/min", "VAT": r"VAT rate: 0+(?:\.0+)?%"}
TYPES = {"TIME_BASED": "timeRestrictions", "DURATION_BASED": "durationRestrictions", "DATE_BASED": "dateRestrictions", **dict.fromkeys(("WEEKDAY_BASED", "WEEKEND_BASED", "DAY_SPECIFIC"), "weekdayRestrictions")}


class Unread(ValueError):
    pass


def prices(components):
    out = {}
    for c in components:
        found = set(c) <= {"__typename", "formattedValue"} and re.fullmatch(AMOUNT.get(c["__typename"], "(?!)"), c["formattedValue"].strip())
        if not found:
            raise Unread("component")
        if c["__typename"] == "VAT":
            continue
        kind = KIND[c["__typename"]]
        if kind in out:
            raise Unread("component_twice")
        # The engine reads time fees per hour.
        out[kind] = float(found[1]) if kind < 2 else round(float(found[1]) * 60, 6)
    return out


def element(r, today):
    """(general, start, end, from, until, days, prices), or None when the period is over or still to come."""
    given = {k for k, v in r.items() if v is not None and k not in ("__typename", "restrictionTypes", "priceComponents")}
    if set(r.get("restrictionTypes") or ()) - set(TYPES) or given != {TYPES[t] for t in r.get("restrictionTypes") or ()}:
        raise Unread("restriction")
    only = lambda key, names: {k: v for k, v in (r.get(key) or {}).items() if v is not None and k != "__typename"} if set(r.get(key) or {}) <= {"__typename", *names} else (_ for _ in ()).throw(Unread("restriction"))
    dates = only("dateRestrictions", ("startDate", "endDate"))
    if any(not re.fullmatch(r"\d{4}-\d\d-\d\d", d) for d in dates.values()):
        raise Unread("date")
    if not dates.get("startDate", "") <= today < dates.get("endDate", "9999"):
        return
    clock = only("timeRestrictions", ("startTime", "endTime"))
    start, end = minute(clock.get("startTime", "00:00")[:5]) % 1440, minute(clock.get("endTime", "24:00")[:5]) or 1440
    end += end % 60 == 59
    spent = only("durationRestrictions", ("minDurationSeconds", "maxDurationSeconds"))
    low, high = spent.get("minDurationSeconds", 0), spent.get("maxDurationSeconds")
    if start == end or type(low) is not int or low < 0 or high is not None and (type(high) is not int or high <= low):
        raise Unread("hours_or_duration")
    days = only("weekdayRestrictions", ("daysOfWeek",)).get("daysOfWeek")
    if days is not None and (not days or len(set(days)) != len(days) or set(days) - set(WEEK)):
        raise Unread("weekday")
    days = None if days is None or len(days) == 7 else tuple(sorted(WEEK.index(d) for d in days))
    return ((start, end, low, high, days) == (0, 1440, 0, None, None), start, end, low, high, days, prices(r["priceComponents"]))


def read(item, today):
    base = prices(item["components"])
    if len(base) != 4:
        raise Unread("component")
    active = [e for e in (element(r, today) for r in item["restrictions"]) if e]
    if not active:
        if item["restrictions"]:
            raise Unread("no_active_period")
        active = [(True, 0, 1440, 0, None, None, base)]
    # The most precise first, as for the general price: a stay limit before the same hours without one.
    special, general = sorted((e for e in active if not e[0]), key=lambda e: not e[3] and e[4] is None), [e[6] for e in active if e[0]]
    if any(g != general[0] for g in general):
        raise Unread("general_price_twice")
    rows = []
    for _, start, end, low, high, days, fees in special:
        for kind in range(4):
            if kind == 0 and low and 0 not in fees:
                continue  # late fees only: the energy price goes on
            rows.append((kind, fees.get(kind, 0), start, end, low, high, days))
    rows += [(kind, general[0].get(kind, 0), 0, 1440, 0, None, None) for kind in range(4) if general]
    rows = [r for i, r in enumerate(rows) if r not in rows[:i] and any(x[0] == r[0] and x[1] for x in rows)]
    # The general price may be covered by the others at every hour.
    rows = [r for r in rows if r[2:] != (0, 1440, 0, None, None) or needed(rows, r)]
    pricing = ordered_rules(rows) if rows else None
    if not pricing:
        raise Unread("incomplete_or_contradictory")
    return pricing


def needed(rows, general):
    """The general price still applies at some moment."""
    others = [r for r in rows if r[0] == general[0] and r is not general]
    clock, tiers = sorted({0, *(x % 1440 for r in others for x in r[2:4])}), sorted({0, *(x for r in others for x in r[4:6] if x is not None)})
    covers = lambda r, d, a, t: (r[2] <= a < r[3] if r[2] < r[3] else a >= r[2] or a < r[3]) and r[4] <= t and (r[5] is None or t < r[5]) and (r[6] is None or d in r[6])
    return any(not any(covers(r, d, a, t) for r in others) for d in range(7) for a in clock for t in tiers)


def main():
    given, out = json.load(sys.stdin), []
    for item in given["lists"]:
        try:
            out.append(read(item, given["today"]))
        except (Unread, KeyError, TypeError, AttributeError) as e:
            out.append(str(e) if isinstance(e, Unread) else "form")
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
