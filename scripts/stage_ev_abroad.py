"""Electroverse in the other countries of TCC (project owner, 27 December 2026).

Source: the public journal of the Data Lab collection, one branch per country and reading (ev-abroad-v1/<CC>-<day>). The
reading in progress is completed by the previous one, so that prices arrive lot after lot and never go down at a new start.
The links are those of France (ev_fr_linked_rules.mjs), completed by the rules of the same place (ev_abroad_place.mjs),
and the price lists are read by electroverse_grids.py; a price keeps
the currency that Electroverse gives, and is only attached to charging points that TCC already shows.
"""
import copy, gzip, json, math, re, subprocess, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import electroverse_grids as grids
from abroad_lane import COUNTRIES, Lane, command, key, publish, register, scope, zone
from stage_ev_fr_latest import engine
from stage_v9_collection import sha

LAB = "https://github.com/yass3705/tesla-charge-companion-data-lab.git"
PREFIX = "refs/heads/ev-abroad-v1/"
LANE = Lane("electroverse-abroad", "Electroverse", "ev_abroad_v3", 80, "weekly", "Electroverse reading; exact charging point code, else the authorised station links; only points of the national inventories; one unambiguous price.")
SIGNS = {"EUR": "€", "GBP": "£", "CHF": "CHF"}
MOST = 4  # prices shown on one Dutch line, which stands for several points
WHOLE = "operator-single-price"  # needs every site of the operator


def git(*command, cwd=None):
    return subprocess.run(["git", *command], cwd=cwd, check=True, capture_output=True).stdout


def branches():
    """country -> its readings, newest first: [(name, commit)]"""
    found = defaultdict(list)
    for line in git("ls-remote", "--refs", LAB, PREFIX + "*").decode().splitlines():
        commit, ref = line.split("\t")
        if m := re.fullmatch(r"([A-Z]{2})-\d{8}", ref.removeprefix(PREFIX)):
            if m[1] in COUNTRIES:
                found[m[1]].append((m[0], commit))
    return {c: sorted(rows, reverse=True) for c, rows in sorted(found.items())}


def reading(name, commit):
    """(state, site id -> newest record) of one journal commit; every lot is checked against the state."""
    with tempfile.TemporaryDirectory() as work:
        git("init", "-q", cwd=work)
        git("fetch", "-q", "--depth=1", "--no-tags", LAB, commit, cwd=work)
        show = lambda p: git("show", f"{commit}:{p}", cwd=work)
        state = json.loads(show("state.json"))
        if state["schema"] != "ev-abroad/v1" or state["reading"] != name:
            raise ValueError("journal scope: " + name)
        sites = {}
        for path in sorted(p for p in state["files"] if re.fullmatch(r"lots/\d{5}\.json\.gz", p)):
            raw = show(path)
            if sha(raw) != state["files"][path]:
                raise ValueError("lot differs: " + path)
            for row in json.loads(gzip.decompress(raw))["verified"]:
                sites[str(row["id"])] = row
    return state, sites


def joined(country, rows):
    """The newest reading, completed by the last finished one."""
    state, sites = reading(*rows[0])
    # A whole reading reopened to ask the sites its list had missed is still a whole one.
    names, whole = [":".join(rows[0])], bool(state["finishedAt"] or state.get("widened"))
    if not whole:
        for name, commit in rows[1:]:
            older, before = reading(name, commit)
            if older["finishedAt"]:
                sites, whole = {**before, **sites}, True
                names.append(f"{name}:{commit}")
                break
    return names, sites, whole


def in_euros(value, sign):
    """The same formatted values with the euro sign, which the price reader expects."""
    if isinstance(value, dict):
        return {k: in_euros(v, sign) for k, v in value.items()}
    if isinstance(value, list):
        return [in_euros(v, sign) for v in value]
    return re.sub(re.escape(sign) + r"\s*(?=\d)", "€", value) if isinstance(value, str) and sign != "€" else value


def text_of(connector, detail):
    return json.dumps([connector.get("priceComponents"), detail.get("restrictions")], ensure_ascii=False)


