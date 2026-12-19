const fs=require('node:fs'),path=require('node:path'),zlib=require('node:zlib'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]),modules=path.resolve(process.argv[3]);
const base=require('../runtime-owned/assets/v9/browser-loaders.js');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const session=require(modules+'/session-engine.js');
require('../runtime-overrides/assets/v9/production-loader-extension.js').install({baseLoaders:base});
const reg=require(root+'/runtime/data/v9/source-registry.json');
const rows=new Map(JSON.parse(zlib.gunzipSync(fs.readFileSync(root+'/runtime/data/v9/france-static/all.json.gz'))).map(r=>[r[0],r]));
const normalize=s=>s.toUpperCase().replace(/[ *.-]/g,'');
async function read(id,origin,startAt='2026-12-19T12:00:00Z'){
 const registry={sources:reg.sources.filter(s=>s.id===id)};
 const loaders=base.createRegistryLoaders({registry,basePath:root+'/runtime',adapters:{directOffers:adapter},
   fetchImpl:async file=>new Response(fs.readFileSync(file))});
 const {offerRules}=await loaders[id]({origin,radiusKm:2,countryCode:'FR',session:{startAt}});
 return offerRules;
}
const history=require('../scripts/recette/history.json');
const {links}=require('../scripts/recette/connector-evidence.json');
const {lookup,buildIndex,byPoint}=require('../scripts/recette/aliases.cjs');
const inventory=[...rows.values()];
const channels={Electra:'france-electra-platform',Electroverse:'france-electroverse-r8'};
function quote(p,rule,partial){
 const c=p.codes[1],r=rows.get(c.station);
 const station=national.normalizeRow(r,{countryCode:'FR',sourceId:'france-national',queryDate:'2026-12-19'});
 const config=r[8].find(g=>g[1].includes(p.kind)&&g[6].includes(c.raw)&&g[3]===p.kw);
 const evses=station.evses.filter(e=>e.pdcIds.includes(c.raw)&&e.connectors[0].id===config[0]+':connector')
   .map(e=>({...e,pdcIds:[c.raw],aliases:['irve-pdc:'+c.raw]}));
 assert.equal(evses.length,1);
 const scoped={...station,id:station.canonicalId,evses,offers:[]};
 const [result]=engine.applyOfferRules([scoped],[{rule,source:{id:channels.Electroverse}}]);
 const q=session.evaluateStation(result,{startAt:'2026-12-19T12:00:00Z',energyKwh:5,durationMinutes:60,chargingMinutes:60,targetCurrency:'EUR'});
 assert.equal(q.best?.offerId,rule.id);
 if(partial){
  const [electra]=engine.applyOfferRules([scoped],[{rule:partial,source:{id:channels.Electra}}]);
  assert.equal(electra.offers.length,1);
  const [offer]=electra.offers;
  assert.equal(offer.pricing.rules[0].pricePerKwh,.49);
  const later=session.evaluateStation(electra,{startAt:'2026-12-19T23:00:00Z',energyKwh:5,durationMinutes:30,
    chargingMinutes:30,targetCurrency:'EUR'});
  assert.equal(later.best,null);
  assert.equal(later.incomplete[0]?.result?.reason,'offer_outside_validity_window');
  for(const [energyKwh,durationMinutes,postChargeMinutes,base] of [[5,30,0,2.45],[20,240,70,9.8]]){
   const scenario={startAt:'2026-12-19T12:00:00Z',energyKwh,durationMinutes,
     chargingMinutes:durationMinutes,postChargeMinutes,targetCurrency:'EUR'};
   const only=session.evaluateStation({...scoped,offers:[offer]},scenario);
   assert.equal(only.best,null);
   assert.equal(only.comparableOfferCount,0);
   const [item]=only.incomplete;
   assert.equal(item.result.totalEur,base);
   assert.equal(item.total,null);
   assert.deepEqual(require('../v9-production-shell/bridge.js').rankRows(only.incomplete),[]);
   const mixed=session.evaluateStation({...result,offers:[...result.offers,offer]},scenario);
   assert.deepEqual(mixed.best,session.evaluateStation(result,scenario).best);
  }
 }
 return q.best.total;
}
async function test(){
 require("./parking-convention.cjs")(require(modules+"/pricing-engine.js"));
 const index=buildIndex(history,inventory);
 const {qualify}=require('../scripts/recette/fecamp-energy.cjs');
 const day='2026-12-19T09:29:00Z';
 const pilot=qualify(index,day);
 assert.equal(pilot.points.size,4);
 assert.equal(pilot.acGroupOnly.eurKwh,.36);
 assert.equal(pilot.acGroupOnly.total,null);
 assert.equal(qualify(index,'2026-12-19T23:00:00Z'),null);
 for(const mutate of [x=>x.evses.pop(),x=>x.evses[0]=x.evses[1],x=>x.operator='Other',
   x=>x.observation.groups.push(x.observation.groups[0]),x=>x.historic[1]=x.historic[0]]){
  const proof=structuredClone(require('../scripts/recette/fecamp.json'));
  mutate(proof);
  assert.equal(qualify(index,day,proof),null);
 }
 const source=JSON.stringify(inventory);
 const neighbour=rows.get('FRALNP25011134');
 assert.ok(neighbour);
 const four=rows.get('FRGSPP1000056019');
 assert.ok(four[8].some(g=>g[3]===4));
 for(const r of [neighbour,four])for(const g of r[8])for(const code of g[6])
   assert.equal(index.resolve({country:'FR',operator:r[5],station:r[0],code,kind:g[1],kw:g[3]}),null);
 assert.deepEqual(index.review,[]);
 const origin={lat:49.75425,lon:.37232},rules={};
 for(const [k,id] of Object.entries(channels))rules[k]=await read(id,origin);
 const raw=JSON.parse(zlib.gunzipSync(fs.readFileSync(root+'/snapshot-inputs/FR/platforms/electra/source-locations.json.gz'))).locations;
 const site=raw.find(s=>s.id==='069cc584-3292-4939-88c3-9a763107f809');
 assert.equal(site.chargeTariffs.length,2);
 const ids=new Set(),offers=new Set(),results=[];
 const query=(p,c)=>({country:'FR',operator:'ALLEGO',station:c.station,code:c.raw,kind:p.kind,kw:p.kw});
 for(const p of history.points){
  const [left,right]=p.codes;
  const hits=rules.Electroverse.filter(r=>r.evseIds.includes(right.raw));
  assert.equal(hits.length,1);
  const [existing]=hits;
  const original=JSON.stringify(existing);
  const before=quote(p,existing);
  assert.ok(before>0);
  const physical=site.evses.find(e=>e.evseId===left.raw);
  assert.equal(physical.physicalReference,existing.metadata.physicalReference);
  assert.ok(!physical.tariffId&&!physical.tariffIds&&!physical.connectors);
  for(const c of p.codes){
   const q=query(p,c);
   const partial=pilot.lookup(q);
   const scopedRules=rules.Electra.filter(r=>r.id.endsWith(p.codes[0].raw.slice(-7))&&r.metadata?.observationOnly);
   assert.equal(scopedRules.length,p.kind==='CCS'?1:0);
   if(scopedRules.length){
     const observation=scopedRules[0];
     assert.deepEqual(observation.evseIds,[right.raw,left.raw]);
     assert.deepEqual(observation.stationIds,[`irve-station:${right.station}`,`irve-station:${left.station}`]);
     assert.deepEqual(observation.connectorKinds,['DC']);
     assert.equal(observation.validThrough,'2026-12-19');
     assert.equal(observation.metadata.incompletePricingReason,'parking_scope_and_trigger_unconfirmed');
   }
   if(p.kind==='CCS'){
    assert.equal(partial.provider,'Electra');
    assert.equal(partial.kind,'emsp');
    assert.equal(partial.eurKwh,.49);
    assert.strictEqual(partial,pilot.points.get(p.id));
    quote(p,existing,scopedRules[0]);
   }else assert.equal(partial,null);
   ids.add(index.resolve(q).id);
   const found=lookup(index,q,'Electroverse',[...rules.Electroverse,existing],links);
   assert.equal(found.length,1);assert.strictEqual(found[0],existing);
   assert.equal(quote(p,found[0]),before);
   offers.add(found[0].id);
   assert.deepEqual(lookup(index,q,'Electra',rules.Electra,links),[]);
   // A plausible but unsupported site amount must not enter the results.
   const siteOnly={provider:'Electra',id:'site-only',evseIds:[left.raw],pricing:{rules:site.chargeTariffs}};
   assert.deepEqual(lookup(index,q,'Electra',[siteOnly],links),[]);
   for(const change of [{station:'FRALNP25011134'},{operator:'OTHER'},{country:'ES'},{kw:4},{kind:'EF'},{code:c.raw+'9'}])
     assert.equal(index.resolve({...q,...change}),null);
   assert.deepEqual(lookup(index,q,'Electroverse',[existing,{...existing,pricing:{}}],links),[]);
   // Synthetic identity-only test, no real Electra price. Exercise both directions.
   for(const provider of Object.keys(channels))for(const source of p.codes){
    const fixture={...existing,provider,id:'fixture',evseIds:[source.raw],pricing:{rules:[{fixture:true}]}};
    const proof={...links.find(l=>l.point===p.id),provider,offer:'fixture'};
    assert.deepEqual(lookup(index,q,provider,[fixture,fixture],[proof]),[fixture]);
    assert.deepEqual(lookup(index,q,provider,[fixture],[]),[]);
   }
  }
  assert.equal(index.resolve({...query(p,left),code:physical.physicalReference.toLowerCase()}).id,p.id);
  assert.equal(JSON.stringify(existing),original);
  results.push({point:p.id,energyOnly:pilot.points.get(p.id)??null,existingOffer:existing.id,unchanged:true,queries:p.codes.map(c=>c.raw)});
 }
 const queries=history.points.flatMap(p=>p.codes.map(c=>query(p,c)));
 const grouped=byPoint(index,queries,rules,links);
 assert.equal(grouped.size,8);
 assert.equal([...grouped.values()].flat().length,8);
 assert.deepEqual(grouped,byPoint(index,queries.reverse(),rules,links));
 assert.equal(ids.size,8);assert.equal(offers.size,8);
 const [one,two]=history.points;
 const collision={...one,id:'additional',codes:[one.codes[0],two.codes[1]]};
 const blocked=buildIndex({...history,points:[...history.points,collision]},inventory);
 assert.equal(qualify(blocked,day),null);
 for(const point of [one,two])for(const c of point.codes)assert.equal(blocked.resolve(query(point,c)),null);
 const drift=structuredClone(rows.get(one.codes[0].station));
 drift[8].find(g=>g[6].includes(one.codes[0].raw))[3]=4;
 const changed=buildIndex(history,inventory.map(r=>r[0]===drift[0]?drift:r));
 assert.equal(changed.resolve(query(one,one.codes[1])),null);
 const bump=await read(channels.Electra,{lat:48.801,lon:2.01083});
 for(const code of ['FRBMPEBMP10486','FRBMPEBMP10487']){
  assert.ok(!bump.some(r=>r.evseIds?.some(v=>normalize(v)===code)));
  assert.deepEqual(lookup(index,{country:'FR',operator:'BUMP',station:'FRBMPP790620P',code,kind:'Type 2',kw:22},'Electra',bump,links),[]);
 }
 assert.equal(JSON.stringify(inventory),source);
 assert.equal(rules.Electra.filter(r=>r.metadata?.observationOnly).length,4);
 assert.equal(bump.filter(r=>r.metadata?.observationOnly).length,0);
 const later=await read(channels.Electra,origin,'2026-12-19T23:00:00Z');
 assert.ok(!later.some(r=>r.metadata?.observationOnly));
 console.log('4 loaded CCS observations, AC group only, no ranked additions');
 console.log('PILOT',ids.size,offers.size,'unchanged; Electra additions 0');
 fs.writeFileSync('alias-proof.json',JSON.stringify(results,null,2));
}
test().catch(e=>{console.error(e);process.exitCode=1});
