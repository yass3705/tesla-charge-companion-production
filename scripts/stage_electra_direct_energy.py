#!/usr/bin/env python3
"""Read-only qualification of independently observed Electra DIRECT energy grids.

A complete national site scope is not presumed from an eMSP station response.
Only the existing public direct Electra map identity, current exact CCS PDC,
and latest unambiguous active observation are eligible. Congestion components
are retained as evidence but must be guarded by the source-specific shell.
"""
import argparse
import collections
import copy
import gzip
import io
import json
import math
import re
import unicodedata
import zipfile
from pathlib import Path
from stage_v9_collection import sha, utc, candidates, complete_artifact_listing, api, download, verified_files

SOURCE = "FR:electra_platform"
SOURCE_ID = "france-electra-direct-exact"
PARTIAL = "tcc-v9-electra-partial-review"
COMPLETE = "tcc-v9-collection-FR_electra_platform"
REPO_ID = 1339783323
JOB = "reviewed-renewal (FR:electra_platform)"
OLD = "snapshot-inputs/FR/direct/electra_exact_france.json"
OFFERS = "snapshot-inputs/FR/direct/electra_exact_direct_offers.json"
STATIC = "runtime/data/v9/france-static/all.json.gz"
ACCESS = "runtime/data/v9/france-static/manifest.json"
DYNAMIC = "runtime/data/v9/france-irve-dynamic-status.json.gz"
REGISTRY = "runtime/data/v9/source-registry.json"
RENEWALS = "snapshot-inputs/source-renewals.json"
DAYS = {name:i for i,name in enumerate(("SUNDAY","MONDAY","TUESDAY","WEDNESDAY","THURSDAY","FRIDAY","SATURDAY"))}
SCOPE_MARKER = "electra_direct_energy_scope_v1"

def canon(x):
    return "".join(c for c in unicodedata.normalize("NFKD", str(x)).lower() if c.isalnum())

def historical_city_matches(old,current):
    if canon(old)==canon(current):return True
    if not isinstance(old,str) or not any(marker in old for marker in ("Ã","Â")):return False
    try: decoded=old.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError,UnicodeDecodeError):return False
    return decoded.encode("utf-8").decode("latin-1")==old and canon(decoded)==canon(current)

def norm(x):
    if not isinstance(x,str) or not re.fullmatch(r"[a-zA-Z0-9 *-]+",x): return ""
    return re.sub(r"[ *-]","",x.upper())

def read(root, files, name):
    b = (root/name).read_bytes()
    if sha(b) != files[name]: raise ValueError("signed object differs: "+name)
    return json.loads(gzip.decompress(b) if name.endswith(".gz") else b)

