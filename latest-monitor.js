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
root.NuvellLatestMonitor=Object.freeze({project,reason});
if(typeof module!=='undefined')module.exports=root.NuvellLatestMonitor;
})(globalThis);
