#!/usr/bin/env python3
"""Build a non-published DOT-NL candidate from verified source and Kadaster bytes."""
import argparse
from collections import defaultdict
import gzip
import json
import math
from pathlib import Path

from qualify_v9_dotnl import ROOT, RUNTIME, qualify
from stage_v9_collection import sha, verified_files

PDOK = "https://api.pdok.nl/kadaster/brk-bestuurlijke-gebieden/ogc/v1/collections/landgebied/items?f=json&limit=2"
BELONGS = {"NLD", "NL"}
SOURCE = "NL:dotnl"


def wgs84(x, y):
    if (type(x) not in (int, float) or type(y) not in (int, float)
            or not -180 <= x <= 180 or not -90 <= y <= 90):
        raise ValueError("Invalid WGS84 position")


class Boundaries:
    def __init__(self, feature_collection):
        feature, = feature_collection["features"]
        geometry = feature["geometry"]
        if (feature_collection["type"] != "FeatureCollection"
                or feature["properties"]["identificatie"] != "LND6030"
                or geometry["type"] != "MultiPolygon"):
            raise ValueError("Not the Kadaster Netherlands land area")
        self.rings = []
        self.edges = defaultdict(list)
        for polygon in geometry["coordinates"]:
            tags = []
            for ring in polygon:
                if len(ring) < 4 or ring[0] != ring[-1]:
                    raise ValueError("Invalid boundary ring")
                tag = sum(len(tags) for tags in self.rings) + len(tags)
                tags.append(tag)
                for (x, y), (xx, yy) in zip(ring, ring[1:]):
                    wgs84(x, y)
                    wgs84(xx, yy)
                    if y == yy:
                        continue
                    if y > yy:
                        x, y, xx, yy = xx, yy, x, y
                    for k in range(math.floor(y * 100), math.floor(yy * 100) + 1):
                        self.edges[k].append((tag, x, y, xx, yy))
            self.rings.append(tags)
        if not self.rings:
            raise ValueError("Empty Netherlands boundary")

    def contains(self, x, y):
        wgs84(x, y)
        hits = set()
        for tag, a, b, aa, bb in self.edges.get(math.floor(y * 100), ()):
            if b <= y < bb and x < a + (y - b) * (aa - a) / (bb - b):
                if tag in hits:
                    hits.remove(tag)
                else:
                    hits.add(tag)
        return any(outer in hits and all(h not in hits for h in holes)
                   for outer, *holes in self.rings)


def area_filter(payload, receipt_time, boundary_bytes, expected_sha):
    if sha(boundary_bytes) != expected_sha:
        raise ValueError("Kadaster boundary checksum mismatch")
    document = json.loads(boundary_bytes)
    boundary = Boundaries(document)
    input_report = qualify(payload, receipt_time)  # all raw shards checked before any rewrite
    manifest = json.loads(payload[RUNTIME + "manifest.json"])
    normalized = json.loads(gzip.decompress(payload[ROOT + "normalized.json.gz"]))
    raw = json.loads(gzip.decompress(payload[RUNTIME + "all.json.gz"]))
    by_id = {row["stationId"]: row for row in normalized["stations"]}
    kept, held = [], []
    for row in raw:
        station = by_id[row[0]]
        lat, lon = station["coordinates"]["latitude"], station["coordinates"]["longitude"]
        if abs(row[3] - lat) > 0.00005 or abs(row[4] - lon) > 0.00005:
            raise ValueError("Runtime and normalized DOT-NL coordinates differ")
        reason = None
        if not boundary.contains(lon, lat) or not boundary.contains(row[4], row[3]):
            reason = "outside_official_land_area"
        elif station["countryCode"] != "NL" or station["country"] not in BELONGS:
            reason = "country_of_station_conflicts_with_coordinates"
        if reason:
            held.append({"stationId": row[0], "reason": reason, "configurations": len(row[8]),
                         "priced": sum(bool(c[5]) for c in row[8])})
        else:
            kept.append(row)
    if not kept or len(kept) + len(held) != len(raw):
        raise ValueError("Empty or incomplete filtered Dutch candidate")
    encode = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    zipped = lambda v: gzip.compress(encode(v), mtime=0)
    all_data = zipped(kept)
    retain = {row[0] for row in kept}
    artifacts = {"all.json.gz": all_data}
    tile_rows, tiles = [], []
    for tile in manifest["tiles"]:
        file = tile["file"]
        values = [row for row in json.loads(gzip.decompress(payload[RUNTIME + file])) if row[0] in retain]
        if values:
            data = zipped(values)
            artifacts[file] = data
            tiles.append({**tile, "count": len(values), "bytes": len(data), "sha256": sha(data)})
            tile_rows.extend(values)
    if {r[0] for r in tile_rows} != retain or len(tile_rows) != len(kept):
        raise ValueError("Filtered tile coverage differs")
    scope = {"sourceUrl": PDOK, "snapshotAt": document.get("timeStamp"), "sha256": expected_sha,
             "featureId": document["features"][0]["id"], "rawStationCount": len(raw), "held": len(held)}
    manifest.update(allSha256=sha(all_data), allBytes=len(all_data), tileCount=len(tiles), tiles=tiles,
                    stationCount=len(kept), configurationCount=sum(len(r[8]) for r in kept),
                    pricedConfigurationCount=sum(bool(c[5]) for r in kept for c in r[8]), countryFilter=scope)
    artifacts["manifest.json"] = encode(manifest) + b"\n"
    report = {"publication": False, "state": "ready_for_preview_regression", "source": input_report,
              "boundary": scope, "held": held, "madeNoChangesToRetainedTariffs": True,
              **{k: manifest[k] for k in ("stationCount", "configurationCount", "pricedConfigurationCount", "tileCount", "allSha256")}}
    return artifacts, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-zip", "artifact-metadata", "boundary", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--boundary-sha", required=True)
    args = parser.parse_args()
    metadata = json.loads(args.artifact_metadata.read_text())
    manifest, payload = verified_files(args.source_zip.read_bytes(), SOURCE, metadata)
    files, report = area_filter(payload, manifest["created_at"], args.boundary.read_bytes(), args.boundary_sha)
    report["sourceArtifactId"] = metadata["id"]
    report["sourceArchiveDigest"] = metadata["digest"]
    args.out.mkdir(parents=True, exist_ok=False)
    for name, blob in files.items():
        (args.out / name).write_bytes(blob)
    (args.out / "country-review.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({key: value for key, value in report.items() if key != "held"}, indent=2))


if __name__ == "__main__":
    main()