def dump(x):
    return (json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()

def minute(s):
    if not isinstance(s,str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00",s):
        raise ValueError("unsupported time")
    a,b=map(int,s.split(":"))
    return a*60+b

def finite_price(value):
    return type(value) in (float,int) and math.isfinite(value) and 0<=value<=100

def tariff_grid(tariff):
    """Only exactly one price for every minute of a 7-day local-energy schedule."""
    if tariff.get("currency")!="EUR" or not tariff.get("chargeTariffId"): raise ValueError("currency/identity")
    if set(tariff)-{"chargeTariffId","currency","currentPricePerKwh","elements"}: raise ValueError("new tariff field")
    cells=[[None]*1440 for _ in range(7)]
    rules=[]; fees=[]
    for e in tariff.get("elements",[]):
        if set(e)-{"restrictions","priceComponents"}:raise ValueError("unknown element")
        r=e.get("restrictions")
        if not isinstance(r,dict):raise ValueError("missing restrictions")
        known={"dayOfWeek","startTime","endTime","minDuration","maxDuration","startDate","endDate","minKwh","maxKwh","minPower","maxPower"}
        if set(r)-known:raise ValueError("unrecognized restrictions")
        components=e.get("priceComponents")
        if not isinstance(components,list) or len(components)!=1: raise ValueError("mixed components")
        c=components[0]
        if set(c)!={"type","price"} or not finite_price(c["price"]):raise ValueError("component schema")
        if c["type"]=="CONGESTION_TIME":
            if any(r.get(k) is not None for k in ("startTime","endTime","startDate","endDate","minKwh","maxKwh","minPower","maxPower")) or r.get("dayOfWeek") not in ([],None):raise ValueError("time-dependent congestion")
            if type(r.get("minDuration")) is not int or type(r.get("maxDuration")) is not int:
                raise ValueError("incomplete congestion bands")
            fees.append([r["minDuration"],r["maxDuration"],c["price"]])
            continue
        if c["type"]!="ENERGY": raise ValueError("unknown price dimension")
        if any(r.get(k) is not None for k in ("minDuration","maxDuration","startDate","endDate","minKwh","maxKwh","minPower","maxPower")):raise ValueError("conditional energy")
        ds=r.get("dayOfWeek")
        if ds not in (None,[]) and (not isinstance(ds,list) or any(x not in DAYS for x in ds) or len(ds)!=len(set(ds))):raise ValueError("unknown weekday")
        days=sorted(DAYS[x] for x in ds) if ds else list(range(7))
        start=minute(r.get("startTime") or "00:00"); end=minute(r.get("endTime") or "24:00")
        if start==1440:raise ValueError("invalid start")
        # A midnight end belongs to that same day's final minute. Non-midnight
        # wrapping windows are held; source weekday crossing semantics differ.
        if end==0 and start>0:end=1440
        if end<=start:raise ValueError("ambiguous overnight window")
        for d in days:
            for m in range(start,end):
                if cells[d][m] is not None:raise ValueError("overlapping energy")
                cells[d][m]=c["price"]
        rules.append({"scope":"allDay" if (start,end)==(0,1440) else "timeWindow",
                     "start":f"{start//60:02d}:{start%60:02d}","end":f"{end//60:02d}:{end%60:02d}",
                     "days":days,"pricePerKwh":c["price"]})
    if any(v is None for d in cells for v in d):raise ValueError("incomplete energy week")
    # Explicit known raw structure only. Fee policy conflicts with historical
    # published CPO terms; do not assume fee-free or an elapsed-session basis.
    fees.sort()
    if len(fees)!=2 or fees[0][0]!=0 or fees[0][2]!=0 or fees[0][1]!=fees[1][0] or fees[1][1]<=fees[1][0] or fees[1][2]<=0:
        raise ValueError("unknown congestion topology")
    return {"type":"component_groups","priceSelectionBasis":"session_start_local_time",
            "timeZone":"Europe/Paris","componentGroups":[{"kind":"ENERGY","rules":rules}]},fees

def distance(a,b,c,d):
    return math.hypot((a-c)*111195,(b-d)*111195*math.cos(math.radians(c)))

def current_index(rows):
    byp=collections.defaultdict(list); bys={}
    for s in rows:
        if s[0] in bys:raise ValueError("duplicate national station")
        bys[s[0]]=s
        for g in s[8]:
            for p in g[6]:
                if norm(p):byp[norm(p)].append((s,g,p))
    return byp,bys

def select_scopes(raw, old, rows, access, dynamic):
    if raw.get("country")!="FR" or not isinstance(raw.get("locations"),list):raise ValueError("raw source scope")
    public={}; duplicate=set()
    for entry in old["stations"]:
        s=entry.get("station",{}); loc=entry.get("location",{})
        if entry.get("status")==200 and s.get("id") and s["id"]==loc.get("id") and s.get("country")=="FR":
            if s["id"] in public:duplicate.add(s["id"])
            public[s["id"]]=s
    pan=collections.defaultdict(set)
    for m in old["panMatches"]:
        if m["publicId"] not in duplicate:pan[m["publicId"]].add(m["panStationId"])
    counts=collections.Counter(); byp,bys=current_index(rows)
    active={norm(p) for p in dynamic["enServicePdcIds"]}
    contradictory={norm(x["id_pdc_itinerance"]) for x in dynamic["records"] if x.get("etat_pdc")!="en_service"}
    locations=collections.Counter(x.get("id") for x in raw["locations"])
    source_ids=collections.Counter(norm(e.get("evseId")) for x in raw["locations"] for e in x.get("evses",[]))
    result=[]
    for l in raw["locations"]:
        ident=l.get("id")
        if ident not in public or not pan[ident]:continue
        if locations[ident]!=1:counts["duplicate_location"]+=1;continue
        oldsite=public[ident]
        if l.get("country")!="FR" or l.get("cpo",{}).get("name")!="Electra" or l.get("operator",{}).get("name")!="Electra":
            counts["operator_hold"]+=1;continue
        if len(l.get("chargeTariffs",[]))!=1:counts["multiple_grid"]+=1;continue
        try: pricing,fee_bands=tariff_grid(l["chargeTariffs"][0])
        except (ValueError,TypeError,KeyError):counts["grid_hold"]+=1;continue
        coord=l.get("coordinates") or {}
        if canon(l.get("postalCode") or "")!=canon(oldsite.get("postalCode") or "") or not historical_city_matches(oldsite.get("city") or "",l.get("city") or ""):
            counts["historical_address_hold"]+=1;continue
        if not all(type(v) in (float,int) and math.isfinite(v) for v in (coord.get("latitude"),coord.get("longitude"),oldsite.get("lat"),oldsite.get("lon"))):
            counts["coordinates_hold"]+=1;continue
        if distance(coord["latitude"],coord["longitude"],oldsite["lat"],oldsite["lon"])>20:
            counts["historical_geometry_hold"]+=1;continue
        if "combo-ccs-eu" not in l.get("connectorTypes",[]):counts["no_ccs_source_profile"]+=1;continue
        grouped=collections.defaultdict(list)
        for e in l.get("evses",[]):
            p=norm(e.get("evseId"))
            if not p or source_ids[p]!=1 or len(byp[p])!=1:counts["pdc_identity_hold"]+=1;continue
            s,g,raw_pdc=byp[p][0]
            if s[0] not in pan[ident] or s[5]!="ELECTRA" or g[2]!="DC" or "CCS" not in g[1] or g[3]<=0:
                counts["pdc_scope_hold"]+=1;continue
            if access.get(s[0]) not in ("open","conditional"):
                counts["access_hold"]+=1;continue
            if distance(coord["latitude"],coord["longitude"],s[3],s[4])>20:
                counts["geometry_hold"]+=1;continue
            address=canon(s[2]); rawaddress=canon(l.get("address") or ""); post=canon(l.get("postalCode") or "")
            if not rawaddress or not post or rawaddress not in address or post not in address:
                counts["current_address_hold"]+=1;continue
            if e.get("status") not in ("AVAILABLE","CHARGING") or p not in active or p in contradictory:
                counts["activity_hold"]+=1;continue
            grouped[s[0]].append(raw_pdc);counts["exact_active_dc"]+=1
        for sid,pdcs in grouped.items():
            result.append({"station":sid,"sourceLocationId":ident,"pdcs":sorted(pdcs),"pricing":pricing,
                           "sourceTariffId":l["chargeTariffs"][0]["chargeTariffId"],"rawCongestionBandsEURPerHour":fee_bands})
    if len({v for r in result for v in map(norm,r["pdcs"])})!=sum(len(r["pdcs"]) for r in result):
        raise ValueError("candidate PDC collision")
    return sorted(result,key=lambda r:r["station"]),dict(counts)

def compile_overlay(prior, selection, rows, receipt):
    """Keep unaffected historical offers; narrow old broad scope ONLY where a
    reviewed exact PDC replaces it. No current station/PDC/status changes."""
    _,bys=current_index(rows)
    selected={r["station"]:r for r in selection}
    if len(selected)!=len(selection):raise ValueError("ambiguous candidate station")
    if prior.get("offers")!=prior.get("directOffers"):raise ValueError("legacy aliases diverged")
    byold=collections.defaultdict(list)
    for offer in prior["offers"]:
        meta=offer.get("metadata",{})
        byold[meta.get("panStationId")].append(offer)
    out=[]; applied=[]
    for o in prior["offers"]:
        meta=o.get("metadata",{});sid=meta.get("panStationId");r=selected.get(sid)
        if not r:
            out.append(o);continue
        # An independent prior direct observation is needed for this PAN.
        if meta.get("publicLocationId")!=r["sourceLocationId"] or o.get("provider")!="Electra" or o.get("kind")!="direct":
            raise ValueError("incumbent source mismatch")
        if not set(o.get("stationIds",[])).issubset({sid,"national:FR:"+sid,"irve-station:"+sid}):raise ValueError("incumbent broad secondary station")
        prior_ids=o.get("evseIds")
        coverage=prior_ids if prior_ids else [p for g in bys[sid][8] for p in g[6]]
        fresh={norm(p) for p in r["pdcs"]}
        keep=sorted(set(p for p in coverage if norm(p) not in fresh))
        if keep:
            narrowed=copy.deepcopy(o)
            narrowed["evseIds"]=keep
            narrowed["verifiedScope"]="exact_evse"
            narrowed["metadata"]["retainedPreviousScope"]=True
            out.append(narrowed)
    for sid,r in selected.items():
        if not byold[sid]:continue
        # The source refresh is a precise new offer, not an historical
        # station-level overwrite or a presumed mapping to the AC alias.
        new={"id":f"electra-direct-exact:{sid}:{r['sourceTariffId']}:live-{receipt['archiveSha256'][:12]}",
             "provider":"Electra","kind":"direct","offerKind":"direct","subscriptionId":None,"countries":["FR"],"currency":"EUR",
             "sourceId":SOURCE_ID,"stationIds":[sid,"national:FR:"+sid,"irve-station:"+sid],
             "evseIds":r["pdcs"],"verifiedScope":"exact_evse","connectorKinds":["DC"],"directOperatorOnly":True,
             "operatorIds":["electra"],"pricing":r["pricing"],"priority":135,
             "metadata":{"verified":True,"identityMode":"exact_national_irve_pdc_historical_public_station",
                         "source":"Electra direct — grille énergie observée","collectedAt":receipt["generatedAt"],
                         "sourceLocationId":r["sourceLocationId"],"publicLocationId":r["sourceLocationId"],"panStationId":sid,
                         "tariffId":r["sourceTariffId"],"verifiedScope":"exact_evse","electraDirectCongestionUnverified":True,
                         "rawCongestionBandsEURPerHour":r["rawCongestionBandsEURPerHour"],"sourceReceipt":receipt,
                         "energyQualificationPolicy":SCOPE_MARKER}}
        out.append(new);applied.append(r)
    if len({o["id"] for o in out})!=len(out):raise ValueError("duplicate offer identity")
    payload=copy.deepcopy(prior);payload["offers"]=out;payload["directOffers"]=out
    # Historical global date stays truthful; each exact scope carries its own
    # receipt and timestamp. Never relabel other 722 historical observations.
    payload["stats"]["offers"]=len(out)
    payload["stats"]["nativeExactEnergyScopes"]={"stationScopes":len(applied),"pdcs":sum(len(r["pdcs"]) for r in applied),"receipt":receipt}
    return payload,applied

def job_for(artifact):
    ref=artifact["workflow_run"];run=ref["id"]
    result=api(f"/runs/{run}/jobs?per_page=100")
    jobs=result.get("jobs",[])
    if result.get("total_count")!=len(jobs):raise ValueError("incomplete job identity")
    matched=[j for j in jobs if j.get("name")==JOB and j.get("status")=="completed"]
    if len(matched)!=1:raise ValueError("ambiguous source job")
    return matched[0]

def native_archive(artifact, job, data):
    if artifact["workflow_run"].get("repository_id")!=REPO_ID or artifact["workflow_run"].get("head_repository_id")!=REPO_ID:
        raise ValueError("source repository identity")
    if len(data)!=artifact["size_in_bytes"] or "sha256:"+sha(data)!=artifact["digest"]:raise ValueError("archive mismatch")
    steps={s["name"]:s["conclusion"] for s in job.get("steps",[])}
    partial=artifact["name"]==PARTIAL
    if partial:
        if job.get("conclusion")!="failure" or steps.get("Retain Electra partial observations for separate review (not importable)")!="success":
            raise ValueError("partial source job not proven")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names=z.namelist()
            if len(names)!=1 or not re.fullmatch(r"attempt-[1-9][0-9]*/partial-source-locations\.json\.gz",names[0]):raise ValueError("partial archive layout")
            if z.getinfo(names[0]).file_size>64*1024**2:raise ValueError("size cap")
            raw=json.loads(gzip.decompress(z.read(names[0])))
        if raw.get("mode")!="partial_non_publishable":raise ValueError("wrong checkpoint classification")
    else:
        if artifact["name"]!=COMPLETE or job.get("conclusion")!="success" or steps.get("Retain validated source package")!="success":raise ValueError("complete source job not proven")
        _,payload=verified_files(data,SOURCE,artifact)
        matches=[(p,b) for p,b in payload.items() if p.endswith("/source-locations.json.gz") or p=="source-locations.json.gz"]
        if len(matches)!=1:raise ValueError("raw identity missing")
        member,observations=matches[0]
        sibling=member.rpartition("/")[0]
        source_manifest=(sibling+"/" if sibling else "")+"manifest.json"
        proof=json.loads(payload[source_manifest])
        source_archive=proof.get("sourceArchive") or {}
        if source_archive.get("file")!="source-locations.json.gz" or source_archive.get("sha256")!=sha(observations):
            raise ValueError("complete raw provenance mismatch")
        raw=json.loads(gzip.decompress(observations))
        if source_archive.get("locationCount")!=len(raw.get("locations",[])) or source_archive.get("evseCount")!=sum(len(x.get("evses",[])) for x in raw.get("locations",[])):
            raise ValueError("complete raw coverage mismatch")
        # This is the collector's verified companion manifest field, rather
        # than an invented missing key on the complete raw observations.
        raw["querySha256"]=(proof.get("sourceBusinessFieldProof") or {}).get("querySha256")
    if raw.get("querySha256")!="5ac1fb47408f6b12c5187b850a20ccb4df74dba81c5c7d7091e72e22bd56edef":raise ValueError("unreviewed raw query")
    generated=raw.get("generatedAt")
    stamp=utc(generated);created=utc(artifact["created_at"])
    if stamp>created or (created-stamp).total_seconds()>7200:raise ValueError("source artifact timestamp")
    receipt={"runId":artifact["workflow_run"]["id"],"artifactId":artifact["id"],"archiveSha256":sha(data),
             "sourceCommit":artifact["workflow_run"]["head_sha"],"jobId":job["id"],"generatedAt":generated,"partialSource":partial}
    return raw,receipt

def pick():
    entries=[]
    for name in (PARTIAL,COMPLETE):
        latest=next(candidates(complete_artifact_listing(name),SOURCE,lambda run:api(f"/runs/{int(run)}"),artifact_name=name),None)
        if latest:entries.append(latest)
    if not entries:raise ValueError("no native Electra raw receipt")
    return max(entries,key=lambda a:(utc(a["created_at"]),a["id"]))

def route_ok(registry):
    found=[s for s in registry.get("sources",[]) if s.get("id")==SOURCE_ID]
    if len(found)!=1:raise ValueError("missing exact direct runtime source")
    row=found[0]
    if row.get("adapter")!="direct-offer-json" or row.get("path")!="../"+OFFERS or row.get("countries")!=["FR"] or row.get("active") is not True:
        raise ValueError("changed direct runtime source")
    return row

def apply_candidate(base,manifest,renewals,receipt,candidate,report):
    if report.get("decision")!="qualified" or report.get("publication") is not False or report.get("candidateSha256")!=sha(dump(candidate)) or report.get("pdcCount",0)<=0:
        raise ValueError("unqualified exact energy candidate")
    # Keep every other public file and ledger entry unmodified.
    old=next(r for r in renewals["sources"] if r.get("id")==SOURCE_ID)
    row={"id":SOURCE_ID,"countries":["FR"],"disposition":"partial",
         "selection":{"artifactId":receipt["artifactId"],"runId":receipt["runId"],"collection":SOURCE,"runtimeSource":SOURCE_ID,
                      "sourceRetrievedAt":receipt["generatedAt"],"disposition":"staged"},
         "served":{**receipt,"archiveSHA256":receipt["archiveSha256"],"source":SOURCE,"sourceRetrievedAt":receipt["generatedAt"],"state":"partial",
                   "files":{OFFERS:sha(dump(candidate))},
                   "derived":{"policy":SCOPE_MARKER,"pricingCoverage":"energy_only_congestion_unverified",
                              "stationScopes":report["stationScopes"],"pdcCount":report["pdcCount"],"counts":report["counts"],
                              "priorDataSHA":manifest["files"][OFFERS]}}}
    renewals["sources"][renewals["sources"].index(old)]=row
    for name,obj in ((OFFERS,candidate),(RENEWALS,renewals)):
        b=dump(obj);(base/name).write_bytes(b);manifest["files"][name]=sha(b)
    (base/"data-manifest.json").write_bytes(dump(manifest))
    return {"decision":"applied","source":SOURCE_ID,"receipt":receipt,"pdcCount":report["pdcCount"],
            "stationScopes":report["stationScopes"],"files":[OFFERS,RENEWALS,"data-manifest.json"]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--base",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--engine",required=True)
    parser.add_argument("--artifact-id",type=int)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--local-archive",type=Path)
    parser.add_argument("--local-artifact",type=Path)
    parser.add_argument("--local-job",type=Path)
    args=parser.parse_args()
    if args.apply and (args.local_archive or not args.artifact_id):raise ValueError("apply requires independently verified native artifact ID")
    pointer=json.loads((args.base/"current.json").read_bytes()); manifest_bytes=(args.base/"data-manifest.json").read_bytes()
    if sha(manifest_bytes)!=pointer["manifestSha256"]:raise ValueError("wrong signed parent manifest")
    manifest=json.loads(manifest_bytes); files=manifest["files"]
    if manifest["engine"]!=args.engine:raise ValueError("engine mismatch")
    route_ok(read(args.base,files,REGISTRY))
    old,prior,rows,access,dynamic,renewals=(read(args.base,files,p) for p in (OLD,OFFERS,STATIC,ACCESS,DYNAMIC,RENEWALS))
    if args.local_archive:
        artifact=json.loads(args.local_artifact.read_bytes());job=json.loads(args.local_job.read_bytes());data=args.local_archive.read_bytes()
    else:
        if args.artifact_id:
            artifact=api(f"/artifacts/{args.artifact_id}")
            if artifact.get("name") not in (PARTIAL,COMPLETE) or not next(candidates([artifact],SOURCE,lambda r:api(f"/runs/{int(r)}"),artifact_name=artifact["name"]),None):
                raise ValueError("unapproved pinned artifact")
        else:artifact=pick()
        existing=[r for r in renewals["sources"] if r.get("id")==SOURCE_ID]
        if len(existing)!=1:raise ValueError("source ledger identity")
        served=existing[0].get("served") or {}
        if served.get("artifactId")==artifact["id"] and served.get("derived",{}).get("policy")==SCOPE_MARKER:
            args.out.mkdir(parents=True,exist_ok=True)
            report={"decision":"already_processed","receipt":{"artifactId":artifact["id"]},"publication":False}
            (args.out/"report.json").write_bytes(dump(report));print(json.dumps(report));return
        job=job_for(artifact);data=download(artifact["id"])
    raw,receipt=native_archive(artifact,job,data)
    existing=[r for r in renewals["sources"] if r.get("id")==SOURCE_ID]
    if len(existing)!=1:raise ValueError("source ledger identity")
    served=existing[0].get("served") or {}
    if (served.get("generatedAt") or served.get("sourceRetrievedAt")) and utc(served.get("generatedAt") or served.get("sourceRetrievedAt"))>=utc(receipt["generatedAt"]):
        report={"decision":"already_processed","receipt":receipt,"publication":False}
    else:
        selection,counts=select_scopes(raw,old,rows,access["siteAccess"],dynamic)
        candidate,applied=compile_overlay(prior,selection,rows,receipt)
        report={"decision":"qualified" if applied else "held","source":SOURCE_ID,"receipt":receipt,
                "parentRevision":pointer["revision"],"engine":args.engine,"counts":counts,
                "stationScopes":len(applied),"pdcCount":sum(len(r["pdcs"]) for r in applied),
                "publication":False,"requiredShellGuard":SCOPE_MARKER,"candidateSha256":sha(dump(candidate))}
        # No public mutation. Candidate artifact carries the qualifying exact
        # scopes and old offer preservation; separate writer needs guard QA/CAS.
        args.out.mkdir(parents=True,exist_ok=True)
        (args.out/"candidate.json").write_bytes(dump(candidate))
        (args.out/"scopes.json").write_bytes(dump(applied))
        if args.apply and applied:
            report=apply_candidate(args.base,manifest,renewals,receipt,candidate,report)
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/"report.json").write_bytes(dump(report))
    print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
