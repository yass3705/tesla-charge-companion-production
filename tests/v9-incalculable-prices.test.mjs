// Prices that used to show as "Tarif incalculable": each one now either has a proven amount or still has none.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),root=path.resolve(import.meta.dirname,'..');
const shell=require('../v9-production-shell/bridge.js');
// The runtime as it is packaged: this repository's modules over the inherited ones.
const runtime=fs.mkdtempSync(path.join(os.tmpdir(),'tcc-runtime-'));
for(const part of ['runtime-owned','runtime-overrides'])fs.cpSync(path.join(root,part,'assets/v9'),runtime,{recursive:true});
process.on('exit',()=>fs.rmSync(runtime,{recursive:true,force:true}));
const engine=name=>require(path.join(runtime,name));
const sessions=engine('session-engine.js'),uk=engine('adapters/uk-open-feeds.js');

// ---- One row of the national register, several published prices ----
const w={TCCV9SessionPlannerEngine:engine('session-planner-engine.js'),TCCV9SessionEngine:sessions,TCCV9StationScoreEngine:engine('station-score-engine.js')};
const kwh=(price,more={})=>({type:'rules',rules:[{scope:'allDay',pricePerKwh:price,...more}]});
const offer=(id,pricing,more={})=>({id,provider:'Réseau',kind:'direct',countries:['FR'],currency:'EUR',pricing,...more,metadata:{timeZone:'Europe/Paris',...more.metadata}});
const roam=(id,price,codes,metadata={})=>offer('electroverse:'+id,kwh(price),{provider:'Electroverse',kind:'emsp',evseIds:codes,metadata});
function station(offers,{ids=['FRA','FRB'],kind='AC',power=22,label='IRVE · Type 2 22 kW',country='FR'}={}){
  return {id:country+':s',countryCode:country,latitude:48.8,longitude:2.3,physicalOperator:{id:'r',name:'Réseau'},networkBrand:{id:'r',name:'Réseau'},offers,
    evses:[{id:'cfg',label,aliases:ids.map(id=>'irve-pdc:'+id),pdcIds:ids,stalls:ids.length,connectors:[{id:'cfg:connector',kind,powerKw:power}]}]};
}
const lane=(evaluation,site,category)=>shell.tariffLaneState(evaluation,site,category);
const evaluate=(site,session={})=>sessions.evaluateStation(site,{startAt:'2027-01-12T13:00:00+01:00',energyKwh:20,chargingMinutes:60,durationMinutes:60,postChargeMinutes:0,targetCurrency:'EUR',...session},{targetCurrency:'EUR',fxRates:{EUR:1,GBP:.86}});

test('the price published for the plug prevails over the rule of the whole network',()=>{
  const site=station([offer('wide',kwh(.5),{metadata:{verifiedScope:'operator_or_network'}}),offer('own',kwh(.4),{evseIds:['FRA','FRB'],metadata:{verifiedScope:'exact_evse'}})]);
  const state=lane(evaluate(site),site,'direct');
  assert.deepEqual([state.status,state.item.offerId,state.item.total],['priced','own',8]);
});
test('two different tariffs that cost the same for this session give that amount',()=>{
  const two=other=>station([offer('a',{type:'rules',rules:[{scope:'allDay',pricePerKwh:.4}]}),offer('b',{type:'rules',rules:[{scope:'allDay',pricePerKwh:other,sessionFeeEur:0}]})]);
  const same=two(.4),apart=two(.41);
  assert.equal(lane(evaluate(same),same,'direct').item.total,8);
  assert.equal(lane(evaluate(apart),apart,'direct').status,'ambiguous','nothing tells which one applies');
  const open=lane(evaluate(apart),apart,'direct');
  assert.deepEqual([open.item,open.span.low.total<open.span.high.total],[null,true],'both amounts are known, neither is chosen');
  const html=shell.renderTariffs(evaluate(apart),apart,{EUR:1});
  assert.match(html,/\d,\d\d\s€ à \d+,\d\d\s€/u);assert.match(html,/Plusieurs prix sont publiés/);
  assert.doesNotMatch(html,/Tarif incalculable|MEILLEUR TARIF|data-v9-effective-total/);
});
test('one page, one price per way of paying: the lowest shows and the others are listed',()=>{
  const page={source:'https://operator.example/prices'};
  const ways=[offer('card',kwh(.79),{provider:'Réseau carte',metadata:page}),offer('app',kwh(.75),{provider:'Réseau application',metadata:page})];
  const site=station(ways),state=lane(evaluate(site),site,'direct');
  assert.deepEqual([state.item.offerId,state.otherWays.map(x=>x.offerId)],['app',['card']]);
  assert.match(shell.renderTariffs(evaluate(site),site,{},[]),/Autre moyen de paiement · Réseau carte : 15,80/);
  const elsewhere=station([ways[0],{...ways[1],metadata:{...ways[1].metadata,source:'https://other.example'}}]);
  assert.equal(lane(evaluate(elsewhere),elsewhere,'direct').status,'ambiguous','two sources that disagree');
});
test('a tariff of other hours does not hide the one that applies now',()=>{
  const page={source:'feed'},night={type:'rules',rules:[{scope:'timeWindow',start:'22:00',end:'06:00',pricePerKwh:.2}]};
  const site=station([offer('day',kwh(.4),{metadata:page}),offer('night',night,{metadata:page})]);
  assert.equal(lane(evaluate(site),site,'direct').item.offerId,'day');
  assert.equal(lane(evaluate(site,{startAt:'2027-01-12T23:00:00+01:00'}),site,'direct').status,'ambiguous');
});

