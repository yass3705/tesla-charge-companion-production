"""IONITY's own prices in Germany, Italy and the United Kingdom, from the daily reading that already serves France.

Germany and the United Kingdom keep their file and adapter: the newest reading replaces the older one. In Italy the codes of
the national platform come from the reviewed reconciliation; the price now carries the published blocking fee.
A country that fails keeps its served prices and never blocks the others.
"""
import argparse, collections, gzip, json, re, subprocess
from pathlib import Path
from compile_uk_direct_batch import ionity as british
from fr_latest_direct_sources import ionity_price, metres
from stage_fr_latest_direct import Archives
from stage_v9_collection import sha, utc
from stage_verified_uk_pcpr import encode, row, verified_file

SOURCE, POLICY = "FR:ionity_direct_family", "ionity_abroad_v1"
REGISTRY, RENEWALS = "runtime/data/v9/source-registry.json", "snapshot-inputs/source-renewals.json"
DATA, POINTER = "data-manifest.json", "current.json"
RAW = {"DE": "snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz",
       "IT": "snapshot-inputs/IT/direct/ionity_direct_stations_italy_daily.json.gz",
       "GB": "snapshot-inputs/UK/sources/ionity_direct_stations_uk.json.gz"}
MEMBERS = {"DE": "ionity_direct_stations_germany.json.gz", "IT": "ionity_direct_stations_italy.json.gz", "GB": "ionity_direct_stations_uk.json.gz"}
GERMANY, BRITAIN = "snapshot-inputs/DE/all.json.gz", "snapshot-inputs/UK/all.json.gz"
CODES, ITALY = "snapshot-inputs/IT/direct/ionity_italy_exact_reconciliation_20260923.json", "runtime/data/v9/italy-ionity-offers.json"
POINTS = "runtime/data/v9/italy-static/all.json.gz"
ID, OLD = "italy-ionity-latest", "italy-ionity-r8"
ROUTE = {"id": ID, "label": "IONITY Italy, newest extraction on exact PUN EVSE", "adapter": "direct-offer-json", "path": ITALY.removeprefix("runtime/"),
         "countries": ["IT"], "capabilities": ["tariff"], "operatorIds": ["ionity"], "priority": {"tariff": 135}, "refresh": "daily", "active": True, "optional": True,
         "policy": "Operator's own published price; exact EVSE only; unsettled cases carry no price."}
INPUTS = (DATA, REGISTRY, RENEWALS, GERMANY, BRITAIN, CODES, POINTS, ITALY, *RAW.values())


def pack(doc):
    return gzip.compress(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(), 9, mtime=0)


def unpack(raw):
    return json.loads(gzip.decompress(raw))


def slim(raw, country):
    """The reading as served: identity, power and price; the fee stays only where the compiler reads it."""
    doc = unpack(raw)
    if doc["dataset"] != f"ionity-direct-operated-stations-{country.lower()}" or doc["country"] != country or doc["operator"] != "IONITY" or not doc["locations"]:
        raise ValueError("IONITY source contract changed")
    ids = [c["uuid"] for x in doc["locations"] for c in x["connectors"]]
    if not ids or len(set(ids)) != len(ids) or not all(ids):
        raise ValueError("IONITY connector identity")
    for place in doc["locations"]:
        if place["country"] != country or place["cpoIdentifier"] != "IONITY_CPO":
            raise ValueError("IONITY scope")
        place.pop("directTariffObservation", None)
        for plug in place["connectors"]:
            fields = (plug.pop("directTariffObservation", None) or {}).get("observedFields") or {}
            fee = plug.pop("blockingFee", None)
            if fee != fields.get("blockingFee"):
                raise ValueError("blocking fee not settled")
            if country == "IT":
                plug["blockingFee"] = fee
            elif fee is not None:
                raise ValueError(f"IONITY {country} now charges a blocking fee: {json.dumps(fee)}")
    return pack(doc)


