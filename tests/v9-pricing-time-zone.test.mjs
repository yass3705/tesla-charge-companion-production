import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const require=createRequire(import.meta.url);
const pricing=require('../runtime-overrides/assets/v9/pricing-engine.js');
const context={TCCV9OfferEngine:{eligibleOffers:station=>station.offers||[]},TCCV9PricingEngine:pricing};
runInNewContext(readFileSync(new URL('../runtime-overrides/assets/v9/session-engine.js',import.meta.url),'utf8'),context);
const sessions=context.TCCV9SessionEngine;

const offer=timeZone=>({id:'uk-window',currency:'GBP',pricing:{type:'rules',timeZone,rules:[
  {scope:'timeWindow',start:'22:00',end:'02:00',pricePerKwh:.2},
  {scope:'timeWindow',start:'02:00',end:'22:00',pricePerKwh:.4}
]}});
const quote=(timeZone,startAt,durationMinutes=30)=>pricing.evaluateOffer(offer(timeZone),{
  startAt,durationMinutes,chargingMinutes:durationMinutes,energyKwh:durationMinutes/6
});
for(const startAt of ['2026-10-25T00:30:00Z','2026-10-25T01:30:00Z']){
  const result=quote('Europe/London',startAt);
  assert.equal(result.complete,true,startAt);
  assert.equal(result.totalEur,1,'both repeated 01:30 local times use the overnight tariff');
}
assert.equal(quote('Europe/London','2026-03-29T00:30:00Z').totalEur,1,'before the spring clock jump');
assert.equal(quote('Europe/London','2026-03-29T01:30:00Z').totalEur,2,'after the spring clock jump');
assert.equal(quote('Europe/London','2026-10-25T23:30:00Z',60).totalEur,2,'overnight tariff persists across local midnight');
const midnight=quote('Europe/London','2026-10-25T21:30:00Z',90);
assert.equal(midnight.complete,true);
assert.equal(midnight.totalEur,4,'energy is split across the London 22:00 boundary');
assert.equal(midnight.segmented,true);
assert.equal(quote(null,'2026-10-25T00:30:00Z').reason,'missing_tariff_time_zone');
assert.equal(quote('Bogus/Zone','2026-10-25T00:30:00Z').reason,'invalid_tariff_time_zone');
assert.equal(pricing.evaluateOffer(offer('Europe/London'),{startAt:'2026-03-29T01:30:00Z',timeZone:'America/New_York',energyKwh:5,durationMinutes:30}).totalEur,2,'source zone wins over the session at DST');
assert.equal(pricing.offerTimeZone({pricing:{timeZone:'Europe/London'},metadata:{timeZone:'Europe/Paris'}},{stationTimeZone:'UTC',timeZone:'America/New_York'}),'Europe/London');
assert.equal(pricing.offerTimeZone({metadata:{timeZone:'Europe/Paris'}},{stationTimeZone:'UTC',timeZone:'America/New_York'}),'Europe/Paris');
assert.equal(pricing.offerTimeZone({}, {stationTimeZone:'UTC',timeZone:'America/New_York'}),'UTC');
const localSession={startAt:'2026-10-26T00:30:00Z',timeZone:'America/New_York',energyKwh:10,durationMinutes:60,chargingMinutes:60};
const dated={...offer('Europe/London'),validFrom:'2026-10-26',validThrough:'2026-10-26'};
assert.equal(sessions.evaluateOfferValidity(dated,localSession).complete,true,'London date governs offer validity across midnight');
assert.equal(sessions.evaluateOfferValidity({...dated,pricing:{...dated.pricing,timeZone:'Bogus/Zone'}},localSession).complete,false,'invalid explicit zone must not fall back to the session');
const locked={...offer('Europe/London'),pricing:{...offer('Europe/London').pricing,priceSelectionBasis:'session_start_local_time'}};
assert.equal(sessions.evaluateSessionStartLockedOffer(locked,{...localSession,startAt:'2026-03-29T01:30:00Z'}).totalEur,4,'locked price uses London time after DST jump');
assert.equal(sessions.evaluateSessionStartLockedOffer({...locked,pricing:{...locked.pricing,timeZone:'Bogus/Zone'}},localSession).reason,'invalid_tariff_time_zone');
const timeline={...localSession,startAt:'2026-10-25T21:30:00Z',durationMinutes:90,chargingMinutes:90,chargeTimeline:[{offsetMinutes:0,durationMinutes:90,energyKwh:10,startSoc:20,endSoc:80,powerKw:50}]};
const timelineResult=sessions.evaluateTimelineOffer(offer('Europe/London'),timeline);
assert.equal(timelineResult?.complete,true);
assert.equal(timelineResult?.energyTimelineApplied,true);
assert.equal(timelineResult?.timeZone,'Europe/London');
assert.equal(timelineResult?.totalEur,2.666667,'energy timeline splits at the London overnight tariff boundary');
const station={id:'zone-station',timeZone:'Europe/London',evses:[{id:'evse',connectors:[{id:'plug',kind:'DC',powerKw:50}]}],offers:[{...offer(null),id:'station-zone'}]};
assert.equal(sessions.evaluateStation(station,{...localSession,startAt:'2026-03-29T01:30:00Z',targetCurrency:'GBP'}).best?.result?.timeZone,'Europe/London','station zone wins over session when source has none');
const allDay=pricing.evaluateOffer({pricing:{type:'rules',rules:[{scope:'allDay',pricePerKwh:.3}]}},{energyKwh:10});
assert.equal(allDay.complete,true,'an all-day price does not need a local time zone');

