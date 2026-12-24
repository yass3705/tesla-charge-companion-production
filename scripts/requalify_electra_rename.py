"""Requalify the one evidenced Atlante label change on the same physical station.

This does not loosen the global name/identity guard. It replays the exact old
receipt, immutable source export and before/after IRVE raw rows; the revised
receipt has the new exact national label, so ordinary retention works unchanged.
"""
import argparse,copy,csv,gzip,io,json,re,zipfile
from pathlib import Path
import stage_electra_scoped as m
from stage_v9_collection import api,download,verified_files

SID="FRATLPFR00706"
LOC="52e82456-aba4-4f62-a0fe-2b1719017901"
TARGET={"FRATLE102281","FRATLE102282","FRATLE102291","FRATLE102292"}
TILE=m.PREFIX+"t_94_-3.json.gz"
DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"
PRIOR_REV="cb82a857b644123582c7fb7758eaadc2f8babd71"
PRIOR_MANIFEST="567b5947f6a6de41b9445f4897db8b0858f1dfdf307bcb97a1e92ee0a25be35b"
FIELD_CHANGES={"nom_station","nom_enseigne","date_maj","datagouv_last_modified"}
OLD_ARCHIVE=(17643258866,51290671627,"0bb64172fb17984ec7bf7c3647e8fd788cb49e32988cb2d04c04be3f6436d887")
NEW_ARCHIVE=(17752707080,51549774498,"d5dad3b70f0845dbc61cc456791219fd0aaf3d0d7e13895c7e01bf633f1f2160")
ELECTRA_ARCHIVE=(17670985073,51341324432,"77cd881c2465a4504a2decc58954338166be5109c07a4e2d6f7c44c5645ac5f6")

def checked_archive(spec):
    artifact,run,digest=spec
    meta=api("/artifacts/"+str(artifact))
    if (meta["id"]!=artifact or meta["expired"] is not False
        or meta["digest"]!="sha256:"+digest or meta["workflow_run"]["id"]!=run
        or meta["workflow_run"]["head_branch"]!="main"
        or meta["workflow_run"]["repository_id"]!=meta["workflow_run"]["head_repository_id"]):
        raise ValueError("Archive identity differs")
    raw=download(artifact)
    if m.sha(raw)!=digest or len(raw)!=meta["size_in_bytes"]:raise ValueError("Archive checksum differs")
    return raw,meta

def national_archive(spec,outer):
    raw,meta=checked_archive(spec)
    _,files=verified_files(raw,"FR:irve_national",meta)
    static=files["data/national/france-irve-static-v9/all.json.gz"]
    dynamic=files["data/national/france-irve-dynamic-status-v9.json.gz"]
    if m.sha(static)!=outer["files"][m.STATIC] or m.sha(dynamic)!=outer["files"][DYNAMIC]:
        raise ValueError("Exact national archive is not the signed base")
    return files["raw/france-irve/static.csv"],json.loads(gzip.decompress(static)),json.loads(gzip.decompress(dynamic))

def electra_archive(receipt):
    raw,_=checked_archive(ELECTRA_ARCHIVE)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        if names!=["attempt-1/partial-source-locations.json.gz"]:raise ValueError("Unexpected partial archive")
        b=z.read(names[0])
    if m.sha(b)!=receipt["sourceGzipSha256"]:raise ValueError("Electra gzip digest differs")
    doc=json.loads(gzip.decompress(b))
    if doc["generatedAt"]!=receipt["sourceGeneratedAt"] or doc["country"]!="FR" or doc["mode"]!="partial_non_publishable":
        raise ValueError("Electra generation scope differs")
    matches=[l for l in doc["locations"] if l.get("id")==LOC]
    if len(matches)!=1:raise ValueError("Electra location scope not unique")
    return matches[0]

