"""British operators with one published price for their whole network, written on the stations of the served snapshot.

Osprey: the application has the same day and night prices everywhere; the contactless price depends on the speed of
the charger and is only written where every rapid connector of the station is clearly on one side.
PoGo: one price for slow points and one for rapid points.
Fastned: one price per kWh in the country.
TotalEnergies: one grid for London; Camden has its own, by lists of stations with their postcode.
"""
from fr_latest_direct_sources import Held, hold
from french_public_networks import pricing

MAIN, STATIC, REGISTRY = "runtime/data/v9/uk-official-offers.json", "snapshot-inputs/UK/all.json.gz", "runtime/data/v9/source-registry.json"
ROW = "uk-official-tariff-cards"
CARDS = {MAIN: {"osprey_gb": "Osprey Charging", "fastned_fr": "Fastned", "pogo_gb": "PoGo Charge", "totalenergies_gb": "TotalEnergies"}}
ROUTE = {"id": ROW, "label": "UK operators: official network prices", "adapter": "direct-offer-json", "path": MAIN.removeprefix("runtime/"), "countries": ["GB"], "capabilities": ["tariff"],
         "priority": {"tariff": 128}, "refresh": "daily", "active": True, "optional": True,
         "policy": "Price published by the operator for its whole network; exact stations of the British snapshot only."}
RAPID, ULTRA = 60, 150  # kW. The operator does not publish the limit between its two speeds: nothing is said in between.


def rules(*spans):
    return {"type": "rules", "timeZone": "Europe/London", "rules": [
        {**({"scope": "allDay"} if start == end else {"scope": "timeWindow"}), "start": start, "end": "24:00" if start == end else end, "currency": "GBP", "pricePerKwh": price} for start, end, price in spans]}


def offer(name, provider, stations, pricing, card, **extra):
    return {"id": "official-card-gb-" + name, "provider": provider, "stationIds": sorted(stations), "verifiedScope": "exact_station", "countries": ["GB"], "currency": "GBP",
            "priority": 128, "source": card["url"], "directOperatorOnly": True, "pricing": pricing,
            "metadata": {"channel": "operator_direct_card", "timeZone": "Europe/London", "lastCheckedAt": card["fetchedAt"]}, **extra}


def speed(station):
    """rapid, ultraRapid, or None when the connectors do not settle it."""
    power = [c["max_electric_power"] for e in station["evses"] for c in e["connectors"] if c["power_type"] == "DC" and "COMBO" in c["standard"]]
    return "rapid" if power and max(power) <= RAPID else "ultraRapid" if power and min(power) >= ULTRA else None


def london(station, tariff):
    if station["city"] == "Birmingham":
        hold("parking_fee_beside")
    if station["city"] != "Camden":
        return "all"
    listed = [zone for zone, codes in tariff["postcodes"].items() if station["postal_code"].strip().upper() in codes]
    return listed[0] if len(listed) == 1 else hold("station_not_settled_in_the_lists_of_camden")


# card: (network of the snapshot, offer name, zone of a station).
BY_POINT = {"pogo_gb": ("PoGo Charge", "PoGo", lambda station, tariff: "all"), "totalenergies_gb": ("TotalEnergies", "TotalEnergies direct", london)}


def tier_id(key, zone, n):
    return "-".join([key.split("_")[0], *([] if zone == "all" else [zone.lower().replace(" ", "-")]), str(n)])


def build(cards, snapshot):
    """Pure. Returns the whole file and the number of stations priced by each card."""
    direct, plans, done, held = [], [], {}, {}
    stations = {s["name"]: s["locations"] for s in snapshot["sources"]}
    plugged = lambda name: [s for s in stations.get(name) or [] if s["evses"]]
    if "osprey_gb" in cards:
        card, own = cards["osprey_gb"], plugged("Osprey Charging")
        if own:
            tariff = card["tariff"]
            direct.append(offer("osprey-app", "Osprey (application)", [s["id"] for s in own], rules(*((h["from"], h["to"], h["kwh"]) for h in tariff["app"])), card))
            for kind, price in sorted(tariff["contactless"].items()):
                here = [s["id"] for s in own if speed(s) == kind]
                if here:
                    direct.append(offer(f"osprey-contactless-{kind.lower()}", "Osprey (sans contact)", here, rules(("00:00", "00:00", price)), card, connectorKinds=["DC"]))
        done["osprey_gb"] = len(own)
    if "fastned_fr" in cards:
        card, own = cards["fastned_fr"], plugged("Fastned")
        if own:
            tariff, ids = card["tariff"]["GB"], [s["id"] for s in own]
            direct += [offer("fastned-standard", "Fastned", ids, rules(("00:00", "00:00", tariff["direct"])), card),
                       offer("fastned-app", "Fastned (application)", ids, rules(("00:00", "00:00", tariff["app"])), card)]
            gold = offer("fastned-gold", "Fastned", ids, rules(("00:00", "00:00", tariff["gold"])), card, selectionId="fastned-gold", monthlyFeeEur=None)
            gold["metadata"].update(plan="Fastned Gold", monthlyFeeGbp=tariff["goldMonthly"])
            plans.append(gold)
        done["fastned_fr:GB"] = len(own)
    for key, (source, provider, place) in BY_POINT.items():
        if key not in cards:
            continue
        card, own = cards[key], {}
        for station in plugged(source):
            for evse in station["evses"]:
                kinds = {(c["power_type"][:2], c["max_electric_power"] / 1000) for c in evse["connectors"]}
                try:
                    zone = place(station, card["tariff"])
                    fits = {n for n, tier in enumerate(card["tariff"]["zones"][zone]) for kind, power in kinds if tier["kind"] == kind and tier["over"] < power <= tier["upTo"]}
                    if len({kind for kind, _ in kinds}) != 1 or len(fits) != 1:
                        hold("power_outside_grid")
                except Held as reason:
                    held[f"{key}: {reason}"] = held.get(f"{key}: {reason}", 0) + 1
                    continue
                own.setdefault(tier_id(key, zone, *fits), (card["tariff"]["zones"][zone][min(fits)], set()))[1].add(evse["evse_id"])
        for ident, (tier, evses) in sorted(own.items()):
            made = offer(ident, provider, [], pricing(tier["prices"]["direct"], "Europe/London", "GBP"), card, verifiedScope="exact_evse", evseIds=sorted(evses))
            del made["stationIds"]
            direct.append(made)
        if own:
            done[key] = sum(len(evses) for _, evses in own.values())
    return {"schemaVersion": 1, "country": "GB", "directOffers": direct, "subscriptionOffers": plans, "emspOffers": []}, done, held


def samples(doc, cards):
    terms = {"official-card-gb-" + tier_id(key, zone, n): tier["prices"]["direct"] for key in BY_POINT if key in cards for zone, tiers in cards[key]["tariff"]["zones"].items() for n, tier in enumerate(tiers)}
    named = lambda o: next(k for k in CARDS[MAIN] if o["id"].startswith("official-card-gb-" + k.split("_")[0]))
    return [{"card": named(o), "part": part, "offer": o, **({"terms": terms[o["id"]]} if o["id"] in terms else {})}
            for part in ("directOffers", "subscriptionOffers") for o in (doc or {}).get(part, [])]


def add_route(registry):
    return {**registry, "sources": [*(s for s in registry["sources"] if s.get("id") != ROW), ROUTE]}
