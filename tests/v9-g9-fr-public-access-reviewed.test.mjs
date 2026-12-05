import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require=createRequire(import.meta.url);
const {hasReviewedPublicAccessHold:held}=require('../v9-production-shell/bridge.js');
const examples=JSON.parse(readFileSync(new URL('./fixtures/g9-fr-public-access-reviewed-20261205.json',import.meta.url)));
test('holds all 16 exact recent records and 10 established production counterparts',()=>{
  assert.equal(examples.filter(x=>x.source==='dec5').length,16);
  assert.equal(examples.filter(x=>x.source==='prod').length,10);
  for(const x of examples)assert.ok(held(x.station),x.station.name);
});
test('does not hold a private-land public charger, a mixed entity or a conflicting identity',()=>{
  for(const x of examples){
    for(const patch of [{countryCode:'BE'},{address:'other parking'},{physicalOperator:{name:'another operator'}},
      {evses:[...x.station.evses,{officialEvseId:'NEW-CANDIDATE-NOT-EXCLUDED'}]},
      {evses:[{officialEvseId:'NOT-EXCLUDED'}]}]){
      assert.equal(held({...x.station,...patch}),false);
    }
  }
  assert.equal(held({countryCode:'FR',name:'Parking privé à usage public',physicalOperator:{name:'Lidl France'},
    address:'161 Route du Havre',evses:[{officialEvseId:'FRLDLE00007182'}]}),false);
});