const variants=(site,input={})=>shell.variantsByPower(w,[{station:site,route:{approachEnergyKwh:0,driveMinutes:0,distanceKm:0}}],
  {startAt:'2027-01-12T13:00:00+01:00',startSoc:20,targetSoc:80,batteryCapacityKwh:75,vehicleMaxAcKw:22,vehicleMaxDcKw:250,chargeEfficiency:1,targetCurrency:'EUR',fxRates:{EUR:1},...input},[],{});
const shown=(rows,category)=>Object.fromEntries(rows.flatMap(row=>shell.pdcEntries(row).map(pdc=>{
  const state=lane(row.evaluation,{...row.station,evses:pdc.evses},category);return [pdc.id,state.status==='priced'?Math.round(state.item.total/row.plan.effectiveSession.energyKwh*1000)/1000:state.status];})));
test('each plug of a row shows its own published price',()=>{
  assert.deepEqual(shown(variants(station([roam('a',.4,['FRA']),roam('b',.5,['FRB'])])),'electroverse'),{FRA:.4,FRB:.5});
  const whole=variants(station([roam('a',.4,['FRA']),roam('b',.4,['FRB'])]));
  assert.equal(whole.length,1,'equal prices: the row stays whole');
});
test('one plug, one price per socket: the socket of the row decides, then the latest reading',()=>{
  const codes=['FRA'],one={ids:codes};
  const type2=roam('t2',.4,codes,{standards:['IEC_62196_T2'],powerKw:22}),ccs=roam('ccs',.6,codes,{standards:['IEC_62196_T2_COMBO'],powerKw:50}),home=roam('ef',.3,codes,{standards:['DOMESTIC_F'],powerKw:3.7});
  assert.deepEqual(shown(variants(station([type2,ccs,home],one)),'electroverse'),{FRA:.4});
  assert.deepEqual(shown(variants(station([type2,ccs,home],{...one,kind:'DC',power:50,label:'IRVE · CCS 50 kW'})),'electroverse'),{FRA:.6});
  const [domestic]=variants(station([type2,home],{...one,label:'IRVE · EF 22 kW'}));
  assert.equal(domestic.powerLine.powerKw,3.7,'a household socket never delivers the power of the whole point');
  const read=(id,price,day)=>roam(id,price,codes,{standards:['IEC_62196_T2'],powerKw:22,fetchedAt:day+'T08:00:00Z'});
  assert.deepEqual(shown(variants(station([read('old',.4,'2026-10-20'),read('new',.5,'2026-12-21')],one)),'electroverse'),{FRA:.5});
  assert.deepEqual(shown(variants(station([read('x',.4,'2026-12-21'),read('y',.5,'2026-12-21')],one)),'electroverse'),{FRA:'ambiguous'});
});

