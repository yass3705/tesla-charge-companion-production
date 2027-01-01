"""Subscriptions one can buy in France, on every charging point they cover, in France and abroad.

A plan is only written on a point the application already knows, under one identifier in all countries: ticked once, it
applies everywhere. Its price comes from the page of its seller. Where that page gives a lowest price only (IONITY) or one
price per kind of charger (Allego, Fastned), the plan goes with the direct price it is published beside: a point with
another direct price is held, never guessed.
"""
import hashlib, json
from collections import Counter, defaultdict
import abroad_official_cards as abroad
import spain_official_cards as spain
import uk_official_cards as uk
from fr_latest_direct_sources import key as code_of, plain
from french_public_networks import pricing as engine_words

DATA = "runtime/data/v9/"
FOLDER = DATA + "network-plans/"
GERMANY, GERMAN_PLACES, ITALY_IONITY, FRANCE = DATA + "germany-offers.json", "snapshot-inputs/DE/all.json.gz", DATA + "italy-ionity-offers.json", DATA + "france-latest-direct-offers.json"
SWISS, FRENCH_PLACES = DATA + "switzerland-offers.json", DATA + "france-static/all.json.gz"
APP_ABROAD, APP_FRANCE = DATA + "electra-abroad/", "snapshot-inputs/FR/platforms/electra/"  # Prices shown by the Electra application.
INPUTS = (GERMANY, GERMAN_PLACES, ITALY_IONITY, FRANCE, APP_ABROAD, APP_FRANCE)
CARDS = {FOLDER: {"ionity_abroad_fr": "IONITY", "allego_fr": "Allego", "allego_de": "Allego", "allego_nl": "Allego"}}
ZONES = {"FR": "Europe/Paris", "BE": "Europe/Brussels", "CH": "Europe/Zurich", "DE": "Europe/Berlin", "ES": "Europe/Madrid", "GB": "Europe/London", "IT": "Europe/Rome",
         "LU": "Europe/Luxembourg", "NL": "Europe/Amsterdam", "PT": "Europe/Lisbon"}
MONEY = {"CH": "CHF", "GB": "GBP"}
ROW = lambda country: f"{country.lower()}-network-plans"
MOST = 60  # The application looks a point up inside its offer at every price: lists stay short.
NEAR = .0055  # A register rounds before or after tax: 0.6575 is the 0.66 of the page.

# Plans whose page is not read every day: price, page and day it was read by a person. A monthly fee is the one paid in France.
CHARGE_PASS = {"url": "https://cdn.group.renault.com/ren/fr/mobilize/offres_juillet2026.pdf", "readOn": "2027-01-01", "basic": {"FR": .647, "GB": .935, "DE": .774, "IT": .954, "ES": .721, "NL": .86, "BE": .82, "CH": .904},
               "intense": {"FR": .44, "GB": .52, "DE": .44, "IT": .54, "ES": .39, "NL": .47, "BE": .43, "CH": .54}}
VIANEO_MAX = {"url": "https://www.bevolt.com/fr-fr/automobile/actualites/actualites-recharge/326742-engie-vianeo-max-abonnement-charge-rapide-voiture-electrique/", "readOn": "2027-01-01", "kwh": .33}
ATLANTE_GO = {"ES": {"url": "https://atlante.energy/es/myatlante-app/", "readOn": "2027-01-02", "own": .36, "partners": .49},
              "PT": {"url": "https://atlante.energy/pt-pt/tarifas-de-energia/", "readOn": "2027-01-01", "fast": .54}}
