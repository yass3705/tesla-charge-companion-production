"""Exact TCC release staging; writes to public data only in separately approved main cutover."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import zipfile

from package_v9_public_data import package
from prepare_reve_ui_handoff import live_tip, read_live, safe
from tcc_release_reve_reader import select_run, prepare as prepare_reve
from verify_candidate_manifest import main as verify_bundle
from verify_tcc_exact_pages_readonly import (ALLOWLIST, BASE, HEX40, HEX64, ORIGIN,
    PROPOSED_WRITER, REPO, archives, bytes_url, canon, fetch_archive, gh, live_anchor,
    only, prove_artifact, sha, verify_candidate, verify_layout)

PREFLIGHT_RUN=50490963451
PREFLIGHT_ARTIFACT=17311185899
PREFLIGHT_DIGEST="940827bdc4aa0ef33a62d6730f05c6191209a19fb12b4d685dff3d063b0d3eaa"
PREFLIGHT_SHA="725f70b1beef79997d443d55b832a7bfeba0cb670f347958ecb104865b8f62a6"
PREFLIGHT_HEAD="47b6a1077ebe98ae33d197ba8429ecb82006ec83"
ROLLBACK_RUN=50409687671
ROLLBACK_ARTIFACT=17277455546
ROLLBACK_DIGEST="c1ad4e405d4ffa9b3c54d04373feabfd72f34719666f23333537969fb75a6744"
SITE="https://github.com/"+REPO+".git"
RELEASE_PREFIX="exact-pages-release-receipts/"


def doc(path):
    return json.loads(path.read_bytes())


def write(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(canon(payload))


def extract(archive,target,prefix=""):
    target.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        members=verify_layout(z)
        chosen={p[len(prefix):]:p for p in members if p.startswith(prefix)}
        if not chosen or "manifest.json" not in chosen:
            raise ValueError("Incomplete immutable Pages bundle")
        for p,original in chosen.items():
            dest=target/safe(p)
            dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(original) as a,dest.open("xb") as b:
                shutil.copyfileobj(a,b)
    verify_bundle(target)


def pinned_receipt(work):
    run=gh(f"actions/runs/{PREFLIGHT_RUN}")
    if (run["path"]!=".github/workflows/check-exact-tcc-pages-readonly.yml"
            or run["head_sha"]!=PREFLIGHT_HEAD or run["event"]!="pull_request"
            or run["head_branch"]!="qualify/exact-tcc-pages-readonly-20261219"
            or run["run_attempt"]!=1 or run["conclusion"]!="success" or run["repository"]["full_name"]!=REPO):
        raise ValueError("Read-only preflight provenance differs")
    meta=prove_artifact(run,"exact-tcc-pages-readonly-preflight",PREFLIGHT_ARTIFACT,PREFLIGHT_DIGEST)
    with zipfile.ZipFile(fetch_archive(meta,work/"preflight.zip")) as p:
        raw=p.read(only(verify_layout(p),"exact-pages-readonly-preflight.json"))
    if sha(raw)!=PREFLIGHT_SHA:
        raise ValueError("Exact preflight receipt checksum differs")
    return json.loads(raw)


def selected_proof(work,evidence,choice):
    candidate=evidence[choice]
    if choice=="overlay" and candidate["state"]!="qualified_spain_only":
        raise ValueError("Spain-only overlay is not independently qualified")
    run=gh(f"actions/runs/{candidate['run']}")
    suffix=("combined-tcc-v9-candidate-not-published","combined-tcc-v9-source-proof","candidate-sources.json") if choice=="base" \
        else ("tcc-v9-spain-rebind-not-published","tcc-v9-spain-rebind-proof","reve-one-price-proof.json")
    if (run["head_sha"]!=candidate["head"] or run["event"]!="pull_request" or run["run_attempt"]!=1
            or run["conclusion"]!="success" or run["repository"]["full_name"]!=REPO or
            run["head_repository"]["full_name"]!=REPO):
        raise ValueError("Qualified bundle source run no longer proved")
    site=prove_artifact(run,suffix[0],candidate["siteArtifact"],candidate["siteArtifactSha256"].removeprefix("sha256:"))
    proof=prove_artifact(run,suffix[1])
    site_zip=fetch_archive(site,work/"selected-site.zip")
    proof_zip=fetch_archive(proof,work/"selected-proof.zip")
    verified=verify_candidate(site_zip,proof_zip,suffix[2])
    if (verified["siteManifestSha256"]!=candidate["siteManifestSha256"]
            or verified["publicManifestSha256"]!=candidate["publicManifestSha256"]
            or verified["shellFiles"]!=candidate["shell"]):
        raise ValueError("Frozen Pages approval candidate mismatch")
    extract(site_zip,work/"candidate")
    package(work/"candidate",work/"exact-data")
    rebuilt=doc(work/"exact-data/data-manifest.json")
    with zipfile.ZipFile(proof_zip) as p:
        encoded=p.read(only(verify_layout(p),"data-manifest.json"))
    manifest=json.loads(encoded)
    if {k:v for k,v in manifest.items() if k!="reveOverlay"}!=rebuilt:
        raise ValueError("Repack does not reproduce the exact approved data files")
    (work/"exact-data/data-manifest.json").write_bytes(encoded)
    return candidate,verified


def rollback_proof(work,live):
    run=gh(f"actions/runs/{ROLLBACK_RUN}")
    if (run["id"]!=live["resolver"]["preparationRun"] or run["event"]!="workflow_dispatch"
            or run["head_branch"]!="main" or run["conclusion"]!="success"):
        raise ValueError("Current Pages rollback origin has advanced")
    artifact=prove_artifact(run,"guarded-reve-ui-handoff-not-published",ROLLBACK_ARTIFACT,ROLLBACK_DIGEST)
    archive=fetch_archive(artifact,work/"prior-site.zip")
    extract(archive,work/"rollback-site","v9-global-preview/")
    if any(sha((work/"rollback-site"/p).read_bytes())!=expected for p,expected in live["shell"].items()):
        raise ValueError("Rollback site bytes do not match previous official shell")
    return {"artifact":artifact["id"],"artifactDigest":artifact["digest"],"archivedSiteVerified":True,
            "siteManifestSha256":sha((work/"rollback-site"/"manifest.json").read_bytes()),
            "immutableDataRevision":live["pointer"]["revision"],"signedManifestSha256":live["pointer"]["manifestSha256"],
            "restoredEngine":live["engine"]}


def frontier(work):
    latest=select_run()
    if not latest:
        raise ValueError("No verifiable current REVE frontier")
    public=work/"exact-data"
    source=work/"frontier-baseline"
    source.mkdir()
    manifest=(public/"data-manifest.json").read_bytes()
    (source/"data-manifest.json").write_bytes(manifest)
    write(source/"current.json",{"schemaVersion":1,"revision":"a"*40,"manifestSha256":sha(manifest)})
    es="runtime/data/v9/spain-reve-offers"
    (source/es).parent.mkdir(parents=True)
    shutil.copytree(public/es,source/es)
    out=work/"frontier-delta"
    out.mkdir()
    delta=prepare_reve(source,out,latest,follow_wait=True)
    count=int((delta.get("counts") or {}).get("material_updated") or 0)
    proved=delta["state"] in {"unchanged","already_processed","material_delta"}
    return {"run":latest,"admissible":proved,"materialTariffChangesPending":count,"replay":delta}


def preflight(work,choice):
    work.mkdir(parents=True)
    frozen=pinned_receipt(work)
    current=live_anchor()
    if frozen["publication"] or frozen["live"]!=current:
        raise ValueError("Initial anchor advanced, refresh read-only preflight first")
    candidate,verified=selected_proof(work,frozen,choice)
    backup=rollback_proof(work,current)
    latest=frontier(work)
    result={"publication":False,"baseReceiptSha256":PREFLIGHT_SHA,"choice":choice,"oldLive":current,
            "candidate":candidate,"candidateSnapshotId":verified["snapshotId"],"rollback":backup,
            "frontier":latest,
            "approvalRequired":{"artifactDigest":candidate["siteArtifactSha256"],
             "siteManifestSha256":candidate["siteManifestSha256"],"publicManifestSha256":candidate["publicManifestSha256"],
             "expectedPublicTip":current["branchTip"],"observedReveFrontier":latest["run"]},
            "readyForActivation":latest["admissible"] and latest["materialTariffChangesPending"]==0}
    write(work/"activation-plan.json",result)
    print(canon(result).decode())


def git(work,*args):
    return subprocess.check_output(["git","-C",str(work),*args],text=True,timeout=140).strip()


def require_approval(plan,approved_site,approved_public,expected_tip,expected_worker):
    req=plan["approvalRequired"]
    if (not plan["readyForActivation"] or approved_site!=req["siteManifestSha256"]
            or approved_public!=req["publicManifestSha256"] or expected_tip!=req["expectedPublicTip"]
            or int(expected_worker)!=req["observedReveFrontier"]):
        raise ValueError("Release not explicitly approved for exact ready hashes and checked frontier")


def shell_verified(shell):
    for attempt in range(12):
        try:
            if all(sha(bytes_url(ORIGIN,p))==d for p,d in shell.items()):
                return
        except (OSError,ValueError):
            pass
        if attempt<11:
            time.sleep(5)
    raise ValueError("Official Pages assets did not become the exact chosen candidate")


def stage_revision(work,exact_data,plan,writer_run):
    expected=plan["oldLive"]["branchTip"]
    if git(work,"rev-parse","HEAD")!=expected:
        raise ValueError("Public data CAS mismatch")
    actual=(exact_data/"data-manifest.json").read_bytes()
    if sha(actual)!=plan["candidate"]["publicManifestSha256"]:
        raise ValueError("Exact release data manifest differs")
    old=doc(work/"data-manifest.json")
    new=json.loads(actual)
    pointer=doc(work/"current.json")
    if pointer!=plan["oldLive"]["pointer"] or new["engine"]!=plan["candidate"]["engine"]:
        raise ValueError("Public data parent or new engine differs")
    for p in old["files"].keys()-new["files"].keys():
        (work/safe(p)).unlink(missing_ok=True)
    for p,value in new["files"].items():
        rel=safe(p)
        src=exact_data/rel
        if not HEX64.fullmatch(value) or sha(src.read_bytes())!=value:
            raise ValueError("Exact release data bytes differ: "+p)
        target=work/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,target)
    (work/"data-manifest.json").write_bytes(actual)
    git(work,"add","-A")
    git(work,"commit","-qm","Materialize approved exact TCC public data")
    revision=git(work,"rev-parse","HEAD")
    new_pointer={"schemaVersion":1,"revision":revision,"manifestSha256":sha(actual)}
    write(work/"current.json",new_pointer)
    released={"publication":True,"version":1,"deploymentRun":writer_run,
              "candidateSnapshotId":plan["candidateSnapshotId"],"approval":plan["approvalRequired"],
              "engineCommit":plan["candidate"]["head"],"engine":new["engine"],"shell":plan["candidate"]["shell"],
              "siteManifestSha256":plan["candidate"]["siteManifestSha256"],"publicManifestSha256":sha(actual),
              "resultingPointer":new_pointer,"prior":plan["oldLive"],
              "approvedArtifact":True,"rollback":plan["rollback"]}
    envelope={"receipt":released,"receiptSha256":sha(canon(released))}
    rec=work/RELEASE_PREFIX/(new["engine"]+".json")
    if rec.exists():
        raise ValueError("Exact release receipt already exists on public branch")
    write(rec,envelope)
    git(work,"add","current.json",rec.relative_to(work).as_posix())
    git(work,"commit","-qm","Select exact signed data and retain Pages release receipt")
    return envelope


def restore_local_tree(work,oldtip,expected):
    """Stages a paired rollback without force-push or network writes."""
    if git(work,"rev-parse","HEAD")!=expected or not HEX40.fullmatch(oldtip):
        raise ValueError("Rollback CAS mismatch")
    # Keep the new history, using the previously verified tree as new content.
    git(work,"read-tree","--reset","-u",oldtip)
    git(work,"commit","-qm","Restore previously verified TCC data and signed pointer")
    if git(work,"rev-parse","HEAD^{tree}")!=git(work,"rev-parse",oldtip+"^{tree}"):
        raise ValueError("Rollback failed to restore exact tree")
    return git(work,"rev-parse","HEAD")


def publish(work,args):
    if (os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("GITHUB_EVENT_NAME")!="workflow_dispatch"
            or os.getenv("GITHUB_RUN_ATTEMPT")!="1" or os.getenv("GITHUB_REPOSITORY")!=REPO
            or os.getenv("TCC_EXACT_RELEASE_ENABLED")!="true"):
        raise ValueError("No main manual cutover authorization")
    plan=doc(work/"activation-plan.json")
    require_approval(plan,args.approved_site,args.approved_public,args.expected_tip,args.expected_worker)
    shell_verified(plan["candidate"]["shell"])
    if live_tip()!=args.expected_tip:
        raise ValueError("Signed pointer advanced during Pages cutover")
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)
        git(target,"init","-q")
        git(target,"config","user.name","github-actions[bot]")
        git(target,"config","user.email","41898282+github-actions[bot]@users.noreply.github.com")
        git(target,"fetch","--quiet","--depth=1",SITE,"refs/heads/v9-public-data")
        git(target,"checkout","-q","--detach","FETCH_HEAD")
        envelope=stage_revision(target,work/"exact-data",plan,int(os.environ["GITHUB_RUN_ID"]))
        if live_tip()!=args.expected_tip:
            raise ValueError("Final pointer compare-and-swap check failed")
        shell_verified(plan["candidate"]["shell"])
        os.environ.update(GIT_CONFIG_COUNT="1",GIT_CONFIG_KEY_0="credential.helper",
                          GIT_CONFIG_VALUE_0="!gh auth git-credential")
        tip=git(target,"rev-parse","HEAD")
        git(target,"push",SITE,tip+":refs/heads/v9-public-data")
        if live_tip()!=tip:
            raise ValueError("New pointer tip did not become visible")
        write(work/"active-release-receipt.json",envelope)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase",choices=["prepare","pre-deploy","publish"])
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--choice",choices=["base","overlay"],default="overlay")
    p.add_argument("--approved-site")
    p.add_argument("--approved-public")
    p.add_argument("--expected-tip")
    p.add_argument("--expected-worker")
    args=p.parse_args()
    if args.phase=="prepare":
        preflight(args.out,args.choice)
    elif args.phase=="pre-deploy":
        pdoc=doc(args.out/"activation-plan.json")
        require_approval(pdoc,args.approved_site,args.approved_public,args.expected_tip,args.expected_worker)
        if live_anchor()!=pdoc["oldLive"] or select_run()!=int(args.expected_worker):
            raise ValueError("Production anchor or provider frontier advanced")
        site_manifest=args.out/"candidate/manifest.json"
        verify_bundle(args.out/"candidate")
        exact_data=args.out/"exact-data"
        source_manifest=(exact_data/"data-manifest.json").read_bytes()
        if sha(site_manifest.read_bytes())!=args.approved_site or sha(source_manifest)!=args.approved_public:
            raise ValueError("Approved artifact hashes changed after preflight")
        if any(sha((exact_data/safe(path)).read_bytes())!=digest for path,digest in json.loads(source_manifest)["files"].items()):
            raise ValueError("Approved data bytes changed before official Pages deployment")
        if subprocess.check_output(["git","ls-remote","--exit-code",SITE,"refs/heads/main"],text=True,timeout=40).split()[0]!=os.environ["GITHUB_SHA"]:
            raise ValueError("Main writer revision changed after approval")
    else:
        publish(args.out,args)
