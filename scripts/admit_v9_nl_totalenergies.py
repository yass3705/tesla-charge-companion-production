"""Project archived Dutch visitor PAYG proof onto unchanged national connector identities."""
from collections import defaultdict, Counter
import gzip
import json
import os
from pathlib import Path
import tempfile

from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes
from import_v9_bundle import verify

SOURCE = "NL:totalenergies_direct_exact"
POLICIES = ("officialWebApi","directCpoOnly","paygOnly","emptySubEmspOnly","exactEvseAndConnectorMatchOnly",
            "visitorHostingExcluded","prixFlexAndVarpriceExcluded","noStationInheritance")


def project(national, overlay, operator_sha, national_sha):
    from v9_rebuild.canonical import key, validate
    if (national["source"]["id"] != "NL:dotnl_static" or overlay.get("partyId")!="GFX" or
            overlay.get("country")!="NL" or any(overlay["policy"].get(k) is not True for k in POLICIES)):
        raise ValueError("Invalid national source or PAYG policy")
    operators = {r["id"]:r for r in national["cpos"]}
    evses = {r["id"]:r for r in national["evses"]}
    national_offers = {r["scope"].get("connectorId") for r in national["offers"]}
    lookup = defaultdict(list)
    for c in national["connectors"]:
        e = evses[c["evseId"]]
        lookup[(e["officialEvseId"],c["officialConnectorId"])].append((e,c))
    output = {"schemaVersion":1,"countries":[{"code":"NL"}],"source":{"id":SOURCE,"generatedAt":overlay["generatedAt"],
              "artifactSha256":operator_sha,"nationalCanonicalSha256":national_sha,"rawDataset":overlay["dataset"]},
              "offers":[],"tariffCatalog":{}}
    selected = {k:set() for k in ("evses","connectors","stations","cpos")}
    seen = set()
    rejected = []
    for row in overlay["matches"]:
        identity = row["evseId"],row["connectorId"]
        t = row["tariffKey"]
        tariff = overlay["tariffs"][t]
        md = tariff["sourceMetadata"]
        if (not all(identity) or identity in seen or row.get("match")!="exact_evse_and_connector" or
                not row.get("sourceLocationId") or not row.get("sourceProductKey") or
                tariff["tariffKey"]!=t or tariff["countryCode"]!="NL" or tariff["partyId"]!="GFX" or
                tariff.get("sourceKind")!="official_cpo_payg_portal" or
                any(md.get(k) is not True for k in ("cpoOnly","emspExcluded","roamingExcluded","fixedPriceOnly","priceTtc"))):
            raise ValueError("Duplicate or incompatible supplier evidence")
        seen.add(identity)
        pairs=lookup.get(identity,[])
        reason=None
        if len(pairs)!=1:
            reason="national_identity_ambiguous" if pairs else "national_identity_missing"
        else:
            e,c=pairs[0]
            if operators[e["cpoId"]]["sourceOperatorId"]!="GFX":
                reason="national_operator_mismatch"
            elif c["id"] in national_offers or c["rawSourceFields"].get("tariffKeys"):
                reason="national_tariff_preserved"
        if reason:
            rejected.append({"evseId":identity[0],"connectorId":identity[1],"reason":reason})
            continue
        selected["stations"].add(e["stationId"]);selected["evses"].add(e["id"])
        selected["connectors"].add(c["id"]);selected["cpos"].add(e["cpoId"])
        output["tariffCatalog"][t]=tariff
        output["offers"].append({"id":key("NL",SOURCE,"offer",[*identity,t]),"channel":"Direct",
            "sourceTariffKey":t,"scope":{"evseId":e["id"],"connectorId":c["id"]},
            "sourceMatch":row,"rawOffer":{"tariffKey":t},"calculationStatus":"not_evaluated"})
    for group,ids in selected.items():
        output[group]=[r for r in national[group] if r["id"] in ids]
    output["offers"].sort(key=lambda o:o["id"])
    validate(output)
    return output,rejected


def compose(base,generation,destination):
    if ROOT in (destination.resolve(),*destination.resolve().parents):
        raise ValueError("Private output required")
    meta=(generation/"manifest.json").read_bytes()
    if digest(meta)!=generation.name:
        raise ValueError("Invalid operator generation")
    ref=json.loads(meta)["operators"]["totalenergies"]
    blob=(generation/ref["path"]).read_bytes()
    if digest(blob)!=ref["sha256"]:
        raise ValueError("Consolidated file SHA mismatch")
    component,=[r for r in json.loads(gzip.decompress(blob))["components"] if r["role"]=="nl_exact_overlay"]
    manifest=verify(base)
    nat,=[r for r in manifest["sources"] if r["source"]=="NL:dotnl_static"]
    doc,rejected=project(json.loads((base/nat["path"]).read_bytes()),component["payload"],ref["sha256"],nat["sha256"])
    raw=manifest_bytes(doc)
    path="NL__totalenergies_direct_exact.json"
    previous=[r for r in manifest["sources"] if r["source"]==SOURCE]
    if previous:
        old=json.loads((base/previous[0]["path"]).read_bytes())
        from datetime import datetime
        if datetime.fromisoformat(old["source"]["generatedAt"].replace("Z","+00:00"))>datetime.fromisoformat(doc["source"]["generatedAt"].replace("Z","+00:00")):
            raise ValueError("Stale PAYG overlay")
    entry=dict(nat,source=SOURCE,path=path,sha256=digest(raw),sourceArtifactSha256=ref["sha256"])
    manifest["sources"]=[r for r in manifest["sources"] if r["source"]!=SOURCE]
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        stage=Path(tmp)/"candidate";stage.mkdir()
        for row in manifest["sources"]:
            copy_preview_file(base/row["path"],stage/row["path"])
        (stage/path).write_bytes(raw)
        manifest["sources"]=sorted([*manifest["sources"],entry],key=lambda r:r["source"])
        wire=manifest_bytes(manifest);(stage/"manifest.json").write_bytes(wire)
        pinned=stage.rename(Path(tmp)/digest(wire));verify(pinned)
        target=destination/pinned.name
        if target.exists():verify(target)
        else:pinned.rename(target)
    decisions=manifest_bytes({"generation":generation.name,"bundle":target.name,"source":SOURCE,"national":nat["sha256"],
                              "operator":ref["sha256"],"excluded":rejected})
    proof_id=digest(decisions)
    folder=destination.parent/"qualification"
    folder.mkdir(exist_ok=True)
    file=folder/(proof_id+".json")
    if file.exists():
        if digest(file.read_bytes())!=proof_id:raise ValueError("Stored qualification evidence changed")
    else:
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as handle:
            handle.write(decisions)
        os.replace(handle.name,file)
    return {"bundle":target.name,"overlay":ref["sha256"],"national":nat["sha256"],"sourceDate":doc["source"]["generatedAt"],
            "offers":len(doc["offers"]),"qualificationSha256":proof_id,"exclusions":dict(Counter(r["reason"] for r in rejected)),"unassigned":rejected}
