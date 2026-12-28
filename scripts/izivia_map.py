"""Prices of IZIVIA's public map, for a driver with its free pass or application, on the networks it runs.

The whole sentence must be understood. A price that includes the service fee of a card, or two readings of the same words, is held.
"""
import html, math, re
from collections import defaultdict

FILE, COLLECTION = "izivia-map-france.json.gz", "FR:izivia_map"
AMOUNT = r"(\d+(?:[.,]\d+)?) ?€"
CLOCKS = r"(?:entre|de) (\d{1,2})h et (\d{1,2})h ?: ?"
END = r"(?:tout temps|tout kwh|tous kwh|toutes? minutes?|toute durée|toutes énergie|toute énergie)[^:]*?(?:entamée?s?|en?tamées?)[^:€]*?(?:dues?|dus?|dû)\.?"
POWER = re.compile(r"^borne (?:normale|rapide|accélérée)?s? ?(\d+) ?kw(?: ou (?:(\d+) ?kw|(plus)))? ?: ?")
STEP = r"(\d+(?:[.,]\d+)?)€/h"


def euros(text):
    return float(text.replace(",", "."))


def clean(text):
    text = html.unescape(re.sub(r"<[^>]*>", " ", str(text))).lower().replace("’", "'")
    return re.sub(r"\s+", " ", text).strip().replace(" €", "€").replace("€ ", "€ ").strip()


def minute(hour):
    return f"{int(hour):02d}:00"


def wording(text, tools):
    """The TCC price of one sentence."""
    hold, energy, after, parked, money = tools
    text = clean(text)
    if "service" in text:
        hold("price_with_the_fee_of_a_card")
    rounding = {}
    tail = re.search(r"(?:^| )" + END + "$", text)
    if tail:
        if re.search(r"kwh|énergie", tail[0]):
            rounding["energyRounding"] = "started_kwh"
        text = text[:tail.start()].strip(" .;")
    first = re.match(rf"(?:{AMOUNT} ?(?:/ ?(?:charge|session)|la charge) ?\+ ?)?{AMOUNT} ?(?:/ ?kwh|par kwh)", text)
    if not first:
        hold("no_energy_price" if "kwh" not in text else "wording_not_understood")
    fee = text[first.end():].strip(" .")
    flat = {"sessionFeeEur": money(euros(first[1]))} if first[1] and euros(first[1]) else {}
    pricing = energy(euros(first[2]), **flat, **rounding)
    if not fee:
        return pricing
    if m := re.fullmatch(rf"\+ ?{CLOCKS}(?:0€/h pendant (\d+)h puis {AMOUNT}/h|majoration {AMOUNT}/h après (\d+)h de charge)", fee):
        return after(pricing, int(m[3] or m[6]) * 60, round(euros(m[4] or m[5]) / 60, 6), (minute(m[1]), minute(m[2])))
    if m := re.fullmatch(rf"\+ ?(?:frais de stationnement ?: ?)?0€/min pendant (\d+)h puis {AMOUNT}/min\.?(?: ?\(entre (\d+)h ?- ?(\d+)h ?: max {AMOUNT} de frais de stationnement\)\.?)?", fee):
        free, rate = int(m[1]) * 60, money(euros(m[2]))
        if not m[3]:
            return after(pricing, free, rate)
        if flat:
            hold("fee_not_settled")
        pricing["rules"][0].update(afterMinutesThreshold=free, afterMinutesRate=rate, afterMinutesComponent="CONNECTED_TIME", afterMinutesCap=money(euros(m[5]), 50),
                                   afterMinutesCapMode="night_window_local_per_night", afterMinutesCapStart=minute(m[3]), afterMinutesCapEnd=minute(m[4]))
        return pricing
    if m := re.fullmatch(rf"\+ ?(?:supplément de )?{AMOUNT} par minute après (\d+) minutes de connexion", fee):
        return after(pricing, int(m[2]), money(euros(m[1])))
    if m := re.fullmatch(rf"\+ ?{AMOUNT}/min (?:après la fin de la charge|si branchement sans charge)", fee):
        return parked(pricing, 0, money(euros(m[1])))
    if m := re.fullmatch(rf"\+ ?{AMOUNT}/(\d+) ?min (?:post-charge|si branchement sans charge)(?:\. facturation max ?: ?{AMOUNT})?", fee):
        parked(pricing, 0, .1)
        del pricing["postChargeFee"]["eurPerMinute"]
        pricing["postChargeFee"].update(blockMinutes=int(m[2]), blockEur=money(euros(m[1]), 10), rounding="started_block")
        if m[3]:
            pricing["maximumTotalEur"] = money(euros(m[3]), 200)
        return pricing
    if m := re.fullmatch(r"et en semaine ?: ?(.+?) samedi et dimanche ?: ?(.+)", fee):
        # Hours of the stay priced one by one, not the same at the weekend.
        whole = pricing["rules"][0]
        whole.pop("energyRounding", None)  # The engine does not round the started kWh beside prices of the stay: less than one kWh apart.
        pricing["rules"] = [{**whole, "days": days, "ocpiDurationBands": [[kind, *band] for band in tiers(text, hold) for kind in ("TIME", "PARKING_TIME")]}
                            for days, text in (([1, 2, 3, 4, 5], m[1]), ([6, 0], m[2]))]
        return pricing
    hold("wording_not_understood")


