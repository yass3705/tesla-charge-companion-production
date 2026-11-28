import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';

const require=createRequire(import.meta.url);
const [bundle,site]=process.argv.slice(2);
if(!bundle)throw new Error('Expected a qualified candidate bundle');
const adapter=require(site?path.resolve(site,'runtime/assets/v9/adapters/canonical-v9.js'):'../runtime-owned/assets/v9/adapters/canonical-v9.js');
const pricing=require(site?path.resolve(site,'runtime/assets/v9/pricing-engine.js'):'../runtime-overrides/assets/v9/pricing-engine.js');
const time={startAt:'2026-11-28T12:00:00Z',energyKwh:10,chargingMinutes:30,durationMinutes:30,postChargeMinutes:20};
const cases=[];
const counts={};
for(const [source,expected] of [['FR:greenspot',0],['FR:mobisdec_official',5.75]]){
  const data=JSON.parse(fs.readFileSync(path.join(bundle,source.replace(':','__')+'.json'),'utf8'));
  const stations=adapter.toFragments(data);
  const offers=stations.flatMap(s=>s.offers);
  assert.ok(offers.length>0);
  assert.equal(offers.length,data.offers.length);
  counts[source]=offers.length;
  for(const offer of offers){
    assert.equal(offer.connectorIds.length,1);
    const result=pricing.evaluateOffer(offer,time);
    assert.equal(result.complete,true);
    assert.equal(result.totalEur,expected);
    if(source==='FR:mobisdec_official'){
      const night=pricing.evaluateOffer(offer,{...time,startAt:'2026-11-28T23:30:00Z'});
      assert.equal(night.totalEur,4.7);
      assert.equal(pricing.evaluateOffer(offer,{...time,postChargeMinutes:null}).complete,false);
    }
  }
  const damaged=structuredClone(data);
  damaged.offers[0].scope.connectorId='not-qualified';
  assert.equal(adapter.toFragments(damaged).flatMap(s=>s.offers).length,offers.length-1);
  const [station]=stations;
  const [offer]=station.offers;
  const point=station.evses.find(e=>e.id===offer.evseIds[0]);
  cases.push({source,provider:offer.provider,stationId:station.canonicalId,evseId:point.officialEvseId,
    offerId:offer.id,latitude:station.latitude,longitude:station.longitude,name:station.name,explicitFree:expected===0});
}
const swissFile=path.join(bundle,'CH__ecarup_owner.json');
{
  const data=JSON.parse(fs.readFileSync(swissFile,'utf8'));
  const rawById=new Map(data.offers.map(o=>[o.id,o.rawOffer]));
  const stations=adapter.toFragments(data);
  const offers=stations.flatMap(s=>s.offers);
  assert.ok(offers.length>0);
  counts['CH:ecarup_owner']=offers.length;
  assert.equal(offers.length,data.offers.length);
  for(const offer of offers){
    assert.equal(offer.connectorIds.length,1);
    const quote=pricing.evaluateOffer(offer,time);
    assert.equal(quote.complete,true);
    assert.equal(quote.currency,'CHF');
    assert.equal(quote.totalEur,10*rawById.get(offer.id).ecarup.price.EnergyPrice);
  }
  const bad=structuredClone(data);
  bad.offers[0].rawOffer.ecarup.price.ParkingPrice=2;
  assert.equal(adapter.toFragments(bad).flatMap(s=>s.offers).length,offers.length-1);
  const [station]=stations,[offer]=station.offers;
  const point=station.evses.find(p=>p.id===offer.evseIds[0]);
  cases.push({source:'CH:ecarup_owner',provider:offer.provider,country:'CH',currency:'CHF',
    stationId:station.canonicalId,evseId:point.officialEvseId,offerId:offer.id,
    latitude:station.latitude,longitude:station.longitude,name:station.name});
}
console.log(JSON.stringify({counts,cases}));
