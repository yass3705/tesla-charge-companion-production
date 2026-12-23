import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
const require=createRequire(import.meta.url);
const shell=require('../v9-production-shell/bridge.js');
const prices=require('../runtime-overrides/assets/v9/pricing-engine.js');
const offers=require('../runtime-owned/assets/v9/offer-engine.js');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const sessionSource=fs.readFileSync(path.resolve('runtime-overrides/assets/v9/session-engine.js'),'utf8');
const mod={exports:{}};
new Function('module','require',sessionSource)(mod,x=>x.includes('offer-engine')?offers:prices);
const sessions=mod.exports;
const payload=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const base=payload.directOffers.find(o=>o.metadata.panStationId==='FRELCP12954082'&&o.metadata.electraDirectCongestionUnverified===true);
assert.ok(base,'actual Bois-d’Arcy candidate missing');
assert.equal(base.evseIds.length,17);
assert.ok(base.evseIds.includes('FRELCE99GL'));
assert.ok(!base.evseIds.includes('FRELCEQBQD'),'explicit outage excluded');
assert.ok(payload.directOffers.some(o=>o.metadata.panStationId==='FRELCPBDALE'&&!o.metadata.electraDirectCongestionUnverified),'unmatched AC alias unchanged');
const other=payload.directOffers.filter(o=>o.metadata.panStationId==='FRELCP12954082'&&o.id!==base.id);
assert.ok(other.every(o=>o.evseIds&&!o.evseIds.some(id=>base.evseIds.includes(id))),'old fallback must not overlap new DC scope');
const normalized=adapter.directRule(base,'FR');
assert.equal(normalized.sourceId,'france-electra-direct-exact');
const station={id:'FRELCP12954082',canonicalId:'national:FR:FRELCP12954082',sourceStationId:'FRELCP12954082',countryCode:'FR',
  latitude:48.79956,longitude:2.03901,physicalOperator:{id:'electra',name:'Electra'},networkBrand:{id:'electra'},
  offers:[normalized],evses:[{id:'FRELCE99GL',evseId:'FRELCE99GL',connectors:[{id:'ccs',kind:'DC',powerKw:400}]}]};
const selected=['electra-plus-smart'];
const planned={startAt:'2026-12-23T22:14:00+01:00',arrivalSoc:20,targetSoc:80,postChargeMinutes:0,
  chargingMinutes:25,durationMinutes:25,energyKwh:20,stationTimeZone:'Europe/Paris',targetCurrency:'EUR'};
const sub=shell.electraPlusOffers(station,selected);
assert.equal(sub.length,1);
const candidates=[normalized,...sub];
function evaluation(session,include=true){
  return sessions.evaluateStation({...station,offers:shell.guardElectraDirectCongestion(candidates,session,include)},session,
    {selectedSubscriptions:selected,targetCurrency:'EUR',fxRates:{EUR:1}});
}
const quote=evaluation(planned);
const all=[quote.best,...quote.alternatives].filter(Boolean);
assert.equal(all.find(x=>x.kind==='direct')?.total,10.8);
assert.equal(all.find(x=>x.kind==='subscription')?.total,6.8);
for(const [date,normal,smart] of [
  ['2026-12-23T03:59:00+01:00',7.8,3.8],
  ['2026-12-23T04:00:00+01:00',10.8,6.8],
  ['2026-12-23T12:00:00+01:00',12.8,8.8],
  ['2026-12-23T20:00:00+01:00',10.8,6.8],
  ['2026-12-27T04:59:00+01:00',7.8,3.8],
  ['2026-12-27T05:00:00+01:00',10.8,6.8]]){
    const q=evaluation({...planned,startAt:date});
    const rows=[q.best,...q.alternatives].filter(Boolean);
    assert.equal(rows.find(x=>x.kind==='direct')?.total,normal,date);
    assert.equal(rows.find(x=>x.kind==='subscription')?.total,smart,date);
}
for(const s of [{...planned,targetSoc:85},{...planned,postChargeMinutes:5},{...planned,targetSoc:null},{...planned,postChargeMinutes:null}]){
  const q=evaluation(s);
  assert.equal(q.best,null,'an uncertain congestion scenario must not rank');
  assert.equal(q.incomplete.length,2);
  assert.ok(q.incomplete.every(x=>x.incompletePricingReason==='electra_direct_congestion_unverified'));
}
const excluded=evaluation({...planned,targetSoc:90},false);
assert.equal(excluded.best?.total,6.8);
const foreign={...normalized,sourceId:'some-other-source'};
assert.equal(shell.guardElectraDirectCongestion([foreign],{targetSoc:100})[0],foreign);
const unrelated={...station,evses:[{id:'FRELCEOTHER',evseId:'FRELCEOTHER',connectors:[{id:'ac',kind:'AC',powerKw:22}]}]};
assert.equal(sessions.evaluateStation(unrelated,planned,{selectedSubscriptions:[]}).best,null);
const held=shell.guardElectraDirectCongestion(candidates,{...planned,targetSoc:90},true);
const hold=sessions.evaluateStation({...station,offers:held},{...planned,targetSoc:90},{selectedSubscriptions:selected,targetCurrency:'EUR',fxRates:{EUR:1}});
const html=shell.renderTariffs(hold,{...station,offers:held},{},selected);
assert.match(html,/Frais de congestion non vérifiés/);
console.log(JSON.stringify({actualSource:base.metadata.sourceReceipt,verifiedPDC:base.evseIds.length,standard20kWh:10.8,smart20kWh:6.8,heldAbove80:true,heldParking:true,exclusionExplicit:true,oldNoOverlap:true}));
