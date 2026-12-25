// Electra tariffs -> engine pricing. componentKind and compileTariff are the national collector's own functions
// (Data Lab, electra_france_platform_snapshot.mjs), unchanged. Input: tariffs on stdin; output: pricing or null, same order.
import fs from 'node:fs';
const round=(x,d=6)=>Number(Number(x).toFixed(d));
const weekdays={SUNDAY:0,MONDAY:1,TUESDAY:2,WEDNESDAY:3,THURSDAY:4,FRIDAY:5,SATURDAY:6};
function componentKind(type){
  const t=String(type||'').toUpperCase();
  if(t==='ENERGY'||t.includes('CONSUMPTION'))return 'energy';
  if(t==='TIME')return 'time';
  if(t==='PARKING_TIME')return 'parking';
  if(t==='FLAT')return 'flat';
  if(t==='CONGESTION_TIME')return 'congestion';
  return '';
}
function compileTariff(t){
  const currency=String(t?.currency||'EUR').toUpperCase();
  const base={energy:0,time:0,parking:0,flat:0,congestion:0},windows=new Map(),duration=[],congestionBands=[];
  const unsupported=[];
  for(const el of t?.elements||[]){
    const rr=el?.restrictions||{},values={energy:0,time:0,parking:0,flat:0,congestion:0},present=new Set();
    for(const pc of el?.priceComponents||[]){
      const kind=componentKind(pc?.type),raw=Number(pc?.price);
      if(!kind||!Number.isFinite(raw)){unsupported.push(pc?.type||'unknown');continue;}
      let value=raw;if(kind==='time'||kind==='parking'||kind==='congestion')value/=60;
      values[kind]+=value;present.add(kind);
    }
    if(unsupported.length)return null;
    const start=rr.startTime||null,end=rr.endTime||null;
    const minDur=Number(rr.minDuration);
    const threshold=Number.isFinite(minDur)&&minDur>0?minDur/60:0;
    const days=Array.isArray(rr.dayOfWeek)&&rr.dayOfWeek.length?rr.dayOfWeek.map(x=>weekdays[x]).filter(Number.isInteger):null;
    // OCPI minDuration/maxDuration are seconds, not a reason to discard a valid
    // congestion component. Preserve the bounded rate and the user's SOC 80%
    // default; the runtime calculates the intersection of these conditions.
    if(present.has('congestion')&&(rr.minDuration!=null||rr.maxDuration!=null)){
      const min=rr.minDuration==null?0:Number(rr.minDuration);
      const max=rr.maxDuration==null?null:Number(rr.maxDuration);
      if(!Number.isFinite(min)||min<0||(max!=null&&(!Number.isFinite(max)||max<=min)))return null;
      congestionBands.push({min,max,rate:values.congestion,start,end,days});
      values.congestion=0;present.delete('congestion');
    }
    if(start||end){
      const key=`${start||'00:00'}|${end||'24:00'}|${(days||[]).join(',')}`;
      let w=windows.get(key);if(!w){w={values:{...base},present:new Set(),start:start||'00:00',end:end||'24:00',days};windows.set(key,w);}
      if(threshold>0){
        const surcharge=values.time+values.parking;
        if(surcharge>0){
          const kinds=['time','parking'].filter(k=>present.has(k)&&values[k]>0);
          const kind=kinds.length===1&&rr.maxDuration==null&&!present.has('flat')?(kinds[0]==='time'?'TIME':'PARKING_TIME'):null;
          duration.push({threshold,rate:surcharge,start:w.start,end:w.end,days,kind});
        }
      }else for(const k of present){w.values[k]+=values[k];w.present.add(k);}
    }else if(threshold>0){
      const surcharge=values.time+values.parking;
      if(surcharge>0){
        const kinds=['time','parking'].filter(k=>present.has(k)&&values[k]>0);
        const kind=kinds.length===1&&rr.maxDuration==null&&!present.has('flat')?(kinds[0]==='time'?'TIME':'PARKING_TIME'):null;
        duration.push({threshold,rate:surcharge,kind});
      }
    }else for(const k of present)base[k]+=values[k];
  }
  if(base.energy===0&&Number.isFinite(Number(t?.currentPricePerKwh)))base.energy=Number(t.currentPricePerKwh);
  const rule=(scope,start,end,r,days=null,after=null)=>({
    scope,start,end,billing:r.energy>0?'kwh':r.time>0?'minute':'kwh',currency,
    pricePerKwh:round(r.energy),chargePerMinute:round(r.time),connectionFee:round(r.flat),idlePerMinute:round(r.parking),
    congestionTimePerMinute:round(r.congestion),congestionStartSoc:80,congestionThresholdSource:'default_soc80',
    ocpiCongestionDurationBands:congestionBands
      .filter(x=>scope==='allDay'?!x.start:x.start===start&&x.end===end)
      .map(x=>[x.min,x.max,round(x.rate)]),
    afterMinutesRate:after?round(after.rate):0,afterMinutesThreshold:after?Math.round(after.threshold):0,
    afterMinutesComponent:after?.kind||null,days,ocpiDurationBands:[]
  });
  const baseCandidates=duration.filter(x=>!x.start).sort((a,b)=>a.threshold-b.threshold);
  const baseAfter=baseCandidates.length===1?baseCandidates[0]:baseCandidates.length?{...baseCandidates[0],kind:null}:null;
  const rules=[rule('allDay','00:00','24:00',base,null,baseAfter)];
  for(const w of windows.values()){
    const r={...base};for(const k of w.present)r[k]=w.values[k];
    const matches=duration.filter(x=>x.start===w.start&&x.end===w.end).sort((a,b)=>a.threshold-b.threshold);
    const after=matches.length===1?matches[0]:matches.length?{...matches[0],kind:null}:null;
    rules.push(rule('timeWindow',w.start,w.end,r,w.days,after));
  }
  return {type:'rules',rules};
}
process.stdout.write(JSON.stringify(JSON.parse(fs.readFileSync(0,'utf8')).map(compileTariff)));
