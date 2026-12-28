"""One small compiler per French operator source.

Each compiler turns the newest verified Data Lab extraction into prices for exact EVSE codes of the
national register. Whatever the published text does not settle (power between two bands, unclear fee,
free charging, several prices) is held and counted, never guessed.
"""
import gzip, json, math, re, sys, unicodedata
from collections import Counter, defaultdict
import freshmile_tariffs, irve_price_texts, izivia_map
import qualicharge_networks as declared

DAY = {"scope": "allDay", "start": "00:00", "end": "24:00", "currency": "EUR"}


class Held(ValueError):
    """The published tariff does not settle this charging point."""


def key(evse):
    return re.sub(r"[^A-Z0-9]", "", str(evse).upper())


def plain(text):
    bare = "".join(c for c in unicodedata.normalize("NFKD", str(text)) if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]+", " ", bare.upper()).strip()


def load(raw):
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def kwh(value):
    if type(value) not in (int, float) or not 0.05 <= value <= 1.5:
        raise ValueError(f"energy price out of range: {value}")
    return value


def money(value, top=5):
    if type(value) not in (int, float) or not 0 < value <= top:
        raise ValueError(f"fee out of range: {value}")
    return value


def energy(price, **fields):
    return {"type": "rules", "timeZone": "Europe/Paris", "rules": [{**DAY, "pricePerKwh": kwh(price), **fields}]}


def minute(clock):
    hour, mins = map(int, clock.split(":"))
    return hour * 60 + mins


def after(pricing, free, per_minute, window=None, until=None):
    """Connected minutes after a published threshold, optionally inside a local time window."""
    rule = pricing["rules"][0]
    money(per_minute)
    if window is None and until is None:
        rule.update(connectedTimeFreeMinutes=free, connectedTimePerMinuteAfterFreeEur=per_minute)
        return pricing
    a, b = (minute(x) for x in window) if window else (0, 1440)
    rule.update(afterMinutesRate=per_minute, afterMinutesThreshold=free, afterMinutesComponent="CONNECTED_TIME")
    flat = rule.pop("sessionFeeEur", 0)
    if flat:
        rule["connectionFee"] = flat
    pricing["verifiedTimeBands"] = [rule["pricePerKwh"], [[a, b, free * 60, round(per_minute * 60, 4), until and until * 60]], flat]
    return pricing


def parked(pricing, grace, per_minute, exempt=None):
    """Minutes still connected after the end of charging."""
    pricing["postChargeFee"] = {"eurPerMinute": money(per_minute), "graceMinutes": grace}
    if exempt:
        pricing["postChargeFee"]["exemptLocalWindows"] = [{"start": exempt[0], "end": exempt[1]}]
    return pricing


def span(text):
    match = re.fullmatch(r"(\d\d:\d\d)-(\d\d:\d\d)", text or "")
    if not match:
        raise ValueError("unreadable time window")
    return match.groups()


class Register:
    """Exact EVSE codes of the national register, with every spelling in use."""

    def __init__(self, rows, elsewhere=()):
        # elsewhere: codes the operator's official page already prices in another served file.
        self.elsewhere = {key(e) for e in elsewhere}
        self.rows, self.points = rows, defaultdict(lambda: {"ids": set(), "powers": set(), "kinds": set(), "rows": {}})
        for row in rows:
            for group in row[8]:
                for evse in group[6]:
                    point = self.points[key(evse)]
                    point["ids"].add(evse), point["kinds"].add(group[2]), point["powers"].add((group[2], group[3]))
                    point["rows"][row[0]] = row

    def scope(self, test):
        for code, point in sorted(self.points.items()):
            rows = list(point["rows"].values())
            if all(test(row, code) for row in rows):
                yield code, point, rows


class Result:
    def __init__(self, register):
        self.register, self.prices, self.held = register, defaultdict(dict), Counter()

    def add(self, code, channel, pricing, checked):
        self.prices[channel][code] = (json.dumps(pricing, sort_keys=True), checked)

    def exact(self, evse, pricing, checked, channel="direct"):
        code = key(evse)
        if code not in self.register.points:
            self.held["evse_absent_from_register"] += 1
        elif code in self.prices[channel] and self.prices[channel][code][0] != json.dumps(pricing, sort_keys=True):
            self.prices[channel][code] = None
        elif self.prices[channel].get(code, 0) is not None:
            self.add(code, channel, pricing, checked)

    def grid(self, scope, price, checked):
        """Apply a published power grid; every connector of one EVSE must fall in the same band."""
        for code, point, rows in scope:
            try:
                offers = {json.dumps(price(kind, power, rows), sort_keys=True) for kind, power in point["powers"]}
            except Held as reason:
                self.held[str(reason)] += 1
                continue
            if len(offers) != 1:
                self.held["connectors_in_different_bands"] += 1
                continue
            for channel, pricing in json.loads(offers.pop()).items():
                self.add(code, channel, pricing, checked)

    def close(self):
        for channel, codes in self.prices.items():
            for code in [c for c, v in codes.items() if v is None]:
                del codes[code]
                self.held["conflicting_prices"] += 1
        return self


def official(doc, dataset, field="dataset"):
    if doc.get(field) != dataset or doc.get("country") != "FR":
        raise ValueError(f"{dataset} source contract changed")
    # Fixed grids keep their first date while unchanged; the refresh date is the last check of the page.
    return max(d for d in (doc.get("generatedAt"), doc.get("retrievedAt"), doc.get("date"), (doc.get("refresh") or {}).get("refreshedAt")) if d)