ELECTRA = {"url": "https://www.go-electra.com/fr/electra-plus/", "readOn": "2027-01-01", "essential": .1, "smart": .2, "partners": .9}
# identifier: (name, monthly fee in France, or the card and plan that print it, what it covers)
PLANS = {
    "ionity-app": ("IONITY GO (application)", 0, "Bornes IONITY au tarif d’appel du pays"),
    "ionity-motion": ("IONITY Motion", ("ionity_fr", "motion"), "Bornes IONITY au tarif d’appel du pays · formule mensuelle actuelle, même abonnement dans toute l’Europe"),
    "ionity-power": ("IONITY Power", ("ionity_fr", "power"), "Bornes IONITY au tarif d’appel du pays · formule mensuelle actuelle, même abonnement dans toute l’Europe"),
    "fastned-gold": ("Fastned Gold", ("fastned_fr", "gold"), "Toutes les stations Fastned, même abonnement dans toute l’Europe"),
    "allego-plus": ("Allego Plus", 9.99, "Bornes Allego au tarif national, même abonnement dans toute l’Europe"),
    "atlante-go": ("Atlante Go", 9.99, "Atlante, Electra, Fastned et IONITY en France, en Espagne et en Italie"),
    "atlante-go-portugal": ("Atlante Go Portugal", 7.99, "Formule portugaise : un seul prix sur toutes les bornes rapides publiques du continent. L’offre vendue en France ne cite pas ce pays"),
    "electra-plus-essential": ("Electra+ Essentiel", 1.99, "Bornes Electra · −0,10 par kWh dans la monnaie du pays"),
    "electra-plus-smart": ("Electra+ Smart", 4.99, "Bornes Electra : −0,20 par kWh · Atlante, Fastned et IONITY : −10 % sur le prix de l’application Electra"),
    "pluginn-chargepass-basic": ("Plug Inn Charge Pass Basic", 0, "Bornes Plug Inn en France, bornes IONITY en Europe"),
    "pluginn-chargepass-intense": ("Plug Inn Charge Pass Intense", 5.99, "Bornes Plug Inn en France, bornes IONITY en Europe"),
    "engie-vianeo-max": ("ENGIE Vianeo Max", 9.99, "Bornes ENGIE Vianeo en France, autoroute comprise · frais de durée en plus"),
}
RENAMED = {"plans:PT:atlante-go"}  # Counted under another name since 2027-01-02.
NETWORKS = {"IONITY": "IONITY", "IONITY DIRECT": "IONITY", "FASTNED": "Fastned", "ALLEGO": "Allego", "ALLEGO DIRECT": "Allego", "ATLANTE IBERIA S L": "Atlante", "ENGIE VIANEO DIRECT": "ENGIE Vianeo"}
PARTNERS = {"ATLANTE", "FASTNED", "IONITY"}


def energies(pricing):
    """Every price per kWh of an offer."""
    groups = pricing.get("componentGroups") or [pricing]
    return [r["pricePerKwh"] for g in groups for r in g.get("rules") or [] if r.get("pricePerKwh") is not None]


def at_price(pricing, change):
    """The same offer, minute fees and hours included, with another price per kWh. None when its words are not known."""
    if pricing.get("type") not in ("rules", "component_groups") or not energies(pricing) or not all(energies(pricing)):
        return None
    out = json.loads(json.dumps(pricing))
    for group in out.get("componentGroups") or [out]:
        for rule in group["rules"]:
            if rule.get("pricePerKwh") is not None:
                rule["pricePerKwh"] = round(change(rule["pricePerKwh"]), 4)
    if "verifiedTimeBands" in out:
        if out["verifiedTimeBands"][0] != energies(pricing)[0]:
            return None
        out["verifiedTimeBands"][0] = energies(out)[0]
    return out


def words(terms, country):
    """The terms of a page in the words of the pricing engine, in the currency of the country."""
    out, money = abroad.engine_terms(terms, ZONES[country]), MONEY.get(country, "EUR")
    for rule in out["rules"]:
        rule["currency"] = money
    return out


def offered(docs, country):
    """Points of the networks in the served offers of their operator: one dict per offer."""
    for doc in docs:
        for o in doc.get("directOffers") or []:
            if net := NETWORKS.get(plain(o["provider"])):
                found = set(energies(o["pricing"]))
                yield {"net": net, "ids": o.get("evseIds") or [], "direct": found.pop() if len(found) == 1 else None, "offer": o}


