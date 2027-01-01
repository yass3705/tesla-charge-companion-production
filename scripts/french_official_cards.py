"""French prices written from the operators' own public tariff cards.

Fastned, bp pulse, IECharge, Plug Inn and the Marseille network keep their served offers, at the card's price.
Shell Recharge, TotalEnergies service stations and the public networks (french_public_networks.py) are written
per exact register point: one brand covers several tariffs there. A power, a station or a wording the card does not settle carries no price.
"""
import copy, json, re
from collections import Counter, defaultdict
import french_public_networks as networks
from fr_latest_direct_sources import Result, after, energy, hold, key as code_of, plain

MAIN, IZIVIA = "runtime/data/v9/france-direct-offers.json", "runtime/data/v9/france-izivia-offers.json"
STATIC = "runtime/data/v9/france-static/all.json.gz"
CARDS = {MAIN: {"shell_fr": "Shell Recharge", "fastned_fr": "Fastned", "bppulse_fr": "bp pulse", "iecharge_fr": "IECharge", "pluginn_fr": "Plug Inn",
                "totalenergies_fr": "TotalEnergies", "totalenergies_promo_fr": "TotalEnergies stations à prix réduit", "totalenergies_zen_fr": "Charge+ Zen", "ionity_fr": "IONITY", **{k: n[0] for k, n in networks.NETWORKS.items()}},
         IZIVIA: {"izivia_mamp_fr": "IZIVIA Marseille"}}
MINE, NOTHING = "official-card-fr-", ": no_point_priced"
# Name of the brand in the national register, when it is not the one of the offer: the engine compares whole names.
WRITTEN = {"iecharge-direct": "NW IECharge"}
TOTAL = ("totalenergies_fr", "totalenergies_promo_fr", "totalenergies_zen_fr")
# Offers written once by hand for a whole brand, replaced by the exact points.
OLDER = {"shell_fr": {"shell-recharge-card-fast"}, "totalenergies_fr": {"totalenergies-charge-plus-zen"}, "sigeif_fr": {"sigeif-7-22", "sigeif-24", "sigeif-50-100"}}
# Files where the operator's own price may already stand for some of these points.
ELSEWHERE = ("runtime/data/v9/france-latest-direct-offers.json", "runtime/data/v9/france-freshmile-offers.json",
             "snapshot-inputs/FR/direct/metropolis_spie_direct_offers.json", "snapshot-inputs/FR/direct/labornebleue-direct.json")
# Station lists published as documents: read by a person, recognised by their digest. Another digest holds every reduced price.
LISTS = {
    "017522216e06d4a7888a20b2ea22e8d6a46c9a7a75b809d5ea30e4afb3df0675": ("always", (
        "FRHPCPNF080191", "FRHPCPNF059504", "FRHPCPNF088461", "FRHPCPNF007357", "FRHPCPNF078202TOTEM", "FRHPCPNF006601TOTEM", "FRHPCPNF059652", "FRHPCPNF088607", "FRHPCPNF058500TOTEM",
        "FRHPCPNF042332", "FRHPCPNF078182", "FRHPCPNF007352", "FRHPCPNF063007", "FRHPCPNF059519", "FRHPCPNF029047", "FRHPCPNF078072", "FRHPCPNF062247", "FRHPCPNF057010")),
    "4a2129c33bb39310fcdcaaa29abfdf6b31a366a2689053684dd710b4c82a765b": ("afternoon", (
        "FRHPCPNF051024", "FRHPCPNF010114TOTEM", "FRHPCPNF042411", "FRHPCPNF059977", "FRHPCPNF080024", "FRHPCPNF059010TOTEM", "FRHPCPNF002877")),
    "56a3cec157bab4b314ca6d7feb8f13232d7e60e36e91199673b4e875d8e7d8d2": ("night", (
        "FRHPCPNF078203", "FRHPCPNF058532", "FRHPCPNF078171", "FRHPCENF078171", "FRHPCPNF059704TOTEMSA", "FRHPCPNF039295TOTEM", "FRHPCPNF010132", "FRHPCPNF001019", "FRHPCPNF059983",
        "FRHPCPNF059235", "FRHPCPNF059705TOTEM")),
}
site = lambda code: re.search(r"NF\d{6}", str(code))
number = lambda code: site(code)[0] if site(code) else None


