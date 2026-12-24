"""Refresh existing Connected Kerb status only from exact operator collection.

Guest tariff entitlement is sourced by the separate historical app-detail
stage, which this archive does not include. No tariff, location inventory,
power, access, paid channel or offer is changed or relabelled as fresh.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import json
import math
from pathlib import Path
import re
import subprocess
from stage_v9_collection import api, candidates, download, latest_candidates, verified_files, sha, utc
from stage_verified_uk_pcpr import verified_file, row, encode, REGISTRY, RENEWALS, DATA, POINTER

SOURCE = "GB:connected_kerb_operator"
RID = "uk-connected-kerb-guest-direct"
RAW = "data/national/uk_connected_kerb_locations.json.gz"
REPORT = "reports/uk/connected-kerb-latest.json"
AUDIT = "reports/uk/connected-kerb-snapshot-audit-latest.json"
PATH = "snapshot-inputs/UK/sources/uk_connected_kerb_v9.json.gz"
MIDHOPE = "snapshot-inputs/UK/sources/uk_connected_kerb_midhope_verified_v9.json.gz"
POLICY = "kerb_exact_existing_status_only_v1"
HEX = re.compile(r"[a-f0-9]{64}")
REF = re.compile(r"[a-f0-9]{40}")
SITE_FIELDS = ("address", "city", "postal_code", "coordinates", "country_code", "party_id",
               "country", "parking_type", "time_zone", "publish", "access", "access_type", "opening_times")
CONNECTOR_FIELDS = ("standard", "format", "power_type", "max_voltage", "max_amperage", "max_electric_power", "ocpp_id")
BAD = {"OUTOFORDER", "INOPERATIVE", "REMOVED"}
UNKNOWN = {"UNKNOWN", "PLANNED", "BLOCKED"}
ACTIVE_CONNECTOR = {"CHARGING", "SUSPENDED_EV", "SUSPENDED_EVSE", "FINISHING", "OCCUPIED", "PREPARING"}


def registry_ok(registry):
    target = row(registry, RID)
    if (target.get("active") is not True or target.get("adapter") != "uk-open-feeds-v1"
            or target.get("countries") != ["GB"] or target.get("path") != "../" + PATH):
        raise ValueError("Wrong active Connected Kerb guest route")


def scope(raw):
    doc=json.loads(gzip.decompress(raw))
    [provider]=doc["sources"]
    if (provider.get("id"),provider.get("name"),provider.get("pricingScope"),provider.get("tariffs")) != (
        "connected-kerb-guest","Connected Kerb","cpo_direct_standard_guest",[]):
        raise ValueError("Unrecognised current guest payload")
    if not provider.get("locations") or not doc.get("collectedAt") or not doc.get("operatorBaselineCollectedAt"):
        raise ValueError("Missing prior guest evidence")
    utc(doc["collectedAt"])
    utc(doc["operatorBaselineCollectedAt"])
    unique_or_raise(provider["locations"], lambda l:l["id"])
    all_conn, all_uid, all_evse = set(),set(),set()
    for l in provider["locations"]:
        if not public(l):
            raise ValueError("Old guest site scope is not public CK0")
        for e in l["evses"]:
            k=evse_key(e)
            if not all(k) or k[0] in all_uid or k[1] in all_evse:
                raise ValueError("Invalid old EVSE identity")
            all_uid.add(k[0]);all_evse.add(k[1])
            for c in e["connectors"]:
                cid=c["id"]
                if not cid or cid in all_conn:
                    raise ValueError("Duplicate old connector")
                all_conn.add(cid)
                offer=c.get("validatedV9Offer") or {}
                if (offer.get("provider")!="Connected Kerb" or offer.get("currency")!="GBP"
                    or offer.get("stationIds")!=[l["id"]] or offer.get("evseIds")!=[k[1]]
                    or offer.get("metadata",{}).get("connectorId")!=cid
                    or offer.get("metadata",{}).get("pricingScope")!="cpo_direct_standard_guest"
                    or offer.get("directOperatorOnly") is not True or offer.get("verifiedScope")!="exact_evse"):
                    raise ValueError("Prior guest offer lacks exact identity")
    if not all_conn: raise ValueError("Empty old guest scope")
    return doc


def public(l):
    return (l.get("publish") is True and l.get("country_code")=="GB"
            and l.get("party_id")=="CK0")


def unique_or_raise(rows, key):
    out={}
    for v in rows:
        k=key(v)
        if not k or k in out: raise ValueError("Duplicate or missing scope identity")
        out[k]=v
    return out


def evse_key(e): return e.get("uid"),e.get("evse_id")


def geometry(l):
    try:
        lat=float(l["coordinates"]["latitude"]);lon=float(l["coordinates"]["longitude"])
        return math.isfinite(lat) and math.isfinite(lon) and 49<=lat<=61 and -10<=lon<=3 and bool(str(l.get("address") or "").strip())
    except (ValueError,TypeError,KeyError):
        return False


def fields(old,new,keys):
    return all(old.get(k)==new.get(k) for k in keys)


def times(old,new,stamp,*,status=False):
    try:
        a,b=utc(old["last_updated"]),utc(new["last_updated"])
        return a<=b<=stamp and (not status or a<b or
                               old.get("status")==new.get("status"))
    except (ValueError,TypeError,KeyError,AttributeError):
        return False


def status_consistent(evse, connector):
    s,c=evse.get("status"),connector.get("status")
    if s=="AVAILABLE": return c=="AVAILABLE"
    if s=="CHARGING": return c in ACTIVE_CONNECTOR
    if s in BAD: return c in {"FAULTED","UNAVAILABLE"}
    return s in UNKNOWN and isinstance(c,str) and bool(c)


def derive(incumbent, incoming):
    old=scope(incumbent)
    doc=deepcopy(old)
    stamp=utc(incoming["collectedAt"])
    if stamp<=utc(old["operatorBaselineCollectedAt"]):raise ValueError("Stale operator observation")
    source=incoming["locations"]
    locations=defaultdict(list)
    conn_ids, uids, evse_ids=Counter(),Counter(),Counter()
    for l in source:
        locations[l["id"]].append(l)
        for e in l["evses"]:
            uids[e.get("uid")]+=1;evse_ids[e.get("evse_id")]+=1
            for c in e["connectors"]:conn_ids[c["id"]]+=1
    hold=Counter()
    stats=Counter()
    transitions=Counter()
    selected_sites=[]
    selected_anchors=[]
    for o in doc["sources"][0]["locations"]:
        matches=locations[o["id"]]
        nc=sum(len(e["connectors"]) for e in o["evses"])
        stats["oldConnectors"]+=nc
        stats["oldSites"]+=1
        reason=None
        if len(matches)!=1:
            reason="missing_or_repeated_location"
        else:
            n=matches[0]
            if not fields(o,n,SITE_FIELDS) or not public(n) or not geometry(n):
                reason="location_profile"
            elif not times(o,n,stamp):
                reason="location_timestamp"
            else:
                ns=defaultdict(list)
                for e in n["evses"]: ns[evse_key(e)].append(e)
                updates=[]
                for e in o["evses"]:
                    k=evse_key(e)
                    m=ns.get(k,[])
                    if len(m)!=1 or uids[k[0]]!=1 or evse_ids[k[1]]!=1:
                        reason="evse_identity";break
                    ne=m[0]
                    if (e.get("physical_reference")!=ne.get("physical_reference")
                            or e.get("parking_restrictions")!=ne.get("parking_restrictions")
                            or len(e["connectors"])!=1 or len(ne["connectors"])!=1):
                        reason="connector_profile_or_ref";break
                    c,=e["connectors"];newc,=ne["connectors"]
                    if c["id"]!=newc["id"] or conn_ids[c["id"]]!=1 or not fields(c,newc,CONNECTOR_FIELDS):
                        reason="connector_profile_or_ref";break
                    if not status_consistent(ne,newc):
                        reason="status_conflict";break
                    try:
                        valid=times(e,ne,stamp,status=True) and times(c,newc,stamp,status=True)
                    except (ValueError,TypeError,KeyError):
                        valid=False
                    if not valid:
                        reason="evse_timestamp";break
                    updates.append((e,ne,c,newc))
        if reason:
            hold[reason]+=1;stats["heldConnectors"]+=nc;continue
        # All *served* connectors at this exact old site have a trustworthy
        # source observation. The source may have other unpriced connectors,
        # but their membership, status and price are not asserted here.
        stats["verifiedSites"]+=1
        stats["verifiedConnectors"]+=nc
        if o["last_updated"]!=n["last_updated"]:stats["siteTimestampUpdated"]+=1
        o["last_updated"]=n["last_updated"]
        selected_sites.append(o["id"])
        for e,ne,c,newc in updates:
            prev=e.get("status")
            cur=ne["status"]
            transitions[(prev,cur)]+=1
            if prev!=cur:
                stats["statusChanged"]+=1
                if len(selected_anchors)<16 or (cur in BAD and not any(x["new"] in BAD for x in selected_anchors)):
                    selected_anchors.append({"site":o["id"],"evse":e["evse_id"],"connector":c["id"],
                                             "old":prev,"new":cur,"sourceStatusAt":ne["last_updated"]})
            if e["last_updated"]!=ne["last_updated"]:stats["evseTimestampUpdated"]+=1
            if c["status"]!=newc["status"]:stats["connectorStatusChanged"]+=1
            for key in ("status","last_updated"):
                e[key]=ne[key];c[key]=newc[key]
    if not stats["verifiedConnectors"]:
        raise ValueError("No current exact existing guest status scope")
    out=gzip.compress(encode(doc),mtime=0)
    # Verify only status/timestamps have changed, including the full
    # guest offer, pricing source, tariff refs, site access and all IDs.
    if scrub(old)!=scrub(scope(out)):raise ValueError("Status patch escaped its fields")
    for key in ("oldConnectors","oldSites","verifiedSites","verifiedConnectors","heldConnectors",
                "siteTimestampUpdated","evseTimestampUpdated","statusChanged","connectorStatusChanged"):
        stats.setdefault(key,0)
    return out,{"policy":POLICY,**dict(stats),"heldSites":sum(hold.values()),"heldReasons":dict(hold),
               "statusTransitions":[{"old":a,"new":b,"count":v} for (a,b),v in sorted(transitions.items())],
               "verifiedSitesSHA":sha(encode(sorted(selected_sites))),
               "sampleChanges":selected_anchors,"pricesUpdated":0,"tariffDateRenewed":False,
               "tariffSourceRetrievedAt":old["collectedAt"],"sourceGuestBaselineAt":old["operatorBaselineCollectedAt"],
               "newInventoryAdded":0,"priorDataSHA":sha(incumbent)}


def scrub(doc):
    doc=deepcopy(doc)
    for l in doc["sources"][0]["locations"]:
        l.pop("last_updated",None)
        for e in l["evses"]:
            for key in ("status","last_updated"):e.pop(key,None)
            for c in e["connectors"]:
                for key in ("status","last_updated"):c.pop(key,None)
    return doc


def prepare(archive,raw_artifact):
    manifest,files=verified_files(archive,SOURCE,raw_artifact)
    src=json.loads(gzip.decompress(files[RAW]));report=json.loads(files[REPORT]);audit=json.loads(files[AUDIT])
    gen=src["collectedAt"]
    if (src.get("source")!="Connected Kerb operator API" or report.get("provider")!="Connected Kerb"
            or report.get("country")!="GB" or report.get("collectedAt")!=gen or
            audit.get("provider")!="Connected Kerb" or audit.get("snapshotCollectedAt")!=gen
            or utc(gen)>utc(manifest["created_at"]) or report.get("secretValuePersisted") is not False
            or not src.get("locations") or not all(isinstance(l["id"],str) and l["id"] for l in src["locations"])
            or len(src["locations"])!=audit.get("rawLocationRows")
            or len(set(l["id"] for l in src["locations"]))!=audit.get("distinctLocationIds")
            or len(src["locations"])!=report["counts"]["locations"]
            or not isinstance(audit.get("substantiveConflictingLocationIds"),list)):
        raise ValueError("Operator archive generation or census mismatch")
    if type(raw_artifact.get("_sourceJobId")) is not int or type(raw_artifact.get("_runAttempt")) is not int:
        raise ValueError("Source job proof required")
    receipt={"source":SOURCE,"sourceRetrievedAt":gen,
             "runId":raw_artifact["workflow_run"]["id"],"artifactId":raw_artifact["id"],
             "jobId":raw_artifact["_sourceJobId"],"runAttempt":raw_artifact["_runAttempt"],
             "sourceCommit":raw_artifact["workflow_run"]["head_sha"],"archiveSha256":sha(archive),
             "archiveFiles":{k:sha(files[k]) for k in (RAW,REPORT,AUDIT)},"publication":False}
    return src,receipt


def parent(base,engine):
    pointer=json.loads((base/POINTER).read_bytes()); raw=(base/DATA).read_bytes()
    if not REF.fullmatch(pointer["revision"]) or sha(raw)!=pointer["manifestSha256"]:
        raise ValueError("Signed pointer mismatch")
    manifest=json.loads(raw)
    if manifest["engine"]!=engine or not HEX.fullmatch(engine):
        raise ValueError("Live engine mismatch")
    registry_ok(json.loads(verified_file(base,manifest,REGISTRY)))
    doc=json.loads(verified_file(base,manifest,RENEWALS))
    current=row(doc,RID)
    if current.get("countries")!=["GB"]:raise ValueError("Receipt scope is not GB")
    old=verified_file(base,manifest,PATH)
    verified_file(base,manifest,MIDHOPE)
    return pointer,manifest,doc,current,old


def verify_runtime(old,new,derived):
    inp={"before":json.loads(gzip.decompress(old)),"after":json.loads(gzip.decompress(new)),
         "sampleChanges":derived["sampleChanges"]}
    r=subprocess.run(["node",str(Path(__file__).with_name("verify_kerb_status_native.cjs"))],
        input=encode(inp),capture_output=True,check=True,timeout=60)
    return json.loads(r.stdout)


def evaluate(base,engine,archive,artifact,*,apply=False,runtime=verify_runtime):
    point,manifest,doc,current,old=parent(base,engine)
    incoming,receipt=prepare(archive,artifact)
    result={"source":SOURCE,"runtimeSource":RID,"receipt":receipt,
            "parentRevision":point["revision"],"publication":False}
    served=current.get("served") or {}
    if served.get("artifactId")==receipt["artifactId"] or (served.get("source")==SOURCE and
            (utc(receipt["sourceRetrievedAt"])<=utc(served["sourceRetrievedAt"]) or receipt["runId"]<=served["runId"])):
        return {**result,"decision":"unchanged_or_older"}
    new,derived=derive(old,incoming)
    result["derived"]=derived
    result["runtimeProof"]=runtime(old,new,derived)
    if result["runtimeProof"]["preservedOffers"]!=derived["oldConnectors"]:
        raise ValueError("Runtime did not preserve all old guest offers")
    current.update(disposition="partial",served={"state":"partial",**receipt,"files":{PATH:sha(new)},"derived":derived},
                   selection={"collection":SOURCE,"runtimeSource":RID,"disposition":"exact_status_only",
                              **{k:receipt[k] for k in ("artifactId","runId","sourceRetrievedAt")}})
    target={PATH:new,RENEWALS:encode(doc)}
    manifest["files"].update({k:sha(v) for k,v in target.items()})
    if apply:
        for path,body in target.items():(base/path).write_bytes(body)
        (base/DATA).write_bytes(encode(manifest))
    return {**result,"decision":"accepted","changedPaths":sorted([RENEWALS]+([PATH] if new!=old else []))}


def bind_job(artifact,payload):
    # Authenticate the source-specific successful job, including the archive
    # creation time, even where an unrelated sibling caused the run to fail.
    # An attempt >1 is allowed when the exact job/receipt window matches.
    if payload.get("total_count")!=len(payload.get("jobs",[])):
        raise ValueError("Incomplete source job list")
    jobs=[j for j in payload["jobs"] if j.get("name","").startswith("independent-residual-renewal (GB:connected_kerb_operator,")]
    if len(jobs)!=1:raise ValueError("Exact successful operator job absent")
    j=jobs[0]
    wf=artifact["workflow_run"]
    if (j.get("status")!="completed" or j.get("conclusion")!="success" or
            j.get("run_id")!=wf["id"] or j.get("head_sha")!=wf["head_sha"] or
            j.get("head_branch")!="main" or type(j.get("run_attempt")) is not int or j["run_attempt"]<=0 or
            type(j.get("id")) is not int or j["id"]<=0 or
            not utc(j["started_at"])<=utc(artifact["created_at"])<=utc(j["completed_at"])):
        raise ValueError("Archive is not from the exact successful operator job")
    return {**artifact,"_sourceJobId":j["id"],"_runAttempt":j["run_attempt"]}


def proven_job(artifact):
    run=artifact["workflow_run"]["id"]
    return bind_job(artifact,api(f"/runs/{int(run)}/jobs?per_page=100"))


def exact(ident):
    meta=api(f"/artifacts/{int(ident)}")
    if meta["id"]!=ident:raise ValueError("Artifact identity differs")
    artifact=next(candidates([meta],SOURCE,lambda run:api(f"/runs/{int(run)}")))
    return proven_job(artifact)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","apply"))
    parser.add_argument("--base",required=True,type=Path)
    parser.add_argument("--engine",required=True)
    parser.add_argument("--selection",type=Path)
    args=parser.parse_args()
    if args.mode=="select":
        artifact=next(latest_candidates(SOURCE),None)
        if artifact is None:
            result={"source":SOURCE,"decision":"no_current_verified_archive","publication":False}
        else:
            _,_,_,current,_=parent(args.base,args.engine)
            if (current.get("served") or {}).get("artifactId")==artifact["id"]:
                result={"source":SOURCE,"decision":"unchanged_or_older","publication":False}
            else:
                artifact=proven_job(artifact)
                result=evaluate(args.base,args.engine,download(artifact["id"]),artifact)
    else:
        selected=json.loads(args.selection.read_bytes())
        if selected["source"]!=SOURCE or selected["decision"]!="accepted" or selected["publication"] is not False:
            raise ValueError("No matching selected receipt")
        artifact=exact(selected["receipt"]["artifactId"]);raw=download(artifact["id"])
        _,receipt=prepare(raw,artifact)
        if receipt!=selected["receipt"]:raise ValueError("Admitted archive changed")
        result=evaluate(args.base,args.engine,raw,artifact,apply=True)
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":main()
