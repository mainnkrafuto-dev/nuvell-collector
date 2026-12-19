const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
(async()=>{for(const engine of [chromium,webkit]){
 const browser=await engine.launch();
 try{
 const page=await browser.newPage({viewport:{width:390,height:844}});const errors=[];page.on('pageerror',e=>errors.push(e.message));const now=Date.now()/1000;
 const steps=['Offline regression before requests','Acquire durable access/publication marker','Stage known verified facts without network','Owner-triggered live delta collection only','Validate preservation, details and local image coverage','Browser-test staged catalog without external source requests','Save checkpoint and publish only verified catalog','Request and verify live Pages catalog'];
 let state={status:'running',runId:'42',startedAt:now-1000};
 let manifest={activeDexNos:[9597,9599,9600],historicalDexNos:[],missingIcons:[9599,9600],additions:[{dexNo:9599,fullName:'スカーレット'}]};
 let summary=null,finish=false,legacyRequests=0,jobRequests=0;
 const fixtures={'image-state/control.json':{autoResume:false},'image-state/progress.json':{status:'complete',enabled:false},'full/progress.json':{status:'complete',complete:true,enabled:false},'full/audit.json':{total:3987,missing:0,pages:3938,pendingPages:0,reviewPages:0}};
 const fulfill=(r,data)=>r.fulfill({json:data,headers:{'access-control-allow-origin':'*'}});
 const notFound=r=>r.fulfill({status:404,headers:{'access-control-allow-origin':'*'}});
 await page.route('https://raw.githubusercontent.com/**',r=>{
  const key=new URL(r.request().url()).pathname.split('/catalog/')[1];
  if(key==='source-policy/manual-update.json')return fulfill(r,state);
  if(key==='source-policy/manual-review/summary.json')return summary?fulfill(r,summary):notFound(r);
  if(key?.startsWith('latest-state/'))legacyRequests++;
  return key in fixtures?fulfill(r,fixtures[key]):notFound(r);
 });
 await page.route('https://mainnkrafuto-dev.github.io/nuvell/catalog/terminal-candidate/manifest.json*',r=>fulfill(r,manifest));
 await page.route('https://api.github.com/**',r=>{
  const path=new URL(r.request().url()).pathname;
  if(path.includes('/actions/runs/')&&path.endsWith('/jobs')){
   jobRequests++;return fulfill(r,{jobs:[{name:'update',run_id:Number(state.runId),status:finish?'completed':'in_progress',conclusion:finish?'success':null,steps:steps.map((name,i)=>({name,status:finish||i<3?'completed':i===3?'in_progress':'pending',conclusion:finish||i<3?'success':null}))}]});
  }
  if(path.includes('/actions/runs'))return fulfill(r,{workflow_runs:[]});
  if(path.includes('/contents/catalog'))return fulfill(r,[{name:'images',type:'dir',sha:'a'.repeat(40)}]);
  return fulfill(r,{truncated:false,tree:Array.from({length:5209},(_,i)=>({path:String(Math.floor((i+1)/100)).padStart(4,'0')+'/'+(i+1)+'.webp',type:'blob',size:100}))});
 });
 await page.goto('http://127.0.0.1:8765/');
 await page.getByText('新キャラ収集中',{exact:true}).waitFor();
 assert.equal(await page.locator('#latestTab').getAttribute('aria-selected'),'true');
 assert.equal(await page.locator('#latestNumber').innerText(),'—');
 assert.deepEqual(await page.locator('#latestStages .stageRow').evaluateAll(xs=>xs.map(x=>x.dataset.state)),['success','running','pending','pending']);
 assert.equal(await page.locator('#latestRetry').innerText(),'2');
 assert.equal(await page.locator('#latestDex').innerText(),'9,600');
 assert.match(await page.locator('#latestRunLink').getAttribute('href'),/\/runs\/42$/);
 assert.match(await page.getByText('手動更新を実行 ↗').getAttribute('href'),/manual-catalog-update\.yml$/);
 assert.equal(await page.locator('#manualPanel').count(),0);assert.equal(legacyRequests,0);
 assert.equal(await page.locator('#detailProgress').isVisible(),false);
 assert.equal(await page.locator('#legacyActions').isVisible(),false);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 assert.doesNotMatch(await page.locator('main').innerText(),/BWIKI|GameWith|旧新キャラ収集/);
 // Refresh does not start a job, and Actions data are cached on the second request.
 await page.waitForFunction(()=>!document.getElementById('refresh').disabled);await page.locator('#refresh').click();await page.waitForFunction(()=>!document.getElementById('refresh').disabled);assert.equal(jobRequests,1);
 await page.locator('#detailTab').click();await page.getByText('100.00%',{exact:true}).first().waitFor();assert.equal(await page.locator('#latestQueue').isVisible(),false);
 await page.locator('#imageTab').click();await page.waitForFunction(()=>document.getElementById('imgPercent').textContent==='100.00%');assert.match(await page.locator('#imgNotice').innerText(),/初回以降の追加画像 3件/);
 await page.locator('#latestTab').click();
 finish=true;state={status:'validated_commit',runId:'43',startedAt:now-900,endedAt:now-1,results:{seed:{added:[]},delta:{added:[9601],held:[{dexNos:[9602],reason:'family, acquisition or source identity not fully verified'}]}}};
 summary={updatedAt:now-2,observedNewDexNos:[9601,9602],contentRequests:7,pages:[],indexCoverageComplete:false,unmatchedGameWithLabels:[{dexNo:9602,reason:'BWIKI GameWith'}]};
 manifest={...manifest,activeDexNos:[...manifest.activeDexNos,9601]};
 await page.reload();await page.getByText('更新完了・要確認あり',{exact:true}).waitFor();
 assert.equal(await page.locator('#latestNumber').innerText(),'1体');assert.equal(await page.locator('#latestPending').innerText(),'1');assert.equal(await page.locator('#latestDetected').innerText(),'2');
 assert.equal(await page.locator('#latestTab').getAttribute('aria-selected'),'true');
 assert.match(await page.locator('#latestRows').innerText(),/No\.9602/);assert.match(await page.locator('#latestRows').innerText(),/画像未取得/);
 assert.doesNotMatch(await page.locator('main').innerText(),/BWIKI|GameWith/);
 await page.setViewportSize({width:320,height:700});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 assert.deepEqual(errors,[]);console.log(engine.name()+': integrated manual collection, actual phases and counts, source-name-free display, cache, old tabs, narrow viewport and reload PASS');
 }finally{await browser.close()}
}})().catch(e=>{console.error(e);process.exitCode=1});
