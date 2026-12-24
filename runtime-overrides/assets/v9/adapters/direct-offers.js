(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root){root.TCCV9Adapters=root.TCCV9Adapters||{};root.TCCV9Adapters.directOffers=api;}
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const text=v=>String(v==null?'':v).trim();
  // Same result as a JSON round trip for the plain JSON data handled here, without serializing every offer to text.
  // Anything else (class instance, toJSON, own __proto__ key) keeps the original round trip.
  const viaJson=v=>{const encoded=JSON.stringify(v);return encoded===undefined?undefined:JSON.parse(encoded);};
  function copy(v){
    switch(typeof v){
      case'string':case'boolean':return v;
      case'number':return Number.isFinite(v)?v+0:null;
      case'object':break;
      default:return viaJson(v);
    }
    if(v===null)return null;
    if(Array.isArray(v)){
      const out=new Array(v.length);
      for(let i=0;i<v.length;i++){const item=copy(v[i]);out[i]=item===undefined?null:item;}
      return out;
    }
    const proto=Object.getPrototypeOf(v);
    if((proto!==Object.prototype&&proto!==null)||typeof v.toJSON==='function')return viaJson(v);
    const out={};
    for(const key of Object.keys(v)){
      if(key==='__proto__')return viaJson(v);
      const item=copy(v[key]);if(item!==undefined)out[key]=item;
    }
    return out;
  }
  const clone=v=>v==null?v:copy(v);
  const normOperator=v=>text(v).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'');
  const operatorIds=raw=>[...new Set((raw.operatorIds||raw.operatorAliases||[]).map(normOperator).filter(Boolean))];
  const networkIds=raw=>[...new Set((raw.networkIds||raw.networkAliases||[]).map(normOperator).filter(Boolean))];
  const countries=(raw,country)=>[...new Set([...(raw.countries||[]).map(c=>text(c).toUpperCase()),text(country).toUpperCase()].filter(Boolean))];
  const connectorKinds=raw=>[...new Set([...(raw.connectorKinds||[]),...(raw.kind&&['AC','DC'].includes(text(raw.kind).toUpperCase())?[raw.kind]:[])].map(v=>text(v).toUpperCase()).filter(Boolean))];
  const ids=(...values)=>[...new Set(values.flat().map(text).filter(Boolean))];
  function evseIdentityVariants(...values){
    const out=[];
    for(const raw of ids(...values)){
      out.push(raw);
      const compact=raw.toUpperCase().replace(/[^A-Z0-9]/g,'');
      if(compact&&compact!==raw)out.push(compact);
    }
    return[...new Set(out)];
  }

  function pricing(raw){
    if(raw.pricing&&typeof raw.pricing==='object')return clone(raw.pricing);
    if(raw.pricePerKwh!=null)return{type:'kwh',pricePerKwh:Number(raw.pricePerKwh||0)};
    return{type:'unknown'};
  }
  function offerPrice(raw,country){
    const rules=pricing(raw),currency=text(raw.currency||raw.pricing?.currency||'EUR').toUpperCase();
    const metadata=raw.metadata||{},fx=Number(metadata.fxChfPerEur);
    if(country!=='CH'||currency!=='EUR'||metadata.originalCurrency!=='CHF'||
      !Number.isFinite(fx)||fx<=0||!/^\d{4}-\d{2}-\d{2}$/.test(metadata.fxDate||'')||rules.type!=='rules')
      return{currency,pricing:rules};
    // The historical Swiss compiler divided these native amounts by this rate.
    // Restore the source currency before the runtime compares other currencies.
    const rates=['pricePerKwh','pricePerMinute','sessionFeeEur','connectedTimePerMinuteAfterFreeEur'];
    const knownFields=new Set(['scope','connectedTimeFreeMinutes',...rates]);
    if(!Array.isArray(rules.rules)||!rules.rules.length||rules.rules.some(rule=>
      Object.keys(rule).some(field=>!knownFields.has(field))||rates.some(key=>
        Object.hasOwn(rule,key)&&!Number.isFinite(rule[key]))))return{currency,pricing:rules};
    for(const rule of rules.rules){
      for(const field of rates)if(Object.hasOwn(rule,field))rule[field]=Math.round(rule[field]*fx*1e6)/1e6;
    }
    return{currency:'CHF',pricing:rules};
  }

  function common(raw,country){
    const physicalOnly=raw.directOperatorOnly===true;
    const exactEvses=evseIdentityVariants(raw.evseIds||[],raw.evseId,raw.idPdcItinerance,raw.id_pdc_itinerance);
    const exactEvseScope=exactEvses.length>0&&text(raw.verifiedScope).toLowerCase()==='exact_evse';
    return{
      id:text(raw.id||raw.selectionId),provider:text(raw.provider),
      operatorIds:operatorIds(raw),operatorAliases:Array.isArray(raw.operatorAliases)?clone(raw.operatorAliases):[],
      networkIds:physicalOnly?[]:networkIds(raw),networkAliases:physicalOnly?[]:(Array.isArray(raw.networkAliases)?clone(raw.networkAliases):[]),
      stationIds:ids(raw.stationIds||[],raw.stationId,raw.sourceStationId),
      evseIds:exactEvses,
      connectorKinds:connectorKinds(raw),countries:countries(raw,country),
      ...offerPrice(raw,country),
      validFrom:text(raw.validFrom)||null,validThrough:text(raw.validThrough)||null,validityBasis:text(raw.validityBasis)||null,
      minPowerKw:exactEvseScope?undefined:(raw.minPowerKw==null?undefined:raw.minPowerKw),maxPowerKw:exactEvseScope?undefined:(raw.maxPowerKw==null?undefined:raw.maxPowerKw),
      directOperatorOnly:physicalOnly,priority:Number(raw.priority??95),sourceId:text(raw.sourceId||raw.source)||'direct-offers',
      metadata:{source:raw.source||null,note:raw.note||null,monthlyFeeEur:raw.monthlyFeeEur??null,monthlyFeeLabel:raw.monthlyFeeLabel||null,annualFeeEur:raw.annualFeeEur??null,promotionEnd:raw.monthlyFeePromotionEnd||null,defaultSelected:raw.defaultSelected===true,runtime:raw.runtime||null,customerProfile:raw.customerProfile||null,parkingPolicy:clone(raw.parkingPolicy)||null,verifiedScope:raw.verifiedScope||null,exactEvsePowerConstraintSuppressed:exactEvseScope,...(clone(raw.metadata)||{})}
    };
  }

  function directRule(raw,country){return{...common(raw,country),kind:'direct',offerKind:'direct',subscriptionId:null};}
  function subscriptionRule(raw,country){return{...common(raw,country),kind:'subscription',offerKind:'subscription',subscriptionId:text(raw.selectionId||raw.id),priority:Number(raw.priority??100)};}
  function emspRule(raw,country){return{...common(raw,country),kind:'emsp',offerKind:'emsp',subscriptionId:null,directOperatorOnly:false,priority:Number(raw.priority??80)};}
  function normalizePayload(payload){
    const country=text(payload?.country).toUpperCase();if(!country)throw new Error('direct offer payload country missing');
    const direct=payload?.directOffers||payload?.operatorOffers||[],subscriptions=payload?.subscriptionOffers||payload?.subscriptions||[],emsp=payload?.emspOffers||[];
    return{offerRules:[...direct.map(x=>directRule(x,country)),...subscriptions.map(x=>subscriptionRule(x,country)),...emsp.map(x=>emspRule(x,country))],metadata:{schemaVersion:payload?.schemaVersion||1,country,generatedAt:payload?.generatedAt||null,policy:payload?.policy||{},mode:payload?.mode||null}};
  }
  function createLoader({url,fetchImpl}={}){
    const f=fetchImpl||(typeof fetch==='function'?fetch.bind(globalThis):null);if(!f)throw new Error('fetch unavailable for direct offer adapter');let promise=null;
    return async function(){if(!promise)promise=f(url,{cache:'no-cache'}).then(r=>{if(!r.ok)throw new Error(`direct offers unavailable (${r.status})`);return r.json();}).then(normalizePayload).catch(e=>{promise=null;throw e;});return promise;};
  }
  return{directRule,subscriptionRule,emspRule,normalizePayload,evseIdentityVariants,createLoader};
});
