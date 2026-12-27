"""Prices of the French public charging networks, from the tariff cards the Data Lab reads once a day.

A card holds {"zones": {zone: [tier]}, "plans"}; a tier is one current and one power range (see the Data Lab
file of the same name). Here a network is a list of exact register codes, and a function choosing the zone of
one charging point. Whatever the card or the register does not settle is held and counted.
"""
import json
import math
import re
from pathlib import Path
from fr_latest_direct_sources import EXCEPTION_CITIES, Held, hold, kwh, money, plain

DAY = {"scope": "allDay", "start": "00:00", "end": "24:00", "currency": "EUR"}


def clocks(terms):
    """The day cut at every published hour: [(start, end)], or None when nothing depends on the hour."""
    timed = (terms.get("late") or []) + (terms.get("hours") or []) + ((terms.get("idle") or {}).get("hours") or [])
    edges = {x[k] for x in timed if x.get("from") for k in ("from", "to")}
    if not edges:
        return None
    edges = sorted(edges)
    return list(zip(edges, edges[1:] + edges[:1]))


def inside(clock, span):
    a, b = span["from"], span["to"]
    return a <= clock < b if a < b else clock >= a or clock < b


def stay(terms, zone):
    """A price of the time plugged in, by hours of the day."""
    if set(terms) - {"stay", "stayFromPlugIn"}:
        raise ValueError(f"tariff terms not understood: {sorted(terms)}")
    periods = []
    for hours in terms["stay"]:
        if set(hours) - {"from", "to", "tiers", "flat", "cap", "extraKwh"} or not {"tiers", "flat"} & set(hours):
            raise ValueError(f"hours not understood: {sorted(hours)}")
        period = {"start": hours["from"], "end": hours["to"]}
        if "tiers" in hours:
            period["tiers"] = [[start, money(price, 30), block] for start, price, block in hours["tiers"]]
        for name, field in (("flat", "flatEur"), ("cap", "capEur")):
            if name in hours:
                period[field] = money(hours[name], 30)
        if "extraKwh" in hours:
            period["extraKwh"] = {"over": hours["extraKwh"]["over"], "eurPerKwh": kwh(hours["extraKwh"]["eurPerKwh"])}
        periods.append(period)
    return {"type": "stay_schedule", "timeZone": zone, "periods": periods, **({"tiersFromPlugIn": True} if terms.get("stayFromPlugIn") else {})}


