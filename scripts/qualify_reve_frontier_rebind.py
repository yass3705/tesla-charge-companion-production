"""Rebind one frozen verified REVE frontier into immutable TCC qualification, never publish."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import stat
import zipfile

from package_v9_public_data import engine_fingerprint, package
from stage_reve_public_delta import PREFIX, prepare, prove_run, verified_archive
from reve_partial_runtime import FILES
from verify_candidate_manifest import main as verify

RUN=50495783762
PARENT=50483535455
ARTIFACT=17312379869
SOURCE_SHA="sha256:edaf35d9f8f81d7f4e04c8bd228b8f8a4728f49a1556faa7a2e5fa94a9ddb8e3"
BASE_PUBLIC_SHA="4e491f30e3a715580de08f272f9431bdf91b2a880fb774e9fcc52d6597d97255"
BASE_SITE_SHA="5a2481e9ea973cb520fccb303208c5ae5c0a7834c1c2256dcd32389c49e73af8"
EXPECTED_PRICE_CHANGES=5
BASE_ENGINE="57deb1cb47bdb7c42ed226206977f7c16c279f51a47c4213f90fb775dc85869c"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def write(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n")


def doc(path):
    return json.loads(path.read_bytes())


def extract(archive,target):
    with zipfile.ZipFile(archive) as z:
        members=z.infolist()
        if (len(members)>6500 or len({m.filename for m in members})!=len(members)
                or sum(m.file_size for m in members)>2*1024**3):
            raise ValueError("Unexpected qualification archive scope")
        for m in members:
            bits=m.filename.rstrip("/").split("/")
            if any(p in {"",".",".."} for p in bits) or "\\" in m.filename or stat.S_ISLNK(m.external_attr>>16):
                raise ValueError("Unsafe qualification archive path")
            target_file=target/Path(*bits)
            if m.is_dir():
                target_file.mkdir(parents=True,exist_ok=True)
            else:
                target_file.parent.mkdir(parents=True,exist_ok=True)
                with z.open(m) as a,target_file.open("xb") as b:
                    shutil.copyfileobj(a,b)


def map_offers(body):
    return {offer["id"]:offer for offer in json.loads(gzip.decompress(body))["directOffers"]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-archive",required=True,type=Path)
    parser.add_argument("--proof-archive",required=True,type=Path)
    parser.add_argument("--work",required=True,type=Path)
    args=parser.parse_args()
    w=args.work
    before=w/"before"
    after=w/"candidate"
    proof=w/"base-proof"
    extract(args.site_archive,before)
    extract(args.proof_archive,proof)
    verify(before)
    original=(before/"manifest.json").read_bytes()
    package_pin=next(proof.rglob("data-manifest.json"))
    public=package_pin.read_bytes()
    base=json.loads(original)
    if (sha(original)!=BASE_SITE_SHA or sha(public)!=BASE_PUBLIC_SHA or engine_fingerprint(base)!=BASE_ENGINE):
        raise ValueError("Qualification baseline differs")
    prior=json.loads(public)
    (w/"before-data-manifest.json").write_bytes(public)
    if prior["engine"]!=BASE_ENGINE or prior["reveOverlay"]["runId"]!=PARENT:
        raise ValueError("Unexpected qualified REVE predecessor")

    source=prove_run(RUN)
    if source is None or source[1]["id"]!=ARTIFACT or source[1]["digest"]!=SOURCE_SHA:
        raise ValueError("Unexpected new REVE receipt")
    _, blobs, confirmed=verified_archive(source[1])
    state=json.loads(blobs[FILES[2]])
    validated_lineage=[RUN]
    child=confirmed
    for _ in range(6):
        parent_run=child.get("parentRunId")
        if type(parent_run) is not int or parent_run>=validated_lineage[-1]:
            raise ValueError("Nonmonotonic REVE generation ancestry")
        parent=prove_run(parent_run)
        if parent is None:
            raise ValueError("Unproved REVE parent")
        _, _, parent_receipt=verified_archive(parent[1])
        if (parent_receipt["generation"]!=child.get("parentGeneration")
                or parent_receipt.get("cycleId")!=confirmed.get("cycleId")):
            raise ValueError("REVE lineage crossed immutable generation or cycle")
        validated_lineage.append(parent_run)
        if parent_run==PARENT:
            if parent_receipt["generation"]!=prior["reveOverlay"]["generation"]:
                raise ValueError("REVE lineage does not bind to candidate's exact marker")
            break
        child=parent_receipt
    else:
        raise ValueError("REVE lineage ancestry exceeds the bounded replay scope")

    workbase=w/"overlay-base"
    workbase.mkdir()
    target=workbase/PREFIX
    target.parent.mkdir(parents=True)
    shutil.copytree(before/PREFIX,target)
    (workbase/"data-manifest.json").write_bytes(public)
    write(workbase/"current.json",{"schemaVersion":1,"revision":"a"*40,"manifestSha256":BASE_PUBLIC_SHA})
    patch=w/"overlay-delta"
    patch.mkdir()
    summary=prepare(workbase,patch,RUN,follow_wait=False)
    if (summary["state"]!="material_delta" or summary["counts"]["material_updated"]!=EXPECTED_PRICE_CHANGES
            or summary["offersBefore"]!=28753 or summary["offersAfter"]!=28753):
        raise ValueError("Expected exact admitted price changes and no offer deletion")

    next_public=doc(patch/"data-manifest.json")
    old_files=prior["files"]
    new_files=next_public["files"]
    changed={p for p in old_files if old_files[p]!=new_files.get(p)}
    if (set(old_files)!=set(new_files) or len(changed)<2
            or not all(p.startswith(PREFIX) for p in changed) or PREFIX+"manifest.json" not in changed):
        raise ValueError("Changed file set is not strictly Spanish offer tiles plus manifest")
    details=[]
    for tile in sorted(p for p in changed if p.endswith(".json.gz")):
        left=map_offers((before/tile).read_bytes())
        right=map_offers((patch/tile).read_bytes())
        if set(left)!=set(right):
            raise ValueError("Spain tile membership changed")
        for offer_id,a in left.items():
            b=right[offer_id]
            if a==b:
                continue
            if any(a.get(k)!=b.get(k) for k in ("id","stationIds","evseIds","provider","currency")):
                raise ValueError("Spanish qualifier changed contract identity")
            if all(a.get(k)==b.get(k) for k in ("pricing","validFrom","validThrough","validFromDate","validThroughDate")):
                raise ValueError("Expected material tariff change, not metadata-only change")
            details.append({"tile":tile,"before":a,"after":b})
    if len(details)!=EXPECTED_PRICE_CHANGES:
        raise ValueError("Bounded REVE changes differ from independently qualified scope")

    shutil.copytree(before,after,copy_function=shutil.copy2)
    entries={row["path"]:row for row in base["files"]}
    for p in changed:
        data=(patch/p).read_bytes()
        if sha(data)!=new_files[p]:
            raise ValueError("Offer patch digest mismatch")
        (after/p).write_bytes(data)
        entries[p].update(bytes=len(data),sha256=sha(data))
    base["bytes"]=sum(row["bytes"] for row in entries.values())
    write(after/"manifest.json",base)
    verify(after)
    if engine_fingerprint(base)!=BASE_ENGINE:
        raise ValueError("Spain-only update changed qualified engine")
    package(after,w/"after-data")
    rebuilt=doc(w/"after-data/data-manifest.json")
    if rebuilt["files"]!=new_files or rebuilt["engine"]!=BASE_ENGINE:
        raise ValueError("Candidate packaging drift outside verified Spain delta")
    rebuilt["reveOverlay"]=next_public["reveOverlay"]
    write(w/"after-data/data-manifest.json",rebuilt)
    final_receipt={
        "publication":False,"beforeArtifact":17309353683,"sourceRun":RUN,"sourceArtifact":ARTIFACT,
        "sourceArchiveSha256":SOURCE_SHA.removeprefix("sha256:"),"productionUnchanged":True,
        "previous":prior["reveOverlay"],"next":rebuilt["reveOverlay"],"sourceAt":state["updatedAt"],
        "pages":[len(state["tariffPagesCollected"]),len(state["statusPagesCollected"])],
        "changedFiles":sorted(changed),"untouchedPublicFiles":len(new_files)-len(changed),
        "validatedLineage":validated_lineage,
        "beforeManifestSha256":BASE_SITE_SHA,"candidateManifestSha256":sha((after/"manifest.json").read_bytes()),
        "candidatePublicManifestSha256":sha((w/"after-data/data-manifest.json").read_bytes()),
        "engine":BASE_ENGINE,"details":details,"qualification":summary,
    }
    write(w/"reve-frontier-proof.json",final_receipt)
    print(json.dumps({k:v for k,v in final_receipt.items() if k!="details"},sort_keys=True,ensure_ascii=False))


if __name__=="__main__":
    main()
