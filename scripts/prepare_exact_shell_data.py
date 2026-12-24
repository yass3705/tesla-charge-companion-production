#!/usr/bin/env python3
"""Prepare an exact shell-only TCC release from the currently served artifact.

Every public data byte is preserved from the latest signed public-data parent.
No runtime JS is rebuilt, and the engine identity is recomputed because it
includes the shell bridge. This command never publishes.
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
from package_v9_public_data import include,engine_fingerprint
from verify_candidate_manifest import main as verify_candidate

HEX40=re.compile(r"[0-9a-f]{40}")
HEX64=re.compile(r"[0-9a-f]{64}")
BRIDGE="v9-production-shell/bridge.js"
CONFIG="v9-production-shell/shell-config.json"
INDEX="v9-production-shell/index.html"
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
    # Except shell metadata, the bridge, and the exact signed public data:
    # the complete previously deployed artifact is byte-for-byte unchanged.
    preserved=lambda indexed:{p:r for p,r in indexed.items() if not include(p) and p not in (BRIDGE,CONFIG,CONTRACT)}
    if preserved(old_rows)!=preserved(new_rows):raise ValueError("unexpected nondata shell/runtime mutation")
    runtime=lambda indexed:{p:r["sha256"] for p,r in indexed.items() if p.startswith("runtime/assets/v9/") and p.endswith(".js")}
    if runtime(old_rows)!=runtime(new_rows) or sha(dump(runtime(new_rows)))!=receipt["unchangedRuntimeAssetSHA"]:
        raise ValueError("runtime JavaScript changed")
    return receipt

def prepare(original,public,live,bridge,snapshot,tip,source_receipt,out):
    verify_candidate(original)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-r\d+",snapshot):raise ValueError("snapshot identity")
    for p in (MANIFEST,CONFIG,INDEX,BRIDGE):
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
    if sha(bridge_bytes)==indexed[BRIDGE]["sha256"]:raise ValueError("no new bridge")
    if b"guardElectraDirectCongestion" not in bridge_bytes or b"partitionElectraDirectPdcGroups" not in bridge_bytes:
        raise ValueError("exact qualified shell guard absent")
    replace(BRIDGE,bridge_bytes)
    manifest["snapshotId"]=snapshot;manifest["files"]=list(indexed.values())
    new_engine=engine_fingerprint(manifest)
    if new_engine==old_engine:raise ValueError("shell engine fingerprint unchanged")
    config={**old_config,"snapshotId":snapshot,"publicDataEngine":new_engine}
    replace(CONFIG,dump(config))
    # Runtime contract is descriptive release metadata; runtime modules and
    # the pinned stable candidate/runtimeFingerprint stay byte-identical.
    if CONTRACT in indexed:
        contract=load(candidate/CONTRACT)
        if contract.get("snapshotId")==old_config["snapshotId"]:
            replace(CONTRACT,dump({**contract,"snapshotId":snapshot}))
    manifest["files"]=list(indexed.values());manifest["fileCount"]=len(indexed)
    manifest["bytes"]=sum(r["bytes"] for r in indexed.values())
    (candidate/MANIFEST).write_bytes(dump(manifest))
    rebind={**live_data,"snapshotId":snapshot,"engine":new_engine}
    (out/"public-data-rebind.json").write_bytes(dump(rebind))
    shutil.copyfile(original/MANIFEST,out/"source-manifest.json")
    runtime={p:r["sha256"] for p,r in indexed.items() if p.startswith("runtime/assets/v9/") and p.endswith(".js")}
    receipt={"schemaVersion":1,"scope":"all_current_public_data_exact_shell_only","publication":False,
        "snapshotId":snapshot,"sourceArtifact":source_receipt,"branchTip":tip,"pointer":pointer,
        "oldEngine":old_engine,"newEngine":new_engine,"oldSiteManifestSHA":filehash(original/MANIFEST),
        "oldShellHashes":{p:filehash(original/p) for p in (CONFIG,INDEX,BRIDGE)},
        "candidateManifestSHA":filehash(candidate/MANIFEST),"newPublicManifestSHA":filehash(out/"public-data-rebind.json"),
        "exactPublicFilesSHA":sha(dump(live_data["files"])),"publicDataFileCount":len(live_data["files"]),
        "unchangedRuntimeAssetSHA":sha(dump(runtime)),"runtimeAssetsPreserved":len(runtime),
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
    parser.add_argument("mode",choices=("extract","prepare","verify","check-current"))
    parser.add_argument("--archive",type=pathlib.Path);parser.add_argument("--archive-sha")
    parser.add_argument("--original",type=pathlib.Path);parser.add_argument("--public",type=pathlib.Path);parser.add_argument("--live",type=pathlib.Path)
    parser.add_argument("--bridge",type=pathlib.Path);parser.add_argument("--snapshot");parser.add_argument("--tip")
    parser.add_argument("--source-artifact",type=pathlib.Path);parser.add_argument("--out",type=pathlib.Path,required=True)
    a=parser.parse_args()
    if a.mode=="extract":extract_original(a.archive,a.out,a.archive_sha)
    elif a.mode=="prepare":print(json.dumps(prepare(a.original,a.public,a.live,a.bridge,a.snapshot,a.tip,load(a.source_artifact),a.out),sort_keys=True))
    elif a.mode=="verify":print(json.dumps(verify_release(a.out/"v9-global-preview",a.out),sort_keys=True))
    else:print(json.dumps(verify_current(a.public,a.tip,a.out),sort_keys=True))
if __name__=="__main__":main()
