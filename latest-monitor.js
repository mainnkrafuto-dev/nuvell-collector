/* Read-only projection of incremental collector checkpoints. */
(function(root){
'use strict';
const num=v=>typeof v==='number'&&Number.isFinite(v)?v:0;
const DAY=86400;
function reason(v){
 const s=String(v||'');
 const map={'missing detail':'詳細ページ未取得','missing acquisition':'入手方法未掲載','missing image':'画像未取得','missing basic: race':'種族未掲載','missing basic: shot':'撃種未掲載','missing basic: battleType':'戦型未掲載','missing basic: rarity':'レアリティ未掲載','missing stat: Lv120':'Lv120ステータス未掲載','missing stat: Lv極':'Lv極ステータス未掲載','missing stat: タス最大値':'タス最大値未掲載','missing row: アビリティ':'アビリティ未掲載','missing row: ストライクショット':'SS未掲載','missing row: 友情コンボ':'友情未掲載','invalid image identity':'画像の識別情報が不一致','listing/detail identity mismatch':'一覧と詳細の識別情報が不一致','Some characters will retry automatically':'一部キャラは自動再試行','daily discovery complete':'新キャラ収集完了','HTTP 429':'アクセス回数制限','time budget exhausted':'実行時間上限','server error':'取得先サーバーエラー','robots policy disallows or unavailable':'robots.txtによる取得制限・許可確認待ち','robots unavailable':'robots.txt取得不可','listing failed; queued work continued':'一覧取得失敗・既存の収集を継続'};
 return s.split('; ').map(v=>map[v]||v).join(' / ');
}
function project(p,l,r,issues,control,image,full,now){
 const listingIds=new Set(l.dexNos||[]),pending=new Map();
 for(const items of Object.values(l.pending||{}))for(const v of items)if(Number.isSafeInteger(v.dexNo))pending.set(v.dexNo,v);
 const rows=[...pending.values()].map(v=>{const x=r[String(v.dexNo)];return {...v,reason:reason(x?.reason),rawReason:x?.reason||'',attempts:num(x?.attempts),imageAttempts:num(x?.imageAttempts),imageReason:reason(x?.imageReason),lastDetailFailureAt:num(x?.lastDetailFailureAt),lastImageFailureAt:num(x?.lastImageFailureAt),detailRetryAt:num(x?.retryAt),imageRetryAt:num(x?.imageRetryAt),retryAt:x?.imageRetryAt?Math.min(num(x?.retryAt)||Infinity,num(x?.imageRetryAt)):num(x?.retryAt)};}).sort((a,b)=>(a.retryAt||0)-(b.retryAt||0)||a.dexNo-b.dexNo);
 const problems=Array.isArray(issues)?issues:[],bad=new Set(problems.map(x=>x.dexNo));
 const remaining=[...listingIds].filter(n=>pending.has(n)||bad.has(n)).length;
 const listingAt=num(p.nextListingAt)||num(p.lastListing||p.lastSuccess)+DAY;
 const due=Math.min(listingAt,...rows.map(x=>x.retryAt||now));
 const gate=Math.max(num(p.notBefore),num(image.notBefore),num(full.notBefore));
 const detailAt=rows.length?Math.min(...rows.map(x=>x.detailRetryAt||now)):null;
 const imageTimes=rows.filter(x=>x.imageRetryAt).map(x=>x.imageRetryAt);
 const imageAt=imageTimes.length?Math.min(...imageTimes):null;
 const error=p.lastCollectionError||((['error','cooldown','waiting','stopped'].includes(p.status)&&p.endReason)?{stage:'',reason:p.endReason,at:p.endedAt}:null);
 const blocked=p.manualReview||image.manualReview||p.paused||!control.autoResume||image.status!=='complete'||full.status!=='complete'||full.complete!==true||full.reviewRequired;
 const fresh=p.enabled&&p.status==='running'&&now-num(p.heartbeatAt)>=0&&now-num(p.heartbeatAt)<=300;
 let state='stopped',label='次回確認待ち';
 if(p.manualReview||image.manualReview){state='error';label='手動確認が必要'}
 else if(p.paused||!control.autoResume){label='自動収集停止'}
 else if(blocked){label='収集条件待ち'}
 else if(gate>now){label='アクセス待機中'}
 else if(fresh){state='running';label='収集中（推定）'}
 else if(p.status==='running'||p.status==='starting'){state='unknown';label='起動・通信記録確認中'}
 else if(p.status==='error'){state='error';label='異常終了・自動再試行'}
 else if(rows.length&&rows.every(x=>x.retryAt>now)){label='再試行待ち'}
 else if(rows.length){label='未処理キャラあり'}
 else if(problems.length){label='一覧の再確認待ち'}
 return {state,label,rows,problems,error:error?{...error,message:reason(error.reason)}:null,listingPlanAt:listingAt,nextDetailAt:blocked||detailAt===null?null:Math.max(now,detailAt,gate),nextImageAt:blocked||imageAt===null?null:Math.max(now,imageAt,gate),listingCount:listingIds.size,latestNo:listingIds.size?Math.max(...listingIds):null,remaining,done:listingIds.size-remaining,retryCount:rows.filter(x=>x.attempts>0).length,nextAt:blocked?null:Math.max(now,due,gate),nextListingAt:blocked?null:Math.max(now,listingAt,gate,num(p.listingPolicyRetryAt)),enabled:!blocked,gate,reason:reason(p.endReason),rawReason:p.endReason||'',coverageWarning:p.listingWarning||''};
}
/* Only show confirmed stages and counts. Never render source names or raw URLs. */
function projectManual(s,job,summary,manifest,now,checkedAt=now,apiWarning=false,imagePolicy=null){
 const validId=n=>Number.isSafeInteger(n)&&n>0;
 const ids=v=>Array.isArray(v)?[...new Set(v.filter(validId))].sort((a,b)=>a-b):[];
 const report=summary&&s.endedAt&&Number.isFinite(summary.updatedAt)&&summary.updatedAt>=s.startedAt-1&&summary.updatedAt<=s.endedAt+5?summary:null;
 const result=s.status==='validated_commit'||s.status==='failed'?s.results:null;
 const added=result?ids(['seed','delta'].flatMap(k=>result[k]?.added||[])):null;
 const held=result?ids(['seed','delta'].flatMap(k=>Array.isArray(result[k]?.held)?result[k].held.flatMap(x=>x.dexNos||[]):[])):null;
 const missing=manifest&&Array.isArray(manifest.missingIcons)?ids(manifest.missingIcons):null;
 const active=manifest&&Array.isArray(manifest.activeDexNos)?ids(manifest.activeDexNos):null;
 const published=active?new Set(active):null;
 const reflected=added&&published?added.filter(n=>published.has(n)):null;
 const floor=Number.isSafeInteger(manifest?.dualSourceFrontierFloor)?manifest.dualSourceFrontierFloor:0;
 const observed=report?ids(report.observedNewDexNos).filter(n=>n>floor):null;
 const reportUnresolved=report?ids([
  ...(report.unmatchedGameWithLabels||[]).map(x=>x.dexNo),
  ...(report.upstreamReview||[]).flatMap(x=>x.dexNos||[]),
  ...(report.normalizationErrors?.bwiki||[]).map(x=>x.dexNo)
 ]).filter(n=>n>floor&&!published?.has(n)):null;
 const unresolved=held?ids([...held,...(reportUnresolved||[])]):null;
 const imagesOnly=s.mode==='images_only';
 const batchName='Apply verified year end forms and supplied icons offline';
 const verifiedBatch=s.mode==='reviewed_seed'&&((job?.steps||[]).some(x=>x.name===batchName)||!!(result?.delta&&result?.icon));
 const cachedReplay=s.mode==='reviewed_seed'&&((job?.steps||[]).some(x=>x.name==='Replay previously collected records offline')||!!result?.delta);
 const blockedImages=!!missing?.length&&!!imagePolicy?.manualReview;
 const waitingImages=!!missing?.length&&!blockedImages&&num(imagePolicy?.notBefore)>now;
 const imageAdded=result&&Array.isArray(result.icon?.added)&&Array.isArray(manifest?.localIcons)?
  ids(result.icon.added).filter(n=>manifest.localIcons.includes(n)):null;
 const expectedIcons=ids(result?.icon?.added);
 const liveConfirmed=s.status==='validated_commit'&&
  ((added?.length||0)+expectedIcons.length>0)&&
  (!added?.length||reflected?.length===added.length)&&
  (!expectedIcons.length||imageAdded?.length===expectedIcons.length);
 const current=job&&Array.isArray(job.steps)&&String(job.run_id)===String(s.runId)&&!apiWarning&&Number.isFinite(checkedAt)&&now-checkedAt<=360&&(!s.endedAt||checkedAt>=s.endedAt);
 const stepMap=new Map(current?job.steps.map(x=>[x.name,x]):[]);
 const definitions=[
  ['事前検証',['Offline regression before requests','Acquire durable access/publication marker','Stage known verified facts without network']],
  [imagesOnly?'画像収集':verifiedBatch?'キャラと画像の反映準備':cachedReplay?'保存済みデータ照合':'新キャラ収集',[verifiedBatch?batchName:cachedReplay?'Replay previously collected records offline':'Owner-triggered live delta collection only']],
  ['データ検証',['Validate preservation, details and local image coverage','Browser-test staged catalog without external source requests']],
  ['本番反映',['Save checkpoint and publish only verified catalog','Request and verify live Pages catalog']]
 ];
 const phase=([label,names])=>{
  const steps=names.map(n=>stepMap.get(n));
  let status='unknown';
  if(current){
   if(steps.some(x=>x?.conclusion==='failure'))status='failure';
   else if(steps.some(x=>x?.conclusion==='cancelled'))status='cancelled';
   else if(steps.every(x=>x?.conclusion==='success'))status='success';
   else if(steps.every(x=>x?.conclusion==='skipped')&&job.conclusion==='success')status='skipped';
   else if(steps.some(x=>x?.status==='in_progress')||steps.some(x=>x?.conclusion==='success')&&job.status!=='completed')status='running';
   else status='pending';
  }
  if(label==='本番反映'&&liveConfirmed)status='success';
  return {label,status};
 };
 const stages=definitions.map(phase),done=stages.filter(x=>x.status==='success'||x.status==='skipped').length;
 const failure=current&&(job.conclusion==='failure'||job.conclusion==='cancelled'||job.conclusion==='timed_out'||stages.some(x=>['failure','cancelled'].includes(x.status)));
 let state='unknown',label='実行状況未確認',notice='実行状況を確認できません。ログを確認してください。';
 if(failure&&!liveConfirmed){state='error';label=job.conclusion==='cancelled'?'実行中止':'更新に失敗';notice='実行ログを確認してください。自動再試行は行いません。'}
 else if(liveConfirmed||(current&&job.status==='completed'&&job.conclusion==='success')){
  state='stopped';label=unresolved?.length||missing?.length?'更新完了・要確認あり':'更新完了';
  notice=report&&report.indexCoverageComplete===false?'一覧の網羅性は未確認です。未検出のキャラが存在する可能性があります。':'検証と公開処理が完了しました。';
 }else if(current&&['in_progress','queued','pending'].includes(job.status)){
  state=job.status==='in_progress'?'running':'unknown';label=job.status==='in_progress'?(stages.find(x=>x.status==='running')?.label||'更新')+'中':'実行待ち';
  notice=imagesOnly?'不足画像のみ取得し、検証後に反映します。':'件数は収集・検証後に確定します。';
 }else if(s.status==='ready'){state='stopped';label='手動更新待ち';notice='更新する時だけ手動で実行してください。'}
 else if(s.status==='failed'){state='error';label='更新に失敗';notice='チェックポイントを確認してください。自動再試行は行いません。'}
 else if(s.status==='validated_commit'){state='unknown';label='検証済み・配信確認待ち';notice='保存済みです。配信の完了は実行ログで確認してください。'}
 else if(s.status==='running'){label='実行状態を確認中';notice='実行記録がありますが、現在の工程は未確認です。'}
 if(blockedImages)notice+=' 画像は取得制限により手動補完待ちです。';
 else if(waitingImages)notice+=' 画像は取得条件の確認待ちです。';
 const reasons=new Map();
 for(const k of ['seed','delta'])for(const x of result?.[k]?.held||[])for(const n of ids(x.dexNos)){
  const map={'older unmapped dex':'図鑑番号・進化形態の確認が必要','existing family or no proven earlier form':'既存キャラ・進化分岐の確認が必要','ambiguous successor':'上位進化の対応が未確定','partial prior group':'進化分岐の対応が未確定','family, acquisition or source identity not fully verified':'識別情報・分類の照合が未完了'};
  reasons.set(n,map[x.reason]||'データの確認が必要');
 }
 for(const x of report?.unmatchedGameWithLabels||[])if(validId(x.dexNo)&&!reasons.has(x.dexNo))reasons.set(x.dexNo,'詳細の照合が未完了');
 for(const n of reportUnresolved||[])if(!reasons.has(n))reasons.set(n,'詳細情報・識別情報の確認が必要');
 const details=new Map((Array.isArray(manifest?.additions)?manifest.additions:[]).map(x=>[x.dexNo,x.fullName]));
 const queue=ids([...(unresolved||[]),...(missing||[])]).map(n=>({dexNo:n,name:typeof details.get(n)==='string'?details.get(n):'',reason:[reasons.get(n),missing?.includes(n)?(blockedImages?'画像未取得・手動補完待ち':waitingImages?'画像未取得・取得条件待ち':'画像未取得'):null].filter(Boolean).join(' ／ ')||'データの確認が必要',published:published?published.has(n):null}));
 const issues=report?report.pages?.filter(p=>p.status!=='parsed').length:null;
 return {state,label,imagesOnly,imageAdded,stages,done,total:stages.length,stageKnown:!!current,notice,added,reflected,observed,held:unresolved,missing,queue,
  latestNo:active?.length?active[active.length-1]:null,activeCount:active?.length??null,
  startedAt:s.startedAt,endedAt:s.endedAt,elapsed:s.startedAt?Math.max(0,(s.endedAt||now)-s.startedAt):null,
  requests:typeof report?.contentRequests==='number'?report.contentRequests:report?.requests??null,
  issues,coverageWarning:report?.indexCoverageComplete===false,checkedAt:current?checkedAt:null};
}
root.NuvellLatestMonitor=Object.freeze({project,reason,projectManual});
if(typeof module!=='undefined')module.exports=root.NuvellLatestMonitor;
})(globalThis);


