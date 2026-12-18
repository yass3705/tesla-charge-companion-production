import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const cities=[['Le Havre',49.4944,0.1079],['Honfleur',49.4197,0.2324],['Paris',48.864,2.34]];
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
let failed=false;
try{
  for(const width of [1280,390]){
    const context=await browser.newContext({viewport:{width,height:900},hasTouch:width===390,serviceWorkers:'block'});
    const page=await context.newPage();
    await page.route('**/*',route=>{
      const url=new URL(route.request().url());
      if(process.env.TCC_CANDIDATE==='1'&&url.hostname==='yass3705.github.io'&&url.pathname.endsWith('/assets/v9/data-engine.js')){
        return route.fulfill({path:'runtime-overrides/assets/v9/data-engine.js',contentType:'text/javascript'});
      }
      if(url.hostname==='yass3705.github.io'&&url.pathname.endsWith('/assets/v9/session-engine.js'))
        return route.fulfill({path:'runtime-overrides/assets/v9/session-engine.js',contentType:'text/javascript'});
      const host=url.hostname;
      return ['yass3705.github.io','raw.githubusercontent.com','cdn.jsdelivr.net','unpkg.com'].includes(host)?route.continue():route.abort();
    });
    await page.addInitScript(cities=>{
      for(const [,lat,lon] of cities)sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),'FR');
    },cities);
    for(const [city,lat,lon] of cities){
      try{
        await page.goto('https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/',{waitUntil:'domcontentloaded'});
        await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready,null,{timeout:90000});
        await page.locator('nav button[data-tab="compare"]').click();
        await page.evaluate(()=>document.querySelectorAll('details.v9-filter-group').forEach(group=>group.open=true));
        for(const [selector,value] of [['simOrigin',lat+', '+lon],['simMaxDistance','5'],['simNow','20'],['simTarget','80']])
          await page.locator('#'+selector).fill(value);
        await page.evaluate(()=>{
          const compare=window.compare;
          window.compare=async(...args)=>{
            const area=await compare(...args);
            window.searchArea=area;
            return area;
          };
        });
        const simulate=async()=>{
          await page.evaluate(()=>window.searchArea=null);
          await page.getByRole('button',{name:'Simuler',exact:true}).click();
          await page.waitForFunction(()=>window.searchArea?.stations,null,{timeout:90000});
        };
        await simulate();
        if(city==='Le Havre'){
          const proof=await page.evaluate(()=>{
            const a=window.searchArea;
            return a.stations.filter(s=>s.id.includes('M2108')).map(s=>{
              const e=a.sessionEvaluations[s.id];
              return {id:s.id,zero:[e?.best,...(e?.alternatives||[])].filter(q=>q?.total===0).length,
                incomplete:e?.incomplete.map(q=>[q.provider,q.incompletePricingReason])};
            });
          });
          console.log('M2108',width,JSON.stringify(proof));
          assert.ok(proof.length&&proof.every(s=>!s.zero&&s.incomplete.some(([k,v])=>k==='Electroverse'&&v==='energy_price_not_published')));
        }
        if(city==='Paris'){
          const choices=page.locator('#v9SubscriptionChoices input');
          const plans=await choices.evaluateAll(items=>items.map(i=>i.value));
          console.log('PLANS',width,plans);
          assert.ok(plans.length);
          const id=plans.find(p=>/belib/i.test(p))||plans[0];
          await page.locator('.v9-subscription-list summary').click();
          await page.evaluate(()=>window.searchArea=null);
          await choices.nth(plans.indexOf(id)).check();
          await page.waitForFunction(id=>window.searchArea?.selectedSubscriptions?.includes(id),id);
          const result=await page.evaluate(id=>{
            const a=window.searchArea;
            const quotes=a.stations.flatMap(s=>{
              const e=a.sessionEvaluations[s.id];
              return [e?.best,...(e?.alternatives||[])].filter(q=>q?.result?.complete);
            });
            return {selected:id,priced:quotes.filter(q=>q.subscriptionId===id).length,
              publicBelib:quotes.filter(q=>!q.subscriptionId&&/belib/i.test(q.offerId)).length};
          },id);
          console.log('SELECTED',width,result);
          assert.ok(result.priced>0&&result.publicBelib>0);
          await page.evaluate(()=>document.querySelectorAll('details.v9-subscription-list').forEach(d=>d.open=true));
          await page.evaluate(()=>window.searchArea=null);
          await page.locator('.v9-sub-none').click();
          await page.waitForFunction(()=>window.searchArea?.selectedSubscriptions?.length===0);
          await page.locator('#v9OperatorDropdown summary').click();
          await page.locator('#v9OperatorDropdown input[type=search]').fill('belib');
          const options=page.locator('.v9-operator-choices label:visible input');
          assert.ok(await options.count(),'Aucun réseau Bélib trouvé');
          await options.first().check();
          await simulate();
        }
        const proof=await page.evaluate(()=>{
          const area=window.searchArea;
          const offers=area.stations.flatMap(s=>{
            const e=area.sessionEvaluations?.[s.id];return [e?.best,...(e?.alternatives||[])].filter(o=>o?.result?.complete).map(o=>({
              station:s.id,offer:o.offerId,provider:o.provider,kind:o.kind,total:o.total,evse:o.evseId,
              connector:o.connectorId,requestedKwh:e.requestedEnergyKwh,approachKwh:e.approachEnergyKwh,
              billedKwh:e.billedEnergyKwh,components:o.result.components,
              subscription:s.offers?.find(row=>row.id===o.offerId)?.subscriptionId||null
            }));
          });
          const belib=offers.find(o=>/belib|bélib/i.test(o.provider+' '+o.offer)&&!o.subscription);
          const cards=[...document.querySelectorAll('#results .v9-result-card')];
          return {snapshot:window.__TCC_V9_SHELL_CONFIG__?.snapshotId,subscriptions:area.selectedSubscriptions,
            cards:cards.length,filter:[...document.querySelector('#simOperatorFilter').selectedOptions].map(o=>o.value),
            sample:belib||offers[0],publicBelib:Boolean(belib),
            shown:cards.slice(0,2).map(card=>card.innerText.slice(0,250))};
        });
        console.log(JSON.stringify({width,city,...proof}));
        assert.ok(proof.cards&&proof.sample?.total>=0);
        if(city==='Paris')assert.ok(proof.filter.length&&proof.publicBelib,'Aucun tarif public Bélib calculé');
      }catch(error){failed=true;console.error(width,city,error.message);}
    }
    await context.close();
  }
}finally{await browser.close();}
assert.ok(!failed,'Un ou plusieurs parcours ont échoué');
