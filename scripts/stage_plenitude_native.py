"""Current Plenitude own-network direct tariffs, native official receipt only."""
import argparse,copy,csv,gzip,io,json,math,re,subprocess
from collections import Counter,defaultdict
from pathlib import Path
from stage_v9_collection import api,candidates,latest_candidates,download,verified_files,sha,utc
from stage_verified_uk_pcpr import encode,row,verified_file
from audit_france_emsp_assignments import norm
SOURCE="FR:plenitude_official"
RID="france-canonical-direct-offers"
PATH="runtime/data/v9/france-direct-offers.json"
NATIONAL="runtime/data/v9/france-static/all.json.gz"
STATIC_MANIFEST="runtime/data/v9/france-static/manifest.json"
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
DATA="data-manifest.json"
POINTER="current.json"
IDS=("plenitude-ac-up-to-22","plenitude-dc-under-75","plenitude-dc-over-75")
OPERATOR="PLENITUDE ON THE ROAD"
POLICY="plenitude_own_power_grid_v1"
def route_ok(reg):
    r=row(reg,RID)
    if r.get("countries")!=["FR"] or r.get("adapter")!="direct-offer-json" or r.get("active") is not True or r.get("path")!=PATH.removeprefix("runtime/"):
        raise ValueError("canonical direct route mismatch")
def positive(x):return type(x) in (int,float) and math.isfinite(x) and x>0
def read_grid(p):
    ev=p["sourceEvidence"]; classification=p["classification"]; direct=p["operatorDirect"]["payPerUseFranceOwnedNetwork"]; fee=p["fees"]["blockingFee"]
    if (p.get("schemaVersion")!="1.0.0" or p.get("dataset")!="plenitude-on-the-road-official-france" or
        p.get("operator")!="Plenitude On The Road" or p.get("country")!="FR" or p.get("publicationStatus")!="candidate_validated_source" or
        ev.get("officialOnly") is not True or not re.fullmatch(r"[a-f0-9]{64}",ev.get("relevantTariffFingerprintSha256","")) or
        {x["key"] for x in ev["sources"]}!={"pricing","network","travelPromo","bilateral"} or len(ev["sources"])!=4 or any(x.get("httpStatus")!=200 for x in ev["sources"]) or
        classification.get("consumerDirectTariffPublishedForFranceByPowerClass") is not True or classification.get("singleFlatAllPowerNationalTariff") is not False or
        classification.get("stationLevelLookupRequiredForThirdPartyRoaming") is not True or p["roaming"].get("operatorDirect") is not False or
        p["b2bInteroperability"].get("consumerTariff") is not False or p["network"].get("ownedAndManagedPointsSeparateFromOtherOperators") is not True or
        direct.get("billingUnit")!="kWh" or set(direct.get("paymentMethods",[]))!={"Plenitude On The Road app","RFID card"} or
        fee["quickAcUpTo22Kw"].get("appliesBetween")!="07:00-23:00" or fee["quickAcUpTo22Kw"].get("nightExemption")!="23:00-07:00" or
        fee["fastDcUpTo75Kw"].get("applies")!="24h" or fee["fastPlusUltraFastDcOver75Kw"].get("applies")!="24h" or
        not isinstance(fee.get("boundary75Kw"),str) or "overlap" not in fee["boundary75Kw"]):
        raise ValueError("official pricing scope or fee model changed")
    grace=fee["graceMinutesAfterEndOfCharge"]
    prices=[direct["quickAcUpTo22KwEurPerKwh"],direct["fastDcUpTo75KwEurPerKwh"],direct["fastPlusUltraFastDcFrom75KwEurPerKwh"]]
    rates=[fee["quickAcUpTo22Kw"]["eurPerMin"],fee["fastDcUpTo75Kw"]["eurPerMin"],fee["fastPlusUltraFastDcOver75Kw"]["eurPerMin"]]
    if type(grace) is not int or grace<0 or not all(positive(v) for v in prices+rates):raise ValueError("invalid numeric tariff fields")
    return {"graceMinutes":grace,"energy":prices,"postChargeRates":rates,"acExemptLocalWindows":[{"start":"23:00","end":"07:00"}]}
def old_rows(doc):
    by={}
    for o in doc["directOffers"]:
        if o.get("id") in IDS:
            if o["id"] in by or o.get("provider")!="Plenitude direct" or o.get("countries")!=["FR"] or o.get("currency")!="EUR":
                raise ValueError("invalid incumbent Plenitude scope")
            by[o["id"]]=o
    if not by:raise ValueError("missing incumbent Plenitude rules")
    return [by[i] for i in IDS if i in by]
