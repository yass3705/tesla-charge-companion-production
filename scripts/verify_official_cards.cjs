// Every distinct price written from an official card, evaluated by the exact deployed engine.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(__dirname,'../runtime-overrides/assets/v9');
assert.ok(path.isAbsolute(folder));
const adapter=require(path.join(folder,'adapters/direct-offers.js')),dataEngine=require(path.join(folder,'data-engine.js')),engine=require(path.join(folder,'pricing-engine.js'));
const {cards,samples}=JSON.parse(fs.readFileSync(0,'utf8'));
const close=(a,b,m)=>assert.ok(Math.abs(a-b)<0.011,`${m}: ${a} != ${b}`);
// Tuesday 12 January 2027, winter: Rome and Zurich are UTC+1.
const at=(hour,day=12)=>new Date(Date.UTC(2027,0,day,hour-1)).toISOString();
const KWH=20,out={};
for(const {card,part,offer} of samples){
  const country=card.endsWith('_ch')?'CH':'IT',t=cards[card].tariff,cls=offer.metadata.tariffClass;
  const lists={schemaVersion:1,country,directOffers:[],subscriptionOffers:[],emspOffers:[]};lists[part].push(offer);
  const [rule,...extra]=adapter.normalizePayload(lists).offerRules;assert.ok(rule&&!extra.length,offer.id);
  const kind=(offer.connectorKinds||['DC'])[0],kw=offer.maxPowerKw?offer.maxPowerKw-0.01:50;
  const station=evse=>({id:'x',countryCode:country,physicalOperator:(offer.operatorIds||['X'])[0],networkBrand:'X',evses:[{id:evse,connectors:[{kind,powerKw:kw}]}]});
  assert.ok(dataEngine.ruleMatchesStation(rule,station(offer.evseIds[0]))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope '+offer.id);
  const quote=(hour,charging,total,day)=>{const start=at(hour,day);const r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:country==='CH'?'Europe/Zurich':'Europe/Rome',energyKwh:KWH,
    chargingMinutes:charging,durationMinutes:total,postChargeMinutes:total-charging,postChargeStartAt:new Date(Date.parse(start)+charging*60000).toISOString()});
    assert.equal(r.complete,true,`${offer.id}: ${r.reason}`);assert.equal(r.currency,country==='CH'?'CHF':'EUR',offer.id);return r.totalEur??r.total;};
  let day,night,parked=null;
  if(card==='plenitude_it'){day=night=t[cls].pricePerKwh;
    // One hour of charging from noon, then four hours parked: three of them are paid.
    parked=KWH*day+180*t[cls].eurPerMinute;close(quote(12,60,300),parked,offer.id+' parked');
    const late=t[cls].exemptLocalWindows?0:180*t[cls].eurPerMinute; // Parked from 23:00 to 03:00.
    close(quote(22,60,300),KWH*day+late,offer.id+' parked at night');}
  else if(card==='enel_it'){const plan=t[{enel_plug_and_go_super:'super',enel_plug_and_go_explorer:'explorer'}[offer.selectionId]||'basic'];day=plan[cls].day;night=plan[cls].night;
    close(quote(19,30,30),KWH*day,offer.id+' 19:00');close(quote(20,30,30),KWH*night,offer.id+' 20:00');close(quote(6,30,30),KWH*night,offer.id+' 06:00');}
  else if(card==='duferco_it'){day=t[cls].offPeak;night=t[cls].offPeak;close(quote(9,30,30),KWH*t[cls].peak,offer.id+' 09:00');close(quote(16,30,30),KWH*t[cls].peak,offer.id+' 16:00');
    close(quote(9,30,30,17),KWH*t[cls].offPeak,offer.id+' Sunday');}
  else if(card==='freetox_it'||card==='neogy_it')day=night=t[cls];
  else if(card==='fastned_ch')day=night=t[part==='directOffers'?'direct':'gold'];
  else if(card==='lidl_ch')day=night=t[part==='directOffers'?'direct':'plus'][kind==='AC'&&kw<=22.1?'AC':'DC'];
  else if(card==='migrol_ch'||card==='evpass_ch'){const tier=t.tiers.find(x=>Number(kw.toFixed(2))<=x.maxKw);day=night=tier.pricePerKwh+(tier.sessionFee||0)/KWH;}
  else if(card==='move_ch'||card==='move_comfort_ch'){day=night=quote(12,30,30)/KWH;assert.ok(day>=t[kind].fromPricePerKwh-1e-9,'below the published "from" price '+offer.id);
    const expected=kind==='DC'&&offer.pricing.rules[0].connectedTimePerMinuteAfterFreeEur?(300-t.DC.afterMinutes)*t.DC.perMinute:0;close(quote(12,60,300),KWH*day+expected,offer.id+' long stay');}
  else assert.fail('unknown card '+card);
  close(quote(13,30,30),KWH*day,offer.id+' 13:00');close(quote(2,30,30),KWH*night,offer.id+' 02:00');
  out[card]=(out[card]||0)+1;
}
assert.deepEqual(Object.keys(out).sort(),Object.keys(cards).sort());
console.log(JSON.stringify(out));