def collect_rows(raw):
    out={}
    for row in csv.DictReader(io.TextIOWrapper(io.BytesIO(raw),encoding="utf-8-sig")):
        key=m.norm(row["id_pdc_itinerance"])
        if key in TARGET:
            if key in out:raise ValueError("National PDC duplicated")
            out[key]=row
        elif row["id_station_itinerance"]==SID:
            raise ValueError("National station group has additional member")
    if set(out)!=TARGET:raise ValueError("National group incomplete")
    return out

def active(dynamic):
    en={m.norm(v) for v in dynamic["enServicePdcIds"]}
    if not TARGET<=en:raise ValueError("National current activity not confirmed")
    for row in dynamic["records"]:
        if m.norm(row.get("id_pdc_itinerance")) in TARGET and row.get("etat_pdc")!="en_service":
            raise ValueError("National status contradiction")

def requalify(r,old_rows,new_rows,source,old_static,new_static,old_dynamic,new_dynamic):
    if (r["scope"]!=m.SCOPE or r["locationId"]!=LOC or r["stationId"]!=SID
         or set(r["eligibleMembers"])!=TARGET or r["groupCount"]!=4
         or r["connector"]!="combo-ccs-eu" or r["powerKw"]!=600):
        raise ValueError("Prior exact homogeneous scope differs")
    m.verified_group(r,*m.national(old_static))
    active(old_dynamic);active(new_dynamic)
    if set(old_rows)!=TARGET or set(new_rows)!=TARGET:raise ValueError("National membership differs")
    before={v["nom_station"] for v in old_rows.values()};after={v["nom_station"] for v in new_rows.values()}
    if len(before)!=1 or len(after)!=1:raise ValueError("National labels differ within group")
    old_name=next(iter(before));new_name=next(iter(after))
    if old_name==new_name or new_name!="Atlante - "+source["name"] or r["sourceName"]!=source["name"]:
        raise ValueError("New label not explicitly corroborated by original source")
    for k in sorted(TARGET):
        a,b=old_rows[k],new_rows[k]
        if set(a)!=set(b) or any(a[f]!=b[f] for f in a if f not in FIELD_CHANGES):
            raise ValueError("Not a label-only row change")
        if (a["id_station_itinerance"]!=SID or b["id_station_itinerance"]!=SID
                or a["nom_enseigne"]!=old_name or b["nom_enseigne"]!=new_name
                or b["nom_operateur"]!="Atlante France" or b["condition_acces"]!="Accès libre"
                or b["prise_type_combo_ccs"]!="true" or b["puissance_nominale"]!="600.0"):
            raise ValueError("National exact technical/access scope")
    if (source["id"]!=LOC or source["country"]!="FR" or source["cpo"]["name"]!="Atlante"
          or source["operator"]["name"]!="Atlante France" or source["address"]!=r["address"]
          or [source["coordinates"]["latitude"],source["coordinates"]["longitude"]]!=r["sourceCoordinates"]
          or source["connectorTypes"]!=["combo-ccs-eu"] or source["maxPower"]!=600000
          or source["chargeTariffs"]!=[r["tariff"]]):
        raise ValueError("Original source group/complete tariff differs")
    members=source["evses"]
    if (len(members)!=4 or {m.norm(x["evseId"]) for x in members}!=TARGET
            or len({x["id"] for x in members})!=4 or any(
              x["physicalReference"]!=x["evseId"] or x["status"] not in {"AVAILABLE","CHARGING"}
              for x in members)):
        raise ValueError("Source exact active scope differs")
    # Check every original member's source physical code, no guessing.
    src={m.norm(x["evseId"]):x for x in members}
    out=copy.deepcopy(r)
    for member in out["memberProofs"]:
        if member["sourceEvseId"]!=src[member["pdc"]]["evseId"] or member["irveName"]!=old_name:
            raise ValueError("Prior exact member proof differs")
        member["irveName"]=new_name
    out["labelRequalification"]={"policy":"exact_whole_station_source_label_reconfirmed_v1",
        "priorRevision":PRIOR_REV,"priorReceiptSHA":m.sha(m.encode(r)),
        "previousNationalArchive":OLD_ARCHIVE[0],"newNationalArchive":NEW_ARCHIVE[0],
        "sourceArchive":ELECTRA_ARCHIVE[0],"previousLabel":old_name,"newLabel":new_name,
        "changedFields":sorted({f for k in TARGET for f in old_rows[k] if old_rows[k][f]!=new_rows[k][f]}),
        "geometryChanged":False,"physicalMembershipChanged":False,"tariffDateRenewed":False}
    rate,eligible=m.verified_group(out,*m.national(new_static))
    if set(eligible)!=TARGET or rate!=m.pure_energy(r["tariff"]):raise ValueError("New exact rule scope")
    return out

