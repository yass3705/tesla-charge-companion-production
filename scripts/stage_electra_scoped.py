"""Admit/retain only exact homogeneous Electra groups with one observed complete pure-energy tariff."""
import argparse,collections,copy,gzip,hashlib,json,math,re,unicodedata
from pathlib import Path
PREFIX="snapshot-inputs/FR/platforms/electra/"
INDEX=PREFIX+"manifest.json"
STATIC="runtime/data/v9/france-static/all.json.gz"
REVIEW="snapshot-inputs/FR/irve-source-review.json.gz"
DATA="data-manifest.json"
POINTER="current.json"
SCOPE="owner_approved_homogeneous_single_complete_tariff_group"
MARKER="homogeneous_whole_station_single_complete_grid"
ALIAS_SCOPE="owner_approved_homogeneous_no_physical_mapping"
ALIAS_MARKER="homogeneous_whole_station_country_prefix_exact_set"
def sha(b):return hashlib.sha256(b).hexdigest()
def encode(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
def norm(x):return re.sub(r"[ *-]","",unicodedata.normalize("NFKC",x).upper()) if isinstance(x,str) and re.fullmatch(r"[A-Za-z0-9 *-]+",x) else ""
def read(root,files,path):
    raw=(root/path).read_bytes()
    if sha(raw)!=files[path]:raise ValueError("unverified "+path)
    return json.loads(gzip.decompress(raw) if path.endswith(".gz") else raw)
def write(root,files,path,obj):
    b=encode(obj)
    if path.endswith(".gz"):b=gzip.compress(b,mtime=0)
    (root/path).write_bytes(b);files[path]=sha(b)
    return b
def national(rows):
    byp=collections.defaultdict(list); bystation=collections.defaultdict(set)
    for row in rows:
        for g in row[8]:
            if len(g)<7:continue
            for raw in g[6] or []:
                k=norm(raw)
                if k: byp[k].append((row,g,raw));bystation[row[0]].add(k)
    return byp,bystation
def active(row,key):
    fields=[x for x in row[9:] if isinstance(x,dict) and isinstance(x.get("enServicePdcIds"),list)]
    return not fields or all(key in {norm(v) for v in x["enServicePdcIds"]} for x in fields)
def profile(g):
    if g[2]=="DC" and "CCS" in str(g[1]): return ("combo-ccs-eu",g[3])
    if g[2]=="AC" and "Type 2" in str(g[1]):return ("type2",g[3])
    return None
def pure_energy(t):
    if t.get("currency")!="EUR" or not isinstance(t.get("chargeTariffId"),str):raise ValueError("tariff scope")
    rate=t.get("currentPricePerKwh")
    if type(rate) not in (int,float) or not math.isfinite(rate) or rate<0:raise ValueError("price")
    elems=t.get("elements")
    if not isinstance(elems,list) or len(elems)!=1:raise ValueError("non-pure tariff")
    elem=elems[0]
    if any(v not in (None,"",[]) for v in (elem.get("restrictions") or {}).values()):raise ValueError("restriction")
    if elem.get("priceComponents")!=[{"type":"ENERGY","price":rate}]:raise ValueError("other components")
    return rate
def price(rate):
    return {"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","billing":"kwh","currency":"EUR","pricePerKwh":rate,"chargePerMinute":0,"connectionFee":0,"idlePerMinute":0,"congestionTimePerMinute":0,"congestionStartSoc":80,"congestionThresholdSource":"default_soc80","ocpiCongestionDurationBands":[],"afterMinutesRate":0,"afterMinutesThreshold":0,"afterMinutesComponent":None,"days":None,"ocpiDurationBands":[]}]}
def prefix_zunder(x):
    if not isinstance(x,str):return ""
    q=unicodedata.normalize("NFKC",x).upper()
    if not re.fullmatch(r"[A-Z0-9 .*/:_-]+",q):return ""
    k=re.sub(r"[ .*/:_-]","",q)
    return "FR"+k[2:] if re.fullmatch(r"ESZUNEFR[0-9]{4}ER[0-9]{2}",k) else ""