def compile_grid(doc,grid,receipt,members):
    prior={x["id"]:x for x in old_rows(doc)};out=copy.deepcopy(doc)
    out["directOffers"]=[x for x in out["directOffers"] if x.get("id") not in IDS]
    for i,ident in enumerate(IDS):
        scope=("AC","DC_under75","DC_over75")[i];keys=members.get(scope,[])
        if not keys:continue
        target=copy.deepcopy(prior.get(ident,{}))
        target.update(id=ident,selectionId=ident,provider="Plenitude direct",currency="EUR",countries=["FR"],priority=95,
                      source="data-lab/plenitude_official_france.json",defaultSelected=False,
                      directOperatorOnly=True,networkAliases=[],operatorAliases=[OPERATOR],verifiedScope="physical_operator_power",
                      evseIds=sorted(keys),connectorKinds=["AC" if i==0 else "DC"])
        for k in ("operatorIds","networkIds","stationIds","minPowerKw","maxPowerKw"):target.pop(k,None)
        if i==0:target["maxPowerKw"]=22
        elif i==1:target["maxPowerKw"]=74.99
        else:target["minPowerKw"]=75.01
        post={"graceMinutes":grid["graceMinutes"],"eurPerMinute":grid["postChargeRates"][i]}
        if i==0:post["exemptLocalWindows"]=grid["acExemptLocalWindows"]
        target["pricing"]={"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","pricePerKwh":grid["energy"][i],"currency":"EUR"}],"postChargeFee":post}
        target["metadata"]={**target.get("metadata",{}),"timeZone":"Europe/Paris","nativeSourceReceipt":receipt,
            "verifiedScope":"physical_operator_power","paymentChannel":"app_or_RFID_direct","sourceFeeBasis":"post_charge_after_grace"}
        out["directOffers"].append(target)
    if [x for x in out["directOffers"] if x.get("id") not in IDS]!=[x for x in doc["directOffers"] if x.get("id") not in IDS] or out["subscriptionOffers"]!=doc["subscriptionOffers"]:
        raise ValueError("unrelated canonical offers changed")
    return out
def census(national,raw_csv,site_access):
    idx=defaultdict(list);raw=defaultdict(list)
    for d in csv.DictReader(io.TextIOWrapper(io.BytesIO(raw_csv),encoding="utf-8-sig")):
        if d["nom_operateur"].strip().upper()==OPERATOR:raw[norm(d["id_pdc_itinerance"])].append(d)
    for r in national:
        for g in r[8]:
            for code in g[6] or []:idx[norm(code)].append((r,g,code))
    sites=set();profiles=Counter();held=Counter();access=Counter();members=defaultdict(list)
    for k,matches in idx.items():
        own=[(r,g,code) for r,g,code in matches if r[5]==OPERATOR]
        if not own:continue
        if len(matches)!=1 or len(raw[k])!=1:held["ambiguous_identity"]+=1;continue
        r,g,code=own[0];d=raw[k][0];sites.add(r[0]);kind,power=g[2],g[3]
        if norm(d["id_station_itinerance"])!=norm(r[0]):held["raw_station_identity_mismatch"]+=1;continue
        try:raw_power=float(d["puissance_nominale"])
        except (ValueError,TypeError):held["invalid_raw_power"]+=1;continue
        if not positive(power) or not positive(raw_power) or abs(power-raw_power)>0.001:held["raw_compact_power_mismatch"]+=1;continue
        if site_access.get(r[0]) not in {"open","conditional"}:held["access_unresolved"]+=1;continue
        channel=None
        if kind=="AC" and "Type 2" in g[1] and d["prise_type_2"].lower()=="true" and power<=22:channel="AC"
        elif kind=="DC" and "CCS" in g[1] and d["prise_type_combo_ccs"].lower()=="true" and power<=74.99:channel="DC_under75"
        elif kind=="DC" and "CCS" in g[1] and d["prise_type_combo_ccs"].lower()=="true" and power>=75.01:channel="DC_over75"
        elif kind=="AC" and power>22:held["AC_outside_published_class"]+=1
        elif kind=="DC" and 74.99<power<75.01:held["DC_boundary75"]+=1
        else:held["incompatible_or_unconfirmed_connector"]+=1
        if channel:profiles[channel]+=1;members[channel].append(code);access[site_access[r[0]]]+=1
    return {"stations":len(sites),"qualified":dict(profiles),"held":dict(held),"accessConditions":dict(access)},members
