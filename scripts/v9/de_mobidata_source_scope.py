"""Review-only verifier for retained, complete MobiData source-scoped API pages.
Not an authorization, downloader, or publisher. A future import workflow must
externally verify the native collection receipt authority and exact archive SHA.
"""
import json, hashlib, datetime, urllib.parse
from collections import Counter

def sha(b):return hashlib.sha256(b).hexdigest()
def req(ok, why):
    if not ok: raise ValueError(why)
def utc(t):
    x=datetime.datetime.fromisoformat(t.replace("Z","+00:00"))
    req(x.tzinfo is not None, "date_timezone")
    return x.astimezone(datetime.timezone.utc)

def verify_pages(records, source, resource, window_start, window_end):
    """records = ordered (receipt metadata dict, exact raw bytes). No fixed source count."""
    req(resource in ("tariffs","tariff-associations"),"resource_scope")
    req(bool(records),"empty_page_archive")
    offset=0; total=None; data=[]; last_url=None
    for i,(meta,raw) in enumerate(records):
        req(meta["sha256"]==sha(raw) and meta["status"]==200,"raw_page_digest_status")
        req(utc(window_start)<=utc(meta["requestedAt"])<=utc(meta["receivedAt"])<=utc(window_end),"request_time")
        u=urllib.parse.urlparse(meta["url"]); q=urllib.parse.parse_qs(u.query)
        req(u.scheme=="https" and u.netloc=="api.mobidata-bw.de" and not u.fragment and
            u.path=="/ocpdb/api/public/ocpi/3.0/"+resource and q.get("source_uid")==[source] and
            q.get("sorted_by")==["id"] and q.get("offset",["0"])==[str(offset)],"request_scope_or_offset")
        req(1<=int(q["limit"][0])<=1000 and set(q)<= {"offset","limit","source_uid","sorted_by"},"request_limit")
        if last_url is not None:req(meta["url"]==last_url,"next_url_binding")
        body=json.loads(raw); rows=body["items"]
        req(isinstance(rows,list) and type(body["total_count"]) is int and body["total_count"]>=0,"page_schema")
        if total is None: total=body["total_count"]
        req(total==body["total_count"],"live_count_drift_partial")
        for r in rows:req(r["source"]==source and isinstance(r["id"],str) and r["id"],"object_scope")
        req(offset+len(rows)<=total,"page_count")
        offset+=len(rows);data.extend(rows)
        if i+1<len(records):
            req(body.get("next_offset")==offset and body.get("next_path"),"pagination_gap")
            last_url=urllib.parse.urljoin(meta["url"],body["next_path"])
        else:req(not body.get("next_path") and not body.get("next_offset") and offset==total,"pagination_not_terminal")
    req(len({r["id"] for r in data})==len(data),"duplicate_source_id")
    return data

def exact_scope(tariffs, associations, source, evse, as_of):
    """Require one active AD_HOC_PAYMENT scope agreeing with connector tariff_ids.
    No inference from network/operator, price ordering, or similarly powered EVSE.
    """
    when=utc(as_of); uid=evse["uid"]
    req(len(evse["connectors"])==1,"evse_connector_profile")
    connector=evse["connectors"][0]; cid=connector["id"]
    hits=[]
    for a in associations:
        req(a.get("source")==source,"association_source")
        if a["audience"]!="AD_HOC_PAYMENT":continue
        if utc(a["start_date_time"])>when:continue
        if a.get("end_date_time") and utc(a["end_date_time"])<=when:continue
        for c in a.get("connectors",[]):
            # Unknown connector scope schema may conceal conflicts and is held.
            req(isinstance(c,dict) and set(c)<= {"evse_uid","connector_id"} and "connector_id" in c,"connector_association_unknown")
            if c["connector_id"]==cid and c.get("evse_uid",uid)==uid:hits.append(a)
        if any(x.get("evse_uid")==uid for x in a.get("evses",[])):hits.append(a)
    req(len(hits)==1,"missing_or_conflicting_ad_hoc_association")
    a=hits[0]; selected=[t for t in tariffs if t["id"]==a["tariff_id"] and t["source"]==source]
    req(len(selected)==1,"missing_or_conflicting_tariff")
    t=selected[0]
    req(connector.get("tariff_ids")==[t["original_id"]],"connector_tariff_original_binding")
    return a,t