LM_NETWORKS = {"yes55", "loadstations", "reveo", "mobisdec"}
LM_ON_OFFICIAL_PAGES = {"reveo", "mobisdec"}


def precise(doc):
    """The brand-wide offers of these networks gave way to exact points at the price of the official page (french_public_networks.py)."""
    return {**doc, "directOffers": [o for o in doc["directOffers"] if o["metadata"]["tenant"] not in LM_ON_OFFICIAL_PAGES or o.get("evseIds")]}


def loaded(doc, served):
    """LoadMotion publishes complete offers. A network that vanished or shrank keeps its served offers."""
    offers = doc["directOffers"]
    if doc.get("mode") != "verified_loadmotion_direct" or doc.get("country") != "FR" or doc.get("subscriptionOffers"):
        raise ValueError("LoadMotion source contract changed")
    if len({o["id"] for o in offers}) != len(offers) or any(not o["id"].startswith("loadmotion-") or o["currency"] != "EUR" for o in offers):
        raise ValueError("LoadMotion offers invalid")
    of = lambda rows, name: [o for o in rows if o["metadata"]["tenant"] == name]
    size = lambda rows: (len(rows), len({e for o in rows for e in o.get("evseIds") or []}))
    if {o["metadata"]["tenant"] for o in offers} - LM_NETWORKS:
        raise ValueError("LoadMotion network unknown")
    offers, old_offers = precise(doc)["directOffers"], precise(served)["directOffers"]
    merged, kept = [], []
    for name in sorted(LM_NETWORKS):
        new, old = of(offers, name), of(old_offers, name)
        if any(n < 0.8 * o for n, o in zip(size(new), size(old))):
            kept.append(name)
        merged += old if name in kept else new
    if len(kept) == len(LM_NETWORKS):
        raise ValueError("every LoadMotion network shrank")
    return {**doc, "directOffers": merged}, kept


def allego(files, out):
    doc = load(files["allego_direct_stations_france.json.gz"])
    if doc["matchPolicy"].get("exactEvseIdFirst") is not True or doc["matchPolicy"].get("operatorMustBeAllego") is not True:
        raise ValueError("Allego source contract changed")
    for station in doc["stations"]:
        for evse in station["evses"]:
            if evse["rankableDirect"] is not True or evse["feeModelExact"] is not True or evse.get("specialTariff"):
                out.held["not_rankable_at_source"] += 1
                continue
            pricing, fee = energy(evse["directEurPerKwh"]), evse["feePolicy"] or {}
            if fee.get("type") == "idle_after_charging" and fee.get("onlyAfterChargingStops") is True:
                pricing["rules"][0].update(afterMinutesRate=money(fee["ratePerMinuteEur"]), afterMinutesThreshold=fee["notBeforeSessionMinute"],
                                           afterMinutesComponent="PARKING_TIME")
            elif fee.get("type") == "connection_overstay" and len(fee["activeTimeWindows"]) == 1:
                window = fee["activeTimeWindows"][0]
                after(pricing, fee["startAfterSessionMinutes"], fee["ratePerMinuteEur"], (window["start"], window["end"]), fee["endAfterSessionMinutes"])
            elif fee:
                out.held["unknown_fee"] += 1
                continue
            out.exact(evse["evseId"], pricing, doc["generatedAt"])


def ozecar(files, out):
    doc = load(files["ozecar-france-current.json.gz"])
    for record in doc["records"]:
        parts = Counter(c["unit"] for c in record.get("directTariff") or [])
        # The collector only keeps an amount without unit when the page calls it a fee.
        if record["rankableDirect"] is not True or parts["kwh"] != 1 or set(parts) - {"kwh", None} or parts[None] > 1:
            out.held["time_component_not_settled" if parts["min"] else "not_rankable_at_source"] += 1
            continue
        values = {c["unit"]: c["value"] for c in record["directTariff"]}
        out.exact(record["evseKey"], energy(values["kwh"], **({"sessionFeeEur": money(values[None])} if None in values else {})), doc["generatedAt"])


def greenspot(files, out):
    doc = load(files["greenspot-france-current.json.gz"])
    for record in doc["records"]:
        tariff = record["directTariff"] or {}
        slots = tariff.get("timeslots") or []
        items = {i["type"]: i["price"] for i in slots[0]["tariffItems"]} if len(slots) == 1 else {}
        if tariff.get("free"):
            out.held["announced_free"] += 1
        elif (record["match"] != "exact_irve_evse" or tariff.get("currency") != "EUR" or tariff.get("exclServiceProviderCosts") is not False or len(slots) != 1
                or slots[0]["always"] is not True or not items.get("kwh") or set(items) - {"kwh", "start", "minute", "minute_parking"}
                or len(items) != len(slots[0]["tariffItems"])):
            out.held["time_slots_not_settled"] += 1
        else:
            pricing = energy(items["kwh"], **({"sessionFeeEur": money(items["start"])} if items.get("start") else {}))
            if items.get("minute"):
                pricing["rules"][0]["chargingTimePerMinuteEur"] = money(items["minute"])
            if items.get("minute_parking"):
                parked(pricing, 0, items["minute_parking"])
            out.exact(record["evseKey"], pricing, doc["generatedAt"])


