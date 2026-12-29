"""Operators abroad with one published price grid, written on the exact points of the served national registers.

Same cards and same wording as the French public networks. A point that already has the operator's own price in
the register or in another served file is left alone; what the page or the register does not settle is held and counted.
"""
import datetime, hashlib, json, re
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo
from fr_latest_direct_sources import Held, hold, key as code_of, plain
from french_public_networks import monthly, pricing

REGISTRY = "runtime/data/v9/source-registry.json"
DATA = "runtime/data/v9/"
# country: (served offers, register, time zone, name in the public footer)
COUNTRIES = {"NL": (DATA + "netherlands-official-offers.json", "snapshot-inputs/NL/runtime/all.json.gz", "Europe/Amsterdam", "Pays-Bas"),
             "BE": (DATA + "belgium-official-offers.json", "snapshot-inputs/BE/", "Europe/Brussels", "Belgique"),
             "IT": (DATA + "italy-official-offers.json", DATA + "italy-static/all.json.gz", "Europe/Rome", "Italie"),
             "ES": (DATA + "spain-official-offers.json", DATA + "spain-static/all.json.gz", "Europe/Madrid", "Espagne"),
             "LU": (DATA + "luxembourg-official-offers.json", DATA + "luxembourg-static/all.json.gz", "Europe/Luxembourg", "Luxembourg"),
             "PT": (DATA + "portugal-official-offers.json", DATA + "portugal-static/all.json.gz", "Europe/Lisbon", "Portugal")}
ROW = lambda country: f"{country.lower()}-official-tariff-cards"
MINE = "official-card-"
# Registers that keep a price of the operator: card name -> (country, name beside the price, page).
REGISTERS = {"register_be": ("BE", "Registre national belge", "https://transportdata.be/"), "register_pt": ("PT", "Registre national du Portugal", "https://www.mobie.pt/")}
PRICES_PT = DATA + "portugal-static/register-prices.json.gz"

# Municipalities of South Holland where the page takes one cent off, by the towns the register writes.
LOWER = {"Westland": "S GRAVENZANDE|DE LIER|HONSELERSDIJK|KWINTSHEUL|MAASDIJK|MONSTER|NAALDWIJK|POELDIJK|TER HEIJDE|WATERINGEN|HEENWEG", "Wassenaar": "WASSENAAR", "Maassluis": "MAASSLUIS",
         "Lansingerland": "BERGSCHENHOEK|BERKEL EN RODENRIJS|BLEISWIJK", "Midden-Delfland": "DEN HOORN|MAASLAND|SCHIPLUIDEN", "Albrandswaard": "RHOON|POORTUGAAL"}
TOWN = {name: place for place, names in LOWER.items() for name in names.split("|")}
# Towns read one by one: another municipality of the same province, without that reduction.
USUAL = set("""LEIDSCHENDAM|VOORBURG|VOORSCHOTEN|HOOGMADE|OUDE WETERING|RIJPWETERING|ROELOFARENDSVEEN|LEIMUIDEN|RIJNSATERWOUDE|WOUBRUGGE|DELFGAUW|DELFT|NOOTDORP|PIJNACKER|GOUDA|CAPELLE AAN DEN IJSSEL
KRIMPEN AAN DEN IJSSEL|SCHIEDAM|VLAARDINGEN|ABBENBROEK|BRIELLE|GEERVLIET|HEENVLIET|HEKELINGEN|HELLEVOETSLUIS|OOSTVOORNE|OUDENHOORN|ROCKANJE|SPIJKENISSE|ZUIDLAND|ZWARTEWAAL""".replace("\n", "|").split("|"))
ROTTERDAM = {"ROTTERDAM", "HOOGVLIET ROTTERDAM", "HOEK VAN HOLLAND", "PERNIS", "ROZENBURG"}


def dutch_zone(point, zones):
    found = re.search(r"\b(\d{4}) ?[A-Za-z]{2},+ ?([^,]+)$", point["address"])
    if not found:
        hold("town_not_settled")
    code, town = int(found[1]), plain(found[2])
    if town in ROTTERDAM and 3000 <= code <= 3199:
        return "Rotterdam"
    if town == "AMSTERDAM" and 1000 <= code <= 1109:
        return "Amsterdam"
    if town in ("DEN HAAG", "S GRAVENHAGE"):
        return "Den Haag"
    if 8400 <= code <= 9299:
        return "Friesland"
    if town in TOWN and 2160 <= code <= 3399:
        return f"Zuidwest: {TOWN[town]}"
    return "Zuidwest" if town in USUAL and 2160 <= code <= 3399 else hold("area_without_published_tariff")