def verified_group_alias(r,byp,bys):
    if r["scope"]!=ALIAS_SCOPE or r["sourceArtifactId"]!=17670985073 or r["sourceRunId"]!=51341324432 or r["sourceGzipSha256"]!="b92e3ebf606623bd2d0655ba9354811fe856c92ce1edd81369c5502b449a084b":raise ValueError("alias source proof")
    if r["physicalCorrespondenceInferred"] is not False or r["availabilityInferred"] is not False or r["codeEvidenceClass"]!="country_prefix_only_exact_full_set_not_physical_claim" or r["sourceOperator"].casefold()!="zunder" or r["irveOperator"].casefold()!="zunder":raise ValueError("alias exclusion")
    ids=[m["pdc"] for m in r["memberProofs"]]; eligible=r["eligibleMembers"];sid=r["stationId"];units=r["sourceUnits"]
    transformed=[prefix_zunder(e["evseId"]) for e in units]
    if len(units)!=r["sourceGroupCount"] or len(ids)!=len(set(ids)) or len(ids)!=len(units) or len({e["id"] for e in units})!=len(units) or not all(transformed) or sorted(transformed)!=r["countryPrefixNormalizedSet"] or set(transformed)!=set(ids) or set(ids)!=bys[sid] or not eligible or len(set(eligible))!=len(eligible) or not set(eligible)<=set(ids):raise ValueError("alias whole station count or normalized set changed")
    if r["connector"]!="combo-ccs-eu" or r["powerKw"]!=400 or not 0<=r["distanceM"]<=10:raise ValueError("alias profile")
    rate=pure_energy(r["tariff"]); out={}
    for m in r["memberProofs"]:
        k=m["pdc"]
        if len(byp[k])!=1 or norm(m["irveRawCode"])!=k:raise ValueError("alias target collision")
        row,g,raw=byp[k][0]
        if (row[0],row[1],row[2],row[5],row[3:5])!=(sid,r["irveName"],r["irveAddress"],r["irveOperator"],r["irveCoordinates"]):raise ValueError("alias site changed")
        if profile(g)!=(r["connector"],r["powerKw"]) or m["connector"]!=r["connector"] or m["powerKw"]!=r["powerKw"]:raise ValueError("alias group profile changed")
        if k in eligible:
            if m["status"]!="missing" or not m["irveActive"] or not active(row,k) or m["availabilityNotPublished"] is not True:raise ValueError("alias not eligible")
            out[k]=raw
    return rate,out
def verified_group(receipt,byp,bys):
    if receipt.get("scope")==ALIAS_SCOPE:return verified_group_alias(receipt,byp,bys)
    if receipt["scope"]!=SCOPE or receipt["schemaVersion"]!=1 or receipt["sourceArtifactId"]!=17670985073 or receipt["sourceRunId"]!=51341324432 or receipt["sourceGzipSha256"]!="b92e3ebf606623bd2d0655ba9354811fe856c92ce1edd81369c5502b449a084b":raise ValueError("source receipt")
    ids=[m["pdc"] for m in receipt["memberProofs"]]
    elig=receipt["eligibleMembers"];sid=receipt["stationId"]
    if len(ids)!=len(set(ids)) or len(ids)!=receipt["groupCount"] or set(ids)!=bys[sid] or not elig or len(set(elig))!=len(elig) or not set(elig)<=set(ids):raise ValueError("inventory count")
    if receipt["tariffId"]!=receipt["tariff"]["chargeTariffId"]:raise ValueError("tariff identity")
    rate=pure_energy(receipt["tariff"]); out={}
    for m in receipt["memberProofs"]:
        k=m["pdc"]
        if len(byp[k])!=1 or norm(m["sourceEvseId"])!=k:raise ValueError("PDC ambiguity")
        row,g,raw=byp[k][0]
        if (row[0],row[1],row[2],row[5],row[3:5])!=(m["irveStation"],m["irveName"],m["irveAddress"],m["irveOperator"],m["irveCoordinates"]):raise ValueError("site changed")
        if profile(g)!=(receipt["connector"],receipt["powerKw"]) or m["connector"]!=receipt["connector"] or m["powerKw"]!=receipt["powerKw"]:raise ValueError("connector group changed")
        if k in elig:
            if m["status"]!="missing" or m["confirmedNonActive"] or not m["irveActive"] or not active(row,k) or m["availabilityNotPublished"] is not True:raise ValueError("not eligible")
            out[k]=raw
    return rate,out
