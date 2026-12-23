import json,sys
from pathlib import Path
from stage_v9_collection import api,candidates,verified_files,download,sha
from stage_verified_uk_pcpr import verified_file
p=Path(sys.argv[1]);mf=json.loads((p/"data-manifest.json").read_bytes());ptr=json.loads((p/"current.json").read_bytes());assert ptr["manifestSha256"]==sha((p/"data-manifest.json").read_bytes())
for slug,artifact in (("etotem",17561378952),("freshmile",17567506900),("qovoltis",17567681625)):
 source="FR:"+slug+"_official"
 a=next(candidates([api("/artifacts/"+str(artifact))],source,lambda r:api("/runs/"+str(r))))
 m,files=verified_files(download(a["id"]),source,a)
 payload=json.loads(files[f"data/operator_direct/{slug}_official_france.json"])
 old=json.loads(verified_file(p,mf,f"runtime/data/v9/france-{slug}-offers.json"))
 print(json.dumps({"slug":slug,"artifact":artifact,"run":a["workflow_run"]["id"],"archiveSHA":a["digest"],"sourceHeader":{k:payload.get(k) for k in ("generatedAt","publicationStatus","country","operator","dataset","classification","operatorDirect","mobilityProviderLayer","roaming","fees","sourceEvidence")},"old":{k:old.get(k) for k in ("generatedAt","mode","sourceEvidence")},"oldOffers":[{k:o.get(k) for k in ("id","source","verifiedScope","pricing","stationIds","evseIds","metadata")} for o in old["directOffers"]]},ensure_ascii=False))
