"""Replay consolidated operator payloads against a pinned canonical runtime bundle."""
import argparse
import gzip
import json
import tempfile
from datetime import datetime
from pathlib import Path

from package_v9_preproduction_map import ROOT, copy_preview_file, digest, manifest_bytes
from import_v9_bundle import verify


def validate_uk_offer_terms(previous, incoming):
    def commercial(offer):
        raw = {key:value for key,value in offer["rawOffer"].items() if key != "last_updated"}
        return {**offer, "rawOffer":raw}
    active = {offer["id"]:commercial(offer) for offer in incoming}
    if any(active.get(offer["id"]) != commercial(offer) for offer in previous):
        raise ValueError("British Allego retained offer terms changed")



def atlante_scope_unchanged(old, incoming):
    identity_fields = {
        "stations": ("sourceStationId","cpoId"),
        "evses": ("stationId","sourceEvseId","officialEvseId","cpoId"),
        "connectors": ("evseId","sourceConnectorId","officialConnectorId"),
    }
    for section, fields in identity_fields.items():
        by_id = {row["id"]:row for row in incoming[section]}
        for prior in old[section]:
            current = by_id.get(prior["id"])
            if current is not None and any(prior.get(k) != current.get(k) for k in fields):
                return False
    return True


def ionity_offer_compatible(prior, current):
    if current is None:
        return False
    if prior == current:
        return True
    if any(prior.get(k) != current.get(k) for k in ("id","channel","scope","calculationStatus")):
        return False
    rates = current["rawOffer"]
    from math import isfinite
    return (set(rates) == set(prior["rawOffer"]) and len(rates) == 1
            and all(type(value) in (int,float) and isfinite(value) and value > 0 for value in rates.values()))

def compare(generation, bundle, destination=None):
    from v9_rebuild.canonical import normalize_ionity, normalize_atlante

    from v9_rebuild.canonical_registry import BY_SOURCE

    meta = (generation / "manifest.json").read_bytes()
    manifest = (bundle / "manifest.json").read_bytes()
    if digest(meta) != generation.name or digest(manifest) != bundle.name:
        raise ValueError("Unpinned input")
    sources = {r["source"]: r for r in json.loads(manifest)["sources"]}
    results = {}
    replacements = {}
    for family, countries in (("atlante", ("FR", "IT")), ("ionity", ("FR", "IT", "GB", "DE")), ("allego", ("FR", "GB"))):
        ref = json.loads(meta)["operators"][family]
        blob = (generation / ref["path"]).read_bytes()
        if digest(blob) != ref["sha256"]:
            raise ValueError("Invalid operator file")
        envelope = json.loads(gzip.decompress(blob))
        if family == "ionity":
            payload, = [c["payload"] for c in envelope["components"] if c["role"] == "preserved_prior_candidate"]
        if family == "allego":
            payload, = [c["payload"] for c in envelope["components"] if c["role"] == "prior_bundle"]
        for country in countries:
            source = country + ":" + family + "_direct"
            if family == "allego" and country == "GB":
                source = "GB:allego_pcpr_direct"
            entry = sources[source]
            baseline = (bundle / entry["path"]).read_bytes()
            if digest(baseline) != entry["sha256"]:
                raise ValueError("Invalid runtime source")
            old = json.loads(baseline)
            if family == "ionity":
                data = normalize_ionity(payload["countryPayloads"][country], artifact_sha256=ref["sha256"])
            elif family == "allego":
                key = "pcpr_v9" if country == "GB" else "station_direct_tariffs"
                data = BY_SOURCE[source].normalizer(payload["countryComponents"][country][key], artifact_sha256=ref["sha256"])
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
                reason = None
                if not all(s.tzinfo for s in stamps) or stamps[1] < stamps[0]:
                    reason = "source_timestamp_older_or_unqualified"
                elif family == "atlante" and not atlante_scope_unchanged(old,data):
                    reason = "atlante_retained_identity_changed_scope"
                elif family == "ionity":
                    fresh_evses = {r["id"] for r in data["evses"]}
                    fresh_offers = {r["id"]:r for r in data["offers"]}
                    if any(offer["scope"]["evseId"] in fresh_evses and not ionity_offer_compatible(offer,fresh_offers.get(offer["id"]))
                           for offer in old["offers"]):
                        reason = "ionity_incompatible_tariff_on_retained_evse"
                elif family == "allego" and country == "FR" and any(changed.values()):
                    reason = "french_allego_requires_scope_review"
                elif family == "allego" and country == "GB":
                    try:
                        validate_uk_offer_terms(old["offers"],data["offers"])
                    except ValueError:
                        reason = "british_allego_requires_offer_review"
                results[source]["disposition"] = reason or "qualified"
                if reason is None:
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
