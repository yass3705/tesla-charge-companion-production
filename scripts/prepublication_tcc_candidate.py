"""Assemble nonpublishing source proofs for an exact TCC candidate."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import gzip
import json
from pathlib import Path
import subprocess
import urllib.request

from package_v9_public_data import engine_fingerprint
from prepare_reve_ui_handoff import live_tip, read, read_live, require_current, safe
import stage_reve_public_delta as reve
import stage_v9_collection as stage

IRVE_RUN=50462423422
IRVE_ARTIFACT=17299955161
IRVE_DIGEST="sha256:3fac2d253b4369df9b29d117420054880b73955e6903a78f69651fe29d7d430b"
REVE_RUN=50477619616
REVE_ARTIFACT=17305622548
REVE_DIGEST="sha256:ad3657c457bfb3e6234d4e3e83f8bcca1253a0e572ccb28404e791eca52f7249"
ES_STATIC="runtime/data/v9/spain-static/"
ES_OFFERS="runtime/data/v9/spain-reve-offers/"
HELD=(
    ("CH",("snapshot-inputs/CH/","runtime/data/v9/switzerland")),
    ("IT",("snapshot-inputs/IT/","runtime/data/v9/italy")),
)
ROOT="https://yass3705.github.io/tesla-charge-companion-production/"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def write(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n")


def json_file(path):
    return json.loads(path.read_bytes())


def gh(path):
    return json.loads(subprocess.check_output(
        ["gh","api","--method","GET","repos/yass3705/tesla-charge-companion-data-lab/"+path],timeout=90))


def qualify_irve(collections,work):
    run=gh("actions/runs/"+str(IRVE_RUN))
    archive=gh("actions/artifacts/"+str(IRVE_ARTIFACT))
    jobs=gh(f"actions/runs/{IRVE_RUN}/attempts/1/jobs?per_page=100")
    producers=[item for item in jobs["jobs"] if item.get("name","").startswith(("collect (FR:irve_national",
                  "fixed-core-renewal (FR:irve_national","global-qualified-renewal (FR:irve_national",
                  "reviewed-renewal (FR:irve_national","restored-national-direct (FR:irve_national"))]
    if (run.get("run_attempt")!=1 or archive["workflow_run"]["id"]!=IRVE_RUN
            or archive["digest"]!=IRVE_DIGEST or len(producers)!=1
            or producers[0].get("conclusion")!="success"):
        raise ValueError(f"Unknown IRVE source identity or producer: {[i['name'] for i in jobs['jobs']]}")
    accepted=stage.choose([archive],stage.FR,lambda _:run)
    temporary=work/"verified-irve"
    receipt=stage.stage_available([accepted],stage.FR,temporary)
    slot=collections/"FR_irve_national"
    if slot.exists():
        previous=json_file(slot/"source-receipt.json")
        if stage.utc(previous["sourceRetrievedAt"])>stage.utc(receipt["sourceRetrievedAt"]):
            raise ValueError("A newer FR IRVE archive is already qualified; update the candidate pin")
        slot.rename(work/"irve-auto-stage")
    temporary.rename(slot)
    report=collections/"collection-renewals.json"
    values=json_file(report)
    row=next(x for x in values["sources"] if x["collection"]==stage.FR)
    row.update(disposition="staged", **{k:receipt[k] for k in ("runId","artifactId","sourceRetrievedAt","rejectedNewerArchives")})
    row.pop("reason",None)
    write(report,values)
    write(work/"irve-proof.json",receipt)
    return receipt


def stage_reve(work, tip):
    pointer,live,pair=read_live(tip)
    base=work/"spain-baseline"
    write(base/"current.json",pointer)
    public=read(pointer["revision"],"data-manifest.json")
    if sha(public)!=pointer["manifestSha256"]:
        raise ValueError("Unexpected changed published manifest")
    (base/"data-manifest.json").write_bytes(public)
    reviewed="snapshot-inputs/FR/irve-source-review.json.gz"
    review=read(pointer["revision"],reviewed)
    if sha(review)!=live["files"].get(reviewed):
        raise ValueError("Current France offer-rebinding evidence checksum differs")
    prices=json.loads(gzip.decompress(review))
    old={key:sorted({v["offerId"] for v in prices["platforms"][key]["verifiedRenumberings"]})
         for key in ("electra","electroverse")}
    if not all(len(offers)==26 for offers in old.values()):
        raise ValueError("Current Leclerc Fécamp proof has changed scope")
    write(work/"france-published-renumberings.json",old)
    def get(row):
        path,digest=row
        b=read(pointer["revision"],path)
        if sha(b)!=digest:
            raise ValueError("Wrong served Spain bytes: "+path)
        dest=base/safe(path)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(b)
    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(get,pair.items()))
    proof=reve.prove_run(REVE_RUN)
    if proof is None or proof[1]["id"]!=REVE_ARTIFACT or proof[1]["digest"]!=REVE_DIGEST:
        raise ValueError("Unexpected REVE selected archive")
    delta=work/"spain-delta"
    delta.mkdir()
    receipt=reve.prepare(base,delta,REVE_RUN,follow_wait=True)
    if receipt["state"] not in {"material_delta","unchanged","already_processed"}:
        raise ValueError("Unproved REVE result")
    if receipt.get("offersBefore")!=receipt.get("offersAfter"):
        raise ValueError("REVE offer count regression")
    write(work/"reve-proof.json",receipt)
    write(work/"live-anchor.json",{"branchTip":tip,"pointer":pointer,"reveOverlay":live["reveOverlay"],
                                   "servedEngine":live["engine"]})
    return receipt


def stage_inputs(collections,work):
    work.mkdir(parents=True)
    tip=live_tip()
    stage_reve(work,tip)
    qualify_irve(collections,work)
    engine=json.loads(urllib.request.urlopen(ROOT+"v9-production-shell/shell-config.json",timeout=30).read())["publicDataEngine"]
    if engine!=json_file(work/"live-anchor.json")["servedEngine"]:
        raise ValueError("Published shell, source manifest and candidate anchor disagree")
    return tip,engine


def finalize(root,work):
    live=json_file(work/"live-anchor.json")
    require_current(work/"live-anchor.json", live_tip())
    irve=json_file(work/"irve-proof.json")
    actual=json_file(root/"snapshot-inputs/FR/irve-renewal.json")
    dynamic_path="runtime/data/v9/france-irve-dynamic-status.json.gz"
    if (actual.get("state")!="accepted" or actual.get("runId")!=irve["runId"]
            or actual.get("dynamicSha256")!=irve["dynamicSha256"]
            or sha((root/dynamic_path).read_bytes())!=irve["dynamicSha256"]):
        raise ValueError(f"Built IRVE proof does not match exact qualified source: {actual}")
    manifest=json_file(root/"manifest.json")
    entries={x["path"]:x for x in manifest["files"]}
    engine=engine_fingerprint(manifest)
    prior=json_file(work/"spain-baseline/data-manifest.json")
    receipt=json_file(work/"reve-proof.json")
    delta=work/"spain-delta"
    current=json_file(delta/"data-manifest.json") if (delta/"data-manifest.json").exists() else prior
    old_files={p:h for p,h in prior["files"].items() if p.startswith((ES_STATIC,ES_OFFERS))}
    new_files={p:h for p,h in current["files"].items() if p.startswith((ES_STATIC,ES_OFFERS))}
    built={p for p in entries if p.startswith((ES_STATIC,ES_OFFERS))}
    if set(old_files)!=set(new_files) or built!=set(new_files):
        raise ValueError("Unqualified change in Spain tile layout")
    for p,digest in new_files.items():
        relative=safe(p)
        dest=root/relative
        if not dest.resolve().is_relative_to(root.resolve()) or dest.is_symlink():
            raise ValueError("Unsafe candidate output")
        if p.startswith(ES_STATIC) and digest!=old_files[p]:
            raise ValueError("REVE delta must preserve Spanish identity baseline")
        updated=delta/relative
        b=(updated if updated.is_file() else (work/"spain-baseline"/relative)).read_bytes()
        if sha(b)!=digest:
            raise ValueError("Wrong Spain runtime byte hash")
        dest.write_bytes(b)
        entries[p].update(bytes=len(b),sha256=digest)
    held={}
    for country,prefixes in HELD:
        same_generation={p:h for p,h in prior["files"].items() if p.startswith(prefixes)}
        compiled={p for p in entries if p.startswith(prefixes)}
        if not same_generation or set(same_generation)!=compiled:
            raise ValueError(f"{country} held source payload layout changed; require manual reconciliation")
        def protect(entry):
            p,digest=entry
            dest=root/safe(p)
            if dest.is_symlink() or not dest.resolve().is_relative_to(root.resolve()):
                raise ValueError("Unsafe held candidate output")
            data=dest.read_bytes()
            if sha(data)!=digest:
                data=read(live["pointer"]["revision"],p)
                if sha(data)!=digest:
                    raise ValueError(f"Unverified held {country} bytes: {p}")
                dest.write_bytes(data)
            entries[p].update(bytes=len(data),sha256=digest)
        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(protect,same_generation.items()))
        held[country]={"state":"preserved_last_good","files":len(same_generation),
                       "sourceRevision":live["pointer"]["revision"]}
    if engine_fingerprint(manifest)!=engine:
        raise ValueError("Source data rebinding must not change engine")
    ledger="snapshot-inputs/source-renewals.json"
    values=json_file(root/ledger)
    for row in values["sources"]:
        sid=row["id"]
        if sid in {"spain-reve","spain-reve-offers"}:
            row["candidateExactOverlay"]={**current["reveOverlay"],"state":receipt["state"]}
        if row.get("countries")==["CH"] or row.get("countries")==["IT"]:
            k=row["countries"][0]
            row["candidateHeldPublishedFiles"]=held[k]
    write(root/ledger,values)
    payload=(root/ledger).read_bytes()
    entries[ledger].update(bytes=len(payload),sha256=sha(payload))
    manifest["bytes"]=sum(x["bytes"] for x in entries.values())
    write(root/"manifest.json",manifest)
    proof={
        "publication":False,"base":live,"irve":{**irve,"candidateFile":dynamic_path},"reve":receipt,
        "newReveMarker":current["reveOverlay"],"candidateManifestSha256":sha((root/"manifest.json").read_bytes()),
        "candidateEngine":engine,"spainDataFiles":len(new_files),
        "spainChangedFiles":sum(old_files[p]!=new_files[p] for p in old_files),
        "spainStaticChangedFiles":0,"heldCountries":held,
    }
    write(work/"candidate-sources.json",proof)
    print(json.dumps(proof,ensure_ascii=False,sort_keys=True))


def seal(public_dir,work):
    proof=json_file(work/"candidate-sources.json")
    path=public_dir/"data-manifest.json"
    catalogue=json_file(path)
    if catalogue["engine"]!=proof["candidateEngine"]:
        raise ValueError("Packed engine mismatches tested candidate")
    for p,digest in catalogue["files"].items():
        local=public_dir/safe(p)
        with local.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:
                raise ValueError("Wrong packed candidate bytes: "+p)
    catalogue["reveOverlay"]=proof["newReveMarker"]
    write(path,catalogue)
    proof["publicManifestSha256"]=sha(path.read_bytes())
    proof["publicFileCount"]=len(catalogue["files"])
    write(work/"candidate-sources.json",proof)
    # Opaque browser-local path routed to our exact inspected data only.
    write(work/"browser-pointer.json",{"schemaVersion":1,"revision":"a"*40,
                                      "manifestSha256":proof["publicManifestSha256"]})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=["stage","finalize","seal","check-live"])
    parser.add_argument("--root",type=Path)
    parser.add_argument("--collections",type=Path)
    parser.add_argument("--public",type=Path)
    parser.add_argument("--work",required=True,type=Path)
    args=parser.parse_args()
    if args.phase=="stage":
        tip,engine=stage_inputs(args.collections,args.work)
        # Reuse the guarded public EVGO incumbent for this candidate only.
        subprocess.run(["python",str(Path(__file__).with_name("qualify_evgo_public_tip.py")),
            "--slot",str(args.collections/"MA_evgo"),"--lock",str(args.work/"evgo-public-tip.json")],check=True)
    elif args.phase=="finalize":
        finalize(args.root,args.work)
    elif args.phase=="seal":
        seal(args.public,args.work)
    else:
        require_current(args.work/"live-anchor.json",live_tip())


if __name__=="__main__":
    main()