def one_rule(offer):
    [rule] = offer["pricing"]["rules"]
    if rule.get("scope") != "allDay" or offer["pricing"]["type"] != "rules":
        raise ValueError(f"offer shape changed: {offer['id']}")
    return rule


def in_place(doc, tariff):
    """Offers that already cover the whole published scope: only their price may move."""
    prices, monthly, late = {}, {}, {}
    if "fastned_fr" in tariff:
        t = tariff["fastned_fr"]["FR"]
        prices.update({("fastned_fr", "fastned-standard"): t["direct"], ("fastned_fr", "fastned-app"): t["app"], ("fastned_fr", "fastned-gold"): t["gold"]})
        monthly["fastned-gold"] = t["goldMonthly"]
    if "bppulse_fr" in tariff:
        t = tariff["bppulse_fr"]
        prices.update({("bppulse_fr", "bp-pulse-standard-0-44"): t["upTo44"], ("bppulse_fr", "bp-pulse-rapid-45-149"): t["from45To149"], ("bppulse_fr", "bp-pulse-ultra-150-400"): t["from150To400"]})
    if "iecharge_fr" in tariff:
        prices["iecharge_fr", "iecharge-direct"] = tariff["iecharge_fr"]["pricePerKwh"]
    if "pluginn_fr" in tariff:
        t = tariff["pluginn_fr"]
        for ident, field in (("pluginn-direct", "direct"), ("pluginn-chargepass-basic", "basic"), ("pluginn-chargepass-intense", "intense")):
            prices["pluginn_fr", ident], late[ident] = t[field], (t["afterMinutes"], t["eurPerMinute"])
    offers, done = {o["id"]: o for part in ("directOffers", "subscriptionOffers") for o in doc[part]}, Counter()
    for (key, ident), value in prices.items():
        if ident not in offers:
            raise ValueError(f"served offer missing: {ident}")
        rule = one_rule(offers[ident])
        rule["pricePerKwh"] = value
        names = offers[ident]["operatorAliases"]
        if ident in WRITTEN and WRITTEN[ident] not in names:
            names.append(WRITTEN[ident])
        if ident in monthly:
            offers[ident]["monthlyFeeEur"] = monthly[ident]
            for dated in ("monthlyFeePromotionEnd", "monthlyFeeLabel"):  # The page is read every day: the fee is today's.
                offers[ident].pop(dated, None)
        if ident in late:
            if rule.get("afterMinutesComponent") != "CONNECTED_TIME":
                raise ValueError(f"late fee shape changed: {ident}")
            rule["afterMinutesThreshold"], rule["afterMinutesRate"] = late[ident]
        done[key] += 1
    return done


def shell(tariff, out, checked):
    t = tariff["shell_fr"]

    def price(kind, power, rows):
        own, bank = (t["dcOver50"], t["bankDcOver50"]) if power > 50 else (t["ac"], t["bankAc"]) if 7 <= power <= 22 else hold("power_outside_grid")
        return {"shell_fr:card": energy(own, sessionFeeEur=t["cardSessionFeeEur"]), "shell_fr:bank": energy(bank)}
    # The same operator name also runs the Ubitricity posts, which have their own published tariff.
    out.grid(out.register.scope(lambda r, c: r[5] == "SHELL RECHARGE" and plain(r[10]) == "SHELL RECHARGE"), price, checked["shell_fr"])


def windowed(usual, reduced):
    """The price shown when charging starts holds for the whole session."""
    a, b = reduced["start"], reduced["end"]
    rule = {"scope": "timeWindow", "currency": "EUR"}
    return {"type": "rules", "timeZone": "Europe/Paris", "priceSelectionBasis": "session_start_local_time",
            "rules": [{**rule, "start": a, "end": b, "pricePerKwh": reduced["pricePerKwh"]}, {**rule, "start": b, "end": a, "pricePerKwh": usual}]}


