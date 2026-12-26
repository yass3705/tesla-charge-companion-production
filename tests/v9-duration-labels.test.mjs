import assert from 'node:assert/strict';
import test from 'node:test';
import {createRequire} from 'node:module';
const {tariffRateLabels}=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const labels=rules=>tariffRateLabels({currency:'EUR',pricing:{type:'rules',rules}}).map(x=>x.replace(/\s/g,' '));

test('a price due after a limit says what it is and from which minute',()=>{
  const rule={scope:'allDay',currency:'EUR',pricePerKwh:.39,ocpiDurationBands:[['TIME',3600,null,.2],['PARKING_TIME',5400,7200,.1],['FLAT',7200,null,5]]};
  const found=labels([rule]);
  assert.match(found[0],/0,39.*kWh/);
  assert.match(found[1],/0,20.*min de charge après 60 min de session$/);
  assert.match(found[2],/0,10.*min de stationnement après 90 min de session jusqu’à 120 min$/);
  assert.match(found[3],/5,00.*frais fixes après 120 min de session$/);
  assert.equal(found.length,4);
});
test('a band that repeats the price of its rule, or is free, adds nothing',()=>{
  assert.equal(labels([{scope:'allDay',currency:'EUR',pricePerKwh:.39,ocpiDurationBands:[['ENERGY',3600,null,.39],['TIME',0,null,0]]}]).length,1);
});
test('one energy price at every hour is said once, two prices keep their hours',()=>{
  const day={scope:'allDay',currency:'EUR',pricePerKwh:.45},night=price=>({scope:'window',start:'22:00',end:'06:00',currency:'EUR',pricePerKwh:price,connectedPerMinute:0});
  assert.equal(labels([day,night(.45)]).length,1);
  const two=labels([day,night(.30)]);
  assert.equal(two.length,2);
  assert.match(two[1],/22:00–06:00/);
});
test('older bands without a kind read as before',()=>{
  assert.match(labels([{scope:'allDay',currency:'EUR',ocpiDurationBands:[[0,30,.25,.25]]}]).at(-1),/\(0–30 min\)$/);
});
test('the same price while charging and parked is one price of connection',()=>{
  const late={scope:'timeWindow',start:'07:00',end:'22:00',currency:'EUR',pricePerKwh:.4,energyStepWh:1000,ocpiDurationBands:[['TIME',9000,null,.1],['PARKING_TIME',9000,null,.1]]};
  const found=labels([{scope:'allDay',currency:'EUR',pricePerKwh:.4,energyStepWh:1000},late]);
  assert.equal(found.length,2);
  assert.match(found[0],/0,40.*kWh entamé$/);
  assert.match(found[1],/0,10.*min de connexion après 150 min de session \(07:00–22:00\)$/);
});
test('a fee per started hour and a price per block of energy say so',()=>{
  const found=labels([{scope:'allDay',currency:'EUR',pricePerKwh:.5,energyStepWh:6000,connectedTimeFreeMinutes:480,connectedTimePerMinuteAfterFreeEur:5/60,connectedTimeAfterFreeStepSeconds:3600}]);
  assert.match(found[0],/0,50.*kWh par tranche de 6 kWh entamée$/);
  assert.match(found[1],/5,00.*h entamée après 480 min de connexion$/);
});
test('a price of connection from the first minute has no limit, its ceiling is said',()=>{
  const night={scope:'allDay',currency:'EUR',pricePerKwh:.3,afterMinutesRate:.02,afterMinutesThreshold:0,afterMinutesComponent:'CONNECTED_TIME',afterMinutesCap:3.6,afterMinutesCapMode:'night_window_local_per_night',afterMinutesCapStart:'21:00',afterMinutesCapEnd:'07:00'};
  const found=labels([night]);
  assert.match(found[1],/0,02 EUR\/min de connexion$/);
  assert.match(found[2],/^Plafond des frais de connexion 3,60 .* par nuit \(21:00–07:00\)$/);
  assert.match(labels([{...night,afterMinutesThreshold:180}])[1],/après 180 min de session$/);
  const capped=tariffRateLabels({currency:'EUR',pricing:{type:'rules',rules:[],verifiedTimeBands:[.4,[[420,1320,18000,12,null]],1,50]}}).map(x=>x.replace(/\s/g,' '));
  assert.match(capped.at(-1),/07:00–22:00, après 300 min, au plus 50,00/);
});
