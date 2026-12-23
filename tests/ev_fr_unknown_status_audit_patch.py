from pathlib import Path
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
   const changed=x.previous && exactPrice(v.pricing)!==exactPrice(x.previousOffers[0].pricing);
   if(!x.previous||changed) console.log; // no mutation; collect only public PDC fact
   if(!x.previous||changed) (out.auditNationalStatus??=[]).push({pdc:x.point.id,sourceStatus:status,existing:!!x.previous,changed:!!changed,engineCases:after.length,rawSha256:x.source.sourceRawSha256});
 }
 if(x.previous){
   out.qualifiedKnown++;''')
p.write_text(s)
PY2
"""
s=s.replace(needle,insert+needle)
needle=' node "$checkpoint" select national-plan.json "$state" > national-selected.ndjson'
assert s.count(needle)==1
s=s.replace(needle,''' jq -ce '.qualify[]|select(.lot==61 or .lot==63 or .lot==65 or .lot==76 or .lot==79 or .lot==83)' national-plan.json > national-selected.ndjson''')
needle='  total=$(jq -er'
assert s.count(needle)==1
s=s.replace(needle,'''  echo "AUDIT ONLY lot=$JOURNAL_LOT receipt=$receipt statuses=$(jq -c '.auditNationalStatus // []' qualification.json)"
  reviewed=$((reviewed+1)); continue
  total=$(jq -er''')
p.write_text(s)