def signed(base,prior=False):
    raw=(base/m.DATA).read_bytes();pointer=json.loads((base/m.POINTER).read_bytes())
    if m.sha(raw)!=pointer["manifestSha256"]:raise ValueError("Signed pointer mismatch")
    if prior and (pointer["revision"]!=PRIOR_REV or pointer["manifestSha256"]!=PRIOR_MANIFEST):
        raise ValueError("Prior immutable source pointer differs")
    return json.loads(raw),pointer

def stage(prior,base,out):
    old,_=signed(prior,True);cur,pointer=signed(base)
    idx=m.read(prior,old["files"],m.INDEX)
    rs=[r for r in idx["nativeHomogeneousScopeReceipts"] if r["locationId"]==LOC]
    if len(rs)!=1:raise ValueError("Exact earlier qualification absent")
    r=rs[0]
    tile=m.read(prior,old["files"],TILE)
    src=electra_archive(r)
    oc,os,od=national_archive(OLD_ARCHIVE,old)
    nc,ns,nd=national_archive(NEW_ARCHIVE,cur)
    _,old_eligible=m.verified_group(r,*m.national(os))
    old_offers={o["id"]:o for o in tile["emspOffers"]}
    for k,raw in old_eligible.items():
        expected=m.offer(r,k,raw,m.pure_energy(r["tariff"]))
        if old_offers.get(expected["id"])!=expected:
            raise ValueError("Old signed offer does not prove scoped tariff")
    receipt=requalify(r,collect_rows(oc),collect_rows(nc),src,os,ns,od,nd)
    rate,eligible=m.verified_group(receipt,*m.national(ns))
    for k,raw in eligible.items():
        a=m.offer(r,k,raw,rate);b=m.offer(receipt,k,raw,rate)
        a["metadata"].pop("scopedReceiptSha256");b["metadata"].pop("scopedReceiptSha256")
        if a!=b:raise ValueError("Requalification would alter tariff or physical mapping")
    result=m.apply(base,cur,[receipt])
    if result["added"]==0:
        now=m.read(base,cur["files"],m.INDEX)
        if [x for x in now.get("nativeHomogeneousScopeReceipts",[]) if x["locationId"]==LOC]!=[receipt]:
            raise ValueError("Existing tariff has not retained the new exact receipt")
        tile=m.read(base,cur["files"],TILE)
        for k,raw in eligible.items():
            n=m.offer(receipt,k,raw,rate)
            if [x for x in tile["emspOffers"] if x["id"]==n["id"]]!=[n]:
                raise ValueError("Existing offer does not retain the qualified receipt")
    result.update(parentRevision=pointer["revision"],
         labelRequalification=receipt["labelRequalification"],sourceRetrievedAt=r["sourceGeneratedAt"])
    if result["added"] not in (0,4) or result["held"]:raise ValueError("Scope widened or partial result")
    if result["paths"]:(base/m.DATA).write_bytes(m.encode(cur)+b"\n")
    out.write_bytes(m.encode(result)+b"\n")
    print(json.dumps(result,ensure_ascii=False))

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("prior",type=Path);a.add_argument("base",type=Path);a.add_argument("--out",type=Path,required=True)
    args=a.parse_args();stage(args.prior,args.base,args.out)
