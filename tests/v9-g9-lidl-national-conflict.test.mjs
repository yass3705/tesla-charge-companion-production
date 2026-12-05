import assert from 'node:assert/strict';
import test from 'node:test';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require=createRequire(import.meta.url);
const {toFragments}=require('../runtime-owned/assets/v9/adapters/canonical-v9.js');
const fixture=()=>JSON.parse(readFileSync(new URL('./fixtures/g9-lidl-national-position-conflict-20261205.json',import.meta.url)));
test('Lidl reuses only the prior verified location and leaves the disputed point power unknown',()=>{
 const d=fixture(),[s]=toFragments(d);
 assert.deepEqual([s.latitude,s.longitude],[49.74189,0.37025]);
 assert.equal(s.evses.length,6);
 assert.equal(s.evses.find(e=>e.officialEvseId==='FRLDLE00007182').connectors[0].powerKw,null);
 assert.equal(s.evses.find(e=>e.officialEvseId==='FRLDLE00007183').connectors[0].powerKw,120);
 assert.equal(d.stations[0].latitude,49.73219);
 assert.equal(d.connectors.find(c=>c.evseId===d.evses.find(e=>e.officialEvseId==='FRLDLE00007182').id).powerKw,120);
});
test('a different national generation or station coordinates do not inherit this hand-reviewed override',()=>{
 const d=fixture();d.source.artifactSha256='0'.repeat(64);
 const [s]=toFragments(d);
 assert.deepEqual([s.latitude,s.longitude],[49.73219,0.3691]);
 assert.equal(s.evses.find(e=>e.officialEvseId==='FRLDLE00007182').connectors[0].powerKw,120);
});
