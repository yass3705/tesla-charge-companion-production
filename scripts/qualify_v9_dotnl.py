"""Verify the latest DOT-NL archive without changing the served country."""
import collections
import gzip
import json
import re

from stage_v9_collection import sha, utc

ROOT = "data/national/netherlands_dotnl/"
RUNTIME = ROOT + "runtime/"


def read_body(payload, path, digest, size):
    body = payload[path]
    if sha(body) != digest or len(body) != size:
        raise ValueError(f"DOT-NL checksum mismatch: {path}")
    return json.loads(gzip.decompress(body))


def index(rows, key):
    result = {}
    for row in rows:
        ident = key(row)
        if not isinstance(ident, str) or not ident or ident in result:
            raise ValueError("Invalid or duplicate DOT-NL station identity")
        result[ident] = row
    return result


def qualify(payload, receipt_time):
    manifest = json.loads(payload[RUNTIME + "manifest.json"])
    if (manifest["schemaVersion"] != 3 or manifest["dataset"] != "netherlands-non-tesla-runtime"
            or manifest["scope"]["countryCode"] != "NL" or manifest["scope"]["teslaExcluded"] is not True
            or manifest["allFile"] != "all.json.gz" or utc(manifest["generatedAt"]) > utc(receipt_time)):
        raise ValueError("Invalid DOT-NL runtime manifest")
    normalized = json.loads(gzip.decompress(payload[ROOT + "normalized.json.gz"]))
    if normalized["generatedAt"] != manifest["generatedAt"]:
        raise ValueError("Mixed DOT-NL generations")
    stations = index(normalized["stations"], lambda row: row["stationId"])
    all_rows = read_body(payload, RUNTIME + "all.json.gz", manifest["allSha256"], manifest["allBytes"])
    all_index = index(all_rows, lambda row: row[0])
    tiles, tiled = set(), set()
    for tile in manifest["tiles"]:
        name = tile["file"]
        if not re.fullmatch(r"t_\d+_\d+\.json\.gz", name) or name in tiles:
            raise ValueError("Unexpected DOT-NL tile")
        tiles.add(name)
        tile_rows = read_body(payload, RUNTIME + name, tile["sha256"], tile["bytes"])
        if len(tile_rows) != tile["count"]:
            raise ValueError("DOT-NL tile count differs")
        for row in tile_rows:
            ident = row[0]
            if ident in tiled or all_index.get(ident) != row:
                raise ValueError("DOT-NL tile differs from the national runtime")
            tiled.add(ident)
    if tiled != set(all_index) or len(tiles) != manifest["tileCount"]:
        raise ValueError("DOT-NL tile coverage differs")
    census = (len(all_index), sum(len(row[8]) for row in all_rows),
              sum(bool(conf[5]) for row in all_rows for conf in row[8]))
    if census != tuple(manifest[k] for k in ("stationCount", "configurationCount", "pricedConfigurationCount")):
        raise ValueError("DOT-NL runtime census differs")
    findings = collections.Counter()
    for ident in all_index:
        station = stations[ident]
        if station["countryCode"] != "NL" or station["country"] not in ("NLD", "NL"):
            findings["declaredOutsideNL"] += 1
        elif (station.get("timeZone") == "Europe/Brussels"
              and re.fullmatch(r"[0-9]{4}", str(station.get("postalCode", "")).strip())):
            # Conflicting evidence is quarantined for review, not assigned to
            # Belgium on timezone/postal format alone.
            findings["conflictingCountryEvidence"] += 1
    return {
        "source": "NL:dotnl", "sourceRetrievedAt": manifest["generatedAt"],
        "effectiveTariffDate": manifest["effectiveTariffDate"], "allSha256": manifest["allSha256"],
        "stationCount": census[0], "configurationCount": census[1], "pricedConfigurationCount": census[2],
        "tileCount": len(tiles), "countryFindings": dict(findings),
        "state": "country_scope_review_required" if findings else "ready_for_preview_regression",
        "publication": False,
    }
