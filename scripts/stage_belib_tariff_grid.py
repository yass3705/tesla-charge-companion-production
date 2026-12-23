"""Apply a verified complete Bélib tariff sheet only to existing exact EVSE scopes."""
import copy,json,math
from datetime import date
from stage_verified_uk_pcpr import encode,sha
CLASSES={"moto","flex","boost","boostPlus"}
ROWS=("visitor","nonResident","day","night2000To2300","night2300To0800")
SUPPORTED={"flex":7,"boost":22,"boostPlus":50}
SOURCE="https://belib.paris/assets/pdf/belib-charging-tariffs-fr-en.pdf"
BOOKING="https://belib.paris/assets/pdf/belib-booking-tariffs-fr-en.pdf"

def verify_grid(charging,booking,observed):
    if set(charging)!= {"effectiveFrom","rows","longConnection"} or set(charging["rows"])!=set(ROWS):
        raise ValueError("charging grid shape")
    effective=date.fromisoformat(charging["effectiveFrom"])
    if effective>date.fromisoformat(observed[:10]):raise ValueError("future price grid")
    for row in ROWS:
        if set(charging["rows"][row])!=CLASSES:raise ValueError("tariff class scope missing")
        for c,values in charging["rows"][row].items():
            expected=({"eurPerKwh"} if row.startswith("night") else {"eurPerKwh","eurPer15MinConnected"}) if c in ("moto","flex") else ({"eurPer15MinConnected"} if c=="boost" else {"eurPerMinuteConnected"})
            if row.startswith("night") and c in ("moto","flex"):expected.add("connectedTimeComponentEur")
            if set(values)!=expected:raise ValueError("unexpected tariff components")
            for key,v in values.items():
                if type(v) not in (int,float) or not math.isfinite(v) or (key=="connectedTimeComponentEur" and v!=0) or (key!="connectedTimeComponentEur" and not .001<=v<=100):
                    raise ValueError("invalid tariff component")
    long=charging["longConnection"]
    if set(long)!={"thresholdHours","eurPerHourAfterThreshold","basis","scope"} or (
       type(long["thresholdHours"]) is not int or not 1<=long["thresholdHours"]<=72 or
       type(long["eurPerHourAfterThreshold"]) not in (int,float) or not .001<=long["eurPerHourAfterThreshold"]<=100 or
       long["basis"]!="connection_time" or long["scope"]!="published Belib tariff sheet; not further narrowed on sheet"):
        raise ValueError("long connection tariff contract")
    if set(booking)!={"effectiveFrom","blocksMinutes",*(c+"Eur" for c in CLASSES)} or booking["blocksMinutes"]!=15 or date.fromisoformat(booking["effectiveFrom"])>date.fromisoformat(observed[:10]):
        raise ValueError("booking tariff scope")
    if any(type(booking[c+"Eur"]) not in (int,float) or not .001<=booking[c+"Eur"]<=100 for c in CLASSES):
        raise ValueError("invalid booking tariff")

def expected_rows(offer,group):
    c=offer.get("metadata",{}).get("chargerClass")
    if c not in SUPPORTED or offer["metadata"].get("publishedPowerKw")!=SUPPORTED[c] or offer["metadata"].get("network")!="Belib" or offer["metadata"].get("connectionBillingExact") is not True or offer["metadata"].get("timeZone")!="Europe/Paris":
        raise ValueError("unapproved historical class")
    if offer.get("countries")!=["FR"] or offer.get("currency")!="EUR" or offer.get("verifiedScope")!="exact_evse" or offer.get("directOperatorOnly") is not False or offer.get("stationIds")!=[] or not isinstance(offer.get("evseIds"),list) or not offer["evseIds"] or len(set(offer["evseIds"]))!=len(offer["evseIds"]) or any(not str(x).startswith("FRV75") for x in offer["evseIds"]):
        raise ValueError("existing scope not exact Paris PDC")
    kinds=offer.get("connectorKinds")
    if (kinds!=["AC"] if c=="flex" else kinds not in (["AC"],["DC"])) or "minPowerKw" in offer or "maxPowerKw" in offer:
        raise ValueError("existing class connector profile")
    if group=="directOffers" and offer.get("selectionId")=="belib-visitor-"+c and not offer.get("customerProfile"):
        return c,[("visitor","allDay","00:00","24:00")]
    if group=="subscriptionOffers" and offer.get("selectionId")=="belib-nonresident" and offer.get("customerProfile")=="nonResident":
        return c,[("nonResident","allDay","00:00","24:00")]
    if group=="subscriptionOffers" and offer.get("selectionId")=="belib-resident" and offer.get("customerProfile")=="residentParis":
        return c,[("day","timeWindow","08:00","20:00"),("night2000To2300","timeWindow","20:00","23:00"),("night2300To0800","timeWindow","23:00","08:00")]
    raise ValueError("customer scope not exact")

