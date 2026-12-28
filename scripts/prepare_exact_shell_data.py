#!/usr/bin/env python3
"""Prepare an exact TCC release from the currently served artifact.

Every public data byte is preserved from the latest signed public-data parent.
Two scopes only: a new shell bridge, or the runtime modules listed in
REVIEWED_ENGINE_ASSETS, each pinned to its exact served and reviewed bytes.
Nothing is rebuilt, and the engine identity is recomputed because it covers
these files. This command never publishes.
"""
import argparse
import copy
import hashlib
import json
import pathlib
import re
import shutil
import stat
import zipfile
from covered_countries import COVERED
from package_v9_public_data import include,engine_fingerprint
from verify_candidate_manifest import main as verify_candidate

HEX40=re.compile(r"[0-9a-f]{40}")
HEX64=re.compile(r"[0-9a-f]{64}")
BRIDGE="v9-production-shell/bridge.js"
CONFIG="v9-production-shell/shell-config.json"
INDEX="v9-production-shell/index.html"
SHELL_SCOPE="all_current_public_data_exact_shell_only"
ENGINE_SCOPE="all_current_public_data_exact_reviewed_engine_only"
# Served path -> source path in this repository, served SHA-256, reviewed SHA-256.
# One set per engine release, oldest first (PR 301, the session ceiling, the ordered price list,
# the group loader, then the ceiling of a time fee due between two hours).
REVIEWED_ENGINE_RELEASES=({
 "runtime/assets/v9/data-engine.js":("runtime-overrides/assets/v9/data-engine.js",
  "e58718d0f4d3f6daf79bd8012f7003117a793d8cdde9a02f2e6597d8dca582f2","325dcca1d63a6d1c79af527f519fb64a9c3769e2fe7329efb4b31ffeef063163"),
 "runtime/assets/v9/adapters/direct-offers.js":("runtime-overrides/assets/v9/adapters/direct-offers.js",
  "fce3ba983150edc68a58bb753bdbbc5c58d59c95bc7396b7549e8b5cc2bacb2a","5107738d4c30f96e7525149bad84682a744f62d5683d0d7a7f4c68ae84002c4c"),
 "runtime/assets/v9/browser-loaders.js":("runtime-owned/assets/v9/browser-loaders.js",
  "9fa5e0d6d4e47f140b827275b9069d138c1ddbd87ec222109101c69f569dff54","9ef36f609998060f0d656f80ac9cd67c4fe0be65e8d50492cf4fa3d327bdeb2b"),
},{
 "runtime/assets/v9/pricing-engine.js":("runtime-overrides/assets/v9/pricing-engine.js",
  "fb08ae28be4a897a1585f9e7a6a46bec4ab158f94b1370eec42c9136c8848e2c","4b38aa875397a41fafe4f1c384734c529a0d7f797bc02e4d626729a0bfe77c58"),
},{
 "runtime/assets/v9/pricing-engine.js":("runtime-overrides/assets/v9/pricing-engine.js",
  "4b38aa875397a41fafe4f1c384734c529a0d7f797bc02e4d626729a0bfe77c58","b9d4a4fb8486d892392697cc48b3f35868bf46e176edf3c8f2a060b4aaaa9662"),
 "runtime/assets/v9/session-engine.js":("runtime-overrides/assets/v9/session-engine.js",
  "71c421f877987b9e3999074fa3c7e6da4ef685f2966352ea95890c871201c9e8","90500b6a1329223be6f0dd6e35baa13ac4e3f7ec377bc7fbc0936548005c3c4f"),
},{
 "runtime/assets/v9/production-loader-extension.js":("runtime-overrides/assets/v9/production-loader-extension.js",
  "d5ee0598d7443224821ba953f1d7dfab8ca0fd83ec4e4d0c3e7652681f8ca736","fb5ec159239a7bbe81cc7ad64b3bb1ff0960f7879959c87dffd3f2020f305176"),
},{
 "runtime/assets/v9/pricing-engine.js":("runtime-overrides/assets/v9/pricing-engine.js",
  "b9d4a4fb8486d892392697cc48b3f35868bf46e176edf3c8f2a060b4aaaa9662","a61570bb390e23f8b5169ed55e20fecfe30323d64266f9e0d3cd1dfe64d38624"),
},{
 "runtime/assets/v9/session-engine.js":("runtime-overrides/assets/v9/session-engine.js",
  "90500b6a1329223be6f0dd6e35baa13ac4e3f7ec377bc7fbc0936548005c3c4f","c4801c411dadfe0f9b4a271f5d1818c08c020205c4c26878b6da4d175f301661"),
 "runtime/assets/v9/adapters/uk-open-feeds.js":("runtime-overrides/assets/v9/adapters/uk-open-feeds.js",
  "7e7e1ad144b374844522f5d34f7c294c0a609099cc232eccac82eb627113ae42","e27da4184e13854a7c50dbdaff12fec3ac9dd88a5e8e31ca80b8a74ae58e8681"),
},{
 "runtime/assets/v9/pricing-engine.js":("runtime-overrides/assets/v9/pricing-engine.js",
  "a61570bb390e23f8b5169ed55e20fecfe30323d64266f9e0d3cd1dfe64d38624","36655a2c79e15ef994f1089829dcdda21b0c345d001b7d29eb3997691b016b9f"),
 "runtime/assets/v9/session-engine.js":("runtime-overrides/assets/v9/session-engine.js",
  "c4801c411dadfe0f9b4a271f5d1818c08c020205c4c26878b6da4d175f301661","bf14e39cdb4cf5dbb697076692fbc5e4da81074db7d1d1a7902b3d80aba8e668"),
},{
 "runtime/assets/v9/pricing-engine.js":("runtime-overrides/assets/v9/pricing-engine.js",
  "36655a2c79e15ef994f1089829dcdda21b0c345d001b7d29eb3997691b016b9f","5ab2eca6cde059576495008fa8d12334cfae7e1500e1b3b22d2193560326b9be"),
})
# The release being prepared.
REVIEWED_ENGINE_ASSETS=REVIEWED_ENGINE_RELEASES[-1]
MANIFEST="manifest.json"
CONTRACT="runtime-contract.json"
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(obj):return (json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()
def checked_path(root,name):
    p=root/name
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9._/-]+",name) or any(x in (".","..","") for x in name.split("/")) or not p.resolve().is_relative_to(root.resolve()) or p.is_symlink():raise ValueError("unsafe path")
    return p
