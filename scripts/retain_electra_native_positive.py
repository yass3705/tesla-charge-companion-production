"""Last-good preservation for already published scheduled homogeneous receipts.

Never create new authority from a historical proof. Only the exact prior
signed offer, not an archived raw candidate alone, can be carried forward.
The current national technical scope is checked anew; the original access
observation remains dated (not a fresh observation). A contradictory or
missing current identity is held; newer explicit offers are never overwritten.
"""
import collections, copy
from datetime import datetime
import stage_electra_scoped as core
import stage_electra_native_positive as native

KEY=native.KEY
DYNAMIC=native.DYNAMIC
MARK="nativeScheduledReviewReceipt"

def check(ok,why):
    if not ok: raise ValueError(why)

def history(idx):
    rows=idx.get(KEY,[])
    check(isinstance(rows,list),"native receipts shape")
    out={}
    for p in rows:
        digest=p["proofSha256"]
        check(digest not in out,"native receipts duplicate")
        payload={k:v for k,v in p.items() if k!="proofSha256" and not (p["kind"] in {"addition","repricing"} and k=="offerCanonicalSha256")}
        check(core.sha(core.encode(payload))==digest,"native receipt digest")
        out[digest]=p
    return out

def indices(tiles):
    bykey=collections.defaultdict(list); byid=collections.defaultdict(list)
    for name,t in tiles.items():
        for o in t["emspOffers"]:
            byid[o["id"]].append((name,o))
            for k in o["evseIds"]: bykey[core.norm(k)].append((name,o))
    return bykey,byid

def timestamp(o):
    value=o.get("metadata",{}).get("checkedAt")
    try:
        t=datetime.fromisoformat(value.replace("Z","+00:00"));return t if t.tzinfo else None
    except (ValueError,TypeError,AttributeError):return None

def review_map(rows):
    out=collections.defaultdict(list)
    for r in rows: out[r["offerId"]].append(r)
    return out