def totalenergies(tariff, out, checked):
    grid, promo, zen = (tariff[k] for k in TOTAL)
    known = set(promo["stationLists"].values()) == set(LISTS)
    agree = (promo["usual"], promo["afterMinutes"], promo["eurPerMinute"]) == (grid["over50"], grid["afterMinutes"], grid["eurPerMinute"])
    reduced = {number(code): kind for kind, codes in LISTS.values() for code in codes}
    kept = {plain(name).removeprefix("DE ") for name in grid["keptStations"]}

    def late(pricing):
        for rule in pricing["rules"]:
            rule.update(connectedTimeFreeMinutes=grid["afterMinutes"], connectedTimePerMinuteAfterFreeEur=grid["eurPerMinute"])
        return pricing

    def cut(pricing):
        pricing = copy.deepcopy(pricing)
        for rule in pricing["rules"]:
            rule["pricePerKwh"] = round(rule["pricePerKwh"] * (100 - zen["discountPercent"]) / 100, 4)
        return pricing

    def price(kind, power, rows):
        names = {plain(r[1]) for r in rows}
        special = any(name.removeprefix("RELAIS ").removeprefix("DE ") in kept for name in names)
        reductions = {reduced.get(number(r[0])) for r in rows}
        if len(reductions) != 1:
            hold("station_in_two_lists")
        [mode] = reductions
        usual = grid["over50"] if power > 50 else grid["upTo50"]
        if mode and not known:
            hold("new_station_list_to_read")
        if mode and not agree:
            hold("official_pages_disagree")
        if mode == "always":
            pricing = energy(promo["always"])
        elif special and (mode or power <= 50):
            hold("station_with_its_own_tariff")
        elif special:
            pricing = energy(grid["keptAt"])
        elif mode:  # The struck-through price of these stations is the one above 50 kW.
            pricing = windowed(promo["usual"], promo[mode]) if power > 50 else hold("reduced_station_below_50kw")
        else:
            pricing = energy(usual)
        found = {"totalenergies_fr:direct": late(pricing)}
        corsica = any(r[3] < 43.1 and r[4] > 8.4 for r in rows)
        if power >= zen["fromKw"] and not corsica:
            found["totalenergies_zen_fr:zen"] = cut(found["totalenergies_fr:direct"])
        return found
    # Service stations carry the brand's site number in the code of every charging point.
    out.grid(out.register.scope(lambda r, c: re.match(r"FRHPCENF\d{6}", c) and plain(r[10]) == "TOTALENERGIES MARKETING FRANCE"), price,
             min(checked[k] for k in TOTAL))


# IONITY has two grids in France since April 2026. Its page prints the lowest one, outside motorways; each terminal says which one it has
# by its own direct price. The application and plan prices of the motorway grid come from the press (Frandroid, Les Numériques, unchanged for
# Oxycar on 14 October 2026): they stand only as long as the page keeps the grid they were published with. No page gives the plan price of a
# 43 or 50 kW plug, which has its own direct price: nothing is written there.
IONITY_LOWEST, IONITY_MOTORWAY = {"direct": .55, "app": .52, "motion": .39, "power": .31}, {"direct": .62, "app": .59, "motion": .44, "power": .35}


def ionity_points(documents):
    """Served direct price of every IONITY plug."""
    return {code_of(e): o["pricing"] for doc in documents for o in doc.get("directOffers") or [] if o["id"].startswith("latest-ionity-direct-") for e in o["evseIds"]}


def ionity_grids(t):
    lowest = {"direct": t["direct"], "app": t["app"], **{name: plan["kwh"] for name, plan in t["plans"].items()}}
    return [lowest, *([IONITY_MOTORWAY] if lowest == IONITY_LOWEST else [])]


def ionity(t, out, checked, direct):
    """Same terms as the direct price of the plug, at the price of the plan."""
    late = {"connectedTimeFreeMinutes": t["late"]["afterMinutes"], "connectedTimePerMinuteAfterFreeEur": t["late"]["eurPerMinute"]}
    grids = {grid["direct"]: grid for grid in ionity_grids(t)}
    for code, pricing in direct.items():
        [price, *other] = {rule["pricePerKwh"] for rule in pricing["rules"]}
        paid = [rule for rule in pricing["rules"] if "connectedTimePerMinuteAfterFreeEur" in rule]
        if other or price not in grids:
            out.held["ionity_fr: direct_price_outside_both_grids"] += 1
        elif paid and (any(rule.get(k) != v for rule in paid for k, v in late.items()) or [[rule["start"], rule["end"]] for rule in paid] != [t["late"]["startedBetween"]]
                       or abs(paid[0]["connectedTimeAfterFreeMaximumEur"] - t["late"]["maximumEur"]) > .05):
            out.held["ionity_fr: blocking_fee_differs_from_the_page"] += 1
        else:
            for who in ("app", "motion", "power"):
                out.exact(code, {**pricing, "rules": [{**rule, "pricePerKwh": grids[price][who]} for rule in pricing["rules"]]}, checked, f"ionity_fr:{who}")


