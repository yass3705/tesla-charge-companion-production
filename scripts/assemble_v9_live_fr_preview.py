#!/usr/bin/env python3
"""Wire the actual V9 test shell to admitted FR data without touching Pages."""
import argparse
import gzip
import json
import math
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

from build_snapshot import sha256
from stage_v9_collection import FR, LBB, utc

NEW_ID = "france-labb-recipe-exact"
FR_DATA = Path("runtime/data/v9/france-static")
INPUTS = Path("snapshot-inputs/FR")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def direct_rules(stations, annual_fee):
    direct, subscriptions, held = [], [], 0
    def positive(value):
        return type(value) in (float, int) and math.isfinite(value) and value > 0
    for station in stations:
        for offer in station["configurations"]:
            exact = offer["pricing"]["labornebleueExact"]
            subscription = offer.get("subscriptionId")
            rate = exact.get("ratePerMinute")
            model = exact.get("model")
            windows = exact.get("windows") or []
            pricing = None
            if (exact.get("currency") == "EUR" and offer["kind"] == "AC"
                    and subscription in (None, "labornebleue-annual")):
                if model == "per_minute" and not subscription and positive(rate):
                    pricing = {"type": "rules", "rules": [{
                        "scope": "allDay", "start": "00:00", "end": "24:00",
                        "pricePerMinute": rate, "currency": "EUR",
                    }]}
                elif (model == "time_windows"
                      and [(w["start"], w["end"]) for w in windows] == [("08:00", "20:00"), ("20:00", "08:00")]
                      and positive(annual_fee)
                      and all(positive(w.get("ratePerMinute")) for w in windows)
                      and "capEur" not in windows[0]
                      and ((subscription and positive(windows[1].get("capEur")))
                           or (not subscription and "capEur" not in windows[1]))):
                    pricing = {"type": "capped_local_minutes", "rules": [
                        {"scope": "timeWindow", "start": w["start"], "end": w["end"],
                         "pricePerMinute": w["ratePerMinute"], "currency": "EUR",
                         **({"capEur": w["capEur"]} if "capEur" in w else {})}
                        for w in windows]}
            if not pricing:
                held += 1
                continue
            row = {
                "id": offer["id"], "provider": "La Borne Bleue" if subscription else "La Borne Bleue direct",
                "currency": "EUR", "verifiedScope": "exact_evse", "stationIds": [station["stationId"]],
                "evseIds": offer["labornebleueEvseIds"], "connectorKinds": [offer["kind"]],
                "pricing": pricing,
                "metadata": {"verified": True, "source": "La Borne Bleue", "timeZone": "Europe/Paris"},
            }
            if subscription:
                subscriptions.append({**row, "selectionId": subscription, "annualFeeEur": annual_fee,
                                      "source": "La Borne Bleue (tarifs officiels)",
                                      "metadata": {**row["metadata"], "subscriptionName": "La Borne Bleue",
                                                   "coverageNote": "Réseau propre uniquement. Cotisation non incluse dans la session."}})
            else:
                direct.append(row)
    return direct, subscriptions, held


