import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require=createRequire(import.meta.url);
const adapter=require('../runtime-owned/assets/v9/adapters/canonical-v9.js');
const fixture=()=>JSON.parse(readFileSync(new URL('./fixtures/g9-lidl-saint-leonard-exact-20261205.json',import.meta.url)));
test('Lidl Saint-Léonard: four 22 kW AC and two 120 kW DC, standard Direct only',()=>{
  const [site]=adapter.toFragments(fixture());
  assert.equal(site.offers.length,6);
  assert.deepEqual(site.offers.map(o=>o.pricing.rules[0].pricePerKwh).sort(),[.29,.29,.29,.29,.39,.39]);
  assert.ok(site.offers.every(o=>o.provider==='Lidl Direct'&&o.connectorIds.length===1&&o.subscriptionId===null));
});
test('refuses a substituted price, operator, charger type or extra offer on the same connector',()=>{
  for(const [mutate,count] of [
    [f=>{f.offers[0].rawOffer.pricePerKwhEur=.29;},5],
    [f=>{f.cpos[0].sourceOperatorId='OTHER';},0],
    [f=>{f.connectors[0].powerKw=99;},5],
    [f=>{f.offers.push({...f.offers[0],id:'extra'});},5],
    [f=>{f.source.artifactSha256='0'.repeat(64);},0]
  ]){const f=fixture();mutate(f);assert.equal(adapter.toFragments(f)[0].offers.length,count);}
});
