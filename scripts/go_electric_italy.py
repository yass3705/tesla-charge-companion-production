"""Go Electric Stations (Italy): the operator's price at every exact charging point, read each week by the Data Lab."""
import gzip, json
from itertools import islice
from stage_v9_collection import candidates, api, download, latest_candidates, utc, verified_files

SOURCE, ARTIFACT, WORKFLOW = "IT:go_electric_stations", "go-electric-italy-1", ".github/workflows/go-electric-italy-weekly.yml"
PROVIDER, ID = "Go Electric Stations SRLS", "goelectric_it"


def terms(tariff):
    """Plain reading of a published tariff, or None when one of its words is unknown."""
    charge = tariff.get("charge") or {}
    prices, limits = charge.get("prices") or {}, charge.get("restrictions") or {}
    if (tariff.get("currency"), charge.get("paymentRequired")) != ("EUR", True) or set(prices) - {"energy", "time", "session", "parking"} or set(limits) - {"parking"} or not prices.get("energy"):
        return None
    if any(type(v) not in (int, float) or v < 0 for v in prices.values()):
        return None
    out = {"kwh": prices["energy"]}
    if prices.get("session"):
        out["sessionFee"] = prices["session"]
    if prices.get("time"):
        out["perMinute"] = prices["time"]
    if fee := prices.get("parking"):
        rule = limits.get("parking") or {}
        window = (rule.get("startTime"), rule.get("endTime"))
        if set(rule) - {"trigger", "startTime", "endTime", "afterTime"} or (None in window) != (window == (None, None)):
            return None
        if rule.get("trigger") == "onNoEnergyDelivery" and "afterTime" not in rule:
            out["idle"] = {"graceMinutes": 0, "eurPerMinute": fee, **({"exempt": [window[1], window[0]]} if window[0] else {})}
        elif rule.get("trigger") == "onAfterTime" and rule.get("afterTime"):
            out["late"] = [{"afterMinutes": rule["afterTime"] / 60, "eurPerMinute": fee, **({"from": window[0], "to": window[1]} if window[0] else {})}]
        else:
            return None
    return out


def pricing(t):
    base = {"pricePerKwh": t["kwh"], **({"sessionFeeEur": t["sessionFee"]} if "sessionFee" in t else {}), **({"connectedTimePerMinuteEur": t["perMinute"]} if "perMinute" in t else {})}
    out = {"type": "rules", "rules": [{"scope": "allDay", **base}]}
    if "idle" in t:
        exempt = t["idle"].get("exempt")
        out["postChargeFee"] = {"eurPerMinute": t["idle"]["eurPerMinute"], "graceMinutes": 0, **({"exemptLocalWindows": [{"start": exempt[0], "end": exempt[1]}]} if exempt else {})}
    if "late" in t:
        [late] = t["late"]
        if "from" in late:  # Counted minute by minute between two hours, on top of the price per connected minute.
            minute = lambda clock: int(clock[:2]) * 60 + int(clock[3:])
            always = [[0, 1440, 0, round(t["perMinute"] * 60, 6), None]] if "perMinute" in t else []
            out["verifiedTimeBands"] = [t["kwh"], always + [[minute(late["from"]), minute(late["to"]), round(late["afterMinutes"] * 60), round(late["eurPerMinute"] * 60, 6), None]], t.get("sessionFee", 0)]
            out["rules"][0].update(afterMinutesRate=late["eurPerMinute"], afterMinutesThreshold=late["afterMinutes"])
        else:
            out["rules"][0].update(connectedTimeFreeMinutes=late["afterMinutes"], connectedTimePerMinuteAfterFreeEur=late["eurPerMinute"])
    return out


def newest(pinned):
    """(prices by point, receipt) of the latest reading, or None before the first one."""
    find = dict(artifact_name=ARTIFACT, workflow=WORKFLOW)
    found = list(islice(latest_candidates(SOURCE, **find), 1)) if pinned is None else list(candidates([api(f"/artifacts/{int(pinned)}")], SOURCE, lambda run: api(f"/runs/{int(run)}"), **find))
    if not found:
        return None
    manifest, files = verified_files(download(found[0]["id"]), SOURCE, found[0])
    doc = json.loads(gzip.decompress(files["prices.json.gz"]))
    if utc(doc["retrievedAt"]) > utc(manifest["created_at"]):
        raise ValueError("prices read after their archive")
    return doc["prices"], {"retrievedAt": doc["retrievedAt"], "runId": found[0]["workflow_run"]["id"], "artifactId": found[0]["id"]}


def apply(doc, prices, known):
    """The last reading replaces the price of every point it names; a point it does not name keeps its earlier one."""
    mine = {o["evseIds"][0]: o for o in doc["directOffers"] if o["provider"] == PROVIDER}
    samples, unread = {}, 0
    for evse, tariff in sorted(prices.items()):
        plain = terms(tariff)
        if plain is None or evse not in known:
            unread += 1
            continue
        old = mine.get(evse)
        mine[evse] = {"id": f"it:direct:{evse}", "provider": PROVIDER, "evseIds": [evse], "verifiedScope": "exact_evse", "countries": ["IT"], "currency": "EUR", "priority": 130, "directOperatorOnly": True,
                      "source": "NextCharge official Go Electric B2C", "sourceId": "italy-verified-offers", "pricing": pricing(plain), "metadata": {"channel": "operator_direct", "goElectricFullComponents": True, "timeZone": "Europe/Rome"}}
        if old:
            mine[evse]["id"] = old["id"]
        samples.setdefault(json.dumps(plain, sort_keys=True), {"card": ID, "part": "directOffers", "offer": mine[evse], "terms": plain})
    doc["directOffers"] = [o for o in doc["directOffers"] if o["provider"] != PROVIDER] + [mine[e] for e in sorted(mine)]
    return list(samples.values()), {"points": len(mine), "read": len(prices) - unread, "notUsable": unread}


def keep(doc, served):
    """A global build brings older prices back: those already published return."""
    mine = [o for o in served["directOffers"] if o["provider"] == PROVIDER]
    doc["directOffers"] = [o for o in doc["directOffers"] if o["provider"] != PROVIDER] + mine
    return [], {"points": len(mine)}
