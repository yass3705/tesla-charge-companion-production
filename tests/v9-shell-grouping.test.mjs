import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { groupRows, rankRows, rowsFromArea, subscriptionOptionsForArea, stationDisplayName } = require('../v9-production-shell/bridge.js');

assert.equal(stationDisplayName({name:'LFR3148EVCP01',address:"Rue de l'Aérostation Maritime, 78210, SAINT CYR L'ECOLE, 78545",physicalOperator:{name:'Lidl France'}}),"Lidl France · Rue de l'Aérostation Maritime");
assert.equal(stationDisplayName({name:'LFR3148EVCP01',physicalOperator:{name:'Lidl France'}}),'LFR3148EVCP01','without a verified address keep the technical name');
assert.equal(stationDisplayName({name:'Electra Vélizy',address:'1 Avenue',physicalOperator:{name:'Electra'}}),'Electra Vélizy');

const emptyFrancePlans=subscriptionOptionsForArea({stations:[]},'FR');
assert.equal(emptyFrancePlans.length,0,'no subscription can be claimed to be available without a station in radius');
const francePlans=subscriptionOptionsForArea({stations:[{physicalOperator:{id:'electra',name:'Electra'},offers:[]}]},'FR');
assert.deepEqual(francePlans.filter(row=>row.id.startsWith('electra-plus-')).map(row=>[row.id,row.monthlyFeeEur]),
  [['electra-plus-essential',1.99],['electra-plus-smart',4.99]]);
assert.equal(subscriptionOptionsForArea({stations:[]},'CH').some(row=>row.id.startsWith('electra-plus-')),false);

function row(id, powerKw, cpo = 'IZIVIA', name = 'INTERMARCHE - DOLE') {
  const point = `FROTHEOTHR686${id}`;
  return {
    station: {
      id, countryCode: 'FR', name, address: '9 RUE LEON BEL 39100 DOLE',
      latitude: 47.10925, longitude: 5.51026, physicalOperator: { name: cpo },
      evses: [
        { id: `ef-${id}`, pdcIds: [point], connectors: [{ powerKw }] },
        { id: `type2-${id}`, pdcIds: [point], connectors: [{ powerKw }] },
      ],
    },
    total: 5, distanceKm: 2,
  };
}

// IDs, location, operator and dual EF/Type 2 sockets from the pinned national tile.
const doleIds = ['FROTHPOTHR686101', ...Array.from({ length: 9 }, (_, i) => `FROTHPOTHR686${i + 1}1`)];
const dole = doleIds.map(id => {
  const entry = row(id, 22);
  for (const evse of entry.station.evses) evse.pdcIds = [id.replace('FROTHP', 'FROTHE')];
  return entry;
});
const grouped = groupRows(dole);
assert.equal(grouped.length, 1, 'Intermarché Dole should have one 22 kW result row');
assert.equal(grouped[0].pointCount, 10, 'two connector types must not double-count a charge point');
assert.equal(rankRows(grouped, 'balanced', 20).length, 1, 'the rendered result list must retain one Dole row');

const otherSite = row('other-site', 22, 'IZIVIA', 'OTHER SITE');
otherSite.station.address = 'OTHER ADDRESS';
const mixed = groupRows([...dole, row('fast', 50), row('other-cpo', 22, 'Other CPO'), otherSite]);
assert.equal(mixed.length, 4, 'power, operator, and station identity must stay separate');
assert.equal(mixed.find(x => x.station.id === 'fast').pointCount, 1);

const lully = row('lully', 22.1, 'Electric 55 Charging', 'PLACE LULLY');
lully.station.address = '12 PLACE JEAN BAPTISTE LULLY';
lully.station.evses = [
  { id: 'low', pdcIds: ['p1', 'p2', 'p3'], connectors: [{ id: 'low-connector', powerKw: 7.4 }] },
  { id: 'high', pdcIds: ['p4'], connectors: [{ id: 'high-connector', powerKw: 22.1 }] },
];
lully.evaluation = { chargingConnectorId: 'high-connector', best: { total: 5, result:{complete:true} } };
const mixedPowers = groupRows([lully]);
assert.equal(mixedPowers.length, 2);
assert.equal(mixedPowers.find(x => x.displayPowerKw === 7.4).pointCount, 3);
assert.equal(mixedPowers.find(x => x.displayPowerKw === 22.1).pointCount, 1);
assert.equal(mixedPowers.find(x => x.displayPowerKw === 7.4).total, null, 'price for 22.1 kW must not appear on 7.4 kW row');

