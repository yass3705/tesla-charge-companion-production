import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const {countriesInReach,prepareCountries,subscriptionOptionsForArea,missingSourcesText}=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const scope=['FR','DE','IT','ES','CH','BE','NL','GB','MA','LU','PT'];
const near=(code,lat,lon,radius)=>countriesInReach(code,{lat,lon},radius,scope);
test('only the countries whose land the circle can touch are read',()=>{
  assert.deepEqual(near('CH',46.2044,6.1432,20),['CH','FR']);
  assert.deepEqual(near('FR',48.8566,2.3522,100),['FR']);
  assert.deepEqual(near('FR',43.6045,1.444,50),['FR'],'Toulouse is not at the border');
  assert.deepEqual(near('CH',47.5596,7.5886,10).sort(),['CH','DE','FR']);
  assert.deepEqual(near('GB',51.1279,1.3134,60),['GB'],'the sea is not a land border');
  assert.deepEqual(near('MC',43.7384,7.4246,5),['MC','FR'],'the covered neighbour of a country that is not covered');
  assert.deepEqual(near('DK',55.67,12.57,50),['DK']);
  assert.deepEqual(countriesInReach('CH',{lat:46.2044,lon:6.1432},20,[]),['CH']);
});
const st=(id,countryCode)=>({id,countryCode,offers:[]});
const tesla=[st('t-fr','FR'),st('t-ch','CH'),st('t-li','LI')];
function engine(fails={}){
  const asked=[],pages=[];
  return{asked,pages,prepareSearch:async query=>{
    asked.push(query);if(fails[query.countryCode])throw Object.assign(new Error('down'),{failures:[{sourceId:'nat',message:'503'}]});
    const all=[...tesla,st(query.countryCode+'-1',query.countryCode)];
    const full={query,stations:all,availableOperators:[{id:'tesla'},{id:query.countryCode}],routes:{byStationId:{[query.countryCode+'-1']:{distanceKm:3}}},routeResult:{byStationId:{}},diagnostics:{errors:[]}};
    return{full,page:async ids=>{pages.push([query.countryCode,ids,full.routes]);const list=all.filter(s=>ids.includes(s.id));return{...full,stations:list,sessionEvaluations:Object.fromEntries(list.map(s=>[s.id,query.countryCode])),sessionPlans:{},stationScores:{},rankedStations:list};}};
  }};
}
const query={countryCode:'CH',countryCodes:['CH','FR'],routingBudget:80};
test('each country keeps its own stations, once, and pages come back in the ranking order',async()=>{
  const e=engine(),{full,page}=await prepareCountries(e,query);
  assert.deepEqual(full.stations.map(s=>s.id).sort(),['CH-1','FR-1','t-ch','t-fr','t-li']);
  assert.deepEqual(e.asked.map(q=>[q.countryCode,q.routingBudget]),[['CH',40],['FR',40]]);
  assert.deepEqual(full.availableOperators.map(o=>o.id),['tesla','CH','FR']);
  full.routes={byStationId:{shared:{distanceKm:1}}};
  const area=await page(['FR-1','t-ch','t-fr'],0);
  assert.deepEqual(area.stations.map(s=>s.id),['FR-1','t-ch','t-fr']);
  assert.deepEqual(area.sessionEvaluations,{'t-ch':'CH','FR-1':'FR','t-fr':'FR'},'the tariffs of a station come from its own country');
  assert.equal(area.query,query);
  assert.ok(e.pages.every(([,,routes])=>routes.byStationId.shared),'every country prices the way with the completed routes');
});
test('a neighbour that can not be read is announced and the rest stays',async()=>{
  const {full}=await prepareCountries(engine({FR:true}),query);
  assert.deepEqual(full.stations.map(s=>s.id).sort(),['CH-1','t-ch','t-fr','t-li'],'its Tesla stations are kept from the worldwide catalogue');
  assert.deepEqual(full.diagnostics.errors,[{sourceId:'nat',message:'503',countryCode:'FR'}]);
  assert.match(missingSourcesText(full.diagnostics.errors,new Map([['nat',{capabilities:['inventory']}]]),'CH'),/des bornes manquent \(France\)/u);
  await assert.rejects(prepareCountries(engine({CH:true}),query),/down/);
});
test('one country: exactly the former search',async()=>{
  const e=engine();await prepareCountries(e,{countryCode:'FR',routingBudget:80});
  assert.deepEqual(e.asked,[{countryCode:'FR',routingBudget:80}]);
});
test('subscriptions of every country read are offered',()=>{
  const area={query:{countryCodes:['CH','FR']},stations:[],subscriptionOfferPool:[{subscriptionId:'a',countries:['FR'],provider:'A'},{subscriptionId:'b',countries:['ES'],provider:'B'}]};
  assert.deepEqual(subscriptionOptionsForArea(area,'CH').map(o=>o.id),['a']);
  assert.deepEqual(subscriptionOptionsForArea({...area,query:{}},'CH').map(o=>o.id),[]);
});
