import {test} from 'node:test';
import assert from 'node:assert/strict';
import pricing from '../runtime-overrides/assets/v9/pricing-engine.js';

for(const [stationType, rate, window] of [
  ['QUICK', .09, {application:'daily_local_time_window',dailyStart:'07:00',dailyEnd:'23:00'}],
  ['FAST', .18, {application:'24_7'}],
]){
  const offer={id:'a2a-example',sourceId:'italy-verified-offers',provider:'A2A e-moving',
    currency:'EUR',countries:['IT'],verifiedScope:'exact_evse',directOperatorOnly:true,
    metadata:{channel:'operator_direct',occupancyPolicy:{...window,stationType,
      localTimeZone:'Europe/Rome',graceAfterEnergyEndMinutes:60}},
    pricing:{type:'kwh',pricePerKwh:.65,postChargeFee:{eurPerMinute:rate,graceMinutes:0}}};
  const session={startAt:'2026-10-15T12:00:00Z',energyKwh:20,chargingMinutes:45};
  test(stationType+' refuses the contradiction, not a proved zero dwell',()=>{
    for(const postChargeMinutes of [undefined, 1, 15, 59+59/60,60,61]){
      const x=pricing.evaluateOffer(offer,{...session,durationMinutes:45+(postChargeMinutes??0),postChargeMinutes});
      assert.equal(x.reason,'conflicting_a2a_post_charge_grace');
      assert.equal(x.totalEur,undefined);
    }
    const x=pricing.evaluateOffer(offer,{...session,durationMinutes:45,postChargeMinutes:0});
    assert.equal(x.complete,true);
    assert.equal(x.totalEur,13);
  });
  test(stationType+' does not apply the A2A guard to a different source or equal grace',()=>{
    const s={...session,durationMinutes:60,postChargeMinutes:15};
    const unrelated=pricing.evaluateOffer({...offer,sourceId:'other'},s);
    assert.equal(unrelated.complete,true);
    const bothAgree={...offer,pricing:{...offer.pricing,postChargeFee:{eurPerMinute:rate,graceMinutes:60}}};
    assert.equal(pricing.evaluateOffer(bothAgree,s).totalEur,13);
  });
}