def pricing(terms, zone="Europe/Paris", currency="EUR"):
    """One published price in the words of the pricing engine."""
    if "stay" in terms:
        return stay(terms, zone)
    known = {"kwh", "startedKwh", "unitWh", "perMinute", "sessionFee", "late", "hours", "idle", "maximum", "minimumKwh", "afterUnknown", "minuteUnknown"}
    stay_only = {"late"} <= set(terms) <= {"late", "maximum"}  # Billed by connected time alone.
    if set(terms) - known or not stay_only and sum(k in terms for k in ("kwh", "hours")) + ("perMinute" in terms and "kwh" not in terms) != 1:
        raise ValueError(f"tariff terms not understood: {sorted(terms)}")
    whole = {**DAY, "currency": currency}
    out, fees, spans, idle = {"type": "rules", "timeZone": zone}, terms.get("late") or [], clocks(terms), terms.get("idle") or {}
    step = 1000 if terms.get("startedKwh") else terms.get("unitWh")
    own = {"energyStepWh": step} if step else {}
    if "sessionFee" in terms:
        own["sessionFeeEur"] = money(terms["sessionFee"])
    if "perMinute" in terms:
        own["pricePerMinute"] = money(terms["perMinute"])
    price = {"pricePerKwh": kwh(terms["kwh"])} if "kwh" in terms else {}
    special = [f for f in fees if set(f) - {"afterMinutes", "untilMinutes", "eurPerMinute", "from", "to", "phase"}]
    # Fees that only count the minutes after charging, by the length of the stay or by the hour.
    parked = [f for f in fees if "phase" in f] + [{**h, "afterMinutes": 0, "phase": "idle"} for h in idle.get("hours") or []]
    if any(f["phase"] != "idle" for f in parked) or idle.get("hours") and (idle["graceMinutes"] or set(idle) != {"graceMinutes", "hours"}):
        raise ValueError("fee after charging not understood")
    for fee in fees + parked:
        money(fee["eurPerMinute"])
    if spans is None and len(fees) <= 1 and not parked and not any("untilMinutes" in f for f in fees):
        rule = {**whole, **price, **own}
        for fee in fees:
            if "nightCap" in fee:
                cap = fee["nightCap"]
                rule.update(afterMinutesThreshold=fee["afterMinutes"], afterMinutesRate=fee["eurPerMinute"], afterMinutesComponent="CONNECTED_TIME", afterMinutesCap=money(cap["eur"]),
                            afterMinutesCapMode="night_window_local_per_night", afterMinutesCapStart=cap["from"], afterMinutesCapEnd=cap["to"])
                continue
            rule.update(connectedTimeFreeMinutes=fee["afterMinutes"], connectedTimePerMinuteAfterFreeEur=fee["eurPerMinute"])
            if "stepMinutes" in fee:
                rule["connectedTimeAfterFreeStepSeconds"] = fee["stepMinutes"] * 60
            if "maximumEur" in fee:
                rule["connectedTimeAfterFreeMaximumEur"] = money(fee["maximumEur"], 100)
        rules = [rule]
    elif len(fees) == 1 and set(fees[0]) == {"afterMinutes", "eurPerMinute", "from", "to", "maximumEur"} and price and set(terms) <= {"kwh", "sessionFee", "late"}:
        [fee], minute = fees, lambda clock: int(clock[:2]) * 60 + int(clock[3:])
        out["verifiedTimeBands"] = [price["pricePerKwh"], [[minute(fee["from"]), minute(fee["to"]), fee["afterMinutes"] * 60, round(fee["eurPerMinute"] * 60, 6), None]],
                                    own.get("sessionFeeEur", 0), money(fee["maximumEur"], 100)]
        rules = [{"scope": "allDay", **price, "afterMinutesRate": fee["eurPerMinute"], "afterMinutesThreshold": fee["afterMinutes"]}]
    elif special or "perMinute" in terms and spans and [f for f in fees if "phase" not in f]:
        hold("capped_fee_within_hours")
    else:
        rules = []
        for start, end in spans or [("00:00", "24:00")]:
            bands = [f for f in [x for x in fees if "phase" not in x] + parked if not f.get("from") or inside(start, f)]
            if len(bands) > 1:
                raise ValueError("two late fees at the same hour")
            for hour in [h for h in terms.get("hours") or [{}] if not h or inside(start, h)]:
                energy = {} if stay_only else price or {"pricePerKwh": kwh(hour["kwh"])}
                rule = {**(whole if spans is None else {"scope": "timeWindow", "start": start, "end": end, "currency": currency}), **energy, **own}
                if "perMinute" in hour:
                    rule["pricePerMinute"] = money(hour["perMinute"])
                if "days" in hour:
                    rule["days"] = hour["days"]
                for fee in bands:
                    rule["ocpiDurationBands"] = [[kind, fee["afterMinutes"] * 60, fee["untilMinutes"] * 60 if "untilMinutes" in fee else None, fee["eurPerMinute"]] for kind in (("PARKING_TIME",) if "phase" in fee else ("TIME", "PARKING_TIME"))]
                rules.append(rule)
        if any("ocpiDurationBands" in r for r in rules):
            # A price of the whole stay goes on beside the fee: said as two prices, while charging and after.
            for rule in [r for r in rules if "pricePerMinute" in r]:
                if any(kind != "PARKING_TIME" for kind, *_ in rule.get("ocpiDurationBands") or []):
                    hold("late_fee_beside_a_price_of_the_stay")
                rule["chargePerMinute"] = rule["idlePerMinute"] = always = rule.pop("pricePerMinute")
                if "ocpiDurationBands" in rule:
                    rule["ocpiDurationBands"] = [[kind, a, b, money(round(always + rate, 6))] for kind, a, b, rate in rule["ocpiDurationBands"]]
        if price and spans and "perMinute" not in terms:
            # Hours without a late fee follow the all-day rule, which also carries the rounding.
            rules = [{**whole, **price, **own}] + [r for r in rules if "ocpiDurationBands" in r]
    out["rules"] = rules
    if idle and not idle.get("hours"):
        fee = {"graceMinutes": idle["graceMinutes"], **({"connectedMinutes": idle["connectedMinutes"]} if "connectedMinutes" in idle else {})}
        if fees:
            hold("late_fee_and_idle_fee")
        if "blockEur" in idle:
            fee.update(blockMinutes=idle["blockMinutes"], blockEur=money(idle["blockEur"], 10), rounding="started_block")
        else:
            fee["eurPerMinute"] = money(idle["eurPerMinute"])
        if "exempt" in idle:
            fee["exemptLocalWindows"] = [{"start": idle["exempt"][0], "end": idle["exempt"][1]}]
        out["postChargeFee"] = fee
    if terms.get("afterUnknown"):  # The page says that a fee exists without settling it: shown as such.
        if fees or idle:
            raise ValueError("a fee both known and unknown")
        out["postChargeFeeUnknown"] = True
    if "minuteUnknown" in terms:  # A price per minute that may be due while charging, after, or both: never in a total.
        if fees or idle or terms.get("afterUnknown") or "perMinute" in terms:
            raise ValueError("a price per minute both known and unknown")
        out["minuteFeeUnknown"] = {"fromMinute": terms["minuteUnknown"]["afterMinutes"], "eurPerMinute": money(terms["minuteUnknown"]["eurPerMinute"])}
    if "minimumKwh" in terms:  # The least energy billed; the engine knows it as an amount.
        if set(terms) - {"kwh", "minimumKwh", "afterUnknown"}:
            raise ValueError("a minimum beside other fees")
        rules[0]["minimumSessionEur"] = money(round(terms["minimumKwh"] * terms["kwh"], 4), 10)
    if "maximum" in terms:
        out["maximumTotalEur"] = money(terms["maximum"], 200)
    return out