def waat(files, out):
    doc = load(files["waat_monta_direct_tariffs_france.json.gz"])
    if doc["scope"].get("directCpoOnly") is not True or doc["scope"].get("roamingIncluded") is not False or doc["operator"] != "WAAT":
        raise ValueError("WAAT source contract changed")
    for station in doc["stations"]:
        groups = station["rankableGroups"]
        if (station["rankableDirect"] is not True or len(station["distinctRankablePricesEur"]) != 1 or len(groups) != len(station["montaGroups"])
                or any(g["distanceM"] > 10 or g["dynamicPricing"] is not False for g in groups)):
            out.held["station_price_not_unique"] += 1
            continue
        for evse in station["evseIds"]:
            out.exact(evse, energy(station["distinctRankablePricesEur"][0]), doc["generatedAt"])


def ubitricity(files, out):
    doc = load(files["france-ubitricity-offers.json"])
    if doc["mode"] != "verified_ubitricity_direct_payg" or doc["policy"].get("roamingExcluded") is not True:
        raise ValueError("Ubitricity source contract changed")
    for offer in doc["directOffers"]:
        [rule] = offer["pricing"]["rules"]
        if offer["verifiedScope"] != "exact_evse" or set(offer["pricing"]) != {"type", "rules"} or rule["scope"] != "allDay":
            raise ValueError("Ubitricity price contract changed")
        for evse in offer["evseIds"]:
            out.exact(evse, energy(rule["pricePerKwh"], sessionFeeEur=money(rule["sessionFeeEur"])), doc["generatedAt"])


def te63(files, out):
    doc = load(files["chargezy_te63_official_france.json"])
    checked, grid = official(doc, "chargezy-te63-official-direct-france"), doc["officialNonSubscriberGrid"]

    def price(kind, power, rows):
        band = grid["normalACUpTo22kVA" if kind == "AC" and power <= 22 else "normalDCUpTo25kW" if kind == "DC" and power <= 25
                    else "rapidAC43kVA_or_DC50kW" if (kind, power) in {("AC", 43), ("DC", 50)} else hold("power_outside_grid")]
        if any("COUSTILLE" in (r[1] + str(r[2])).upper() for r in rows):
            hold("special_site_tariff")
        pricing = energy(band["energyEurPerKwh"], sessionFeeEur=money(band["sessionFeeEur"]))
        return {"direct": parked(pricing, band["postChargeAfterMinutes"], band["postChargeEurPerMinute"], span(band["waived"]) if band.get("waived") else None)}
    out.grid(out.register.scope(lambda r, c: c.startswith("FRS63") and "TE 63" in str(r[10])), price, checked)


def hold(reason):
    raise Held(reason)


def sdey(files, out):
    doc = load(files["sdey_official_yonne.json"])
    checked, grid, member = official(doc, "sdey-official-yonne"), doc["operatorDirect"], doc["membership"]["departmentalSubscription"]

    def price(kind, power, rows):
        name = "normalBelow25Kw" if power < 25 else "ultraRapidAbove100Kw" if power > 100 else "rapidAbove25Kw" if power > 25 else hold("power_between_bands")
        band = grid[name]
        fee = band["connectedWithoutConsumptionFee"]
        if fee["basis"] != "connected_without_energy_consumption":
            raise ValueError("SDEY fee changed")
        return {channel: parked(energy(value), fee["graceMinutes"], fee["eurPerMinute"])
                for channel, value in (("direct", band["eurPerKwh"]), ("abonnement", member[name + "EurPerKwh"]))}
    out.grid(out.register.scope(lambda r, c: r[10] == "371__SDEY"), price, checked)
    return {"abonnement": member["eurPerMonth"]}


def sied70(files, out):
    doc = load(files["sied70_official_haute_saone.json"])
    checked, grid, member = official(doc, "sied70-official-haute-saone"), doc["operatorDirect"], doc["membership"]["departmentalSubscription"]

    def price(kind, power, rows):
        fast = power >= 50
        band = grid["rapid50KwOrMore" if fast else "acceleratedBelow50Kw"]
        fee = band["postChargeFee"]
        if fee["basis"] != "after_charge_end_while_connected":
            raise ValueError("SIED70 fee changed")
        exempt = span(fee["exemptWindow"]) if fee.get("exemptWindow") else None
        return {channel: parked(energy(value), fee["graceMinutes"], fee["eurPerMinute"], exempt) for channel, value in
                (("direct", band["eurPerKwh"]), ("abonnement", member["derivedRapidEurPerKwh" if fast else "derivedAcceleratedEurPerKwh"]))}
    out.grid(out.register.scope(lambda r, c: r[10] == "374__SIED70"), price, checked)
    return {"abonnement": member["eurPerMonth"]}


def siceco(files, out):
    doc = load(files["siceco_cotedor_official.json"])
    checked, grid = official(doc, "siceco-cotedor-official-france"), doc["operatorDirect"]
    if grid["sessionRules"]["billingPeriodHours"] != 12:
        raise ValueError("SICECO billing period changed")

    def price(kind, power, rows):
        band = grid["normalUpTo22Kva" if power <= 22 else "rapidUpTo50Kva" if power <= 50 else hold("power_outside_grid")]
        if band["timeComponentBasis"] != "connected_duration":
            raise ValueError("SICECO time basis changed")
        return {"direct": energy(band["eurPerKwh"], pricePerMinute=money(band["eurPerMinute"]), connectedTimeBlockMinutes=720,
                                 connectedTimeBlockEur=money(band["fixedFeeEurPer12Hours"]), connectedTimeBlockRounding="started_block")}
    out.grid(out.register.scope(lambda r, c: r[10] == "372__SICECO"), price, checked)


