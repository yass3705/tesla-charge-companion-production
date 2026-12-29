import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const ui=require('../v9-production-shell/bridge.js');
const station={id:'S',countryCode:'FR',physicalOperator:{name:'Tesla',id:'tesla'},evses:[{id:'E',connectors:[{kind:'DC',powerKw:150}]}],offers:[]};
const noPrice=ui.renderTariffs({best:null,alternatives:[],incomplete:[]},station);
assert.match(noPrice,/data-v9-tariff-state="missing"/);
assert.match(noPrice,/Aucune offre exploitable trouvée/);
assert.equal((noPrice.match(/v9-tariff-row/g)||[]).length,3);
const invalid={offerId:'electra-x',provider:'Electra',kind:'roaming',total:null,comparable:false,result:{complete:false,reason:'unknown_component'}};
const unclear=ui.renderTariffs({best:null,alternatives:[],incomplete:[invalid]},station);
assert.match(unclear,/Tarif incalculable/);
assert.match(unclear,/Offre identifiée, mais les conditions/);
assert.match(unclear,/data-v9-tariff-state="unresolved"/);
assert.match(ui.renderStationLinks(station),/Réseau Tesla/);
assert.match(ui.renderStationLinks(station),/TESLA · export Mac/);
assert.doesNotMatch(ui.renderStationLinks({...station,physicalOperator:{name:'Other'}}),/Réseau Tesla/);
console.log('V9 Lot 3 lane and Tesla clarity OK');

{
  const {sessionCostRows}=await import('node:module').then(({createRequire})=>
    createRequire(import.meta.url)('../v9-production-shell/bridge.js'));
  for(const [billed,expectedRoute] of [[24,2],[20,0]]){
    const rows=sessionCostRows({energy:12,connectionFee:1},
      {requestedEnergyKwh:20,billedEnergyKwh:billed},13,false);
    assert.equal(rows[1].amount,expectedRoute);
    assert.equal(rows.slice(0,-1).reduce((sum,row)=>sum+row.amount,0),rows.at(-1).amount);
  }
}