def departments(rows):
    """From the postal or commune codes of the register address. Two departments: not settled."""
    found = {code[:2] for r in rows for code in re.findall(r"\b\d{5}\b", str(r[2]))}
    return found.pop() if len(found) == 1 else hold("department_not_settled")


everywhere = lambda rows, tiers: "all"


def by_department(rows, zones):
    here = departments(rows)
    return next((z for z in zones if here in z.split()), None) or hold("department_without_tariff")


def strongest(rows, kind):
    return max((g[3] for r in rows for g in r[8] if g[2] == kind), default=0)


def reveo(rows, zones):
    zone = by_department(rows, zones)
    # In the Lot a normal socket on an ultra-fast station is dearer than what their payment application says.
    return (zone, "AC", "normal_socket_on_a_fast_station") if zone == "46" and strongest(rows, "DC") > 50.5 else zone


def te80(rows, zones):
    if strongest(rows, "DC"):
        return "fast station"
    return "station with a 22 kW point" if 21 <= strongest(rows, "AC") <= 22.2 else "station up to 7 kW" if 0 < strongest(rows, "AC") <= 7.5 else hold("power_outside_grid")


def evadea(rows, zones):
    motorway = {bool(re.match(r"A\d{1,3}[a-z]? - Aire", str(r[2]))) for r in rows}
    if len(motorway) != 1:
        hold("motorway_not_settled")
    return "motorway" if motorway.pop() else "elsewhere"


