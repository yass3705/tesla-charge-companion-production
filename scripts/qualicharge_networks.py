"""Prices the operators declare to QualiCharge, the State's register of charging points, for a payment on the spot.

One tariff in OCPI format covers exact charging point codes. Prices are declared without VAT unless the tariff says otherwise.
The form of every tariff must be understood as a whole: anything else is held, never approximated.
"""
import os, re
from collections import defaultdict
from pathlib import Path

FILE, COLLECTION = "qualicharge-tariffs-france.json.gz", "FR:qualicharge_tariffs"
# name: (label of the operator, its codes)
NETWORKS = {
    "vianeo": ("ENGIE Vianeo", r"FRVIA"), "r3": ("R3", r"FRR3M"), "driveco": ("DRIVECO", r"FRDRV"), "waatfr": ("WAAT", r"FRWA2"), "sowatt": ("SOWATT", r"FRSWS"),
    "geeve": ("GEEVE", r"FRGYM"), "etotemfr": ("e-Totem", r"FRETI(?!E50042A)"), "vaucluse": ("Vaucluse (SEV)", r"FRS84"), "plenitudefr": ("Plenitude", r"FRPLN"),
    "tda": ("Easy Charge", r"FR(?:TDA|ECH)"), "pau": ("Pau Béarn Pyrénées", r"FRPRP"), "cd54": ("Meurthe-et-Moselle", r"FRS54"), "monta": ("Monta", r"FRMOT"),
    "mobive": ("MObiVE", r"FRMBI"),
}
# The declared price of the exact point replaces the network-wide price of the official page (french_public_networks.py steps back by itself).
EXACT = {"sowatt"}
# Older reading of the same prices, station by station: kept only where nothing is declared.
OUTRANKS = {"waatfr": "waat"}
VAT = 1.2
MODES = ("BOOST", "NORMAL", "")  # e-Totem: the driver picks a speed at the same socket; the price of the full power is served.
# Monta words it ("N minutes après la fin de la recharge") and DRIVECO's terms say the same: the duration counts from the end of charging.
GRACE = {"MON", "DRV"}
LIMITS = {"start_time", "end_time", "min_duration", "max_duration", "min_kwh", "min_power", "max_power", "min"}


def tidy(value, near=.0026):
    """0.46 + 20 % is published by its operator as 0.55: a price is a round number of cents when it is that close to one."""
    return round(value, 2) if abs(value - round(value, 2)) <= near else round(value, 4)


def clock(text, end=False):
    """Hours like 21:59 are the last minute of the window, not its end."""
    hour, minute = int(text[:2]), int(text[3:5])
    if end and minute % 10 == 9:
        hour, minute = divmod(hour * 60 + minute + 1, 60)
    return f"{hour % 24:02d}:{minute:02d}"


def terms(tariff, hold):
    """{dimension: [(price, step, limits), ...]} in the declared order, up to the first element without limits."""
    found, closed = defaultdict(list), set()
    for element in tariff["elements"]:
        limits = {k: v for k, v in (element.get("restrictions") or {}).items() if v not in (None, [], "")}
        if set(limits) - LIMITS or limits.get("min_kwh", 0) > 1:
            hold("unknown_condition")
        limits.pop("min_kwh", None)
        if limits.get("min_duration") == 0:
            del limits["min_duration"]
        if limits.get("min_power", 0) > 5000:  # An element no charging point can reach.
            continue
        for part in element["price_components"]:
            if part["type"] in closed:
                if not limits and part["type"] == "ENERGY" and part["price"] != found["ENERGY"][-1][0]:
                    hold("several_prices_without_condition")
                continue
            if tariff["party"] == "VIA" and part["type"] == "TIME" and not part["price"]:  # Written beside the fee of the long stays, which it does not cancel.
                continue
            found[part["type"]].append((part["price"], part.get("step_size") or 1, limits))
            if not limits:
                closed.add(part["type"])
    return {k: v for k, v in found.items() if k == "ENERGY" or any(p for p, *_ in v)}


def day(limits, hold):
    if ("start_time" in limits) != ("end_time" in limits):
        hold("time_window_not_settled")
    return (clock(limits["start_time"]), clock(limits["end_time"], True)) if "start_time" in limits else None


def powered(rows, power, hold):
    """One price per power band: the band of this charging point."""
    if not any({"min_power", "max_power"} & set(limits) for *_, limits in rows):
        return rows
    fits = [(p, s, {k: v for k, v in l.items() if k not in ("min_power", "max_power")}) for p, s, l in rows if l.get("min_power", 0) <= power < l.get("max_power", 1e9)]
    edges = {l[k] for *_, l in rows for k in ("min_power", "max_power") if k in l}
    return fits if len(fits) == 1 and all(abs(power - edge) > 1 for edge in edges) else hold("power_between_bands")


