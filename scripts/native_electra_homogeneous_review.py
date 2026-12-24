"""Offline station-group tariff admission census on fresh, verified source archives.
This produces review candidates only; no provider call or runtime publication.
"""
import argparse,collections,csv,gzip,hashlib,io,json,math,re,unicodedata,zipfile
from pathlib import Path
from datetime import datetime
import stage_electra_scoped as core

def tokens(x):
    return re.findall(r"[a-z0-9]+",unicodedata.normalize("NFKD",str(x or "").casefold()).encode("ascii","ignore").decode())
def label(x): return "".join(tokens(x))
def names(x,ops):
    v=tokens(x); variants={tuple(v)}
    for o in ops:
        if o and v[:len(o)]==o and len(v)>len(o):variants.add(tuple(v[len(o):]))
    return {x for x in variants if len(x)>=2 and len("".join(x))>=8}
def addresses(x,city):
    v=tokens(x); c=tokens(city); vals={tuple(v)}
    while v:
        if v[-1]=="france" or re.fullmatch(r"[0-9]{5}",v[-1]):v=v[:-1]
        elif c and v[-len(c):]==c:v=v[:-len(c)]
        else:break
        vals.add(tuple(v))
    return {p for p in vals if len(p)>=3 and len("".join(p))>=10}
def identity(s,row,pdc):
    op=[tokens((s.get(k) or {}).get("name")) for k in ("operator","cpo")]
    n=label(row[5]); labels={"".join(v) for v in op}
    if not n or (n not in labels and not (n=="powerdotfrance" and "powerdot" in labels and core.norm(row[0]).startswith("FRPD1") and pdc.startswith("FRPD1"))):return False
    geo=s.get("coordinates") or {};v=[geo.get("latitude"),geo.get("longitude"),row[3],row[4]]
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in v):return False
    dist=111320*math.hypot(v[0]-v[2],(v[1]-v[3])*math.cos(math.radians(v[2])))
    if dist>10:return False
    ops=op+[tokens(row[5])]
    return bool(names(s.get("name"),ops)&names(row[1],ops) and addresses(s.get("address"),s.get("city"))&addresses(row[2],s.get("city")))
def nonactive(e):
    return re.sub("[ _-]","",str(e.get("status") or "").upper()) in {"INOPERATIVE","OUTOFORDER","OUTOFSERVICE","OFFLINE","REMOVED","PLANNED"}
def archive_file(path,digest,suffix):
    if core.sha(path.read_bytes())!=digest:raise ValueError("archive digest")
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:raise ValueError("archive CRC")
        matches=[n for n in z.namelist() if n==suffix or n.endswith("/"+suffix)]
        if len(matches)!=1:raise ValueError("archive member")
        return z.read(matches[0])
def utc_time(value):
    try:
        t=datetime.fromisoformat(value.replace("Z","+00:00"))
        return t if t.tzinfo else None
    except (ValueError,TypeError,AttributeError):return None
def pure_prior_rate(offer):
    try:
        rate=offer["pricing"]["rules"][0]["pricePerKwh"]
        if type(rate) in (int,float) and math.isfinite(rate) and rate>=0 and offer["pricing"]==core.price(rate):return rate
    except (ValueError,KeyError,TypeError,IndexError):pass
    return None
def eligible_reprice(offer,loc,k,rate,generated,held):
    before=pure_prior_rate(offer)
    meta=offer.get("metadata",{})
    a,b=utc_time(meta.get("checkedAt")),utc_time(generated)
    return (before is not None and before!=rate and a is not None and b is not None and a<b
            and offer.get("provider")=="Electra" and offer.get("countries")==["FR"] and offer.get("currency")=="EUR"
            and offer.get("id") not in held and meta.get("electraLocationId")==loc
            and [core.norm(x) for x in offer.get("evseIds",[])]==[k]
            and meta.get("verified") is True and core.norm(meta.get("nationalEvseId"))==k)
