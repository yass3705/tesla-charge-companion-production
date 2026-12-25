"""One offer per tariff instead of one per charging point: the same content, in far fewer bytes for the phone to read.

grouped() writes the served form, single() gives back one offer per point, with its own id, to the scripts that update prices.
"""
import hashlib
import json
import re
from collections import defaultdict

PARTS = ("directOffers", "subscriptionOffers", "emspOffers")
# The application looks a point up inside its offer at every price: lists stay short.
MOST = 60
MARK = "#group-"


def forms(evse):
    return (("{evse}", evse), ("{evse-}", re.sub(r"[^A-Za-z0-9]", "-", evse)), ("{EVSE}", re.sub(r"[^A-Za-z0-9]", "", evse).upper()))


def single(doc):
    out = {**doc}
    for part in PARTS:
        if part in doc:
            out[part] = rows = []
            for offer in doc[part]:
                if MARK not in offer["id"]:
                    rows.append(offer)
                    continue
                model = offer["id"].split(MARK)[0]
                for evse in offer["evseIds"]:
                    name = model
                    for token, value in forms(evse):
                        name = name.replace(token, value)
                    rows.append({**json.loads(json.dumps(offer)), "id": name, "evseIds": [evse]})
    return out


def grouped(doc):
    out = {**doc}
    for part in PARTS:
        if part not in doc:
            continue
        groups, rows = defaultdict(list), []
        for offer in doc[part]:
            evses = offer.get("evseIds") or []
            model = next((offer["id"].replace(value, token) for token, value in forms(evses[0]) if value in offer["id"]), None) if len(evses) == 1 else None
            if model is None or MARK in model:
                rows.append(offer)
            else:
                groups[json.dumps({**offer, "id": model, "evseIds": None}, sort_keys=True, ensure_ascii=False)].append((evses[0], offer))
        for content, found in groups.items():
            found.sort(key=lambda x: x[0])
            code = hashlib.sha256(content.encode()).hexdigest()[:12]
            for i in range(0, len(found), MOST):
                some = found[i:i + MOST]
                rows.append(some[0][1] if len(some) == 1 else {**some[0][1], "id": f"{json.loads(content)['id']}{MARK}{code}-{i // MOST}", "evseIds": [e for e, _ in some]})
        out[part] = rows
    return out
