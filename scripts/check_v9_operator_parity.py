"""Replay consolidated operator payloads against a pinned canonical runtime bundle."""
import argparse
import gzip
import json
import tempfile
from datetime import datetime
from pathlib import Path

from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes
from import_v9_bundle import verify


def compare(generation, bundle, destination=None):
    from v9_rebuild.canonical import normalize_ionity, normalize_atlante

    meta = (generation / "manifest.json").read_bytes()
    manifest = (bundle / "manifest.json").read_bytes()
    if digest(meta) != generation.name or digest(manifest) != bundle.name:
        raise ValueError("Unpinned input")
    sources = {r["source"]: r for r in json.loads(manifest)["sources"]}
    results = {}
    replacements = {}
    for family, countries in (("atlante", ("FR", "IT")), ("ionity", ("FR", "IT", "GB", "DE"))):
        ref = json.loads(meta)["operators"][family]
        blob = (generation / ref["path"]).read_bytes()
        if digest(blob) != ref["sha256"]:
            raise ValueError("Invalid operator file")
        envelope = json.loads(gzip.decompress(blob))
        if family == "ionity":
            payload, = [c["payload"] for c in envelope["components"] if c["role"] == "preserved_prior_candidate"]
        for country in countries:
            source = country + ":" + family + "_direct"
            entry = sources[source]
            baseline = (bundle / entry["path"]).read_bytes()
            if digest(baseline) != entry["sha256"]:
                raise ValueError("Invalid runtime source")
            old = json.loads(baseline)
            if family == "ionity":
                data = normalize_ionity(payload["countryPayloads"][country], artifact_sha256=ref["sha256"])
            else:
                view = {"metadata": envelope["countryReports"][country],
                        "locations": [loc for loc in envelope["locations"] if loc["countryCode"] == country]}
                data = normalize_atlante(view, country=country, artifact_sha256=ref["sha256"])
            changed = {}
            for group in ("stations", "evses", "connectors", "offers", "cpos"):
                def keyed(rows):
                    table = {r["id"]: r for r in rows}
                    if len(table) != len(rows):
                        raise ValueError("Duplicate identity")
                    return table
                a, b = keyed(old[group]), keyed(data[group])
                changed[group] = sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())
            results[source] = {"operatorSha256": ref["sha256"], "runtimeSha256": entry["sha256"],
                               "operatorDate": data["source"]["generatedAt"], "runtimeDate": old["source"]["generatedAt"],
                               "differencesByIdentity": changed}
            if destination is not None:
                stamps = [datetime.fromisoformat(r["source"]["generatedAt"].replace("Z", "+00:00")) for r in (old,data)]
                if not all(s.tzinfo for s in stamps) or stamps[1] < stamps[0]:
                    raise ValueError(f"{source} would roll back source time")
                if family == "atlante" and any(changed.values()):
                    raise ValueError("Atlante requires a parity review")
                if family == "ionity":
                    fresh_evses = {r["id"] for r in data["evses"]}
                    fresh_offers = {r["id"]:r for r in data["offers"]}
                    for offer in old["offers"]:
                        if offer["scope"]["evseId"] in fresh_evses and offer != fresh_offers.get(offer["id"]):
                            raise ValueError(f"{source} changed or lost an offer on a retained EVSE")
                replacements[source] = (manifest_bytes(data), ref["sha256"])
    if destination is not None:
        destination = destination.resolve()
        if ROOT in (destination, *destination.parents) or bundle.resolve() in (destination, *destination.parents):
            raise ValueError("Private isolated bundle store required")
        active = verify(bundle)
        destination.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=destination) as tmp:
            stage = Path(tmp)/"candidate"
            stage.mkdir()
            for row in active["sources"]:
                target = stage/row["path"]
                if row["source"] in replacements:
                    raw, origin = replacements[row["source"]]
                    target.write_bytes(raw)
                    row.update(sha256=digest(raw), sourceArtifactSha256=origin)
                else:
                    copy_preview_file(bundle/row["path"],target)
            wire = manifest_bytes(active)
            (stage/"manifest.json").write_bytes(wire)
            pinned = stage.rename(Path(tmp)/digest(wire))
            verify(pinned)
            output = destination/pinned.name
            if output.exists():
                verify(output)
            else:
                pinned.rename(output)
        return {"bundle":output.name,"previous":bundle.name,"generation":generation.name,"qualified":results}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generation", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--destination", type=Path)
    print(json.dumps(compare(**vars(parser.parse_args())), indent=2))
