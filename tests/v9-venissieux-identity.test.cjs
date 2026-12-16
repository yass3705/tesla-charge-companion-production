const assert=require('node:assert/strict');
const {stationCards,venissieuxPair}=require('../v9-production-shell/bridge.js');
// Hash-checked live FR tile t_91_9, public revision 2c6c83cf0ce72def2e52007a558e97c297072fe6.
const fixture=[["FRALLPEVCARSVNISX","VENISSIEUX","Carrefour Venissieux, 136 Boulevard Joliot Curie, 69200 Venissieux, 69259",45.71575,4.87724,"ALLEGO",10,[[0,"00:00","24:00"],[1,"00:00","24:00"],[2,"00:00","24:00"],[3,"00:00","24:00"],[4,"00:00","24:00"],[5,"00:00","24:00"],[6,"00:00","24:00"]],[["irve-0-ac-22","IRVE · EF 22 kW","AC",22,4,[],["FRALLEGO9005491","FRALLEGO9005492","FRALLEGO9005551","FRALLEGO9005552"]],["irve-1-ac-22","IRVE · Type 2 22 kW","AC",22,4,[],["FRALLEGO9005491","FRALLEGO9005492","FRALLEGO9005551","FRALLEGO9005552"]],["irve-2-dc-150","IRVE · CCS 150 kW","DC",150,2,[],["FRALLEGO9002501","FRALLEGO9002503"]],["irve-3-dc-300","IRVE · CCS 300 kW","DC",300,4,[],["FRALLEGO9002131","FRALLEGO9002132","FRALLEGO9002141","FRALLEGO9002142"]]],"2026-03-05","EV Cars"],["FREVCP000165","Carrefour Energies - Vénissieux","136 Boulevard Joliot Curie_Bp 75, 69259",45.71582,4.8773,"ALLEGO",11,[[0,"00:00","24:00"],[1,"00:00","24:00"],[2,"00:00","24:00"],[3,"00:00","24:00"],[4,"00:00","24:00"],[5,"00:00","24:00"],[6,"00:00","24:00"]],[["irve-0-ac-22","IRVE · EF 22 kW","AC",22,4,[],["FREVCE9005491","FREVCE9005492","FREVCE9005551","FREVCE9005552"]],["irve-1-ac-22","IRVE · Type 2 22 kW","AC",22,4,[],["FREVCE9005491","FREVCE9005492","FREVCE9005551","FREVCE9005552"]],["irve-2-dc-50","IRVE · CCS 50 kW","DC",50,1,[],["FREVCE9002502"]],["irve-3-dc-150","IRVE · CCS 150 kW","DC",150,2,[],["FREVCE9002501","FREVCE9002503"]],["irve-4-dc-300","IRVE · CCS 300 kW","DC",300,4,[],["FREVCE9002131","FREVCE9002132","FREVCE9002141","FREVCE9002142"]]],"2026-12-10","EV Cars"]];
const stations=fixture.map((r,i)=>({id:'station-'+i,countryCode:'FR',sourceStationId:r[0],name:r[1],address:r[2],
 latitude:r[3],longitude:r[4],physicalOperator:{name:r[5]},access:{kind:'public'},
 evses:r[8].map(e=>({id:e[0],pdcIds:e[6],connectors:[{id:e[0]+':connector',kind:e[2],powerKw:e[3]}]}))}));
const pair=venissieuxPair(stations.map(station=>({station})));
assert.deepEqual(pair,{old:'station-0',current:'station-1'});
const powerRows=stations.flatMap((s,source)=>s.evses.map(evse=>({station:{...s,evses:[evse]},powerLine:{
 kind:evse.connectors[0].kind,powerKw:evse.connectors[0].powerKw},evaluation:{witness:source+'|'+evse.id}})));
const cards=stationCards(powerRows,[],false,true,pair);
assert.equal(cards.length,1);
const [card]=cards;
assert.equal(card.station.id,pair.current);
assert.equal(card.pointCount,11);
assert.deepEqual(new Set(card.zoneIds),new Set(['station-0','station-1']));
assert.deepEqual(new Set(card.station.evses.flatMap(e=>e.pdcIds)),new Set(fixture[1][8].flatMap(e=>e[6])));
const fifty=card.powerGroups.find(g=>g.powerKw===50);
assert.equal(fifty.pointCount,1);
assert.deepEqual(fifty.variants.map(r=>[r.station.id,r.pdcEntries[0].id,r.evaluation.witness]),
 [[pair.current,'FREVCE9002502','1|irve-2-dc-50']]);
const old=card.powerGroups.find(g=>g.powerKw===150).variants.find(v=>v.station.id===pair.old);
assert.deepEqual(old.station.evses[0].pdcIds,['FRALLEGO9002501','FRALLEGO9002503']);
assert.deepEqual(old.pdcEntries.map(x=>x.id),['FREVCE9002501','FREVCE9002503']);
assert.equal(old.evaluation.witness,'0|irve-2-dc-150');
assert.deepEqual(new Set(card.variants.map(x=>x.evaluation)),new Set(powerRows.map(x=>x.evaluation)));
assert.equal(venissieuxPair([{station:stations[0]}]),null);
assert.equal(venissieuxPair([{station:{...stations[0],longitude:4.87725}},{station:stations[1]}]),null);
const mismatch=structuredClone(stations);
mismatch[0].evses[0].connectors[0].powerKw=11;
assert.equal(venissieuxPair(mismatch.map(station=>({station}))),null);
assert.equal(stationCards(powerRows).length,2);
console.log('Vénissieux exact two-record display: 11 PDC, 50kW current-only, raw tariffs and identities preserved');

const pricedRows=powerRows.map(row=>row.station.id===pair.old&&row.powerLine.powerKw===150?
 {...row,evaluation:{best:{offerId:'prior-150-only',kind:'direct',total:11,currency:'EUR',result:{complete:true}}}}:row);
const [priced]=stationCards(pricedRows,[],false,true,pair);
assert.equal(priced.bestChoice.item.offerId,'prior-150-only');
assert.equal(priced.bestChoice.station.id,pair.old);
assert.deepEqual(priced.bestChoice.station.evses.flatMap(e=>e.pdcIds),['FRALLEGO9002501','FRALLEGO9002503']);
assert.ok(priced.powerGroups.find(g=>g.powerKw===50).variants.every(r=>!r.evaluation.best));
assert.ok(priced.powerGroups.find(g=>g.powerKw===150).variants.filter(r=>r.station.id===pair.current).every(r=>!r.evaluation.best));