def italian(raw, codes, points, receipt):
    """EVSE codes of the national platform, IT*IOY*E + site + two-digit terminal: reviewed site first, then the only one within 150 m."""
    doc, known = unpack(raw), json.loads(codes)
    listed, held = collections.defaultdict(lambda: ({}, set())), collections.Counter()
    for station in unpack(points):
        for evse in station[8]:
            match = re.fullmatch(r"IT\*IOY\*E(\d{4})(\d\d)", evse[0])
            if match:
                listed[match[1]][0][int(match[2])] = evse[0]
                listed[match[1]][1].add((station[3], station[4]))
    reviewed = {m["ionityLocationUuid"]: {r["evseId"][8:12] for r in m["resolvedEvses"]} for m in known["matches"]}
    where = collections.defaultdict(list)
    for place in doc["locations"]:
        near = {n for n, (_, spots) in listed.items() if min(metres(*spot, place["latitude"], place["longitude"]) for spot in spots) <= 150}
        near = near & reviewed[place["uuid"]] if place["uuid"] in reviewed else near - set().union(*reviewed.values())
        if len(near) == 1:
            where[near.pop()].append(place["uuid"])
    sites = {found[0]: listed[n][0] for n, found in where.items() if len(found) == 1}
    groups, seen = collections.defaultdict(list), set()
    for place in doc["locations"]:
        numbers = collections.Counter(c["number"] for c in place["connectors"])
        by_number = sites.get(place["uuid"], {})
        for plug in place["connectors"]:
            code = by_number.get(plug["number"])
            if code is None or numbers[plug["number"]] != 1 or code in seen:
                held["evse_not_identified"] += 1
                continue
            seen.add(code)
            price = {**ionity_price({**plug, "directTariffObservation": {"observedFields": {"blockingFee": plug["blockingFee"]}}}), "timeZone": "Europe/Rome"}
            groups[json.dumps(price, sort_keys=True)].append(code)
    offers = [{"id": f"latest-ionity-it-{sha(pricing.encode())[:12]}", "provider": "IONITY Direct", "currency": "EUR", "countries": ["IT"], "priority": 135,
               "source": "data-lab/" + SOURCE, "operatorIds": ["ionity"], "directOperatorOnly": True, "connectorKinds": [], "verifiedScope": "exact_evse", "evseIds": sorted(found),
               "pricing": json.loads(pricing), "metadata": {"timeZone": "Europe/Rome", "nativeSourceReceipt": receipt, "checkedAt": doc["generatedAt"]}}
              for pricing, found in sorted(groups.items())]
    return encode({"schemaVersion": 1, "country": "IT", "generatedAt": doc["generatedAt"], "directOffers": offers}), dict(held)


def priced(country, raw, codes=None):
    if country == "IT":
        return sum(len(o["evseIds"]) for o in json.loads(raw)["directOffers"])
    return sum(c.get("pricePerKwhEur" if country == "DE" else "pricePerKwhGbp") is not None for x in unpack(raw)["locations"] for c in x["connectors"])


def route(registry):
    if any(r.get("path") == ROUTE["path"] and r["id"] != ID for r in registry["sources"]):
        raise ValueError("Italian IONITY path already routed")
    if row(registry, OLD)["adapter"] != "italy-ionity-exact-v1":
        raise ValueError("Italian IONITY route changed")
    rows = [{**r, "active": False, "disabledReason": "Replaced by the daily extraction of the same operator."} if r["id"] == OLD else r for r in registry["sources"] if r["id"] != ID]
    return {**registry, "sources": [*rows, ROUTE]}