def syded(files, out):
    doc = load(files["syded_doubs_official.json"])
    checked, grid = official(doc, "syded-doubs-official-france"), doc["operatorDirect"]

    def price(kind, power, rows):
        band = grid[{22: "accelerated22Kw", 50: "rapid50Kw", 100: "rapid100Kw"}.get(power) or hold("power_outside_grid")]
        fee = band["connectionDurationFee"]
        if fee["basis"] != "connected_duration_after_threshold":
            raise ValueError("SYDED fee changed")
        return {"direct": after(energy(band["eurPerKwh"]), fee["thresholdMinutes"], fee["eurPerMinute"])}
    out.grid(out.register.scope(lambda r, c: r[10] == "375__SYDED"), price, checked)


def tde90(files, out):
    doc = load(files["tde90_belfort_official.json"])
    checked, grid = official(doc, "tde90-belfort-official-france"), doc["operatorDirect"]

    def price(kind, power, rows):
        band = grid[{22: "accelerated22Kw", 50: "rapid50Kw", 100: "ultraRapid100Kw"}.get(power) or hold("power_outside_grid")]
        fee = band["connectionTimeFee"]
        if fee["basis"] != "connection_time":
            raise ValueError("TDE90 fee changed")
        # Published as a night exemption: the fee runs in the complementary day window.
        day = span(fee["nightWindow"])[::-1] if fee.get("nightTimeFeeWaived") else None
        return {"direct": after(energy(band["eurPerKwh"]), fee["freeMinutes"], fee["eurPerMinuteAfter"], day)}
    out.grid(out.register.scope(lambda r, c: r[10] == "376__TDE90"), price, checked)


def eborn(files, out):
    doc = load(files["eborn_official_france.json"])
    checked, direct = official(doc, "eborn-official-france-regional"), doc["operatorDirect"]
    fee, bands = doc["fees"]["postCharge"], direct["powerBands"]
    if fee["graceMinutesAfterChargeEnd"] != 30 or fee["acceleratedOnlyBetween0800And2000"] is not True or set(bands) != {"acceleratedUpTo25Kw", "fastAbove25To60Kw", "ultraFastAbove60Kw"}:
        raise ValueError("eborn fees changed")

    def price(kind, power, rows):
        # Official rule: a lower-power Type 2 socket of a fast station follows the fast price.
        top = max(g[3] for r in rows for g in r[8])
        name = "acceleratedUpTo25Kw" if top <= 25 else "fastAbove25To60Kw" if top <= 60 else "ultraFastAbove60Kw"
        band, exempt = bands[name], ("20:00", "08:00") if name == "acceleratedUpTo25Kw" else None
        return {channel: parked(energy(band[value], energyRounding="started_kwh"), 30, band[idle], exempt) for channel, value, idle in
                (("direct", "nonSubscriberEurPerKwh", "postChargeNonSubscriberEurPerMinute"), ("alacarte", "aLaCarteEurPerKwh", "postChargeSubscriberEurPerMinute"))}
    out.grid(out.register.scope(lambda r, c: c.startswith("FREBN")), price, checked)
    return {"alacarte": round(direct["subscriptionPlans"]["aLaCarte"]["feeEurPerYear"] / 12, 4)}


def interparking(files, out):
    doc = load(files["interparking_tariff_rules_france.json"])
    checked, tariff = official(doc, "Interparking France", "operator"), doc["directTariff"]
    if tariff["activationFeeEur"] != 0 or tariff["connectionFeeEur"] != 0:
        raise ValueError("Interparking fees changed")
    # Pcard: free account, no subscription, its own published price since the page redesign of December 2026.
    prices, card = {"direct": energy(tariff["eurPerKwh"])}, doc.get("pcardTariff")
    if card:
        if card["monthlyFeeEur"] != 0 or card["activationFeeEur"] != 0 or card["connectionFeeEur"] != 0:
            raise ValueError("Interparking Pcard terms changed")
        prices["pcard"] = energy(card["eurPerKwh"])
    out.grid(out.register.scope(lambda r, c: r[5] == "INTERPARKING FRANCE" and c.startswith("FRITP") or c.startswith("FRIPK") and r[1].upper().startswith("INTERPARKING")), lambda *_: prices, checked)
    return {"pcard": 0} if card else {}


EXCEPTION_CITIES = {"Biarritz": (43.4832, -1.5586), "Nevers": (46.9896, 3.1590), "Saint-Germain-en-Laye": (48.8989, 2.0938), "Tours": (47.3941, 0.6848)}