def filehash(path):
    if path.is_symlink() or not path.is_file():raise ValueError("missing or unsafe file")
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def load(path):return json.loads(path.read_bytes())
def rows(manifest):
    indexed={r["path"]:r for r in manifest["files"]}
    if len(indexed)!=len(manifest["files"]):raise ValueError("duplicate manifest path")
    return indexed

def extract_original(archive,dest,expected):
    if filehash(archive)!=expected:raise ValueError("retained source artifact SHA differs")
    dest.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        records=z.infolist();names=set()
        if len(records)>20000 or sum(x.file_size for x in records)>2*1024**3:raise ValueError("source archive limits")
        for entry in records:
            name=entry.filename;path=pathlib.PurePosixPath(name)
            if name in names or path.is_absolute() or ".." in path.parts or "\\" in name or not path.parts or path.parts[0] not in ("v9-global-preview","reve-ui-handoff.json","shell-only-receipt.json","public-data-rebind.json","source-manifest.json") or stat.S_ISLNK(entry.external_attr>>16):
                raise ValueError("unexpected source artifact entry")
            names.add(name)
        z.extractall(dest) # ZipFile verifies entry CRC while extracting
    return dest/"v9-global-preview"

def bind_current(public,tip):
    pointer=load(public/"current.json");raw=(public/"data-manifest.json").read_bytes()
    if not HEX40.fullmatch(tip) or pointer.get("schemaVersion")!=1 or not HEX40.fullmatch(str(pointer.get("revision"))) or sha(raw)!=pointer.get("manifestSha256"):
        raise ValueError("current data pointer mismatch")
    manifest=json.loads(raw)
    if manifest.get("schemaVersion")!=1 or not HEX64.fullmatch(str(manifest.get("engine"))) or not manifest.get("files"):
        raise ValueError("invalid signed data manifest")
    for p,d in manifest["files"].items():
        if not include(p) or not HEX64.fullmatch(d) or filehash(checked_path(public,p))!=d:
            raise ValueError("signed public data bytes differ: "+p)
    return pointer,manifest

