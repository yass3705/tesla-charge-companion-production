"""Preserve non-price official methodology receipts across global rebuilds."""
import json
from stage_fr_official_scope import ROUTES,paths,route_ok,REGISTRY,RENEWALS,COMPONENT
from stage_verified_uk_pcpr import sha,encode,row
from stage_v9_collection import utc
def retain(root,previous,candidate,fetch):
 if not all(name in m for m in (previous,candidate) for name in (REGISTRY,RENEWALS)):return {}
 root=root.resolve()
 def read(name,old):
  p=root/name
  if not p.resolve().is_relative_to(root) or p.is_symlink():raise ValueError("unsafe methodology receipt")
  raw=fetch(name) if old else p.read_bytes()
  if sha(raw)!=(previous if old else candidate).get(name):raise ValueError("methodology receipt digest")
  return raw
 old_reg,new_reg=[json.loads(read(REGISTRY,x)) for x in (True,False)]
 old_rows,new_rows=[json.loads(read(RENEWALS,x)) for x in (True,False)]; changed=False
 for source in ROUTES:
  rid,_=paths(source)
  try:
   route_ok(old_reg,source);route_ok(new_reg,source);old=row(old_rows,rid);new=row(new_rows,rid)
  except (ValueError,KeyError):continue
  proof=old.get("componentReceipts",{}).get(COMPONENT,{})
  other=new.get("componentReceipts",{}).get(COMPONENT,{})
  if proof.get("decision")!="current_official_scope_only_no_exact_tariff_reconfirmation" or proof.get("pricesUpdated")!=0 or proof.get("tariffDateRenewed") is not False:continue
  if other and utc(other["sourceRetrievedAt"])>=utc(proof["sourceRetrievedAt"]):continue
  new.setdefault("componentReceipts",{})[COMPONENT]=proof;changed=True
 if not changed:return {}
 body=encode(new_rows);(root/RENEWALS).write_bytes(body)
 return {RENEWALS:{"sha256":sha(body),"bytes":len(body)}}
