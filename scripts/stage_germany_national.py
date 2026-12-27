"""German charging points and ad hoc prices that operators publish under AFIR (national access point, via MobiData BW).

Each published location is linked to one station of the federal register: by a charging point already served, else by the
same operator at the same place, else by the same equipment at the same spot. A location the register does not have becomes
its own station. Prices go to exact charging points only. The aggregation drops time-of-day windows: when they decide the
price there is no price, when they decide only the late fee the energy price is served with that fee marked unknown.
A point without a price in the first feed takes it from the next one, last from the operator's own public page. A point
without any price that its operator reports out of order is hidden from the map until its state or its price changes.
"""
import argparse, gzip, hashlib, json, math, re, unicodedata
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
from stage_v9_collection import api, candidates, latest_candidates, download, verified_files, sha, utc
from stage_verified_uk_pcpr import encode, verified_file, row
from build_germany_runtime_tiles import canonical_bytes, tile_id
from stage_official_cards import newest as tariff_cards

POLICY = "germany_national_afir_v3"
SOURCE, ARTIFACT, WORKFLOW = "DE:national_ocpi", "german-national-ocpi-1", ".github/workflows/german-national-ocpi-daily.yml"
ALL, TILES = "snapshot-inputs/DE/all.json.gz", "snapshot-inputs/DE/tiles"
INDEX = TILES + "/manifest.json"
OFFERS, REGISTRY = "runtime/data/v9/germany-offers.json", "runtime/data/v9/source-registry.json"
RENEWALS, DATA, POINTER = "snapshot-inputs/source-renewals.json", "data-manifest.json", "current.json"
ROW = "germany-afir-direct"
ROUTE = {"id": ROW, "label": "Germany operator ad hoc tariffs (AFIR)", "adapter": "direct-offer-json", "path": OFFERS.removeprefix("runtime/"), "countries": ["DE"], "capabilities": ["tariff"],
         "priority": {"tariff": 128}, "refresh": "daily", "active": True, "optional": True,
         "policy": "Ad hoc price published by the operator under AFIR; exact EVSE only; a price that depends on an unpublished time window is left out."}
VAT, ATTEMPTS, CHUNK = 1.19, 3, 40
BOX = (47.2, 55.1, 5.8, 15.1)
# The operator's own feed first, aggregators last, when one charging point is published twice.
FEEDS = ["datex2_enbw", "datex2_ewe", "datex2_wirelane", "mobilithek_eround", "mobilithek_gridco", "mobilithek_qwello", "datex2_chargecloud", "datex2_smatrics", "datex2_eulektro", "datex2_midorion", "datex2_inergia", "datex2_taubert", "datex2_e_clearing_net", "datex2_ecomovement"]
PAGE = "operator_page"
# chargecloud leaves the tax basis empty: Stuttgart, TankE and eins energie print the same figures as consumer prices.
GROSS_WITHOUT_BASIS = {"datex2_chargecloud"}
PLATFORMS = {"ladenetz"}
LABELS = {"enbw": "EnBW", "de ewe": "EWE Go"}
# The feed's figure for these operators contradicts their own page: their price comes from that page (official tariff cards).
OWN_PAGE = {"aral": "aral_de"}
# Ad hoc price printed on the operator's page, for the points of its own identifiers that no feed prices.
# "station": the class of the charging station decides; "kind": AC or DC and power; "flat": one price everywhere.
OWN_IDS = {"DEEWE": ("ewego_adhoc_de", "flat", {"ewe"}), "DE2GO": ("ewego_adhoc_de", "flat", {"ewe"}), "DEEHT": ("ewego_adhoc_de", "flat", {"ewe"}), "DESAE": ("sachsenenergie_de", "flat", {"sachsenenergie"}),
           "DEPWA": ("pfalzwerke_de", "kind", {"pfalzwerke"}), "DENEW": ("newenergie_de", "kind", {"new"}), "DEALD": ("aldisued_de", "station", {"aldi"}),
           "DEALN": ("aldinord_de", "station", {"aldi"}), "DEEZE": ("eze_de", "flat", {"eze"}), "DE961": ("leipzig_de", "kind", {"leipzig"}), "NLLMS": ("entega_de", "kind", {"entega"}), "DEALL": ("allego_de", "kind", {"allego"})}
LATE_FEE_NOT_PRINTED = {"ewego_adhoc_de", "pfalzwerke_de", "aldisued_de", "aldinord_de", "leipzig_de", "allego_de", "contipark_de"}
POINTS = "qwello_de"  # One published price per exact charging point.
# One page and one price per car park; config/ links the car-park part of the charging point codes to its page.
PARKS, PARK_PAGES = "contipark_de", json.loads((Path(__file__).resolve().parents[1] / "config/contipark-parks.json").read_text())["pages"]
# The feed repeats these operators' blocking fee without its hours: they are printed on their own page.
FEE_HOURS = [({"berliner", "stadtwerke"}, "berlinerstadtwerke_de"), ({"bonn", "wasserversorgung"}, "swbbonn_de"), ({"n", "ergie"}, "nergie_de"), ({"regensburger", "wasserversorgung"}, "rewag_de")]
NO_LATE_FEE = {"ewego_adhoc_de": "ewego_late_de"}  # The page that prints that there is none.
CARDS = {POINTS, PARKS, *OWN_PAGE.values(), *(c for c, _, _ in OWN_IDS.values()), *(c for _, c in FEE_HOURS), *NO_LATE_FEE.values()}
# Last state published by the operator: the point cannot be used.
STOPPED = {"INOPERATIVE", "OUTOFORDER", "FAULTED"}
# chargecloud leaves the tax basis empty. Westfalen was never confirmed on a page of the operator, nor any figure too high
# for a consumer price before tax. MENNEKES prints its formula: consumer price = host's share / 0.88, exactly the feed's figure.
UNPROVEN_BASIS, PROVEN_GROSS, HIGH_WITHOUT_BASIS = {"westfalen"}, {"mennekes"}, .75
# Same company, two names: the brand of the feed and the notifier in the federal register.
ALIASES = {"aral": "bp", "shell": "shell", "ewe": "ewe", "tanke": "tanke"}
GENERIC = set("""gmbh ag co kg kgaa se ug mbh ohg eg ev gbr und und the von der die das des fur haftungsbeschrankt deutschland germany holding gruppe group
    stadtwerke stadtwerk energie energy energien elektromobilitat emobility mobility mobilitat e strom gas wasser netz netze service services dienstleistung dienstleistungen
    solutions solution charging charge charger ladepartner ladestation ladestationen laden park parken city stadt gemeinde kreis versorgung energieversorgung betriebs betrieb
    verwaltung gesellschaft infrastruktur infrastructure digital power technik systems system europa europe international bau immobilien autohaus hotel sales marketplace recharge pulse""".split())
