// A published price list read in order: the first element that applies gives the price of its kind at each moment.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
import {copyFileSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const require=createRequire(import.meta.url),root=fileURLToPath(new URL('..',import.meta.url));
const folder=mkdtempSync(join(tmpdir(),'engine-'));
copyFileSync(join(root,'runtime-owned/assets/v9/offer-engine.js'),join(folder,'offer-engine.js'));
for(const file of['pricing-engine.js','session-engine.js'])copyFileSync(join(root,'runtime-overrides/assets/v9',file),join(folder,file));
const engine=require(join(folder,'pricing-engine.js')),session=require(join(folder,'session-engine.js'));
const D=[480,1320],N=[1320,480],ALL=[0,1440];
// Guyancourt, 50 kW: 0.60 by day, 0.40 by night, 15 € an hour after 90 minutes by day.
const guyancourt=[[0,.6,...D,0,null],[0,.4,...N,0,null],[2,15,...D,5400,null],[3,15,...D,5400,null]];
// Allego: 15 € an hour once charged, between 45 and 345 minutes after plug-in.
const allego=[[3,0,...ALL,0,2700],[3,15,...ALL,2700,20700],[3,0,...ALL,20700,null],[0,.59,...ALL,0,null]];
const price=(grid,startAt,energyKwh,chargingMinutes,postChargeMinutes=0,more={},pricing={})=>engine.evaluateOffer({id:'x',currency:'EUR',pricing:{type:'exact_grid',grid,rules:[],...pricing}},
  {startAt,stationTimeZone:'Europe/Paris',energyKwh,chargingMinutes,durationMinutes:chargingMinutes+postChargeMinutes,postChargeMinutes,...more});
const near=(q,v)=>{assert.equal(q.complete,true,q.reason);assert.ok(Math.abs(q.totalEur-v)<1e-4,`${q.totalEur} != ${v}`);};

test('hours, durations, parking after the charge',()=>{
  near(price(guyancourt,'2027-01-12T12:00:00Z',20,30),12);
  near(price(guyancourt,'2027-01-12T12:00:00Z',20,120,60),12+22.5);
  // Plugged at 20:00 for ten hours: two hours at 0.60, eight at 0.40, the fee from 21:30 to 22:00.
  near(price(guyancourt,'2027-01-12T19:00:00Z',50,600),50*(2*.6+8*.4)/10+7.5);
  near(price(allego,'2027-01-12T12:00:00Z',20,30,10),11.8);
  near(price(allego,'2027-01-12T12:00:00Z',20,30,60),11.8+45*.25);
  near(price(allego,'2027-01-12T12:00:00Z',20,60,600),11.8+285*.25);
});
test('fixed fee, weekdays, floor and ceiling, energy of the charging curve',()=>{
  const week=[[0,.5,...ALL,0,null,[1,2,3,4,5]],[0,.3,...ALL,0,null],[1,1,...ALL,0,null]];
  near(price(week,'2027-01-15T22:30:00Z',30,60),1+15*.5+15*.3); // Friday 23:30 to Saturday 00:30
  near(price([[0,.6,...ALL,0,null]],'2027-01-12T12:00:00Z',100,60,0,{},{maximumTotalEur:50}),50);
  near(price([[0,.6,...D,0,null],[0,.4,...N,0,null]],'2027-01-12T20:30:00Z',30,60,0,{chargeTimeline:[{offsetMinutes:0,durationMinutes:30,energyKwh:20},{offsetMinutes:30,durationMinutes:30,energyKwh:10}]}),16);
  near(price(week,'2027-01-12T12:00:00Z',10,0),6);
  // 25 € once, when the stay reaches two hours; a fee repeated by a later element stays one fee.
  const late=[[1,25,...ALL,7200,null],[1,1,...ALL,0,null],[0,.5,...ALL,0,null]];
  near(price(late,'2027-01-12T12:00:00Z',20,60,59),11);near(price(late,'2027-01-12T12:00:00Z',20,60,60),35);
  near(price([[1,3,...D,7200,null],[1,3,...ALL,0,null],[0,.5,...ALL,0,null]],'2027-01-12T12:00:00Z',20,180),13);
});
test('clock changes: billed on the hours that really passed',()=>{
  const night=[[2,6,120,240,0,null],[2,0,...ALL,0,null]];
  near(price(night,'2027-03-28T00:00:00Z',10,180),6);   // 01:00 to 05:00: 02:00-03:00 does not exist
  near(price(night,'2027-10-30T23:00:00Z',10,240),18);  // 02:00-03:00 happens twice
});
test('nothing is computed from an incomplete list or session',()=>{
  const bad=(grid,...rest)=>assert.equal(price(grid,...rest).complete,false);
  bad([[0,.6,...D,0,null]],'2027-01-12T20:30:00Z',30,60);bad([],'2027-01-12T12:00:00Z',30,60);bad([[0,-1,...ALL,0,null]],'2027-01-12T12:00:00Z',30,60);
  bad([[0,.6,480,480,0,null]],'2027-01-12T12:00:00Z',30,60);bad(guyancourt,'invalid',30,60);bad(guyancourt,'2027-01-12T12:00:00Z',null,60);
  assert.equal(engine.evaluateOffer({pricing:{type:'exact_grid',grid:guyancourt}},{startAt:'2027-01-12T12:00:00Z',energyKwh:1,durationMinutes:10}).complete,false);
});
test('the session engine gives the same total, whatever the hours crossed',()=>{
  const offer={id:'x',provider:'Electra',kind:'emsp',currency:'EUR',evseIds:['A'],countries:['FR'],pricing:{type:'exact_grid',grid:guyancourt,rules:[{scope:'timeWindow',start:'08:00',end:'22:00',pricePerKwh:.6},{scope:'timeWindow',start:'22:00',end:'08:00',pricePerKwh:.4}]}};
  const s={startAt:'2027-01-12T20:30:00Z',energyKwh:30,chargingMinutes:60,durationMinutes:60,postChargeMinutes:0,chargeTimeline:[{offsetMinutes:0,durationMinutes:60,energyKwh:30}]};
  const station={id:'S',countryCode:'FR',latitude:48.7,longitude:2,offers:[offer],evses:[{id:'A',evseId:'A',connectors:[{id:'c',kind:'DC',powerKw:50,plugName:'CCS'}]}]};
  const {best,incomplete}=session.evaluateStation(station,s);assert.ok(best,JSON.stringify(incomplete));near(best.result,15);
});
test('random lists against a minute by minute reading',()=>{
  let seed=11;const rnd=n=>{seed=(seed*1103515245+12345)%2147483648;return seed%n;};
  for(let i=0;i<400;i++){
    const grid=[];
    for(const kind of[0,1,2,3])for(let j=rnd(4);j>=0;j--){const last=j===0,a=last?0:rnd(24)*60,b=last?1440:(rnd(23)*60+a+60)%1440||1440,from=last||kind<2?0:rnd(6)*1800;if(a===b)continue;
      grid.push([kind,rnd(20)/10,a,b,from,last||kind<2||rnd(2)?null:from+3600*(1+rnd(4)),last||rnd(3)?null:[rnd(7),(rnd(3)+3)]]);}
    const first=Date.UTC(2027,0,4+rnd(9),rnd(24),rnd(60)),charge=1+rnd(700),post=rnd(300),kwh=1+rnd(60);
    let expected=0;const at=(kind,m)=>{const d=new Date(first+3600000+m*60000),c=d.getUTCHours()*60+d.getUTCMinutes();
      return grid.find(([k,,a,b,f,u,days])=>k===kind&&(a<b?c>=a&&c<b:c>=a||c<b)&&m*60>=f&&(u==null||m*60<u)&&(!days||days.includes(d.getUTCDay())))[1];};
    expected+=at(1,0);for(let m=0;m<charge+post;m++)expected+=m<charge?at(0,m)*kwh/charge+at(2,m)/60:at(3,m)/60;
    near(price(grid,new Date(first).toISOString(),kwh,charge,post),expected);
  }
});
test('a price after a limit is due from that limit on, in every way the rules carry it',()=>{
  const rule={scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',currency:'EUR',pricePerKwh:.4,connectionFee:0,chargePerMinute:0,idlePerMinute:0,afterMinutesRate:0,afterMinutesThreshold:0,days:null,ocpiDurationBands:[]};
  const quote=(pricing,chargingMinutes,postChargeMinutes=0,startAt='2027-01-12T09:00:00Z',energyKwh=20)=>engine.evaluateOffer({id:'x',currency:'EUR',pricing},
    {startAt,stationTimeZone:'Europe/Paris',energyKwh,chargingMinutes,durationMinutes:chargingMinutes+postChargeMinutes,postChargeMinutes});
  const day={...rule,scope:'timeWindow',start:'07:00',end:'22:00',ocpiDurationBands:[['ENERGY',10800,null,.4],['TIME',10800,null,.1],['PARKING_TIME',10800,null,.1]]},bands={type:'rules',rules:[rule,day]};
  near(quote(bands,170),8);near(quote(bands,190),9);near(quote(bands,170,60),8+50*.1);near(quote(bands,600,0,'2027-01-12T18:00:00Z'),8); // 19:00 to 05:00: three hours end at 22:00
  assert.deepEqual(quote(bands,190).components.segmentedPricing.segments.map(s=>s.rule.afterMinutesThreshold),[undefined,180]);
  // The same price on the whole stay before and after: nothing changes; the fee follows the length of the stay.
  near(quote({type:'rules',rules:[{...rule,ocpiDurationBands:[['ENERGY',0,900,.4],['ENERGY',900,null,.4],['FLAT',3600,null,2]]}]},50),8);
  near(quote({type:'rules',rules:[{...rule,ocpiDurationBands:[['FLAT',3600,null,2]]}]},50,20),10);
  const all={scope:'allDay'},groups={type:'component_groups',componentGroups:[{kind:'ENERGY',rules:[{...all,pricePerKwh:.5,energyStepWh:1000}]},{kind:'FLAT',rules:[{...all,sessionFeeEur:1,reservationState:'RESERVATION_EXPIRES'},{...all,sessionFeeEur:0}]},
    {kind:'PARKING_TIME',rules:[{...all,idlePerMinute:0,maxDurationMinutes:31,parkingTimeStepSeconds:60},{...all,idlePerMinute:.05,minDurationMinutes:31,parkingTimeStepSeconds:60}]}]};
  near(quote(groups,20,20,undefined,9.3),5+9*.05);near(quote(groups,60,20,undefined,9.3),5+20*.05);near(quote(groups,20,10,undefined,9.3),5);
  // Two prices for the same moment, or a price missing past a limit: no total.
  assert.equal(engine.elapsedGrid({pricing:{type:'rules',rules:[{...rule,maxDurationMinutes:60},{...rule,maxDurationMinutes:90,pricePerKwh:.6}]}},{startAt:'2027-01-12T09:00:00Z',stationTimeZone:'Europe/Paris',durationMinutes:30}),null);
  assert.equal(quote({type:'rules',ocpiFirstMatch:true,rules:[{...rule,maxDurationMinutes:45}]},60).complete,false);
  near(quote({type:'rules',ocpiFirstMatch:true,rules:[{...rule,maxDurationMinutes:45}]},30),8);assert.equal(quote({type:'rules',ocpiFirstMatch:true,rules:[{...rule,maxDurationMinutes:45}]},30,60).complete,false);
  assert.equal(engine.elapsedGrid({pricing:{type:'rules',rules:[rule]}},{startAt:'2027-01-12T09:00:00Z',stationTimeZone:'Europe/Paris',durationMinutes:30}),null);
  // The session engine takes the same path when hours are crossed with a charging curve.
  const station={id:'S',countryCode:'FR',latitude:48.7,longitude:2,offers:[{id:'x',provider:'Electroverse',kind:'emsp',currency:'EUR',evseIds:['A'],countries:['FR'],pricing:bands}],evses:[{id:'A',evseId:'A',connectors:[{id:'c',kind:'AC',powerKw:22,plugName:'T2'}]}]};
  const {best,incomplete}=session.evaluateStation(station,{startAt:'2027-01-12T17:00:00Z',energyKwh:30,chargingMinutes:300,durationMinutes:300,postChargeMinutes:0,chargeTimeline:[{offsetMinutes:0,durationMinutes:300,energyKwh:30}]});
  assert.ok(best,JSON.stringify(incomplete));near(best.result,12+60*.1); // 18:00 to 23:00: the fee from 21:00 to 22:00
});
