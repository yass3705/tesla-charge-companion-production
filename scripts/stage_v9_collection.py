#!/usr/bin/env python3
"""Stage a Data Lab collection independently of other workflow jobs.

This produces qualified input, not a public release. Callers must still run
national/operator joins and the runtime publication gates.
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

API = "https://api.github.com/repos/yass3705/tesla-charge-companion-data-lab/actions"
WORKFLOW = ".github/workflows/v9-scheduled.yml"
DAILY = ".github/workflows/v9-daily-direct.yml"  # Bump, Ze-Watt, IZIVIA FAST, IONITY, Powerdot: one job per operator
APPROVED = (WORKFLOW, DAILY)
CAP = 64 * 1024**2
MAX_ARCHIVE_ATTEMPTS = 2
HEX = re.compile(r"[0-9a-f]{64}")
SOURCE = re.compile(r"[A-Z]{2}:[A-Za-z0-9_-]+")
FR = "FR:irve_national"
LBB = "FR:labornebleue_direct"
LBB_REL = "data/national/labornebleue_direct_stations_idf.json.gz"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timezone required")
    return dt


def candidates(records, source, run, *, artifact_name=None, workflow=None):
    name = artifact_name or "tcc-v9-collection-" + source.replace(":", "_")
    ordered = sorted(records, key=lambda a: (utc(a["created_at"]), a["id"]), reverse=True)
    for artifact in ordered:
        ref = artifact.get("workflow_run") or {}
        if (artifact.get("name") != name or artifact.get("expired") is not False
                or ref.get("head_branch") != "main"
                or not isinstance(ref.get("repository_id"), int)
                or ref.get("repository_id") != ref.get("head_repository_id")
                or not re.fullmatch(r"[0-9a-f]{40}", ref.get("head_sha", ""))
                or not HEX.fullmatch(artifact.get("digest", "").removeprefix("sha256:"))
                or not 0 < artifact.get("size_in_bytes", 0) <= CAP):
            continue
        metadata = run(ref["id"])
        # A failed sibling job does not invalidate this source's completed receipt.
        if (metadata.get("id") == ref["id"] and metadata.get("status") == "completed"
                and metadata.get("path") in ((workflow,) if workflow else APPROVED) and metadata.get("head_branch") == "main"
                and metadata.get("head_sha") == ref["head_sha"]
                and metadata.get("event") in ("schedule", "workflow_dispatch")
                and (metadata.get("repository") or {}).get("id") == ref.get("repository_id")):
            yield artifact


def native_start(meta):
    """True for the first attempt of a collection nobody started by hand: GitHub's schedule, or the Data Lab's own timer
    (daily-readings.yml), which starts the others with GitHub's own account."""
    return meta.get("run_attempt") == 1 and (meta.get("event") == "schedule" or
        meta.get("event") == "workflow_dispatch" and (meta.get("actor") or {}).get("id") == 41898282)


def daily_job(meta, jobs, name):
    """The successful job of one operator in the daily workflow, first attempt or not; None elsewhere."""
    if meta.get("path") != DAILY or meta.get("event") not in ("schedule", "workflow_dispatch"):
        return None
    done = [j for j in jobs if j["name"] == name and j["conclusion"] == "success"]
    if len(done) != 1:
        raise ValueError("daily operator job not verified")
    return done[0]


def choose(records, source, run):
    found = next(candidates(records, source, run), None)
    if found is None:
        raise ValueError("No current collection receipt on the approved Data Lab workflow")
    return found


