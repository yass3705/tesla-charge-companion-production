(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root){root.TCCV9Adapters=root.TCCV9Adapters||{};root.TCCV9Adapters.ukOpenFeeds=api;}
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const text=v=>String(v==null?'':v).trim();
  const num=v=>{const n=Number(v);return Number.isFinite(n)?n:null;};
  const uniq=a=>[...new Set((a||[]).map(text).filter(Boolean))];
  function status(v){const s=text(v).toUpperCase();if(s==='AVAILABLE')return'available';if(['OUTOFORDER','INOPERATIVE','REMOVED'].includes(s))return'out_of_service';return'unknown';}
  // OCPI asks for watts; some operators write kilowatts. No connector delivers less than one kilowatt.
  function powerKw(c){const w=num(c?.max_electric_power);if(w!=null&&w>0)return w<1000?w:w/1000;const v=num(c?.max_voltage),a=num(c?.max_amperage);if(v==null||a==null)return null;return text(c?.power_type).toUpperCase()==='AC_3_PHASE'?(v>=380?Math.sqrt(3)*v*a:3*v*a)/1000:v*a/1000;}
  function connectorKind(c){const p=text(c?.power_type).toUpperCase();if(p.startsWith('DC'))return'DC';if(p.startsWith('AC'))return'AC';return text(c?.standard).toUpperCase()||'UNKNOWN';}
  function tariffPricing(t,{applyOcpiVat=false}={}){
    if(!t||!Array.isArray(t.elements)||!t.elements.length)return null;
    const groups=[],unresolved=[];
    const currency=text(t.currency||'GBP').toUpperCase();
    const read=(o,a,b)=>o?.[a]??o?.[b];
    const days={'SUNDAY':0,'MONDAY':1,'TUESDAY':2,'WEDNESDAY':3,'THURSDAY':4,'FRIDAY':5,'SATURDAY':6};
    for(const [index,el] of t.elements.entries()){
      const restrict=el?.restrictions||{},rule={scope:'allDay',start:'00:00',end:'24:00',currency};
      if(Object.keys(restrict).length){
        rule.start=text(read(restrict,'start_time','startTime')||'00:00');
        rule.end=text(read(restrict,'end_time','endTime')||'24:00');
        rule.scope=rule.start==='00:00'&&rule.end==='24:00'?'allDay':'timeWindow';
        const day=read(restrict,'day_of_week','dayOfWeek');
        if(day!=null){
          if(!Array.isArray(day))unresolved.push('invalid_day_of_week');
          else{
            rule.days=day.map(value=>typeof value==='number'?value:days[text(value).toUpperCase()]);
            if(rule.days.some(n=>!Number.isInteger(n)||n<0||n>6))unresolved.push('invalid_day_of_week');
          }
        }
        for(const [src,dest,unit] of [['min_duration','minDurationMinutes',60],['max_duration','maxDurationMinutes',60],['min_power','minPowerKw',1],['max_power','maxPowerKw',1]]){
          const v=num(restrict[src]??restrict[src.replace(/_([a-z])/g,(_,s)=>s.toUpperCase())]);
          if(v!=null)rule[dest]=v/unit;
        }
        if(read(restrict,'start_date','startDate'))rule.validFromDate=text(read(restrict,'start_date','startDate')).slice(0,10);
        if(read(restrict,'end_date','endDate'))rule.validThroughDate=text(read(restrict,'end_date','endDate')).slice(0,10);
        const supported=new Set(['start_time','startTime','end_time','endTime','day_of_week','dayOfWeek','min_duration','minDuration','max_duration','maxDuration','min_power','minPower','max_power','maxPower','start_date','startDate','end_date','endDate']);
        for(const key of Object.keys(restrict))if(!supported.has(key)&&restrict[key]!=null)unresolved.push('unsupported_restriction:'+key);
      }
      const pcs=Array.isArray(el?.price_components)?el.price_components:[];
      let found=0;
      for(const pc of pcs){
        const unitPrice=num(pc?.price),step=num(pc?.step_size??pc?.stepSize),type=text(pc?.type).toUpperCase();
        // Gridserve supplies OCPI PriceComponent.price before VAT.
        const vat=applyOcpiVat&&pc?.vat!=null?num(pc.vat):0;
        if(unitPrice==null||unitPrice<0||vat==null||vat<0){unresolved.push('invalid_price:'+type);continue;}
        const price=unitPrice*(1+vat/100);
        if(type==='ENERGY'){rule.pricePerKwh=(rule.pricePerKwh||0)+price;if(step>0)rule.energyStepWh=step;}
        else if(type==='TIME'){rule.chargePerMinute=(rule.chargePerMinute||0)+price/60;if(step>0)rule.chargingTimeStepSeconds=step;}
        else if(type==='FLAT')rule.connectionFee=(rule.connectionFee||0)+price;
        else if(type==='PARKING_TIME'){rule.idlePerMinute=(rule.idlePerMinute||0)+price/60;if(step>0)rule.parkingTimeStepSeconds=step;}
        else{unresolved.push('unsupported_component:'+type);continue;}
        found++;
      }
      if(!found)unresolved.push('element_without_recognized_component:'+index);
      groups.push({kind:'ocpi-element:'+index,rules:[rule]});
    }
    // Never make a price-bearing offer from a partially understood tariff.
    // An "incompletePricingReason" alongside componentGroups is not a safe
    // runtime quarantine when a caller evaluates the tariff directly.
    if(unresolved.length)return null;
    // Keep the existing single-element OCPI contract for MFG and other consumers.
    // Multiple elements are additive component groups (not competing alternatives).
    if(groups.length===1&&!Object.keys(t.elements[0]?.restrictions||{}).length&&!unresolved.length)
      return{type:'rules',rules:groups[0].rules,timeZone:'Europe/London'};
    return{type:'component_groups',componentGroups:groups,
      ...(unresolved.length?{incompletePricingReason:[...new Set(unresolved)].join(';')}:{}),
      timeZone:'Europe/London'};
  }
  function pcprDirectPricing(t){
    if(t?.tccPriceBasis!=='GBP_including_public_UK_VAT'||t.currency!=='GBP')return null;
    const dims={},keys={ENERGY:'pricePerKwh',TIME:'chargePerMinute',PARKING_TIME:'idlePerMinute',FLAT:'connectionFee'};
    const weekdays={SUNDAY:0,MONDAY:1,TUESDAY:2,WEDNESDAY:3,THURSDAY:4,FRIDAY:5,SATURDAY:6};
    for(const el of t.elements||[]){
      const r=el.restrictions||{};
      if(Object.keys(r).some(k=>!['start_time','end_time','day_of_week','min_duration','max_duration','min_power','max_power','start_date','end_date'].includes(k)))return null;
      for(const pc of el.price_components||[]){
        const kind=text(pc.type).toUpperCase(),key=keys[kind],v=num(pc.price),step=num(pc.step_size);
        if(!key||v==null||v<0||step==null||step<0||(step===0&&kind!=='FLAT'))return null;
        const rule={scope:'timeWindow',start:r.start_time||'00:00',end:r.end_time||'24:00',currency:'GBP'};
        if(r.day_of_week!=null){
          if(!Array.isArray(r.day_of_week))return null;
          rule.daysOfWeek=r.day_of_week.map(x=>typeof x==='number'?(x===7?0:x):weekdays[text(x).toUpperCase()]);
          if(rule.daysOfWeek.some(x=>!Number.isInteger(x)||x<0||x>6))return null;
        }
        for(const [from,to,factor] of [['min_duration','minDurationMinutes',60],['max_duration','maxDurationMinutes',60],['min_power','minPowerKw',1],['max_power','maxPowerKw',1]]){
          if(r[from]!=null)rule[to]=num(r[from])/factor;
        }
        if(r.start_date)rule.validFromDate=text(r.start_date).slice(0,10);
        if(r.end_date)rule.validThroughDate=text(r.end_date).slice(0,10);
        rule[key]=kind==='TIME'||kind==='PARKING_TIME'?v/60:v;
        if(kind==='ENERGY')rule.energyStepWh=step;
        if(kind==='TIME')rule.chargingTimeStepSeconds=step;
        if(kind==='PARKING_TIME')rule.parkingTimeStepSeconds=step;
        (dims[kind] ||= []).push(rule);
      }
    }
    const groups=Object.entries(dims).map(([kind,rules])=>({kind:'OCPI_'+kind,rules}));
    return groups.length?{type:'component_groups',componentGroups:groups,timeZone:'Europe/London',taxIncluded:true,ocpiFirstMatch:true}:null;
  }
  function validatedUbitricityOffer(offer,loc,eid,cid,source){
    if(source?.id!=='ubitricity-pcpr-payg'||!offer||offer.kind!=='direct'||offer.provider!=='Ubitricity'||offer.currency!=='GBP')return null;
    if(!offer.stationIds?.includes(String(loc.id))||!offer.evseIds?.includes(eid)||text(offer.metadata?.connectorId)!==cid)return null;
    const oldVerified=offer.metadata?.scope==='cpo_direct_payg_verified'&&offer.metadata?.paygVerification===true;
    const pcprVerified=offer.metadata?.scope==='cpo_direct_pcpr_verified'&&
      offer.metadata?.pricingSource==='PCPR OCPI first-match'&&source.pricingScope==='cpo_direct_pcpr_verified';
    if((!oldVerified&&!pcprVerified)||!Array.isArray(offer.pricing?.rules)||!offer.pricing.rules.length)return null;
    if(pcprVerified&&offer.metadata?.idleFeeSource){
      const fee=offer.pricing?.postChargeFee;
      if(fee?.eurPerMinute!==0.05||fee?.graceMinutes!==60||
         fee?.exemptLocalWindows?.length!==1||
         fee.exemptLocalWindows[0]?.start!=='20:00'||fee.exemptLocalWindows[0]?.end!=='08:00')return null;
    }
    if(offer.pricing.timeZone!=='Europe/London'||offer.pricing.rules.some(r=>r.currency!=='GBP'||!Number.isFinite(r.pricePerKwh)||r.pricePerKwh<0))return null;
    return offer;
  }
  function validatedConnectedKerbOffer(offer,loc,eid,cid,source){
    if(source?.id!=='connected-kerb-guest'||!offer||loc.publish!==true||loc.country_code!=='GB'||
       offer.provider!=='Connected Kerb'||offer.currency!=='GBP'||offer.directOperatorOnly!==true||
       offer.verifiedScope!=='exact_evse'||offer.metadata?.connectorId!==cid||
       offer.metadata?.pricingScope!=='cpo_direct_standard_guest'||
       !offer.stationIds?.includes(String(loc.id))||!offer.evseIds?.includes(eid)||
       offer.pricing?.type!=='rules'||offer.pricing?.timeZone!=='UTC'||
       !Array.isArray(offer.pricing.rules)||!offer.pricing.rules.length||
       offer.pricing.rules.some(r=>!Number.isFinite(r.pricePerKwh)||r.pricePerKwh<0))return null;
    return {...offer,kind:'direct',connectorIds:[cid]};
  }
  function validatedMidhopeOffer(offer,loc,eid,cid,source){
    const exact={
      'GB*CK0*E19825':'a46c9e98-5d68-4025-989a-ab416d7ab670',
      'GB*CK0*E19865':'d19e0ae8-1424-40d8-ae9a-b13fe6704484', 
      'GB*CK0*E19716':'f02dbb6d-7fcb-4dd0-8f51-1a27111ab5b0',
      'GB*CK0*E19707':'9a1d7557-d59c-4e95-a929-b667d73843f0'
    };
    if(source?.id!=='connected-kerb-midhope-guest-verified'||!offer||
       offer.provider!=='Connected Kerb'||offer.kind!=='direct'||offer.currency!=='GBP'|| 
       loc.id!=='cd20ba89-4241-4b39-b738-514f49093e8d'||loc.publish!==true||
       exact[eid]!==cid||offer.metadata?.connectorId!==cid||
       offer.metadata?.sourceEvidence!=='midhope-guest-2026-10-10'||
       offer.metadata?.pricingScope!=='cpo_direct_guest_exact_connector'||
       !offer.evseIds?.includes(eid)||!offer.connectorIds?.includes(cid)||!offer.stationIds?.includes(String(loc.id))||
       offer.pricing?.type!=='connected_kerb_midhope_guest_verified'||
       offer.pricing?.verifiedSourceVersion!=='2026-10-10-midhope-exact-4'||
       (offer.validThrough!=null&&offer.validThrough!=='2026-10-24'))return null;
    // Migration guard for the original 10 October compressed Data Lab snapshot.
    // This old date reflected a speculative winter/DST expiry, not a CPO
    // contractual end date. Do not carry it into ranking after this review.
    const {validThrough:_seasonOnlyExpiry,...verified}=offer;
    return verified;
  }
  // One operator can split a tariff by hours ("peak", "off-peak") into two tariffs of one connector. Each one alone has
  // no energy price for the rest of the day: read them as one tariff when everything else is equal and the hours add up.
  function joinHourTariffs(offers){
    if(offers.length<2)return offers;
    const minute=value=>{const m=/^(\d{2}):(\d{2})$/u.exec(text(value));return m?+m[1]*60+ +m[2]:null;};
    const rest=new Set(),rules=[];
    for(const offer of offers){
      const groups=offer.pricing?.type==='component_groups'?offer.pricing.componentGroups:null;
      if(!groups||offer.pricing.ocpiFirstMatch||groups.some(group=>group.rules.length!==1))return offers;
      const timed=groups.map(group=>group.rules[0]).filter(rule=>rule.scope==='timeWindow'),always=groups.map(group=>group.rules[0]).filter(rule=>rule.scope!=='timeWindow');
      if(timed.length!==1||!(timed[0].pricePerKwh>0)||always.some(rule=>rule.pricePerKwh!=null))return offers;
      rest.add(JSON.stringify([offer.currency,always]));rules.push(timed[0]);
    }
    const plain=rule=>JSON.stringify([rule.days||null,rule.minDurationMinutes,rule.maxDurationMinutes,rule.minPowerKw,rule.maxPowerKw,rule.validFromDate,rule.validThroughDate]);
    if(rest.size!==1||new Set(rules.map(plain)).size!==1)return offers;
    const covered=new Uint8Array(1440);
    for(const rule of rules){
      const start=minute(rule.start),end=minute(rule.end);if(start==null||end==null||start===end)return offers;
      for(let i=start;i!==end%1440;i=(i+1)%1440)covered[i]++;
    }
    if(covered.some(count=>count!==1))return offers;
    const always=JSON.parse([...rest][0])[1];
    return[{...offers[0],id:offers.map((offer,i)=>i?offer.metadata.tariffId:offer.id).join('+'),
      pricing:{...offers[0].pricing,componentGroups:[...always.map((rule,i)=>({kind:'ocpi-element:'+i,rules:[rule]})),{kind:'ENERGY',rules}]},
      metadata:{...offers[0].metadata,tariffId:offers.map(offer=>offer.metadata.tariffId).join('+')}}];
  }
  function normalizeLocation(loc,source,tariffMap,{sourceId='uk-open-feeds-snapshot'}={}){
    if(!loc||!text(loc.id))return null;
    const lat=num(loc?.coordinates?.latitude),lon=num(loc?.coordinates?.longitude);if(lat==null||lon==null)return null;
    const party=text(loc.party_id||source?.partyIdsExpected?.[0]||'UK');
    const stationKey=party+':'+text(loc.id),offers=[],evses=[];
    for(const rawEvse of loc.evses||[]){
      const eid=text(rawEvse.evse_id||rawEvse.uid||rawEvse.id);if(!eid)continue;
      const connectors=[];
      for(const c of rawEvse.connectors||[]){
        const cid=text(c.id)||eid+':connector';
        const connectorOut={id:cid,kind:connectorKind(c),powerKw:powerKw(c)};
        connectors.push(connectorOut);
        const verified=validatedUbitricityOffer(c.validatedV9Offer,loc,eid,cid,source)||validatedMidhopeOffer(c.validatedV9Offer,loc,eid,cid,source)||validatedConnectedKerbOffer(c.validatedV9Offer,loc,eid,cid,source);
        if(verified)offers.push(verified);
        const published=[];
        const connectorExact=sourceId==='uk-production-open-feeds'||['gridserve-pcpr-direct','blink-uk-pcpr-direct','eco-movement-pcpr-cpo-direct','source-ev-uk-pcpr-direct'].includes(source?.id);
        for(const tid of uniq(c.tariff_ids||[])){
          if(source?.id==='connected-kerb-guest')continue;
          const tariff=tariffMap.get(tid),pricing=['eco-movement-pcpr-cpo-direct','source-ev-uk-pcpr-direct'].includes(source?.id)?pcprDirectPricing(tariff):tariffPricing(tariff,{
            applyOcpiVat:source?.id==='gridserve-pcpr-direct'&&tariff?.tccPriceBasis!=='GBP_including_public_UK_VAT'
          });if(!pricing)continue;
          const nextOffer={id:sourceId+':'+stationKey+':'+eid+':'+cid+':'+tid,provider:text(loc?.operator?.name||source?.name||party),kind:'direct',subscriptionId:null,countries:['GB'],currency:text(tariff.currency||'GBP').toUpperCase(),evseIds:[eid],
            ...(connectorExact?{connectorIds:[cid],stationIds:[text(loc.id)]}:{}),pricing,metadata:{tariffId:tid,partyId:party,sourceName:source?.name||null,connectorId:cid,priceBasis:tariff?.tccPriceBasis||null,pricingScope:source?.pricingScope||null,timeZone:'Europe/London',incompletePricingReason:pricing.incompletePricingReason||null}};
          published.push(nextOffer);
        }
        for(const nextOffer of joinHourTariffs(published)){
          offers.push(nextOffer);
          if(connectorExact){connectorOut.offers=connectorOut.offers||[];connectorOut.offers.push(nextOffer);}
        }
      }
      evses.push({id:eid,aliases:uniq([eid,rawEvse.uid,rawEvse.physical_reference]),connectors,status:status(rawEvse.status)});
    }
    const states=evses.map(e=>e.status);const stationState=states.includes('available')?'available':states.length&&states.every(x=>x==='out_of_service')?'out_of_service':'unknown';
    return{canonicalId:'GB:ocpi:'+party+':'+text(loc.id),aliases:uniq([stationKey,text(loc.id)]),sourceStationId:stationKey,countryCode:'GB',name:text(loc.name)||text(loc?.operator?.name)||('Station '+loc.id),address:[loc.address,loc.city,loc.postal_code].map(text).filter(Boolean).join(', '),latitude:lat,longitude:lon,physicalOperator:{name:text(loc?.operator?.name||source?.name)||'Unknown'},networkBrand:text(loc?.suboperator?.name||loc?.operator?.name||source?.name),evses,access:{parkingType:text(loc.parking_type),parkingRestrictions:uniq((loc.evses||[]).flatMap(e=>Array.isArray(e.parking_restrictions)?e.parking_restrictions:[])),siteAccess:/^(PRIVATE|STAFF_ONLY|EMPLOYEES_ONLY|RESIDENTS_ONLY|FLEET_ONLY)$/i.test(text(loc.access_type||loc.access))?'restricted':null,kind:loc?.opening_times?.twentyfourseven===true?'24_7':'unknown',limited:loc?.opening_times?.twentyfourseven!==true},status:{state:stationState,sourceId,updatedAt:loc.last_updated||null},offers,updatedAt:loc.last_updated||null};
  }
  function normalizePayload(payload,opts={}){
    const out=[];
    for(const source of payload?.sources||[]){
      const tariffMap=new Map((source?.tariffs||[]).filter(x=>x&&x.id!=null).map(x=>[text(x.id),x]));
      for(const loc of source?.locations||[]){const row=normalizeLocation(loc,source,tariffMap,opts);if(row)out.push(row);}
    }
    return out;
  }
  return{normalizePayload,normalizeLocation,tariffPricing,powerKw,connectorKind};
});
