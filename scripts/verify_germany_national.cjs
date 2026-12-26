// Every distinct German ad hoc price, evaluated by the exact deployed engine and compared with a plain
// minute-by-minute reading of the tariff the operator publishes.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(__dirname,'../runtime-overrides/assets/v9');
assert.ok(path.isAbsolute(folder));
const adapter=require(path.join(folder,'adapters/direct-offers.js')),dataEngine=require(path.join(folder,'data-engine.js')),engine=require(path.join(folder,'pricing-engine.js'));
const samples=JSON.parse(fs.readFileSync(0,'utf8')),KWH=20;
function reading({tariff,factor},total,late,hour){
  const parts=tariff.elements.flatMap(e=>e.price_components.map(c=>({type:c.type,price:c.price*factor,cap:c.price_cap*factor||Infinity,from:e.restrictions?.min_duration||0,to:e.restrictions?.max_duration??Infinity,open:e.restrictions?.start_time,shut:e.restrictions?.end_time})));
  const first=type=>parts.find(p=>p.type===type)?.price||0,times=parts.filter(p=>p.type==='TIME');
  let sum=KWH*first('ENERGY')+first('FLAT');
  if(tariff.start_hours){const chosen=tariff.start_hours.filter(h=>within({open:h.start,shut:h.end},hour*60));assert.equal(chosen.length,1);return sum+total*chosen[0].eurPerMinute;}
  const paid=new Map();
  // Every connected minute counts, those of one night under the published ceiling.
  if(tariff.night_cap){const cap=tariff.night_cap,edge=t=>Number(t.slice(0,2))*60+Number(t.slice(3)),nights=new Map(),[time]=times;assert.equal(times.length,1);
    for(let m=0;m<total;m++){const at=hour*60+m,clock=at%1440;if(clock>=edge(cap.from)||clock<edge(cap.to)){const n=Math.floor((at-edge(cap.from))/1440);nights.set(n,(nights.get(n)||0)+time.price/60);}else sum+=time.price/60;}
    for(const cost of nights.values())sum+=Math.min(cap.eur,cost);
    return sum;}
  if(late)for(let m=0;m<total;m++){const now=times.filter(p=>p.from<=m*60&&m*60<p.to&&within(p,(hour*60+m)%1440)).sort((a,b)=>b.from-a.from)[0];if(now)paid.set(now,Math.min(now.cap,(paid.get(now)||0)+now.price/60));}
  for(const fee of paid.values())sum+=fee;
  return sum;
}
const minuteOf=t=>Number(t.slice(0,2))*60+Number(t.slice(3,5));
function within(p,clock){if(!p.open&&!p.shut)return true;const a=minuteOf(p.open||'00:00'),b=minuteOf(p.shut||'24:00')||1440;return a<b?clock>=a&&clock<b:clock>=a||clock<b;}
let checked=0;
for(const s of samples){
  const {offer}=s,rules=adapter.normalizePayload({schemaVersion:1,country:'DE',directOffers:[offer],subscriptionOffers:[],emspOffers:[]}).offerRules;
  assert.equal(rules.length,1);const [rule]=rules;assert.equal(rule.currency,'EUR');
  const station=evse=>({id:'x',countryCode:'DE',physicalOperator:'X',networkBrand:'X',evses:[{id:evse,connectors:[{kind:s.kind,powerKw:s.kw}]}]});
  assert.ok(dataEngine.ruleMatchesStation(rule,station(offer.evseIds.at(-1)))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope '+offer.id);
  const known=offer.pricing.postChargeFeeUnknown!==true;
  for(const [charging,total,hour] of [[25,25,13],[55,55,2],[60,300,12],[400,420,20],[45,900,21],[60,2000,22],[230,230,9]]){
    // Tuesday 12 January 2027, winter: Berlin is UTC+1.
    const start=new Date(Date.UTC(2027,0,12,hour-1)),r=engine.evaluateOffer(rule,{startAt:start.toISOString(),stationTimeZone:'Europe/Berlin',energyKwh:KWH,chargingMinutes:charging,durationMinutes:total,
      postChargeMinutes:total-charging,postChargeStartAt:new Date(+start+charging*60000).toISOString()});
    assert.equal(r.complete,true,`${offer.id}: ${r.reason}`);
    const expected=reading(s,total,known,hour);
    // Consumer prices are rounded to the cent: half a cent per kWh, per session and per minute; one minute for "from minute 61".
    assert.ok(Math.abs(r.totalEur-expected)<=.12+(known?total*.0051+1:0),`${offer.id} ${offer.provider} ${charging}/${total}: ${r.totalEur} != ${expected.toFixed(2)}`);
  }
  checked++;
}
assert.ok(checked>0);
console.log(JSON.stringify({prices:checked}));
