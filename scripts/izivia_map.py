"""Prices of IZIVIA's public map, for a driver with its free pass or application, on the networks it runs.

The whole sentence must be understood. A price that includes the service fee of a card, or two readings of the same words, is held.
"""
import html, itertools, math, re
from collections import Counter, defaultdict

FILE, COLLECTION = "izivia-map-france.json.gz", "FR:izivia_map"
AMOUNT = r"(\d+(?:[.,]\d+)?) ?€"
CLOCKS = r"(?:entre|de) (\d{1,2})h (?:et|à) (\d{1,2})h ?: ?"
END = r"(?:toute tranche d'énergie|toute tranche de temps|tout 5min|tout temps|tout kwh|tous kwh|toutes? minutes?|toute durée|toutes énergie|toute énergie)[^:]*?(?:entamée?s?|en?tamées?)[^:€]*?(?:dues?|dus?|dû)\.?"
POWER = re.compile(r"^(?:\* ?)?borne (?:normale|rapide|accélérée)?s? ?(\d+) ?kw(?: [ad]c)?(?:(?: ou | ?/ ?)(?:(\d+) ?kw(?: [ad]c)?|(plus)))? ?: ?")
STEP = r"(\d+(?:[.,]\d+)?)€(?:/(h|min))?"
SLOT = r"(?: jusqu'à la fin du créneau)?"
IDLE = r"(?: si branchement après la fin de la charge| (?:en )?post[- ]charge)"
HOURS = r"(?:entre )?0?{}h(?: ?- ?| et )0?{}h ?: ?"
# Système U and IZIVIA MAX: the kWh and the minutes after the charge by day; by night a flat price, then the kWh past the twentieth.
DAY_NIGHT = re.compile(rf"(?:[-•] ?)?{HOURS.format(8, 20)}{AMOUNT}/kwh(?: ?(?:puis|\+) ?{AMOUNT}/(min|h){SLOT}{IDLE})?\.?( tous kwh ou minute entamés sont dus\.)? ?(?:[-•] ?)?{HOURS.format(20, 8)}"
                       rf"(?:forfait(?: de connexion)? de {AMOUNT} (?:et,? à partir de (\d+) ?kwh, supplément de {AMOUNT}/kwh|\+ {AMOUNT}/kwh au-delà de (\d+) ?kwh)"
                       rf"|0€/kwh sur (\d+) ?kwh, puis {AMOUNT}/kwh{SLOT} ?\+ part fixe ?: ?{AMOUNT})")
# The same day and night, line by line with the hours after each amount.
DAY_NIGHT_LINES = re.compile(rf"• ?part fixe ?: ?{AMOUNT} \(entre 20h ?- ?8h\) ?• ?\+ ?{AMOUNT}/kwh \(entre 8h ?- ?20h\) ?• ?\+ ?0€/kwh sur (\d+) ?kwh, puis {AMOUNT}/kwh{SLOT} \(entre 20h ?- ?8h\)"
                             rf" ?• ?\+ ?{AMOUNT}/min{SLOT} \(entre 8h ?- ?20h\){IDLE}")
WEEK = re.compile(r"lundi, mardi, mercredi, jeudi, vendredi ?: ?(.+?) samedi, dimanche ?: ?(.+)")


def euros(text):
    return float(text.replace(",", "."))


def clean(text):
    text = html.unescape(re.sub(r"<[^>]*>", " ", str(text))).lower().replace("’", "'")
    text = re.sub(r"\s+", " ", text).strip().replace(" €", "€").replace("€ttc", "€")
    # The newer sentences say of every price that it holds the whole day.
    return re.sub(r" ?\(entre 0h ?- ?23h59\)| ;", "", text).strip()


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
        text = text[:tail.start()]
    text = text.strip(" .;")
    if m := re.match(rf"prix maximum facturé ?: ?{AMOUNT}\.? ", text):
        return {**terms(text[m.end():], rounding, tools), "maximumTotalEur": money(round(euros(m[1]), 2), 200)}
    return terms(text, rounding, tools)


