// Every published Zunder offer, evaluated by the exact deployed engine at every band and across midnight.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const root=path.join(__dirname,'..'),adapter=require(path.join(root,'runtime-overrides/assets/v9/adapters/direct-offers.js'));
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(root,'runtime-overrides/assets/v9');
const engine=require(path.join(folder,'pricing-engine.js'));
const dataEngine=require(path.join(root,'runtime-overrides/assets/v9/data-engine.js'));
const {france,spain}=JSON.parse(fs.readFileSync(0,'utf8'));
const close=(a,b,m)=>assert.ok(Math.abs(a-b)<1e-4,`${m}: ${a} != ${b}`);
// Winter day: Paris and Madrid are UTC+1, the Canary Islands UTC.
const offset={'Europe/Paris':60,'Europe/Madrid':60,'Atlantic/Canary':0};
const at=(zone,minute)=>new Date(Date.UTC(2027,0,12)+(minute-offset[zone])*60000).toISOString();
const minutes=v=>Number(v.slice(0,2))*60+Number(v.slice(3));
const out={offers:0,evses:{},bands:0,min:9,max:0};
for(const [country,doc] of [['FR',france],['ES',spain]]){
  const normalized=adapter.normalizePayload({schemaVersion:1,country,directOffers:doc.directOffers,subscriptionOffers:doc.subscriptionOffers}).offerRules;
  assert.equal(normalized.length,doc.directOffers.length+doc.subscriptionOffers.length);
  assert.equal(new Set(normalized.map(r=>r.id)).size,normalized.length);
  const seen={};
  normalized.forEach((rule,i)=>{
    const raw=[...doc.directOffers,...doc.subscriptionOffers][i],own=raw.evseIds[0];
    const station=evse=>({id:'x',countryCode:country,physicalOperator:'Zunder',networkBrand:'Zunder',evses:[{id:evse,connectors:[{kind:'DC',powerKw:200}]}]});
    assert.ok(own&&raw.verifiedScope==='exact_evse');
    assert.ok(dataEngine.ruleMatchesStation(rule,station(own))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope');
    const channel=rule.subscriptionId||'direct';seen[channel]=seen[channel]||new Set();
    for(const e of raw.evseIds){assert.ok(!seen[channel].has(e),'one price per EVSE and plan');seen[channel].add(e);}
    const zone=raw.pricing.timeZone;
    for(const band of raw.pricing.rules){
      const start=minutes(band.start),middle=Math.floor((start+minutes(band.end))/2);
      for(const minute of [start,middle]){
        const r=engine.evaluateOffer(rule,{startAt:at(zone,minute),energyKwh:20,chargingMinutes:0,durationMinutes:0});
        assert.equal(r.complete,true);close(r.totalEur,20*band.pricePerKwh,raw.id);
      }
      out.bands++;out.min=Math.min(out.min,band.pricePerKwh);out.max=Math.max(out.max,band.pricePerKwh);
    }
    out.offers++;
  });
  out.evses[country]=Object.fromEntries(Object.entries(seen).map(([k,v])=>[k,v.size]));
}
console.log(JSON.stringify(out));
