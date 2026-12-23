const fs=require('node:fs'),assert=require('node:assert/strict');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const {before,fresh,merged,withdrawn}=JSON.parse(fs.readFileSync(0,'utf8'));
const compact=x=>String(x).toUpperCase().replace(/[^A-Z0-9]/g,'');
function byEvse(doc){
 const m=new Map();
 for(const offer of adapter.normalizePayload(doc).offerRules){
  assert.equal(offer.offerKind,'direct');assert.equal(offer.currency,'EUR');
  for(const key of new Set(offer.evseIds.map(compact))){
   assert.ok(!m.has(key),'ambiguous exact runtime EVSE');
   m.set(key,{kind:offer.offerKind,countries:offer.countries,operatorIds:offer.operatorIds,pricing:offer.pricing});
  }
 }
 return m;
}
const old=byEvse(before),current=byEvse(fresh),out=byEvse(merged);
const expected=new Map([...old,...current]);
for(const k of withdrawn)expected.delete(k);
assert.equal(expected.size,out.size);
for(const [k,v] of expected)assert.deepEqual(out.get(k),v);
console.log(JSON.stringify({retainedPrevious:old.size,currentExact:current.size,mergedExact:out.size,withdrawnDirect:withdrawn.length,foreignRules:0}));