def terms(text, rounding, tools):
    hold, energy, after, parked, money = tools
    if m := DAY_NIGHT.fullmatch(text):
        return day_and_night(m, rounding, tools)
    text = re.sub(r"^sur tous les jours de la semaine ?: ?", "", text)
    if m := DAY_NIGHT_LINES.fullmatch(text):
        text = f"8h-20h : {m[2]}€/kwh + {m[5]}€/min si branchement après la fin de la charge 20h-8h : 0€/kwh sur {m[3]} kwh, puis {m[4]}€/kwh + part fixe : {m[1]}€"
        return day_and_night(DAY_NIGHT.fullmatch(text), rounding, tools)
    if m := WEEK.fullmatch(text):
        week = []
        for days, part in (([1, 2, 3, 4, 5], m[1]), ([6, 0], m[2])):
            one = re.fullmatch(rf"• ?{AMOUNT}/kwh ?• ?\+ ?(.+)", part)
            if not one:
                hold("no_energy_price" if "kwh" not in part else "wording_not_understood")
            week.append({**energy(euros(one[1]))["rules"][0], "days": days, "ocpiDurationBands": stay(one[2], hold)})
        return {**energy(.5), "rules": week}
    text = re.sub(r"^• ?", "", text)
    if m := re.fullmatch(rf"part fixe ?: ?{AMOUNT} ?• ?\+ ?{AMOUNT}/kwh", text):
        text = f"{m[1]}€/charge + {m[2]}€/kwh"
    if re.match(STEP + " .*puis ", text) and "/kwh" not in text and "charge" not in text:
        # The time is all that is paid, and dearer for a long stay: the time plugged in. A lone "2€/h" does not say which time.
        whole = {k: v for k, v in energy(.5)["rules"][0].items() if k != "pricePerKwh"}
        return {**energy(.5), "rules": [{**whole, "ocpiDurationBands": stay(text, hold)}]}
    first = re.match(rf"(?:{AMOUNT} ?(?:/ ?(?:charge|session)|la charge) ?\+ ?)?{AMOUNT} ?(?:/ ?kwh|par kwh)", text)
    if not first:
        hold("no_energy_price" if "kwh" not in text else "wording_not_understood")
    fee = re.sub(r"^(?:• ?|puis )(?:\+ ?)?", "+ ", text[first.end():].strip(" ."))
    flat = {"sessionFeeEur": money(euros(first[1]))} if first[1] and euros(first[1]) else {}
    pricing = energy(euros(first[2]), **flat, **rounding)
    if not fee:
        return pricing
    if m := re.fullmatch(rf"(?:\+ ?)?{CLOCKS}(?:(?:supplément de )?0€/h pendant (\d+)h puis {AMOUNT}/h|majoration {AMOUNT}/h après (\d+)h de charge)", fee):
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
    if m := re.fullmatch(rf"\+ ?(?:0€/min sur (\d+) min, puis )?{AMOUNT}/min{SLOT}{IDLE}", fee):
        return parked(pricing, int(m[1] or 0), money(euros(m[2])))
    if m := re.fullmatch(rf"\+ ?(?:0€/min sur (\d+) min, puis )?{AMOUNT}/(\d+) ?mins?{SLOT}(?:{IDLE}| si branchement sans charge)(?:\. facturation max ?: ?{AMOUNT})?", fee):
        parked(pricing, int(m[1] or 0), .1)
        del pricing["postChargeFee"]["eurPerMinute"]
        pricing["postChargeFee"].update(blockMinutes=int(m[3]), blockEur=money(euros(m[2]), 10), rounding="started_block")
        if m[4]:
            pricing["maximumTotalEur"] = money(euros(m[4]), 200)
        return pricing
    if m := re.fullmatch(r"et en semaine ?: ?(.+?) samedi et dimanche ?: ?(.+)", fee):
        # Hours of the stay priced one by one, not the same at the weekend.
        whole = pricing["rules"][0]
        whole.pop("energyRounding", None)  # The engine does not round the started kWh beside prices of the stay: less than one kWh apart.
        pricing["rules"] = [{**whole, "days": days, "ocpiDurationBands": stay(text, hold)} for days, text in (([1, 2, 3, 4, 5], m[1]), ([6, 0], m[2]))]
        return pricing
    if re.fullmatch(rf"\+ ?{AMOUNT}/min(?: pendant (\d+)h puis {AMOUNT}/min)?", fee) and not flat:
        rule = pricing["rules"][0]
        rule.pop("energyRounding", None)
        rule["ocpiDurationBands"] = stay(fee.strip("+ "), hold)
        return pricing
    hold("wording_not_understood")


