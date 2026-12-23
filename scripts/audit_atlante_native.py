"""Read-only proof of current exact FR/IT Atlante source against serving adapters."""
import gzip,json,os,subprocess
from pathlib import Path
from collections import Counter
import math
from stage_v9_collection import latest_candidates,verified_files,download,api,sha,utc
SOURCE="FR:atlante_fr_it"
NATIVE="data/national/atlante_direct_fr_it.json.gz"
ROUTES={"FR":("atlante-direct-france","snapshot-inputs/FR/direct/atlante_direct_stations_france_latest.json.gz","ATL"),"IT":("italy-atlante-r8","snapshot-inputs/IT/direct/atlante_direct_stations_italy_latest.json.gz","ATE")}
def decomp(body):return json.loads(gzip.decompress(body))
def tariff(t):
    cs=t.get("priceComponents") or []
    if len(cs)!=1:return None
    c=cs[0]
    if c.get("priceDimension")!="ENERGY" or c.get("currency")!="EUR" or c.get("conditions") or c.get("surchargeName"):return None
    if any(isinstance(v,dict) and any(x not in (None,[],{},"") for x in v.values()) for v in (c.get("validity") or {}).values()):return None
    p=(c.get("price") or {}).get("incl_vat")
    return p if type(p) in (float,int) and math.isfinite(p) and p>0 else None
def profile(c):
    k=str(c.get("powerType") or c.get("kind") or "").upper()
    return {"AC":"AC","DC":"DC","HPC":"DC"}.get(k)
def keys(rows):
    out={}
    for l in rows:
        for c in l.get("connectors") or []:
            key=(c.get("evseId"),c.get("connectorId"))
            if not all(key) or key in out:raise ValueError("ambiguous exact key")
            out[key]=(l,c)
    return out
def eligible(c):
    prices=[tariff(t) for t in c.get("tariffs") or []]
    return bool(prices and prices[0] is not None and all(x==prices[0] for x in prices) and c.get("pricePerKwhEur")==prices[0] and profile(c))
def project(doc,country):
    rid,path,party=ROUTES[country]
    report=doc["countryReports"][country]
    rows=[l for l in doc["locations"] if l["countryCode"]==country]
    if report["country"]!=country or report["cpo"]!=country+party or report["errors"] or report["extractedStations"]!=len(rows) or report["inventoryStations"]!=len(rows):raise ValueError("country accounting")
    unique={l["id"] for l in rows}
    if len(unique)!=len(rows):raise ValueError("station identity")
    all_keys=keys(rows)
    if len(all_keys)!=report["connectorCount"]:raise ValueError("connector count")
    for l,c in all_keys.values():
        if l.get("partyId")!=party:raise ValueError("operator party identity")
        if l.get("operatorName") and "atlante" not in str(l["operatorName"]).lower():raise ValueError("operator identity")
        for t in c.get("tariffs") or []:
            if (t.get("identifiers") or {}).get("evseId")!=c["evseId"] or (t.get("identifiers") or {}).get("connectorId")!=c["connectorId"]:raise ValueError("tariff scope")
    priced=sum(c.get("pricePerKwhEur") is not None for l,c in all_keys.values())
    if priced!=report["pricedConnectors"]:raise ValueError("price count")
    # Only independently complete and simple exact tariffs are projected.
    projected=[{**l,"sourceOperatorName":l["operatorName"],"operatorName":"Atlante","connectors":[{**c,"kind":profile(c)} for c in l.get("connectors",[]) if eligible(c)]} for l in rows if l.get("operatorName") and "atlante" in l["operatorName"].lower()]
    projected=[l for l in projected if l["connectors"]]
    return {"metadata":report,"dataset":"atlante-direct-operated-stations-"+("france" if country=="FR" else "italy"),"locations":projected,"generatedAt":report["completedAt"]},all_keys
