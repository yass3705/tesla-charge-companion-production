const assert=require('node:assert/strict');

// Synthetic tariff only. A scope key includes provider, channel, site and group.
function terms(fee,key){
  if(!fee)return null;
  if(!key||fee.scope!==key||!Number.isFinite(fee.hourly)||fee.hourly<=0)return undefined;
  const rate=fee.hourly/60;
  if(!Object.hasOwn(fee,'trigger'))return {postChargeFee:{eurPerMinute:rate}};
  if(!Number.isFinite(fee.minutes)||fee.minutes<0)return undefined;
  if(fee.trigger==='connected')return {band:{afterMinutesComponent:'CONNECTED_TIME',
    afterMinutesThreshold:fee.minutes,afterMinutesRate:rate}};
  if(fee.trigger==='afterCharge')return {postChargeFee:{eurPerMinute:rate,graceMinutes:fee.minutes}};
  return undefined;
}

module.exports=function check(pricing){
  const key='test/emsp/site/group',fee={scope:key,hourly:6};
  const observed=require('../scripts/recette/fecamp.json').observation;
  assert.equal(terms(null,key),null);
  assert.equal(terms({hourly:observed.parkingEurHour},key),undefined);
  assert.equal(terms(fee,'test/direct/site/group'),undefined);
  assert.equal(terms(fee,'test/emsp/site/other'),undefined);
  assert.equal(terms({...fee,trigger:'unknown',minutes:5},key),undefined);
  assert.equal(terms({...fee,trigger:'connected'},key),undefined);
  function test(input,chargingMinutes,stillConnected,expected){
    const {band,postChargeFee}=terms(input,key);
    const offer={provider:'Fixture',kind:'emsp',currency:'EUR',pricing:{
      type:'rules',timeZone:'Europe/Paris',postChargeFee,
      rules:[{scope:'allDay',billing:'kwh',pricePerKwh:.5,...band}]}};
    const result=pricing.evaluateOffer(offer,{startAt:'2026-12-19T12:00:00Z',energyKwh:10,
      chargingMinutes,durationMinutes:chargingMinutes+stillConnected,postChargeMinutes:stillConnected});
    assert.equal(result.complete,true,result.reason);
    assert.equal(result.totalEur,5+expected);
  }
  test(fee,90,0,0);
  test(fee,90,1,.1);
  test(fee,90,10,1);
  const grace={...fee,trigger:'afterCharge',minutes:15};
  test(grace,90,15,0);
  test(grace,90,16,.1);
  const connected={...fee,trigger:'connected',minutes:60};
  test(connected,60,0,0);
  test(connected,61,0,.1);
  test(connected,55,10,.5);
  console.log('Parking timing: 8 engine scenarios and 6 scope/absence guards passed');
};