key = lambda value: re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


class Unsupported(ValueError):
    pass


def words(value):
    text = unicodedata.normalize("NFKD", str(value or "").replace("ß", "ss"))
    return re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c)).lower())


def brand(*names):
    found = {w for name in names for w in words(name) if len(w) > 1 and w not in GENERIC}
    return found | {ALIASES[w] for w in found if w in ALIASES}


def metres(a, b, c, d):
    return math.hypot((a - c) * 111200, (b - d) * 111200 * math.cos(math.radians(a)))


def once(values, what):
    values = set(values)
    if len(values) > 1:
        raise Unsupported(what)
    return values.pop() if values else 0


def late_fee(times, feed):
    """[(from second, hourly price)] on connected time, or None when a lost time window decides."""
    if feed == "datex2_e_clearing_net" and any(t[0] for t in times):
        return None  # The start of the fee is not carried over by this feed.
    steps = Counter()
    for price, low, high in times:
        steps[low, price] += 1
        if high is not None and not any(t[1] in (high, high + 60) for t in times):
            steps[high, 0] += 1
    if any(price for _, price in steps) and len({n for (low, price), n in steps.items() if low or price}) > 1:
        return None  # As many repetitions as day windows: a step missing in one window ends there.
    byst = defaultdict(set)
    for low, price in steps:
        byst[low].add(price)
    if any(len(v) > 1 for v in byst.values()):
        return None
    windows = max((n for (low, price), n in steps.items() if price), default=0)
    if windows and any(n > windows for (low, price), n in steps.items() if not low):
        return None  # More windows without a fee than with one: free at some hours.
    out = []
    for low in sorted(byst):
        price = next(iter(byst[low]))
        if (out[-1][1] if out else 0) != price:
            out.append((low, price))
    return out


