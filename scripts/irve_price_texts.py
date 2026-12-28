"""Prices some operators write in words in the national register, field "tarification".

Only a bare price per kWh that says it includes tax is read, on networks that publish nothing better. All other words are held.
"""
import re
from datetime import datetime, timedelta

FILE, COLLECTION = "irve-price-texts-france.json.gz", "FR:irve_price_texts"
CODES = re.compile(r"FR(?:WGO|EVM|PVD).+")
PRICE = r"(\d+(?:[.,]\d{1,3})?) ?€"
WORDS = re.compile(rf"{PRICE} ?TTC ?(?:/|par) ?kWh(?: ?\({PRICE} ?HT\))?|{PRICE} ?/ ?kWh ?TTC", re.I)
AGE = timedelta(days=400)  # A row its operator has not touched for more than a year no longer proves a price.


def compiler(load, key, Held, tools):
    hold, energy, *_ = tools

    def wording(text):
        m = WORDS.fullmatch(text.strip(" ."))
        if not m:
            hold("price_without_the_word_ttc" if "ttc" not in text.lower() else "wording_not_understood")
        price, bare = (float(v.replace(",", ".")) if v else None for v in (m[1] or m[3], m[2]))
        if bare and abs(bare * 1.2 - price) > .006:
            hold("tax_does_not_add_up")
        return energy(price)

    def irve_texts(files, out):
        doc = load(files[FILE])
        if doc["dataset"] != "irve-price-texts-france" or doc["country"] != "FR":
            raise ValueError("register texts contract changed")
        said, limit = {}, datetime.fromisoformat(doc["generatedAt"].replace("Z", "+00:00")).replace(tzinfo=None) - AGE
        for row in doc["rows"]:
            for code in map(key, row["evses"]):
                if CODES.fullmatch(code):
                    said.setdefault(code, []).append(row)
        for code, _, _ in out.register.scope(lambda r, c: c in said):
            try:
                if code in out.register.elsewhere:
                    hold("already_priced_by_the_operator")
                if len({r["text"] for r in said[code]}) != 1:
                    hold("several_wordings")
                if any(not r["oldest"] or datetime.fromisoformat(r["oldest"]) < limit for r in said[code]):
                    hold("old_declaration")
                pricing = wording(said[code][0]["text"])
            except Held as reason:
                out.held[str(reason)] += 1
                continue
            out.exact(code, pricing, doc["generatedAt"])
    return irve_texts
