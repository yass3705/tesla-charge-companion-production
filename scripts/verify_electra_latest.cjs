// Every distinct Electra price, loaded by the served adapter and evaluated by the served engine.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||path.join(__dirname,'../runtime-overrides/assets/v9');
const adapter=require(path.join(folder,'adapters/direct-offers.js')),engine=require(path.join(folder,'pricing-engine.js'));
const offers=JSON.parse(fs.readFileSync(0,'utf8')),count={prices:0,exact:0,incomplete:0},reasons={},longStay={};
for(const offer of offers){
  const [rule]=adapter.normalizePayload({schemaVersion:1,country:'FR',directOffers:[],subscriptionOffers:[],emspOffers:[offer]}).offerRules;
  assert.ok(rule&&rule.id===offer.id&&rule.currency===offer.currency,offer.id);
  // Tuesday 12 January 2027, 13:00 in Paris: 20 kWh in 25 minutes, unplugged at once.
  const start=new Date('2027-01-12T12:00:00Z');
  const r=engine.evaluateOffer(rule,{startAt:start.toISOString(),stationTimeZone:'Europe/Paris',energyKwh:20,chargingMinutes:25,durationMinutes:25,postChargeMinutes:0,postChargeStartAt:new Date(+start+25*60000).toISOString(),targetSoc:80});
  count.prices++;
  if(!r.complete){count.incomplete++;reasons[r.reason]=(reasons[r.reason]||0)+1;continue;}
  // Nine hours plugged in, six of them charging: what a long stay cannot bill is told, not refused.
  const long=engine.evaluateOffer(rule,{startAt:start.toISOString(),stationTimeZone:'Europe/Paris',energyKwh:40,chargingMinutes:360,durationMinutes:540,postChargeMinutes:180,postChargeStartAt:new Date(+start+360*60000).toISOString(),targetSoc:80});
  if(!long.complete)longStay[long.reason]=(longStay[long.reason]||0)+1;
  const [only]=offer.pricing.rules;
  if(offer.pricing.rules.length===1&&!only.chargePerMinute&&!only.idlePerMinute&&!only.congestionTimePerMinute&&!only.ocpiCongestionDurationBands.length&&(!only.afterMinutesRate||only.afterMinutesThreshold>=25)){
    assert.ok(Math.abs(r.totalEur-(20*only.pricePerKwh+only.connectionFee))<.011,`${offer.id}: ${r.totalEur}`);count.exact++;
  }
}
assert.ok(count.prices>0&&count.incomplete<=count.prices*.15,JSON.stringify({count,reasons}));
console.log(JSON.stringify({...count,reasons,longStay}));
