// IONITY abroad, read by the same adapters and engine as the site.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const own=path.join(__dirname,'../runtime-overrides/assets/v9'),live=process.env.TCC_DEPLOYED_ENGINE_DIR||own;
const w=JSON.parse(fs.readFileSync(0,'utf8')),out={};
const german=require(path.join(own,'adapters/germany-national.js'));
const before=german.buildIonityExactOverlay(w.germany,w.ionityBefore),after=german.buildIonityExactOverlay(w.germany,w.ionity);
assert.ok(after.offers.size>0&&after.offers.size>=.9*before.offers.size,`German sites priced: ${after.offers.size}, ${before.offers.size} before`);
out.germany={sites:after.offers.size,before:before.offers.size,held:after.diagnostics.reasons};
const british=require(path.join(own,'adapters/uk-open-feeds.js')).normalizePayload({sources:[w.britain]},{sourceId:'uk'});
const offers=british.flatMap(s=>s.offers||[]);
assert.equal(british.length,w.britain.locations.length);assert.equal(offers.length,w.britain.tariffs.length);
assert.ok(offers.every(o=>o.currency==='GBP'&&o.kind==='direct'));
out.britain={sites:british.length,prices:offers.length};
if(w.italy){
  const engine=require(path.join(live,'pricing-engine.js')),seen=new Set();let n=0;
  for(const rule of require(path.join(live,'adapters/direct-offers.js')).normalizePayload(w.italy).offerRules){
    const raw=w.italy.directOffers.find(o=>o.id===rule.id),bands=raw.pricing.rules;
    for(const e of raw.evseIds){assert.ok(e.startsWith('IT*IOY*E')&&!seen.has(e),e);seen.add(e);}
    const cost=(hour,minutes)=>{const r=engine.evaluateOffer(rule,{startAt:new Date(Date.UTC(2027,0,12,hour-1)).toISOString(),energyKwh:20,chargingMinutes:30,durationMinutes:minutes,postChargeMinutes:minutes-30});
      assert.equal(r.complete,true,raw.id+' '+r.reason);return r.totalEur;};
    for(const [hour,minutes] of [[12,30],[12,180],[23,180],[3,180]]){
      const at=t=>Number(t.slice(0,2)),band=bands.length===1?bands[0]:bands.find(b=>at(b.start)<=hour&&hour<at(b.end));
      const expected=20*band.pricePerKwh+(band.connectedTimePerMinuteAfterFreeEur||0)*Math.max(0,minutes-(band.connectedTimeFreeMinutes||0));
      assert.ok(Math.abs(cost(hour,minutes)-expected)<1e-6,`${raw.id} ${hour} h ${minutes} min`);
    }
    n++;
  }
  assert.ok(n);out.italy={offers:n,evses:seen.size};
}
console.log(JSON.stringify(out));