def tiers(text, hold):
    """"0€/h pendant 3h, puis 1€/h pendant 1h, puis 3€/h": [from, until, euros per minute] in seconds, free hours left out."""
    out, at = [], 0
    for part in (parts := re.split(r",? ?puis ", text.strip(" .,;"))):
        m = re.fullmatch(STEP + r"(?: pendant (\d+)h)?", part.strip(" ,"))
        if not m or bool(m[2]) == (part is parts[-1]):
            hold("wording_not_understood")
        until = at + int(m[2]) * 3600 if m[2] else None
        if euros(m[1]):
            out.append([at, until, round(euros(m[1]) / 60, 6)])
        at = until
    return out


def fits(text, power):
    m = POWER.match(clean(text))
    if not m:
        return None, text
    low = float(m[1])
    return (power >= low - 1 if m[3] else any(abs(power - float(p)) <= 1.2 for p in (m[1], m[2]) if p)), clean(text)[m.end():]


def compiler(load, key, plain, metres, Held, tools):
    hold = tools[0]

    def words(place, power):
        read = [fits(t, power) for t in place["texts"]]
        chosen = [t for ok, t in read if ok] if len(read) > 1 and all(ok is not None for ok, _ in read) else [t for ok, t in read if ok is not False]
        if len(chosen) != 1:
            hold("price_of_another_power" if not chosen else "several_prices_at_the_station")
        if clean(chosen[0]).startswith("emo_pris"):
            hold("no_price_written")
        return wording(chosen[0], tools)

    def izivia_map(files, out):
        doc = load(files[FILE])
        if doc["dataset"] != "izivia-map-france" or doc["country"] != "FR":
            raise ValueError("IZIVIA map contract changed")
        places = defaultdict(list)
        for place in doc["places"]:
            places[place["family"]].append(place)
        code_of = re.compile(r"FR[A-Z0-9]{3}E(" + "|".join(map(re.escape, sorted(places))) + r")(\d+)")
        for code, point, rows in out.register.scope(lambda r, c: bool(code_of.fullmatch(c))):
            family, digits = code_of.fullmatch(code).groups()
            if code in out.register.elsewhere:
                out.held["already_priced_by_the_operator"] += 1
                continue
            # Same family and station number as the code, same place, and the same name unless it stands on the very spot.
            near = [(p, min(metres(p["lat"], p["lon"], r[3], r[4]) for r in rows)) for p in places[family] if digits.startswith(p["number"]) and digits != p["number"]]
            near = [(p, gap) for p, gap in near if gap <= 150]
            named = [p for p, _ in near if any(plain(p["name"]) == plain(r[1]) for r in rows)] or [p for p, gap in near if gap <= 30]
            longest = max((len(p["number"]) for p in named), default=0)
            named = [p for p in named if len(p["number"]) == longest]
            try:
                if len({tuple(p["texts"]) for p in named}) != 1:
                    hold("station_not_found_on_the_map" if not named else "several_places_of_the_map")
                if not named[0]["texts"]:
                    hold("no_price_written")
                prices = {repr(p): p for p in (words(named[0], power) for power in {p for _, p in point["powers"]})}
                if len(prices) != 1:
                    hold("connectors_in_different_bands")
            except Held as reason:
                out.held[str(reason)] += 1
                continue
            out.exact(code, *prices.values(), doc["generatedAt"])
    return izivia_map
