import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const [canonical,site]=process.argv.slice(2);
if (!canonical || !site) throw new Error('Supply the renewed canonical source and a packaged preview');
const data=JSON.parse(fs.readFileSync(canonical));
const adapter=require(path.resolve(site,'runtime/assets/v9/adapters/canonical-v9.js'));
const engine=require(path.resolve(site,'runtime/assets/v9/pricing-engine.js'));
const fragments=adapter.toFragments(data);
const expected=new Map(data.offers.filter(o=>o.archivedCompiledOffer).map(o=>[o.id,o]));
const session={energyKwh:10,durationMinutes:30,chargingMinutes:30,postChargeMinutes:0,startAt:'2026-12-01T12:00:00Z'};
let first,priced=0;
for (const station of fragments) for (const offer of station.offers) {
  const raw=expected.get(offer.id);
  assert.ok(raw,'Priced offer requires an exact compiler proof');
  assert.deepEqual(offer.evseIds,[raw.scope.evseId]);
  assert.deepEqual(offer.connectorIds,[raw.scope.connectorId]);
  assert.deepEqual(offer.pricing,raw.archivedCompiledOffer.pricing);
  const quote=engine.evaluateOffer(offer,session);
  assert.ok(quote.complete && quote.currency==='GBP' && Number.isFinite(quote.totalEur));
  if(!first){
    const evse=station.evses.find(e=>e.id===raw.scope.evseId);
    first={country:'GB',startDate:'2026-12-01',provider:offer.provider,source:data.source.id,stationId:station.canonicalId,evseId:evse.officialEvseId,
      offerId:offer.id,currency:'GBP',latitude:station.latitude,longitude:station.longitude,name:station.name};
  }
  expected.delete(offer.id);
  priced++;
}
assert.equal(expected.size,0,'Renewed compiler proofs lost by the adapter');
assert.ok(first);
console.log(JSON.stringify({priced,raw:data.offers.length-priced,cases:[first]}));
