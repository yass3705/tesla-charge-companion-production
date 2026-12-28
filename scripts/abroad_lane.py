"""What the services priced outside France share (stage_electra_abroad.py, stage_ev_abroad.py): the points that TCC shows in a
country, the price tiles, the registry, the receipts, the publication and what a global build keeps. Each country is renewed
on its own; one that fails keeps its served prices."""
import argparse, gzip, json, math, re, shutil, subprocess, tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from stage_v9_collection import api, download, sha, utc, verified_files
from stage_verified_uk_pcpr import encode, family, verified_file

COUNTRIES = ("BE", "CH", "DE", "ES", "GB", "IT", "LU", "NL", "PT")
DATA, POINTER = "data-manifest.json", "current.json"
REGISTRY, RENEWALS = "runtime/data/v9/source-registry.json", "snapshot-inputs/source-renewals.json"
DUTCH, DUTCH_RECEIPT = "data/national/netherlands_dotnl/normalized.json.gz", "snapshot-inputs/NL/source-receipt.json"
CODE = re.compile(r"(?!CP\d)[A-Z]{2}[A-Z0-9]{3}[A-Z0-9]{2,}")
ZONES = {"BE": "Europe/Brussels", "CH": "Europe/Zurich", "DE": "Europe/Berlin", "ES": "Europe/Madrid", "GB": "Europe/London", "IT": "Europe/Rome", "LU": "Europe/Luxembourg", "NL": "Europe/Amsterdam", "PT": "Europe/Lisbon"}
key = lambda x: re.sub("[^A-Z0-9]", "", str(x or "").upper())


@dataclass(frozen=True)
class Lane:
    id: str        # registry sources: <id>-<country>; files: runtime/data/v9/<id>/<country>/
    label: str
    policy: str    # another version compiles every country again
    priority: int
    refresh: str
    text: str

    @property
    def root(self):
        return f"runtime/data/v9/{self.id}/"

    def source_id(self, country):
        return f"{self.id}-{country.lower()}"

    def folder(self, country):
        return f"{self.root}{country}/"

    def route(self, country):
        root = self.folder(country).removeprefix("runtime/")
        return {"id": self.source_id(country), "label": f"{self.label} {country}", "adapter": "direct-offer-sharded-v1", "manifest": root + "manifest.json", "root": root, "countries": [country],
                "capabilities": ["tariff"], "priority": {"tariff": self.priority}, "refresh": self.refresh, "active": True, "optional": True, "policy": self.text}

    def files_of(self, country, tiles, summary, receipt):
        files, listed = {}, []
        for name, offers in sorted(tiles.items()):
            body = gzip.compress(encode({"schemaVersion": 1, "country": country, "emspOffers": sorted(offers, key=lambda o: o["id"])}), 9, mtime=0)
            a, b = map(int, name[2:].split("_"))
            files[f"{self.folder(country)}{name}.json.gz"] = body
            listed.append({"id": name, "file": name + ".json.gz", "minLat": a / 4, "maxLat": (a + 1) / 4, "minLon": b / 4, "maxLon": (b + 1) / 4, "count": len(offers), "bytes": len(body), "sha256": sha(body)})
        files[self.folder(country) + "manifest.json"] = encode({"schemaVersion": 1, "country": country, "generatedAt": receipt["sourceRetrievedAt"], "offerCount": summary["offers"], "tiles": listed, "receipt": receipt, "summary": summary})
        return files

    def connect(self, registry, renewals, receipts):
        """The registry rows and the date shown at the bottom of the page."""
        mine = {self.source_id(c) for c in receipts}
        registry["sources"] = [*(r for r in registry["sources"] if r["id"] not in mine), *(self.route(c) for c in sorted(receipts))]
        oldest = min(receipts.values(), key=lambda r: utc(r["sourceRetrievedAt"]))
        renewals["sources"] = [*(r for r in renewals["sources"] if r["id"] != self.id), {"id": self.id, "countries": sorted(receipts), "disposition": "accepted", "operatorReceipts": {self.id: {"policy": self.policy, "countries": receipts}},
                               "served": {"source": self.label + " hors de France", "sourceRetrievedAt": oldest["sourceRetrievedAt"], "runId": oldest["runId"], "artifactId": oldest["artifactId"], "state": "accepted"}}]

    def served_receipts(self, renewals):
        state = next((r for r in renewals["sources"] if r["id"] == self.id), {}).get("operatorReceipts", {}).get(self.id) or {}
        return state.get("countries", {}), state.get("policy")

    def retain(self, target, source, old, manifest):
        """Keep the served prices when a global build, which does not make them, is published."""
        before, files = old["files"], manifest["files"]
        if RENEWALS not in before or RENEWALS not in files:
            return None
        def served(p):
            raw = (target / p).read_bytes()
            if sha(raw) != before[p] or ".." in p:
                raise ValueError(f"{self.id} retention: unverified {p}")
            return raw
        receipts, policy = self.served_receipts(json.loads(served(RENEWALS)))
        if not receipts or family(policy) != family(self.policy):
            return None
        for p in [p for p in files if p.startswith(self.root) and p not in before]:
            del files[p]
        kept = [p for p in before if p.startswith(self.root)]
        for p in kept:
            raw = served(p)
            (source / p).parent.mkdir(parents=True, exist_ok=True)
            (source / p).write_bytes(raw)
            files[p] = before[p]
        docs = {}
        for p in (REGISTRY, RENEWALS):
            raw = (source / p).read_bytes()
            if sha(raw) != files[p]:
                raise ValueError(f"{self.id} retention: unverified {p}")
            docs[p] = json.loads(raw)
        self.connect(docs[REGISTRY], docs[RENEWALS], receipts)
        for p, doc in docs.items():
            (source / p).write_bytes(encode(doc))
            files[p] = sha(encode(doc))
        return {"id": self.id, "keptFiles": len(kept), "countries": sorted(receipts)}


