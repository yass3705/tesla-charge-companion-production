"""Scoped same-runtime refresh for the four existing reviewed British PCPR routes.

Only Data Lab's exact public final-format artifacts are accepted. No supplier
requests, new credentials, price inference, or destructive inventory replacement.
"""
import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess
from stage_v9_collection import api, candidates, download, latest_candidates, sha, utc
from qualify_v9_ocpi_collection import FORMATS, inputs, input_paths, prepare

ROUTES = {
    "GB:gridserve_pcpr": ("uk-gridserve-pcpr-direct", "uk-open-feeds-v1"),
    "GB:blink_pcpr": ("uk-blink-pcpr-direct", "uk-open-feeds-v1"),
    "GB:allego_uk_pcpr": ("allego-uk-pcpr-direct", "uk-pcpr-v1"),
    "GB:source_ev_pcpr": ("uk-source-ev-pcpr-direct", "uk-open-feeds-v1"),
}
REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
DATA = "data-manifest.json"
POINTER = "current.json"
HEX = re.compile(r"[a-f0-9]{64}")


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))+"\n").encode()


def paths(source):
    data, audit = inputs(source)
    return ("snapshot-inputs/UK/sources/"+Path(data).name,
            "snapshot-inputs/UK/reports/"+Path(audit).name)


def row(doc, source_id):
    hits = [entry for entry in doc["sources"] if entry.get("id") == source_id]
    if len(hits) != 1:
        raise ValueError("Missing or duplicate runtime source")
    return hits[0]


def registry_ok(registry, source):
    runtime_id, adapter = ROUTES[source]
    target = row(registry, runtime_id)
    if (target.get("active") is not True or target.get("adapter") != adapter
            or target.get("countries") != ["GB"] or target.get("path") != "../"+paths(source)[0]):
        raise ValueError("The reviewed source is not active on the expected runtime adapter")
    return target


def keys(raw):
    """Retention guard: distinct physical identities and priced exact connectors."""
    data = json.loads(gzip.decompress(raw))
    [provider] = data["sources"]
    all_keys, priced = set(), set()
    for location in provider["locations"]:
        for evse in location["evses"]:
            for connector in evse["connectors"]:
                k = (location["id"], evse.get("evse_id") or evse["uid"], connector["id"])
                if not all(k) or k in all_keys:
                    raise ValueError("Missing or duplicated exact native connector")
                all_keys.add(k)
                if connector.get("tariff_ids"):
                    priced.add(k)
    if not all_keys or not priced:
        raise ValueError("Empty native direct source")
    return all_keys, priced


def additional_contract(source, files):
    """Reuse the stricter business contracts of the existing global compiler."""
    data_file, audit_file = inputs(source)
    raw = json.loads(gzip.decompress(files[data_file]))
    audit = json.loads(files[audit_file])
    [provider] = raw["sources"]
    if source == "GB:allego_uk_pcpr" and (
        audit.get("sourceId") != ROUTES[source][0] or audit.get("publicConnectors") != audit.get("exactPricedConnectors")
    ):
        raise ValueError("Allego exact public census incomplete")
    if source == "GB:blink_pcpr" and audit.get("provider") != "Blink Charging":
        raise ValueError("Blink audit operator mismatch")
    if source == "GB:source_ev_pcpr":
        if audit.get("provider") != "Source EV" or set(t["id"] for t in provider["tariffs"])-{"GB*SGB_02", "GB*SGB_02_22Kw_AC"}:
            raise ValueError("Source EV tariff identity")
        for location in provider["locations"]:
            if not "".join(c for c in location["operator"]["name"].lower() if c.isalnum()).startswith("sourceev"):
                raise ValueError("Source EV source identity")
            for evse in location["evses"]:
                if evse.get("status") not in {"AVAILABLE", "CHARGING"}:
                    raise ValueError("Source EV inactive EVSE")
                for c in evse["connectors"]:
                    if c.get("standard") not in {"IEC_62196_T2", "IEC_62196_T2_COMBO"} or not set(c.get("tariff_ids") or []).issubset(c.get("sourceTariffIds") or []):
                        raise ValueError("Source EV exact source tariff references")


def newer(old, receipt):
    return not old or (
        type(old.get("runId")) is int and receipt["runId"] > old["runId"] and
        utc(receipt["sourceRetrievedAt"]) > utc(old["sourceRetrievedAt"])
    )


def verified_file(base, manifest, name):
    f = base/name
    if not f.resolve().is_relative_to(base.resolve()) or f.is_symlink():
        raise ValueError("Unsafe serving path")
    data = f.read_bytes()
    if sha(data) != manifest["files"].get(name):
        raise ValueError("Serving data differs from signed manifest")
    return data


def inspect_parent(base, source, engine):
    raw = (base/DATA).read_bytes()
    parent = json.loads((base/POINTER).read_bytes())
    if not HEX.fullmatch(parent.get("manifestSha256","")) or sha(raw) != parent["manifestSha256"]:
        raise ValueError("Exact parent pointer differs")
    manifest = json.loads(raw)
    if manifest.get("engine") != engine or not HEX.fullmatch(engine):
        raise ValueError("Serving runtime and manifest differ")
    registry = json.loads(verified_file(base,manifest,REGISTRY))
    registry_ok(registry,source)
    doc = json.loads(verified_file(base,manifest,RENEWALS))
    current = row(doc,ROUTES[source][0])
    if current.get("countries") != ["GB"]:
        raise ValueError("Serving renewal not British")
    runtime,audit = paths(source)
    incumbent = verified_file(base,manifest,runtime)
    verified_file(base,manifest,audit)
    return manifest,doc,current,incumbent,parent