def evaluate(base,engine,art,prior_selection=None,apply=False):
    pointer=json.loads((base/POINTER).read_bytes()); raw=(base/DATA).read_bytes();mf=json.loads(raw)
    if sha(raw)!=pointer["manifestSha256"] or mf["engine"]!=engine:raise ValueError("parent manifest or engine")
    route_ok(json.loads(verified_file(base,mf,REGISTRY)))
    renew=json.loads(verified_file(base,mf,RENEWALS)); rr=row(renew,RID)
    prior=rr.get("operatorReceipts",{}).get("plenitude",{})
    archive=download(art["id"]);manifest,payload=verified_files(archive,SOURCE,art)
    source=payload["data/operator_direct/plenitude_official_france.json"];p=json.loads(source);grid=read_grid(p)
    generation=p["generatedAt"]
    if utc(generation)>utc(manifest["created_at"]):raise ValueError("invalid retrieval timestamp")
    receipt={"source":SOURCE,"runId":art["workflow_run"]["id"],"artifactId":art["id"],"sourceCommit":art["workflow_run"]["head_sha"],
             "archiveSha256":sha(archive),"dataSha256":sha(source),"sourceRetrievedAt":generation,"publication":False,
             "sourceFingerprintSha256":p["sourceEvidence"]["relevantTariffFingerprintSha256"]}
    if prior_selection is not None and prior_selection.get("receipt")!=receipt:raise ValueError("source archive changed")
    national=verified_file(base,mf,NATIONAL);static=json.loads(verified_file(base,mf,STATIC_MANIFEST))
    if prior and ((receipt["artifactId"]==prior["artifactId"] and prior.get("nationalSha256")==sha(national)) or utc(generation)<utc(prior["sourceRetrievedAt"]) or receipt["runId"]<prior["runId"]):
        return {"source":SOURCE,"decision":"unchanged_or_older","receipt":receipt,"publication":False}
    # Reuse exact raw national receipt, not another supplier call.
    irve=row(renew,"france-national")["served"]; irve_art=next(candidates([api("/artifacts/"+str(int(irve["artifactId"])))],"FR:irve_national",lambda run:api("/runs/"+str(int(run)))))
    irve_zip=download(irve_art["id"]);_,irve_payload=verified_files(irve_zip,"FR:irve_national",irve_art)
    raw_csv=irve_payload["raw/france-irve/static.csv"]
    if sha(raw_csv)!=static["sourceSha256"] or sha(national)!=static["allSha256"] or sha(irve_zip)!=irve["archiveSha256"]:raise ValueError("raw national proof differs")
    scope,members=census(json.loads(gzip.decompress(national)),raw_csv,static["siteAccess"])
    old_raw=verified_file(base,mf,PATH);old=json.loads(old_raw);new=compile_grid(old,grid,receipt,members)
    if not sum(scope["qualified"].values()):raise ValueError("empty physical source scope")
    js=subprocess.run(["node","scripts/verify_plenitude_native.cjs"],input=json.dumps({"before":old_rows(old),"after":old_rows(new),"grid":grid}),text=True,capture_output=True,check=True)
    results=json.loads(js.stdout)
    source_proof={**receipt,"policy":POLICY,"grid":grid,"nationalSha256":sha(national),"scopeProof":scope,"rulesSha256":sha(encode(old_rows(new))),"runtimeProof":results}
    rr.setdefault("operatorReceipts",{})["plenitude"]=source_proof
    files={PATH:encode(new),RENEWALS:encode(renew)}
    mf["files"].update({p:sha(b) for p,b in files.items()})
    if apply:
        for p,b in files.items():(base/p).write_bytes(b)
        (base/DATA).write_bytes(encode(mf))
    return {"source":SOURCE,"decision":"accepted","receipt":receipt,"publication":False,"scopeProof":scope,"runtimeProof":results,"parentRevision":pointer["revision"],"changedPaths":sorted(files)}
def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("source",choices=(SOURCE,))
    parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":print(PATH+"\n"+NATIONAL+"\n"+STATIC_MANIFEST);return
    if a.mode=="select":
        art=next(latest_candidates(SOURCE),None)
        r=evaluate(a.base,a.engine,art) if art else {"source":SOURCE,"decision":"no_current_verified_archive","publication":False}
    else:
        selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
        if selected["source"]!=SOURCE or selected["decision"]!="accepted" or selected["publication"] is not False:raise ValueError("selection scope")
        art=next(candidates([api("/artifacts/"+str(int(p["artifactId"])))],SOURCE,lambda run:api("/runs/"+str(int(run)))))
        r=evaluate(a.base,a.engine,art,prior_selection=selected,apply=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":main()