def price(tariff, power, tools):
    """The TCC price of one tariff, or `hold`."""
    hold, energy, after, parked, money = tools
    party, tax = tariff["party"], 1 if tariff.get("taxIncluded") == "YES" else VAT
    parts = terms(tariff, hold)
    if set(parts) - {"ENERGY", "FLAT", "TIME", "PARKING_TIME"} or not any(p for p, *_ in parts.get("ENERGY", [])):
        hold("no_energy_price")
    rows = powered(parts["ENERGY"], power, hold)
    own = {}
    if "FLAT" in parts:
        [first, *_] = parts["FLAT"]
        if first[2]:
            hold("session_fee_not_settled")
        own["sessionFeeEur"] = money(tidy(first[0] * tax))
    if {s for _, s, _ in rows} == {1000}:
        own["energyRounding"] = "started_kwh"
    levels = {tidy(p * tax) for p, *_ in rows}
    if len(levels) == 1:
        pricing = energy(levels.pop(), **own)
    else:
        spans = sorted((*day(l, hold), tidy(p * tax)) for p, _, l in rows if set(l) == {"start_time", "end_time"})
        if len(spans) != len(rows) or spans[0][0] != "00:00" or spans[-1][1] != "00:00" or any(a[1] != b[0] for a, b in zip(spans, spans[1:])):
            hold("price_hours_not_settled")
        base = [{**energy(value, **own)["rules"][0], "scope": "timeWindow", "start": a, "end": b if b != "00:00" else "24:00"} for a, b, value in spans]
        pricing = {"type": "rules", "timeZone": "Europe/Paris", "rules": base}
    time, park = parts.get("TIME", []), parts.get("PARKING_TIME", [])
    paid = lambda rows: [r for r in rows if r[0]]
    if time and park:
        # The same fee while charging and after: minutes connected beyond a published stay.
        [one, *more], [other, *rest] = paid(time), paid(park)
        if more or rest or one != other or "min_duration" not in one[2] or set(one[2]) - {"min_duration", "start_time", "end_time"} or len(pricing["rules"]) > 1:
            hold("fee_not_settled")
        rate, free, window = one[0] * tax / 60, one[2]["min_duration"] / 60, day(one[2], hold)
        after(pricing, int(free) if free == int(free) else hold("fee_not_settled"), round(tidy(rate * 60, .02) / 60, 6), window)
        if one[1] in (900, 1800) and not window:
            pricing["rules"][0]["connectedTimeAfterFreeStepSeconds"] = one[1]
        elif one[1] not in (1, 60):
            hold("fee_not_settled")
    elif time:
        [fee, *more] = paid(time)
        if more or len(time) > 2 or len(pricing["rules"]) > 1:
            hold("fee_not_settled")
        if party == "VIA" and set(fee[2]) == {"min", "min_duration"} and fee[2]["min"] == fee[2]["min_duration"]:  # Declared in minutes and in euros per minute.
            after(pricing, fee[2]["min"], money(tidy(fee[0] * tax)))
        elif party == "MON" and not fee[2]:
            pricing["rules"][0]["chargingTimePerMinuteEur"] = money(round(tidy(fee[0] * tax) / 60, 4))
        else:
            hold("fee_not_settled")
    elif park:
        idle(party, pricing, park, tax, hold, parked, money)
    return pricing


def night_ceiling(park, hold):
    """e-Totem: the same fee day and night, which stops at night after some minutes ("plafonné à 2 € entre 20h et 8h", montpellier.fr)."""
    span = lambda l: (l.get("start_time"), l.get("end_time"))
    [ends] = [l for p, _, l in park if not p and set(l) == {"start_time", "end_time"}] or [None]
    [last, *more] = [r for r in park if r[0] and "max_duration" in r[2] and span(r[2])[0]] or [None]
    if not ends or not last:
        return park, None
    others = [r for r in park if r[0] and r is not last]
    # The "normal" speed in Montpellier says midnight for 8 o'clock at one place: the city's page gives the same ceiling for every speed.
    if more or last[2]["start_time"] != ends["start_time"] or last[2]["end_time"] not in (ends["end_time"], "00:00:00") or len(others) != 1 or others[0][:2] != last[:2] or span(others[0][2]) != span(ends)[::-1] or set(others[0][2]) != {"start_time", "end_time"}:
        hold("fee_after_charging_not_settled")
    waits = {l["max_duration"] for p, _, l in park if not p and l is not ends}
    if len(waits) != 1:
        hold("fee_after_charging_not_settled")
    grace = waits.pop()
    return [(0, last[1], {"max_duration": grace}), (last[0], last[1], {})], (*day(ends, hold), last[2]["max_duration"] - grace)


