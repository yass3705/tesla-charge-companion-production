"""Co-locate reviewed Direct sources without changing any tariff or identity."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path


DIRECT_FAMILIES = {
    "allego": ("FR:allego_direct", "GB:allego_pcpr_direct"),
    "atlante": ("FR:atlante_direct", "IT:atlante_direct"),
    "electra": ("NL:electra_direct_exact",),
    "fastned": ("CH:fastned_official",),
    "ionity": ("DE:ionity_direct", "FR:ionity_direct", "GB:ionity_direct", "IT:ionity_direct"),
    "powerdot": ("BE:powerdot_direct", "FR:powerdot_direct"),
    "totalenergies": ("NL:totalenergies_direct_exact",),
    "ubitricity": ("GB:ubitricity_pcpr_direct",),
}
SOURCE_FAMILIES = {source: family for family, sources in DIRECT_FAMILIES.items() for source in sources}
MAX_OPERATOR_BYTES = 16_000_000  # Bound decoding memory, not coverage.


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def validate_transport(index, root):
    operators = index.get("operators", {})
    if not isinstance(operators, dict):
        raise ValueError("Invalid operator storage index")
    files, intervals = {}, {family: [] for family in operators}
    for family, row in operators.items():
        if family not in DIRECT_FAMILIES or row.get("path") != f"operators/{family}.bin":
            raise ValueError("Invalid operator storage identity")
        n = row.get("bytes")
        if type(n) is not int or not 0 < n <= MAX_OPERATOR_BYTES or not re.fullmatch(r"[a-f0-9]{64}", str(row.get("sha256", ""))):
            raise ValueError("Invalid operator storage length or SHA")
        path = root / row["path"]
        if path.stat().st_size != n:
            raise ValueError("Invalid operator storage length")
        raw = path.read_bytes()
        if digest(raw) != row["sha256"]:
            raise ValueError("Operator storage SHA mismatch")
        files[family] = raw
    for entry in index["sources"]:
        for shard in entry.get("shards", []):
            family = shard.get("operator")
            if family is None:
                if "offset" in shard or SOURCE_FAMILIES.get(entry["source"]) in operators:
                    raise ValueError("Operator storage mixes physical and embedded shards")
                continue
            start, length = shard.get("offset"), shard.get("bytes")
            if (family not in files or SOURCE_FAMILIES.get(entry["source"]) != family or
                    type(start) is not int or type(length) is not int or start < 0 or length <= 0):
                raise ValueError("Invalid operator storage member")
            intervals[family].append((start, start + length))
    for family, spans in intervals.items():
        end = 0
        for start, next_end in sorted(spans):
            if start != end:
                raise ValueError("Overlapping or missing operator storage member")
            end = next_end
        if end != len(files[family]):
            raise ValueError("Incomplete operator storage member set")
    return files


def shard_bytes(root, shard, operators):
    family = shard.get("operator")
    if family is None:
        return (root / shard["path"]).read_bytes()
    offset = shard["offset"]
    return operators[family][offset:offset + shard["bytes"]]


def consolidate(previous, destination):
    from package_v9_preproduction_map import ROOT, check_candidate, copy_preview_file, manifest_bytes

    previous, destination = previous.resolve(), destination.resolve()
    if destination.exists() or ROOT in (destination, *destination.parents) or previous in destination.parents:
        raise ValueError("Use a new isolated candidate directory")
    index = check_candidate(previous)
    if index["schemaVersion"] != 2 or index.get("operators"):
        raise ValueError("Expected the existing sharded candidate")
    groups, embedded = {}, set()
    for entry in index["sources"]:
        family = SOURCE_FAMILIES.get(entry["source"])
        if family is None:
            continue
        groups.setdefault(family, []).extend(entry["shards"])
        embedded.update(shard["path"] for shard in entry["shards"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "candidate"
        (stage / "operators").mkdir(parents=True)
        index["operators"] = {}
        for family, shards in sorted(groups.items()):
            raw = bytearray()
            for shard in shards:
                shard.update(operator=family, offset=len(raw))
                raw.extend((previous / shard["path"]).read_bytes())
            relative = f"operators/{family}.bin"
            (stage / relative).write_bytes(raw)
            index["operators"][family] = {"path": relative, "bytes": len(raw), "sha256": digest(raw)}
        for path in previous.rglob("*"):
            relative = path.relative_to(previous)
            if path.is_file() and relative.as_posix() not in embedded | {"index.json"}:
                (stage / relative).parent.mkdir(parents=True, exist_ok=True)
                copy_preview_file(path, stage / relative)
        (stage / "index.json").write_bytes(manifest_bytes(index))
        check_candidate(stage)
        stage.rename(destination)
    return {"bundle": index["bundleId"], "operators": index["operators"], "identicalEmbeddedFragments": len(embedded)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(consolidate(args.previous, args.out), indent=2))
