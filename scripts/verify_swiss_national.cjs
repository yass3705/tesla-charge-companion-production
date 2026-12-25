// Every distinct Swiss register price, evaluated by the exact deployed engine and compared with a plain
// minute-by-minute reading of the operator's own OCPI tariff.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(__dirname,'../runtime-overrides/assets/v9');
assert.ok(path.isAbsolute(folder));
const adapter=require(path.join(folder,'adapters/direct-offers.js')),dataEngine=require(path.join(folder,'data-engine.js')),engine=require(path.join(folder,'pricing-engine.js'));
const samples=JSON.parse(fs.readFileSync(0,'utf8'));
const minutes=t=>Number(t.slice(0,2))*60+Number(t.slice(3,5)),KWH=20;
function applies(r,second,clock,today){
  r=r||{};const from=minutes(r.start_time||'00:00'),to=minutes(r.end_time||'23:59');
  if(r.start_date&&today<r.start_date||r.end_date&&today>=r.end_date)return false;
  if(second<(r.min_duration||0)||r.max_duration!=null&&r.max_duration<86400&&second>=r.max_duration)return false;
  return to>=1439&&from===0||(from<to?clock>=from&&clock<to:clock>=from||clock<to);
}
function reading({tariff,factor,connected,today},charging,total,hour){
  const price=(type,second,clock)=>{for(const e of tariff.elements){const c=e.price_components.find(x=>x.type===type);if(c&&applies(e.restrictions,second,clock,today))return c.price*factor;}return 0;};
  let sum=KWH*price('ENERGY',0,hour*60)+price('FLAT',0,hour*60);
  for(let m=0;m<total;m++){const clock=(hour*60+m)%1440,phase=m<charging||connected&&!tariff.elements.some(e=>e.price_components.some(c=>c.type==='PARKING_TIME'&&c.price>0));
    sum+=price(phase?'TIME':'PARKING_TIME',m*60,clock)/60;}
  return sum;
}
let checked=0;
for(const s of samples){
  const {offer}=s,rules=adapter.normalizePayload({schemaVersion:1,country:'CH',directOffers:[offer],subscriptionOffers:[],emspOffers:[]}).offerRules;
  assert.equal(rules.length,1);const [rule]=rules;assert.equal(rule.currency,'CHF');
  const station=evse=>({id:'x',countryCode:'CH',physicalOperator:'X',networkBrand:'X',evses:[{id:evse,connectors:[{kind:s.kind,powerKw:s.kw}]}]});
  assert.ok(dataEngine.ruleMatchesStation(rule,station(offer.evseIds[0]))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope '+offer.id);
  for(const [charging,total,hour] of [[30,30,13],[60,60,2],[60,300,12],[400,420,20],[45,600,21],[300,300,9]]){
    // Tuesday 12 January 2027, winter: Zurich is UTC+1.
    const start=new Date(Date.UTC(2027,0,12,hour-1)),r=engine.evaluateOffer(rule,{startAt:start.toISOString(),stationTimeZone:'Europe/Zurich',energyKwh:KWH,chargingMinutes:charging,durationMinutes:total,
      postChargeMinutes:total-charging,postChargeStartAt:new Date(+start+charging*60000).toISOString()});
    assert.equal(r.complete,true,`${offer.id}: ${r.reason}`);assert.equal(r.currency,'CHF');
    const expected=reading(s,charging,total,hour);
    // Prices are shown to the centime: half a centime per kWh and per tenth of a minute at most.
    assert.ok(Math.abs(r.totalEur-expected)<=.115+total*.0006,`${offer.id} ${charging}/${total} at ${hour}h: ${r.totalEur} != ${expected.toFixed(2)}`);
  }
  checked++;
}
assert.ok(checked>0);
console.log(JSON.stringify({prices:checked}));