def zone(country, lat, lon=0):
    """Local time, which the price grids need and which the page does not know in every country."""
    if country == "PT" and lon < -13:
        return "Atlantic/Azores" if lon < -20 else "Atlantic/Madeira"
    return "Atlantic/Canary" if country == "ES" and lat < 30 else ZONES[country]


def dutch(artifact):
    """station -> [(code, {(kind, kW)})]: the points behind the lines of the served Dutch inventory."""
    art = api(f"/artifacts/{int(artifact)}")
    payload = verified_files(download(art["id"]), "NL:dotnl", art)[1]
    return dutch_points(json.loads(gzip.decompress(payload[DUTCH]))["stations"])


def dutch_points(stations):
    fast = lambda c: str(c.get("powerType")).upper() == "DC" or any(w in str(c.get("standard")).upper() for w in ("CHADEMO", "COMBO", "CCS"))
    return {s["stationId"]: [(e.get("evseId"), {("DC" if fast(c) else "AC", round(max(.1, float(c.get("powerKw") or 11)), 1)) for c in e.get("connectors") or []}) for e in s.get("evses") or []] for s in stations}


def register(points, codes, lines=None):
    """(rows in the form of the French register, code -> what the site calls this point). codes: those that the service gives."""
    rows, target, unnamed = [], {}, 0
    for ident, name, address, lat, lon, operator, evses in points:
        groups = defaultdict(list)
        if lines is not None:
            shown = defaultdict(list)
            for evse, _, plugs in evses:
                for kind, power in plugs:
                    shown[kind, round(power, 1)].append(evse)
            for raw, plugs in lines.get(ident.removeprefix("NL:national:"), ()):
                if CODE.fullmatch(key(raw)) and len(plugs) == 1 and (plug := next(iter(plugs))) in shown:
                    groups[plug].append(key(raw))
                    target[key(raw)] = ((ident, *plug), tuple(sorted(set(shown[plug]))))
        else:
            for evse, aliases, plugs in evses:
                named = [k for k in map(key, (evse, *aliases)) if CODE.fullmatch(k)]
                raw = next((k for k in named if k in codes), named[0] if named else None)
                if raw is None:  # a point without an international code can still be linked through its station
                    unnamed += 1
                    raw = f"TCC{unnamed}"
                target[raw] = (None, (evse,))
                for kind, power in {(k, p) for k, p in plugs if p > 0}:
                    groups[kind, power].append(raw)
        if groups:
            rows.append([ident, name, address, lat, lon, operator, None, None, [[None, None, k, p, len(found), [], found] for (k, p), found in sorted(groups.items())]])
    return rows, target


def scope(station, evses):
    """Dutch lines have the same names in every station ("dotnl-0-ac-11_0"): such a price is told by station, current and power."""
    return {"stationIds": [station[0]], "connectorKinds": [station[1]], "minPowerKw": station[2], "maxPowerKw": station[2]} if station else {"evseIds": evses}


def points_of(assets, base, country):
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "points.json"
        done = subprocess.run(["node", "--max-old-space-size=3500", "scripts/abroad_points.cjs", str(assets), str(base), country, str(out)], text=True, capture_output=True)
        if done.returncode:
            raise ValueError("inventory: " + done.stderr[-800:])
        return json.loads(out.read_bytes())


def reached(assets, base, country, source):
    done = subprocess.run(["node", "--max-old-space-size=3500", "scripts/abroad_points.cjs", str(assets), str(base), country, "--lane", source], text=True, capture_output=True)
    if done.returncode:
        raise ValueError("lane: " + done.stderr[-800:])
    return json.loads(done.stdout)


