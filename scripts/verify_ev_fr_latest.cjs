// Electroverse France prices evaluated by the exact deployed engine.
//   tariffs: indexes of the tariffs it can fully calculate, day and night, short and long
//   offers:  every linked offer is normalised, tied to its own charging points and calculable
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(__dirname,'../runtime-overrides/assets/v9');
assert.ok(path.isAbsolute(folder));
const adapter=require(path.join(folder,'adapters/direct-offers.js')),dataEngine=require(path.join(folder,'data-engine.js')),engine=require(path.join(folder,'pricing-engine.js'));
const mode=process.argv[2],input=JSON.parse(fs.readFileSync(0,'utf8'));
const session=(startAt,energyKwh,charging,parked=0)=>({startAt,energyKwh,durationMinutes:charging+parked,chargingMinutes:charging,parkingMinutes:parked,
  postChargeMinutes:parked,postChargeStartAt:new Date(Date.parse(startAt)+charging*60000).toISOString(),timeZone:'Europe/Paris',stationTimeZone:'Europe/Paris'});
const cases=[session('2026-12-21T10:00:00Z',20,35),session('2026-12-21T22:45:00Z',20,35),session('2026-12-22T01:00:00Z',5,15),session('2026-12-26T14:00:00Z',30,120),
  session('2026-12-26T20:05:00Z',30,125,18),session('2026-12-27T23:10:00Z',20,45,33),session('2026-12-22T06:55:00Z',15,22,10),session('2026-12-22T11:00:00Z',30,241,17)];
const paid=r=>r?.complete===true&&Number.isFinite(r.totalEur)&&r.totalEur>0;
const calculable=offer=>cases.every(s=>paid(engine.evaluateOffer(offer,s)));
// With the power of the point: tariffs with one price per power, and stays read again as a whole, as the application does.
const atPower=(offer,powerKw)=>cases.every(c=>{const s={...c,powerKw,connectorPowerKw:powerKw},r=engine.evaluateOffer(offer,s);
  return paid(r.complete?r:require(path.join(folder,'session-engine.js')).evaluateAcrossWindows(offer,s,r));});
if(mode==='tariffs'){
  assert.equal(engine.evaluateOffer({id:'control',pricing:{}},cases[0]).complete,false);
  const usable=[];input.tariffs.forEach((pricing,i)=>{const offer={id:'t'+i,provider:'Electroverse',currency:'EUR',pricing};if(input.powers?atPower(offer,input.powers[i]):calculable(offer))usable.push(i);});
  console.log(JSON.stringify({usable}));
}else if(mode==='offers'){
  const rules=adapter.normalizePayload(input.document).offerRules,raws=input.document.emspOffers,seen=new Set();
  assert.ok(rules.length===raws.length&&new Set(rules.map(r=>r.id)).size===rules.length);
  const station=evse=>({id:'x',countryCode:'FR',physicalOperator:'X',networkBrand:'X',evses:[{id:evse,connectors:[{kind:'AC',powerKw:22}]}]});
  rules.forEach((rule,i)=>{
    const raw=raws[i];
    assert.ok(rule.kind==='emsp'&&rule.provider==='Electroverse'&&!rule.subscriptionId&&raw.verifiedScope==='exact_evse'&&raw.evseIds.length,raw.id);
    for(const e of raw.evseIds){assert.ok(!seen.has(e),'one linked price per EVSE '+e);seen.add(e);}
    assert.ok(dataEngine.ruleMatchesStation(rule,station(raw.evseIds[0]))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope '+raw.id);
    assert.ok(calculable(rule),'incomplete price '+raw.id);
  });
  console.log(JSON.stringify({offers:rules.length,evses:seen.size}));
}else throw Error('unknown mode');