def transform(read, raws, state):
    """Served files of the given countries. Also used to keep them across a global build."""
    files = {}
    for country, raw in raws.items():
        files[RAW[country]] = raw
        if country == "IT":
            receipt = {k: state["countries"]["IT"][k] for k in ("source", "runId", "artifactId", "dataSha256")}
            files[ITALY], state["countries"]["IT"]["held"] = italian(raw, read(CODES), read(POINTS), receipt)
            files[REGISTRY] = encode(route(json.loads(read(REGISTRY))))
        if country == "GB":
            whole = unpack(read(BRITAIN))
            [index] = [i for i, s in enumerate(whole["sources"]) if s["name"] == "IONITY"]
            before, after = whole["sources"][index], british(unpack(raw), Path(RAW["GB"]).name, raw)
            whole["sources"][index] = after
            count = lambda s: (len(s["locations"]), sum(len(x["evses"]) for x in s["locations"]), s["summary"]["connectors"])
            for name, a, b in zip(("totalLocations", "totalEvses", "totalConnectors"), count(before), count(after)):
                whole["summary"][name] += b - a
            files[BRITAIN] = gzip.compress(json.dumps(whole, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0)
    renewals = json.loads(read(RENEWALS))
    oldest = min(state["countries"].values(), key=lambda r: utc(r["sourceRetrievedAt"]))
    renewals["sources"] = [r for r in renewals["sources"] if r["id"] != ID] + [{"id": ID, "countries": sorted(state["countries"]), "disposition": "accepted", "operatorReceipts": {ID: state},
        "served": {"source": "IONITY Allemagne, Italie, Royaume-Uni", "sourceRetrievedAt": oldest["sourceRetrievedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}}]
    files[RENEWALS] = encode(renewals)
    return files


def evaluate(base, engine, selection=None, apply=False):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    prior = next((r for r in json.loads(read(RENEWALS))["sources"] if r["id"] == ID), {}).get("operatorReceipts", {}).get(ID) or {"policy": POLICY, "countries": {}}
    archives = Archives(None if selection is None else [{**r, "source": SOURCE} for r in selection["receipts"].values()])
    raws, state, report = {}, json.loads(json.dumps(prior)), {}
    for country in RAW if selection is None else selection["receipts"]:
        refused = []
        for art in archives.newest(SOURCE):
            if (prior["countries"].get(country) or {}).get("artifactId") == art["id"]:
                break
            try:
                members, receipt, created = archives.members(SOURCE, art, (MEMBERS[country],))
                fresh = slim(members[MEMBERS[country]], country)
                at = unpack(fresh)["generatedAt"]
                served = read(RAW[country]) if RAW[country] in manifest["files"] else None
                if utc(at) > utc(created) or (served and utc(at) <= utc(unpack(served)["generatedAt"])):
                    raise ValueError("not newer than the served extraction")
                now = {**receipt, "sourceRetrievedAt": at}
                if country == "IT":
                    offers, _ = italian(fresh, read(CODES), read(POINTS), {})
                    old = priced("IT", read(ITALY)) if ITALY in manifest["files"] else sum(len(m["resolvedEvses"]) for m in json.loads(read(CODES))["matches"])
                    now["priced"] = priced("IT", offers)
                else:
                    old, now["priced"] = priced(country, served), priced(country, fresh)
                if now["priced"] < 0.9 * old:
                    raise ValueError(f"coverage dropped: {now['priced']}, {old} before")
                raws[country], state["countries"][country] = fresh, now
                break
            except (ValueError, KeyError, TypeError, AttributeError, AssertionError) as error:
                if selection is not None:
                    raise
                refused.append({"artifactId": art["id"], "reason": f"{type(error).__name__}: {error}"[:500]})
        report[country] = {"decision": "renewed" if country in raws else "kept", "refused": refused, **{k: (state["countries"].get(country) or {}).get(k) for k in ("sourceRetrievedAt", "priced")}}
    if not raws:
        return {"decision": "unchanged", "publication": False, "countries": report}
    receipts = {c: dict(state["countries"][c]) for c in raws}
    if selection is not None and receipts != selection["receipts"]:
        raise ValueError("source archives changed since qualification")
    files = {p: b for p, b in transform(read, raws, state).items() if manifest["files"].get(p) != sha(b)}
    now = lambda p: files.get(p) or read(p)
    witness = {"germany": unpack(read(GERMANY)), "ionityBefore": unpack(read(RAW["DE"])), "ionity": unpack(now(RAW["DE"])), "britain": next(s for s in unpack(now(BRITAIN))["sources"] if s["name"] == "IONITY"),
               "italy": json.loads(now(ITALY)) if ITALY in files or ITALY in manifest["files"] else None}
    checked = subprocess.run(["node", "scripts/verify_ionity_abroad.cjs"], input=json.dumps(witness), text=True, capture_output=True)
    if checked.returncode:
        raise ValueError("engine check: " + checked.stderr[-1500:])
    manifest["files"].update({p: sha(b) for p, b in files.items()})
    if apply:
        for p, b in files.items():
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            (base / p).write_bytes(b)
        (base / DATA).write_bytes(encode(manifest))
    return {"decision": "accepted", "publication": False, "receipts": receipts, "countries": report, "held": state["countries"].get("IT", {}).get("held"),
            "runtimeProof": json.loads(checked.stdout), "parentRevision": pointer["revision"], "changedPaths": sorted(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply", "paths"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    if a.mode == "paths":
        print("\n".join(INPUTS))
        return
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    print(json.dumps(evaluate(a.base, a.engine, chosen, a.mode == "apply"), sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