def own_hours(row):
    """The two towns of the Vosges with their own hours."""
    return bool(re.search(r"\b(?:EPINAL|GERARDMER)\b|\b(?:88000|88400|88160|88196)\b", plain(f"{row[1]} {row[2]}")))


def modulo(rows, zones):
    return hold("town_with_its_own_card") if any(map(own_hours, rows)) else "all"


def easycharge(rows, zones):
    """Its own page for Saône-et-Loire and for Gap; a fast charger makes the whole station a fast one."""
    codes = {code for r in rows for code in re.findall(r"\b\d{5}\b", str(r[2]))}
    here = departments(rows)
    if here == "05" and not codes & {"05000", "05061"} or codes & {"71003"}:
        hold("commune_with_its_own_tariff")
    return f"{here if here in ('05', '71') else 'usual'}, {'fast' if strongest(rows, 'DC') > 42 or strongest(rows, 'AC') > 42 else 'normal'} station"


def metropolis(rows, zones):
    neuilly, express = any(re.search(r"\b(?:92200|92051)\b", str(r[2])) for r in rows), strongest(rows, "DC") > 99
    return hold("express_station_in_neuilly") if neuilly and express else "Neuilly" if neuilly else "Express" if express else "all"


def listed(rows, tariff):
    """The operator prints the names of the car parks at this price, as the register spells them."""
    name = lambda text: re.sub(r"\W", "", plain(text))
    return "all" if {name(r[1]) for r in rows} <= set(map(name, tariff["stations"])) else hold("car_park_not_in_the_list")


def indigo(rows, zones):
    """Four towns with their own price, as for the public price of the same car parks."""
    near = lambda r, lat, lon: math.hypot(r[3] - lat, (r[4] - lon) * math.cos(math.radians(lat))) * 111.195
    away = min(near(r, *town) for r in rows for town in EXCEPTION_CITIES.values())
    return "own" if away < 3 else "usual" if away >= 6 else hold("next_to_a_town_with_its_own_price")


def developer(*names):
    """The authority that owns the point, as the register spells it."""
    wanted = tuple(plain(name) for name in names)
    return lambda row: plain(row[10]).startswith(wanted)


def by_station(name):
    """Zones that only the list kept in config/ settles, by the station part of the code."""
    lists = json.loads((Path(__file__).resolve().parents[1] / "config/french-tariff-zones.json").read_text())[name]
    zone_of = {station: zone for zone, stations in lists["zones"].items() for station in stations}

    def place(rows, zones):
        codes = {re.sub(r"\d+$", "", re.sub(r"[^A-Z0-9]", "", str(code).upper())) for r in rows for g in r[8] for code in g[6]}
        found = {zone_of.get(code) for code in codes}
        # Without a zone, only the prices common to all of them: those of the fast chargers.
        # A card read before the zones were understood has other names: it is served the same way.
        return found.pop() if len(found) == 1 and found <= set(zones) else (next(iter(zones)), "AC", "zone_not_settled")
    return place


def by_register(name):
    """Zones settled station by station in config/, by the national station code. A station out of the list has no price."""
    lists = json.loads((Path(__file__).resolve().parents[1] / "config/french-tariff-zones.json").read_text())[name]["zones"]
    zone_of = {station: zone for zone, stations in lists.items() for station in stations}

    def place(rows, zones):
        found = {zone_of.get(re.sub(r"[^A-Z0-9]", "", str(r[0]).upper())) for r in rows}
        return found.pop() if len(found) == 1 and found <= set(zones) else hold("station_class_not_settled")
    return place


PARK_AND_RIDE = r"\bP R\b|\bPARCS? RELAIS\b|\bPEM\b"


def nice(rows, zones):
    """Park-and-ride car parks: a price "from the second hour", which does not say what the first one costs."""
    return hold("park_and_ride") if any(re.search(PARK_AND_RIDE, plain(f"{r[1]} {r[2]}")) for r in rows) else "all"


