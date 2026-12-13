(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root){root.TCCV9Adapters=root.TCCV9Adapters||{};root.TCCV9Adapters.teslaJson=api;}
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const text=v=>String(v==null?'':v).trim();
  const clone=v=>v==null?v:JSON.parse(JSON.stringify(v));

  function configRows(raw){
    if(Array.isArray(raw?.chargingConfigurations)&&raw.chargingConfigurations.length)return raw.chargingConfigurations;
    return [{id:`${raw?.id||'tesla'}:default`,label:'Tesla',kind:raw?.kind||'DC',powerKw:Number(raw?.powerKw||0),stalls:Number(raw?.stalls||0),pricing:raw?.pricing||null}];
  }
  function pricingCurrency(pricing){
    const currencies=[...new Set((pricing?.rules||[]).map(rule=>text(rule?.currency).toUpperCase()).filter(Boolean))];
    return currencies.length===1?currencies[0]:null;
  }
  function configurationPricing(config,raw){
    const pricing=clone(config?.pricing||raw?.pricing);
    const books=raw?.teslaRawPricebooks;
    const book=Array.isArray(books)&&books.length===1?books[0]:null;
    if(!book||book.uom!=='min'||book.isTou!==false||book.rateBase!==0)return pricing;
    for(const rule of pricing?.rules||[]){
      if(rule?.billing!=='powerMinute'||rule.scope!=='allDay'||rule.currency!==book.currencyCode)continue;
      const bands=rule.powerBands;
      if(!Array.isArray(bands)||bands.length!==4||!bands.every((band,i)=>band.ratePerMinute===book[`rateMinTier${i+1}`]))continue;
      // The publisher's minute book has four rate tiers and no flat charge.
      // Some legacy normalized records also copied the fourth tier to connectionFee.
      if(rule.connectionFee===book.rateMinTier4)delete rule.connectionFee;
    }
    return pricing;
  }
  function potentialCongestionFee(raw,currency){
    const amount=Number(raw?.teslaCongestionFeePerMinute);
    if(!Number.isFinite(amount)||amount<=0)return null;
    // A site-level amount does not prove that the site is busy for a session.
    // Keep the evidence separate from the billable pricing rules.
    return {amountPerMinute:amount,currency:currency||null,
      condition:'busy_site_and_soc_threshold_or_session_ended',conditionVerified:false,
      sourceField:'teslaCongestionFeePerMinute'};
  }

  function normalizeStation(raw){
    if(!raw||!text(raw.id))return null;
    const configs=configRows(raw),evses=[],offers=[];
    for(const [index,cfg] of configs.entries()){
      const evseId=text(cfg?.id)||`${raw.id}:cfg:${index}`;
      evses.push({
        id:evseId,
        label:text(cfg?.label)||'Tesla',
        stalls:Number(cfg?.stalls||raw?.stalls||0),
        connectors:[{id:`${evseId}:connector`,kind:text(cfg?.kind||raw?.kind||'DC').toUpperCase(),powerKw:Number(cfg?.powerKw||raw?.powerKw||0)}]
      });
      if(cfg?.pricing||raw?.pricing){
        const pricing=configurationPricing(cfg,raw),currency=pricingCurrency(pricing),potentialFee=potentialCongestionFee(raw,currency);
        offers.push({
        id:`tesla-direct:${evseId}`,
        provider:'Tesla',kind:'direct',subscriptionId:null,countries:[text(raw?.countryCode).toUpperCase()||'*'],currency:currency||'EUR',
        evseIds:[evseId],pricing,priority:100,
        metadata:{source:'Tesla canonical catalogue',timeZone:raw.timeZone||({
          NL:'Europe/Amsterdam',BE:'Europe/Brussels',DE:'Europe/Berlin',GB:'Europe/London',
          CH:'Europe/Zurich',IT:'Europe/Rome',MA:'Africa/Casablanca',
          ES:raw.latitude>=27&&raw.latitude<=30&&raw.longitude<=-13?'Atlantic/Canary':raw.latitude>=35?'Europe/Madrid':null
        })[raw.countryCode]||null,sourceUpdatedAt:raw.lastUpdated||null,
          ...(potentialFee?{potentialCongestionFee:potentialFee}:{}),
          ...(currency?{}:{incompletePricingReason:'tesla_source_currency_ambiguous'})}
      });
      }
    }
    return{
      canonicalId:text(raw.id),
      aliases:[`tesla:${text(raw.id)}`],
      sourceStationId:text(raw.id),
      countryCode:text(raw.countryCode).toUpperCase(),
      name:text(raw.name)||'Tesla Supercharger',address:text(raw.address),
      latitude:Number(raw.latitude),longitude:Number(raw.longitude),
      physicalOperator:{id:'tesla',name:'Tesla'},networkBrand:'Tesla Supercharger',
      evses,access:clone(raw.access)||null,
      status:{state:raw.temporarilyUnavailable===true?'out_of_service':'available',updatedAt:raw.lastUpdated||null,sourceId:'tesla-global'},
      offers,updatedAt:raw.lastUpdated||null,
      mapsUrl:text(raw.mapsUrl)||null,teslaUrl:text(raw.teslaUrl)||null,
      legacy:{source:raw.source||'teslaSupercharger'}
    };
  }

  function normalizePayload(payload){return (Array.isArray(payload)?payload:payload?.stations||[]).map(normalizeStation).filter(Boolean);}

  function createLoader({url='data/tesla_stations.json',fetchImpl}={}){
    const f=fetchImpl||(typeof fetch==='function'?fetch.bind(globalThis):null);let promise=null;
    if(!f)throw new Error('fetch unavailable for Tesla adapter');
    return async function(){
      if(!promise)promise=f(url,{cache:'no-cache'}).then(r=>{if(!r.ok)throw new Error(`Tesla catalogue unavailable (${r.status})`);return r.json();}).then(normalizePayload).catch(err=>{promise=null;throw err;});
      return promise;
    };
  }

  return{normalizeStation,normalizePayload,createLoader,pricingCurrency,potentialCongestionFee};
});