def pinned(release):return {p:{"source":s,"old":o,"new":n} for p,(s,o,n) in release.items()}
def changed_engine(receipt):
    """Exact reviewed module set of this receipt; empty for a shell-only release."""
    changed=receipt.get("changedRuntimeAssets",{})
    if receipt.get("scope")==SHELL_SCOPE and not changed:return {}
    if receipt.get("scope")!=ENGINE_SCOPE or changed not in [pinned(x) for x in (*REVIEWED_ENGINE_RELEASES,REVIEWED_ENGINE_ASSETS)]:
        raise ValueError("release scope is not the exact reviewed engine set")
    return changed

def verify_release(candidate,out):
    verify_candidate(candidate)
    receipt=load(out/"shell-only-receipt.json");rebind=load(out/"public-data-rebind.json")
    old=load(out/"source-manifest.json");manifest=load(candidate/MANIFEST);old_rows=rows(old);new_rows=rows(manifest)
    if sha((out/"source-manifest.json").read_bytes())!=receipt["oldSiteManifestSHA"] or sha((candidate/MANIFEST).read_bytes())!=receipt["candidateManifestSHA"]:
        raise ValueError("site manifest receipt mismatch")
    config=load(candidate/CONFIG)
    if engine_fingerprint(manifest)!=receipt["newEngine"] or config["publicDataEngine"]!=receipt["newEngine"] or config["snapshotId"]!=receipt["snapshotId"]:
        raise ValueError("new shell engine mismatch")
    if sha((out/"public-data-rebind.json").read_bytes())!=receipt["newPublicManifestSHA"] or rebind["engine"]!=receipt["newEngine"] or rebind["snapshotId"]!=receipt["snapshotId"]:
        raise ValueError("new public-data engine receipt")
    data={p:r["sha256"] for p,r in new_rows.items() if include(p)}
    if data!=rebind["files"] or sha(dump(data))!=receipt["exactPublicFilesSHA"] or any(filehash(checked_path(candidate,p))!=d for p,d in data.items()):
        raise ValueError("candidate data is not the exact signed public set")
    changed=changed_engine(receipt)
    if changed and new_rows[BRIDGE]!=old_rows[BRIDGE]:raise ValueError("engine release also changed the bridge")
    for p,pin in changed.items():
        if old_rows[p]["sha256"]!=pin["old"] or new_rows[p]["sha256"]!=pin["new"] or filehash(checked_path(candidate,p))!=pin["new"]:
            raise ValueError("engine module differs from its reviewed bytes: "+p)
    # Except shell metadata, the bridge or reviewed modules, and the exact signed public data:
    # the complete previously deployed artifact is byte-for-byte unchanged.
    preserved=lambda indexed:{p:r for p,r in indexed.items() if not include(p) and p not in (BRIDGE,CONFIG,CONTRACT) and p not in changed}
    if preserved(old_rows)!=preserved(new_rows):raise ValueError("unexpected nondata shell/runtime mutation")
    runtime=lambda indexed:{p:r["sha256"] for p,r in indexed.items() if p.startswith("runtime/assets/v9/") and p.endswith(".js") and p not in changed}
    if runtime(old_rows)!=runtime(new_rows) or sha(dump(runtime(new_rows)))!=receipt["unchangedRuntimeAssetSHA"]:
        raise ValueError("runtime JavaScript changed")
    return receipt

def interrupted(handoff,live,data_engine):
    """Release whose site is served while the signed data still names the engine before it.

    The site was deployed but another publication moved the data before the last step.
    Returns nothing when no such release is waiting: site and data agree.
    """
    path=handoff/"shell-only-receipt.json"
    served=load(live/CONFIG)["publicDataEngine"]
    if served==data_engine:return None
    if not path.is_file():raise ValueError("current shell and public data engine diverge")
    receipt=verify_release(handoff/"v9-global-preview",handoff)
    if receipt["newEngine"]!=served or receipt["oldEngine"]!=data_engine:raise ValueError("served site is not one step ahead of the signed data")
    for p in (MANIFEST,CONFIG,INDEX,BRIDGE):
        if filehash(checked_path(handoff/"v9-global-preview",p))!=filehash(checked_path(live,p)):raise ValueError("retained artifact not equal to currently served bytes: "+p)
    run=int(receipt["snapshotId"].rsplit("-r",1)[1])
    return {"prepRun":run,"siteManifestSHA":receipt["candidateManifestSHA"],
        "shellHashes":{p:filehash(live/p) for p in (CONFIG,INDEX,BRIDGE)},"sourceArtifact":receipt["sourceArtifact"]}

