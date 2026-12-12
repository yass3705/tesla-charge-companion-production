"""Qualify Belgium's national and operator collections without fixed volumes."""

import gzip
import json
from pathlib import PurePosixPath

from stage_v9_collection import sha, utc, verified_files

NAP = "BE:nap"
ENERGYVISION = "BE:energyvision"
NAP_MANIFEST = "data/belgium/nap-belgium-manifest.json"
ENERGYVISION_DATA = "data/belgium/energyvision-official-2026-10-13.json.gz"
ENERGYVISION_STAGE = "artifacts/energyvision-datex-stage.json.gz"


def load_gzip(body):
    return json.loads(gzip.decompress(body))


def nap_files(files):
    manifest = json.loads(files[NAP_MANIFEST])
    pages = manifest["pages"]
    if manifest["country"] != "BE" or not pages or len(pages) != manifest["pageCount"]:
        raise ValueError("Invalid Belgian NAP manifest")
    wanted = {NAP_MANIFEST: files[NAP_MANIFEST]}
    counts = dict(locations=0, stations=0, evses=0, connectors=0)
    offset = 0
    for index, page in enumerate(pages):
        name = page["canonicalPath"]
        if (name != f"data/belgium/pages/nap-belgium-{offset:06d}.json.gz"
                or page["pageIndex"] != index or page["offset"] != offset):
            raise ValueError("Belgian NAP pages are not consecutive")
        payload = load_gzip(files[name])
        locations = payload["locations"]
        if (payload["country"] != "BE" or not locations or len(locations) != page["locationCount"]
                or len(locations) != payload["locationCount"]
                or locations[0]["id"] != page["firstLocationId"] or locations[-1]["id"] != page["lastLocationId"]
                or any(loc["countryCode"] != "BE" or not loc["id"] for loc in locations)):
            raise ValueError("Belgian NAP page differs from its manifest")
        counts["locations"] += len(locations)
        for loc in locations:
            for site in loc["stations"]:
                counts["stations"] += 1
                counts["evses"] += len(site["evses"])
                counts["connectors"] += sum(len(point["connectors"]) for point in site["evses"])
        wanted[name] = files[name]
        offset += manifest["pageSize"]
    if any(value != manifest["totals"][key] for key, value in counts.items()):
        raise ValueError("Belgian NAP totals differ from its pages")
    return wanted


def energyvision_files(files):
    data = load_gzip(files[ENERGYVISION_DATA])
    stage = load_gzip(files[ENERGYVISION_STAGE])
    date = data["collectedAt"]
    if (data["provider"] != "EnergyVision" or data["country"] != "BE"
            or data["mode"] != "diagnostic_inventory_supplement_only"
            or data["v9PublicationReady"] is not False or data["v9PricedPDC"] != 0
            or data["rateScope"] != "station_level_unassigned"
            or stage["provider"] != data["provider"] or stage["country"] != data["country"]
            or stage["collectedAt"] != date or stage["sourceStatic"]["sha256"] != data["sourceSha256"]):
        raise ValueError("EnergyVision report differs from the native collection")
    counts, stations, evses, rates = data["counts"], [], [], 0
    site_ids = set()
    for site in data["sites"]:
        if not site["sourceSiteId"] or site["sourceSiteId"] in site_ids or site["sourceSiteEnergyRateCount"] != 0:
            raise ValueError("EnergyVision invalid or overridden site")
        site_ids.add(site["sourceSiteId"])
        for station in site["stations"]:
            stations.append(station["sourceStationId"])
            if station["sourceStationEnergyRateCount"] != len(station["sourceStationRatesUnassignedToPdc"]):
                raise ValueError("EnergyVision station price census differs")
            rates += station["sourceStationEnergyRateCount"]
            for point in station["pdc"]:
                if point["sourcePointEnergyRateCount"] != 0:
                    raise ValueError("EnergyVision unsupported point tariff")
                evses.append(point["externalEvseId"])
    if (not evses or not all(evses) or len(set(evses)) != len(evses)
            or len(evses) != counts["sourcePDC"] or len(evses) != counts["distinctExternalEvseIds"]
            or data["napCrosswalk"]["unmatchedIds"] != len(evses)
            or len(site_ids) != counts["sites"] or len(stations) != counts["stations"]
            or rates != counts["unassignedStationRates"]):
        raise ValueError("EnergyVision inventory does not reconcile with the source audit")
    return {ENERGYVISION_DATA: files[ENERGYVISION_DATA]}, date


def prepare(source, raw, artifact):
    archive, files = verified_files(raw, source, artifact)
    if source == NAP:
        payload, date = nap_files(files), archive["created_at"]
    else:
        payload, date = energyvision_files(files)
    if utc(date) > utc(archive["created_at"]):
        raise ValueError("Collection date is after the archive seal")
    ref = artifact["workflow_run"]
    receipt = {"source": source, "runId": ref["id"], "sourceCommit": ref["head_sha"],
               "artifactId": artifact["id"], "sourceRetrievedAt": date,
               "dateBasis": "archive_sealed_at" if source == NAP else "operator_collected_at",
               "archiveSha256": sha(raw), "files": {name: sha(data) for name, data in payload.items()},
               "publication": False}
    return payload, receipt


def nap_evse_ids(root):
    doc = json.loads((root / NAP_MANIFEST).read_bytes())
    for page in doc["pages"]:
        name = PurePosixPath(page["canonicalPath"]).name
        for location in load_gzip((root / "data/belgium/pages" / name).read_bytes())["locations"]:
            for station in location["stations"]:
                for evse in station["evses"]:
                    yield from evse.get("externalIdentifiers", [])
