const fs=require('node:fs'),assert=require('node:assert/strict');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const {before,after}=JSON.parse(fs.readFileSync(0,'utf8'));
const old=adapter.normalizePayload(before).offerRules;
const current=adapter.normalizePayload(after).offerRules;
const raw=new Map([...after.directOffers,...after.subscriptionOffers].map(o=>[o.id,o]));
assert.equal(old.length,current.length);assert.equal(current.length,raw.size);
let changed=0,unchanged=0;
for(let i=0;i<old.length;i++){
 const a=old[i],b=current[i];
 assert.equal(a.id,b.id);
 assert.deepEqual({...a,pricing:b.pricing},b,'nonpricing exact scope changed');
 assert.deepEqual(b.pricing,raw.get(b.id).pricing);
 if(JSON.stringify(a.pricing)===JSON.stringify(b.pricing))unchanged++;else changed++;
}
console.log(JSON.stringify({exactRows:current.length,changed,unchanged,removed:0,foreign:0}));
