const fs=require('node:fs'),assert=require('node:assert/strict');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const {before,after,rates}=JSON.parse(fs.readFileSync(0,'utf8'));
const a=new Map(adapter.normalizePayload(before).offerRules.map(x=>[x.id,x]));
const b=new Map(adapter.normalizePayload(after).offerRules.map(x=>[x.id,x]));
assert.deepEqual([...a.keys()],[...b.keys()]);
for(const [id,x] of a){
 const y=b.get(id);
 if(!['lidl-plus-ac','lidl-plus-dc'].includes(id)){assert.deepEqual(y,x);continue;}
 const mode=id.endsWith('-ac')?'AC':'DC';
 assert.equal(y.offerKind,'direct');assert.equal(y.kind,'direct');assert.equal(y.subscriptionId,null);
 assert.deepEqual(y.connectorKinds,[mode]);assert.deepEqual(y.operatorIds,x.operatorIds);
 assert.equal(y.pricing.rules[0].pricePerKwh,rates[mode]);
 assert.deepEqual({...y.pricing.rules[0],pricePerKwh:x.pricing.rules[0].pricePerKwh},x.pricing.rules[0]);
 assert.equal(y.metadata.lidlPlusEvidence.channel,'Lidl Plus app');
}
console.log(JSON.stringify({exactPlusChannels:Object.keys(rates),rates,nonLidlUnchanged:a.size-2}));
