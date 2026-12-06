"""Single reviewed page recovery; never resume the general crawler."""
import time
from collect_full import STORE, targets, checkpoint
from full_network import Network, StopCollection
from full_parser import parse
from full_storage import read, write
from urllib.parse import urldefrag
import subprocess
import sys

def main():
    n = 3157
    url = 'https://game.technophere.com/monst/char/3156/'
    audit = read(STORE.root/'audit.json')
    state = STORE.state()
    if audit['missing'] == 0 and audit['reviewPages'] == 0:
        print('Already complete')
        return
    assert audit['missing']==1 and audit['reviewPages']==1 and audit['pendingPages']==0
    assert not state.get('enabled') and not state.get('manualReview')
    assert time.time() >= max(state.get('notBefore',0),state.get('nextRequestAt',0))
    assert urldefrag(targets()[n]['source_url'])[0]==url
    prior = read(STORE.page_path(3156))
    assert prior['missing']==[n] and prior['expected']==[n]
    # Use the same network policy, but persist disabled state even during checkpoints
    # so scheduled jobs cannot inadvertently resume general collection.
    net = Network(STORE, checkpoint, time.time()+480)
    net.state.update(enabled=True, status='running', startedAt=time.time(), requestCount=0, lastError=None)
    def safe_checkpoint():
        STORE.save_state(dict(net.state,enabled=False))
        checkpoint()
    net.checkpoint = safe_checkpoint
    try:
        net.load_policy()
        response = net.fetch(url)
        if response.status_code != 200:
            net.stop('HTTP '+str(response.status_code),86400)
        records, errors = parse(response.text,url)
        matches = [x for x in records if x['dexNo']==n]
        if errors or len(matches)!=1 or matches[0].get('issues') or matches[0].get('race')!='亜人':
            print('Review required:',errors,[(x['dexNo'],x.get('issues')) for x in matches])
            raise RuntimeError('Jecht verification failed; no character replaced')
        record=matches[0]
        record['observedAt']=int(time.time())
        STORE.put(record)
        write(STORE.page_path(3156),dict(url=url,expected=[n],observed=sorted(x['dexNo'] for x in records),missing=[],errors=[],complete=True))
        subprocess.run([sys.executable,'scripts/collect_full.py','--offline'],check=True)
        a=read(STORE.root/'audit.json')
        assert a['total']==3987 and all(a[k]==0 for k in ('missing','invalidSource','pendingPages','reviewPages')),a
        net.state.update(status='complete',complete=True,reviewRequired=False,endReason='collection finished',lastError=None)
        print(a)
    except StopCollection as exc:
        net.state.update(status='review',complete=False,reviewRequired=True)
        print(str(exc))
        raise
    except Exception:
        net.state.update(status='review',complete=False,reviewRequired=True)
        raise
    finally:
        net.state.update(enabled=False,endedAt=time.time(),requestCount=net.count,elapsed=time.time()-net.started)
        STORE.save_state(net.state)
        checkpoint()

if __name__=='__main__':
    main()