def priced(connector, today, memo, reasons):
    """(currency, engine pricing) as text, or None with the reason counted."""
    detail = connector.get("complexPricingDetail") or {}
    currency = detail.get("currency")
    text = json.dumps([currency, connector.get("isChargingFree"), connector.get("priceComponents"), detail.get("restrictions")])
    if text not in memo:
        try:
            if connector.get("isChargingFree") is not False:
                raise grids.Unread("free_or_unknown")
            if currency not in SIGNS:
                raise grids.Unread(f"currency {currency}")
            if currency != "EUR" and "€" in text_of(connector, detail):
                raise grids.Unread("foreign_sign")
            asked = in_euros({"components": connector.get("priceComponents") or [], "restrictions": detail.get("restrictions") or []}, SIGNS[currency])
            memo[text] = json.dumps([currency, grids.read(asked, today)], sort_keys=True)
        except (grids.Unread, KeyError, TypeError, AttributeError) as error:
            memo[text] = error if isinstance(error, grids.Unread) else grids.Unread("form")
    found = memo[text]
    if isinstance(found, str):
        return found
    reasons[str(found)] += 1
    if len(reasons.samples[str(found)]) < 2:
        reasons.samples[str(found)].append(json.loads(text))


class Reasons(Counter):
    def __init__(self):
        super().__init__()
        self.samples = defaultdict(list)


def simplified(country, sites, today):
    """Sites as the linking rules read them, the distinct prices, and why some plugs have none."""
    memo, tariffs, reasons, out = {}, [], Reasons(), []
    index = {}
    for ident, row in sites.items():
        d = row["detail"]
        at = d.get("coordinates") or {}
        if d.get("countryCode") not in (None, "", country) or not all(isinstance(at.get(k), (int, float)) for k in ("latitude", "longitude")):
            reasons["site_elsewhere_or_unplaced"] += 1
            continue
        units = []
        for u in (e["node"] for e in d["evses"]["edges"]):
            plugs = []
            for c in (e["node"] for e in u["connectors"]["edges"]):
                price = priced(c, today, memo, reasons)
                if price is not None and price not in index:
                    index[price] = len(tariffs)
                    tariffs.append(json.loads(price))
                plugs.append({"pk": str(c["pk"]), "standard": (c.get("standard") or {}).get("name"), "power": c.get("kilowatts"), "price": index.get(price)})
            units.append({"pk": str(u["pk"]), "reference": u.get("physicalReference"), "status": u.get("status"), "plugs": plugs})
        out.append({"id": ident, "name": d.get("name"), "operator": (d.get("operator") or {}).get("name") or "", "city": d.get("city") or "", "lat": at["latitude"], "lon": at["longitude"], "observedAt": row["observedAt"], "units": units})
    return out, tariffs, reasons


def linked(rows, sites):
    with tempfile.TemporaryDirectory() as work:
        given, found = Path(work) / "in.json", Path(work) / "out.json"
        given.write_text(json.dumps({"rows": rows, "sites": sites}))
        done = subprocess.run(["node", "--max-old-space-size=3500", "scripts/ev_abroad_links.mjs", str(given), str(found)], text=True, capture_output=True)
        if done.returncode:
            raise ValueError("links: " + done.stderr[-800:])
        return json.loads(found.read_bytes())


def priced_in(pricing, currency):
    pricing = copy.deepcopy(pricing)
    for rule in pricing["rules"]:
        rule["currency"] = currency
    return pricing