SOREGIES = {"SOREGIES", "SOREGIES MOBILITES"}
# card: (offer name, code prefixes, zone, extra test on a register row, {who pays: (offer name, plan)})
NETWORKS = {
    "reveo_fr": ("Révéo", r"FRRVE|FRS34|FRS12|FRS48", reveo, None, {"abonnement": ("Révéo Abonné", "reveo-abonne")}),
    "mobive_fr": ("Mobive", r"FRMBI|FRS23[PDE]", by_department, None, {"abonnement": ("Mobive Abonné", "mobive-abonne")}),
    "ouestcharge_fr": ("Ouest Charge", r"FRS(?:22|29|35|44|49)E", by_department, None, {}),
    "mobisdec_fr": ("MobiSDEC", r"FRS14", everywhere, None, {}),
    "echarge50_fr": ("e-charge50", r"FRS50", everywhere, None, {"abonnement": ("e-charge50 Abonné", "echarge50-abonne")}),
    "morbihan_fr": ("Morbihan Énergies", r"FRS56", everywhere, None, {"abonnement": ("Morbihan Énergies Abonné", "morbihan-energies-abonne")}),
    "te80_fr": ("Territoire d'Énergie Somme", r"FRS80", te80, None, {}),
    "rouen_fr": ("MOBI Recharge Rouen", r"FRC01", everywhere, None, {}),
    "ardenne_fr": ("Ardenne Métropole", r"FRFR1", everywhere, lambda r: plain(r[10]).startswith("ARDENNE METROPOLE"), {}),
    "aube_fr": ("Chargelec Aube", r"FRS10", everywhere, None, {}),
    "sdehg_fr": ("SDEHG", r"FRS31", everywhere, None, {}),
    "ecocharge77_fr": ("Ecocharge77", r"FRS77", everywhere, None, {}),
    "volti_fr": ("VOLTi", r"FRS95", everywhere, None, {}),
    "evadea_fr": ("e-Vadea", r"FREVA", evadea, None, {}),
    "syder_fr": ("SYDER", r"FRS69", everywhere, None, {"carte": ("SYDER carte", "syder-carte")}),
    "sey_fr": ("SEY Ma Borne", r"FRY03", everywhere, None, {"bank": ("SEY Ma Borne carte bancaire", None)}),
    "soregies_fr": ("Sorégies", r"FRSRG|FRLMS", everywhere, lambda r: plain(r[5]) in SOREGIES, {"mobilites": ("Sorégies Mobilités", "soregies-mobilites"), "plus": ("Sorégies Mobilités+", "soregies-mobilites-plus")}),
    "tarnais_fr": ("Le Plein Tarnais", r"FRS81", everywhere, None, {}),
    "aqui_fr": ("AQUÍ", r"FRAQI", everywhere, None, {"abonnement": ("AQUÍ Abonné", "aqui-abonne")}),
    "te53_fr": ("Territoire d'Énergie Mayenne", r"FRS53", everywhere, None, {}),
    "regard_fr": ("reGARD", r"FRS30", everywhere, None, {"abonnement": ("reGARD Abonné", "regard-abonne")}),
    "modulo_fr": ("Modulo (inscription gratuite)", r"FRS(?:37|41|18|28|88|55|08)|FRN54", modulo, lambda r: plain(r[5]).startswith("MODULO"), {}),
    "moduloepinal_fr": ("Modulo (inscription gratuite)", r"FRS88", everywhere, lambda r: plain(r[5]).startswith("MODULO") and own_hours(r), {}),
    "modulomarne_fr": ("Modulo (inscription gratuite)", r"FRS51", everywhere, developer("SIEM51"), {}),
    "alterbase_fr": ("AlterBase", r"FRSEO", everywhere, None, {"abonnement": ("AlterBase Abonné", "alterbase-abonne")}),
    "te61_fr": ("61mobility", r"FRS61", everywhere, lambda r: plain(r[5]).startswith("TEVGO"), {}),
    "larecharge_fr": ("larecharge", r"FRM13", everywhere, None, {"abonnement": ("larecharge Abonné", "larecharge-abonne")}),
    "qwello_fr": ("Qwello", r"FRQWC", None, None, {}),
    "grandlyon_fr": ("IZIVIA Grand Lyon", r"FRGLY", everywhere, None, {"standard": ("Pass IZIVIA Grand Lyon Standard", "izivia-grand-lyon-standard"), "frequence": ("Pass IZIVIA Grand Lyon Fréquence", "izivia-grand-lyon-frequence")}),
    "sigeif_fr": ("SIGEIF", r"FRSIG", everywhere, None, {}),
    "lidl_fr": ("Lidl", r"FRLDL", everywhere, None, {"direct": ("Lidl sans l'application (carte bancaire)", None)}),
    "ilewatt_fr": ("île-watt", r"FRMEL", everywhere, lambda r: not re.search(r"\bTEST\b", plain(r[1])), {"abonnement": ("île-watt Abonné", "ile-watt-abonne")}),
    "saemes_fr": ("SAEMES", r"FRSAE", everywhere, None, {}),
    "easycharge_fr": ("Easy Charge", r"FRECH", easycharge, None, {}),
    "sydev_fr": ("SyDEV", r"FRS85", everywhere, None, {}),
    "metropolis_fr": ("Métropolis Recharge", r"FRMGP", metropolis, None, {"direct": ("Métropolis Recharge", None), "abonnement": ("Métropolis Recharge Abonné", "metropolis-abonne")}),
    "labornebleue_fr": ("La Borne Bleue", r"FRSIP", everywhere, None, {}),
    "simone_fr": ("Simone", r"FRS13", everywhere, developer("Territoire d'Énergie Bouches-du-Rhône"), {"abonnement": ("Simone Abonné", "simone-abonne")}),
    "ccvba_fr": ("Vallée des Baux-Alpilles", r"FRABA", everywhere, None, {"abonnement": ("Vallée des Baux-Alpilles Abonné", "ccvba-abonne")}),
    "wiiiz_fr": ("WiiiZ", r"FRWIZ", by_station("wiiiz_fr"), None, {"abonnement": ("WiiiZ Abonné", "wiiiz-abonne")}),
    "nice_fr": ("Prise de Nice", r"FRM06", nice, None, {"abonnement": ("Prise de Nice Abonné", "prise-de-nice-abonne")}),
    "sded52_fr": ("SDED 52", r"FRS52", everywhere, None, {}),
    "indigo_fr": ("INDIGO", r"FRPKG", indigo, lambda r: r[5] == "GROUPE INDIGO", {"carte": ("INDIGO Recharge À la Carte", "indigo-recharge-carte")}),
    "effia_fr": ("EFFIA", r"FRP01", listed, developer("EFFIA STATIONNEMENT"), {"direct": ("EFFIA (hors frais de votre carte)", None)}),
    "emotum_fr": ("E-Motum", r"FREMO", everywhere, lambda r: "FRIANT" in plain(f"{r[1]} {r[2]}"), {"abonnement": ("E-Motum Abonné", "emotum-abonne")}),
    "sowatt_fr": ("SOWATT", r"FRSWS", everywhere, None, {}),
    "leplein_fr": ("Le Plein", r"FRUSC", everywhere, None, {}),
    "dream_fr": ("DREAM Energy", r"FRDRE", everywhere, None, {}),
    "passpass_fr": ("Pass Pass Électrique", r"FRH01", by_register("passpass_fr"), None, {"abonne": ("Pass Pass Électrique Abonné", "passpass-electrique-abonne")}),
    "metpark_fr": ("METPARK", r"FRHXWE?MET", everywhere, lambda r: plain(r[1]).startswith("METPARK "), {"abonnement": ("Charge METPARK", "charge-metpark")}),
    "lyonairport_fr": ("Aéroport de Lyon", r"FRHXWEADL|FRTCB", by_register("lyonairport_fr"), lambda r: "AEROPORT DE LYON P" in plain(r[1]), {}),
    "gmob_fr": ("G-MOB", r"FRGOB", everywhere, developer("SYNDICAT MIXTE D'ELECTRICITE DE LA GUADELOUPE"), {"direct": ("G-MOB (application, carte bancaire)", None)}),
    "montsaintmichel_fr": ("e-Totem Mont-Saint-Michel", r"FRETIE50042A", everywhere, None, {}),
    "adp_fr": ("ADP", r"FRADP", everywhere, developer("ADP Public"), {}),
    "eranovum_fr": ("Eranovum", r"FRERA", everywhere, None, {"app": ("Eranovum (application)", None)}),
    **{f"cag{place}_fr": ("connect&go", r"FRCAG", everywhere, developer(*names), {"abonnement": ("connect&go Abonné", "connect-and-go-abonne")}) for place, names in {
        "metz": ("Ville de Metz", "Couronne urbaine", "Noyau urbain", "AIP privé", "Scy-Chazelles", "Woippy", "Montigny-les-Metz", "Lorry-les-Metz", "AIP Metz"),
        "pompey": ("AIP Pompey",), "mad": ("AIP Mad et Moselle",), "madon": ("Moselle et Madon",), "vermois": ("Sel et Vermois",), "saintois": ("AIP Saintois",),
        "maizieres": ("Maizières-Lès-Metz", "AIP Maizières-Lès-Metz")}.items()},
}
CHANNELS = {f"{key}:{who}": label or (f"{name} direct", None)
            for key, (name, _, _, _, plans) in NETWORKS.items() for who, label in {"direct": None, **plans}.items()}


