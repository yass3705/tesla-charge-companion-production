'use strict';
const assert=require('node:assert/strict');
const {sharedLocationKey,stationCards}=require('../v9-production-shell/bridge.js');
const dotnl=require('../runtime-overrides/assets/v9/adapters/netherlands-dotnl.js');
const sourceId='netherlands-dotnl-national';
const expected={
 'NL:EFL:62ce9bdb4fbf25847c00e495':2,
 'NL:EFL:62ceba7779bdf00aa52da7db':2,
 'NL:EFL:62cebb0a6042710825cb109d':4,
 'NL:EFL:62cebb89c2028df8e32662c6':6
};
const rate=['timeWindow','00:00','24:00','kwh','EUR',.68,0,0,0,0,0,[0,1,2,3,4,5,6],[],{}];
function make(id,count){
 const cfg=Array.from({length:count},(_,i)=>[i<2?'dotnl-'+i+'-ac-9_7':'dotnl-'+i+'-ac-11_0','DOT-NL public','AC',i<2?9.7:11,1,[rate]]);
 const ps=dotnl.normalizeRow([id,'Hotel Mennorode','Apeldoornseweg 185, 8075RJ, Elspeet',52.278978,5.805931,'E-Flux by Road',count,[0,[],[],'PARKING_LOT',[]],cfg,'2026-12-16T21:00:00Z','IN_SERVICE'],{sourceId});
 return {...ps,id:ps.canonicalId,provenance:[{sourceId,sourceStationId:id}]};
}
const wrap=(station,baseline=false)=>({station:{...station,sharedSiteKey:baseline?null:sharedLocationKey(station)}});
const samples=Object.entries(expected).map(([id,count])=>make(id,count));
const originals=structuredClone(samples);
const ungrouped=stationCards(samples.map(s=>wrap(s,true)));
assert.equal(ungrouped.length,4);
assert.equal(ungrouped.reduce((n,c)=>n+c.pointCount,0),14);
const [group,...rest]=stationCards(samples.map(s=>wrap(s)));
assert.equal(rest.length,0);
assert.equal(group.pointCount,14);
assert.equal(group.variants.length,4);
assert.equal(new Set(group.powerGroups.flatMap(g=>g.variants.flatMap(v=>v.pdcEntries.map(p=>p.id)))).size,14);
for(const v of group.variants){
 assert(v.station.offers.length===expected[v.station.sourceStationId]);
 assert(v.station.offers.every(o=>o.id.includes(v.station.sourceStationId)&&o.pricing.rules[0].pricePerKwh===.68));
 assert.equal(v.station.status.state,'available');
 assert.equal(v.station.access.parkingType,'PARKING_LOT');
}
assert.deepEqual(samples,originals);
const sample=samples[0];
assert.equal(sharedLocationKey({...sample,latitude:52.278979}),null);
assert.equal(sharedLocationKey({...sample,access:{...sample.access,parkingType:'ON_STREET'}}),null);
assert.equal(sharedLocationKey({...sample,access:{...sample.access,siteAccess:'restricted'}}),null);
assert.equal(sharedLocationKey({...sample,access:{...sample.access,parkingRestrictions:['CUSTOMERS']}}),null);
assert.equal(sharedLocationKey({...sample,evses:[sample.evses[0]]}),null);
const mismatch=structuredClone(sample);mismatch.evses[0].connectors[0].powerKw=11;
assert.equal(sharedLocationKey(mismatch),null);
const other=structuredClone(sample);other.provenance[0].sourceStationId='NL:EFL:not-reviewed';
assert.equal(sharedLocationKey(other),null);
assert.equal(sharedLocationKey({...sample,provenance:[...sample.provenance,{sourceId,sourceStationId:samples[1].sourceStationId}]}),null);
console.log('Mennorode: 4→1 display cards, 14 distinct scoped charging points, original prices and access preserved');
