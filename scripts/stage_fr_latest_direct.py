"""Serve the newest valid extraction of every French operator source that had no consumer.

For each source: newest completed Data Lab archive on main, compiled on the exact EVSE codes of the
national register. A source that fails keeps its last served prices and never blocks the others.
LoadMotion publishes complete offers: its own served file is replaced as a whole.
"""
import argparse, copy, gzip, json, subprocess, urllib.request
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path
from fr_latest_direct_sources import COMMITTED, LOADMOTION, REPLACES, SOURCES, Register, Result, codes_in, key, load, loaded, precise
from qualicharge_networks import OUTRANKS
from stage_v9_collection import CAP, api, candidates, latest_candidates, download, verified_files, sha, utc
from stage_verified_uk_pcpr import encode, row, verified_file

POLICY = "fr_latest_direct_v1"
PATH = "runtime/data/v9/france-latest-direct-offers.json"
LM_PATH = "runtime/data/v9/france-loadmotion-offers.json"
CARDS, ETOTEM = "runtime/data/v9/france-direct-offers.json", "runtime/data/v9/france-etotem-offers.json"
STATIC = "runtime/data/v9/france-static/all.json.gz"
REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
DATA, POINTER = "data-manifest.json", "current.json"
ID, LM_ID, RECEIPT = "france-latest-direct", "france-loadmotion-offers", "france-canonical-direct-offers"
ROUTE = {"id": ID, "label": "France operator tariffs, newest valid extraction", "adapter": "direct-offer-json",
         "path": PATH.removeprefix("runtime/"), "countries": ["FR"], "capabilities": ["tariff", "subscription"],
         "priority": {"tariff": 131}, "refresh": "every-collection", "active": True, "optional": True,
         "policy": "Operator's own published price; exact EVSE only; unsettled cases carry no price."}
ATTEMPTS = 3


def offers_of(name, out, fees, receipt):
    """One offer per distinct price: identical charging points share it, every EVSE stays listed."""
    label, plans = SOURCES[name][3:]
    direct, subscriptions = [], []
    for channel, codes in sorted(out.prices.items()):
        groups = defaultdict(list)
        for code, (pricing, checked) in codes.items():
            groups[pricing, checked].append(code)
        for (pricing, checked), found in sorted(groups.items()):
            offer = {"id": f"latest-{name}-{channel}-{sha(pricing.encode())[:12]}", "provider": label if channel == "direct" else plans[channel],
                     "currency": "EUR", "countries": ["FR"], "priority": 131, "source": "data-lab/" + (receipt["source"] or "committed-extraction"),
                     "defaultSelected": False, "directOperatorOnly": True, "networkAliases": [], "operatorAliases": [], "connectorKinds": [],
                     "verifiedScope": "exact_evse", "evseIds": sorted({e for c in found for e in out.register.points[c]["ids"]}),
                     "pricing": json.loads(pricing), "metadata": {"timeZone": "Europe/Paris", "nativeSourceReceipt": receipt, "checkedAt": checked}}
            if channel != "direct":
                offer.update(selectionId=f"{name}-{channel}", subscriptionId=f"{name}-{channel}", monthlyFeeEur=fees[channel])
                subscriptions.append(offer)
            else:
                direct.append(offer)
    return direct, subscriptions

YIELDS = ("irvetexts", "iziviamap")


def mine(name, offer):
    return offer["id"].startswith(f"latest-{name}-")


def bounded(name, now, before):
    if not now or (before and now < 0.8 * before):
        raise ValueError(f"{name} coverage dropped: {now}, {before or 0} before")


def committed(name):
    commit, path, digest = COMMITTED[name]
    with urllib.request.urlopen(f"https://raw.githubusercontent.com/yass3705/tesla-charge-companion-data-lab/{commit}/{path}", timeout=60) as stream:
        raw = stream.read(CAP + 1)
    if sha(raw) != digest:
        raise ValueError("committed extraction changed")
    return raw, {"source": None, "runId": None, "artifactId": None, "sourceCommit": commit, "dataSha256": digest}


