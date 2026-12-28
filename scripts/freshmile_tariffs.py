"""Tariffs of the Freshmile platform (E.Leclerc, Freshmile, several energy syndicates), as their public application words them.

The whole sentence must be understood, word for word. Anything else (two prices in the day, billing by quarter of an hour,
a second fee that may replace or add to the first one, free charging) is held.
"""
import json, re, unicodedata

AMOUNT = r"(\d+(?:[.,]\d+)?) ?€"
MORE = r"(?: supplémentaires?| de plus)?"
LONG = r"(une heure|\d+ ?(?:heures?|h)(?: ?\d+)?|\d+ ?(?:minutes?|min))"
CLOCK = r"(\d{1,2}) ?h ?(\d\d)?"
RATE = AMOUNT + MORE + r" par (minute|heure)" + MORE + r"(?: de branchement)?(?:,? facturée?s? à la minute)?" + MORE
ENDED = r"(?:une fois la charge terminée|(?:après|dès) la fin de la charge|une fois le véhicule rechargé)"
IDLE = r"(?: de branchement)? sans consommation(?: d'énergie)?"
WINDOW = rf"(?:(?:de|entre) {CLOCK} (?:à|et) {CLOCK}(?: et)? ?[:,]? ?)?"
JOIN = r"(?:[ ,.:+]|\bet\b|\bpuis\b)*"
FIXED = rf"(?:(?:{AMOUNT} à la connexion|forfait de {AMOUNT} par session){JOIN})?"
PER_KWH = AMOUNT + r" par kwh(?: entamé| délivré)?"
CONTINUES = re.compile(r"(?:la|le) (?:tarification|facturation) continue tant que? le véhicule (?:reste|est) branché ?\.?")
INTRO = re.compile(r"^(?:le prix|la tarification) dépend [a-zéèêàç' ,.]*?(?=forfait\b|de \d|entre \d|\d|$)")


def euros(text):
    return float(text.replace(",", "."))


def minutes(text):
    if text == "une heure":
        return 60
    first, *rest = map(int, re.findall(r"\d+", text))
    return first if "min" in text else first * 60 + (rest[0] if rest else 0)


def clean(text):
    text = unicodedata.normalize("NFC", re.sub(r"<[^>]*>", " ", text or "")).replace("’", "'").lower()
    return re.sub(r"\s+", " ", text.replace("energie", "énergie")).strip()


def whole(pattern, text):
    return re.fullmatch(JOIN + pattern + JOIN, text)


def tariff(description, tools):
    """The pricing of one description; tools are the shared builders of fr_latest_direct_sources."""
    text = clean(description)
    if text.startswith("gratuit"):
        tools.hold("announced_free")
    lasting = bool(CONTINUES.search(text))
    intro = INTRO.match(text)
    if not intro:
        tools.hold("wording_not_settled")
    body = CONTINUES.sub(" ", text[intro.end():]).strip()
    per_minute = lambda amount, unit: round(euros(amount) / (60 if unit == "heure" else 1), 6)
    # Time alone: every minute connected.
    if found := whole(RATE, body):
        if not lasting:
            tools.hold("wording_not_settled")
        return {"type": "rules", "timeZone": "Europe/Paris", "rules": [{**tools.DAY, "pricePerKwh": 0, "pricePerMinute": tools.money(per_minute(found[1], found[2]))}]}
    start = re.match(JOIN + FIXED + PER_KWH, body)
    if not start:
        tools.hold("wording_not_settled")
    fixed = start[1] or start[2]
    pricing = tools.energy(euros(start[3]), energyRounding="started_kwh", **({"sessionFeeEur": tools.money(euros(fixed))} if fixed and euros(fixed) else {}))
    rule, rest = pricing["rules"][0], body[start.end():]
    if "entamé" not in start[0]:
        del rule["energyRounding"]
    first = re.match(JOIN + RATE + r"(?! ?(?:après|sans|une fois|dès|pendant|de |supplémentaire|entamé|facturé|[a-z]))(?![a-z])", rest)
    if first:
        # Charging time only when the text says so; else as long as the car stays plugged in.
        charging = "temps de charge" in intro[0] and not lasting
        if not charging and not lasting:
            tools.hold("wording_not_settled")
        rule["chargingTimePerMinuteEur" if charging else "pricePerMinute"] = tools.money(per_minute(first[1], first[2]))
        rest = rest[first.end():]
    if whole("", rest):
        return pricing
    later = r"(?:après|à partir de|au-delà de) "
    for pattern, order in ((WINDOW + later + LONG + r"(?: de branchement)? ?[:,]? ?" + RATE, (5, 6, 7)), (WINDOW + RATE + " " + later + LONG + r"(?: de branchement)?", (7, 5, 6))):
        if found := whole(pattern, rest):
            wait, amount, unit = (found[i] for i in order)
            if not lasting or first and "supplémentaire" not in found[0]:
                tools.hold("wording_not_settled" if not lasting else "second_fee_may_replace_the_first")
            return tools.after(pricing, minutes(wait), per_minute(amount, unit), clock(found))
    if found := whole(later + LONG + r"(?: de branchement)? ?[:,]? ?" + RATE + IDLE, rest):
        if first:
            tools.hold("second_fee_may_replace_the_first")
        rule.update(afterMinutesRate=tools.money(per_minute(found[2], found[3])), afterMinutesThreshold=minutes(found[1]), afterMinutesComponent="PARKING_TIME")
        return pricing
    for pattern in (WINDOW + ENDED + r" ?[:,]? ?" + RATE, WINDOW + RATE + " " + ENDED, WINDOW + RATE + IDLE):
        if found := whole(pattern, rest):
            if first and "supplémentaire" not in found[0]:
                tools.hold("second_fee_may_replace_the_first")
            window = clock(found)
            return tools.parked(pricing, 0, per_minute(found[5], found[6]), (window[1], window[0]) if window else None)
    tools.hold("wording_not_settled")


def clock(found):
    if found[1] is None:
        return None
    start, end = (f"{int(found[i]):02d}:{found[i + 1] or '00'}" for i in (1, 3))
    return start, "24:00" if end == "00:00" else end


def freshmile(files, out, tools, mine):
    doc = tools.load(files["freshmile-stations-france.json.gz"])
    if doc["dataset"] != "freshmile-stations-france" or doc["country"] != "FR" or doc["scope"] != {"directOperatorOnly": True, "account": False}:
        raise ValueError("Freshmile source contract changed")
    read = {}
    for number, row in doc["tariffs"].items():
        try:
            if row["currency"] != "EUR" or row["is_hidden"] or row["is_preferential"]:
                tools.hold("not_a_public_tariff")
            if row["is_free"]:
                tools.hold("announced_free")
            read[number] = json.dumps(tariff(row["description"], tools), sort_keys=True)
        except tools.Held as reason:
            read[number] = reason
        except ValueError:
            read[number] = tools.Held("amount_out_of_range")
    for station in doc["stations"]:
        for point in station["points"]:
            if not mine(point["evseId"]):
                continue
            if point["evseId"] in out.register.elsewhere:
                out.held["already_priced_from_the_operator_page"] += 1
                continue
            tariffs = {read.get(c["tariff"], "none") if c["tariff"] else "none" for c in point["connectors"]}
            held = sorted(str(t) for t in tariffs if isinstance(t, tools.Held))  # same count at each reading
            if held or not tariffs or "none" in tariffs:
                out.held[held[0] if held else "no_tariff"] += 1
            elif len(tariffs) > 1:
                out.held["connectors_priced_differently"] += 1
            else:
                out.exact(point["evseId"], json.loads(tariffs.pop()), doc["generatedAt"])
