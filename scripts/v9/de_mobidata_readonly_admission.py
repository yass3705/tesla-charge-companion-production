"""Read-only Germany AFIR/MobiData qualification; no network, no mutation.
A candidate with an incomplete provider association archive is diagnostic only.
Caller must provide immutable verified archive and exact public manifest bytes.
"""
import csv, io, json, gzip, hashlib, zipfile, re, math
from decimal import Decimal
from collections import Counter

def sha(b): return hashlib.sha256(b).hexdigest()
def norm_id(x): return re.sub(r"[^A-Z0-9]", "", str(x).upper())
def norm_text(x): return " ".join(str(x).strip().casefold().split())
def number(s): return Decimal(str(s).replace(",", "."))
def require(ok, reason):
    if not ok: raise ValueError(reason)
def distance(a, b):
    lat, lon = map(float, a)
    lat2, lon2 = map(float, b)
    return math.hypot((lat-lat2)*111320, (lon-lon2)*111320*math.cos(math.radians(lat)))

def read_register(archive, expected_archive_sha, expected_csv_sha, expected_run):
    require(sha(archive)==expected_archive_sha,"register_archive_digest")
    z=zipfile.ZipFile(io.BytesIO(archive))
    require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),"register_archive_integrity")
    rec=json.loads(z.read("receipt.json")); raw=z.read("register.csv")
    require(str(rec["run"])==str(expected_run) and rec["country"]=="DE" and
            rec["sourceSha"]==rec["files"]["register.csv"]==expected_csv_sha==sha(raw),"register_receipt_binding")
    rr=csv.reader(io.StringIO(raw.decode("utf-8-sig")),delimiter=";")
    header=next((x for x in rr if x and x[0]=="Ladeeinrichtungs-ID"),None)
    require(header is not None,"register_header")
    for x in ("Ladeeinrichtungs-ID","Betreiber","Status","Anzahl Ladepunkte","Straße","Hausnummer","Postleitzahl","Ort","Breitengrad","Längengrad","Informationen zum Parkraum"):
        require(x in header,"register_column")
    for n in range(1,7):
        for x in ("Steckertypen","Nennleistung Stecker","EVSE-ID"):
            require(x+str(n) in header,"register_point_column")
    sites={}; count=Counter()
    for values in rr:
        if not values or not values[0].isdigit():continue
        row=dict(zip(header, values))
        rid=row["Ladeeinrichtungs-ID"]
        if rid in sites: sites[rid]=None
        else: sites[rid]=row
        for n in range(1,7):
            i=norm_id(row.get("EVSE-ID"+str(n),""))
            if i.startswith("DE") and len(i)>5:count[i]+=1
    return rec,sites,count

def read_public(public_manifest, expected_manifest_sha, all_gzip, tile_gzip, tile_file, site_id):
    require(sha(public_manifest)==expected_manifest_sha,"public_manifest_digest")
    m=json.loads(public_manifest)
    f=m["files"]; all_path="snapshot-inputs/DE/all.json.gz"; tile_path="snapshot-inputs/DE/tiles/"+tile_file
    require(sha(all_gzip)==f[all_path] and sha(tile_gzip)==f[tile_path],"public_data_sha")
    all_sites=json.loads(gzip.decompress(all_gzip))["sites"]
    tile_sites=json.loads(gzip.decompress(tile_gzip))
    require(isinstance(tile_sites,list),"public_tile_schema")
    a=[s for s in all_sites if s["id"]==site_id]
    t=[s for s in tile_sites if s["id"]==site_id]
    require(len(a)==len(t)==1 and a[0]==t[0],"public_site_unique_and_equal")
    occurrences=Counter(norm_id(e) for s in all_sites for e in s.get("evseIds",[]))
    return a[0],occurrences