def indigo(files, out):
    doc = load(files["indigo_recharge_official_france.json"])
    checked, direct = official(doc, "indigo-recharge-official-france"), doc["operatorDirect"]
    tariff = direct["publicTariff"]
    if set(direct["explicitCityExceptions"]["cities"]) != set(EXCEPTION_CITIES):
        raise ValueError("Indigo exception cities changed")

    def price(kind, power, rows):
        for r in rows:
            if any(math.hypot(r[3] - lat, (r[4] - lon) * math.cos(math.radians(lat))) * 111.195 < 6 for lat, lon in EXCEPTION_CITIES.values()):
                hold("city_with_its_own_tariff")
        pricing = energy(tariff["eurPerKwh"], sessionFeeEur=money(tariff["sessionFeeEur"]))
        return {"direct": after(pricing, tariff["overstay"]["startsAfterHours"] * 60, tariff["overstay"]["eurPerMinute"])}
    out.grid(out.register.scope(lambda r, c: r[5] == "GROUPE INDIGO" and c.startswith("FRPKG")), price, checked)


def stations_e(files, out):
    doc = load(files["stations_e_tariff_rules_france.json"])
    checked, offers, fee = official(doc, "STATIONS-E", "operator"), doc["offers"], doc["postChargeParking"]
    # "Tout kWh entamé est dû": published on the price page, read since December 2026.
    started = {"energyRounding": "started_kwh"} if doc.get("energyRounding") == "started_kwh" else {}

    def price(kind, power, rows):
        name = ("ac22OrDc24EurPerKwh" if (kind, power) == ("AC", 22) or kind == "DC" and 24 <= power <= 25 else
                "dc50EurPerKwh" if kind == "DC" and 47 <= power <= 50 else hold("power_outside_grid"))
        exempt = span(fee["ac22ExemptWindowLocal"]) if kind == "AC" else None
        prices = {"direct": doc["directPayment"], "badge": offers["badgeUniversal"], "express": offers["expressE"], "access": offers["accessE"]}
        return {channel: parked(energy(p[name], **started), fee["graceMinutes"], fee["eurPerMinuteAfterGrace"], exempt) for channel, p in prices.items()}
    out.grid(out.register.scope(lambda r, c: r[5] == "STATIONS-E" and r[10] == "STATIONS-E" and c.startswith("FRSE1")), price, checked)
    return {"badge": offers["badgeUniversal"]["monthlyFeeEur"], "express": offers["expressE"]["monthlyFeeEur"], "access": offers["accessE"]["monthlyFeeEur"]}


def seolis(files, out):
    doc = load(files["seolis_alterbase_tariff_rules_france_2026.json"])
    checked, one, member = official(doc, "SEOLIS", "operator"), doc["occasional"], doc["subscriber"]

    def price(kind, power, rows):
        name = "acBelow24KwEurPerKwh" if kind == "AC" and power < 24 else "dcBelow24KwEurPerKwh" if kind == "DC" and power < 24 else \
            "dcAbove25KwEurPerKwh" if kind == "DC" and power > 25 else hold("power_between_bands")
        return {"direct": energy(one[name], sessionFeeEur=money(one["sessionFeeEur"])), "abonnement": energy(member[name])}
    out.grid(out.register.scope(lambda r, c: r[5] == "SEOLIS" and c.startswith("FRA79")), price, checked)
    return {"abonnement": round(member["annualSubscriptionEur"] / 12, 4)}


def ouest_charge(files, out):
    doc = load(files["ouestcharge_official_france.json"])
    checked, direct = official(doc, "ouestcharge-official-france-regional"), doc["operatorDirect"]
    if doc["billing"]["overstayBasis"] != "connection_time":
        raise ValueError("Ouest Charge billing basis changed")
    network = {"SYDELA": "44", "SIEML": "49"}

    def price(kind, power, rows):
        [owner] = {r[10] for r in rows}
        name = "normal" if kind == "AC" and power <= 22 else "fast" if 43 <= power <= 50 else hold("power_outside_grid")
        band = direct["departments"][network[owner]][name]
        if band.get("overstayCapEur"):
            hold("capped_fee")
        pricing = energy(band["eurPerKwh"], sessionFeeEur=money(direct["nonSubscriberSessionFeeEur"]))
        return {"direct": after(pricing, band["overstayAfterMinutes"], band["overstayEurPerMinute"], span(band["overstayWindow"]))}
    # The other departments have several competing grids or no identified network in the register.
    out.grid(out.register.scope(lambda r, c: r[10] in network and r[1].startswith("OuestCharge")), price, checked)


def alize(files, out):
    doc = load(files["alize_toulouse_official.json"])
    checked, band = official(doc, "alize-toulouse-official"), doc["operatorDirect"]["alizeLibertePublic"]["normalBelow22Kw"]
    exception = band.get("connectionSurchargeException") or {"station": "", "surchargeAfterMinutes": None}
    if set(exception) != {"station", "surchargeAfterMinutes"}:
        raise ValueError("Alizé exception changed: " + json.dumps(exception, ensure_ascii=False)[:400])
    place = plain(exception["station"]).split(" ")[-1]

    def price(kind, power, rows):
        if kind != "AC" or power > 22.1:
            hold("starting_price_only")
        special = {bool(place) and place in plain(f"{r[1]} {r[2]}") for r in rows}
        if len(special) != 1:
            hold("special_site_tariff")
        return {"direct": after(energy(band["eurPerKwh"]), (exception if special.pop() else band)["surchargeAfterMinutes"], band["connectionSurchargeEurPerMinute"], span(band["surchargeWindow"]))}
    out.grid(out.register.scope(lambda r, c: c.startswith("FRM31") and r[10] == "Toulouse Métropole"), price, checked)