const tesla=require('../runtime-overrides/assets/v9/adapters/tesla-json.js');
const timeAndPower={type:'rules',rules:[{scope:'allDay',billing:'powerMinute',currency:'MAD',
  pricePerKwh:0,chargePerMinute:0,connectionFee:6,powerBands:[
    {minKw:0,maxKw:60,ratePerMinute:1.1},{minKw:60,maxKw:100,ratePerMinute:2.3},
    {minKw:100,maxKw:180,ratePerMinute:3.5},{minKw:180,maxKw:1000,ratePerMinute:6}]}]};
const morocco=tesla.normalizeStation({id:'tesla-casablanca-morocco',countryCode:'MA',powerKw:150,
  pricing:timeAndPower,teslaRawPricebooks:[{uom:'min',currencyCode:'MAD',isTou:false,rateBase:0,
    rateMinTier1:1.1,rateMinTier2:2.3,rateMinTier3:3.5,rateMinTier4:6}]});
const charge={startAt:'2026-12-12T10:00:00Z',chargingMinutes:6,durationMinutes:9,chargeEfficiency:.92,
  chargeTimeline:[{offsetMinutes:0,durationMinutes:2,powerKw:46},
    {offsetMinutes:2,durationMinutes:4,powerKw:92}]};
const moroccoOffer=morocco.offers[0];
const tierPrice=pricing.evaluateOffer(moroccoOffer,charge);
assert.equal(tierPrice.complete,true);
assert.equal(tierPrice.totalEur,16.2,'MAD 1.10 for 2 minutes at 50 kW plus MAD 3.50 for 4 minutes at 100 kW');
assert.equal(tierPrice.components.connectionFee,undefined,'the fourth minute tariff is not a flat fee');
assert.equal(tierPrice.components.powerMinute.estimatedFromChargeCurve,true);
assert.equal(pricing.evaluateOffer(moroccoOffer,{...charge,chargeTimeline:[]}).complete,false);
assert.equal(pricing.evaluateOffer(moroccoOffer,{...charge,chargeTimeline:charge.chargeTimeline.slice(1)}).complete,false);

const direct=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const saascharge=direct.directRule({currency:'EUR',metadata:{originalCurrency:'CHF',fxChfPerEur:.932306,fxDate:'2026-10-14'},
  pricing:{type:'rules',rules:[{scope:'allDay',pricePerKwh:.5363046,pricePerMinute:.05363046}]}},'CH');
assert.equal(saascharge.currency,'CHF');
assert.equal(pricing.evaluateOffer(saascharge,{energyKwh:45,durationMinutes:240}).totalEur,34.5,
  'apply the native Swiss rates of CHF 0.50 per kWh and CHF 0.05 per connected minute');

const dotnl=require('../runtime-overrides/assets/v9/adapters/netherlands-dotnl.js');
const amsterdam=dotnl.normalizeRow(['NL:UB2:951','Ubitricity','Amsterdam',52.37,4.90,'Ubitricity',null,null,[
  ['dotnl-0-ac-22_0',null,'AC',22,1,[['timeWindow','09:00','17:00',null,'EUR',.34],
    ['timeWindow','17:00','21:00',null,'EUR',.35]]]]]);