def exact_profiles(row, source_site, source_evses, live, count, occurrences, csv_sha, register):
    require(row is not None,"equipment_duplicate_or_missing")
    require(row["Status"]=="In Betrieb" and row["Informationen zum Parkraum"]=="Keine Beschränkung","national_operational_public_scope")
    require(live["countryCode"]=="DE" and source_site["country"]=="DEU" and source_site["publish"] is True,"country_public_scope")
    require(row["Ladeeinrichtungs-ID"] in live["nationalObservation"]["equipmentIds"] and
            live["nationalObservation"]["origin"]["sourceSha"]==csv_sha and str(live["nationalObservation"]["origin"]["run"])==str(register["run"]),"live_national_receipt_link")
    require(norm_text(row["Betreiber"])==norm_text(source_site["operator"]["name"])==norm_text(live["operator"]),"operator_mismatch")
    address=f'{row["Straße"]} {row["Hausnummer"]}'
    live_address=live["address"]
    require(norm_text(address)==norm_text(source_site["address"])==norm_text(f'{live_address["street"]} {live_address["houseNumber"]}') and
            row["Postleitzahl"]==source_site["postal_code"]==live_address["postalCode"] and
            norm_text(row["Ort"])==norm_text(source_site["city"])==norm_text(live_address["city"]),"address_mismatch")
    coord=(number(row["Breitengrad"]),number(row["Längengrad"]))
    a=source_site["coordinates"]; b=live["coordinates"]
    require(distance(coord,(a["latitude"],a["longitude"]))<=20 and distance(coord,(b["latitude"],b["longitude"]))<=20,"coordinate_mismatch")
    n=int(row["Anzahl Ladepunkte"])
    require(n in range(1,7) and n==live["declaredChargePoints"]==len(source_evses)==len(live["evseIds"]),"station_count_mismatch")
    source_ids=[norm_id(e["evse_id"]) for e in source_evses]
    live_ids=[norm_id(e) for e in live["evseIds"]]
    require(len(set(source_ids))==len(source_ids) and set(source_ids)==set(live_ids),"source_station_identity_mismatch")
    profiles={}
    for i in range(1,n+1):
        key=norm_id(row["EVSE-ID"+str(i)])
        require(key in source_ids and count[key]==occurrences[key]==1,"national_id_not_unique")
        source=source_evses[source_ids.index(key)]
        lp=live["evseIds"][live_ids.index(key)]
        require(len(source["connectors"])==1,"source_connector_ambiguous")
        c=source["connectors"][0]; p=number(row["Nennleistung Stecker"+str(i)]); national_type=row["Steckertypen"+str(i)]
        kind=("AC" if national_type in ("AC Typ 2 Steckdose","AC Typ 2 Fahrzeugkupplung") and c["standard"]=="IEC_62196_T2" and c["power_type"] in ("AC_1_PHASE","AC_3_PHASE") else
              "DC" if national_type=="DC Fahrzeugkupplung Typ Combo 2 (CCS)" and c["standard"]=="IEC_62196_T2_COMBO" and c["power_type"]=="DC" else None)
        require(kind is not None and p>0 and p*1000==number(c["max_electric_power"]),"point_profile_conflict")
        profiles[lp]={"kind":kind,"powerKw":float(p)}
    require(len(profiles)==n,"profile_duplicate")
    existing=live.get("nativeConnectorProfiles",{})
    require(all(k not in existing or existing[k]==v for k,v in profiles.items()),"existing_native_profile_conflict")
    return profiles