def interparking_zone(point, zones):
    where = plain(f"{point['name']} {point['address']}")
    return "Brussels Airport" if re.search(r"\b1930\b|ZAVENTEM|BRUSSELS AIRPORT", where) else "Oudean" if re.search("OUDEAN|OUDAEN", where) else "all"


# When the minute fee of the Belgian register runs, by the operator's own page where it says so. "after": only once the
# car is charged or the station is full, so the price is given without it; "always": the whole time connected, however low.
# The register says the rest: a price written twice is that of the minutes while charging and of the minutes parked, as the
# pages of Allego and TotalEnergies confirm. Written once, it does not say which ones: shown apart, from its first minute.
MINUTES = {"Interparking": "always", "Blink Charging": "after", "Electra": "after", "IONITY": "sixty", "MobilityPlus": "low", "Allego": "allego"}


def minute_fee(operator, minutes):
    """Terms for the paid minutes of the register: [(euros, first minute, last minute or None)], one per printed price."""
    if len({m for m in minutes}) > 1:
        hold("several_prices_without_their_hours")
    (rate, start, end), when, twice = minutes[0], MINUTES.get(operator), len(minutes) % 2 == 0
    late = {"afterMinutes": start, "eurPerMinute": rate, **({"untilMinutes": end} if end else {})}
    if when == "always" or when == "low" and not twice and not start and rate <= .04:  # "Bezettingskost ... voor de duur van de laadsessie".
        return {"perMinute": rate}
    if when == "after":
        return {"afterUnknown": True}
    if when == "sixty" and rate in (.1, .0999):  # IONITY: after 60 minutes, for a charge started between 6:00 and 22:00, 50.02 € at most.
        return {"late": [{"afterMinutes": 60, "eurPerMinute": .1, "maximumEur": 50.02}], "startedBetween": ["06:00", "22:00"]}
    if when == "sixty":
        hold("minute_fee_without_its_rule")
    if when == "allego" and (rate, start, twice) == (.25, 45, False):  # Fast chargers: only the minutes without charging.
        return {"late": [{**late, "phase": "idle"}]}
    if when == "allego" and rate == .05 and start in (300, 360):  # Normal chargers: "also when you are still charging", never by night.
        return {"late": [{**late, "untilMinutes": end or start + 1440, "from": "07:00", "to": "23:00"}]}
    if twice and not end:
        return {"late": [late]} if start else {"perMinute": rate}
    return {"minuteUnknown": {"afterMinutes": start, "eurPerMinute": rate}}


def cents(value):
    """The register keeps four decimals before tax: 0.4959 is the 0.60 of the operator's page."""
    gross = value * 1.21
    return round(gross, 2) if abs(gross - round(gross, 2)) <= .0002 else round(gross, 4)


def register_terms(point):
    """What the Belgian register says of one point, in the words of the cards; None when it says nothing."""
    prices = point.get("prices") or []
    if not prices:
        return None
    if len({p.get("rateId") for p in prices}) != 1 or any(p.get("ratePolicy") != "adHoc" or p.get("currency") != "EUR" or p.get("taxIncluded") is not False or p.get("taxRate") not in (21, .21)
                                                          or not isinstance(p.get("value"), (int, float)) or p["value"] < 0 for p in prices):
        hold("register_price_not_understood")
    seen = {kind: {cents(p["value"]) for p in prices if p["priceType"] == kind} for kind in ("pricePerKWh", "flatRate", "pricePerMinute")}
    # The same price said again from some minute on changes nothing; one that only starts later leaves the beginning open.
    if any(all(p.get("fromMinute") for p in prices if p["priceType"] == kind) for kind in ("pricePerKWh", "flatRate") if seen[kind]):
        hold("several_prices_without_their_hours")
    if {p["priceType"] for p in prices} - set(seen):
        hold("register_price_not_understood")
    energy, flat = seen["pricePerKWh"], seen["flatRate"]
    minutes = [(cents(p["value"]), p.get("fromMinute") or 0) for p in prices if p["priceType"] == "pricePerMinute"]
    ends = lambda start: min((at for rate, at in minutes if not rate and at > start), default=None)  # Free again.
    paid = [(rate, start, ends(start)) for rate, start in minutes if rate]
    if not energy - {0}:
        # Time alone: only when the register says it of every minute.
        only = minute_fee(point["operator"], paid) if paid and not flat - {0} else {}
        return only if set(only) == {"perMinute"} else hold("register_without_energy_price")
    if not .05 <= min(energy) <= 1.5:
        hold("register_price_out_of_range")
    if len({round(value, 2) for value in energy}) == 1:
        energy = {max(energy)}  # 0.4504 and 0.4507: one price, rounded twice.
    if len(energy) > 1 or len(flat) > 1:
        hold("several_prices_without_their_hours")
    terms = {"kwh": min(energy)}
    if flat - {0}:
        terms["sessionFee"] = min(flat)
    if paid:
        terms.update(minute_fee(point["operator"], paid))
    return terms


