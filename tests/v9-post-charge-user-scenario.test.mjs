import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const require=createRequire(import.meta.url), shell=require('../v9-production-shell/bridge.js');
const pricing=require('../runtime-overrides/assets/v9/pricing-engine.js');
const runtime={TCCV9OfferEngine:require('../runtime-owned/assets/v9/offer-engine.js'),TCCV9PricingEngine:pricing};
runInNewContext(readFileSync(new URL('../runtime-overrides/assets/v9/session-engine.js',import.meta.url),'utf8'),runtime);
const api=runtime.TCCV9SessionEngine;
const exact='IT*A2M*EXAMPLE',other='IT*A2M*OTHER';
const station={id:'it:test',name:'Test de portée',countryCode:'IT',timeZone:'Europe/Rome',
  evses:[{id:exact,connectors:[{id:'prise-A',kind:'DC',powerKw:50}]},
    {id:other,connectors:[{id:'prise-B',kind:'DC',powerKw:50}]}]};
const a2a={id:'offre-directe-A',kind:'direct',sourceId:'italy-verified-offers',countries:['IT'],currency:'EUR',
  provider:'A2A e-moving',verifiedScope:'exact_evse',evseIds:[exact],directOperatorOnly:true,
  metadata:{occupancyPolicy:{graceAfterEnergyEndMinutes:60}},pricing:{type:'kwh',pricePerKwh:.5,
    postChargeFee:{graceMinutes:0,eurPerMinute:.2}}};
station.offers=[a2a];
const startAt='2026-10-15T12:00:00Z';
const sess={startAt,energyKwh:20,durationMinutes:72,chargingMinutes:30,postChargeMinutes:42,timeZone:'Europe/Rome'};
const expectedOfficial=api.evaluateStation(station,sess);
const ui=api.evaluateStation(station,sess,{buildPostChargeScenarios:true});
assert.equal(ui.best,null,'an uncertain tariff remains absent from verified ranking');
const price=ui.incomplete[0], context=price.postChargeScenario;
assert.equal(price.result.reason,'conflicting_a2a_post_charge_grace');
assert.deepEqual(JSON.parse(JSON.stringify(price.result)),JSON.parse(JSON.stringify(expectedOfficial.incomplete[0].result)));
assert.equal(price.connectorId,'prise-A');assert.equal(context.grace,null);assert.equal(context.base,10);
assert.equal(api.simulatePostChargeScenario(context).reason,'post_charge_grace_required');
assert.equal(api.simulatePostChargeScenario(context,{include:false}).total,10);
assert.equal(api.simulatePostChargeScenario(context,{graceMinutes:60}).total,10);
const chosen=api.simulatePostChargeScenario(context,{graceMinutes:30});
assert.equal(chosen.total,12.4);assert.equal(chosen.postCharge,2.4);assert.equal(chosen.official,false);
assert.equal(api.simulatePostChargeScenario(context,{graceMinutes:0}).total,18.4);
assert.equal(api.simulatePostChargeScenario(context,{graceMinutes:-1}).complete,false);
assert.equal(station.offers[0].pricing.postChargeFee.graceMinutes,0,'no source mutation');
const aMarkup=shell.renderTariffs(ui,{...station,evses:[station.evses[0]]});
assert.match(aMarkup,/Simuler les frais après charge/);
assert.match(aMarkup,/Franchise contradictoire après la charge/);
assert.match(aMarkup,/Signaler une erreur ou une règle ambiguë/);
assert.doesNotMatch(aMarkup,/data-v9-effective-total=/);
const bMarkup=shell.renderTariffs(ui,{...station,evses:[station.evses[1]]});
assert.doesNotMatch(bMarkup,/data-v9-post-charge=/,'neighbour connector cannot inherit simulation');
const noDwell=api.evaluateStation(station,{...sess,postChargeMinutes:0,durationMinutes:30},{buildPostChargeScenarios:true});
assert.equal(noDwell.best.total,10); assert.equal(noDwell.best.postChargeScenario,null);
const freeOrUnknown={...a2a,id:'test-unknown',metadata:{postChargeFeeUnknown:true},pricing:{type:'kwh',pricePerKwh:.5,minimumTotalEur:15}};
const uv=api.evaluateStation({...station,offers:[freeOrUnknown]},sess,{buildPostChargeScenarios:true});
assert.equal(uv.incomplete[0].result.reason,'post_charge_fee_unknown_for_station');
const uc=uv.incomplete[0].postChargeScenario;
assert.equal(api.simulatePostChargeScenario(uc,{graceMinutes:30}).reason,'post_charge_rate_required');
assert.equal(api.simulatePostChargeScenario(uc,{graceMinutes:30,ratePerMinute:.6}).total,17.2);
assert.equal(api.simulatePostChargeScenario(uc,{include:false}).total,15,'keep minimum invoice even in a personal scenario');
const unsupported={...freeOrUnknown,metadata:{...freeOrUnknown.metadata,tariffAmbiguous:true}};
assert.equal(api.evaluateStation({...station,offers:[unsupported]},sess,{buildPostChargeScenarios:true}).incomplete[0].postChargeScenario,null);
const xssMeta={...station,name:'<img src=x onerror=alert(1)>'};
assert.doesNotMatch(shell.renderTariffs(ui,xssMeta),/<img/);
const report=shell.tariffReviewReport({station:station.name,stationId:station.id,pointIds:[exact],connectorIds:['prise-A'],
  channel:'Direct',offers:[{id:a2a.id,reason:price.result.reason}],country:'IT'},'voir reçu sans données personnelles',{include:true,graceMinutes:60});