const electra = row('bois-d-arcy', 600, 'ELECTRA', "Bois-d'Arcy - E.Leclerc");
electra.station.evses = [
  { id: 'ac', connectors: [{ id: 'ac', kind: 'AC', powerKw: 22 }] },
  { id: 'dc100', connectors: [{ id: 'dc100', kind: 'DC', powerKw: 100 }] },
  { id: 'dc400', connectors: [{ id: 'dc400', kind: 'DC', powerKw: 400 }] },
  { id: 'dc600', connectors: [{ id: 'dc600', kind: 'DC', powerKw: 600 }] },
];
electra.station.offers = [{ id: 'electra-direct', connectorKinds: ['DC'], metadata: { energyOnly: true } }];
electra.evaluation = { chargingConnectorId: 'dc600', best: { offerId: 'electra-direct', total: 4.9, provider: 'Electra direct', result:{complete:true} } };
const electraRows = groupRows([electra]);
assert.equal(electraRows.length, 4);
assert.ok(electraRows.filter(x => x.displayPowerKw >= 100).every(x => x.total === 4.9), 'energy-only price should cover every eligible DC power');
assert.equal(electraRows.find(x => x.displayPowerKw === 22).total, null, 'historical AC connector must remain unpriced');

const teslaTracker = row('tesla-le-chesnay-france', 250, 'Tesla', 'Tesla Le Chesnay, France');
teslaTracker.station.address = '2 Avenue Charles de Gaulle, Le Chesnay 78150, France';
teslaTracker.station.latitude = 48.828051;
teslaTracker.station.longitude = 2.11910;
teslaTracker.station.evses = Array.from({length:12}, (_,index)=>({id:'tracker-'+index,pdcIds:['tracker-'+index],connectors:[{kind:'DC',powerKw:250}]}));
teslaTracker.evaluation = {best:{offerId:'tesla-price',provider:'Tesla',kind:'direct',total:8,comparable:true,result:{complete:true,totalEur:8}}};
const teslaIrve = row('FRTSLP11192', 250, 'Tesla', 'Le Chesnay, France');
teslaIrve.station.address = '2, Avenue Charles de Gaulle, 78158';
teslaIrve.station.latitude = 48.82805;
teslaIrve.station.longitude = 2.11910;
teslaIrve.station.evses = Array.from({length:12}, (_,index)=>({id:'irve-'+index,pdcIds:['irve-'+index],connectors:[{kind:'DC',powerKw:250}]}));
teslaIrve.evaluation = null;
teslaIrve.total = null;
const mergedTesla=groupRows([teslaTracker,teslaIrve]);
assert.equal(mergedTesla.length,1,'tracker and national IRVE aliases for Tesla Le Chesnay must form one site');
assert.equal(mergedTesla[0].pointCount,12,'mirrored Tesla sources must not double-count stalls');
assert.equal(mergedTesla[0].evaluation.best.total,8,'the priced Tesla source must win over an unpriced mirror');

