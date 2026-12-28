const assert=require('node:assert/strict');
const fs=require('node:fs');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const path=require('node:path');
const crypto=require('node:crypto');
const folder=process.env.PLENITUDE_DEPLOYED_ENGINE_DIR;
assert.ok(folder&&path.isAbsolute(folder),'exact deployed engine directory required');
const hashes={'pricing-engine.js':['fb08ae28be4a897a1585f9e7a6a46bec4ab158f94b1370eec42c9136c8848e2c','4b38aa875397a41fafe4f1c384734c529a0d7f797bc02e4d626729a0bfe77c58','b9d4a4fb8486d892392697cc48b3f35868bf46e176edf3c8f2a060b4aaaa9662','a61570bb390e23f8b5169ed55e20fecfe30323d64266f9e0d3cd1dfe64d38624','36655a2c79e15ef994f1089829dcdda21b0c345d001b7d29eb3997691b016b9f','5ab2eca6cde059576495008fa8d12334cfae7e1500e1b3b22d2193560326b9be'],'session-engine.js':['71c421f877987b9e3999074fa3c7e6da4ef685f2966352ea95890c871201c9e8','90500b6a1329223be6f0dd6e35baa13ac4e3f7ec377bc7fbc0936548005c3c4f','c4801c411dadfe0f9b4a271f5d1818c08c020205c4c26878b6da4d175f301661','bf14e39cdb4cf5dbb697076692fbc5e4da81074db7d1d1a7902b3d80aba8e668'],'offer-engine.js':'e3964c3364180fc36efb3ebf3e3d8855516fefa19a3badb8c98779d475c58e29'};
for(const [name,sha] of Object.entries(hashes))
 assert.ok([sha].flat().includes(crypto.createHash('sha256').update(fs.readFileSync(path.join(folder,name))).digest('hex')),name);
const engine=require(path.join(folder,'pricing-engine.js'));
const sessionEngine=require(path.join(folder,'session-engine.js'));
const {before,after,grid}=JSON.parse(fs.readFileSync(0,'utf8'));
const ids=['plenitude-ac-up-to-22','plenitude-dc-under-75','plenitude-dc-over-75'];
const proof={};
function close(a,b){assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);}
function session(post,utc='2026-12-23T12:30:00Z'){return {startAt:new Date(Date.parse(utc)-30*60000).toISOString(),postChargeStartAt:utc,energyKwh:20,chargingMinutes:30,durationMinutes:30+post,postChargeMinutes:post,stationTimeZone:'Europe/Paris'};}
for(const o of after){
 const i=ids.indexOf(o.id);assert.ok(i>=0);assert.ok(o.evseIds.length);assert.equal(o.directOperatorOnly,true);assert.deepEqual(o.networkAliases,[]);assert.deepEqual(o.operatorAliases,['PLENITUDE ON THE ROAD']);
 const rule=adapter.directRule(o,'FR');assert.equal(rule.evseIds.length>=o.evseIds.length,true);
 if(i===0)assert.equal(rule.maxPowerKw,22);else if(i===1)assert.equal(rule.maxPowerKw,74.99);else assert.equal(rule.minPowerKw,75.01);
 const own=o.evseIds[0],kind=i===0?'AC':'DC',power=i===0?22:i===1?50:150;
 assert.ok(sessionEngine.offerMatchesChargingKind(rule,kind,power,null,null,[own]));
 assert.ok(!sessionEngine.offerMatchesChargingKind(rule,kind,power,null,null,['UNRELATED-PDC']));
 assert.ok(!sessionEngine.offerMatchesChargingKind(rule,kind,i===0?38:75,null,null,[own]));
 assert.ok(!sessionEngine.offerMatchesChargingKind(rule,i===0?'DC':'AC',power,null,null,[own]));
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
proof.deployedEngineHashes=hashes; console.log(JSON.stringify(proof));