def national_proof(rows,source_rows,country):
    """Report exact current national codes and hold contradictions before use.
    Missing codes are not prices for some nearby station. They remain dormant.
    """
    import re
    def compact(v):return re.sub(r"[^A-Z0-9]","",str(v).upper())
    wanted={compact(k[0]) for k in keys(source_rows)}
    found={}
    for s in rows:
        if not isinstance(s,list) or len(s)<9:raise ValueError("unexpected national shape")
        for g in s[8]:
            aliases=[g[0]]
            if country=="FR":aliases+=list(g[6] or [])
            same_codes=set(compact(k) for k in aliases)&wanted
            if not same_codes:continue
            kind=str(g[2]).upper()
            power=float(g[3])
            if country=="FR" and kind=="AC" and power>1000 and 1<=power/1000<=43:
                power=round(power/10)/100
            for code in same_codes:
                found.setdefault(code,{})[(str(s[0]),str(g[0]))]={
                   "stationId":s[0],"name":s[1],"operator":str(s[5]),"latitude":s[3],"longitude":s[4],"kind":kind,"power":power}
    accepted={}
    rejected=set()
    reasons=Counter()
    sample=None
    for k,(l,c) in keys(source_rows).items():
        code=compact(k[0])
        hits=list(found.get(code,{}).values())
        if not hits:
            reasons["absent_current_national_code"]+=1;continue
        if len(hits)!=1:
            reasons["ambiguous_national_code"]+=1;rejected.add(k);continue
        h=hits[0]
        if "atlante" not in h["operator"].casefold():
            reasons["national_operator_mismatch"]+=1;rejected.add(k);continue
        profile_kind=profile(c)
        try:power=float(c.get("powerKw"))
        except (ValueError,TypeError):
            reasons["unknown_source_power"]+=1;rejected.add(k);continue
        if h["kind"]!=profile_kind or abs(h["power"]-power)>(15 if profile_kind=="DC" else 0.1):
            reasons["national_connector_profile_mismatch"]+=1;rejected.add(k);continue
        coords=l.get("coordinates")
        if isinstance(coords,dict) and coords.get("latitude") is not None and coords.get("longitude") is not None:
            try:
                lat,lon=float(coords["latitude"]),float(coords["longitude"])
                dlat=math.radians(h["latitude"]-lat);dlon=math.radians(h["longitude"]-lon)
                a=math.sin(dlat/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(h["latitude"]))*math.sin(dlon/2)**2
                if 2*6371000*math.asin(min(1,math.sqrt(a)))>150:
                    reasons["national_coordinate_contradiction"]+=1;rejected.add(k);continue
            except (TypeError,ValueError):
                reasons["unusable_coordinate"]+=1;rejected.add(k);continue
        accepted[k]={**h,"evse":k[0],"pricePerKwhEur":c["pricePerKwhEur"]}
        if sample is None:sample=accepted[k]
    return accepted,rejected,{"exactCurrentNationalProfiles":len(accepted),"contradictoryOrAmbiguous":len(rejected),"reasons":dict(reasons),"sample":sample}

