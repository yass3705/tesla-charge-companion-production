"""Verify the independently collected national UK open-feed bundle."""

import gzip
import json

from stage_v9_collection import sha, utc, verified_files

SOURCE = "UK:validated_open_feeds"
DATA = "data/national/uk_validated_open_feeds.json.gz"
AUDIT = "reports/uk/validated-open-feeds-latest.json"


def prepare(raw, artifact):
    archive, files = verified_files(raw, SOURCE, artifact)
    data = json.loads(gzip.decompress(files[DATA]))
    audit = json.loads(files[AUDIT])
    scope, generation, sources = data["summary"], data["retrievedAt"], data["sources"]
    names = [entry["name"] for entry in sources]
    if (data["country"] != "GB" or audit["country"] != "GB"
            or generation != audit["retrievedAt"] or utc(generation) > utc(archive["created_at"])
            or not names or not all(names) or len(names) != len(set(names))
            or len(sources) != scope["successfulSources"] or scope != audit["summary"]
            or len(data["failures"]) != scope["failedSources"]):
        raise ValueError("Invalid UK national open-feed proof")
    locations = [loc for source in sources for loc in source["locations"]]
    points = [point for loc in locations for point in loc.get("evses", [])]
    connectors = sum(len(point.get("connectors", [])) for point in points)
    if (len(locations) != scope["totalLocations"] or len(points) != scope["totalEvses"]
            or connectors != scope["totalConnectors"]):
        raise ValueError("UK collection does not match the national inventory census")
    ref = artifact["workflow_run"]
    receipt = {"source": SOURCE, "state": "partial" if scope["failedSources"] or scope["partialSources"] else "accepted",
               "runId": ref["id"], "sourceCommit": ref["head_sha"], "artifactId": artifact["id"],
               "sourceRetrievedAt": generation, "archiveSha256": sha(raw), "coverage": scope,
               "files": {name: sha(files[name]) for name in (DATA, AUDIT)}, "publication": False}
    return {name: files[name] for name in receipt["files"]}, receipt
