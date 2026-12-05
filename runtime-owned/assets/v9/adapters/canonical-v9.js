(function(root,factory){
  const api=factory(root);
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root)root.TCCV9CanonicalAdapter=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(root){
  'use strict';
  function coordinates(row){
    if(Number.isFinite(row.latitude)&&Number.isFinite(row.longitude))return[row.latitude,row.longitude];
    const raw=row.coordinates?.Google;
    if(typeof raw==='string'){
      const match=raw.match(/^\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*$/);
      if(match){const lat=Number(match[1]),lon=Number(match[2]);if(Math.abs(lat)<=90&&Math.abs(lon)<=180)return[lat,lon];}
    }
    return[null,null];
  }
  function address(row){
    if(typeof row.address==='string')return row.address;
    if(row.address&&typeof row.address==='object')return Object.values(row.address).filter(value=>typeof value==='string'&&value.trim()).join(', ');
    return'';
  }
  function provedIziviaFecampOffer(data,offer,index){
    const sourceId='FR:izivia_fast_fecamp_reviewed',
      proofSha256='ff2ace1eeb4a33f54ea0e0f11c3f46863af70b078c9c9846576cf133cae9c420';
    const connectors={
      FRIZFEFAST9711:'tcc:690083b8cc9e674edad23932282fba4926ea7101b1e20e6b7fba84fa25347111',
      FRIZFEFAST9713:'tcc:76dd7a538955030c5cbf6cc5d7ca31146ce3b194f2766bddcedf6c363bcd14ec'
    };
    if(data.source?.id!==sourceId||data.source?.artifactSha256!==proofSha256||
       offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated'||
       offer.rawOffer?.proofSha256!==proofSha256)return null;
    const evse=index.evses.get(offer.scope?.evseId), station=index.stations.get(evse?.stationId),
      cpo=index.cpos.get(evse?.cpoId), conn=index.connectorsById.get(offer.scope?.connectorId);
    if(!evse||station?.sourceStationId!=='FRIZFPFAST97'||station.country!=='FR'||
       cpo?.sourceOperatorId!=='IZIVIA'||conn?.id!==connectors[evse.officialEvseId]||
       conn?.evseId!==evse.id||conn.kind!=='DC'||conn.powerKw!==150||
       !/\bCCS\b/iu.test(conn.plugType||'')||index.connectorOfferCounts.get(conn.id)!==1)return null;
    return{id:offer.id,provider:'IZIVIA FAST direct',kind:'direct',sourceId,currency:'EUR',countries:['FR'],
      evseIds:[evse.id],connectorIds:[conn.id],pricing:{type:'izivia_fast_fecamp_exact_20261205',proofSha256},
      metadata:{verified:true,identityMode:'exact_canonical_connector',sourceId,artifactSha256:proofSha256,
        source:'Carte officielle IZIVIA, fiche exacte Fécamp',fetchedAt:'2026-12-05T17:36:00Z',timeZone:'Europe/Paris'}};
  }
  function provedLidlSaintLeonardOffer(data,offer,index){
    const sourceId='FR:lidl_direct_saint_leonard_reviewed',
      proofSha256='a6e54794e834f9a560843633af171cc3f7731eb8d24cd397ce73617c59269628';
    if(data.source?.id!==sourceId||data.source?.artifactSha256!==proofSha256||
       offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated'||offer.calculationHold||
       offer.rawOffer?.proofSha256!==proofSha256)return null;
    const evse=index.evses.get(offer.scope?.evseId), station=index.stations.get(evse?.stationId),
      cpo=index.cpos.get(evse?.cpoId), conn=index.connectorsById.get(offer.scope?.connectorId);
    if(!evse||station?.sourceStationId!=='FRLDLPLFR1160EVCP'||station.country!=='FR'||
       cpo?.sourceOperatorId!=='LIDL FRANCE'||conn?.evseId!==evse.id||
       index.connectorOfferCounts.get(conn.id)!==1)return null;
    const ref=evse.officialEvseId,ac=/^FRLDLE0000435[3-6]$/u.test(ref)&&conn.kind==='AC'&&conn.powerKw===22,
      dc=/^FRLDLE0000718[23]$/u.test(ref)&&conn.kind==='DC'&&conn.powerKw===120;
    const price=ac?0.29:dc?0.39:null;
    if(price==null||offer.rawOffer.pricePerKwhEur!==price)return null;
    return{id:offer.id,provider:'Lidl Direct',kind:'direct',sourceId,currency:'EUR',countries:['FR'],
      evseIds:[evse.id],connectorIds:[conn.id],subscriptionId:null,
      pricing:{type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',
        currency:'EUR',pricePerKwh:price,chargePerMinute:0,connectionFee:0,
        idlePerMinute:0,afterMinutesRate:0,afterMinutesThreshold:0}]},
      metadata:{verified:true,identityMode:'exact_canonical_connector',sourceId,artifactSha256:proofSha256,
        source:'https://www.lidl.fr/c/tarifs-bornes/s10027299',sourceEvseId:ref,paymentMethod:'card_or_qr',fetchedAt:'2026-12-05'}};
  }
  // The archived FR IONITY connector rate matches the existing all-day kWh rule.
  function provedDirectOffer(data,offer){
    if(!['FR:ionity_direct','DE:ionity_direct','IT:ionity_direct','GB:ionity_direct','FR:atlante_direct','IT:atlante_direct'].includes(data.source?.id))return null;
    if(offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated')return null;
    const raw=offer.rawOffer;
    if(!raw||typeof raw!=='object'||Array.isArray(raw)||!offer.scope?.connectorId)return null;
    const connector=data.connectors.find(row=>row.id===offer.scope.connectorId&&row.evseId===offer.scope.evseId);
    if(!connector||typeof connector.powerKw!=='number'||!Number.isFinite(connector.powerKw)||connector.powerKw<=0)return null;
    let price=null,provider=null,country=null,operator=null,currency='EUR';
    if(['FR:ionity_direct','DE:ionity_direct','IT:ionity_direct','GB:ionity_direct'].includes(data.source?.id)){
      const field=data.source.id==='GB:ionity_direct'?'pricePerKwhGbp':'pricePerKwhEur';
      if(Object.keys(raw).length!==1||!Object.prototype.hasOwnProperty.call(raw,field))return null;
      const source=connector.rawSourceFields;
      if(!['AC','DC'].includes(source?.kind)||source[field]!==raw[field]||
         !offer.sourceConnectorId||offer.sourceConnectorId!==connector.sourceConnectorId||
         source.uuid!==connector.sourceConnectorId||
         data.cpos?.find(row=>row.id===data.evses?.find(evse=>evse.id===offer.scope.evseId)?.cpoId)
           ?.sourceOperatorId!=='IONITY_CPO')return null;
      price=raw[field];provider='IONITY Direct';country=data.source.id.slice(0,2);operator='ionity';
      if(country==='GB')currency='GBP';
    }else if(['FR:atlante_direct','IT:atlante_direct'].includes(data.source?.id)){
      const source=connector?.rawSourceFields,components=raw.priceComponents;
      const sameConnector=data.offers.filter(row=>row.scope?.connectorId===offer.scope.connectorId);
      const powerType=String(source?.powerType||'').toUpperCase();
      const connectorType=String(source?.connectorType||'').toUpperCase();
      const knownType=['AC','DC'].includes(powerType)||
        (powerType==='AC_3_PHASE'&&connectorType==='TYPE2')||
        (!powerType&&(connectorType.includes('TYPE 2')||connectorType.includes('TYPE2')||
          connectorType.includes('CCS')||connectorType.includes('CHADEMO')));
      if(!source||!knownType||
         sameConnector.length!==1||!Array.isArray(components)||components.length!==1||
         Object.keys(raw).sort().join(',')!=='connectorId,identifiers,priceComponents'||
         raw.identifiers?.evseId!==source.evseId||raw.identifiers?.connectorId!==source.connectorId||
         source.tariffs?.length!==1||source.tariffs[0]?.connectorId!==raw.connectorId||
         source.tariffs[0]?.priceComponents?.length!==1||
         source.tariffs[0].priceComponents[0]?.price?.incl_vat!==components[0]?.price?.incl_vat)return null;
      const component=components[0],validity=component?.validity||{};
      if(component?.priceDimension!=='ENERGY'||component.currency!=='EUR'||
         Object.keys(component).sort().join(',')!==
           'conditions,currency,price,priceDimension,stepSize,surchargeName,validity'||
         Object.keys(validity).sort().join(',')!=='absolute,relative'||
         Object.keys(validity.absolute||{}).sort().join(',')!=='daysOfWeekValidity,validitySchemes'||
         Object.keys(component.price||{}).sort().join(',')!=='excl_vat,incl_vat'||
         !Array.isArray(component.conditions)||component.conditions.length||component.stepSize!=null||
         component.surchargeName!=null||
         (validity.absolute?.daysOfWeekValidity||[]).length||
         (validity.absolute?.validitySchemes||[]).length||
         Object.values(validity.relative||{}).some(value=>Array.isArray(value)?value.length:value!=null))return null;
      price=component.price?.incl_vat;
      if(typeof source.pricePerKwhEur!=='number'||price!==source.pricePerKwhEur)return null;
      provider='Atlante direct';country=data.source.id.slice(0,2);operator='atlante';
    }else return null;
    if(typeof price!=='number'||!Number.isFinite(price)||price<=0)return null;
    return{id:offer.id,provider,kind:'direct',currency,
      countries:[country],operatorIds:[operator],evseIds:[offer.scope.evseId],
      connectorIds:[offer.scope.connectorId],subscriptionId:null,
      pricing:{type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',
        currency,pricePerKwh:price,chargePerMinute:0,connectionFee:0,
        idlePerMinute:0,afterMinutesRate:0,afterMinutesThreshold:0}]},
      metadata:{verified:true,identityMode:'exact_canonical_connector',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256}};
  }
  function provedBumpOffer(data,offer,index){
    if(data.source?.id!=='FR:bump_national_exact'||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const evse=index.evses.get(offer.scope?.evseId),cpo=index.cpos.get(evse?.cpoId);
    const raw=offer.rawOffer,source=raw?.compiledOffer,point=raw?.sourcePoint;
    const connectors=index.connectors.get(evse?.id)||[];
    if(!evse||cpo?.sourceOperatorId!=='BUMP'||
       evse.officialEvseId!==offer.officialEvseId||offer.officialEvseId!==point?.idPdcItinerance||
       point?.rankable!==true||!source||source.id!==offer.sourceOfferId||
       source.verifiedScope!=='exact_evse'||source.currency!=='EUR'||
       !Array.isArray(source.evseIds)||!source.evseIds.includes(evse.officialEvseId)||
       !Array.isArray(source.metadata?.tariffIds)||
       !source.metadata.tariffIds.includes(point.tariffId)||
       !connectors.length||connectors.some(row=>row.evseId!==evse.id)||
       source.pricing?.type!=='rules'||!Array.isArray(source.pricing.rules)||
       source.pricing.rules.length!==1)return null;
    const pricing=source.pricing,rule=pricing.rules[0];
    const allowedPricing=new Set(['type','rules','minimumTotalEur','conditionalSessionFees','postChargeFee']);
    const allowedRule=new Set(['scope','start','end','currency','pricePerKwh',
      'chargingTimePerMinuteEur','sessionFeeEur','afterMinutesComponent',
      'afterMinutesRate','afterMinutesThreshold']);
    if(Object.keys(pricing).some(k=>!allowedPricing.has(k))||
       Object.keys(rule).some(k=>!allowedRule.has(k))||
       rule.scope!=='allDay'||rule.start!=='00:00'||rule.end!=='24:00'||
       rule.currency!=='EUR'||
       ['pricePerKwh','chargingTimePerMinuteEur','sessionFeeEur','afterMinutesRate','afterMinutesThreshold']
         .some(k=>rule[k]!=null&&(!Number.isFinite(rule[k])||rule[k]<0))||
       (rule.afterMinutesRate!=null&&rule.afterMinutesComponent!=='TIME')||
       (pricing.minimumTotalEur!=null&&(!Number.isFinite(pricing.minimumTotalEur)||pricing.minimumTotalEur<0)))return null;
    if(pricing.postChargeFee!=null&&
       (Object.keys(pricing.postChargeFee).sort().join(',')!=='eurPerMinute,graceMinutes'||
        !Number.isFinite(pricing.postChargeFee.eurPerMinute)||pricing.postChargeFee.eurPerMinute<0||
        !Number.isFinite(pricing.postChargeFee.graceMinutes)||pricing.postChargeFee.graceMinutes<0))return null;
    if(pricing.conditionalSessionFees!=null&&
       (!Array.isArray(pricing.conditionalSessionFees)||pricing.conditionalSessionFees.some(fee=>
         Object.keys(fee).sort().join(',')!=='amountEur,conditions'||
         !Number.isFinite(fee.amountEur)||fee.amountEur<0||
         !Array.isArray(fee.conditions)||!fee.conditions.length||fee.conditions.some(condition=>
           Object.keys(condition).sort().join(',')!=='kind,value'||
           !['energy_above_kwh','session_duration_after_minutes'].includes(condition.kind)||
           !Number.isFinite(condition.value)||condition.value<0))))return null;
    return{id:offer.id,provider:'Bump direct',kind:'direct',currency:'EUR',
      countries:['FR'],operatorIds:['BUMP'],evseIds:[evse.id],
      connectorIds:connectors.map(row=>row.id).sort(),subscriptionId:null,pricing,
      metadata:{verified:true,identityMode:'exact_national_irve_evse',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceOfferId:source.id,
        sourceEvseId:evse.officialEvseId,timeZone:'Europe/Paris'}};
  }
  function provedBelgiumOffer(data,offer,index){
    if(data.source?.id!=='BE:nap_static'||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const evse=index.evses.get(offer.scope?.evseId);
    const scopedCount=index.offerCounts.get(offer.scope?.evseId)||0;
    const raw=offer.rawOffer,cpo=index.cpos.get(evse?.cpoId);
    const allowed=['currency','lastUpdated','priceType','rateId','ratePolicy','taxIncluded','taxRate','value'];
    if(!evse||!cpo||scopedCount!==1||evse.unclassifiedPrices?.length||
       !raw||Object.keys(raw).some(name=>!allowed.includes(name))||
       raw.priceType!=='pricePerKWh'||raw.ratePolicy!=='adHoc'||raw.currency!=='EUR'||
       raw.taxIncluded!==false||raw.taxRate!==21||typeof raw.rateId!=='string'||!raw.rateId||
       typeof raw.value!=='number'||!Number.isFinite(raw.value)||raw.value<0||raw.value>3||
       (evse.archiveVariants||[]).some(row=>row.prices?.length!==1||
         JSON.stringify(row.prices[0])!==JSON.stringify(raw)))return null;
    const supported=new Set(['iec62196T2','iec62196T2COMBO','domesticE']);
    const connectors=(index.connectors.get(evse.id)||[]).filter(row=>
      supported.has(row.plugType)&&typeof row.powerKw==='number'&&row.powerKw>0);
    if(!connectors.length)return null;
    const rate=Math.round(raw.value*1.21*1e8)/1e8;
    return{id:offer.id,provider:cpo.name||cpo.sourceOperatorId,kind:'direct',currency:'EUR',
      countries:['BE'],operatorIds:[cpo.sourceOperatorId],evseIds:[evse.id],
      connectorIds:connectors.map(row=>row.id),subscriptionId:null,
      pricing:{type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',
        currency:'EUR',pricePerKwh:rate,chargePerMinute:0,connectionFee:0,
        idlePerMinute:0,afterMinutesRate:0,afterMinutesThreshold:0}]},
      metadata:{verified:true,identityMode:'exact_canonical_evse_supported_connectors',
        sourceId:data.source.id,artifactSha256:data.source.artifactSha256,rateId:raw.rateId,
        vatRate:21,timeZone:'Europe/Brussels'}};
  }
  function provedNetherlandsOffer(data,offer,index){
    if(!['NL:dotnl_static','NL:totalenergies_direct_exact'].includes(data.source?.id)||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||!offer.scope?.connectorId||
       index.connectorOfferCounts.get(offer.scope.connectorId)!==1)return null;
    const connector=index.connectorsById.get(offer.scope.connectorId),evse=index.evses.get(offer.scope.evseId);
    const raw=data.tariffCatalog?.[offer.sourceTariffKey];
    if(data.source.id==='NL:totalenergies_direct_exact'){
      const match=offer.sourceMatch,metadata=raw?.sourceMetadata;
      const keysAre=(object,expected)=>object!=null&&Object.keys(object).sort().join(',')===expected;
      if(!keysAre(raw,'countryCode,currency,elements,partyId,source,sourceKind,sourceMetadata,tariffId,tariffKey,type')||
         !keysAre(metadata,'cpoOnly,emspExcluded,fixedPriceOnly,priceTtc,product,provider,roamingExcluded')||
         !keysAre(raw.elements?.[0],'priceComponents,restrictions')||
         !keysAre(raw.elements[0].restrictions,'')||
         !keysAre(raw.elements[0].priceComponents?.[0],'priceExVat,priceInclVat,stepSize,type,vatPct'))return null;
      if(index.cpos.get(evse?.cpoId)?.sourceOperatorId!=='GFX'||
         !match||match.match!=='exact_evse_and_connector'||match.evseId!==evse?.officialEvseId||
         match.connectorId!==connector?.officialConnectorId||match.tariffKey!==raw?.tariffKey||
         !match.sourceProductKey||!match.sourceLocationId||raw?.sourceKind!=='official_cpo_payg_portal'||
         raw.partyId!=='GFX'||raw.countryCode!=='NL'||raw.type!=='AD_HOC_PAYMENT'||
         !['fixedPriceOnly','priceTtc','emspExcluded','roamingExcluded','cpoOnly'].every(k=>metadata?.[k]===true)||
         raw.elements?.length!==1||raw.elements[0].priceComponents?.length!==1||
         raw.elements[0].priceComponents[0].type!=='ENERGY'||
         raw.elements[0].priceComponents[0].priceInclVat!==match.grossEurPerKwh)return null;
    }
    if(!connector||connector.evseId!==evse?.id||!(connector.powerKw>0)||
       !['AC','DC'].includes(connector.kind)||!raw||
       Object.keys(offer.rawOffer||{}).join(',')!=='tariffKey'||
       offer.rawOffer.tariffKey!==offer.sourceTariffKey||raw.tariffKey!==offer.sourceTariffKey||
       ![null,'REGULAR','AD_HOC_PAYMENT'].includes(raw.type)||raw.currency!=='EUR'||
       raw.startDateTime!=null||raw.endDateTime!=null||raw.minPrice!=null||raw.maxPrice!=null||
       !Array.isArray(raw.elements)||raw.elements.length!==1)return null;
    const element=raw.elements[0],restriction=element?.restrictions;
    const active=restriction?Object.entries(restriction).filter(([,value])=>
      Array.isArray(value)?value.length:value!=null&&value!==''):[];
    const days={SUNDAY:0,MONDAY:1,TUESDAY:2,WEDNESDAY:3,THURSDAY:4,FRIDAY:5,SATURDAY:6};
    if(active.some(([name])=>!['start_date','end_date','start_time','end_time','day_of_week',
      'min_duration','max_duration','min_power','max_power'].includes(name)))return null;
    const date=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)&&
      !Number.isNaN(Date.parse(value+'T00:00:00Z'))&&
      new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
    const clock=(value,end)=>typeof value==='string'&&/^\d{2}:\d{2}$/.test(value)&&
      (value==='24:00'?end:Number(value.slice(0,2))<24&&Number(value.slice(3))<60);
    const activeMap=Object.fromEntries(active);
    if((activeMap.start_date!=null&&!date(activeMap.start_date))||
       (activeMap.end_date!=null&&!date(activeMap.end_date))||
       (activeMap.start_date!=null&&activeMap.end_date!=null&&activeMap.start_date>activeMap.end_date)||
       (activeMap.start_time!=null&&!clock(activeMap.start_time,false))||
       (activeMap.end_time!=null&&!clock(activeMap.end_time,true))||
       ['min_duration','max_duration','min_power','max_power'].some(name=>
         activeMap[name]!=null&&(!Number.isFinite(activeMap[name])||activeMap[name]<0))||
       (activeMap.min_duration!=null&&activeMap.max_duration!=null&&
         activeMap.min_duration>activeMap.max_duration)||
       (activeMap.min_power!=null&&activeMap.max_power!=null&&
         activeMap.min_power>activeMap.max_power)||
       (activeMap.day_of_week&&(!Array.isArray(activeMap.day_of_week)||
         !activeMap.day_of_week.length||activeMap.day_of_week.some(day=>
           !Number.isInteger(typeof day==='number'?day:days[String(day).toUpperCase()])||
           (typeof day==='number'&&(day<0||day>7))))))return null;
    const components=element?.priceComponents;
    if(!Array.isArray(components)||!components.length)return null;
    let energy=null,step=null,time=null,timeStep=null,flat=null,parking=null,parkingStep=null;
    for(const component of components){
      const type=component?.type,amount=component?.priceInclVat,billingStep=component?.stepSize;
      if(!['ENERGY','TIME','FLAT','PARKING_TIME'].includes(type)||
         typeof amount!=='number'||!Number.isFinite(amount)||amount<0||
         (billingStep!=null&&(!Number.isInteger(billingStep)||billingStep<0)))return null;
      if(type==='ENERGY'){
        if(energy!=null||!(billingStep>=1))return null;
        energy=amount;step=billingStep;
      }else if(type==='TIME'){
        if(time!=null||(amount>0&&!(billingStep>=1)))return null;
        time=amount;timeStep=billingStep;
      }else if(type==='FLAT'){
        if(flat!=null)return null;
        flat=amount;
      }else if(type==='PARKING_TIME'){
        if(parking!=null||(amount>0&&!(billingStep>=1)))return null;
        parking=amount;parkingStep=billingStep;
      }
    }
    if(energy==null)return null;
    const cpo=index.cpos.get(evse.cpoId);
    if(!cpo)return null;
    const rule={scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',currency:'EUR',
      pricePerKwh:energy,chargePerMinute:0,connectionFee:0,idlePerMinute:0,
      afterMinutesRate:0,afterMinutesThreshold:0,energyStepWh:step};
    if(time>0){rule.chargePerMinute=time/60;rule.chargingTimeStepSeconds=timeStep;}
    if(flat>0)rule.connectionFee=flat;
    if(parking>0){rule.idlePerMinute=parking/60;rule.parkingTimeStepSeconds=parkingStep;}
    if(activeMap.start_date)rule.validFromDate=activeMap.start_date;
    if(activeMap.end_date)rule.validThroughDate=activeMap.end_date;
    if(activeMap.start_time||activeMap.end_time){
      rule.start=activeMap.start_time||'00:00';rule.end=activeMap.end_time||'24:00';
      rule.scope=rule.start==='00:00'&&rule.end==='24:00'?'allDay':'timeWindow';
    }
    if(activeMap.day_of_week)rule.daysOfWeek=activeMap.day_of_week.map(day=>
      typeof day==='number'?(day===7?0:day):days[String(day).toUpperCase()]);
    for(const [source,target,divisor] of [['min_duration','minDurationMinutes',60],
      ['max_duration','maxDurationMinutes',60],['min_power','minPowerKw',1],
      ['max_power','maxPowerKw',1]]){
      if(activeMap[source]!=null)rule[target]=activeMap[source]/divisor;
    }
    return{id:offer.id,provider:cpo.name||cpo.sourceOperatorId,kind:'direct',currency:'EUR',
      countries:['NL'],operatorIds:[cpo.sourceOperatorId],evseIds:[evse.id],
      connectorIds:[connector.id],subscriptionId:null,pricing:{type:'rules',rules:[rule]},
      metadata:{verified:true,identityMode:'exact_canonical_connector_ocpi',
        sourceId:data.source.id,artifactSha256:data.source.artifactSha256,
        sourceTariffKey:offer.sourceTariffKey,timeZone:'Europe/Amsterdam'}};
  }
  function provedAllegoOffer(data,offer,index){
    if(data.source?.id!=='FR:allego_direct'||offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const e=index.evses.get(offer.scope?.evseId),r=offer.rawOffer,fee=r?.feePolicy;
    if(!e?.officialEvseId||r?.sourceEvseId!==e.officialEvseId||r.rankableDirectInArchive!==true||
       Object.keys(r).sort().join(',')!=='conditionalOffers,directEurPerKwh,feePolicy,rankableDirectInArchive,sourceEvseId'||
       !Array.isArray(r.conditionalOffers)||r.conditionalOffers.length||
       !Number.isFinite(r.directEurPerKwh)||r.directEurPerKwh<0||
       !fee||Object.keys(fee).sort().join(',')!=='notBeforeSessionMinute,onlyAfterChargingStops,ratePerMinuteEur,source,type'||
       fee.type!=='idle_after_charging'||fee.onlyAfterChargingStops!==true||fee.notBeforeSessionMinute!==45||
       fee.source!=='https://www.allego.eu/fr/overstay-fee/'||!Number.isFinite(fee.ratePerMinuteEur)||fee.ratePerMinuteEur<0)return null;
    const evidence=e.rawSourceFields;
    if(evidence?.evseId!==e.officialEvseId||evidence.kind!=='DC'||!Number.isFinite(evidence.powerKw)||evidence.powerKw<=22.5||
       evidence.isOwnNetwork!==true||evidence.rankableDirect!==true||evidence.feeModelExact!==true||evidence.blockingReason!=null||
       evidence.directEurPerKwh!==r.directEurPerKwh||JSON.stringify(evidence.feePolicy)!==JSON.stringify(fee))return null;
    return{id:offer.id,provider:'Allego Direct',kind:'direct',currency:'EUR',countries:['FR'],evseIds:[e.id],connectorKinds:['DC'],
      pricing:{type:'rules',rules:[{scope:'allDay',currency:'EUR',pricePerKwh:r.directEurPerKwh,
        afterMinutesComponent:'PARKING_TIME',afterMinutesThreshold:fee.notBeforeSessionMinute,afterMinutesRate:fee.ratePerMinuteEur}]},
      metadata:{verified:true,identityMode:'archived_allego_exact_evse_idle_policy',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceEvseId:e.officialEvseId,timeZone:'Europe/Paris'}};
  }
  // Frozen parity pairs from the archived official Belib profiles and historical
  // france-belib-offers.json. Compare ALL input fields: the minute-normalised
  // profiles alone cannot recover started 15-minute blocks or future fees.
  const BELIB_PROFILES={"belib-nonresident-boost":{"raw":{"annualFeeEur":7.0,"channel":"Belib direct","customerPlan":"nonresident","customerPlanLabelFr":"Abonne non-resident","parkingFeesIncluded":false,"profileId":"belib-nonresident-boost","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.133333333,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"24:00","energyEurPerKwh":0.0,"idleTimeEurPerMinute":0.133333333,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"boost","subscriptionId":"belib-nonresident","taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","connectedTimeBlockMinutes":15,"connectedTimeBlockEur":2.0,"connectedTimeBlockRounding":"started_block"}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-nonresident-boostPlus":{"raw":{"annualFeeEur":7.0,"channel":"Belib direct","customerPlan":"nonresident","customerPlanLabelFr":"Abonne non-resident","parkingFeesIncluded":false,"profileId":"belib-nonresident-boostPlus","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.38,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"24:00","energyEurPerKwh":0.0,"idleTimeEurPerMinute":0.38,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"boostPlus","subscriptionId":"belib-nonresident","taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","connectedTimePerMinuteEur":0.38}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-nonresident-flex":{"raw":{"annualFeeEur":7.0,"channel":"Belib direct","customerPlan":"nonresident","customerPlanLabelFr":"Abonne non-resident","parkingFeesIncluded":false,"profileId":"belib-nonresident-flex","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.0,"connectedTimeEurPerMinute":0.024666667,"currency":"EUR","end":"24:00","energyEurPerKwh":0.33,"idleTimeEurPerMinute":0.0,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"flex","subscriptionId":"belib-nonresident","taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","pricePerKwh":0.33,"connectedTimeBlockMinutes":15,"connectedTimeBlockEur":0.37,"connectedTimeBlockRounding":"started_block"}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-resident-boost":{"raw":{"annualFeeEur":7.0,"channel":"Belib direct","customerPlan":"resident","customerPlanLabelFr":"Abonne resident Paris","parkingFeesIncluded":false,"profileId":"belib-resident-boost","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.133333333,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"24:00","energyEurPerKwh":0.0,"idleTimeEurPerMinute":0.133333333,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"boost","subscriptionId":"belib-resident","taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"timeWindow","start":"08:00","end":"20:00","currency":"EUR","connectedTimeBlockMinutes":15,"connectedTimeBlockEur":2.0,"connectedTimeBlockRounding":"started_block"},{"scope":"timeWindow","start":"20:00","end":"23:00","currency":"EUR","connectedTimeBlockMinutes":15,"connectedTimeBlockEur":2.0,"connectedTimeBlockRounding":"started_block"},{"scope":"timeWindow","start":"23:00","end":"08:00","currency":"EUR","connectedTimeBlockMinutes":15,"connectedTimeBlockEur":2.0,"connectedTimeBlockRounding":"started_block"}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-resident-boostPlus":{"raw":{"annualFeeEur":7.0,"channel":"Belib direct","customerPlan":"resident","customerPlanLabelFr":"Abonne resident Paris","parkingFeesIncluded":false,"profileId":"belib-resident-boostPlus","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.38,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"24:00","energyEurPerKwh":0.0,"idleTimeEurPerMinute":0.38,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"boostPlus","subscriptionId":"belib-resident","taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"timeWindow","start":"08:00","end":"20:00","currency":"EUR","connectedTimePerMinuteEur":0.38},{"scope":"timeWindow","start":"20:00","end":"23:00","currency":"EUR","connectedTimePerMinuteEur":0.38},{"scope":"timeWindow","start":"23:00","end":"08:00","currency":"EUR","connectedTimePerMinuteEur":0.38}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-resident-flex":{"raw":{"annualFeeEur":7.0,"channel":"Belib direct","customerPlan":"resident","customerPlanLabelFr":"Abonne resident Paris","parkingFeesIncluded":false,"profileId":"belib-resident-flex","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.0,"connectedTimeEurPerMinute":0.024666667,"currency":"EUR","end":"20:00","energyEurPerKwh":0.33,"idleTimeEurPerMinute":0.0,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"timeWindow","start":"08:00"},{"chargeTimeEurPerMinute":0.0,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"23:00","energyEurPerKwh":0.33,"idleTimeEurPerMinute":0.0,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"timeWindow","start":"20:00"},{"chargeTimeEurPerMinute":0.0,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"08:00","energyEurPerKwh":0.25,"idleTimeEurPerMinute":0.0,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"timeWindow","start":"23:00"}],"serviceClass":"flex","subscriptionId":"belib-resident","taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"timeWindow","start":"08:00","end":"20:00","currency":"EUR","pricePerKwh":0.33,"connectedTimeBlockMinutes":15,"connectedTimeBlockEur":0.37,"connectedTimeBlockRounding":"started_block"},{"scope":"timeWindow","start":"20:00","end":"23:00","currency":"EUR","pricePerKwh":0.33,"connectedTimeComponentEur":0.0},{"scope":"timeWindow","start":"23:00","end":"08:00","currency":"EUR","pricePerKwh":0.25,"connectedTimeComponentEur":0.0}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-visitor-boost":{"raw":{"annualFeeEur":0.0,"channel":"Belib direct","customerPlan":"visitor","customerPlanLabelFr":"Visiteur","parkingFeesIncluded":false,"profileId":"belib-visitor-boost","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.153333333,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"24:00","energyEurPerKwh":0.0,"idleTimeEurPerMinute":0.153333333,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"boost","subscriptionId":null,"taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","connectedTimeBlockMinutes":15,"connectedTimeBlockEur":2.3,"connectedTimeBlockRounding":"started_block"}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-visitor-boostPlus":{"raw":{"annualFeeEur":0.0,"channel":"Belib direct","customerPlan":"visitor","customerPlanLabelFr":"Visiteur","parkingFeesIncluded":false,"profileId":"belib-visitor-boostPlus","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.42,"connectedTimeEurPerMinute":0.0,"currency":"EUR","end":"24:00","energyEurPerKwh":0.0,"idleTimeEurPerMinute":0.42,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"boostPlus","subscriptionId":null,"taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","connectedTimePerMinuteEur":0.42}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}},"belib-visitor-flex":{"raw":{"annualFeeEur":0.0,"channel":"Belib direct","customerPlan":"visitor","customerPlanLabelFr":"Visiteur","parkingFeesIncluded":false,"profileId":"belib-visitor-flex","reservationFeesIncluded":false,"rules":[{"chargeTimeEurPerMinute":0.0,"connectedTimeEurPerMinute":0.038,"currency":"EUR","end":"24:00","energyEurPerKwh":0.33,"idleTimeEurPerMinute":0.0,"longConnectionEurPerMinute":0.166666667,"longConnectionThresholdMinutes":840,"scope":"allDay","start":"00:00"}],"serviceClass":"flex","subscriptionId":null,"taxIncluded":true},"pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","currency":"EUR","pricePerKwh":0.33,"connectedTimeBlockMinutes":15,"connectedTimeBlockEur":0.57,"connectedTimeBlockRounding":"started_block"}],"longConnectionFee":{"thresholdMinutes":840,"eurPerHourAfterThreshold":10.0,"basis":"connection_time"}}}};
  function provedBelibOffer(data,offer,index){
    if(data.source?.id!=='FR:belib_stations'||offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated')return null;
    const raw=offer.rawOffer,reference=BELIB_PROFILES[offer.sourceProfileId];
    const stable=v=>Array.isArray(v)?v.map(stable):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,stable(v[k])])):v;
    if(!reference||JSON.stringify(stable(raw))!==JSON.stringify(stable(reference.raw)))return null;
    const e=index.evses.get(offer.scope?.evseId),c=(index.connectors.get(e?.id)||[]).find(c=>c.id===offer.scope?.connectorId);
    if(!e?.officialEvseId||!c||c.rawSourceFields?.serviceClass!==raw.serviceClass||!['AC','DC'].includes(c.rawSourceFields?.kind))return null;
    // Historical scope_belib_offers: exact official EVSE and the configuration's
    // current kind; never station/name/location or invented connector identity.
    return{id:offer.id,provider:'Belib direct',kind:'direct',currency:'EUR',countries:['FR'],
      evseIds:[e.id],connectorKinds:[c.rawSourceFields.kind],subscriptionId:raw.subscriptionId,
      pricing:JSON.parse(JSON.stringify(reference.pricing)),metadata:{verified:true,
        identityMode:'archived_belib_exact_evse_service_class',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceProfileId:offer.sourceProfileId,
        historicalPricingSha256:'92d4904ecd8b9517dd4c2e388dfea422accb4c4000992cce4291af4703cf1a7e',timeZone:'Europe/Paris'}};
  }
  // Historical build_switzerland_v9.simple_evse_offer, retaining native CHF.
  // Only complete exact-ID forms are admitted; coordinate-only overlays and
  // monetary fields omitted by the old compiler remain outside calculation.
  function provedSwissOffer(data,offer,index){
    const exactEcarup=data.source?.id==='CH:ecarup_owner';
    if((!exactEcarup&&data.source?.id!=='CH:swiss_integration')||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||(exactEcarup?(offer.calculationHold||!offer.scope?.connectorId):offer.scope?.connectorId!=null))return null;
    const e=index.evses.get(offer.scope?.evseId),raw=offer.rawOffer;
    if(!e?.officialEvseId||offer.sourceEvseId!==e.officialEvseId||raw?.evseId!==e.officialEvseId)return null;
    const connectors=index.connectors.get(e.id)||[];
    if(exactEcarup){
      const station=index.stations.get(e.stationId),[plug]=connectors;
      if(!station||station.country!=='CH'||station.publicAccessDecision==='exclude_non_public'||e.rawSourceFields?.ambiguousNationalEvseId||
         index.cpos.get(e.cpoId)?.sourceOperatorId!=='CH*ECU'||e.accessibility!=='Free publicly accessible'||
         offer.sourceFile!=='data/switzerland/ecarup-owner-direct-tariffs.json'||connectors.length!==1||plug.id!==offer.scope.connectorId||
         raw.nationalRecord?.ChargingStationId!==station.sourceStationId||JSON.stringify(raw.nationalRecord.Plugs)!==JSON.stringify([plug.plugType])||
         !raw.ecarup?.connectorId)return null;
    }
    const finite=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
    const exactKeys=(v,keys)=>v&&Object.keys(v).sort().join(',')===keys.slice().sort().join(',');
    let rate,power,provider;
    if(offer.sourceFile==='data/switzerland/migrol-official-direct-tariffs.json'){
      if(!exactKeys(raw,['chargingStationId','currency','evseId','maxPowerKw','pricePerKwh','pricePerMinute','source','startFee'])||
         raw.currency!=='CHF'||raw.source!=='Migrol official M-Charge national public tariff schedule'||
         !e.officialEvseId.startsWith('CH*MIG*E*')||raw.startFee!==0||raw.pricePerMinute!==0)return null;
      rate=raw.pricePerKwh;power=raw.maxPowerKw;provider='Migrol Direct';
    }else if(offer.sourceFile==='data/switzerland/ecarup-owner-direct-tariffs.json'){
      const ec=raw.ecarup,price=ec?.price;
      if(!exactKeys(raw,['classification','ecarup','evseId','nationalRecord'])||
         raw.classification!=='priced_public_direct'||ec?.accessType!==0||
         Object.keys(ec).some(k=>!['accessType','address','connectorId','connectorName','hubjectId','latitude','longitude','maxPowerW','operatorName','price','state','stationId','stationName'].includes(k))||
         ec.hubjectId!==e.officialEvseId||raw.nationalRecord?.EvseID!==e.officialEvseId||
         !exactKeys(price,['Currency','EnergyPrice','ParkingPrice','PenaltyGracePeriodMinutes','PenaltyMaxFee','PenaltyPricePerMinute','SpecialUserEnergyPrice','SpecialUserParkingPrice'])||
         String(price.Currency).toUpperCase()!=='CHF'||price.ParkingPrice!==0||
         ['PenaltyGracePeriodMinutes','PenaltyMaxFee','PenaltyPricePerMinute','SpecialUserEnergyPrice','SpecialUserParkingPrice'].some(k=>price[k]!=null&&price[k]!==0))return null;
      rate=price.EnergyPrice;power=ec.maxPowerW/1000;provider='eCarUp Direct';
    }else return null;
    if(!finite(rate)||!finite(power)||power<=0||!connectors.length||connectors.some(c=>c.powerKw!==power))return null;
    return{id:offer.id,provider,kind:'direct',currency:'CHF',countries:['CH'],evseIds:[e.id],connectorIds:connectors.map(c=>c.id),
      pricing:{type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',currency:'CHF',billing:'kwh',pricePerKwh:rate}]},
      metadata:{verified:true,identityMode:'archived_exact_swiss_evse_complete_energy',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceFile:offer.sourceFile,sourceEvseId:offer.sourceEvseId,timeZone:'Europe/Zurich'}};
  }
  function provedReviewedSwissOffer(data,offer,index){
    const source=data.source?.id,owner={'CH:ewd_official':'CH*EWD','CH:fastned_official':'CH*FASTNED'}[source];
    if(!owner||offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const raw=offer.rawOffer,evse=index.evses.get(offer.scope.evseId),station=index.stations.get(evse?.stationId);
    const alias=value=>/^[A-Za-z0-9*]+$/.test(value||'')?value.replace(/\*/g,'').toUpperCase():null;
    if(!evse?.officialEvseId||!alias(raw?.evseId)||offer.sourceEvseId!==raw.evseId||
       alias(raw.evseId)!==alias(evse.officialEvseId)||station?.sourceStationId!==raw.chargingStationId||
       index.cpos.get(evse.cpoId)?.sourceOperatorId!==owner||raw.currency!=='CHF')return null;
    const plugs=index.connectors.get(evse.id)||[];
    if(!plugs.length||plugs.some(p=>!(p.powerKw>0)))return null;
    const ewd=owner==='CH*EWD';
    const rate=ewd?raw.pricePerKwh:raw.standardPricePerKwh;
    if(ewd){
      if(raw.startFee!==1||rate!==0.58||raw.source!=='EWD official FAQ public charging tariff'||
         Object.keys(raw).sort().join(',')!=='chargingStationId,currency,evseId,pricePerKwh,source,startFee')return null;
    }else if(rate!==0.75||raw.goldPricePerKwh!==0.53||raw.source!=='https://www.fastnedcharging.com/en/charging/tariffs'||
      Object.keys(raw).sort().join(',')!=='address,appDiscount,chargingStationId,currency,evseId,geo,goldPricePerKwh,source,standardPricePerKwh')return null;
    return{id:offer.id,provider:ewd?'EWD Direct':'Fastned Standard',kind:'direct',currency:'CHF',countries:['CH'],
      evseIds:[evse.id],connectorIds:plugs.map(p=>p.id),
      pricing:{type:'rules',rules:[{scope:'allDay',start:'00:00',end:'24:00',currency:'CHF',
        pricePerKwh:rate,...(ewd?{connectionFee:raw.startFee}:{})}]},
      metadata:{verified:true,sourceId:source,source:raw.source,artifactSha256:data.source.artifactSha256,
        sourceEvseId:raw.evseId,timeZone:'Europe/Zurich',generatedAt:data.source.generatedAt}};
  }
  function provedBorneBleueOffer(data,offer,index){
    if(data.source?.id!=='FR:labornebleue_direct'||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.calculationHold||offer.scope?.connectorId!=null||
       data.source.pricingBasisSha256!=='44c6ca3f981bf2ac71ab3a452a5cbf19df28348af56b695332e3ee01c76c9242')return null;
    const raw=offer.rawOffer,evse=index.evses.get(offer.scope.evseId),pricing=raw?.pricing;
    const station=index.stations.get(evse?.stationId);
    if(!/^FRSIPE[A-Z0-9]+$/.test(raw?.officialEvseId||'')||evse?.officialEvseId!==raw.officialEvseId||
       station?.sourceStationId!==raw.sourceStationId||raw.kind!=='AC'||
       !Number.isFinite(raw.powerKw)||raw.powerKw<=0||pricing?.currency!=='EUR'||
       ![null,'labornebleue-annual'].includes(raw.subscriptionId))return null;
    const plugs=index.connectors.get(evse.id)||[];
    const connectorIds=plugs.filter(c=>c.kind==='AC'&&Number.isFinite(c.powerKw)&&
      Math.round(c.powerKw*10)===Math.round(raw.powerKw*10)).map(c=>c.id).sort();
    if(!connectorIds.length||JSON.stringify(connectorIds)!==JSON.stringify(raw.nationalConnectorIds))return null;
    const subscriber=raw.subscriptionId!==null,low=raw.powerKw>=3.7&&raw.powerKw<=7.4,normal=raw.powerKw<=22.1;
    const common={scope:'allDay',start:'00:00',end:'24:00',currency:'EUR'};
    const keys=(row,...names)=>row&&Object.keys(row).sort().join(',')===names.sort().join(',');
    let rules;
    if(low||(subscriber&&normal)){
      if(!keys(pricing,'model','currency','windows')||pricing.model!=='time_windows'||pricing.windows?.length!==2)return null;
      const [day,night]=pricing.windows;
      const dayRate=(subscriber?(low?3.5:5.5):4.5)/60;
      const nightRate=(subscriber?(low?2.5:5.5):3.5)/60;
      if(!keys(day,'start','end','ratePerMinute')||day.start!=='08:00'||day.end!=='20:00'||day.ratePerMinute!==dayRate||
         !keys(night,'start','end','ratePerMinute',...(subscriber?['capEur']:[]))||night.start!=='20:00'||
         night.end!=='08:00'||night.ratePerMinute!==nightRate||(subscriber&&night.capEur!==12))return null;
      rules=subscriber?[{...common,afterMinutesRate:nightRate,afterMinutesThreshold:0,afterMinutesComponent:'CONNECTED_TIME',
        afterMinutesCap:night.capEur,afterMinutesCapMode:'night_window_local_single_night',
        afterMinutesCapStart:night.start,afterMinutesCapEnd:night.end,afterMinutesCapDayRate:dayRate}]:
        [day,night].map(w=>({...common,scope:'timeWindow',start:w.start,end:w.end,connectedTimePerMinuteEur:w.ratePerMinute}));
    }else{
      const rate=(subscriber?11:normal?6.5:12)/60;
      if(!keys(pricing,'model','currency','ratePerMinute')||pricing.model!=='per_minute'||pricing.ratePerMinute!==rate)return null;
      rules=[{...common,connectedTimePerMinuteEur:rate}];
    }
    return{id:offer.id,provider:'La Borne Bleue',kind:subscriber?'subscription':'direct',
      subscriptionId:raw.subscriptionId,currency:'EUR',countries:['FR'],evseIds:[evse.id],connectorIds,
      pricing:{type:'rules',rules},metadata:{verified:true,sourceId:data.source.id,artifactSha256:data.source.artifactSha256,
        sourceEvseId:raw.officialEvseId,timeZone:'Europe/Paris',generatedAt:data.source.generatedAt,
        ...(subscriber?{annualFeeEur:10,subscriptionName:'La Borne Bleue · Abonnement annuel'}:{})}};
  }
  function provedElectric55Offer(data,offer,index){
    if(data.source?.id!=='FR:electric55_chain'||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const raw=offer.rawOffer,evse=index.evses.get(offer.scope.evseId),profile=raw?.profile;
    if(!/^FR55C[A-Z0-9]+$/.test(raw?.sourceEvseId||'')||evse?.officialEvseId!==raw.sourceEvseId||
       !/^FR\*55C\*[A-Z0-9*]+$/i.test(raw.sourceLocalEvseId||'')||
       raw.sourceLocalEvseId.replace(/\*/g,'').toUpperCase()!==evse.officialEvseId||
       profile?.currency!=='EUR'||profile.taxIncluded!==true||profile.adHocDirectVerified!==true||
       profile.tariffChannel!=='cpo_direct_sole_e55c_source'||profile.globalScopeEvidence!==true||
       profile.classificationBasis!=='national_sole_E55C_ROAMING_EMPS'||
       profile.sourceMethods?.length!==1||profile.sourceMethods[0]!=='ROAMING_EMPS'||!Array.isArray(profile.rules))return null;
    const types={EF:'EF',TYPE_2:'Type 2',CCS:'CCS'};
    if(!['AC','DC'].includes(raw.kind)||!Array.isArray(raw.standards)||!raw.standards.length||
       raw.standards.some(s=>!Object.hasOwn(types,s)))return null;
    const connectors=index.connectors.get(evse.id)||[],standards=new Set();
    for(const connector of connectors){
      const standard=/^IRVE · (Type 2|CCS|EF)(?:\s|$)/.exec(connector.plugType||'')?.[1];
      if(!standard||standards.has(standard)||connector.kind!==raw.kind||!(connector.powerKw>0)||
         !raw.standards.some(s=>types[s]===standard))return null;
      standards.add(standard);
    }
    const connectorIds=connectors.map(c=>c.id).sort();
    if(!connectorIds.length||JSON.stringify(connectorIds)!==JSON.stringify(raw.nationalConnectorIds))return null;
    const finite=n=>Number.isFinite(n)&&n>=0;
    const costFields={flat:'flatEur',energy:'energyEurPerKwh',
      charging_time:'chargingTimeEurPerMinute',parking_time:'parkingTimeEurPerMinute'};
    const ruleFields=new Set(['scope','start','end','currency','taxIncluded','billingDimensions',
      'vatPercentByDimension','sourceDefinitionId','isDiscount']);
    const dimensions=(rule,...dims)=>rule&&JSON.stringify(rule.billingDimensions)===JSON.stringify(dims)&&
      Object.keys(rule).every(key=>ruleFields.has(key)||dims.some(d=>costFields[d]===key)||
        (key==='roundingByDimension'&&dims[0]!=='flat'))&&
      rule.currency==='EUR'&&rule.taxIncluded===true&&rule.isDiscount===false&&
      Object.keys(rule.vatPercentByDimension||{}).length===dims.length&&dims.every(d=>rule.vatPercentByDimension[d]===20);
    const fullDay=rule=>rule?.scope==='allDay'&&rule.start==='00:00'&&rule.end==='24:00';
    const [fee,...usage]=profile.rules;
    if(!fee||!fullDay(fee)||!dimensions(fee,'flat')||!finite(fee.flatEur))return null;
    const rateRounding=(rule,...dims)=>Object.keys(rule.roundingByDimension||{}).length===dims.length&&
      dims.every(d=>rule.roundingByDimension[d]==='nearest_thousandth');
    const common={currency:'EUR',connectionFee:fee.flatEur};
    let rules;
    if(usage.length===1&&fullDay(usage[0])&&dimensions(usage[0],'energy','parking_time')&&
       rateRounding(usage[0],'energy','parking_time')&&finite(usage[0].energyEurPerKwh)&&finite(usage[0].parkingTimeEurPerMinute)){
      rules=[{...common,scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',
        pricePerKwh:usage[0].energyEurPerKwh,idlePerMinute:usage[0].parkingTimeEurPerMinute}];
    }else if(profile.chargingAndParkingDimensionsMustRemainSeparate===true&&usage.length===2&&usage[0]?.start==='07:00'&&usage[0].end==='23:00'&&
      usage[1]?.start==='23:00'&&usage[1].end==='07:00'&&usage.every(rule=>rule.scope==='timeWindow'&&
        dimensions(rule,'charging_time','parking_time')&&rateRounding(rule,'charging_time','parking_time')&&
        finite(rule.chargingTimeEurPerMinute)&&finite(rule.parkingTimeEurPerMinute))){
      rules=usage.map(rule=>({...common,scope:rule.scope,start:rule.start,end:rule.end,billing:'minute',
        chargePerMinute:rule.chargingTimeEurPerMinute,idlePerMinute:rule.parkingTimeEurPerMinute}));
    }else return null;
    return{id:offer.id,provider:'Electric 55 Direct',kind:'direct',currency:'EUR',countries:['FR'],
      evseIds:[evse.id],connectorIds,pricing:{type:'rules',rules},metadata:{verified:true,
        identityMode:'exact_irve_evse_verified_standards',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceStationId:raw.sourceStationId,
        sourceEvseId:raw.sourceEvseId,profileId:profile.profileId,taxIncluded:true,timeZone:'Europe/Paris',
        source:'Electric 55 Scan Pay',generatedAt:data.source.generatedAt||null}};
  }
  function provedArchivedEmspOffer(data,offer,index){
    const expected={'FR:emsp_exact':['Electroverse','exact_unique_national_irve_pdc'],
      'FR:electra_emsp_exact':['Electra','exact_national_irve_evse']}[data.source?.id];
    const parent=offer.proof==='archived_exact_parent_connector_variant';
    if(!expected||!['archived_unique_normalized_official_evse','archived_exact_parent_connector_variant'].includes(offer.proof)||
       data.source.identityContract!=='historical_normalized_official_evse_unique'||
       !/^[a-f0-9]{64}$/.test(data.source.archiveManifestSha256||'')||
       !/^[a-f0-9]{64}$/.test(data.source.nationalSha256||'')||offer.calculationHold||
       offer.calculationStatus!=='not_evaluated'||(!parent&&offer.scope?.connectorId!=null))return null;
    const raw=offer.rawOffer,evse=index.evses.get(offer.scope.evseId),metadata=raw?.metadata;
    const identity=v=>String(v||'').trim().toUpperCase().replace(/[^A-Z0-9]/g,'');
    if(!evse?.officialEvseId||offer.officialEvseId!==evse.officialEvseId||
       offer.channel!==expected[0]||raw?.provider!==expected[0]||raw.id!==offer.sourceOfferId||
       metadata?.verified!==true||metadata.identityMode!==(parent?'exact_unique_national_irve_pdc_parent_connector_suffix':expected[1])||
       (expected[0]==='Electroverse'?raw.verifiedScope:metadata.verifiedScope)!==(parent?'exact_evse_connector_power':'exact_evse')||
       raw.evseIds?.length!==1||raw.evseIds[0]!==offer.sourceEvseId||
       !identity(offer.sourceEvseId)||identity(offer.sourceEvseId)!==identity(evse.officialEvseId)||
       raw.currency!=='EUR'||raw.pricing?.type!=='rules'||!Array.isArray(raw.pricing.rules)||!raw.pricing.rules.length||
       raw.pricing.rules.some(rule=>!rule||rule.currency!=='EUR'))return null;
    let connectors=index.connectors.get(evse.id)||[];
    if(parent){
      const kinds={IEC_62196_T2:'Type 2',IEC_62196_T2_COMBO:'CCS',DOMESTIC_F:'EF'},m=metadata;
      const prefix=identity(evse.officialEvseId),refs=m.physicalReferences;
      if(expected[0]!=='Electroverse'||m.offerGranularity!=='connector_power'||
         !Array.isArray(refs)||!refs.length||refs.some(r=>!identity(r).startsWith(prefix)||!/^\d{1,2}$/.test(identity(r).slice(prefix.length)))||
         !Number.isFinite(m.powerKw)||m.powerKw<=0||!Array.isArray(m.standards)||!m.standards.length||m.standards.some(v=>!kinds[v])||
         !Array.isArray(m.tariffHashes)||!m.tariffHashes.length||m.tariffHashes.some(v=>!/^[a-f0-9]{64}$/.test(v))||
         !Array.isArray(m.connectorPks)||!m.connectorPks.length||m.connectorCount!==m.connectorPks.length)return null;
      const kind=c=>/^IRVE\s*·\s*(Type 2|CCS|EF)(?:\s|$)/.exec(c.plugType||'')?.[1];
      connectors=connectors.filter(c=>c.id===offer.scope.connectorId&&c.powerKw===m.powerKw&&m.standards.some(v=>kinds[v]===kind(c)));
      if(connectors.length!==1)return null;
    }
    if(!connectors.length)return null;
    // Preserve every archived component. The session engine must reject any
    // unsupported/missing component, never price a reduced subset of this offer.
    return{id:offer.id,provider:expected[0],kind:'roaming',currency:raw.currency,
      countries:['FR'],evseIds:[evse.id],connectorIds:connectors.map(c=>c.id),
      pricing:JSON.parse(JSON.stringify(raw.pricing)),metadata:{verified:true,
        identityMode:'archived_unique_normalized_official_evse',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceOfferId:offer.sourceOfferId,
        sourceEvseId:offer.sourceEvseId,nationalEvseId:evse.officialEvseId,timeZone:'Europe/Paris'}};
  }
  function provedElectraOffer(data,offer,index){
    if(data.source?.id!=='FR:electra_emsp_exact'||offer.channel!=='Electra'||
       offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const evse=index.evses.get(offer.scope?.evseId),raw=offer.rawOffer,m=raw?.mapping,t=raw?.tariff,e=raw?.evidence;
    const identity=v=>String(v||'').trim().toUpperCase().replace(/[^A-Z0-9]/g,'');
    if(!evse?.officialEvseId||offer.officialEvseId!==evse.officialEvseId||
       offer.proof!=='archived_screenshot_and_unique_historical_normalized_evse'||
       m?.evseId!==offer.sourceEvseId||identity(m.evseId)!==identity(evse.officialEvseId)||
       !/^[a-f0-9]{64}$/.test(e?.screenshotSha256||'')||!e.verifiedForPublishedSource||
       e.requiresSourceTariffUnchanged!==true||!e.locationId||
       m.chargeTariffId!==offer.sourceOfferId||t?.chargeTariffId!==offer.sourceOfferId||
       JSON.stringify(m.components)!=='["ENERGY"]'||t.currency!=='EUR'||
       Object.keys(t).sort().join(',')!=='chargeTariffId,currency,currentPricePerKwh,elements'||
       !Number.isFinite(m.rateEurPerKwh)||m.rateEurPerKwh<0||t.currentPricePerKwh!==m.rateEurPerKwh||
       t.elements?.length!==1)return null;
    const element=t.elements[0],components=element.priceComponents;
    const restrictions=new Set(['dayOfWeek','startTime','endTime','minDuration','maxDuration','startDate','endDate','minKwh','maxKwh','minPower','maxPower']);
    if(Object.keys(element).sort().join(',')!=='priceComponents,restrictions'||
       !element.restrictions||Object.entries(element.restrictions).some(([k,v])=>
         !restrictions.has(k)||(Array.isArray(v)?v.length>0:v!=null))||
       components?.length!==1||Object.keys(components[0]).sort().join(',')!=='price,type'||
       components[0].type!=='ENERGY'||components[0].price!==m.rateEurPerKwh)return null;
    const connectors=index.connectors.get(evse.id)||[];
    if(!connectors.length||!Number.isFinite(m.powerKw)||m.powerKw<=0||
       connectors.some(c=>c.powerKw!==m.powerKw))return null;
    return {id:offer.id,provider:'Electra',kind:'roaming',currency:'EUR',countries:['FR'],
      evseIds:[evse.id],connectorIds:connectors.map(c=>c.id),subscriptionId:null,
      pricing:{type:'kwh',pricePerKwh:m.rateEurPerKwh},
      metadata:{verified:true,identityMode:'archived_electra_screenshot_exact_evse',
        sourceId:data.source.id,artifactSha256:data.source.artifactSha256,
        screenshotSha256:e.screenshotSha256,sourceOfferId:offer.sourceOfferId,
        sourceEvseId:offer.sourceEvseId,nationalEvseId:evse.officialEvseId,timeZone:'Europe/Paris'}};
  }
  function provedElectroverseOffer(data,offer,index){
    if(data.source?.id!=='FR:emsp_exact'||offer.channel!=='Electroverse'||
       offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null)return null;
    const evse=index.evses.get(offer.scope?.evseId),raw=offer.rawOffer;
    if(!evse||!evse.officialEvseId||offer.officialEvseId!==evse.officialEvseId||
       raw?.id!==offer.sourceOfferId||raw.provider!=='Electroverse'||
       raw.verifiedScope!=='exact_evse'||raw.metadata?.verified!==true||
       raw.metadata?.identityMode!=='exact_unique_national_irve_pdc'||
       !Array.isArray(raw.evseIds)||raw.evseIds.length!==1||
       raw.evseIds[0]!==evse.officialEvseId||raw.currency!=='EUR'||
       raw.pricing?.type!=='rules'||!Array.isArray(raw.pricing.rules)||
       raw.pricing.rules.length!==1)return null;
    const rule=raw.pricing.rules[0];
    if(Object.keys(rule).sort().join(',')!==
         'afterMinutesRate,afterMinutesThreshold,billing,chargePerMinute,connectionFee,currency,days,end,idlePerMinute,ocpiDurationBands,pricePerKwh,scope,start'||
       rule.scope!=='allDay'||rule.start!=='00:00'||rule.end!=='24:00'||
       rule.currency!=='EUR'||rule.billing!=='kwh'||rule.days!=null||
       !Array.isArray(rule.ocpiDurationBands)||rule.ocpiDurationBands.length||
       rule.afterMinutesRate!==0||rule.afterMinutesThreshold!==0||
       !['pricePerKwh','chargePerMinute','connectionFee','idlePerMinute'].every(name=>
         typeof rule[name]==='number'&&Number.isFinite(rule[name])&&rule[name]>=0)||
       rule.pricePerKwh<=0)return null;
    const connectors=(index.connectors.get(evse.id)||[]).filter(row=>
      typeof row.powerKw==='number'&&Number.isFinite(row.powerKw)&&row.powerKw>0);
    if(!connectors.length)return null;
    return{id:offer.id,provider:'Electroverse',kind:'roaming',currency:'EUR',
      countries:['FR'],evseIds:[evse.id],connectorIds:connectors.map(row=>row.id),
      subscriptionId:null,pricing:JSON.parse(JSON.stringify(raw.pricing)),
      metadata:{verified:true,identityMode:'exact_canonical_emsp_evse',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceOfferId:raw.id,timeZone:'Europe/Paris'}};
  }
  function provedArchivedDirectProfile(data,offer,index){
    if(data.source?.id!=='FR:archived_direct_exact'||offer.channel!=='Direct'||offer.calculationHold||
       offer.calculationStatus!=='not_evaluated'||offer.proof!=='identical_archived_direct_compiler_exact_evse')return null;
    const raw=offer.rawOffer,e=index.evses.get(offer.scope?.evseId),proof=data.source.archives?.[offer.family];
    const norm=v=>String(v||'').toUpperCase().replace(/[^A-Z0-9]/g,'');
    if(!e?.officialEvseId||offer.officialEvseId!==e.officialEvseId||norm(offer.sourceEvseId)!==norm(e.officialEvseId)||
       !proof||!['sourceSha256','compiledSha256','compilerSha256'].every(k=>/^[a-f0-9]{64}$/.test(proof[k]||''))||
       raw?.currency!=='EUR'||raw.directOperatorOnly!==true||raw.verifiedScope!=='exact_evse'||
       raw.id!==offer.sourceOfferId||JSON.stringify(raw.countries)!=='["FR"]'||
       !raw.evseIds?.includes(offer.sourceEvseId)||raw.stationIds||
       Object.keys(raw).some(k=>!['id','selectionId','provider','operatorAliases','countries','currency','priority','pricing','source','directOperatorOnly','verifiedScope','defaultSelected','evseIds','metadata'].includes(k)))return null;
    const r={scope:'allDay',start:'00:00',end:'24:00',billing:'kwh',currency:'EUR',pricePerKwh:0};
    const expected={type:'rules',rules:[r]},m=raw.metadata||{},finite=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
    let connectorKinds;
    if(offer.family==='zewatt'){
      const p=m.structuredTtcProfile;
      if(raw.provider!=='Ze-Watt direct'||m.visitorStripeRequired!==true||m.pricingContext!=='anonymous_guest_card'||
         !p||Object.keys(p).sort().join(',')!=='connectedTimeGraceMinutes,connectedTimePerMinuteEurTtc,perKwhEurTtc,perMinuteEurTtc,perSessionEurTtc,postChargeGraceMinutes,postChargePerMinuteEurTtc'||
         !Object.values(p).every(finite))return null;
      r.pricePerKwh=p.perKwhEurTtc;
      if(p.perSessionEurTtc>0)r.sessionFeeEur=p.perSessionEurTtc;
      if(p.perMinuteEurTtc>0)r.chargingTimePerMinuteEur=p.perMinuteEurTtc;
      if(p.connectedTimePerMinuteEurTtc>0){r.connectedTimePerMinuteAfterFreeEur=p.connectedTimePerMinuteEurTtc;r.connectedTimeFreeMinutes=Math.round(p.connectedTimeGraceMinutes);}
      if(p.postChargePerMinuteEurTtc>0)expected.postChargeFee={eurPerMinute:p.postChargePerMinuteEurTtc,graceMinutes:Math.round(p.postChargeGraceMinutes)};
    }else if(offer.family==='zephyre'){
      if(raw.provider!=='Zephyre direct'||m.pricingContext!=='anonymous_direct_payment'||!['AC','DC'].includes(m.currentType)||!m.rawPriceComponents?.length)return null;
      connectorKinds=[m.currentType];const seen=new Set();
      for(const c of m.rawPriceComponents){
        if(Object.keys(c).sort().join(',')!=='freeParkingCostMinutes,price,priceUnit,restrictionEndTime,restrictionStartTime,taxAmount'||
           !finite(c.price)||!finite(c.freeParkingCostMinutes)||c.restrictionStartTime||c.restrictionEndTime||seen.has(c.priceUnit))return null;
        seen.add(c.priceUnit);
        if(c.priceUnit==='CHARGING_KWH')r.pricePerKwh=c.price;
        else if(c.priceUnit==='CHARGING_TIME'){if(c.price>0)r.chargingTimePerMinuteEur=c.price;}
        else if(c.priceUnit==='CHARGING_SESSION'){if(c.price>0)r.sessionFeeEur=c.price;}
        else if(c.priceUnit==='PARKING_TIME'){if(c.price>0)expected.postChargeFee={eurPerMinute:c.price,graceMinutes:c.freeParkingCostMinutes};}
        else return null;
      }
    }else return null;
    const stable=v=>Array.isArray(v)?v.map(stable):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,stable(v[k])])):v;
    if(JSON.stringify(stable(expected))!==JSON.stringify(stable(raw.pricing)))return null;
    const connectors=index.connectors.get(e.id)||[];
    if(!connectors.length||!connectors.some(c=>c.powerKw>0))return null;
    return {id:offer.id,provider:raw.provider,kind:'direct',currency:'EUR',countries:['FR'],evseIds:[e.id],
      connectorIds:connectors.map(c=>c.id),...(connectorKinds?{connectorKinds}:{}),subscriptionId:null,
      pricing:JSON.parse(JSON.stringify(raw.pricing)),metadata:{...m,verified:true,identityMode:'exact_archived_direct_profile_evse',
        sourceId:data.source.id,sourceOfferId:raw.id,artifactSha256:data.source.artifactSha256,
        compiledSha256:proof.compiledSha256,generatedAt:proof.generatedAt,timeZone:'Europe/Paris'}};
  }
  function provedQualifiedFranceOffer(data,offer,index){
    const source=data.source?.id,greenspot=source==='FR:greenspot';
    if((!greenspot&&source!=='FR:mobisdec_official')||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.calculationHold)return null;
    const raw=offer.rawOffer,e=index.evses.get(offer.scope?.evseId),station=index.stations.get(e?.stationId);
    const plugs=(index.connectors.get(e?.id)||[]).filter(c=>c.id===offer.scope?.connectorId);
    const [plug]=plugs,operator=greenspot?'greenspot':'load stations';
    if(!raw||!e?.officialEvseId||e.rawSourceFields?.ambiguousNationalEvseId||e.officialEvseId!==offer.officialEvseId||
       station?.country!=='FR'||station.sourceStationId!==offer.sourceStationId||station.publicAccessDecision==='exclude_non_public'||
       index.cpos.get(e.cpoId)?.name?.toLowerCase()!==operator||raw.operator?.toLowerCase()!==operator||
       plugs.length!==1||plug.kind!=='AC'||!plug.plugType?.includes('Type 2')||!(plug.powerKw>0))return null;
    let postChargeFee;
    if(greenspot){
      const t=raw.tariff,s=t?.timeslots?.[0],item=s?.tariffItems?.[0];
      if(raw.officialEvseId?.replace(/\*/g,'')!==e.officialEvseId||raw.stationId!==station.sourceStationId||
         raw.nationalFree!=='true'||raw.connectorType!=='IEC-62196-T2'||
         !Number.isInteger(raw.powerW)||Math.round(raw.powerW/100)!==Math.round(plug.powerKw*10)||
         t?.currency!=='EUR'||t.free!==true||t.exclServiceProviderCosts!==false||Object.keys(t).length!==4||
         !Array.isArray(t.timeslots)||t.timeslots.length!==1||s?.always!==true||s.days!=='General'||Object.keys(s).length!==3||
         !Array.isArray(s.tariffItems)||s.tariffItems.length!==1||item?.type!=='start'||item.price!==0||Object.keys(item).length!==2)return null;
    }else{
      const fee=raw.postChargeFee;
      if(raw.brand!=='SDEC ENERGIE'||raw.type2!=='True'||raw.powerKw!=='22'||plug.powerKw!==22||raw.currency!=='EUR'||
         raw.pricePerKwh!==0.47||fee?.graceAfterChargeCompleteMinutes!==15||fee.currentWebsiteEurPerMinute!==0.21||
         fee.nightWaiverWindow!=='00:00-07:00'||fee.nightWaiverAppliesToImmobilizationOnly!==true||fee.energyStillBillableAtNight!==true||
         fee.recommendedCalculatorValue!==0.21||fee.manualBillingCheckRequired!==false||Object.keys(fee).length!==7)return null;
      postChargeFee={graceMinutes:15,eurPerMinute:.21,exemptLocalWindows:[{start:'00:00',end:'07:00'}]};
    }
    return {id:offer.id,provider:greenspot?'Greenspot':'MobiSDEC',kind:'direct',currency:'EUR',countries:['FR'],
      evseIds:[e.id],connectorIds:[plug.id],subscriptionId:null,
      pricing:{type:'rules',timeZone:'Europe/Paris',rules:[{scope:'allDay',start:'00:00',end:'24:00',currency:'EUR',
        pricePerKwh:greenspot?0:raw.pricePerKwh}],...(postChargeFee?{postChargeFee}:{})},
      metadata:{verified:true,identityMode:'exact_qualified_fr_connector',sourceId:source,
        artifactSha256:data.source.artifactSha256,timeZone:'Europe/Paris'}};
  }
  function provedMetropolisOffer(data,offer,index){
    if(data.source?.id!=='FR:metropolis_official'||offer.channel!=='Direct'||offer.calculationHold||
       offer.calculationStatus!=='not_evaluated'||offer.scope?.connectorId!=null||
       data.source.exactScopeSha256!=='34de93be88651a7365de4ea1367b16d185da90bd09c8b7206bfb49817f36414b')return null;
    const raw=offer.rawOffer,e=index.evses.get(offer.scope?.evseId),station=index.stations.get(e?.stationId);
    const cpo=index.cpos.get(e?.cpoId);
    const fields=['address','energyEurPerKwh','id_pdc_itinerance','id_station_itinerance','postChargeEurPerMinute',
      'postChargeGraceMinutes','postChargeSchedule','powerKw','rule','sourceUrl','station'];
    if(!e?.officialEvseId||e.rawSourceFields?.ambiguousNationalEvseId||station?.country!=='FR'||
       station.publicAccessDecision==='exclude_non_public'||cpo?.name?.toLowerCase()!=='spie citynetworks'||
       raw?.id_pdc_itinerance!==e.officialEvseId||raw.id_station_itinerance!==station.sourceStationId||
       Object.keys(raw).some(k=>!fields.includes(k))||raw.postChargeGraceMinutes!==10||
       ![0.44,0.53,0.63].includes(raw.energyEurPerKwh)||!Number.isFinite(raw.powerKw)||raw.powerKw<=0)return null;
    let postChargeFee;
    if(raw.postChargeSchedule!=null){
      const windows=[{start:'08:00',end:'20:00',eurPerMinute:0.2},{start:'20:00',end:'08:00',eurPerMinute:0.1}];
      if(!['FRMGPP92051T','FRMGPP92051U','FRMGPP92051V'].includes(station.sourceStationId)||
         raw.postChargeEurPerMinute!==null||!Array.isArray(raw.postChargeSchedule)||raw.postChargeSchedule.length!==2||
         raw.postChargeSchedule.some((w,i)=>Object.keys(w||{}).length!==3||Object.keys(windows[i]).some(k=>w[k]!==windows[i][k])))return null;
      postChargeFee={graceMinutes:10,localRateWindows:windows};
    }else{
      if(![0.1,0.2].includes(raw.postChargeEurPerMinute))return null;
      postChargeFee={graceMinutes:10,blockMinutes:1,blockEur:raw.postChargeEurPerMinute,rounding:'started_block'};
    }
    const plugs=(index.connectors.get(e.id)||[]).filter(c=>['AC','DC'].includes(c.kind)&&
      Number.isFinite(c.powerKw)&&(Math.abs(c.powerKw-raw.powerKw)<=0.01||
        (c.kind==='AC'&&raw.powerKw===7&&c.powerKw===7.4)));
    if(!plugs.length)return null;
    return {id:offer.id,provider:'Métropolis Recharge',kind:'direct',currency:'EUR',countries:['FR'],evseIds:[e.id],
      connectorIds:plugs.map(c=>c.id),subscriptionId:null,
      pricing:{type:'rules',timeZone:'Europe/Paris',rules:[{scope:'allDay',start:'00:00',end:'24:00',
        currency:'EUR',pricePerKwh:raw.energyEurPerKwh,energyRounding:'started_kwh'}],postChargeFee},
      metadata:{verified:true,identityMode:'exact_canonical_metropolis_evse',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,exactScopeSha256:data.source.exactScopeSha256,timeZone:'Europe/Paris'}};
  }
  // Already compiled historical UK offers, bound to the exact archived connector.
  // The offline transformer reproduces the historical first-match/VAT compiler;
  // the signed input retains both original OCPI and compiled offer unchanged.
  function provedUbitricityOffer(data,offer,index){
    if(data.source?.id!=='GB:ubitricity_pcpr_direct'||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.calculationHold||
       offer.proof!=='identical_archived_ocpi_and_compiled_uk_connector'||
       !['rawArtifactSha256','compiledArtifactSha256','compilerSha256'].every(k=>/^[a-f0-9]{64}$/.test(data.source[k]||'')))return null;
    const e=index.evses.get(offer.scope?.evseId),c=index.connectorsById.get(offer.scope?.connectorId),
      st=index.stations.get(e?.stationId),raw=offer.archivedCompiledOffer,m=raw?.metadata,p=raw?.pricing;
    if(!e?.officialEvseId||!c||c.evseId!==e.id||!st||st.country!=='GB'||
       !(c.powerKw>0)||index.connectorOfferCounts.get(c.id)!==1||
       Object.keys(raw||{}).sort().join(',')!=='countries,currency,evseIds,id,kind,metadata,pricing,provider,stationIds,subscriptionId'||
       Object.keys(m||{}).sort().join(',')!=='collectedAt,connectorId,idleFeeSource,paygVerification,pricingSource,scope,tariffId,vatIncluded'||
       raw?.provider!=='Ubitricity'||raw.kind!=='direct'||raw.currency!=='GBP'||raw.subscriptionId!==null||
       JSON.stringify(raw.countries)!=='["GB"]'||JSON.stringify(raw.stationIds)!==JSON.stringify([st.sourceStationId])||
       JSON.stringify(raw.evseIds)!==JSON.stringify([e.officialEvseId])||
       m?.connectorId!==c.sourceConnectorId||m.tariffId!==offer.sourceTariffKey||
       m.collectedAt!==data.source.generatedAt||m.vatIncluded!==true||
       m.scope!=='cpo_direct_pcpr_verified'||m.pricingSource!=='PCPR OCPI first-match'||
       JSON.stringify(c.rawSourceFields?.tariff_ids)!==JSON.stringify([m.tariffId])||
       offer.rawOffer?.id!==m.tariffId||offer.rawOffer.currency!=='GBP'||
       p?.type!=='rules'||p.timeZone!=='Europe/London'||!Array.isArray(p.rules)||!p.rules.length||
       Object.keys(p).some(k=>!['type','timeZone','rules','postChargeFee'].includes(k)))return null;
    const keys='billing,chargePerMinute,connectionFee,currency,days,end,idlePerMinute,ocpiDurationBands,pricePerKwh,scope,start';
    if(p.rules.some(r=>Object.keys(r).sort().join(',')!==keys||r.currency!=='GBP'||r.billing!=='kwh'||
      !Number.isFinite(r.pricePerKwh)||r.pricePerKwh<0||r.chargePerMinute!==0||r.connectionFee!==0||
      r.idlePerMinute!==0||JSON.stringify(r.ocpiDurationBands)!=='[]'))return null;
    const idle=c.powerKw>=7&&c.powerKw<=22;
    if(idle?(m.idleFeeSource!=='https://ubitricity.com/en/driver/pricing/'||
      Object.keys(p.postChargeFee||{}).sort().join(',')!=='eurPerMinute,exemptLocalWindows,graceMinutes'||p.postChargeFee.eurPerMinute!==0.05||p.postChargeFee.graceMinutes!==60||p.postChargeFee.exemptLocalWindows?.length!==1||Object.keys(p.postChargeFee.exemptLocalWindows[0]).sort().join(',')!=='end,start'||p.postChargeFee.exemptLocalWindows[0].start!=='20:00'||p.postChargeFee.exemptLocalWindows[0].end!=='08:00'):
      (p.postChargeFee!=null||m.idleFeeSource!=null))return null;
    return {id:offer.id,provider:'Ubitricity',kind:'direct',currency:'GBP',countries:['GB'],
      evseIds:[e.id],connectorIds:[c.id],subscriptionId:null,pricing:JSON.parse(JSON.stringify(p)),
      metadata:{...m,verified:true,identityMode:'exact_archived_uk_compiled_connector',
        sourceId:data.source.id,artifactSha256:data.source.artifactSha256,
        compiledArtifactSha256:data.source.compiledArtifactSha256,timeZone:'Europe/London'}};
  }
  function provedRawUkOcpiOffer(data,offer,index){
    if(data.source?.id!=='GB:gridserve_pcpr_direct'||offer.channel!=='Direct'||
       offer.calculationStatus!=='not_evaluated'||offer.calculationHold||
       data.source.rawMetadata?.scopeValidation?.scope!=='historical_public_exact_connector'||
       data.source.rawMetadata?.scopeValidation?.method!=='uk_gridserve_v9_prepare.build'||
       !/^[a-f0-9]{64}$/.test(data.source.rawMetadata?.tariffArtifactSha256||'')||
       !offer.scope?.connectorId||index.connectorOfferCounts.get(offer.scope.connectorId)!==1)return null;
    const c=index.connectorsById.get(offer.scope.connectorId),e=index.evses.get(offer.scope.evseId),
      st=index.stations.get(e?.stationId),raw=offer.rawOffer,key=offer.sourceTariffKey;
    if(!c||c.evseId!==e?.id||!(c.powerKw>0)||st?.rawSourceFields?.publish!==true||
       st.rawSourceFields?.party_id!=='GRD'||index.cpos.get(e.cpoId)?.sourceOperatorId!=='GRD'||
       !['AC','DC'].some(kind=>String(c.rawSourceFields?.power_type||'').startsWith(kind))||
       JSON.stringify(c.rawSourceFields?.tariff_ids)!==JSON.stringify([key])||
       JSON.stringify(c.rawSourceFields?.sourceTariffIds)!==JSON.stringify([key])||
       c.unresolvedTariffRefs?.length||!raw||raw.id!==key||raw.country_code!=='GB'||
       raw.party_id!=='GRD'||raw.currency!=='GBP'||
       JSON.stringify(raw)!==JSON.stringify(data.tariffCatalog?.[key])||
       ![null,undefined,'REGULAR','AD_HOC_PAYMENT'].includes(raw.type)||
       Object.keys(raw).some(k=>!['country_code','party_id','id','currency','type','tariff_alt_text',
         'tariff_alt_url','min_price','max_price','elements','start_date_time','end_date_time',
         'energy_mix','last_updated'].includes(k))||
       ['min_price','max_price','start_date_time','end_date_time'].some(k=>raw[k]!=null)||
       !Array.isArray(raw.elements)||raw.elements.length!==1)return null;
    const el=raw.elements[0],restriction=el?.restrictions??{};
    if(!el||Object.keys(el).some(k=>!['restrictions','price_components'].includes(k))||
       typeof restriction!=='object'||Array.isArray(restriction)||Object.keys(restriction).length||
       !Array.isArray(el.price_components)||el.price_components.length!==1)return null;
    const pc=el.price_components[0];
    if(!pc||Object.keys(pc).sort().join(',')!=='price,step_size,type,vat'||pc.type!=='ENERGY'||
       typeof pc.price!=='number'||!Number.isFinite(pc.price)||pc.price<0||pc.vat!==20||
       !Number.isInteger(pc.step_size)||pc.step_size<1)return null;
    // Explicit OCPI net price and VAT; identical gross conversion to the
    // preserved UK PCPR contract. No inferred tax or supplier-price assertion.
    const gross=Math.round(pc.price*(1+pc.vat/100)*1e6)/1e6;
    const normalized={...raw,tccPriceBasis:'GBP_including_public_UK_VAT',
      elements:[{price_components:[{...pc,price:gross,vat:null}]}]};
    const pricing=root?.TCCV9Adapters?.ukOpenFeeds?.pcprDirectPricing?.(normalized);
    if(!pricing)return null;
    return{id:offer.id,provider:'GRIDSERVE',kind:'direct',currency:'GBP',countries:['GB'],
      operatorIds:['GRD'],evseIds:[e.id],connectorIds:[c.id],subscriptionId:null,pricing,
      metadata:{verified:true,identityMode:'exact_canonical_connector_ocpi_explicit_vat',
        sourceId:data.source.id,artifactSha256:data.source.artifactSha256,
        tariffArtifactSha256:data.source.rawMetadata.tariffArtifactSha256,
        sourceTariffKey:key,timeZone:'Europe/London',sourcePriceExVat:pc.price,vatRate:pc.vat}};
  }
  function provedUkPcprOffer(data,offer,index){
    if(!['GB:blink_pcpr_direct','GB:allego_pcpr_direct','GB:source_ev_pcpr_direct'].includes(data.source?.id)||
       offer.channel!=='Direct'||offer.calculationStatus!=='not_evaluated'||offer.calculationHold||
       !offer.scope?.connectorId||index.connectorOfferCounts.get(offer.scope.connectorId)!==1)return null;
    const converter=root?.TCCV9Adapters?.ukOpenFeeds?.pcprDirectPricing;
    if(typeof converter!=='function')return null;
    const connector=index.connectorsById.get(offer.scope.connectorId),evse=index.evses.get(offer.scope.evseId);
    const raw=offer.rawOffer,key=offer.sourceTariffKey;
    if(!connector||connector.evseId!==evse?.id||!(connector.powerKw>0)||
       !['AC','DC'].some(kind=>String(connector.rawSourceFields?.power_type||'').startsWith(kind))||
       !Array.isArray(connector.rawSourceFields?.tariff_ids)||
       connector.rawSourceFields.tariff_ids.length!==1||connector.rawSourceFields.tariff_ids[0]!==key||
       JSON.stringify(connector.rawSourceFields.sourceTariffIds)!==JSON.stringify([key])||
       !raw||raw.id!==key||JSON.stringify(raw)!==JSON.stringify(data.tariffCatalog?.[key])||
       raw.currency!=='GBP'||raw.tccPriceBasis!=='GBP_including_public_UK_VAT'||
       raw.tccSourcePriceBasis!=='OCPI_2.2.1_excluding_VAT'||
       !Array.isArray(raw.elements)||raw.elements.length!==1)return null;
    const element=raw.elements[0],restriction=element?.restrictions??{};
    // An unrestricted OCPI element is already supported by the preserved
    // converter. A start date is optional, but every supplied restriction must
    // still belong to this proven subset; no condition is silently ignored.
    if(typeof restriction!=='object'||Array.isArray(restriction)||
       (Object.keys(restriction).length &&
        (Object.keys(restriction).join(',')!=='start_date'||typeof restriction.start_date!=='string'||
         !/^\d{4}-\d{2}-\d{2}$/.test(restriction.start_date)||
         Number.isNaN(Date.parse(restriction.start_date+'T00:00:00Z'))||
         new Date(restriction.start_date+'T00:00:00Z').toISOString().slice(0,10)!==restriction.start_date))||
       !Array.isArray(element.price_components)||!element.price_components.length)return null;
    const kinds=new Set();let paidEnergy=false;
    for(const component of element.price_components){
      const kind=component?.type;
      if(!['ENERGY','TIME','FLAT','PARKING_TIME'].includes(kind)||kinds.has(kind)||
         typeof component.price!=='number'||!Number.isFinite(component.price)||component.price<0||
         !Number.isInteger(component.step_size)||component.step_size<1||
         component.tccVatRateAppliedPct!==20||
         Object.keys(component).sort().join(',')!==
           'price,sourcePriceExVat,step_size,tccVatOrigin,tccVatRateAppliedPct,type,vat')return null;
      kinds.add(kind);if(kind==='ENERGY'&&component.price>0)paidEnergy=true;
    }
    if(!paidEnergy)return null;
    const pricing=converter(raw),cpo=index.cpos.get(evse.cpoId);
    if(!pricing||!cpo||pricing.type!=='component_groups'||pricing.ocpiFirstMatch!==true||
       pricing.timeZone!=='Europe/London'||pricing.taxIncluded!==true)return null;
    return{id:offer.id,provider:cpo.name||cpo.sourceOperatorId,kind:'direct',currency:'GBP',
      countries:['GB'],operatorIds:[cpo.sourceOperatorId],evseIds:[evse.id],
      connectorIds:[connector.id],subscriptionId:null,pricing,
      metadata:{verified:true,identityMode:'exact_canonical_connector_pcpr',sourceId:data.source.id,
        artifactSha256:data.source.artifactSha256,sourceTariffKey:key,timeZone:'Europe/London'}};
  }
  // Source-specific access, not keyword-based parking ownership. The national
  // public feeds for BE/DE/ES/NL already scope their populations. For IT/MA the
  // sources in this package are providers, not equivalent national access data.
  const swissAccessSources=new Set(['CH:swiss_integration','CH:ecarup_owner','CH:ewd_official','CH:fastned_official']);
  const ukOcpiAccessSources=new Set(['GB:allego_pcpr_direct','GB:blink_pcpr_direct',
    'GB:connected_kerb_midhope_verified','GB:eco_movement_pcpr_raw','GB:gridserve_pcpr_direct',
    'GB:source_ev_pcpr_direct','GB:ubitricity_pcpr_direct']);
  const ukLegacyGarageReviewSources=new Set(['GB:gridserve_pcpr_direct','GB:ubitricity_pcpr_direct','GB:eco_movement_pcpr_raw']);
  const swissRestricted=value=>['Restricted access','Test Station'].includes(value);
  function reviewedIkeaSheffield(row,data){
    return data.source?.id==='GB:gridserve_pcpr_direct'&&row.country==='GB'&&
      row.sourceStationId==='d8336273-bd45-4d08-b2e2-db83a02d717d'&&row.name==='EH - IKEA Sheffield'&&
      row.latitude===53.407516&&row.longitude===-1.409338&&row.rawSourceFields?.publish===true&&
      row.rawSourceFields?.parking_type==='PARKING_GARAGE'&&
      (data.cpos||[]).some(cpo=>cpo.id===row.cpoId&&cpo.sourceOperatorId==='GRD');
  }
  function qualifyCountryAccess(data){
    const source=data.source?.id, deniedStations=new Set(), deniedPoints=new Set(), accessOnly=new Set();
    if(ukOcpiAccessSources.has(source)){
      for(const row of data.stations){
        if(row.country!=='GB')continue;
        if(row.rawSourceFields?.publish===false){deniedStations.add(row.id);continue;}
        if(ukLegacyGarageReviewSources.has(source)&&row.rawSourceFields?.parking_type==='PARKING_GARAGE'){
          if(reviewedIkeaSheffield(row,data))accessOnly.add(row.id);
          else deniedStations.add(row.id); // inherited holds remain pending, not proof garages are private
        }
      }
    }
    if(swissAccessSources.has(source)){
      const permitted=new Set(),atRisk=new Set();
      for(const evse of data.evses){
        if(evse.country==='CH'&&(swissRestricted(evse.accessibility)||swissRestricted(evse.rawSourceFields?.accessibility))){
          deniedPoints.add(evse.id);atRisk.add(evse.stationId);
        }else permitted.add(evse.stationId);
      }
      for(const id of atRisk)if(!permitted.has(id))deniedStations.add(id);
    }
    if(!deniedStations.size&&!deniedPoints.size)return{data,accessOnly};
    const evses=data.evses.filter(e=>!deniedPoints.has(e.id)&&!deniedStations.has(e.stationId));
    const evseIds=new Set(evses.map(e=>e.id));
    return{data:{...data,stations:data.stations.filter(st=>!deniedStations.has(st.id)),evses,
      connectors:data.connectors.filter(c=>evseIds.has(c.evseId)),
      offers:data.offers.filter(o=>evseIds.has(o.scope?.evseId))},accessOnly};
  }
  function reviewedLidlProductionAnchor(station,data){
    // Retain the exact already-served position for the identified site where
    // the new IRVE point unexpectedly moved 1,086 m away from the official
    // Lidl store locator. This is a scoped presentation correction, not an
    // edit to the underlying December IRVE catalogue.
    return data.source?.id==='FR:irve_static'&&
      data.source?.artifactSha256==='d3cbc6875af90de54c16336d2dffd223d0b7f42e53cba72efef1a1bc728f789f'&&
      station?.country==='FR'&&station.sourceStationId==='FRLDLPLFR1160EVCP'&&
      station.id==='tcc:3d75efd2b1992a7bf5609f2d1934975c451a3c3af7acf26df045cb276ff5ab13'&&
      station.latitude===49.73219&&station.longitude===0.3691&&
      (data.cpos||[]).some(cpo=>cpo.id===station.cpoId&&cpo.sourceOperatorId==='LIDL FRANCE');
  }
  function toFragments(data){
    if(data?.schemaVersion!==1||!Array.isArray(data?.stations)||!Array.isArray(data?.evses)||!Array.isArray(data?.connectors)||!Array.isArray(data?.offers))throw new Error('canonical schema invalid');
    const access=qualifyCountryAccess(data);
    data=access.data;
    const cpos=new Map((data.cpos||[]).map(row=>[row.id,row]));
    const proofIndex={cpos,stations:new Map(data.stations.map(row=>[row.id,row])),evses:new Map(data.evses.map(row=>[row.id,row])),
      connectors:new Map(),offerCounts:new Map(),connectorsById:new Map(),connectorOfferCounts:new Map()};
    if(data.source?.id==='BE:nap_static'){
      for(const row of data.connectors){const list=proofIndex.connectors.get(row.evseId)||[];list.push(row);proofIndex.connectors.set(row.evseId,list);}
      for(const row of data.offers)proofIndex.offerCounts.set(row.scope?.evseId,(proofIndex.offerCounts.get(row.scope?.evseId)||0)+1);
    }
    if(['NL:dotnl_static','NL:totalenergies_direct_exact','FR:izivia_fast_fecamp_reviewed','FR:lidl_direct_saint_leonard_reviewed'].includes(data.source?.id)||
       ['GB:ubitricity_pcpr_direct','GB:blink_pcpr_direct','GB:allego_pcpr_direct','GB:source_ev_pcpr_direct','GB:gridserve_pcpr_direct'].includes(data.source?.id)){
      for(const row of data.connectors)proofIndex.connectorsById.set(row.id,row);
      for(const row of data.offers)proofIndex.connectorOfferCounts.set(row.scope?.connectorId,
        (proofIndex.connectorOfferCounts.get(row.scope?.connectorId)||0)+1);
    }
    if(['FR:archived_direct_exact','FR:emsp_exact','FR:bump_national_exact','FR:electra_emsp_exact','CH:swiss_integration','CH:ecarup_owner','FR:belib_stations','FR:allego_direct','FR:electric55_chain','FR:labornebleue_direct','CH:ewd_official','CH:fastned_official','FR:metropolis_official','FR:greenspot','FR:mobisdec_official'].includes(data.source?.id)){
      for(const row of data.connectors){const list=proofIndex.connectors.get(row.evseId)||[];
        list.push(row);proofIndex.connectors.set(row.evseId,list);}
    }
    const stations=new Map(data.stations.map(row=>[row.id,{row,evses:[],offers:[],pricedOffers:[]}]));
    const evses=new Map();
    for(const row of data.evses){
      const station=stations.get(row.stationId);
      if(!station)throw new Error('canonical EVSE station missing');
      const output={id:row.id,officialEvseId:row.officialEvseId||null,sourceEvseId:row.sourceEvseId||null,connectors:[]};
      station.evses.push(output);evses.set(row.id,{output,station});
    }
    for(const row of data.connectors){
      const evse=evses.get(row.evseId);
      if(!evse)throw new Error('canonical connector EVSE missing');
      evse.output.connectors.push({id:row.id,sourceConnectorId:row.sourceConnectorId||null,
        officialConnectorId:row.officialConnectorId||null,kind:row.kind||row.rawSourceFields?.kind||
          (String(row.rawSourceFields?.power_type||row.rawFacility?.powertype||'').startsWith('DC')?'DC':
            String(row.rawSourceFields?.power_type||row.rawFacility?.powertype||'').startsWith('AC')?'AC':null),
        plugType:row.plugType||null,powerKw:
          row.id==='tcc:2dde6bac333af6707bbf94de2546d5cde9240e364159875977315e8fa4c89772'&&
            evse.output.officialEvseId==='FRLDLE00007182'&&reviewedLidlProductionAnchor(evse.station.row,data)
            ?null:row.powerKw??null});
    }
    for(const offer of data.offers){
      const evse=evses.get(offer.scope?.evseId);
      if(!evse)throw new Error('canonical offer EVSE missing');
      if(access.accessOnly.has(evse.station.row.id)){
        evse.station.offers.push({...offer,calculationStatus:'not_evaluated',calculationHold:'reviewed_access_only_tariff_requires_current_proof'});
        continue;
      }
      const proved=provedLidlSaintLeonardOffer(data,offer,proofIndex)||provedIziviaFecampOffer(data,offer,proofIndex)||provedArchivedDirectProfile(data,offer,proofIndex)||provedUbitricityOffer(data,offer,proofIndex)||provedAllegoOffer(data,offer,proofIndex)||provedBelibOffer(data,offer,proofIndex)||provedSwissOffer(data,offer,proofIndex)||provedArchivedEmspOffer(data,offer,proofIndex)||provedDirectOffer(data,offer)||provedBelgiumOffer(data,offer,proofIndex)||
        provedNetherlandsOffer(data,offer,proofIndex)||provedElectroverseOffer(data,offer,proofIndex)||
        provedRawUkOcpiOffer(data,offer,proofIndex)||provedUkPcprOffer(data,offer,proofIndex)||provedBumpOffer(data,offer,proofIndex)||provedElectraOffer(data,offer,proofIndex)||provedElectric55Offer(data,offer,proofIndex)||provedBorneBleueOffer(data,offer,proofIndex)||provedReviewedSwissOffer(data,offer,proofIndex)||provedMetropolisOffer(data,offer,proofIndex)||provedQualifiedFranceOffer(data,offer,proofIndex);
      if(proved)evse.station.pricedOffers.push(proved);
      else evse.station.offers.push({...offer,calculationStatus:'not_evaluated'});
    }
    return [...stations.values()].filter(({row})=>row.publicAccessDecision!=='exclude_non_public')
      .map(({row,evses,offers,pricedOffers})=>{
      const cpo=cpos.get(row.cpoId);
      if(!cpo)throw new Error('canonical station CPO missing');
      const [latitude,longitude]=reviewedLidlProductionAnchor(row,data)?[49.74189,0.37025]:coordinates(row);
      const addressName=data.source?.id==='DE:bnetza_afir_archive'?
        [row.address?.street,row.address?.houseNumber,row.address?.city].filter(Boolean).join(' '):null;
      return{canonicalId:row.id,sourceStationId:row.sourceStationId,countryCode:row.country,
        ...(data.source?.id==='FR:emsp_exact'?{fieldPriority:{identity:0,connectors:0,rawOfferProvenance:110}}:{}),
        ...(data.source?.id==='FR:bump_national_exact'?{fieldPriority:{identity:0,connectors:0,rawOfferProvenance:110}}:{}),
        ...(['FR:izivia_fast_map','FR:izivia_fast_fecamp_reviewed','FR:lidl_direct_saint_leonard_reviewed'].includes(data.source?.id)?{fieldPriority:{identity:0,connectors:0}}:{}),
        name:row.name||row.names?.[0]?.value||addressName||row.sourceStationId,
        address:address(row),latitude,longitude,
        networkBrand:row.networkBrand||null,
        physicalOperator:{id:cpo.sourceOperatorId,name:cpo.name||cpo.sourceOperatorId},
        evses:evses.sort((a,b)=>a.id.localeCompare(b.id)),offers:pricedOffers,unparsedOffers:offers,
        provenance:[{sourceId:data.source?.id,artifactSha256:data.source?.artifactSha256,
          generatedAt:data.source?.generatedAt||null}]};
    }).sort((a,b)=>a.canonicalId.localeCompare(b.canonicalId));
  }
  return{toFragments,qualifyCountryAccess,proveLidlSaintLeonardOffer:provedLidlSaintLeonardOffer,proveIziviaFecampOffer:provedIziviaFecampOffer,proveNetherlandsOffer:provedNetherlandsOffer,proveRawUkOcpiOffer:provedRawUkOcpiOffer,proveArchivedDirectProfile:provedArchivedDirectProfile,proveUbitricityOffer:provedUbitricityOffer,proveAllegoOffer:provedAllegoOffer,proveBelibOffer:provedBelibOffer,proveBumpOffer:provedBumpOffer,proveElectraOffer:provedElectraOffer,proveArchivedEmspOffer:provedArchivedEmspOffer,proveSwissOffer:provedSwissOffer,proveElectric55Offer:provedElectric55Offer,proveBorneBleueOffer:provedBorneBleueOffer,proveReviewedSwissOffer:provedReviewedSwissOffer,proveMetropolisOffer:provedMetropolisOffer,proveQualifiedFranceOffer:provedQualifiedFranceOffer};
});