class Archives:
    """Each archive is listed, downloaded and verified once, even when it feeds several sources."""

    def __init__(self, pinned=None):
        self.pinned, self.lists, self.files = pinned, {}, {}

    def newest(self, source):
        if source not in self.lists:
            if self.pinned is None:
                found = latest_candidates(source)
            else:
                ids = sorted({r["artifactId"] for r in self.pinned if r["source"] == source})
                found = candidates([api(f"/artifacts/{int(i)}") for i in ids], source, lambda run: api(f"/runs/{int(run)}"))
            self.lists[source] = list(islice(found, ATTEMPTS))
        return self.lists[source]

    def members(self, source, art, names):
        if art["id"] not in self.files:
            raw = download(art["id"])
            collection, payload = verified_files(raw, source, art)
            self.files[art["id"]] = sha(raw), collection["created_at"], payload
        digest, created, payload = self.files[art["id"]]
        found = {}
        for name in names:
            hits = {sha(v): v for p, v in payload.items() if p.rsplit("/", 1)[-1] == name}
            if len(hits) != 1:
                raise ValueError(f"archive member {name}: {len(hits)} versions")
            [found[name]] = hits.values()
        receipt = {"source": source, "runId": art["workflow_run"]["id"], "artifactId": art["id"], "sourceCommit": art["workflow_run"]["head_sha"],
                   "archiveSha256": digest, "dataSha256": sha(b"".join(found[n] for n in names))}
        return found, receipt, created


def compile_source(name, files, register, receipt, created):
    out = Result(register)
    fees = SOURCES[name][2](files, out) or {}
    out.close()
    checked = {v[1] for codes in out.prices.values() for v in codes.values()}
    if len(checked) != 1 or (created and utc(max(checked)) > utc(created)):
        raise ValueError("invalid extraction date")
    short = {k: receipt.get(k) for k in ("source", "runId", "artifactId", "dataSha256")}
    direct, plans = offers_of(name, out, fees, short)
    return direct, plans, {**receipt, "sourceRetrievedAt": checked.pop(), "evses": len(out.prices["direct"]), "held": dict(out.held)}


def renew(name, archives, register, prior, base):
    """Newest archive that verifies and compiles; None when the served one is still the newest."""
    source, names = SOURCES[name][:2]
    if source is None:
        if prior and prior["base"] == base:
            return None, []
        raw, receipt = committed(name)
        return compile_source(name, {names[0]: raw}, register, receipt, None), []
    refused = []
    for art in archives.newest(source):
        if prior and prior["artifactId"] == art["id"] and prior["base"] == base:
            return None, refused
        try:
            files, receipt, created = archives.members(source, art, names)
            result = compile_source(name, files, register, receipt, created)
            if prior and utc(result[2]["sourceRetrievedAt"]) < utc(prior["sourceRetrievedAt"]):
                raise ValueError("older than the served extraction")
            bounded(name, result[2]["evses"], prior and prior["evses"])
            return result, refused
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            if archives.pinned is not None:
                raise
            refused.append({"artifactId": art["id"], "reason": f"{type(error).__name__}: {error}"[:500]})
    return None, refused or [{"reason": "no completed archive"}]


def loadmotion(archives, prior, served):
    """The collector's own offer file, only if it is newer and covers at least as much of the network."""
    source, name = LOADMOTION
    refused = []
    for art in archives.newest(source):
        if prior and prior["artifactId"] == art["id"]:
            return None, refused
        try:
            files, receipt, created = archives.members(source, art, (name,))
            doc = json.loads(files[name])
            if utc(doc["generatedAt"]) > utc(created) or utc(doc["generatedAt"]) < utc(served["generatedAt"]):
                raise ValueError("not newer than the served extraction")
            doc, kept = loaded(doc, served)
            points = {e for o in doc["directOffers"] for e in o.get("evseIds") or []}
            return (doc, {**receipt, "sourceRetrievedAt": doc["generatedAt"], "evses": len(points), "offers": len(doc["directOffers"]), "keptNetworks": kept}), refused
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            if archives.pinned is not None:
                raise
            refused.append({"artifactId": art["id"], "reason": f"{type(error).__name__}: {error}"[:500]})
    return None, refused or [{"reason": "no completed archive"}]


