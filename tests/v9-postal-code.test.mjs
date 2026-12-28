import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const ui=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
for(const [typed,code] of [['78210','78210'],[' 78 210 ','78210'],['1000','1000'],['1012 ab','1012 AB'],['SW1A 1AA','SW1A 1AA'],['m1 1ae','M1 1AE']])assert.equal(ui.postalCode(typed),code);
for(const other of ['','Paris','78210 Saint-Cyr','48.80, 2.05','12 rue X','A13','4450-208','123456'])assert.equal(ui.postalCode(other),null,other);
const row=(country_code,city,lat)=>({lat,lon:'2',address:{country_code,city,country:country_code.toUpperCase()}});
assert.deepEqual(ui.postalPlaces('1000',[row('be','Bruxelles','50.8'),row('ch','Lausanne','46.5'),row('be','Bruxelles','50.9'),{}]).map(p=>[p.country,p.label,p.coordinates]),
  [['BE','1000 Bruxelles, BE','50.800000, 2.000000'],['CH','1000 Lausanne, CH','46.500000, 2.000000']]);
assert.deepEqual(ui.postalPlaces('1000',{error:'x'}),[]);
// A country added to TCC must be added to the postal code search as well.
const scopes=[...readFileSync(new URL('../scripts/build_snapshot.py',import.meta.url),'utf8').matchAll(/"engineScopeCountries":(\[[^\]]*\])/g)].map(m=>JSON.parse(m[1]).sort());
assert.ok(scopes.length>0);
for(const scope of scopes)assert.deepEqual(Object.keys(ui.POSTAL_COUNTRIES).sort(),scope,'countries of TCC and of the postal code search differ: complete POSTAL_COUNTRIES in v9-production-shell/bridge.js');
console.log('PASS postal codes');
