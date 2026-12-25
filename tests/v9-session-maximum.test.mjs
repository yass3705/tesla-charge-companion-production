// A published session ceiling (IZIVIA FAST: 50 €) bounds the final total on every pricing path.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
import {copyFileSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const require=createRequire(import.meta.url),root=fileURLToPath(new URL('..',import.meta.url));
// The published runtime puts the owned and overridden engines side by side.
const folder=mkdtempSync(join(tmpdir(),'engine-'));
copyFileSync(join(root,'runtime-owned/assets/v9/offer-engine.js'),join(folder,'offer-engine.js'));
for(const file of['pricing-engine.js','session-engine.js'])copyFileSync(join(root,'runtime-overrides/assets/v9',file),join(folder,file));
const engine=require(join(folder,'pricing-engine.js')),session=require(join(folder,'session-engine.js'));
const grid=[['00:00','09:00',.35],['09:00','11:00',.30],['11:00','15:00',.35],['15:00','17:00',.30],['17:00','24:00',.35]];
const rules=grid.map(([start,end,pricePerKwh])=>({scope:'timeWindow',start,end,billing:'kwh',currency:'EUR',pricePerKwh,energyRounding:'started_kwh',
  connectedTimeFreeMinutes:60,connectedTimePerMinuteAfterFreeEur:.30,connectedTimeAfterFreeStepSeconds:60}));
const offer=extra=>({id:'x',provider:'IZIVIA FAST direct',currency:'EUR',metadata:{timeZone:'Europe/Paris'},
  pricing:{type:'rules',timeZone:'Europe/Paris',priceSelectionBasis:'session_start_local_time',rules,maximumTotalEur:50,...extra}});
const run=(startAt,energyKwh,minutes,o=offer())=>{
  const s={startAt,energyKwh,durationMinutes:minutes,chargingMinutes:minutes,postChargeMinutes:0};
  const a=engine.evaluateOffer(o,s),b=session.evaluateSessionStartLockedOffer?.(o,s);
  assert.equal(a.complete,true,a.reason);
  if(b)assert.equal(b.totalEur,a.totalEur);
  return a;
};
const near=(q,v)=>assert.ok(Math.abs(q.totalEur-v)<1e-6,`${q.totalEur} != ${v}`);

test('below the ceiling nothing changes',()=>{
  const q=run('2027-01-12T09:00:00Z',20.2,45);near(q,21*.30);assert.equal(q.components.maximumSession,undefined);
  near(run('2027-01-12T09:00:00Z',20,60.5),20*.30+.30);
  near(run('2027-01-12T09:59:00Z',40,120),40*.30+60*.30); // plugged at 10:59, stays at the plug-in price
  near(run('2027-01-12T10:00:00Z',40,120),40*.35+60*.30);
});
test('over the ceiling the session costs exactly the ceiling, with the reduction shown',()=>{
  const q=run('2027-01-12T09:00:00Z',60,240);near(q,50);
  assert.deepEqual(q.components.maximumSession,{maximumEur:50,preMaximumTotalEur:72,adjustmentEur:-22});
  near(run('2027-01-12T22:30:00Z',60,600),50); // across midnight
  near(run('2027-01-12T09:00:00Z',160,60),48);near(run('2027-01-12T10:00:00Z',160,60),50); // energy alone
  const exact=run('2027-01-12T09:00:00Z',100,60+200/3);near(exact,50);
});
test('IONITY blocking fee: only for a charge started between 6 am and 10 pm, with its own ceiling',()=>{
  const fee={connectedTimeFreeMinutes:60,connectedTimePerMinuteAfterFreeEur:.10,connectedTimeAfterFreeMaximumEur:49.98};
  const o=offer({maximumTotalEur:undefined,rules:[['00:00','06:00',{}],['06:00','22:00',fee],['22:00','24:00',{}]].map(([start,end,x])=>({scope:'timeWindow',start,end,billing:'kwh',currency:'EUR',pricePerKwh:.39,...x}))});
  near(run('2027-01-12T11:00:00Z',50,60,o),19.5);near(run('2027-01-12T11:00:00Z',50,90,o),22.5);
  near(run('2027-01-12T20:59:00Z',50,180,o),31.5); // started at 21:59, the fee goes on after 10 pm
  near(run('2027-01-12T21:00:00Z',50,180,o),19.5);near(run('2027-01-12T04:59:00Z',50,180,o),19.5);
  const long=run('2027-01-12T11:00:00Z',50,900,o);near(long,69.48);assert.equal(long.components.connectedTimeAfterFree.maximumEur,49.98);
});
test('floor and ceiling together',()=>{
  const both=offer({minimumTotalEur:5});
  near(run('2027-01-12T09:00:00Z',1,10,both),5);near(run('2027-01-12T09:00:00Z',30,10,both),9);near(run('2027-01-12T09:00:00Z',60,240,both),50);
});
test('simple, component and post-charge paths',()=>{
  const s={startAt:'2027-01-12T09:00:00Z',energyKwh:100,durationMinutes:120,chargingMinutes:60,postChargeMinutes:60,postChargeStartAt:'2027-01-12T10:00:00Z'};
  const price=pricing=>engine.evaluateOffer({id:'y',currency:'EUR',metadata:{timeZone:'Europe/Paris'},pricing},s);
  assert.equal(price({type:'kwh',pricePerKwh:.6,maximumTotalEur:50}).totalEur,50);
  assert.equal(price({type:'rules',rules:[{scope:'allDay',pricePerKwh:.4}],postChargeFee:{eurPerMinute:.3,graceMinutes:0},maximumTotalEur:50}).totalEur,50);
  assert.equal(price({type:'component_groups',componentGroups:[{kind:'ENERGY',rules:[{scope:'allDay',pricePerKwh:.6}]}],maximumTotalEur:50}).totalEur,50);
  assert.equal(price({type:'kwh',pricePerKwh:.6}).totalEur,60);
});
test('a ceiling never combines silently with a deferred minute fee',()=>{
  const q=engine.evaluateOffer({id:'z',currency:'EUR',metadata:{timeZone:'Europe/Paris'},pricing:{type:'rules',maximumTotalEur:50,
    rules:[{scope:'allDay',pricePerKwh:.4,afterMinutesRate:.1,afterMinutesThreshold:30,afterMinutesComponent:'CONNECTED_TIME'}]}},
    {startAt:'2027-01-12T09:00:00Z',energyKwh:10,durationMinutes:60,chargingMinutes:60});
  assert.equal(q.complete,false);
});

test('the tariff detail names the ceiling once, and only when there is one',()=>{
  const {tariffRateLabels}=require('../v9-production-shell/bridge.js');
  const labels=tariffRateLabels(offer());
  assert.equal(labels.at(-1),'Plafond 50,00 € par session');
  assert.equal(labels.filter(x=>x.startsWith('Plafond')).length,1);
  assert.ok(!tariffRateLabels(offer({maximumTotalEur:undefined})).some(x=>x.startsWith('Plafond')));
});