def verify_runtime(source, files):
    data_file,audit_file=inputs(source)
    witness={"data":json.loads(gzip.decompress(files[data_file])),"audit":json.loads(files[audit_file])}
    script=Path(__file__).with_name('verify_uk_pcpr_native.cjs')
    result=subprocess.run(['node',str(script),source],input=encode(witness),capture_output=True,check=True,timeout=60)
    return json.loads(result.stdout)


def evaluate(base, source, engine, artifact, raw, *, publish=False, runtime_verify=verify_runtime):
    manifest,doc,current,incumbent,parent = inspect_parent(base,source,engine)
    files,receipt = prepare(source,raw,artifact)
    additional_contract(source,files)
    old = current.get("served")
    report={"source":source,"runtimeSource":ROUTES[source][0],"parentRevision":parent["revision"],
            "receipt":receipt,"publication":False}
    if not newer(old,receipt):
        return {**report,"decision":"unchanged_or_older"}
    report["runtimeProof"]=runtime_verify(source,files)
    data_file,audit_file = inputs(source)
    before, before_priced = keys(incumbent)
    after, after_priced = keys(files[data_file])
    census={"oldConnectors":len(before),"newConnectors":len(after),
            "oldPriced":len(before_priced),"newPriced":len(after_priced),
            "missingConnectors":len(before-after),"missingOldPriced":len(before_priced-after_priced),
            "addedConnectors":len(after-before),"newPricedKeys":len(after_priced-before_priced)}
    report["census"]=census
    # A provider's omission is not proof of withdrawal. Never let a partial
    # update erase previously verified inventory or exact offers. Other routes
    # remain independent. Missing identities need the separate residual audit.
    if before-after or before_priced-after_priced:
        return {**report,"decision":"hold_missing_previous_scope"}
    runtime,audit = paths(source)
    target = {runtime:files[data_file],audit:files[audit_file]}
    if {data_file,audit_file} - set(receipt["files"]) or any(
        sha(files[k]) != receipt["files"][k] for k in receipt["files"]
    ):
        raise ValueError("Qualified source data changed")
    served = {"state":"accepted", **receipt, "rejectedNewerArchives":[]}
    current.update(disposition="accepted",served=served,selection={
        "collection":source,"runtimeSource":ROUTES[source][0],"disposition":"staged",
        **{k:receipt[k] for k in ("artifactId","runId","sourceRetrievedAt")},
        "rejectedNewerArchives":[]})
    target[RENEWALS]=encode(doc)
    manifest["files"].update({k:sha(v) for k,v in target.items()})
    if publish:
        for path,body in target.items():
            (base/path).write_bytes(body)
        (base/DATA).write_bytes(encode(manifest))
    return {**report,"decision":"accepted","changedPaths":sorted(target),"publication":False}


def fetch_exact(source, artifact_id):
    metadata = api(f"/artifacts/{int(artifact_id)}")
    if metadata.get("id")!=artifact_id:
        raise ValueError("Artifact identity differs")
    return next(candidates([metadata],source,lambda run:api(f"/runs/{int(run)}")))


def select(base,source,engine):
    _,_,current,_,parent=inspect_parent(base,source,engine)
    old=current.get("served") or {}
    for artifact in latest_candidates(source):
        if artifact["id"] == old.get("artifactId"):
            return {"source":source,"decision":"unchanged_or_older","artifactId":artifact["id"],
                    "parentRevision":parent["revision"],"publication":False}
        # Only the newest completed eligible source is considered. If it is
        # invalid or incomplete, retain the last good rather than silently
        # reporting a historic fallback as freshly collected.
        return evaluate(base, source,engine,artifact,download(artifact["id"]))
    return {"source":source,"decision":"no_current_verified_archive","publication":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","apply","paths"))
    parser.add_argument("source",choices=ROUTES)
    parser.add_argument("--base",type=Path)
    parser.add_argument("--engine")
    parser.add_argument("--selection",type=Path)
    args=parser.parse_args()
    if args.mode=="paths":
        print("\n".join(paths(args.source)));return
    if args.mode=="select":
        report=select(args.base,args.source,args.engine)
    else:
        selected=json.loads(args.selection.read_bytes())
        if selected["source"]!=args.source or selected["decision"]!="accepted" or selected["publication"] is not False:
            raise ValueError("No matching selected receipt")
        receipt=selected["receipt"]
        artifact=fetch_exact(args.source,receipt["artifactId"])
        raw=download(artifact["id"])
        # Exact byte and origin equality across qualification and actual writer.
        files,again=prepare(args.source,raw,artifact)
        if again!=receipt:
            raise ValueError("Admitted archive changed between qualification and writer")
        report=evaluate(args.base,args.source,args.engine,artifact,raw,publish=True)
    print(json.dumps(report,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":
    main()
