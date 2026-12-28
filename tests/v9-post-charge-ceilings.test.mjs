// Ceilings of the fee after the charge: GEEVE 20 €, e-Totem in Montpellier 1 € per 15 minutes after 10 minutes, 2 € at most at night.
import test from 'node:test';import assert from 'node:assert/strict';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),engine=require('../runtime-overrides/assets/v9/pricing-engine.js');
const price=(fee,hour,parked,extra={})=>{
  const q=engine.evaluateOffer({id:'o',currency:'EUR',pricing:{type:'rules',timeZone:'Europe/Paris',rules:[{scope:'allDay',start:'00:00',end:'24:00',currency:'EUR',pricePerKwh:.5}],postChargeFee:fee}},
    {startAt:`2027-01-12T${hour}:00+01:00`,durationMinutes:60+parked,chargingMinutes:60,postChargeMinutes:parked,energyKwh:20,...extra});
  return q.complete?Math.round((q.totalEur-10)*100)/100:q.reason;
};
test('one ceiling for the whole stay',()=>{
  const geeve={eurPerMinute:.1,graceMinutes:0,maximumEur:20};
  assert.deepEqual([0,60,200,201,2000].map(m=>price(geeve,'10:00',m)),[0,6,20,20,20]);
});
test('a ceiling at night, and nothing invented across its edges',()=>{
  const city={blockMinutes:15,blockEur:1,rounding:'started_block',graceMinutes:10,nightCap:{start:'20:00',end:'08:00',eur:2}};
  assert.deepEqual([10,11,25,26,70,600].map(m=>price(city,'09:00',m)),[0,1,1,2,4,40]);
  assert.deepEqual([10,11,26,70,600].map(m=>price(city,'20:00',m)),[0,1,2,2,2]);
  assert.equal(price(city,'18:50',40),2,'below the ceiling both readings agree');
  assert.equal(price(city,'18:30',120),'post_charge_night_cap_reading_open');
  assert.equal(price(city,'20:00',720),'post_charge_night_cap_reading_open','still there after 8 in the morning');
  assert.equal(engine.evaluatePostChargeFee(city,{postChargeMinutes:60},'Europe/Paris').reason,'post_charge_night_cap_requires_start_time');
  assert.equal(engine.evaluatePostChargeFee({eurPerMinute:1,maximumEur:2},{postChargeMinutes:9}).totalEur,2);
});
