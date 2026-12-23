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
        reports[country]={"oldPriced":len(oldpriced),"newPriced":len(newpriced),"newStrictPrices":len(newpriced-oldpriced),"oldPricedAbsent":len(oldpriced-newpriced),"oldInventoryAbsent":len(set(before)-set(allkeys)),"newSourceConnectors":len(allkeys),"exactChangedPrices":changed,"runtime":json.loads(r.stdout),"retrievedAt":src["countryReports"][country]["completedAt"]}
    print(json.dumps({"parentRevision":p["revision"],"artifactId":art["id"],"runId":meta["id"],"archiveSHA":art["digest"],"fileSHA":sha(files[NATIVE]),"countries":reports,"publication":False},sort_keys=True))
if __name__=="__main__":main()