def day_and_night(m, rounding, tools):
    """The night has a flat price with some kWh inside. A charge across 08:00 or 20:00 is left without a total: the minimum of the
    night rule keeps the engine from cutting it in two, as nothing says which kWh the flat price would then cover."""
    hold, energy, after, parked, money = tools
    if m[4]:
        rounding = {"energyRounding": "started_kwh"}
    flat, over, rate = (m[5], m[6] or m[9], m[7] or m[8]) if m[5] else (m[12], m[10], m[11])
    flat, over, rate = money(euros(flat), 10), int(over), euros(rate)
    pricing = energy(euros(m[1]), **rounding)
    [day] = pricing["rules"]
    day.update(scope="timeWindow", start="08:00", end="20:00")
    night = {**energy(rate, **rounding)["rules"][0], "scope": "timeWindow", "start": "20:00", "end": "08:00", "minimumSessionEur": flat}
    rest = round(flat - over * rate, 6)
    if rest:
        inside = {**night, "pricePerKwh": 0, "sessionFeeEur": flat, "maxEnergyKwh": over}
        pricing["rules"].append(inside)
        night["minEnergyKwh"] = over + 1e-6
    if rest >= 0:  # Less than nothing cannot be written: past the kWh inside, no total.
        pricing["rules"].append({**night, **({"sessionFeeEur": rest} if rest else {})})
    if m[2]:
        parked(pricing, 0, round(money(euros(m[2])) / (60 if m[3] == "h" else 1), 6), ("20:00", "08:00"))
    return pricing


def stay(text, hold):
    """The time plugged in, charging or not."""
    return [[kind, *band] for band in tiers(text, hold) for kind in ("TIME", "PARKING_TIME")]


def tiers(text, hold):
    """"0€/h pendant 3h, puis 1€/h pendant 1h, puis 3€/h": [from, until, euros per minute] in seconds, free hours left out."""
    text = re.sub(r" jusqu'à la fin du créneau$", "", text.strip(" .,"))
    out, at = [], 0
    for part in (parts := re.split(r",? ?puis ", text.strip(" .,;"))):
        m = re.fullmatch(STEP + r"(?: (?:pendant|sur) (?:(\d+)h(\d+)?|(\d+) ?min))?", part.strip(" ,"))
        lasts = int(m[3] or 0) * 3600 + int(m[4] or m[5] or 0) * 60 if m else 0
        if not m or bool(lasts) == (part is parts[-1]) or euros(m[1]) and not m[2]:
            hold("wording_not_understood")
        until = at + lasts if lasts else None
        rate = round(euros(m[1]) / (1 if m[2] == "min" else 60), 6)
        if rate > .5:
            hold("wording_not_understood")
        if rate:
            out.append([at, until, rate])
        at = until
    return out


def fits(text, power):
    m = POWER.match(clean(text))
    if not m:
        return None, text
    low = float(m[1])
    return (power >= low - 1 if m[3] else any(abs(power - float(p)) <= 1.2 for p in (m[1], m[2]) if p)), clean(text)[m.end():]


