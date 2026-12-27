// The register gives one power per point: a 300 kW point with a Type 2 and a CCS plug is not a 300 kW alternating current socket.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const shell=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const evse=(kind,powerKw,...ids)=>({id:`${kind}-${powerKw}`,pdcIds:ids,stalls:ids.length,aliases:ids.map(id=>'irve-pdc:'+id),connectors:[{id:`${kind}-${powerKw}:c`,kind,powerKw}]});
const seen=station=>shell.realEvses(station).map(e=>[e.connectors.map(c=>c.kind).join('+'),e.pdcIds,e.stalls]);
test('Ozoir-la-Ferrière: the false 300 kW AC line goes, every point stays',()=>{
  assert.deepEqual(seen({evses:[evse('AC',300,'P5','P7'),evse('DC',300,'P5','P6','P7')]}),[['DC',['P5','P6','P7'],3]]);
});
test('only the points that also have a DC plug leave the AC line',()=>{
  const station={evses:[evse('AC',50,'A','B'),evse('DC',50,'A')]};
  assert.deepEqual(seen(station),[['AC',['B'],1],['DC',['A'],1]]);
  assert.deepEqual(shell.realEvses(station)[0].aliases,['irve-pdc:B']);assert.equal(station.evses[0].pdcIds.length,2,'the source stays untouched');
});
test('real alternating current powers are never touched',()=>{
  for(const kw of [3.7,22,43,44.2,46.08]){const station={evses:[evse('AC',kw,'A'),evse('DC',50,'A')]};assert.equal(shell.realEvses(station),station.evses);}
});
test('plugs of one point listed together',()=>{
  const both={id:'M',connectors:[{kind:'DC',powerKw:50},{kind:'AC',powerKw:50}]};
  assert.deepEqual(shell.realEvses({evses:[both]})[0].connectors.map(c=>c.kind),['DC']);
});
test('a point with only that AC plug stays, its power is said to be uncertain',()=>{
  const station={countryCode:'FR',evses:[evse('AC',150,'A')]};
  assert.equal(shell.realEvses(station).length,1);assert.equal(shell.unverifiedAcPower('AC',150),true);assert.equal(shell.unverifiedAcPower('DC',150),false);
  assert.match(shell.renderPowerLines({station,powerLine:{kind:'AC',powerKw:150,count:1},evaluation:{best:null}}),/Puissance à vérifier/u);
});