def tiles(root,files):
    idx=read(root,files,INDEX); data={}
    assert idx["country"]=="FR" and idx["schemaVersion"]==1 and idx["tileSizeDegrees"]==0.5
    for t in idx["tiles"]:
        name=t["file"]
        if not re.fullmatch(r"t_-?\d+_-?\d+\.json\.gz",name) or name in data or t["sha256"]!=files[PREFIX+name]:raise ValueError("tile binding")
        d=read(root,files,PREFIX+name)
        if d["country"]!="FR" or t["count"]!=len(d["emspOffers"]):raise ValueError("tile scope")
        data[name]=d
    return idx,data
def offer(receipt,key,raw,rate):
    value= {"id":f'electra-platform:{receipt["locationId"]}:{key}',"provider":"Electra","countries":["FR"],"currency":"EUR","priority":82,"evseIds":[raw],"pricing":price(rate),"metadata":{"verified":True,"verifiedScope":"exact_evse","identityMode":"exact_national_irve_evse","associationEvidence":None,"electraLocationId":receipt["locationId"],"nationalEvseId":raw,"cpo":receipt["cpo"],"operator":receipt.get("operator",receipt.get("sourceOperator")),"source":"Electra eMSP GraphQL","tariffAttributionEvidence":MARKER,"scopedReceiptSha256":sha(encode(receipt)),"tariffId":receipt["tariff"]["chargeTariffId"],"checkedAt":receipt["sourceGeneratedAt"],"sourceArtifactId":receipt["sourceArtifactId"],"sourceRunId":receipt["sourceRunId"],"sourceGzipSha256":receipt["sourceGzipSha256"],"sourceScope":"whole_station_single_grid","noAvailabilityInference":True}}
    if receipt.get("scope")==ALIAS_SCOPE:
        value["metadata"].update(identityMode="curated_irve_location",associationEvidence={"method":"verified_exact_whole_station_homogeneous","distanceMeters":receipt["distanceM"],"nameAddressExactNormalized":True,"physicalCorrespondenceInferred":False},tariffAttributionEvidence=ALIAS_MARKER,tariffId=receipt["tariff"]["chargeTariffId"],sourceScope="whole_station_group_no_physical_mapping",physicalCorrespondenceInferred=False)
    return value