def merge_projection(old,new,country,*,hold_keys=()):
    """Preserve all old observations, admit only exact compatible priced keys.
    No publication of missing or ambiguous connector matches.
    """
    import copy,re
    def compact(value):return re.sub(r"[^A-Z0-9]","",str(value).upper())
    def location_id(l):return l.get("id") or l.get("locationId")
    def power(c):
        try:return float(c.get("powerKw"))
        except (ValueError,TypeError):return None
    prior=keys(old["locations"]);fresh=keys(new["locations"])
    grouped={}
    old_by_evse={}
    for k,(l,c) in prior.items():
        old_by_evse.setdefault(compact(k[0]),[]).append(k)
    for k,(l,c) in fresh.items():
        grouped.setdefault((compact(k[0]),profile(c)),[]).append(k)
    mixed={key for key,ks in grouped.items() if len({(fresh[k][1]["pricePerKwhEur"],power(fresh[k][1])) for k in ks})>1}
    reasons=Counter()
    out=copy.deepcopy(old)
    lookup=keys(out["locations"])
    lids={location_id(l):l for l in out["locations"]}
    admitted={}
    italyActivated=set()
    def enable_italy(dst,source):
        if country!="IT":return True
        oldparty=dst.get("partyId")
        oldcountry=dst.get("countryCode")
        oldoperator=str(dst.get("operatorName") or "").strip().casefold()
        if oldcountry not in (None,"","IT") or oldparty not in (None,"","ATE") or (oldoperator and "atlante" not in oldoperator):
            return False
        if not (oldparty=="ATE" and oldcountry=="IT" and oldoperator=="atlante"):
            dst["priorUnrankedLocationScope"]={k:dst.get(k) for k in ("countryCode","partyId","operatorName")}
            dst["countryCode"]="IT";dst["partyId"]="ATE";dst["operatorName"]="Atlante"
            italyActivated.add(location_id(dst))
        return True
    changed=0
    for k,(l,c) in fresh.items():
        if k in hold_keys:
            reasons["national_identity_contradiction"]+=1;continue
        evse=compact(k[0])
        if not evse.startswith(country+ROUTES[country][2]) or power(c) is None or power(c)<=0 or (evse,profile(c)) in mixed:
            reasons["ambiguous_profile_or_identity"]+=1;continue
        if k in prior:
            pl,pc=prior[k]
            pc=pc.get("priorUnrankedObservation") or pc
            # Exact source key, physical station and declared profile must
            # remain consistent before changing an already priced connector.
            if location_id(pl)!=location_id(l) or profile(pc)!=profile(c) or power(pc)!=power(c):
                reasons["changed_physical_profile"]+=1;continue
            if len(old_by_evse[evse])>1:
                group=old_by_evse[evse]
                if not all(q in fresh and fresh[q][1]["pricePerKwhEur"]==c["pricePerKwhEur"] and profile(fresh[q][1])==profile(c) and power(fresh[q][1])==power(c) for q in group):
                    reasons["incomplete_shared_evse_grid"]+=1;continue
            target_location,dst=lookup[k]
            if not enable_italy(target_location,l):
                reasons["operator_incompatible"]+=1;continue
            changed+=dst.get("pricePerKwhEur")!=c["pricePerKwhEur"]
            dst.update(c)
            admitted[k]=c["pricePerKwhEur"]
        else:
            if old_by_evse.get(evse):
                reasons["possible_previous_evse_alias"]+=1;continue
            if len(grouped[(evse,profile(c))])!=1:
                reasons["ambiguous_new_evse"]+=1;continue
            lid=location_id(l)
            if lid is None:
                reasons["missing_location_id"]+=1;continue
            if lid not in lids:
                dst={**l,"connectors":[]}
                out["locations"].append(dst)
                lids[lid]=dst
            dst=lids[lid]
            if not enable_italy(dst,l):
                reasons["operator_incompatible"]+=1;continue
            dst["connectors"].append(copy.deepcopy(c))
            admitted[k]=c["pricePerKwhEur"]
    # Previously unsupported Italian location aliases become visible only
    # for the exact reobserved connectors; never activate held historical
    # tariffs by normalizing the parent operator label.
    for k,(l,c) in keys(out["locations"]).items():
        if country=="IT" and location_id(l) in italyActivated and k not in admitted:
            c["priorUnrankedObservation"]=dict(c)
            c["powerType"]="UNKNOWN";c["connectorType"]="UNKNOWN"
    # The historic French split source lacks the adapter's required dataset
    # discriminator. Activate only currently proved prices; the raw held
    # historical observations were never exposed by that adapter. Preserve
    # their original tariff objects and separately retain the former price.
    fr_legacy_unsupported=country=="FR" and old.get("dataset")!="atlante-direct-operated-stations-france" and not (
        (old.get("scope") or {}).get("requiredCpo")=="FRATL" and (old.get("scope") or {}).get("requiredPartyId")=="ATL")
    if fr_legacy_unsupported:
        out["dataset"]="atlante-direct-operated-stations-france"
        for k,(_,c) in keys(out["locations"]).items():
            if k not in admitted:
                c["priorUnrankedPricePerKwhEur"]=c.get("pricePerKwhEur")
                c["pricePerKwhEur"]=None
    # Preserve exact raw source observation independently; only merged
    # derived data file includes historic residuals; do not relabel old dates.
    if not set(prior)<=set(keys(out["locations"])):
        raise ValueError("merge dropped prior connector")
    return out,admitted,{"admitted":len(admitted),"newKeys":len(set(admitted)-set(prior)),"changedExisting":changed,
                        "heldStrictCandidates":len(fresh)-len(admitted),"heldReasons":dict(reasons),
                        "preservedPrevious":len(prior),"previousNotReobserved":len(set(prior)-set(admitted)),
                        "legacyFrenchAdapterHadNoDiscriminator":fr_legacy_unsupported,"italianLocationScopesActivated":len(italyActivated)}