const amsterdamQuote=pricing.evaluateOffer(amsterdam.offers[0],{startAt:'2026-12-12T15:30:00Z',timeZone:'UTC',
  durationMinutes:60,chargingMinutes:60,energyKwh:10});
assert.equal(amsterdamQuote.complete,true);
assert.equal(amsterdamQuote.totalEur,3.45,'split equal energy at Amsterdam 17:00, even in a UTC browser');
assert.equal(sessions.evaluateTimelineOffer(offer(null),{...timeline,timeZone:undefined}),null,
  'an unknown time zone cannot fall back to the browser clock');
console.log('V9 pricing time zones, DST and midnight: pass');

// Electra keeps the local start price when the charge crosses a tariff boundary.
const startGrid=rules=>({currency:'EUR',pricing:{type:'component_groups',timeZone:'Europe/Paris',
  priceSelectionBasis:'session_start_local_time',componentGroups:rules.map(rule=>({rules:[rule]}))}});
const morning={scope:'timeWindow',days:[2,3],start:'06:00',end:'12:00',pricePerKwh:.49};
const peak={...morning,start:'12:00',end:'20:00',pricePerKwh:.61};
const idle={scope:'allDay',congestionTimePerMinute:0};
const tuesday={startAt:'2026-12-15T10:50:00Z',durationMinutes:30,chargingMinutes:30,energyKwh:45};
assert.equal(pricing.evaluateOffer(startGrid([morning,peak,idle]),tuesday).totalEur,22.05);
assert.equal(pricing.evaluateOffer(startGrid([morning,peak,idle]),{...tuesday,startAt:'2026-12-15T11:00:00Z'}).totalEur,27.45);
assert.equal(pricing.evaluateOffer(startGrid([peak,idle]),tuesday).complete,false);
assert.equal(pricing.evaluateOffer(startGrid([morning,morning,idle]),tuesday).complete,false);

const sample={energyKwh:20,durationMinutes:300,chargingMinutes:75,postChargeMinutes:225,
  startAt:'2026-10-11T20:30:00+02:00',timeZone:'Europe/Paris'};
const delayed={scope:'allDay',pricePerKwh:.39,afterMinutesRate:.05,afterMinutesThreshold:180,
  afterMinutesComponent:'CONNECTED_TIME',afterMinutesCap:4,afterMinutesCapMode:'night_window_local_per_night',
  afterMinutesCapStart:'20:00',afterMinutesCapEnd:'08:00'};
const quoteDelay=(rule,extra={},fields={})=>pricing.evaluateOffer({id:'duration-fixture',currency:'EUR',
  pricing:{type:'rules',rules:[rule],...fields}},{...sample,...extra});
assert.equal(quoteDelay(delayed).totalEur,11.8);
assert.equal(quoteDelay(delayed,{startAt:'2026-10-11T12:00:00+02:00'}).totalEur,13.8);
assert.equal(quoteDelay({...delayed,afterMinutesComponent:null}).complete,false);
const pass={scope:'allDay',pricePerKwh:.36,afterMinutesRate:.04,afterMinutesThreshold:180};
const contract={verifiedTimeBands:[.36,[[420,1260,10800,2.4,null],[1260,420,10800,.6,null]],0]};
assert.equal(quoteDelay(pass,{startAt:'2026-10-11T17:00:00+02:00'},contract).totalEur,10.2);
assert.equal(quoteDelay(pass,{durationMinutes:180},contract).totalEur,7.2);
assert.equal(quoteDelay(pass,{}, {verifiedTimeBands:[.36,[[0,1440,10800,2.4,14400],[0,1440,14400,6,null]],.15]}).totalEur,15.75);
// A time fee due between two hours only, under a ceiling of its own.
{const bands=[[420,1260,10800,2.4,null],[1260,420,10800,.6,null]],free=quoteDelay(pass,{}, {verifiedTimeBands:[.36,bands,0]});
 const due=free.components.afterMinutes.costEur;assert.ok(due>1);
 assert.equal(quoteDelay(pass,{}, {verifiedTimeBands:[.36,bands,0,1]}).totalEur,Math.round((free.totalEur-due+1)*1e4)/1e4);
 assert.equal(quoteDelay(pass,{}, {verifiedTimeBands:[.36,bands,0,due+1]}).totalEur,free.totalEur);
 assert.equal(quoteDelay(pass,{}, {verifiedTimeBands:[.36,bands,0,0]}).complete,false);}
