import assert from 'node:assert/strict';
import {createRequire} from 'node:module';

const require=createRequire(import.meta.url);
const ui=require('../v9-production-shell/bridge.js');

const offer=(id,kind,provider,total,extra={})=>({
  offerId:id,kind,provider,total,currency:'EUR',targetCurrency:'EUR',comparable:total!=null,
  result:{complete:total!=null,totalEur:total,...(total==null?{reason:'unknown_component'}:{})},...extra
});
function variant(stationId,pdcId,powerKw,kind='DC',items=[],extra={}){
  const evse={id:'EVSE-'+pdcId,pdcIds:[pdcId],connectors:[{id:'CON-'+pdcId,kind,powerKw}],status:{state:'available'}};
  const station={id:stationId,countryCode:'FR',name:'Station '+stationId,address:'1 rue du test',
    physicalOperator:{name:'CPO'},latitude:48.1,longitude:2.1,evses:[evse],
    offers:items.map(item=>({id:item.offerId,pricing:{type:'simple',pricePerKwh:(item.total||0)/10},sourceId:'test-source'}))};
  const priced=items.find(item=>item.total!=null);
  return{station,powerLine:{kind,powerKw,count:1},displayPowerKw:powerKw,
    evaluation:{best:priced||null,alternatives:items.filter(item=>item!==priced&&item.total!=null),
      incomplete:items.filter(item=>item.total==null)},distanceKm:2,total:priced?.total??null,...extra};
}
const area={displayFxRates:{EUR:1},selectedSubscriptions:[]};
const direct=(id,total)=>offer(id,'direct','CPO',total);
const electra=(id,total)=>offer(id,'roaming','Electra',total);
const electroverse=(id,total)=>offer(id,'roaming','Electroverse',total);

// One station identity yields one card, regardless of the number of powers.
const single=ui.stationCards([variant('one','PDC-1',22,'AC',[direct('d1',4)])]);
assert.equal(single.length,1);
assert.equal(single[0].pointCount,1);
assert.deepEqual(single[0].powerGroups.map(group=>[group.kind,group.powerKw,group.pointCount]),[['AC',22,1]]);
const mixed=ui.stationCards([
  variant('multi','PDC-A',22,'AC',[direct('d2',5)]),
  variant('multi','PDC-B',50,'DC',[direct('d3',8)]),
  variant('multi','PDC-C',150,'DC',[direct('d4',10)])
]);
assert.equal(mixed.length,1);
assert.equal(mixed[0].pointCount,3);
assert.deepEqual(mixed[0].powerGroups.map(group=>group.powerKw),[22,50,150]);
const mixedHtml=ui.renderStationCard(mixed[0],0,area);
assert.equal((mixedHtml.match(/class="v9-power-group"/g)||[]).length,3);
assert.equal((mixedHtml.match(/class="v9-pdc-detail"/g)||[]).length,3);
for(const id of ['PDC-A','PDC-B','PDC-C'])assert.match(mixedHtml,new RegExp(id));
for(const price of ['5,00 €','8,00 €','10,00 €'])assert.match(mixedHtml,new RegExp(price));

