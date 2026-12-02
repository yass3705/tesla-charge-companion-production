"""Reapply the reviewed v5 exact-identity exception to the same physical pairs only."""
from collections import defaultdict, Counter
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

from scripts.audit_electroverse_g5_real_matching import ident,read_power_scope,POWER_SCOPE_SHA256
from scripts.audit_irve_g5_v5_replay import blockers,VALID


def file_sha(path):
    value=hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(1<<20),b""):value.update(chunk)
    return value.hexdigest()


def replay(old,ledger,summary,cache,scope,old_digest):
    report=json.loads(summary.read_bytes())
    if file_sha(old)!=old_digest or file_sha(ledger)!=report["sqliteSha256"] or file_sha(cache/"manifest.json")!=report["tariffManifestSha256"]:
        raise ValueError("Unpinned input")
    power=read_power_scope(scope,POWER_SCOPE_SHA256,report["nationalArtifactProvenance"]["nationalArtifact"])
    db=sqlite3.connect(ledger.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    db.row_factory=sqlite3.Row
    try:
        db.execute("ATTACH DATABASE ? AS prior",(old.resolve().as_uri()+"?mode=ro&immutable=1",))
        national=report["nationalAllSha256"]
        prior=json.loads(db.execute("SELECT value FROM prior.v5_parent_metadata WHERE key='nationalAllSha256'").fetchone()[0])
        if prior!=national:raise ValueError("National generation changed")
        pairs=list(db.execute("""SELECT v.national_id,o.location_pk,o.evse_pk,o.connector_pk,o.physical_reference,o.tariff_signature,
          s.id as fresh,c.decision,p.criteria,v.source_id as prior_source FROM prior.v5_exact_replay v
          JOIN prior.source_connector o ON o.id=v.source_id
          LEFT JOIN main.source_connector s ON s.location_pk=o.location_pk AND s.evse_pk=o.evse_pk AND s.connector_pk=o.connector_pk
             AND o.physical_reference=s.physical_reference AND s.tariff_signature=o.tariff_signature AND s.plug_raw=o.plug_raw AND s.kw IS o.kw
          LEFT JOIN main.candidate c ON c.source_id=s.id AND c.national_id=v.national_id
          LEFT JOIN main.criterion_pattern p ON p.id=c.pattern_id WHERE v.v5_decision='MATCH_VALIDATED'"""))
        wanted={(r["location_pk"],r["evse_pk"],r["connector_pk"]) for r in pairs if r["decision"]=="REJECTED_CONTRADICTION"}
        raw={}
        for shard in json.loads((cache/"manifest.json").read_bytes())["shards"]:
            for loc,station in json.loads((cache/shard["file"]).read_bytes())["stations"].items():
                for evse in (station.get("tariff") or {}).get("evses") or []:
                    for connector in evse.get("connectors") or []:
                        k=loc,str(evse["pk"]),str(connector["pk"])
                        if k in wanted:
                            if k in raw:raise ValueError("Nonunique source tuple")
                            raw[k]=(evse.get("physicalReference"),connector)
        owners=defaultdict(set)
        for e,station in db.execute("SELECT evse_id,station_id FROM main.national_operational_scope"):
            owners[ident(e)].add(station)
        refowners=defaultdict(set)
        for ref,loc,pk in db.execute("SELECT reference_normalized,location_pk,evse_pk FROM main.source_connector"):
            refowners[ref].add((loc,pk))
        by_evse=defaultdict(list)
        for n in db.execute("SELECT * FROM main.national_connector"):
            by_evse[n["evse_normalized"]].append(dict(n))
        held_n=set();held_s=set()
        for n,s in db.execute("SELECT national_id,source_id FROM main.candidate WHERE decision='MATCH_VALIDATED'"):
            held_n.add(n);held_s.add(s)
        decisions=[]
        for r in pairs:
            k=r["location_pk"],r["evse_pk"],r["connector_pk"]
            reason=[]
            if r["fresh"] is None or r["decision"] is None:reason=["NO_CURRENT_IDENTICAL_SOURCE_AND_CANDIDATE"]
            elif r["decision"]!=VALID:
                s=dict(db.execute("SELECT * FROM main.source_connector WHERE id=?",(r["fresh"],)).fetchone())
                n=dict(db.execute("SELECT * FROM main.national_connector WHERE id=?",(r["national_id"],)).fetchone())
                v={"decision":r["decision"],"criteria":json.loads(r["criteria"])["criteria"]}
                siblings=db.execute("SELECT * FROM main.source_connector WHERE location_pk=? AND evse_pk=?",k[:2]).fetchall()
                reason=blockers(v,n,s,by_evse[n["evse_normalized"]],siblings,
                                len(owners[n["evse_normalized"]])==len(refowners[s["reference_normalized"]])==1,
                                raw.get(k),n["id"] in held_n or s["id"] in held_s,
                                power[(n["station_id"],n["evse_id"])]["scope"])
            decisions.append({"national":r["national_id"],"oldSource":r["prior_source"],"newSource":r["fresh"],"reasons":reason})
        accepted=[r for r in decisions if not r["reasons"]]
        for field in ("national","newSource"):
            if len({r[field] for r in accepted})!=len(accepted):raise ValueError("Ambiguous requalified scope")
        return {"oldLedgerSha256":old_digest,"newLedgerSha256":report["sqliteSha256"],"nationalAllSha256":national,
                "disposition":"offline_exact_v5_replay_only","accepted":len(accepted),"held":len(decisions)-len(accepted),
                "reasons":dict(Counter(reason for r in decisions for reason in r["reasons"])),"decisions":decisions}
    finally:db.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("old","ledger","summary","cache","scope"):parser.add_argument(name,type=Path)
    parser.add_argument("old_digest")
    print(json.dumps(replay(**vars(parser.parse_args()))))
