import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import path from 'node:path';
const require=createRequire(import.meta.url);
const {evaluateOffer}=require(path.resolve(process.argv[2]||'runtime-owned/assets/v9/pricing-engine.js'));
function charge(at,dur,cap=12){
  const rules=[{start:'08:00',end:'20:00',pricePerMinute:3.50/60},{start:'20:00',end:'08:00',pricePerMinute:2.50/60,capEur:cap}];
  const result=evaluateOffer({pricing:{type:'capped_local_minutes',rules},metadata:{timeZone:'Europe/Paris'}},{durationMinutes:dur,startAt:at});
  assert.equal(result.complete,true);return result.totalEur;
}
assert.equal(charge('2026-12-11T19:30:00+01:00',60),3);
assert.equal(charge('2026-12-11T19:59:30+01:00',1),0.05);
assert.equal(charge('2026-12-11T20:00:00+01:00',720),12);
assert.equal(charge('2026-12-11T20:00:00+01:00',2160),66);
assert.equal(charge('2026-12-12T07:30:00+01:00',60),3);
assert.equal(charge('2026-03-28T20:00:00+01:00',720,100),31);
assert.equal(charge('2026-10-24T20:00:00+02:00',840,100),36);
assert.equal(charge('2026-12-11T20:00:00+01:00',0),0);
console.log('8 local-time, overnight cap, precision and DST tests passed');
