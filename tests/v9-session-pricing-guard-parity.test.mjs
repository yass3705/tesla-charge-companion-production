import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import pricing from '../runtime-overrides/assets/v9/pricing-engine.js';
import offers from '../runtime-owned/assets/v9/offer-engine.js';
const runtime={TCCV9OfferEngine:offers,TCCV9PricingEngine:pricing};
runInNewContext(readFileSync(new URL('../runtime-overrides/assets/v9/session-engine.js',import.meta.url),'utf8'),runtime);
const sessions=runtime.TCCV9SessionEngine;
const session={startAt:'2026-10-25T21:30:00Z',energyKwh:9,durationMinutes:100,chargingMinutes:90,postChargeMinutes:10,
  chargeTimeline:[{offsetMinutes:0,durationMinutes:90,energyKwh:9}]};
const offer={id:'fixture',kind:'direct',currency:'GBP',evseIds:['evse'],
  pricing:{type:'rules',timeZone:'Europe/London',rules:[
    {scope:'timeWindow',start:'22:00',end:'02:00',pricePerKwh:.2},
    {scope:'timeWindow',start:'02:00',end:'22:00',pricePerKwh:.4}
  ]}};
const station={id:'station',countryCode:'GB',evses:[{id:'evse',connectors:[{id:'point',kind:'DC',powerKw:50}]}]};
const locked=o=>({...o,pricing:{...o.pricing,priceSelectionBasis:'session_start_local_time'}});
test('session-start price selection keeps a fixed energy rate and all payable fees',()=>{
  const o=locked({...offer,pricing:{...offer.pricing,
    conditionalSessionFees:[{amountEur:1,conditions:[{kind:'energy_above_kwh',value:8}]}],
    postChargeFee:{eurPerMinute:.5,graceMinutes:5}}});
  const result=sessions.evaluateSessionStartLockedOffer(o,session);
  assert.equal(result.totalEur,7.1); // 9 × .4 + 1 + 5 × .5
  assert.equal(result.components.postCharge.costEur,2.5);
  assert.equal(result.components.conditionalSessionFees.costEur,1);
});
test('a time-window planner cannot turn an ordinary tariff refusal into a verified total',()=>{
  for(const [patch,reason] of [[{maxPrice:2},'unverified_ocpi_price_bound'],
    [{incompletePricingReason:'supplier_terms_unresolved'},'incomplete_pricing']]){
    const priced={...offer,pricing:{...offer.pricing,...patch}};
    assert.equal(sessions.evaluateTimelineOffer(priced,session)?.reason,reason);
    assert.equal(sessions.evaluateStation({...station,offers:[priced]},session,{targetCurrency:'GBP'}).best,null);
    assert.equal(sessions.evaluateSessionStartLockedOffer(locked(priced),session)?.reason,reason);
  }
  assert.equal(sessions.evaluateTimelineOffer(offer,session)?.totalEur,2.4); // 3 × .4 + 6 × .2
});
test('only explicit numeric zero means no grace; malformed values cannot enter ranking or prefill the simulation',()=>{
  for(const grace of [false,true,[],[0],' ',{},null,undefined]){
    const o={...offer,pricing:{type:'kwh',pricePerKwh:.4,postChargeFee:{eurPerMinute:.5,graceMinutes:grace}}};
    assert.equal(pricing.evaluateOffer(o,session).reason,'post_charge_grace_required',JSON.stringify(grace));
    assert.equal(pricing.evaluateOffer(o,{...session,postChargeMinutes:0}).totalEur,3.6);
    const review=sessions.evaluateStation({...station,offers:[o]},session,{targetCurrency:'GBP',buildPostChargeScenarios:true});
    assert.equal(review.best,null);
    const ctx=review.incomplete[0].postChargeScenario;
    assert.equal(ctx?.base,3.6);
    assert.equal(ctx?.grace,null);
  }
  for(const grace of [0,'0',5,'5.0']){
    const o={...offer,pricing:{type:'kwh',pricePerKwh:.4,postChargeFee:{eurPerMinute:.5,graceMinutes:grace}}};
    assert.equal(pricing.evaluateOffer(o,session).totalEur,Number(grace)?6.1:8.6);
  }
});
test('a source flag for unknown post-charge charges allows only a proved departure at charge end',()=>{
  const uncertain=locked({...offer,pricing:{...offer.pricing,postChargeFeeUnknown:true}});
  for(const dwell of [10,undefined,false]) {
    const current={...session,postChargeMinutes:dwell};
    assert.equal(sessions.evaluateSessionStartLockedOffer(uncertain,current).reason,'post_charge_fee_unknown_for_station');
    assert.equal(sessions.evaluateStation({...station,offers:[uncertain]},current,{targetCurrency:'GBP'}).best,null);
  }
  assert.equal(sessions.evaluateSessionStartLockedOffer(uncertain,{...session,postChargeMinutes:0,durationMinutes:90}).totalEur,3.6);
});
test('the guard is not a new admission rule for non-locked archived offers',()=>{
  const uncertain={...offer,pricing:{...offer.pricing,postChargeFeeUnknown:true}};
  assert.equal(pricing.evaluateOffer(uncertain,{...session,postChargeMinutes:0,durationMinutes:90}).reason,
    'unsupported_pricing_component');
});
test('grouped tariffs bill separable global supplements and refuse ambiguous overlap',()=>{
  const grouped={...offer,pricing:{type:'component_groups',
    componentGroups:[{kind:'ENERGY',rules:[{scope:'allDay',pricePerKwh:.4}]}],
    postChargeFee:{eurPerMinute:.5,graceMinutes:5},
    conditionalSessionFees:[{amountEur:1,conditions:[{kind:'energy_above_kwh',value:8}]}]}};
  const quote=pricing.evaluateOffer(grouped,session);
  assert.equal(quote.totalEur,7.1); // 3.60 energy + 1 fixed + 2.50 after-charge
  assert.equal(quote.components.conditionalSessionFees.costEur,1);
  assert.equal(quote.components.postCharge.costEur,2.5);
  assert.equal(pricing.evaluateOffer(grouped,{...session,postChargeMinutes:null}).reason,'post_charge_duration_required');
  const overlap=structuredClone(grouped);
  overlap.pricing.componentGroups.push({kind:'PARKING_TIME',rules:[{scope:'allDay',idlePerMinute:.3}]});
  assert.equal(pricing.evaluateOffer(overlap,session).reason,'component_group_supplement_overlap_unverified');
});
