"""Reduce the verified IRVE CSV to anonymous access codes for retained points."""
import csv
import gzip
import io
import json
import re
import unicodedata
from collections import Counter


def fold(value):
    return " ".join(unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower().split())


def classify(row):
    condition = fold(row.get("condition_acces"))
    location = fold(row.get("implantation_station"))
    note = fold(row.get("observations"))
    if re.search(r"\b(non ouvert(?:e|es|s)? au public|interdit au public|(?:reserve\w*|uniquement) (?:au |aux |pour les |a la )?(?:salaries|personnel|employes|flotte interne|residents))\b", note):
        return "restricted"
    if "clientele" in location or "clientele" in condition:
        return "customers"
    if "reserv" in condition or "condition" in condition:
        return "conditional"
    if "libre" in condition or "sans restriction" in condition:
        return "open"
    return "unknown"


def reduce_access(raw, compact):
    stations = json.loads(gzip.decompress(compact))
    points = {row[0]: {p for group in row[8] for p in group[6]} for row in stations}
    facts = {}
    stream = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="")
    sample = stream.readline()
    stream.seek(0)
    reader = csv.DictReader(stream, delimiter=max(",;\t|", key=sample.count))
    if not {"condition_acces", "id_pdc_itinerance"}.issubset(reader.fieldnames or []):
        raise ValueError("IRVE access fields unavailable")
    for row in reader:
        point = (row.get("id_pdc_itinerance") or "").strip()
        site = (row.get("id_station_itinerance") or row.get("id_station_local") or point).strip()
        if point and point in points.get(site, ()):
            code = classify(row)
            values = facts.setdefault(site, {})
            if values.setdefault(point, code) != code:
                values[point] = "mixed"
    result = {}
    for site, values in facts.items():
        codes = set(values.values())
        if set(values) != points[site]:
            codes.add("unknown")
        code = next(iter(codes)) if len(codes) == 1 else "mixed"
        if code != "unknown":
            result[site] = code
    print("IRVE site access", dict(Counter(result.values())))
    return result
