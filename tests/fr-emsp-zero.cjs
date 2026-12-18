const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const context={
  TCCV9OfferEngine:require('../runtime-owned/assets/v9/offer-engine.js'),
  TCCV9PricingEngine:require('../runtime-overrides/assets/v9/pricing-engine.js')
};
vm.runInNewContext(fs.readFileSync(require.resolve('../runtime-overrides/assets/v9/session-engine.js'),'utf8'),context);
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const station={id:'M2108',countryCode:'FR',evses:[{id:'ac',pdcIds:['FRSGAE1M210801'],
  connectors:[{id:'type2',kind:'AC',powerKw:22}]}]};
function simulate(price,extra={}){
  const offer=adapter.emspRule({id:'test',provider:'Electroverse',evseIds:['FR*SGA*E1M210801'],
    pricing:{type:'rules',rules:[{scope:'allDay',billing:'kwh',pricePerKwh:price}]},...extra},'FR');
  const [target]=engine.applyOfferRules([station],[{rule:offer,source:{id:'france-electroverse-r8'}}]);
  return context.TCCV9SessionEngine.evaluateStation(target,{energyKwh:5,chargingMinutes:60,durationMinutes:60,startAt:'2026-12-18T12:00:00Z'});
}
assert.equal(simulate(0).best,null);
assert.equal(simulate(undefined).best,null);
assert.equal(simulate(0,{metadata:{verifiedZeroEnergy:true}}).best.total,0);
assert.equal(simulate(.25).best.total,1.25);
assert.equal(simulate(.25,{evseIds:['FRSGAE1M210802']}).best,null);
assert.equal(simulate(.25,{connectorKinds:['DC']}).best,null);
assert.equal(simulate(.25,{validThrough:'2026-12-17'}).best,null);
assert.equal(simulate(.25,{stationIds:['other']}).best,null);
assert.equal(simulate(0,{provider:'Electra',metadata:{electraLocationId:'test'}}).best,null);
