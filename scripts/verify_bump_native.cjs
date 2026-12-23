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
const old=byEvse(x.before),fresh=byEvse(x.fresh);
const out=x.merged?byEvse(x.merged):null;
if(out){const exp=new Map([...old,...fresh]);for(const k of x.withheldOld||[])exp.delete(k);assert.equal(out.size,exp.size);for(const [k,v] of exp)assert.deepEqual(out.get(k).pricing,v.pricing);}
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
const make=(e,c,p)=>({energyKwh:e,chargingMinutes:c,durationMinutes:c+p,postChargeMinutes:p,startAt:'2026-12-09T10:00:00Z',timeZone:'Europe/Paris'});
const scenarios=[];for(const e of [0,.5,.51,5,20,40])for(const c of [0,15,30,61,121,241,481])for(const p of [0,10,31,61,181])scenarios.push(make(e,c,p));
function casesFor(src){const out=[...scenarios];for(const r of src.rules||[]){
 if(r.kind==='charging_duration_surcharge')for(const v of [r.afterMinutes,r.afterMinutes+.01,r.afterMinutes+30])if(v>=0&&v<=10080)out.push(make(20,v,0));
 if(r.kind==='post_charge_occupancy')for(const v of [r.graceMinutes,r.graceMinutes+.01,r.graceMinutes+30])if(v>=0&&v<=10080)out.push(make(20,30,v));
 for(const c of r.conditions||[])for(const v of [c.value,c.value+.01,c.value+30])if(v>=0&&v<=10080)out.push(c.kind==='energy_above_kwh'?make(v,30,0):make(20,v,0));
}return out;}
const feeResults=new Map(),classified=[],held=[],withheldOld=[],reasons={},samples=[],economics=new Map();let changed=0,equivalent=0,uncomparable=0;
function feeCheck(rule,src){
 let reason=null;
 for(const s of casesFor(src)){
  const actual=prices.evaluateOffer(rule,s),expected=oracle(src,s);
  if(!actual.complete){reason=actual.reason||'unverified_current_fee';break}
  if(Math.abs(actual.totalEur-expected)>1e-5){reason='current_fee_oracle_mismatch';break}
 }
 return reason;
}
function oldEconomic(rule,src,other){
 const id=JSON.stringify([rule.pricing,src.rules,src.components,other?.pricing]);
 if(economics.has(id))return economics.get(id);
 let result='equivalent';
 for(const s of casesFor(src)){
  const a=prices.evaluateOffer(rule,s),expected=oracle(src,s);
  if(!a.complete){result='uncomparable';break}
  if(Math.abs(a.totalEur-expected)>1e-5)result='different';
 }
 economics.set(id,result);return result;
}
for(const [k,row] of Object.entries(x.nationalRows||{})){
 const rule=fresh.get(k),f=national.normalizeRow(row,{countryCode:'FR',sourceId:'france-national'}),st={...f,id:f.canonicalId};
 assert.ok(engine.ruleMatchesStation(rule,st),'actual exact Bump runtime binding '+k);
 assert.equal(engine.ruleMatchesStation(rule,{...st,physicalOperator:{name:'unrelated'},networkBrand:'Unrelated'}),false);
 const src=x.sourcePoints[k];
 const signature=JSON.stringify([rule.pricing,src.rules,src.components]);
 if(!feeResults.has(signature))feeResults.set(signature,feeCheck(rule,src));
 const reason=feeResults.get(signature);
 if(reason){
  reasons[reason]=(reasons[reason]||0)+1;held.push(k);
  if(samples.length<4)samples.push({key:k,reason,pricing:rule.pricing});
  if(old.has(k)&&oldEconomic(old.get(k),src,rule)!=='equivalent')withheldOld.push(k);
 }else{
  classified.push(k);
  if(old.has(k)){
   const v=oldEconomic(old.get(k),src,rule);
   if(v==='different')changed++; else if(v==='equivalent')equivalent++;else uncomparable++;
  }
 }
}
if(x.mode==='qualify'){
 console.log(JSON.stringify({acceptedKeys:classified,heldKeys:held,withheldOld,reasons,samples,sourceTariffFamilies:feeResults.size,baseScenariosPerFamily:scenarios.length,exactThresholdScenarios:true,economicallyChanged:changed,economicallyEquivalent:equivalent,oldUncomparable:uncomparable}));
}else{
 assert.equal(held.length,0,'fee-incomplete scope cannot publish');
 console.log(JSON.stringify({actualRuntimeNationalMatches:classified.length,sourceTariffFamilies:feeResults.size,baseScenariosPerFamily:scenarios.length,exactThresholdScenarios:true,economicallyChanged:changed,economicallyEquivalent:equivalent,oldUncomparable:uncomparable,retainedPrevious:old.size,mergedExact:out.size,foreignRules:0}));
}