# The Portuguese register writes, before tax, either the whole price of a payment at the charger (one price per kWh) or, elsewhere,
# only the operator's share of a card payment (start, minutes, a low price per kWh), to which the energy and the network are added.
# A single price per kWh is read as the whole one for these operators only: their own pages (Enable Mobility, IONITY, Atlante,
# Continente) or two studies of 11 and 12/2026 (PlugNow, Eleport) print the same amounts with tax. "minutes": the fee per minute
# beside it is the one for staying after the charge. "only": prices before tax that the operator's page confirms; it prints another
# amount for the others. Powerdot: the amount of its normal chargers is not confirmed.
PORTUGAL = {"EDP": {}, "Galp": {}, "Prio": {}, "REMO": {}, "IONITY": {}, "Moeve": {}, "Mota-Engil Renewing": {}, "Helexia": {"minutes": True}, "DTE": {"minutes": True}, "Enable Mobility": {"minutes": True},
            "Powerdot": {"kind": "DC"}, "Atlante": {"kind": "DC", "only": (.57, .61)}, "Continente": {"kind": "DC", "only": (.37, .41)}}


def portuguese_terms(point, day):
    """What the Portuguese register says of one point, with tax, in the words of the cards; None when it says nothing."""
    rows = [(kind, fee) for kind, fee, start, end in point.get("prices") or [] if fee and (not start or start[:10] <= day) and (not end or end[:10] > day)]
    if not rows:
        return None
    seen = {kind: {fee for k, fee in rows if k == kind} for kind, _ in rows}
    energy, minutes = seen.pop("pricePerDeliveryUnit", set()), seen.pop("pricePerChargingTime", set())
    rule = PORTUGAL.get(point["operator"])
    if seen or len(energy) != 1 or min(energy) < .33 or minutes and not (rule or {}).get("minutes"):
        hold("share_of_the_operator_only")
    [net] = energy
    if rule is None:
        hold("whole_price_not_confirmed")
    if point["kind"] != rule.get("kind", point["kind"]) or net not in rule.get("only", (net,)):
        hold("other_amount_on_the_page_of_the_operator")
    if net > 1:
        hold("register_price_out_of_range")
    tax = 1.23 if point["at"][1] > -13 else 1.16 if point["at"][1] < -20 else 1.22  # Mainland, Azores, Madeira.
    return {"kwh": round(net * tax + 1e-9, 2), **({"afterUnknown": True} if minutes else {})}


def settled_by(said, terms):
    """The register and the page print the same two figures; only the page says that the minutes are those after charging."""
    unknown = said.get("minuteUnknown") or {}
    return set(said) == {"kwh", "minuteUnknown"} and set(terms) == {"kwh", "idle"} and (said["kwh"], unknown["eurPerMinute"]) == (terms["kwh"], terms["idle"]["eurPerMinute"])


def register_prices(evse):
    """The prices of one point, with the minute from which each applies: only the raw reading of the register keeps it."""
    prices = evse.get("prices") or []
    raw = [p for update in (evse.get("statusRaw") or {}).get("energyRateUpdate") or [] for p in update.get("energyPrice") or []]
    if [(p["priceType"], p.get("value")) for p in prices] != [(p["priceType"]["value"], p.get("value")) for p in raw]:
        return prices
    return [{**p, **({"fromMinute": r["timeBasedApplicability"]["fromMinute"]} if (r.get("timeBasedApplicability") or {}).get("fromMinute") else {})} for p, r in zip(prices, raw)]