const unpriced = rowsFromArea({ stations: [row('unpriced', 22).station] });
assert.equal(unpriced[0].total, null, 'missing price must not become zero');
const unroutedTesla=row('tangier',250,'Tesla','Tangier');unroutedTesla.station.countryCode='MA';unroutedTesla.station.latitude=35.76;unroutedTesla.station.longitude=-5.80;
const noRoute=rowsFromArea({stations:[unroutedTesla.station],sessionEvaluations:{tangier:{best:{total:76.63}}}}, {lat:35.75,lon:-5.79});
assert.equal(noRoute[0].distanceEstimated,true);
assert.equal(rankRows(noRoute,'balanced',20).length,1,'a priced Tesla station must remain visible when routing fails');
assert.equal(noRoute[0].total,null,'a numeric total without a complete result cannot enter ranking');
const incompleteNumeric={...teslaTracker.station,id:'incomplete-numeric'};
const unsafe=rowsFromArea({stations:[incompleteNumeric],sessionEvaluations:{'incomplete-numeric':{best:{total:1,costPerRecoveredKm:.01,comparable:true,result:{complete:false,totalEur:1,reason:'missing_component'}}}}});
assert.equal(unsafe[0].total,null);
assert.equal(unsafe[0].costPerKm,null);
assert.equal(groupRows(unsafe)[0].total,null);
assert.equal(rankRows([{...unsafe[0],total:1,distanceKm:1}, {...teslaTracker,total:8,distanceKm:2}], 'price')[0].station.id,'tesla-le-chesnay-france','a numeric incomplete row must not outrank a complete offer');

console.log('V9 shell grouping OK');

// Venue names rely on physical identity, never on a roaming quote.
const {siteAccess}=require('../v9-production-shell/bridge.js');
const retail={countryCode:'FR',physicalOperator:{name:'ALDI SARL'},name:'HARFLEUR',address:'Rte d’Oudalle 76700 HARFLEUR'};
assert.equal(stationDisplayName(retail),'ALDI Harfleur · Rte d’Oudalle');
assert.equal(stationDisplayName({...retail,name:'LE HAVRE',address:'216 Boulevard De Graville 76600 LE HAVRE'}),'ALDI Le Havre · 216 Boulevard De Graville');
assert.equal(stationDisplayName({...retail,physicalOperator:{name:'IZIVIA'},offers:[{provider:'ALDI'}]}),'HARFLEUR');
assert.equal(stationDisplayName({...retail,name:'ROUEN',address:'Gare de Rouen, 76000 Rouen',physicalOperator:{name:'IZIVIA'}}),'Gare de Rouen');
assert.equal(siteAccess({name:'SAFRAN NACELLES LH PARK OUEST PMR',access:{siteAccess:'open'}}),'industrial');
assert.equal(siteAccess({name:'Parking public PMR',access:{siteAccess:'open'}}),'declared');
assert.equal(siteAccess({name:'Hotel Berlin',access:{parkingRestrictions:['CUSTOMERS']}}),'customers');
assert.equal(siteAccess({name:'Hotel Berlin',access:{siteAccess:'mixed'}}),'mixed');
assert.equal(siteAccess({name:'Office staff only'}),'restricted');
assert.equal(siteAccess({name:'Parking de la gare',address:'Rue de l’Usine'}),'unknown');
assert.equal(siteAccess({name:'Supercharger',access:{kind:'24_7'}}),'unknown');
assert.equal(stationDisplayName({countryCode:'DE',name:'Mer Germany GmbH',physicalOperator:{name:'Mer Germany GmbH'},address:'Bahnhof, 0, 83661, Lenggries'}),'Bahnhof · Lenggries');
assert.equal(stationDisplayName({countryCode:'FR',name:'Freshmile France/ZAJRFADFMD',physicalOperator:{name:'E.LECLERC | FR*LE2'},address:'D925, Étalondes 76260 France'}),'E.Leclerc Étalondes · D925');
assert.equal(siteAccess({name:'Parking chemin de l’usine'}),'unknown');
// A name or an address that shows a closed place hides it in every country.
const access=(name,address='',countryCode='BE',operator='')=>siteAccess({countryCode,name,address,physicalOperator:{name:operator}});
for(const name of ['STOCK MOW 2','Stock APK Stad Antwerpen','D’Ieteren Energy Privé','Delhaize Winery - parking personeel','Private at home','Werknemersparking',
  'ACHTUNG: Private Ladestation - kein öffentliches Laden!','Ladepark Offenburg (nicht öffentlich)','Mitarbeiterparkplatz Süd','GEROLSTEINER INTERN 3','eins-Demo-LS',
  'IKEA REIMS - PARKING COLLABORATEURS','GHNE Personnel','[PRIVEE] CAPITAINERIE','Refinería Cartagena, Parking empleados','Clarendon Road (RESTRICTED ACCESS - Private use only)',
  'PR12 - Hellaby 7.4kW (Not available to public)','SIG Givaudan Employés','Laadnet Thuis','WROOM SRL – Piazza OMS - Parking Dipendenti SUD'])
  assert.equal(access(name),'restricted',name);
