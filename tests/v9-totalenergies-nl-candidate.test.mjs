import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const [canonical,site]=process.argv.slice(2);
const data=JSON.parse(fs.readFileSync(canonical));
const adapter=require(path.resolve(site,'runtime/assets/v9/adapters/canonical-v9.js'));
const engine=require(path.resolve(site,'runtime/assets/v9/pricing-engine.js'));
const expected=new Map(data.offers.map(row=>[row.id,row]));
const session={energyKwh:10,durationMinutes:30,chargingMinutes:30,postChargeMinutes:0,startAt:'2026-12-01T12:00:00Z'};
let sample;
for(const station of adapter.toFragments(data)) for(const offer of station.offers){
  const row=expected.get(offer.id);
  assert.ok(row);
  assert.deepEqual(offer.evseIds,[row.scope.evseId]);
  assert.deepEqual(offer.connectorIds,[row.scope.connectorId]);
  const receipt=row.sourceMatch;
  const evse=station.evses.find(item=>item.id===row.scope.evseId);
  assert.equal(evse.officialEvseId,receipt.evseId);
  assert.ok(evse.connectors.some(c=>c.id===row.scope.connectorId&&c.officialConnectorId===receipt.connectorId));
  const result=engine.evaluateOffer(offer,session);
  assert.ok(result.complete&&result.currency==='EUR'&&Math.abs(result.totalEur-10*receipt.grossEurPerKwh)<0.005001);
  sample??={country:'NL',startDate:'2026-12-01',provider:offer.provider,source:data.source.id,stationId:station.canonicalId,
    evseId:receipt.evseId,offerId:offer.id,grossEurPerKwh:receipt.grossEurPerKwh,currency:'EUR',
    latitude:station.latitude,longitude:station.longitude,name:station.name};
  expected.delete(offer.id);
}
assert.ok(sample);
for(const row of expected.values()){
  const conn=data.connectors.find(c=>c.id===row.scope.connectorId);
  assert.ok(!(conn.powerKw>0)||!['AC','DC'].includes(conn.kind),'Eligible price lost');
}
console.log(JSON.stringify({priced:data.offers.length-expected.size,unpriced:expected.size,cases:[sample]}));
const original=data.offers[0], invalid=structuredClone(data.tariffCatalog[original.sourceTariffKey]);
invalid.uninterpretedConnectionFee={amount:2,currency:'EUR'};
const guarded={...data,tariffCatalog:{...data.tariffCatalog,[original.sourceTariffKey]:invalid},offers:[original]};
assert.ok(adapter.toFragments(guarded).every(s=>s.offers.length===0),'Unknown fee produced a partial quote');
