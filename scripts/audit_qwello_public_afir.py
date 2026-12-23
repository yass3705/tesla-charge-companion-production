#!/usr/bin/env python3
"""Read-only qualification of a retained Qwello AFIR tariff-view against signed IRVE.
No data mutation or publication. Exact candidates still need complete scope proof.
"""
import argparse,collections,decimal,gzip,hashlib,json,re,unicodedata
from pathlib import Path
from email.utils import parsedate_to_datetime
from datetime import datetime
NATIONAL="runtime/data/v9/france-static/"
DYNAMIC="runtime/data/v9/france-irve-dynamic-status.json.gz"
def sha(b):return hashlib.sha256(b).hexdigest()
def norm(s):return re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",str(s)).encode("ascii","ignore").decode().lower()).strip()
def code(s):return re.sub("[^A-Z0-9]","",str(s).upper())
def money(v):
 if set(v)!={"significand","power"} or type(v["significand"]) is not int or type(v["power"]) is not int or v["significand"]<0 or abs(v["power"])>9:raise ValueError("invalid money")
 return decimal.Decimal(v["significand"]).scaleb(v["power"])
def price_grid(r):
 if set(r)-{"id","location","city","country","tariff","currency"}:return None
 t=r.get("tariff",{})
 if t.get("gracePeriodMinutes")!=0:return None
 chunks=t.get("chunks") if t.get("version")=="V2" and set(t)=={"version","chunks","gracePeriodMinutes"} else [t.get("day"),t.get("night")] if t.get("version")=="V1" and set(t)=={"version","day","night","gracePeriodMinutes"} else None
 if not isinstance(chunks,list) or len(chunks)!=2:return None
 try:
  if any(set(c)-{"title","costPerMinute","costPerKwh","time","maxCostTime"} for c in chunks):return None
  day,night=sorted(chunks,key=lambda c:c["time"]["start"])
  if day["time"]!={"start":420,"end":1260} or night["time"]!={"start":1260,"end":420} or "maxCostTime" in day:return None
  e=money(day["costPerKwh"]); m=money(day["costPerMinute"]); cap=money(night["maxCostTime"])
  if e<=0 or m<=0 or cap<=0 or money(night["costPerKwh"])!=e or money(night["costPerMinute"])!=m:return None
 except (KeyError,AttributeError,TypeError,ValueError):return None
 return {"energyEurPerKwh":str(e),"connectedEurPerMinute":str(m),"nightTimeCapEur":str(cap),"nightStart":"21:00","nightEnd":"07:00","timeZone":"Europe/Paris","gracePeriodMinutes":0}
def signed(base):
 pointer=json.loads((base/"current.json").read_bytes()); mb=(base/"data-manifest.json").read_bytes();mf=json.loads(mb)
 if sha(mb)!=pointer["manifestSha256"]:raise ValueError("public manifest mismatch")
 def get(path):
  b=(base/path).read_bytes()
  if sha(b)!=mf["files"][path]:raise ValueError("signed file mismatch")
  return b
 sm=json.loads(get(NATIONAL+"manifest.json"));ab=get(NATIONAL+sm["allFile"])
 if sha(ab)!=sm["allSha256"]:raise ValueError("national manifest all hash mismatch")
 d=json.loads(gzip.decompress(get(DYNAMIC))); ns=json.loads(gzip.decompress(ab))
 if len(ns)!=sm["stationCount"]:raise ValueError("national station count mismatch")
 return pointer,sm,ns,d
def source(receipt,raw):
 if receipt.get("state")!="review_only" or receipt.get("fixture") is not False or receipt.get("publication") is not False or receipt.get("httpStatus")!=200 or receipt.get("url")!="https://tariff-locations-file-production.s3.eu-central-1.amazonaws.com/tariff-view.json" or receipt.get("sha256")!=sha(raw) or receipt.get("bytes")!=len(raw):raise ValueError("source receipt mismatch")
 stamp=parsedate_to_datetime(receipt["lastModified"])
 retrieved=datetime.fromisoformat(receipt["retrievedAt"])
 if stamp>retrieved:raise ValueError("source modification exceeds retrieval")
 return json.loads(raw)
def qualify(rows,sm,ns,d):
 indices=collections.defaultdict(list)
 for st in ns:
  for group in st[8]:
   for k in group[6]:indices[code(k)].append((st,group,k))
 active={code(k) for k in d["enServicePdcIds"]}
 contrary={code(r["id_pdc_itinerance"]) for r in d["records"] if r.get("etat_pdc")!="en_service" and r.get("id_pdc_itinerance")}
 seen=set(); decisions=collections.Counter(); anchors=[]
 for row in rows:
  if row.get("country")!="FRA":continue
  if row.get("currency")!="EUR" or not isinstance(row.get("id"),list) or not row["id"]:raise ValueError("invalid France tariff row")
  grid=price_grid(row)
  for rawid in row["id"]:
   if not re.fullmatch("FRQWC[A-Z0-9]+",rawid) or rawid in seen:raise ValueError("invalid or duplicate exact source ID")
   seen.add(rawid)
   candidates=indices.get(rawid,[])
   if len(candidates)!=1:decisions["absent_or_ambiguous_national_id"]+=1;continue
   st,g,k=candidates[0]; address=norm(st[2]); street=norm(row.get("location","")); city=norm(row.get("city",""))
   if norm(st[5])!="qwello gmbh fr qwc" or not street or not city or not address.startswith(street+" ") or (" "+city+" ") not in (" "+address+" "):decisions["operator_or_address_unproved"]+=1;continue
   if g[2]!="AC" or g[3]<=0 or "Type 2" not in g[1] or sm["siteAccess"].get(st[0])!="open":decisions["national_profile_or_access_unproved"]+=1;continue
   if rawid not in active or rawid in contrary:decisions["national_activity_unproved"]+=1;continue
   if grid is None:decisions["unrepresented_or_incomplete_pricing"]+=1;continue
   decisions["exact_scope_candidate"]+=1
   anchors.append({"sourceEvseId":rawid,"nationalEvseId":k,"stationId":st[0],"kind":g[2],"powerKw":g[3],"operator":st[5],"address":st[2],"grid":grid,"publicationEligible":False})
 return {"sourceEvseIds":len(seen),"decisions":dict(decisions),"exactCandidates":anchors,"publication":False,"qualificationOnly":True}
def main():
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--base",type=Path,required=True);ap.add_argument("--receipt",type=Path,required=True);ap.add_argument("--raw",type=Path,required=True);a=ap.parse_args()
 p,sm,ns,d=signed(a.base);rows=source(json.loads(a.receipt.read_bytes()),a.raw.read_bytes())
 r=qualify(rows,sm,ns,d);r["parentRevision"]=p["revision"];r["sourceSHA256"]=sha(a.raw.read_bytes())
 print(json.dumps(r,sort_keys=True,ensure_ascii=False))
if __name__=="__main__":main()
