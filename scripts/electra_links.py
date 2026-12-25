"""Links between Electra locations and register stations whose codes differ, and tariffs told apart by their use.

Rules asked for by the project owner on 2026-12-25, for points that no exact code claims:
  code_variant        the two codes differ by a trailing connector number, at the same place
  same_station        other codes of the location are in that very station
  operator_and_place  same operator, same spot, same kinds of connector and same top power
A location with two tariffs also needs to know which connector pays which: see price_use, by_use and by_order.
Two operator names are the same network when exact codes or repeated coincidences of place and equipment confirm it.
Measured on the 32,000 locations whose codes are all known: the price found this way is the right one 99.9 % of the time.
"""
import math, re, unicodedata
from collections import Counter, defaultdict

RULES = ("code_variant", "same_station", "operator_and_place")
SAME_PLACE, SPOT, CLOSE, CLUSTER = 150, 15, 50, 20
CODE_PAIRS, PLACE_PAIRS, USES, SHARE = 5, 12, 3, .98
# Networks whose fast charging costs more than slow charging at every station where Electroverse gives both exact prices
# (25 December 2026: DRIVECO 313 stations, Shell Recharge 23, Allego 19). Never assumed elsewhere: Greenflux has 32 exceptions.
FAST_DEARER = {"DRIVECO", "SHELLRECHARGE", "ALLEGO"}
STOP = set("RUE AVENUE AV BD BOULEVARD PLACE ROUTE CHEMIN ALLEE PARKING DE DU DES LA LE LES ET EN AUX AU STATION BORNE RECHARGE FRANCE IMPASSE SUR SAINT ZA ZAC ZI".split())
fold = lambda x: unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode().upper()
label = lambda x: re.sub("[^A-Z0-9]", "", fold(x))
words = lambda *x: {w for v in x for w in re.split("[^A-Z0-9]+", fold(v)) if len(w) >= 3 and w not in STOP}
band = lambda kw: round(kw) if kw < 30 else round(kw / 10) * 10
same_power = lambda a, b: abs(a - b) <= max(2, .12 * max(a, b))


def variant(u, c):
    """The two codes differ by a trailing connector number."""
    a, b = sorted((u, c), key=len)
    return len(a) >= 8 and len(b) - len(a) <= 3 and b.startswith(a) and b[len(a):].isdigit()


def explained(unknown, links, known):
    """unknown code of a location -> profile of the linked register code, when the link tells which connector it is."""
    if links and all(rule == 2 for rule, _ in links.values()):
        return dict.fromkeys(unknown)  # same kinds and same top power were required of the whole location
    out = {}
    for u in unknown:
        profiles = {known[c]["profile"] for c, (rule, _) in links.items() if rule == 0 and variant(u, c)}
        if len(profiles) == 1 and None not in profiles:
            out[u] = profiles.pop()
    return out


def metres(a, b, c, d):
    return 111320 * math.hypot(a - c, (b - d) * math.cos(math.radians(a)))