def replaced(name, direct, register, read):
    """Points of the older files the new extraction no longer prices: a few closed terminals, never a network."""
    old = set().union(*(codes_in(load(read(p)), register) for p in REPLACES[name].values()))
    lost = old - {key(e) for o in direct for e in o["evseIds"]}
    if len(lost) > max(3, 0.08 * len(old)):
        raise ValueError(f"{name} would lose {len(lost)} of {len(old)} priced points: {sorted(lost)[:12]}")
    return {"previouslyPriced": len(old), "noLongerPriced": len(lost), "sample": sorted(lost)[:12]}


def add_route(registry, served):
    """The new route, and the older files of the operators it now covers switched off (one price per point)."""
    retired = {r for name in served for r in REPLACES.get(name, ())}
    rows = [{**r, "active": False, "disabledReason": "Replaced by the daily extraction of the same operator."} if r.get("id") in retired else r
            for r in registry["sources"] if r.get("id") != ID]
    if any(r.get("path") == ROUTE["path"] for r in rows):
        raise ValueError("latest direct path already routed")
    return {**registry, "sources": [*rows, ROUTE]}


def footer(renewals, state):
    """Public footer: the date shown is the oldest extraction in use."""
    out = [r for r in renewals["sources"] if r["id"] != ID]
    oldest = min(state["sources"].values(), key=lambda r: utc(r["sourceRetrievedAt"]))
    out.append({"id": ID, "countries": ["FR"], "disposition": "accepted", "served": {
        "source": "Tarifs opérateurs France", "sourceRetrievedAt": oldest["sourceRetrievedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}})
    if state.get("loadmotion"):
        target = row({"sources": out}, LM_ID)
        r = state["loadmotion"]
        target.update(disposition="accepted", served={"source": "Load Motion", "sourceRetrievedAt": r["sourceRetrievedAt"], "runId": r["runId"],
                                                       "artifactId": r["artifactId"], "state": "accepted"})
    renewals["sources"] = out


def outrank(document):
    """Two readings of one operator: the price declared for the exact point stands, the other one serves the rest."""
    for first, second in OUTRANKS.items():
        better = {e for o in document["directOffers"] if mine(first, o) for e in o["evseIds"]}
        for offer in document["directOffers"]:
            if mine(second, offer):
                offer["evseIds"] = [e for e in offer["evseIds"] if e not in better]
    for last in YIELDS:  # Read on a third party's page or in free text: only where no other source has a price.
        better = {e for o in document["directOffers"] if not mine(last, o) for e in o["evseIds"]}
        for offer in document["directOffers"]:
            if mine(last, offer):
                offer["evseIds"] = [e for e in offer["evseIds"] if e not in better]
    document["directOffers"] = [o for o in document["directOffers"] if o["evseIds"]]


def drop_shared(document):
    """An EVSE claimed by two operators gets neither price."""
    owners = Counter(e for o in document["directOffers"] for e in set(o["evseIds"]))
    shared = {e for e, n in owners.items() if n > 1}
    if len(shared) > 50:
        raise ValueError(f"{len(shared)} EVSE claimed by several operators")
    for part in ("directOffers", "subscriptionOffers"):
        for offer in document[part]:
            offer["evseIds"] = [e for e in offer["evseIds"] if e not in shared]
        document[part] = [o for o in document[part] if o["evseIds"]]
    return len(shared)


def evaluate(base, engine, selection=None, apply=False):
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    renewals = json.loads(read(RENEWALS))
    owner = row(renewals, RECEIPT)
    prior = owner.get("operatorReceipts", {}).get(ID) or {"sources": {}}
    old = json.loads(read(PATH)) if PATH in manifest["files"] else {"directOffers": [], "subscriptionOffers": []}
    static = manifest["files"][STATIC]
    cards = [o for p in (CARDS, ETOTEM) if p in manifest["files"] for o in json.loads(read(p))["directOffers"]]
    register = Register(json.loads(gzip.decompress(read(STATIC))), (e for o in cards for e in o.get("evseIds") or []))
    pinned = None if selection is None else [r for r in selection["receipts"].values() if r["artifactId"]]
    archives = Archives(pinned)
    wanted = SOURCES if selection is None else [n for n in SOURCES if n in selection["receipts"]]

    new, state, report = copy.deepcopy(old), copy.deepcopy(prior), {}
    receipts, gone = {}, {}
    for name in wanted:
        before = prior["sources"].get(name)
        try:
            result, refused = renew(name, archives, register, before, static)
            if result and name in REPLACES and not before:
                gone[name] = replaced(name, result[0], register, read)
        except (OSError, ValueError) as error:
            if selection is not None:
                raise
            result, refused = None, [{"reason": f"{type(error).__name__}: {error}"[:500]}]
        if result:
            direct, plans, receipt = result
            if name in REPLACES and not before:
                receipt["replaces"] = gone[name]
            for part, rows in (("directOffers", direct), ("subscriptionOffers", plans)):
                new[part] = [o for o in new[part] if not mine(name, o)] + rows
            receipts[name] = receipt
            state["sources"][name] = {**receipt, "base": static}
        report[name] = {"decision": "renewed" if result else "kept" if before else "not_served", "refused": refused,
                        **{k: (state["sources"].get(name) or {}).get(k) for k in ("sourceRetrievedAt", "evses", "held")}}
    served_lm = json.loads(read(LM_PATH))
    new_lm = None
    if selection is None or "loadmotion" in selection["receipts"]:
        try:
            result, refused = loadmotion(archives, prior.get("loadmotion"), served_lm)
        except (OSError, ValueError) as error:
            if selection is not None:
                raise
            result, refused = None, [{"reason": f"{type(error).__name__}: {error}"[:500]}]
        if result:
            new_lm, receipts["loadmotion"] = result
            state["loadmotion"] = receipts["loadmotion"]
        report["loadmotion"] = {"decision": "renewed" if result else "kept", "refused": refused, "sourceRetrievedAt": (new_lm or served_lm)["generatedAt"],
                                "keptNetworks": (state.get("loadmotion") or {}).get("keptNetworks")}
    if selection is not None and receipts != selection["receipts"]:
        differs = sorted(n for n in {*receipts, *selection["receipts"]} if receipts.get(n) != selection["receipts"].get(n))
        raise ValueError(f"source archives changed since qualification: {differs}")
    if not receipts:
        return {"decision": "unchanged", "publication": False, "sources": report}

    outrank(new)
    shared = drop_shared(new)
    new = {"schemaVersion": 1, "country": "FR", "generatedAt": max(r["sourceRetrievedAt"] for r in state["sources"].values()),
           "directOffers": sorted(new["directOffers"], key=lambda o: o["id"]), "subscriptionOffers": sorted(new["subscriptionOffers"], key=lambda o: o["id"])}
    lm = new_lm or served_lm
    checked = subprocess.run(["node", "scripts/verify_fr_latest_direct.cjs"], input=json.dumps({"latest": new, "loadmotion": lm, "previousLoadmotion": precise(served_lm)}),
                             text=True, capture_output=True)
    if checked.returncode:
        raise ValueError("engine check: " + checked.stderr[-1500:])
    files = {PATH: encode(new), REGISTRY: encode(add_route(json.loads(read(REGISTRY)), state["sources"]))}
    if new_lm:
        files[LM_PATH] = encode(new_lm)
    state.update(policy=POLICY, files={PATH: sha(files[PATH]), **({LM_PATH: sha(files.get(LM_PATH) or read(LM_PATH))} if state.get("loadmotion") else {})})
    owner.setdefault("operatorReceipts", {})[ID] = state
    footer(renewals, state)
    files[RENEWALS] = encode(renewals)
    files = {p: b for p, b in files.items() if manifest["files"].get(p) != sha(b)}
    manifest["files"].update({p: sha(b) for p, b in files.items()})
    if apply:
        for p, b in files.items():
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            (base / p).write_bytes(b)
        (base / DATA).write_bytes(encode(manifest))
    return {"decision": "accepted", "publication": False, "receipts": receipts, "sources": report, "evseClaimedTwice": shared,
            "runtimeProof": json.loads(checked.stdout), "parentRevision": pointer["revision"], "changedPaths": sorted(files)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "apply", "paths"))
    parser.add_argument("--base", type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    if a.mode == "paths":
        print("\n".join((DATA, REGISTRY, RENEWALS, STATIC, CARDS, ETOTEM, LM_PATH, PATH, *(p for files in REPLACES.values() for p in files.values()))))
        return
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    print(json.dumps(evaluate(a.base, a.engine, chosen, a.mode == "apply"), sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
