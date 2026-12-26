// The candidate prices, evaluated by the engine that is online and this shell, at a real station.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import zlib from 'node:zlib';
const require=createRequire(import.meta.url);
const shell=require('../v9-production-shell/bridge.js');
const folder=process.env.ELECTRA_DEPLOYED_ENGINE_DIR;
assert.ok(folder&&path.isAbsolute(folder),'actual deployed engine modules required');
const module_=name=>require(path.join(folder,name));
const prices=module_('pricing-engine.js'),adapter=module_('adapters/direct-offers.js'),sessions=module_('session-engine.js'),national=module_('adapters/national-compact.js'),dataEngine=module_('data-engine.js');
const w={TCCV9SessionPlannerEngine:module_('session-planner-engine.js'),TCCV9SessionEngine:sessions,TCCV9StationScoreEngine:module_('station-score-engine.js')};
const payload=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const rows=JSON.parse(zlib.gunzipSync(fs.readFileSync(process.argv[3])));
const plain=code=>String(code).toUpperCase().replace(/[ *-]/g,'');

// Every new price names registered connectors of one kind at an Electra station, and each connector has one price only.
const fresh=payload.directOffers.filter(o=>o.metadata.scopePolicy==='electra_direct_energy_scope_v2'),byId=new Map(rows.map(r=>[r[0],r])),priced=new Map();
assert.ok(fresh.length>250,'prices of the last reading missing');
for(const o of fresh){
  const row=byId.get(o.metadata.panStationId);
  assert.equal(row?.[5],'ELECTRA',o.id);assert.equal(o.connectorKinds.length,1);
  const own=new Set(row[8].filter(g=>g[2]===o.connectorKinds[0]).flatMap(g=>g[6]).map(plain));
  for(const code of o.evseIds){assert.ok(own.has(plain(code)),o.id+' '+code);assert.ok(!priced.has(plain(code)),'priced twice '+code);priced.set(plain(code),o);}
}
for(const o of payload.directOffers)if(!fresh.includes(o)&&o.evseIds)assert.ok(!o.evseIds.some(code=>priced.has(plain(code))),'former price over a new one '+o.id);

// Electra Bois-d'Arcy: 22 connectors, fast and slow.
const SITE='FRELCP12954082',row=byId.get(SITE);
const [entity]=dataEngine.resolveEntities([{source:{id:'france-national',priority:{identity:100,connectors:100}},fragment:national.normalizeRow(row,{countryCode:'FR',sourceId:'france-national',schemaVersion:1,siteAccess:'conditional'})}]);
const rules=adapter.normalizePayload(payload).offerRules.filter(rule=>rule.stationIds.some(id=>id.includes(SITE))).map(rule=>({source:{id:'france-electra-direct-exact',priority:{tariff:135}},rule}));
const [actual]=dataEngine.applyOfferRules([entity],rules);
const every=actual.evses.flatMap(e=>e.pdcIds).sort(),before=JSON.stringify(actual);
assert.equal(every.length,22);
const input={startAt:'2026-12-23T22:14:00+01:00',startSoc:20,targetSoc:80,batteryCapacityKwh:75,vehicleMaxAcKw:11,vehicleMaxDcKw:250,consumptionKwhPer100Km:15,chargeEfficiency:.92,fxRates:{EUR:1},targetCurrency:'EUR'};
const lines=(change={},include=true)=>shell.variantsByPower(w,[{station:actual,route:{approachEnergyKwh:0,driveMinutes:0,distanceKm:0}}],{...input,...change},['electra-plus-smart'],{electraDirectIncludeCongestion:include});
const plan=lines();
assert.deepEqual(plan.flatMap(v=>shell.pdcEntries(v).map(p=>p.id)).sort(),every,'each connector shown once');
const unit=(line,kind)=>[line.evaluation.best,...line.evaluation.alternatives].filter(Boolean).find(x=>x.kind===kind)?.total/line.plan.effectiveSession.energyKwh;
const at=(offer,when)=>prices.evaluateOffer(adapter.directRule(offer,'FR'),{startAt:when,energyKwh:20,chargingMinutes:25,durationMinutes:25,postChargeMinutes:0,arrivalSoc:20,targetSoc:80,stationTimeZone:'Europe/Paris'}).totalEur/20;
const seen=new Set();
for(const line of plan)for(const pdc of shell.pdcEntries(line)){
  const offer=priced.get(plain(pdc.id));
  assert.ok(offer,'no new price for '+pdc.id);seen.add(line.powerLine.kind);
  const kwh=at(offer,input.startAt);
  assert.ok(kwh>.2&&kwh<1);
  assert.ok(Math.abs(unit(line,'direct')-kwh)<1e-6,pdc.id);
  assert.ok(Math.abs(unit(line,'subscription')-(kwh-.2))<1e-6,'Electra+ Smart '+pdc.id);
}
assert.deepEqual([...seen].sort(),['AC','DC']);
assert.equal(JSON.stringify(actual),before,'the station itself is never changed');
// Above 80 %, the possible congestion fee of the fast chargers shows, and can be left out.
const total=(change,include,kind)=>{const line=lines(change,include).find(v=>v.powerLine.kind===kind),q=[line.evaluation.best,...line.evaluation.alternatives].filter(Boolean).find(x=>x.kind==='direct');return q&&{...q,kwh:line.plan.effectiveSession.energyKwh};};
const high=total({targetSoc:95},true,'DC');
assert.ok(high.congestion?.feeAmount>0,JSON.stringify(high));
// Other operators keep their own prices.
const others=JSON.parse(fs.readFileSync(process.argv[4],'utf8')).directOffers.filter(o=>/^plenitude-(ac-up-to-22|dc-under-75|dc-over-75)$/.test(o.id)).map(o=>adapter.directRule(o,'FR'));
assert.ok(others.length,'published Plenitude offers present');
assert.deepEqual(shell.guardElectraDirectCongestion(others,{targetSoc:90,postChargeMinutes:90},true),others);
console.log(JSON.stringify({prices:fresh.length,connectors:priced.size,station:SITE,shownOnce:every.length,kinds:[...seen]}));
