// Every published French operator offer, evaluated by the exact deployed engine.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(__dirname,'../runtime-overrides/assets/v9');
assert.ok(path.isAbsolute(folder));
const adapter=require(path.join(folder,'adapters/direct-offers.js')),dataEngine=require(path.join(folder,'data-engine.js')),engine=require(path.join(folder,'pricing-engine.js'));
const {latest,loadmotion,previousLoadmotion}=JSON.parse(fs.readFileSync(0,'utf8'));
const close=(a,b,m)=>assert.ok(Math.abs(a-b)<1e-4,`${m}: ${a} != ${b}`);
const normalize=doc=>adapter.normalizePayload(doc).offerRules;
const station=evse=>({id:'x',countryCode:'FR',physicalOperator:'X',networkBrand:'X',evses:[{id:evse,connectors:[{kind:'AC',powerKw:22}]}]});
const at=hour=>new Date(Date.UTC(2027,0,12,hour-1)).toISOString(); // winter: Paris is UTC+1
const ceiling=engine.applyMinimumTotal({maximumTotalEur:1},2,{}).totalEur===1;
const idleCeiling=engine.evaluatePostChargeFee?.({eurPerMinute:1,maximumEur:2},{postChargeMinutes:9}).totalEur===2;
// Day price, then a flat night with some kWh inside (Système U): each part computed apart from the engine.
function flatNight(raw,rule){
  const [day,...night]=raw.pricing.rules,p=raw.pricing.postChargeFee,low=night[0],high=night.at(-1),flat=low.minimumSessionEur,most=raw.pricing.maximumTotalEur||Infinity;
  assert.ok(day.start==='08:00'&&day.end==='20:00'&&!day.minimumSessionEur&&night.length<=2&&night.every(r=>r.start==='20:00'&&r.end==='08:00'&&r.minimumSessionEur===flat),raw.id+' night shape');
  assert.ok(!p||p.exemptLocalWindows.length===1&&p.exemptLocalWindows[0].start==='20:00'&&p.exemptLocalWindows[0].end==='08:00'&&p.eurPerMinute>0,raw.id+' night fee');
  const total=(hour,kwh,charging,parked)=>{const r=engine.evaluateOffer(rule,{startAt:at(hour),energyKwh:kwh,chargingMinutes:charging,durationMinutes:charging+parked,postChargeMinutes:parked,postChargeStartAt:new Date(Date.parse(at(hour))+charging*60000).toISOString()});return r.complete?r.totalEur:null;};
  close(total(12,20,120,0),20*day.pricePerKwh,raw.id+' day');close(total(12,20,120,120),Math.min(most,20*day.pricePerKwh+120*(p?.eurPerMinute||0)),raw.id+' day parked');
  close(total(21,20,60,300),flat,raw.id+' night');close(total(2,1,30,0),flat,raw.id+' small night');
  if(high.pricePerKwh>0)close(total(21,40,120,0),flat+20*high.pricePerKwh,raw.id+' long night');else assert.equal(total(21,40,120,0),null,raw.id+' long night');
  assert.equal(total(19,20,120,0),null,raw.id+' day and night');assert.equal(total(7,20,120,0),null,raw.id+' night and day');
}
const out={sessionCeiling:ceiling,idleCeiling,offers:0,evses:{},loadmotion:{}};
const raws=[...latest.directOffers,...latest.subscriptionOffers],rules=normalize(latest);
assert.equal(rules.length,raws.length);assert.equal(new Set(rules.map(r=>r.id)).size,rules.length);
const seen={};
rules.forEach((rule,i)=>{
  const raw=raws[i],own=raw.evseIds[0],week=raw.pricing.rules.filter(r=>r.days),maximum=raw.pricing.maximumTotalEur;
  const nights=raw.pricing.rules.some(r=>r.minimumSessionEur);
  // Prices of the stay by day of the week (IKEA): every day once, the Tuesday below and a Saturday are both computed.
  assert.ok(!week.length||week.length===raw.pricing.rules.length&&week.flatMap(r=>r.days).sort().join()==='0,1,2,3,4,5,6',raw.id+' days');
  const bands=raw.pricing.rules.filter(r=>!r.days||r.days.includes(2)),stay=(b,minutes)=>(b.ocpiDurationBands||[]).filter(x=>x[0]==='TIME').reduce((sum,x)=>sum+Math.max(0,Math.min(minutes,(x[2]??Infinity)/60)-x[1]/60)*x[3],0);
  // One all-day rule, or one price per plug-in hour with the same other terms, covering the whole day.
  // The fee after the first connected hour may depend on the plug-in hour (IONITY).
  const terms=({start,end,pricePerKwh,connectedTimeFreeMinutes,connectedTimePerMinuteAfterFreeEur,connectedTimeAfterFreeMaximumEur,connectedTimeAfterFreeStepSeconds,...other})=>JSON.stringify(other),hours=t=>Number(t.slice(0,2))+Number(t.slice(3))/60;
  // Without a basis every hour of the charge pays its own price (DRIVECO at night): no fee of the stay may go with it.
  const hourly=bands.length>1&&!raw.pricing.priceSelectionBasis;
  if(hourly&&!nights)assert.ok(bands.every(b=>b.scope==='timeWindow'&&!b.connectedTimePerMinuteAfterFreeEur&&!b.afterMinutesRate&&!b.sessionFeeEur),raw.id);
  assert.ok(own&&raw.verifiedScope==='exact_evse'&&(nights||bands.length===1||(hourly||raw.pricing.priceSelectionBasis==='session_start_local_time')&&bands[0].start==='00:00'&&
    bands.at(-1).end==='24:00'&&bands.every((b,n)=>terms(b)===terms(bands[0])&&(!n||b.start===bands[n-1].end))),raw.id);
  const bandAt=hour=>bands.find(b=>hours(b.start)<=hour&&hour<hours(b.end)),band=bandAt(12);
  assert.ok(dataEngine.ruleMatchesStation(rule,station(own))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope '+raw.id);
  const channel=rule.subscriptionId||'direct';seen[channel]=seen[channel]||new Set();
  for(const e of raw.evseIds){assert.ok(!seen[channel].has(e),'one price per EVSE and plan '+e);seen[channel].add(e);}
  if(nights){flatNight(raw,rule);out.offers++;return;}
  const quote=(hour,charging,total)=>{const r=engine.evaluateOffer(rule,{startAt:at(hour),energyKwh:20,chargingMinutes:charging,durationMinutes:total,
    postChargeMinutes:total-charging,postChargeStartAt:new Date(Date.parse(at(hour))+charging*60000).toISOString()});
    assert.equal(r.complete,true,`${raw.id}: ${r.reason}`);return r.totalEur;};
  const baseAt=hour=>20*(bandAt(hour).pricePerKwh||0)+(band.sessionFeeEur||0)+(band.connectionFee||0),base=baseAt(12);
  close(quote(12,0,0),base,raw.id);
  // Two hours of charging then two hours parked at noon, computed apart from the engine.
  const p=raw.pricing.postChargeFee,window=raw.pricing.verifiedTimeBands?.[1][0];let expected=base;
  const inside=(start,end,a,b)=>Math.max(0,Math.min(end,b)-Math.max(start,a));
  expected+=stay(band,240);
  if(band.connectedTimeBlockEur)expected+=band.connectedTimeBlockEur;
  expected+=240*(band.pricePerMinute||0)+120*(band.chargingTimePerMinuteEur||0);
  if(band.connectedTimePerMinuteAfterFreeEur)expected+=Math.max(0,240-band.connectedTimeFreeMinutes)*band.connectedTimePerMinuteAfterFreeEur;
  if(window)expected+=Math.max(0,inside(720,960,window[0],window[1])-Math.max(0,window[2]/60-Math.max(0,window[0]-720)))*window[3]/60;
  else if(band.afterMinutesRate)expected+=(band.afterMinutesComponent==='TIME'?Math.max(0,120-band.afterMinutesThreshold):Math.max(0,240-Math.max(120,band.afterMinutesThreshold)))*band.afterMinutesRate;
  if(p){const from=720+120+p.graceMinutes,minute=t=>Number(t.slice(0,2))*60+Number(t.slice(3));let paid=Math.max(0,960-from);
    for(const w of p.exemptLocalWindows||[]){const a=minute(w.start),b=minute(w.end);paid-=a<b?inside(from,960,a,b):inside(from,960,a,1440)+inside(from,960,0,b);}
    const parked=p.blockEur?Math.ceil(paid/p.blockMinutes-1e-9)*p.blockEur:paid*p.eurPerMinute;
    expected+=p.maximumEur&&idleCeiling?Math.min(p.maximumEur,parked):parked;}
  // Until the site runs the engine that knows the session ceiling, it shows the uncapped total.
  const capped=v=>maximum&&ceiling?Math.min(maximum,v):v;
  close(quote(12,120,240),capped(expected),raw.id+' parked');
  if(week.length){const rest=week.find(b=>b.days.includes(6)),noon=new Date(Date.UTC(2027,0,16,11)),r=engine.evaluateOffer(rule,{startAt:noon.toISOString(),energyKwh:20,chargingMinutes:120,durationMinutes:330,postChargeMinutes:210,postChargeStartAt:new Date(+noon+72e5).toISOString()});
    assert.equal(r.complete,true,raw.id+' Saturday');close(r.totalEur,20*rest.pricePerKwh+stay(rest,330),raw.id+' Saturday');}
  for(const b of bands)close(quote(hours(b.start),0,0),baseAt(hours(b.start)),raw.id+' at '+b.start);
  if(hourly){const cut=bandAt(21).end,total=engine.evaluateOffer(rule,{startAt:at(21),energyKwh:20,chargingMinutes:120,durationMinutes:120,postChargeMinutes:0}).totalEur,first=hours(cut)-21;
    if(first<2)close(total,10*(first*bandAt(21).pricePerKwh+(2-first)*bandAt(23).pricePerKwh),raw.id+' two prices in one charge');}
  // A charge that ends at 22:00, still plugged in at 8: the ceiling of the night, exactly.
  if(p?.nightCap)close(quote(21,60,660),baseAt(21)+Math.min(p.nightCap.eur,p.blockEur?Math.ceil((600-p.graceMinutes)/p.blockMinutes)*p.blockEur:(600-p.graceMinutes)*p.eurPerMinute),raw.id+' night');
  else assert.ok(quote(18,60,840)>=Math.min(maximum||Infinity,baseAt(18))-1e-6,raw.id+' overnight');
  if(maximum&&ceiling&&band.connectedTimePerMinuteAfterFreeEur)close(quote(18,60,840),Math.min(maximum,baseAt(18)+(840-band.connectedTimeFreeMinutes)*band.connectedTimePerMinuteAfterFreeEur),raw.id+' ceiling');
  out.offers++;
});
out.evses=Object.fromEntries(Object.entries(seen).map(([k,v])=>[k,v.size]));
// LoadMotion: a new file may never make fewer charging points calculable than the one it replaces.
const calculable=doc=>{const points=new Set();let offers=0;normalize(doc).forEach((rule,i)=>{
  if([8,12,20,2].some(h=>engine.evaluateOffer(rule,{startAt:at(h),stationTimeZone:'Europe/Paris',energyKwh:20,chargingMinutes:0,durationMinutes:0}).complete===true)){offers++;(doc.directOffers[i].evseIds||[]).forEach(e=>points.add(e));}});
  return{offers,evses:points.size};};
out.loadmotion={now:calculable(loadmotion),before:calculable(previousLoadmotion)};
assert.ok(out.loadmotion.now.evses>=0.9*out.loadmotion.before.evses&&out.loadmotion.now.offers>=0.9*out.loadmotion.before.offers,'LoadMotion calculable coverage '+JSON.stringify(out.loadmotion));
console.log(JSON.stringify(out));
