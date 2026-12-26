"""Read-only proof for a future exact TCC Pages handoff. No publish tokens, refs or API writes."""
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import urlopen
import zipfile

from package_v9_public_data import engine_fingerprint
from prepare_reve_ui_handoff import live_tip, read_live, safe

REPO="yass3705/tesla-charge-companion-production"
ORIGIN="https://yass3705.github.io/tesla-charge-companion-production/"
HEX40=re.compile(r"^[0-9a-f]{40}$")
HEX64=re.compile(r"^[0-9a-f]{64}$")
ES="runtime/data/v9/spain-reve-offers/"
PROPOSED_WRITER=".github/workflows/deploy-verified-tcc-handoff.yml"
LEGACY_WRITER=".github/workflows/deploy-v9-global-mac-preview.yml"
LEGACY_GATE=".github/workflows/deploy-exact-reve-ui-handoff.yml"
BASE={
    "run":50483344124,"head":"54ed9db9a71fbd7494b262097054e954384e1f4a",
    "branch":"qualify/final-tcc-v9-20261219","workflow":".github/workflows/qualify-combined-tcc-v9.yml",
    "site":("combined-tcc-v9-candidate-not-published",17308590001,
            "153d209542e123d3bd29a06aaa7f3a83aa7d29e0f70d4e85c838bc8e5cc1c14e"),
    "proof":("combined-tcc-v9-source-proof",17307379453,
             "db86afed9e49bb28c83abce1280c1dc73310c6f5de6a3739c9b26adcf25b949f"),
}
OVERLAY={
    "branch":"qualify/reve-one-price-rebind-20261219","head":"6a6b0badad9b2272c132271b66bd3c3300f4698d",
    "workflow":".github/workflows/qualify-reve-one-price-rebind.yml",
    "site":"tcc-v9-spain-rebind-not-published","proof":"tcc-v9-spain-rebind-proof",
    "providerRun":50483535455,"providerArtifact":17307269440,
}
ALLOWLIST={"assets":("v9-production-shell/index.html","v9-production-shell/bridge.js",
                     "v9-production-shell/shell-config.json")}


def sha(body):
    return hashlib.sha256(body).hexdigest()