def main():
    art=next(latest_candidates(SOURCE))
    meta=api("/runs/"+str(art["workflow_run"]["id"]))
    if meta["event"]!="schedule" or meta["run_attempt"]!=1:raise ValueError("not native first scheduled attempt")
    jobs=api("/runs/"+str(meta["id"])+"/jobs?per_page=100")["jobs"]
    if not any(j["name"]=="atlante-unified-renewal" and j["conclusion"]=="success" for j in jobs):raise ValueError("source job not verified")
    manifest,files=verified_files(download(art["id"]),SOURCE,art)
    if set(files)!={NATIVE}:raise ValueError("single country-paired artifact")
    src=decomp(files[NATIVE])
    if src.get("dataset")!="atlante-direct-fr-it" or src.get("countries")!=["FR","IT"] or src.get("currency")!="EUR" or src.get("channel")!="cpo_direct_myatlante_without_subscription" or set(src["countryReports"])!={"FR","IT"}:raise ValueError("unified scope")
    parent=Path(os.environ["PUBLIC_DATA"])
    mf=json.loads((parent/"data-manifest.json").read_bytes());p=json.loads((parent/"current.json").read_bytes())
    if sha((parent/"data-manifest.json").read_bytes())!=p["manifestSha256"]:raise ValueError("parent")
    reports={}
    for country,(rid,path,party) in ROUTES.items():
        oldbytes=(parent/path).read_bytes()
        if sha(oldbytes)!=mf["files"][path]:raise ValueError("incumbent hash")
        old=decomp(oldbytes);new,allkeys=project(src,country)
        before=keys(old["locations"]);after=keys(new["locations"])
        oldpriced={k for k,(_,c) in before.items() if isinstance(c.get("pricePerKwhEur"),(int,float)) and c["pricePerKwhEur"]>0}
        newpriced=set(after)
        witness={"country":country,"sourceId":rid,"data":new}
        r=subprocess.run(["node","scripts/verify_atlante_native.cjs"],input=json.dumps(witness),text=True,check=True,capture_output=True)
        changed=sum(before[k][1].get("pricePerKwhEur")!=after[k][1]["pricePerKwhEur"] for k in oldpriced&newpriced)
        merged,admitted,mergeproof=merge_projection(old,new,country)
        merge_witness={"country":country,"sourceId":rid,"before":old,"data":merged,"admitted":[[list(k),v] for k,v in admitted.items()]}
        rr=subprocess.run(["node","scripts/verify_atlante_native.cjs"],input=json.dumps(merge_witness),text=True,capture_output=True)
        if rr.returncode:
            print("merge runtime rejection",country,json.dumps(mergeproof),rr.stderr[:3000])
            raise ValueError("held/new runtime scope mismatch")
        mergeproof["runtime"]=json.loads(rr.stdout)
        reports[country]={"oldPriced":len(oldpriced),"newPriced":len(newpriced),"newStrictPrices":len(newpriced-oldpriced),"oldPricedAbsent":len(oldpriced-newpriced),"oldInventoryAbsent":len(set(before)-set(allkeys)),"newSourceConnectors":len(allkeys),"exactChangedPrices":changed,"mergeProof":mergeproof,"runtime":json.loads(r.stdout),"retrievedAt":src["countryReports"][country]["completedAt"]}
    print(json.dumps({"parentRevision":p["revision"],"artifactId":art["id"],"runId":meta["id"],"archiveSHA":art["digest"],"fileSHA":sha(files[NATIVE]),"countries":reports,"publication":False},sort_keys=True))
if __name__=="__main__":main()
