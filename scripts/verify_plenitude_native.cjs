const assert=require('node:assert/strict');
const fs=require('node:fs');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const engine=require('../runtime-overrides/assets/v9/pricing-engine.js');
const {before,after,grid}=JSON.parse(fs.readFileSync(0,'utf8'));
const ids=['plenitude-ac-up-to-22','plenitude-dc-under-75','plenitude-dc-over-75'];
const proof={};
function close(a,b){assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);}
function session(post,utc='2026-12-23T12:30:00Z'){return {startAt:new Date(Date.parse(utc)-30*60000).toISOString(),postChargeStartAt:utc,energyKwh:20,chargingMinutes:30,durationMinutes:30+post,postChargeMinutes:post,stationTimeZone:'Europe/Paris'};}
for(const o of after){
 const i=ids.indexOf(o.id);assert.ok(i>=0);assert.ok(o.evseIds.length);assert.equal(o.directOperatorOnly,true);assert.deepEqual(o.networkAliases,[]);assert.deepEqual(o.operatorAliases,['PLENITUDE ON THE ROAD']);
 const rule=adapter.directRule(o,'FR');assert.equal(rule.evseIds.length>=o.evseIds.length,true);
 if(i===0)assert.equal(rule.maxPowerKw,22);else if(i===1)assert.equal(rule.maxPowerKw,74.99);else assert.equal(rule.minPowerKw,75.01);
 const baseline=grid.energy[i]*20;let prices={};
 for(const n of [0,grid.graceMinutes,grid.graceMinutes+1,grid.graceMinutes+30]){
  const r=engine.evaluateOffer(rule,session(n));assert.equal(r.complete,true);close(r.totalEur,baseline+Math.max(0,n-grid.graceMinutes)*grid.postChargeRates[i]);prices[n]=r.totalEur;
 }
 proof[o.id]={eligibleEVSEs:o.evseIds.length,amounts:prices};
}
const ac={id:ids[0],country:'FR',currency:'EUR',metadata:{timeZone:'Europe/Paris'},pricing:{type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',pricePerKwh:grid.energy[0],currency:'EUR'}],postChargeFee:{graceMinutes:grid.graceMinutes,eurPerMinute:grid.postChargeRates[0],exemptLocalWindows:grid.acExemptLocalWindows}}};
const crossingRet=engine.evaluateOffer(ac,session(grid.graceMinutes+60,new Date(Date.parse('2026-12-23T21:30:00Z')-grid.graceMinutes*60000).toISOString()));
assert.equal(crossingRet.complete,true);close(crossingRet.totalEur,grid.energy[0]*20+30*grid.postChargeRates[0]);assert.equal(crossingRet.components.postCharge.exemptMinutes,30);
proof.acBoundaryFixture={amount:crossingRet.totalEur,billed:crossingRet.components.postCharge.billableMinutes,exempt:crossingRet.components.postCharge.exemptMinutes};
console.log(JSON.stringify(proof));
