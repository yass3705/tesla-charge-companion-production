const assert=require('node:assert/strict');
const read=p=>require('node:child_process').execFileSync('git',['show','c08dc4666e82df99f9617259cffb79525e13e153:'+p],{maxBuffer:50e6});
const rows=JSON.parse(require('node:zlib').gunzipSync(read('runtime/data/v9/france-static/all.json.gz')));
const offers=JSON.parse(read('snapshot-inputs/FR/direct/electra_exact_direct_offers.json')).offers;
const {electraPlusOffers}=require(process.cwd()+'/v9-production-shell/bridge.js');
const pricing=require(process.cwd()+'/runtime-overrides/assets/v9/pricing-engine.js');
let pairs=0;const supported=new Set(),quoted=new Set();
for(const [id,name,,,,operator] of rows){
 const base=offers.filter(o=>o.stationIds.includes(id));
 if(!base.length)continue;
 const station={countryCode:'FR',physicalOperator:{id:operator},offers:base};
 for(const [plan,discount] of [['electra-plus-essential',.1],['electra-plus-smart',.2]]){
  const [sub]=electraPlusOffers(station,[plan]);
  if(!sub)continue;
  assert.equal(base.length,1);
  supported.add(id);
  assert.equal(sub.subscriptionId,plan);
  assert.deepEqual(electraPlusOffers({...station,offers:[{...base[0],kind:'emsp'}]},[plan]),[]);
  const expected=structuredClone(base[0].pricing);
  for(const g of expected.componentGroups)for(const r of g.rules)if(r.pricePerKwh!=null)r.pricePerKwh=Math.round((r.pricePerKwh-discount)*1e6)/1e6;
  assert.deepEqual(sub.pricing,expected);
  const [a,b]=[base[0],sub].map(o=>pricing.evaluateOffer(o,{timeZone:'Europe/Paris',countryCode:'FR',startAt:'2026-12-19T12:00:00Z',startSoc:20,targetSoc:80,energyKwh:20,durationMinutes:30,chargingMinutes:30,postChargeMinutes:0}));
  if(/serris/i.test(name))console.log(id,plan,a.totalEur,b.totalEur,a.reason,b.reason);
  if(a.complete&&b.complete){assert.equal(Math.round((a.totalEur-b.totalEur)*100),discount*2000);quoted.add(id);pairs++}
 }
}
console.log('station keys',supported.size,'priced',quoted.size);
assert.equal(pairs,646);
