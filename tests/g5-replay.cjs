const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]),modules=root+'/modules';
const base=require('../runtime-owned/assets/v9/browser-loaders.js');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const session=require(modules+'/session-engine.js');
require('../runtime-overrides/assets/v9/production-loader-extension.js').install({baseLoaders:base});
const reg=require(root+'/runtime/data/v9/source-registry.json');
const moves=require('../scripts/g5-fr-19.json').electroverse.moves;
const rows=new Map(JSON.parse(zlib.gunzipSync(fs.readFileSync(root+'/runtime/data/v9/france-static/all.json.gz'))).map(r=>[r[0],r]));
const normalize=s=>s.toUpperCase().replace(/[ *.-]/g,'');
async function read(id,after){
 const registry={sources:reg.sources.filter(s=>s.id===id)};
 const loaders=base.createRegistryLoaders({registry,basePath:root+'/runtime',adapters:{directOffers:adapter},
   fetchImpl:async file=>new Response(fs.readFileSync(after&&file.endsWith('irve-source-review.json.gz')?root+'/candidate.gz':file))});
 const {offerRules}=await loaders[id]({origin:{lat:46,lon:2},radiusKm:18000,countryCode:'FR'});
 return offerRules;
}
async function test(){
 for(const id of ['france-electra-platform','france-electroverse-r8']){
  const before=await read(id,false),after=await read(id,true);
  const expected=new Set(id.endsWith('r8')?moves.map(m=>m[1]):[]);
  assert.deepEqual(after.filter(r=>!expected.has(r.id)),before);
  assert.equal(after.length-before.length,expected.size);
  console.log('LOADED',id,before.length,after.length);
  if(!expected.size)continue;
  const added=new Map(after.filter(r=>expected.has(r.id)).map(r=>[r.id,r]));
  const summary={};
  for(const [code,offer,,stationId] of moves){
   const row=rows.get(stationId),rule=added.get(offer);
   const station=national.normalizeRow(row,{countryCode:'FR',sourceId:'france-national',queryDate:'2026-12-19'});
   const evses=station.evses.filter(e=>e.pdcIds.some(p=>normalize(p)===code));
   assert.equal(evses.length,1);
   const scoped={...station,id:station.canonicalId,evses:[{...evses[0],pdcIds:[code],aliases:['irve-pdc:'+code]}],offers:[]};
   assert.ok(engine.ruleMatchesStation(rule,scoped),code);
   const [target]=engine.applyOfferRules([scoped],[{rule,source:{id}}]);
   const result=session.evaluateStation(target,{startAt:'2026-12-19T12:00:00Z',energyKwh:5,durationMinutes:60,chargingMinutes:60,targetCurrency:'EUR'});
   assert.ok(result.best?.offerId===offer&&result.best.total>0,code);
   assert.ok(!engine.ruleMatchesStation(rule,{...scoped,evses:[{...evses[0],pdcIds:['FRTEST'],aliases:[]}]}),code);
   summary[row[5]]=(summary[row[5]]||0)+1;
  }
  console.log('PRICED',moves.length,new Set(moves.map(m=>m[3])).size,summary);
 }
}
test().catch(e=>{console.error(e.message.slice(0,300),e.stack.split('\n').slice(-3));process.exitCode=1});
