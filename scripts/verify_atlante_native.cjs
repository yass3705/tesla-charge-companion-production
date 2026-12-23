const fs=require('node:fs'),assert=require('node:assert/strict');
const {country,sourceId,data,before,admitted}=JSON.parse(fs.readFileSync(0,'utf8'));
const adapter=country==='FR'?require('../runtime-owned/assets/v9/adapters/legacy-direct-stations.js'):require('../runtime-overrides/assets/v9/adapters/atlante-italy-exact.js');
const got=adapter.normalizePayload(data,{id:sourceId});
if(before){
 const normal=d=>adapter.normalizePayload(d,{id:sourceId}).offerRules;
 const key=o=>JSON.stringify([o.metadata.sourceEvseId,o.metadata.sourceConnectorId].map(String));
 const old=new Map(normal(before).map(o=>[key(o),o]));
 const fresh=new Map(normal(data).map(o=>[key(o),o]));
 const accepted=new Map(admitted.map(([key,v])=>[JSON.stringify(key.map(String)),v]));
 const count=normal(data).length;
 assert.equal(fresh.size,count,"duplicate exact runtime keys");
 const comparable=o=>{const x={...o};delete x.id;return x};
 for(const [k,v] of old)if(!accepted.has(k))assert.deepEqual(comparable(fresh.get(k)),comparable(v),"held previous route changed");
 for(const [k,v] of accepted){
   const offer=fresh.get(k);
   assert.ok(offer&&offer.countries[0]===country&&offer.currency==='EUR'&&offer.offerKind==='direct',JSON.stringify({beforeDataset:before.dataset,afterDataset:data.dataset,oldCount:old.size,newCount:fresh.size,oldScope:before.scope?.requiredCpo,missingKey:!offer,expectedCountry:country,actualCountry:offer?.countries}));
   const observed=offer.pricing.type==='rules'?offer.pricing.rules[0].pricePerKwh:offer.pricing.componentGroups[0].rules[0].pricePerKwh;
   assert.equal(observed,v);
 }
 console.log(JSON.stringify({retainedRules:old.size,mergedRules:fresh.size,exactAdmitted:accepted.size}));process.exit(0);
}
const wanted=new Map(data.locations.flatMap(l=>l.connectors.map(c=>[c.evseId+'|'+c.connectorId,c.pricePerKwhEur])));
const seen=new Set();
for(const offer of got.offerRules){
 const k=offer.metadata.sourceEvseId+'|'+offer.metadata.sourceConnectorId;
 assert.ok(wanted.has(k)&&!seen.has(k)&&offer.countries[0]===country&&offer.currency==='EUR'&&offer.offerKind==='direct');
 const value=offer.pricing.type==='rules'?offer.pricing.rules[0].pricePerKwh:offer.pricing.componentGroups[0].rules[0].pricePerKwh;
 assert.equal(value,wanted.get(k));seen.add(k);
}
assert.equal(seen.size,wanted.size);
console.log(JSON.stringify({exactRules:seen.size,foreignRules:0}));
