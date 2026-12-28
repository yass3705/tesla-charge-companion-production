(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root)root.TCCV9PricingEngine=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const num=v=>{if(v===null||v===undefined||v==='')return null;const n=Number(v);return Number.isFinite(n)?n:null;};
  const money=v=>Math.round((Number(v)+Number.EPSILON)*1000000)/1000000;
  function offerTimeZone(offer,session={}){
    return offer?.pricing?.timeZone||offer?.metadata?.timeZone||session.stationTimeZone||session.timeZone||null;
  }
  const localClocks=new Map();
  function clockFor(timeZone){
    if(!localClocks.has(timeZone)){
      const time=new Intl.DateTimeFormat('en-GB',{timeZone,hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
      const date=new Intl.DateTimeFormat('en-CA',{timeZone,year:'numeric',month:'2-digit',day:'2-digit',weekday:'short'});
      if(localClocks.size>=64)localClocks.clear();
      localClocks.set(timeZone,{time,date,minutes:new Map()});
    }
    return localClocks.get(timeZone);
  }
  function minuteOfDay(value,timeZone){
    if(typeof value==='number'&&Number.isFinite(value))return ((Math.floor(value)%1440)+1440)%1440;
    const d=value instanceof Date?value:new Date(value);if(Number.isNaN(d.getTime()))return null;
    if(timeZone){
      try{
        const parts=clockFor(timeZone).time.formatToParts(d);
        const get=t=>Number(parts.find(p=>p.type===t)?.value||0);
        return get('hour')*60+get('minute')+get('second')/60;
      }catch(_){return null;}
    }
    return d.getHours()*60+d.getMinutes()+d.getSeconds()/60;
  }
  function localDateParts(value,timeZone){
    const d=value instanceof Date?value:new Date(value);if(Number.isNaN(d.getTime()))return null;
    try{
      if(timeZone){
        const parts=clockFor(timeZone).date.formatToParts(d);
        const get=t=>parts.find(p=>p.type===t)?.value;
        const weekdays={Sun:0,Mon:1,Tue:2,Wed:3,Thu:4,Fri:5,Sat:6};
        const weekday=weekdays[get('weekday')];
        const year=Number(get('year')),month=Number(get('month')),day=Number(get('day'));
        if(!Number.isFinite(year)||!Number.isFinite(month)||!Number.isFinite(day)||weekday==null)return null;
        return{year,month,day,weekday,key:`${String(year).padStart(4,'0')}-${String(month).padStart(2,'0')}-${String(day).padStart(2,'0')}`};
      }
      return{year:d.getFullYear(),month:d.getMonth()+1,day:d.getDate(),weekday:d.getDay(),key:`${String(d.getFullYear()).padStart(4,'0')}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
    }catch(_){return null;}
  }
  function easterSundayUtc(year){
    const a=year%19,b=Math.floor(year/100),c=year%100,d=Math.floor(b/4),e=b%4,f=Math.floor((b+8)/25),g=Math.floor((b-f+1)/3),h=(19*a+b-d-g+15)%30,i=Math.floor(c/4),k=c%4,l=(32+2*e+2*i-h-k)%7,m=Math.floor((a+11*h+22*l)/451),month=Math.floor((h+l-7*m+114)/31),day=((h+l-7*m+114)%31)+1;
    return new Date(Date.UTC(year,month-1,day));
  }
  function italianHolidayKeys(year){
    const fixed=['01-01','01-06','04-25','05-01','06-02','08-15','11-01','12-08','12-25','12-26'].map(md=>`${year}-${md}`);
    const easter=easterSundayUtc(year),monday=new Date(easter.getTime()+86400000);
    fixed.push(`${monday.getUTCFullYear()}-${String(monday.getUTCMonth()+1).padStart(2,'0')}-${String(monday.getUTCDate()).padStart(2,'0')}`);
    return new Set(fixed);
  }
  function isHoliday(calendar,value,timeZone){
    if(!calendar)return false;const p=localDateParts(value,timeZone);if(!p)return null;
    if(String(calendar).toUpperCase()==='IT')return italianHolidayKeys(p.year).has(p.key);
    return false;
  }
  function hm(v,fallback){
    if(!v)return fallback;const m=String(v).match(/^(\d{1,2}):(\d{2})$/);if(!m)return fallback;
    const h=Number(m[1]),min=Number(m[2]);if(h===24&&min===0)return 1440;if(h>23||min>59)return fallback;return h*60+min;
  }
  function ruleContains(rule,minute){
    if(rule?.scope==='allDay')return true;
    const start=hm(rule?.start,0),end=hm(rule?.end,1440);
    if(start===end)return true;
    if(end>start)return minute>=start&&minute<end;
    return minute>=start||minute<end;
  }
  function ruleThresholdStatus(rule,session={},timeZone=null){
    const energy=num(session.energyKwh),power=num(session.powerKw),soc=num(session.vehicleSoc),congestion=num(session.congestionPct),duration=num(session.durationMinutes);
    const bound=(v,min,max)=>{if(min==null&&max==null)return'match';if(v==null)return'unknown';if(min!=null&&v<Number(min))return'no_match';if(max!=null&&v>Number(max))return'no_match';return'match';};
    for(const [v,min,max] of [[energy,rule?.minEnergyKwh,rule?.maxEnergyKwh],[power,rule?.minPowerKw,rule?.maxPowerKw],[duration,rule?.minDurationMinutes,rule?.maxDurationMinutes],[soc,rule?.minVehicleSoc,rule?.maxVehicleSoc],[congestion,rule?.minCongestionPct,rule?.maxCongestionPct]]){const s=bound(v,min,max);if(s!=='match')return s;}
    const reservation=rule?.reservationState;if(reservation!=null){const actual=String(session.reservationState||'').toUpperCase();if(!actual)return'no_match';if(actual!==String(reservation).toUpperCase())return'no_match';}
    const startDate=rule?.validFromDate,endDate=rule?.validThroughDate;if(startDate!=null||endDate!=null){const parts=localDateParts(session.startAt,timeZone||session.timeZone||null);if(!parts)return'unknown';if(startDate!=null&&parts.key<String(startDate))return'no_match';if(endDate!=null&&parts.key>String(endDate))return'no_match';}
    return'match';
  }
  function ruleThresholdMatches(rule,session={},timeZone=null){return ruleThresholdStatus(rule,session,timeZone)==='match';}
  function ruleDayMatches(rule,startAt,timeZone,pricing){
    const rawDays=rule?.daysOfWeek??rule?.days;const days=Array.isArray(rawDays)?rawDays.map(Number).filter(n=>n>=0&&n<=6):null;
    const constrained=Boolean(days?.length||rule?.holidayOnly===true||rule?.excludeHolidays===true);
    if(!constrained)return true;
    if(!startAt)return false;
    const parts=localDateParts(startAt,timeZone);if(!parts)return false;
    const holiday=isHoliday(pricing?.holidayCalendar,startAt,timeZone);
    if(rule?.holidayOnly===true&&holiday!==true)return false;
    if(rule?.excludeHolidays===true&&holiday===true)return false;
    if(days?.length&&!days.includes(parts.weekday))return false;
    return true;
  }
  function tariffRuleHasPositivePrice(rule){
    const fields=['pricePerKwh','pricePerMinute','chargePerMinute','chargingTimePerMinuteEur','connectedTimePerMinuteEur','idlePerMinute','connectionFee','connectedTimeBlockEur','connectedTimeComponentEur','sessionFeeEur','minimumSessionEur','congestionTimePerMinute'];
    return fields.some(key=>(num(rule?.[key])??0)>0)||(Array.isArray(rule?.ocpiDurationBands)&&rule.ocpiDurationBands.some(b=>(num(b?.[3])??0)>0))||
      (Array.isArray(rule?.powerBands)&&rule.powerBands.some(band=>(num(band?.ratePerMinute)??0)>0));
  }
  function zeroAllDayPlaceholder(rule){
    if(rule?.scope!=='allDay')return false;
    const fields=['pricePerKwh','pricePerMinute','chargePerMinute','chargingTimePerMinuteEur','connectedTimePerMinuteEur','idlePerMinute','connectionFee','connectedTimeBlockEur','connectedTimeComponentEur','sessionFeeEur','minimumSessionEur','congestionTimePerMinute'];
    const values=fields.map(key=>num(rule?.[key])).filter(value=>value!=null);
    return values.length>0&&values.every(value=>value===0)&&!tariffRuleHasPositivePrice(rule)&&
      !(Array.isArray(rule?.ocpiDurationBands)&&rule.ocpiDurationBands.some(b=>(num(b?.[3])??0)!==0));
  }
  function matchingRuleDetailed(pricing,startAt,timeZone,session={}){
    const rules=Array.isArray(pricing?.rules)?pricing.rules:[];if(!rules.length)return{rule:null,unknown:false};
    const minute=minuteOfDay(startAt,timeZone),candidates=[];
    for(const rule of rules){
      if(minute==null&&rule.scope!=='allDay')continue;
      if(!ruleDayMatches(rule,startAt,timeZone,pricing))continue;
      if(minute!=null&&!ruleContains(rule,minute))continue;
      candidates.push({rule,status:ruleThresholdStatus(rule,session,timeZone)});
    }
    if(pricing?.ocpiFirstMatch===true){
      // Source OCPI price elements are ordered, and the first applicable
      // element wins. Generic offers retain ambiguity protection below.
      for(const candidate of candidates){
        if(candidate.status==='unknown')return{rule:null,unknown:true,reason:'missing_rule_context'};
        if(candidate.status==='match')return{rule:candidate.rule,unknown:false};
      }
      return{rule:null,unknown:false};
    }
    const specificity=rule=>Number(rule?.scope!=='allDay')+Number((rule?.daysOfWeek??rule?.days??[]).length>0)+Number(rule?.holidayOnly===true||rule?.excludeHolidays===true)+Number(rule?.validFromDate!=null||rule?.validThroughDate!=null)+Number(rule?.minDurationMinutes!=null||rule?.maxDurationMinutes!=null)+Number(rule?.minPowerKw!=null||rule?.maxPowerKw!=null);
    candidates.sort((a,b)=>specificity(b.rule)-specificity(a.rule));
    const specificPriced=candidates.some(candidate=>candidate.rule?.scope!=='allDay'&&candidate.status!=='no_match'&&tariffRuleHasPositivePrice(candidate.rule));
    const candidatesInForce=candidates.filter(candidate=>!(specificPriced&&zeroAllDayPlaceholder(candidate.rule)));
    for(const candidate of candidatesInForce){
      if(candidate.status==='unknown')return{rule:null,unknown:true,reason:'missing_rule_context'};
      if(candidate.status!=='match')continue;
      const samePriority=candidatesInForce.filter(row=>row.status==='match'&&specificity(row.rule)===specificity(candidate.rule));
      const signature=rule=>JSON.stringify([
        rule?.pricePerKwh,rule?.pricePerMinute,rule?.chargePerMinute,rule?.chargingTimePerMinuteEur,
        rule?.connectedTimePerMinuteEur,rule?.idlePerMinute,rule?.connectionFee,
        rule?.connectedTimeBlockMinutes,rule?.connectedTimeBlockEur,rule?.sessionFeeEur,
        rule?.minimumSessionEur,rule?.ocpiDurationBands,rule?.powerBands,
        rule?.congestionTimePerMinute,rule?.congestionStartSoc,rule?.congestionTimeStepSeconds,rule?.ocpiCongestionDurationBands,
        rule?.connectedTimeFreeMinutes,rule?.connectedTimePerMinuteAfterFreeEur,rule?.connectedTimeAfterFreeStepSeconds,
        rule?.connectedTimeAfterFreeMaximumEur
      ]);
      if(new Set(samePriority.map(row=>signature(row.rule))).size>1)
        return{rule:null,unknown:true,reason:'ambiguous_overlapping_tariff_rules'};
      return{rule:candidate.rule,unknown:false};
    }
    return{rule:null,unknown:false};
  }
  function matchingRule(pricing,startAt,timeZone,session={}){return matchingRuleDetailed(pricing,startAt,timeZone,session).rule;}

  function minutesUntilRuleBoundary(rule,startAt,timeZone){
    if(!rule)return Infinity;
    const minute=minuteOfDay(startAt,timeZone);if(minute==null)return null;
    let delta=Infinity;
    if(rule.scope!=='allDay'){
      const end=hm(rule.end,1440);delta=end-minute;if(delta<=0)delta+=1440;
    }
    const ruleDays=rule?.daysOfWeek??rule?.days;const daySensitive=Array.isArray(ruleDays)&&ruleDays.length||rule?.holidayOnly===true||rule?.excludeHolidays===true||rule?.mustEndSameLocalDay===true;
    if(daySensitive)delta=Math.min(delta,1440-minute);
    return delta;
  }
  function durationBandRate(rule,dimension,fallback,durationMinutes){
    const seconds=Math.max(0,num(durationMinutes)??0)*60;
    const bands=Array.isArray(rule?.ocpiDurationBands)?rule.ocpiDurationBands:[];
    const matching=bands.filter(b=>String(b?.[0]||'').toUpperCase()===dimension&&seconds>=(num(b?.[1])??0)&&(b?.[2]==null||seconds<(num(b[2])??Infinity)));
    return matching.length===1?(num(matching[0][3])??fallback):fallback;
  }

  // An explicit source threshold takes precedence. Otherwise congestion starts at 80% SOC.
  function congestionBillableMinutes(session={},thresholdSoc=80){
    const threshold=num(thresholdSoc)??80,timeline=Array.isArray(session.chargeTimeline)?session.chargeTimeline:[];
    let above=0;const intervals=[];let firstSoc=num(session.arrivalSoc??session.startSoc),lastSoc=num(session.targetSoc);
    const offset=num(session.congestionSegmentOffsetMinutes),slice=num(session.congestionSegmentDurationMinutes);
    if(timeline.length){
      for(const step of timeline){
        const start=num(step?.startSoc),end=num(step?.endSoc),duration=num(step?.durationMinutes),startAt=num(step?.offsetMinutes);
        if(start==null||end==null||duration==null||startAt==null)return{complete:false,reason:'congestion_soc_timeline_incomplete'};
        if(end<=threshold||duration<=0)continue;
        const thresholdAt=start>=threshold?startAt:end>start?startAt+duration*(threshold-start)/(end-start):startAt;
        const rangeStart=offset==null?thresholdAt:Math.max(thresholdAt,offset);
        const rangeEnd=slice==null?startAt+duration:Math.min(startAt+duration,offset+slice);
        if(rangeEnd>rangeStart){above+=rangeEnd-rangeStart;intervals.push([rangeStart,rangeEnd]);}
      }
      if(lastSoc==null)lastSoc=num(timeline[timeline.length-1]?.endSoc);
    }else{
      const charging=num(session.chargingMinutes);
      if(firstSoc==null||lastSoc==null||charging==null)return{complete:false,reason:'congestion_soc_unavailable'};
      const thresholdAt=firstSoc>=threshold?0:lastSoc>threshold&&lastSoc>firstSoc?charging*(threshold-firstSoc)/(lastSoc-firstSoc):charging;
      const rangeStart=offset==null?thresholdAt:Math.max(thresholdAt,offset);
      const rangeEnd=slice==null?charging:Math.min(charging,offset+slice);
      if(rangeEnd>rangeStart){above+=rangeEnd-rangeStart;intervals.push([rangeStart,rangeEnd]);}
    }
    if(lastSoc==null)return{complete:false,reason:'congestion_final_soc_unavailable'};
    const totalDuration=num(session.durationMinutes);
    const isFinal=offset==null||slice==null||totalDuration==null||offset+slice>=totalDuration-1e-6;
    const parking=lastSoc>=threshold&&isFinal?Math.max(0,num(session.postChargeMinutes)??0):0;
    if(parking>0){const start=num(session.chargingMinutes)??0;intervals.push([start,start+parking]);}
    return{complete:true,minutes:above+parking,chargingMinutes:above,postChargeMinutes:parking,thresholdSoc:threshold,intervals};
  }
  function congestionFee(rule,session={}){
    const rate=num(rule?.congestionTimePerMinute)??0;
    const bands=Array.isArray(rule?.ocpiCongestionDurationBands)?rule.ocpiCongestionDurationBands:[];
    const hasFee=rate>0||bands.some(b=>Array.isArray(b)&&(num(b[2])??0)>0);
    if(!hasFee)return{complete:true,charged:false,totalEur:0};
    if(session.includeCongestionFees===false||session.includeCongestion===false)
      return{complete:true,charged:true,totalEur:0,included:false,thresholdSoc:num(rule?.congestionStartSoc)??80};
    const span=congestionBillableMinutes(session,num(rule?.congestionStartSoc)??80);
    if(!span.complete)return{...span,charged:true};
    if(bands.some(b=>!Array.isArray(b)||b.length<3||(num(b[0])??-1)<0||
      (b[1]!=null&&(num(b[1])??-1)<=b[0])||(num(b[2])??-1)<0))
      return{complete:false,charged:true,reason:'invalid_congestion_duration_band'};
    const rateAt=elapsedSeconds=>{
      const matching=bands.filter(b=>elapsedSeconds+1e-9>=Number(b[0])&&
        (b[1]==null||elapsedSeconds<Number(b[1])-1e-9));
      if(matching.length>1)return null; // genuinely overlapping price bands
      return matching.length?Number(matching[0][2]):rate;
    };
    let cost=0;
    for(const [start,end] of span.intervals||[]){
      const points=[start,end];
      for(const band of bands)for(const raw of [band[0],band[1]]){
        if(raw==null)continue;
        const boundary=Number(raw)/60;
        if(boundary>start+1e-9&&boundary<end-1e-9)points.push(boundary);
      }
      points.sort((a,b)=>a-b);
      for(let i=0;i<points.length-1;i++){
        const a=points[i],b=points[i+1],resolved=rateAt((a+b)*30);
        if(resolved==null)return{complete:false,charged:true,reason:'ambiguous_overlapping_congestion_bands'};
        cost+=(b-a)*resolved;
      }
    }
    const step=num(rule?.congestionTimeStepSeconds);
    if(step>0&&bands.length>0)return{complete:false,charged:true,reason:'congestion_band_rounding_unspecified'};
    const billed=step>0&&span.minutes>0?Math.ceil(span.minutes*60/step)*step/60:span.minutes;
    if(!bands.length)cost=billed*rate;
    return{complete:true,charged:true,ratePerMinute:rate,thresholdSoc:span.thresholdSoc,
      actualMinutes:span.minutes,billableMinutes:billed,chargingMinutes:span.chargingMinutes,
      postChargeMinutes:span.postChargeMinutes,stepSeconds:step??null,
      durationBands:bands.length, included:true,totalEur:money(cost)};
  }
  function evaluatePowerMinute(rule,session){
    const bands=Array.isArray(rule.powerBands)?rule.powerBands.map(band=>({
      min:num(band?.minKw),max:num(band?.maxKw),rate:num(band?.ratePerMinute)
    })).sort((a,b)=>a.min-b.min):[];
    if(!bands.length||bands.some(({min,max,rate},index)=>min==null||max==null||rate==null||min<0||max<=min||rate<0||
      (index>0&&min<bands[index-1].max)))return{complete:false,reason:'invalid_power_minute_bands'};
    if(['pricePerKwh','pricePerMinute','chargePerMinute','chargingTimePerMinuteEur'].some(key=>(num(rule[key])??0)!==0))
      return{complete:false,reason:'ambiguous_power_minute_charging_components'};
    const duration=num(session.chargingMinutes);
    const hasMeasuredPower=Array.isArray(session.powerSegments)&&session.powerSegments.length>0;
    const timeline=hasMeasuredPower?session.powerSegments:Array.isArray(session.chargeTimeline)?session.chargeTimeline:[];
    if(duration==null||duration<0||duration>0&&!timeline.length)
      return{complete:false,reason:'power_minute_requires_charge_timeline'};
    const efficiency=hasMeasuredPower?1:Math.max(.01,Math.min(1,num(session.chargeEfficiency)??.92));
    let end=0,total=0;
    const segments=[];
    for(const segment of timeline){
      const start=num(segment.startMin??segment.offsetMinutes),power=num(segment.powerKw);
      const minutes=num(segment.durationMinutes)??(num(segment.endMin)==null?null:Number(segment.endMin)-start);
      if(start==null||minutes==null||minutes<=0||power==null||power<=0||Math.abs(start-end)>0.00001)
        return{complete:false,reason:'power_minute_timeline_gap_or_overlap'};
      const deliveredKw=money(power/efficiency),final=bands.at(-1);
      const band=bands.find(({min,max})=>deliveredKw>=min&&(deliveredKw<max||(max===final.max&&deliveredKw===max)));
      if(!band)return{complete:false,reason:'power_minute_delivered_power_outside_bands'};
      total+=minutes*band.rate;
      const last=segments.at(-1);
      if(last?.ratePerMinute===band.rate&&last?.minKw===band.min&&last?.maxKw===band.max){
        last.durationMinutes+=minutes;
      }else segments.push({minKw:band.min,maxKw:band.max,ratePerMinute:band.rate,durationMinutes:minutes});
      end=start+minutes;
    }
    if(Math.abs(end-duration)>0.00001)return{complete:false,reason:'power_minute_timeline_duration_mismatch'};
    return{complete:true,costEur:money(total),segments:segments.map(segment=>({...segment,durationMinutes:money(segment.durationMinutes)})),
      estimatedFromChargeCurve:!hasMeasuredPower};
  }
  function evaluateRule(rule,session={}){
    const {energyKwh=0,durationMinutes=0,chargingMinutes=null,tariffDurationMinutes=durationMinutes,postChargeMinutes=0,includeOneTimeFees=true}=session;
    const energy=Math.max(0,num(energyKwh)??0),duration=Math.max(0,num(durationMinutes)??0),charging=Math.max(0,Math.min(duration,num(chargingMinutes)??duration)),components={};let total=0;
    if(rule?.billing==='powerMinute'){
      const billed=evaluatePowerMinute(rule,session);
      if(!billed.complete)return billed;
      components.powerMinute=billed;
      total+=billed.costEur;
    }
    const perKwh=durationBandRate(rule,'ENERGY',num(rule?.pricePerKwh),tariffDurationMinutes);
    if(perKwh!=null){
      const stepWh=num(rule?.energyStepWh);const billedEnergy=stepWh>0&&energy>0?Math.ceil((energy*1000)/stepWh)*stepWh/1000:rule?.energyRounding==='started_kwh'&&energy>0?Math.ceil(energy):energy;
      components.energy=money(billedEnergy*perKwh);total+=components.energy;
      if(billedEnergy!==energy)components.energyBilling={actualKwh:energy,billedKwh:billedEnergy,rounding:stepWh>0?'started_step':'started_kwh',stepWh:stepWh>0?stepWh:undefined};
    }
    const blockMinutes=num(rule?.connectedTimeBlockMinutes),blockEur=num(rule?.connectedTimeBlockEur);
    if(blockMinutes>0&&blockEur!=null){
      const blocks=rule?.connectedTimeBlockRounding==='started_block'?Math.ceil(duration/blockMinutes):duration/blockMinutes;
      components.connectedTimeBlocks={blocks,blockMinutes,unitPriceEur:blockEur,costEur:money(blocks*blockEur)};total+=components.connectedTimeBlocks.costEur;
    }
    const genericPerMinute=num(rule?.pricePerMinute),legacyPerMinute=num(rule?.connectedTimePerMinuteEur),perMinute=genericPerMinute??legacyPerMinute;
    if(perMinute!=null){const step=num(rule?.connectedTimeStepSeconds),billed=step>0&&duration>0?Math.ceil(duration*60/step)*step/60:duration;components.connectedTimePerMinute=money(billed*perMinute);total+=components.connectedTimePerMinute;if(billed!==duration)components.connectedTimeBilling={actualMinutes:duration,billedMinutes:billed,stepSeconds:step};}
    const chargingPerMinute=durationBandRate(rule,'TIME',num(rule?.chargePerMinute)??num(rule?.chargingTimePerMinuteEur),tariffDurationMinutes);if(chargingPerMinute!=null){const step=num(rule?.chargingTimeStepSeconds),billed=step>0&&charging>0?Math.ceil(charging*60/step)*step/60:charging;components.chargingTime=money(billed*chargingPerMinute);total+=components.chargingTime;if(billed!==charging)components.chargingTimeBilling={actualMinutes:charging,billedMinutes:billed,stepSeconds:step};}
    const connectionFee=durationBandRate(rule,'FLAT',num(rule?.connectionFee),tariffDurationMinutes);
    if(includeOneTimeFees&&connectionFee!=null&&connectionFee!==0){components.connectionFee=money(connectionFee);total+=components.connectionFee;}
    const parkingRate=durationBandRate(rule,'PARKING_TIME',num(rule?.idlePerMinute),tariffDurationMinutes);
    const parkingMinutes=Math.max(0,num(postChargeMinutes)??0);
    const parkingStep=num(rule?.parkingTimeStepSeconds);
    const billedParking=parkingStep>0&&parkingMinutes>0?Math.ceil(parkingMinutes*60/parkingStep)*parkingStep/60:parkingMinutes;
    if(parkingRate!=null&&parkingRate!==0&&parkingMinutes>0){
      components.parkingTime=money(billedParking*parkingRate);total+=components.parkingTime;
      if(billedParking!==parkingMinutes)components.parkingTimeBilling={actualMinutes:parkingMinutes,billedMinutes:billedParking,stepSeconds:parkingStep};
    }
    const freeMinutes=num(rule?.connectedTimeFreeMinutes),afterFree=num(rule?.connectedTimePerMinuteAfterFreeEur);
    if(freeMinutes!=null&&freeMinutes>=0&&afterFree!=null){
      const actualMinutes=Math.max(0,duration-freeMinutes),step=num(rule?.connectedTimeAfterFreeStepSeconds);
      const billableMinutes=step>0&&actualMinutes>0?Math.ceil(actualMinutes*60/step)*step/60:actualMinutes;
      const feeMaximum=num(rule?.connectedTimeAfterFreeMaximumEur),uncapped=billableMinutes*afterFree;
      const costEur=money(feeMaximum>0?Math.min(feeMaximum,uncapped):uncapped);
      components.connectedTimeAfterFree={freeMinutes,actualMinutes,billableMinutes,stepSeconds:step>0?step:null,eurPerMinute:afterFree,...(feeMaximum>0?{maximumEur:feeMaximum}:{}),costEur};total+=costEur;
    }
    const initialMinutes=num(rule?.connectedTimeInitialMinutes),initialFlat=num(rule?.connectedTimeInitialFlatEur),afterInitial=num(rule?.connectedTimeAfterInitialPerMinuteEur);
    if(initialMinutes>0&&initialFlat!=null&&afterInitial!=null&&duration>0){
      const excessMinutes=Math.max(0,duration-initialMinutes),costEur=money(initialFlat+excessMinutes*afterInitial);
      components.connectedTimeInitialTier={initialMinutes,initialFlatEur:initialFlat,excessMinutes,eurPerMinuteAfterInitial:afterInitial,costEur};total+=costEur;
    }
    const fixed=num(rule?.connectedTimeComponentEur);if(includeOneTimeFees&&fixed!=null&&fixed!==0){components.connectedTimeComponent=money(fixed);total+=components.connectedTimeComponent;}
    const sessionFee=num(rule?.sessionFeeEur);if(includeOneTimeFees&&sessionFee!=null&&sessionFee!==0){components.sessionFee=money(sessionFee);total+=components.sessionFee;}
    if((num(rule?.congestionTimePerMinute)??0)>0||(rule?.ocpiCongestionDurationBands||[]).some(b=>(num(b?.[2])??0)>0)){
      const congestion=congestionFee(rule,session);
      if(congestion.complete===false)return{complete:false,reason:congestion.reason,components};
      components.congestionTime=congestion;total+=congestion.totalEur;
    }
    const minimum=num(rule?.minimumSessionEur);if(minimum!=null&&total<minimum){components.minimumSession={minimumEur:minimum,preMinimumTotalEur:money(total),topUpEur:money(minimum-total)};total=minimum;}
    return{totalEur:money(total),components};
  }
  function segmentableRule(rule,wholeSessionMinutes=null){
    if(!rule)return false;
    if(rule.billing==='powerMinute')return false;
    // Weekday-dependent OCPI time windows are segmentable: the evaluator
    // already splits at local midnight and calls ruleDayMatches again.
    // A weekday list (including seven days) must not make a valid
    // time-of-use tariff incalculable when the session crosses a boundary.
    if(rule.mustEndSameLocalDay===true||rule.holidayOnly===true||rule.excludeHolidays===true)return false;
    // Zero-priced dimensions are not affected by their OCPI rounding step.
    // Keep every *billable* step fail-closed across tariff boundaries: rounding
    // each segment independently would otherwise risk double charging.
    // OCPI duration bands are selected on the WHOLE session duration.
    // A future paid TIME step cannot charge a session below its threshold.
    // Unknown duration or malformed bounds fail closed.
    const hasBands=dimension=>{
      const bands=Array.isArray(rule.ocpiDurationBands)?
        rule.ocpiDurationBands.filter(b=>String(b?.[0]||'').toUpperCase()===dimension):[];
      if(!bands.length)return false;
      const minutes=num(wholeSessionMinutes);
      if(minutes==null||minutes<0)return true;
      const seconds=minutes*60;
      return bands.some(b=>{
        const from=num(b?.[1]),to=b?.[2]==null?Infinity:num(b[2]);
        if(from==null||from<0||to==null||to<=from)return true;
        return seconds>=from&&seconds<to;
      });
    };
    const energyCharge=num(rule.pricePerKwh);
    const timeCharge=num(rule.chargePerMinute)??num(rule.chargingTimePerMinuteEur);
    const billableEnergyStep=num(rule.energyStepWh)>0&&
      ((energyCharge??0)!==0||hasBands('ENERGY'));
    const billableChargingStep=num(rule.chargingTimeStepSeconds)>0&&
      ((timeCharge??0)!==0||hasBands('TIME'));
    const billableParkingStep=num(rule.parkingTimeStepSeconds)>0&&
      ((num(rule.idlePerMinute)??0)!==0||hasBands('PARKING_TIME'));
    if(rule.energyRounding==='started_kwh'||billableEnergyStep||
       num(rule.connectedTimeStepSeconds)>0||billableChargingStep||billableParkingStep)return false;
    if(num(rule.connectedTimeBlockMinutes)>0||num(rule.connectedTimeBlockEur)!=null)return false;
    if(num(rule.connectedTimeFreeMinutes)!=null||num(rule.connectedTimePerMinuteAfterFreeEur)!=null)return false;
    if(num(rule.connectedTimeInitialMinutes)!=null||num(rule.connectedTimeInitialFlatEur)!=null||num(rule.connectedTimeAfterInitialPerMinuteEur)!=null)return false;
    if(num(rule.connectedTimeComponentEur)!=null&&num(rule.connectedTimeComponentEur)!==0)return false;
    if(num(rule.sessionFeeEur)!=null&&num(rule.sessionFeeEur)!==0)return false;
    if(num(rule.minimumSessionEur)!=null)return false;
    return true;
  }
  function addMinutes(value,minutes){
    const d=value instanceof Date?new Date(value.getTime()):new Date(value);if(Number.isNaN(d.getTime()))return null;
    return new Date(d.getTime()+Number(minutes||0)*60000);
  }
  function invariantBillableStepRule(pricing,session,timeZone){
    // One all-day, seven-day rule cannot change price at the clock boundary.
    // In that narrow case, evaluate all rounded dimensions once on the FULL
    // charging session rather than independently rounding midnight slices.
    const rules=Array.isArray(pricing?.rules)?pricing.rules:[];
    if(rules.length!==1)return null;
    const rule=rules[0];
    if(!rule)return null;
    const wholeClock=rule.scope==='allDay'||
      (rule.scope==='timeWindow'&&hm(rule.start,0)===0&&hm(rule.end,1440)===1440);
    if(!wholeClock||rule.mustEndSameLocalDay===true||rule.holidayOnly===true||
       rule.excludeHolidays===true||rule.validFromDate!=null||rule.validThroughDate!=null)return null;
    const days=rule.daysOfWeek??rule.days;
    if(Array.isArray(days)&&days.length>0&&
       !(days.length===7&&new Set(days.map(Number)).size===7&&
         days.every(day=>Number.isInteger(Number(day))&&Number(day)>=0&&Number(day)<=6)))return null;
    const hasBands=dimension=>Array.isArray(rule.ocpiDurationBands)&&
      rule.ocpiDurationBands.some(b=>String(b?.[0]||'').toUpperCase()===dimension);
    const paidTime=num(rule.chargingTimeStepSeconds)>0&&
      ((num(rule.chargePerMinute)??num(rule.chargingTimePerMinuteEur)??0)!==0||hasBands('TIME'));
    const paidEnergy=num(rule.energyStepWh)>0&&
      ((num(rule.pricePerKwh)??0)!==0||hasBands('ENERGY'));
    if(!paidTime&&!paidEnergy)return null;
    return matchingRule(pricing,session.startAt,timeZone,session)===rule?rule:null;
  }
  function evaluateSegmentedRules(pricing,session={},timeZone=null){
    const duration=Math.max(0,num(session.durationMinutes)??0),energy=Math.max(0,num(session.energyKwh)??0),charging=Math.max(0,Math.min(duration,num(session.chargingMinutes)??duration)),postCharge=Math.max(0,num(session.postChargeMinutes)??0);
    if(!session.startAt)return{complete:false,reason:'segmentation_requires_start_time'};
    const invariant=duration>0?invariantBillableStepRule(pricing,session,timeZone):null;
    if(invariant){
      const evaluated=evaluateRule(invariant,{...session,tariffDurationMinutes:duration,includeOneTimeFees:true});
      if(evaluated.complete===false)return evaluated;
      return{complete:true,totalEur:evaluated.totalEur,components:{segmentedPricing:{
        wholeSessionSingleRule:true,totalEur:evaluated.totalEur,
        segments:[{startAt:new Date(session.startAt).toISOString(),durationMinutes:duration,
          chargingMinutes:charging,energyKwh:energy,totalEur:evaluated.totalEur,
          components:evaluated.components,rule:invariant}]
      }}};
    }
    if(duration<=0){
      const rule=matchingRule(pricing,session.startAt,timeZone,session);if(!rule)return{complete:false,reason:'no_matching_time_rule'};
      if(!segmentableRule(rule,duration))return{complete:false,reason:'tariff_window_crossing_unsupported_components'};
      const evaluated=evaluateRule(rule,{...session,energyKwh:energy,durationMinutes:0,tariffDurationMinutes:duration,postChargeMinutes:session.postChargeMinutes});
      if(evaluated.complete===false)return evaluated;
      return{complete:true,totalEur:evaluated.totalEur,components:{segmentedPricing:{segments:[{startAt:new Date(session.startAt).toISOString(),durationMinutes:0,energyKwh:energy,totalEur:evaluated.totalEur,rule}]}}};
    }
    if(postCharge>duration-charging+1e-9)return{complete:false,reason:'post_charge_duration_exceeds_session'};
    let elapsed=0,total=0;const segments=[];
    while(elapsed<duration-1e-9){
      const at=addMinutes(session.startAt,elapsed);if(!at)return{complete:false,reason:'invalid_segmentation_start_time'};
      const rule=matchingRule(pricing,at,timeZone,session);if(!rule)return{complete:false,reason:'no_matching_time_rule',segmentStartAt:at.toISOString()};
      if(!segmentableRule(rule,duration))return{complete:false,reason:'tariff_window_crossing_unsupported_components',segmentStartAt:at.toISOString(),matchedRule:rule};
      let boundary=minutesUntilRuleBoundary(rule,at,timeZone);if(boundary==null)return{complete:false,reason:'unresolved_tariff_boundary'};
      if(!Number.isFinite(boundary))boundary=duration-elapsed;
      const slice=Math.min(duration-elapsed,Math.max(boundary,1e-6));
      const chargeOverlap=Math.max(0,Math.min(charging,elapsed+slice)-elapsed),segmentEnergy=charging>0?energy*(chargeOverlap/charging):0;
      const postChargeOverlap=Math.max(0,Math.min(elapsed+slice,charging+postCharge)-Math.max(elapsed,charging));
      const evaluated=evaluateRule(rule,{...session,energyKwh:segmentEnergy,durationMinutes:slice,chargingMinutes:chargeOverlap,tariffDurationMinutes:duration,postChargeMinutes:postChargeOverlap,includeOneTimeFees:elapsed===0,congestionSegmentOffsetMinutes:elapsed,congestionSegmentDurationMinutes:slice});
       if(evaluated.complete===false)return evaluated;
      total+=evaluated.totalEur;
      segments.push({startAt:at.toISOString(),durationMinutes:money(slice),chargingMinutes:money(chargeOverlap),energyKwh:money(segmentEnergy),totalEur:evaluated.totalEur,components:evaluated.components,rule});
      elapsed+=slice;
      if(segments.length>96)return{complete:false,reason:'tariff_segmentation_guard'};
    }
    return{complete:true,totalEur:money(total),components:{segmentedPricing:{segments,totalEur:money(total)}}};
  }
  function evaluateConditionalSessionFees(fees,session={}){
    if(fees==null)return{complete:true,totalEur:0,component:null};
    if(!Array.isArray(fees))return{complete:false,totalEur:0,component:null,reason:'invalid_conditional_session_fees'};
    const energy=Math.max(0,num(session.energyKwh)??0),duration=Math.max(0,num(session.durationMinutes)??0),items=[];let total=0;
    for(const fee of fees){
      const amount=num(fee?.amountEur),conditions=fee?.conditions;
      if(amount==null||amount<0||!Array.isArray(conditions)||!conditions.length)return{complete:false,totalEur:0,component:null,reason:'invalid_conditional_session_fee'};
      let applies=true;const evaluated=[];
      for(const condition of conditions){
        const threshold=num(condition?.value);if(threshold==null||threshold<0)return{complete:false,totalEur:0,component:null,reason:'invalid_conditional_fee_threshold'};
        let matched=false,detail=null;
        if(condition?.kind==='energy_above_kwh'){
          matched=energy>threshold;detail={kind:'energy_above_kwh',value:threshold,actualEnergyKwh:energy,matched};
        }else if(condition?.kind==='session_duration_after_minutes'){
          matched=duration>threshold;detail={kind:'session_duration_after_minutes',value:threshold,actualDurationMinutes:duration,matched};
        }else return{complete:false,totalEur:0,component:null,reason:'unsupported_conditional_fee_condition',conditionKind:condition?.kind||null};
        evaluated.push(detail);if(!matched)applies=false;
      }
      const costEur=applies?money(amount):0;if(applies)total+=costEur;
      items.push({amountEur:amount,applied:applies,costEur,conditions:evaluated});
    }
    return{complete:true,totalEur:money(total),component:{fees:items,costEur:money(total)}};
  }
  function exemptWindowContains(window,minute){
    const start=hm(window?.start,null),end=hm(window?.end,null);if(start==null||end==null)return false;
    if(start===end)return true;
    if(end>start)return minute>=start&&minute<end;
    return minute>=start||minute<end;
  }
  function postChargeBillableMinutes(fee,{postChargeMinutes=0,postChargeStartAt=null,chargingMinutes=null}={},timeZone=null){
    const duration=Math.max(0,num(postChargeMinutes)??0),stay=num(fee?.connectedMinutes);
    // Some fees after the charge also wait until the car has been plugged in for a published time.
    if(stay!=null&&num(chargingMinutes)==null)return{complete:false,reason:'post_charge_connected_time_required',duration};
    const grace=Math.max(0,num(fee?.graceMinutes)??0,stay==null?0:stay-chargingMinutes),afterGrace=Math.max(0,duration-grace);
    const windows=Array.isArray(fee?.exemptLocalWindows)?fee.exemptLocalWindows.filter(Boolean):[];
    if(afterGrace<=0)return{complete:true,duration,grace,afterGrace,billableMinutes:0,exemptMinutes:0};
    if(!windows.length)return{complete:true,duration,grace,afterGrace,billableMinutes:afterGrace,exemptMinutes:0};
    if(!postChargeStartAt)return{complete:false,reason:'post_charge_exemption_requires_start_time',duration,grace,afterGrace};
    const start=new Date(postChargeStartAt);if(Number.isNaN(start.getTime()))return{complete:false,reason:'invalid_post_charge_start_time',duration,grace,afterGrace};
    const billableStartMs=start.getTime()+grace*60000;let remaining=afterGrace,offset=0,billable=0,exempt=0;
    while(remaining>1e-9){
      const slice=Math.min(1,remaining),mid=new Date(billableStartMs+(offset+slice/2)*60000),minute=minuteOfDay(mid,timeZone);
      if(minute==null)return{complete:false,reason:'post_charge_exemption_timezone_unresolved',duration,grace,afterGrace};
      if(windows.some(w=>exemptWindowContains(w,minute)))exempt+=slice;else billable+=slice;
      remaining-=slice;offset+=slice;
    }
    return{complete:true,duration,grace,afterGrace,billableMinutes:money(billable),exemptMinutes:money(exempt)};
  }
  // The fee after the charge with its published ceilings: one for the stay, one for a charge that ends at night (e-Totem).
  function evaluatePostChargeFee(fee,session={},timeZone=null){
    const plain=uncappedPostChargeFee(fee,session,timeZone),maximum=num(fee?.maximumEur),night=fee?.nightCap;
    if(plain.complete===false||!(plain.totalEur>0)||!(maximum>0)&&!night)return plain;
    let total=maximum>0?Math.min(plain.totalEur,maximum):plain.totalEur;
    if(night){
      const fail=reason=>({complete:false,totalEur:0,component:null,reason}),charging=num(session.chargingMinutes);
      const from=session.postChargeStartAt?Date.parse(session.postChargeStartAt):Date.parse(session.startAt||'')+(charging??NaN)*60000,stay=num(session.postChargeMinutes)??0;
      if(hm(night.start,null)==null||hm(night.end,null)==null||!(num(night.eur)>=0)||stay>10080)return fail('invalid_post_charge_night_cap');
      if(!timeZone||!Number.isFinite(from))return fail('post_charge_night_cap_requires_start_time');
      const seen=new Set();for(let at=0;at<stay;at+=10)seen.add(exemptWindowContains(night,minuteOfDay(new Date(from+at*60000),timeZone)));
      seen.add(exemptWindowContains(night,minuteOfDay(new Date(from+Math.max(0,stay-.01)*60000),timeZone)));
      // From day to night or back, nothing says which rule holds: priced only when the ceiling is not reached.
      if(seen.size===1){if(seen.has(true))total=Math.min(total,num(night.eur));}
      else if(total>num(night.eur)+1e-9)return fail('post_charge_night_cap_reading_open');
    }
    return{totalEur:money(total),component:{...plain.component,costEur:money(total),...(total<plain.totalEur?{uncappedCostEur:plain.totalEur}:{})}};
  }
  function uncappedPostChargeFee(fee,session={},timeZone=null){
    if(!fee)return{totalEur:0,component:null};
    const span=postChargeBillableMinutes(fee,session,timeZone);if(span.complete===false)return{totalEur:0,component:null,complete:false,reason:span.reason};
    const duration=span.duration,grace=span.grace,billable=span.billableMinutes,exemptMinutes=span.exemptMinutes;
    const baseComponent={postChargeMinutes:duration,graceMinutes:grace,billableMinutes:billable,exemptMinutes,costEur:0};
    if(billable<=0)return{totalEur:0,component:baseComponent};
    if(Array.isArray(fee.localRateWindows)){
      if(!timeZone)
        return{complete:false,totalEur:0,component:null,reason:'post_charge_rate_windows_require_time_zone'};
      if(Array.isArray(fee.exemptLocalWindows)&&fee.exemptLocalWindows.length)
        return{complete:false,totalEur:0,component:null,reason:'post_charge_rate_and_exemption_windows_conflict'};
      const windows=fee.localRateWindows;
      if(!windows.length||windows.some(w=>hm(w?.start,null)==null||hm(w?.end,null)==null||
        num(w?.eurPerMinute)==null||num(w.eurPerMinute)<0))
        return{complete:false,totalEur:0,component:null,reason:'invalid_post_charge_rate_windows'};
      const explicit=session.postChargeStartAt;
      const charging=num(session.chargingMinutes),start=new Date(session.startAt||'');
      const derived=!explicit&&charging!=null&&charging>=0&&!Number.isNaN(start.getTime())
        ?new Date(start.getTime()+charging*60000):null;
      const postStart=new Date(explicit||derived||'');
      if(Number.isNaN(postStart.getTime()))
        return{complete:false,totalEur:0,component:null,reason:'post_charge_rate_windows_require_start_time'};
      const minuteCount=Math.ceil(billable-1e-9);
      if(minuteCount>10080)
        return{complete:false,totalEur:0,component:null,reason:'post_charge_duration_out_of_range'};
      const billableStart=postStart.getTime()+grace*60000,used=new Map();let total=0;
      const matchingRate=instant=>{
        const minute=minuteOfDay(new Date(instant),timeZone);
        if(minute==null)return null;
        const matches=windows.filter(w=>exemptWindowContains(w,minute));
        return matches.length===1?matches[0]:null;
      };
      for(let i=0;i<minuteCount;i++){
        const from=billableStart+i*60000,to=from+Math.min(1,billable-i)*60000;
        const first=matchingRate(from),last=matchingRate(Math.max(from,to-1));
        if(!first||!last||first!==last)
          return{complete:false,totalEur:0,component:null,reason:'post_charge_rate_boundary_within_started_minute'};
        const rate=num(first.eurPerMinute);
        total+=rate;
        const key=`${first.start}|${first.end}|${rate}`;
        const item=used.get(key)||{start:first.start,end:first.end,eurPerMinute:rate,billedMinutes:0,costEur:0};
        item.billedMinutes+=1;item.costEur=money(item.billedMinutes*rate);used.set(key,item);
      }
      const costEur=money(total);
      return{totalEur:costEur,component:{...baseComponent,billedStartedMinutes:minuteCount,
        appliedRateWindows:[...used.values()],costEur}};
    }
    const blockMinutes=num(fee.blockMinutes),blockEur=num(fee.blockEur);
    if(blockMinutes>0&&blockEur!=null){
      const blocks=fee.rounding==='started_block'?Math.ceil(billable/blockMinutes):billable/blockMinutes,costEur=money(blocks*blockEur);
      return{totalEur:costEur,component:{...baseComponent,blocks,blockMinutes,unitPriceEur:blockEur,costEur}};
    }
    const perMinute=num(fee.eurPerMinute);if(perMinute!=null){const costEur=money(billable*perMinute);return{totalEur:costEur,component:{...baseComponent,eurPerMinute:perMinute,costEur}};}
    return{totalEur:0,component:null,complete:false,reason:'unsupported_post_charge_fee'};
  }
  // Published floor and ceiling of the whole session, applied once every other term is added.
  function applyMinimumTotal(pricing,total,components){
    const minimum=num(pricing?.minimumTotalEur),maximum=num(pricing?.maximumTotalEur);
    if(maximum>0&&total>maximum)return{totalEur:money(maximum),components:{...components,maximumSession:{maximumEur:maximum,preMaximumTotalEur:money(total),adjustmentEur:money(maximum-total)}}};
    if(minimum==null||total>=minimum)return{totalEur:money(total),components};
    const topUp=money(minimum-total);return{totalEur:money(minimum),components:{...components,minimumTotal:{minimumEur:minimum,preMinimumTotalEur:money(total),topUpEur:topUp}}};
  }
  // Same terms and complementary windows: round once per dimension, not per window.
  function invariantPair(rules){
    if(rules.length!==2)return false;
    const [a,b]=rules;
    const terms=({scope,start,end,...other})=>JSON.stringify(other);
    if(rules.some(r=>r.scope==='allDay'&&Object.keys(r).every(k=>['scope','pricePerKwh','energyStepWh'].includes(k)))&&
       a.pricePerKwh>0&&terms(a)===terms(b))return true;
    return rules.every(r=>r.scope==='timeWindow'&&hm(r.start,null)!=null&&hm(r.end,null)!=null&&
      !r.days&&!r.daysOfWeek&&!r.validFromDate&&!r.validThroughDate&&!r.holidayOnly&&!r.excludeHolidays)&&
      hm(a.start)!==hm(a.end)&&hm(a.start)===hm(b.end)&&hm(b.start)===hm(a.end)&&terms(a)===terms(b);
  }
  // Endesa's published day/night schedule locks energy at plug-in. Keep the
  // actual REVE connector prices. Never apply the public app's generic price.
  function endesaGrid(offer,session,timeZone){
    const groups=offer.pricing.componentGroups;
    if(offer.sourceId!=='spain-reve-offers'||offer.provider!=='ENDESA X WAY, S.L.'||
       !offer.metadata?.reveConnectorId||offer.metadata.channel!=='operator_direct'||
       groups?.length!==1||groups[0].kind!=='ENERGY')return null;
    const rules=groups[0].rules,kw=num(session.connectorPowerKw??session.powerKw);
    const ends={'00:00':'06:59','07:00':'22:59','23:00':'23:59'};
    if(!rules?.length||!rules.every(r=>r.scope==='timeWindow'&&ends[r.start]&&ends[r.start]===r.end&&r.maxPowerKw>0&&
      r.pricePerKwh>0&&Object.keys(r).every(k=>['scope','start','end','maxPowerKw','pricePerKwh','energyStepWh'].includes(k))))return null;
    const minute=minuteOfDay(session.startAt,timeZone);
    if(!(kw>0)||minute==null)return{complete:false,reason:'missing_rule_context'};
    const ceiling=Math.min(...rules.filter(r=>r.maxPowerKw>=kw).map(r=>r.maxPowerKw));
    const selected=rules.filter(r=>r.maxPowerKw===ceiling);
    const slot=minute<420?'00:00':minute<1380?'07:00':'23:00';
    const matches=selected.filter(r=>r.start===slot);
    if(matches.length!==1)return{complete:false,reason:'endesa_unresolved_power_window'};
    const rule=matches[0],quote=evaluateRule(rule,session);
    if(quote.complete===false)return quote;
    return{...quote,priceSelectionBasis:'session_start_local_time',matchedRule:rule,
      components:{componentGroups:[{kind:'ENERGY',matched:true,costEur:quote.totalEur,components:quote.components,rule,segmented:false}]}};
  }
  // Duferco Pay per Use charges the highest band encountered during charging.
  // Local calendar boundaries include Sundays and Italian holidays.
  function dufercoPeak(offer,session,timeZone){
    const p=offer.pricing;
    if(p.postChargeFee||p.conditionalSessionFees?.length||p.minimumTotalEur||p.maximumTotalEur||p.longConnectionFee||offer.sourceId!=='italy-verified-offers'||offer.provider!=='Duferco Mobility'||
       offer.metadata?.channel!=='operator_direct'||p.holidayCalendar!=='IT'||timeZone!=='Europe/Rome'||
       !p.rules?.length||!p.rules.every(r=>r.pricePerKwh>0&&Object.keys(r).every(k=>
       ['scope','start','end','daysOfWeek','holidayOnly','excludeHolidays','mustEndSameLocalDay','pricePerKwh'].includes(k))))return null;
    const duration=num(session.chargingMinutes)??(num(session.durationMinutes)??0)-(num(session.postChargeMinutes)??0);
    const start=Date.parse(session.startAt);
    if(!(duration>0)||duration>10080||!Number.isFinite(start))return{complete:false,reason:'missing_rule_context'};
    let best;
    for(let ms=start;ms<start+duration*60000;){
      const at=new Date(ms),r=matchingRule(p,at,timeZone,session);
      if(!r)return{complete:false,reason:'no_matching_time_rule'};
      if(!best||r.pricePerKwh>best.pricePerKwh)best=r;
      // Recheck local time every hour, including clock changes.
      ms+=Math.min(60,minutesUntilRuleBoundary(r,at,timeZone))*60000-ms%60000;
    }
    return{complete:true,...evaluateRule(best,session),matchedRule:best,priceSelectionBasis:'highest_charging_rate'};
  }
  function evaluateComponentGroups(pricing,session={},timeZone=null){
    const groups=Array.isArray(pricing?.componentGroups)?pricing.componentGroups:[];if(!groups.length)return{complete:false,reason:'missing_component_groups'};
    let total=0,matchedGroups=0;const components={componentGroups:[]};
    for(const group of groups){
      const rules=Array.isArray(group?.rules)?group.rules:[];if(!rules.length)continue;
      const localPricing={...pricing,rules};const match=matchingRuleDetailed(localPricing,session.startAt,timeZone,session);if(match.unknown)return{complete:false,reason:match.reason,componentKind:group.kind||null};const rule=match.rule;
      if(!rule){components.componentGroups.push({kind:group.kind||null,matched:false,costEur:0});continue;}
      matchedGroups++;
      // OCPI first-match time windows must be evaluated across the ENTIRE
      // charging session. A session-start-only price is never sufficient
      // when the tariff changes mid-session.
      const duration=Math.max(0,num(session.durationMinutes)??0);
      const boundary=pricing?.ocpiFirstMatch===true&&session.startAt?
        minutesUntilRuleBoundary(rule,session.startAt,timeZone):Infinity;
      // Unplugging later cannot extend an energy-only metering period.
      const charge=num(session.chargingMinutes),idle=num(session.postChargeMinutes);
      const energyOnly=groups.length===1&&group.kind==='ENERGY'&&charge>0&&idle>0&&
        Math.abs(charge+idle-duration)<1e-6&&rules.every(r=>r.pricePerKwh!=null&&Object.keys(r).every(k=>
          ['scope','start','end','pricePerKwh','energyStepWh','validFromDate','validThroughDate','daysOfWeek','days'].includes(k)));
      const mustSegment=!invariantPair(rules)&&boundary!=null&&Number.isFinite(boundary)&&(energyOnly?charge:duration)>boundary+1e-9;
      if(mustSegment&&(num(session.postChargeMinutes)??0)>0)
        return{complete:false,reason:'ocpi_post_charge_cross_window_requires_independent_segmentation',componentKind:group.kind||null};
      const evaluated=mustSegment?evaluateSegmentedRules(localPricing,session,timeZone):evaluateRule(rule,session);
      if(evaluated.complete===false)return{...evaluated,componentKind:group.kind||null};
      total+=evaluated.totalEur;
      components.componentGroups.push({kind:group.kind||null,matched:true,costEur:evaluated.totalEur,components:evaluated.components,rule,segmented:mustSegment});
    }
    if(pricing.priceSelectionBasis==='session_start_local_time'&&groups.some(group=>group.rules?.some(rule=>num(rule.pricePerKwh)!=null))){
      const energy=components.componentGroups.filter(group=>group.matched&&num(group.rule?.pricePerKwh)!=null);
      if(energy.length!==1)return{complete:false,reason:energy.length?'ambiguous_start_energy_price':'missing_start_energy_price'};
    }
    if(matchedGroups===0)return{complete:false,reason:'no_matching_tariff_component',components};
    return{complete:true,totalEur:money(total),components};
  }
  // Verified Connected Kerb Midhope guest tariff: parking is a single
  // continuous occupancy charge whether the connector is charging or idle.
  // An independent idle supplement is added ONLY for not-charging minutes.
  // This isolated type must not alter OCPI first-match semantics elsewhere.
  function evaluateVerifiedMidhope(offer,session={}){
    const p=offer?.pricing||{},meta=offer?.metadata||{},timeZone='Europe/London';
    const fail=reason=>({complete:false,reason,offerId:offer?.id||null,currency:'GBP',timeZone});
    if(p.type!=='connected_kerb_midhope_guest_verified'||meta.pricingScope!=='cpo_direct_guest_exact_connector')return fail('unverified_midhope_source');
    const verifiedSockets={
      'GB*CK0*E19825':'a46c9e98-5d68-4025-989a-ab416d7ab670',
      'GB*CK0*E19865':'d19e0ae8-1424-40d8-ae9a-b13fe6704484',
      'GB*CK0*E19716':'f02dbb6d-7fcb-4dd0-8f51-1a27111ab5b0',
      'GB*CK0*E19707':'9a1d7557-d59c-4e95-a929-b667d73843f0'
    };
    if(offer.currency!=='GBP'||meta.sourceEvidence!=='midhope-guest-2026-10-10'||
       !Array.isArray(offer.evseIds)||offer.evseIds.length!==1||
       meta.connectorId!==verifiedSockets[offer.evseIds[0]]||
       !Array.isArray(offer.stationIds)||offer.stationIds.length!==1||
       offer.stationIds[0]!=='cd20ba89-4241-4b39-b738-514f49093e8d')
      return fail('midhope_connector_provenance_missing');
    if(!session.startAt||typeof session.startAt!=='string'||!(/Z$|[+-]\d\d:\d\d$/.test(session.startAt)))return fail('midhope_requires_absolute_start');
    const start=new Date(session.startAt),startMs=start.getTime();
    if(!Number.isFinite(startMs)||start.getUTCSeconds()!==0||start.getUTCMilliseconds()!==0)return fail('midhope_requires_minute_aligned_start');
    const energy=num(session.energyKwh),duration=num(session.durationMinutes);
    const charging=num(session.chargingMinutes)??duration;
    const after=num(session.postChargeMinutes)??0;
    if([energy,duration,charging,after].some(v=>v==null||v<0||!Number.isInteger(v))||charging>duration)return fail('midhope_requires_explicit_valid_session_durations');
    const occupied=duration+after,idle=occupied-charging;
    if(occupied>1440)return fail('midhope_session_exceeds_verified_max_duration');
    const per30=num(p.parkingPerStarted30minGbp),rate=num(p.energyPerKwhGbp),idleRate=num(p.idleSupplementPerMinuteGbp);
    if(p.verifiedSourceVersion!=='2026-10-10-midhope-exact-4'||!p.includesVat||
       per30==null||Math.abs(per30-0.80004)>1e-8||
       rate==null||Math.abs(rate-0.39996)>1e-8||
       idleRate==null||Math.abs(idleRate-0.01)>1e-8)return fail('midhope_unverified_tariff_values');
    // Guest-app 09:30-19:00 Europe/Paris is 08:30-18:00 Europe/London
    // both before and after DST. Revalidate changes in tariffs separately.
    if(startMs<Date.parse('2026-10-10T00:00:00Z'))return fail('midhope_before_observed_tariff');
    const fmt=new Intl.DateTimeFormat('en-GB',{timeZone,weekday:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
    const weekdays=new Set(['Mon','Tue','Wed','Thu','Fri','Sat']);
    let paidRun=0,parkingBlocks=0,paidMinutes=0;
    const segments=[];
    for(let i=0;i<occupied;i++){
      const at=new Date(startMs+i*60000),fields=fmt.formatToParts(at);
      const get=t=>fields.find(x=>x.type===t)?.value;
      const minute=Number(get('hour'))*60+Number(get('minute'));
      const active=weekdays.has(get('weekday'))&&minute>=8*60+30&&minute<18*60;
      if(active){paidRun++;paidMinutes++;}
      if(!active||i===occupied-1){
        if(paidRun){
          const blocks=Math.ceil(paidRun/30);parkingBlocks+=blocks;
          segments.push({billableMinutes:paidRun,startedHalfHourBlocks:blocks,costGbp:money(blocks*per30)});
          paidRun=0;
        }
      }
    }
    const energyGbp=money(energy*rate),parkingGbp=money(parkingBlocks*per30),
      idleGbp=money(idle*idleRate),total=money(energyGbp+parkingGbp+idleGbp);
    return{complete:true,totalEur:total,currency:'GBP',offerId:offer?.id||null,timeZone,
      segmented:segments.length>1,components:{
        energy:energyGbp,parkingTime:{costGbp:parkingGbp,paidMinutes,startedHalfHourBlocks:parkingBlocks,segments},
        idleSupplement:{costGbp:idleGbp,idleMinutes:idle,rateGbpPerMinute:idleRate},
        guestPreAuthorisation:{amountGbp:25,includedInTotal:false},
        sourcePriceBasis:'GBP including VAT, user screenshot and exact guest socket tariff'
      }};
  }
  // The documented local 08:00/20:00 windows survive DST. The overnight
  // cap applies to each continuous night window, not the whole session.
  function evaluateCappedMinutes(pricing,session,timeZone){
    const from=session.startAt==null?NaN:new Date(session.startAt).getTime(), duration=num(session.durationMinutes);
    const rules=pricing.rules, invalid={complete:false,reason:'invalid_capped_time_tariff'};
    if(timeZone!=='Europe/Paris'||!Number.isFinite(from)||duration==null||duration<0||duration>10080||
       !Array.isArray(rules)||rules.length!==2||rules[0].start!=='08:00'||rules[0].end!=='20:00'||
       rules[1].start!=='20:00'||rules[1].end!=='08:00'||
       rules.some(r=>!(num(r.pricePerMinute)>0)||(r.capEur!=null&&!(num(r.capEur)>0))))return invalid;
    const end=from+duration*60000, segments=[];
    const which=ts=>{const m=minuteOfDay(ts===null?null:new Date(ts),timeZone);return m==null?-1:m>=480&&m<1200?0:1;};
    let pos=from,total=0;
    while(pos<end){
      const index=which(pos); if(index<0)return invalid;
      let boundary=end,lo=pos;
      // Scanning in elapsed time cannot skip a 12-hour tariff window.
      for(let probe=Math.min(end,pos+1800000);;probe=Math.min(end,probe+1800000)){
        const signal=which(probe);
        if(signal<0)return invalid;
        if(signal!==index){
          let hi=Math.ceil(probe);
          while(hi-lo>1){const mid=Math.floor((lo+hi)/2);if(which(mid)===index)lo=mid;else hi=mid;}
          boundary=Math.min(end,hi);break;
        }
        if(probe===end)break;lo=probe;
      }
      const rule=rules[index],span=(boundary-pos)/60000,raw=span*Number(rule.pricePerMinute);
      const cost=Math.min(raw,num(rule.capEur)??Infinity);
      segments.push({startAt:new Date(pos).toISOString(),durationMinutes:money(span),totalEur:money(cost),rule});
      total+=cost;pos=boundary;
    }
    return{complete:true,totalEur:money(total),components:{segmentedPricing:{segments,totalEur:money(total)}},segmented:segments.length>1};
  }
  // Prices of the stay itself, whatever the car takes: published hours of the day, each with its price per started
  // block since the plug-in, or one fixed price, or a ceiling. A started block costs the price of its first minute.
  // Two things the pages leave open are read both ways, and priced only when both readings agree:
  // whether the first hour starts again in the morning (unless the source says it does not), and which kWh a night counts when it also saw some of the day.
  function evaluateStaySchedule(offer,session,timeZone){
    const p=offer.pricing,fail=reason=>({complete:false,reason,offerId:offer.id||null,timeZone}),periods=p.periods;
    const start=Date.parse(session.startAt),post=Math.max(0,num(session.postChargeMinutes)??0),charging=num(session.chargingMinutes);
    const duration=num(session.durationMinutes)??(charging==null?null:charging+post),energy=num(session.energyKwh);
    if(!timeZone||!Number.isFinite(start))return fail('stay_schedule_local_clock_required');
    if(duration==null||duration<0||duration>10080||energy==null||energy<0)return fail('stay_schedule_invalid_session');
    if(!Array.isArray(periods)||!periods.length||periods.some(x=>hm(x.start,null)==null||hm(x.end,null)==null||!x.tiers&&!(num(x.flatEur)>=0)||
      (x.tiers||[]).some((t,i,all)=>t.length!==3||!(t[0]===0||i&&t[0]>all[i-1][0])||!(num(t[1])>=0)||!(num(t[2])>0))))return fail('stay_schedule_invalid');
    const spans=[];
    for(let pos=0;pos<duration-1e-9||!spans.length;){
      const clock=minuteOfDay(new Date(start+Math.round(pos*60000)),timeZone);
      const period=periods.find(x=>exemptWindowContains({start:x.start,end:x.end},clock));if(!period)return fail('stay_schedule_gap');
      // To the end of the period, never past a full hour: the clocks may change there.
      const left=((hm(period.end,null)%1440-clock)%1440+1440)%1440||1440,next=Math.min(duration,pos+left,pos+60-(start/60000+pos)%60);
      const last=spans[spans.length-1];
      if(last?.period===period)last.to=next;else spans.push({period,from:pos,to:next});
      if(next<=pos)break;pos=next;
    }
    const rows=(Array.isArray(session.chargeTimeline)?session.chargeTimeline:[]).map(r=>[num(r.offsetMinutes)??0,num(r.durationMinutes)??0,num(r.energyKwh)??0]);
    const known=Math.abs(rows.reduce((sum,r)=>sum+r[2],0)-energy)<=.01*energy+1e-6?rows:charging>0?[[0,charging,energy]]:[[0,0,energy]];
    const taken=(from,to)=>known.reduce((sum,[at,span,kwh])=>sum+(span>0?kwh*Math.max(0,Math.min(to,at+span)-Math.max(from,at))/span:at>=from&&at<to?kwh:0),0);
    const read=(again,wholeSession)=>{
      let done=0,total=0;const segments=[];
      for(const span of spans){
        const {period}=span,extra=period.extraKwh;let cost=num(period.flatEur)??0,blocks=0;
        const at=[...(period.tiers||[])];
        for(let pos=Math.max(done,span.from);at.length&&(pos<span.to-1e-9||duration===0&&!blocks);blocks++){
          const elapsed=pos-(again?span.from:0),tier=at.reduce((found,t)=>t[0]<=elapsed+1e-6?t:found,at[0]);
          cost+=tier[1];pos+=tier[2];done=pos;
        }
        if(period.capEur!=null)cost=Math.min(cost,period.capEur);
        // The kWh inside may be counted from the start of the stay or of the night; only energy taken at night is ever added.
        const dark=extra?taken(span.from,span.to):0;
        if(extra)cost+=Math.max(0,wholeSession?Math.min(dark,energy-extra.over):dark-extra.over)*extra.eurPerKwh;
        total+=cost;
        segments.push({totalEur:money(cost),durationMinutes:money(span.to-span.from),components:{connectedTimeBlocks:{blocks,costEur:money(cost)}},rule:{scope:periods.length>1?'timeWindow':'allDay',start:period.start,end:period.end,currency:offer.currency||'EUR'}});
      }
      return{total,segments};
    };
    const quote=read(false,false);
    const again=p.tiersFromPlugIn!==true;
    if([[again,false],[false,true],[again,true]].some(way=>Math.abs(read(...way).total-quote.total)>.005))return fail('stay_schedule_reading_open');
    const finalized=applyMinimumTotal(p,quote.total,{segmentedPricing:{segments:quote.segments,totalEur:money(quote.total)}});
    return{complete:true,totalEur:finalized.totalEur,components:finalized.components,offerId:offer.id||null,currency:offer.currency||'EUR',segmented:quote.segments.length>1,timeZone};
  }
  // Belib': past the published hours, each started hour is due.
  function longConnection(pricing,duration){
    const fee=pricing?.longConnectionFee,limit=num(fee?.thresholdMinutes),rate=num(fee?.eurPerHourAfterThreshold);
    if(limit==null||rate==null||!(duration>limit+1e-9))return null;
    const hours=Math.ceil((duration-limit)/60-1e-9);
    return{thresholdMinutes:limit,startedHours:hours,rateEurPerHour:rate,costEur:money(hours*rate)};
  }
  const iziviaFecampProofSha='ff2ace1eeb4a33f54ea0e0f11c3f46863af70b078c9c9846576cf133cae9c420';
  const iziviaFecampEvseIds=new Set(['FRIZFEFAST9711','FRIZFEFAST9713']);
  function evaluateIziviaFecamp(offer,session,timeZone){
    const outcome={offerId:offer?.id||null,currency:'EUR',timeZone};
    const refusal=reason=>({...outcome,complete:false,reason});
    if(Object.keys(offer.pricing).sort().join(',')!=='proofSha256,type'||
       offer.pricing.proofSha256!==iziviaFecampProofSha||offer.sourceId!=='france-izivia-fast-direct-exact'||
       offer.currency!=='EUR'||timeZone!=='Europe/Paris'||offer.kind!=='direct'||
       offer.metadata?.verifiedStationId!=='FRIZFPFAST97'||
       !Array.isArray(offer.evseIds)||offer.evseIds.length!==1||!iziviaFecampEvseIds.has(offer.evseIds[0]))
      return refusal('izivia_fecamp_tariff_not_exactly_bound');
    const duration=num(session.durationMinutes),charging=num(session.chargingMinutes),energy=num(session.energyKwh);
    if(duration==null||duration<0||energy==null||energy<0)return refusal('izivia_fecamp_energy_and_duration_required');
    if(typeof session.startAt!=='string'||!Number.isFinite(Date.parse(session.startAt))||duration>43200)
      return refusal('izivia_fecamp_local_start_required');
    const at=minuteOfDay(session.startAt,timeZone);
    if(at==null)return refusal('izivia_fecamp_local_start_required');
    const startedKwh=Math.ceil(energy),rate=((at>=540&&at<660)||(at>=900&&at<1020))?0.30:0.35;
    const energyFee=money(startedKwh*rate);
    const elapsedOver=Math.ceil(Math.max(0,duration-60));
    if(charging!=null&&charging>duration+1e-8)return refusal('invalid_session_measurement');
    const chargingOver=charging==null?0:Math.ceil(Math.max(0,charging-60));
    const capped=over=>money(Math.min(50,energyFee+over*.30));
    // At a different start date the provider's end-of-window rule is not
    // explicit enough for an extended session. When fees can affect the final
    // capped total, also require the same amount on charging and elapsed clocks.
    if(elapsedOver>0&&energyFee<50){
      const start=localDateParts(session.startAt,timeZone);
      const end=localDateParts(new Date(Date.parse(session.startAt)+duration*60000).toISOString(),timeZone);
      if(!start||!end||[start.year,start.month,start.day].join('-')!==[end.year,end.month,end.day].join('-'))
        return refusal('izivia_fecamp_time_fee_midnight_unverified');
      if(capped(elapsedOver)!==capped(chargingOver))
        return refusal('izivia_fecamp_time_fee_clock_unverified');
    }
    const fee=money(chargingOver*.30),gross=money(energyFee+fee),total=money(Math.min(50,gross));
    const components={energy:energyFee,chargingTime:fee};
    if(gross>50)components.maximumSession={maximumEur:50,preMaximumTotalEur:gross,adjustmentEur:money(50-gross)};
    return{...outcome,complete:true,totalEur:total,components,matchedRule:{pricePerKwh:rate,currency:'EUR',energyRounding:'started_kwh'},segmented:false};
  }

  // Thresholds use elapsed connection time. Identical charging and parking
  // prices cover consecutive phases, never two fees for the same minute.
  function deferredPrice(offer,session,timeZone){
    const rules=offer.pricing.rules,terms=offer.pricing.verifiedTimeBands;
    const duration=num(session.durationMinutes),charging=num(session.chargingMinutes),energy=num(session.energyKwh);
    const fail=reason=>({complete:false,reason,offerId:offer.id});
    if(duration==null||duration<0||duration>10080||energy==null||energy<0)return fail('after_minutes_invalid_session');
    if(offer.pricing.postChargeFee||offer.pricing.conditionalSessionFees?.length||offer.pricing.minimumTotalEur>0||offer.pricing.maximumTotalEur>0)
      return fail('after_minutes_additional_terms_unverified');
    let bands,rate,cap=null,base,night=null;
    const r=rules[0];
    // Several published time fees, or one whose minutes are not said: none is due before the first of them starts.
    if(!terms&&(rules.length!==1||!r.afterMinutesComponent)&&rules.some(rule=>num(rule.pricePerKwh)>0)&&
      duration<=Math.min(...rules.filter(rule=>num(rule.afterMinutesRate)>0).map(rule=>num(rule.afterMinutesThreshold)??0)))
      return evaluateOffer({...offer,pricing:{...offer.pricing,rules:rules.map(rule=>({...rule,afterMinutesRate:0,afterMinutesThreshold:0}))}},session);
    if(terms){
      [rate,bands]=terms;
      if(!rules.every(rule=>rule.pricePerKwh===rate)||!bands.length)return fail('after_minutes_grid_mismatch');
      const flat=terms[2]||0;
      // Fourth term: the published ceiling of the time fee over the whole session.
      if(terms[3]!=null&&!((cap=num(terms[3]))>0))return fail('after_minutes_invalid_cap_value');
      base={totalEur:money(rate*energy+flat),components:{energy:money(rate*energy),connectionFee:flat}};
    }else{
      if(rules.length!==1||r.scope!=='allDay'||r.days?.length||r.daysOfWeek?.length)return fail('after_minutes_component_unverified');
      if(!['CONNECTED_TIME','TIME','PARKING_TIME'].includes(r.afterMinutesComponent))return fail('after_minutes_component_unverified');
      const threshold=num(r.afterMinutesThreshold);
      if(threshold==null||threshold<0)return fail('invalid_after_minutes_threshold');
      if(r.afterMinutesComponent!=='CONNECTED_TIME'&&(charging==null||charging<0||charging>duration))return fail('after_minutes_phase_unknown');
      if(r.afterMinutesComponent==='TIME'&&r.chargePerMinute>0||r.afterMinutesComponent==='PARKING_TIME'&&r.idlePerMinute>0)return fail('after_minutes_replacement_unverified');
      cap=num(r.afterMinutesCap);
      if(r.afterMinutesCap!=null&&(cap==null||cap<0))return fail('after_minutes_invalid_cap_value');
      if(cap>0){
        if(r.afterMinutesCapMode==='night_window_local_per_night'){
          night=[hm(r.afterMinutesCapStart,null),hm(r.afterMinutesCapEnd,null)];
          if(night.includes(null)||night[0]<=night[1])return fail('after_minutes_invalid_night_window');
        }else if(r.afterMinutesCapMode!=='whole_session')return fail('after_minutes_cap_window_requires_source_confirmation');
      }
      bands=[[0,1440,threshold*60,r.afterMinutesRate*60]];
      base=evaluateRule({...r,afterMinutesRate:0},session);
      if(base.complete===false)return base;
    }
    const from=!terms&&r.afterMinutesComponent==='PARKING_TIME'?charging:0;
    const until=!terms&&r.afterMinutesComponent==='TIME'?charging:duration;
    const clock=night||bands.some(([a,b])=>a!==0||b!==1440);
    const start=Date.parse(session.startAt);
    if(clock&&(!timeZone||!Number.isFinite(start)))return fail('after_minutes_local_clock_required');
    let fee=0,minutes=0;
    const nights=new Map();
    const local=clock?clockFor(timeZone):null;
    if(local&&!local.feeClock)local.feeClock=new Intl.DateTimeFormat('en-GB',{timeZone,hourCycle:'h23',hour:'2-digit',minute:'2-digit',day:'2-digit',month:'2-digit',year:'numeric'});
    for(let pos=from;pos<until-1e-9;){
      const at=start+Math.round(pos*60000);
      const end=clock?Math.min(until,pos+(60000-(at%60000))/60000):until;
      // Absolute minute keys keep both occurrences of a repeated local hour distinct.
      const keyMinute=Math.floor(at/60000);
      let parts=local?.minutes.get(keyMinute);
      if(clock&&!parts){
        parts=Object.fromEntries(local.feeClock.formatToParts(new Date(at)).map(p=>[p.type,+p.value]));
        if(local.minutes.size>=4096)local.minutes.clear();
        local.minutes.set(keyMinute,parts);
      }
      const t=clock?parts.hour*60+parts.minute:0;
      for(const [a,b,seconds,hourly,maxSeconds] of bands){
        if(!(a<b?t>=a&&t<b:t>=a||t<b))continue;
        const span=Math.max(0,Math.min(end,maxSeconds==null?end:maxSeconds/60)-Math.max(pos,seconds/60)),cost=span*hourly/60;
        minutes+=span;
        if(night&&(t>=night[0]||t<night[1])){
          const key=Date.UTC(parts.year,parts.month-1,parts.day-(t<night[1]?1:0));
          nights.set(key,(nights.get(key)||0)+cost);
        }else fee+=cost;
      }
      pos=end;
    }
    for(const cost of nights.values())fee+=Math.min(cost,cap);
    if(cap>0&&!night)fee=Math.min(fee,cap);
    return{complete:true,matchedRule:terms?{scope:'allDay',pricePerKwh:rate,connectionFee:terms[2]||0}:r,totalEur:money(base.totalEur+fee),currency:offer.currency||'EUR',offerId:offer.id,timeZone,
      components:{...base.components,afterMinutes:{costEur:money(fee),billableMinutes:money(minutes),capEur:cap}}};
  }

  // A price "after 3 hours" is due for the minutes after the third hour, never for the first ones. Rules that carry such
  // limits are read as an ordered list (below); null: nothing to convert, or a term the list cannot carry.
  const DIMENSIONS=['ENERGY','FLAT','TIME','PARKING_TIME'],GRID_FIELDS=new Set(['scope','start','end','billing','currency','days','daysOfWeek','pricePerKwh',
    'chargePerMinute','chargingTimePerMinuteEur','idlePerMinute','connectionFee','sessionFeeEur','ocpiDurationBands','minDurationMinutes','maxDurationMinutes',
    'energyStepWh','chargingTimeStepSeconds','parkingTimeStepSeconds','minPowerKw','maxPowerKw','validFromDate','validThroughDate','reservationState',
    'afterMinutesThreshold','afterMinutesComponent','congestionStartSoc','congestionThresholdSource']); // the last four only qualify a rate, refused when there is one
  const limited=rule=>num(rule?.minDurationMinutes)>0||num(rule?.maxDurationMinutes)>0||Array.isArray(rule?.ocpiDurationBands)&&rule.ocpiDurationBands.length>0;
  const gridPrice=(rule,kind)=>(kind===0?num(rule.pricePerKwh):kind===1?(num(rule.connectionFee)??0)+(num(rule.sessionFeeEur)??0)
    :kind===2?num(rule.chargePerMinute)??num(rule.chargingTimePerMinuteEur):num(rule.idlePerMinute))??0;
  function gridRule(rule){
    if(Object.entries(rule).some(([key,value])=>!GRID_FIELDS.has(key)&&value&&!(Array.isArray(value)&&!value.length))||rule.billing!=null&&!['kwh','minute'].includes(rule.billing))return null;
    const allDay=rule.scope==='allDay',start=allDay?0:hm(rule.start,0)%1440,end=allDay?1440:hm(rule.end,1440)||1440,days=rule.daysOfWeek??rule.days;
    const from=(num(rule.minDurationMinutes)??0)*60,until=rule.maxDurationMinutes==null?Infinity:num(rule.maxDurationMinutes)*60;
    const bands=(rule.ocpiDurationBands||[]).map(b=>[DIMENSIONS.indexOf(String(b?.[0]).toUpperCase()),num(b?.[1])??0,b?.[2]==null?Infinity:num(b[2]),num(b?.[3])]);
    if(!(until>from)||bands.some(([kind,low,high,value])=>kind<0||!(low>=0)||!(high>low)||!(value>=0))||
      bands.some((p,i)=>bands.some((q,j)=>j>i&&p[0]===q[0]&&p[3]!==q[3]&&p[1]<q[2]&&q[1]<p[2])))return null;
    return{rule,start:start===end?0:start,end:start===end?1440:end,days:Array.isArray(days)&&days.length?days.map(Number):null,from,until,bands,
      rank:Number(!allDay)+Number(Array.isArray(days)&&days.length>0)+Number(rule.minDurationMinutes!=null||rule.maxDurationMinutes!=null)};
  }
  function elapsedGrid(offer,session={}){
    const pricing=offer?.pricing||{},groups=pricing.type==='rules'?[{rules:pricing.rules}]:pricing.type==='component_groups'?pricing.componentGroups:null;
    if(!Array.isArray(groups)||!groups.some(g=>Array.isArray(g?.rules)&&g.rules.some(limited)))return null;
    if(pricing.postChargeFee||pricing.conditionalSessionFees?.length||pricing.longConnectionFee||groups.some(g=>!Array.isArray(g?.rules)))return null;
    const timed=groups.some(g=>g.rules.some(r=>r.scope!=='allDay'||(r.daysOfWeek??r.days)?.length)),timeZone=offerTimeZone(offer,session)||(timed?null:'UTC');
    const locked=pricing.priceSelectionBasis==='session_start_local_time',ordered=pricing.ocpiFirstMatch===true;
    if(!timeZone||minuteOfDay(session.startAt,timeZone)==null)return null;
    const grid=[],steps=[0,0,0,0],taken=new Set();
    for(const group of groups){
      const states=group.rules.map(rule=>ruleThresholdStatus({...rule,minDurationMinutes:null,maxDurationMinutes:null},session,timeZone));
      let kept=group.rules.filter((_,i)=>states[i]==='match');
      if(locked){const first=matchingRule({...pricing,rules:kept},session.startAt,timeZone,session);kept=first?[{...first,scope:'allDay',days:null,daysOfWeek:null}]:[];}
      const rules=kept.map(gridRule);
      if(states.includes('unknown')||rules.includes(null)||pricing.type==='rules'&&!rules.length)return null;
      if(!ordered){
        rules.sort((p,q)=>q.rank-p.rank);
        // Two prices of the same rank for the same moment: nothing says which one applies.
        const inside=(x,p)=>p.start<p.end?x>=p.start&&x<p.end:x>=p.start||x<p.end,terms=p=>JSON.stringify([0,1,2,3].map(kind=>gridPrice(p.rule,kind)).concat(p.bands));
        if(rules.some((p,i)=>rules.some((q,j)=>j>i&&p.rank===q.rank&&terms(p)!==terms(q)&&(inside(p.start,q)||inside(q.start,p))&&p.from<q.until&&q.from<p.until&&
          (!p.days||!q.days||p.days.some(day=>q.days.includes(day))))))return null;
      }
      for(const kind of [0,1,2,3]){
        // Rules price the whole stay: a moment without a rule must show, even when time is free elsewhere.
        if(!(pricing.type==='rules'&&kind>1)&&!rules.some(p=>gridPrice(p.rule,kind)>0||p.bands.some(b=>b[0]===kind)||kind===0&&num(p.rule.pricePerKwh)!=null))continue;
        if(taken.has(kind))return null;taken.add(kind);
        const clocks=new Set(),rows=[];
        for(const p of rules){
          const bands=p.bands.filter(b=>b[0]===kind),step=num([p.rule.energyStepWh,0,p.rule.chargingTimeStepSeconds,p.rule.parkingTimeStepSeconds][kind])||0;
          if(step>1&&(gridPrice(p.rule,kind)>0||bands.some(b=>b[3]>0))){if(steps[kind]&&steps[kind]!==step)return null;steps[kind]=step;}
          clocks.add(JSON.stringify([p.start,p.end,p.days]));
          for(const [,low,high,value] of [...bands,[kind,0,Infinity,gridPrice(p.rule,kind)]]){
            const from=Math.max(low,p.from),until=Math.min(high,p.until);if(until<=from)continue;
            rows.push([kind,kind>1?value*60:value,p.start,p.end,from,until===Infinity?null:until,p.days]);
          }
        }
        // A paid rounding step across published hours: where the rounded unit is charged is not published.
        const single=new Set(rows.map(row=>row[1])).size===1?rows.find(row=>row[2]===0&&row[3]===1440&&!row[4]&&row[5]==null&&!row[6]):null;
        if(steps[kind]&&clocks.size>1&&!single)return null;
        grid.push(...(single?[single]:rows));
      }
    }
    return grid.length?{type:'exact_grid',grid,steps,complete:pricing.type==='rules',timeZone,minimumTotalEur:pricing.minimumTotalEur,maximumTotalEur:pricing.maximumTotalEur}:null;
  }

  // Published price elements in order: [kind, price, start, end, from, until, weekdays]. The first element that applies
  // gives the price of its kind at each moment. Kinds: 0 energy per kWh, 1 fixed fee, 2 charging per hour, 3 plugged in
  // after charging, per hour. Start and end are local minutes, from and until seconds since plug-in.
  function evaluateExactGrid(offer,session,timeZone,pricing=offer.pricing){
    const grid=pricing.grid,fail=reason=>({complete:false,reason,offerId:offer.id||null,timeZone});
    const start=Date.parse(session.startAt),energy=num(session.energyKwh),post=Math.max(0,num(session.postChargeMinutes)??0),whole=num(session.durationMinutes);
    const charging=num(session.chargingMinutes)??(whole==null?null:Math.max(0,whole-post)),duration=Math.max(whole??0,(charging??0)+post);
    if(!timeZone||!Number.isFinite(start))return fail('exact_grid_local_clock_required');
    if(energy==null||energy<0||charging==null||charging<0||duration>10080)return fail('exact_grid_invalid_session');
    if(!Array.isArray(grid)||!grid.length||grid.some(e=>!Array.isArray(e)||![0,1,2,3].includes(e[0])||!(num(e[1])>=0)||!(e[2]>=0&&e[2]<1440&&e[3]>0&&e[3]<=1440&&e[2]!==e[3])||!(e[4]>=0)||e[5]!=null&&!(e[5]>e[4])))
      return fail('exact_grid_invalid');
    const rows=(Array.isArray(session.chargeTimeline)?session.chargeTimeline:[]).map(r=>[num(r.offsetMinutes)??0,num(r.durationMinutes)??0,num(r.energyKwh)??0]).filter(r=>r[1]>0&&r[2]>0);
    const timed=rows.length>0&&Math.abs(rows.reduce((sum,r)=>sum+r[2],0)-energy)<=.01*energy+1e-6&&rows.every(r=>r[0]>=0&&r[0]+r[1]<=charging+.02);
    const delivered=(a,b)=>timed?rows.reduce((sum,[at,span,kwh])=>sum+kwh*Math.max(0,Math.min(b,at+span)-Math.max(a,at))/span,0):energy*(b-a)/charging;
    const find=(kind,pos,clock,day)=>grid.find(([k,,a,b,from,until,days])=>k===kind&&(a<b?clock>=a&&clock<b:clock>=a||clock<b)&&
      pos*60>=from-1e-6&&(until==null||pos*60<until-1e-6)&&(!days||days.includes(day)));
    const cost=[0,0,0,0],used=new Map(),locked=pricing.priceSelectionBasis==='session_start_local_time';
    const totals=[0,0,0,0],last=[null,null,null,null],kinds=new Set(grid.map(e=>e[0]));let missing=false;
    const bill=(element,quantity,kind)=>{if(!element){missing=missing||kinds.has(kind)&&pricing.complete===true;return;}totals[kind]+=quantity;last[kind]=element;const value=element[1]*quantity;cost[element[0]]+=value;if(value>0)used.set(element,(used.get(element)||0)+value);};
    const known=clockFor(timeZone).minutes;
    const local=pos=>{
      const at=start+Math.round(pos*60000),key='grid'+Math.floor(at/60000);let found=known.get(key);
      if(!found){
        const minute=new Date(Math.floor(at/60000)*60000);found=[minuteOfDay(minute,timeZone),localDateParts(minute,timeZone)?.weekday];
        if(known.size>=4096)known.clear();known.set(key,found);
      }
      return[found[0]+at%60000/60000,found[1],at];
    };
    const limits=[...new Set([charging,...grid.flatMap(e=>[e[4]/60,e[5]==null?0:e[5]/60])])];
    const clocks=[...new Set([0,...grid.flatMap(e=>[e[2],e[3]%1440])])];
    const [firstClock,firstDay]=local(0);if(firstClock==null||firstDay==null)return fail('exact_grid_local_clock_required');
    // The fixed fee is due once: at plug-in, or the higher one of a long stay when it is reached.
    let fee=find(1,0,firstClock,firstDay);
    for(const at of new Set(grid.filter(e=>e[0]===1&&e[4]>0&&e[4]<=duration*60+1e-6).map(e=>e[4]/60))){
      const [clock,day]=local(at),late=find(1,at,clock,day);if(late?.[4]>0&&late[1]>(fee?.[1]??0))fee=late;
    }
    bill(fee,1,1);
    if(charging===0&&energy>0){const first=find(0,0,firstClock,firstDay);if(!first&&grid.some(e=>e[0]===0))return fail('exact_grid_energy_gap');bill(first,energy,0);}
    for(let pos=0,steps=0;pos<duration-1e-9;){
      if(++steps>4096)return fail('exact_grid_guard');
      const [clock,day,at]=local(pos);
      // Next change of price: a published hour, a published duration, the end of the charge, or a full hour (clock changes).
      let end=Math.min(duration,pos+60-(at/60000)%60);
      for(const limit of limits)if(limit>pos+1e-6)end=Math.min(end,limit);
      for(const c of clocks){const wait=((c-clock)%1440+1440)%1440;if(wait>1e-6)end=Math.min(end,pos+wait);}
      const middle=(pos+end)/2,inside=(clock+middle-pos)%1440;
      if(pos<charging-1e-9){
        const element=locked?find(0,0,firstClock,firstDay):find(0,middle,inside,day);
        if(!element&&energy>0&&grid.some(e=>e[0]===0))return fail('exact_grid_energy_gap');
        bill(element,delivered(pos,end),0);bill(find(2,middle,inside,day),(end-pos)/60,2);
      }else bill(find(3,middle,inside,day),(end-pos)/60,3);
      pos=end;
    }
    if(missing)return fail('no_matching_time_rule');
    // Started steps, when the price has some: Wh for energy, seconds for time, at the last price.
    for(const [kind,step] of (pricing.steps||[]).entries())if(step>1&&totals[kind]>0){const unit=step/(kind===0?1000:3600);bill(last[kind],Math.ceil(totals[kind]/unit-1e-6)*unit-totals[kind],kind);}
    const text=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0'),currency=offer.currency||'EUR';
    const segments=[...used].map(([[kind,price,a,b,from,,days],value])=>({totalEur:money(value),components:kind===3?{parkingTime:money(value)}:{},
      rule:{scope:a===0&&b===1440?'allDay':'timeWindow',start:text(a),end:text(b),currency,days:days||null,
        ...(kind>1&&from>0?{afterMinutesRate:money(price/60),afterMinutesThreshold:money(from/60),afterMinutesComponent:DIMENSIONS[kind]}
          :{[['pricePerKwh','connectionFee','chargePerMinute','idlePerMinute'][kind]]:kind>1?money(price/60):price})}}));
    const components={segmentedPricing:{exactGrid:true,segments,totalEur:money(cost.reduce((a,b)=>a+b,0))}};
    for(const [index,name] of ['energy','connectionFee','chargingTime','parkingTime'].entries())if(cost[index]>0)components[name]=money(cost[index]);
    const finalized=applyMinimumTotal(pricing,cost.reduce((a,b)=>a+b,0),components);
    return{complete:true,totalEur:finalized.totalEur,components:finalized.components,offerId:offer.id||null,currency,segmented:segments.length>1,timeZone};
  }

  // The E55C CPO checkout has two independent dimensions: charging minutes
  // within local tariff windows, and parking minutes AFTER charging ends.
  // This E55C-only type avoids double-billing the session fee across windows.
  function evaluateE55cExact(offer,session){
    const pricing=offer?.pricing||{},zone=pricing.timeZone||'Europe/Paris';
    if(zone!=='Europe/Paris')return{complete:false,reason:'e55c_invalid_timezone'};
    const fee=num(pricing.sessionFeeEur),windows=pricing.localRateWindows;
    if(fee==null||fee<0||!Array.isArray(windows)||windows.length!==2)
      return{complete:false,reason:'e55c_invalid_price'};
    function hhmm(raw){
      const m=/^(\d{2}):(\d{2})$/.exec(String(raw||''));
      if(!m)return null;const h=Number(m[1]),min=Number(m[2]);
      return h<=23&&min<=59?h*60+min:null;
    }
    const parsed=[];
    for(const w of windows){
      const start=hhmm(w.start),end=hhmm(w.end),charging=num(w.chargingTimeEurPerMinute),parking=num(w.parkingTimeEurPerMinute);
      if(start==null||end==null||charging==null||parking==null||charging<0||parking<0||charging>10||parking>10)
        return{complete:false,reason:'e55c_invalid_window'};
      parsed.push({start,end,charging,parking});
    }
    if(!parsed.some(w=>w.start===420&&w.end===1380)||!parsed.some(w=>w.start===1380&&w.end===420))
      return{complete:false,reason:'e55c_invalid_day_night_partition'};
    function rate(at,field){
      const local=minuteOfDay(at,zone);
      if(local==null)return null;
      const w=parsed.find(w=>w.end>w.start?(local>=w.start&&local<w.end):(local>=w.start||local<w.end));
      return w?w[field]:null;
    }
    const connected=num(session.durationMinutes),specifiedCharge=num(session.chargingMinutes),charge=specifiedCharge??connected??0;
    const parking=num(session.postChargeMinutes)??0;
    if(charge<0||parking<0||charge>43200||parking>43200||(connected!=null&&charge>connected+1e-9))
      return{complete:false,reason:'e55c_invalid_session_minutes'};
    const startAt=session.startAt?new Date(session.startAt):null;
    if((charge>0||parking>0)&&(!startAt||Number.isNaN(startAt.getTime())))
      return{complete:false,reason:'e55c_requires_start_time'};
    const postAt=session.postChargeStartAt?new Date(session.postChargeStartAt):(startAt?new Date(startAt.getTime()+charge*60000):null);
    if(parking>0&&(!postAt||Number.isNaN(postAt.getTime())))
      return{complete:false,reason:'e55c_requires_postcharge_start'};
    function segment(start,minutes,kind){
      let total=0,day=0,night=0;
      for(let elapsed=0;elapsed<minutes-1e-9;){
        const slice=Math.min(1,minutes-elapsed);
        const at=new Date(start.getTime()+(elapsed+slice/2)*60000),value=rate(at,kind);
        if(value==null)return null;
        const local=minuteOfDay(at,zone);
        if(local>=420&&local<1380)day+=value*slice;else night+=value*slice;
        total+=value*slice;elapsed+=slice;
      }
      return{totalEur:money(total),dayEur:money(day),nightEur:money(night)};
    }
    const perKwh=num(pricing.energyEurPerKwh),kwh=num(session.energyKwh);
    if(perKwh!=null&&(perKwh<0||perKwh>5||kwh==null||kwh<0))
      return{complete:false,reason:'e55c_invalid_or_missing_energy'};
    const charging=perKwh!=null?{totalEur:money(perKwh*kwh),energyKwh:kwh,eurPerKwh:perKwh}:
      (charge>0?segment(startAt,charge,'charging'):{totalEur:0,dayEur:0,nightEur:0});
    const post=parking>0?segment(postAt,parking,'parking'):{totalEur:0,dayEur:0,nightEur:0};
    if(!charging||!post)return{complete:false,reason:'e55c_window_resolution_failed'};
    return{complete:true,totalEur:money(fee+charging.totalEur+post.totalEur),currency:'EUR',
      offerId:offer?.id||null,timeZone:zone,components:{
        sessionFee:money(fee),
        chargingTime:{minutes:charge,...charging},
        postCharge:{postChargeMinutes:parking,graceMinutes:0,...post}
      }};
  }
  function evaluateOffer(offer,session={}){
    if(offer?.pricing?.type==='e55c_exact')return evaluateE55cExact(offer,session);
    const pricing=offer?.pricing||{},timeZone=offerTimeZone(offer,session);
    if(pricing.type==='capped_local_minutes'){
      const base=evaluateCappedMinutes(pricing,session,timeZone);
      return{...base,offerId:offer?.id||null,currency:offer?.currency||'EUR',timeZone};
    }
    if(pricing.type==='exact_grid')return evaluateExactGrid(offer,session,timeZone);
    if(pricing.type==='stay_schedule')return evaluateStaySchedule(offer,session,timeZone);
    const elapsed=elapsedGrid(offer,session);if(elapsed)return evaluateExactGrid(offer,session,elapsed.timeZone,elapsed);
    if(pricing.type==='connected_kerb_midhope_guest_verified')return evaluateVerifiedMidhope(offer,session);
    if(pricing.type==='izivia_fast_fecamp_exact_20261205')return evaluateIziviaFecamp(offer,session,timeZone);
    const rules=[...(pricing.rules||[]),...(pricing.componentGroups||[]).flatMap(group=>group.rules||[])];
    const needsLocalTime=rules.some(rule=>rule.scope==='timeWindow'||rule.daysOfWeek!=null||rule.days!=null||rule.holidayOnly===true||rule.excludeHolidays===true||rule.validFromDate!=null||rule.validThroughDate!=null);
    if(needsLocalTime&&!timeZone)return{complete:false,reason:'missing_tariff_time_zone',offerId:offer?.id||null};
    if(timeZone){
      try{clockFor(timeZone);}
      catch(_){return{complete:false,reason:'invalid_tariff_time_zone',offerId:offer?.id||null,timeZone};}
    }
    if(pricing.type==='rules'&&rules.some(r=>num(r.afterMinutesRate)>0)){
      return deferredPrice(offer,session,timeZone);
    }
    if(pricing.type==='component_groups'){
      const base=endesaGrid(offer,session,timeZone)||evaluateComponentGroups(pricing,session,timeZone);if(base.complete===false)return{...base,offerId:offer?.id||null,timeZone};
      const finalized=applyMinimumTotal(pricing,base.totalEur,base.components);return{complete:true,...(base.priceSelectionBasis?{priceSelectionBasis:base.priceSelectionBasis,matchedRule:base.matchedRule}:{}),totalEur:finalized.totalEur,components:finalized.components,offerId:offer?.id||null,currency:offer?.currency||'EUR',timeZone};
    }
    if(pricing.type!=='rules'){
      const rate=num(pricing.pricePerKwh);if(rate==null)return{complete:false,reason:'unsupported_pricing',offerId:offer?.id||null};
      const energy=Math.max(0,num(session.energyKwh)??0),base=money(rate*energy),conditional=evaluateConditionalSessionFees(pricing.conditionalSessionFees,session);
      if(conditional.complete===false)return{complete:false,reason:conditional.reason,offerId:offer?.id||null,conditionKind:conditional.conditionKind||null};
      const post=evaluatePostChargeFee(pricing.postChargeFee,session,timeZone);if(post.complete===false)return{complete:false,reason:post.reason,offerId:offer?.id||null};
      const components={energy:base,...(conditional.component?{conditionalSessionFees:conditional.component}:{}),...(post.component?{postCharge:post.component}:{})};
      const finalized=applyMinimumTotal(pricing,base+conditional.totalEur+post.totalEur,components);
      return{complete:true,totalEur:finalized.totalEur,components:finalized.components,offerId:offer?.id||null,currency:offer?.currency||'EUR'};
    }
    const peak=dufercoPeak(offer,session,timeZone);
    if(peak)return{...peak,offerId:offer.id,currency:offer.currency,timeZone};
    const match=matchingRuleDetailed(pricing,session.startAt,timeZone,session);if(match.unknown)return{complete:false,reason:match.reason,offerId:offer?.id||null,timeZone};const rule=match.rule;if(!rule)return{complete:false,reason:'no_matching_time_rule',offerId:offer?.id||null,timeZone};
    const duration=Math.max(0,num(session.durationMinutes)??0),boundary=minutesUntilRuleBoundary(rule,session.startAt,timeZone);
    // Rounding steps keep the published hours from being read as one list; a stay inside one of them needs that rule only.
    if(limited(rule)&&rule.scope==='timeWindow'&&boundary!=null&&duration<=boundary+1e-9){
      const {days,daysOfWeek,...inside}=rule,only=elapsedGrid({...offer,pricing:{...pricing,rules:[{...inside,scope:'allDay'}]}},session);
      if(only)return evaluateExactGrid(offer,session,timeZone,only);
    }
    let base,segmented=false;
    // An explicit session-start tariff remains fixed for the whole connection;
    // do not segment across clock-time window boundaries.
    if(pricing.priceSelectionBasis==='session_start_local_time'){
      // Electra stores the congestion bands on the all-day component,
      // independently of the time window that fixes the energy price.
      let billedRule=rule;
      const policy=rule.electraCongestionPolicy;
      if(policy?.dcOnly&&session.chargingKind!=='DC'){
        billedRule={...rule,congestionTimePerMinute:0,ocpiCongestionDurationBands:[]};
      }else if(policy&&rule.scope==='timeWindow'&&!rule.ocpiCongestionDurationBands?.length&&!(rule.congestionTimePerMinute>0)){
        const candidates=rules.filter(r=>r.scope==='allDay'&&!r.days?.length&&!r.daysOfWeek?.length&&
          r.electraCongestionPolicy?.rateEurPerMinute===policy.rateEurPerMinute&&
          r.congestionStartSoc===policy.startsAtSoc&&r.ocpiCongestionDurationBands?.some(b=>b[2]>0)&&
          ruleThresholdMatches(r,session));
        if(candidates.length===1)billedRule={...rule,congestionStartSoc:candidates[0].congestionStartSoc,
          ocpiCongestionDurationBands:candidates[0].ocpiCongestionDurationBands};
      }
      base=evaluateRule(billedRule,{...session,tariffDurationMinutes:duration});
    }else if(boundary!=null&&Number.isFinite(boundary)&&duration>boundary+1e-9){
      base=evaluateSegmentedRules(pricing,session,timeZone);if(base.complete===false)return{...base,offerId:offer?.id||null,timeZone,boundaryMinutes:boundary};segmented=true;
    }else base=evaluateRule(rule,{...session,tariffDurationMinutes:duration});
    if(base.complete===false)return{...base,offerId:offer?.id||null,timeZone};
    const long=longConnection(pricing,duration);let total=base.totalEur+(long?.costEur||0);
    const conditional=evaluateConditionalSessionFees(pricing.conditionalSessionFees,session);if(conditional.complete===false)return{complete:false,reason:conditional.reason,offerId:offer?.id||null,timeZone,conditionKind:conditional.conditionKind||null};
    total+=conditional.totalEur;
    const post=evaluatePostChargeFee(pricing.postChargeFee,session,timeZone);if(post.complete===false)return{complete:false,reason:post.reason,offerId:offer?.id||null,timeZone};
    total+=post.totalEur;
    const components={...base.components,...(long?{longConnection:long}:{}),...(conditional.component?{conditionalSessionFees:conditional.component}:{}),...(post.component?{postCharge:post.component}:{})};
    const finalized=applyMinimumTotal(pricing,total,components);
    return{complete:true,totalEur:finalized.totalEur,components:finalized.components,offerId:offer?.id||null,currency:offer?.currency||'EUR',matchedRule:rule,segmented,timeZone};
  }
  return{longConnection,evaluateStaySchedule,elapsedGrid,evaluateExactGrid,congestionBillableMinutes,congestionFee,evaluateOffer,offerTimeZone,evaluateRule,evaluateSegmentedRules,evaluateComponentGroups,segmentableRule,ruleThresholdStatus,ruleThresholdMatches,matchingRuleDetailed,evaluateConditionalSessionFees,evaluatePostChargeFee,postChargeBillableMinutes,exemptWindowContains,matchingRule,ruleContains,ruleDayMatches,localDateParts,isHoliday,italianHolidayKeys,minuteOfDay,minutesUntilRuleBoundary,applyMinimumTotal};
});
