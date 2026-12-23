const fs=require('node:fs'),assert=require('node:assert/strict');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const prices=require('../runtime-overrides/assets/v9/pricing-engine.js');
const x=JSON.parse(fs.readFileSync(0,'utf8'));
const compact=v=>String(v??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
function byEvse(doc){
 const m=new Map();
 for(const rule of adapter.normalizePayload(doc).offerRules){
  assert.equal(rule.offerKind,'direct');assert.equal(rule.currency,'EUR');
  for(const key of new Set(rule.evseIds.map(compact))){
   assert.ok(!m.has(key),'ambiguous exact runtime Bump EVSE');m.set(key,rule);
  }
 }
 return m;
}
const old=byEvse(x.before),fresh=byEvse(x.fresh),out=byEvse(x.merged),exp=new Map([...old,...fresh]);
assert.equal(out.size,exp.size);for(const [k,v] of exp)assert.deepEqual(out.get(k).pricing,v.pricing);
const round=v=>Math.round((v+Number.EPSILON)*1e6)/1e6;
function oracle(source,s){
 let total=0,min=0,c=source.components||{},rules=source.rules||[];
 if(!rules.length){
  total=(c.energyEurPerKwh||0)*s.energyKwh+(c.timeEurPerHour||0)*s.chargingMinutes/60+(c.flatFeeEur||0);
  min=c.minPriceEur||0;
 }else for(const r of rules){
  if(r.kind==='minimum_total') min=r.amountEur;
  else if(r.kind==='energy')total+=s.energyKwh*r.eurPerKwh;
  else if(r.kind==='flat_fee'){
   const ok=(r.conditions||[]).every(c=>c.kind==='energy_above_kwh'?s.energyKwh>c.value:c.kind==='session_duration_after_minutes'?s.durationMinutes>c.value:false);
   if(ok)total+=r.amountEur;
  }else if(r.kind==='charging_duration_surcharge'){total+=Math.max(0,s.chargingMinutes-r.afterMinutes)*r.eurPerMinute;}
  else if(r.kind==='post_charge_occupancy'){total+=Math.max(0,s.postChargeMinutes-r.graceMinutes)*r.eurPerMinute;}
  else throw Error('unapproved source rule');
 }
 return round(Math.max(min,total));
}
const scenarios=[];for(const e of [0,.5,.51,5,20])for(const c of [0,15,30,61,121])for(const p of [0,10,31,61])scenarios.push({energyKwh:e,chargingMinutes:c,durationMinutes:c+p,postChargeMinutes:p,startAt:'2026-12-09T10:00:00Z',timeZone:'Europe/Paris'});
const cases=new Map();let changed=0,equivalent=0,uncomparable=0;const economics=new Map();
for(const [k,row] of Object.entries(x.nationalRows||{})){
 const rule=fresh.get(k),f=national.normalizeRow(row,{countryCode:'FR',sourceId:'france-national'}),st={...f,id:f.canonicalId};
 assert.ok(engine.ruleMatchesStation(rule,st),'actual exact Bump runtime binding '+k);
 assert.equal(engine.ruleMatchesStation(rule,{...st,physicalOperator:{name:'unrelated'},networkBrand:'Unrelated'}),false);
 const src=x.sourcePoints[k];
 const signature=JSON.stringify([rule.pricing,src.rules,src.components]);
 if(!cases.has(signature))cases.set(signature,{rule,src});
 if(old.has(k)){
  const prev=old.get(k),id=JSON.stringify([prev.pricing,rule.pricing]);let v=economics.get(id);
  if(!v){v='equivalent';for(const s of scenarios){const a=prices.evaluateOffer(prev,s),b=prices.evaluateOffer(rule,s);if(!a.complete||!b.complete){v='uncomparable';break}if(Math.abs(a.totalEur-b.totalEur)>1e-5)v='different'}economics.set(id,v)}
  if(v==='different')changed++; else if(v==='equivalent')equivalent++;else uncomparable++;
 }
}
for(const {rule,src} of cases.values())for(const s of scenarios){
 const a=prices.evaluateOffer(rule,s),expected=oracle(src,s);
 assert.ok(a.complete&&Math.abs(a.totalEur-expected)<1e-5,'Bump fee oracle '+JSON.stringify({rule:rule.pricing,scenario:s,got:a,expected}).slice(0,1200));
}
console.log(JSON.stringify({actualRuntimeNationalMatches:Object.keys(x.nationalRows||{}).length,sourceTariffFamilies:cases.size,scenariosPerFamily:scenarios.length,economicallyChanged:changed,economicallyEquivalent:equivalent,oldUncomparable:uncomparable,retainedPrevious:old.size,mergedExact:out.size,foreignRules:0}));
