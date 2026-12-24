// The faster copy, sort and tile reuse must stay indistinguishable from the original JSON round trip.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const loaders=require('../runtime-owned/assets/v9/browser-loaders.js');
const direct=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const viaJson=v=>JSON.parse(JSON.stringify(v));
let seed=7;const rnd=n=>(seed=(seed*1103515245+12345)%2147483648)%n;
const leaf=()=>[null,undefined,NaN,Infinity,-0,0,1.25,-3e-7,'','é ','12',true,false,new Date(86400000),()=>1][rnd(15)];
const value=d=>d<1||rnd(4)===0?leaf():rnd(2)?Array.from({length:rnd(4)},()=>value(d-1)):Object.fromEntries(Array.from({length:rnd(5)},(_,i)=>[['b','a','10','2','é'][i],value(d-1)]));
test('offer copies keep exactly the JSON round-trip result, key order included',()=>{
  for(let i=0;i<4000;i++){
    const offer={id:'x',countries:['FR'],metadata:value(4),pricing:{rules:[value(3)]}};
    const expected=viaJson(offer);expected.countryCode='FR';
    assert.equal(JSON.stringify(engine.materializeOffer(offer,'fr')),JSON.stringify(expected));
  }
  const own=JSON.parse('{"id":"x","metadata":{"__proto__":{"polluted":1}}}');
  assert.equal(JSON.stringify(engine.materializeOffer(own,'FR').metadata),'{"__proto__":{"polluted":1}}');
  assert.equal({}.polluted,undefined);
});
test('a materialized offer never shares nested data with its rule',()=>{
  const rule={id:'r',provider:'P',countries:['FR'],evseIds:['E1'],pricing:{rules:[{pricePerKwh:.5}]},metadata:{a:{b:1}}};
  const station={id:'s',countryCode:'FR',physicalOperator:{id:'p',name:'P'},evses:[{id:'E1',connectors:[{kind:'DC',powerKw:50}]}]};
  const [out]=engine.applyOfferRules([station],[{rule,source:{id:'src',priority:1}}]);
  out.offers[0].pricing.rules[0].pricePerKwh=9;out.offers[0].metadata.a.b=9;out.offers[0].evseIds.push('E2');
  assert.deepEqual([rule.pricing.rules[0].pricePerKwh,rule.metadata.a.b,rule.evseIds.length],[.5,1,1]);
});
const tile=(file,lat)=>({file,minLat:lat,maxLat:lat+.1,minLon:2,maxLon:2.1});
function sharded(fail={}){
  const calls=[],source={id:'s',adapter:'direct-offer-sharded-v1',root:'r/',manifest:'m.json'};
  const fetchImpl=async url=>{calls.push(url);
    if(fail[url]){fail[url]--;return new Response(null,{status:503});}
    return Response.json(url.endsWith('m.json')?{tiles:[tile('a',48),tile('b',48.1),tile('c',44)]}:{country:'FR',directOffers:[{id:url,evseIds:[url],pricePerKwh:.4}]});};
  const load=loaders.createRegistryLoaders({registry:{sources:[source]},basePath:'x',adapters:{directOffers:direct},fetchImpl}).s;
  return {calls,at:async(lat,radiusKm=2)=>(await load({origin:{lat,lon:2.05},radiusKm})).offerRules.map(x=>x.id)};
}
test('neighbouring areas reuse decoded tiles; a distant area releases them',async()=>{
  const {calls,at}=sharded();
  assert.deepEqual(await at(48.1),['x/r/a','x/r/b']);assert.deepEqual(await at(48.1),['x/r/a','x/r/b']);assert.equal(calls.length,3);
  assert.deepEqual(await at(44.05),['x/r/c']);await at(48.1);assert.equal(calls.length,6);
});
test('a failed tile is reported and requested again, never replaced by an empty tariff list',async()=>{
  const {calls,at}=sharded({'x/r/b':1});
  await assert.rejects(at(48.1),/503/);
  assert.deepEqual(await at(48.1),['x/r/a','x/r/b']);assert.equal(calls.filter(x=>x==='x/r/b').length,2);
});