for(const name of ['Parkeertoren Pfizer Manufacturing','Solvay HQ','G&V Poppies Bakeries | Office','AEB (Hoofdkantoor) - Amsterdam','CNPE CIVAUX - NORD - RANGEE A',
  'Leroy Merlin - Lezennes - Siège France','Parkplatz Werk 2','Refinería Tarragona, Visitas','Willerby Depot','BD Logistics Merelbeke','Oficina EDP','Electro-Mob MBDA',
  'Eneco eMobility BASF Antwerpen F1001','G&V Rembrandt Packaging NV','ROMAGNY-FONTENAY – Parking Aulnay - Usine Acôme',
  'SAFRAN VELIZY (NON RESERVABLE)','Safran Velizy - Parking visiteurs','AIRBUS ATLANTIC NANTES','DELOITTE S/S-3 PLACE 302','SS4/ PLACE 402','STELIA PARKING COMEX','VIRTA Kuehne + Nagel - Lambres lez Douai',
  'Robert Bosch Bezoekersparking','Faurecia Orense','Linde Engineering - Ladepark P3','Kärcher SE - WIN-P04','XPO','Firmen Parkplatz der Fa. Roche','Siemens Zug, Dammstrasse 22'])
  assert.equal(access(name),'industrial',name);
assert.equal(access('W010 CAMPUS VAI P06.030.6765955','Schockenriedstraße 27 010-7482, 70565, Stuttgart','DE'),'industrial');
assert.equal(access('Audi AG','Ettinger Strasse, 0, T39 Parkhaus, 85055, Ingolstadt','DE'),'industrial');
// The same words in a public place, a shop or a street name change nothing.
for(const name of ['D’Ieteren Energy Publiek','CNPE CIVAUX - SUD - OMB 10 - PUBLIC','CenEnergy Eduards Trailer Factory - Public Charging Point','Privat und Öffentlich','IKEA BREST - COLLABORATEURS & CLIENTS',
  'Mitarbeiter & Kundenparkplatz','RELAIS METZ ST PRIVAT','Hôpital Privé de Provence','A2A – Via Privata Vipiteno, 6','Entrepôt du Bricolage - Annemasse','DRIVECO - Brico Dépôt - Brest','Electro Dépôt - Marseille',
  'Usines Center - Gonesse','Bump - Usine Mode et Maison - Vélizy','Parking Châteauroux Usine à Gaz','Office de Tourisme - Risoul','Au Bureau Chelles','Broxbourne Council Offices','Siège SDEY','CC Málaga Factory',
  'Fastned Saarbrücken E-Werk','Stock Farm LH Charger','Garage O. Stock','La Teste-de-Buch','Virta Eve Double Stock','IONITY GmbH IONITY Ath','Intratuin Halsteren B.V.','ENEL X WAY – Via delle Industrie, 9','Fleet South 2',
  'ALLEE LATECOERE - DASSAULT - VELIZY','Flughafen Augsburg Airbus','G&V Thales | Sint-Martens-Latem','EVONIK - Publieke Parking - Antwerpen','MERCEDES-BENZ PARKPLATZ OST 1','MERCEDES-BENZ P KUNDEN',
  'Hotel Garni Linde','Wurth Erstein','Rexpoede - Rue De West Cappel','Autohaus Ernst Müller GmbH & Co. KG','Werner-von-Siemens-Straße 12','evpass Nestlé Shop Lausanne'])
  assert.ok(!['restricted','industrial','check'].includes(access(name)),name+' → '+access(name));
