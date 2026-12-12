"""Public final-format OCPI collections shared by registered runtime routes."""

import gzip
import json

from stage_v9_collection import sha, utc, verified_files

# Final runtime filename, audit filename, runtime source identity, audit status,
# tariff census key and (when explicit) consumer price basis.
FORMATS = {
    "GB:blink_pcpr": (
        "uk_blink_pcpr_v9.json.gz", "blink-pcpr-validation-latest.json",
        "blink-uk-pcpr-direct", "validated_public_exact_connector",
        "distinctTariffs", "GBP_including_public_UK_VAT",
    ),
    "GB:gridserve_pcpr": (
        "uk_gridserve_v9.json.gz", "gridserve-v9-integration-latest.json",
        "gridserve-pcpr-direct", "validated_public_connector_exact",
        "distinctExactTariffIds", None,
    ),
}


def inputs(source):
    data, audit, *_ = FORMATS[source]
    return "data/national/" + data, "reports/uk/" + audit


def prepare(source, data, artifact):
    archive, files = verified_files(data, source, artifact)
    data_file, audit_file = inputs(source)
    raw, audit = json.loads(gzip.decompress(files[data_file])), json.loads(files[audit_file])
    _, _, identity, status, tariff_count_key, price_basis = FORMATS[source]
    [payload] = raw["sources"]
    date = raw["collectedAt"]
    if (raw["country"] != source[:2] or payload["id"] != identity or audit["collectedAt"] != date
            or utc(date) > utc(archive["created_at"]) or audit["validatedForV9"] is not True
            or audit["status"] != status or audit.get("publicUnmappedTariffReferences")):
        raise ValueError("Invalid reviewed OCPI generation")
    locations, tariffs = payload["locations"], payload["tariffs"]
    by_id = {tariff["id"]: tariff for tariff in tariffs}
    if (not locations or len(locations) != audit["publicLocations"]
            or len({location["id"] for location in locations}) != len(locations)
            or not tariffs or len(by_id) != len(tariffs) or len(tariffs) != audit[tariff_count_key]
            or any(tariff["currency"] != "GBP" or (price_basis and tariff.get("tccPriceBasis") != price_basis)
                   for tariff in tariffs)):
        raise ValueError("OCPI inventory or tariff census differs from the current audit")
    connectors, priced = set(), 0
    for location in locations:
        if location["publish"] is not True or location["country_code"] != source[:2]:
            raise ValueError("OCPI private or foreign site")
        if price_basis and "blink" not in (location.get("operator") or {}).get("name", "").lower():
            raise ValueError("OCPI operator mismatch")
        if not price_basis and location.get("party_id") != "GRD":
            raise ValueError("OCPI operator mismatch")
        for evse in location["evses"]:
            if evse.get("status", "").upper() == "REMOVED":
                raise ValueError("OCPI removed EVSE")
            for connector in evse["connectors"]:
                key = (location["id"], evse.get("evse_id") or evse["uid"], connector["id"])
                refs = connector.get("tariff_ids") or []
                if (not all(key) or key in connectors
                        or any(ref not in by_id or by_id[ref].get("party_id") != location.get("party_id") for ref in refs)):
                    raise ValueError("OCPI unresolved or cross-operator tariff reference")
                connectors.add(key)
                priced += bool(refs)
    if (not priced or len(connectors) != audit["publicConnectors"]
            or priced != audit["exactPricedConnectors"]
            or len(connectors) - priced != audit["unpricedPublicConnectors"]):
        raise ValueError("OCPI connector count mismatch")
    ref = artifact["workflow_run"]
    receipt = {"source": source, "runId": ref["id"], "sourceCommit": ref["head_sha"],
               "artifactId": artifact["id"], "sourceRetrievedAt": date, "archiveSha256": sha(data),
               "files": {name: sha(files[name]) for name in (data_file, audit_file)}, "publication": False}
    return {name: files[name] for name in receipt["files"]}, receipt
