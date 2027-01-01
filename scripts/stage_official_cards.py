"""Bring the served Italian, Swiss and French operator prices to the operators' own current tariff cards.

The Data Lab reads each public card once a day. A card only updates offers that are already served for the
operator's exact charging points and tariff class; a card that could not be read keeps its last reading.
Free To X points of 300 kW and more, published by the national register, get the card's HPC price.
"""
import argparse, gzip, json, subprocess
import abroad_official_cards as abroad
import french_official_cards as french
import network_plans as plans
import spain_official_cards as spain
import go_electric_italy as go
import uk_official_cards as uk
from collections import Counter
from itertools import islice
from pathlib import Path
from fr_latest_direct_sources import Register, key as code_of
from offer_groups import grouped, single
from stage_v9_collection import api, candidates, latest_candidates, download, verified_files, sha, utc
from stage_verified_uk_pcpr import encode, row, verified_file

POLICY, ID = "official_tariff_cards_v1", "official-tariff-cards"
SOURCE, ARTIFACT, WORKFLOW = "EU:official_tariff_cards", "official-tariff-cards-1", ".github/workflows/official-tariff-cards-daily.yml"
IT, CH = "runtime/data/v9/italy-offers.json", "runtime/data/v9/switzerland-offers.json"
STATIC = "runtime/data/v9/italy-static/all.json.gz"
RENEWALS, DATA, POINTER = "snapshot-inputs/source-renewals.json", "data-manifest.json", "current.json"
IT_ROW, CH_ROW, FR_ROW = "italy-verified-offers", "switzerland-verified-offers", "france-official-tariff-cards"
FR, IZIVIA, FR_STATIC = french.MAIN, french.IZIVIA, french.STATIC
FEEDS = {IT: {"plenitude_it": "Plenitude", "enel_it": "Enel", "duferco_it": "Duferco", "freetox_it": "Free To X", "neogy_it": "Neogy"},
         CH: {"migrol_ch": "Migrol", "evpass_ch": "evpass", "fastned_ch": "Fastned", "lidl_ch": "Lidl", "move_ch": "MOVE light", "move_comfort_ch": "MOVE comfort"},
         **french.CARDS, **uk.CARDS, **spain.CARDS, **abroad.CARDS, **plans.CARDS}
MOVE = {"MOVE Mobility", "MOVE", "SOCAR / Move charging backend", "MOVE Mobility / myNet"}
ATTEMPTS = 3
ALIKE, NATIONAL = "it:same-class:", {"Enel X Way", "Enel On Your Way", "Plenitude On The Road", "A2A e-moving"}
CODES = {"IT*ENX*E": "Enel", "IT*PLN*E": "Plenitude", "IT*A2M*E": "A2A", "IT*A0C*E": "A2A", "IT*AM2*E": "A2A", "IT*AM7*E": "A2A"}


def ftx_hpc(static):
    """Exact register EVSE of the operator, DC, 300 kW or more: far above the unsettled DC/HPC limit."""
    return sorted({e for site in static if site[5] in ("Free To X S.p.A.", "F2X") for g in site[8] if g[2] == "DC" and g[3] >= 300 for e in (g[6] or [g[0]])})


def slow_points(static):
    """Register points up to 22 kW and their current: a fast charger beside them does not make them fast."""
    return {e: g[2] for site in static for g in site[8] if 0 < g[3] <= 22.5 for e in (g[6] or [g[0]])}


def enel(offer, plan, card):
    band = plan[offer["metadata"]["tariffClass"]]
    price = offer["pricing"]
    if price.get("priceSelectionBasis") != "session_start_local_time":
        raise ValueError("Enel offer shape changed")
    if band["day"] == band["night"]:
        price["rules"] = [{"scope": "allDay", "pricePerKwh": band["day"]}]
    else:
        price["rules"] = [{"scope": "timeWindow", "start": a, "end": b, "pricePerKwh": p} for a, b, p in
                          ((card["dayStart"], card["nightStart"], band["day"]), (card["nightStart"], card["dayStart"], band["night"]))]