def metres(a, b, c, d):
    return math.hypot(a - c, (b - d) * math.cos(math.radians(a))) * 111195


# Two sites share one register entry; the operator's own codes (September 2026 reading) tell them apart.
IONITY_SITES = {"41e9a6c9-32fa-41b6-9e97-5a83e933d639": "4087", "d346adf6-617e-4b30-a8b9-c7e4fdaab6e6": "4334"}


def ionity_price(plug):
    """Energy, and since December 2026 a fee per connected minute after the first hour, with its own ceiling, owed only when
    the charge starts within the published hours (IONITY price page: "pour une recharge débutant entre 6h-22h")."""
    price, fee = energy(plug["pricePerKwhEur"]), plug["directTariffObservation"]["observedFields"].get("blockingFee")
    if plug.get("blockingFee") != fee:
        hold("blocking_fee_not_settled")
    if fee is None:
        return price
    if not isinstance(fee, dict):
        hold("blocking_fee_not_settled")
    clock = lambda v: re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v))
    amounts = [fee.get("pricePerMinuteGross") or {}, fee.get("maxAmount") or {}]
    if (set(fee) != {"from", "to", "minDuration", "pricePerMinuteGross", "maxAmount"} or not clock(fee["from"]) or not clock(fee["to"]) or not "00:00" < fee["from"] < fee["to"]
            or type(fee["minDuration"]) is not int or not 0 < fee["minDuration"] <= 600 or any(a.get("currency") != "EUR" or not re.fullmatch(r"\d+\.\d+", str(a.get("amount"))) for a in amounts)):
        hold("blocking_fee_not_settled")
    perminute, maximum = money(float(amounts[0]["amount"]), 2), money(float(amounts[1]["amount"]), 200)
    late = {"connectedTimeFreeMinutes": fee["minDuration"], "connectedTimePerMinuteAfterFreeEur": perminute, "connectedTimeAfterFreeMaximumEur": maximum}
    windows = [("00:00", fee["from"], {}), (fee["from"], fee["to"], late), (fee["to"], "24:00", {})]
    return {"type": "rules", "timeZone": "Europe/Paris", "priceSelectionBasis": "session_start_local_time",
            "rules": [{**price["rules"][0], "scope": "timeWindow", "start": a, "end": b, **extra} for a, b, extra in windows]}


def ionity(files, out):
    """IONITY publishes its terminals by site and number; the register code is FRIOYE + site + two-digit number."""
    doc = load(files["ionity_direct_stations_france.json.gz"])
    if doc["dataset"] != "ionity-direct-operated-stations-fr" or doc["country"] != "FR" or doc["operator"] != "IONITY":
        raise ValueError("IONITY source contract changed")
    sites = defaultdict(dict)
    for code, point in out.register.points.items():
        match = re.fullmatch(r"FRIOYE(\d+)\d\d", code)
        if match:
            sites[match[1]].update(point["rows"])
    where = {}
    for place in doc["locations"]:
        near = sorted((min(metres(place["latitude"], place["longitude"], r[3], r[4]) for r in rows.values()), site) for site, rows in sites.items())
        near = [(gap, site) for gap, site in near if gap < 400]
        name = plain(place["name"]).removeprefix("IONITY ")
        same = [site for _, site in near if any(plain(r[1]).endswith(name) for r in sites[site].values())]
        found = [site for gap, site in near if gap < 15]
        found = found if len(found) == 1 else same if len(same) == 1 else [near[0][1]] if len(near) == 1 else []
        found = [IONITY_SITES.get(place["uuid"])] if IONITY_SITES.get(place["uuid"]) in {site for _, site in near} else found
        if found:
            where.setdefault(found[0], []).append(place)
        else:
            out.held["site_not_unique_in_register"] += len(place["connectors"])
    for site, places in where.items():
        if len(places) != 1:
            out.held["site_not_unique_in_register"] += sum(len(p["connectors"]) for p in places)
            continue
        for plug in places[0]["connectors"]:
            code = f"FRIOYE{site}{plug['number']:02d}"
            declared = key(plug["sourceEvseId"] or "")
            if declared and declared != code:
                out.held["declared_code_differs"] += 1
            else:
                try:
                    out.exact(code, ionity_price(plug), doc["generatedAt"])
                except Held as reason:
                    out.held[str(reason)] += 1