// A register that repeats its operator as the station name says nothing about the place.
assert.equal(access('Schmidt Maschinenbau Transport GmbH','Hauptstr. 1','DE','Schmidt Maschinenbau Transport GmbH'),'unknown');
assert.equal(siteAccess({name:'COZIGOU - PARKING RÉSERVÉ AUX EMPLOYÉS ET À LA CLIENTÈLE'}),'unknown');

const { sharedLocationKey, stationCards } = require('../v9-production-shell/bridge.js');
const romeOperator = { name: 'ENEL X WAY ITALIA SRL' };
const romeBase = {
  countryCode:'IT', name:'ENEL X WAY ITALIA SRL – Via Marsala, 51/c',address:'Via Marsala, 51/c, Roma',
  latitude:41.900564,longitude:12.505106,physicalOperator:romeOperator,access:{kind:'weekly',days:{'0':[['00:00','24:00']]}}
};
function romeRow(i, changes={}) {
  const id='pun-'+i,evse='IT*ENX*E'+i,offer={id:'direct-'+i,evseIds:[evse],metadata:{scope:'evse'}};
  const station={...romeBase,id,evses:[{id:evse,connectors:[{id:evse+':1',kind:'AC',powerKw:22}]}],
    offers:[offer],provenance:[{sourceId:'italy-pun',sourceStationId:id}],...changes};
  return {station:{...station,sharedSiteKey:sharedLocationKey(station)}};
}
const rm1=romeRow(1),rm2=romeRow(2);
assert.ok(rm1.station.sharedSiteKey);
assert.equal(rm2.station.sharedSiteKey,rm1.station.sharedSiteKey);
const romeCards=stationCards([rm1,rm2]);
assert.equal(romeCards.length,1);
assert.deepEqual(romeCards[0].zoneIds,['pun-1','pun-2']);
assert.equal(romeCards[0].station.evses.length,2);
assert.deepEqual(romeCards[0].variants.map(v=>v.station.offers[0].evseIds[0]),['IT*ENX*E1','IT*ENX*E2']);
for(const changes of [
  {address:'Via Marsala, 51/b, Roma'}, {longitude:12.505107}, {provenance:[]},
  {physicalOperator:{name:'Different network'}}, {countryCode:'FR'},
  {access:{kind:'weekly',days:{'0':[['09:00','17:00']]}}}
]) assert.equal(stationCards([rm1,romeRow(3,changes)]).length,2);
for(const address of ['Via Marsala, Roma','Via 4 Novembre, Roma']){
  const a=romeRow(4,{address}),b=romeRow(5,{address});
  assert.equal(a.station.sharedSiteKey,null);
  assert.equal(stationCards([a,b]).length,2);
}
console.log('Italy PUN numbered address grouping OK');