def prepare(original,public,live,bridge,snapshot,tip,source_receipt,out,engine_root=None,resumed=None):
    """`resumed`: the interrupted release served now; it is prepared again from its own source, on today's data."""
    verify_candidate(original)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-r\d+",snapshot):raise ValueError("snapshot identity")
    if resumed and source_receipt!=resumed["sourceArtifact"]:raise ValueError("not the source of the interrupted release")
    for p in () if resumed else (MANIFEST,CONFIG,INDEX,BRIDGE):
        if filehash(checked_path(original,p))!=filehash(checked_path(live,p)):
            raise ValueError("retained artifact not equal to currently served bytes: "+p)
    old=load(original/MANIFEST);old_config=load(original/CONFIG)
    old_engine=engine_fingerprint(old)
    if old_engine!=old_config["publicDataEngine"] or old.get("snapshotId")!=old_config["snapshotId"]:
        raise ValueError("old shell engine/version mismatch")
    pointer,live_data=bind_current(public,tip)
    if live_data["engine"]!=old_engine:raise ValueError("current shell and public data engine diverge")
    out.mkdir(parents=True,exist_ok=False)
    candidate=out/"v9-global-preview";shutil.copytree(original,candidate)
    manifest=copy.deepcopy(old);indexed=rows(manifest)
    # Copy exactly all signed public files; remove stale candidate-only public
    # paths. No subset carry, no regenerated tariff, no new private source.
    for p in set(indexed)-set(live_data["files"]):
        if include(p):
            checked_path(candidate,p).unlink()
            del indexed[p]
    for p,d in live_data["files"].items():
        src=checked_path(public,p);dest=checked_path(candidate,p)
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists() or filehash(dest)!=d:shutil.copyfile(src,dest)
        if filehash(dest)!=d:raise ValueError("copy failed")
        indexed[p]={"path":p,"bytes":dest.stat().st_size,"sha256":d}
    def replace(name,data):
        dest=checked_path(candidate,name);dest.write_bytes(data)
        indexed[name]={"path":name,"bytes":len(data),"sha256":sha(data)}
    bridge_bytes=bridge.read_bytes()
    changed={}
    if engine_root is None:
        if sha(bridge_bytes)==indexed[BRIDGE]["sha256"]:raise ValueError("no new bridge")
    elif sha(bridge_bytes)!=indexed[BRIDGE]["sha256"]:raise ValueError("engine release must keep the served bridge")
    if b"guardElectraDirectCongestion" not in bridge_bytes or b"partitionElectraDirectPdcGroups" not in bridge_bytes:
        raise ValueError("exact qualified shell guard absent")
    if engine_root is None:replace(BRIDGE,bridge_bytes)
    else:
        for p,(source,before,after) in REVIEWED_ENGINE_ASSETS.items():
            module=checked_path(engine_root,source).read_bytes()
            if indexed[p]["sha256"]!=before or sha(module)!=after:raise ValueError("engine module differs from its reviewed bytes: "+p)
            replace(p,module);changed[p]={"source":source,"old":before,"new":after}
    manifest["snapshotId"]=snapshot;manifest["files"]=list(indexed.values())
    new_engine=engine_fingerprint(manifest)
    if new_engine==old_engine:raise ValueError("shell engine fingerprint unchanged")
    config={**old_config,"snapshotId":snapshot,"publicDataEngine":new_engine,"engineScopeCountries":list(COVERED)}
    replace(CONFIG,dump(config))
    # Runtime contract is descriptive release metadata; runtime modules and
    # the pinned stable candidate/runtimeFingerprint stay byte-identical.
    if CONTRACT in indexed:
        contract=load(candidate/CONTRACT)
        if contract.get("snapshotId")==old_config["snapshotId"]:
            replace(CONTRACT,dump({**contract,"snapshotId":snapshot,
                **({"deployment":{**contract["deployment"],"engineScopeCountries":list(COVERED)}} if "deployment" in contract else {})}))
    manifest["files"]=list(indexed.values());manifest["fileCount"]=len(indexed)
    manifest["bytes"]=sum(r["bytes"] for r in indexed.values())
    (candidate/MANIFEST).write_bytes(dump(manifest))
    rebind={**live_data,"snapshotId":snapshot,"engine":new_engine}
    (out/"public-data-rebind.json").write_bytes(dump(rebind))
    shutil.copyfile(original/MANIFEST,out/"source-manifest.json")
    runtime={p:r["sha256"] for p,r in indexed.items() if p.startswith("runtime/assets/v9/") and p.endswith(".js") and p not in changed}
    receipt={"schemaVersion":1,"scope":ENGINE_SCOPE if changed else SHELL_SCOPE,"publication":False,
        "snapshotId":snapshot,"sourceArtifact":source_receipt,"branchTip":tip,"pointer":pointer,
        "oldEngine":old_engine,"newEngine":new_engine,"oldSiteManifestSHA":filehash(original/MANIFEST),
        "oldShellHashes":{p:filehash(original/p) for p in (CONFIG,INDEX,BRIDGE)},
        "candidateManifestSHA":filehash(candidate/MANIFEST),"newPublicManifestSHA":filehash(out/"public-data-rebind.json"),
        "exactPublicFilesSHA":sha(dump(live_data["files"])),"publicDataFileCount":len(live_data["files"]),
        "unchangedRuntimeAssetSHA":sha(dump(runtime)),"runtimeAssetsPreserved":len(runtime),
        **({"changedRuntimeAssets":changed} if changed else {}),
        **({"resumed":{k:resumed[k] for k in ("prepRun","siteManifestSHA","shellHashes")}} if resumed else {}),
        "newBridgeSHA":sha(bridge_bytes),
        "oldStableCandidateSha":old_config.get("observedCandidateSha"),"oldRuntimeFingerprint":old_config.get("runtimeFingerprint")}
    (out/"shell-only-receipt.json").write_bytes(dump(receipt))
    return verify_release(candidate,out)