def compiled(country, sites, whole, points, lines=None, today=None):
    """(offers by tile, summary) of one country."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    simple, tariffs, reasons = simplified(country, sites, today)
    usable = set(engine("tariffs", tariffs=[p for _, p in tariffs])["usable"]) if tariffs else set()
    codes = {key(u["reference"]) for s in simple for u in s["units"]}
    rows, target = register(points, codes, lines)
    found = linked(rows, simple)
    where = {raw: (r[3], r[4]) for r in rows for g in r[8] for raw in g[6]}
    by_point, stats, rules, operators = defaultdict(list), Counter(), Counter(), {s["id"]: s["operator"] for s in simple}
    for l in found["links"]:
        if l["rule"] == WHOLE and not whole:
            stats["held reading_not_finished"] += 1
        elif l["price"] not in usable:
            stats["held price_not_calculable"] += 1
        else:
            for raw in l["ids"]:
                by_point[target[raw], l.get("current")].append((raw, l))
    groups, told = defaultdict(list), {}
    for ((station, evses), current), links in by_point.items():
        prices = {l["price"] for _, l in links}
        if len(prices) > (MOST if station else 1):
            stats["held different prices"] += 1
            continue
        told.setdefault((station, evses), "points" if len(prices) == 1 else "several")  # a charger with two currents is one point
        at = where[links[0][0]]
        for price in prices:
            l = next(l for _, l in links if l["price"] == price)
            rules[l["rule"]] += len(evses)
            groups[station, current, price, l["rule"], l["site"], l["observedAt"], math.floor(at[0] * 4), math.floor(at[1] * 4)].append((evses, at))
    for (_, evses), kind in told.items():
        stats[kind] += len(evses)
    tiles, energy = defaultdict(list), defaultdict(Counter)
    for (station, current, price, rule, site, observed, a, b), rows_found in groups.items():
        currency, pricing = tariffs[price]
        evses = sorted({e for x, _ in rows_found for e in x})
        tiles[f"t_{a}_{b}"].append({"id": f"electroverse-abroad:{country}:{site}:{sha(json.dumps([station, evses, *([current] if current else []), price, tariffs[price]]).encode())[:12]}", "provider": "Electroverse", "countries": [country], "currency": currency, "priority": 80, **scope(station, evses), **({"connectorKinds": [current]} if current else {}),
            "verifiedScope": "station_power" if station else "exact_evse", "pricing": priced_in(pricing, currency),
            "metadata": {"verified": True, "verifiedScope": "station_power" if station else "exact_evse", "identityMode": rule, "electroverseLocationPk": site, "cpo": operators[site], "source": "Electroverse journal", "checkedAt": observed, "collectedAt": observed, "timeZone": zone(country, *rows_found[0][1][:2])}})
        energy[operators[site]]["/".join(str(x) for x in sorted({r["pricePerKwh"] for r in pricing["rules"] if r.get("pricePerKwh")}))] += 1
    known = {raw for r in rows for g in r[8] for raw in g[6]}
    return tiles, {"sites": len(simple), "wholeReading": whole, "codes": len(codes), "codesInInventory": len(codes & known), "offers": sum(map(len, tiles.values())), "points": stats["points"], "pointsWithSeveralPrices": stats["several"], "unpriced": not tariffs,
                   "tariffs": len(tariffs), "tariffsNotCalculable": len(tariffs) - len(usable), "currencies": Counter(c for c, _ in tariffs), "links": rules, "held": {**{k: v for k, v in stats.items() if k.startswith("held")}, **found["held"]},
                   "priceUnread": dict(reasons.most_common()), "unreadSamples": dict(reasons.samples), "energyPrices": {k: dict(v.most_common(3)) for k, v in sorted(energy.items(), key=lambda x: -sum(x[1].values()))[:12]}}


def check(tiles):
    """Every distinct price goes through the served engine: complete by day and by night, for short and long stays."""
    prices = {json.dumps(o["pricing"], sort_keys=True) for t in tiles.values() for o in t}
    if len(engine("tariffs", tariffs=[json.loads(p) for p in prices])["usable"]) != len(prices):
        raise ValueError("a price is not calculable")
    return {"prices": len(prices)}


def evaluate(base, engine_id, assets, selection=None):
    found = selection["readings"] if selection else {c: rows[:3] for c, rows in branches().items()}
    readings, records, refused = {}, {}, {}
    for country, rows in found.items():
        try:
            names, sites, whole = joined(country, rows)
        except (ValueError, KeyError, subprocess.CalledProcessError) as error:
            refused[country] = str(error)[:300]
            continue
        if sites:
            records[country] = sites, whole
            readings[country] = "+".join(names), {"source": "electroverse", "sourceRetrievedAt": max(r["observedAt"] for r in sites.values()), "oldest": min(r["observedAt"] for r in sites.values()), "sites": len(sites), "runId": None, "artifactId": None}
    if not readings:
        return {"decision": "unchanged", "publication": False, "reason": "no reading yet", "refused": refused}
    report = publish(LANE, base, engine_id, assets, readings, lambda country, points, lines: compiled(country, *records[country], points, lines), check)
    return {**report, "readings": found, "refused": refused}


if __name__ == "__main__":
    command(evaluate, __doc__)