assert.match(report,/Prises : prise-A/);assert.match(report,/Canal : Direct/);
assert.match(report,/conflicting_a2a_post_charge_grace/);assert.match(report,/graceMinutes":60/);
const handlers=new Map();
const out={textContent:''}, checked={checked:true}, grace={value:'30'}, rate={value:''};
const fields={'v9-post-charge-result':out,'v9-post-charge-include':checked,'v9-post-charge-grace':grace,'v9-post-charge-rate':rate};
const form={dataset:{v9PostCharge:JSON.stringify(context)},querySelector:s=>fields[s.slice(1)],
  querySelectorAll:()=>[grace,rate]};
const w={TCCV9SessionEngine:api,document:{addEventListener:(name,fn)=>handlers.set(name,fn)}};
shell.bindTariffReviews(w);handlers.get('change')({target:{closest:()=>form}});
assert.match(out.textContent,/Simulation personnelle/);assert.match(out.textContent,/12,40/);
checked.checked=false;handlers.get('change')({target:{closest:()=>form}});
assert.match(out.textContent,/hors frais après charge/);assert.equal(grace.disabled,true);
console.log('G6/G7 personal occupancy scenarios: exact scope, verification untouched, controls and report PASS');
const absent={...a2a,metadata:{},pricing:{...a2a.pricing,postChargeFee:{eurPerMinute:.2}}};
assert.equal(pricing.evaluateOffer(absent,sess).reason,'post_charge_grace_required','absence never defaults to 0');
assert.equal(pricing.evaluateOffer(absent,{...sess,postChargeMinutes:0,durationMinutes:30}).totalEur,10);
const known={...absent,pricing:{...absent.pricing,postChargeFee:{eurPerMinute:.2,graceMinutes:0}}};
assert.equal(pricing.evaluateOffer(known,sess).totalEur,18.4,'explicit zero remains valid');
assert.match(aMarkup,/Recharge hors frais après charge : 10,00/);
assert.match(aMarkup,/Supplément après charge : à confirmer/);
const hourFields={simDate:'2026-10-15',simTime:'12:00',simUnplugTime:'14:00',simNow:'30',simTarget:''};
const fieldsWindow={document:{getElementById:id=>id in hourFields?{value:hourFields[id]}:null}};
assert.equal(shell.readInputs(fieldsWindow).targetSoc,100);
assert.equal(shell.readInputs(fieldsWindow).assumedFullTarget,true);
hourFields.simTarget='80';
assert.equal(shell.readInputs(fieldsWindow).targetSoc,80);
assert.equal(shell.readInputs(fieldsWindow).assumedFullTarget,false);
hourFields.simTarget='';hourFields.simUnplugTime='';
assert.equal(shell.readInputs(fieldsWindow).targetSoc,null,'a target is still needed without a departure time');
const sortInput=[{index:0,base:4,estimate:null,currency:'EUR'},
  {index:1,base:3,estimate:15,currency:'EUR'},{index:2,base:2,estimate:null,currency:'EUR'},
  {index:3,base:null,estimate:null,currency:''},{index:4,base:7,estimate:10,currency:'EUR'}];
const groups=shell.sortScenarioRows(sortInput);
assert.deepEqual(groups.estimated.map(x=>x.index),[4,1]);
assert.deepEqual(groups.pending.map(x=>x.index),[2,0]);
assert.deepEqual(groups.withoutBase.map(x=>x.index),[3]);
assert.deepEqual(sortInput.map(x=>x.index),[0,1,2,3,4],'never reorder the primary list');
assert.match(aMarkup,/Total à confirmer/);
