"""British operators with one published price for their whole network, written on the stations of the served snapshot.

Osprey: the application has the same day and night prices everywhere; the contactless price depends on the speed of
the charger and is only written where every rapid connector of the station is clearly on one side.
PoGo: one price for slow points and one for rapid points.
Fastned: one price per kWh in the country.
"""
from french_public_networks import pricing

MAIN, STATIC, REGISTRY = "runtime/data/v9/uk-official-offers.json", "snapshot-inputs/UK/all.json.gz", "runtime/data/v9/source-registry.json"
ROW = "uk-official-tariff-cards"
CARDS = {MAIN: {"osprey_gb": "Osprey Charging", "fastned_fr": "Fastned", "pogo_gb": "PoGo Charge"}}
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
    if "pogo_gb" in cards:
        card, own = cards["pogo_gb"], {}
        for evse in (e for s in plugged("PoGo Charge") for e in s["evses"]):
            kinds = {(c["power_type"][:2], c["max_electric_power"] / 1000) for c in evse["connectors"]}
            fits = {n for n, tier in enumerate(card["tariff"]["zones"]["all"]) for kind, power in kinds if tier["kind"] == kind and tier["over"] < power <= tier["upTo"]}
            if len({kind for kind, _ in kinds}) == 1 and len(fits) == 1:
                own.setdefault(*fits, set()).add(evse["evse_id"])
            else:
                held["pogo_gb: power_outside_grid"] = held.get("pogo_gb: power_outside_grid", 0) + 1
        for n, evses in sorted(own.items()):
            tier = card["tariff"]["zones"]["all"][n]
            made = offer(f"pogo-{tier['kind'].lower()}", "PoGo", [], pricing(tier["prices"]["direct"], "Europe/London", "GBP"), card, verifiedScope="exact_evse", evseIds=sorted(evses))
            del made["stationIds"]
            direct.append(made)
        done["pogo_gb"] = sum(map(len, own.values()))
    return {"schemaVersion": 1, "country": "GB", "directOffers": direct, "subscriptionOffers": plans, "emspOffers": []}, done, held


def samples(doc, cards):
    grid = {t["kind"].lower(): t["prices"]["direct"] for t in cards["pogo_gb"]["tariff"]["zones"]["all"]} if "pogo_gb" in cards else {}
    named = lambda o: next(k for k in CARDS[MAIN] if k.split("_")[0] in o["id"])
    return [{"card": named(o), "part": part, "offer": o, **({"terms": grid[o["id"].rsplit("-", 1)[1]]} if named(o) == "pogo_gb" else {})}
            for part in ("directOffers", "subscriptionOffers") for o in (doc or {}).get(part, [])]


def add_route(registry):
    return {**registry, "sources": [*(s for s in registry["sources"] if s.get("id") != ROW), ROUTE]}
