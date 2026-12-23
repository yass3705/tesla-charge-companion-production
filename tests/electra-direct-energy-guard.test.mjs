import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const shell=require('../v9-production-shell/bridge.js');
const offer={id:'electra-direct-exact:FR1:new',provider:'Electra',kind:'direct',sourceId:'france-electra-direct-exact',
  evseIds:['FRP1'],metadata:{verified:true,electraDirectCongestionUnverified:true}};
const safe={startSoc:20,arrivalSoc:20,targetSoc:80,postChargeMinutes:0};
assert.equal(shell.guardElectraDirectCongestion([offer],safe)[0],offer);
for(const s of [{...safe,targetSoc:null},{...safe,postChargeMinutes:null},{...safe,targetSoc:81},{...safe,postChargeMinutes:1}]){
  assert.equal(shell.guardElectraDirectCongestion([offer],s)[0].metadata.incompletePricingReason,'electra_direct_congestion_unverified');
  assert.equal(shell.guardElectraDirectCongestion([offer],s,false)[0],offer);
}
assert.equal(shell.guardElectraDirectCongestion([offer],safe,true,{startSoc:null,targetSoc:80})[0].metadata.incompletePricingReason,'electra_direct_congestion_unverified');
const station={countryCode:'FR',offers:[offer],evses:[{id:'cfg',aliases:['irve-pdc:FRP1','irve-pdc:FRP2'],pdcIds:['FRP1','FRP2'],stalls:2,connectors:[{id:'cfg:connector',kind:'DC',powerKw:400}]}]};
const parts=shell.partitionElectraDirectPdcGroups(station);
assert.equal(parts.length,2);
assert.deepEqual(parts.flatMap(p=>p.pdcIds),['FRP1','FRP2']);
assert.ok(parts.every(p=>p.connectors[0].id==='cfg:connector'&&p.aliases.includes('cfg')));
assert.ok(!parts[0].aliases.includes('irve-pdc:FRP2'));
assert.equal(shell.guardElectraDirectPdcCoverage([offer],[parts[0]])[0],offer);
assert.equal(shell.guardElectraDirectPdcCoverage([offer],station.evses)[0].metadata.incompletePricingReason,'electra_direct_group_scope_unverified');
const other={...offer,sourceId:'foreign',provider:'Plenitude direct'};
assert.equal(shell.guardElectraDirectCongestion([other],{targetSoc:100})[0],other);
assert.equal(shell.partitionElectraDirectPdcGroups({...station,offers:[other]}),station.evses);
console.log('Electra DIRECT dedicated guard/partition fixture passed');
