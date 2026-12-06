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
def main():
    now=time.time()
    state=STATE.state()
    image=read(Path('catalog/image-state/progress.json'),{})
    control=read(Path('catalog/image-state/control.json'),{})
    full=DETAIL.state()
    if not ready(FULL) or image.get('status')!='complete' or not control.get('autoResume') or image.get('manualReview') or state.get('manualReview') or state.get('paused'):
        print('Daily discovery blocked by collection stage or manual control');return
    if now<max(state.get('lastSuccess',0)+DAY,state.get('notBefore',0),image.get('notBefore',0),full.get('notBefore',0)):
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
        response=net.fetch(LIST)
        if response.status_code!=200:net.stop('latest listing unavailable',3600)
        rows=cards(response.text)
        previous=read(STATE.root/'listing.json',{})
        old_ids=set(previous.get('dexNos',[]))
        current={r['dexNo'] for r in rows}
        if old_ids and not old_ids&current:
            raise ValueError('Latest listing overlap lost; manual catch-up required')
        queue=pending(rows,lambda n:read(DETAIL.character_path(n)))
        for url,items in previous.get('pending',{}).items():
            existing={r['dexNo'] for r in queue.get(url,[])}
            for row in items:
                if row['dexNo'] not in existing:queue.setdefault(url,[]).append(row)
        write(STATE.root/'listing.json',{'dexNos':sorted(current),'pending':queue})
        checkpoint()
        for url,items in list(queue.items()):
            response=net.fetch(url)
            if response.status_code!=200:net.stop('latest detail unavailable',3600)
            records,errors=parse(response.text,url)
            expected={r['dexNo']:r for r in items}
            actual={r['dexNo']:r for r in records}
            if errors or any(n not in actual or actual[n].get('issues') or actual[n]['element']!=r['element'] or actual[n]['formation']!=r['formation'] for n,r in expected.items()):
                raise ValueError('Unresolved latest detail '+url)
            fresh=[]
            for r in records:
                n=r['dexNo'];old=read(DETAIL.character_path(n))
                if old and old.get('source_url')!=r['source_url']:raise ValueError('Changed source identity')
                if (not old or old.get('issues')) and not r.get('issues'):
                    r['observedAt']=int(time.time());fresh.append(r)
            # Validate and collect new icons before publishing any new detail.
            for r in fresh:
                n=r['dexNo'];url_expected=f'https://game.technophere.com/monst/wp-content/uploads/monst-lab/icon/{n}.webp'
                if r.get('image_source')!=url_expected:raise ValueError(f'Invalid image identity {n}')
                p=Path('catalog/images')/f'{n//100:04d}'/f'{n}.webp'
                if not p.exists() or not valid_webp(p):
                    image_response=net.fetch(url_expected)
                    if image_response.status_code!=200:net.stop('latest image unavailable',3600)
                    save_image(image_response.content,p)
                    checkpoint()
            for r in fresh:DETAIL.put(r)
            for n,listing in expected.items():
                if n in {r['dexNo'] for r in fresh}:
                    STATE.put({**listing,'issues':[]})
            del queue[url]
            write(STATE.root/'listing.json',{'dexNos':sorted(current),'pending':queue})
            checkpoint()
        net.state.update(lastSuccess=time.time(),status='complete',enabled=False)
    except StopCollection as exc:
        if net.state.get('status') in ('running','starting'):net.state.update(status='waiting',endReason=str(exc))
        print(str(exc),flush=True)
    except Exception as exc:
        net.state.update(status='review',manualReview=True,endReason=str(exc))
        raise
    finally:
        net.state.update(enabled=False,requestCount=net.count,elapsed=time.time()-net.started,endedAt=time.time())
        STATE.save_state(net.state);checkpoint()
if __name__=='__main__':main()
