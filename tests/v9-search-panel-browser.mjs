// The search panel on a phone, a small phone and a desktop: nothing cut, nothing hidden, exact position kept behind the address.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {createRequire} from 'node:module';
import {chromium} from 'playwright';
const {addressLabel}=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
assert.equal(addressLabel({road:'Freilagerstrasse',house_number:'57',postcode:'8047',city:'Zürich',country_code:'ch'}),'Freilagerstrasse 57, 8047 Zürich');
assert.equal(addressLabel({postcode:'28013',city:'Madrid',country_code:'es'}),'28013 Madrid');
assert.equal(addressLabel({country_code:'fr'}),null);
const field=(id,label,extra='type="text"')=>`<div><label>${label}</label><input id="${id}" ${extra}></div>`;
const html=`<!doctype html><html lang="fr"><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>
 body{margin:0;background:#0b0b0c;color:#eee;font:16px system-ui}header,main{padding:12px}.panel{display:none}.panel.active{display:block}
 .card{background:#1a1a1d;border:1px solid #2c2c31;border-radius:18px;padding:16px;margin:12px 0}.box{background:#111;border:1px solid #2c2c31;border-radius:14px;padding:12px}
 .grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.full{grid-column:1/-1}.small{font-size:13px;color:#aaa}
 input,select{width:100%;padding:12px;border:1px solid #333;border-radius:14px;background:#0f0f11;color:#fff}button{width:100%;padding:12px;border-radius:14px;font-weight:700;border:1px solid #333;background:#111;color:#fff}
 </style></head><body><header><h1>TCC</h1><nav><button data-tab="compare" class="active">Comparer</button></nav></header><main><section id="compare" class="panel active"><div class="card"><div class="grid">
 <div class="full"><label>Adresse de départ</label><input id="simOrigin"><button onclick="saveDefaultOrigin()">Enregistrer cette adresse comme départ par défaut</button></div>
 <div><label>Distance maximale depuis le départ (km)</label><input id="simMaxDistance" type="number" value="5"><div class="small">Laisse vide ou saisis 0 pour ne pas appliquer de limite.</div></div>
 ${field('simNow','Batterie actuelle (%)','type="number" value="20"')}${field('simTarget','Objectif (%)','type="number" value="80"')}
 ${field('simDate','Date','type="date" value="2026-12-28"')}${field('simTime','Heure','type="time" value="00:04"')}${field('simUnplugTime','Débranchement','type="time"')}
 <div><label>Conditions</label><select id="simCondition"><option value="normal">Normales</option></select></div><div><label>Profil</label><select id="simProfile"><option value="realistic">Réaliste</option></select></div>
 <div class="full"><label>Réseau</label><select id="simOperatorFilter"><option value="all">Tous</option><option value="tesla">Tesla</option><option value="lidl">Lidl</option><option value="electra">Electra</option></select></div>
 <div><label>Classement</label><select id="simRanking"><option value="balanced">50/50</option><option value="price">Prix</option></select></div></div>
 <button id="routeButton" class="secondary">Recalculer les 20 meilleures bornes</button><button class="primary" onclick="compare()">Simuler</button><div id="routeStatus" class="small"></div></div><div id="results"></div></section></main></body></html>`;