def project(doc,proof):
    if doc.get("country")!="FR":raise ValueError("France")
    verify_grid(proof["charging"],proof["booking"],proof["sourceRetrievedAt"])
    grid=proof["charging"]["rows"]
    long=proof["charging"]["longConnection"]
    out=copy.deepcopy(doc)
    counts={"directOffers":0,"subscriptionOffers":0,"changedOffers":0,"unchangedOffers":0}
    ids=set()
    for group in ("directOffers","subscriptionOffers"):
        for o in out[group]:
            if o["id"] in ids:raise ValueError("duplicate exact offer IDs")
            ids.add(o["id"])
            c,rows=expected_rows(o,group)
            old=o["pricing"]
            if old.get("type")!="rules" or len(old.get("rules",[]))!=len(rows) or set(old)!={"type","rules","longConnectionFee"}:
                raise ValueError("unknown historical rule shape")
            copy_before=copy.deepcopy(old)
            for rule,(row,scope,start,end) in zip(old["rules"],rows):
                if (rule.get("scope"),rule.get("start"),rule.get("end"),rule.get("currency"))!=(scope,start,end,"EUR"):
                    raise ValueError("historical time window")
                cell=grid[row][c]
                expected={"scope","start","end","currency"}
                if "eurPerKwh" in cell:
                    expected.add("pricePerKwh")
                if "eurPer15MinConnected" in cell:
                    expected.update(("connectedTimeBlockMinutes","connectedTimeBlockEur","connectedTimeBlockRounding"))
                    if rule.get("connectedTimeBlockMinutes")!=15 or rule.get("connectedTimeBlockRounding")!="started_block":
                        raise ValueError("existing 15 minute charging semantics")
                if "connectedTimeComponentEur" in cell:
                    expected.add("connectedTimeComponentEur")
                if "eurPerMinuteConnected" in cell:
                    expected.add("connectedTimePerMinuteEur")
                if set(rule)!=expected:raise ValueError("charging component type changed")
                if "eurPerKwh" in cell:rule["pricePerKwh"]=cell["eurPerKwh"]
                if "eurPer15MinConnected" in cell:rule["connectedTimeBlockEur"]=cell["eurPer15MinConnected"]
                if "connectedTimeComponentEur" in cell:rule["connectedTimeComponentEur"]=cell["connectedTimeComponentEur"]
                if "eurPerMinuteConnected" in cell:rule["connectedTimePerMinuteEur"]=cell["eurPerMinuteConnected"]
            if set(old["longConnectionFee"])!={"thresholdMinutes","eurPerHourAfterThreshold","basis"} or old["longConnectionFee"]["basis"]!="connection_time":
                raise ValueError("historical long connection scope")
            old["longConnectionFee"]={"thresholdMinutes":long["thresholdHours"]*60,"eurPerHourAfterThreshold":long["eurPerHourAfterThreshold"],"basis":"connection_time"}
            counts[group]+=1
            counts["changedOffers" if old!=copy_before else "unchangedOffers"]+=1
    if not ids:raise ValueError("no existing exact offers")
    observed=proof["sourceRetrievedAt"]
    out["generatedAt"]=observed
    out["sourceEvidence"]={**out.get("sourceEvidence",{}),
        "effectiveFrom":proof["charging"]["effectiveFrom"],
        "fingerprint":sha(encode({"charging":proof["charging"],"booking":proof["booking"]})),
        "chargingPdfSha256":proof["pdfs"]["charging"]["pdfSha256"],
        "bookingPdfSha256":proof["pdfs"]["booking"]["pdfSha256"],
        "tariffObservedAt":observed,"scope":"official Paris charging tariff grid and reservation PDF only; inventory and other terms not reobserved",
        "booking":proof["booking"],"sourceReceipt":{"runId":proof["runId"],"artifactId":proof["artifactId"],"archiveSha256":proof["archiveSha256"]}}
    return out,counts
