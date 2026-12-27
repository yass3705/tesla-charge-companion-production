// Prices of the stay itself (Nice, Lyon, WiiiZ), parking fees that wait for a length of stay (Haute-Marne),
// and prices per minute whose scope is not said (Belgian register).
import test from 'node:test';import assert from 'node:assert/strict';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),load=name=>require(`../runtime-overrides/assets/v9/${name}-engine.js`);
const engine=load('pricing');
const quote=(pricing,hour,minutes,extra={})=>engine.evaluateOffer({id:'o',currency:'EUR',pricing:{timeZone:'Europe/Paris',...pricing}},
  {startAt:`2027-01-12T${hour}:00+01:00`,durationMinutes:minutes,chargingMinutes:Math.min(60,minutes),postChargeMinutes:Math.max(0,minutes-60),energyKwh:15,...extra});
const price=(...args)=>{const q=quote(...args);return q.complete?q.totalEur:q.reason;};
const stay=(...periods)=>({type:'stay_schedule',periods});

test('Nice: started hours whose price rises with the stay, a night with a ceiling',()=>{
  const nice={tiersFromPlugIn:true,...stay({start:'08:00',end:'20:00',tiers:[[0,3.5,60],[60,4,60],[180,5,60],[300,7,60]]},{start:'20:00',end:'08:00',tiers:[[0,2,60]],capEur:12})};
  assert.deepEqual([1,60,61,180,181,300,301].map(m=>price(nice,'09:00',m)),[3.5,3.5,7.5,11.5,16.5,21.5,28.5]);
  assert.equal(price(nice,'20:00',720),12);
  assert.equal(price(nice,'20:00',300),10);
  assert.equal(price(nice,'18:00',240),3.5+4+2+2);
  assert.equal(price(nice,'20:00',780),12+7,'the hours of the night count in the length of the stay');
  const fast=stay({start:'00:00',end:'24:00',tiers:[[0,5,15],[45,10,15]]});
  assert.deepEqual([10,45,46,75].map(m=>price(fast,'12:00',m)),[5,15,25,35]);
});
test('Lyon: time by day, one price by night with 20 kWh inside',()=>{
  const lyon=stay({start:'08:00',end:'20:00',tiers:[[0,6/60,1]]},{start:'20:00',end:'08:00',flatEur:6,extraKwh:{over:20,eurPerKwh:.38}});
  assert.equal(price(lyon,'10:00',90),9);
  assert.equal(price(lyon,'21:00',300,{energyKwh:30}),6+3.8);
  assert.equal(price(lyon,'19:00',120),6+6);
  assert.equal(price(lyon,'19:30',120,{energyKwh:40}),'stay_schedule_reading_open','the kWh of the day may or may not count');
  assert.equal(price(lyon,'17:00',300,{energyKwh:40}),18+6,'charged by day: no kWh of the night');
  assert.equal(price(lyon,'19:00',26*60),6+6+72+6,'two nights and one day');
});
test('WiiiZ: a first hour that may or may not start again in the morning',()=>{
  const wiiiz=stay({start:'07:00',end:'23:00',tiers:[[0,3,60],[60,2,30]]},{start:'23:00',end:'07:00',flatEur:3});
  assert.deepEqual([60,61,120,150].map(m=>price(wiiiz,'12:00',m)),[3,5,7,9]);
  assert.equal(price(wiiiz,'22:00',240),3+3);
  assert.equal(price(wiiiz,'22:30',240),3+3);
  assert.equal(price(wiiiz,'01:00',300),3);
  assert.equal(price(wiiiz,'06:00',120),'stay_schedule_reading_open');
});
test('hours that do not cover the stay, and unreadable grids, give no price',()=>{
  assert.equal(price(stay({start:'08:00',end:'20:00',flatEur:1}),'19:30',60),'stay_schedule_gap');
  assert.equal(price(stay({start:'08:00',end:'20:00',tiers:[[60,1,60]]}),'12:00',60),'stay_schedule_invalid');
  assert.equal(price({type:'stay_schedule',periods:[]},'12:00',60),'stay_schedule_invalid');
});
test('the night of the clock change is one night',()=>{
  const night=stay({start:'08:00',end:'20:00',tiers:[[0,1,60]]},{start:'20:00',end:'08:00',flatEur:5});
  assert.equal(engine.evaluateOffer({id:'o',currency:'EUR',pricing:{timeZone:'Europe/Paris',...night}},{startAt:'2027-03-27T21:00:00+01:00',durationMinutes:600,chargingMinutes:60,energyKwh:1}).totalEur,5);
});
test('Haute-Marne: parking due once charged and after 2 h 30 plugged in, by day only',()=>{
  const sded={type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',pricePerKwh:.49,energyStepWh:1000}],
    postChargeFee:{connectedMinutes:150,blockMinutes:15,blockEur:2,rounding:'started_block',exemptLocalWindows:[{start:'21:00',end:'08:00'}]}};
  const at=(hour,charging,post)=>price(sded,hour,charging+post,{chargingMinutes:charging,postChargeMinutes:post,energyKwh:9.2,postChargeStartAt:new Date(Date.parse(`2027-01-12T${hour}:00+01:00`)+charging*60000).toISOString()});
  assert.equal(at('10:00',60,90),4.9);
  assert.equal(at('10:00',60,91),6.9);
  assert.equal(at('10:00',200,16),8.9);
  assert.equal(at('10:00',400,0),4.9,'no fee while the car takes energy');
  assert.equal(at('20:00',60,600),4.9,'nothing at night');
});
test('a time fee whose minutes are not said changes nothing before it starts',()=>{
  const base={scope:'allDay',start:'00:00',end:'24:00',pricePerKwh:.5},late={scope:'timeWindow',start:'07:00',end:'23:00',pricePerKwh:.5,chargePerMinute:.025,idlePerMinute:.025,afterMinutesRate:.05,afterMinutesThreshold:121};
  assert.equal(price({type:'rules',rules:[base,late]},'10:00',60),15*.5+60*.025);
  assert.equal(price({type:'rules',rules:[base,late]},'10:00',121),+(15*.5+121*.025).toFixed(3));
  assert.equal(price({type:'rules',rules:[base,late]},'10:00',122),'after_minutes_component_unverified');
  assert.equal(price({type:'rules',rules:[{scope:'allDay',afterMinutesRate:.03,afterMinutesThreshold:30}]},'10:00',20),'after_minutes_component_unverified','no energy price is published');
});
test('rounded kWh, a price of the whole stay and a fee after three hours without charging, by hours of the day',()=>{
  const day={scope:'timeWindow',start:'08:30',end:'20:00',pricePerKwh:.27,energyStepWh:1000,chargePerMinute:.025,idlePerMinute:.025,ocpiDurationBands:[['PARKING_TIME',10800,null,.185]]};
  const pricing={type:'rules',rules:[day,{scope:'timeWindow',start:'20:00',end:'08:30',pricePerKwh:.25,energyStepWh:1000}]};
  assert.equal(price(pricing,'10:00',240,{energyKwh:14.2}),+(15*.27+240*.025+60*.16).toFixed(3));
  assert.equal(price(pricing,'10:00',120,{energyKwh:14.2}),+(15*.27+120*.025).toFixed(3));
});