test('Electra+ applies to each tariff of a station when their plugs are told apart',()=>{
  const base=(id,price,more)=>({id:'electra-direct-exact:s:'+id,provider:'Electra',kind:'direct',currency:'EUR',metadata:{verified:true},pricing:kwh(price),...more});
  const plus=offers=>shell.electraPlusOffers({countryCode:'FR',physicalOperator:{id:'electra',name:'Electra'},offers},['electra-plus-smart']).map(o=>o.pricing.rules[0].pricePerKwh);
  assert.deepEqual(plus([base('dc',.54,{evseIds:['A']}),base('ac',.44,{evseIds:['B']})]),[.34,.24]);
  assert.deepEqual(plus([base('dc',.54,{connectorKinds:['DC']}),base('ac',.44,{connectorKinds:['AC']})]),[.34,.24]);
  assert.deepEqual(plus([base('dc',.54,{evseIds:['A','B']}),base('ac',.44,{evseIds:['B']})]),[]);
  assert.deepEqual(plus([base('dc',.54),base('ac',.44)]),[]);
});

test('an unknown fee after the charge leaves the price of the charge itself',()=>{
  const unknown=(id,codes)=>offer(id,{...kwh(.5),postChargeFeeUnknown:true},{evseIds:codes});
  const site=station([unknown('a',['FRA']),unknown('b',['FRB'])]),parked={durationMinutes:300,postChargeMinutes:240};
  const quote=evaluate(site,parked);
  assert.equal(quote.best,null,'never in the ranking');
  assert.deepEqual(quote.incomplete.map(x=>x.postChargeScenario?.base),[10,10]);
  assert.match(shell.renderTariffs(quote,site,{},[]),/10,00 € hors frais après charge/);
  const apart=station([unknown('a',['FRA']),{...unknown('b',['FRB']),provider:'Autre'}]);
  assert.doesNotMatch(shell.renderTariffs(evaluate(apart,parked),apart,{},[]),/data-v9-lane-label="Direct"[^>]*>[^<]*<[^>]*>[^<]*hors frais après charge/);
  assert.equal(evaluate(site).best.total,10,'leaving when the charge ends: whole price');
});

// ---- A session across two published windows ----
const total=(pricing,session,more={})=>{const site=station([offer('o',pricing,{countries:[more.country||'ES'],metadata:{timeZone:more.zone||'Europe/Madrid'}})],{country:more.country||'ES'});
  const q=evaluate(site,session);return q.best?Math.round(q.best.total*100)/100:q.incomplete[0].result?.reason||q.incomplete[0].incompletePricingReason;};
const windows=(a,b,more={})=>({type:'rules',rules:[{scope:'timeWindow',start:'08:00',end:'20:00',pricePerKwh:a,...more},{scope:'timeWindow',start:'20:00',end:'08:00',pricePerKwh:b,...more}]});
const evening={startAt:'2027-01-12T19:30:00+01:00'};
test('each kWh at the price of its hour, the fixed fee once',()=>{
  assert.equal(total(windows(.6,.4,{connectionFee:1}),evening),1+10*.6+10*.4);
  assert.equal(total(windows(.6,.4,{energyStepWh:1000}),evening),10);
});
test('time plugged in is due before and after the charge',()=>{
  // 30 minutes at .02 then 150 at .01.
  const timed={type:'rules',rules:[{scope:'timeWindow',start:'08:00',end:'20:00',pricePerKwh:.5,connectedTimePerMinuteEur:.02,connectionFee:0},{scope:'timeWindow',start:'20:00',end:'08:00',pricePerKwh:.5,connectedTimePerMinuteEur:.01,connectionFee:0}]};
  assert.equal(total(timed,{...evening,durationMinutes:180,postChargeMinutes:120}),10+.6+1.5);
});
test('a missing minute between two windows is not a gap in the price',()=>{
  const cut=(e1,s2,e2,s1)=>({type:'rules',rules:[{scope:'timeWindow',start:s1,end:e1,pricePerKwh:.6,connectionFee:1},{scope:'timeWindow',start:s2,end:e2,pricePerKwh:.4,connectionFee:1}]});
  assert.equal(total(cut('19:59','20:00','07:59','08:00'),evening),11);
  assert.equal(total(cut('20:00','20:01','08:00','08:01'),evening),11);
  assert.equal(typeof total(cut('19:30','20:00','08:00','08:00'),{startAt:'2027-01-12T19:10:00+01:00'}),'string','half an hour without a price stays unknown');
});
test('Belib’: a started quarter hour costs the price of its first minute',()=>{
  const belib={type:'rules',longConnectionFee:{thresholdMinutes:840,eurPerHourAfterThreshold:10},rules:[
    {scope:'timeWindow',start:'08:00',end:'20:00',pricePerKwh:.25,connectedTimeBlockEur:.5,connectedTimeBlockMinutes:15,connectedTimeBlockRounding:'started_block'},
    {scope:'timeWindow',start:'20:00',end:'08:00',pricePerKwh:.25,connectedTimeBlockEur:.1,connectedTimeBlockMinutes:15,connectedTimeBlockRounding:'started_block'}]};
  const paris={country:'FR',zone:'Europe/Paris'};
  // Quarters start at 19:35, 19:50, 20:05 and 20:20.
  assert.equal(total(belib,{startAt:'2027-01-12T19:35:00+01:00'},paris),5+2*.5+2*.1);
  // Until 10:35: 12 quarters by day, 48 by night, then each hour started beyond 14 hours costs 10 euros.
  const long=minutes=>total(belib,{startAt:'2027-01-12T19:35:00+01:00',durationMinutes:minutes,postChargeMinutes:minutes-60},paris);
  assert.equal(long(840),5+8*.5+48*.1);
  assert.equal(long(900),5+12*.5+48*.1+10);
  assert.equal(long(901),5+13*.5+48*.1+20);
});
test('a country with one legal time needs no published time zone',()=>{
  const site=station([offer('o',windows(.6,.4),{countries:['IT'],metadata:{timeZone:null}})],{country:'IT'});
  assert.equal(evaluate(site,{startAt:'2027-01-12T21:00:00+01:00',stationTimeZone:null}).best?.total,8);
});