def registered(country, load):
    """Points whose operator's price, or whose operator alone, comes from a register."""
    if country == "GB":
        [source] = [s for s in load(uk.STATIC)["sources"] if s["name"] == "IONITY"]
        prices = {t["id"]: [c["price"] for e in t["elements"] for c in e["price_components"] if c["type"] == "ENERGY"] for t in source["tariffs"]}
        for site in source["locations"]:
            for evse in site["evses"]:
                found = {p for c in evse["connectors"] for t in c["tariff_ids"] for p in prices[t]}
                yield {"net": "IONITY", "ids": [evse["uid"]], "direct": found.pop() if len(found) == 1 else None}
    elif country == "NL":  # No code for a point in this register: a station, a current and a power.
        for row in load(abroad.COUNTRIES["NL"][1]):
            if net := NETWORKS.get(plain(row[5])):
                for plug in row[8]:
                    found = {rule[5] for rule in plug[5]}
                    yield {"net": net, "station": f"NL:national:{row[0]}", "kind": plug[2], "kw": plug[3], "direct": found.pop() if len(found) == 1 else None}
    elif country in ("BE", "IT"):
        for p in abroad.points(country, load):
            net = NETWORKS.get(plain(p["operator"])) or ("Fastned" if plain(p["operator"]).startswith("FASTNED") else None)
            if net == "Fastned":  # One price per kWh in the country; the Italian register prints none.
                price = (p.get("prices") or [{}])[0].get("value") if p["priced"] else None
                yield {"net": net, "ids": [p["evse"]], "direct": abroad.cents(price) if price else None, "silent": country == "IT"}


def fast_points(load):
    """Portugal: one national network of payment, where the plan has one price on every public point of 50 kW and more."""
    for p in abroad.points("PT", load):
        if p["kind"] == "DC" and p["kw"] >= 50:
            yield p, p["at"][1] > -13  # The page prints the price of the mainland; the tax differs on the islands.


def app_offers(country, load):
    folder = APP_FRANCE if country == "FR" else f"{APP_ABROAD}{country}/"
    for tile in load(folder + "manifest.json")["tiles"]:
        yield from load(folder + tile["file"]).get("emspOffers") or []


class Plans:
    def __init__(self, country):
        self.country, self.found, self.held, self.proofs, self.bare = country, defaultdict(set), Counter(), {}, defaultdict(set)

    def add(self, plan, scope, pricing, url, day, proof):
        """scope: codes of points, or one (station, current, lowest, highest power)."""
        group = plan, json.dumps(pricing, sort_keys=True), url, day
        self.found[group] |= {scope} if isinstance(scope, tuple) else set(scope)
        self.proofs.setdefault(group, proof)

    def priced(self, plan, point, terms, url, day):
        scope = (point["station"], point["kind"], point["kw"], point["kw"]) if "station" in point else point["ids"]
        self.add(plan, scope, words(terms, self.country), url, day, {"terms": terms})

    def follow(self, plan, offer, change, url, day):
        """The plan takes its price off the offer of the same point, the rest unchanged."""
        pricing = at_price(offer["pricing"], change)
        if pricing is None:
            self.held[f"{plan}: words_not_known"] += 1
            return
        cuts = {round(a - b, 4) for a, b in zip(energies(offer["pricing"]), energies(pricing))}
        scope = offer.get("evseIds") or [(s, k, offer["minPowerKw"], offer["maxPowerKw"]) for s in offer["stationIds"] for k in offer["connectorKinds"]]
        for part in [scope] if offer.get("evseIds") else scope:
            self.add(plan, part, pricing, url, day, {"base": {**offer, "id": "base"}, "saving": cuts.pop() if len(cuts) == 1 else None})


def allego_price(card, point):
    """The price of the plan in the row whose kind, power and direct price are those of the point."""
    rows = [t for t in card["tariff"]["zones"]["all"] if t["kind"] == point["kind"] and t["over"] < point["kw"] <= t["upTo"] and {"plus", "direct"} <= set(t["prices"])
            and abs(t["prices"]["direct"]["kwh"] - (point["direct"] or 9)) < NEAR]
    return rows[0]["prices"]["plus"]["kwh"] if len(rows) == 1 and rows[0]["prices"]["plus"]["kwh"] < rows[0]["prices"]["direct"]["kwh"] else None


