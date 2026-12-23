"""Admit only public verified Lidl Plus app prices, never standard/QR prices."""
import argparse,io,json,re,zipfile,subprocess
from datetime import datetime
from pathlib import Path
from stage_v9_collection import api,download,latest_candidates,candidates,verified_files,sha,utc
from stage_verified_uk_pcpr import encode,row,verified_file
DATA="runtime/data/v9/france-direct-offers.json"
REGISTRY="runtime/data/v9/source-registry.json"
RENEWALS="snapshot-inputs/source-renewals.json"
RID="france-canonical-direct-offers"
COMPONENT="lidl-plus-fr"
SOURCE="FR:lidl_plus_scoped"
CORE="FR:fixed_tariff_core"
URL="https://www.lidl.fr/c/e-mobilite-faq/s10037617"
PATH=".github/workflows/lidl-plus-reviewed-correction-20261223.yml"
RUN=51354975648
ARTIFACT=17672476596
ARCHIVE_SHA="368ab53e2959ef204e9fc794164e7e883f45886baabf0af29bede517d6f81690"
HEAD="750af28f2f04389c1eaf29f8d8a027cf7a3b3320"
PARENT={"runId":51352128081,"jobId":158650221347,"artifactId":17670633257,"artifactSetSha256":"73a012f113a66e0b35f382ae4f7da6b32ea340d1dad53e80a7be28ae252205b1","mode":"last_good"}
RULES="data/operator_direct/lidl_tariff_rules_france.json"
OFFICIAL="data/operator_direct/lidl_official_france.json"
REPORT="reports/fixed-tariff-refresh-france-core-latest.json"

def evidence_rates(e):
    if e.get("parser")!="lidl-plus-visible-promotion-v2" or e.get("promotion")!="prolongement exceptionnel du prix":
        raise ValueError("unapproved channel evidence")
    scope=e.get("scopeText")
    if not isinstance(scope,str) or not 0<len(scope)<=1200 or sha(scope.encode())!=e.get("scopeSha256"):
        raise ValueError("scoped evidence mismatch")
    rates={}
    for mode in ("AC","DC"):
        pattern=rf"Sur une borne de type {mode}\s*:\s*([0-9]+[,.][0-9]+)\s*€\s*par\s*kW/?h\s*\(prolongement exceptionnel du prix\)"
        values=re.findall(pattern,scope,re.I)
        if len(values)!=1:raise ValueError("ambiguous app rate")
        rates[mode]=float(values[0].replace(",","."))
        if not .01<=rates[mode]<=5:raise ValueError("price bound")
    if rates!=e.get("rates"):raise ValueError("structured app prices differ from scoped evidence")
    return rates

def proof_from_dedicated(meta,raw):
    if (meta.get("id")!=ARTIFACT or meta.get("name")!="tcc-v9-lidl-plus-scoped-proof" or
        meta.get("expired") is not False or meta.get("digest")!="sha256:"+ARCHIVE_SHA or
        sha(raw)!=ARCHIVE_SHA or len(raw)!=meta.get("size_in_bytes")):raise ValueError("exact dedicated artifact identity")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if z.namelist()!=["receipt.json"] or z.getinfo("receipt.json").file_size>20000 or z.testzip() is not None:raise ValueError("scoped archive layout")
        proof=json.loads(z.read("receipt.json"))
    if (proof.get("schemaVersion")!=1 or proof.get("source")!=SOURCE or proof.get("status")!="verified_public_scoped_promotion" or
        proof.get("runId")!=RUN or proof.get("runHead")!=HEAD or proof.get("providerCalls")!=1 or proof.get("sourceUrl")!=URL or
        proof.get("currency")!="EUR" or proof.get("unit")!="kWh" or proof.get("channel")!="Lidl Plus app" or
        proof.get("promotionActive") is not True or proof.get("endDate") is not None or proof.get("priorCore")!=PARENT or
        proof.get("standardRatesRefreshed") is not False or proof.get("publication") is not False):
        raise ValueError("dedicated scope proof differs")
    rates=evidence_rates(proof["evidence"])
    if rates!=proof.get("rates"):raise ValueError("dedicated rate mismatch")
    return {"source":SOURCE,"sourceRetrievedAt":proof["observedAt"],"runId":RUN,"artifactId":ARTIFACT,"sourceCommit":HEAD,
            "archiveSha256":ARCHIVE_SHA,"rates":rates,"evidence":proof["evidence"],"priceChannel":proof["channel"],"priorCore":PARENT}

