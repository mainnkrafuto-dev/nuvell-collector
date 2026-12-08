"""Daily incremental detail discovery, using the existing collection lock."""
import time
from pathlib import Path
from full_storage import Storage,read,write
from full_network import Network,StopCollection
from full_parser import parse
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

def record_problem(failures, n, reason, now):
    key=str(n)
    old=failures.get(key,{})
    attempts=old.get('attempts',0)+1
    failures[key]={'reason':reason,'attempts':attempts,'retryAt':now+min(DAY,RETRY*2**min(attempts-1,2))}

def main():
    now=time.time()
    state=STATE.state()
    image=read(Path('catalog/image-state/progress.json'),{})
    control=read(Path('catalog/image-state/control.json'),{})
    full=DETAIL.state()
    if not ready(FULL) or image.get('status')!='complete' or not control.get('autoResume') or image.get('manualReview') or state.get('manualReview') or state.get('paused'):
        print('Daily discovery blocked by collection stage or manual control');return
    previous=read(STATE.root/'listing.json',{})
    failures=read(STATE.root/'retry.json',{})
    retry_due=any(v.get('retryAt',0)<=now for v in failures.values()) or any(str(r['dexNo']) not in failures for items in previous.get('pending',{}).values() for r in items)
    if now<max(state.get('notBefore',0),image.get('notBefore',0),full.get('notBefore',0)) or (now<state.get('lastListing',state.get('lastSuccess',0))+DAY and not retry_due):
        print('Daily discovery not due');return
    state.update(enabled=True,status='starting',nextRequestAt=max(state.get('nextRequestAt',0),image.get('nextRequestAt',0),full.get('nextRequestAt',0)),requestCount=0)
    STATE.save_state(state)
    def checkpoint():
        paths=['catalog/latest-state','catalog/full/characters']
        if Path('catalog/images').exists():paths.append('catalog/images')
        commit(paths,'Checkpoint daily catalog discovery')
    net=Network(STATE,checkpoint,now+40*60,base_interval=80,jitter=30)
    try:
        net.load_policy()
        current=set(previous.get('dexNos',[]))
        queue=previous.get('pending',{})
        if now>=state.get('lastListing',state.get('lastSuccess',0))+DAY or not current:
            response=net.fetch(LIST)
            if response.status_code!=200:net.stop('latest listing unavailable',3600)
            listing_issues=[]
            rows=cards(response.text,listing_issues)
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
            for url,items in found.items():
                merged={r['dexNo']:r for r in queue.get(url,[])}
                merged.update({r['dexNo']:r for r in items})
                queue[url]=list(merged.values())
            net.state['lastListing']=time.time()
            STATE.save_state(net.state)
        def save_queue():
            write(STATE.root/'listing.json',{'dexNos':sorted(current),'pending':queue})
            write(STATE.root/'retry.json',failures)
            checkpoint()
        save_queue()
        for url,items in list(queue.items()):
            expected={r['dexNo']:r for r in items if failures.get(str(r['dexNo']),{}).get('retryAt',0)<=time.time()}
            if not expected:continue
            response=net.fetch(url)
            if response.status_code!=200:
                for n in expected:record_problem(failures,n,'detail HTTP '+str(response.status_code),time.time())
                save_queue();continue
            try:records,errors=parse(response.text,url)
            except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError) as exc:
                for n in expected:record_problem(failures,n,'detail parse: '+type(exc).__name__+': '+str(exc)[:300],time.time())
                save_queue();continue
            actual={r['dexNo']:r for r in records}
            failed_ids={e.get('dexNo') for e in errors}
            for n,l in expected.items():
                r=actual.get(n)
                reason=None
                if n in failed_ids or not r:reason='missing or invalid form: '+str([e for e in errors if e.get('dexNo') in (None,n)])
                elif r.get('issues'):reason='; '.join(r['issues'])
                elif any(r.get(k)!=l.get(k) for k in ('source_url','element','formation')):reason='listing/detail identity mismatch'
                old=read(DETAIL.character_path(n))
                if old and (old.get('source_url')!=l['source_url'] or (not old.get('issues') and old.get('formation')!=l['formation'])):reason='changed source identity or formation'
                if reason:
                    record_problem(failures,n,reason,time.time());save_queue();continue
                url_expected=f'https://game.technophere.com/monst/wp-content/uploads/monst-lab/icon/{n}.webp'
                if r.get('image_source')!=url_expected:
                    record_problem(failures,n,'invalid image identity',time.time());save_queue();continue
                p=Path('catalog/images')/f'{n//100:04d}'/f'{n}.webp'
                if not p.exists() or not valid_webp(p):
                    image_response=net.fetch(url_expected)
                    if image_response.status_code!=200:
                        record_problem(failures,n,'image HTTP '+str(image_response.status_code),time.time());save_queue();continue
                    try:save_image(image_response.content,p)
                    except (ValueError,OSError) as exc:
                        record_problem(failures,n,'invalid image: '+str(exc),time.time());save_queue();continue
                    checkpoint()
                if not old or old.get('issues'):
                    r['observedAt']=int(time.time());DETAIL.put(r)
                STATE.put({**l,'issues':[]})
                failures.pop(str(n),None)
                queue[url]=[item for item in queue[url] if item['dexNo']!=n]
                if not queue[url]:del queue[url]
                save_queue()
            # Other forms on a page are not promoted unless independently listed.
        net.state['pendingCount']=sum(len(v) for v in queue.values())
        net.state['retryCount']=len(failures)
        net.state.update(lastSuccess=time.time(),status='pending_retry' if queue else 'complete',enabled=False,endReason='Some characters will retry automatically' if queue else 'daily discovery complete')
    except StopCollection as exc:
        if net.state.get('status') in ('running','starting'):net.state.update(status='waiting',endReason=str(exc))
        print(str(exc),flush=True)
    except Exception as exc:
        # Global faults remain visible and retry later; access-policy stops above are untouched.
        net.state.update(status='error',endReason=str(exc),notBefore=max(net.state.get('notBefore',0),time.time()+3600))
        raise
    finally:
        net.state.update(enabled=False,requestCount=net.count,elapsed=time.time()-net.started,endedAt=time.time())
        STATE.save_state(net.state);checkpoint()
if __name__=='__main__':main()
