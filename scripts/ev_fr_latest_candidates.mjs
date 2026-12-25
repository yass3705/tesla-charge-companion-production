// Read-only: newest verified Electroverse France tariffs from the Data Lab national journal, with the national
// links of ev_fr_linked_rules.mjs. Same journal inspection, tariff compiler and registry table as the native path.
// usage: node ev_fr_latest_candidates.mjs <workspace> <static.json.gz> <out.json.gz>   (or --view <cached view>)
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {join,resolve} from 'node:path';
import {gunzipSync,gzipSync} from 'node:zlib';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import {link,register} from './ev_fr_linked_rules.mjs';
const sha=x=>createHash('sha256').update(x).digest('hex'),WEEK=7*864e5;
const LAB='repos/yass3705/tesla-charge-companion-data-lab';
const COMPILER_BLOB='8fe74fa21e109faa69db98392bfeab8cb2ef8ef1';

export function candidates(view,{staticBytes,qualifyGrid,compiler,operatorAlias,now}){
  const tariffs=[],index=new Map(),units=[],reasons={};
  const priced=(connector,observedAt)=>{
    // A record older than a week is still compiled, but the publisher only keeps it when it was already served.
    const at=Math.min(now,Date.parse(observedAt)+WEEK);
    const q=qualifyGrid({id:'X',point:{id:'X'},connector,source:{observedAt,status:'AVAILABLE'}},{compiler,now:at});
    if(!q.ok){reasons[q.reason]=(reasons[q.reason]??0)+1;return null;}
    const text=JSON.stringify(q.offer.pricing);
    if(!index.has(text)){index.set(text,tariffs.length);tariffs.push(q.offer.pricing);}
    return index.get(text);
  };
  const sites=[];
  for(const v of view.verified){
    // inherited-v1: the first verified lots of 22 December. They are never a lot of the native path, only the latest known price.
    if(!['native-v2','prior-v2','inherited-v1'].includes(v.origin)||!(Date.parse(v.observedAt)<=now))continue;
    const d=v.detail;if(d.countryCode&&d.countryCode!=='FR')continue;
    const site={id:String(v.id),name:d.name,operator:d.operator?.name??'',city:d.city??'',lat:d.coordinates?.latitude,lon:d.coordinates?.longitude,
      observedAt:v.observedAt,receipt:v.nativeReceipt,units:[]};
    for(const {node:u} of d.evses.edges){
      const plugs=u.connectors.edges.map(({node:c})=>({pk:String(c.pk),standard:c.standard?.name,power:c.kilowatts,price:priced(c,v.observedAt)}));
      site.units.push({pk:String(u.pk),reference:u.physicalReference,status:u.status,plugs});
      units.push([String(u.pk),site.id,v.observedAt,v.nativeReceipt,plugs.map(p=>[p.pk,p.standard??null,p.price])]);
    }
    if(Number.isFinite(site.lat)&&Number.isFinite(site.lon))sites.push(site);
  }
  const reg=register(JSON.parse(gunzipSync(staticBytes)));
  const registered=(source,national,prefix)=>operatorAlias(source,national,[prefix+'E1'])!==null;
  const {links,held,confirmedPairs,network}=link({reg,sites,registered});
  const count={};for(const l of links)count[l.rule]=(count[l.rule]??0)+1;
  return {schema:'tcc/ev-fr-latest-candidates/v1',publication:false,generation:view.generation,journal:view.journalCommit,chain:view.chain,
    lastRun:String(view.lastRun),staticSha256:sha(staticBytes),tariffs,units,links,
    positions:Object.fromEntries(sites.map(x=>[x.id,[x.lat,x.lon]])),
    report:{sites:sites.length,units:units.length,tariffs:tariffs.length,links:count,held,confirmedPairs,network:Object.fromEntries(Object.entries(network).map(([k,i])=>[k,tariffs[i].rules.map(r=>r.pricePerKwh)])),priceHeld:reasons}};
}

