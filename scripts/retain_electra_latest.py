"""Keep the latest national Electra prices when a global build brings its older pinned copy back."""
import json
import stage_electra_scoped as core
from stage_electra_latest import ID, MARK, POLICY, REGISTRY, RENEWALS, core_row, footer
from stage_v9_collection import utc

FIELDS = ("tariffCollectedAt", "verifiedZeroEnergyLocations", "verifiedTimeFees")


def retain(target, source, old, manifest):
    before, files = old["files"], manifest["files"]
    if core.INDEX not in before or core.INDEX not in files or old["engine"] != manifest["engine"]:
        return None
    served, built = core.read(target, before, core.INDEX), core.read(source, files, core.INDEX)
    receipt, other = served.get(MARK), built.get(MARK)
    if not receipt or not receipt["policy"].startswith(POLICY[:-1]) or other and utc(other["retrievedAt"]) >= utc(receipt["retrievedAt"]):
        return None
    if any(not p.startswith(core.PREFIX) or ".." in p for p in before if p.startswith("snapshot-inputs/FR/platforms/electra")):
        raise ValueError("unsafe Electra path")
    for path in [p for p in files if p.startswith(core.PREFIX) and p not in before]:
        del files[path]
        (source / path).unlink()
    kept = [p for p in before if p.startswith(core.PREFIX) and files.get(p) != before[p]]
    for path in kept:
        raw = (target / path).read_bytes()
        if core.sha(raw) != before[path]:
            raise ValueError("unverified " + path)
        (source / path).parent.mkdir(parents=True, exist_ok=True)
        (source / path).write_bytes(raw)
        files[path] = before[path]
    review = core.read(source, files, core.REVIEW)
    review["platforms"]["electra"] = core.read(target, before, core.REVIEW)["platforms"]["electra"]
    core.write(source, files, core.REVIEW, review)
    registry = core.read(source, files, REGISTRY)
    now, then = core_row(registry), core_row(core.read(target, before, REGISTRY))
    now.update({f: then[f] for f in FIELDS})
    core.write(source, files, REGISTRY, registry)
    renewals = core.read(source, files, RENEWALS)
    footer(renewals, receipt)
    core.write(source, files, RENEWALS, renewals)
    return {"keptFiles": len(kept), "retrievedAt": receipt["retrievedAt"]}
