"""Scoped positive and exact reprice Electra native compiler. No network or publication here.

The caller must validate official GitHub run/job/artifact lineage, the review
archive and canonical source/national archives, and bind the actual signed
parent. Recompute the review from those raw archives before using this stage.
"""
import collections,copy,math
import stage_electra_scoped as core
import native_electra_homogeneous_review as n

KEY="nativeScheduledHomogeneousReceipts"
DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"

def require(ok,why):
    if not ok: raise ValueError(why)

def member_key(c):
    return (c["sourceLocationId"],c["member"]["pdc"])

def candidate_map(report):
    require(report["schemaVersion"]==1 and report["mode"]=="review_only" and report["publication"] is False,"review mode")
    items=report["candidates"]; mapping={member_key(c):c for c in items}
    require(len(mapping)==len(items),"duplicate candidates")
    return mapping

def stage(base,outer,doc,access,original,receipt,recomputed):
    """Admit only identical previously reviewed candidates still exact now.
    Only reprice a newer exact single pure-energy grid; never delete existing offers or infer availability."""
    require(receipt["mode"]=="review_only" and receipt["publication"] is False,"receipt mode")
    require(original["coverage"] in {"full_candidate","partial_exact_scope_only"},"unsupported coverage")
    require(original["sourceArchiveSha"]==receipt["sourceArchiveSha256"] and
            original["manifestSha"]==receipt["publicManifestSha256"] and
            original["nationalArchiveSha"]==receipt["nationalArchiveSha256"],"receipt binding")
    require(original["sourceGeneratedAt"]==doc["generatedAt"],"source timestamp")
    require(len(original["candidates"])==receipt["candidateCount"] and core.sha(core.encode(original)+b"\n")==receipt["reviewSha256"],"review bytes/count")
    source_ids={s["id"]:s for s in doc["locations"]}
    require(len(source_ids)==len(doc["locations"]),"duplicate source location")
    previous=candidate_map(original)
    # No trust in a caller-supplied recomputation: rerun on actual parent.
    latest=n.audit(base,doc,access,outer)
    require(latest==recomputed,"current census mismatch")
    current=candidate_map(latest)
    f=outer["files"]; before=f.copy(); idx,tiles=core.tiles(base,f)
    rev=core.read(base,f,core.REVIEW); plat=rev["platforms"]["electra"]
    require(plat["manifestSha256"]==f[core.INDEX],"review not bound")
    old_rows={name:copy.deepcopy(t["emspOffers"]) for name,t in tiles.items()}
    old_other={k:copy.deepcopy(v) for k,v in idx.items() if k not in {"tiles","stats",KEY}}
    by_key=collections.defaultdict(list); by_id=collections.defaultdict(list); holds=collections.defaultdict(list)
    for name,t in tiles.items():
        for o in t["emspOffers"]:
            by_id[o["id"]].append((name,o))
            for k in o["evseIds"]: by_key[core.norm(k)].append((name,o))
    for h in plat["review"]:holds[h["offerId"]].append(h)
    prior=idx.get(KEY,[])
    require(isinstance(prior,list),"native receipts shape")
    all_history={x["proofSha256"]:x for x in prior}
    require(len(all_history)==len(prior),"native receipt duplicate")
    added=[]; released=[]; repriced=[]; withheld=[]; changed=set(); removed=set(); replacements={}
    # Changes are planned in memory and committed only after all guards.
    for key,c in current.items():
        if previous.get(key)!=c:
            withheld.append({"key":key,"reason":"current candidate differs from prior exact review"}); continue
        loc,k=key; m=c["member"]; s=source_ids[loc]
        rate=core.pure_energy(c["tariff"]); require(m["nationalActive"] and m["noPhysicalInference"] and m["access"]["conditionAcces"]=="Accès libre","eligibility")
        geo=s["coordinates"]; name=f"t_{math.floor(geo['latitude']*2)}_{math.floor(geo['longitude']*2)}.json.gz"
        if m["status"]=="missing":
            if name not in tiles or by_key[k]:
                withheld.append({"key":key,"reason":"missing tile or incumbent"});continue
            base_receipt={"locationId":loc,"sourceGeneratedAt":doc["generatedAt"],"sourceArtifactId":receipt["sourceArtifactId"],"sourceRunId":receipt["sourceRunId"],"sourceGzipSha256":original["sourceGzipSha"],"cpo":(s.get("cpo") or {}).get("name"),"operator":(s.get("operator") or {}).get("name"),"tariff":c["tariff"]}
            offer=core.offer(base_receipt,k,m["irveRawCode"],rate)
            if by_id[offer["id"]]:
                withheld.append({"key":key,"reason":"offer ID conflict"});continue
            proof={"schemaVersion":1,"kind":"addition","candidate":c,"sourceReceipt":receipt,"sourceGzipSha256":original["sourceGzipSha"],"sourceGeneratedAt":doc["generatedAt"],"tile":name}
            digest=core.sha(core.encode(proof));offer["metadata"].update(scopedReceiptSha256=digest,physicalCorrespondenceInferred=False)
            proof["offerCanonicalSha256"]=core.sha(core.encode(offer)); proof["proofSha256"]=digest
            require(digest not in all_history,"competing addition proof")
            all_history[digest]=proof; tiles[name]["emspOffers"].append(offer)
            by_key[k].append((name,offer));by_id[offer["id"]].append((name,offer))
            added.append({"pdc":k,"offerId":offer["id"],"price":rate,"tile":name,"station":c["stationId"],"location":loc,"latitude":c["nationalStationFields"][3],"longitude":c["nationalStationFields"][4]});changed.add(name)
        elif m["status"]=="repricing":
            oid=m["offerId"]
            if len(by_key[k])!=1 or len(by_id[oid])!=1 or holds[oid]:
                withheld.append({"key":key,"reason":"repricing incumbent not unique or held"});continue
            name,o=by_key[k][0]
            if name!=m["tile"] or o["id"]!=oid or core.sha(core.encode(o))!=m["offerCanonicalSha256"] or not n.eligible_reprice(o,loc,k,rate,doc["generatedAt"],{k for k,v in holds.items() if v}):
                withheld.append({"key":key,"reason":"repricing incumbent changed"});continue
            proof={"schemaVersion":1,"kind":"repricing","candidate":c,"sourceReceipt":receipt,"sourceGzipSha256":original["sourceGzipSha"],"sourceGeneratedAt":doc["generatedAt"],"tile":name}
            digest=core.sha(core.encode(proof))
            require(digest not in all_history,"competing repricing proof")
            new=copy.deepcopy(o)
            new["pricing"]=core.price(rate)
            new["metadata"].update(checkedAt=doc["generatedAt"],sourceArtifactId=receipt["sourceArtifactId"],sourceRunId=receipt["sourceRunId"],sourceGzipSha256=original["sourceGzipSha"],tariffId=c["tariff"]["chargeTariffId"],tariffAttributionEvidence=core.MARKER,sourceScope="whole_station_single_grid",scopedReceiptSha256=digest,physicalCorrespondenceInferred=False,noAvailabilityInference=True)
            j=tiles[name]["emspOffers"].index(o);tiles[name]["emspOffers"][j]=new;replacements[name,j]=new
            by_key[k]=[(name,new)];by_id[oid]=[(name,new)]
            proof["offerCanonicalSha256"]=core.sha(core.encode(new));proof["proofSha256"]=digest;all_history[digest]=proof
            repriced.append({"pdc":k,"offerId":oid,"previousPrice":m["previousPrice"],"price":rate,"tile":name,"station":c["stationId"],"location":loc,"latitude":c["nationalStationFields"][3],"longitude":c["nationalStationFields"][4]});changed.add(name)
        elif m["status"]=="held":
            oid=m["offerId"]
            h=m["review"]; expected_station=[c["stationId"]]
            allowed=(h.get("currentStationIds")==expected_station and
                     [core.norm(x) for x in h.get("evseIds",[])]==[k] and
                     ((h.get("reason")=="connector_or_operator_changed" and h.get("previousStationIds")==expected_station) or
                      (h.get("reason")=="new_unique" and h.get("previousStationIds")==[])))
            if not allowed:
                withheld.append({"key":key,"reason":"unreviewed or conflicting hold semantics"});continue
            if len(by_key[k])!=1 or len(by_id[oid])!=1 or holds[oid]!=[m["review"]]:
                withheld.append({"key":key,"reason":"current review changed"});continue
            name,o=by_key[k][0]
            if name!=m["tile"] or o["id"]!=oid or core.sha(core.encode(o))!=m["offerCanonicalSha256"]:
                withheld.append({"key":key,"reason":"current offer changed"});continue
            proof={"schemaVersion":1,"kind":"held_release","candidate":c,"sourceReceipt":receipt,"sourceGzipSha256":original["sourceGzipSha"],"sourceGeneratedAt":doc["generatedAt"],"tile":name,"offerCanonicalSha256":m["offerCanonicalSha256"]}
            digest=core.sha(core.encode(proof));proof["proofSha256"]=digest
            require(digest not in all_history,"competing held proof")
            all_history[digest]=proof;removed.add(oid); released.append({"pdc":k,"offerId":oid,"price":rate,"tile":name,"station":c["stationId"],"location":loc,"latitude":c["nationalStationFields"][3],"longitude":c["nationalStationFields"][4]})
        else: raise ValueError("unexpected review status")
    if not (added or released or repriced):return {"added":[],"released":[],"repriced":[],"withheld":withheld,"paths":[]}
    require(all(t["emspOffers"][:len(old_rows[name])]==[replacements.get((name,j),o) for j,o in enumerate(old_rows[name])] for name,t in tiles.items()),"unrelated incumbent changed")
    old_reviews=plat["review"];plat["review"]=[x for x in old_reviews if x["offerId"] not in removed]
    require(len(old_reviews)-len(plat["review"])==len(removed),"held review count")
    for t in idx["tiles"]:
        name=t["file"]
        if name in changed:
            b=core.write(base,f,core.PREFIX+name,tiles[name]);t.update(count=len(tiles[name]["emspOffers"]),bytes=len(b),sha256=core.sha(b))
    idx[KEY]=sorted(all_history.values(),key=lambda x:x["proofSha256"])
    require(all(idx[k]==v for k,v in old_other.items()),"prior independent receipt changed")
    all_rows=[o for t in tiles.values() for o in t["emspOffers"]]
    idx["stats"].update(publishedOffers=len(all_rows),publishedEvseIds=len({core.norm(k) for o in all_rows for k in o["evseIds"] if core.norm(k)}),
                        publishedLocations=len({o["metadata"]["electraLocationId"] for o in all_rows if o.get("metadata",{}).get("electraLocationId")}))
    core.write(base,f,core.INDEX,idx);plat["manifestSha256"]=f[core.INDEX]
    if isinstance(plat.get("evaluatedOffers"),int):plat["evaluatedOffers"]+=len(added)
    if isinstance(plat.get("transitions"),dict):plat["transitions"]["same_station"]=plat["transitions"].get("same_station",0)+len(added)
    plat["nativeScheduledHomogeneous"]={"added":len(added),"released":len(released),"repriced":len(repriced),"sourceRunId":receipt["sourceRunId"],"availabilityInferred":False}
    core.write(base,f,core.REVIEW,rev)
    paths=sorted(k for k in f if f[k]!=before[k])
    require(set(f)==set(before) and set(paths)=={core.INDEX,core.REVIEW}|{core.PREFIX+x for x in changed},"unrelated path change")
    return {"added":added,"released":released,"repriced":repriced,"withheld":withheld,"paths":paths}
