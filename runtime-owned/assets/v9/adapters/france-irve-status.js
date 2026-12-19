(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  if(root){root.TCCV9Adapters=root.TCCV9Adapters||{};root.TCCV9Adapters.franceIrveStatus=api;}
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const text=v=>String(v==null?'':v).trim();
  const lower=v=>text(v).toLowerCase();

  function stateOf(value){
    const v=lower(value).replace(/[\s-]+/g,'_');
    if(['en_service','available','in_service','operative'].includes(v))return'available';
    if(['hors_service','out_of_service','outoforder','out_of_order','inoperative'].includes(v))return'out_of_service';
    return'unknown';
  }
  function updatedAtOf(raw,fallback){return raw?.updatedAt||raw?.last_updated||raw?.date_maj||raw?.dateMaj||raw?.horodatage||fallback||null;}
  function stationKey(raw){return text(raw?.id_station_itinerance||raw?.idStationItinerance||raw?.stationId||raw?.station_id);}
  function pdcKey(raw){return text(raw?.id_pdc_itinerance||raw?.idPdcItinerance||raw?.evseId||raw?.pdcId);}

  function normalizePayload(payload,{maxAgeMinutes=120,now=Date.now()}={}){
    const rows=Array.isArray(payload)?payload:(payload?.records||payload?.data||payload?.results||[]);
    const generatedAt=payload?.generatedAt||payload?.updatedAt||null;
    const groups=new Map();
    for(const raw of rows){
      const sid=stationKey(raw),pid=pdcKey(raw);if(!sid&&!pid)continue;
      const updatedAt=updatedAtOf(raw,generatedAt),ts=updatedAt?Date.parse(updatedAt):NaN;
      if(Number.isFinite(ts)&&Number.isFinite(maxAgeMinutes)&&maxAgeMinutes>=0&&now-ts>maxAgeMinutes*60000)continue;
      const key=sid||`pdc:${pid}`,g=groups.get(key)||{sid,pdcs:[],updatedAt:null};
      const state=stateOf(raw?.etat_pdc??raw?.etatPdc??raw?.status);
      g.pdcs.push({id:pid||null,state,updatedAt});
      if(updatedAt&&(!g.updatedAt||String(updatedAt)>String(g.updatedAt)))g.updatedAt=updatedAt;
      groups.set(key,g);
    }
    const stationFragments=[];
    for(const g of groups.values()){
      const known=g.pdcs.filter(p=>p.state!=='unknown');
      const state=known.some(p=>p.state==='available')?'available':known.length&&known.every(p=>p.state==='out_of_service')?'out_of_service':'unknown';
      const aliases=[];
      if(g.sid)aliases.push(`irve-station:${g.sid}`);
      for(const p of g.pdcs)if(p.id)aliases.push(`irve-pdc:${p.id}`);
      stationFragments.push({aliases,sourceStationId:g.sid||g.pdcs[0]?.id||'',status:{state,sourceId:'france-irve-dynamic',updatedAt:g.updatedAt,pdcs:g.pdcs},updatedAt:g.updatedAt});
    }
    return{stationFragments,metadata:{generatedAt,maxAgeMinutes,recordCount:rows.length,stationCount:stationFragments.length}};
  }

  async function jsonMaybeGzip(response){
    if(!response.ok)throw new Error(`France IRVE dynamic status unavailable (${response.status})`);
    const bytes=new Uint8Array(await response.arrayBuffer());let raw;
    if(bytes[0]===0x1f&&bytes[1]===0x8b){if(typeof DecompressionStream!=='function')throw new Error('gzip decompression unavailable');raw=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text();}
    else raw=new TextDecoder().decode(bytes);
    return JSON.parse(raw);
  }
  // Only an independently pinned registry receipt can replace the local clock.
  // Neither the raw payload nor the browser can opt itself in.
  const dated=v=>typeof v==='string'&&/(Z|[+-]\d\d:\d\d)$/i.test(v)&&Number.isFinite(Date.parse(v));
  async function daily(payload,policy,now){
    const r=policy?.lastGood;
    const unknown=reason=>({stationFragments:[],metadata:{state:'unknown',reason,
      lastGoodAt:r?.retrievedAt||null,runId:r?.runId||null}});
    if(policy?.mode!=='checked-pdc-daily-v1'||r?.source!=='FR:irve_national'||
       !Number.isSafeInteger(r.runId)||r.runId<=0||!Number.isSafeInteger(r.artifactId)||r.artifactId<=0||
       r.complete!==true||r.result!=='PASS'||r.pdcFreshnessChecked!==true||r.exactOwnershipChecked!==true||
       !dated(r.retrievedAt)||!dated(r.validUntil)||r.retrievedAt!==payload?.generatedAt||
       !Array.isArray(payload?.records)||!payload.records.length||r.rows!==payload.records.length||
       payload.country!=='FR')return unknown('unverified_receipt');
    const start=Date.parse(r.retrievedAt),end=Date.parse(r.validUntil);
    if(!(start<=now&&now<end&&end-start<=86400000))return unknown('outside_source_window');
    const bytes=new TextEncoder().encode(JSON.stringify(payload));
    const digest=Array.from(new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256',bytes)),
      n=>n.toString(16).padStart(2,'0')).join('');
    if(digest!==r.payloadSha256)return unknown('receipt_mismatch');
    const ids=new Set();
    for(const row of payload.records){
      const id=pdcKey(row);
      if(!id||ids.has(id)||!stationKey(row)||!dated(row?.horodatage)||Date.parse(row.horodatage)>start||
         !['hors_service','en_service','inconnu'].includes(row.etat_pdc))return unknown('invalid_pdc');
      ids.add(id);
    }
    const result=normalizePayload(payload,{now,maxAgeMinutes:null});
    // A partially reported site cannot inherit the state of one PDC.
    for(const fragment of result.stationFragments)fragment.status.state='unknown';
    Object.assign(result.metadata,{runId:r.runId,artifactId:r.artifactId,validUntil:r.validUntil,
      lastGoodAt:r.retrievedAt,live:false});
    return result;
  }
  function createLoader({url,fetchImpl,maxAgeMinutes=120,statusPolicy}={}){
    const f=fetchImpl||(typeof fetch==='function'?fetch.bind(globalThis):null);if(!f)throw new Error('fetch unavailable for France IRVE status adapter');
    return async function(){const r=await f(url,{cache:'no-cache'});const data=await jsonMaybeGzip(r);
      return statusPolicy===undefined?normalizePayload(data,{maxAgeMinutes}):daily(data,statusPolicy,Date.now());};
  }
  return{stateOf,normalizePayload,createLoader,jsonMaybeGzip};
});