def ionity_terms(t, offer):
    """The published terms of one offer, for the minute by minute check."""
    who, price = offer["subscriptionId"].removeprefix("ionity-"), offer["pricing"]["rules"][0]["pricePerKwh"]
    if price not in [grid[who] for grid in ionity_grids(t)]:
        raise ValueError(f"{offer['id']} equals no published price")
    caps = [rule["connectedTimeAfterFreeMaximumEur"] for rule in offer["pricing"]["rules"] if "connectedTimeAfterFreeMaximumEur" in rule]
    return {"kwh": price, **({"late": [{k: t["late"][k] for k in ("afterMinutes", "eurPerMinute")} | {"maximumEur": caps[0]}], "startedBetween": t["late"]["startedBetween"]} if caps else {})}


CHANNELS = {"ionity_fr:app": ("IONITY GO (application)", "ionity-app"), "ionity_fr:motion": ("IONITY Motion", "ionity-motion"), "ionity_fr:power": ("IONITY Power", "ionity-power"),
            "shell_fr:card": ("Shell Recharge direct", None), "shell_fr:bank": ("Shell Recharge carte bancaire", None),
            "totalenergies_fr:direct": ("TotalEnergies direct", None), "totalenergies_zen_fr:zen": ("Charge+ Zen", "totalenergies-charge-plus-zen"), **networks.CHANNELS}


def taken_by(documents):
    """Points whose own operator already has an exact price in another served file."""
    return {code_of(e) for doc in documents for o in doc.get("directOffers") or [] for e in o.get("evseIds") or []}


def exact(doc, cards, register, taken, direct=None):
    tariff, checked = {k: c["tariff"] for k, c in cards.items()}, {k: c["fetchedAt"] for k, c in cards.items()}
    out, wanted = Result(register), set()
    if "shell_fr" in tariff:
        shell(tariff, out, checked)
        wanted.add("shell_fr")
    if all(k in tariff for k in TOTAL):
        totalenergies(tariff, out, checked)
        wanted.add("totalenergies_fr")
    if "ionity_fr" in tariff:
        ionity(tariff["ionity_fr"], out, checked["ionity_fr"], direct or {})
        wanted.add("ionity_fr")
    for key in networks.NETWORKS:
        if key in cards:
            networks.write(key, cards[key], out, taken)
            wanted.add(key)
    out.close()
    done = Counter()
    for key in wanted:
        # Every charging price goes with the older offer it replaces, or the older one stays.
        if not any(channel.startswith(key + ":") and codes for channel, codes in out.prices.items()):
            # A new network may still be held as a whole; one already served never disappears silently.
            if key != "ionity_fr" and (key not in networks.NETWORKS or any(o["id"].startswith(MINE + key.split("_")[0] + "-") for part in ("directOffers", "subscriptionOffers") for o in doc[part])):
                raise ValueError(f"no register point for {key}")
            out.held[key + NOTHING] = 1
        for part in ("directOffers", "subscriptionOffers"):
            doc[part] = [o for o in doc[part] if o["id"] not in OLDER.get(key, ()) and not o["id"].startswith(MINE + key.split("_")[0] + "-")]
    for channel, codes in sorted(out.prices.items()):
        key, short = channel.split(":")
        provider, plan = CHANNELS[channel]
        groups = defaultdict(list)
        for code, (pricing, at) in codes.items():
            groups[pricing].append(code)
        for n, (pricing, found) in enumerate(sorted(groups.items())):
            offer = {"id": f"{MINE}{key.split('_')[0]}-{short}-{n}", "provider": provider, "currency": "EUR", "countries": ["FR"], "priority": 131, "source": cards[key]["url"],
                     "defaultSelected": False, "directOperatorOnly": True, "networkAliases": [], "operatorAliases": [], "connectorKinds": [], "verifiedScope": "exact_evse",
                     "evseIds": sorted({e for c in found for e in register.points[c]["ids"]}), "pricing": json.loads(pricing), "metadata": {"timeZone": "Europe/Paris"}}
            if plan:
                offer.update(selectionId=plan, subscriptionId=plan, monthlyFeeEur=networks.monthly(networks.FREE if key == "indigo_fr" or (key, short) == ("ionity_fr", "app") else cards[key]["tariff"]["plans"][short]) if "plans" in cards[key]["tariff"] else cards[key]["tariff"]["monthlyEur"])
            if key == "ionity_fr":
                offer["metadata"]["coverageNote"] = "Bornes de 150 kW et plus, " + ("hors autoroute et sur autoroute" if len(ionity_grids(cards[key]["tariff"])) == 2 else "hors autoroute seulement") + ("" if short == "app" else " · formule mensuelle actuelle, pas les anciens contrats")
            doc["subscriptionOffers" if plan else "directOffers"].append(offer)
            done[key] += 1
    if "totalenergies_fr" in wanted:
        done["totalenergies_promo_fr"] = sum(1 for o in doc["directOffers"] if o["id"].startswith(MINE + "totalenergies") and o["pricing"].get("priceSelectionBasis"))
    return done, dict(out.held)


