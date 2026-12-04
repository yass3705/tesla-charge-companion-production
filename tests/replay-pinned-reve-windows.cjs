// Usage: node tests/replay-pinned-reve-windows.cjs /path/to/old-engine.cjs /path/to/madrid-shard.gz
const {readFileSync}=require('node:fs'),{gunzipSync}=require('node:zlib');
const {createHash}=require('node:crypto'),{resolve}=require('node:path');
const expectedEngine='e9546f35f6545b9d307690f561c7bb658f6f4a5aa75e61a9fcd19483177275a8';
const expectedShard='fc4a261dec4ebf23ef95f790909e3b1d9c5da72042640477cfd68acdc38bf175';
const [baseline,shard]=process.argv.slice(2);
if(!baseline||!shard)throw Error('Need the exact comparator and Madrid shard');
const readPinned=(file,signature)=>{
 const bytes=readFileSync(file);
 if(createHash('sha256').update(bytes).digest('hex')!==signature)throw Error('Input SHA256 mismatch');
 return bytes;
};
readPinned(baseline,expectedEngine);
const old=require(resolve(baseline)), newer=require('../runtime-overrides/assets/v9/pricing-engine.js');
const all=JSON.parse(gunzipSync(readPinned(shard,expectedShard))).directOffers;
const groups=['05:00','06:30','07:00','12:00','22:45','23:00','23:01'];
const hasClock=o=>o.pricing?.componentGroups?.some(g=>g.rules.some(r=>r.startTime!=null||r.endTime!=null));
const reasons={},changes={}; const dates=['2026-10-15','2026-10-25'];
let untouched=0,pricingChanges=0;
for(const date of dates)for(const t of groups){
 const key=date+'T'+t; const buckets={checked:0,changed:0,unchanged:0,holds:0,pricedDelta:0,newTotal:0};
 for(const o of all){
  const suffix=date==='2026-10-25'&&t>='03:00'?'+01:00':'+02:00';
  const event={energyKwh:20,durationMinutes:60,chargingMinutes:45,postChargeMinutes:15,timeZone:'Europe/Madrid',
   startAt:key+':00'+suffix};
  const a=old.evaluateOffer(o,event), b=newer.evaluateOffer(o,event);
  const x=[a.complete,a.totalEur??null,a.reason??null], y=[b.complete,b.totalEur??null,b.reason??null];
  if(JSON.stringify(x)!==JSON.stringify(y)){
   if(!hasClock(o)) throw Error('unrelated offer regression '+o.id);
   buckets.changed++;
   if(!b.complete){buckets.holds++;reasons[b.reason]=(reasons[b.reason]||0)+1}
   else if(!a.complete)buckets.newTotal++;
   else if(a.totalEur!==b.totalEur){buckets.pricedDelta++;pricingChanges++}
  }else {buckets.unchanged++;if(!hasClock(o))untouched++}
  buckets.checked++;
 }
 changes[key]=buckets;
}
if(pricingChanges||Object.values(changes).some(v=>v.newTotal||v.pricedDelta))throw Error('Unreviewed price admitted');
console.log(JSON.stringify({offers:all.length,timed:all.filter(hasClock).length,changes,reasons,untouched,pricingChanges},null,2));
