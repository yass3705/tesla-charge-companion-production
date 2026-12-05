import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
const require=createRequire(import.meta.url);
const {toFragments}=require('../runtime-owned/assets/v9/adapters/canonical-v9.js');
const {evaluateOffer}=require('../runtime-overrides/assets/v9/pricing-engine.js');
const {feeBreakdown}=require('../v9-production-shell/bridge.js');
const sha='ff2ace1eeb4a33f54ea0e0f11c3f46863af70b078c9c9846576cf133cae9c420';
const connector='tcc:690083b8cc9e674edad23932282fba4926ea7101b1e20e6b7fba84fa25347111';
function sample(){
 return {schemaVersion:1,source:{id:'FR:izivia_fast_fecamp_reviewed',artifactSha256:sha},
   cpos:[{id:'p',sourceOperatorId:'IZIVIA'}],stations:[{id:'s',sourceStationId:'FRIZFPFAST97',country:'FR',cpoId:'p'}],
   evses:[{id:'e',stationId:'s',cpoId:'p',officialEvseId:'FRIZFEFAST9711'}],
   connectors:[{id:connector,evseId:'e',kind:'DC',powerKw:150,plugType:'IRVE · CCS 150 kW'}],
   offers:[{id:'direct-fecamp',channel:'Direct',calculationStatus:'not_evaluated',
     scope:{evseId:'e',connectorId:connector},rawOffer:{proofSha256:sha}}]};
}
const offer=()=>toFragments(sample())[0].offers[0];
const s=(startAt='2026-12-05T08:00:00Z', energyKwh=10.1,durationMinutes=60,chargingMinutes=durationMinutes)=>({startAt,energyKwh,durationMinutes,chargingMinutes});
test('admit only the pinned McDonald’s Fécamp 150 kW CCS proof',()=>{
 assert.equal(offer().connectorIds[0],connector);
 for(const change of [x=>{x.source.artifactSha256='old';}, x=>{x.connectors[0].kind='AC';},x=>{x.stations[0].sourceStationId='FRIZFPFAST999';},
   x=>{x.evses[0].officialEvseId='FRIZFEFAST9713';},x=>{x.offers.push({...x.offers[0],id:'duplicate'});}]) {
   const x=sample();change(x);assert.equal(toFragments(x)[0].offers.length,0);
 }
});
test('both actual national CCS connectors and only those are qualified',()=>{
 const data=JSON.parse(readFileSync(new URL('./fixtures/g9-izivia-fecamp-exact-20261205.json',import.meta.url)));
 const result=toFragments(data);
 assert.equal(result.length,1);
 assert.equal(result[0].offers.length,2);
 assert.deepEqual(result[0].evses.map(x=>x.officialEvseId).sort(),['FRIZFEFAST9711','FRIZFEFAST9713']);
 const amounts=result[0].offers.map(x=>evaluateOffer(x,s()).totalEur);
 assert.deepEqual(amounts,[3.30,3.30]);
});
test('local session start, started units, 60 minutes and capped total',()=>{
 const a=offer();
 for(const [at,total] of [['07:59:59',3.85],['08:00:00',3.30],['09:59:59',3.30],['10:00:00',3.85],['14:00:00',3.30],['16:00:00',3.85]]){
   assert.equal(evaluateOffer(a,s('2026-12-05T'+at+'Z')).totalEur,total);
 }
 assert.equal(evaluateOffer(a,s(undefined,10.1,60.001)).totalEur,3.60);
 assert.equal(evaluateOffer(a,s(undefined,10.1,61.001)).totalEur,3.90);
 const max=evaluateOffer(a,s(undefined,140.01,100));
 assert.equal(max.totalEur,50);
 assert.equal(max.components.maximumSession.maximumEur,50);
 assert.equal(Math.round(feeBreakdown(max.components).reduce((n,x)=>n+x.amount,0)*100),5000);
});
test('hold totals that depend on the unverified fee clock or midnight rule',()=>{
 const a=offer(),quote=x=>evaluateOffer(a,x);
 assert.equal(quote(s(undefined,10.1,61,40)).reason,'izivia_fecamp_time_fee_clock_unverified');
 assert.equal(quote(s('2026-12-05T22:30:00Z',10.1,61)).reason,'izivia_fecamp_time_fee_midnight_unverified');
 assert.equal(quote(s('2026-12-05T22:30:00Z',10.1,55)).totalEur,3.85);
 assert.equal(quote({...s(),durationMinutes:null}).complete,false);
 assert.equal(quote({...s(),startAt:null}).complete,false);
 assert.equal(evaluateOffer({...a,connectorIds:['unknown']},s()).complete,false);
});