def a2a_fee(offer):
    """A2A's own terms, kept beside the price: an hour free after the charge, and no fee at night on Quick points."""
    terms = offer["metadata"]["occupancyPolicy"]
    window = terms["application"] == "daily_local_time_window"
    if not window and terms["application"] != "24_7":
        raise ValueError("A2A fee shape changed")
    offer["pricing"].pop("postChargeFee", None)
    if terms["rateEurPerMin"]:
        offer["pricing"]["postChargeFee"] = {"eurPerMinute": terms["rateEurPerMin"], "graceMinutes": terms["graceAfterEnergyEndMinutes"], "trigger": "once_vehicle_is_charged",
                                             **({"exemptLocalWindows": [{"start": terms["dailyEnd"], "end": terms["dailyStart"]}]} if window else {})}
        offer["metadata"]["timeZone"] = terms["localTimeZone"]


def apply_it(doc, cards, hpc, slow={}):
    """Pure and repeatable. Returns the number of offers settled by each card."""
    done = Counter()
    tariff = {k: c["tariff"] for k, c in cards.items()}
    if "freetox_it" in cards:
        doc["directOffers"] = [o for o in doc["directOffers"] if not (o["provider"] == "Free To X" and o["metadata"].get("tariffClass") == "HPC")]
        priced = {e for o in doc["directOffers"] for e in o["evseIds"]}
        doc["directOffers"] += [{"id": f"it:direct:freetox-card:{e}", "provider": "Free To X", "evseIds": [e], "verifiedScope": "exact_evse", "countries": ["IT"],
                                 "currency": "EUR", "priority": 130, "source": cards["freetox_it"]["url"], "sourceId": "freetox-italy-card-direct", "directOperatorOnly": True,
                                 "pricing": {"type": "kwh", "pricePerKwh": 0, "postChargeFeeUnknown": True},
                                 "metadata": {"channel": "operator_direct_card", "operator": "Free To X S.p.A.", "paymentMethod": "credit_or_debit_card", "tariffClass": "HPC",
                                              "timeZone": "Europe/Rome", "unknownPostChargeSurchargeFailClosed": True}} for e in hpc if e not in priced]
    for offer in (o for part in ("directOffers", "subscriptionOffers", "emspOffers") for o in doc[part]):
        provider, meta, price = offer["provider"], offer["metadata"], offer["pricing"]
        key = None
        if provider == "A2A e-moving" and meta.get("occupancyPolicy"):
            a2a_fee(offer)
        elif provider == "Plenitude On The Road" and "plenitude_it" in tariff:
            if all(e in slow for e in offer["evseIds"]):  # The card: Quick is "up to 22 kW", whatever the other plugs of the station.
                meta["tariffClass"] = "quick"
            key, t = "plenitude_it", tariff["plenitude_it"][meta["tariffClass"]]
            late = {"graceMinutes": t["graceMinutes"], "eurPerMinute": t["eurPerMinute"], "trigger": "once_vehicle_is_charged"}
            if t.get("exemptLocalWindows"):
                late["exemptLocalWindows"] = t["exemptLocalWindows"]
            offer["pricing"] = {"type": "kwh", "pricePerKwh": t["pricePerKwh"], "postChargeFee": late}
            meta.pop("feePolicy", None)  # Now part of the price itself.
            meta["timeZone"] = "Europe/Rome"
        elif provider in ("Enel X Way", "Enel On Your Way") and "enel_it" in tariff:
            key, plan = "enel_it", {None: "basic", "enel_plug_and_go_super": "super", "enel_plug_and_go_explorer": "explorer"}[offer.get("selectionId")]
            if meta["tariffClass"] == "DC" and all(slow.get(e) == "AC" for e in offer["evseIds"]):  # Priced when the register called this socket "DC".
                meta["tariffClass"] = "AC"
            enel(offer, tariff["enel_it"][plan], tariff["enel_it"])
            if plan != "basic":
                offer["monthlyFeeEur"] = tariff["enel_it"][plan]["monthlyFeeEur"]
        elif provider == "Duferco Mobility" and "duferco_it" in tariff:
            key, t = "duferco_it", tariff["duferco_it"][meta["tariffClass"]]
            if [(r.get("start"), r.get("end")) for r in price["rules"]] != [(None, None)] * 2 + [("08:00", "12:00"), ("12:00", "15:00"), ("15:00", "22:00"), ("22:00", "08:00")]:
                raise ValueError("Duferco offer shape changed")
            for r in price["rules"]:
                r["pricePerKwh"] = t["peak" if r.get("start") in ("08:00", "15:00") else "offPeak"]
        elif provider == "Free To X" and "freetox_it" in tariff:
            key = "freetox_it"
            if meta["tariffClass"] == "DC_PROMO_LE64":  # The dated promotion is over: the card's DC price applies.
                meta["tariffClass"] = "DC"
                meta.pop("promotion", None)
                for k in ("validFrom", "validThrough", "validityBasis"):
                    offer.pop(k, None)
            price["pricePerKwh"] = tariff["freetox_it"][meta["tariffClass"]]
        elif provider == "Neogy" and "neogy_it" in tariff:
            key = "neogy_it"
            price["pricePerKwh"] = tariff["neogy_it"][meta["tariffClass"]]
        if key:
            offer["source"] = cards[key]["url"]
            for field in [k for k, v in meta.items() if v is None]:
                del meta[field]  # Empty fields only add weight to the largest published file.
            done[key] += 1
    return done


