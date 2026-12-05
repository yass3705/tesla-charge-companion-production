// Replays the archived offer subset of the exact signed preview; no provider calls.
// node tests/replay-pinned-reve-parking.cjs OLD_ENGINE PREVIEW_SUBSET
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {gunzipSync}=require('node:zlib'),{createHash}=require('node:crypto');
const hash=b=>createHash('sha256').update(b).digest('hex');
const [oldPath,root]=process.argv.slice(2);
const digest='20c7b900ec9d797299782db8a6be6d219502df8a8daf09e1f5647bd048afa21c';
const raw=fs.readFileSync(path.join(root,'manifest.json'));
const {snapshotId,...body}=JSON.parse(raw);
assert.equal(snapshotId,digest);
function sorted(o){
  if(Array.isArray(o))return o.map(sorted);
  if(o&&typeof o==='object')return Object.fromEntries(Object.keys(o).sort().map(k=>[k,sorted(o[k])]));
  return o;
}
assert.equal(hash(JSON.stringify(sorted(body))+'\n'),digest);
const rows=body.files.filter(r=>r.path.startsWith('runtime/data/v9/spain-reve-offers/')&&r.path.endsWith('.gz'));
assert.equal(rows.length,83);
const seen=new Set(), affected=new Set(),providers={};
const oldHash=hash(fs.readFileSync(oldPath));
assert.equal(oldHash,'15d775f673b994bd30c8371d77ebee25da5e3c5d852037968757a5d22acac749');
const before=require(path.resolve(oldPath)),enginePath=path.resolve(__dirname,'../runtime-overrides/assets/v9/pricing-engine.js'),after=require(enginePath);
const scenarios=[
 ['historic','2026-10-15T12:00:00Z',45,15],
 ['charge-only','2026-10-15T12:00:00Z',60,0],
 ['park-after-short-charge','2026-10-15T12:00:00Z',20,20],
 ['before-60','2026-10-15T12:00:00Z',45,15-1/60],
 ['after-60','2026-10-15T12:00:00Z',45,15+1/60],
 ['powy-day-start','2026-10-15T07:00:00+02:00',45,15],
 ['powy-night','2026-10-15T23:01:00+02:00',45,15],
 ['midnight','2026-10-15T23:50:00+02:00',45,15],
 ['dst-fold','2026-10-25T02:30:00+02:00',45,15],
];
const zip=rows.flatMap(r=>{
 const b=fs.readFileSync(path.join(root,r.path));
 assert.equal(b.length,r.bytes,r.path);assert.equal(hash(b),r.sha256,r.path);
 return JSON.parse(gunzipSync(b)).directOffers;
});
const compact=x=>JSON.stringify([x.complete,x.totalEur??null,x.reason??null,x.components??null]);
assert.equal(zip.length,44281);
const scenariosResult={};
for(const [name,startAt,c,d] of scenarios){
 const sess={startAt,energyKwh:20,durationMinutes:c+d,chargingMinutes:c,postChargeMinutes:d,timeZone:'Europe/Madrid'};
 const tally={evaluations:0,unchanged:0,held:0,paidWithoutParkingBefore:0};
 for(const o of zip) {
   tally.evaluations++;
   const a=before.evaluateOffer(o,sess),b=after.evaluateOffer(o,sess);
   if(compact(a)===compact(b)){tally.unchanged++;continue;}
   assert.equal(a.complete,true,o.id);
   assert.equal(b.complete,false,o.id);
   assert.equal(b.reason,'reve_parking_phase_unverified',o.id);
   assert.equal(b.totalEur,undefined,o.id);
   const p=a.components?.componentGroups?.find(x=>x.kind==='PARKING_TIME'&&x.matched&&x.rule?.connectedTimePerMinuteEur>0);
   assert.ok(p,o.id);
   tally.held++;affected.add(o.id);providers[o.provider??o.providerId??'?']??=new Set();providers[o.provider??o.providerId??'?'].add(o.id);
   if(d===0&&p.costEur>0)tally.paidWithoutParkingBefore++;
 }
 scenariosResult[name]=tally;
}
assert.ok(scenariosResult['charge-only'].paidWithoutParkingBefore>=8);
const diagnostics=require('../docs/v9-rebuild/evidence/g6-reve-grouped-replay-20261205.json').results;
for(const [provider,rs] of Object.entries(diagnostics))for(const r of rs)for (const id of r.offers) {
 const o=zip.find(x=>x.id===id);
 assert.ok(o,id); assert.equal(o.evseIds.length,1);assert.equal(o.evseIds[0],r.evse);
 const sess={startAt:'2026-10-15T12:00:00Z',energyKwh:20,durationMinutes:60,chargingMinutes:60,postChargeMinutes:0,timeZone:'Europe/Madrid'};
 const result=after.evaluateOffer(o,sess);
 assert.equal(result.reason,provider==='Powy'?'ambiguous_reve_tariff_window_precedence':'reve_parking_phase_unverified',id);
 assert.equal(result.totalEur,undefined,id);seen.add(id);
}
assert.equal(seen.size,10);
const result={snapshotId,baseline:oldHash,candidate:hash(fs.readFileSync(enginePath)),shards:rows.length,offers:zip.length,
 distinctOffersHeld:affected.size,affectedByProvider:Object.fromEntries(Object.entries(providers).map(([k,v])=>[k,v.size]).sort()),
 scenarios:scenariosResult,historicalCases:seen.size,newTotals:0,changedTotals:0};
console.log(JSON.stringify(result,null,2));