def powers(country, load):
    """code -> (current, power) when the register gives one only."""
    seen = defaultdict(set)
    if country == "FR":
        for row in load(FRENCH_PLACES):
            for g in row[8]:
                for evse in g[6]:
                    seen[code_of(evse)].add((g[2], g[3]))
    else:
        for site in load(GERMAN_PLACES)["sites"]:
            for evse, plug in (site.get("nativeConnectorProfiles") or {}).items():
                seen[code_of(evse)].add((plug["kind"], plug["powerKw"]))
    return {code: next(iter(found)) for code, found in seen.items() if len(found) == 1}


def write(country, cards, load, spanish):
    """Every plan of one country. `load`: the files as they will be served. `spanish`: the offers of the Spanish register."""
    out, day = Plans(country), lambda key: cards[key]["fetchedAt"][:10]
    docs = {"FR": [FRANCE], "DE": [GERMANY], "CH": [SWISS], "IT": [ITALY_IONITY], "BE": [abroad.COUNTRIES["BE"][0]], "PT": [abroad.COUNTRIES["PT"][0]]}.get(country, [])
    points = [*offered(spanish() if country == "ES" else map(load, docs), country), *registered(country, load)]
    own = cards.get("ionity_abroad_fr", {"tariff": {}})["tariff"].get(country)
    gold = cards.get("fastned_fr", {"tariff": {}})["tariff"].get(country)
    allego = cards.get(f"allego_{country.lower()}") if country in ("FR", "DE", "NL") else None  # Elsewhere written with the card itself.
    sizes = powers(country, load) if allego and country != "NL" else {}
    for p in points:
        n = 1 if "station" in p else len(p["ids"])
        if p["net"] == "IONITY":
            if country in CHARGE_PASS["basic"]:
                for who in ("basic", "intense"):
                    out.priced(f"pluginn-chargepass-{who}", p, {"kwh": CHARGE_PASS[who][country], "afterUnknown": True}, CHARGE_PASS["url"], CHARGE_PASS["readOn"])
            if own and country != "FR":  # The French points are written with the French card, which knows both grids.
                if p["direct"] is None or abs(p["direct"] - own["direct"]) >= NEAR:
                    out.held["ionity: price_above_the_lowest_of_the_country"] += n
                    continue
                late = {"afterMinutes": own["late"]["afterMinutes"], "eurPerMinute": own["late"]["perMinute"], "maximumEur": own["late"]["maximum"]}
                for who, kwh in (("app", own["app"]), *((k, v["kwh"]) for k, v in own["plans"].items())):
                    out.priced(f"ionity-{who}", p, {"kwh": kwh, "late": [late], "startedBetween": own["late"]["startedBetween"]}, cards["ionity_abroad_fr"]["url"], day("ionity_abroad_fr"))
        elif p["net"] == "Fastned" and gold and country not in ("FR", "CH", "GB"):  # Those three are written with the card itself.
            if p.get("silent"):
                out.bare["Fastned", gold["direct"]] |= set(p["ids"])
            elif p["direct"] is None or abs(p["direct"] - gold["direct"]) >= NEAR:
                out.held["fastned: another_direct_price"] += n
                continue
            out.priced("fastned-gold", p, {"kwh": gold["gold"]}, cards["fastned_fr"]["url"], day("fastned_fr"))
        elif p["net"] == "Allego" and allego:
            if "station" in p:
                if (kwh := allego_price(allego, p)) is None:
                    out.held["allego-plus: not_the_national_price"] += 1
                else:
                    out.priced("allego-plus", p, {"kwh": kwh, "afterUnknown": True}, allego["url"], day(f"allego_{country.lower()}"))
                continue
            for evse in p["ids"]:
                kind, kw = sizes.get(code_of(evse), (None, 0))
                if (kwh := allego_price(allego, {**p, "kind": kind, "kw": kw})) is None:
                    out.held["allego-plus: not_the_national_price"] += 1
                else:
                    out.follow("allego-plus", {**p["offer"], "evseIds": [evse]}, lambda _: kwh, allego["url"], day(f"allego_{country.lower()}"))
        elif p["net"] == "ENGIE Vianeo" and country == "FR":
            if p["direct"] is None or p["direct"] <= VIANEO_MAX["kwh"]:
                out.held["engie-vianeo-max: no_saving"] += n
            else:
                out.follow("engie-vianeo-max", p["offer"], lambda _: VIANEO_MAX["kwh"], VIANEO_MAX["url"], VIANEO_MAX["readOn"])
        elif p["net"] == "Atlante" and country == "ES":
            go = ATLANTE_GO["ES"]
            if p["direct"] is None or p["direct"] <= go["own"]:
                out.held["atlante-go: no_saving"] += n
            else:
                out.follow("atlante-go", p["offer"], lambda _: go["own"], go["url"], go["readOn"])
    if country == "PT":
        go = ATLANTE_GO["PT"]
        for p, mainland in fast_points(load):
            if mainland:
                out.priced("atlante-go-portugal", {"ids": [p["evse"]]}, {"kwh": go["fast"], "afterUnknown": True}, go["url"], go["readOn"])
            else:
                out.held["atlante-go-portugal: other_tax"] += 1
    if country not in ("GB", "PT"):
        for offer in app_offers(country, load):
            who, n = plain((offer.get("metadata") or {}).get("cpo")), len(offer.get("evseIds") or [0])
            if who == "ELECTRA" and country != "FR":  # In France the application takes the plan off the direct price itself.
                if min(energies(offer["pricing"]), default=0) <= ELECTRA["smart"]:
                    out.held["electra-plus: price_not_understood"] += n
                    continue
                for plan in ("essential", "smart"):
                    out.follow(f"electra-plus-{plan}", offer, lambda p, cut=ELECTRA[plan]: p - cut, ELECTRA["url"], ELECTRA["readOn"])
            elif who in PARTNERS:
                out.follow("electra-plus-smart", offer, lambda p: p * ELECTRA["partners"], ELECTRA["url"], ELECTRA["readOn"])
            if who in {"ELECTRA", "FASTNED", "IONITY"} and country == "ES":
                go = ATLANTE_GO["ES"]
                if energies(offer["pricing"]):
                    out.follow("atlante-go", {**offer, "pricing": words({"kwh": .5, "afterUnknown": True}, "ES")}, lambda _: go["partners"], go["url"], go["readOn"])
    return out