def price_candidate(e, live, profiles, source_id, tariff, association, attribution, retrieved_at, csv_sha):
    c=e["connectors"][0]; uid=e["uid"]; key=norm_id(e["evse_id"])
    matches=[x for x in profiles if norm_id(x)==key]
    require(len(matches)==1,"profile_target")
    target=matches[0]
    require(association["source"]==tariff["source"]==source_id and association["audience"]=="AD_HOC_PAYMENT" and association["tariff_id"]==tariff["id"],"tariff_association_scope")
    require(not association.get("end_date_time") and association["start_date_time"]<=retrieved_at,"tariff_association_date")
    require([x for x in association["evses"] if x.get("evse_uid")==uid]==[{"evse_uid":uid}] and not association.get("connectors"),"tariff_evse_association")
    require(c.get("tariff_ids")==[tariff["original_id"]],"connector_tariff_original_binding")
    require(tariff["currency"]=="EUR" and tariff["tax_included"]=="YES","currency_tax")
    elements=tariff["elements"]; require(len(elements)==1 and set(elements[0])=={"price_components"},"tariff_restrictions")
    pcs=elements[0]["price_components"];require(len(pcs)==1,"multiple_fee_components")
    pc=pcs[0]
    require(set(pc)=={"type","price","taxes","tax_included"} and pc["type"]=="ENERGY" and pc["tax_included"] is True and pc["taxes"]==[{"name":"VAT","percentage":"19"}],"fee_tax_scope")
    require(type(pc["price"]) in (int,float) and math.isfinite(pc["price"]) and pc["price"]>=0,"price_amount")
    require(attribution["uid"]==source_id and attribution["attribution_license"] in ("cc-zero","cc-by/4.0") and attribution["attribution_url"],"source_license")
    return {"schema":"tcc/mobidata-direct-exact/v1","siteId":live["id"],"operator":live["operator"],"evseId":target,
            **profiles[target],"currency":"EUR","pricePerKwh":pc["price"],"taxIncluded":True,"completePureEnergy":True,
            "audience":"AD_HOC_PAYMENT","associationId":association["id"],"tariffId":tariff["id"],"sourceEvseUid":uid,
            "sourceId":source_id,"licenseUrl":attribution["attribution_url"],"attribution":attribution["attribution_contributor"] or attribution["name"],
            "sourceUpdatedAt":tariff["last_updated"],"observedBefore":retrieved_at,"retrievedAt":None,"registerSha":csv_sha}

def inspect(evidence, national_zip, public_manifest, all_gzip, tile_gzip):
    p=evidence["pinned"]
    rec,sites,count=read_register(national_zip,p["nationalArchiveSha"],p["registerSha"],p["registerRun"])
    live,occurrences=read_public(public_manifest,p["manifestSha"],all_gzip,tile_gzip,p["tile"],p["siteId"])
    source=evidence["location"]; evses=[e for pool in source["charging_pool"] for e in pool["evses"]]
    profiles=exact_profiles(sites.get(p["equipment"]),source,evses,live,count,occurrences,p["registerSha"],rec)
    offers=[]
    for e in evses:
        if e["connectors"][0].get("tariff_ids") is None:continue
        offers.append(price_candidate(e,live,profiles,source["source"],evidence["tariff"],evidence["association"],evidence["attribution"],evidence["observationWindow"]["to"],p["registerSha"]))
    require(len(offers)==1,"pilot_expected_single_positive") # isolated pilot, not global validation
    require(not live.get("pricing",{}).get("directCpo"),"incumbent_direct_offer_present")
    # Read-only fixture does not establish a trusted complete provider page archive.
    # This function NEVER generates a publication-ready receipt or mutates a snapshot.
    return {"schema":"tcc/mobidata-readonly-pilot/v1","publication":False,"publicationEligible":False,
            "proofStatus":"observed_public_fields_not_complete_source_archive","parentRevision":p["revision"],
            "inputEvidenceSha":sha(json.dumps(evidence,sort_keys=True,separators=(",",":")).encode()),
            "nativeConnectorProfiles":profiles,"reviewOnlyMobidataDirectOffers":offers,
            "held":["complete_retained_source_association_and_tariff_scope","trusted_collection_receipt","independent_admission_and_browser_QA"]}

def main():
    import argparse
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("evidence","national_zip","public_manifest","national_all","national_tile"):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    evidence=json.loads(a.evidence.read_bytes())
    print(json.dumps(inspect(evidence,a.national_zip.read_bytes(),a.public_manifest.read_bytes(),
                             a.national_all.read_bytes(),a.national_tile.read_bytes()),ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