FREE = {"monthlyEur": 0}  # "Sans engagement et sans abonnement": a card one asks for, without a monthly fee.


def monthly(plan):
    return round(plan["annualEur"] / 12, 4) if "annualEur" in plan else plan["monthlyEur"]


def write(key, card, out, taken):
    """Every exact point of one network. `taken`: codes that already have the operator's own price."""
    _, prefix, place, test, plans = NETWORKS[key]
    beside = bool(plans) and all(plan for _, plan in plans.values())  # A choice of its own, shown beside the public price of another collection.
    if "points" in card["tariff"]:
        # The operator prices each charging point by its code.
        for point in card["tariff"]["points"]:
            for code in point["evses"]:
                if code not in taken:
                    for who, terms in point["prices"].items():
                        out.exact(code, pricing(terms), card["fetchedAt"], f"{key}:{who}")
        out.held[f"{key}: absent_from_the_register"] = out.held.pop("evse_absent_from_register", 0)
        return
    zones = card["tariff"]["zones"]

    def price(kind, power, rows):
        zone = place(rows, card["tariff"] if "stations" in card["tariff"] else zones)
        zone, unsettled, reason = zone if isinstance(zone, tuple) else (zone, None, None)
        if kind == unsettled:
            hold(reason)
        fits = [t for t in zones[zone] if t["kind"] == kind and t["over"] < power <= t["upTo"]]
        if len(fits) != 1:
            hold("power_outside_grid")
        return {f"{key}:{who}": pricing(terms) for who, terms in fits[0]["prices"].items()}

    def wanted():
        for code, point, rows in out.register.scope(lambda r, c: re.match(prefix, c) and (test is None or test(r))):
            if code in taken and not beside:
                out.held[f"{key}: already_priced_by_the_operator"] += 1
            else:
                yield code, point, rows
    before = dict(out.held)
    out.held.clear()
    out.grid(wanted(), price, card["fetchedAt"])
    here = {(name if ": " in name else f"{key}: {name}"): n for name, n in out.held.items()}
    out.held.clear()
    out.held.update({**before, **{name: before.get(name, 0) + n for name, n in here.items()}})
