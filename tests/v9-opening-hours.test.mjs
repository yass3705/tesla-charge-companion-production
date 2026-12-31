import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const shell=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const week=(days,...spans)=>({kind:'weekly',limited:true,days:Object.fromEntries(days.map(day=>[day,spans]))});
const lidl={countryCode:'FR',access:{...week([1,2,3,4,5,6],['08:30','20:00']),days:{...week([1,2,3,4,5,6],['08:30','20:00']).days,0:[['08:30','12:15']]}}};
const at=(date,time,unplug=null,next=false)=>shell.arrivalOf({date,time,startAt:`${date}T${time}:00Z`,disconnectAt:unplug?new Date(Date.parse(`${date}T${unplug}:00Z`)+(next?864e5:0)).toISOString():null});
const say=(station,arrival,charge=null)=>shell.openingLines(station,arrival,charge).map(([,label])=>label);
// 28/12/2026 is a Monday.
assert.deepEqual(say(lidl,at('2026-12-28','19:21')),['Ouvert jusqu’à 20:00','Horaires déclarés le lundi : 08:30–20:00']);
assert.deepEqual(say(lidl,at('2026-12-28','19:21'),59),['Ouvert jusqu’à 20:00','Ferme avant la fin de la charge','Horaires déclarés le lundi : 08:30–20:00']);
assert.deepEqual(say(lidl,at('2026-12-28','19:21','20:21'),20)[1],'Ferme avant ton débranchement (20:21)');
assert.equal(say(lidl,at('2026-12-28','21:16'))[0],'Fermé à ton arrivée · ouvre mardi à 08:30');
assert.equal(say(lidl,at('2026-12-28','07:00'))[0],'Fermé à ton arrivée · ouvre à 08:30');
assert.equal(say(lidl,at('2026-12-28','20:00'))[0],'Fermé à ton arrivée · ouvre mardi à 08:30','closing time itself is closed');
assert.equal(say(lidl,at('2026-12-26','21:00'))[0],'Fermé à ton arrivée · ouvre dimanche à 08:30','Saturday evening goes on with Sunday');
const dealer={countryCode:'FR',access:{...week([1,2,3,4,5],['08:00','12:00'],['14:00','19:00'])}};
assert.deepEqual(say(dealer,at('2026-12-28','12:30')),['Fermé à ton arrivée · ouvre à 14:00','Horaires déclarés le lundi : 08:00–12:00, 14:00–19:00']);
assert.deepEqual(say(dealer,at('2027-01-03','10:00')),['Fermé à ton arrivée · ouvre lundi à 08:00','Horaires déclarés le dimanche : fermé']);
const oneDay={countryCode:'FR',access:week([1],['08:00','12:00'])};
assert.equal(say(oneDay,at('2026-12-28','13:00'))[0],'Fermé à ton arrivée · ouvre lundi à 08:00','next week, not today');
const whole={countryCode:'FR',access:week([0,1,2,3,4,5,6],['00:00','24:00'])};
assert.deepEqual(say(whole,at('2026-12-28','21:16'),5000),['Ouvert 24 h/24 selon l’opérateur']);
const late={countryCode:'FR',access:{kind:'weekly',days:{5:[['22:00','24:00']],6:[['00:00','02:00'],['20:00','24:00']],0:[['00:00','01:00']]}}};
assert.equal(say(late,at('2027-01-01','23:00'))[0],'Ouvert jusqu’à samedi 02:00');
assert.equal(say(late,at('2027-01-02','23:00'))[0],'Ouvert jusqu’à dimanche 01:00','past the end of the week');
const weekdays={countryCode:'FR',access:week([1,2,3,4,5],['00:00','24:00'])};
assert.equal(say(weekdays,at('2026-12-28','23:00'))[0],'Ouvert jusqu’à vendredi 24:00');
assert.equal(say(weekdays,at('2027-01-01','23:00'))[0],'Ouvert jusqu’à 24:00');
// Nothing declared is said, never guessed, and never sent to the end of the list.
const unknown={countryCode:'FR',access:{kind:'unknown',limited:false,raw:[]}};
assert.deepEqual(shell.openingLines(unknown,at('2026-12-28','21:16')),[['unknown','Horaires non précisés']]);
assert.equal(shell.openingAt(unknown,at('2026-12-28','21:16')),null);
assert.deepEqual(shell.openingLines({...unknown,countryCode:'DE'},at('2026-12-28','21:16')),[],'no hours are read there yet');
assert.deepEqual(shell.openingLines(lidl,null),[]);
// Netherlands: only the requested day is known.
const dutch=(date,intervals)=>({countryCode:'NL',access:{kind:'ocpi',limited:true,date,intervals}});
assert.equal(say(dutch('2026-12-28',[['08:00','18:00']]),at('2026-12-28','19:00'))[0],'Fermé à ton arrivée');
assert.equal(say(dutch('2026-12-28',[['08:00','24:00']]),at('2026-12-28','19:00'))[0],'Ouvert à ton arrivée');
assert.equal(shell.openingAt(dutch('2026-12-27',[['08:00','18:00']]),at('2026-12-28','19:00')),null,'another day says nothing');
assert.deepEqual(at('2026-12-28','21:16','08:16',true),{date:'2026-12-28',time:'21:16',stayMinutes:660,unplug:'08:16'});
// Tesla: Monday is day 0, one range a day, sometimes the hours after midnight beside it.
const tesla=(countryCode,...days)=>({countryCode,access:{limited:days.length>0,days:Object.fromEntries(Array.from({length:7},(_,d)=>[d,days.length?days[d]??days[0]:{open:true,start:'00:00',end:'24:00'}])),afterCloseMode:'exit_allowed'}});
const shop=[...Array(6).fill({open:true,start:'09:00',end:'19:30'}),{open:true,start:'09:00',end:'12:30'}];
assert.deepEqual(say(tesla('FR',...shop),at('2026-12-28','19:21')),['Ouvert jusqu’à 19:30','Horaires déclarés le lundi : 09:00–19:30']);
assert.equal(say(tesla('FR',...shop),at('2027-01-03','13:00'))[0],'Fermé à ton arrivée · ouvre lundi à 09:00','Sunday is the last day of Tesla');
assert.equal(say(tesla('DE',...Array(6).fill({open:true,start:'08:00',end:'20:00'}),{open:false}),at('2027-01-03','13:00'))[1],'Horaires déclarés le dimanche : fermé');
assert.deepEqual(say(tesla('BE'),at('2026-12-28','03:00')),['Ouvert 24 h/24 selon l’opérateur']);
assert.equal(say(tesla('CH',{open:true,start:'06:00',end:'23:59',more:[['00:00','01:30']]}),at('2026-12-28','23:00'))[0],'Ouvert jusqu’à mardi 01:30');
assert.equal(shell.openingAt({countryCode:'DE',access:{limited:true,days:{0:{open:true,start:'08:00',end:'20:00'}}}},at('2026-12-28','12:00')),null,'part of a week says nothing');
// Hours declared for one post and not for its neighbour: still one place, as before the hours were read.
const post=(id,access,lon)=>({id,countryCode:'FR',name:'Lidl Centre',address:'4 rue du Port, 76600 Le Havre',physicalOperator:{name:'LIDL'},latitude:49.49,longitude:lon,access});
const site=(...access)=>new Set([...shell.physicalSiteGroups(access.map((a,i)=>post('p'+i,a,.12+i*.0001)),st=>st.id).values()].map(g=>g.key)).size;
assert.equal(site(unknown.access,unknown.access),1);
assert.equal(site(lidl.access,unknown.access),1);
assert.equal(site(lidl.access,dealer.access),1);
// A closed place is kept, after every open one, and its card says so.
const ranked=[dealer,unknown,lidl,whole].map((x,i)=>({station:{...x,id:i}}));
assert.deepEqual(shell.openFirst(ranked,at('2026-12-28','12:30')).map(r=>r.station.id),[1,2,3,0]);
assert.deepEqual(shell.openFirst(ranked,at('2026-12-28','21:16')).map(r=>r.station.id),[1,3,0,2]);
assert.deepEqual(shell.openFirst(ranked,null).map(r=>r.station.id),[0,1,2,3]);
const priced={offerId:'o',provider:'CPO',kind:'direct',total:5.7,currency:'EUR',targetCurrency:'EUR',comparable:true,result:{complete:true,totalEur:5.7,components:{connectionFee:1,chargingTime:4.7}}};
const row=access=>({station:{...post('p',access,.12),offers:[{id:'o',provider:'CPO',kind:'direct',pricing:{type:'time_of_use',rules:[{scope:'allDay',chargePerMinute:.08,connectionFee:1}]}}],evses:[{id:'E',pdcIds:['E'],connectors:[{kind:'AC',powerKw:22}]}]},
  powerLine:{kind:'AC',powerKw:22,count:1},displayPowerKw:22,distanceKm:3,plan:{chargingMinutes:59},evaluation:{best:priced,alternatives:[],incomplete:[]}});
