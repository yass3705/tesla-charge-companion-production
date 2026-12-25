"""Preserve previously admitted Electroverse exact rows across global snapshot refreshes.
Only prior verified native delta rows, stable exact IRVE identity, and current French scope qualify.
No provider access; hold mismatched identities without blocking unrelated global sources.
"""
import collections
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

PREFIX="snapshot-inputs/FR/platforms/electroverse/"
STATIC="runtime/data/v9/france-static/all.json.gz"
REVIEW="snapshot-inputs/FR/irve-source-review.json.gz"
HEX=re.compile(r"[a-f0-9]{64}")
GROUP='station-profile-tariff-equivalent-v2'
ALIAS='national-registered-operator-alias-exact-v2'
ALIAS_KEYS=frozenset('schema country operatorAlias stationId targetPdcId profile sourceLocationPk sourceEvsePk physicalReference sourceStatus observedAt lotReceipt sourceRawSha256 rawGridSha256 pricingSha256 geometryPin inventoryPin selectionPin irveReceiptSha256 irveVersion proofSha256'.split())
REGISTRY_KEYS=frozenset('registry registryObserved prefix network owner operator registrationType registrationStatus sourceLabel nationalLabel'.split())
# Same closed table as Data Lab scripts/ev_fr_national_operator_alias.mjs, with the registry date, type and status observed.
# FRATL, FRRVE and FREFL are the three exceptions authorised by the project owner on 2026-12-24; their real status is kept.
ACTIVE=('Recharge','Actif')
REGISTRY_RULES={
 ('LIDL','LIDLFRANCE','FRLDL'):('Lidl France','LIDL','LIDL','2026-12-22',*ACTIVE),
 ('RESEAUEBORN','EASYCHARGE','FREBN'):('Réseau eborn','SPBR1','EASY CHARGE','2026-12-22',*ACTIVE),
 ('ZEPHYRE','ZEPHYREFRZP1','FRZP1'):('ZEPHYRE','ZEPHYRE','ZEPHYRE','2026-12-22',*ACTIVE),
 ('BORNECO','BORNECOFRBHM','FRBHM'):('BORNECO','BORNECO','BORNECO','2026-12-22',*ACTIVE),
 ('QWELLO','QWELLOGMBHFRQWC','FRQWC'):('Qwello France SAS','QWELLO FRANCE SAS','QWELLO FRANCE SAS','2026-12-24',*ACTIVE),
 ('ENERSTOCK','ENERSTOCKFRENT','FRENT'):('Enerstock Charging Station','ENERSTOCK','ENERSTOCK','2026-12-24',*ACTIVE),
 ('MOBIVE','CITEOSMOBILITEELECTRIQUEPARISCOGELUMIDF','FRMBI'):('MOBIVE',"Territoire d'Énergie Lot-et-Garonne (TE47)",'COGELUM IDF (CITEOS)','2026-12-24',*ACTIVE),
 ('EASYCHARGE','EASYCHARGEFRECH','FRECH'):('Easy Charge','EASY CHARGE','EASY CHARGE','2026-12-24',*ACTIVE),
 ('DRIVECO','DRIVECOPARTNERNETWORK','FRSSD'):('DRIVECO','DRIVECO','DRIVECO','2026-12-24',*ACTIVE),
 ('ATLANTE','ATLANTEFRANCE','FRALD'):('Alpis - Drive','Alpis','Atlante France','2026-12-24',*ACTIVE),
 ('ATLANTE','ATLANTEFRANCE','FRATL'):('Atlante','-','-','2026-12-24','Recharge','Suspendu'),
 ('REVEOCHARGE','REVEOSYADENFRRVE','FRRVE'):('REVEO','SAS LOAD STATIONS','SAS LOAD STATIONS','2026-12-24','Commun','Actif'),
 ('ROAD','ROADFREFL','FREFL'):('Road','ROAD B.V.','ROAD B.V.','2026-12-24','Commun','Actif'),
}
GROUP_KEYS=frozenset('schema country stationId sourceLocationPk sourceUnits targetPdcIds unresolvedTargetPdcIds profile lotReceipt sourceRawSha256 observedAt pricingSha256 geometryPin inventoryPin selectionPin irveReceiptSha256 irveVersion allSourceUnitsOperational physicalCorrespondence perPdcStatusInferred proofSha256'.split())
# Exact 87 previously published native v1 offers. Official admission 50878825138,
# protected deployment 50879569263; immutable public tree d593276b7a42c69472198f80b45dd8a5b62f562c.
# This allowlist is preservation-only: it does not authorize a new source price.
LEGACY_V1_PDCS=frozenset("""FRALLEGO6000181 FRALLEGO6000182 FRALLEGO6000221 FRALLEGO6000222 FRALLEGO6000461 FRALLEGO6000462 FRALLEGO6000471 FRALLEGO6000472 FRALLEGO6000601 FRALLEGO6000602 FRALLEGO6000611 FRALLEGO6000612 FRALLEGO6000641 FRALLEGO6000642 FRALLEGO6000681 FRALLEGO6000682 FRALLEGO6001181 FRALLEGO6001182 FRALLEGO6001191 FRALLEGO6001192 FRALLEGO6002111 FRALLEGO6002121 FRALLEGO6002122 FRALLEGO6002321 FRALLEGO6002322 FRALLEGO6002331 FRALLEGO6002332 FRALLEGO8001711 FRALLEGO8001712 FRALLEGO8001721 FRALLEGO8001722 FRALLEGO8001811 FRALLEGO8001812 FRALLEGO8001821 FRALLEGO8001822 FRBPEE3EA0070816 FRBPEE3EA0070817 FRECHECAXKX1 FRECHECAXKX2 FRECHECAXKX3 FRECHECFHNC1 FRECHECFHNC2 FRECHECGRBX1 FRECHECGRBX2 FRECHECGRBX3 FRECHECGREB1 FRECHECGREB2 FRECHECGRGM1 FRECHECGRGM2 FRECHECGRGM3 FRECHECGRHB1 FRECHECGRHB2 FRECHECGRJU1 FRECHECGRJU2 FRECHECGRMI1 FRECHECGRMI2 FRECHECGRMI3 FRECHECNLLK1 FRECHECNLLK2 FRECHECNLLK3 FRECHECNZYS1 FRECHECNZYS2 FRECHECNZYS3 FRECHECPZXP1 FRECHECPZXP2 FRECHECRXMB1 FRECHECRXMB2 FRECHECRXMB3 FRECHECSFFF1 FRECHECSFFF2 FRECHECSFFF3 FRECHECTDEQ1 FRECHECTDEQ2 FRECHECTDEQ3 FRECHECYKLY1 FRECHECYKLY2 FRECHECFHNC3 FRECHECYRPN1 FRECHECYRPN2 FRECHECYRPN3 FRECHECZCHN1 FRS28E310975 FRS28E311311 FRS28E313652 FRSE1ESE91BSCA1 FRSE1ESE91BSCA2 FRSE1ESE91BSCA3""".split())
assert len(LEGACY_V1_PDCS)==87
def digest(b): return hashlib.sha256(b).hexdigest()
def encode(x): return json.dumps(x,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode()
def stable_proof(x):
    if isinstance(x,bool) or x is None or isinstance(x,str): return x
    if isinstance(x,(int,float)):
        if not math.isfinite(x): raise ValueError('Nonfinite proof value')
        return {'$number':format(0.0 if x==0 else x,'.6f')}
    if isinstance(x,list): return [stable_proof(y) for y in x]
    if isinstance(x,dict): return {k:stable_proof(v) for k,v in x.items()}
    raise ValueError('Unsupported proof value')
def proof_digest(x): return digest(encode(stable_proof(x)))
def normalized(x): return re.sub(r"[^A-Z0-9]","",str(x).upper())
def read_verified(root, files, name):
    data=(root/name).read_bytes()
    if digest(data)!=files.get(name): raise ValueError(f"Unverified EV preservation input: {name}")
    return data
def parsed(root, files, name):
    data=read_verified(root,files,name)
    return json.loads(gzip.decompress(data) if name.endswith(".gz") else data)
def checked(offer):
    value=offer.get("metadata",{}).get("checkedAt")
    try:
        stamp=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
        return stamp.timestamp() if stamp.tzinfo else None
    except (ValueError,TypeError,AttributeError): return None
def registry_norm(value): return normalized(unicodedata.normalize('NFKD',str(value)))
def registry_valid(proof,targets):
    try:
        if not isinstance(proof,dict) or set(proof)!=REGISTRY_KEYS:return False
        if proof['registry']!='https://afirev.fr/prefixes/consulter-l-annuaire/':return False
        known=REGISTRY_RULES.get((registry_norm(proof['sourceLabel']),registry_norm(proof['nationalLabel']),proof['prefix']))
        return bool(known==tuple(proof[x] for x in ('network','owner','operator','registryObserved','registrationType','registrationStatus')) and targets and all(re.fullmatch(r'FR[A-Z0-9]{3}E[A-Z0-9]+',x) and x.startswith(proof['prefix']+'E') for x in targets))
    except (ValueError,TypeError,KeyError):return False
def offer_marker(offer,kind):
    m=offer.get('metadata',{});update=m.get('tariffUpdateEvidence') or {}
    return update.get('kind')==kind if update else m.get('identityEvidence')==kind
def group_marker(offer):return offer_marker(offer,GROUP)
def alias_marker(offer):return offer_marker(offer,ALIAS)
def alias_profile_stable(e,station,profiles):
    try:
        p=e['profile'];power=float(p['powerKw'])
        if station[0]!=e['stationId'] or len(profiles)!=1:return False
        current,kw,label=next(iter(profiles));match=re.fullmatch(r'IRVE · (CCS|Type 2|CHAdeMO) [0-9.,]+ kW',str(label))
        return bool(match and current==p['current'] and float(kw)==power and match[1]==p['standard'] and registry_norm(station[3])==registry_norm(e['operatorAlias']['nationalLabel']))
    except (ValueError,TypeError,KeyError):return False
def admitted_alias(offer,key):
    m=offer.get('metadata',{});e=m.get('operatorAliasEvidence');update=m.get('tariffUpdateEvidence') or {}
    try:
        if not isinstance(e,dict) or set(e)!=ALIAS_KEYS or e['schema']!='tcc/ev-fr-registered-operator-alias-exact/v2' or e['country']!='FR':return False
        if e['targetPdcId']!=key or not registry_valid(e['operatorAlias'],[key]) or normalized(e['physicalReference'])!=key:return False
        if e['sourceStatus'] not in ('AVAILABLE','CHARGING') or m.get('sourceStatus')!=e['sourceStatus'] or e['observedAt']!=m.get('checkedAt') or e['sourceLocationPk']!=str(m.get('electroverseLocationPk')) or e['sourceEvsePk']!=str(m.get('electroverseEvsePk')) or e['physicalReference']!=m.get('physicalReference'):return False
        if not all(isinstance(e[k],str) and HEX.fullmatch(e[k]) for k in ('lotReceipt','sourceRawSha256','rawGridSha256','pricingSha256','geometryPin','inventoryPin','selectionPin','irveReceiptSha256','irveVersion','proofSha256')):return False
        if e['lotReceipt']!=e['sourceRawSha256'] or e['proofSha256']!=proof_digest({k:v for k,v in e.items() if k!='proofSha256'}) or e['pricingSha256']!=proof_digest(offer.get('pricing')):return False
        if not all(isinstance(e[k],str) and e[k].isdigit() for k in ('sourceLocationPk','sourceEvsePk')):return False
        p=e['profile'];power=float(p['powerKw'])
        if set(p)!={'standard','current','powerKw'} or not math.isfinite(power) or power<=0 or (p['standard'],p['current']) not in {('Type 2','AC'),('CCS','DC'),('CHAdeMO','DC')}:return False
        if update:
            if update.get('kind')!=ALIAS or update.get('aliasProofSha256')!=e['proofSha256'] or update.get('normalizedGridSha256')!=e['pricingSha256'] or update.get('lotReceipt')!=e['lotReceipt'] or update.get('sourceRawSha256')!=e['sourceRawSha256']:return False
            prior=dt.datetime.fromisoformat(update['previousObservedAt'].replace('Z','+00:00'))
            if not prior.tzinfo or prior.timestamp()>=checked(offer):return False
        elif m.get('identityEvidence')!=ALIAS or offer.get('id')!='local-preview:'+key or m.get('lotReceipt')!=e['lotReceipt'] or m.get('sourceRawSha256')!=e['sourceRawSha256']:return False
        return True
    except (ValueError,TypeError,AttributeError,KeyError,OverflowError):return False

def admitted_group(offer,key):
    m=offer.get('metadata',{});e=m.get('groupTariffEvidence');update=m.get('tariffUpdateEvidence') or {}
    try:
        if not isinstance(e,dict) or set(e) not in (GROUP_KEYS,GROUP_KEYS|{'operatorAlias'}) or e['schema']!='tcc/ev-fr-station-profile-tariff-equivalent/v2' or e['country']!='FR': return False
        if e['physicalCorrespondence'] is not False or e['perPdcStatusInferred'] is not False or e['allSourceUnitsOperational'] is not True: return False
        if 'sourceStatus' in m or e['observedAt']!=m.get('checkedAt') or e['sourceLocationPk']!=str(m.get('electroverseLocationPk')): return False
        if not all(isinstance(e[k],str) and HEX.fullmatch(e[k]) for k in ('lotReceipt','sourceRawSha256','pricingSha256','geometryPin','inventoryPin','selectionPin','irveReceiptSha256','irveVersion','proofSha256')): return False
        if e['lotReceipt']!=e['sourceRawSha256'] or e['proofSha256']!=proof_digest({k:v for k,v in e.items() if k!='proofSha256'}) or e['pricingSha256']!=proof_digest(offer.get('pricing')): return False
        units,targets,unresolved=e['sourceUnits'],e['targetPdcIds'],e['unresolvedTargetPdcIds']
        if not all(isinstance(x,list) and x==sorted(set(x)) and x for x in (units,targets,unresolved)) or len(units)!=len(targets) or not set(unresolved)<=set(targets) or key not in unresolved: return False
        if 'operatorAlias' in e and not registry_valid(e['operatorAlias'],targets):return False
        if not all(re.fullmatch(r'FR[A-Z0-9]+',x) for x in targets) or not all(isinstance(x,str) and x.isdigit() for x in units): return False
        profile=e['profile'];power=float(profile['powerKw'])
        if set(profile)!={'standard','current','powerKw'} or not math.isfinite(power) or power<=0 or (profile['standard'],profile['current']) not in {('Type 2','AC'),('CCS','DC'),('CHAdeMO','DC')}:return False
        if update.get('kind')==GROUP:
            if update.get('groupProofSha256')!=e['proofSha256'] or update.get('normalizedGridSha256')!=e['pricingSha256'] or update.get('lotReceipt')!=e['lotReceipt'] or update.get('sourceRawSha256')!=e['sourceRawSha256']: return False
            prior=dt.datetime.fromisoformat(update['previousObservedAt'].replace('Z','+00:00'))
            if not prior.tzinfo or prior.timestamp()>=checked(offer):return False
        else:
            if m.get('identityEvidence')!=GROUP or offer.get('id')!='local-preview:'+key or m.get('lotReceipt')!=e['lotReceipt'] or m.get('sourceRawSha256')!=e['sourceRawSha256'] or 'electroverseEvsePk' in m or 'physicalReference' in m:return False
        return True
    except (ValueError,TypeError,AttributeError,KeyError,OverflowError):return False

def group_target_stable(row,station,profiles):
    if alias_marker(row):return alias_profile_stable(row['metadata']['operatorAliasEvidence'],station,profiles)
    if not group_marker(row):return True
    e=row['metadata']['groupTariffEvidence'];
    if 'operatorAlias' in e:return alias_profile_stable(e,station,profiles)
    p=e['profile'];power=float(p['powerKw'])
    if station[0]!=e['stationId'] or len(profiles)!=1:return False
    current,kw,label=next(iter(profiles));match=re.fullmatch(r'IRVE · (CCS|Type 2|CHAdeMO) [0-9.,]+ kW',str(label))
    return bool(match and current==p['current'] and float(kw)==power and match[1]==p['standard'])

def admitted(offer):
    m=offer.get("metadata",{})
    evidence=m.get("tariffUpdateEvidence") or {}
    key=normalized(offer.get("evseIds",[""])[0]) if len(offer.get("evseIds",[]))==1 else ""
    legacy=(key in LEGACY_V1_PDCS and offer.get("id")=="local-preview:"+key
            and m.get("identityEvidence")=="historical-exact-verified" and m.get("publication") is False
            and m.get("sourceStatus") in ("AVAILABLE","CHARGING")
            and not m.get("lotReceipt") and not m.get("sourceRawSha256") and not evidence)
    receipt=evidence.get("lotReceipt") or m.get("lotReceipt")
    raw=evidence.get("sourceRawSha256") or m.get("sourceRawSha256")
    kind=(m.get("identityEvidence")=="historical-exact-verified" or evidence.get("kind")=="historical-exact-verified")
    native=kind and isinstance(receipt,str) and HEX.fullmatch(receipt) and isinstance(raw,str) and HEX.fullmatch(raw)
    # Legacy native admissions were already reviewed and published; the row held identityEvidence, not inline receipt.
    # This preservation-only gate NEVER admits a new source row from outside the last verified public manifest.
    # A group update takes precedence over an old exact identity marker: current price provenance must be valid.
    # A row first published here keeps its identity once its price list is served as a whole by stage_ev_fr_latest.py.
    mark=m.get("servedIdentityLatestPrice") or {}
    whole=(offer.get("id")=="local-preview:"+key and (offer.get("pricing") or {}).get("type")=="exact_grid"
           and isinstance(mark.get("lotReceipt"),str) and HEX.fullmatch(mark["lotReceipt"]))
    provenance=admitted_group(offer,key) if group_marker(offer) else admitted_alias(offer,key) if alias_marker(offer) else (legacy or native or whole)
    return (provenance
        and offer.get("provider")=="Electroverse" and offer.get("countries")==["FR"] and offer.get("currency")=="EUR"
        and offer.get("verifiedScope")=="exact_evse" and not offer.get("subscriptionId")
        and len(offer.get("evseIds",[]))==1 and normalized(offer["evseIds"][0]).startswith("FR")
        and checked(offer) is not None and not m.get("previewOnly"))
def station_index(rows):
    if not isinstance(rows,list): raise ValueError("Unexpected French static identity schema")
    out=collections.defaultdict(lambda: collections.defaultdict(set))
    for station in rows:
        if not isinstance(station,list) or len(station)<9: raise ValueError("Invalid French station row")
        sid=str(station[0]); lat=float(station[3]); lon=float(station[4]); operator=str(station[5])
        for config in station[8]:
            if len(config)<7: raise ValueError("Invalid French connector row")
            for pdc in config[6]:
                key=normalized(pdc)
                if key:
                    out[key][(sid,lat,lon,operator)].add((config[2],config[3],config[1]))
    return out
def offer_tiles(root, files):
    m=parsed(root,files,PREFIX+"manifest.json")
    if m.get("country")!="FR": raise ValueError("Invalid EV scope")
    tilemap={}
    for t in m["tiles"]:
        name=t["file"]
        if not re.fullmatch(r"t_-?\d+_-?\d+\.json\.gz",name): raise ValueError("Invalid EV tile")
        if t["sha256"]!=files[PREFIX+name]: raise ValueError("EV tile hash differs")
        tile=parsed(root,files,PREFIX+name)
        if tile.get("country")!="FR" or t["count"]!=len(tile["emspOffers"]): raise ValueError("EV tile inventory mismatch")
        if name in tilemap: raise ValueError("Duplicate tile")
        tilemap[name]=tile
    return m,tilemap

def preserve(target,source,old,manifest):
    oldf=old["files"]; newf=manifest["files"]
    required=(PREFIX+"manifest.json",STATIC,REVIEW)
    if not all(p in oldf and p in newf for p in required): return None
    if old["engine"]!=manifest["engine"]: return None
    _,prior=offer_tiles(target,oldf)
    candidates=[(name,row) for name,tile in prior.items() for row in tile["emspOffers"] if admitted(row)]
    if not candidates:return None
    outer_before=newf.copy()
    newm,tiles=offer_tiles(source,newf)
    old_index=station_index(parsed(target,oldf,STATIC))
    new_index=station_index(parsed(source,newf,STATIC))
    by_pdc=collections.defaultdict(list); by_id=collections.defaultdict(list)
    for name,tile in tiles.items():
        for i,row in enumerate(tile["emspOffers"]):
            by_id[row.get("id")].append((name,i,row))
            for pdc in row.get("evseIds",[]):
                by_pdc[normalized(pdc)].append((name,i,row))
    report=collections.Counter()
    held=[];changed=set()
    for name,row in candidates:
        key=normalized(row["evseIds"][0])
        before=old_index.get(key,{});after=new_index.get(key,{})
        if len(before)!=1 or len(after)!=1 or before!=after:
            held.append({"pdc":key,"reason":"identity_missing_ambiguous_or_changed"});report["held_identity"]+=1;continue
        station=next(iter(after));lat,lon=station[1:3]
        if not group_target_stable(row,station,after[station]):
            held.append({'pdc':key,'reason':'verified_group_target_profile_changed'});report['held_group_identity']+=1;continue
        expected="t_"+str(int(lat*2//1))+"_"+str(int(lon*2//1))+".json.gz"
        if expected!=name or expected not in tiles:
            held.append({"pdc":key,"reason":"tile_scope_changed_or_missing"});report["held_tile"]+=1;continue
        current=by_pdc[key]
        if current:
            if len(current)!=1 or len(by_id[row["id"]])!=1 or current[0][2]["id"]!=row["id"] or current[0][0]!=expected:
                held.append({"pdc":key,"reason":"conflicting_current_offer"});report["held_conflict"]+=1;continue
            t,i,nowrow=current[0]
            if admitted(nowrow) and checked(nowrow)>=checked(row):
                report["newer_or_same_verified"]+=1;continue
            tiles[t]["emspOffers"][i]=row;changed.add(t);report["replaced_older"]+=1
        else:
            if by_id[row["id"]]:
                held.append({"pdc":key,"reason":"offer_id_collision"});report["held_conflict"]+=1;continue
            tiles[expected]["emspOffers"].append(row);changed.add(expected);report["restored_missing"]+=1
            by_id[row["id"]].append((expected,len(tiles[expected]["emspOffers"])-1,row))
            by_pdc[key].append((expected,len(tiles[expected]["emspOffers"])-1,row))
    if not changed: return {"counts":dict(report),"held":held}
    for t in newm["tiles"]:
        name=t["file"]
        if name not in changed:continue
        content=gzip.compress(encode(tiles[name]),mtime=0)
        t["count"]=len(tiles[name]["emspOffers"]);t["bytes"]=len(content)
        newf[PREFIX+name]=t["sha256"]=digest(content)
        (source/(PREFIX+name)).write_bytes(content)
    count=sum(t["count"] for t in newm["tiles"])
    if "publishedOffers" in newm.get("stats",{}): newm["stats"]["publishedOffers"]=count
    if "publishedEvses" in newm.get("stats",{}): newm["stats"]["publishedEvses"]=count
    content=encode(newm)
    (source/(PREFIX+"manifest.json")).write_bytes(content);newf[PREFIX+"manifest.json"]=digest(content)
    review=parsed(source,outer_before,REVIEW)
    platform=review["platforms"]["electroverse"]
    if platform["manifestSha256"]!=outer_before[PREFIX+"manifest.json"]:raise ValueError("IRVE review does not bind candidate EV manifest")
    platform["manifestSha256"]=newf[PREFIX+"manifest.json"]
    platform["preservedPriorExactNative"]={"counts":dict(report),"held":held}
    content=gzip.compress(encode(review),mtime=0)
    (source/REVIEW).write_bytes(content);newf[REVIEW]=digest(content)
    assert all(k.startswith(PREFIX) or k==REVIEW for k in newf if newf[k]!=outer_before[k])
    return {"counts":dict(report),"held":held}