def canon(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()


def gh(path):
    return json.loads(subprocess.check_output(
        ["gh","api","--method","GET",f"repos/{REPO}/{path}"],timeout=90))


def bytes_url(root,rel,pauses=(2,5,10,20)):
    """Read-only GET. A passing server error (5xx) of GitHub is asked again; any other answer is final."""
    for pause in (*pauses,None):
        try:
            with urlopen(root+safe(rel).as_posix(),timeout=45) as stream:
                return stream.read(20*1024*1024+1)
        except HTTPError as error:
            if error.code<500 or pause is None:raise
            time.sleep(pause)


def only(names,suffix):
    hits=[name for name in names if name==suffix or name.endswith("/"+suffix)]
    if len(hits)!=1:
        raise ValueError(f"Exact unique {suffix} required")
    return hits[0]


def verify_ci(run, inputs):
    if (run["id"]!=inputs["run"] or run["head_sha"]!=inputs["head"] or run["head_branch"]!=inputs["branch"]
            or run["path"]!=inputs["workflow"] or run["event"]!="pull_request" or run["run_attempt"]!=1
            or run["status"]!="completed" or run["conclusion"]!="success"
            or run["repository"]["full_name"]!=REPO or run["head_repository"]["full_name"]!=REPO):
        raise ValueError("Untrusted qualification CI")
    return run


def archives(run):
    bundle=gh(f"actions/runs/{run}/artifacts?per_page=50")
    if bundle["total_count"]!=len(bundle["artifacts"]):
        raise ValueError("Incomplete Actions artifact listing")
    return bundle["artifacts"]


def fetch_archive(metadata,out):
    with out.open("xb") as f:
        subprocess.run(["gh","api","--method","GET",f"repos/{REPO}/actions/artifacts/{metadata['id']}/zip"],
                       stdout=f,check=True,timeout=140)
    with out.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    if digest!=metadata["digest"].removeprefix("sha256:") or out.stat().st_size!=metadata["size_in_bytes"]:
        raise ValueError("Qualification archive size/digest mismatch")
    return out


def prove_artifact(run,name,known_id=None,known_digest=None):
    rows=[a for a in archives(run["id"]) if a.get("name")==name]
    if len(rows)!=1:
        raise ValueError("Expected one exact qualified artifact")
    row=rows[0]
    rk=row["workflow_run"]
    if (row["expired"] is not False or rk["id"]!=run["id"] or rk["head_sha"]!=run["head_sha"]
            or rk["head_branch"]!=run["head_branch"]
            or not HEX64.fullmatch(row["digest"].removeprefix("sha256:"))
            or (known_id is not None and row["id"]!=known_id)
            or (known_digest is not None and row["digest"]!="sha256:"+known_digest)):
        raise ValueError("Qualification artifact identity, digest or retention mismatch")
    return row


def verify_layout(z):
    members=[m for m in z.infolist() if not m.is_dir()]
    if (len(members)>6500 or len({m.filename for m in members})!=len(members)
            or sum(m.file_size for m in members)>2*1024**3
            or any(stat.S_ISLNK(m.external_attr>>16) for m in members)):
        raise ValueError("Unexpected qualification archive shape")
    for m in members:
        safe(m.filename)
    return {m.filename:m for m in members}


def verify_candidate(sitezip,proofzip,proof_file):
    with zipfile.ZipFile(sitezip) as z, zipfile.ZipFile(proofzip) as p:
        members=verify_layout(z)
        proof_names=verify_layout(p)
        build_raw=z.read("manifest.json")
        build=json.loads(build_raw)
        index={row["path"]:row for row in build["files"]}
        if (len(index)!=len(build["files"]) or set(index)|{"manifest.json"}!=set(members)
                or build["fileCount"]!=len(index) or build["policy"]!="fail-closed"
                or sum(row["bytes"] for row in build["files"])!=build["bytes"]):
            raise ValueError("Qualification bundle file index mismatch")
        for path,row in index.items():
            with z.open(path) as stream:
                digest=hashlib.file_digest(stream,"sha256").hexdigest()
            if digest!=row["sha256"] or members[path].file_size!=row["bytes"]:
                raise ValueError("Unverified exact Pages file: "+path)
        public_raw=p.read(only(proof_names,"data-manifest.json"))
        public=json.loads(public_raw)
        receipt=json.loads(p.read(only(proof_names,proof_file)))
        shell=json.loads(z.read("v9-production-shell/shell-config.json"))
        engine=engine_fingerprint(build)
        if (receipt["publication"] is not False or engine!=public["engine"] or engine!=shell["publicDataEngine"]
                or receipt["candidateManifestSha256"]!=sha(build_raw)
                or receipt.get("candidatePublicManifestSha256",receipt.get("publicManifestSha256"))!=sha(public_raw)
                or any(index.get(k,{}).get("sha256")!=v for k,v in public["files"].items())):
            raise ValueError("Site, public package, and qualification receipt disagree")
        return {"siteManifestSha256":sha(build_raw),"publicManifestSha256":sha(public_raw),"engine":engine,
                "snapshotId":shell["snapshotId"],"siteFiles":{k:r["sha256"] for k,r in index.items()},
                "publicFiles":public["files"],"shellFiles":{k:index[k]["sha256"] for k in ALLOWLIST["assets"]},
                "receipt":receipt,"reveOverlay":public["reveOverlay"]}


def validate_overlay(base,overlay):
    difference={k for k in base["publicFiles"] if base["publicFiles"][k]!=overlay["publicFiles"].get(k)}
    full_difference={k for k in base["siteFiles"] if base["siteFiles"][k]!=overlay["siteFiles"].get(k)}
    r=overlay["receipt"]
    if (overlay["engine"]!=base["engine"] or overlay["shellFiles"]!=base["shellFiles"]
            or overlay["snapshotId"]!=base["snapshotId"] or set(overlay["siteFiles"])!=set(base["siteFiles"])
            or set(overlay["publicFiles"])!=set(base["publicFiles"]) or difference!=full_difference
            or sorted(difference)!=sorted(r["changedFiles"]) or len(difference)!=2
            or not all(k.startswith(ES) for k in difference)
            or r["previous"]!=base["reveOverlay"] or r["next"]!=overlay["reveOverlay"]
            or r["sourceRun"]!=OVERLAY["providerRun"] or r["sourceArtifact"]!=OVERLAY["providerArtifact"]
            or r["beforeManifestSha256"]!=base["siteManifestSha256"]
            or r["qualification"]["offersBefore"]!=r["qualification"]["offersAfter"]
            or r["qualification"]["counts"]["material_updated"]!=1):
        raise ValueError("Optional Spain-only child exceeds qualified scope")
    return sorted(difference)


def approved_future_resolver(receipt,digest,official_run,observed):
    """Inactive compatibility contract: no deployment happened, and no credentials are used.

    The receipt hash must originate in the exact trusted deployment job's artifact;
    a qualification receipt or a caller-supplied digest by itself cannot authorize refresh.
    """
    if not HEX64.fullmatch(digest) or sha(canon(receipt))!=digest:
        raise ValueError("Handoff receipt integrity failure")
    if (official_run.get("repository")!=REPO or official_run.get("path")!=PROPOSED_WRITER
            or official_run.get("branch")!="main" or official_run.get("event")!="workflow_dispatch"
            or official_run.get("attempt")!=1 or official_run.get("conclusion")!="success"
            or official_run.get("deployedJob") is not True
            or official_run.get("signedReceiptDigest")!=digest
            or receipt.get("publication") is not True or receipt.get("deploymentRun")!=official_run.get("id")
            or receipt.get("approvedArtifact") is not True):
        raise ValueError("No exact authorized official release provenance")
    if (not HEX40.fullmatch(receipt.get("engineCommit",""))
            or not HEX64.fullmatch(receipt.get("engine",""))
            or observed.get("shell")!=receipt.get("shell")
            or observed.get("pointer")!=receipt.get("resultingPointer")
            or observed.get("engine")!=receipt.get("engine")
            or set(receipt.get("shell",{}))!=set(ALLOWLIST["assets"])
            or receipt.get("resultingPointer",{}).get("manifestSha256")!=receipt.get("publicManifestSha256")
            or not HEX64.fullmatch(receipt.get("siteManifestSha256",""))
            or not HEX64.fullmatch(receipt.get("publicManifestSha256",""))):
        raise ValueError("Official Pages or signed data differs from the attested scope")
    return receipt["engineCommit"]


def live_anchor():
    tip=live_tip()
    pointer,public,_=read_live(tip)
    shell={k:sha(bytes_url(ORIGIN,k)) for k in ALLOWLIST["assets"]}
    config=json.loads(bytes_url(ORIGIN,"v9-production-shell/shell-config.json"))
    m=re.fullmatch(r"\d{4}-\d{2}-\d{2}-r(\d+)",config.get("snapshotId",""))
    if not m or config.get("publicDataEngine")!=public["engine"]:
        raise ValueError("Live Pages engine and signed public bytes are incompatible")
    worker=gh(f"actions/runs/{m.group(1)}")
    if (worker["repository"]["full_name"]!=REPO or worker["path"]!=LEGACY_WRITER
            or worker["event"]!="workflow_dispatch" or worker["head_branch"]!="main"):
        raise ValueError("Unexpected origin of the current production shell")
    legacy=gh("actions/runs/50411484641")
    jobs=gh("actions/runs/50411484641/jobs?per_page=100")
    if (legacy["path"]!=LEGACY_GATE or legacy["head_branch"]!="main" or legacy["event"]!="workflow_dispatch"
            or legacy["display_title"]!=f"Guarded Pages handoff from {m.group(1)}"
            or legacy["head_sha"]!=worker["head_sha"] or legacy["conclusion"]!="success"
            or not any(job["name"]=="deploy" and job["conclusion"]=="success"
                       and any(step["name"]=="Verify live shell bytes and engine" and step["conclusion"]=="success"
                               for step in job["steps"]) for job in jobs["jobs"])):
        raise ValueError("Failed to prove current official Pages guard")
    return {"branchTip":tip,"pointer":pointer,"engine":public["engine"],"shell":shell,
            "snapshotId":config["snapshotId"],"resolver":{"mode":"currently_active_legacy_guard",
            "engineSource":worker["head_sha"],"preparationRun":worker["id"],"deploymentRun":legacy["id"]}}


def resolve_optional_overlay():
    body=gh(f"actions/runs?branch={OVERLAY['branch'].replace('/','%2F')}&event=pull_request&per_page=30")
    rows=[r for r in body["workflow_runs"] if r["head_sha"]==OVERLAY["head"]
          and r["path"]==OVERLAY["workflow"] and r["conclusion"]=="success"]
    if not rows:
        return None
    if len(rows)!=1:
        raise ValueError("Exact overlay receipt ambiguity")
    run=rows[0]
    pin={**OVERLAY,"run":run["id"]}
    ci=verify_ci(run,pin)
    return ci,prove_artifact(ci,OVERLAY["site"]),prove_artifact(ci,OVERLAY["proof"])


def prepare(work):
    work.mkdir(parents=True)
    live=live_anchor()
    base_ci=verify_ci(gh(f"actions/runs/{BASE['run']}"),BASE)
    base_site=prove_artifact(base_ci,*BASE["site"])
    base_proof=prove_artifact(base_ci,*BASE["proof"])
    base=verify_candidate(fetch_archive(base_site,work/"base-site.zip"),
                          fetch_archive(base_proof,work/"base-proof.zip"),"candidate-sources.json")
    if (base["receipt"]["base"]["branchTip"]!=live["branchTip"]
            or base["receipt"]["base"]["pointer"]!=live["pointer"]
            or base["receipt"]["base"]["servedEngine"]!=live["engine"]):
        raise ValueError("Current production changed since base qualification")
    result={"version":1,"publication":False,"readOnly":True,"live":live,
            "base":{"run":base_ci["id"],"head":base_ci["head_sha"],"siteArtifact":base_site["id"],
                    "siteArtifactSha256":base_site["digest"],"expiresAt":base_site["expires_at"],
                    "siteManifestSha256":base["siteManifestSha256"],"publicManifestSha256":base["publicManifestSha256"],
                    "engine":base["engine"],"shell":base["shellFiles"],"reveOverlay":base["reveOverlay"]},
            "overlay":{"state":"not_yet_qualified"},
            "cutoff":{"carrefourElectraObservationDay":"2026-12-19","timeZone":"Europe/Paris",
                      "durableTariff":False,"sourceFreshnessMustBeRecheckedBeforeAnApprovedPublish":True},
            "automaticRefresh":{"currentResolverUnaffected":True,
                "compatibleExactReleaseWorkflowExists":False,"newOfficialReceiptNeeded":True,
                "transition":"Exact local Pages bytes are the fallback until its new engine matches the signed data pointer; do not activate any publisher from this proof."}}
    candidate=resolve_optional_overlay()
    if candidate is not None:
        ci,site,proof=candidate
        overlay=verify_candidate(fetch_archive(site,work/"overlay-site.zip"),
                                fetch_archive(proof,work/"overlay-proof.zip"),"reve-one-price-proof.json")
        result["overlay"]={"state":"qualified_spain_only","run":ci["id"],"head":ci["head_sha"],
                            "siteArtifact":site["id"],"siteArtifactSha256":site["digest"],
                            "expiresAt":site["expires_at"],"siteManifestSha256":overlay["siteManifestSha256"],
                            "publicManifestSha256":overlay["publicManifestSha256"],"engine":overlay["engine"],
                            "shell":overlay["shellFiles"],"reveOverlay":overlay["reveOverlay"],
                            "cutoff":overlay["receipt"]["sourceAt"],"changedFiles":validate_overlay(base,overlay)}
    if live_tip()!=live["branchTip"] or any(sha(bytes_url(ORIGIN,p))!=digest for p,digest in live["shell"].items()):
        raise ValueError("Production anchor advanced during read-only preflight")
    document=canon(result)
    (work/"exact-pages-readonly-preflight.json").write_bytes(document)
    print(canon({"receiptSha256":sha(document),"result":result}).decode())


def read_current_config(live):
    data=bytes_url(ORIGIN,"v9-production-shell/shell-config.json")
    if sha(data)!=live["shell"]["v9-production-shell/shell-config.json"]:
        raise ValueError("Official Pages shell advanced")
    return data


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    prepare(parser.parse_args().out)
