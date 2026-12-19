"""Resolve only exact guarded Pages deployments for periodic TCC data builds."""
import json

from prepare_reve_ui_handoff import live_tip, read_live, read
from verify_tcc_exact_pages_readonly import (ALLOWLIST, HEX40, HEX64, ORIGIN,
    PROPOSED_WRITER, REPO, bytes_url, canon, gh, sha)

REQUIRED_STEPS={
    "Check exact approvals and unchanged production anchor",
    "Deploy approved exact Pages bytes",
    "Verify official Pages hashes and select matching signed data",
}
RELEASE_PREFIX="exact-pages-release-receipts/"


def verify_durable(envelope,observed,official,job,predecessor_ok):
    receipt=envelope["receipt"]
    if (sha(canon(receipt))!=envelope["receiptSha256"] or receipt.get("version")!=1
            or receipt.get("publication") is not True or receipt.get("approvedArtifact") is not True
            or not HEX40.fullmatch(receipt.get("engineCommit",""))
            or not HEX64.fullmatch(receipt.get("siteManifestSha256",""))):
        raise ValueError("Durable exact release receipt malformed")
    if (official["id"]!=receipt["deploymentRun"] or official["path"]!=PROPOSED_WRITER
            or official["repository"]["full_name"]!=REPO or official["head_repository"]["full_name"]!=REPO
            or official["head_branch"]!="main" or official["event"]!="workflow_dispatch"
            or official["run_attempt"]!=1 or official["conclusion"]!="success"
            or job.get("name")!="cutover" or job.get("conclusion")!="success"
            or not REQUIRED_STEPS<={s["name"] for s in job["steps"] if s["conclusion"]=="success"}):
        raise ValueError("Exact Pages release has no verified official writer origin")
    anchor=receipt["resultingPointer"]
    if (not predecessor_ok or receipt["engine"]!=observed["engine"] or receipt["shell"]!=observed["shell"]
            or receipt["candidateSnapshotId"]!=observed["snapshotId"]
            or anchor["schemaVersion"]!=1 or anchor["manifestSha256"]!=receipt["publicManifestSha256"]
            or not HEX64.fullmatch(anchor["manifestSha256"]) or not HEX40.fullmatch(anchor["revision"])):
        raise ValueError("Official Pages or current signed refresh is outside exact release ancestry")
    return receipt["engineCommit"]


def resolve(expected_snapshot=None, expected_deployment=None):
    tip=live_tip()
    pointer,public,_=read_live(tip)
    shell={p:sha(bytes_url(ORIGIN,p)) for p in ALLOWLIST["assets"]}
    config_raw=bytes_url(ORIGIN,"v9-production-shell/shell-config.json")
    config=json.loads(config_raw)
    if (config["publicDataEngine"]!=public["engine"]
            or shell["v9-production-shell/shell-config.json"]!=sha(config_raw)
            or (expected_snapshot and config["snapshotId"]!=expected_snapshot)):
        raise ValueError("Pages and signed data do not name a compatible guarded engine")
    engine=config["publicDataEngine"]
    if not HEX64.fullmatch(engine):
        raise ValueError("Malformed official Pages engine")
    envelope=json.loads(read(tip,RELEASE_PREFIX+engine+".json"))
    release=envelope["receipt"]
    if expected_deployment is not None and release["deploymentRun"] != expected_deployment:
        raise ValueError("Exact receipt does not bind the selected Pages deployment")
    before=release["resultingPointer"]["revision"]
    if not HEX40.fullmatch(before):
        raise ValueError("Malformed candidate data ancestor")
    a=gh(f"compare/{before}...{tip}")
    predecessor_ok=a["status"] in {"identical","ahead"} and a["merge_base_commit"]["sha"]==before
    origin=gh(f"actions/runs/{release['deploymentRun']}")
    packed=gh(f"actions/runs/{release['deploymentRun']}/attempts/1/jobs?per_page=100")
    jobs=[j for j in packed["jobs"] if j["name"]=="cutover"]
    if len(jobs)!=1 or packed["total_count"]!=len(packed["jobs"]):
        raise ValueError("Official exact deployment job provenance incomplete")
    observed={"engine":engine,"snapshotId":config["snapshotId"],"shell":shell}
    if live_tip()!=tip:
        raise ValueError("Current public-data pointer advanced while resolving the engine")
    engine_commit=verify_durable(envelope,observed,origin,jobs[0],predecessor_ok)
    if expected_deployment is not None:
        return config["snapshotId"]
    return engine_commit


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-snapshot")
    parser.add_argument("--expected-deployment", type=int,
                        help="Return the verified served snapshot ID for this exact deployment run")
    args=parser.parse_args()
    print(resolve(args.expected_snapshot, args.expected_deployment))
