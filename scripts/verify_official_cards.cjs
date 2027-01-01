// Every distinct price written from an official card, evaluated by the exact deployed engine.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
// The files the site serves, or this checkout's own modules over the inherited ones, as they are packaged.
const folder=process.env.TCC_DEPLOYED_ENGINE_DIR||fs.mkdtempSync(path.join(require('node:os').tmpdir(),'tcc-engine-'));
assert.ok(path.isAbsolute(folder));
if(!process.env.TCC_DEPLOYED_ENGINE_DIR){
  for(const part of ['runtime-owned','runtime-overrides'])fs.cpSync(path.join(__dirname,'..',part,'assets/v9'),folder,{recursive:true});
  process.on('exit',()=>fs.rmSync(folder,{recursive:true,force:true}));
}
const adapter=require(path.join(folder,'adapters/direct-offers.js')),dataEngine=require(path.join(folder,'data-engine.js')),pricing=require(path.join(folder,'pricing-engine.js')),sessions=require(path.join(folder,'session-engine.js'));
// As the application does: a stay across two published hours is read again as a whole when the first reading refuses it.
const engine={evaluateOffer(offer,session){const quote=pricing.evaluateOffer(offer,session);const whole=quote.complete?null:sessions.evaluateAcrossWindows(offer,session,quote);return whole?.complete?{currency:offer.currency,...whole}:quote;}};
const {cards,samples}=JSON.parse(fs.readFileSync(0,'utf8'));
const close=(a,b,m)=>assert.ok(Math.abs(a-b)<0.011,`${m}: ${a} != ${b}`);
// Tuesday 12 January 2027, winter: Rome and Zurich are UTC+1.
const at=(hour,day=12)=>new Date(Date.UTC(2027,0,day,hour-1)).toISOString();
const KWH=20,out={};
// Public networks: the published terms counted minute by minute, apart from the engine.
const within=(clock,from,to)=>from<to?clock>=from&&clock<to:clock>=from||clock<to;
// A price of the time plugged in. Null where the page can be read in several ways that do not give the same total.
function stayed(t,clock,charging,total){
  const span=m=>t.stay.findIndex(h=>h.from==='00:00'&&h.to==='24:00'||within(clock(m),h.from,h.to));
  const read=(again,whole)=>{
    let sum=0,paid=0,cost=0,kwh=0,start=0;
    for(let m=0;m<=total;m++){
      const here=m<total?span(m):-1,before=m?span(m-1):here;
      if(m===total||here!==before){const h=t.stay[before];sum+=Math.min(cost,h.cap??Infinity)+(h.flat||0)+(h.extraKwh?Math.max(0,whole?Math.min(kwh,KWH-h.extraKwh.over):kwh-h.extraKwh.over)*h.extraKwh.eurPerKwh:0);cost=kwh=0;start=m;}
      if(m===total)break;
      const tiers=t.stay[here].tiers;
      if(tiers&&m>=paid){const [,price,block]=tiers.filter(x=>x[0]<=m-(again?start:0)).pop();cost+=price;paid=m+block;}
      if(m<charging)kwh+=KWH/charging;
    }
    return sum;
  };
  const totals=[[false,false],[false,true],...(t.stayFromPlugIn?[]:[[true,false],[true,true]])].map(way=>read(...way));
  return Math.max(...totals)-Math.min(...totals)>.005?null:totals[0];
}
function published(t,hour,charging,total,date=12){
  const weekday=m=>new Date(Date.UTC(2027,0,date,hour)+m*60000).getUTCDay();
  // A fee after charging that is not settled is in neither count: the application says that it is left out.
  const clock=m=>{const x=(hour*60+m)%1440;return String(Math.floor(x/60)).padStart(2,'0')+':'+String(x%60).padStart(2,'0');};
  if(t.stay)return stayed(t,clock,charging,total);
  const step=t.startedKwh?1:(t.unitWh||0)/1000,kwh=step?Math.ceil(KWH/step-1e-9)*step:KWH;
  if(t.startedBetween&&!within(clock(0),...t.startedBetween))t={...t,late:[]};
  let sum=(t.sessionFee||0)+(t.perMinute||0)*total+(t.kwh||0)*kwh;
  if(t.hours)for(let m=0;m<total;m++){const h=t.hours.find(h=>within(clock(m),h.from,h.to)&&(!h.days||h.days.includes(weekday(m))));if(m<charging)sum+=KWH/charging*h.kwh;sum+=h.perMinute||0;}
  for(const f of t.late||[]){
    if(f.stepMinutes){sum+=Math.ceil(Math.max(0,total-f.afterMinutes)/f.stepMinutes)*f.stepMinutes*f.eurPerMinute;continue;}
    let fee=0;const nights={};
    for(let m=f.phase==='idle'?Math.max(charging,f.afterMinutes):f.afterMinutes;m<Math.min(total,f.untilMinutes||Infinity);m++){if(f.from&&!within(clock(m),f.from,f.to))continue;
      if(f.nightCap&&within(clock(m),f.nightCap.from,f.nightCap.to)){const n=Math.floor((hour*60+m-Number(f.nightCap.from.slice(0,2))*60)/1440);nights[n]=(nights[n]||0)+f.eurPerMinute;}else fee+=f.eurPerMinute;}
    sum+=Math.min(fee,f.maximumEur||Infinity)+Object.values(nights).reduce((a,b)=>a+Math.min(b,f.nightCap.eur),0);}
  if(t.idle?.hours)for(let m=charging;m<total;m++)sum+=t.idle.hours.find(h=>within(clock(m),h.from,h.to)).eurPerMinute;
  else if(t.idle){let minutes=0;for(let m=Math.max(charging+t.idle.graceMinutes,t.idle.connectedMinutes||0);m<total;m++)if(!t.idle.exempt||!within(clock(m),...t.idle.exempt))minutes++;
    sum+=t.idle.blockEur?Math.ceil(minutes/t.idle.blockMinutes)*t.idle.blockEur:minutes*t.idle.eurPerMinute;}
  return Math.min(Math.max(sum,(t.minimumKwh||0)*(t.kwh||0)),t.maximum||Infinity);
}
const STAYS=[[9,30,30],[9,30,130],[21,90,500],[8,60,4000],[9,30,300],[13,60,900],[16,120,120],[21,60,700],[3,45,400],[7,120,300,16]]; // Hour, minutes charging, minutes plugged, day (a Tuesday unless said).
// French offers: price of 20 kWh at three moments, then the same session left plugged for five hours.
function french(card,part,offer,rule,zone){
  const t=cards[card].tariff,id=offer.id,power={'bp-pulse-standard-0-44':22,'bp-pulse-rapid-45-149':50}[id]||150;
  const quote=(hour,total)=>{const start=at(hour);const r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:zone,energyKwh:KWH,chargingMinutes:30,durationMinutes:total,postChargeMinutes:total-30,
    postChargeStartAt:new Date(Date.parse(start)+1800000).toISOString()});assert.equal(r.complete,true,`${id}: ${r.reason}`);assert.equal(r.currency,'EUR',id);return r.totalEur??r.total;};
  const station=(evse,operator)=>({id:'x',countryCode:'FR',physicalOperator:operator,networkBrand:operator,evses:[{id:evse,connectors:[{kind:'DC',powerKw:power}]}]});
  if(offer.evseIds){assert.ok(dataEngine.ruleMatchesStation(rule,{...station(offer.evseIds[0],(offer.operatorIds||offer.operatorAliases||[])[0]||'X'),networkBrand:(offer.networkAliases||[])[0]||'X'}),'EVSE scope '+id);
    assert.ok(!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1','X')),'exact EVSE scope '+id);}
  else assert.ok(dataEngine.ruleMatchesStation(rule,station('FRXXXE1',offer.operatorAliases[0]))&&!dataEngine.ruleMatchesStation(rule,station('FRXXXE1','Someone else')),'operator scope '+id);
  if(t.zones||t.points){
    const who=id.replace('official-card-fr-','').split('-')[1],prices=(t.points||Object.values(t.zones).flat()).map(x=>x.prices[who]).filter(Boolean);
    const total=(hour,charging,all,date)=>{const start=at(hour,date),r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:zone,energyKwh:KWH,chargingMinutes:charging,durationMinutes:all,
      postChargeMinutes:all-charging,postChargeStartAt:new Date(Date.parse(start)+charging*60000).toISOString()});
      if(r.reason==='stay_schedule_reading_open')return null;
      assert.equal(r.complete,true,`${id}: ${r.reason}`);assert.equal(r.currency,'EUR',id);return r.totalEur??r.total;};
    const same=(a,b)=>a===null||b===null?a===b:Math.abs(a-b)<0.02;
    const found=STAYS.map(stay=>total(...stay));
    assert.ok(prices.some(p=>STAYS.every((stay,i)=>same(published(p,...stay),found[i]))),`${id}: ${JSON.stringify(offer.pricing)} gives ${found} and equals no published price`);
    if(part==='subscriptionOffers')assert.ok(offer.monthlyFeeEur>=0,id);
    return;
  }
  let day,noon,night,session=0,late=null;
  if(card==='fastned_fr')day=t.FR[{'fastned-standard':'direct','fastned-app':'app','fastned-gold':'gold'}[id]];
  else if(card==='bppulse_fr')day=t[{'bp-pulse-standard-0-44':'upTo44','bp-pulse-rapid-45-149':'from45To149','bp-pulse-ultra-150-400':'from150To400'}[id]];
  else if(card==='iecharge_fr')day=t.pricePerKwh;
  else if(card==='pluginn_fr'){day=t[{'pluginn-direct':'direct','pluginn-chargepass-basic':'basic','pluginn-chargepass-intense':'intense'}[id]];late=t;}
  else if(card==='izivia_mamp_fr')day=t[offer.metadata.officialTariffClass==='22kW AC'?'ac22':'dc24'];
  else if(card==='shell_fr'){const own=id.includes('-shell-card-'),options=own?[t.dcOver50,t.ac]:[t.bankDcOver50,t.bankAc];day=offer.pricing.rules[0].pricePerKwh;assert.ok(options.includes(day),id);session=own?t.cardSessionFeeEur:0;}
  else if(card==='totalenergies_fr'){const promo=cards.totalenergies_promo_fr.tariff,zen=cards.totalenergies_zen_fr.tariff,share=part==='directOffers'?1:(100-zen.discountPercent)/100,rules=offer.pricing.rules;
    const cut=v=>Math.round(v*share*1e4)/1e4,first=rules[0].pricePerKwh;late=t;
    if(rules.length===1){assert.ok([t.upTo50,t.over50,t.keptAt,promo.always].map(cut).includes(first),id);day=first;}
    else{day=cut(promo.usual);if(rules[0].start===promo.night.start)night=cut(promo.night.pricePerKwh);else noon=cut(promo.afternoon.pricePerKwh);assert.ok([noon,night].includes(first),id);}
    if(share<1)assert.equal(offer.monthlyFeeEur,zen.monthlyEur,id);}
  else assert.fail('unknown card '+card);
  noon??=day;night??=day;
  close(quote(9,30),KWH*day+session,id+' 09:00');close(quote(15,30),KWH*noon+session,id+' 15:00');close(quote(23,30),KWH*night+session,id+' 23:00');
  for(const [hour,price] of [[9,day],[15,noon],[23,night]])close(quote(hour,300),KWH*price+session+(late?(300-late.afterMinutes)*late.eurPerMinute:0),`${id} plugged five hours from ${hour}:00`);
}
// British networks: one price in pounds, by the hour of the start and the plug.
function british(card,part,offer,rule){
  const t=cards[card].tariff,name=offer.id.replace('official-card-gb-',''),station=(id,kind)=>({id,countryCode:'GB',physicalOperator:'X',networkBrand:'X',evses:[{id:id+'#1',connectors:[{kind,powerKw:50}]}]});
  assert.ok(dataEngine.ruleMatchesStation(rule,station(offer.stationIds[0],'DC'))&&!dataEngine.ruleMatchesStation(rule,station('elsewhere','DC')),'exact station scope '+name);
  assert.equal(dataEngine.ruleMatchesStation(rule,station(offer.stationIds[0],'AC')),!/contactless/.test(name),'plug '+name);
  for(const hour of [2,9,15,19,21]){
    const start=new Date(Date.UTC(2027,0,12,hour)).toISOString(),r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:'Europe/London',energyKwh:KWH,chargingMinutes:30,durationMinutes:30,postChargeMinutes:0,postChargeStartAt:start});
    assert.equal(r.complete,true,`${name}: ${r.reason}`);assert.equal(r.currency,'GBP',name);
    const app=()=>t.app.find(h=>within(String(hour).padStart(2,'0')+':00',h.from,h.to)).kwh;
    const price=name==='osprey-app'?app():name==='osprey-contactless-rapid'?t.contactless.rapid:name==='osprey-contactless-ultrarapid'?t.contactless.ultraRapid:t.GB[{'fastned-standard':'direct','fastned-app':'app','fastned-gold':'gold'}[name]];
    assert.ok(price>0,'unknown British offer '+name);close(r.totalOriginal??r.total??r.totalEur,KWH*price,`${name} ${hour}:00`);
  }
}
for(const {card,part,offer,terms,base,saving} of samples){
  if(base){ // A plan taken off the price of the same point: same session with and without it, whatever the hour, the stay and the other fees.
    const [country]=offer.countries,zone=offer.metadata.timeZone,read=(row,list)=>{const lists={schemaVersion:1,country,directOffers:[],subscriptionOffers:[],emspOffers:[]};lists[list].push(row);return adapter.normalizePayload(lists).offerRules[0];};
    const plan=read(offer,part),usual=read({...base,countries:[country]},'emspOffers'),point={id:(offer.stationIds||['x'])[0],countryCode:country,physicalOperator:'X',networkBrand:'X',evses:[{id:(offer.evseIds||['y'])[0],connectors:[{kind:(offer.connectorKinds||['DC'])[0],powerKw:offer.minPowerKw||50}]}]};
    assert.ok(dataEngine.ruleMatchesStation(plan,point)&&!dataEngine.ruleMatchesStation(plan,{...point,id:'elsewhere',evses:[{...point.evses[0],id:'ZZ*OTHER*E1'}]}),'exact scope '+offer.id);
    let read_=0;
    for(const [hour,charging,all,date] of STAYS){const start=new Date(Date.parse(at(hour,date))+(zone==='Europe/Lisbon'||zone==='Europe/London')*3600000).toISOString();
      const [a,b]=[usual,plan].map(rule=>engine.evaluateOffer(rule,{startAt:start,stationTimeZone:zone,energyKwh:KWH,chargingMinutes:charging,durationMinutes:all,postChargeMinutes:all-charging,postChargeStartAt:new Date(Date.parse(start)+charging*60000).toISOString()}));
      assert.equal(a.complete,b.complete,`${offer.id}: ${a.reason} ${b.reason}`);if(!a.complete)continue;read_++;
      assert.equal(a.currency,b.currency,offer.id);const spared=(a.totalOriginal??a.total??a.totalEur)-(b.totalOriginal??b.total??b.totalEur);
      assert.ok(saving==null?spared>0:Math.abs(spared-KWH*saving)<0.011,`${offer.id} at ${hour}:00 for ${all} minutes spares ${spared}, not ${KWH*saving}`);}
    assert.ok(read_>=3,offer.id+' cannot be calculated');
    out[card]=(out[card]||0)+1;continue;
  }
  if(terms){ // The published terms counted minute by minute, apart from the engine.
    const [country]=offer.countries,zone=offer.pricing.timeZone||'Europe/Rome',lists={schemaVersion:1,country,directOffers:[],subscriptionOffers:[],emspOffers:[]};lists[part].push(offer);
    const [rule]=adapter.normalizePayload(lists).offerRules;
    const place=(station,evse)=>({id:station,countryCode:country,physicalOperator:'X',networkBrand:'X',evses:[{id:evse,connectors:[{kind:(offer.connectorKinds||['AC'])[0],powerKw:offer.minPowerKw||20}]}]});
    assert.ok(dataEngine.ruleMatchesStation(rule,place((offer.stationIds||['x'])[0],(offer.evseIds||['y'])[0]))&&!dataEngine.ruleMatchesStation(rule,place('elsewhere','ZZ*OTHER*E1')),'exact scope '+offer.id);
    for(const [hour,charging,all,date] of STAYS){const start=new Date(Date.parse(at(hour,date))+(zone==='Europe/London'||zone==='Europe/Lisbon')*3600000).toISOString(),r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:zone,energyKwh:KWH,chargingMinutes:charging,durationMinutes:all,
      postChargeMinutes:all-charging,postChargeStartAt:new Date(Date.parse(start)+charging*60000).toISOString()});
      assert.equal(r.complete,true,`${offer.id}: ${r.reason}`);const wanted=published(terms,hour,charging,all,date),got=r.totalOriginal??r.total??r.totalEur;
      assert.ok(Math.abs(wanted-got)<0.02,`${offer.id} ${JSON.stringify(terms)} at ${hour}:00 for ${all} minutes: ${got} != ${wanted}`);}
    out[card]=(out[card]||0)+1;continue;
  }
  if(offer.countries?.[0]==='GB'){
    const lists={schemaVersion:1,country:'GB',directOffers:[],subscriptionOffers:[],emspOffers:[]};lists[part].push(offer);
    const [rule,...extra]=adapter.normalizePayload(lists).offerRules;assert.ok(rule&&!extra.length,offer.id);british(card,part,offer,rule);out[card]=(out[card]||0)+1;continue;
  }
  if(card==='repsol_es'){ // One price per kWh, tax included, whatever the hour and the stay.
    const [rule]=adapter.normalizePayload({schemaVersion:1,country:'ES',directOffers:[offer],subscriptionOffers:[],emspOffers:[]}).offerRules;
    for(const [hour,stay] of [[3,30],[12,30],[21,400]]){const start=at(hour),r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:'Europe/Madrid',energyKwh:KWH,chargingMinutes:30,durationMinutes:stay,
      postChargeMinutes:stay-30,postChargeStartAt:new Date(Date.parse(start)+1800000).toISOString()});
      assert.equal(r.complete,true,`${offer.id}: ${r.reason}`);close(r.totalEur??r.total,KWH*cards[card].tariff[offer.metadata.officialCard.tariffClass],offer.id);}
    out[card]=(out[card]||0)+1;continue;
  }
  const country=card.slice(-2).toUpperCase(),t=cards[card].tariff,cls=offer.metadata?.tariffClass;
  const lists={schemaVersion:1,country,directOffers:[],subscriptionOffers:[],emspOffers:[]};lists[part].push(offer);
  const [rule,...extra]=adapter.normalizePayload(lists).offerRules;assert.ok(rule&&!extra.length,offer.id);
  const kind=(offer.connectorKinds||['DC'])[0],kw=offer.maxPowerKw?offer.maxPowerKw-0.01:50;
  const zone={CH:'Europe/Zurich',FR:'Europe/Paris',IT:'Europe/Rome'}[country];
  if(country==='FR'){french(card,part,offer,rule,zone);out[card]=(out[card]||0)+1;continue;}
  const station=evse=>({id:'x',countryCode:country,physicalOperator:(offer.operatorIds||['X'])[0],networkBrand:'X',evses:[{id:evse,connectors:[{kind,powerKw:kw}]}]});
  assert.ok(dataEngine.ruleMatchesStation(rule,station(offer.evseIds[0]))&&!dataEngine.ruleMatchesStation(rule,station('ZZ*OTHER*E1')),'exact EVSE scope '+offer.id);
  const quote=(hour,charging,total,day)=>{const start=at(hour,day);const r=engine.evaluateOffer(rule,{startAt:start,stationTimeZone:zone,energyKwh:KWH,
    chargingMinutes:charging,durationMinutes:total,postChargeMinutes:total-charging,postChargeStartAt:new Date(Date.parse(start)+charging*60000).toISOString()});
    assert.equal(r.complete,true,`${offer.id}: ${r.reason}`);assert.equal(r.currency,country==='CH'?'CHF':'EUR',offer.id);return r.totalEur??r.total;};
  let day,night,parked=null;
  if(card==='plenitude_it'){day=night=t[cls].pricePerKwh;
    // One hour of charging from noon, then four hours parked: three of them are paid.
    parked=KWH*day+180*t[cls].eurPerMinute;close(quote(12,60,300),parked,offer.id+' parked');
    const late=t[cls].exemptLocalWindows?0:180*t[cls].eurPerMinute; // Parked from 23:00 to 03:00.
    close(quote(22,60,300),KWH*day+late,offer.id+' parked at night');}
  else if(card==='enel_it'){const plan=t[{enel_plug_and_go_super:'super',enel_plug_and_go_explorer:'explorer'}[offer.selectionId]||'basic'];day=plan[cls].day;night=plan[cls].night;
    close(quote(19,30,30),KWH*day,offer.id+' 19:00');close(quote(20,30,30),KWH*night,offer.id+' 20:00');close(quote(6,30,30),KWH*night,offer.id+' 06:00');}
  else if(card==='duferco_it'){day=t[cls].offPeak;night=t[cls].offPeak;close(quote(9,30,30),KWH*t[cls].peak,offer.id+' 09:00');close(quote(16,30,30),KWH*t[cls].peak,offer.id+' 16:00');
    close(quote(9,30,30,17),KWH*t[cls].offPeak,offer.id+' Sunday');}
  else if(card==='freetox_it'||card==='neogy_it')day=night=t[cls];
  else if(card==='fastned_ch')day=night=t[part==='directOffers'?'direct':'gold'];
  else if(card==='lidl_ch')day=night=t[part==='directOffers'?'direct':'plus'][kind==='AC'&&kw<=22.1?'AC':'DC'];
  else if(card==='migrol_ch'||card==='evpass_ch'){const tier=t.tiers.find(x=>Number(kw.toFixed(2))<=x.maxKw);day=night=tier.pricePerKwh+(tier.sessionFee||0)/KWH;}
  else if(card==='move_ch'||card==='move_comfort_ch'){day=night=quote(12,30,30)/KWH;assert.ok(day>=t[kind].fromPricePerKwh-1e-9,'below the published "from" price '+offer.id);
    const expected=kind==='DC'&&offer.pricing.rules[0].connectedTimePerMinuteAfterFreeEur?(300-t.DC.afterMinutes)*t.DC.perMinute:0;close(quote(12,60,300),KWH*day+expected,offer.id+' long stay');}
  else assert.fail('unknown card '+card);
  close(quote(13,30,30),KWH*day,offer.id+' 13:00');close(quote(2,30,30),KWH*night,offer.id+' 02:00');
  out[card]=(out[card]||0)+1;
}
// The TotalEnergies grid, station lists and subscription are proven together.
assert.deepEqual(Object.keys(out).filter(k=>k!=='goelectric_it'&&!k.startsWith('register_')).sort(),Object.keys(cards).filter(k=>!/^totalenergies_(promo|zen)_fr$/.test(k)&&(out[k]||!/_gb$/.test(k))).sort());
console.log(JSON.stringify(out));