// ---- British open feeds ----
test('British feeds: power in kilowatts, and one tariff cut in two by hours',()=>{
  const component=(type,price)=>({type,price,vat:0,step_size:1});
  const tariff=(id,price,start,end,more=[])=>({id,currency:'GBP',elements:[{price_components:[component('ENERGY',price)],restrictions:{start_time:start,end_time:end}},...more]});
  const read=(tariffs,power)=>uk.normalizePayload({sources:[{id:'x',name:'X',tariffs,locations:[{id:'L',name:'L',party_id:'XXX',country_code:'GB',coordinates:{latitude:51.5,longitude:-.1},operator:{name:'X'},
    evses:[{uid:'E',evse_id:'GB*XXX*E1',status:'AVAILABLE',connectors:[{id:'1',standard:'IEC_62196_T2_COMBO',power_type:'DC',max_electric_power:power,tariff_ids:tariffs.map(t=>t.id)}]}]}]}]},{sourceId:'uk-production-open-feeds'})[0];
  assert.equal(read([],150).evses[0].connectors[0].powerKw,150);
  assert.equal(read([],150000).evses[0].connectors[0].powerKw,150);
  const day=tariff('peak',.79,'07:00','20:00'),night=tariff('off',.59,'20:00','07:00');
  const joined=read([day,night],150);
  assert.equal(joined.offers.length,1);
  const quote=hour=>sessions.evaluateStation(joined,{startAt:`2027-01-12T${hour}:00:00Z`,energyKwh:20,chargingMinutes:30,durationMinutes:30,postChargeMinutes:0,targetCurrency:'GBP'},{targetCurrency:'GBP',fxRates:{GBP:1}}).best?.total;
  assert.deepEqual([quote('12'),quote('22')],[15.8,11.8]);
  for(const other of [tariff('off',.59,'21:00','07:00'),tariff('off',.59,'19:00','07:00'),tariff('off',.59,'20:00','07:00',[{price_components:[component('FLAT',1)]}])])
    assert.equal(read([day,other],150).offers.length,2,'hours that do not add up, or another fee: left as published');
});

test('a price per minute whose minutes are not said is left out and named',()=>{
  const site=station([offer('reg',{...kwh(.4235),minuteFeeUnknown:{fromMinute:240,eurPerMinute:.0121}},{metadata:{verifiedScope:'exact_evse'},evseIds:['FRA','FRB']})]);
  assert.equal(lane(evaluate(site),site,'direct').status,'priced','the fee has not started');
  const long={chargingMinutes:300,durationMinutes:300},html=shell.renderTariffs(evaluate(site,long),site,{EUR:1});
  assert.equal(lane(evaluate(site,long),site,'direct').status,'unresolved');
  assert.match(html,/8,47\s€ hors frais à la minute/u);
});
