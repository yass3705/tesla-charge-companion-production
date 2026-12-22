const test=require('node:test');
const assert=require('node:assert/strict');
const ma=require('../runtime-owned/assets/v9/adapters/morocco-public.js');
const extension=require('../runtime-overrides/assets/v9/production-loader-extension.js');

function evgoPayload(count,extra){
  const stations=Array.from({length:count},(_,i)=>({
    locationId:i+1, latitude:33,longitude:-7,
    evses:Array.from({length:i<extra?3:2},(_,j)=>({
      id:(i+1)*100+j,status:'available',isAvailable:true,operational_class:'available',
      currentType:'AC',tariffId:'2',isFree:false,priceMAD:null
    }))
  }));
  return {generated_at:new Date().toISOString(),stations,
    summary:{station_count:count,evse_count:stations.reduce((sum,row)=>sum+row.evses.length,0)}};
}
function loadProductionEvgo(payload){
  const id='morocco-evgo-native';
  const baseLoaders={createRegistryLoaders:()=>({})};
  extension.install({baseLoaders,adapters:{moroccoPublic:ma}});
  return baseLoaders.createRegistryLoaders({
    registry:{sources:[{id,adapter:'morocco-public-v1',profile:'evgo-production-local',path:'EVGO.json'}]},
    fetchImpl:async()=>({ok:true,json:async()=>payload})
  })[id]();
}
test('production EVGO loader accepts 17/43, 18/45, and a mild different volume',async()=>{
  for(const [stations,extras,evses] of [[17,9,43],[18,9,45],[16,8,40]]){
    const rows=await loadProductionEvgo(evgoPayload(stations,extras));
    assert.equal(rows.length,stations);
    assert.equal(rows.flatMap(st=>st.evses).length,evses);
    assert.ok(rows.every(st=>st.offers.length===0));
  }
});
test('EVGO structural and tariff protections remain hard, independent of volume',async()=>{
  const duplicate=evgoPayload(18,9);
  duplicate.stations[1].evses[0].id=duplicate.stations[0].evses[0].id;
  await assert.rejects(loadProductionEvgo(duplicate),/Duplicate/);
  const ingenuine=evgoPayload(18,9);ingenuine.stations[0].evses[0].priceMAD=0;
  await assert.rejects(loadProductionEvgo(ingenuine),/referenced tariff/);
  const badCensus=evgoPayload(18,9);badCensus.summary.evse_count=43;
  await assert.rejects(loadProductionEvgo(badCensus),/source manifest/);
  const good=evgoPayload(18,9), overlay=structuredClone(good);
  assert.equal(ma.applyEvgoStatusOverlay(good,overlay).stations.length,18);
  overlay.stations[0].evses[0].id='unmatched';
  assert.throws(()=>ma.applyEvgoStatusOverlay(good,overlay),/missing EVSE/);
});
test('FastVolt and Kilowatt public permit volume change, not empty feeds or duplicate identities',()=>{
  const fv={chargers:Array.from({length:99},(_,i)=>({
    charger_id:i+1,production_candidate:i<96,latitude:33,longitude:-7
  }))};
  const kw={stations:Array.from({length:46},(_,i)=>({
    id:i+1,production_candidate:i<42,latitude:33,longitude:-7
  }))};
  assert.equal(ma.normalizeFastVoltDataset(fv).length,96);
  assert.equal(ma.normalizeKilowattDataset(kw).length,42);
  assert.equal(ma.normalizeFastVoltDataset({chargers:fv.chargers.slice(0,20)}).length,20);
  assert.throws(()=>ma.normalizeFastVoltDataset({chargers:[]}),/empty/);
  kw.stations[0].id=kw.stations[1].id;
  assert.throws(()=>ma.normalizeKilowattDataset(kw),/duplicate/);
});
test('native Morocco readers tolerate small changes without inventing tariffs',()=>{
  const kw={stations:Array.from({length:46},(_,i)=>({
    id:i+1,production_candidate:i<42,latitude:33,longitude:-7
  }))};
  const native={stations:kw.stations.slice(0,42).map((st,i)=>({
    station_id:st.id,connectors:Array.from({length:i<36?2:1},(_,j)=>({id:st.id*100+j,power:22,type:'Type 2'}))
  }))};
  const ks=ma.normalizeKilowattNativeDataset(kw,native);
  assert.equal(ks.length,42);
  assert.equal(ks.flatMap(s=>s.offers).length,0);
  const total={results:Array.from({length:17},(_,i)=>({
    station_id:i+1,lat:33,lon:-7,name:'TotalEnergies Test '+i,
    connectors:Array.from({length:i<2?3:2},(_,j)=>({
      ChargePointName:'point-'+i,ChargePointConnectorNumber:j,ConnectorModelPower:22
    }))
  }))};
  const ts=ma.normalizeTotalNativeDataset(total);
  assert.equal(ts.length,17);
  assert.equal(ts.flatMap(s=>s.offers).length,0);
});

test('EVGO missing tariff never becomes free, including the legacy all-station fallback',async()=>{
  const payload=evgoPayload(2,0);
  payload.stations[0].tariff_interpretation='EVGO only: if no native price/tariff is present, treat charging as free (0 MAD).';
  for(const p of payload.stations[0].evses){p.tariffId=null;p.isFree=true;p.priceMAD=0;}
  const rows=await loadProductionEvgo(payload);
  assert.equal(rows.length,2);
  assert.equal(rows[0].evses.length,2);
  assert.ok(rows.every(st=>st.offers.length===0));
  assert.equal(rows[0].evses[0].status.state,'available');
});
test('real EVGO published 22-Dec inventory stays intact without unproved offers',{skip:!process.env.EVGO_NATIVE_FIXTURE},async()=>{
  const payload=JSON.parse(require('node:fs').readFileSync(process.env.EVGO_NATIVE_FIXTURE,'utf8'));
  const all=payload.stations.flatMap(s=>s.evses);
  assert.equal(payload.stations.length,22);
  assert.equal(all.length,53);
  assert.ok(all.every(p=>p.tariffId==='2'&&p.isFree===false&&p.priceMAD===null));
  const rows=await loadProductionEvgo(payload);
  assert.equal(rows.length,22);
  assert.equal(rows.flatMap(st=>st.evses).length,53);
  const expected=all.map(p=>'evgo:'+p.id).sort();
  assert.deepEqual(rows.flatMap(st=>st.evses.map(p=>p.id)).sort(),expected);
  assert.ok(rows.every(st=>st.offers.length===0));
  const changed=structuredClone(payload);
  const s=changed.stations.find(s=>s.locationId===7);
  assert.ok(s.evses.some(p=>p.id==='15'));
  for(const p of s.evses){p.tariffId=null;p.isFree=true;p.priceMAD=0;}
  const absent=await loadProductionEvgo(changed);
  assert.deepEqual(absent,rows);
});
