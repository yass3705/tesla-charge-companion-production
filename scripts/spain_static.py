"""Exploration."""
import gzip, io, json, re, subprocess, sys, zipfile
from collections import Counter, defaultdict
from pathlib import Path
from stage_reve_public_delta import document, api
from stage_reve_completion import generations

STATIC = "runtime/data/v9/spain-static/"


def look(base):
    arts = document("actions/artifacts?name=tcc-reve-inventory&per_page=3")["artifacts"]
    z = zipfile.ZipFile(io.BytesIO(api(f"actions/artifacts/{arts[0]['id']}/zip")))
    state, places = json.loads(z.read("state.json")), json.loads(gzip.decompress(z.read("places.json.gz")))
    print(json.dumps({k: state[k] for k in ("startedAt", "finishedAt", "page", "pages")}), len(places), "read rows", sum(r[2] for r in state["read"]))
    old = json.loads(gzip.decompress((base / STATIC / "all.json.gz").read_bytes()))
    was, P = {r[0]: r for r in old}, list(places.values())
    both = [(was[p["id"]], p) for p in P if p["id"] in was]
    print("old", len(was), "both", len(both))
    say = lambda t, c, n=25: print(t, json.dumps(c.most_common(n) if isinstance(c, Counter) else c, ensure_ascii=False)[:6000])
    say("keys", Counter(k for p in P for k in p))
    say("evse keys", Counter(k for p in P for e in p["evses"] for k in e))
    say("connector keys", Counter(k for p in P for e in p["evses"] for c in e["connectors"] for k in c))
    say("standards", Counter((c.get("standard"), c.get("power_type")) for p in P for e in p["evses"] for c in e["connectors"]), 40)
    say("same name", Counter(a[1] == p.get("name") for a, p in both)); say("ex", [(a[1], p.get("name")) for a, p in both if a[1] != p.get("name")][:12])
    say("same address", Counter(a[2] == p.get("address") for a, p in both)); say("ex", [(a[2], p.get("address"), p.get("postal_code"), p.get("city")) for a, p in both if a[2] != p.get("address")][:12])
    say("moved", Counter(abs(a[3] - float(p["coordinates"]["latitude"])) + abs(a[4] - float(p["coordinates"]["longitude"])) > .001 for a, p in both))
    say("operator", Counter((a[5], p["party_id"], p.get("cpo_name"), p.get("owner")) for a, p in both), 90)
    say("new operators", Counter((p["party_id"], p.get("cpo_name")) for p in P if p["id"] not in was), 60)
    say("country", Counter((p["country_code"], p.get("country")) for p in P))
    codes = lambda p: {e["evse_id"] for e in p["evses"]}
    mine = {e[0] for r in old for e in r[8]}; now = Counter(e["evse_id"] for p in P for e in p["evses"])
    say("codes", {"old": len(mine), "new": len(now), "both": len(mine & set(now)), "twice": sum(n > 1 for n in now.values())})
    say("added by party", Counter(p["party_id"] for p in P for c in codes(p) - mine), 40)
    say("gone by letters", Counter(c.split("*")[1] if "*" in c else c[:5] for c in mine - set(now)), 40)
    kw = {e[0]: (e[2], e[3]) for r in old for e in r[8]}
    say("power change", Counter((kw[e["evse_id"]], max((c.get("max_electric_power") or 0) / 1000 for c in e["connectors"])) for p in P for e in p["evses"] if e["evse_id"] in kw and e["connectors"] and abs(kw[e["evse_id"]][1] - max((c.get("max_electric_power") or 0) / 1000 for c in e["connectors"])) > .01), 20)
    say("no connector", Counter((p["party_id"]) for p in P for e in p["evses"] if not e["connectors"]))
    say("power", Counter(max([(c.get("max_electric_power") or 0) / 1000 for c in e["connectors"]] or [0]) for p in P for e in p["evses"]), 40)
    say("accessibility", Counter(e.get("accessibility") for p in P for e in p["evses"]))
    say("hours", Counter(json.dumps(p.get("opening_times"), sort_keys=True)[:260] for p in P), 25)
    say("hours keys", Counter(k for p in P for k in (p.get("opening_times") or {})))
    say("shapes", [p["opening_times"] for p in P if (p.get("opening_times") or {}).get("exceptional_openings") or (p.get("opening_times") or {}).get("exceptional_closings")][:3])
    say("caps", Counter(c for p in P for e in p["evses"] for c in e.get("capabilities") or [])); say("restrict", Counter(json.dumps(e.get("parking_restrictions")) for p in P for e in p["evses"]))
    say("evse status", Counter(e.get("status") for p in P for e in p["evses"]))
    say("updated", Counter(p.get("last_updated", "")[:7] for p in P), 30)
    tariffs, statuses, receipts = generations()
    say("receipts", receipts)
    say("status sample", list(statuses.values())[:2]); say("tariff sample", [json.dumps(t)[:700] for t in list(tariffs.values())[:1]])
    live = {s["evse_id"] for s in statuses.values() if s.get("evse_id")}
    say("live codes", {"status rows": len(live), "in new": len(live & set(now)), "in old": len(live & mine), "missing": len(live - set(now)), "new without status": len(set(now) - live)})
    say("missing by letters", Counter(c.split("*")[1] if "*" in c else c[:5] for c in live - set(now)), 30)
    say("status values", Counter((s.get("status"), s.get("operational_status")) for s in statuses.values()))
    gone = [r for r in old if r[0] not in places]
    say("gone places", {"n": len(gone), "with a code elsewhere": sum(any(e[0] in now for e in r[8]) for r in gone), "with a live code": sum(any(e[0] in live for e in r[8]) for r in gone)})
    say("edp", [json.dumps(p, ensure_ascii=False)[:1500] for p in P if p["party_id"] == "EDP"][:2])
    say("edp names", Counter((p.get("cpo_name"), p.get("owner")) for p in P if p["party_id"] in ("EDP", "GFX")))


if __name__ == "__main__":
    look(Path(sys.argv[2]))
