"""Repsol in Spain: the national register keeps its prices of December 2025, before tax.

With 21 % of tax they equal the operator's own page of that time (0.36, 0.48 and 0.56 €/kWh). The register price
only tells the class of the point; the amount comes from the page, read every day.
"""
import gzip, hashlib, json, re
FOLDER, ID = "runtime/data/v9/spain-reve-offers/", "repsol_es"
INDEX = FOLDER + "manifest.json"
CARDS = {INDEX: {ID: "Repsol"}}
PROVIDER = "REPSOL SOLUCIONES ENERGÉTICAS SA"
CLASSES = {.29: "normal", .3: "normal", .39: "rapid", .4: "rapid", .46: "ultraRapid"}
packed = lambda value: gzip.compress(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(), 9, mtime=0)


def settle(offer, card):
    """True when the offer carries the price of the card."""
    groups, meta = offer["pricing"].get("componentGroups") or [], offer["metadata"]
    if [g["kind"] for g in groups] != ["ENERGY"] or len(groups[0]["rules"]) != 1:
        return False
    # The older offers, kept when the register cannot be read, do not say "allDay": without hours or days it is the same.
    if groups[0]["rules"][0].get("scope", "allDay") != "allDay" or {"start", "end", "daysOfWeek"} & set(groups[0]["rules"][0]):
        return False
    [rule] = groups[0]["rules"]
    own = meta.get("officialCard") or {}
    register = own["registerPricePerKwh"] if own.get("pricePerKwh") == rule["pricePerKwh"] else rule["pricePerKwh"]
    kind = CLASSES.get(round(register, 4))
    if kind is None:
        meta.pop("officialCard", None)  # A new register price speaks for itself.
        return False
    rule["pricePerKwh"] = card["tariff"][kind]
    meta["officialCard"] = {"registerPricePerKwh": register, "pricePerKwh": card["tariff"][kind], "tariffClass": kind, "url": card["url"]}
    return True


def build(card, read):
    """(changed files with the index of the tiles, number of points, one offer per class for the engine check)."""
    index, files, done, seen = json.loads(read(INDEX)), {}, 0, {}
    for tile in index["tiles"]:
        if not re.fullmatch(r"offers_-?\d+_-?\d+\.json\.gz", tile["file"]):
            raise ValueError("unexpected Spanish tile")
        raw = read(FOLDER + tile["file"])
        if hashlib.sha256(raw).hexdigest() != tile["sha256"]:
            raise ValueError("Spanish tile differs from its index")
        if PROVIDER.encode() not in (text := gzip.decompress(raw)) and json.dumps(PROVIDER).encode() not in text:
            continue
        doc = json.loads(text)
        before = json.dumps(doc, sort_keys=True)
        for offer in doc["directOffers"]:
            if offer["provider"] == PROVIDER and settle(offer, card):
                done += 1
                seen.setdefault(offer["metadata"]["officialCard"]["tariffClass"], {"card": ID, "part": "directOffers", "offer": offer})
        if json.dumps(doc, sort_keys=True) != before:
            files[FOLDER + tile["file"]] = packed(doc)
            tile["sha256"] = hashlib.sha256(files[FOLDER + tile["file"]]).hexdigest()
    if not done:
        raise ValueError("no Repsol point left in the Spanish register offers")
    if files:
        files[INDEX] = json.dumps(index).encode()
    return files, done, list(seen.values())