def native_dedicated():
    meta=api("/runs/"+str(RUN))
    if (meta.get("id")!=RUN or meta.get("head_branch")!="main" or meta.get("head_sha")!=HEAD or
       meta.get("event")!="workflow_dispatch" or meta.get("workflow_id")!=465548157 or meta.get("path")!=PATH or
       meta.get("run_attempt")!=1 or meta.get("status")!="completed" or meta.get("conclusion")!="success"):
        raise ValueError("dedicated native run identity")
    jobs=api("/runs/"+str(RUN)+"/jobs?per_page=100")["jobs"]
    if sum(j["id"]==158660041289 and j["name"]=="collect-lidl-plus" and j["conclusion"]=="success" for j in jobs)!=1:
        raise ValueError("dedicated job not verified")
    a=api("/artifacts/"+str(ARTIFACT))
    ref=a["workflow_run"]
    if ref["id"]!=RUN or ref["head_sha"]!=HEAD or ref["head_branch"]!="main" or ref["repository_id"]!=ref["head_repository_id"] or ref["repository_id"]!=meta["repository"]["id"]:
        raise ValueError("dedicated artifact origin")
    return proof_from_dedicated(a,download(ARTIFACT))

def core_receipt(art):
    m=api("/runs/"+str(art["workflow_run"]["id"]))
    if m["event"]!="schedule" or m["run_attempt"]!=1:raise ValueError("core not first native schedule")
    jobs=api("/runs/"+str(m["id"])+"/jobs?per_page=100")["jobs"]
    if sum(j["name"].startswith("fixed-core-renewal") and "FR" in j["name"] and j["conclusion"]=="success" for j in jobs)!=1:
        raise ValueError("FR core job not verified")
    manifest,files=verified_files(download(art["id"]),CORE,art)
    r=json.loads(files[REPORT])
    lidl=[x for x in r["results"] if x.get("operator")=="Lidl France"]
    if len(lidl)!=2 or set(x.get("path") for x in lidl)!={RULES,OFFICIAL} or any(x.get("status") not in {"changed","unchanged"} for x in lidl):
        raise ValueError("core channel report scope")
    evidence=lidl[0].get("plusEvidence")
    if not evidence or lidl[1].get("plusEvidence")!=evidence:raise ValueError("core predates corrected parser")
    rates=evidence_rates(evidence)
    for x in lidl:
        if x.get("values",{}).get("lidlPlus")!={**rates,"active":True}:raise ValueError("core observed rates differ")
    for x in (json.loads(files[RULES])["lidlPlusActiveOffer"],json.loads(files[OFFICIAL])["operatorDirect"]["lidlPlusActiveOffer"]):
        if x.get("active") is not True or x.get("promotional") is not True or x.get("source")!=URL or x.get("endDate") is not None or {k:x[k]["eurPerKwh"] for k in rates}!=rates:
            raise ValueError("core files and app scope differ")
    return {"source":CORE,"sourceRetrievedAt":r["generatedAt"],"runId":m["id"],"artifactId":art["id"],"sourceCommit":m["head_sha"],
        "archiveSha256":art["digest"].removeprefix("sha256:"),"rates":rates,"evidence":evidence,"priceChannel":"Lidl Plus app",
        "sourceFiles":{p:sha(files[p]) for p in (RULES,OFFICIAL,REPORT)}}

def route_ok(registry):
    target=row(registry,RID)
    if target.get("countries")!=["FR"] or target.get("active") is not True or target.get("adapter")!="direct-offer-json" or target.get("path")!="data/v9/france-direct-offers.json":
        raise ValueError("French canonical runtime route changed")

def exact_rules(doc):
    if doc.get("country")!="FR":raise ValueError("France required")
    result={}
    for mode in ("AC","DC"):
        key="lidl-plus-"+mode.lower()
        matches=[o for o in doc["directOffers"] if o.get("id")==key]
        if len(matches)!=1:raise ValueError("exclusive existing Plus offer missing")
        o=matches[0]
        if (o.get("selectionId")!=key or o.get("provider")!="Lidl Plus" or o.get("countries")!=["FR"] or o.get("connectorKinds")!=[mode] or
            o.get("currency")!="EUR" or set(o.get("operatorAliases",[]))!={"Lidl","Lidl Plus","LIDL"} or
            set(o.get("networkAliases",[]))!={"Lidl","Lidl Plus","LIDL"} or o.get("directOperatorOnly") is not False or
            o.get("verifiedScope")!="operator_or_network" or any(k in o for k in ("stationIds","evseIds","minPowerKw","maxPowerKw")) or
            o.get("pricing",{}).get("type")!="rules" or len(o["pricing"]["rules"])!=1):
            raise ValueError("existing Plus route scope differs")
        rule=o["pricing"]["rules"][0]
        if (rule.get("scope")!="allDay" or rule.get("start")!="00:00" or rule.get("end")!="24:00" or
            rule.get("billing")!="kwh" or rule.get("currency")!="EUR" or
            any(rule.get(k,0)!=0 for k in ("chargePerMinute","connectionFee","idlePerMinute","afterMinutesRate","afterMinutesThreshold","afterMinutesCap"))):
            raise ValueError("existing Plus pricing contains other components")
        result[mode]=o
    return result

