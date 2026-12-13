import assert from 'node:assert/strict';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const root=path.resolve(process.argv[2]||'dist/v9-global-preview');
const data=require(path.join(root,'runtime/assets/v9/data-engine.js'));
const operator={id:'test-cpo',name:'Test CPO'};
const stations=[
  {id:'station-A',countryCode:'FR',physicalOperator:operator,evses:[{id:'evse-A'}],aliases:['alias-A'],offers:[]},
  {id:'station-B',countryCode:'FR',physicalOperator:operator,evses:[{id:'evse-B'}],aliases:['alias-B'],offers:[]}
];
const provider={id:'test-provider',priority:{tariff:95}};
const rule=(id,rest={})=>({rule:{id,provider:'Test',countries:['FR'],currency:'EUR',pricing:{pricePerKwh:0.25},...rest},source:provider});
const entries=[
  rule('generic'),
  rule('by-A',{stationIds:['station-A']}),
  rule('by-B',{evseIds:['evse-B']}),
  rule('both-yes',{stationIds:['station-A'],evseIds:['evse-A']}),
  rule('both-no',{stationIds:['station-A'],evseIds:['evse-B']}),
  rule('alias',{stationIds:['alias-B']}),
  rule('absent',{evseIds:['evse-missing']})
];
const out=data.applyOfferRules(stations,entries);
assert.deepEqual(out[0].offers.map(x=>x.id).sort(),['both-yes','by-A','generic']);
assert.deepEqual(out[1].offers.map(x=>x.id).sort(),['alias','by-B','generic']);
const many=[...entries];
for(let i=0;i<12000;i++)many.push(rule('other-'+i,{evseIds:['missing-'+i]}));
const test=data.applyOfferRules(stations,many);
assert.deepEqual(test.map(s=>s.offers.map(o=>o.id)),out.map(s=>s.offers.map(o=>o.id)));
console.log('OK: indexed station/EVSE scoped offers preserve direct and generic matching; 12000 unmatched offers excluded');

// A small route budget must not become an inventory or price limit.
const runtime=require(path.join(root,'runtime/assets/v9/runtime-engine.js'));
let loads=0;
const engine=runtime.createEngine({
  registry:{sources:[{id:'sample',countries:['FR'],capabilities:['inventory']}]},
  loaders:{sample:async()=>{
    loads++;
    return Array.from({length:165},(_,i)=>({id:'s'+i,sourceStationId:'s'+i,name:'Site '+i,
      latitude:48.8+i/1000,longitude:2.35,countryCode:'FR',physicalOperator:operator,
      evses:[{id:'e'+i,connectors:[{id:'c'+i,kind:'AC',powerKw:22}]}]}));
  }}
});
const search=await engine.prepareSearch({countryCode:'FR',origin:{lat:48.85,lon:2.35},radiusKm:50,
  globalRouting:true,routingBudget:1,stationLimit:160});
const ids=search.full.stations.map(s=>s.id);
assert.equal(ids.length,165);
assert.equal(search.full.routingCandidates.length,1);
for(const offset of [0,160,0]){
  const expected=ids.slice(offset,offset+160);
  const page=await search.page(expected,offset);
  assert.deepEqual(page.stations.map(s=>s.id),expected);
}
assert.equal(loads,1);
