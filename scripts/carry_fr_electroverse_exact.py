"""Carry the verified French Electroverse overlay across a code-only engine rollout."""
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import re

from ev_fr_preserve_native import PREFIX, REVIEW, STATIC, digest, encode

ANCHORS = (
    STATIC, "runtime/data/v9/france-static/manifest.json",
    "runtime/data/v9/france-emsp-offers.json",
    "snapshot-inputs/FR/platforms/electroverse-daily-delta.json",
    "snapshot-inputs/FR/platforms/electroverse-france-current.json",
)
INDEX = PREFIX + "manifest.json"
PATH = re.compile(re.escape(PREFIX) + r"(?:manifest\.json|t_-?\d+_-?\d+\.json\.gz)")


def carry(root, old, new, fetch):
    """Update only differing EV tile bytes and their exact source-review binding."""
    old_ev = {p: d for p, d in old.items() if p.startswith(PREFIX)}
    if not old_ev:
        return {}
    new_ev = {p: d for p, d in new.items() if p.startswith(PREFIX)}
    if INDEX not in old_ev or set(old_ev) != set(new_ev) or not all(PATH.fullmatch(p) for p in old_ev):
        raise ValueError("French Electroverse overlay layout changed; refuse cross-engine carry")
    if any(not old.get(p) or old[p] != new.get(p) for p in ANCHORS):
        raise ValueError("French eligibility or extraction inputs changed; refuse cross-engine carry")
    if old_ev == new_ev:
        return {}
    root = root.resolve()

    def path(p):
        dest = root / p
        if not dest.resolve().is_relative_to(root) or dest.is_symlink():
            raise ValueError("Unsafe French overlay path")
        return dest

    def before(p):
        raw = path(p).read_bytes()
        if digest(raw) != new.get(p):
            raise ValueError("Candidate bytes not qualified: " + p)
        return raw

    def latest(p):
        raw = fetch(p)
        if digest(raw) != old.get(p):
            raise ValueError("Current France bytes not qualified: " + p)
        return raw

    old_index = json.loads(latest(INDEX))
    new_index = json.loads(before(INDEX))
    if (old_index.get("country") != "FR" or new_index.get("country") != "FR" or
            old_index.get("schemaVersion") != new_index.get("schemaVersion")):
        raise ValueError("French Electroverse overlay schema changed")
    for idx, expected in ((old_index, old_ev), (new_index, new_ev)):
        rows = idx["tiles"]
        if len({r["file"] for r in rows}) != len(rows) or {
            PREFIX+r["file"]: r["sha256"] for r in rows
        } != {k:v for k,v in expected.items() if k != INDEX}:
            raise ValueError("France tile hashes do not match outer manifest")
    review = json.loads(gzip.decompress(before(REVIEW)))
    verified_review = json.loads(gzip.decompress(latest(REVIEW)))
    candidate_platform = review["platforms"]["electroverse"]
    live_platform = verified_review["platforms"]["electroverse"]
    if candidate_platform.get("manifestSha256") != new_ev[INDEX] or live_platform.get("manifestSha256") != old_ev[INDEX]:
        raise ValueError("French source review does not bind to its offer manifest")
    review["platforms"]["electroverse"] = live_platform
    changed = [p for p in old_ev if old_ev[p] != new_ev[p]]

    def overlay(p):
        before(p)
        return p, latest(p)

    with ThreadPoolExecutor(max_workers=8) as pool:
        writes = dict(pool.map(overlay, changed))
    writes[REVIEW] = gzip.compress(encode(review), mtime=0)
    for p, raw in writes.items():
        path(p).write_bytes(raw)
    return {p: {"sha256": digest(raw), "bytes": len(raw)} for p, raw in writes.items()}