def engine_terms(terms, zone):
    """The words of the pricing engine; a late fee may only concern the charges started within some hours."""
    if "startedBetween" not in terms:
        return pricing(terms, zone)
    begin, stop = terms["startedBetween"]
    whole = pricing({k: v for k, v in terms.items() if k != "startedBetween"}, zone)
    [late], [plain] = whole["rules"], pricing({"kwh": terms["kwh"]}, zone)["rules"]
    hours = lambda rule, start, end: {**rule, "scope": "timeWindow", "start": start, "end": end}
    return {**whole, "priceSelectionBasis": "session_start_local_time", "rules": [hours(plain, "00:00", begin), hours(late, begin, stop), hours(plain, stop, "24:00")]}


everywhere = lambda point, zones: "all"
operator = lambda *names: lambda p: plain(p["operator"]) in names
code = lambda prefix, *names: lambda p: re.match(prefix, code_of(p["evse"])) and plain(p["operator"]).startswith(names)
ALLEGO = {"direct": ("Allego direct", None), "app": ("Allego Smart (application)", None), "plus": ("Allego Plus", "allego-plus")}
# Street chargers of the Brussels concession; the register also lists chargers in stock at a depot.
brussels = lambda p: code("BETCB", "TOTALENERGIES")(p) and re.search(r", (1[01]\d\d|120\d|1210), ", p["address"]) and not plain(p["name"]).startswith("STOCK")
# Fast chargers of the city's concession.
antwerp = lambda p: p["kind"] == "DC" and plain(p["operator"]).startswith("TOTALENERGIES") and re.search(r", 2\d{3}, Antwerpen$", p["address"])
# The page of the operator's provider prices its partners' stations (Chargy OK) as its own, but says elsewhere that they
# cannot be paid without an account: that price is not shown there.
chargy = lambda point, zones: "Chargy OK" if plain(point["operator"]) == "CHARGY OK" else "all"
# card: (country, name, test on a point, zone, {who pays: (offer name, plan)}). "direct" stays silent where the operator's own price is known.
NETWORKS = {
    "totalenergies_nl": ("NL", "TotalEnergies", operator("TOTALENERGIES"), dutch_zone, {"direct": ("TotalEnergies direct", None)}),
    "interparking_be": ("BE", "Interparking", code("BEIPK", "INTERPARKING"), interparking_zone, {"direct": ("Interparking direct", None), "pcard": ("Interparking Pcard+ (gratuite)", None)}),
    "allego_be": ("BE", "Allego", code("BEALLEGO", "ALLEGO"), everywhere, ALLEGO),
    "chargebrussels_be": ("BE", "Charge.Brussels", brussels, everywhere, {"app": ("TotalEnergies (application ChargeEurope)", None)}),
    "antwerp_be": ("BE", "TotalEnergies", antwerp, everywhere, {"direct": ("TotalEnergies Antwerpen direct", None)}),
    "iplanet_it": ("IT", "IPlanet", code("ITIPE", "IPLANET"), everywhere, {"direct": ("IPlanet (carte bancaire)", None), "app": ("IPlanet (application)", None)}),
    "fastway_it": ("IT", "FastWay", code("ITFWY", "FASTWAY"), everywhere, {"direct": ("FastWay direct", None)}),
    "acciona_es": ("ES", "ACCIONA Recarga", code("ESARE", "ACCIONA"), everywhere, {"direct": ("ACCIONA Recarga", None)}),
    "electrip_it": ("IT", "Electrip", code("ITELE", "ELECTRIP"), everywhere, {"direct": ("Electrip direct", None), "app": ("Electrip (inscription gratuite)", None)}),
    "allego_it": ("IT", "Allego", code("ITALL", "ALLEGO"), everywhere, ALLEGO),
    "chargy_lu": ("LU", "Chargy", operator("CHARGY", "CHARGY OK", "SUPERCHARGY"), chargy, {"direct": ("Chargy direct", None), "app": ("enodrive (application)", None)}),
    "lidl_lu": ("LU", "Lidl", operator("LIDL"), everywhere, {"direct": ("Lidl direct", None), "app": ("Lidl Plus (application)", None)}),
    "q8_lu": ("LU", "Q8 electric", operator("Q8 ELECTRIC"), everywhere, {"direct": ("Q8 electric direct", None)}),
    "aral_lu": ("LU", "Aral pulse", operator("ARAL PULSE"), everywhere, {"app": ("Aral pulse (application)", None)}),
    # Free application of the operator; the price paid at the charger comes from the register.
    "continente_pt": ("PT", "Continente", operator("CONTINENTE"), everywhere, {"app": ("Continente Plug&Charge (application)", None)}),
    "atlante_pt": ("PT", "Atlante", operator("ATLANTE"), everywhere, {"app": ("myAtlante (application)", None)}),
    "eranovum_es": ("ES", "Eranovum", code("ESER[A24CL]", "ERANOVUM"), everywhere, {"app": ("Eranovum (application)", None)}),  # One code per regional company.
}
CARDS = {path: {k: n[1] for k, n in NETWORKS.items() if n[0] == country} for country, (path, *_) in COUNTRIES.items()}