def powerdot(files, out):
    """The last digit of a Powerdot register code is the connector number of its charger."""
    doc = load(files["powerdot-france.json.gz"])
    if doc["dataset"] != "powerdot-direct-france" or doc["source"]["sourceType"] != "direct_cpo_public_adhoc_api" or doc["source"]["roaming"] is not False:
        raise ValueError("Powerdot source contract changed")

    def price(tariff):
        if not tariff or tariff["currencyCode"] != "EUR" or tariff["isVatIncluded"] is not True or tariff["subscriptionActive"]:
            hold("not_a_public_price")
        parts = [(p["type"], p["pricePerUnit"], e["restrictions"] or {}) for e in tariff["elements"] for p in e["priceComponents"] if p["pricePerUnit"]]
        plain_parts = {kind: value for kind, value, limits in parts if not limits}
        limited = [(kind, value, limits) for kind, value, limits in parts if limits]
        if len(plain_parts) + len(limited) != len(parts) or not plain_parts.get("ENERGY") or set(plain_parts) - {"ENERGY", "FLAT", "TIME", "PARKING_TIME"} or len(limited) > 1:
            hold("price_not_settled")
        pricing = energy(plain_parts["ENERGY"], **({"sessionFeeEur": money(plain_parts["FLAT"])} if "FLAT" in plain_parts else {}))
        if "TIME" in plain_parts:
            pricing["rules"][0]["chargingTimePerMinuteEur"] = money(plain_parts["TIME"])
        if "PARKING_TIME" in plain_parts:
            parked(pricing, 0, plain_parts["PARKING_TIME"])
        if limited:
            [(kind, value, limits)] = limited
            if set(limits) != {"minDurationSec"} or kind not in ("TIME", "PARKING_TIME") or set(plain_parts) != {"ENERGY"}:
                hold("price_not_settled")
            pricing["rules"][0].update(afterMinutesRate=money(value), afterMinutesThreshold=limits["minDurationSec"] / 60, afterMinutesComponent=kind)
        return pricing
    for charger in doc["chargers"]:
        for code in charger["evseIds"]:
            tariffs = {json.dumps(c["tariff"], sort_keys=True) for c in charger["connectors"] if c["connectorNumber"] == int(code[-1])}
            if len(tariffs) != 1:
                out.held["connector_not_identified"] += 1
                continue
            try:
                out.exact(code, price(json.loads(tariffs.pop())), doc["generatedAt"])
            except Held as reason:
                out.held[str(reason)] += 1


def izivia_grid(text):
    """IZIVIA FAST wording of December 2026: price fixed by the plug-in hour, connected minutes after a free period, session ceiling."""
    text = re.sub(r"\s+", " ", re.sub(r"<br\s*/?>", " ", text)).strip()
    number = r"(\d+(?:,\d+)?)€"
    match = re.fullmatch(r"L'heure de début de charge sera utilisé pour connaitre la tarification tout le long de la session de recharge\. "
                         rf"Prix maximum facturé : {number}\. Sur tous les jours de la semaine : ((?:• {number}/kWh \(entre \d+h - \d+h\) ; )+)"
                         rf"• \+ 0€/min sur (\d+) min, puis {number}/min jusqu'à la fin du créneau \(entre 0h - 23h59\) ; "
                         r"Toute tranche d'énergie entamée est due\. Toute tranche de temps entamée est due\.", text)
    if not match:
        hold("wording_not_recognised")
    value = lambda v: float(v.replace(",", "."))
    windows = []
    for price, start, end in re.findall(rf"• {number}/kWh \(entre (\d+)h - (\d+)h\)", match[2]):
        start, end = int(start), int(end)
        windows += [(start, end, value(price))] if start < end else [(start, 24, value(price)), (0, end, value(price))]
    windows = sorted(w for w in windows if w[0] < w[1])
    if windows[0][0] != 0 or windows[-1][1] != 24 or any(a[1] != b[0] for a, b in zip(windows, windows[1:])):
        hold("hours_not_covered")
    return {"type": "rules", "timeZone": "Europe/Paris", "priceSelectionBasis": "session_start_local_time", "maximumTotalEur": money(value(match[1]), 200),
            "rules": [{"scope": "timeWindow", "start": f"{a:02d}:00", "end": f"{b:02d}:00", "billing": "kwh", "currency": "EUR", "pricePerKwh": kwh(price),
                       "energyRounding": "started_kwh", "connectedTimeFreeMinutes": int(match[4]), "connectedTimePerMinuteAfterFreeEur": money(value(match[5])),
                       "connectedTimeAfterFreeStepSeconds": 60} for a, b, price in windows]}


def izivia_fast(files, out):
    doc = load(files["izivia-fast-france.json.gz"])
    if doc["dataset"] != "izivia-fast-direct-france" or doc["country"] != "FR" or doc["summary"]["network"] != "IZIVIA FAST":
        raise ValueError("IZIVIA FAST source contract changed")
    for station in doc["stations"]:
        texts = station.get("directRawPricing") or []
        if station["status"] != "direct_price_published" or len(texts) != 1:
            out.held["station_price_not_unique"] += len(station["pdcIds"])
            continue
        try:
            pricing = izivia_grid(texts[0])
        except Held as reason:
            out.held[str(reason)] += len(station["pdcIds"])
            continue
        for code in station["pdcIds"]:
            out.exact(code, pricing, doc["generatedAt"])


def leclerc(files, out):
    """Each E.Leclerc store sets its own prices; the national "from" price is never used."""
    freshmile_tariffs.freshmile(files, out, sys.modules[__name__], lambda code: code.startswith("FRLE2"))


def freshmile(files, out):
    freshmile_tariffs.freshmile(files, out, sys.modules[__name__], lambda code: not code.startswith("FRLE2"))