def apply(root,outer,groups,*,retain=False,old_offers=None):
    f=outer["files"]; before=f.copy(); idx,td=tiles(root,f)
    byp,bys=national(read(root,f,STATIC))
    review=read(root,f,REVIEW); platform=review["platforms"]["electra"]
    if platform["manifestSha256"]!=f[INDEX]:raise ValueError("review binding changed")
    bykey=collections.defaultdict(list);byid=collections.defaultdict(list)
    for name,d in td.items():
        for o in d["emspOffers"]:
            byid[o["id"]].append((name,o))
            for k in o["evseIds"]:bykey[norm(k)].append((name,o))
    existing={g["locationId"]:g for g in idx.get("nativeHomogeneousScopeReceipts",[])}
    incumbent_rows=copy.deepcopy({name:d["emspOffers"] for name,d in td.items()}) if not retain else None
    new=0; changed=set(); held=[]; qualified=[]
    for r in groups:
        try:rate,eligible=verified_group(r,byp,bys)
        except (ValueError,KeyError,TypeError) as e:
            if not retain:raise
            held.append({"location":r.get("locationId"),"reason":str(e)});continue
        lat,lon=r["sourceCoordinates"];name=f"t_{math.floor(lat*2)}_{math.floor(lon*2)}.json.gz"
        if name not in td:
            if not retain: raise ValueError("existing tile required")
            held.append({"location":r["locationId"],"reason":"tile missing"});continue
        pending=[];replaces=[];conflict=False
        for key,raw in eligible.items():
            n=offer(r,key,raw,rate)
            if retain:
                old=old_offers.get(n["id"],[])
                if len(old)!=1 or old[0]!=n:conflict=True;break
            present=bykey[key]
            if present:
                if len(present)!=1 or present[0][0]!=name or present[0][1]["id"]!=n["id"] or present[0][1]["pricing"]!=n["pricing"]:conflict=True;break
                # A global refresh may recreate the same rate but erase its proof. Reattach only the exact prior row, never change the rate.
                if retain and present[0][1]!=n:replaces.append((present[0][1],n))
                continue
            if byid[n["id"]]:conflict=True;break
            pending.append(n)
        if conflict:
            if not retain:raise ValueError("current offer conflict")
            held.append({"location":r["locationId"],"reason":"conflicting existing price/identity"});continue
        if not pending and not replaces:continue
        for previous,n in replaces:
            j=td[name]["emspOffers"].index(previous); td[name]["emspOffers"][j]=n
        for n in pending:
            td[name]["emspOffers"].append(n);bykey[norm(n["evseIds"][0])].append((name,n));byid[n["id"]].append((name,n))
        new+=len(pending);changed.add(name);existing[r["locationId"]]=r
        qualified.append({"station":r["stationId"],"location":r["locationId"],"count":len(pending),"price":rate,"tile":name})
    if not changed:return {"added":0,"held":held,"groups":[],"paths":[]}
    if incumbent_rows is not None:
        assert all(td[name]["emspOffers"][:len(rows)]==rows for name,rows in incumbent_rows.items()),"existing rates altered"
    for t in idx["tiles"]:
        n=t["file"]
        if n in changed:
            b=write(root,f,PREFIX+n,td[n]);t.update(count=len(td[n]["emspOffers"]),bytes=len(b),sha256=sha(b))
    idx["nativeHomogeneousScopeReceipts"]=sorted(existing.values(),key=lambda g:g["locationId"])
    allrows=[o for d in td.values() for o in d["emspOffers"]]
    idx["stats"]["publishedOffers"]=len(allrows);idx["stats"]["publishedEvseIds"]=len({norm(k) for o in allrows for k in o["evseIds"] if norm(k)})
    idx["stats"]["publishedLocations"]=len({o["metadata"]["electraLocationId"] for o in allrows if o.get("metadata",{}).get("electraLocationId")})
    write(root,f,INDEX,idx)
    platform["manifestSha256"]=f[INDEX]
    if isinstance(platform.get("evaluatedOffers"),int):platform["evaluatedOffers"]+=new
    if isinstance(platform.get("transitions"),dict):platform["transitions"]["same_station"]=platform["transitions"].get("same_station",0)+new
    platform["nativeHomogeneousScopes"]={"added":new,"verifiedScope":"exact_evse","availabilityInferred":False}
    write(root,f,REVIEW,review)
    paths=sorted(k for k in f if f[k]!=before.get(k))
    assert set(paths)=={INDEX,REVIEW}|{PREFIX+n for n in changed} and set(f)==set(before)
    return {"added":new,"held":held,"groups":qualified,"paths":paths}
def preserve(target,source,old,manifest):
    f=old["files"]
    if INDEX not in f or INDEX not in manifest["files"]:return None
    idx=read(target,f,INDEX)
    groups=idx.get("nativeHomogeneousScopeReceipts",[])
    if not groups:return None
    _,td=tiles(target,f)
    prior=collections.defaultdict(list)
    for d in td.values():
        for o in d["emspOffers"]:prior[o["id"]].append(o)
    # Retain exact proved rows from last accepted data, rechecking live IRVE.
    return apply(source,manifest,groups,retain=True,old_offers=prior)
def main():
    a=argparse.ArgumentParser();a.add_argument("base",type=Path);a.add_argument("receipt",type=Path);a.add_argument("--out",type=Path,required=True);v=a.parse_args()
    base=v.base; outer=json.loads((base/DATA).read_bytes()); pointer=json.loads((base/POINTER).read_bytes())
    if sha((base/DATA).read_bytes())!=pointer["manifestSha256"]:raise ValueError("parent manifest")
    r=json.loads(v.receipt.read_bytes()); q=r["qualification"]
    if q!={"runId":51363538888,"artifactId":17675996567,"archiveSha256":"69b520f5f1f9d399a24147611d58a782ae0e7f29e4554ed785a4b53e1826bd78","auditCommit":"22a83d0a886a3b3994c69c7c6a0a9052af0912b4","sourceRunId":51341324432,"sourceArtifactId":17670985073,"sourcePartial":True}: raise ValueError("qualification receipt")
    if len(r["groups"])!=8 or r["eligible"]!=50 or sum(len(g["eligibleMembers"]) for g in r["groups"])!=r["eligible"]:raise ValueError("exact qualified admission size")
    report=apply(base,outer,r["groups"])
    if report["added"]>r["eligible"]:raise ValueError("scope widened")
    if report["paths"]:(base/DATA).write_bytes(encode(outer)+b"\n")
    v.out.write_bytes(encode(report)+b"\n")
    print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__":main()
