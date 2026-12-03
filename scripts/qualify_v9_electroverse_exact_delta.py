"""Find new exact joins with an already qualified tariff model in the French renewal."""
import argparse
import gzip
import json
from pathlib import Path
import sqlite3

from package_v9_preproduction_map import digest
from replay_v9_electroverse_exact_scope import file_sha


def qualify(old, fresh, replay_proof, prepared, engine):
    proof = json.loads(replay_proof.read_bytes())
    if file_sha(old) != proof["oldLedgerSha256"] or file_sha(fresh) != proof["newLedgerSha256"]:
        raise ValueError("Decision ledger digest mismatch")
    desc = json.loads((engine/"descriptor.json").read_bytes())
    rate_bytes = (engine/"rates.bin").read_bytes()
    if digest(rate_bytes) != desc["files"]["rates.bin"]:
        raise ValueError("Rate catalogue digest mismatch")
    rates = json.loads(gzip.decompress(rate_bytes))
    index = json.loads((prepared/"index.json").read_bytes())
    source, = [r for r in index["sources"] if r["source"] == "FR:irve_static"]
    if source["sourceSha256"] != desc["catalogueSha256"]:
        raise ValueError("Canonical catalogue digest mismatch")
    db = sqlite3.connect(fresh.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute("ATTACH DATABASE ? AS prior",(old.resolve().as_uri()+"?mode=ro&immutable=1",))
        rows = list(db.execute("""SELECT n.*,s.id AS source_id,s.tariff_signature,p.criteria
            FROM candidate c JOIN national_connector n ON n.id=c.national_id
            JOIN source_connector s ON s.id=c.source_id
            JOIN criterion_pattern p ON p.id=c.pattern_id
            WHERE c.decision='MATCH_VALIDATED' AND c.method LIKE 'exact+%'
            AND NOT EXISTS(SELECT 1 FROM prior.source_connector o
                WHERE s.location_pk=o.location_pk AND s.evse_pk=o.evse_pk AND s.connector_pk=o.connector_pk
                AND s.physical_reference=o.physical_reference AND s.plug_raw=o.plug_raw
                AND s.kw IS o.kw AND s.tariff_signature=o.tariff_signature)"""))
    finally:
        db.close()
    targets = {(r["station_id"],r["evse_id"],r["plug_raw"],r["mode"],r["kw"]) for r in rows}
    keys = {}
    for shard in source["shards"]:
        wire = (prepared/shard["path"]).read_bytes()
        if digest(wire) != shard["sha256"]:
            raise ValueError("IRVE shard digest mismatch")
        doc = json.loads(gzip.decompress(wire))
        stations = {r["id"]:r["sourceStationId"] for r in doc["stations"]}
        evses = {r["id"]:r for r in doc["evses"]}
        for connector in doc["connectors"]:
            evse = evses[connector["evseId"]]
            identity = (stations[evse["stationId"]],evse["officialEvseId"],connector["plugType"],connector["kind"],connector["powerKw"])
            if identity in targets:
                if identity in keys:
                    raise ValueError("Nonunique national connector projection")
                keys[identity] = (evse["stationId"],evse["id"],connector["id"])
    admitted, held = [],[]
    for row in rows:
        identity = tuple(row[k] for k in ("station_id","evse_id","plug_raw","mode","kw"))
        criteria = json.loads(row["criteria"])["criteria"]
        scope = keys.get(identity)
        rate = rates.get(row["tariff_signature"])
        power_supported = criteria["power"] == "PASS" or (
            criteria["power"] == "MISSING" and rate is not None
            and rate["family"] == "NO_DECLARED_RESTRICTIONS")
        if (scope is None or rate is None or "FAIL" in criteria.values() or not power_supported
                or any(criteria[k] != "PASS" for k in ("station_identity","evse_identity","tariff_scope","cardinality","plug","current"))):
            held.append({"source_id":str(row["source_id"]),"national_id":str(row["id"]),"criteria":criteria})
            continue
        admitted.append(dict(zip(("nationalStationKey","nationalEvseKey","nationalConnectorKey"),scope),
                             source_id=str(row["source_id"]),national_id=str(row["id"]),evse_id=row["evse_id"],
                             tariff_signature=row["tariff_signature"],national_mode=row["mode"],national_kw=str(row["kw"])))
    return {"ledgerSha256":proof["newLedgerSha256"],"nationalCatalogueSha256":desc["catalogueSha256"],
            "rateModelsSha256":desc["files"]["rates.bin"],"exactBindings":admitted,"held":held}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("old","fresh","replay_proof","prepared","engine"):
        p.add_argument(name,type=Path)
    print(json.dumps(qualify(**vars(p.parse_args())),indent=2))
