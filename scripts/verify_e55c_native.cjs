const fs=require('node:fs'),assert=require('node:assert/strict');
const adapter=require('../runtime-overrides/assets/v9/adapters/e55c-exact.js');
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const os=require('node:os'),path=require('node:path'),cp=require('node:child_process');
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'e55c-local-pricing-'));
const compiled=path.join(temp,'pricing-engine.cjs');
fs.copyFileSync(path.resolve(__dirname,'../runtime-overrides/assets/v9/pricing-engine.js'),compiled);
cp.execFileSync('python3',[path.resolve(__dirname,'patch_e55c_pricing.py'),compiled],{stdio:'ignore'});
const priceEngine=require(compiled);fs.rmSync(temp,{recursive:true,force:true});
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const x=JSON.parse(fs.readFileSync(0,'utf8'));
const compact=v=>String(v).toUpperCase().replace(/[^A-Z0-9]/g,'');
const offers=Object.fromEntries(adapter.normalizePayload(x.doc).offerRules.map(o=>[compact(o.evseIds[0]),o]));
if(x.mode==='normalize')console.log(JSON.stringify(offers));
else{
 for(const key of x.keys){
  const fragment=national.normalizeRow(x.nationalRows[key],{countryCode:'FR',sourceId:'france-national'});
  const st={...fragment,id:fragment.canonicalId};
  assert.ok(engine.ruleMatchesStation(offers[key],st),'actual exact E55C national scope mismatch '+key);
  assert.equal(engine.ruleMatchesStation(offers[key],{...st,physicalOperator:{name:'unrelated'},networkBrand:'Unrelated'}),false);
 }
 const signatures=new Map();for(const key of x.keys){const o=offers[key];signatures.set(JSON.stringify(o.pricing),o);}
 for(const o of signatures.values()){
  const p=o.pricing,w=p.localRateWindows.find(w=>w.start==='07:00'),q=p.localRateWindows.find(w=>w.start==='23:00');
  for(const [at,win] of [['2026-12-22T09:00:00Z',w],['2026-12-22T23:00:00Z',q]]){
   const r=priceEngine.evaluateOffer(o,{startAt:at,durationMinutes:30,chargingMinutes:30,energyKwh:20,postChargeMinutes:10});
   const expected=p.sessionFeeEur+(p.energyEurPerKwh!=null?20*p.energyEurPerKwh:30*win.chargingTimeEurPerMinute)+10*win.parkingTimeEurPerMinute;
   assert.ok(r.complete&&Math.abs(r.totalEur-expected)<1e-6,'E55C complete session clock basis');
  }
 }
 console.log(JSON.stringify({scopedExact:x.keys.length,fullSessionProfileFamilies:signatures.size}));
}