def pairings(places, chargers, wording, Held):
    """Price of each power, at the stations where the map prices the chargers one by one.

    The map names a charger by a number the register does not know, so a price is given to a power only when it is proven: by a
    different count of chargers at the station, or by the other stations of the same network with the same price per kWh.
    `chargers`: {place: {charger: its powers}}. Returns {place: {powers: price}}.
    """
    rate = lambda price: tuple(r.get("pricePerKwh") for r in price["rules"])
    votes, open_ones, known = defaultdict(set), {}, {}
    for place in places:
        powers = defaultdict(int)
        for kinds in chargers.get(place["id"], {}).values():
            powers[frozenset(kinds)] += 1
        try:
            if len(powers) == 1 and len(place["texts"]) == 1:
                votes[place["family"], rate(wording(place["texts"][0])), *powers].add(place["id"])
            if not place.get("chargers") or place["texts"]:
                continue
            prices, named = {}, {}
            for names, texts in place["chargers"]:
                read = {repr(p): p for p in map(wording, texts)}
                if len(read) != 1:
                    raise Held("several_prices_at_the_charger")
                prices.update(read)
                # Two kinds of pass name the same chargers: counted once, and never with two prices.
                if any(named.setdefault(n, *read) not in read for n in names):
                    raise Held("several_prices_at_the_charger")
        except Held:
            continue
        counts = Counter(named.values())
        if len(prices) == 1:
            known[place["id"]] = dict.fromkeys(powers, *prices.values())
        elif len(prices) == len(powers) <= 4:
            ways = [list(zip(powers, order)) for order in itertools.permutations(prices)]
            fits = [w for w in ways if all(powers[k] == counts[p] for k, p in w)]
            open_ones[place["id"]] = place["family"], prices, ways, fits
            if len(fits) == 1:
                for k, p in fits[0]:
                    votes[place["family"], rate(prices[p]), k].add(place["id"])
    for ident, (family, prices, ways, fits) in open_ones.items():
        proven = lambda way: sum(len(votes[family, rate(prices[p]), k] - {ident}) >= 3 for k, p in way)
        way = fits[0] if len(fits) == 1 else max(ways, key=proven)
        others = max(proven(w) for w in ways if w is not way)
        # A count that settles it holds unless the other stations say otherwise; without one, the whole station must be known from them.
        if others <= proven(way) if len(fits) == 1 else not others and (proven(way) == len(way) or way in fits and proven(way)):
            known[ident] = {k: prices[p] for k, p in way}
    return known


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

        def place_of(code, rows):
            family, digits = code_of.fullmatch(code).groups()
            # Same family and station number as the code, same place, and the same name unless it stands on the very spot.
            near = [(p, min(metres(p["lat"], p["lon"], r[3], r[4]) for r in rows)) for p in places[family] if digits.startswith(p["number"]) and digits != p["number"]]
            near = [(p, gap) for p, gap in near if gap <= 150]
            named = [p for p, _ in near if any(plain(p["name"]) == plain(r[1]) for r in rows)] or [p for p, gap in near if gap <= 30]
            longest = max((len(p["number"]) for p in named), default=0)
            return [p for p in named if len(p["number"]) == longest], digits[longest:-1]

        points, chargers = [], defaultdict(lambda: defaultdict(set))
        for code, point, rows in out.register.scope(lambda r, c: bool(code_of.fullmatch(c))):
            named, charger = place_of(code, rows)
            points.append((code, point, named, charger))
            for p in named:
                chargers[p["id"]][charger].update(point["powers"])
        one_by_one = pairings(doc["places"], chargers, lambda text: wording(text, tools), Held)
        for code, point, named, charger in points:
            if code in out.register.elsewhere:
                out.held["already_priced_by_the_operator"] += 1
                continue
            try:
                if len({tuple(p["texts"]) for p in named}) != 1:
                    hold("station_not_found_on_the_map" if not named else "several_places_of_the_map")
                if not named[0]["texts"] and named[0].get("chargers"):
                    if len(named) != 1 or named[0]["id"] not in one_by_one:
                        hold("chargers_priced_one_by_one_not_told_apart")
                    out.exact(code, one_by_one[named[0]["id"]][frozenset(chargers[named[0]["id"]][charger])], doc["generatedAt"])
                    continue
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