def coverage(doc,typed_partial,*,retrospective=False):
    if doc.get("country")!="FR" or doc.get("schemaVersion")!=1:raise ValueError("source country/schema")
    if doc.get("mode")=="partial_non_publishable":
        if typed_partial!="electra_identity_drift_partial" or not (doc.get("checkpointReason")=="identity_drift_partial" or retrospective and doc.get("checkpointReason")=="coverage_incomplete"):raise ValueError("not a typed terminal drift")
        c=doc["coverage"]; ints=["initialTotal","minObserved","maxObserved","terminalTotal","uniqueLocations","pagesRead","pagesExpected","duplicates"]
        if any(type(c.get(k)) is not int or c[k]<0 for k in ints):raise ValueError("coverage shape")
        p=c["pagesExpected"];end=c["terminalTotal"];unique=c["uniqueLocations"]
        if not (p>0 and end>0 and c["pagesRead"]==p and c["completedOffsets"]==list(range(0,p*100,100)) and p==math.ceil(end/100) and c["minObserved"]<=c["initialTotal"]<=c["maxObserved"] and c["minObserved"]<=end<=c["maxObserved"] and 0<=end-unique==c["duplicates"]<=max(1,end//1000) and c["maxObserved"]-c["minObserved"]<=max(1,end//1000)):
            raise ValueError("not a complete bounded-drift page walk")
        return "retrospective_fixture_only" if retrospective else "partial_exact_scope_only"
    if typed_partial is not None or doc.get("mode") not in (None,"complete"):raise ValueError("full source mismatch")
    # Full archives must separately pass trusted same-run canonical package validation.
    return "full_candidate"
def audit(base,doc,access,outer):
    f=outer["files"]; national,bys=core.national(core.read(base,f,core.STATIC));d=core.read(base,f,"runtime/data/v9/france-irve-dynamic-status.json.gz")
    positive={core.norm(k) for k in d["enServicePdcIds"]};excluded={core.norm(x["id_pdc_itinerance"]) for x in d["records"]}
    if positive&excluded:raise ValueError("status contradiction")
    idx,tiles=core.tiles(base,f);review=core.read(base,f,core.REVIEW)["platforms"]["electra"]
    if review["manifestSha256"]!=f[core.INDEX]:raise ValueError("review binding")
    held={r["offerId"]:r for r in review["review"]};offers=collections.defaultdict(list)
    for name,t in tiles.items():
        for o in t["emspOffers"]:
            for key in o["evseIds"]:offers[core.norm(key)].append((name,o))
    locs=doc["locations"];locids=[s["id"] for s in locs]
    if len(set(locids))!=len(locs) or any(not isinstance(x,str) or not x for x in locids):raise ValueError("duplicate or invalid source location")
    source_count=collections.Counter(core.norm(e.get("evseId")) for s in locs for e in s.get("evses") or [])
    stats=collections.Counter(); result=[]
    for s in locs:
        try:
            if s["country"]!="FR":raise ValueError("country")
            units=s["evses"];keys=[core.norm(e.get("evseId")) for e in units]
            if not keys or not all(keys) or len(set(keys))!=len(keys) or any(source_count[k]!=1 or len(national[k])!=1 for k in keys):raise ValueError("code_collision_or_missing")
            n=[national[k][0] for k in keys]; row=n[0][0];sid=row[0]
            if set(keys)!=bys[sid] or any(r[:8]!=row[:8] for r,g,k in n):raise ValueError("station_inventory")
            profiles={core.profile(g) for r,g,k in n}
            if len(profiles)!=1 or None in profiles:raise ValueError("profile")
            c,p=next(iter(profiles))
            if s["connectorTypes"]!=[c] or s["maxPower"]!=p*1000 or not identity(s,row,keys[0]):raise ValueError("site_or_power")
            if len(s["chargeTariffs"])!=1:raise ValueError("multiple_grid")
            tariff=s["chargeTariffs"][0];rate=core.pure_energy(tariff)
            if any(x and x!=k and (x.startswith("FR") or x in national) for k,e in zip(keys,units) for x in [core.norm(e.get("physicalReference"))]):raise ValueError("conflicting_national_ref")
            if any(len(offers[k])>1 or (offers[k] and (offers[k][0][1].get("metadata",{}).get("electraLocationId")!=s["id"] or (offers[k][0][1]["pricing"]!=core.price(rate) and not eligible_reprice(offers[k][0][1],s["id"],k,rate,doc["generatedAt"],held)))) for k in keys):raise ValueError("incumbent_price_or_identity_conflict")
            for k,e,(r,g,raw) in zip(keys,units,n):
                if k not in positive or k in excluded or nonactive(e) or k not in access:continue
                previous=offers[k]; decision="missing" if not previous else "held" if previous[0][1]["id"] in held else "repricing" if previous[0][1]["pricing"]!=core.price(rate) else "already_admitted"
                stats[decision]+=1
                if decision=="already_admitted":continue
                item={"pdc":k,"irveRawCode":raw,"sourceEvseId":e["evseId"],"physicalRef":e.get("physicalReference"),"status":decision,"sourceStatus":e.get("status"),"noPhysicalInference":True,"nationalActive":True,"access":access[k]}
                if previous:
                    tile,old=previous[0];item.update(tile=tile,offerId=old["id"],offerCanonicalSha256=core.sha(core.encode(old)))
                    if decision=="held":item["review"]=held[old["id"]]
                    if decision=="repricing":item["previousPrice"]=pure_prior_rate(old)
                result.append({"stationId":sid,"sourceLocationId":s["id"],"groupCount":len(keys),"groupMembers":sorted(keys),"nationalStationFields":row[:8],"connector":c,"powerKw":p,"tariff":tariff,"member":item})
        except (ValueError,KeyError,TypeError) as e:
            stats["held_"+str(e)[:80]]+=1
    return {"schemaVersion":1,"mode":"review_only","publication":False,"stats":dict(stats),"candidates":result}
def access_rows(raw):
    out={};duplicates=set();seen=set()
    for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(raw),encoding="utf-8-sig")):
        k=core.norm(r["id_pdc_itinerance"])
        if k in seen:duplicates.add(k)
        seen.add(k)
        if r["condition_acces"]=="Accès libre" and not re.search(r"camion|truck|poids lourd|priv[ée]|flotte",r["nom_station"]+" "+r["restriction_gabarit"]+" "+r["observations"],re.I):
            out[k]={"conditionAcces":r["condition_acces"],"restrictionGabarit":r["restriction_gabarit"]}
    return {k:v for k,v in out.items() if k not in duplicates and k}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--base",type=Path,required=True);p.add_argument("--manifest-sha",required=True)
    p.add_argument("--source",type=Path,required=True);p.add_argument("--source-sha",required=True);p.add_argument("--source-member",required=True)
    p.add_argument("--irve",type=Path,required=True);p.add_argument("--irve-sha",required=True)
    p.add_argument("--typed-partial");p.add_argument("--retrospective",action="store_true");p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    b=(a.base/core.DATA).read_bytes()
    if core.sha(b)!=a.manifest_sha:raise ValueError("signed public manifest mismatch")
    outer=json.loads(b);f=outer["files"]; raw=archive_file(a.source,a.source_sha,a.source_member);doc=json.loads(gzip.decompress(raw))
    route=coverage(doc,a.typed_partial,retrospective=a.retrospective)
    # Bind access CSV to canonical national package whose static/dynamic byte hashes are actually serving.
    for suffix,target in [("france-irve-static-v9/all.json.gz",core.STATIC),("france-irve-dynamic-status-v9.json.gz","runtime/data/v9/france-irve-dynamic-status.json.gz")]:
        if core.sha(archive_file(a.irve,a.irve_sha,suffix))!=f[target]:raise ValueError("IRVE package not current signed parent")
    access=access_rows(archive_file(a.irve,a.irve_sha,"static.csv"))
    result=audit(a.base,doc,access,outer);result.update(sourceArchiveSha=a.source_sha,sourceGzipSha=core.sha(raw),nationalArchiveSha=a.irve_sha,manifestSha=a.manifest_sha,sourceGeneratedAt=doc["generatedAt"],coverage=route)
    a.out.write_bytes(core.encode(result)+b"\n");print(json.dumps({"stats":result["stats"],"candidates":len(result["candidates"]), "coverage":route}))
if __name__=="__main__":main()