def apply_ch(doc, cards):
    done = Counter()
    tariff = {k: c["tariff"] for k, c in cards.items()}

    def money(rule, field, chf, fx):
        # Stored in euro at the file's own rate; the runtime shows the original francs.
        if abs(rule.get(field, 0) * fx - chf) > 1e-6:
            rule[field] = round(chf / fx, 8)

    def tier(tiers, kw):
        return next(t for t in tiers if kw <= t["maxKw"])

    for part in ("directOffers", "subscriptionOffers"):
        for offer in doc[part]:
            provider, direct = offer["provider"], part == "directOffers"
            meta, rules, [kind], kw = offer["metadata"], offer["pricing"].get("rules"), offer.get("connectorKinds") or [None], offer.get("maxPowerKw")
            key = {"Migrol / M-Charge": "migrol_ch", "Shell Recharge / evpass": "evpass_ch", "evpass legacy CHEVP": "evpass_ch", "Fastned": "fastned_ch", "Lidl": "lidl_ch"}.get(
                provider, ("move_ch" if direct else "move_comfort_ch") if provider in MOVE else None)
            if key not in tariff:
                continue
            [rule], t, fx, kw = rules, tariff[key], meta["fxChfPerEur"], kw - 0.01
            if key in ("migrol_ch", "evpass_ch"):
                if not direct:
                    raise ValueError("unexpected Swiss subscription")
                t = tier(t["tiers"], round(kw, 2))
                chf = t["pricePerKwh"]
                if key == "evpass_ch":
                    money(rule, "sessionFeeEur", t.get("sessionFee", 0), fx)
            elif key == "fastned_ch":
                chf = t["direct" if direct else "gold"]
            elif key == "lidl_ch":  # A 43 kW socket belongs to a rapid charger and follows its price.
                chf = t["direct" if direct else "plus"]["AC" if kind == "AC" and kw <= 22.1 else "DC"]
            else:
                # The page only prints "from" prices, so the per-point price stays; its time supplement is DC only.
                if "perMinute" in t["AC"] or "perMinute" not in t["DC"]:
                    raise ValueError("MOVE supplement scope changed")
                if kind == "AC":
                    rule.pop("connectedTimeFreeMinutes", None)
                    rule.pop("connectedTimePerMinuteAfterFreeEur", None)
                elif "connectedTimePerMinuteAfterFreeEur" in rule:
                    money(rule, "connectedTimePerMinuteAfterFreeEur", t["DC"]["perMinute"], fx)
                    rule["connectedTimeFreeMinutes"] = float(t["DC"]["afterMinutes"])
                done[key] += 1
                continue
            money(rule, "pricePerKwh", chf, fx)
            if "originalPricePerKwh" in meta:
                meta["originalPricePerKwh"] = chf
            done[key] += 1
    return done