const card=(access,arrival)=>shell.renderStationCard(shell.stationCards([row(access)])[0],0,{displayFxRates:{EUR:1},selectedSubscriptions:['belib-nonresident'],hasEndTime:true,arrival});
const shut=card(dealer.access,at('2026-12-28','21:16','08:16',true));
assert.match(shut,/Fermé à ton arrivée · ouvre mardi à 08:00/);
assert.match(shut,/Branché 11 h 00 min, de 21:16 à 08:16/);
assert.match(shut,/Après la charge : encore 10 h 01 min branché, rien de plus à payer d’après ce tarif\. Le prix à la minute compte seulement pendant la charge\./);
assert.match(shut,/de 21:16 à 08:16 · rien de plus à payer après la charge d’après ce tarif</);
assert.doesNotMatch(shut,/belib/);
const parked=row(whole.access);parked.evaluation.best={...priced,result:{...priced.result,components:{...priced.result.components,parkingTime:3}}};
assert.doesNotMatch(shell.renderStationCard(shell.stationCards([parked])[0],0,{displayFxRates:{EUR:1},selectedSubscriptions:[],hasEndTime:true,arrival:at('2026-12-28','21:16','08:16',true)}),/rien de plus/,'a price that bills the time after the charge');
assert.doesNotMatch(card(whole.access,at('2026-12-28','21:16')),/Branché|Après la charge/,'no unplugging time: nothing is said about it');
console.log('PASS opening hours at arrival');