def project(doc,proof):
    import copy
    target=copy.deepcopy(doc)
    for mode,o in exact_rules(target).items():
        o["pricing"]["rules"][0]["pricePerKwh"]=proof["rates"][mode]
        o["source"]=URL
        o["note"]="Tarif de recharge Lidl Plus via application. Prolongement exceptionnel, aucune date de fin annoncée."
        o["metadata"]={**o.get("metadata",{}),"lidlPlusEvidence":{"channel":"Lidl Plus app","observedAt":proof["sourceRetrievedAt"],"archiveSHA256":proof["archiveSha256"],"artifactId":proof["artifactId"],"scopeSHA256":proof["evidence"]["scopeSha256"]}}
    return target

def load_parent(base,engine):
    ptr=json.loads((base/"current.json").read_bytes());raw=(base/"data-manifest.json").read_bytes();mf=json.loads(raw)
    if sha(raw)!=ptr["manifestSha256"] or mf["engine"]!=engine:raise ValueError("exact parent manifest")
    route_ok(json.loads(verified_file(base,mf,REGISTRY)))
    renew=json.loads(verified_file(base,mf,RENEWALS));rr=row(renew,RID)
    if rr.get("countries")!=["FR"]:raise ValueError("renewal country")
    source=json.loads(verified_file(base,mf,DATA))
    prior=rr.get("componentReceipts",{}).get(COMPONENT,{})
    return ptr,mf,renew,rr,source,prior

def newer(prior,p):
    return not prior or p["runId"]>prior["runId"] and utc(p["sourceRetrievedAt"])>utc(prior["sourceRetrievedAt"])

def evaluate(base,engine,proof,*,apply=False):
    ptr,mf,renew,rr,source,prior=load_parent(base,engine)
    if not newer(prior,proof):return {"source":"FR","decision":"unchanged_or_older","publication":False,"receipt":proof}
    before=exact_rules(source);target=project(source,proof)
    result=subprocess.run(["node","scripts/verify_lidl_plus_native.cjs"],input=json.dumps({"before":source,"after":target,"rates":proof["rates"]}),text=True,check=True,capture_output=True)
    after=exact_rules(target)
    receipt={**proof,"state":"accepted","priorRates":{k:o["pricing"]["rules"][0]["pricePerKwh"] for k,o in before.items()},
        "rulesSha256":sha(encode(after)),"runtimeProof":json.loads(result.stdout)}
    rr.setdefault("componentReceipts",{})[COMPONENT]=receipt
    files={DATA:encode(target),RENEWALS:encode(renew)}
    mf["files"].update({p:sha(b) for p,b in files.items()})
    if apply:
        for p,b in files.items():(base/p).write_bytes(b)
        (base/"data-manifest.json").write_bytes(encode(mf))
    return {"source":"FR","decision":"accepted","publication":False,"parentRevision":ptr["revision"],"receipt":proof,"runtimeProof":receipt["runtimeProof"],"priorRates":receipt["priorRates"],"changedPaths":sorted(files)}

def select(base,engine):
    *_,prior=load_parent(base,engine)
    # Native weekly core archives will supersede this one-off proof once the
    # corrected parser emits current verified scope. Never re-run provider.
    a=next(latest_candidates(CORE),None)
    if a and a["workflow_run"]["id"]>max(RUN,prior.get("runId",0)):
        try:p=core_receipt(a)
        except (KeyError,ValueError) as error:return {"source":"FR","decision":"hold_invalid_new_core","reason":type(error).__name__,"publication":False}
        return evaluate(base,engine,p)
    if prior and prior.get("runId",0)>=RUN:
        return {"source":"FR","decision":"unchanged_or_older","publication":False}
    return evaluate(base,engine,native_dedicated())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","apply","paths"));parser.add_argument("country",choices=("FR",))
    parser.add_argument("--base",type=Path);parser.add_argument("--engine");parser.add_argument("--selection",type=Path)
    a=parser.parse_args()
    if a.mode=="paths":print(DATA);return
    if a.mode=="select":result=select(a.base,a.engine)
    else:
        selected=json.loads(a.selection.read_bytes());p=selected["receipt"]
        if selected["source"]!="FR" or selected["decision"]!="accepted" or selected["publication"] is not False:
            raise ValueError("selected scope")
        if p["source"]==SOURCE:proof=native_dedicated()
        elif p["source"]==CORE:
            metadata=api("/artifacts/"+str(int(p["artifactId"])))
            art=next(candidates([metadata],CORE,lambda run:api("/runs/"+str(int(run)))))
            proof=core_receipt(art)
        else:raise ValueError("unknown source")
        if proof!=p:raise ValueError("source changed after qualification")
        result=evaluate(a.base,a.engine,proof,apply=True)
    print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