def alike(doc, static):
    """Points of Enel, Plenitude and A2A left without a price. Their lists are national: when every priced point with the same
    operator code, current and power (30 or more) has the same offers, a new point has them too. Repeatable. Returns their number."""
    parts = ("directOffers", "subscriptionOffers", "emspOffers")
    for part in parts:
        doc[part] = [o for o in doc.get(part) or [] if not o["id"].startswith(ALIKE)]
    have = {}
    for part in parts:
        for o in doc[part]:
            if o["provider"] in NATIONAL:
                for evse in o.get("evseIds") or []:
                    have.setdefault(evse, []).append((part, o))
    form = lambda offers: json.dumps(sorted([part, o["provider"], o.get("selectionId") or "", o["pricing"]] for part, o in offers), sort_keys=True)
    seen, left = {}, {}
    for site in static:
        for g in site[8]:
            for evse in g[6] or [g[0]]:
                if (code := evse[:8]) not in CODES:
                    continue
                if evse in have:
                    seen.setdefault((code, g[2], g[3]), {}).setdefault(form(have[evse]), []).append(have[evse])
                else:
                    left.setdefault((code, g[2], g[3]), set()).add(evse)
    done = 0
    for key, points in sorted(left.items()):
        known = list(seen.get(key, {}).values())
        if len(known) == 1 and len(known[0]) >= 30:
            model = known[0][0]
        elif CODES[key[0]] == "A2A" and key[1] == "AC" and key[2] <= 22.2:  # One price up to 22 kW; the late fee depends on the kind of station.
            slow = [o for part, o in (x for (code, kind, _), forms in seen.items() if CODES[code] == "A2A" and kind == "AC" for same in forms.values() for offers in same for x in offers)
                    if (o["metadata"].get("occupancyPolicy") or {}).get("stationType") != "FAST"]  # The sockets of a fast station have its price.
            if len(slow) < 30 or len({o["pricing"]["pricePerKwh"] for o in slow}) != 1:
                continue
            plain = {**slow[0], "pricing": {"type": "kwh", "pricePerKwh": slow[0]["pricing"]["pricePerKwh"], "postChargeFeeUnknown": True},
                     "metadata": {k: v for k, v in slow[0]["metadata"].items() if k != "occupancyPolicy"}}
            model = [("directOffers", plain)]
        else:
            continue
        for evse in sorted(points):
            for part, o in model:
                doc[part].append({**json.loads(json.dumps(o)), "id": f"{ALIKE}{part}:{o.get('selectionId') or 'base'}:{evse}", "evseIds": [evse], "verifiedScope": "operator_class"})
            done += 1
    return done


def update(path, doc, cards, hpc, slow={}):
    """Every card of the country must still find its offers, and nothing else may appear or vanish."""
    mine = {k: c for k, c in cards.items() if k in FEEDS[path]}
    ids = lambda: Counter((part, o["id"]) for part in ("directOffers", "subscriptionOffers", "emspOffers") for o in doc.get(part) or [])
    before = ids()
    done = apply_it(doc, mine, hpc, slow) if path == IT else apply_ch(doc, mine)
    after = ids()
    if set(done) != set(mine):
        raise ValueError(f"no served offer for {sorted(set(mine) - set(done))}")
    added = after - before
    if before - after or any("freetox-card" not in name or after[part, name] > 1 for part, name in added):
        raise ValueError("offers appeared or vanished")
    return dict(done)


def samples(docs, cards):
    """One offer per distinct price of each card, for the engine check."""
    seen = {}
    owners = {"Plenitude On The Road": "plenitude_it", "Enel X Way": "enel_it", "Enel On Your Way": "enel_it", "Duferco Mobility": "duferco_it", "Free To X": "freetox_it",
              "Neogy": "neogy_it", "Migrol / M-Charge": "migrol_ch", "Shell Recharge / evpass": "evpass_ch", "evpass legacy CHEVP": "evpass_ch", "Fastned": "fastned_ch", "Lidl": "lidl_ch"}
    for path, doc in docs.items():
        for part in ("directOffers", "subscriptionOffers", "emspOffers"):
            for o in doc.get(part) or []:
                key = owners.get(o["provider"]) or (("move_ch" if part == "directOffers" else "move_comfort_ch") if o["provider"] in MOVE else None)
                if key in cards and key in FEEDS[path]:
                    mark = (key, part, o.get("selectionId"), o["metadata"].get("tariffClass"), o.get("maxPowerKw"), str(o.get("connectorKinds")), json.dumps(o["pricing"]))
                    seen.setdefault(mark, {"card": key, "part": part, "offer": o})
    return list(seen.values())