const api=path=>JSON.parse(execFileSync('gh',['api',path],{encoding:'utf8',maxBuffer:2**28}));
const git=(cwd,...a)=>execFileSync('git',['-C',cwd,...a],{encoding:'utf8',maxBuffer:2**28}).trim();
async function nationalView(root,code){
  const source=await import(pathToFileURL(join(code,'ev_fr_national_tcc_source.mjs')).href);
  const issuerRoot=join(root,'issuer'),config=JSON.parse(fs.readFileSync(join(issuerRoot,'config/ev-fr-national-tcc-admission-v2.json'))),known=new Map();
  for(let page=1;page<=20;page++){
    const rows=api(`${LAB}/actions/workflows/${config.workflowId}/runs?per_page=100&page=${page}`).workflow_runs;
    for(const r of rows)if(r.status==='completed'&&r.run_attempt===1)known.set(String(r.id),r);
    if(rows.length<100)break;
  }
  const run=id=>known.get(String(id))??api(`${LAB}/actions/runs/${id}`),jobs=id=>api(`${LAB}/actions/runs/${id}/jobs?per_page=100`);
  const inspect=async journal=>{
    git(journal,'checkout','-q','--detach','HEAD');
    const admission=source.loadAdmission({issuerRoot,journalRoot:journal});
    // Newest durable verified event whose own run has finished: an event still in flight is never read.
    let commit=null;
    for(const c of git(journal,'rev-list','--first-parent','HEAD').split('\n')){
      const head=JSON.parse(git(journal,'show',c+':head.json'));
      if(head.event!=='verified'||!(head.sequence>0))continue;
      const id=JSON.parse(git(journal,'show',c+':'+head.eventFile)).run,found=run(id);
      try{source.officialRun(found,{id,workflowId:admission.workflowId,workflowHead:source.epochAt(admission,head.sequence).workflowHead,
        jobsProof:found.conclusion==='failure'?jobs(id):undefined});commit=c;break;}catch{}
    }
    if(!commit)return null;
    git(journal,'checkout','-q','--detach',commit);
    const inventoryRoot=journal+'-inventory',inventoryCommit=admission.inventoryCommit;assert(/^[a-f0-9]{40}$/.test(inventoryCommit));
    fs.mkdirSync(inventoryRoot);git(inventoryRoot,'init','-q');
    git(inventoryRoot,'fetch','-q','--depth=1','--no-tags',git(journal,'remote','get-url','origin'),inventoryCommit);
    git(inventoryRoot,'checkout','-q','--detach',inventoryCommit);
    return source.inspectNational({root:journal,commit,inventoryRoot,inventoryCommit,admission,fetchOfficialRun:run,fetchOfficialJobs:jobs});
  };
  // The current generation reads every site again: until it is finished, the previous one completes the picture.
  const generations=fs.readdirSync(root).filter(x=>/^fr-live-national-\d{8}-\d{2}$/.test(x)).sort().reverse(),views=[];
  for(const g of generations){const view=await inspect(join(root,g));if(view)views.push(view);if(views.length===2)break;}
  assert(views.length,'No verified national event');
  return views[1]?source.withPrior(views[0],views[1]):views[0];
}
if(process.argv[1]&&pathToFileURL(resolve(process.argv[1])).href===import.meta.url){
  const [root,staticFile,out,,cached]=process.argv.slice(2),code=join(resolve(root),'code'),load=f=>import(pathToFileURL(join(code,f)).href);
  const {qualifyGrid,publishedCompiler}=await load('ev_fr_pricing_qualification.mjs'),{operatorAlias}=await load('ev_fr_national_operator_alias.mjs');
  const file=join(code,'price-compiler-source.mjs'),text=fs.readFileSync(file,'utf8'),now=Date.now();
  assert.equal(git(code,'hash-object','--no-filters',file),COMPILER_BLOB);
  const compiler=await publishedCompiler(text,sha(text),new Date(now).toISOString().slice(0,10));
  const view=cached?(await import('node:v8')).deserialize(fs.readFileSync(cached)).view:await nationalView(resolve(root),code);
  assert(view.admittedSource===true&&view.fixture===false&&view.publication===false);
  const result=candidates(view,{staticBytes:fs.readFileSync(staticFile),qualifyGrid,compiler,operatorAlias,now});
  fs.writeFileSync(out,gzipSync(JSON.stringify(result)));
  console.log(JSON.stringify({generation:result.generation,journal:result.journal,...result.report}));
}