def fee(plan, cards):
    source = PLANS[plan][1]
    if not isinstance(source, tuple):
        return source
    tariff = (cards.get(source[0]) or {}).get("tariff") or {}
    return tariff["FR"]["goldMonthly"] if source[0] == "fastned_fr" and tariff else tariff["plans"][source[1]]["monthlyEur"] if tariff else None


def build(country, cards, load, spanish=None):
    """(served document, points of each plan, held, one proof per price)."""
    out, money = write(country, cards, load, spanish), MONEY.get(country, "EUR")
    doc, done, proofs = {"schemaVersion": 1, "country": country, "directOffers": [], "subscriptionOffers": [], "emspOffers": []}, Counter(), []
    common = {"currency": money, "countries": [country], "priority": 127, "directOperatorOnly": True}
    for (plan, pricing, url, day), scope in sorted(out.found.items()):
        name, _, covers = PLANS[plan]
        digest = hashlib.sha256(json.dumps([plan, pricing, url]).encode()).hexdigest()[:12]
        base = {**common, "provider": name, "selectionId": plan, "subscriptionId": plan, "monthlyFeeEur": fee(plan, cards), "source": url, "pricing": json.loads(pricing),
                "metadata": {"channel": "subscription", "verified": True, "subscriptionName": name, "coverageNote": covers, "validationDate": day, "timeZone": ZONES[country]}}
        groups = defaultdict(set)
        for x in scope:
            groups[x[1:] if isinstance(x, tuple) else ()].add(x[0] if isinstance(x, tuple) else x)
        done[plan] += len(scope)
        first = None
        for at, members in sorted(groups.items()):
            members = sorted(members)
            for i in range(0, len(members), MOST):
                made = {"id": f"network-plan:{country}:{plan}:{digest}{'-' + '-'.join(map(str, at[:2])) if at else ''}-{i // MOST}", **base}
                if at:
                    made.update(verifiedScope="exact_station", connectorKinds=[at[0]], minPowerKw=at[1], maxPowerKw=at[2], stationIds=members[i:i + MOST])
                else:
                    made.update(verifiedScope="exact_evse", evseIds=members[i:i + MOST])
                doc["subscriptionOffers"].append(made)
                first = first or made
        proofs.append({"card": "register_plans", "part": "subscriptionOffers", "offer": first, **out.proofs[plan, pricing, url, day]})
    for (name, kwh), members in out.bare.items():
        terms, members = {"kwh": kwh}, sorted(members)
        doc["directOffers"].append({"id": f"network-plan:{country}:{name.lower()}-direct", **common, "provider": f"{name} direct", "source": cards["fastned_fr"]["url"], "pricing": words(terms, country),
                                    "metadata": {"channel": "operator_direct_card", "timeZone": ZONES[country], "lastCheckedAt": cards["fastned_fr"]["fetchedAt"]}, "verifiedScope": "exact_evse", "evseIds": members})
        proofs.append({"card": "register_plans", "part": "directOffers", "offer": doc["directOffers"][-1], "terms": terms})
    twice = Counter((o["subscriptionId"], x, *o.get("connectorKinds", []), o.get("minPowerKw")) for o in doc["subscriptionOffers"] for x in o.get("evseIds") or o["stationIds"])
    if twice and twice.most_common(1)[0][1] > 1:
        raise ValueError(f"two prices of one plan at one point: {twice.most_common(3)}")
    return doc, {f"plans:{country}:{k}": v for k, v in done.items()}, dict(out.held), proofs