def newest(pinned):
    """Latest reading of each card over the newest archives, with the archive that holds it."""
    find = dict(artifact_name=ARTIFACT, workflow=WORKFLOW)
    if pinned is None:
        found = list(islice(latest_candidates(SOURCE, **find), ATTEMPTS))
    else:
        found = list(candidates([api(f"/artifacts/{int(i)}") for i in pinned], SOURCE, lambda run: api(f"/runs/{int(run)}"), **find))
    cards, used = {}, []
    for art in found:
        manifest, files = verified_files(download(art["id"]), SOURCE, art)
        doc = json.loads(files["cards.json"])
        used.append(art["id"])
        for key, card in doc["cards"].items():
            if utc(card["fetchedAt"]) > utc(manifest["created_at"]):
                raise ValueError("card read after its archive")
            if key not in cards or utc(card["fetchedAt"]) > utc(cards[key]["fetchedAt"]):
                cards[key] = {**card, "runId": art["workflow_run"]["id"], "artifactId": art["id"]}
    return cards, used


def merged(prior, fresh):
    known = {k for feeds in FEEDS.values() for k in feeds}
    out = dict(prior)
    for key, card in fresh.items():
        if key in known and (key not in out or utc(card["fetchedAt"]) > utc(out[key]["fetchedAt"])):
            out[key] = card
    return out if all(k in out for k in french.TOTAL) else {k: c for k, c in out.items() if k not in french.TOTAL}


def register_offers(read):
    return [json.loads(gzip.decompress(read(spain.FOLDER + t["file"]))) for t in json.loads(read(spain.INDEX))["tiles"]]


def settle(read, cards, hpc, weekly=None, spanish=None, app=None):
    """Every served file at the price of its cards: (bytes to publish, documents one offer per point, counts, held).
    `spanish`: reader of the Spanish register offers that will be served, when they are not the ones of `read`.
    `app`: reader of the served prices of the Electra application, likewise."""
    files, docs, counts, held = {}, {}, {}, {}
    for path in (IT, CH):
        docs[path] = single(json.loads(read(path)))
        static = json.loads(gzip.decompress(read(STATIC))) if path == IT else []
        counts.update(update(path, docs[path], cards, hpc, slow_points(static)))
        if path == IT:
            counts["it_same_class"] = alike(docs[IT], static)
            if weekly:
                docs[go.ID], counts[go.ID] = weekly(docs[IT], {e for site in static for g in site[8] for e in g[6] or [g[0]]})
            else:  # Same order in the file with or without a new reading.
                go.keep(docs[IT], docs[IT])
        plans.one_name(docs[path], cards)
        files[path] = encode(grouped(docs[path]))
    if any(k in cards for path in french.CARDS for k in french.CARDS[path]):
        register = Register(json.loads(gzip.decompress(read(FR_STATIC))))
        others = [json.loads(read(path)) for path in french.ELSEWHERE]
        taken, ionity = french.taken_by(others), french.ionity_points(others)
        for path in (FR, IZIVIA):
            docs[path] = json.loads(read(path))
            done, held[path] = french.update(path, docs[path], cards, register, taken, ionity)
            missing = {k for k in cards if k in FEEDS[path] and k + french.NOTHING not in held[path]} - set(done)
            if missing:
                raise ValueError(f"no served offer for {sorted(missing)}")
            counts.update(done)
            files[path] = encode(docs[path])
    if spain.ID in cards:
        tiles, counts[spain.ID], docs[spain.INDEX] = spain.build(cards[spain.ID], read)
        files.update(tiles)
    if any(k in cards for k in FEEDS[uk.MAIN]):
        made, done, held[uk.MAIN] = uk.build(cards, json.loads(gzip.decompress(read(uk.STATIC))))
        registry = json.loads(read(uk.REGISTRY))
        plans.one_name(made, cards)
        if made["directOffers"]:
            docs[uk.MAIN] = made
            counts.update(done)
            files[uk.MAIN], files[uk.REGISTRY] = encode(made), encode(uk.add_route(registry))
        elif any(s["id"] == uk.ROW for s in registry["sources"]):
            raise ValueError("no British station left for the official prices")
    load = lambda p: json.loads(gzip.decompress(read(p)) if p.endswith(".gz") else read(p))
    served = [c for c, (path, *_) in abroad.COUNTRIES.items() if any(k in cards for k in FEEDS[path])]
    for country in served:
        path = abroad.COUNTRIES[country][0]
        others = [docs[IT]] if country == "IT" else register_offers(spanish or read) if country == "ES" else []
        taken = {code_of(e) for doc in others for o in doc["directOffers"] for e in o.get("evseIds") or []}
        made, done, held[path], docs[path] = abroad.build(country, cards, load, taken)
        if not done:
            raise ValueError(f"no point left for the official prices of {country}")
        counts.update(done)
        files[path] = encode(made)
    if served:
        files[uk.REGISTRY] = encode(abroad.add_routes(json.loads(files.get(uk.REGISTRY) or read(uk.REGISTRY)), served))
    def served_as(path):  # Each file as it will be published.
        raw = files.get(path) or (app or read if path.startswith((plans.APP_ABROAD, plans.APP_FRANCE)) else read)(path)
        return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)
    if "ionity_abroad_fr" in cards:
        made, done, missed, docs["network-plans"] = plans.settle(cards, served_as, lambda: register_offers(lambda p: files.get(p) or (spanish or read)(p)))
        counts.update(done)
        held.update(missed)
        files.update({p: encode(doc) for p, doc in made.items()})
        files[uk.REGISTRY] = encode(plans.add_routes(json.loads(files.get(uk.REGISTRY) or read(uk.REGISTRY)), [p.removeprefix(plans.FOLDER)[:2] for p in made]))
    return files, docs, counts, {k: v for k, v in held.items() if v}