def points(country, load):
    """Every public point: its codes, plug, operator and place, and whether the register itself prices it."""
    _, source, *_ = COUNTRIES[country]
    if country == "BE":
        for page in load(source + "manifest.json")["pages"]:
            for place in load(source + "pages/" + page["canonicalPath"].rsplit("/", 1)[-1])["locations"]:
                where = f"{' '.join(place.get('addressLines') or [])}, {place.get('postcode')}, {place.get('city')}"
                for site in place["stations"]:
                    for evse in site["evses"]:
                        power = max((c.get("maxPowerW") or 0 for c in evse["connectors"]), default=0) or max(evse.get("availableChargingPowerW") or [0])
                        yield {"station": f"BE:national:{place['id']}", "evse": evse["id"], "kind": str(evse.get("currentType") or "").upper(), "kw": power / 1000, "operator": site.get("operator") or place["operator"],
                               "name": place.get("brand") or "", "address": where, "prices": register_prices(evse), "priced": len(evse.get("prices") or []) == 1 and evse["prices"][0]["priceType"] == "pricePerKWh"}
        return
    said = load(PRICES_PT) if country == "PT" else {}
    for row in load(source):
        for plug in row[8]:
            for evse in plug[6] if country == "IT" and plug[6] else [plug[0]]:
                yield {"station": f"{country}:national:{row[0]}", "evse": evse, "kind": plug[2], "kw": plug[3], "operator": row[5], "name": row[1], "address": row[2], "priced": bool(plug[5]),
                       **({"prices": said.get(evse), "at": row[3:5]} if country == "PT" else {})}


def in_force(key, tariff, day):
    """The grid of that day: a page can announce the next one."""
    tariff = tariff["next"] if tariff.get("next") and tariff["next"]["from"] <= day else tariff
    if key == "chargy_lu":
        without = [{**t, "prices": {who: p for who, p in t["prices"].items() if who != "direct"}} for t in tariff["zones"]["all"]]
        tariff = {**tariff, "zones": {**tariff["zones"], "Chargy OK": without}}
    return tariff


