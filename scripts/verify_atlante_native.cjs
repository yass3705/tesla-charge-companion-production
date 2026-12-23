const fs=require('node:fs'),assert=require('node:assert/strict');
const {country,sourceId,data}=JSON.parse(fs.readFileSync(0,'utf8'));
const adapter=country==='FR'?require('../runtime-owned/assets/v9/adapters/legacy-direct-stations.js'):require('../runtime-overrides/assets/v9/adapters/atlante-italy-exact.js');
const got=adapter.normalizePayload(data,{id:sourceId});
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