{
const make=(country,source,id,name,address,lat,lon,operator,access,points,fallback=false)=>{
  const station={id:country+':national:'+id,countryCode:country,name,address,latitude:lat,longitude:lon,physicalOperator:{name:operator},access,
    provenance:[{sourceId:source,sourceStationId:id}],evses:points.map(p=>({id:p,...(fallback?{}:{pdcIds:[p]}),connectors:[{id:p+':c',kind:'AC',powerKw:22.1}]})),
    offers:[{id:id+':test',evseIds:points.slice(),pricing:{type:'simple',pricePerKwh:.42}}]};
  return {station:{...station,sharedSiteKey:sharedLocationKey(station)}};
};
const nl=(id,parkingType='PARKING_LOT')=>make('NL','netherlands-dotnl-national','NL:EFL:'+id,'H20 Esports Campus','Spinnekop 2, 1444GN, Purmerend',52.518916,4.97285,'E-Flux by Road',{parkingType,kind:'unknown'},['dotnl-0-ac-22_1','dotnl-1-ac-22_1'],true);
const nlRows=['656a097491cd4d001cdc72ac','656a0a15a9ff04001c2702b0','656a0a8aa9ff04001c270cac','656a0aee1df729001c5c3597','656a0b3afe084d001caff0c2'].map(id=>nl(id));
const nc=stationCards(nlRows);
assert.equal(nc.length,1);assert.equal(nc[0].pointCount,10);assert.equal(nc[0].station.evses.length,10);
assert.equal(new Set(nc[0].powerGroups[0].variants.flatMap(r=>r.pdcEntries.map(p=>p.id))).size,10);
assert.ok(nc[0].variants.every(v=>v.station.offers[0].evseIds[0]==='dotnl-0-ac-22_1'));
assert.equal(nl('656a097491cd4d001cdc72ac','ON_STREET').station.sharedSiteKey,null);
assert.equal(nl('656a097491cd4d001cdc72ae').station.sharedSiteKey,null);
const ch=(id,point=id)=>make('CH','switzerland-national','CH*AIL:CH*AIL*'+id,'AIL Morcote','Strecia da la Filanda nan 6922 Morcote',45.92475,8.919802,'AIL',{kind:'weekly'},['CH*AIL*'+point],true);
const cc=stationCards(['EC39XYWK','EC6DS5K3','EC77QQ7N','EC7B3AGN','EC7H8JNL','EC8QQKVB','ECAFZNAX','ECAZU6JY','ECEBCWBM','ECF2W2QU','ECGRJV5D','ECL84J5V','ECLC2YTS','ECPDFF8S','ECRDQEBL','ECREQ9JF','ECUPB5DV','ECYZ8GV7','ECZYVRVF'].map(id=>ch(id)));
assert.equal(cc.length,1);assert.equal(cc[0].pointCount,19);assert.equal(ch('EC39XYWK','EC6DS5K3').station.sharedSiteKey,null);
const fr=(id,points,tag='weekly')=>make('FR','france-national',id,'Carrefour Market Coupvray',"Rue d'Esbly, 77700 Coupvray, 77132",48.89661,2.80098,'DRIVECO',{kind:tag},points);
const f1=fr('FRDRVPALWZ50038129568661',['FRDRVEDHTX1','FRDRVEDHTX2','FRDRVEEMST1','FRDRVEEMST2']);
const f2=fr('FRDRVPALWZ50045365458646',['FRDRVECRVX1','FRDRVECRVX2','FRDRVEEGPQ1','FRDRVEFHMZ1']);
const fc=stationCards([f1,f2]);assert.equal(fc.length,1);assert.equal(fc[0].pointCount,8);
assert.equal(stationCards([f1,fr('FRDRVPALWZ50045365458646',['FRDRVEEGPQ1'],'reserved')]).length,2);
assert.equal(fr('FRDRVPALWZ50045365458646',['FRDRVECONFLICT']).station.sharedSiteKey,null);
console.log('Verified site guards: H20 10, Morcote 19, Coupvray 8; unchanged raw pricing scope.');

}

{
  const area=(i,edit={})=>{
    const ids=['68035ebbbb24dd2c98ef511e','680360b0bb24dd2c98ef58e1'];
    const point='IT*ENX*E20EP22T3KK1AL0029'+(i+4);
    const points=[point+'*1',point+'*2'];
    const id=ids[i], station={id:'IT:national:'+id,countryCode:'IT',name:'Via Gallia',address:'Via Gallia, 2, Rome',
      latitude:[41.881813,41.881828][i],longitude:[12.500259,12.500274][i],physicalOperator:{name:'ENEL X WAY ITALIA SRL'},
      access:{kind:'weekly',days:{'0':[['00:00','24:00']]}},provenance:[{sourceId:'italy-pun',sourceStationId:id}],
      evses:points.map(p=>({id:p,sourceEvseId:p,connectors:[{id:p+':c',kind:'AC',powerKw:22}]})),
      offers:[{id:'unchanged-offer-'+i,evseIds:points,pricing:{type:'simple',pricePerKwh:.435}}],...edit};
    return {station:{...station,sharedSiteKey:sharedLocationKey(station)}};
  };
  const pair=[area(0),area(1)],cards=stationCards(pair);
  assert.equal(cards.length,1);
  assert.equal(cards[0].pointCount,4);
  assert.deepEqual(cards[0].variants.map(v=>v.station.offers),pair.map(v=>v.station.offers));
  for (const edit of [
    {longitude:12.500275},{address:'Via Gallia, 4, Roma'},{provenance:[{sourceId:'italy-pun',sourceStationId:'different'}]},
    {physicalOperator:{name:'Other operator'}},{access:{kind:'reserved'}},{evses:[]},
    {evses:area(1).station.evses.slice(0,1)}
  ]) assert.equal(stationCards([area(0),area(1,edit)]).length,2);
  console.log('Via Gallia exact site: four distinct points and unchanged offers; site, source, operator, access and individual point guards verified.');
}

