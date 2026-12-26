// The page says which version it runs, and never keeps an old one without saying so.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { chromium } from 'playwright';
const bridge=readFileSync(new URL('../v9-production-shell/bridge.js',import.meta.url),'utf8');
const site='https://tcc.test/app/',E1='a'.repeat(64),E2='b'.repeat(64),R1='1'.repeat(40),R2='2'.repeat(40);
const browser=await chromium.launch({...(process.env.CI?{channel:'chrome'}:{}),args:['--no-sandbox']});
async function open({engine=E1,revision=R1,remote=`{revision:'${R1}'}`,origin='',known=null}={}){
  const live={engine,revision,loads:0,script:'1'};
  const context=await browser.newContext(),page=await context.newPage();
  await context.route('**/*',route=>{
    const url=route.request().url(),json=body=>route.fulfill({contentType:'application/json',headers:{'access-control-allow-origin':'*','last-modified':'Sat, 26 Dec 2026 18:32:00 GMT'},body:JSON.stringify(body)});
    if(url.includes('shell-config.json'))return json({publicDataEngine:live.engine,snapshotId:'S-'+live.engine[0]});
    if(url.endsWith('current.json'))return json({schemaVersion:1,revision:live.revision});
    if(url.endsWith('bridge.js'))return route.fulfill({contentType:'text/javascript',body:bridge});
    if(url.endsWith('engine.js'))return route.fulfill({contentType:'text/javascript',headers:{'cache-control':'max-age=600'},body:'window.engineCopy='+live.script});
    if(route.request().isNavigationRequest())live.loads++;
    return route.fulfill({contentType:'text/html',body:`<!doctype html><meta charset="utf-8"><base href="${site}"><body><input id="simOrigin" value="${origin}"><div id="results"></div><button id="other">x</button><footer id="v9BaseUpdates"></footer>
      <script>${known?`if(!localStorage.tccV9Engine)localStorage.tccV9Engine='${known}';`:''}</script><script src="engine.js"></script><script src="v9-production-shell/bridge.js"></script>
      <script>window.watch=TCCV9ProductionShell.installVersionWatch(window,{publicDataEngine:'${E1}',snapshotId:'S-a'},Promise.resolve(${remote}));</script></body>`});
  });
  await page.goto(site);
  const state=async()=>{await page.waitForTimeout(500);return page.evaluate(()=>({line:document.getElementById('v9Version').textContent,banner:document.getElementById('v9VersionBanner').hidden?null:document.querySelector('#v9VersionBanner span').textContent}));};
  return{page,live,state};
}
try{
  let t=await open(),s=await t.state();
  assert.match(s.line,/^✓ TCC est à jour · page publiée le 26\/12\/2026.*19:32/u);assert.equal(s.banner,null);assert.equal(t.live.loads,1);
  t=await open({revision:R2});s=await t.state();
  assert.match(s.banner,/prix plus récents/u);assert.equal(t.live.loads,1,'new data never reloads by itself');
  await t.page.click('#v9VersionBanner button');await t.page.waitForTimeout(500);assert.equal(t.live.loads,2,'the button reloads');
  t=await open({remote:'null'});s=await t.state();assert.match(s.banner,/enregistrés dans la page/u);
  t=await open({engine:E2,origin:'Lyon'});s=await t.state();
  assert.match(s.banner,/nouvelle version/u);assert.equal(t.live.loads,1,'a form being filled is never lost');
  t=await open({engine:E2});s=await t.state();
  assert.equal(t.live.loads,2,'an unused page reloads once, not in a loop');assert.match(s.banner,/nouvelle version/u);
  t=await open({known:E2});s=await t.state();
  assert.equal(t.live.loads,1,'identical engine files need no reload');assert.match(s.line,/à jour/u);
  console.log('Version watch OK');
}finally{await browser.close();}