def one_name(doc, cards):
    """Plans written by other steps under several identifiers: one name, one identifier, the one used in the other countries."""
    for o in doc.get("subscriptionOffers") or []:
        ident = o.get("selectionId") or o.get("subscriptionId") or ""
        new, name = ("atlante-go", "Atlante Go") if ident == "atlante_go" else ("move-comfort", "MOVE comfort") if ident.endswith(":Move comfort") else ("fastned-gold", "Fastned Gold") if ident == "fastned-gold" else (None, None)
        if new:
            o["selectionId"] = new
            o["metadata"]["subscriptionName"] = name
            if new == "fastned-gold" and fee(new, cards) is not None:
                o["monthlyFeeEur"] = fee(new, cards)  # The one paid in France.


def settle(cards, load, spanish):
    """(files to publish, points of each plan, held, proofs, countries)."""
    files, counts, held, proofs = {}, {}, {}, []
    for country in ZONES:
        doc, done, missed, found = build(country, cards, load, spanish)
        counts.update(done)
        proofs += found
        held[FOLDER + country] = missed
        if doc["subscriptionOffers"]:
            files[f"{FOLDER}{country}.json"] = doc
    return files, counts, held, proofs


def add_routes(registry, countries):
    rows = [{"id": ROW(c), "label": f"Subscriptions sold in France: points of {c}", "adapter": "direct-offer-json", "path": (FOLDER + c + ".json").removeprefix("runtime/"), "countries": [c], "capabilities": ["tariff", "subscription"],
             "priority": {"tariff": 127}, "refresh": "daily", "active": True, "optional": True, "policy": "Price of the plan on the page of its seller; only on points already served, beside the direct price it is published with."} for c in countries]
    return {**registry, "sources": [*(s for s in registry["sources"] if s.get("id") not in {r["id"] for r in rows}), *rows]}
