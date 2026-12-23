from pathlib import Path
base=Path('scripts/ev_fr_automatic_stage.sh')
b=base.read_text(); marker='/runtime/data/v9/france-static/all.json.gz /snapshot-inputs/FR/platforms/electroverse/'
assert b.count(marker)==1
base.write_text(b.replace(marker,'/runtime/data/v9/france-static/all.json.gz /runtime/data/v9/france-irve-dynamic-status.json.gz /snapshot-inputs/FR/platforms/electroverse/'))
p=Path('scripts/ev_fr_national_auto_stage.sh')
s=p.read_text()
needle='cat > national-driver.mjs <<\'JS\''
assert s.count(needle)==1
# Only instrument an exact temporary copy of the reviewed issuer script.
insert="""python3 - <<'PY2'
from pathlib import Path
p=Path('ev_fr_incremental_rehearsal_v2.mjs')
s=p.read_text()
needle=' if(x.previous){\\n   out.qualifiedKnown++;'
assert s.count(needle)==1
s=s.replace(needle, ''' if(status==='UNKNOWN' || !['AVAILABLE','CHARGING'].includes(status)){
   const changed=x.previous && exactPrice(v.pricing)!==exactPrice(x.previousOffers[0].pricing);\n   const dyn=pinned('runtime/data/v9/france-irve-dynamic-status.json.gz');\n   const irve=JSON.parse(pinned('snapshot-inputs/FR/irve-renewal.json')); assert.equal(sha(dyn),irve.dynamicSha256);\n   const statusIndex=JSON.parse(gunzipSync(dyn)); const active=statusIndex.enServicePdcIds.filter(z=>n(z)===n(x.point.id)).length;\n   const exclusions=statusIndex.records.filter(z=>n(z.id_pdc_itinerance)===n(x.point.id)).map(z=>z.etat_pdc);
   // no mutation; collect only public PDC fact
   if(!x.previous||changed) (out.auditNationalStatus??=[]).push({pdc:x.point.id,sourceStatus:status,existing:!!x.previous,changed:!!changed,engineCases:after.length,rawSha256:x.source.sourceRawSha256,nationalActiveMembership:active,nationalExcludedStates:exclusions,nationalDynamicSha256:irve.dynamicSha256});
 }
 if(x.previous){
   out.qualifiedKnown++;''')
p.write_text(s)
PY2
"""
s=s.replace(needle,insert+needle)
needle=' node "$checkpoint" select national-plan.json "$state" > national-selected.ndjson'
assert s.count(needle)==1
s=s.replace(needle,''' jq -ce '.qualify[]|select(.lot==85 or .lot==87)' national-plan.json > national-selected.ndjson''')
needle='  total=$(jq -er'
assert s.count(needle)==1
s=s.replace(needle,'''  echo "AUDIT ONLY lot=$JOURNAL_LOT receipt=$receipt statuses=$(jq -c '.auditNationalStatus // []' qualification.json)"
  reviewed=$((reviewed+1)); continue
  total=$(jq -er''')
p.write_text(s)
