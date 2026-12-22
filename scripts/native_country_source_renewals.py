"""Expose verified native country receipt provenance in the existing public footer."""
from datetime import datetime
import hashlib
import json
import re

REPORT = "snapshot-inputs/source-renewals.json"
COUNTRIES = {"IT": ("italy-pun", "PUN"), "DE": ("germany-production-snapshot", "BNetzA")}


def stamp(text):
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("Native retrieval timestamp must specify timezone")
    return parsed


def annotate(root, manifest):
    receipts = manifest.get("nativeDailyReceipts") or {}
    if not receipts:
        return False
    path = root / REPORT
    old_bytes = path.read_bytes()
    if hashlib.sha256(old_bytes).hexdigest() != manifest["files"].get(REPORT):
        raise ValueError("Source renewal report lacks exact manifest binding")
    doc = json.loads(old_bytes)
    dirty = False
    for country, r in receipts.items():
        key, label = COUNTRIES[country]
        if (r.get("sourceId") != key or not re.fullmatch(r"[a-f0-9]{64}", r.get("sourceSha", ""))
                or any(type(r.get(k)) is not int or r[k] <= 0 for k in ("artifactId", "run"))
                or r.get("mode") not in ("complete", "partial")):
            raise ValueError(f"Unverified native footer receipt: {country}")
        checked = stamp(r["checkedAt"])
        register = r.get("registerDate")
        if country == "DE":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", register or ""):
                raise ValueError("Native German register date is missing")
            date = datetime.strptime(register, "%Y-%m-%d")
            if date.date() > checked.date():
                raise ValueError("Register date is after retrieval")
            # Footer extraction column shows source retrieval; this label marks the different register vintage.
            label += " · registre du " + date.strftime("%d/%m/%Y")
        rows = [row for row in doc["sources"] if row["id"] == key]
        if len(rows) != 1 or rows[0].get("countries") != [country]:
            raise ValueError(f"Unknown or ambiguous footer source: {country}")
        row = rows[0]
        served = {"source": label, "sourceRetrievedAt": r["checkedAt"], "runId": r["run"],
                  "artifactId": r["artifactId"], "sourceSha": r["sourceSha"], "registerDate": register,
                  "state": "partial" if r["mode"] == "partial" else "accepted"}
        # Remove no-admissible staging warnings unrelated to this exact verified native publication.
        marker = {"collection": "IT:pun" if country == "IT" else "DE:bnetza",
                  "runtimeSource": key, "disposition": "native_daily", "runId": r["run"],
                  "artifactId": r["artifactId"], "sourceRetrievedAt": r["checkedAt"]}
        intended = {**row, "served": served, "selection": marker, "disposition": served["state"]}
        if row != intended:
            doc["sources"][doc["sources"].index(row)] = intended
            dirty = True
    if not dirty:
        return False
    raw = (json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))+"\n").encode()
    path.write_bytes(raw)
    manifest["files"][REPORT] = hashlib.sha256(raw).hexdigest()
    return True
