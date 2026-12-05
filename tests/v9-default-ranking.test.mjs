import assert from 'node:assert/strict';
import bridge from '../v9-production-shell/bridge.js';

function documentStub() {
  const select={
    value:'balanced',
    options:[{value:'balanced',defaultSelected:true},{value:'price'},{value:'distance'}],
    appendChild(option){this.options.push(option);},
    reset(){this.value=this.options.find(o=>o.defaultSelected)?.value;},
  };
  return {select,w:{document:{getElementById:id=>id==='simRanking'?select:null,createElement:()=>({})}}};
}

const {select,w}=documentStub();
bridge.installRankingOption(w,{mode:'candidate'});
assert.equal(select.value,'costPerKm');
assert.equal(bridge.readInputs(w).rankingMode,'costPerKm');
assert.equal(select.options.find(o=>o.value==='costPerKm').textContent,'Coût au km récupéré');
assert.deepEqual(select.options.map(o=>o.value),['balanced','price','distance','costPerKm','totalTime']);
select.value='price';
assert.equal(bridge.readInputs(w).rankingMode,'price','a manual choice is not overwritten');
select.reset();
assert.equal(bridge.readInputs(w).rankingMode,'costPerKm','form reset restores the default');
assert.equal(bridge.readInputs({document:{getElementById:()=>null}}).rankingMode,'costPerKm');
const shadow=documentStub();
bridge.installRankingOption(shadow.w,{mode:'shadow'});
assert.equal(shadow.select.value,'balanced','do not change the stable view in shadow');
assert.ok(shadow.select.options.find(o=>o.value==='balanced').defaultSelected);

const rows=[
  {station:{id:'lower-total'},total:3,costPerKm:.12,distanceKm:1},
  {station:{id:'lower-cost-per-km'},total:6,costPerKm:.09,distanceKm:3},
  {station:{id:'missing-km'},total:1,costPerKm:null,distanceKm:2},
  {station:{id:'unpriced'},total:null,costPerKm:null,distanceKm:0},
];
const ids=rs=>rs.map(r=>r.station.id);
assert.deepEqual(ids(bridge.rankRows(rows)),['lower-cost-per-km','lower-total','missing-km','unpriced']);
assert.deepEqual(ids(bridge.rankRows(rows,'price')),['missing-km','lower-total','lower-cost-per-km','unpriced']);
console.log('Candidate defaults to recovered cost/km; other sorting, missing values, reset and shadow PASS');
