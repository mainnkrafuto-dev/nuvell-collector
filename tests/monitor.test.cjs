const assert=require('node:assert/strict');const {project}=require('../latest-monitor.js');
const now=1796706000,p={status:'pending_retry',enabled:false,lastListing:1796705743,lastSuccess:1796705854,manualReview:false},l={dexNos:[9592,9593,9595],pending:{url:[{dexNo:9592,name:'ドーヴァーオーズ'}]}},r={'9592':{reason:'missing stat: Lv120',attempts:1,retryAt:1796727452}},c={autoResume:true},img={status:'complete'},full={status:'complete',complete:true};
let m=project(p,l,r,[],c,img,full,now);assert.equal(m.label,'再試行待ち');assert.equal(m.enabled,true);assert.equal(m.rows[0].reason,'Lv120ステータス未掲載');assert.equal(m.retryCount,1);assert.equal(m.done,2);assert.equal(m.nextAt,1796727452);assert.equal(m.latestNo,9595);
assert.equal(project({...p,manualReview:true},l,r,[],c,img,full,now).nextAt,null);
assert.equal(project({...p,notBefore:1796800000},l,r,[],c,img,full,now).nextAt,1796800000);
assert.equal(project({...p,status:'running',enabled:true,heartbeatAt:now},l,r,[],c,img,full,now).state,'running');
assert.equal(project(p,l,r,[{dexNo:9593,reason:'bad'}],c,img,full,now).done,1);
assert.equal(project({...p,status:'complete'},{dexNos:[9595],pending:{}},{},[],c,img,full,now).rows.length,0);
assert.equal(project(p,l,r,[],{autoResume:false},img,full,now).enabled,false);
assert.equal(project({...p,nextListingAt:now+3600},l,r,[],c,img,full,now).nextListingAt,now+3600);
assert.equal(project({...p,nextListingAt:now+3600},l,r,[],c,img,full,now).nextAt,now+3600);
assert.equal(project({...p,nextListingAt:now+3600,notBefore:now+86400},l,r,[],c,img,full,now).nextAt,now+86400);
const error={stage:'listing',reason:'latest listing HTTP 404',at:now-100};
const enhanced=project({...p,lastCollectionError:error,nextListingAt:now+3600},l,{'9592':{...r['9592'],lastDetailFailureAt:now-200,imageAttempts:1,imageRetryAt:now+1000,imageReason:'missing image',lastImageFailureAt:now-300}},[],c,img,full,now);
assert.equal(enhanced.error.reason,error.reason);assert.equal(enhanced.listingPlanAt,now+3600);assert.equal(enhanced.nextImageAt,now+1000);assert.equal(enhanced.nextDetailAt,r['9592'].retryAt);assert.equal(enhanced.rows[0].lastDetailFailureAt,now-200);
assert.equal(project({...p,manualReview:true},l,r,[],c,img,full,now).nextDetailAt,null);
console.log('Daily monitor projection: retry, cooldown, manual pause, running, listing issues and completed PASS');


const {projectManual}=require('../latest-monitor.js');
const stamp=now,runId='42';
const stepNames=[
 'Offline regression before requests','Acquire durable access/publication marker','Stage known verified facts without network',
 'Owner-triggered live delta collection only','Validate preservation, details and local image coverage',
 'Browser-test staged catalog without external source requests','Save checkpoint and publish only verified catalog','Request and verify live Pages catalog'];