def retain(target,source,old,manifest):
    of=old["files"]; f=manifest["files"]
    if core.INDEX not in of or core.INDEX not in f:return None
    oi=core.read(target,of,core.INDEX)
    if not oi.get(KEY) and not oi.get(MARK):return None
    prior=history(oi)
    if old["engine"]!=manifest["engine"]:return {"held":"engine changed","paths":[]}
    _,ots=core.tiles(target,of); idx,ts=core.tiles(source,f)
    new=history(idx)
    for digest,p in new.items():
        check(prior.get(digest)==p,"unrecognized current historical proof")
    # Keep immutable receipt history even if an individual row is no longer
    # eligible. A subsequent rebuild cannot resurrect a row absent or held in
    # its immediate previously served parent.
    byold,oldids=indices(ots);bykey,byid=indices(ts)
    oldreview=core.read(target,of,core.REVIEW)["platforms"]["electra"]
    review=core.read(source,f,core.REVIEW); plat=review["platforms"]["electra"]
    check(oldreview["manifestSha256"]==of[core.INDEX] and plat["manifestSha256"]==f[core.INDEX],"review binding")
    oldholds=review_map(oldreview["review"]);holds=review_map(plat["review"])
    byp,bys=core.national(core.read(source,f,core.STATIC))
    d=core.read(source,f,DYNAMIC)
    positive={core.norm(k) for k in d["enServicePdcIds"]}
    excluded={core.norm(x["id_pdc_itinerance"]) for x in d["records"]}
    check(not positive&excluded,"status contradiction")
    before=f.copy(); changed=set(); released=set(); added=[]; restored=[]; blocked=[]
    for p in sorted(prior.values(),key=lambda x:(x["kind"]=="held_release",x["proofSha256"])):
        try:
            c=p["candidate"];m=c["member"];k=m["pdc"];sid=c["stationId"]
            check(p["schemaVersion"]==1 and p["kind"] in {"addition","held_release","repricing"},"proof type")
            proof=p["sourceReceipt"]
            check(proof["mode"]=="review_only" and proof["publication"] is False,"source proof mode")
            check(m["noPhysicalInference"] is True and m["nationalActive"] is True and m["access"]["conditionAcces"]=="Accès libre","prior eligibility")
            check(k==core.norm(m["sourceEvseId"])==core.norm(m["irveRawCode"]),"prior identity")
            # Full group must remain unique and unchanged even if other groups
            # or unrelated rows in the national extract were updated.
            keys=c["groupMembers"]
            check(len(keys)==c["groupCount"]==len(set(keys)) and set(keys)==bys[sid] and k in keys,"current membership")
            for x in keys:
                check(len(byp[x])==1,"current identity collision")
                row,g,raw=byp[x][0]
                check(row[:8]==c["nationalStationFields"] and core.profile(g)==(c["connector"],c["powerKw"]) and core.norm(raw)==x,"current identity/profile")
                check(row[0]==sid,"current station")
            check(k in positive and k not in excluded,"current active status")
            check(byp[k][0][2]==m["irveRawCode"],"current raw identifier")
            rate=core.pure_energy(c["tariff"]); oid=f'electra-platform:{c["sourceLocationId"]}:{k}' if p["kind"]=="addition" else m["offerId"]
            # Exact last-good live row; historical receipt alone is not enough.
            check(len(byold[k])==1 and len(oldids[oid])==1,"previous offer absent/ambiguous")
            name,o=byold[k][0]
            check(name==p["tile"] and o["id"]==oid and not oldholds[oid],"previous offer not admitted")
            check(o["metadata"]["electraLocationId"]==c["sourceLocationId"] and o["pricing"]==core.price(rate) and core.sha(core.encode(o))==p["offerCanonicalSha256"],"previous offer changed")
            if p["kind"] in {"addition","repricing"}:
                check(o["metadata"].get("scopedReceiptSha256")==p["proofSha256"] and o["metadata"].get("noAvailabilityInference") is True,"addition binding")
                if bykey[k]:
                    check(len(bykey[k])==1 and bykey[k][0][0]==name and bykey[k][0][1]["id"]==oid,"current offer conflict")
                    cur=bykey[k][0][1]
                    if p["kind"]=="repricing" and core.sha(core.encode(cur))==m["offerCanonicalSha256"] and not holds[oid]:
                        j=ts[name]["emspOffers"].index(cur);new_o=copy.deepcopy(o)
                        ts[name]["emspOffers"][j]=new_o;bykey[k]=[(name,new_o)];byid[oid]=[(name,new_o)];changed.add(name);restored.append(oid);continue
                    check(cur["pricing"]==o["pricing"],"current offer conflict")
                    if cur==o:continue
                    check(cur.get("provider")==o.get("provider") and cur.get("evseIds")==o.get("evseIds") and cur.get("metadata",{}).get("electraLocationId")==c["sourceLocationId"],"current identity conflict")
                    # An older compiler may regenerate the exact same price
                    # from legacy inputs, dropping its native proof. Preserve
                    # the newer already-served row only when both dates are known
                    # and the regenerated row is strictly older. Never override
                    # an equally recent or newer native source or an explicit hold.
                    a,b=timestamp(cur),timestamp(o)
                    if a is not None and b is not None and a<b and not holds[oid] and not cur.get("metadata",{}).get("scopedReceiptSha256"):
                        j=ts[name]["emspOffers"].index(cur);new_o=copy.deepcopy(o)
                        ts[name]["emspOffers"][j]=new_o;bykey[k]=[(name,new_o)];byid[oid]=[(name,new_o)];changed.add(name);restored.append(oid)
                    continue
                check(not byid[oid] and name in ts and not holds[oid],"current tile/hold conflict")
                new_o=copy.deepcopy(o);ts[name]["emspOffers"].append(new_o);bykey[k].append((name,new_o));byid[oid].append((name,new_o));changed.add(name);added.append(oid)
            else:
                check(len(bykey[k])==1 and len(byid[oid])==1,"current held offer absent/ambiguous")
                t,cur=bykey[k][0]
                check(t==name and cur==o,"current held offer changed")
                if not holds[oid]:continue
                check(holds[oid]==[m["review"]],"different current hold")
                released.add(oid)
        except (ValueError,KeyError,TypeError) as e:
            blocked.append({"proofSha256":p["proofSha256"],"reason":str(e)})
    mark=oi.get(MARK);current_mark=idx.get(MARK)
    retain_mark=bool(mark and (not current_mark or mark["sourceRunId"]>current_mark["sourceRunId"]))
    if current_mark and mark and current_mark["sourceRunId"]==mark["sourceRunId"]:
        check(current_mark==mark,"conflicting native review marker")
    if prior==new and not changed and not released and not retain_mark:return {"added":0,"released":0,"held":blocked,"paths":[]}
    if released:
        rows=plat["review"];plat["review"]=[r for r in rows if r["offerId"] not in released]
        check(len(rows)-len(plat["review"])==len(released),"review removal count")
    for t in idx["tiles"]:
        name=t["file"]
        if name in changed:
            b=core.write(source,f,core.PREFIX+name,ts[name]);t.update(count=len(ts[name]["emspOffers"]),bytes=len(b),sha256=core.sha(b))
    idx[KEY]=sorted(prior.values(),key=lambda p:p["proofSha256"])
    if retain_mark:idx[MARK]=mark
    allrows=[o for t in ts.values() for o in t["emspOffers"]]
    idx["stats"].update(publishedOffers=len(allrows),publishedEvseIds=len({core.norm(k) for o in allrows for k in o["evseIds"] if core.norm(k)}),
                        publishedLocations=len({o["metadata"]["electraLocationId"] for o in allrows if o.get("metadata",{}).get("electraLocationId")}))
    core.write(source,f,core.INDEX,idx);plat["manifestSha256"]=f[core.INDEX]
    if isinstance(plat.get("evaluatedOffers"),int):plat["evaluatedOffers"]+=len(added)
    if isinstance(plat.get("transitions"),dict):plat["transitions"]["same_station"]=plat["transitions"].get("same_station",0)+len(added)
    plat["nativeScheduledRetention"]={"added":len(added),"released":len(released),"restoredProof":len(restored),"retainedHistoricalReceipts":len(prior),"availabilityInferred":False}
    core.write(source,f,core.REVIEW,review)
    paths=sorted(k for k in f if f[k]!=before[k])
    check(set(f)==set(before) and set(paths)<={core.INDEX,core.REVIEW}|{core.PREFIX+x for x in changed},"unrelated path change")
    return {"added":len(added),"released":len(released),"restoredProof":len(restored),"held":blocked,"paths":paths}