class Links:
    def __init__(self, places, rows, known, key, kind, network):
        self.known, self.stations, grid = known, [], defaultdict(list)
        self.grid, self.at = grid, defaultdict(list)
        for r in rows:
            points = {}
            for g in r[8]:
                for c in g[6] or []:
                    if key(c) in known:
                        points.setdefault(key(c), set()).add((g[2], g[3]))
            if points:
                s = {"id": r[0], "lat": r[3], "lon": r[4], "names": {label(r[5]), label(r[10] if len(r) > 10 else "")} - {""}, "operator": label(r[5]), "points": points, "words": words(r[1], r[2])}
                self.stations.append(s)
                grid[int(r[3] * 500), int(r[4] * 350)].append(s)
                for c in points:
                    self.at[c].append(s)
        self.places = []
        for p in places:
            geo = p.get("coordinates") or {}
            if all(isinstance(geo.get(k), (int, float)) for k in ("latitude", "longitude")):
                codes = {key(e.get("evseId")) for e in p.get("evses") or []} - {""}
                self.places.append({"id": p["id"], "lat": geo["latitude"], "lon": geo["longitude"], "codes": codes, "exact": {c for c in codes if c in known}, "network": label(network(p)),
                                    "kinds": {kind(c) for c in p.get("connectorTypes") or []}, "kw": (p.get("maxPower") or 0) / 1000, "words": words(p.get("name"), p.get("address"))})
        self.claimed = {c for p in self.places for c in p["exact"]}
        self.pairs = self.networks()

    def near(self, p, radius):
        i, j = int(p["lat"] * 500), int(p["lon"] * 350)
        found = ((metres(p["lat"], p["lon"], s["lat"], s["lon"]), s) for x in range(i - 1, i + 2) for y in range(j - 1, j + 2) for s in self.grid.get((x, y), ()))
        return sorted(((d, s) for d, s in found if d <= radius), key=lambda t: (t[0], t[1]["id"]))

    def networks(self):
        by_code, by_place = Counter(), Counter()
        for p in self.places:
            for operator in {s["operator"] for c in p["exact"] for s in self.at[c] if metres(p["lat"], p["lon"], s["lat"], s["lon"]) <= SAME_PLACE}:
                by_code[p["network"], operator] += 1
            around = self.near(p, CLOSE)
            spot = [s for d, s in around if d <= SPOT]
            if spot and len({s["operator"] for _, s in around}) == 1 and self.alike(p, spot, {c for s in spot for c in s["points"]}) and p["words"] & set().union(*(s["words"] for s in spot)):
                by_place[p["network"], spot[0]["operator"]] += 1
        return {k for k, n in by_code.items() if n >= CODE_PAIRS} | {k for k, n in by_place.items() if n >= PLACE_PAIRS}

    @staticmethod
    def alike(p, stations, codes):
        profiles = {x for s in stations for c, v in s["points"].items() if c in codes for x in v}
        return bool(profiles) and {k for k, _ in profiles} == p["kinds"] and same_power(max(w for _, w in profiles), p["kw"])

    def same_network(self, p, s):
        n = p["network"]
        return (n, s["operator"]) in self.pairs or len(n) >= 4 and any(len(o) >= 4 and (o in n or n in o) for o in s["names"])

    def candidates(self, p):
        """register code -> (rule, metres) for one location."""
        out, unknown = {}, p["codes"] - p["exact"]
        if not unknown:
            return out
        around = self.near(p, SAME_PLACE)
        free = lambda s: [c for c in s["points"] if c not in self.claimed]
        for d, s in around:
            for c in free(s):
                if any(variant(u, c) for u in unknown):
                    out.setdefault(c, (0, d))
        own = {id(s): (d, s) for d, s in around if any(c in p["exact"] for c in s["points"])}
        for d, s in own.values():
            for c in free(s):
                out.setdefault(c, (1, d))
        if out or p["exact"]:
            return out
        mine = [(d, s) for d, s in around if d <= CLOSE and free(s) and self.same_network(p, s)]
        if mine:
            first = mine[0][1]
            group = [s for _, s in mine if s["operator"] == first["operator"] and metres(first["lat"], first["lon"], s["lat"], s["lon"]) <= CLUSTER]
            codes = {c for s in group for c in free(s)}
            if self.alike(p, group, codes) and (mine[0][0] <= SPOT or len(p["codes"]) in (len(codes), 2 * len(codes))):
                out = {c: (2, mine[0][0]) for c in codes}
        return out

    def all(self):
        return {p["id"]: found for p in self.places if (found := self.candidates(p))}


def family(codes):
    """The code prefix of a location: one brand often gathers local networks that each have their own prices."""
    return Counter(c[:5] for c in codes).most_common(1)[0][0] if codes else None


def price_use(places, known, compiled, content, plain, key, network, linked=None):
    """(network, price) -> the kind of connector, and the kind and power, on which places charge this one price; the kind
    is also learned for (network, code prefix, price)."""
    kinds, powers = defaultdict(Counter), defaultdict(Counter)
    for p in places:
        prices = {fingerprint(t, compiled, content, plain) for t in p.get("chargeTariffs") or []}
        codes, links = [key(e.get("evseId")) for e in p.get("evses") or []], (linked or {}).get(p["id"], {})
        profiles = [(known.get(c) or {}).get("profile") for c in codes]
        if len(prices) == 1 and None not in prices and links and None in profiles:
            # A connector number more or less: the linked code tells the kind, for the local network only.
            clear = explained([c for c in codes if c not in known], links, known)
            local = {(known[c]["profile"] if c in known else clear.get(c) or (None,))[0] if c not in known or known[c]["profile"] else None for c in codes}
            if len(local) == 1 and None not in local:
                kinds[network(p), family([*links, *(c for c in codes if c in known)]), *prices][local.pop()] += 1
        if len(prices) == 1 and None not in prices and profiles and all(profiles):
            at = network(p), *prices
            if len({k for k, _ in profiles}) == 1:
                kinds[at][profiles[0][0]] += 1
                kinds[network(p), family(codes), *prices][profiles[0][0]] += 1
            if len({(k, band(w)) for k, w in profiles}) == 1:
                powers[at][profiles[0][0], band(profiles[0][1])] += 1
    settle = lambda seen: {a: k for a, n in seen.items() for k, m in n.most_common(1) if m >= USES and m / sum(n.values()) >= SHARE}
    return settle(kinds), settle(powers)


