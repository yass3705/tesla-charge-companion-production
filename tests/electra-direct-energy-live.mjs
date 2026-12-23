import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
import path from 'node:path';
import zlib from 'node:zlib';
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
const planner=require('../runtime-owned/assets/v9/session-planner-engine.js');
const score=require('../runtime-owned/assets/v9/station-score-engine.js');
const w={TCCV9SessionPlannerEngine:planner,TCCV9SessionEngine:sessions,TCCV9StationScoreEngine:score};
const retained=other.map(o=>adapter.directRule(o,'FR'));
const variantStation={...station,offers:[normalized,...retained],evses:[...station.evses,
  {id:'FRELCEAFF6',pdcIds:['FRELCEAFF6'],connectors:[{id:'type2',kind:'AC',powerKw:22}]}]};
const planInput={startAt:planned.startAt,startSoc:20,targetSoc:80,batteryCapacityKwh:75,
  vehicleMaxAcKw:11,vehicleMaxDcKw:250,consumptionKwhPer100Km:15,chargeEfficiency:.92,fxRates:{EUR:1},targetCurrency:'EUR'};
function variants(input,include){
  return shell.variantsByPower(w,[{station:variantStation,route:{approachEnergyKwh:0,driveMinutes:0,distanceKm:0}}],
    input,selected,{electraDirectIncludeCongestion:include});
}
const dc=variants(planInput,true).find(row=>row.powerLine.kind==='DC');
const ac=variants(planInput,true).find(row=>row.powerLine.kind==='AC');
assert.ok(dc&&ac,'actual per-power path');
assert.equal(dc.plan.effectiveSession.postChargeMinutes,0,'no unplug time means zero dwell by existing planner');
assert.equal(dc.plan.effectiveSession.targetSoc,80);
const dcRates=[dc.evaluation.best,...dc.evaluation.alternatives].filter(Boolean);
const energy=dc.plan.effectiveSession.energyKwh;
assert.ok(Math.abs(dcRates.find(x=>x.kind==='direct').total/energy-.54)<1e-6);
assert.ok(Math.abs(dcRates.find(x=>x.kind==='subscription').total/energy-.34)<1e-6);
assert.ok(ac.station.offers.every(x=>!x.metadata?.electraDirectCongestionUnverified),'AC retains historical-only offer');
assert.ok(dc.station.offers.filter(o=>o.kind==='subscription').every(o=>o.metadata.electraDirectCongestionUnverified===true),'marker survives Smart cloning');
const holdVariant=variants({...planInput,targetSoc:90},true).find(row=>row.powerLine.kind==='DC');
assert.equal(holdVariant.evaluation.best,null);
assert.ok(holdVariant.evaluation.incomplete.every(x=>x.incompletePricingReason==='electra_direct_congestion_unverified'));
const excludedVariant=variants({...planInput,targetSoc:90},false).find(row=>row.powerLine.kind==='DC');
assert.ok(excludedVariant.evaluation.best?.total>0);
const nullVariant=variants({...planInput,targetSoc:null},true).find(row=>row.powerLine.kind==='DC');
assert.equal(nullVariant.evaluation.best,null);
assert.ok(nullVariant.evaluation.incomplete.every(x=>x.incompletePricingReason==='electra_direct_congestion_unverified'));
assert.ok(shell.guardElectraDirectCongestion(candidates,planned,true,{startSoc:null,targetSoc:80}).every(o=>o.metadata.incompletePricingReason==='electra_direct_congestion_unverified'));
const bridgeBytes=fs.readFileSync('v9-production-shell/bridge.js','utf8');
assert.match(bridgeBytes,/const key=JSON\.stringify\(\{\.\.\.query,stationOffset:0,hasEndTime:!!input\.hasEndTime,electraDirectIncludeCongestion:include/);
const actualRows=JSON.parse(zlib.gunzipSync(fs.readFileSync(process.argv[3])));
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const dataEngine=require('../runtime-overrides/assets/v9/data-engine.js');
const actualRow=actualRows.find(s=>s[0]==='FRELCP12954082');
const actualAlias=actualRows.find(s=>s[0]==='FRELCPBDALE');
const nationalSource={id:'france-national',priority:{identity:100,connectors:100}};
const directSource={id:'france-electra-direct-exact',priority:{tariff:135}};
const fragment=row=>national.normalizeRow(row,{countryCode:'FR',sourceId:'france-national',schemaVersion:1,siteAccess:'conditional'});
const entities=dataEngine.resolveEntities([actualRow,actualAlias].map(row=>({source:nationalSource,fragment:fragment(row)})));
const ruleItems=adapter.normalizePayload(payload).offerRules.filter(rule=>
  rule.stationIds.some(id=>id.includes('FRELCP12954082')||id.includes('FRELCPBDALE'))).map(rule=>({source:directSource,rule}));
const attached=dataEngine.applyOfferRules(entities,ruleItems);
const actual=attached.find(s=>s.provenance.some(p=>p.sourceStationId==='FRELCP12954082'));
const alias=attached.find(s=>s.provenance.some(p=>p.sourceStationId==='FRELCPBDALE'));
assert.equal(actual.offers.filter(o=>o.metadata?.electraDirectCongestionUnverified).length,1);
assert.ok(alias.offers.every(o=>!o.metadata?.electraDirectCongestionUnverified),'direct marker not propagated to 10-AC legacy alias');
const originalBefore=JSON.stringify(actual);
const expectedIds=actual.evses.flatMap(e=>e.pdcIds).sort();
assert.equal(expectedIds.length,22);
const partitioned=shell.partitionElectraDirectPdcGroups(actual);
assert.equal(JSON.stringify(actual),originalBefore,'partition must not mutate station');
assert.deepEqual(partitioned.flatMap(e=>e.pdcIds).sort(),expectedIds,'no physical PDC duplication or deletion');
assert.equal(new Set(partitioned.flatMap(e=>e.pdcIds)).size,22);
assert.equal(partitioned.filter(e=>e.connectors[0].powerKw===400).flatMap(e=>e.pdcIds).length,12);
assert.equal(partitioned.filter(e=>e.connectors[0].powerKw===600).length,1,'unchanged full-group coverage');
for(const part of partitioned){
  const original=actual.evses.find(e=>part.id===e.id||part.id.startsWith(e.id+':edirect:'));
  assert.ok(original);assert.deepEqual(part.connectors,original.connectors,'connector identity preserved');
}
const scopedActual=shell.variantsByPower(w,[{station:actual,route:{approachEnergyKwh:0,driveMinutes:0,distanceKm:0}}],
  planInput,selected,{electraDirectIncludeCongestion:true});
const fresh400=scopedActual.find(row=>row.powerLine.powerKw===400&&row.station.offers.some(o=>o.metadata?.electraDirectCongestionUnverified));
const old400=scopedActual.find(row=>row.powerLine.powerKw===400&&!row.station.offers.some(o=>o.metadata?.electraDirectCongestionUnverified));
const fresh600=scopedActual.find(row=>row.powerLine.powerKw===600);
assert.ok(fresh400&&old400&&fresh600,'actual grouped config must partition old and newly priced PDCs');
assert.equal(shell.pdcEntries(fresh400).length,11);
assert.deepEqual(shell.pdcEntries(old400).map(x=>x.id),['FRELCEQBQD']);
assert.equal(shell.pdcEntries(fresh600).length,6);
assert.deepEqual(scopedActual.flatMap(row=>shell.pdcEntries(row).map(x=>x.id)).sort(),expectedIds);
for(const row of [fresh400,fresh600]){
  const evaluated=[row.evaluation.best,...row.evaluation.alternatives].filter(Boolean);
  assert.ok(Math.abs(evaluated.find(x=>x.kind==='direct').total/row.plan.effectiveSession.energyKwh-.54)<1e-6);
  assert.ok(Math.abs(evaluated.find(x=>x.kind==='subscription').total/row.plan.effectiveSession.energyKwh-.34)<1e-6);
}
const unrelatedOffer={id:'qc-other',provider:'Electroverse',kind:'emsp',sourceId:'other',evseIds:['FRELCE99GL','FRELCEQBQD'],pricing:{type:'kwh',pricePerKwh:.66},currency:'EUR'};
const withOther={...actual,offers:[...actual.offers,unrelatedOffer]};
const otherBefore=JSON.stringify(unrelatedOffer);
const withOtherVariants=shell.variantsByPower(w,[{station:withOther,route:{approachEnergyKwh:0,driveMinutes:0,distanceKm:0}}],
  planInput,selected,{electraDirectIncludeCongestion:true});
assert.equal(JSON.stringify(unrelatedOffer),otherBefore);
assert.deepEqual(withOtherVariants.filter(row=>row.station.offers.some(o=>o.id==='qc-other')).flatMap(row=>shell.pdcEntries(row).map(x=>x.id)).sort(),
  actual.evses.find(e=>e.connectors[0].powerKw===400).pdcIds.sort(),
  'independent channel grouping must retain its prior group-level coverage');
const plcFile=process.argv[4];
const plcDoc=JSON.parse(fs.readFileSync(plcFile,'utf8'));
const plc=plcDoc.directOffers.filter(o=>/^plenitude-(ac-up-to-22|dc-under-75|dc-over-75)$/.test(o.id));
assert.ok(plc.length,'actual signed canonical Plenitude offers present');
const plcGuarded=plc.map(o=>adapter.directRule(o,'FR'));
const plcBefore=JSON.stringify(plcGuarded);
const plcAfter=shell.guardElectraDirectCongestion(plcGuarded,{...planned,targetSoc:90,postChargeMinutes:90},true);
assert.equal(JSON.stringify(plcAfter),plcBefore,'Electra-specific guard must not touch actual Plenitude canonical offers');
assert.ok(plcAfter.every((o,i)=>o===plcGuarded[i]));
for(const offer of plcGuarded){
  const scenario={...planned,chargingMinutes:30,durationMinutes:120,postChargeMinutes:90,postChargeStartAt:'2026-12-23T12:30:00Z'};
  const before=prices.evaluateOffer(offer,scenario);
  const after=prices.evaluateOffer(shell.guardElectraDirectCongestion([offer],scenario,true)[0],scenario);
  assert.deepEqual(after,before,'actual Plenitude monetary calculation unchanged');
}
const foreign={...normalized,sourceId:'some-other-source'};
assert.equal(shell.guardElectraDirectCongestion([foreign],{targetSoc:100})[0],foreign);
const unrelated={...station,evses:[{id:'FRELCEOTHER',evseId:'FRELCEOTHER',connectors:[{id:'ac',kind:'AC',powerKw:22}]}]};
assert.equal(sessions.evaluateStation(unrelated,planned,{selectedSubscriptions:[]}).best,null);
const held=shell.guardElectraDirectCongestion(candidates,{...planned,targetSoc:90},true);
const hold=sessions.evaluateStation({...station,offers:held},{...planned,targetSoc:90},{selectedSubscriptions:selected,targetCurrency:'EUR',fxRates:{EUR:1}});
const html=shell.renderTariffs(hold,{...station,offers:held},{},selected);
assert.match(html,/Frais de congestion non vérifiés/);
console.log(JSON.stringify({actualSource:base.metadata.sourceReceipt,verifiedPDC:base.evseIds.length,standard20kWh:10.8,smart20kWh:6.8,heldAbove80:true,heldParking:true,exclusionExplicit:true,oldNoOverlap:true,actualVariantFlow:true,actualNationalPdcPartition:true,actualPlenitudeUnchanged:plc.length,plannerEnergy:energy,actualDirectTotal:dcRates.find(x=>x.kind==='direct').total,actualSmartTotal:dcRates.find(x=>x.kind==='subscription').total}));