{
const fixtures=[
  {
    "key": "it-montaldo-piazza-superga",
    "label": "Piazza Superga",
    "operator": "FlyElectric srl",
    "address": "Piazza Superga, Montaldo Torinese",
    "coords": [
      45.0670567,
      7.8505421
    ],
    "kind": "AC",
    "kw": 22,
    "memberPoints": {
      "686bba1b57b1843a36ab400e": [
        "56687*1"
      ],
      "686bc43657b1843a36ab631c": [
        "56687*2"
      ]
    }
  },
  {
    "key": "it-ewiva-ew-bo-00474",
    "label": "Interporto Palazzina Doganale",
    "operator": "EWIVA SRL",
    "address": "Interporto Palazzina Doganale, Bentivoglio",
    "coords": [
      44.61182,
      11.375819
    ],
    "kind": "DC",
    "kw": 150,
    "memberPoints": {
      "66a2419054cad20541f52add": [
        "IT*EWI*EEW047402*1",
        "IT*EWI*EEW047402*2"
      ],
      "66a2432954cad20541f52d93": [
        "IT*EWI*EEW047401*1",
        "IT*EWI*EEW047401*2"
      ]
    }
  },
  {"key":"it-ewiva-ew-mb-00063","label":"Leroy Merlin Caponago","operator":"EWIVA SRL","address":"Via Galileo Galilei, 11, Caponago","coords":[45.569398,9.365862],"kind":"DC","kw":300,"memberPoints":{"65fc0235794bc404aea8a0ef":["IT*EWI*EEW006301*1","IT*EWI*EEW006301*2"],"65fc0238794bc404aea8a0f0":["IT*EWI*EEW006302*1","IT*EWI*EEW006302*2"],"65fc023b794bc404aea8a0f1":["IT*EWI*EEW006303*1","IT*EWI*EEW006303*2"]}}
];
for(const c of fixtures){
  const pair=Object.entries(c.memberPoints).map(([id,points],i)=>{
    const station={id:'IT:national:'+id,countryCode:'IT',name:c.label,address:c.address,latitude:c.coords[0],longitude:c.coords[1],
      physicalOperator:{name:c.operator},access:{kind:'weekly',days:{'0':[['00:00','24:00']]}},provenance:[{sourceId:'italy-pun',sourceStationId:id}],
      evses:points.map(p=>({id:p,sourceEvseId:p,connectors:[{id:p+':c',kind:c.kind,powerKw:c.kw}]})),
      offers:[{id:'regression-only-'+i,evseIds:points,pricing:{type:'simple',pricePerKwh:.34+i*.1}}]};
    return station;
  });
  const cards=(ss)=>stationCards(ss.map(st=>({station:{...st,sharedSiteKey:sharedLocationKey(st)}})));
  const out=cards(pair);assert.equal(out.length,1,c.label);
  assert.equal(out[0].pointCount,Object.values(c.memberPoints).flat().length,c.label);
  assert.deepEqual(out[0].variants.map(v=>v.station.offers),pair.map(v=>v.offers),c.label);
  const x=pair[1]; for(const edit of [
    {longitude:x.longitude+.000001},{provenance:[{sourceId:'italy-pun',sourceStationId:'different-site'}]},
    {access:{kind:'reserved'}},{evses:[]},{evses:x.evses.map(q=>({...q,connectors:q.connectors.map(co=>({...co,powerKw:c.kw+1}))}))}
  ]) assert.equal(cards([pair[0],{...x,...edit}]).length,2,c.label);
}
console.log('Verified Italy Superga, Bentivoglio and Caponago site rules: 2+4+6 points and unchanged per-EVSE offer scopes.');
}
