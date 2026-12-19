// Offline rehearsal only. No writer, no change to the runtime.
const fs=require('node:fs'),assert=require('node:assert/strict');
const sha=b=>require('node:crypto').createHash('sha256').update(b).digest('hex');
const gzip=require('node:zlib').gzipSync;
const gun=b=>JSON.parse(require('node:zlib').gunzipSync(b));
const read=k=>fs.readFileSync('live/'+k);
const adapter=require('../runtime-owned/assets/v9/adapters/france-irve-status.js');
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const session=require(process.cwd()+'/modules/session-engine.js');
const manifest=JSON.parse(read('data-manifest.json')),pointer=JSON.parse(read('current.json'));
const key='runtime/data/v9/france-irve-dynamic-status.json.gz';
const staticKey='runtime/data/v9/france-static/all.json.gz';
const digest='bb9b4d38d93b1460b3a0c4501955f296dcd0e0b5243e26deb658f3b83f9d0ef2';
assert.equal(pointer.manifestSha256,digest);
assert.equal(sha(read('data-manifest.json')),digest);
assert.equal(pointer.revision,'c08dc4666e82df99f9617259cffb79525e13e153');
assert.equal(manifest.engine,'fa78c1ce5b1c38a460d00cfaf352d82161b46f42386c8c911346944c180d6cf6');
for(const [file,h] of Object.entries(manifest.files))assert.equal(sha(read(file)),h,file);
const rows=gun(read(staticKey)),old=gun(read(key));
const byId=new Map(rows.map(r=>[r[0],r])),owners=new Map();
for(const row of rows)for(const g of row[8])for(const id of g[6]||[]){
  if(!owners.has(id))owners.set(id,new Set());
  owners.get(id).add(row[0]);
}
const raw=fs.readFileSync('pan.gz');
assert.equal(sha(raw),'dedf1cf32fbf31f346d4b3063920711b12d26d8b94a6d8fab28fc562998339d7');
const pan=gun(raw),arrival=Date.parse('2026-12-19T07:57:31Z'),now=Date.now();
const maxAgeMinutes=JSON.parse(read('runtime/data/v9/source-registry.json')).sources.find(s=>s.id==='france-irve-dynamic').freshnessMaxMinutes;
assert.equal(maxAgeMinutes,120);
function checkScope(candidate,body){
 const expected=structuredClone(manifest);
 expected.files[key]=sha(body);
 assert.deepEqual(candidate,expected);
}
function fresh(time,at){
 const age=at-Date.parse(time);
 return age>=0&&age<=maxAgeMinutes*60000;
}
function replay(d,at){
 const counts={out:0,unknown:0,stale:0,missingOffset:0,invalidOrFuture:0,unresolved:0,untimedActive:d.enServicePdcIds.length};
 const ids=new Set(d.enServicePdcIds),sample={},selected=[];
 assert.equal(ids.size,d.enServicePdcIds.length);
 for(const r of d.records){
  const id=r.id_pdc_itinerance,sid=r.id_station_itinerance;
  assert.ok(!ids.has(id));ids.add(id);
  const t=Date.parse(r.horodatage);
  const state=!/(?:Z|[+-]\d\d:?\d\d)$/i.test(r.horodatage)?'missingOffset':!Number.isFinite(t)||t>at?'invalidOrFuture':!fresh(r.horodatage,at)?'stale':
    owners.get(id)?.size!==1||!owners.get(id).has(sid)?'unresolved':
    r.etat_pdc==='hors_service'?'out':'unknown';
  counts[state]++;
  if(state==='out')selected.push(r);
  if(sample[state]||!['out','unknown','stale'].includes(state)||!byId.has(sid))continue;
  const station=national.normalizeRow(byId.get(sid),{countryCode:'FR',sourceId:'france-national',queryDate:new Date(at).toISOString().slice(0,10)});
  const evse=station.evses.find(e=>e.pdcIds?.length===1&&e.pdcIds[0]===id&&e.connectors[0].powerKw>0);
  if(!evse)continue;
  const part=adapter.normalizePayload([r],{now:at,maxAgeMinutes}).stationFragments[0];
  const status=part?.status.pdcs.find(p=>p.id===id);
  // Scope to one physical PDC in a copy, never apply an aggregate station state.
  const scoped={...station,evses:[{...evse,connectors:evse.connectors.map(c=>({...c,status}))}]};
  assert.ok(session.stationChargingProfile({...station,evses:[evse]}).powerKw>0);
  const excluded=session.stationChargingProfile(scoped).powerKw===null;
  assert.equal(excluded,state==='out');
  sample[state]={id,stamp:r.horodatage,excluded};
 }
 assert.equal(ids.size,d.matchedPdc);
 const eligible=!!selected.length&&counts.out>0&&fresh(d.generatedAt,at)&&Date.parse(d.generatedAt)>Date.parse(old.generatedAt)&&
  !counts.unresolved&&d.records.length===d.displayExcludedPdc;
 // Historical view is a sparse set of confirmed outages, never a source archive.
 // Quarantine missing offsets, future stamps and unknowns before the adapter.
 let delta=null;
 if(eligible){
  const view={schemaVersion:1,country:'FR',generatedAt:d.generatedAt,sourceSha256:d.sourceSha256,
    records:selected,policy:'rehearsal_only_confirmed_outages',reviewedAt:new Date(at).toISOString()};
  const body=gzip(JSON.stringify(view)),next=structuredClone(manifest);
  next.files[key]=sha(body);
  checkScope(next,body);
  const fragments=adapter.normalizePayload(gun(body),{now:at,maxAgeMinutes}).stationFragments;
  assert.equal(fragments.flatMap(f=>f.status.pdcs).length,counts.out);
  delta={body,next};
 }
 console.log('PAN',new Date(at).toISOString(),counts,sample,eligible);
 return {eligible,counts,sample,delta};
}
const historical=replay(pan,arrival),current=replay(pan,now);
assert.ok(historical.sample.out&&historical.sample.unknown&&historical.sample.stale);
assert.equal(current.eligible,false);
assert.equal(fresh(new Date(arrival).toISOString(),arrival+7200000),true);
assert.equal(fresh(new Date(arrival).toISOString(),arrival+7200001),false);
assert.equal(fresh(null,arrival),false);
assert.equal(fresh(new Date(arrival+1).toISOString(),arrival),false);
assert.equal(replay({...pan,records:[],enServicePdcIds:[],matchedPdc:0},arrival).eligible,false);
assert.equal(current.delta,null);
const {body,next:candidate}=historical.delta;
assert.equal(adapter.normalizePayload(gun(body),{now,maxAgeMinutes}).stationFragments.length,0);
assert.ok(!gun(body).records.some(r=>[historical.sample.unknown.id,historical.sample.stale.id].includes(r.id_pdc_itinerance)));
console.log('Historical view only',sha(body));
for(const change of [m=>m.engine='',m=>m.reveOverlay=null,m=>m.files[staticKey]='',m=>m.files['other']='']){
 const bad=structuredClone(candidate);change(bad);assert.throws(()=>checkScope(bad,body));
}
console.log('SCOPE',Object.keys(candidate.files).length,'one hypothetical change',key,'REVE',candidate.reveOverlay.runId,'no staging');
const offers=JSON.parse(read('snapshot-inputs/FR/direct/metropolis_spie_direct_offers.json')).directOffers;
const offer=offers.find(o=>o.id==='metropolis-direct:FRMGPE91326AB1P1');
const station=national.normalizeRow(byId.get(offer.stationIds[0]),{countryCode:'FR',sourceId:'france-national',queryDate:'2026-12-19'});
const evses=station.evses.filter(e=>e.pdcIds.includes(offer.evseIds[0])).map(e=>({...e,pdcIds:offer.evseIds}));
assert.equal(evses.length,1);
for(const [idle,total] of [[0,12.6],[10,12.6],[11,12.8],[15,13.6]]){
 const q=session.evaluateStation({...station,evses,offers:[offer]},{energyKwh:20,durationMinutes:30+idle,chargingMinutes:30,postChargeMinutes:idle,startAt:'2026-12-19T12:00:00Z',targetCurrency:'EUR'});
 assert.equal(q.best?.total,total);
 console.log('SPIE',offer.id,idle,q.best.result.components.postCharge?.costEur,total);
}
