"""Draft: fail-closed EV-only content and tip check, no repository mutations."""
from copy import deepcopy
from re import fullmatch

PREFIX = "snapshot-inputs/FR/platforms/electroverse/"
OVERLAY = PREFIX + "manifest.json"
REVIEW = "snapshot-inputs/FR/irve-source-review.json.gz"

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def validate(expected_tip, locked_tip, reviewed_digest, rebuilt_digest, baseline, candidate,
             old_overlay, new_overlay, old_review, new_review, actual_paths):
    require(fullmatch(r"[a-f0-9]{40}", expected_tip) and locked_tip == expected_tip,
            "Public branch tip moved")
    require(fullmatch(r"[a-f0-9]{64}", reviewed_digest) and rebuilt_digest == reviewed_digest,
            "Exact reviewed bytes not rebuilt")
    old_meta, new_meta = deepcopy(baseline), deepcopy(candidate)
    old_files, new_files = old_meta.pop("files"), new_meta.pop("files")
    require(old_meta == new_meta, "Global metadata changed (including engine or REVE)")
    require(old_files.keys() == new_files.keys(), "File inventory changed")
    old = {t["file"]:t["sha256"] for t in old_overlay["tiles"]}
    new = {t["file"]:t["sha256"] for t in new_overlay["tiles"]}
    require(len(old)==len(old_overlay["tiles"]) and len(new)==len(new_overlay["tiles"]) and old.keys()==new.keys(),
            "Overlay tile inventory changed")
    def masked(overlay):
        return dict(overlay, tiles=[{k:v for k,v in t.items() if k != "sha256"} for t in overlay["tiles"]])
    require(masked(old_overlay) == masked(new_overlay), "Overlay metadata changed")
    require(all(fullmatch(r"[a-zA-Z0-9_/-]+[.]json[.]gz", p) and not p.startswith("/") for p in old),
            "Unsafe tile path")
    require(all(old_files.get(PREFIX+p)==old[p] and new_files.get(PREFIX+p)==new[p] for p in old),
            "Overlay tile digests not bound to global manifest")
    changed_tiles = {PREFIX+p for p in old if old[p] != new[p]}
    require(bool(changed_tiles), "No material EV changes")
    changed = {p for p in old_files if old_files[p] != new_files[p]}
    require(changed == changed_tiles | {OVERLAY, REVIEW}, "Unexpected public file changed")
    expected = deepcopy(old_review)
    section = expected["platforms"]["electroverse"]
    require(section["manifestSha256"]==old_files[OVERLAY], "Old binding mismatch")
    section["manifestSha256"] = new_files[OVERLAY]
    require(new_review == expected, "IRVE review content changed beyond Electroverse binding")
    require(set(actual_paths)==changed | {"data-manifest.json", "current.json"},
            "Actual git diff is outside approved scope")
    return sorted(changed)