def pricing(tariff, feed):
    """Euros, VAT included, in a shape the served engine evaluates exactly."""
    if tariff.get("currency") != "EUR":
        raise Unsupported("currency")
    if tariff.get("min_price") or tariff.get("max_price"):
        raise Unsupported("minimum or maximum")
    found, bases, hours = defaultdict(list), set(), []
    for element in tariff["elements"]:
        rest = {k: v for k, v in (element.get("restrictions") or {}).items() if v not in (None, [], {})}
        low, high = rest.pop("min_duration", 0), rest.pop("max_duration", None)
        if rest.keys() <= {"start_time", "end_time"} and all(p.get("type") == "TIME" for p in element["price_components"]):
            hours += [(rest.get("start_time", "00:00"), rest.get("end_time", "24:00"), low, p["price"], high) for p in element["price_components"] if rest and p["price"]]
        elif rest:
            raise Unsupported("restriction " + sorted(rest)[0])
        for part in element["price_components"]:
            kind, price = part.get("type"), part["price"]
            bases.add({"YES": True, "NO": False}.get(tariff.get("tax_included"), part.get("tax_included")))
            if any(float(t["percentage"]) not in (19, .19) for t in part.get("taxes") or []):
                raise Unsupported("tax rate")
            if kind is None:
                if price:
                    raise Unsupported("component without type")
                continue
            if kind not in ("ENERGY", "FLAT", "TIME"):
                raise Unsupported("component " + kind)
            cap = part.get("price_cap")
            if kind == "TIME":
                # A capped fee stops when the cap is reached; two days of parking never reach a larger one.
                end = low + round(cap / price * 3600) if cap and price else None
                found[kind].append((price, low, end if end and end <= min(high or 172800, 172800) else high))
            elif cap and cap < 50:
                raise Unsupported("capped " + kind)
            elif low > 60 or high is not None:
                raise Unsupported(kind + " by duration")
            else:
                found[kind].append(price)
    if len(bases) != 1:
        raise Unsupported("tax basis")
    basis = bases.pop()
    if basis is None and feed not in GROSS_WITHOUT_BASIS:
        raise Unsupported("tax basis")
    net = basis is False
    kwh, flat = (once(found[k], k + " depends on the hour") for k in ("ENERGY", "FLAT"))
    if "start_hours" in tariff:
        spans = sorted((h["start"], h["end"], h["eurPerMinute"]) for h in tariff["start_hours"])
        if net or flat or found["TIME"] or not .1 <= kwh <= 1.5 or any(not 0 < rate <= 1 for _, _, rate in spans) or [a for a, _, _ in spans] != sorted(b for _, b, _ in spans):
            raise Unsupported("prices by the hour of plugging in")
        return {"type": "rules", "priceSelectionBasis": "session_start_local_time", "rules": [{"scope": "timeWindow", "start": a, "end": b, "pricePerKwh": kwh, "pricePerMinute": rate} for a, b, rate in spans]}
    kwh, flat = (round(v * VAT, 2) if net else round(v, 4) for v in (kwh, flat))
    if not kwh:
        raise Unsupported("no energy price")  # Never announce a free session from an empty tariff.
    if not .1 <= kwh <= 1.5 or not 0 <= flat <= 15:
        raise Unsupported("implausible price")
    minute = lambda hourly: round(hourly / 60 * VAT, 2) if net else round(hourly / 60, 4)
    steps = None if hours or tariff.get("late_fee_not_printed") else late_fee(found["TIME"], feed)
    rule = {"scope": "allDay", "pricePerKwh": kwh, **({"sessionFeeEur": flat} if flat else {})}
    if len(hours) == 1 and {t[0] for t in found["TIME"] if t[0]} == {hours[0][3]} and not any(c.get("price_cap") for e in tariff["elements"] for c in e["price_components"]):
        # One fee, at some hours of the day only.
        [(start, stop, low, price, high)] = hours
        clock = lambda t: int(t[:2]) * 60 + int(t[3:5])
        rate = minute(price)
        if rate > 1:
            raise Unsupported("implausible price")
        band = [clock(start), clock(stop) or 1440, low - 60 if low % 900 == 60 else low, round(rate * 60, 4), *([high] if high else [])]
        return {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": kwh, "afterMinutesRate": rate, "afterMinutesThreshold": band[2] / 60}], "verifiedTimeBands": [kwh, [band], flat]}
    if steps is None:
        return {"type": "rules", "rules": [rule], "postChargeFeeUnknown": True}
    # A threshold of a full minute plus one is the first paid minute.
    steps = [((low - 60 if low % 900 == 60 else low), minute(price)) for low, price in steps]
    if any(rate > 1 for _, rate in steps):
        raise Unsupported("implausible price")
    paid = [(low, rate, steps[i + 1][0] if i + 1 < len(steps) else None) for i, (low, rate) in enumerate(steps) if rate]
    if not paid:
        return {"type": "rules", "rules": [rule]}
    if len(paid) == 1 and paid[0][2] is None:
        low, rate, _ = paid[0]
        if "night_cap" in tariff:
            cap = tariff["night_cap"]
            rule.update(afterMinutesThreshold=low / 60, afterMinutesRate=rate, afterMinutesComponent="CONNECTED_TIME", afterMinutesCap=cap["eur"],
                        afterMinutesCapMode="night_window_local_per_night", afterMinutesCapStart=cap["from"], afterMinutesCapEnd=cap["to"])
            return {"type": "rules", "rules": [rule]}
        rule.update({"connectedTimeFreeMinutes": low / 60, "connectedTimePerMinuteAfterFreeEur": rate} if low else {"pricePerMinute": rate})
        return {"type": "rules", "rules": [rule]}
    bands = [[0, 1440, low, round(rate * 60, 4), *([] if end is None else [end])] for low, rate, end in paid]
    return {"type": "rules", "rules": [{"scope": "allDay", "pricePerKwh": kwh, "afterMinutesRate": bands[0][3] / 60, "afterMinutesThreshold": bands[0][2] / 60}], "verifiedTimeBands": [kwh, bands, flat]}


def connector(evse):
    """(kind, kW) of the strongest connector; a published figure below 1000 W is a kilowatt figure."""
    best = None
    for c in evse["connectors"]:
        kind = "DC" if c.get("type") == "DC" or re.search("COMBO|CHADEMO", c.get("standard") or "") else "AC"
        power = c.get("power") or 0
        kw = round(power / 1000 if power >= 1000 else power, 2)
        if 1 <= kw <= 1500 and (best is None or kw > best[1]):
            best = kind, kw
    return best


def label(place):
    name = place["operator"].get("name") or ""
    if " ".join(words(name)) in PLATFORMS or not words(name):
        name = place.get("owner") or name
    return LABELS.get(" ".join(words(name)), " ".join(str(name).split()))


def points(doc, now):
    """Charging point -> its feed, place, connector and ad hoc tariffs. The operator's own feed wins."""
    found = {}
    for uid in sorted(doc["feeds"], key=lambda u: FEEDS.index(u) if u in FEEDS else 99):
        feed = doc["feeds"][uid]
        chosen = defaultdict(set)
        for link in feed["links"]:
            begin, end = link.get("start_date_time"), link.get("end_date_time")
            if link.get("audience") == "AD_HOC_PAYMENT" and not (begin and utc(begin) > now) and not (end and utc(end) <= now):
                for evse in link["evses"]:
                    chosen[evse].add(link["tariff"])
        for place in feed["locations"]:
            lat, lon = place["coordinates"]
            if not (BOX[0] <= lat <= BOX[1] and BOX[2] <= lon <= BOX[3]) or "tesla" in words(label(place)):
                continue
            for evse in place["evses"]:
                ident, plug = key(evse["id"]), connector(evse)
                if len(ident) < 6 or plug is None:
                    continue
                if ident not in found:
                    found[ident] = {"id": evse["id"], "feed": uid, "place": place, "kind": plug[0], "kw": plug[1], "any": evse.get("anyKind", False), "state": evse.get("state"), "prices": []}
                tariffs = sorted(t for t in chosen[evse["id"]] if t in feed["tariffs"])
                if tariffs:
                    found[ident]["prices"].append((uid, tariffs))
    return found


def own_pages(doc, cards):
    """Replaces the feed's tariffs of an operator by its own page, dated change included; without the page, no price."""
    day = doc["retrievedAt"][:10]
    for feed in doc["feeds"].values():
        mine = {}
        for place in feed["locations"]:
            card = next((OWN_PAGE[w] for w in words(label(place)) if w in OWN_PAGE), None)
            for evse in place["evses"] if card else ():
                mine[evse["id"]] = (card, connector(evse))
        if not mine:
            continue
        feed["links"] = [{**l, "evses": [e for e in l["evses"] if e not in mine]} for l in feed["links"]]
        chosen = defaultdict(list)
        for evse, (name, plug) in mine.items():
            if name in cards and plug:
                chosen[name, "ac" if plug[0] == "AC" else "dcOver50" if plug[1] > 50 else "dcUpTo50"].append(evse)
        for (name, tier), evses in chosen.items():
            card = cards[name]["tariff"]
            prices = in_force(card, day)
            ident = f"{name}:{tier}"
            feed["tariffs"][ident] = {"currency": "EUR", "tax_included": "YES", "elements": [{"price_components": [{"type": "ENERGY", "price": prices[tier]}]}]}
            feed["links"].append({"tariff": ident, "audience": "AD_HOC_PAYMENT", "evses": sorted(evses)})
    return doc


def fee_hours(doc, cards):
    """Gives the blocking fee of a feed the hours its operator prints, when both state the same amount and the same start."""
    for uid, feed in doc["feeds"].items():
        mine = {}
        for place in feed["locations"]:
            name = set(words(label(place)))
            card = next((c for w, c in FEE_HOURS if w <= name and c in cards), None)
            for evse in place["evses"] if card else ():
                mine[evse["id"]] = (card, (connector(evse) or (None,))[0])
        moved = defaultdict(list)
        for link in feed["links"]:
            tariff = feed["tariffs"].get(link["tariff"])
            fees = {(t.get("restrictions") or {}).get("min_duration", 0): c["price"] for t in (tariff or {}).get("elements", []) for c in t["price_components"] if c.get("type") == "TIME" and c["price"]}
            if len(fees) != 1 or not any(e in mine for e in link["evses"]):
                continue
            try:
                if not pricing(tariff, uid).get("postChargeFeeUnknown"):
                    continue
            except Unsupported:
                continue
            [(low, price)] = fees.items()
            net = {"YES": False, "NO": True}.get(tariff.get("tax_included"), next(c.get("tax_included") for e in tariff["elements"] for c in e["price_components"]) is False)
            rest = []
            for evse in link["evses"]:
                card, kind = mine.get(evse, (None, None))
                row = next((r for r in cards[card]["tariff"]["late"] if kind in r["kinds"] and 0 <= low / 60 - r["afterMinutes"] <= 1 and abs(price / 60 * (VAT if net else 1) - r["eurPerMinute"]) < .0006), None) if card else None
                (moved[link["tariff"], link.get("start_date_time"), link.get("end_date_time"), row["from"], row["to"]] if row else rest).append(evse)
            link["evses"] = rest
        for (name, begin, end, start, stop), evses in moved.items():
            tariff, ident = feed["tariffs"][name], f"{name}:{start}-{stop}"
            times = [e for e in tariff["elements"] if any(c.get("type") == "TIME" and c["price"] for c in e["price_components"])][:1]
            other = [{**e, "price_components": kept} for e in tariff["elements"] if (kept := [c for c in e["price_components"] if c.get("type") != "TIME"])]
            fee = [{"price_components": [c for c in e["price_components"] if c.get("type") == "TIME"][:1], "restrictions": {**(e.get("restrictions") or {}), "start_time": start, "end_time": stop}} for e in times]
            feed["tariffs"][ident] = {**tariff, "elements": other + fee}
            feed["links"].append({"tariff": ident, "audience": "AD_HOC_PAYMENT", "evses": sorted(evses), **({"start_date_time": begin} if begin else {}), **({"end_date_time": end} if end else {})})
    return doc


def in_force(card, day):
    """The page's prices on that day: a printed change of price or a first day is respected."""
    if card.get("next") and card["next"]["from"] <= day:
        return card["next"]
    return card if card.get("from", "") <= day else {}


def tier_price(card, tier):
    """One tier of a page, or None when the page does not print it. A page by zones gives its price without account."""
    if "zones" in card:
        kind, low, high = {"ac": ("AC", 0, 22), "dcUpTo50": ("DC", 20, 50), "dcOver50": ("DC", 50, 400)}[tier]
        found = [t["prices"]["direct"] for t in card["zones"]["all"] if t["kind"] == kind and t["over"] <= low and t["upTo"] >= high]
        if not found:
            return None
        [terms] = found
        if set(terms) != {"kwh", "afterUnknown"}:
            raise ValueError(f"page tariff not understood: {terms}")
        return terms["kwh"]
    return card.get("flat", card.get("pricePerKwh")) if tier == "flat" else card.get(tier)


def page_tariff(card, name, tier):
    value = tier_price(card, tier)
    value = value if isinstance(value, dict) else {"pricePerKwh": value}
    if "startHours" in value:  # The hour of plugging in decides the price of every connected minute.
        return {"currency": "EUR", "tax_included": "YES", "elements": [{"price_components": [{"type": "ENERGY", "price": value["pricePerKwh"]}]}], "start_hours": value["startHours"]}
    elements = [{"price_components": [{"type": "ENERGY", "price": value["pricePerKwh"]}]}]
    if value.get("eurPerMinute"):
        elements.append({"price_components": [{"type": "TIME", "price": round(value["eurPerMinute"] * 60, 4)}], "restrictions": {"min_duration": value["afterMinutes"] * 60}})
    return {"currency": "EUR", "tax_included": "YES", "elements": elements, **({"late_fee_not_printed": True} if name in LATE_FEE_NOT_PRINTED and not card.get("noLateFee") else {})}


def point_tariff(terms):
    """A price per kWh and per connected minute, the minutes of one night under a ceiling."""
    fees = terms.get("late") or ([{"afterMinutes": 0, "eurPerMinute": terms["perMinute"]}] if "perMinute" in terms else [])
    if set(terms) - {"kwh", "perMinute", "late"} or len(fees) > 1 or any(f["afterMinutes"] or set(f) - {"afterMinutes", "eurPerMinute", "nightCap"} for f in fees):
        raise ValueError(f"point tariff not understood: {terms}")
    times = [{"price_components": [{"type": "TIME", "price": round(f["eurPerMinute"] * 60, 4)}]} for f in fees]
    return {"currency": "EUR", "tax_included": "YES", "elements": [{"price_components": [{"type": "ENERGY", "price": terms["kwh"]}]}, *times], **{"night_cap": f["nightCap"] for f in fees if "nightCap" in f}}


def page_feed(doc, sites, cards):
    """The operators' own pages as a last feed, for every point of their identifiers in the register or in a feed."""
    read = {key(e["id"]): connector(e) for f in doc["feeds"].values() for p in f["locations"] for e in p["evses"]}
    fresh = [{"id": p["original_id"], "address": {"postalCode": p.get("postal_code")}, "operator": label(p), "coordinates": dict(zip(("latitude", "longitude"), p["coordinates"])), "evseIds": [e["id"] for e in p["evses"]], "sourceStationIds": [0],
              "maxConnectionPowerKw": max((c[1] for c in map(connector, p["evses"]) if c), default=None)} for f in doc["feeds"].values() for p in f["locations"]]
    feed, chosen, seen = {"name": "Preisseiten der Betreiber", "offer": "", "licence": "public page", "updatedAt": doc["retrievedAt"], "locations": [], "tariffs": {}, "links": []}, defaultdict(list), set()
    cards = {name: {**card, "tariff": in_force(card["tariff"], doc["retrievedAt"][:10])} for name, card in cards.items()}
    points = {key(code): n for n, p in enumerate(cards[POINTS]["tariff"]["points"]) for code in p["evses"]} if POINTS in cards else {}
    parks = {p["page"]: p for p in cards[PARKS]["tariff"]["parks"]} if PARKS in cards else {}
    for site in (*sites, *fresh):
        power, evses = site.get("maxConnectionPowerKw"), []
        postcode = (site.get("address") or {}).get("postalCode")
        for evse in site.get("evseIds") or []:
            ident = key(evse)
            if ident in points and ident not in seen and power:
                seen.add(ident)
                kind, kw = read.get(ident) or ("AC" if power <= 22 else None, power)
                evses.append({"id": evse, "connectors": [{"type": kind, "power": kw}], "anyKind": True})
                chosen[POINTS, points[ident]].append(evse)
                continue
            park = parks.get(PARK_PAGES.get(ident[6:-4])) if ident.startswith("DECTPE") else None
            if park and ident not in seen:
                known = (site.get("nativeConnectorProfiles") or {}).get(evse)
                kind, kw = read.get(ident) or ((known["kind"], known["powerKw"]) if known else ("AC" if power and power <= 22 else None, power))
                # The page names one power: a stronger charger beside it is not what it prices. Two entrances can have two postcodes.
                if kind == "AC" and kw and kw <= max(park["upToKw"], 22) and str(postcode)[:3] == park["postcode"][:3]:
                    seen.add(ident)
                    evses.append({"id": evse, "connectors": [{"type": kind, "power": kw}], "anyKind": True})
                    chosen[PARKS, park["page"]].append(evse)
                continue
            name, how, who = OWN_IDS.get(ident[:5], (None, None, set()))
            if name not in cards or ident in seen or not who & set(words(site["operator"])) or not power:
                continue
            known = (site.get("nativeConnectorProfiles") or {}).get(evse)
            kind, kw = read.get(ident) or ((known["kind"], known["powerKw"]) if known else (None, power))
            if how == "flat":
                tier = "flat"
            elif how == "station":  # Several stations at one place can be of different classes.
                tier = "upTo22" if power <= 22 else None if len(site.get("sourceStationIds") or []) != 1 else "upTo50" if power <= 50 else "from150" if power >= 150 else None
            else:
                kind = kind or ("AC" if power <= 22 else None)
                tier = kind and ("ac" if kind == "AC" else "dcOver50" if kw > 50 else "dcUpTo50")
            if not tier or tier_price(cards[name]["tariff"], tier) is None:
                continue
            seen.add(ident)
            evses.append({"id": evse, "connectors": [{"type": kind, "power": kw}], **({"anyKind": True} if how != "kind" else {})})
            chosen[name, tier].append(evse)
        if evses:
            feed["locations"].append({"original_id": site["id"], "operator": {"name": site["operator"]}, "coordinates": [site["coordinates"]["latitude"], site["coordinates"]["longitude"]], "evses": evses})
    for (name, tier), evses in sorted(chosen.items(), key=str):
        feed["tariffs"][f"{name}:{tier}"] = point_tariff(cards[name]["tariff"]["points"][tier]["prices"]["direct"]) if name == POINTS else page_tariff(parks[tier] if name == PARKS else cards[name]["tariff"], name, "flat" if name == PARKS else tier)
        feed["links"].append({"tariff": f"{name}:{tier}", "audience": "AD_HOC_PAYMENT", "evses": sorted(evses)})
    doc["feeds"][PAGE] = feed
    return doc


def unproven(point, uid, tariff):
    basis = tariff.get("tax_included") or next((c.get("tax_included") for e in tariff["elements"] for c in e["price_components"]), None)
    if basis is not None or uid not in GROSS_WITHOUT_BASIS:
        return False
    name = set(words(label(point["place"])))
    top = max((c["price"] for e in tariff["elements"] for c in e["price_components"] if c.get("type") == "ENERGY"), default=0)
    whole = lambda value: abs(value * 100 - round(value * 100)) < .006
    # A figure that is a whole number of cents only once the tax is taken off already includes it (0.7616 = 0.64 + 19 %).
    if PROVEN_GROSS & name or whole(top / VAT) and not whole(top):
        return False
    return top >= HIGH_WITHOUT_BASIS or bool(UNPROVEN_BASIS & name)


def quoted(point, uid, names, tariffs):
    if any(unproven(point, uid, tariffs[t]) for t in names):
        raise Unsupported("tax basis unproven for this operator")
    prices = {json.dumps(p, sort_keys=True): p for p in (pricing(tariffs[t], uid) for t in names)}
    if len(prices) == 1:
        return next(iter(prices.values()))
    # ladenetz gives every point the operator's AC and DC list prices; Düsseldorf prints them as AC 0.48 and DC 0.60.
    if uid == "datex2_e_clearing_net" and len(prices) == 2:
        order = sorted(prices.values(), key=lambda p: p["rules"][0]["pricePerKwh"])
        if order[0]["rules"][0]["pricePerKwh"] < order[1]["rules"][0]["pricePerKwh"]:
            return order[point["kind"] == "DC"]
    raise Unsupported("two ad hoc prices")


def quote(point, feeds):
    """(feed, price) of the first feed whose ad hoc price can be read; the first obstacle when none can."""
    why = None
    for uid, names in point["prices"]:
        try:
            return uid, quoted(point, uid, names, feeds[uid]["tariffs"])
        except Unsupported as error:
            why = why or Unsupported(f"{uid}: {error}")
    if why:
        raise why
    return None


def link(sites, found):
    """Register station of every location; None for a location the register does not have."""
    owner = {key(e): s for s in sites for e in s.get("evseIds") or []}
    grid = defaultdict(list)
    for s in sites:
        c = s["coordinates"]
        grid[math.floor(c["latitude"] * 200), math.floor(c["longitude"] * 200)].append(s)
    places = {}
    for ident, p in found.items():
        places.setdefault((p["feed"], p["place"]["original_id"]), []).append(ident)
    chosen, report = {}, Counter()
    for ref, idents in places.items():
        place = found[idents[0]]["place"]
        lat, lon = place["coordinates"]
        held = Counter(owner[i]["id"] for i in idents if i in owner)
        if held:
            chosen[ref] = held.most_common(1)[0][0]
            report["charging point already served"] += 1
            continue
        y, x = math.floor(lat * 200), math.floor(lon * 200)
        near = sorted(((metres(lat, lon, s["coordinates"]["latitude"], s["coordinates"]["longitude"]), s["id"], s) for i in (-1, 0, 1) for j in (-1, 0, 1) for s in grid.get((y + i, x + j), ())), key=lambda n: n[:2])
        mine = brand(label(place), place["operator"].get("name"), place.get("owner"))
        same = [(m, s) for m, _, s in near if m <= 250 and mine & brand(s["operator"])]
        power = max(found[i]["kw"] for i in idents)
        twin = [s for m, _, s in near if m <= 25 and s.get("declaredChargePoints") == len(idents) and abs((s.get("maxConnectionPowerKw") or 0) - power) <= .1 * power]
        if same and same[0][0] <= 100:
            chosen[ref] = same[0][1]["id"]
            report["same operator, same place"] += 1
        elif len(twin) == 1 and not same:
            chosen[ref] = twin[0]["id"]
            report["same equipment, same spot"] += 1
        elif same:
            report["same operator 100 to 250 m away: left out"] += 1
        else:
            chosen[ref] = None
            report["new station"] += 1
    return places, chosen, dict(sorted(report.items()))


def inventory(sites, found, at):
    """The served stations with their charging points and connectors, plus the locations the register does not have."""
    places, chosen, report = link(sites, found)
    out = {s["id"]: s for s in sites}
    served = {key(e): e for s in sites for e in s.get("evseIds") or []}
    names, home = {}, {}
    for ref, idents in places.items():
        if ref not in chosen:
            continue
        place, target = found[idents[0]]["place"], chosen[ref]
        fresh = [i for i in idents if i not in served]
        if target is None:
            code = "afir:" + hashlib.sha256("|".join(ref).encode()).hexdigest()[:20]
            address = {"street": place.get("address"), "postalCode": place.get("postal_code"), "city": place.get("city"), "countryCode": "DE"}
            out[code] = site = {"id": code, "countryCode": "DE", "operator": label(place) or "Unbekannt", "name": place.get("name") or label(place), "address": {k: v for k, v in address.items() if v},
                                "coordinates": {"latitude": place["coordinates"][0], "longitude": place["coordinates"][1]}, "evseIds": [], "sourceStationIds": [f"{ref[0]}:{ref[1]}"], "declaredChargePoints": len(idents),
                                "maxConnectionPowerKw": max(found[i]["kw"] for i in idents), "service": {"state": "unknown", "latestObservedAt": at}, "pricing": {"rankable": False}}
        else:
            site = out[target]
        profiles = {**(site.get("nativeConnectorProfiles") or {})}
        for i in idents:
            names[i] = served.get(i, found[i]["id"])
            if not found[i]["any"]:
                profiles.setdefault(names[i], {"kind": found[i]["kind"], "powerKw": found[i]["kw"]})
        extra = [names[i] for i in fresh]
        site = {**site, "evseIds": [*(site.get("evseIds") or []), *sorted(extra)], **({"nativeConnectorProfiles": profiles} if profiles else {})}
        if site.get("maxConnectionPowerKw") is None and profiles:
            site["maxConnectionPowerKw"] = max(p["powerKw"] for p in profiles.values())
        out[site["id"]] = site
        home.update({i: site["id"] for i in idents})
    # The same charging point may be listed at two stations: what the register says of its plug holds at both.
    known = {e: p for s in out.values() for e, p in (s.get("nativeConnectorProfiles") or {}).items()}
    for site in list(out.values()):
        more = {e: known[e] for e in site.get("evseIds") or [] if e in known and e not in (site.get("nativeConnectorProfiles") or {})}
        if more:
            out[site["id"]] = {**site, "nativeConnectorProfiles": {**(site.get("nativeConnectorProfiles") or {}), **more}}
            report["plugs named at a second station"] = report.get("plugs named at a second station", 0) + len(more)
    return list(out.values()), names, report


def offers(doc, found, names, at):
    groups, report = defaultdict(list), Counter()
    for ident in sorted(names):
        p = found[ident]
        try:
            answer = quote(p, doc["feeds"])
        except Unsupported as why:
            report[f"no price, {why}"] += 1
            continue
        if answer is None:
            report["no ad hoc price published"] += 1
            continue
        uid, price = answer
        report["priced points"] += 1
        report["late fee unknown"] += price.get("postChargeFeeUnknown", False)
        groups[label(p["place"]) or "Opérateur", uid, "" if p["any"] else p["kind"], json.dumps(price, sort_keys=True)].append(names[ident])
    made = []
    for (provider, uid, kind, price), evses in sorted(groups.items()):
        for n in range(0, len(evses), CHUNK):
            part = evses[n:n + CHUNK]
            made.append({"id": "de:afir:" + hashlib.sha256("|".join((provider, uid, kind, *part)).encode()).hexdigest()[:16], "provider": provider, "connectorKinds": [kind] if kind else [], "countries": ["DE"], "currency": "EUR",
                         "evseIds": part, "verifiedScope": "exact_evse", "priority": 128, "source": uid, "pricing": json.loads(price), "metadata": {"timeZone": "Europe/Berlin"}})
    sources = {uid: {"name": f["name"], "url": f["offer"], "licence": f["licence"], "attribution": f.get("attribution"), "updatedAt": f["updatedAt"]} for uid, f in doc["feeds"].items()}
    return {"schemaVersion": 1, "country": "DE", "generatedAt": at, "mode": POLICY, "policy": {"attribution": "MobiData BW / Mobilithek", "sources": sources}, "directOffers": made, "subscriptionOffers": [], "emspOffers": []}, dict(sorted(report.items()))


def usable(sites, found, made):
    """What the map shows: without the points that have no price and that their operator reports out of order."""
    priced, report, out = {e for o in made["directOffers"] for e in o["evseIds"]}, Counter(), []
    stopped = {i for i, p in found.items() if p["state"] in STOPPED}
    for site in sites:
        hidden = {e for e in site.get("evseIds") or [] if key(e) in stopped and e not in priced}
        if hidden:
            left = [e for e in site["evseIds"] if e not in hidden]
            declared = max(0, (site.get("declaredChargePoints") or len(site["evseIds"])) - len(hidden))
            report["points"] += len(hidden)
            if not left and not declared:
                report["stations"] += 1
                continue
            site = {**site, "evseIds": left, "declaredChargePoints": declared}
        out.append(site)
    return out, dict(report)


def tiles(sites, index):
    size, buckets, out, listed = index["tileSizeDegrees"], defaultdict(list), {}, []
    for s in sites:
        buckets[tile_id(s["coordinates"]["latitude"], s["coordinates"]["longitude"], size)].append(s)
    for (y, x), rows in sorted(buckets.items()):
        name = f"t_{y}_{x}"
        body = gzip.compress(canonical_bytes(rows), 9, mtime=0)
        out[f"{TILES}/{name}.json.gz"] = body
        listed.append({"id": name, "file": name + ".json.gz", "minLat": y * size, "maxLat": (y + 1) * size, "minLon": x * size, "maxLon": (x + 1) * size, "count": len(rows), "bytes": len(body), "sha256": sha(body)})
    out[INDEX] = (json.dumps({**index, "stationCount": len(sites), "tiledStationCount": len(sites), "tileCount": len(listed), "tiles": listed}, ensure_ascii=False, indent=2) + "\n").encode()
    return out


def settled(prior, doc, cards):
    """Nothing to publish: neither a newer reading of the register, nor an operator page that is new or has changed."""
    tariffs = lambda found: {name: card["tariff"] for name, card in found.items()}
    return bool(prior) and prior.get("policy") == POLICY and utc(doc["retrievedAt"]) <= utc(prior["retrievedAt"]) and tariffs(cards) == tariffs(prior.get("cards") or {})


def compile_germany(doc, stored, previous=None, cards=None):
    at = doc["retrievedAt"]
    page_feed(doc, stored["sites"], cards or {})
    found = points(doc, utc(at))
    sites, names, links = inventory(stored["sites"], found, at)
    made, report = offers(doc, found, names, at)
    owned = Counter(key(e) for s in sites for e in s.get("evseIds") or [])
    before = Counter(key(e) for s in stored["sites"] for e in s.get("evseIds") or [])
    if len({s["id"] for s in sites}) != len(sites) or any(n > max(1, before[e]) for e, n in owned.items()):
        raise ValueError("station or charging point published twice")
    priced = lambda d: sum(len(o["evseIds"]) for o in d["directOffers"])
    summary = {"publishedPoints": len(found), "linkedPoints": len(names), "stations": len(sites), "newStations": len(sites) - len(stored["sites"]), "servedPoints": {"before": len(before), "after": len(owned)},
               "locations": links, "prices": report, "offers": len(made["directOffers"]), "hidden": usable(sites, found, made)[1]}
    if previous and priced(made) < .85 * priced(previous):
        raise ValueError(f"reading too small for the served data: {summary}")
    return sites, made, summary


def newest(pinned, served):
    find = dict(artifact_name=ARTIFACT, workflow=WORKFLOW)
    if pinned is None:
        found = islice(latest_candidates(SOURCE, **find), ATTEMPTS)
    else:
        found = candidates([api(f"/artifacts/{int(pinned)}")], SOURCE, lambda run: api(f"/runs/{int(run)}"), **find)
    for art in found:
        manifest, files = verified_files(download(art["id"]), SOURCE, art)
        doc = json.loads(gzip.decompress(files["national.json.gz"]))
        if utc(doc["retrievedAt"]) > utc(manifest["created_at"]):
            raise ValueError("feeds read after their archive")
        return doc, art
    if served or pinned:
        raise ValueError("no German archive")
    return None, None  # Before the very first collection.


def add_route(registry):
    return {**registry, "sources": [*(s for s in registry["sources"] if s.get("id") != ROW), ROUTE]}


def footer(renewals, state):
    entry = {"id": ROW, "countries": ["DE"], "disposition": "accepted", "operatorReceipts": {ROW: state},
             "served": {"source": "Tarifs AFIR des opérateurs allemands (Mobilithek, MobiData BW)", "sourceRetrievedAt": state["retrievedAt"], "runId": state["runId"], "artifactId": state["artifactId"], "state": "accepted"}}
    renewals["sources"] = [*(r for r in renewals["sources"] if r["id"] != ROW), entry]


def compiled(base, engine, selection=None):
    """Everything the publication needs, computed from the exact parent; None when nothing newer was read."""
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    if "DE" not in (manifest.get("nativeDailyReceipts") or {}):
        raise ValueError("the German stations would not survive the next global build")
    read = lambda p: verified_file(base, manifest, p)
    renewals = json.loads(read(RENEWALS))
    prior = next((r for r in renewals["sources"] if r["id"] == ROW), {}).get("operatorReceipts", {}).get(ROW)
    doc, art = newest(selection and selection["artifactId"], prior)
    if doc is None:
        return None, {"decision": "waiting_first_collection", "publication": False}
    cards = {k: c for k, c in tariff_cards(selection and selection["cards"])[0].items() if k in CARDS}
    for name, proof in NO_LATE_FEE.items():
        if name in cards and proof in cards:
            cards[name] = {**cards[name], "tariff": {**cards[name]["tariff"], "noLateFee": True}}
    if settled(prior, doc, cards):
        return None, {"decision": "unchanged", "publication": False, "artifactId": art["id"]}
    own_pages(doc, cards)
    fee_hours(doc, cards)
    stored = json.loads(gzip.decompress(read(ALL)))
    sites, made, summary = compile_germany(doc, stored, json.loads(read(OFFERS)) if OFFERS in manifest["files"] else None, cards)
    # The full list keeps every point, so that a hidden one comes back by itself; only the map tiles leave it out.
    found, index = points(doc, utc(doc["retrievedAt"])), json.loads(read(INDEX))
    shown = usable(sites, found, made)[0]
    priced = {key(e) for o in made["directOffers"] for e in o["evseIds"]}
    missing = Counter((label(p["place"]), p["feed"], p["state"]) for i, p in found.items() if i not in priced)
    files = {ALL: gzip.compress(canonical_bytes({**stored, "sites": sites}), 9, mtime=0), **tiles(shown, index), OFFERS: encode(made), REGISTRY: encode(add_route(json.loads(read(REGISTRY))))}
    state = {"policy": POLICY, "retrievedAt": doc["retrievedAt"], "runId": art["workflow_run"]["id"], "artifactId": art["id"], "cards": cards, "summary": summary, "files": {p: sha(files[p]) for p in (ALL, INDEX, OFFERS)}}
    footer(renewals, state)
    files[RENEWALS] = encode(renewals)
    if any(len(b) > 95_000_000 for b in files.values()):
        raise ValueError("file too large to publish")
    files = {p: b for p, b in files.items() if manifest["files"].get(p) != sha(b)}
    manifest["files"].update({p: sha(b) for p, b in files.items()})
    return (files, manifest, made, doc), {"decision": "accepted", "publication": False, "artifactId": art["id"], "cards": sorted({c["artifactId"] for c in cards.values()}), "stations": len(sites), "summary": summary, "parentRevision": pointer["revision"], "changedPaths": len(files),
                                              "statesOfUnpricedPoints": dict(Counter(p["state"] for i, p in found.items() if i not in priced and p["state"])), "unpriced": [[*k, n] for k, n in missing.most_common(90)]}


def engine_check(made, doc):
    """Every distinct price, evaluated by the served engine and compared with a plain reading of the published tariff."""
    import subprocess
    found, seen = points(doc, utc(doc["retrievedAt"])), {}
    for o in made["directOffers"]:
        seen.setdefault((o["source"], json.dumps(o["pricing"], sort_keys=True)), o)
    samples = []
    for o in seen.values():
        point = found[key(o["evseIds"][0])]
        known = doc["feeds"][o["source"]]["tariffs"]
        price = json.dumps(o["pricing"], sort_keys=True)
        tariff = next(known[t] for t in dict(point["prices"])[o["source"]] if json.dumps(pricing(known[t], o["source"]), sort_keys=True) == price)
        basis = {"YES": True, "NO": False}.get(tariff.get("tax_included"), tariff["elements"][0]["price_components"][0].get("tax_included"))
        samples.append({"offer": o, "tariff": tariff, "factor": VAT if basis is False else 1, "kind": point["kind"], "kw": point["kw"]})
    done = subprocess.run(["node", "scripts/verify_germany_national.cjs"], input=json.dumps(samples), text=True, capture_output=True)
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
        print("\n".join((DATA, RENEWALS, REGISTRY, ALL, TILES, OFFERS)))
        return
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    work, report = compiled(a.base, a.engine, chosen)
    if work:
        files, manifest, made, doc = work
        report["runtimeProof"] = engine_check(made, doc)
        prices = Counter()
        for o in made["directOffers"]:
            prices[o["provider"], (o["connectorKinds"] or ["AC+DC"])[0], json.dumps(o["pricing"]["rules"][0]["pricePerKwh"]), o["source"]] += len(o["evseIds"])
        report["largest"] = [[*k, n] for k, n in prices.most_common(120)]
        if a.mode == "apply":
            for p, b in files.items():
                (a.base / p).parent.mkdir(parents=True, exist_ok=True)
                (a.base / p).write_bytes(b)
            (a.base / DATA).write_bytes(encode(manifest))
    print(json.dumps(report, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