def fingerprint(tariff, compiled, content, plain):
    pricing = compiled.get(content(tariff))
    return repr(plain(pricing)) if pricing else None


def by_order(place, profiles, present, reference, compiled, content, plain):
    """profile -> (tariff, proof): of two tariffs, the dearer one is on the kind of connector that is dearer at this very
    station in Electroverse. reference: kind -> the energy prices read there. Checked on some 2,000 stations whose answer was
    also known by another proof (25 December 2026): 9,287 comparisons, no contradiction."""
    tariffs = {fingerprint(t, compiled, content, plain): t for t in place.get("chargeTariffs") or []}
    if None in tariffs or len(tariffs) != 2 or present != {"AC", "DC"} or any(len(reference.get(k) or ()) != 1 for k in present):
        return {}
    low, high = sorted(tariffs.values(), key=lambda t: energy(compiled[content(t)]))
    slow, fast = (next(iter(reference[k])) for k in ("AC", "DC"))
    if slow == fast or energy(compiled[content(low)]) == energy(compiled[content(high)]):
        return {}
    return {p: (high if (p[0] == "DC") == (fast > slow) else low, "same_price_order_as_electroverse_here") for p in profiles if p}


def energy(pricing):
    return max(r.get("pricePerKwh") or 0 for r in pricing["rules"])


def by_use(place, profiles, present, use, compiled, content, plain, network, prefix=None):
    """profile -> (tariff, proof) when the use of each price elsewhere in the network tells the tariffs of a location apart."""
    tariffs = {fingerprint(t, compiled, content, plain): t for t in place.get("chargeTariffs") or []}
    if None in tariffs or len(tariffs) < 2:
        return {}
    kinds, powers = use
    real, out, name = {p for p in profiles if p}, {}, network(place)
    if present == {"AC", "DC"}:
        seen = {f: {kinds.get((name, f)), kinds.get((name, prefix, f))} - {None} for f in tariffs}
        if any(len(k) > 1 for k in seen.values()):
            return {}
        owns = {k: [f for f in tariffs if seen[f] == {k}] for k in present}
        left = [f for f in tariffs if not seen[f]]
        if len(left) == 1 and len(tariffs) == 2 and None not in profiles:
            [first] = [k for k in present if owns[k]]
            if len({band(w) for k, w in real if k == first}) > 1:
                return {}
            owns[({"AC", "DC"} - {first}).pop()] = left
        elif left:
            [low, high] = sorted(tariffs, key=lambda f: tariffs[f].get("currentPricePerKwh") or 0) if len(tariffs) == 2 else (None, None)
            cost = [tariffs[f].get("currentPricePerKwh") or 0 for f in (low, high) if f]
            if label(name) in FAST_DEARER and None not in profiles and len({(k, band(w)) for k, w in real}) == 2 and cost and 0 < cost[0] < cost[1]:
                return {p: (tariffs[high if p[0] == "DC" else low], "dearer_tariff_on_fast_charging") for p in real}
            return {}
        if all(len(v) == 1 for v in owns.values()):
            price = {k: tariffs[v[0]].get("currentPricePerKwh") or 0 for k, v in owns.items()}
            if price["DC"] < price["AC"]:
                return {}
        out = {p: owns[p[0]][0] for p in real if len(owns[p[0]]) == 1}
    elif all((name, f) in powers for f in tariffs):
        for p in real:
            fits = [f for f in tariffs if powers[name, f] == (p[0], band(p[1]))]
            if len(fits) == 1:
                out[p] = fits[0]
    return {p: (tariffs[f], "price_used_on_this_connector_only") for p, f in out.items()}
