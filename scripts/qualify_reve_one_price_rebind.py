"""Rebind one newer verified REVE price into an immutable TCC qualification, never publish."""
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

RUN=50483535455
PARENT=50477619616
ARTIFACT=17307269440
SOURCE_SHA="sha256:097bd05a86712ce8f742873293332f36bc1d1311f6e460c7fca6719448bb545b"
BASE_PUBLIC_SHA="d596b54bd165f407d67ceff99beb84489d45c96bce82b687a9d741dd7b395501"
BASE_SITE_SHA="e002467715cbf6c4f3bbe88aba065d3ea526c88bf6d09bf0840373c0b52785c1"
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
    if confirmed.get("parentRunId")!=PARENT:
        raise ValueError("New REVE lot is not a direct successor of validated candidate")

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
    if (summary["state"]!="material_delta" or summary["counts"]["material_updated"]!=1
            or summary["offersBefore"]!=28753 or summary["offersAfter"]!=28753):
        raise ValueError("Expected one safe price change and no offer deletion")

    next_public=doc(patch/"data-manifest.json")
    old_files=prior["files"]
    new_files=next_public["files"]
    changed={p for p in old_files if old_files[p]!=new_files.get(p)}
    if (set(old_files)!=set(new_files) or len(changed)!=2
            or not all(p.startswith(PREFIX) for p in changed) or PREFIX+"manifest.json" not in changed):
        raise ValueError("Changed file set is not one Spanish offer tile and its manifest")
    tile=next(p for p in changed if p.endswith(".json.gz"))
    left=map_offers((before/tile).read_bytes())
    right=map_offers((patch/tile).read_bytes())
    if set(left)!=set(right):
        raise ValueError("Spain tile membership changed")
    changed_ids=[k for k in left if left[k]!=right[k]]
    if len(changed_ids)!=1:
        raise ValueError("One exact changed offer required")
    k=changed_ids[0]
    a,b=left[k],right[k]
    if any(a.get(k)!=b.get(k) for k in ("id","stationIds","evseIds","provider","currency")):
        raise ValueError("Spanish qualifier changed contract identity")
    if a["pricing"]==b["pricing"]:
        raise ValueError("Expected material tariff change")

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
        "publication":False,"beforeArtifact":17308590001,"sourceRun":RUN,"sourceArtifact":ARTIFACT,
        "sourceArchiveSha256":SOURCE_SHA.removeprefix("sha256:"),"productionUnchanged":True,
        "previous":prior["reveOverlay"],"next":rebuilt["reveOverlay"],"sourceAt":state["updatedAt"],
        "pages":[len(state["tariffPagesCollected"]),len(state["statusPagesCollected"])],
        "changedFiles":sorted(changed),"untouchedPublicFiles":len(new_files)-len(changed),
        "priceTile":tile,
        "beforeManifestSha256":BASE_SITE_SHA,"candidateManifestSha256":sha((after/"manifest.json").read_bytes()),
        "candidatePublicManifestSha256":sha((w/"after-data/data-manifest.json").read_bytes()),
        "engine":BASE_ENGINE,"detail":{"before":a,"after":b},"qualification":summary,
    }
    write(w/"reve-one-price-proof.json",final_receipt)
    print(json.dumps(final_receipt,sort_keys=True,ensure_ascii=False))


if __name__=="__main__":
    main()