const browser=await chromium.launch({...(process.env.TCC_CHROME?{}:{channel:'chrome'}),headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
await mkdir('artifacts',{recursive:true});
try{
  for(const [name,width,height] of [['phone',390,844],['small',320,640],['desktop',1280,900]]){
    const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:2,locale:'fr-FR',permissions:['geolocation'],geolocation:{latitude:48.806103,longitude:2.053878}});
    const page=await context.newPage(),errors=[];page.on('pageerror',error=>errors.push(error.message));
    let asked=null,found=[];
    let answer={address:{house_number:'12',road:'Rue Gabriel Péri',postcode:'78210',town:'Saint-Cyr-l’École',country_code:'fr'}};
    await page.route('**/*',route=>{const url=route.request().url();
      if(url.startsWith('https://nominatim.openstreetmap.org/search')){asked=url;return found?route.fulfill({json:found,headers:{'access-control-allow-origin':'*'}}):route.abort();}
      if(url.startsWith('https://nominatim.openstreetmap.org/reverse'))return answer?route.fulfill({json:answer,headers:{'access-control-allow-origin':'*'}}):route.abort();
      return url==='https://tcc.test/'?route.fulfill({contentType:'text/html; charset=utf-8',body:html}):route.abort();});
    await page.goto('https://tcc.test/');
    await page.addScriptTag({path:fileURLToPath(new URL('../v9-production-shell/bridge.js',import.meta.url))});
    await page.evaluate(()=>{
      const ui=window.TCCV9ProductionShell;window.compare=()=>{window.runs=(window.runs||0)+1;};
      ui.installV9MobileLayout(window);ui.installCurrentPositionButton(window);ui.installPowerTypeFilter(window);ui.installRankingOption(window,{mode:'candidate'});
      ui.installProgressiveSearchForm(window);ui.installFloatingNavigation(window);ui.installOperatorMultiSelect(window);
      ui.renderSubscriptionSelector(window,[{id:'a',label:'Fastned Gold',provider:'Fastned',monthlyFeeEur:11.99}],'FR',[]);
      document.getElementById('results').innerHTML='<div style="height:4500px">Résultats</div>';
    });
    await page.screenshot({path:`artifacts/search-${name}.png`,fullPage:true});
    const cut=await page.evaluate(()=>[...document.querySelectorAll('#compare .v9-search :is(button,summary,label,b,select),#compare .v9-run')]
      .filter(el=>el.offsetWidth&&(el.scrollWidth>el.clientWidth+1||el.getBoundingClientRect().right>innerWidth)).map(el=>el.id||el.textContent.trim()||el.className));
    assert.deepEqual(cut,[],name+': cut text');
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,name+': no sideways scroll');
    const small=await page.evaluate(()=>[...document.querySelectorAll('#compare .v9-search :is(input,select):not([type=checkbox]):not([type=range])')].filter(el=>parseFloat(getComputedStyle(el).fontSize)<16).map(el=>el.id));
    assert.deepEqual(small,[],name+': a field under 16 px makes the iPhone zoom in');
    assert.equal(await page.locator('#v9FloatingNavigation').isVisible(),false,name+': no floating button over the form');
    assert.equal(await page.locator('.v9-run').evaluate(el=>{const r=el.getBoundingClientRect();return r.bottom<=innerHeight&&r.top>=0;}),true,name+': the main button is on the first screen');

    await page.locator('.v9-segments button[data-v9-km="25"]').click();
    assert.equal(await page.locator('#simMaxDistance').inputValue(),'25');
    assert.equal(await page.locator('.v9-segments button[aria-pressed=true]').textContent(),'25');
    await page.locator('#simNow').fill('35');
    const slider=page.locator('.v9-battery-slider input');
    assert.equal(await slider.nth(0).inputValue(),'35');
    await slider.nth(1).evaluate(el=>{el.value='30';el.dispatchEvent(new Event('input',{bubbles:true}));});
    assert.equal(await page.locator('#simTarget').inputValue(),'40','the goal stays above the current level');
    await page.locator('#simPowerDc').check();await page.locator('#simMinPowerKw').fill('100');
    assert.equal(await page.locator('.v9-power-hint').textContent(),'DC seulement · dès 100 kW');
    await page.locator('#v9OperatorDropdown > summary').click();
    await page.locator('.v9-operator-choices label',{hasText:'Lidl'}).click();
    const read=()=>page.evaluate(()=>window.TCCV9ProductionShell.readInputs(window));
    const seen=await read();
    assert.deepEqual([seen.radiusKm,seen.startSoc,seen.targetSoc,seen.connectorKinds,seen.minPowerKw,seen.operatorIds,seen.includeCongestionFees??true],[25,35,40,['DC'],100,['lidl'],true]);
    assert.equal(await page.locator('#v9ActiveNetworkFilter').textContent(),'1 réseau sélectionné');
    await page.locator('.v9-filter-group > summary').click();
    for(const id of ['simDate','simTime','simUnplugTime','simCondition','simProfile','v9GlobalCongestion'])assert.equal(await page.locator('#'+id).isVisible(),true,id);
    await page.screenshot({path:`artifacts/search-${name}-open.png`,fullPage:true});

    await page.locator('#v9UseCurrentPosition').click();
    await page.waitForFunction(()=>document.getElementById('v9OriginNote').textContent.startsWith('Recherche'));
    assert.equal(await page.locator('#simOrigin').inputValue(),'12 Rue Gabriel Péri, 78210 Saint-Cyr-l’École');
    let origin=await read();
    assert.deepEqual([origin.originText,origin.originLabel],['48.806103, 2.053878','12 Rue Gabriel Péri, 78210 Saint-Cyr-l’École'],'the search keeps the exact position');
    await page.locator('#simOrigin').fill('Versailles');
    origin=await read();assert.deepEqual([origin.originText,origin.originLabel],['Versailles',null]);
    answer=null;await page.locator('#v9UseCurrentPosition').click();
    await page.waitForFunction(()=>document.getElementById('v9OriginNote').textContent.startsWith('Adresse introuvable'));
    assert.equal((await read()).originText,'48.806103, 2.053878','without an address the position still works');
    await page.locator('#simOrigin').press('Enter');
    assert.equal(await page.evaluate(()=>window.runs),1,'the keyboard search key starts the search');

    // A postal code alone is searched in the covered countries only, and never guessed between two of them.
    const locate=value=>page.evaluate(async value=>{document.getElementById('simOrigin').value=value;const ui=window.TCCV9ProductionShell,input=ui.readInputs(window),go=await ui.locatePostalCode(window,input);
      return{go,text:input.originText,label:input.originLabel,note:document.getElementById('v9OriginNote').textContent};},value);
    const at=(country_code,country,town,lat,lon)=>({lat,lon,address:{country_code,country,town,postcode:'x'}});
    found=[at('fr','France','Saint-Cyr-l’École','48.8063466','2.0655719')];
    assert.deepEqual(await locate('78210'),{go:true,text:'48.806347, 2.065572',label:'78210 Saint-Cyr-l’École, France',note:'Départ : 78210 Saint-Cyr-l’École, France'});
    assert.match(asked,/countrycodes=fr,de,it,es,ch,be,nl,gb,ma,lu,pt&postalcode=78210$/);
    found=[at('ma','Maroc','Rabat','34.02','-6.84'),at('de','Allemagne','Berlin','52.53','13.38'),at('de','Allemagne','Berlin','52.54','13.39')];
    assert.equal((await locate('10115')).go,false);
    assert.deepEqual(await page.locator('.v9-origin-choices button').allTextContents(),['10115 Berlin, Allemagne','10115 Rabat, Maroc']);
    await page.screenshot({path:`artifacts/search-${name}-postal.png`});
    const before=await page.evaluate(()=>window.runs);
    await page.locator('.v9-origin-choices button').first().click();
    const chosen=await read();
    assert.deepEqual([chosen.originText,chosen.originLabel,await page.evaluate(()=>window.runs)],['52.530000, 13.380000','10115 Berlin, Allemagne',before+1]);
    found=[];assert.deepEqual([(await locate('99999')).go,/introuvable dans les 11 pays couverts \(France, Allemagne/.test((await locate('99999')).note)],[false,true]);
    found=null;assert.match((await locate('75001')).note,/n’a pas pu être recherché/);
    asked=null;assert.deepEqual([(await locate('78210 Saint-Cyr')).go,(await locate('Versailles')).go,asked],[true,true,null],'other addresses keep their search');
    await page.locator('#simOrigin').fill('78210');
    assert.equal(await page.locator('#v9OriginNote').textContent(),'Un code postal seul est cherché dans les 11 pays couverts (France, Allemagne, Italie, Espagne, Suisse, Belgique, Pays-Bas, Royaume-Uni, Maroc, Luxembourg, Portugal).');
    await page.screenshot({path:`artifacts/search-${name}-scope.png`});
    await page.locator('#simOrigin').fill('Versailles');assert.equal(await page.locator('#v9OriginNote').textContent(),'');

    await page.evaluate(()=>scrollTo(0,3000));await page.waitForTimeout(120);
    await page.evaluate(()=>scrollTo(0,2800));await page.waitForTimeout(350);
    assert.equal(await page.locator('#v9JumpFilters').isVisible(),true,name+': back on the way up');
    assert.match(await page.locator('#v9JumpFilters').textContent(),/^Filtres · 25 km · 35 → 40 %$/u);
    await page.screenshot({path:`artifacts/search-${name}-list.png`});
    await page.evaluate(()=>scrollTo(0,3100));await page.waitForTimeout(350);
    assert.equal(await page.locator('#v9FloatingNavigation').isVisible(),false,name+': out of the way while reading');
    // The button shows the search running, then leads to the results it asked for.
    await page.evaluate(()=>{window.scrollTo(0,0);document.getElementById('results').innerHTML='<div class="v9-result-card" style="height:3000px">Station</div>';document.querySelector('.v9-run').click();window.TCCV9ProductionShell.markSearch(window,true);});
    assert.equal(await page.locator('.v9-run').getAttribute('aria-busy'),'true');
    await page.evaluate(()=>window.TCCV9ProductionShell.markSearch(window,false));await page.waitForTimeout(900);
    assert.equal(await page.locator('.v9-run').getAttribute('aria-busy'),null);
    assert.ok(Math.abs(await page.locator('#results').evaluate(el=>el.getBoundingClientRect().top))<60,name+': the results come into view');
    assert.deepEqual(errors,[]);
    await context.close();
  }
}finally{await browser.close();}
console.log('V9 search panel browser OK');
