#!/usr/bin/env node
const fs=require('node:fs');
const assert=require('node:assert/strict');
const adapter=require('../runtime-overrides/assets/v9/adapters/uk-open-feeds.js');
const {before,after,sampleChanges}=JSON.parse(fs.readFileSync(0,'utf8'));
const id='uk-connected-kerb-guest-direct';
const old=adapter.normalizePayload(before,{sourceId:id}),next=adapter.normalizePayload(after,{sourceId:id});
const strip=s=>{const {status,updatedAt,evses,...rest}=s;return {...rest,evses:evses.map(({status,...e})=>e)}};
assert.deepEqual(old.map(strip),next.map(strip),'adapter altered station/EVSE, power, access or price scope');
const map=new Map(next.map(s=>[s.sourceStationId,s]));
let n=0,statusChanged=0;
const raw=new Map(after.sources[0].locations.map(s=>[s.id,s]));
const state=v=>v==='AVAILABLE'?'available':['OUTOFORDER','INOPERATIVE','REMOVED'].includes(v)?'out_of_service':'unknown';
for(const [i,s] of old.entries()){
 const t=next[i]; n+=s.offers.length;
 const rawStation=raw.get(t.sourceStationId.replace(/^CK0:/,''));
 for(const [j,e] of s.evses.entries()){
   const nextEvse=t.evses[j];
   assert.equal(nextEvse.status,state(rawStation.evses[j].status),'deployed adapter status differs from input');
   if(e.status!==nextEvse.status)statusChanged++;
 }
}
for(const a of sampleChanges){
 const site=map.get('CK0:'+a.site);
 const e=site.evses.find(e=>e.id===a.evse);
 assert.equal(e.status,state(a.new),'deployed adapter did not expose changed EVSE status');
 assert.ok(e.connectors.some(c=>c.id===a.connector));
}
console.log(JSON.stringify({stations:next.length,preservedOffers:n,changedRuntimeEvseStatuses:statusChanged}));
