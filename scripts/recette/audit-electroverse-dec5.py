import sys,zipfile,io,json,hashlib,gzip,re,collections,unicodedata
from pathlib import Path
root=Path(sys.argv[1])
gp=lambda f:(root/f).read_bytes()
manifest_bytes=gp("data-manifest.json")
assert hashlib.sha256(manifest_bytes).hexdigest()=="bb9b4d38d93b1460b3a0c4501955f296dcd0e0b5243e26deb658f3b83f9d0ef2"
m=json.loads(manifest_bytes)
def get(f):
 b=gp(f); assert hashlib.sha256(b).hexdigest()==m["files"][f], f
 return json.loads(gzip.decompress(b))
def norm(x):return re.sub(r"[ .*-]", "",unicodedata.normalize("NFKC",str(x or "")).upper())
owners=collections.defaultdict(set)
rows=get("runtime/data/v9/france-static/all.json.gz")
for r in rows:
 for g in r[8]:
  for pdc in g[6]:
   if norm(pdc):owners[norm(pdc)].add(r[0])
b=Path(sys.argv[2]).read_bytes()
assert hashlib.sha256(b).hexdigest()=="ced5667f9163638298e04e0538ebf6e17ceeb5bc967d317dfbf499d43302f56b"
z=zipfile.ZipFile(io.BytesIO(b))
def ending(s):
 n=[k for k in z.namelist() if k.endswith(s)]
 assert len(n)==1,s
 return json.loads(z.read(n[0]))
inv=ending("/inventory/france-current.json")["allIds"]
dates=ending("/checked-at.json")["checkedAt"]
qual=ending("/france-evse/manifest.json")
print("IRVE",len(owners),"location inventory",len(set(inv)),"checks",len(dates),collections.Counter(x[:10] for x in dates.values()))
agg=collections.Counter();candidates={};case={}
target={"FRBMPEBMP10486","FRBMPEBMP10487","FRALLEGO9004281","FREVCE9004281"}
for n in z.namelist():
 if not re.search(r"/tariff_cache/shard-\d+\.json$",n):continue
 for loc,s in json.loads(z.read(n))["stations"].items():
  agg["cached"]+=1
  for e in (s.get("tariff") or {}).get("evses",[]) or []:
   ref=norm(e.get("physicalReference"))
   if not ref:continue
   agg["raw_evse_physical_ref"]+=1
   if ref in target:case.setdefault(ref,[]).append([loc,e.get("pk"),s.get("fetchedAt"),[(c.get("pk"),c.get("kilowatts")) for c in e.get("connectors") or []]])
   if ref not in owners:continue
   if len(owners[ref])!=1:agg["raw_evse_irve_multi_station"]+=1;continue
   candidates.setdefault(ref,[]).append([loc,e.get("pk")])
print("Cache",dict(agg),"matched IRVE ids distinct",len(candidates),"exact unique",sum(len(v)==1 for v in candidates.values()),"case",case)
print("PublishedOffers",qual["stats"].get("publishedOffers"),"Shards",sum(bool(re.search(r"/tariff_cache/shard-\d+\.json$",n)) for n in z.namelist()))
