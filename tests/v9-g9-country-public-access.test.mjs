import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {toFragments,qualifyCountryAccess}=require('../runtime-owned/assets/v9/adapters/canonical-v9.js');
function data(id,rows,attributes={}){
 const country=id.slice(0,2);
 return {schemaVersion:1,source:{id},cpos:[{id:'owner',sourceOperatorId:attributes.operator||'operator'}],
 stations:[{id:'station',country,cpoId:'owner',...attributes.station}],
 evses:rows.map((ar,i)=>({id:'evse'+i,stationId:'station',cpoId:'owner',country,...ar})),
 connectors:rows.map((_,i)=>({id:'connector'+i,evseId:'evse'+i,kind:'AC',powerKw:22})),
 offers:rows.map((_,i)=>({id:'offer'+i,scope:{evseId:'evse'+i,connectorId:'connector'+i},calculationStatus:'not_evaluated'}))};
}
test('Swiss source preserves free and paid public points and holds exact restricted/test EVSEs and conflicts',()=>{
 const d=data('CH:swiss_integration',[{accessibility:'Free publicly accessible'},{accessibility:'Paying publicly accessible'},
  {accessibility:'Restricted access'},{rawSourceFields:{accessibility:'Test Station'}},
  {accessibility:'Free publicly accessible',rawSourceFields:{accessibility:'Restricted access'}},{}]);
 const [f]=toFragments(d);
 assert.deepEqual(f.evses.map(e=>e.id),['evse0','evse1','evse5']);
 assert.deepEqual(f.unparsedOffers.map(o=>o.id),['offer0','offer1','offer5']);
 assert.equal(d.evses.length,6);
 assert.deepEqual(toFragments(data('CH:swiss_integration',[{accessibility:'Restricted access'}])),[]);
});
test('all seven UK PCPR OCPI sources reject partner/private publication but keep public conditional parking',()=>{
 for(const id of ['allego_pcpr_direct','blink_pcpr_direct','connected_kerb_midhope_verified','eco_movement_pcpr_raw',
   'gridserve_pcpr_direct','source_ev_pcpr_direct','ubitricity_pcpr_direct']){
  const make=publish=>data('GB:'+id,[{}],{station:{rawSourceFields:{publish,parking_type:'PARKING_LOT',parking_restrictions:['customers']}}});
  assert.equal(qualifyCountryAccess(make(false)).data.stations.length,0,id);
  assert.equal(qualifyCountryAccess(make(true)).data.stations.length,1,id);
 }
});
test('the verified Sheffield garage is visible but access evidence does not promote tariffs',()=>{
 const props={operator:'GRD',station:{sourceStationId:'d8336273-bd45-4d08-b2e2-db83a02d717d',
   name:'EH - IKEA Sheffield',latitude:53.407516,longitude:-1.409338,
   rawSourceFields:{publish:true,parking_type:'PARKING_GARAGE'}}};
 const d=data('GB:gridserve_pcpr_direct',[{}],props);
 const [f]=toFragments(d);
 assert.equal(f.offers.length,0);
 assert.equal(f.unparsedOffers[0].calculationHold,'reviewed_access_only_tariff_requires_current_proof');
 d.stations[0].latitude=53.42;
 assert.deepEqual(toFragments(d),[]);
});
test('public registers and provider-only sources do not inherit foreign field meanings',()=>{
 for(const id of ['BE:nap_static','DE:bnetza_afir_archive','ES:reve_static','NL:dotnl_static',
   'IT:atlante_direct','IT:ionity_direct','MA:evgo','FR:irve_static']){
   const d=data(id,[{accessibility:'Restricted access'}],{station:{rawSourceFields:{publish:false,parking_type:'PARKING_GARAGE',parkingType:'ON_DRIVEWAY'}}});
   assert.equal(qualifyCountryAccess(d).data,d,id);
 }
});
