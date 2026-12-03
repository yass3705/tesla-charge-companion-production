"""Reconcile a scheduled tariff cache against the ledger and bindings actually served."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import zipfile


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",",":"))


def source_text(value):
    return "" if value is None else str(value)


def compare(archive_path, admission_path, ledger_path, engine_path, ledger_archive=None):
    with zipfile.ZipFile(admission_path) as proof:
        review = json.loads(proof.read("result/admission.json"))
    accepted = review["rows"]["FR:electroverse_daily"]
    if review["producerStatus"] != "complete" or accepted["status"] != "ok":
        raise ValueError("Scheduled daily cache incomplete")
    current = Counter()
    seen_locations = set()
    with zipfile.ZipFile(archive_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        source, = manifest["sources"]
        generation = source["artifact_set_sha256"]
        if (manifest["status"] != "complete" or source["source"] != "FR:electroverse_daily"
                or source["status"] != "ok" or generation != accepted["artifactSetSha256"]):
            raise ValueError("Cache generation differs from admission proof")
        prefix = "objects/FR_electroverse_daily/" + generation + "/"
        contents = {r["path"]:r for r in source["files"]}
        def member(path):
            raw = archive.read(prefix + path)
            if sha(raw) != contents[path]["sha256"]:
                raise ValueError("Cache member SHA mismatch")
            return json.loads(raw)
        folder = "data/electroverse/tariff_cache/"
        metadata = member(folder + "manifest.json")
        shards = metadata["shards"]
        if len({s["file"] for s in shards}) != 128 or len(shards) != 128:
            raise ValueError("Incomplete shard set")
        for shard in shards:
            locations = member(folder + shard["file"])["stations"]
            if len(locations) != shard["count"] or seen_locations.intersection(locations):
                raise ValueError("Overlapping shards or inconsistent counter")
            seen_locations.update(locations)
            for loc, station in locations.items():
                if str(station["electroverseLocationPk"]) != loc:
                    raise ValueError("Inconsistent source location")
                for evse in (station.get("tariff") or {}).get("evses") or []:
                    for connector in evse.get("connectors") or [{}]:
                        terms = {k:connector.get(k) for k in ("isChargingFree","priceComponents","complexPricingDetail")}
                        kw = connector.get("kilowatts")
                        current[(loc,source_text(evse.get("pk")),source_text(connector.get("pk")),source_text(evse.get("physicalReference")),
                                 canonical_json(connector.get("standard")),float(kw) if kw is not None else None,sha(canonical_json(terms).encode()))] += 1
        if len(seen_locations) != metadata["totalStations"]:
            raise ValueError("Cache station counter mismatch")
    desc = json.loads((engine_path/"descriptor.json").read_bytes())
    if desc.get("renewal"):
        expected = desc["renewal"]["ledgerSha256"]
    else:
        if ledger_archive is None or ledger_archive.stem != str(desc["ledgerArtifact"]):
            raise ValueError("Unexpected ledger artifact")
        with zipfile.ZipFile(ledger_archive) as archived:
            expected = json.loads(archived.read("v6-consolidation-report.json"))["sqliteSha256"]
    ledger_digest = hashlib.sha256()
    with ledger_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            ledger_digest.update(chunk)
    if ledger_digest.hexdigest() != expected:
        raise ValueError("Ledger SHA mismatch")
    raw = (engine_path/"bindings.bin").read_bytes()
    if sha(raw) != desc["files"]["bindings.bin"]:
        raise ValueError("Served bindings SHA mismatch")
    bindings = {str(r["source_id"]):r for r in json.loads(gzip.decompress(raw))}
    old = Counter()
    changed = []
    with sqlite3.connect(ledger_path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as db:
        for record in db.execute("SELECT id,location_pk,evse_pk,connector_pk,physical_reference,plug_raw,kw,tariff_signature FROM source_connector ORDER BY id"):
            identifier, key = str(record[0]),record[1:]
            old[key] += 1
            if identifier in bindings and old[key] > current[key]:
                binding = bindings[identifier]
                if binding["tariff_signature"] != key[-1]:
                    raise ValueError("Ledger and served binding pricing differ")
                changed.append({"sourceId":identifier,"nationalId":binding["national_id"],"evseId":binding["evse_id"],"tariffSignature":key[-1]})
    return {"generation":generation,"verifiedShards":len(shards),"unchangedConnectorTuples":sum((old&current).values()),
            "onlyInLedger":sum((old-current).values()),"onlyInRenewal":sum((current-old).values()),
            "affectedServedBindings":changed,"ledgerSha256":expected,"servedBindingsSha256":sha(raw),"admission":"diagnostic_only"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive","admission","ledger","engine"):
        parser.add_argument(name,type=Path)
    parser.add_argument("ledger_archive",nargs="?",type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.archive,args.admission,args.ledger,args.engine,args.ledger_archive),indent=2))
