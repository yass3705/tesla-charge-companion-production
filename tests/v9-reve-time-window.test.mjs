import assert from 'node:assert/strict';
import pricing from '../runtime-overrides/assets/v9/pricing-engine.js';
const windowed=(startTime,endTime)=>({startTime,endTime,connectedTimePerMinuteEur:.09,connectedTimeStepSeconds:60});
const free={minDurationMinutes:0,connectedTimePerMinuteEur:0,connectedTimeStepSeconds:1};
const energy={kind:'ENERGY',rules:[{pricePerKwh:.42,energyStepWh:1}]};
const reve=(r)=>({id:'test',sourceId:'spain-reve-offers',countries:['ES'],directOperatorOnly:true,currency:'EUR',
  pricing:{type:'component_groups',componentGroups:[energy,{kind:'PARKING_TIME',rules:r}]}});
const session=(hour,more={})=>({energyKwh:20,durationMinutes:60,chargingMinutes:45,postChargeMinutes:15,
  timeZone:'Europe/Madrid',startAt:`2026-10-15T${hour}:00+02:00`,...more});
const check=(rules,time,more)=>pricing.evaluateOffer(reve(rules),session(time,more));
const p=[windowed('07:00','23:00'),free];
assert.equal(check(p,'05:00').totalEur,8.4);
assert.equal(check(p,'23:00').totalEur,8.4);
assert.equal(check(p,'23:01').totalEur,8.4);
for(const at of ['07:00','12:00','22:59']) {
  const x=check(p,at);
  assert.equal(x.reason,'ambiguous_reve_tariff_window_precedence');
  assert.equal(x.totalEur,undefined);
}
assert.equal(check(p,'06:15').reason,'reve_cross_window_billing_basis_unverified');
for(const [start,end] of [['00:00','00:00'],['24:00','23:00'],['07:00',null],['07:00','24:01']])
  assert.equal(check([windowed(start,end),free],'12:00').reason,'unverified_reve_tariff_window');
assert.equal(check([{...windowed('07:00','23:00'),start:'06:00'},free],'12:00').reason,'unverified_reve_tariff_window');
assert.equal(check([windowed('22:00','06:00'),free],'23:30').reason,'ambiguous_reve_tariff_window_precedence');
assert.equal(check([windowed('22:00','06:00'),free],'04:30').reason,'ambiguous_reve_tariff_window_precedence');
assert.equal(check([windowed('22:00','06:00'),free],'06:00').totalEur,8.4);
assert.equal(check([windowed('22:00','06:00'),free],'21:05').reason,'reve_cross_window_billing_basis_unverified');
assert.equal(check([windowed('22:00','06:00'),free],'21:05',{startAt:null}).reason,'missing_reve_window_clock');
assert.equal(check(p,'12:00',{timeZone:null}).reason,'missing_reve_window_clock');
assert.equal(check(p,'12:00',{startAt:'2026-10-15T12:00:00'}).reason,'missing_reve_window_clock');
assert.equal(check(p,'02:30',{startAt:'2026-10-25T02:30:00+02:00'}).reason,
  'reve_cross_window_billing_basis_unverified');
assert.equal(check(p,'02:30',{startAt:'2026-10-25T02:30:00+01:00'}).totalEur,8.4);

assert.equal(check([windowed('07:00','23:00')],'05:00').reason,'no_matching_reve_tariff_window');
const paidUnverified=check([windowed('07:00','23:00')],'12:00');
assert.equal(paidUnverified.reason,'reve_parking_phase_unverified');
assert.equal(paidUnverified.totalEur,undefined);
assert.equal(check([{startTime:'07:00',endTime:'23:00',idlePerMinute:.09}],'12:00').totalEur,9.75);
const materialized={...reve(p),kind:'direct',metadata:{channel:'operator_direct'},countryCode:'ES'};
delete materialized.directOperatorOnly; // data-engine rule adapter keeps provenance, not this flag.
assert.equal(pricing.evaluateOffer(materialized,session('12:00')).reason,'ambiguous_reve_tariff_window_precedence');
const outside=pricing.evaluateOffer({...materialized,sourceId:'unrelated'},session('12:00'));
assert.equal(outside.totalEur,8.4);
assert.deepEqual(reve(p).pricing.componentGroups[1].rules,p);
console.log('Pinned REVE adapter windows: bounds, overnight, ambiguity, refusals and source isolation PASS');

const flatRule={startTime:'00:00',endTime:'00:00',pricePerKwh:.45,energyStepWh:1};
const flat={...materialized,pricing:{type:'component_groups',componentGroups:[{kind:'ENERGY',rules:[flatRule]}]}};
for(const at of ['00:00','12:00','23:50'])assert.equal(pricing.evaluateOffer(flat,session(at)).totalEur,9);
assert.equal(pricing.evaluateOffer(flat,session('02:30',{startAt:'2026-10-25T02:30:00+02:00'})).totalEur,9);
for(const rule of [{...flatRule,startTime:'07:00',endTime:'07:00'},{...flatRule,end:'07:00'},
    {...flatRule,daysOfWeek:['MONDAY']},{...flatRule,energyStepWh:10}])
  assert.equal(pricing.evaluateOffer({...flat,pricing:{...flat.pricing,componentGroups:[{kind:'ENERGY',rules:[rule]}]}},session('12:00')).reason,'unverified_reve_tariff_window');
assert.equal(pricing.evaluateOffer({...flat,pricing:{...flat.pricing,componentGroups:[...flat.pricing.componentGroups,{kind:'PARKING_TIME',rules:p}]}},session('12:00')).reason,'unverified_reve_tariff_window');
const waivedClock=pricing.evaluateOffer(flat,session('12:00',{startAt:null,timeZone:null}));
assert.equal(waivedClock.totalEur,9);
const unrelated=pricing.evaluateOffer({...flat,sourceId:'unrelated'},session('12:00'));
assert.equal(unrelated.components.componentGroups[0].rule.startTime,'00:00');
assert.equal(unrelated.components.componentGroups[0].rule.scope,undefined);
const competing={...flat,pricing:{...flat.pricing,componentGroups:[{kind:'ENERGY',rules:[flatRule,{pricePerKwh:.2}]}]}};
assert.equal(pricing.evaluateOffer(competing,session('12:00')).reason,'unverified_reve_tariff_window');
assert.deepEqual(flat.pricing.componentGroups[0].rules[0],flatRule);