def marseille(doc, tariff):
    done = Counter()
    if "izivia_mamp_fr" not in tariff:
        return done
    t = tariff["izivia_mamp_fr"]
    for offer in doc["directOffers"]:
        if offer["provider"] != "IZIVIA MAMP direct" or offer["pricing"]["type"] != "kwh":
            raise ValueError("Marseille offer shape changed")
        offer["pricing"]["pricePerKwh"] = {"22kW AC": t["ac22"], "24kW DC": t["dc24"]}[offer["metadata"]["officialTariffClass"]]
        offer["metadata"]["officialPricePerKwhEur"] = offer["pricing"]["pricePerKwh"]
        done["izivia_mamp_fr"] += 1
    return done


def absent(doc, cards, register):
    """A brand offer whose name no register operator carries any more serves nobody: said in the report."""
    known, brand = {plain(r[5]) for r in register.rows}, samples(doc, {k for k in cards if k in ("fastned_fr", "bppulse_fr", "iecharge_fr", "pluginn_fr")})
    return {f"{x['card']}: brand_absent_from_register": 1 for x in brand if not known & {plain(n) for n in x["offer"]["operatorAliases"]}}


def update(path, doc, cards, register, taken=frozenset(), direct=None):
    """Pure and repeatable. Offers of every other operator stay byte for byte."""
    mine = {k: c for k, c in cards.items() if k in CARDS[path]}
    tariff = {k: c["tariff"] for k, c in mine.items()}
    if path == IZIVIA:
        return dict(marseille(doc, tariff)), {}
    done = in_place(doc, tariff)
    more, held = exact(doc, mine, register, taken, direct)
    return dict(done + more), {**held, **absent(doc, mine, register)}


def samples(doc, cards):
    """One offer per distinct price written from a card, with the price expected from the card itself."""
    known = {o: k for k, ids in (("fastned_fr", ("fastned-standard", "fastned-app", "fastned-gold")), ("iecharge_fr", ("iecharge-direct",)),
                                 ("bppulse_fr", ("bp-pulse-standard-0-44", "bp-pulse-rapid-45-149", "bp-pulse-ultra-150-400")),
                                 ("pluginn_fr", ("pluginn-direct", "pluginn-chargepass-basic", "pluginn-chargepass-intense"))) for o in ids}
    found = []
    for part in ("directOffers", "subscriptionOffers"):
        for offer in doc.get(part) or []:
            key = known.get(offer["id"]) or (offer["id"].removeprefix(MINE).split("-")[0] + "_fr" if offer["id"].startswith(MINE) else
                                             "izivia_mamp_fr" if offer["provider"] == "IZIVIA MAMP direct" else None)
            if key in cards:
                found.append({"card": key, "part": part, "offer": offer, **({"terms": ionity_terms(cards[key]["tariff"], offer)} if key == "ionity_fr" else {})})
    return found