def engine_caps_nights():
    folder = os.environ.get("TCC_DEPLOYED_ENGINE_DIR")
    path = Path(folder) if folder else Path(__file__).resolve().parents[1] / "runtime-overrides/assets/v9"
    return "nightCap" in (path / "pricing-engine.js").read_text()


def idle(party, pricing, park, tax, hold, parked, money):
    """Minutes after the end of charging: free ones first, hours without a fee, and a ceiling said as a last minute."""
    grace, free, fee, night = 0, [], None, None
    if party == "ETI":
        park, night = night_ceiling(park, hold)
        if night and not engine_caps_nights():  # Without its ceiling a night would cost far too much.
            hold("night_ceiling_unknown_to_the_engine_online")
    for value, step, limits in park:
        window, rest = day(limits, hold), {k: v for k, v in limits.items() if k not in ("start_time", "end_time")}
        if fee is None and not value:
            if window and not rest:
                free.append(window)
            elif set(rest) == {"max_duration"} and not window or set(rest) == {"max_duration"} and window and any(p and l.get("start_time") == limits["start_time"] for p, _, l in park):
                grace = rest["max_duration"]
            else:
                hold("fee_after_charging_not_settled")
        elif fee is None:
            fee, bound = (value, step, window), rest
        elif value or window and fee[2] and (window[0], window[1]) != (fee[2][1], fee[2][0]):
            hold("fee_after_charging_not_settled")
    if "min_duration" in bound and party not in GRACE:  # Elsewhere nothing says whether the stay or the time after charging is counted.
        hold("fee_after_charging_not_settled")
    if set(bound) - {"min_duration", "max_duration"} or free and fee[2] or len(free) > 1 or pricing["rules"][0].get("pricePerKwh") is None:
        hold("fee_after_charging_not_settled")
    grace = bound.get("min_duration", grace)
    hourly = tidy(fee[0] * tax, .02)
    if grace % 60 or grace > 7200:
        hold("fee_after_charging_not_settled")
    parked(pricing, grace // 60, round(hourly / 60, 4), free[0] if free else fee[2] and (fee[2][1], fee[2][0]))
    done = pricing["postChargeFee"]
    if fee[1] in (300, 600, 900):
        del done["eurPerMinute"]
        done.update(blockMinutes=fee[1] // 60, blockEur=money(tidy(hourly * fee[1] / 3600, .004), 10), rounding="started_block")
    elif fee[1] not in (1, 60):
        hold("fee_after_charging_not_settled")
    if night:
        done["nightCap"] = {"start": night[0], "end": night[1], "eur": money(tidy(night[2] * hourly / 3600, .004))}
    if "max_duration" in bound:
        # Read by the engine once it knows a ceiling on this fee; until then the total is the one without it.
        done["maximumEur"] = money(round((bound["max_duration"] - grace) * hourly / 3600), 200)


def mode(tariff):
    words = tariff["id"].upper().replace(" ", "-").split("-")
    if "GIREVE" in words or "TPE" not in words:
        return None
    speed = "ECO" if "ECO" in words else next((m for m in MODES if m and m in words), "BOOST" if "BOOS" in words else "")
    return ("EF" in words, (MODES + ("ECO",)).index(speed))


def chosen(name, tariffs):
    """The tariff in use for one charging point among those declared together."""
    if name == "etotemfr":
        ranked = [(mode(t), t) for t in tariffs if mode(t)]
        best = min((r for r, _ in ranked), default=None)
        return [t for r, t in ranked if r == best]
    latest = max(t["since"] for t in tariffs)
    return [t for t in tariffs if t["since"] == latest] if name in ("driveco", "vianeo") else tariffs


def compiler(name, pattern, load, key, Held, tools):
    def compile_network(files, out):
        doc = load(files[FILE])
        if doc["dataset"] != "qualicharge-tariffs-france" or doc["country"] != "FR":
            raise ValueError("QualiCharge source contract changed")
        points = defaultdict(list)
        for tariff in doc["tariffs"]:
            for code in tariff["evses"]:
                if re.match(pattern, code):
                    points[code].append(tariff)
        for code, tariffs in sorted(points.items()):
            point = out.register.points.get(code)
            if not point:
                out.held["evse_absent_from_register"] += 1
                continue
            if code in out.register.elsewhere and name not in EXACT:
                out.held["already_priced_by_the_operator"] += 1
                continue
            try:
                power = max(p for _, p in point["powers"])
                found = [price(t, power, tools) for t in chosen(name, tariffs)]
            except Held as reason:
                out.held[str(reason)] += 1
                continue
            if not found or any(f != found[0] for f in found):
                out.held["several_tariffs_declared"] += 1
                continue
            out.exact(code, found[0], doc["generatedAt"])
    return compile_network