// Equal power never makes distinct PDC offers interchangeable.
const samePower=ui.stationCards([
  variant('same','PDC-D',150,'DC',[direct('d5',5),electra('e5',7),electroverse('v5',9)]),
  variant('same','PDC-E',150,'DC',[direct('d6',6),electra('e6',8),electroverse('v6',10)])
])[0];
assert.equal(samePower.powerGroups.length,1);
assert.equal(samePower.powerGroups[0].pointCount,2);
assert.equal(samePower.bestChoice.pdc.id,'PDC-D');
assert.equal(samePower.total,5);
assert.equal(ui.powerLaneSummary(samePower.powerGroups[0],'direct',{EUR:1}),'Tarifs selon PDC · voir détails');
const sameHtml=ui.renderStationCard(samePower,0,area);
assert.equal((sameHtml.match(/class="v9-pdc-detail"/g)||[]).length,2);
for(const label of ['Direct','Electra','Electroverse'])assert.match(sameHtml,new RegExp('data-v9-lane-label="'+label+'"'));
for(const price of ['5,00 €','6,00 €','7,00 €','8,00 €','9,00 €','10,00 €'])assert.match(sameHtml,new RegExp(price));
assert.equal((sameHtml.match(/class="v9-tariff-row/g)||[]).length,6);
const dualConnector=ui.stationCards([
  variant('dual','PDC-DUAL',22,'AC',[direct('ef',4)]),
  variant('dual','PDC-DUAL',22,'AC',[direct('type2',5)])
])[0];
assert.equal(dualConnector.pointCount,1);
assert.equal(dualConnector.powerGroups[0].pointCount,1);
const dualHtml=ui.renderStationCard(dualConnector,0,area);
assert.equal((dualHtml.match(/class="v9-pdc-detail"/g)||[]).length,1);
assert.match(dualHtml,/4,00 €/);
assert.match(dualHtml,/5,00 €/);

const missing=ui.stationCards([variant('missing','PDC-M',22,'AC')])[0];
assert.equal(missing.total,null);
assert.match(ui.renderStationCard(missing,0,area),/Prix non disponible/);
const ambiguous=ui.stationCards([variant('ambiguous','PDC-X',22,'AC',[
  offer('d-unknown','direct','CPO',null,{result:{complete:false,reason:'ambiguous_tariff'}})
])])[0];
assert.equal(ambiguous.total,null);
assert.match(ui.renderStationCard(ambiguous,0,area),/Tarif incalculable/);

const cheaper=variant('cheap','PDC-cheap',150,'DC',[direct('cheap',3)]);
const dearer=variant('dear','PDC-dear',150,'DC',[direct('dear',9)]);
assert.deepEqual(ui.rankRows(ui.stationCards([dearer,cheaper]),'price').map(card=>card.station.id),['cheap','dear']);
assert.equal(ui.rankRows(ui.stationCards([dearer,cheaper,variant('free','PDC-F',150)]),'price').at(-1).station.id,'free',
  'missing is never ranked as zero');
const changedScenario=[variant('dear','PDC-dear',150,'DC',[direct('dear-next',2)]),
  variant('cheap','PDC-cheap',150,'DC',[direct('cheap-next',7)])];
assert.deepEqual(ui.rankRows(ui.stationCards(changedScenario),'price').map(card=>card.station.id),['dear','cheap']);
const modeA=ui.stationCards([
  variant('mode-a','PDC-slow',22,'AC',[offer('slow','direct','CPO',3,{costPerRecoveredKm:.5})],{score:{totalTimeMinutes:70}}),
  variant('mode-a','PDC-fast',150,'DC',[offer('fast','direct','CPO',9,{costPerRecoveredKm:.1})],{score:{totalTimeMinutes:20}})
])[0];
const modeB=ui.stationCards([
  variant('mode-b','PDC-medium',50,'DC',[offer('medium','direct','CPO',5,{costPerRecoveredKm:.2})],{score:{totalTimeMinutes:40}})
])[0];
assert.equal(modeA.total,3,'card summary keeps the cheapest eligible choice');
assert.equal(ui.rankRows([modeB,modeA],'totalTime')[0].station.id,'mode-a',
  'total-time ranking still examines the faster PDC');
assert.equal(ui.rankRows([modeB,modeA],'costPerKm')[0].station.id,'mode-a',
  'cost-per-km ranking still examines all PDCs');

const tesla=variant('tesla-site','unused',250,'DC',[direct('tesla',12)]);
tesla.station.physicalOperator.name='Tesla';
tesla.station.evses=[{id:'TESLA-EVSE',stalls:8,connectors:[{kind:'DC',powerKw:250}]}];
const teslaCard=ui.stationCards([tesla])[0];
assert.equal(teslaCard.pointCount,8);
assert.equal(teslaCard.powerGroups[0].pointCount,8);
assert.match(ui.renderStationCard(teslaCard,0,area),/identifiant individuel non fourni/);

// Realistic production-shaped variants: a physical station has multiple EVSE,
// and upstream power variants carry subsets of its complete inventory.
const multiInventory={id:'shared-inventory',countryCode:'FR',name:'Multi EVSE',address:'Test',
  latitude:48.1,longitude:2.1,physicalOperator:{name:'CPO'},evses:[
    {id:'EVSE-AC',pdcIds:['PDC-AC'],connectors:[{id:'AC-22',kind:'AC',powerKw:22}]},
    {id:'EVSE-DC',pdcIds:['PDC-DC'],connectors:[{id:'DC-150',kind:'DC',powerKw:150}]}
  ]};
const acScoped=variant('shared-inventory','PDC-AC',22,'AC',[direct('only-ac',2)]);
const dcScoped=variant('shared-inventory','PDC-DC',150,'DC',[direct('only-dc',9)]);
acScoped.station={...multiInventory,evses:[multiInventory.evses[0]]};
dcScoped.station={...multiInventory,evses:[multiInventory.evses[1]]};
const completeCard=ui.stationCards([acScoped,dcScoped])[0];
assert.equal(completeCard.station.evses.length,2,'best-price selection must retain all station EVSE');
assert.equal(completeCard.pointCount,2);
assert.equal(completeCard.powerGroups.length,2);
assert.deepEqual(completeCard.powerGroups.map(group=>group.pointCount),[1,1]);
assert.equal(completeCard.bestChoice.pdc.id,'PDC-AC');
assert.deepEqual(completeCard.powerGroups.map(group=>group.variants[0].pdcEntries.map(pdc=>pdc.id)),
  [['PDC-AC'],['PDC-DC']],'power variants must never inherit other-power PDCs');
const completeHtml=ui.renderStationCard(completeCard,0,area);
assert.equal((completeHtml.match(/class="v9-pdc-detail"/g)||[]).length,2);
assert.match(completeHtml,/2,00 €/);
assert.match(completeHtml,/9,00 €/);

// Identical names and coordinates must never merge unrelated station identities.
const samePlace=[variant('physical-a','PDC-11',22),variant('physical-b','PDC-12',22)];
assert.equal(ui.stationCards(samePlace).length,2);
console.log('V9 station cards Lot 1 OK');

// Exact Bilbao duplicates are display-only: the priced and unpriced record remain distinct.
{
  const variants=[], stations=[];
  const pointIds=["ES*PWY*EL0110*01*01","ES*PWY*EL0110*01*02","ES*PWY*EL0110*02*01","ES*PWY*EL0110*02*02"];
  const stationIds=["156e235b-94c4-4781-8540-79a3201c6df8","fece9215-dc74-49e3-80b8-b51bd143d7e8"];
  for(const [i,sourceStationId] of stationIds.entries()){
    const id='ES:national:'+sourceStationId;
    const rows=pointIds.map((p,j)=>variant(id,p,j<2?22:100,j<2?'AC':'DC',
      i===1&&j<2?[direct('Bilbao-original-'+j,25.20)]:[])).map((row,j)=>({...row,station:{...row.station,evses:row.station.evses.map(evse=>({...evse,id:pointIds[j],pdcIds:undefined}))}}));
    const station={...rows[0].station,countryCode:'ES',name:'Powy Spain Hotel ABBA Euskalduna, Bilbao',address:'Ventosa Bidea 34',
      latitude:43.265143,longitude:-2.948088,physicalOperator:{name:'Powy'},
      access:{kind:'unknown',schedule:[{day:0,open:'00:00',close:'24:00'}]},
      provenance:[{sourceId:'spain-reve',sourceStationId}],evses:rows.flatMap(row=>row.station.evses)};
    stations.push(station);
    for(const row of rows)variants.push({...row,station:{...station,evses:row.station.evses,offers:row.station.offers,sharedSiteKey:ui.sharedLocationKey(station)}});
  }
  assert.ok(ui.sharedLocationKey(stations[0]));
  const baseline=ui.stationCards(variants.map(row=>({...row,station:{...row.station,sharedSiteKey:null}})));
  assert.deepEqual(baseline.map(card=>[card.pointCount,card.bestChoice?.total??null]),[[4,null],[4,25.20]]);
  const combined=ui.stationCards(variants);
  assert.deepEqual(combined.map(card=>[card.pointCount,card.bestChoice?.total]),[[4,25.20]]);
  const card=combined[0];
  assert.deepEqual(card.zoneIds,stations.map(s=>s.id));
  assert.deepEqual(card.powerGroups.map(group=>[group.kind,group.powerKw,group.pointCount]),[['AC',22,2],['DC',100,2]]);
  assert.ok(card.variants.filter(row=>row.station.id===stations[0].id).every(row=>row.station.offers.length===0));
  assert.ok(card.rankingChoices.every(choice=>choice.row.station.id===stations[1].id));
  for(const changed of [{address:'Ventosa Bidea 35'},{longitude:-2.948089},{provenance:[{sourceId:'spain-reve',sourceStationId:'different-site'}]},
      {evses:stations[0].evses.slice(0,3)},{evses:stations[0].evses.map((evse,n)=>n===0?{...evse,connectors:[{...evse.connectors[0],powerKw:11}]}:evse)}]){
    assert.equal(ui.sharedLocationKey({...stations[0],...changed}),null);
  }
  assert.notEqual(ui.sharedLocationKey({...stations[0],access:{...stations[0].access,schedule:[]}}),ui.sharedLocationKey(stations[1]));
  console.log('Bilbao exact duplicate: one display card, four PDC, independent original quote scopes');
}
