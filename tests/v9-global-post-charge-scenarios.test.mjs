import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const require=createRequire(import.meta.url),mod=name=>require('../runtime-owned/assets/v9/'+name+'.js');
const shell=require('../v9-production-shell/bridge.js');
const runtime={TCCV9OfferEngine:mod('offer-engine'),TCCV9PricingEngine:require('../runtime-overrides/assets/v9/pricing-engine.js')};
runInNewContext(readFileSync(new URL('../runtime-overrides/assets/v9/session-engine.js',import.meta.url),'utf8'),runtime);
const uncertain=new Set([20,21,250,320]);
const fragments=Array.from({length:321},(_,i)=>{
 const evse='FR*ABC*E'+i,connector='plug-'+i;
 return {canonicalId:'FR:fixture:'+i,countryCode:'FR',name:'Lieu '+i,latitude:48+i*.0001,longitude:2,
  physicalOperator:{id:'fixture',name:'Fixture'},evses:[{id:evse,connectors:[{id:connector,kind:'DC',powerKw:150}]}],
  offers:[{id:'direct-'+i,kind:'direct',provider:'Fixture',currency:'EUR',evseIds:[evse],verifiedScope:'exact_evse',
   pricing:{type:'kwh',pricePerKwh:.2+i/1000,...(uncertain.has(i)?{postChargeFeeUnknown:true}:{})}}]};
});
fragments[21].offers[0].metadata={tariffAmbiguous:true};
fragments[250].offers.push({...fragments[250].offers[0],id:'electroverse-250',kind:'emsp',provider:'Electroverse'});
const engine=mod('runtime-engine').createEngine({registry:{sources:[{id:'fixture',countries:['FR'],active:true}]},loaders:{fixture:async()=>fragments}});
const w={resolveOrigin:async()=>({lat:48,lon:2}),sessionStorage:{getItem:()=> 'FR'},localStorage:{getItem:()=>null},
 TCCV9SessionPlannerEngine:mod('session-planner-engine'),TCCV9SessionEngine:runtime.TCCV9SessionEngine,TCCV9StationScoreEngine:mod('station-score-engine')};
const input={originText:'fixture',radiusKm:100,startSoc:20,targetSoc:80,startAt:'2026-10-26T12:00:00Z',disconnectAt:'2026-10-26T14:00:00Z'};
const cfg={mode:'candidate',engineScopeCountries:['FR']};
const first=await shell.executeV9(w,engine,cfg,input),board=first.area.scenarioBoard;
const reviews=[...board.reviews.values()];
assert.equal(reviews.length,4,JSON.stringify(reviews.map(r=>r.key)));
assert.ok(!reviews.some(r=>r.report.stationId==='FR:fixture:21'),'uncertain base cannot take a rank');
assert.ok(reviews.some(r=>r.report.stationId==='FR:fixture:320'),'include offers beyond first station page');
assert.ok(first.rows.every(r=>r.station.id!=='FR:fixture:320'));
const [direct,emsp]=reviews.filter(r=>r.report.stationId==='FR:fixture:250');
assert.notEqual(direct.key,emsp.key);
const baseline=first.area.mapRankingRows.map(r=>[r.station.id,r.total,r.costPerKm]);
assert.equal(baseline.filter(([,total])=>Number.isFinite(total)).length,317);
const state={include:false},result=runtime.TCCV9SessionEngine.simulatePostChargeScenario(direct.context,state);
board.assumptions.set(direct.key,{state,result});
const ranked=shell.sortScenarioRows(shell.scenarioRows(board));
assert.deepEqual(ranked.estimated.map(r=>r.key),[direct.key]);
assert.ok(ranked.pending.some(r=>r.key===emsp.key),'different offer and channel kept independent');
assert.deepEqual(first.area.mapRankingRows.map(r=>[r.station.id,r.total,r.costPerKm]),baseline);
const page=await shell.executeV9(w,engine,cfg,{...input,stationOffset:160});
assert.equal(page.area.scenarioBoard,board);
assert.equal(page.area.scenarioBoard.assumptions.get(direct.key).state.include,false);
const resort=await shell.executeV9(w,engine,cfg,{...input,rankingMode:'distance'});
assert.equal(resort.area.scenarioBoard,board);
const changed=await shell.executeV9(w,engine,cfg,{...input,disconnectAt:'2026-10-26T15:00:00Z'});
assert.notEqual(changed.area.scenarioBoard,board);
assert.equal(changed.area.scenarioBoard.assumptions.size,0);
const durationless=await shell.executeV9(w,engine,cfg,{...input,disconnectAt:undefined});
assert.equal(durationless.area.scenarioBoard.reviews.size,0,'no after-charge assumption when user leaves at charge end');
console.log('Full-search scope, verified ranking isolation, navigation persistence and invalidation PASS');
