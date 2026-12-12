const assert=require('node:assert/strict');
const bridge=require('../v9-production-shell/bridge.js');
// Identity and connector witnesses from the public national IRVE collection
// of 2026-12-11, run 48844964109, artifact 16554849382.
const data=[
  ["FR5GSE1000085939","Greenspot Ibis Budget Fécamp","Bd Suzanne Clément, 76400 Fécamp",49.75267,0.39515,"GREENSPOT","Greenspot",[["irve-0-ac-0","AC",0.0,["FR5GSE10000859393"]],["irve-1-ac-0","AC",0.0,["FR5GSE10000859391","FR5GSE10000859392"]]]],
  ["FR5GSE1234595642","Greenspot Ibis Budget Fécamp","Bd Suzanne Clément, 76400 Fécamp",49.75267,0.39515,"GREENSPOT","Greenspot",[["irve-0-ac-0","AC",0.0,["FR5GSE12345956421","FR5GSE12345956422"]]]],
  ["FRALLPEVCARSFCAMP","FECAMP","Carrefour Fecamp, Rue Charles Leborgne, 76400 Fecamp, 76259",49.75434,0.37304,"ALLEGO","EV Cars",[["irve-0-ac-22","AC",22.0,["FRALLEGO9007021","FRALLEGO9007022","FRALLEGO9007331","FRALLEGO9007332"]],["irve-1-ac-22","AC",22.0,["FRALLEGO9007021","FRALLEGO9007022","FRALLEGO9007331","FRALLEGO9007332"]],["irve-2-dc-150","DC",150.0,["FRALLEGO9004281","FRALLEGO9004282","FRALLEGO9004341","FRALLEGO9004342"]]]],
  ["FRALNP25011134","FECAMP","Bd Suzanne Clement 76400 FECAMP",49.75506,0.39636,"ALDI SARL","ALDI MARCHE HONFLEUR SARL",[["irve-0-ac-22","AC",22.0,["FRALNE2501113411","FRALNE2501113431"]],["irve-1-ac-22","AC",22.0,["FRALNE2501113411","FRALNE2501113421","FRALNE2501113431","FRALNE2501113441"]]]],
  ["FRDRVPCRFMKT764001","DRIVECO - Carrefour Market - Fécamp","3 Rte de Ganzeville, 76400 Fécamp, 76259",49.74933,0.40384,"DRIVECO","DRIVECO",[["irve-0-ac-22_1","AC",22.1,["FRDRVE12297P1"]],["irve-1-ac-22_1","AC",22.1,["FRDRVE12297P1","FRDRVE12297P2"]],["irve-2-dc-50","DC",50.0,["FRDRVECNUV1","FRDRVEDSVZ1"]]]],
  ["FREVCP000155","Carrefour Energies - Fecamp","Rue Charles Leborgne, 76259",49.75425,0.37233,"ALLEGO","EV Cars",[["irve-0-ac-22","AC",22.0,["FREVCE9007021","FREVCE9007022","FREVCE9007331","FREVCE9007332"]],["irve-1-ac-22","AC",22.0,["FREVCE9007021","FREVCE9007022","FREVCE9007331","FREVCE9007332"]],["irve-2-dc-150","DC",150.0,["FREVCE9004281","FREVCE9004282","FREVCE9004341","FREVCE9004342"]]]],
  ["FRGSPP1234595642","IBIS BUDGET FECAMP","BOULEVARD SUZANNE CLEMENT, 76400 FECAMP, 76259",49.75724,0.39686,"GREENSPOT","SOCIETE HOTELS ECONOMIQUES D'ISNEAUVILLE",[["irve-0-ac-7","AC",7.0,["FRGSPP12345956422"]]]],
  ["FRGSPP12345956421","IBIS BUDGET FECAMP","BOULEVARD SUZANNE CLEMENT, 76400 FECAMP, 76259",49.75724,0.39686,"GREENSPOT","SOCIETE HOTELS ECONOMIQUES D'ISNEAUVILLE",[["irve-0-ac-7","AC",7.0,["FRGSPP12345956421"]]]],
  ["FRGSPP90171154","Ibis Budget Fécamp","Bd Suzanne Clément, 76708",49.75267,0.39515,"GREENSPOT","Greenspot",[["irve-0-ac-3_7","AC",3.7,["FRGSPE10000859393"]],["irve-1-ac-7_4","AC",7.4,["FRGSPE10000859391","FRGSPE10000859392","FRGSPE12345956421","FRGSPE12345956422"]]]],
  ["FRIZFPFAST97","IZIVIA FAST - McDonald's - Fecamp","Bd de la République, 76400 Fécamp, 76259",49.75946,0.37593,"IZIVIA","IZIVIA FAST",[["irve-0-ac-22","AC",22.0,["FRIZFEFAST9712"]],["irve-1-dc-150","DC",150.0,["FRIZFEFAST9711","FRIZFEFAST9713"]]]],
  ["FRLE2P7044674520942461603","Freshmile France/L0KOZZ2ARU","2010 Route du Havre, Saint-Léonard 76400 France",49.72618,0.36467,"E.LECLERC | FR*LE2","E.Leclerc, Fécamp Saint-Léonard",[["irve-0-ac-22","AC",22.0,["FRLE2ERGQV1","FRLE2ERGQV2"]],["irve-1-ac-22","AC",22.0,["FRLE2ERGQV1","FRLE2ERGQV2","FRLE2ERSJR1","FRLE2ERSJR2","FRLE2ESAQF1","FRLE2ESAQF2"]]]],
  ["FRLE2P8723478188388482331","Freshmile France/MMIX8ETSRI","2010 Route du Havre, Saint-Léonard 76400 France",49.7261,0.36552,"E.LECLERC | FR*LE2","E.Leclerc, Fécamp Saint-Léonard",[["irve-0-ac-22","AC",22.0,["FRLE2ERZMK1","FRLE2ERZMK2"]],["irve-1-ac-22","AC",22.0,["FRLE2ERZMK1","FRLE2ERZMK2","FRLE2ESAHY1","FRLE2ESAHY2","FRLE2ESFKV1","FRLE2ESFKV2","FRLE2ETBQV1","FRLE2ETBQV2","FRLE2EWGQU1","FRLE2EWGQU2","FRLE2EWPMJ1","FRLE2EWPMJ2","FRLE2EWRKM1","FRLE2EWRKM2","FRLE2EZVGM1","FRLE2EZVGM2","FRLE2EZYBW1","FRLE2EZYBW2","FRLE2EZZWN1","FRLE2EZZWN2"]]]]
];
const ids = [
  'FRALLPEVCARSFCAMP','FREVCP000155','FRDRVPCRFMKT764001',
  'FR5GSE1000085939','FR5GSE1234595642','FRGSPP1234595642','FRGSPP12345956421','FRGSPP90171154',
  'FRLE2P7044674520942461603','FRLE2P8723478188388482331','FRIZFPFAST97','FRALNP25011134'];
