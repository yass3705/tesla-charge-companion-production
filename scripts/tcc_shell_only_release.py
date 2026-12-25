"""Strict resolver for a reviewed native shell-only deployment. No writes or supplier access."""
import argparse,json,re,tempfile
from pathlib import Path
from package_v9_public_data import engine_fingerprint
from prepare_reve_ui_handoff import live_tip,read_live,read
from verify_tcc_exact_pages_readonly import (REPO,ORIGIN,HEX40,HEX64,sha,gh,bytes_url,
    prove_artifact,fetch_archive)
from prepare_exact_shell_data import extract_original,verify_release,changed_engine,pinned,REVIEWED_ENGINE_RELEASES

PREP=".github/workflows/electra-direct-exact-shell-review.yml"
DEPLOY=".github/workflows/electra-direct-exact-shell-deploy.yml"
ORIGINAL=".github/workflows/deploy-v9-global-mac-preview.yml"
RECORD=Path(__file__).resolve().parents[1]/"config/shell-only-native-release.json"
# Resolver checkout is sparse in the global workflow: configuration is checked out explicitly.
PREP_STEPS={"Verify actual shell-only unchanged data proof after browser test","Browser exercise of exact shell and separate direct tariff candidate"}
DEPLOY_STEPS={"Verify native owner exact successful dry-run receipt","Shared-lock check of exact signed parent and actually served shell",
              "Final exact CAS before Pages","Run actions/deploy-pages@v4",
              "Verify new shell actually served, preserving exact runtime and data",
              "Rebind public data engine only under exact current-parent CAS"}
BRIDGE="v9-production-shell/bridge.js"
CONFIG="v9-production-shell/shell-config.json"
INDEX="v9-production-shell/index.html"

def check_run(run,runid,workflow,head):
    if (run.get("id")!=runid or run.get("path")!=workflow or run.get("head_sha")!=head
        or run.get("head_branch")!="main" or run.get("event")!="workflow_dispatch"
        or run.get("run_attempt")!=1 or run.get("status")!="completed" or run.get("conclusion")!="success"
        or run.get("repository",{}).get("full_name")!=REPO or run.get("head_repository",{}).get("full_name")!=REPO
        or run.get("actor",{}).get("login")!="yass3705"):
        raise ValueError("Untrusted native shell-only workflow identity")

def check_steps(runid,name,required):
    packed=gh(f"actions/runs/{runid}/attempts/1/jobs?per_page=100")
    jobs=[j for j in packed["jobs"] if j["name"]==name]
    if (packed["total_count"]!=len(packed["jobs"]) or len(jobs)!=1 or jobs[0]["conclusion"]!="success"
        or not required<={s["name"] for s in jobs[0]["steps"] if s["conclusion"]=="success"}):
        raise ValueError("Incomplete native shell-only workflow proof")

def engine_state(pin,changed):
    """Compiler base and every reviewed module moved since that full build, this release included."""
    old=pin["receipt"]["sourceArtifact"]["workflow_run"]
    count=pin.get("engineReleases",1 if changed else 0)
    if type(count) is not int or not 0<=count<=len(REVIEWED_ENGINE_RELEASES) or bool(count)!=("engineBase" in pin):
        raise ValueError("Unknown engine release count")
    if changed and (not count or changed!=pinned(REVIEWED_ENGINE_RELEASES[count-1])):
        raise ValueError("Receipt is not the last reviewed engine release")
    moved={}
    for release in REVIEWED_ENGINE_RELEASES[:count]:moved.update(pinned(release))
    return (pin["engineBase"] if count else {"run":old["id"],"head":old["head_sha"]}),moved

