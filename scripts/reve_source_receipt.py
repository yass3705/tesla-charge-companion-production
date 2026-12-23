"""Checksum-bound REVE source receipt; never mutate other source rows."""
import json
from datetime import datetime
import re

FOOTER = "snapshot-inputs/source-renewals.json"
ROW_ID = "spain-reve-offers"
SOURCE = "ES:reve_stream"
KEYS = ("runId", "artifactId", "generation")
HEX = re.compile(r"[0-9a-f]{64}")


def stamp(row):
    return datetime.fromisoformat(row["served"]["sourceRetrievedAt"].replace("Z", "+00:00"))


def row_for(doc):
    rows = doc["sources"]
    found = [row for row in rows if row.get("id") == ROW_ID]
    if len(found) != 1 or found[0].get("countries") != ["ES"]:
        raise ValueError("REVE source-renewals row missing or ambiguous")
    return found[0]


def matched(row, marker):
    served = row.get("served", {})
    return served.get("source") == SOURCE and all(served.get(k) == marker.get(k) for k in KEYS)


def replace_row(doc, row):
    row_for(doc)
    return {**doc, "sources": [row if old.get("id") == ROW_ID else old for old in doc["sources"]]}


def encode(doc):
    return (json.dumps(doc, sort_keys=True, separators=(",", ":"))+"\n").encode()


def update(doc, checkpoint, result):
    """Only acknowledge a useful, already validated source batch."""
    old = row_for(doc)
    fields = ("runId", "artifactId", "generation", "head", "source", "state",
              "sourceRetrievedAt", "archiveSha256", "complete", "cycleId",
              "parentRunId", "parentGeneration", "published")
    served = {k:checkpoint[k] for k in fields if k in checkpoint}
    served["overlayCounts"] = result["counts"]
    served["servedOfferCount"] = result["offersAfter"]
    # Partial remains explicit: inherited/unmatched offers are not new observations.
    new = {"countries":["ES"], "id":ROW_ID, "disposition":"partial", "served":served}
    validate(doc, replace_row(doc,new), {k:served[k] for k in KEYS})
    return replace_row(doc,new)


def validate(old_doc, new_doc, marker):
    old, new = row_for(old_doc), row_for(new_doc)
    if replace_row(new_doc, old) != old_doc:
        raise ValueError("REVE receipt delta changed another source")
    served = new.get("served",{})
    if (new.get("disposition") != "partial" or not matched(new,marker)
            or not HEX.fullmatch(str(served.get("archiveSha256")))
            or not re.fullmatch(r"[a-f0-9]{40}", str(served.get("head")))
            or served.get("published") is not False
            or type(served.get("cycleId")) is not int
            or type(served.get("complete")) is not bool
            or served.get("state") not in {"partial", "quota", "complete", "already_complete"}
            or type(served.get("servedOfferCount")) is not int
            or not isinstance(served.get("overlayCounts"),dict)
            or any(type(value) is not int or value < 0 for value in served["overlayCounts"].values())
            or sum(served["overlayCounts"].values()) != served["servedOfferCount"]):
        raise ValueError("Invalid REVE source receipt")
    if (int(old.get("served",{}).get("runId") or 0) > served["runId"]
            or (old.get("served",{}).get("sourceRetrievedAt") and stamp(old) > stamp(new))):
        raise ValueError("REVE source receipt regressed")
