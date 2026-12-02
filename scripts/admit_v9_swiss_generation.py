"""Qualify a scheduled Swiss public catalogue against its national and tariff inputs."""
import argparse
import gzip
import json
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from import_v9_bundle import verify
from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes


def compose(base, generation, destination):
    from v9_rebuild.canonical import normalize_swiss

    destination = destination.resolve()
    if ROOT in (destination, *destination.parents) or base.resolve() in (destination, *destination.parents):
        raise ValueError("An isolated destination is required")
    meta = (generation / "manifest.json").read_bytes()
    if digest(meta) != generation.name:
        raise ValueError("Invalid generation")
    receipt = json.loads(meta)
    state = (generation / "state-manifest.json").read_bytes()
    if digest(state) != receipt["stateManifestSha256"]:
        raise ValueError("Invalid state manifest")
    inputs = json.loads(state)["files"]
    def aggregate(source):
        row = receipt["aggregates"][source]
        raw = (generation / row["path"]).read_bytes()
        if digest(raw) != row["sha256"]:
            raise ValueError("Aggregate file hash mismatch")
        data = gzip.decompress(raw)
        if digest(data) != row["uncompressedSha256"]:
            raise ValueError("Aggregate content hash mismatch")
        return json.loads(data)
    national = "CH:swiss_integration"
    catalogue = aggregate("CH:swiss_bundle")
    public = aggregate(national)
    def key(row):
        return row["operatorId"], row["evseId"], row.get("chargingStationId",row.get("stationId"))
    accessible = {"Free publicly accessible","Paying publicly accessible"}
    if (any(r["accessibility"] not in accessible | {"Restricted access","Test Station"} for r in catalogue["evses"])
            or any(r["accessibility"] not in accessible for r in public["evses"])
            or Counter(key(r) for r in catalogue["evses"] if r["accessibility"] in accessible)
            != Counter(key(r) for r in public["evses"])):
        raise ValueError("Swiss public scope differs from the national source")
    canonical = generation/"canonical"/receipt["canonical"]["bundle"]
    verify(canonical,selected_source=national)
    name = "CH__swiss_integration.json"
    fresh = json.loads((canonical/name).read_bytes())
    original_sha = receipt["aggregates"][national]["uncompressedSha256"]
    if normalize_swiss(public,artifact_sha256=original_sha) != fresh:
        raise ValueError("Swiss canonical replay mismatch")
    manifest = verify(base)
    previous = json.loads((base/name).read_bytes())
    previous_sha = digest((base/name).read_bytes())
    if previous_sha != receipt["canonical"]["routes"][national]["lastGoodSha256"]:
        raise ValueError("Generation does not descend from this national baseline")
    old_stamp = previous["source"].get("constructedAt") or previous["source"].get("generatedAt")
    new_stamp = fresh["source"].get("generatedAt")
    if not old_stamp or not new_stamp:
        raise ValueError("Missing Swiss national generation timestamp")
    old_time, new_time = (datetime.fromisoformat(v.replace("Z", "+00:00")) for v in (old_stamp, new_stamp))
    if not old_time.tzinfo or not new_time.tzinfo or new_time < old_time:
        raise ValueError("Stale Swiss national generation")
    if new_time == old_time and previous["source"].get("artifactSha256") != original_sha:
        raise ValueError("Conflicting Swiss national generation at identical construction time")
    national_rows = {group:{r["id"]:r for r in fresh[group]} for group in ("cpos","stations","evses","connectors")}
    live_offers = {r["id"] for r in fresh["offers"]}
    if any(r["scope"]["evseId"] in national_rows["evses"] for r in previous["offers"] if r["id"] not in live_offers):
        raise ValueError("Offer disappeared at a retained EVSE; qualify the changed scope first")
    source = fresh["source"]
    source.update(constructedAt=source.pop("generatedAt"),nationalGzipSha256=inputs["ch/data/national/switzerland_oicp_source.json.gz"],
                  acquisitionScope="Swiss national public inventory with separately sourced tariff archives",
                  tariffInputSha256={f:inputs["ch/"+f] for f in sorted({o["sourceFile"] for o in fresh["offers"]})})
    # The assembly timestamp is not an acquisition timestamp for every tariff.
    source["generatedAt"] = None
    national_bytes = manifest_bytes(fresh)
    replacements = {national:national_bytes}
    for row in manifest["sources"]:
        if not row["source"].startswith("CH:") or row["source"]==national:
            continue
        overlay = json.loads((base/row["path"]).read_bytes())
        if overlay["source"].get("nationalCanonicalSha256") != previous_sha:
            raise ValueError("Unknown Swiss dependency")
        for group,idx in national_rows.items():
            if any(idx.get(item["id"]) != item for item in overlay[group]):
                raise ValueError("Dependent Swiss identity or connector changed: "+row["source"])
        overlay["source"]["nationalCanonicalSha256"] = digest(national_bytes)
        replacements[row["source"]] = manifest_bytes(overlay)
    destination.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        stage = Path(tmp)/"candidate"
        stage.mkdir()
        for row in manifest["sources"]:
            out = stage/row["path"]
            data = replacements.get(row["source"])
            if data is None:
                copy_preview_file(base/row["path"],out)
            else:
                out.write_bytes(data)
                row["sha256"] = digest(data)
                if row["source"]==national:
                    row["sourceArtifactSha256"] = original_sha
        wire = manifest_bytes(manifest)
        (stage/"manifest.json").write_bytes(wire)
        pinned = stage.rename(Path(tmp)/digest(wire))
        verify(pinned)
        target = destination/pinned.name
        if target.exists():
            verify(target)
        else:
            pinned.rename(target)
    return {"bundle":target.name,"previous":base.name,"generation":generation.name,"qualified":sorted(replacements)}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("base","generation","destination"):
        parser.add_argument("--"+name,type=Path,required=True)
    print(json.dumps(compose(**vars(parser.parse_args())),indent=2))