assert.equal(sessions.simulatePostChargeScenario({base:10,currency:'EUR',postChargeMinutes:30},
  {include:true,graceMinutes:10,ratePerMinute:.2}).total,14);
assert.equal(sessions.simulatePostChargeScenario({base:10,postChargeMinutes:30},{include:true,graceMinutes:0}).complete,false);

{
  const base={energyKwh:20,powerKw:11,chargingMinutes:60,durationMinutes:60,startAt:'2026-12-14T21:59:00Z'};
  const rules=[22,100,450].flatMap((maxPowerKw,i)=>[['07:00','22:59',.35],['23:00','23:59',.30],['00:00','06:59',.30]]
    .map(([start,end,price])=>({scope:'timeWindow',start,end,pricePerKwh:price+i*.1,maxPowerKw,energyStepWh:1}))).reverse();
  const es={provider:'ENDESA X WAY, S.L.',sourceId:'spain-reve-offers',metadata:{channel:'operator_direct',reveConnectorId:'1'},
    pricing:{type:'component_groups',ocpiFirstMatch:true,timeZone:'Europe/Madrid',componentGroups:[{kind:'ENERGY',rules}]}};
  assert.equal(pricing.evaluateOffer(es,base).totalEur,7);
  assert.equal(pricing.evaluateOffer(es,{...base,startAt:'2026-12-14T22:00:00Z'}).totalEur,6);
  assert.equal(pricing.evaluateOffer(es,{...base,connectorPowerKw:150}).totalEur,11);
  assert.equal(pricing.evaluateOffer(es,{...base,connectorPowerKw:500}).complete,false);
  const it={provider:'Duferco Mobility',sourceId:'italy-verified-offers',metadata:{channel:'operator_direct',timeZone:'Europe/Rome'},
    pricing:{type:'rules',holidayCalendar:'IT',postChargeFeeUnknown:true,rules:[
      {scope:'allDay',holidayOnly:true,pricePerKwh:.56},
      {scope:'timeWindow',start:'08:00',end:'22:00',excludeHolidays:true,pricePerKwh:.74},
      {scope:'timeWindow',start:'22:00',end:'08:00',excludeHolidays:true,pricePerKwh:.56}]}};
  const morning={...base,startAt:'2026-12-14T06:30:00Z'};
  assert.equal(pricing.evaluateOffer(it,morning).complete,true);
  assert.equal(pricing.evaluateOffer(it,morning).totalEur,14.8);
  assert.equal(pricing.evaluateOffer(it,{...morning,chargingMinutes:30,postChargeMinutes:30}).totalEur,11.2);
  assert.equal(pricing.evaluateOffer(it,{...morning,startAt:'2026-12-25T06:30:00Z'}).totalEur,11.2);
  const pair=structuredClone(es);pair.provider='Qwello';
  pair.pricing.componentGroups[0].rules=[['08:00','22:00'],['22:00','08:00']].map(([start,end])=>({scope:'timeWindow',start,end,pricePerKwh:.35,energyStepWh:1}));
  const across={...base,startAt:'2026-12-14T20:30:00Z',postChargeMinutes:30,durationMinutes:90};
  assert.equal(pricing.evaluateOffer(pair,across).totalEur,7);
  pair.pricing.componentGroups[0].rules[1].pricePerKwh=.22;
  assert.equal(pricing.evaluateOffer(pair,across).complete,false);
}
{
  const offer={pricing:{type:'component_groups',ocpiFirstMatch:true,timeZone:'Europe/Madrid',componentGroups:[{kind:'ENERGY',rules:[
    {scope:'timeWindow',start:'07:00',end:'23:00',pricePerKwh:.35,energyStepWh:1},
    {scope:'timeWindow',start:'23:00',end:'07:00',pricePerKwh:.25,energyStepWh:1}]}]}};
  const scenario={startAt:'2026-12-14T20:00:00Z',chargingMinutes:60,postChargeMinutes:120,durationMinutes:180,energyKwh:20};
  assert.equal(pricing.evaluateOffer(offer,scenario).totalEur,7);
  assert.equal(pricing.evaluateOffer(offer,{...scenario,chargingMinutes:130,postChargeMinutes:50}).complete,false);
}