const steps=stepNames.map((name,i)=>({name,status:i<3?'completed':i===3?'in_progress':'pending',conclusion:i<3?'success':null}));
const job={run_id:42,name:'update',status:'in_progress',conclusion:null,steps};
const running={status:'running',runId,startedAt:stamp-1200};
const manifest={activeDexNos:[9597,9599,9600],missingIcons:[9599,9600],additions:[{dexNo:9599,fullName:'スカーレット'}]};
const staleSummary={updatedAt:stamp-2000,observedNewDexNos:[10000],pages:[]};
let manual=projectManual(running,job,staleSummary,manifest,stamp,stamp);
assert.equal(manual.label,'新キャラ収集中');assert.deepEqual(manual.stages.map(x=>x.status),['success','running','pending','pending']);
assert.equal(manual.done,1);assert.equal(manual.reflected,null);assert.equal(manual.observed,null);assert.equal(manual.queue.length,2);assert.equal(manual.latestNo,9600);
assert.equal(projectManual(running,job,null,manifest,stamp,stamp-361).stageKnown,false);
assert.equal(projectManual(running,{...job,run_id:41},null,manifest,stamp,stamp).stageKnown,false);
assert.equal(projectManual(running,job,null,manifest,stamp,stamp,true).state,'unknown');
const complete={status:'validated_commit',runId,startedAt:stamp-1400,endedAt:stamp-10,results:{seed:{added:[]},delta:{added:[9601],held:[{dexNos:[9602],reason:'family, acquisition or source identity not fully verified'}]}}};
const finished={...job,status:'completed',conclusion:'success',steps:steps.map(x=>({...x,status:'completed',conclusion:'success'}))};
const report={updatedAt:stamp-20,observedNewDexNos:[9601,9602],unmatchedGameWithLabels:[{dexNo:9602,reason:'DO NOT DISPLAY SOURCE NAME'}],indexCoverageComplete:false,pages:[],contentRequests:13};
manual=projectManual(complete,finished,report,{...manifest,activeDexNos:[...manifest.activeDexNos,9601]},stamp,stamp);
assert.equal(manual.label,'更新完了・要確認あり');assert.equal(manual.done,4);assert.deepEqual(manual.reflected,[9601]);assert.deepEqual(manual.held,[9602]);assert.equal(manual.requests,13);assert.equal(manual.coverageWarning,true);
assert.equal(manual.queue.find(x=>x.dexNo===9602).published,false);assert.ok(!JSON.stringify(manual).includes('DO NOT DISPLAY'));
assert.equal(projectManual(complete,job,report,manifest,stamp,stamp-20).label,'検証済み・配信確認待ち');
assert.equal(projectManual(complete,finished,report,null,stamp,stamp).reflected,null);
const failed={...job,status:'completed',conclusion:'failure',steps:steps.map((x,i)=>({...x,status:'completed',conclusion:i<3?'success':i===3?'failure':'skipped'}))};
assert.equal(projectManual({...running,status:'failed'},failed,null,manifest,stamp,stamp).state,'error');
assert.equal(projectManual(running,failed,null,manifest,stamp,stamp).done,1);
const offline={...finished,steps:finished.steps.map((x,i)=>i===3?{...x,conclusion:'skipped'}:x)};
assert.equal(projectManual(complete,offline,null,manifest,stamp,stamp).stages[1].status,'skipped');
assert.equal(projectManual({status:'ready'},null,null,null,stamp).label,'手動更新待ち');
console.log('Manual monitor: actual phases, active/complete/failure, missing pictures, verified publication, stale data and redaction PASS');
const unmerged={...complete,results:{delta:{added:[],held:[]},icon:{added:[]}}};
const actualReport={...report,observedNewDexNos:[1860,9601,9602,9603],upstreamReview:[{dexNos:[9602]}],normalizationErrors:{bwiki:[{dexNo:9601},{dexNo:1860},{dexNo:9603}]}};
manual=projectManual(unmerged,finished,actualReport,{...manifest,dualSourceFrontierFloor:9597},stamp,stamp);
assert.deepEqual(manual.observed,[9601,9602,9603]);assert.deepEqual(manual.held,[9601,9602,9603]);assert.equal(manual.reflected.length,0);
manual=projectManual({...running,mode:'images_only'},job,null,manifest,stamp,stamp);
assert.equal(manual.label,'画像収集中');assert.equal(manual.imagesOnly,true);
manual=projectManual({...complete,mode:'images_only',results:{icon:{added:[9599]}}},finished,null,{...manifest,localIcons:[9599],missingIcons:[9600]},stamp,stamp);
assert.deepEqual(manual.imageAdded,[9599]);assert.deepEqual(manual.missing,[9600]);
console.log('Image-only status and unresolved source records PASS');


manual=projectManual({...complete,mode:'reviewed_seed'}, {...finished,steps:[...finished.steps,{name:'Replay previously collected records offline',status:'completed',conclusion:'success'}]},null,manifest,stamp,stamp,false,{manualReview:true,notBefore:stamp+3600});
assert.equal(manual.stages[1].label,'保存済みデータ照合');
assert.equal(manual.stages[1].status,'success');
assert.ok(manual.notice.includes('手動補完待ち'));
assert.ok(manual.queue.find(x=>x.dexNo===9599).reason.includes('手動補完待ち'));
console.log('Offline replay and image policy status PASS');

const combinedJob={...finished,steps:[...finished.steps,{name:'Apply verified year end forms and supplied icons offline',status:'completed',conclusion:'success'}]};
const combined=projectManual({...complete,mode:'reviewed_seed',results:{delta:{added:[9601]},icon:{added:[9599]}}},combinedJob,null,{...manifest,activeDexNos:[...manifest.activeDexNos,9601],localIcons:[9599]},stamp,stamp);
assert.equal(combined.stages[1].label,'キャラと画像の反映準備');
assert.equal(combined.stages[1].status,'success');
assert.deepEqual(combined.reflected,[9601]);
assert.deepEqual(combined.imageAdded,[9599]);