def assemble(root, irve, joined):
    signed = load(root / "manifest.json")
    receipt = load(irve / "source-receipt.json")
    candidate = json.loads(gzip.decompress((joined / "labornebleue-direct-qualified.json.gz").read_bytes()))
    report = load(joined / "report.json")
    if (signed.get("policy") != "fail-closed" or receipt.get("source") != FR or receipt.get("publication") is not False
            or report.get("irve") != receipt or candidate.get("joinQualification") != report
            or report["tariff"]["source"] != LBB or report["tariff"]["publication"] is not False):
        raise ValueError("Invalid live France inputs")
    with tempfile.TemporaryDirectory(dir=root / FR_DATA.parent) as temp:
        target = Path(temp) / "checked"
        subprocess.run([sys.executable, str(Path(__file__).with_name("import_france_irve_from_datalab.py")),
                        "--datalab", str(irve), "--output", str(target)], check=True)
        if sha256(target / "all.json.gz") != receipt["allSha256"]:
            raise ValueError("IRVE imported bytes differ from receipt")
        old = Path(temp) / "original"
        (root / FR_DATA).rename(old)
        try:
            target.rename(root / FR_DATA)
        except OSError:
            old.rename(root / FR_DATA)
            raise
    price_rows, subscriptions, held = direct_rules(candidate["stations"], candidate["scope"].get("subscriptionAnnualFeeEur"))
    if not price_rows or len(price_rows) + len(subscriptions) + held != report["configurations"]:
        raise ValueError("France Direct price admission did not reconcile")
    fresh_path = INPUTS / "recette-labornebleue-direct.json"
    dump(root / fresh_path, {"schemaVersion": 1, "country": "FR",
                            "generatedAt": report["tariff"]["sourceRetrievedAt"], "directOffers": price_rows, "subscriptionOffers": subscriptions})
    registry_path = root / "runtime/data/v9/source-registry.json"
    registry = load(registry_path)
    paused = []
    found_national = False
    for src in registry["sources"]:
        if src["id"] == "france-national":
            found_national = True
            if (Path(src["manifest"]).as_posix() != "data/v9/france-static/manifest.json"
                    or src.get("active") is False):
                raise ValueError("V9 France national source does not use this runtime")
        elif src["id"] == "france-irve-dynamic":
            dynamic = irve / "data/national/france-irve-dynamic-status-v9.json.gz"
            if sha256(dynamic) != receipt["dynamicSha256"]:
                raise ValueError("IRVE status bytes differ from receipt")
            status_path = INPUTS / "recette-irve-status.json.gz"
            (root / status_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dynamic, root / status_path)
            src.update(path="../" + status_path.as_posix(), refresh="verified-recette-only")
        elif set(src.get("countries", [])) == {"FR"} and src.get("active") is not False:
            src.update(active=False, optional=True, disabledReason="not-qualified-on-latest-irve")
            paused.append(src["id"])
    if not found_national:
        raise ValueError("Missing V9 France national source")
    registry["sources"].append({"id": NEW_ID, "kind": "operator-direct", "adapter": "direct-offer-json",
                                "path": "../" + fresh_path.as_posix(), "active": True, "optional": False,
                                "countries": ["FR"], "refresh": "verified-recette-only"})
    dump(registry_path, registry)
    receipt_path = INPUTS / "recette-live.json"
    out = {"productionPublication": False, "irve": receipt, "tariff": report["tariff"],
           "rankableOffers": len(price_rows) + len(subscriptions), "rankableSubscriptions": len(subscriptions), "unrankedJoinedOffers": held,
           "unjoinedOffers": sum(report["heldConfigurations"].values()), "pausedFranceSources": sorted(paused)}
    dump(root / receipt_path, out)
    # Visible on the actual V9 entry point; the rest of the interface is unchanged.
    day = utc(receipt["sourceRetrievedAt"]).strftime("%d/%m/%Y")
    shell = root / "v9-production-shell/index.html"
    html = shell.read_text(encoding="utf-8")
    notice = (f'<aside id="v9-live-recette" role="note" style="padding:0.65rem">'
              f'Recette France · IRVE du {day}. Classement partiel : La Borne Bleue Direct '
              'et abonnement sur les prises AC vérifiées, plus Tesla. Autres tarifs et pays non vérifiés ici.</aside>')
    html, count = re.subn(r"(<body\b[^>]*>)", lambda m: m[1]+notice, html, count=1, flags=re.I)
    if count != 1:
        raise ValueError("Could not display the test scope")
    shell.write_text(html, encoding="utf-8")
    # Do not publish a modified artifact carrying stale file hashes.
    rows = [{"path": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)}
            for p in sorted(root.rglob("*")) if p.is_file() and p != root / "manifest.json"]
    signed.update(files=rows, fileCount=len(rows), bytes=sum(r["bytes"] for r in rows),
                  franceRecetteOnly=receipt_path.as_posix())
    dump(root / "manifest.json", signed)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "irve", "joined"):
        p.add_argument("--"+name, type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(assemble(args.root, args.irve, args.joined), indent=2))
