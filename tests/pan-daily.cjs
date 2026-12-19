const assert=require('node:assert/strict');
const {createRegistryLoaders}=require('../runtime-owned/assets/v9/browser-loaders.js');
const franceIrveStatus=require('../runtime-owned/assets/v9/adapters/france-irve-status.js');
const {createHash}=require('node:crypto');
const start=Date.parse('2026-12-19T08:00:00Z');
const iso=h=>new Date(start+h*3600000).toISOString();
const payload={country:'FR',generatedAt:iso(0),records:['hors_service','inconnu','en_service'].map((etat_pdc,i)=>({
  id_station_itinerance:'FR-TEST',id_pdc_itinerance:'TEST-'+i,etat_pdc,horodatage:iso(-1)
}))};
const lastGood={source:'FR:irve_national',runId:1,artifactId:2,complete:true,result:'PASS',rows:3,
  pdcFreshnessChecked:true,exactOwnershipChecked:true,retrievedAt:iso(0),validUntil:iso(24),
  payloadSha256:createHash('sha256').update(JSON.stringify(payload)).digest('hex')};
const mode='checked-pdc-daily-v1',policy={mode,lastGood};
async function load(statusPolicy,hours=8,data=payload){
  const source={id:'france-irve-dynamic',adapter:'france-irve-status-json',path:'fixture',freshnessMaxMinutes:120,statusPolicy};
  const loaders=createRegistryLoaders({registry:{sources:[source]},adapters:{franceIrveStatus},
    fetchImpl:async()=>new Response(JSON.stringify(data))});
  const real=Date.now;
  try{Date.now=()=>Date.parse(iso(hours));return await loaders[source.id]()}finally{Date.now=real}
}
async function run(){
  for(const latestAttempt of ['success','failed','delayed']){
    const result=await load({...policy,latestAttempt});
    const [f]=result.stationFragments;
    assert.deepEqual(f.status.pdcs.map(p=>p.state),['out_of_service','unknown','available']);
    assert.equal(f.status.state,'unknown');
    assert.equal(result.metadata.live,false);
    assert.equal(result.metadata.lastGoodAt,iso(0));
  }
  for(const h of [-1,24,25]){
    const r=await load({...policy,latestAttempt:'failed'},h);
    assert.deepEqual(r.stationFragments,[]);
    assert.equal(r.metadata.lastGoodAt,iso(0));
  }
  for(const p of [null,{mode},...[
    {pdcFreshnessChecked:false},{exactOwnershipChecked:false},{result:'failed'},{complete:false},
    {source:'ES:reve_stream'},{payloadSha256:'invalid'},{validUntil:iso(25)}
  ].map(change=>({mode,lastGood:{...lastGood,...change}}))]){
    assert.deepEqual((await load(p)).stationFragments,[]);
  }
  assert.deepEqual((await load(policy,8,{...payload,records:[]})).stationFragments,[]);
  assert.deepEqual((await load(undefined,8,{...payload,statusPolicy:policy})).stationFragments,[]);
  assert.equal((await load(undefined,0)).stationFragments.length,1);
  console.log('Daily fixture PASS: 8h, outage, unknown, available, failure, delay, expiry, invalid/missing receipt, legacy guard');
}
run().catch(e=>{console.error(e);process.exitCode=1});
