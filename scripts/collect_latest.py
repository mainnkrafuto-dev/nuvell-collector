"""Daily incremental detail discovery, using the existing collection lock."""
import time
import random
import math
import os
import json
from copy import deepcopy
from decimal import Decimal
import re
import unicodedata
from pathlib import Path
from full_storage import Storage,read,write
from full_network import Network,StopCollection
from full_parser import parse, required_stats
from latest_discovery import cards,pending,LIST
from collect_images import save_image
from plan_images import valid_webp
from image_stage_gate import ready
from git_checkpoint import checkpoint as commit
FULL=Path('catalog/full')
STATE=Storage(Path('catalog/latest-state'))
DETAIL=Storage(FULL)
DAY=86400
RETRY=6*3600
HALF_DAY=12*3600
JST_OFFSET=9*3600
DETAIL_RETRY_MIN=20*3600
LISTING_MARGIN=20*60
POLICY_DENIED='robots policy disallows or unavailable'

def listing_window(now):
    return int((now+JST_OFFSET)//HALF_DAY)*HALF_DAY-JST_OFFSET

def choose_listing_time(window, now):
    # Leave room for the existing ten-minute scheduler and request spacing.
    earliest=max(window,math.ceil(now))
    latest=window+HALF_DAY-LISTING_MARGIN
    if earliest>latest:
        earliest=window+HALF_DAY
        latest=earliest+HALF_DAY-LISTING_MARGIN
    return random.randint(earliest,latest)

def ensure_listing_plan(state,now):
    window=listing_window(now)
    scheduled=state.get('nextListingAt',0)
    last=state.get('lastListing',0)
    # Never redraw a valid plan or replay an expired half-day.
    if isinstance(scheduled,(int,float)) and window<=scheduled<window+2*HALF_DAY and (last<window or scheduled>=window+HALF_DAY):
        return False
    if last>=window:window+=HALF_DAY
    state['nextListingAt']=choose_listing_time(window,now)
    return True

def request_listing_now(state,now):
    # Manual latest run may consume the current window early, not repeat it.
    window=listing_window(now)
    if max(state.get('lastListing',0),state.get('lastListingAttemptAt',0))>=window or now<state.get('listingPolicyRetryAt',0):return False
    state['nextListingAt']=int(now)
    return True

def listing_due(state,now):
    scheduled=state.get('nextListingAt',0)
    return listing_window(now)<=scheduled<=now and state.get('lastListing',0)<listing_window(now) and now>=state.get('listingPolicyRetryAt',0)

def advance_listing_plan(state,now):
    state['nextListingAt']=choose_listing_time(listing_window(now)+HALF_DAY,now)

def protect_policy_wait(state,now):
    # Do not request any disallowed URL; reduce policy recheck traffic.
    if state.get('endReason')==POLICY_DENIED:
        until=state.get('endedAt',now)+DAY
        if until>state.get('notBefore',0):
            state['notBefore']=until
            return True
    return False

def remember_error(state,stage,reason,now):
    # A bounded last-error record survives later successful runs.
    state['lastCollectionError']={'stage':stage,'reason':str(reason)[:500],'at':now}

def fetch_for_task(net,url,stage,on_denied):
    """An explicitly disallowed URL does not authorize requests to that URL.
    Other tasks still use the same verified robots policy, rate and global stops.
    """
    try:
        return net.fetch(url)
    except StopCollection as exc:
        if str(exc)!=POLICY_DENIED or net.policy is None:
            raise
        now=time.time()
        remember_error(net.state,stage,exc,now)
        on_denied(now)
        return None

def read_listing(net):
    # URL-specific denial is recorded without fetching the denied resource.
    # Global network safety stops and storage/checkpoint failures propagate.
    response=fetch_for_task(net,LIST,'listing',lambda now:net.state.update(listingPolicyRetryAt=now+DAY))
    if response is None:return None
    net.state.pop('listingPolicyRetryAt',None)
    if response.status_code!=200:
        remember_error(net.state,'listing','latest listing HTTP '+str(response.status_code),time.time())
        return None
    issues=[]
    try:rows=cards(response.text,issues)
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        remember_error(net.state,'listing','listing parse: '+type(exc).__name__+': '+str(exc),time.time())
        return None
    return rows,issues

def record_problem(failures, n, reason, now):
    key=str(n)
    old=failures.get(key,{})
    attempts=old.get('attempts',0)+1
    failures[key]={**old,'reason':reason,'attempts':attempts,'lastDetailFailureAt':now,'retryAt':now+random.randint(DETAIL_RETRY_MIN,DAY)}

def icon_url(n):
    return f'https://game.technophere.com/monst/wp-content/uploads/monst-lab/icon/{n}.webp'

def icon_path(n):
    return Path('catalog/images')/f'{n//100:04d}'/f'{n}.webp'

def image_due(row,failures,now):
    n=row['dexNo']
    p=icon_path(n)
    return not (p.exists() and valid_webp(p)) and failures.get(str(n),{}).get('imageRetryAt',0)<=now

def record_image_problem(failures,n,reason,now):
    f=failures.setdefault(str(n),{})
    attempts=f.get('imageAttempts',0)+1
    f.update(imageAttempts=attempts,imageReason=reason,lastImageFailureAt=now,imageRetryAt=now+min(DAY,RETRY*2**min(attempts-1,2)))

def collect_pending_image(l,failures,net,save_queue):
    n=l['dexNo'];key=str(n);p=icon_path(n);url=icon_url(n)
    old=read(DETAIL.character_path(n))
    if not old or any(old.get(k)!=l.get(k) for k in ('source_url','formation','element')):return False
    marker=read(STATE.character_path(n)) or {}
    if marker.get('identityBlocked'):return False
    if old.get('image_source') not in (None,'',url):return False
    if p.exists() and valid_webp(p):return True
    if not image_due(l,failures,time.time()):return False
    def denied(now):
        record_image_problem(failures,n,POLICY_DENIED,now)
        failures[key]['imageRetryAt']=now+DAY
        save_queue()
    response=fetch_for_task(net,url,'image',denied)
    if response is None:return False
    if isinstance(net.state,dict):net.state['lastImageAttemptAt']=time.time()
    try:
        if response.status_code!=200:raise ValueError('image HTTP '+str(response.status_code))
        save_image(response.content,p)
        if not valid_webp(p):raise ValueError('invalid WebP')
    except (ValueError,OSError) as exc:
        record_image_problem(failures,n,str(exc),time.time());save_queue();return False
    if isinstance(net.state,dict):net.state['lastImageSuccessAt']=time.time();net.state['lastSuccess']=time.time()
    old['image_source']=url
    old['issues']=[x for x in old.get('issues',[]) if x!='missing image']
    DETAIL.put(old)
    l['detailAvailable']=True
    STATE.put({**l,'issues':old['issues'][:],'detailAvailable':True})
    f=failures.get(key)
    if f is not None:
        for field in ('imageAttempts','imageReason','imageRetryAt'):f.pop(field,None)
        if old['issues']:f['reason']='; '.join(old['issues'])
    save_queue()
    return True

def normalized_name(value):
    return re.sub(r'[\s・]', '', unicodedata.normalize('NFKC', value or ''))

def listing_observation(l):
    # The listing establishes the dex, display name, attribute, formation and source.
    # It is not evidence of rarity, stats, abilities, image or acquisition method.
    return merge_partial(None,{**l,'listingOnly':True,'race':'不明','shot':'不明','battleType':'不明','rarity':None,'image_source':None,'stats':{},'abilityRows':{},'pageMetadata':{},'issues':[]})

def merge_partial(old, new):
    """Merge observations for one verified identity; never erase observed fields."""
    old=old or {}
    merged=deepcopy(new)
    for k in ('race','shot','battleType','rarity','image_source'):
        if merged.get(k) in (None,'','不明','-','—') and old.get(k) not in (None,'','不明','-','—'):
            merged[k]=old[k]
    for key in ('stats','abilityRows','pageMetadata'):
        merged[key]=deepcopy(old.get(key,{}))
        for label,value in new.get(key,{}).items():
            if key=='stats' and any(x in new.get('issues',[]) for x in ('duplicate stat: '+label,'invalid stat: '+label)):continue
            if value or label not in merged[key]:merged[key][label]=deepcopy(value)
    issues=['missing detail'] if merged.get('listingOnly') else []
    for k in ('race','shot','battleType','rarity'):
        if merged.get(k) in (None,'','不明','-','—'):issues.append('missing basic: '+k)
    for problem in set(old.get('issues',[])+new.get('issues',[])):
        if problem.startswith(('invalid stat: ','duplicate stat: ')) and problem.split(': ',1)[1] not in merged['stats']:issues.append(problem)
    for label in required_stats(merged['formation']):
        if label not in merged['stats']:issues.append('missing stat: '+label)
    for label in ('アビリティ','ストライクショット','友情コンボ'):
        if label not in merged['abilityRows']:issues.append('missing row: '+label)
    if not merged['pageMetadata'].get('入手方法'):issues.append('missing acquisition')
    merged['issues']=sorted(set(issues))
    merged['statAvailability']={k:('present' if k in merged['stats'] else 'required_missing' if k in required_stats(merged['formation']) else 'not_listed') for k in ('Lv極','Lv120','タス最大値')}
    merged['statsWithTasu']={}
    if 'タス最大値' in merged['stats']:
        for level in ('Lv極','Lv120'):
            if level in merged['stats']:
                merged['statsWithTasu'][level]={k:str(Decimal(v)+Decimal(merged['stats']['タス最大値'][k])) for k,v in merged['stats'][level].items()}
    return merged

def seed_listing_records(queue, failures, now):
    changed=False
    for items in queue.values():
        for l in items:
            n=l['dexNo']
            if DETAIL.character_path(n).exists():continue
            if not isinstance(n,int) or n<=0 or not l.get('name') or l.get('element') not in ('火','水','木','光','闇') or not re.fullmatch(r'https://game\.technophere\.com/monst/char/\d+/#f'+str(n),l.get('source_url','')):continue
            record=listing_observation(l)
            record['issues'].append('missing image')
            record['observedAt']=int(now)
            DETAIL.put(record)
            l['detailAvailable']=True
            STATE.put({**l,'issues':record['issues'][:],'detailAvailable':True})
            if str(n) in failures:failures[str(n)]['reason']='; '.join(record['issues'])
            changed=True
    return changed

def diagnose_policy(state, full, image, now):
    # Explicit operator diagnostic: one policy request only, no page or image
    # requests, and never override global access/429/cooldown/manual stops.
    if now<max(state.get('notBefore',0),image.get('notBefore',0),full.get('notBefore',0)):
        print('Policy diagnostic blocked by global cooldown');return
    if now-state.get('lastPolicyDiagnosticAt',0)<DAY:
        print('Policy diagnostic already attempted within 24 hours');return
    prior=dict(state)
    state.update(enabled=True,status='starting',lastPolicyDiagnosticAt=now,nextRequestAt=max(state.get('nextRequestAt',0),image.get('nextRequestAt',0),full.get('nextRequestAt',0)))
    STATE.save_state(state)
    def checkpoint():
        commit(['catalog/latest-state'],'Checkpoint policy diagnostic')
    net=Network(STATE,checkpoint,now+5*60,base_interval=60,jitter=30)
    try:
        net.load_policy()
        print('POLICY_DIAGNOSTIC '+json.dumps(net.policy_report,ensure_ascii=False),flush=True)
        prior.update(policyDiagnostics=net.policy_report,lastPolicyDiagnosticAt=now,nextRequestAt=net.state['nextRequestAt'])
        STATE.save_state(prior)
    except StopCollection as exc:
        remember_error(net.state,'policy',exc,time.time())
        net.state.update(enabled=False,lastPolicyDiagnosticAt=now)
        STATE.save_state(net.state)
        print('Policy diagnostic stopped: '+str(exc),flush=True)
    finally:
        checkpoint()

def main():
    now=time.time()
    state=STATE.state()
    image=read(Path('catalog/image-state/progress.json'),{})
    control=read(Path('catalog/image-state/control.json'),{})
    full=DETAIL.state()
    if not ready(FULL) or image.get('status')!='complete' or not control.get('autoResume') or image.get('manualReview') or state.get('manualReview') or state.get('paused'):
        print('Daily discovery blocked by collection stage or manual control');return
    if os.environ.get('MODE')=='diagnose':
        diagnose_policy(state,full,image,now);return
    previous=read(STATE.root/'listing.json',{})
    failures=read(STATE.root/'retry.json',{})
    # Existing verified queue entries can be published without any source request
    # or change to the existing next-retry timestamp.
    if seed_listing_records(previous.get('pending',{}),failures,now):
        write(STATE.root/'listing.json',previous)
        write(STATE.root/'retry.json',failures)
        commit(['catalog/latest-state','catalog/full/characters'],'Checkpoint verified listing-only catalog identities')
    plan_changed=ensure_listing_plan(state,now)
    if os.environ.get('MODE')=='latest':plan_changed=request_listing_now(state,now) or plan_changed
    policy_changed=protect_policy_wait(state,now)
    if plan_changed or policy_changed:
        STATE.save_state(state)
        commit(['catalog/latest-state'],'Persist next collection schedule')
    retry_due=any(failures.get(str(r['dexNo']),{}).get('retryAt',0)<=now or image_due(r,failures,now) for items in previous.get('pending',{}).values() for r in items)
    if now<max(state.get('notBefore',0),image.get('notBefore',0),full.get('notBefore',0)) or (not listing_due(state,now) and not retry_due):
        print('Daily discovery not due');return
    state.update(enabled=True,status='starting',lastRunStartedAt=now,nextRequestAt=max(state.get('nextRequestAt',0),image.get('nextRequestAt',0),full.get('nextRequestAt',0)),requestCount=0)
    STATE.save_state(state)
    def checkpoint():
        paths=['catalog/latest-state','catalog/full/characters']
        if Path('catalog/images').exists():paths.append('catalog/images')
        commit(paths,'Checkpoint daily catalog discovery')
    net=Network(STATE,checkpoint,now+40*60,base_interval=80,jitter=30)
    stage='policy'
    listing_failed=False
    try:
        net.load_policy()
        current=set(previous.get('dexNos',[]))
        queue=previous.get('pending',{})
        if listing_due(net.state,time.time()):
            # Persist the consumed window before requesting, including on failure.
            advance_listing_plan(net.state,time.time())
            STATE.save_state(net.state)
            checkpoint()
            stage='listing'
            net.state['lastListingAttemptAt']=time.time()
            STATE.save_state(net.state)
            result=read_listing(net)
            if result is None:
                listing_failed=True
                STATE.save_state(net.state)
                checkpoint()
            else:
                rows,listing_issues=result
                new_ids={r['dexNo'] for r in rows}
                if current and not current&new_ids:
                    # Keep pending identities and surface the coverage gap, not a permanent stop.
                    net.state['listingWarning']='Latest listing overlap lost; catch-up coverage not guaranteed'
                else:net.state.pop('listingWarning',None)
                current=new_ids
                found=pending(rows,lambda n:read(DETAIL.character_path(n)),listing_issues)
                blocked={e['dexNo'] for e in listing_issues}
                write(STATE.root/'listing-issues.json',listing_issues)
                net.state['listingIssueCount']=len(listing_issues)
                # A conflicting listing identity must not be published from stale queued metadata.
                for url,items in list(queue.items()):
                    queue[url]=[r for r in items if r['dexNo'] not in blocked]
                    if not queue[url]:del queue[url]
                for n in blocked:failures.pop(str(n),None)
                for n in blocked:
                    prior=read(STATE.character_path(n))
                    if prior and prior.get('issues'):STATE.put({**prior,'identityBlocked':True})
                for url,items in found.items():
                    merged={r['dexNo']:r for r in queue.get(url,[])}
                    merged.update({r['dexNo']:{**merged.get(r['dexNo'],{}),**r} for r in items})
                    queue[url]=list(merged.values())
                net.state['lastListing']=time.time()
                net.state['lastSuccess']=net.state['lastListing']
                STATE.save_state(net.state)
        def save_queue():
            write(STATE.root/'listing.json',{'dexNos':sorted(current),'pending':queue})
            write(STATE.root/'retry.json',failures)
            checkpoint()
        seed_listing_records(queue,failures,time.time())
        save_queue()
        # The dex-addressed icon is collected before any detail request or parsing.
        # Both paths share the same Network policy, cooldown, lock and request budget.
        stage='image'
        for items in queue.values():
            for l in items:
                collect_pending_image(l,failures,net,save_queue)
        stage='detail'
        for url,items in list(queue.items()):
            expected={r['dexNo']:r for r in items if failures.get(str(r['dexNo']),{}).get('retryAt',0)<=time.time()}
            if not expected:continue
            def denied(now):
                for n in expected:
                    record_problem(failures,n,POLICY_DENIED,now)
                    failures[str(n)]['retryAt']=now+DAY
                save_queue()
            response=fetch_for_task(net,url,'detail',denied)
            if response is None:continue
            net.state['lastDetailAttemptAt']=time.time()
            if response.status_code!=200:
                for n in expected:record_problem(failures,n,'detail HTTP '+str(response.status_code),time.time())
                save_queue();continue
            try:records,errors=parse(response.text,url,partial=True)
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError) as exc:
                for n in expected:record_problem(failures,n,'detail parse: '+type(exc).__name__+': '+str(exc)[:300],time.time())
                save_queue();continue
            actual={r['dexNo']:r for r in records}
            failed_ids={e.get('dexNo') for e in errors}
            for n,l in expected.items():
                r=actual.get(n)
                reason=None
                if n in failed_ids or not r:reason='missing or invalid form: '+str([e for e in errors if e.get('dexNo') in (None,n)])
                elif any(r.get(k)!=l.get(k) for k in ('source_url','element','formation')):reason='listing/detail identity mismatch'
                old=read(DETAIL.character_path(n))
                if old and (old.get('source_url')!=l['source_url'] or old.get('formation')!=l['formation']):reason='changed source identity or formation'
                if not reason and (not r.get('name') or not r.get('formation') or 'missing identity field' in r.get('issues',[])):
                    reason='missing identity field'
                if not reason and not normalized_name(r['name']).endswith(normalized_name(l['name'])):reason='listing/detail name mismatch'
                if not reason and old and old.get('name') and old['name']!=r['name'] and not (old.get('listingOnly') and normalized_name(r['name']).endswith(normalized_name(old['name']))):
                    reason='changed source name'
                if reason:
                    if reason in ('listing/detail identity mismatch','changed source identity or formation','changed source name','listing/detail name mismatch'):
                        prior=read(STATE.character_path(n))
                        if prior and prior.get('issues'):STATE.put({**prior,'identityBlocked':True})
                    record_problem(failures,n,reason,time.time());save_queue();continue
                url_expected=icon_url(n)
                if r.get('image_source') not in (None,'',url_expected):
                    record_problem(failures,n,'invalid image identity',time.time());save_queue();continue
                r=merge_partial(old,r)
                net.state['lastDetailSuccessAt']=time.time()
                net.state['lastSuccess']=net.state['lastDetailSuccessAt']
                p=icon_path(n)
                if p.exists() and valid_webp(p):r['image_source']=url_expected
                else:r['issues'].append('missing image')
                if r['issues']:
                    record_problem(failures,n,'; '.join(r['issues']),time.time())
                    l['detailAvailable']=True
                    STATE.put({**l,'issues':r['issues'][:],'detailAvailable':True})
                    if not old or old.get('issues'):DETAIL.put(r)
                    save_queue();continue
                if not old or old.get('issues'):
                    r['observedAt']=int(time.time());DETAIL.put(r)
                STATE.put({**l,'issues':[],'detailAvailable':True})
                failures.pop(str(n),None)
                queue[url]=[item for item in queue[url] if item['dexNo']!=n]
                if not queue[url]:del queue[url]
                save_queue()
            # Other forms on a page are not promoted unless independently listed.
        net.state['pendingCount']=sum(len(v) for v in queue.values())
        net.state['retryCount']=len(failures)
        net.state.update(lastRunCompletedAt=time.time(),status='pending_retry' if queue or listing_failed else 'complete',enabled=False,endReason='listing failed; queued work continued' if listing_failed else 'Some characters will retry automatically' if queue else 'daily discovery complete')
    except StopCollection as exc:
        remember_error(net.state,stage,exc,time.time())
        if str(exc)==POLICY_DENIED:
            net.state.update(status='waiting',endReason=str(exc),notBefore=max(net.state.get('notBefore',0),time.time()+DAY))
        elif net.state.get('status') in ('running','starting'):net.state.update(status='waiting',endReason=str(exc))
        print(str(exc),flush=True)
    except Exception as exc:
        # Global faults remain visible and retry later; access-policy stops above are untouched.
        remember_error(net.state,stage,exc,time.time())
        net.state.update(status='error',endReason=str(exc),notBefore=max(net.state.get('notBefore',0),time.time()+3600))
        raise
    finally:
        net.state.update(enabled=False,requestCount=net.count,elapsed=time.time()-net.started,endedAt=time.time())
        STATE.save_state(net.state);checkpoint()
if __name__=='__main__':main()