def footer(renewals, state):
    """Public footer: the date shown is the oldest card in use; offers without a card keep their own dates."""
    for path, name in ((IT, IT_ROW), (CH, CH_ROW)):
        rows = {k: c for k, c in state["cards"].items() if k in FEEDS[path]}
        if rows:
            oldest = min(rows.values(), key=lambda c: utc(c["fetchedAt"]))
            row(renewals, name).update(disposition="accepted", served={"source": "Grilles officielles " + ", ".join(FEEDS[path][k] for k in FEEDS[path] if k in rows),
                                       "sourceRetrievedAt": oldest["fetchedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"})
    rows = [c for k, c in state["cards"].items() if any(k in FEEDS[path] for path in (FR, IZIVIA))]
    if rows:
        oldest = min(rows, key=lambda c: utc(c["fetchedAt"]))
        renewals["sources"] = [r for r in renewals["sources"] if r["id"] != FR_ROW] + [{"id": FR_ROW, "countries": ["FR"], "disposition": "accepted", "served": {
            "source": "Grilles officielles France", "sourceRetrievedAt": oldest["fetchedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}}]
    if spain.ID in state["cards"]:
        card = state["cards"][spain.ID]
        renewals["sources"] = [r for r in renewals["sources"] if r["id"] != "spain-repsol-tariff-card"] + [{"id": "spain-repsol-tariff-card", "countries": ["ES"], "disposition": "accepted", "served": {
            "source": "Grille officielle Repsol", "sourceRetrievedAt": card["fetchedAt"], "runId": card["runId"], "artifactId": card["artifactId"], "state": "accepted"}}]
    rows = [c for k, c in state["cards"].items() if k in FEEDS[uk.MAIN]]
    if rows and uk.MAIN in state["files"]:
        oldest = min(rows, key=lambda c: utc(c["fetchedAt"]))
        renewals["sources"] = [r for r in renewals["sources"] if r["id"] != uk.ROW] + [{"id": uk.ROW, "countries": ["GB"], "disposition": "accepted", "served": {
            "source": "Grilles officielles Royaume-Uni", "sourceRetrievedAt": oldest["fetchedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}}]
    for country, (path, _, _, name) in abroad.COUNTRIES.items():
        rows = [c for k, c in state["cards"].items() if k in FEEDS[path]]
        if rows and path in state["files"]:
            oldest = min(rows, key=lambda c: utc(c["fetchedAt"]))
            renewals["sources"] = [r for r in renewals["sources"] if r["id"] != abroad.ROW(country)] + [{"id": abroad.ROW(country), "countries": [country], "disposition": "accepted", "served": {
                "source": "Grilles officielles " + name, "sourceRetrievedAt": oldest["fetchedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}}]
    row(renewals, IT_ROW).setdefault("operatorReceipts", {})[ID] = state


def engine_check(docs, cards):
    proven = samples({p: d for p, d in docs.items() if p in (IT, CH)}, cards) + [s for path in (FR, IZIVIA) if path in docs for s in french.samples(docs[path], cards)]
    proven += uk.samples(docs.get(uk.MAIN), cards) + docs.get(spain.INDEX, []) + docs.get(go.ID, []) + [s for path in abroad.CARDS for s in docs.get(path, [])] + docs.get("network-plans", [])
    # A network whose every point is held writes nothing to prove.
    silent = {"ionity_fr", *french.networks.NETWORKS, *abroad.NETWORKS} - {s["card"] for s in proven}
    served = {k: c for k, c in cards.items() if k not in silent and any(k in FEEDS.get(p, ()) for p in docs)}
    checked = subprocess.run(["node", "scripts/verify_official_cards.cjs"], input=json.dumps({"cards": served, "samples": proven}), text=True, capture_output=True)
    if checked.returncode:
        raise ValueError("engine check: " + checked.stderr[-1500:])
    return json.loads(checked.stdout)


def evaluate(base, engine, selection=None, apply=False):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    renewals = json.loads(read(RENEWALS))
    prior = row(renewals, IT_ROW).get("operatorReceipts", {}).get(ID) or {"cards": {}}
    fresh, archives = newest(selection and selection["archives"])
    cards = merged(prior["cards"], fresh)
    # Weekly prices of Go Electric: the served ones stay when there is no newer reading.
    weekly, receipt = None, prior.get(go.ID)
    if (selection is None or selection["goElectric"]) and (read_now := go.newest(selection and selection["goElectric"])):
        if not receipt or utc(read_now[1]["retrievedAt"]) >= utc(receipt["retrievedAt"]):
            receipt = read_now[1]
            weekly = lambda doc, known: go.apply(doc, read_now[0], known)
    if selection is not None and archives != selection["archives"]:
        raise ValueError("source archives changed since qualification")
    hpc = ftx_hpc(json.loads(gzip.decompress(read(STATIC))))
    written, docs, counts, held = settle(read, cards, hpc, weekly)
    # A point left to another file that already shows the operator's price is not lost.
    kept = lambda path, k: counts.get(k, 0) + held.get(path, {}).get(f"{k}: already_priced_by_the_operator", 0)
    lost = {k for path in abroad.CARDS for k in (*FEEDS[path], *abroad.REGISTERS) if kept(path, k) * 2 < (prior.get("offers") or {}).get(k, 0)}
    lost |= {k for k, n in (prior.get("offers") or {}).items() if k.startswith("plans:") and k not in plans.RENAMED and counts.get(k, 0) * 2 < n}
    if lost:
        raise ValueError(f"more than half of the points lost: {sorted(lost)}")
    files = {p: b for p, b in written.items() if sha(b) != manifest["files"].get(p)}
    if any(len(b) > 95_000_000 for b in files.values()):
        raise ValueError("offer file too large to publish")
    if not files and cards == prior["cards"] and receipt == prior.get(go.ID):
        return {"decision": "unchanged", "publication": False, "archives": archives}
    proof = engine_check(docs, cards)
    state = {"policy": POLICY, "cards": cards, "offers": counts, "held": held, "files": {p: sha(b) for p, b in written.items()}, **({go.ID: receipt} if receipt else {})}
    footer(renewals, state)
    files[RENEWALS] = encode(renewals)
    manifest["files"].update({p: sha(b) for p, b in files.items()})
    if apply:
        for p, b in files.items():
            (base / p).parent.mkdir(exist_ok=True)
            (base / p).write_bytes(b)
        (base / DATA).write_bytes(encode(manifest))
    return {"decision": "accepted", "publication": False, "archives": archives, "goElectric": weekly and receipt["artifactId"], "cards": cards, "offers": counts, "held": held, "runtimeProof": proof,
            "parentRevision": pointer["revision"], "changedPaths": sorted(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply", "paths"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    if a.mode == "paths":
        print("\n".join((DATA, RENEWALS, STATIC, IT, CH, FR, IZIVIA, FR_STATIC, uk.STATIC, uk.REGISTRY, spain.FOLDER.rstrip("/"), "snapshot-inputs/BE/manifest.json",
                         *(source.rstrip("/") for _, source, *_ in abroad.COUNTRIES.values()), abroad.PRICES_PT, *french.ELSEWHERE, *(p.rstrip("/") for p in plans.INPUTS if p not in french.ELSEWHERE))))
        return
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    print(json.dumps(evaluate(a.base, a.engine, chosen, a.mode == "apply"), sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