def build(country, cards, load, taken=frozenset(), day=None):
    """`day`: local date of the prices, today unless said. (served document, points priced by each card, held, one proof per price). `taken`: codes with a direct price in another file."""
    _, _, zone, _ = COUNTRIES[country]
    day = day or datetime.datetime.now(ZoneInfo(zone)).date().isoformat()
    mine = {k: {**cards[k], "tariff": in_force(k, cards[k]["tariff"], day)} for k, n in NETWORKS.items() if n[0] == country and k in cards}
    register = next((k for k, r in REGISTERS.items() if r[0] == country), None)
    prices, done, held, words, proofs = defaultdict(dict), defaultdict(set), Counter(), {}, []
    for point in points(country, load) if mine else ():
        elsewhere = point["priced"] or code_of(point["evse"]) in taken  # Another file already shows the operator's price.
        at, own = (point["station"], point["evse"]), elsewhere
        name, said = point["operator"], None
        if register and not own:
            try:
                said = portuguese_terms(point, day) if country == "PT" else register_terms(point)
                page = mine.get("antwerp_be")
                if said and page and antwerp(point) and any(settled_by(said, t["prices"]["direct"]) for t in page["tariff"]["zones"]["all"]):
                    said = None
                if said:
                    own = True
                    beside = next((n[1] for k, n in NETWORKS.items() if k in mine and n[2](point)), None)
                    group = register, f"{name} direct" if country == "PT" else name, None, json.dumps(engine_terms(said, zone), sort_keys=True), beside
                    prices[group][at], words[group] = point, said
                    done[register].add(at)
            except Held as reason:
                own = True  # The operator says something here that we cannot read whole: its general page would contradict it.
                held[f"register {name}: {reason}"] += 1
        for key, card in mine.items():
            _, _, test, place, plans = NETWORKS[key]
            if not test(point):
                continue
            try:
                zones = card["tariff"]["zones"]
                fits = [t for t in zones[place(point, zones)] if t["kind"] == point["kind"] and t["over"] < point["kw"] <= t["upTo"]]
                if len(fits) != 1:
                    hold("power_outside_grid")
                for who, terms in fits[0]["prices"].items():
                    if who == "direct" and own or elsewhere and not plans[who][1]:
                        held[f"{key}: already_priced_by_the_operator"] += 1
                        continue
                    if said and said.get("kwh", 9) < terms.get("kwh", 0):
                        held[f"{key}: register_cheaper_than_the_card"] += 1
                        continue
                    group = key, *plans[who], json.dumps(engine_terms(terms, zone), sort_keys=True), NETWORKS[key][1] if register else None
                    prices[group][at], words[group] = point, terms
                    done[key].add(at)
            except Held as reason:
                held[f"{key}: {reason}"] += 1
    doc = {"schemaVersion": 1, "country": country, "directOffers": [], "subscriptionOffers": [], "emspOffers": []}
    for (key, name, plan, terms, beside), found in sorted(prices.items(), key=lambda x: json.dumps(x[0])):
        card = mine.get(key) or {"url": REGISTERS[register][2]}
        # One offer per current for the Dutch register, which has no code for a point: station and current.
        for kind in sorted({p["kind"] for p in found.values()}) if country == "NL" else [None]:
            digest = hashlib.sha256(json.dumps([key, name, terms, kind, *([beside] if beside else [])]).encode()).hexdigest()[:12]
            made = {"id": f"{MINE}{country.lower()}-{digest}", "provider": name, "currency": "EUR", "countries": [country], "priority": 128, "source": card["url"], "directOperatorOnly": True,
                    "pricing": json.loads(terms), "metadata": {"channel": "operator_direct_card", "card": key, "timeZone": zone, **({"source": f"{REGISTERS[register][1]} et site {beside}"} if beside else {}), **({"lastCheckedAt": card["fetchedAt"]} if "fetchedAt" in card else {})}}
            if kind:
                made.update(verifiedScope="exact_station", connectorKinds=[kind], stationIds=sorted({station for (station, _), p in found.items() if p["kind"] == kind}))
            else:
                made.update(verifiedScope="exact_evse", evseIds=sorted({evse for _, evse in found}))
            if plan:
                made.update(selectionId=plan, subscriptionId=plan, monthlyFeeEur=monthly(card["tariff"]["plans"][plan.split("-")[-1]]))
            part = "subscriptionOffers" if plan else "directOffers"
            doc[part].append(made)
            proofs.append({"card": key, "part": part, "offer": made, "terms": words[key, name, plan, terms, beside]})
    one_page(doc)
    return doc, {k: len(v) for k, v in done.items()}, dict(held), proofs


def one_page(doc):
    """The application shows several ways to pay at one point only when they come from one page; otherwise it cannot tell which price is right."""
    pages = defaultdict(set)
    for offer in doc["directOffers"]:
        for ident in offer.get("evseIds") or [f"{s} {k}" for s in offer["stationIds"] for k in offer["connectorKinds"]]:
            pages[ident].add(offer["metadata"].get("source") or offer["source"])
    if any(len(found) > 1 for found in pages.values()):
        raise ValueError("two direct prices from different pages at one point")


def add_routes(registry, countries):
    rows = [{"id": ROW(c), "label": f"{COUNTRIES[c][3]}: official network prices", "adapter": "direct-offer-json", "path": COUNTRIES[c][0].removeprefix("runtime/"), "countries": [c], "capabilities": ["tariff", "subscription"],
             "priority": {"tariff": 128}, "refresh": "daily", "active": True, "optional": True, "policy": "Price published by the operator for its whole network; exact points of the national register only."} for c in countries]
    return {**registry, "sources": [*(s for s in registry["sources"] if s.get("id") not in {r["id"] for r in rows}), *rows]}
