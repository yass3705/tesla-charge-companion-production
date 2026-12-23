#!/usr/bin/env node
const fs=require("node:fs");
const assert=require("node:assert/strict");
const routes={
 "GB:gridserve_pcpr":"uk-gridserve-pcpr-direct",
 "GB:blink_pcpr":"uk-blink-pcpr-direct",
 "GB:allego_uk_pcpr":"allego-uk-pcpr-direct",
 "GB:source_ev_pcpr":"uk-source-ev-pcpr-direct",
};
const source=process.argv[2],id=routes[source];
assert.ok(id);
const {data,audit}=JSON.parse(fs.readFileSync(0,"utf8"));
const [provider]=data.sources;
const key=(...x)=>JSON.stringify(x.map(String));
const expected=new Set();
for(const l of provider.locations)for(const e of l.evses)for(const c of e.connectors)
 for(const t of c.tariff_ids||[])expected.add(key(l.id,e.evse_id||e.uid,c.id,t));
const allego=source==="GB:allego_uk_pcpr";
const adapter=require(allego?"../runtime-overrides/assets/v9/adapters/uk-pcpr.js":"../runtime-overrides/assets/v9/adapters/uk-open-feeds.js");
const stations=allego?adapter.normalizePayload(data,audit,{id}).stations:adapter.normalizePayload(data,{sourceId:id});
assert.ok(stations.length);
let n=0;
const seen=new Set();
for(const s of stations)for(const offer of s.offers||[]){
 assert.equal(offer.currency,"GBP");
 assert.equal(offer.kind,"direct");
 assert.equal(offer.evseIds.length,1);
 assert.equal(offer.connectorIds.length,1);
 const location=allego?s.sourceStationId:offer.stationIds?.[0];
 const evse=offer.evseIds[0];
 const connector=allego?offer.metadata.sourceConnectorId:offer.metadata.connectorId;
 const tariff=allego?offer.metadata.sourceTariffId:offer.metadata.tariffId;
 const k=key(location,evse,connector,tariff);
 assert.ok(expected.has(k),"runtime price outside exact source connector");
 assert.ok(!seen.has(k),"duplicate runtime exact offer");
 seen.add(k);
 n++;
}
assert.ok(n>0,"runtime did not read any verified exact offers");
console.log(JSON.stringify({locations:stations.length,sourcePricedConnectorTariffPairs:expected.size,exactRuntimeOfferPairs:n,foreignOfferPairs:0}));