const stations=new Map(data.map(r=>[r[0],{sourceStationId:r[0],countryCode:'FR',name:r[1],address:r[2],
 latitude:r[3],longitude:r[4],physicalOperator:{id:r[5],name:r[6]},
 evses:r[7].map((e,i)=>({id:r[0]+'-'+i,pdcIds:e[3],connectors:[{id:e[0],kind:e[1],powerKw:e[2]}]}))}]));
assert.equal(stations.size,ids.length);
const seats=(prefix,provenanceOnly=false)=>ids.flatMap((id,i)=>{
  const st=stations.get(id);
  const station={...st,id:prefix+i,canonicalId:prefix+i,sourceStationId:provenanceOnly?undefined:st.sourceStationId,provenance:[{sourceId:'france-national',sourceStationId:id}]};
  return [{station,evaluation:null,distanceKm:i+1}];
});
for(const [prefix,provenanceOnly] of [['old-',false],['new-',true]]){
  const cards=bridge.stationCards(seats(prefix,provenanceOnly));
  const get=key=>cards.find(c=>c.stationKey.endsWith(key));
  assert.equal(cards.length,6);
  assert.equal(get('carrefour-fecamp-leborgne').zoneIds.length,2);
  assert.equal(get('carrefour-fecamp-leborgne').pointCount,8);
  assert.equal(get('ibis-budget-fecamp').zoneIds.length,5);
  assert.equal(get('ibis-budget-fecamp').pointCount,5);
  assert.equal(get('leclerc-fecamp-2010').zoneIds.length,2);
  assert.equal(get('leclerc-fecamp-2010').pointCount,26);
  assert.equal(bridge.stationDisplayName(get('mcdonalds-fecamp').station),'McDonald’s Fécamp');
  const aldi=get('aldi-fecamp-suzanne-clement');
  assert.equal(bridge.stationDisplayName(aldi.station),'ALDI Fécamp');
  assert.equal(aldi.pointCount,4);
  const html=bridge.renderStationCard(aldi,0,{});
  assert.match(html,/ALDI Fécamp/);
  assert.match(html,/Prix non disponible/);
  assert.equal(bridge.reviewedPhysicalSite({...aldi.station,address:'Rue différente, 76400 Fécamp'}),null);

  assert.equal(bridge.reviewedPhysicalSite(stations.get('FRDRVPCRFMKT764001')),null);
  const c=get('carrefour-fecamp-leborgne');
  assert.notEqual(c.variants[0].station.id,c.variants[1].station.id);
  assert.notDeepEqual(c.variants[0].station.evses,c.variants[1].station.evses);
  assert.equal(bridge.reviewedPhysicalSite({...c.station,address:'1 rue différente'}),null);
  assert.equal(bridge.reviewedPhysicalSite({...c.station,physicalOperator:{id:'other',name:'other'}}),null);
}
console.log('Pass: IRVE real Fécamp fixtures, regenerated canonical IDs, source aliases, no cross-site merge, retain original tariff scope.');

// Separate national rows sharing an independently verified eMSP location.
const mock={TCCV9SessionPlannerEngine:{planStation:()=>({effectiveSession:{}})},
 TCCV9SessionEngine:{evaluateStation:()=>null,offerMatchesChargingKind:()=>true},
 TCCV9StationScoreEngine:{scoreStation:()=>({})}};
const split=(id,location='common',address='9 rue Léon Bel 39100 Dole')=>({station:{
 id,name:'INTERMARCHE - DOLE',address,latitude:47.10925,longitude:5.51027,countryCode:'FR',
 provenance:[{sourceId:'france-national',sourceStationId:id}],physicalOperator:{name:'IZIVIA'},
 evses:[{id,pdcIds:[id],connectors:[{id,kind:'AC',powerKw:22}]}],
 offers:[{id,evseIds:[id],metadata:{verified:true,identityMode:'exact_national_irve_evse',electraLocationId:location}}]}});
const grouped=bridge.stationCards(bridge.variantsByPower(mock,[split('A'),split('B'),split('C','other'),
 split('D','common','11 rue Léon Bel'),split('E',''),split('F','')],{}));
assert.equal(grouped.length,5);
assert.equal(grouped[0].pointCount,2);
assert.deepEqual(grouped[0].variants.map(v=>v.station.offers.map(o=>o.id)),[['A'],['B']]);