def verified_files(data, source, artifact):
    if len(data) != artifact["size_in_bytes"] or "sha256:" + sha(data) != artifact["digest"]:
        raise ValueError("Archive size or digest mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if (len(names) != len(entries) or sum(e.file_size for e in entries) > 16 * CAP
                or len(entries) > 5000 or archive.getinfo("manifest.json").file_size > 2 * 1024**2):
            raise ValueError("Unexpected archive layout")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("schema_version") != 1 or manifest.get("status") != "complete":
            raise ValueError("Incomplete collection")
        rows = manifest.get("sources", [])
        if len(rows) != 1 or rows[0].get("source") != source or rows[0].get("status") != "ok":
            raise ValueError("Collection source or status differs")
        row = rows[0]
        fingerprint = row["artifact_set_sha256"]
        if not HEX.fullmatch(fingerprint):
            raise ValueError("Invalid collection fingerprint")
        prefix = "objects/" + source.replace(":", "_") + "/" + fingerprint + "/"
        payload = {}
        for file in row["files"]:
            rel = file["path"]
            if (not rel or rel.startswith("/") or "\\" in rel
                    or any(p in ("", ".", "..") for p in rel.split("/")) or rel in payload):
                raise ValueError("Invalid collection path")
            value = archive.read(prefix + rel)
            if len(value) != file["bytes"] or sha(value) != file["sha256"]:
                raise ValueError("Collection member mismatch: " + rel)
            payload[rel] = value
        primary = row["artifact"]
        if (names != {"manifest.json", *(prefix + p for p in payload)}
                or not primary.startswith(prefix)
                or primary[len(prefix):] not in payload
                or sha(payload[primary[len(prefix):]]) != row["sha256"]):
            raise ValueError("Archive members or primary manifest mismatch")
    return manifest, payload


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(path):
    headers = {"Accept": "application/vnd.github+json"}
    if os.getenv("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    req = urllib.request.Request(API + path, headers=headers)
    return urllib.request.build_opener(NoRedirect()).open(req, timeout=60)


def api(path):
    with request(path) as stream:
        return json.load(stream)


def download(artifact_id):
    try:
        with request(f"/artifacts/{int(artifact_id)}/zip") as stream:
            return stream.read(CAP + 1)
    except urllib.error.HTTPError as error:
        if error.code not in (301, 302, 303, 307, 308):
            raise
        location = urllib.parse.urlsplit(error.headers["Location"])
        if location.scheme != "https" or not location.hostname:
            raise ValueError("Unexpected archive redirect") from None
        # The temporary storage link must never receive the GitHub token.
        try:
            with urllib.request.urlopen(location.geturl(), timeout=60) as stream:
                return stream.read(CAP + 1)
        except (urllib.error.URLError, TimeoutError):
            raise ValueError("Temporary artifact storage unavailable") from None


class IncompleteArtifactListing(ValueError):
    """Retryable inconsistency in the GitHub artifact-list response only."""


def complete_artifact_listing(name):
    records, seen = [], set()
    expected = None
    for page in range(1, 21):
        try:
            listing = api("/artifacts?" + urllib.parse.urlencode({"name": name, "per_page": 100, "page": page}))
        except json.JSONDecodeError:
            raise IncompleteArtifactListing("Malformed artifact listing JSON") from None
        if not isinstance(listing, dict):
            raise IncompleteArtifactListing("Malformed artifact listing object")
        total, batch = listing.get("total_count"), listing.get("artifacts")
        if type(total) is not int or total < 0 or not isinstance(batch, list) or len(batch) > 100:
            raise IncompleteArtifactListing("Malformed artifact listing fields")
        if total > 2000:
            raise ValueError("Artifact listing exceeded its safety bound")
        if expected is not None and total != expected:
            raise IncompleteArtifactListing("Artifact listing count changed during pagination")
        expected = total
        for item in batch:
            if not isinstance(item, dict) or type(item.get("id")) is not int or item["id"] <= 0:
                raise IncompleteArtifactListing("Malformed artifact listing item")
            if item["id"] in seen:
                raise IncompleteArtifactListing("Artifact list changed during pagination")
            seen.add(item["id"])
            records.append(item)
        if len(records) > total:
            raise IncompleteArtifactListing("Artifact listing exceeds its reported count")
        if len(records) == total:
            return records
        if len(batch) != 100:
            raise IncompleteArtifactListing("Incomplete artifact listing")
    raise ValueError("Artifact listing exceeded its safety bound")


def latest_candidates(source, *, artifact_name=None, workflow=None):
    name = artifact_name or "tcc-v9-collection-" + source.replace(":", "_")
    # Restart the entire read-only snapshot, not an individual page. A partial
    # list never participates in newest-first selection. HTTP failures (including
    # 401/403/429), bounds and candidate/run/archive guard failures propagate.
    for attempt in range(3):
        try:
            records = complete_artifact_listing(name)
            break
        except IncompleteArtifactListing as error:
            print(f"Artifact list {name}: {error} (attempt {attempt + 1}/3)", file=sys.stderr)
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
    return candidates(records, source, lambda run_id: api(f"/runs/{int(run_id)}"), artifact_name=artifact_name, workflow=workflow)


def stage_available(ordered, source, out, fetch=download, *, evgo_baseline=None, dotnl_boundary=None, prepare=None):
    """Select the most recent admissible receipt within a bounded search.

    An invalid archive is not allowed to force a fallback to the much older
    pinned recipe if there is another verified recent archive. Transient API
    and authentication failures are not evidence of an invalid generation.
    """
    rejected = []
    for artifact in ordered:
        ident = artifact["id"]
        try:
            raw = fetch(ident)
        except urllib.error.HTTPError as error:
            if error.code not in (404, 410):
                raise
            rejected.append({"artifactId": ident, "reason": "archive_unavailable"})
        else:
            try:
                if prepare:
                    payload, receipt = prepare(raw, artifact)
                    receipt["rejectedNewerArchives"] = list(rejected)
                    write_candidate(out, payload, receipt)
                    return receipt
                return materialize(raw, source, artifact, out, rejected=rejected,
                                   evgo_baseline=evgo_baseline, dotnl_boundary=dotnl_boundary)
            except (zipfile.BadZipFile, EOFError, KeyError, TypeError, ValueError) as error:
                if Path(out).exists():
                    raise
                rejected.append({"artifactId": ident, "reason": type(error).__name__})
        if len(rejected) >= MAX_ARCHIVE_ATTEMPTS:
            break
    if rejected:
        raise ValueError("No admissible archive in the bounded search: " + json.dumps(rejected))
    raise ValueError("No current collection receipt on the approved Data Lab workflow")


def materialize(data, source, artifact, out, *, rejected=(), evgo_baseline=None, dotnl_boundary=None):
    manifest, payload = verified_files(data, source, artifact)
    # Accept only declared canonical inputs. Raw CSV and legacy crosswalks are
    # never copied to the output, even though their integrity was checked.
    if source == "MA:evgo":
        path = "reports/morocco/evgo/latest-production-stations.json"
        status_path = "reports/morocco/evgo/latest-status-overlay.json"
        lane = json.loads(payload[path])
        status = json.loads(payload[status_path])
        generation = lane["generated_at"]
        if (lane["schema_version"] != 4 or lane["source_host"] != "cp.evgo.ma"
                or status["source_host"] != lane["source_host"] or status["generated_at"] != generation
                or utc(generation) > utc(manifest["created_at"])):
            raise ValueError("EVGO receipt and statuses are from different generations")
        receipt = {"source": source, "runId": artifact["workflow_run"]["id"],
                   "artifactId": artifact["id"], "sourceCommit": artifact["workflow_run"]["head_sha"],
                   "archiveSha256": sha(data), "sourceRetrievedAt": generation,
                   "dataSha256": sha(payload[path]), "publication": False, "rejectedNewerArchives": list(rejected)}
        if evgo_baseline is not None:
            from v9_evgo_refresh import qualify
            qualify(evgo_baseline, payload[path], receipt)
        write_candidate(out, {path: payload[path]}, receipt)
        return receipt
    if source == LBB:
        lane = json.loads(gzip.decompress(payload[LBB_REL]))
        scope, counts = lane["scope"], lane["counts"]
        generation = lane["generatedAt"]
        if (lane["dataset"] != "labornebleue-direct-tcc-v8-idf" or scope["countryCode"] != "FR"
                or scope["onlyDirectCpo"] is not True or scope["partnerTariffsIncluded"] is not False
                or len(lane["stations"]) != counts["publishedStations"]
                or sum(len(s["configurations"]) for s in lane["stations"]) != counts["publishedConfigurations"]
                or utc(generation) > utc(manifest["created_at"])):
            raise ValueError("Invalid La Borne Bleue direct offer generation")
        receipt = {"source": source, "runId": artifact["workflow_run"]["id"],
                   "artifactId": artifact["id"], "sourceCommit": artifact["workflow_run"]["head_sha"],
                   "archiveSha256": sha(data), "sourceRetrievedAt": generation,
                   "dataSha256": sha(payload[LBB_REL]), "publication": False,
                   "rejectedNewerArchives": list(rejected)}
        write_candidate(out, {LBB_REL: payload[LBB_REL]}, receipt)
        return receipt
    if source == "NL:dotnl":
        files = {}
        if dotnl_boundary is None:
            from qualify_v9_dotnl import qualify
            result = qualify(payload, manifest["created_at"])
        else:
            from compile_v9_dotnl_country_preview import area_filter
            files, report = area_filter(payload, manifest["created_at"], dotnl_boundary, sha(dotnl_boundary))
            result = {**report["source"], **{key: report[key] for key in
                      ("allSha256", "stationCount", "configurationCount", "pricedConfigurationCount",
                       "tileCount", "boundary", "state")}}
            files = {"runtime/" + name: body for name, body in files.items()}
            files["country-review.json"] = json.dumps(report, ensure_ascii=False).encode()
        receipt = {**result, "runId": artifact["workflow_run"]["id"], "artifactId": artifact["id"],
                   "sourceCommit": artifact["workflow_run"]["head_sha"], "archiveSha256": sha(data),
                   "rejectedNewerArchives": list(rejected)}
        write_candidate(out, files, receipt)
        return receipt
    if source != FR:
        raise ValueError("No runtime admission adapter registered for " + source)
    directory = "data/national/france-irve-static-v9/"
    dynamic = "data/national/france-irve-dynamic-status-v9.json.gz"
    national = json.loads(payload[directory + "manifest.json"])
    status = json.loads(gzip.decompress(payload[dynamic]))
    retrieved = utc(national["sourceRetrievedAt"])
    if (retrieved > utc(manifest["created_at"]) or not national["pdcCount"]
            or status.get("country") != "FR" or utc(status["generatedAt"]) != retrieved
            or not 0 < status["matchedPdc"] <= national["pdcCount"]):
        raise ValueError("Invalid national source generation")
    receipt = {"source": source, "runId": artifact["workflow_run"]["id"],
               "artifactId": artifact["id"], "sourceCommit": artifact["workflow_run"]["head_sha"],
               "archiveSha256": sha(data),
               "sourceRetrievedAt": national["sourceRetrievedAt"], "allSha256": national["allSha256"],
               "dynamicSha256": sha(payload[dynamic]), "stationCount": national["stationCount"],
               "pdcCount": national["pdcCount"], "dynamicMatchedPdc": status["matchedPdc"],
               "publication": False, "rejectedNewerArchives": list(rejected)}
    files = {rel: value for rel, value in payload.items() if rel.startswith(directory) or rel == dynamic}
    raw = payload.get("raw/france-irve/static.csv")
    if raw and sha(raw) == national.get("sourceSha256"):
        try:
            from irve_site_access import reduce_access
            codes = reduce_access(raw, payload[directory + national["allFile"]])
            files["france-display-source.csv"] = raw
            files["site-access.json"] = json.dumps({"sha": national["allSha256"], "codes": codes}).encode()
        except Exception as error:
            print("Optional IRVE access unavailable", type(error).__name__)
    write_candidate(out, files, receipt)
    return receipt


def write_candidate(out, payload, receipt):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise ValueError("Output already exists; use a new directory")
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        target = Path(temp) / "ready"
        target.mkdir()
        for rel, value in payload.items():
            p = target / PurePosixPath(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(value)
        (target / "source-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        target.rename(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=FR)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--evgo-baseline", type=Path, help="Require EVGO compatibility before selecting an archive")
    parser.add_argument("--dotnl-boundary", type=Path, help="Compile a DOT-NL runtime with the official Kadaster boundary")
    args = parser.parse_args()
    if not SOURCE.fullmatch(args.source):
        parser.error("Expected a country-qualified source")
    if args.evgo_baseline and args.source != "MA:evgo":
        parser.error("--evgo-baseline requires MA:evgo")
    if args.dotnl_boundary and args.source != "NL:dotnl":
        parser.error("--dotnl-boundary requires NL:dotnl")
    boundary = args.dotnl_boundary.read_bytes() if args.dotnl_boundary else None
    baseline = json.loads(args.evgo_baseline.read_bytes()) if args.evgo_baseline else None
    print(json.dumps(stage_available(latest_candidates(args.source), args.source, args.output,
                                     evgo_baseline=baseline, dotnl_boundary=boundary), indent=2))


if __name__ == "__main__":
    main()