def publish(lane, base, engine, assets, readings, compiled, check):
    """readings: country -> (identity of the reading, receipt); compiled(country, points, dutch lines) -> (tiles, summary)."""
    pointer, raw = json.loads((base / POINTER).read_bytes()), (base / DATA).read_bytes()
    manifest = json.loads(raw)
    if sha(raw) != pointer["manifestSha256"] or manifest["engine"] != engine:
        raise ValueError("parent manifest or engine")
    read = lambda p: verified_file(base, manifest, p)
    renewals, registry = json.loads(read(RENEWALS)), json.loads(read(REGISTRY))
    receipts, policy = lane.served_receipts(renewals)
    receipts, report, before, changed = dict(receipts) if policy == lane.policy else {}, {}, dict(manifest["files"]), []
    with ThreadPoolExecutor(3) as pool:
        inventories = dict(zip(readings, pool.map(lambda c: points_of(assets, base, c), readings)))
    for country, (identity, receipt) in readings.items():
        prior = receipts.get(country)
        inventory = sha(json.dumps(inventories[country], sort_keys=True).encode())
        if prior and prior.get("reading", prior["artifactId"]) == identity and prior["inventorySha256"] == inventory:
            report[country] = {"decision": "unchanged"}
            continue
        if prior and utc(prior["sourceRetrievedAt"]) > utc(receipt["sourceRetrievedAt"]):
            report[country] = {"decision": "unchanged", "reason": "older than the served reading"}
            continue
        try:
            lines = dutch(json.loads(read(DUTCH_RECEIPT))["artifactId"]) if country == "NL" else None
            tiles, summary = compiled(country, inventories[country], lines)
            if summary.get("unpriced") and not prior:
                report[country] = {"decision": "no_price", **summary}
                continue
            if not summary["points"] or prior and summary["points"] < .9 * prior["points"]:
                raise ValueError(f"far fewer prices than served: {summary}")
            summary["engine"] = check(tiles)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            report[country] = {"decision": "kept", "reason": f"{type(error).__name__}: {error}"[:1500]}
            continue
        receipts[country] = {**receipt, "reading": identity, "inventorySha256": inventory, "points": summary["points"]}
        for p in [p for p in manifest["files"] if p.startswith(lane.folder(country))]:
            del manifest["files"][p]
        shutil.rmtree(base / lane.folder(country), ignore_errors=True)
        for p, body in lane.files_of(country, tiles, summary, receipts[country]).items():
            if len(body) > 20_000_000:
                raise ValueError("tile too large: " + p)
            (base / p).parent.mkdir(parents=True, exist_ok=True)
            (base / p).write_bytes(body)
            manifest["files"][p] = sha(body)
        changed.append(country)
        report[country] = {"decision": "renewed", **summary}
    if not changed:
        return {"decision": "unchanged", "publication": False, "countries": report}
    lane.connect(registry, renewals, receipts)
    for p, doc in ((REGISTRY, registry), (RENEWALS, renewals)):
        (base / p).write_bytes(encode(doc))
        manifest["files"][p] = sha(encode(doc))
    manifest["files"] = dict(sorted(manifest["files"].items()))
    (base / DATA).write_bytes(encode(manifest))
    moved = sorted(p for p in {*before, *manifest["files"]} if before.get(p) != manifest["files"].get(p))
    if any(not p.startswith(lane.root) and p not in (REGISTRY, RENEWALS) for p in moved):
        raise ValueError("publication scope")
    # Read again by the engine of the site: every price must reach the points it was made for.
    with ThreadPoolExecutor(3) as pool:
        for country, seen in zip(changed, pool.map(lambda c: reached(assets, base, c, lane.source_id(c)), changed)):
            told = report[country]["points"] + report[country]["pointsWithSeveralPrices"]
            if not .98 * told <= seen["points"] <= 1.02 * told:
                raise ValueError(f"{country}: {seen} instead of {told} points")
            report[country]["seenBySite"] = seen
    return {"decision": "accepted", "publication": False, "countries": report, "changedPaths": len(moved), "parentRevision": pointer["revision"]}


def command(evaluate, text):
    parser = argparse.ArgumentParser(description=text)
    parser.add_argument("mode", choices=("select", "apply"))
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--selection", type=Path)
    a = parser.parse_args()
    chosen = None
    if a.mode == "apply":
        chosen = json.loads(a.selection.read_bytes())
        if chosen["decision"] != "accepted" or chosen["publication"] is not False:
            raise ValueError("selection scope")
    print(json.dumps(evaluate(a.base, a.engine, a.assets, chosen), sort_keys=True, ensure_ascii=False))