# key: (Data Lab collection, archive members by file name, compiler, provider label, plan labels)
SOURCES = {
    "allego": ("FR:allego_register", ("allego_direct_stations_france.json.gz",), allego, "Allego direct", {}),
    "ozecar": ("FR:ozecar", ("ozecar-france-current.json.gz",), ozecar, "Ozecar direct", {}),
    "greenspot": ("FR:greenspot", ("greenspot-france-current.json.gz",), greenspot, "Greenspot direct", {}),
    "waat": ("FR:waat_monta_sharded", ("waat_monta_direct_tariffs_france.json.gz",), waat, "WAAT direct", {}),
    "te63": ("FR:chargezy_te63", ("chargezy_te63_official_france.json",), te63, "Chargezy TE63 direct", {}),
    "sdey": ("FR:sdey", ("sdey_official_yonne.json",), sdey, "SDEY direct", {"abonnement": "SDEY Abonnement"}),
    "sied70": ("FR:sied70", ("sied70_official_haute_saone.json",), sied70, "SIED 70 direct", {"abonnement": "SIED 70 Abonnement"}),
    "siceco": ("FR:siceco_cotedor", ("siceco_cotedor_official.json",), siceco, "SICECO direct", {}),
    "syded": ("FR:syded_doubs", ("syded_doubs_official.json",), syded, "SYDED direct", {}),
    "tde90": ("FR:tde90_belfort", ("tde90_belfort_official.json",), tde90, "Territoire d'Énergie 90 direct", {}),
    "eborn": ("FR:eborn_official", ("eborn_official_france.json",), eborn, "eborn direct", {"alacarte": "eborn À la carte"}),
    "interparking": ("FR:fixed_tariff_secondary", ("interparking_tariff_rules_france.json",), interparking, "Interparking direct", {"pcard": "Interparking Pcard"}),
    "indigo": ("FR:fixed_tariff_secondary", ("indigo_recharge_official_france.json",), indigo, "Indigo direct", {}),
    "seolis": ("FR:fixed_tariff_secondary", ("seolis_alterbase_tariff_rules_france_2026.json",), seolis, "AlterBase Séolis direct", {"abonnement": "AlterBase Abonné"}),
    "stations-e": ("FR:fixed_tariff_core", ("stations_e_tariff_rules_france.json",), stations_e, "Stations-e direct",
                   {"badge": "Stations-e Badge Universel", "express": "Stations-e Express-E", "access": "Stations-e Access-E"}),
    "ouest-charge": ("FR:ouestcharge", ("ouestcharge_official_france.json",), ouest_charge, "Ouest Charge direct", {}),
    "alize-toulouse": ("FR:alize_toulouse", ("alize_toulouse_official.json",), alize, "Alizé Toulouse direct", {}),
    "ionity": ("FR:ionity_direct_family", ("ionity_direct_stations_france.json.gz",), ionity, "IONITY Direct", {}),
    "izivia-fast": ("FR:izivia_fast_direct", ("izivia-fast-france.json.gz",), izivia_fast, "IZIVIA FAST direct", {}),
    "powerdot": ("FR:powerdot_direct", ("powerdot-france.json.gz",), powerdot, "Powerdot direct", {}),
    "leclerc": ("FR:freshmile_stations", ("freshmile-stations-france.json.gz",), leclerc, "E.Leclerc direct", {}),
    "freshmile": ("FR:freshmile_stations", ("freshmile-stations-france.json.gz",), freshmile, "Freshmile direct", {}),
    "ubitricity": (None, ("france-ubitricity-offers.json",), ubitricity, "Ubitricity direct", {}),
    **{name: (declared.COLLECTION, (declared.FILE,), declared.compiler(name, codes, load, key, Held, (hold, energy, after, parked, money)), f"{label} direct", {})
       for name, (label, codes) in declared.NETWORKS.items()},
    "iziviamap": (izivia_map.COLLECTION, (izivia_map.FILE,), izivia_map.compiler(load, key, plain, metres, Held, (hold, energy, after, parked, money)), "IZIVIA (pass gratuit ou application)", {}),
    "irvetexts": (irve_price_texts.COLLECTION, (irve_price_texts.FILE,), irve_price_texts.compiler(load, key, Held, (hold, energy)), "Tarif déclaré à la base nationale direct", {}),
}
# Older files of the same operators, switched off once the daily extraction is served in their place.
REPLACES = {"freshmile": {"france-freshmile-offers": "runtime/data/v9/france-freshmile-offers.json"},
            "ionity": {"france-ionity-offers": "runtime/data/v9/france-ionity-offers.json", "france-ionity-r8": "snapshot-inputs/FR/direct/ionity_exact_france.json"},
            "powerdot": {"powerdot-direct-france": "runtime/data/powerdot_direct_france.json.gz"},
            "driveco": {"france-driveco-exact-direct": "snapshot-inputs/FR/direct/driveco-direct.json"},
            "izivia-fast": {"france-izivia-fast-direct-exact": "snapshot-inputs/FR/direct/izivia_fast_direct_offers.json"}}


def codes_in(document, register):
    """Every register EVSE named anywhere in an older file."""
    found, stack = set(), [document]
    while stack:
        value = stack.pop()
        if isinstance(value, (dict, list)):
            stack += value.values() if isinstance(value, dict) else value
        elif isinstance(value, str) and 8 < len(value) < 60 and value[:2].upper() == "FR" and key(value) in register.points:
            found.add(key(value))
    return found


# Extracted once and committed in the Data Lab, never collected again: pinned by commit and content.
COMMITTED = {"ubitricity": ("7f9eeff76898ba8f24b6838b977c39c5ed973d97", "v9-production-runtime/data/v9/france-ubitricity-offers.json",
                            "b10cba885f79e6e025d3aa3fcb64ee9024471aec5934a20ba2d99d7a664ed4cf")}
LOADMOTION = ("FR:loadmotion", "france-loadmotion-offers.json")
