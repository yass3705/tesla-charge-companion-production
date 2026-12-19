"""Source-local volume comparison after structural and identity validation."""


def compare_inventory(previous, candidate):
    """Report movement by actual station/EVSE identities, not just net counts.

    Growth, removals and replacements are warnings, not failures, even if
    large. An empty inventory preserves the last good source. Inputs must
    already have passed identity, completeness, tariff and provenance checks.
    """
    before = {
        "stations": set(previous),
        "evse": {(station, evse) for station, ids in previous.items() for evse in ids},
    }
    after = {
        "stations": set(candidate),
        "evse": {(station, evse) for station, ids in candidate.items() for evse in ids},
    }
    measures = {}
    decision = "unchanged"
    for metric, old in before.items():
        new = after[metric]
        removed, added = len(old - new), len(new - old)
        measures[metric] = {
            "previous": len(old), "observed": len(new), "delta": len(new) - len(old),
            "removed": removed, "added": added,
        }
        if not new:
            decision = "preserve_last_good"
        elif (removed or added) and decision == "unchanged":
            decision = "accept_with_warning"
    return {"decision": decision, "metrics": measures}