def verify_current(public,tip,out):
    receipt=load(out/"shell-only-receipt.json")
    pointer,manifest=bind_current(public,tip)
    rebind=load(out/"public-data-rebind.json")
    if receipt["branchTip"]!=tip or receipt["pointer"]!=pointer or manifest["engine"]!=receipt["oldEngine"] or manifest["files"]!=rebind["files"]:
        raise ValueError("current signed data advanced, repeat prep")
    if {k:v for k,v in manifest.items() if k not in ("snapshotId","engine")}!={k:v for k,v in rebind.items() if k not in ("snapshotId","engine")}:
        raise ValueError("data rebind changes non-engine metadata")
    return receipt

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("extract","prepare","verify","check-current","interrupted"))
    parser.add_argument("--archive",type=pathlib.Path);parser.add_argument("--archive-sha")
    parser.add_argument("--original",type=pathlib.Path);parser.add_argument("--public",type=pathlib.Path);parser.add_argument("--live",type=pathlib.Path)
    parser.add_argument("--bridge",type=pathlib.Path);parser.add_argument("--snapshot");parser.add_argument("--tip")
    parser.add_argument("--source-artifact",type=pathlib.Path);parser.add_argument("--engine-root",type=pathlib.Path);parser.add_argument("--resumed",type=pathlib.Path);parser.add_argument("--out",type=pathlib.Path,required=True)
    a=parser.parse_args()
    if a.mode=="extract":extract_original(a.archive,a.out,a.archive_sha)
    elif a.mode=="prepare":print(json.dumps(prepare(a.original,a.public,a.live,a.bridge,a.snapshot,a.tip,load(a.source_artifact),a.out,a.engine_root,load(a.resumed) if a.resumed else None),sort_keys=True))
    elif a.mode=="interrupted":print(json.dumps(interrupted(a.out,a.live,load(a.public/"data-manifest.json")["engine"]),sort_keys=True))
    elif a.mode=="verify":print(json.dumps(verify_release(a.out/"v9-global-preview",a.out),sort_keys=True))
    else:print(json.dumps(verify_current(a.public,a.tip,a.out),sort_keys=True))
if __name__=="__main__":main()