def resolve(expected_snapshot=None,expected_deploy=None,check_archive=False):
    pin=json.loads(RECORD.read_bytes());r=pin["receipt"]
    prep,deploy=pin["prepRun"],pin["deployRun"]
    head=pin["deployHead"];old=r["sourceArtifact"]["workflow_run"]
    before=r["branchTip"];anchor=pin["rebindRevision"]
    changed=changed_engine(r) # raises unless shell-only or the exact reviewed module set
    # Exact releases may follow one another: the last full build stays the compiler base.
    base,moved=engine_state(pin,changed)
    if (r.get("schemaVersion")!=1 or not HEX40.fullmatch(base["head"])
        or r.get("publication") is not False or r.get("runtimeAssetsPreserved",0)<2
        or not all(HEX40.fullmatch(s) for s in (head,old["head_sha"],before,anchor,r["oldStableCandidateSha"]))
        or not all(HEX64.fullmatch(r[k]) for k in ("oldEngine","newEngine","newBridgeSHA","newPublicManifestSHA","candidateManifestSHA"))
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}-r"+str(prep),r["snapshotId"])
        or expected_snapshot not in (None,r["snapshotId"]) or expected_deploy not in (None,deploy)):
        raise ValueError("Unknown or inconsistent reviewed shell-only release")
    chain=[(prep,PREP,head),(deploy,DEPLOY,head),(base["run"],ORIGINAL,base["head"])]
    if moved:chain.append((old["id"],PREP,old["head_sha"]))
    for runid,workflow,h in chain:
        check_run(gh(f"actions/runs/{runid}"),runid,workflow,h)
    actual=gh(f"actions/runs/{deploy}")
    if actual["display_title"]!=f"Exact shell-only Pages handoff {prep}":
        raise ValueError("Deployment does not bind this exact preparation")
    check_steps(prep,"prepare",PREP_STEPS)
    check_steps(deploy,"deploy",DEPLOY_STEPS)
    # Verify original build used by prep, and the actual live page bytes.
    tip=live_tip();pointer,public,_=read_live(tip)
    live_manifest_raw=bytes_url(ORIGIN,"manifest.json");live_manifest=json.loads(live_manifest_raw)
    config=json.loads(bytes_url(ORIGIN,CONFIG))
    if (sha(live_manifest_raw)!=r["candidateManifestSHA"] or live_manifest["policy"]!="fail-closed"
        or live_manifest["snapshotId"]!=r["snapshotId"] or config["snapshotId"]!=r["snapshotId"]
        or config["publicDataEngine"]!=r["newEngine"] or public["engine"]!=r["newEngine"]
        or config["observedCandidateSha"]!=r["oldStableCandidateSha"]
        or config["runtimeFingerprint"]!=r["oldRuntimeFingerprint"]
        or engine_fingerprint(live_manifest)!=r["newEngine"]):
        raise ValueError("Live Pages bytes differ from reviewed shell-only release")
    files={x["path"]:x for x in live_manifest["files"]}
    if len(files)!=len(live_manifest["files"]):raise ValueError("Duplicate manifest paths")
    engine_assets=[p for p in files if p.startswith("runtime/assets/v9/") and p.endswith(".js")]
    if len(engine_assets)!=r["runtimeAssetsPreserved"]+len(changed):raise ValueError("Runtime asset count differs")
    for p in [CONFIG,INDEX,BRIDGE,*engine_assets]:
        body=bytes_url(ORIGIN,p)
        if sha(body)!=files[p]["sha256"] or len(body)!=files[p]["bytes"]:
            raise ValueError("Live shell asset differs: "+p)
    if files[BRIDGE]["sha256"]!=r["newBridgeSHA"] or sha(read(head,BRIDGE))!=r["newBridgeSHA"]:
        raise ValueError("Reviewed bridge source does not match actual live bytes")
    for p,module in moved.items():
        if files[p]["sha256"]!=module["new"] or sha(read(head,module["source"]))!=module["new"]:
            raise ValueError("Reviewed engine source does not match actual live bytes: "+p)
    # Signed data-only rebind anchored to this deployment; do not require later data bytes unchanged.
    _,old_public,_=read_live(before)
    raw=read(anchor,"data-manifest.json");bound=json.loads(raw)
    commit=gh(f"commits/{anchor}")
    if (sha(raw)!=r["newPublicManifestSHA"] or bound["engine"]!=r["newEngine"]
        or bound["snapshotId"]!=r["snapshotId"] or old_public["engine"]!=r["oldEngine"]
        or bound["files"]!=old_public["files"] or len(bound["files"])!=r["publicDataFileCount"]
        or {k:v for k,v in bound.items() if k not in ("snapshotId","engine")}!={k:v for k,v in old_public.items() if k not in ("snapshotId","engine")}
        or [f["filename"] for f in commit["files"]]!=["data-manifest.json"]
        or [p["sha"] for p in commit["parents"]]!=[before]
        or commit["commit"]["message"]!=f"Rebind exact unchanged public data to verified shell engine {deploy}"):
        raise ValueError("Exact signed engine rebind proof differs")
    cmp=gh(f"compare/{anchor}...{tip}")
    if cmp["status"] not in ("identical","ahead") or cmp["merge_base_commit"]["sha"]!=anchor:
        raise ValueError("Live data is not a descendant of the verified shell rebind")
    if check_archive:
        art=prove_artifact(gh(f"actions/runs/{prep}"),"guarded-reve-ui-handoff-not-published",
                           pin["prepArtifact"],pin["prepArtifactDigest"].removeprefix("sha256:"))
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);z=fetch_archive(art,root/"prep.zip")
            extract_original(z,root/"handoff",pin["prepArtifactDigest"].removeprefix("sha256:"))
            verified=verify_release(root/"handoff"/"v9-global-preview",root/"handoff")
            if verified!=r:raise ValueError("Actual prep artifact differs from reviewed durable record")
    if live_tip()!=tip:raise ValueError("Current data ref advanced while verifying native shell-only release")
    return {"snapshotId":r["snapshotId"],"deploymentRun":deploy,"engine":r["newEngine"],
            "engineCommit":base["head"],"stableCommit":r["oldStableCandidateSha"],
            "bridgeCommit":head,"bridgeSha256":r["newBridgeSHA"],
            "engineAssets":[{"commit":head,"source":x["source"],"sha256":x["new"]} for x in moved.values()]}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--expected-snapshot");p.add_argument("--expected-deploy",type=int)
    p.add_argument("--check-archive",action="store_true");p.add_argument("--snapshot-only",action="store_true")
    a=p.parse_args();out=resolve(a.expected_snapshot,a.expected_deploy,a.check_archive)
    print(out["snapshotId"] if a.snapshot_only else json.dumps(out,sort_keys=True))
