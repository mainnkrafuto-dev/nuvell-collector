"""Full catalog collection. Disabled by default; offline audit is always available."""
import argparse
import re
import subprocess
from git_checkpoint import checkpoint as git_checkpoint
import time
from pathlib import Path
from urllib.parse import urldefrag
from full_parser import parse, revalidate_saved_stats
from full_storage import Storage, read, write
from full_network import Network, StopCollection

ROOT = Path('catalog')
STORE = Storage(ROOT/'full')

def checkpoint():
    git_checkpoint(['catalog/full'], 'Checkpoint full catalog')

def targets():
    result = {}
    for name in ('rebuilt-listing.json','branch-additions.json'):
        data = read(ROOT/name)
        for c in data['characters'] if isinstance(data,dict) else data:
            result[int(c['dexNo'])] = c
    return result

def ingest(html,url,expected):
    records, errors = parse(html,url)
    actual = set()
    for record in records:
        record['observedAt'] = int(time.time())
        STORE.put(record)
        saved = read(STORE.character_path(record['dexNo']))
        if saved and not saved.get('issues'):
            actual.add(record['dexNo'])
    missing = sorted(set(expected)-actual)
    return {'url':url,'expected':sorted(expected),'observed':sorted(r['dexNo'] for r in records),
            'missing':missing,'errors':errors,'complete':not missing and not errors and bool(records)}

def retry_candidates(pages, store, target):
    from review_report import build
    approved = {929,1288,1683,1742,2401,3086,3645,3646,3647,3814,3975,
                7366,7480,7770,7991,8196,8529,8657,8886,8927,8931,8932,9202}
    return [(r['page'], pages[r['page']]) for r in build(store, target)['pages']
            if r['page'] in approved and r['page'] in pages
            and r['category'] == 'legacy_super_type_missing'
            and not (read(store.page_path(r['page'])) or {}).get('legacyRetryAttempted')]

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--offline',action='store_true')
    cli.add_argument('--retry-legacy-super', action='store_true', help='Only retry reviewed legacy super-type failures from approved pages')
    args = cli.parse_args()
    target = targets()
    pages = {}
    invalid = []
    for n,c in target.items():
        url = urldefrag(c.get('source_url',''))[0]
        match = re.fullmatch(r'https://game\.technophere\.com/monst/char/(\d+)/',url)
        if match:
            pages.setdefault(int(match[1]),[]).append(n)
        else:
            invalid.append(n)
    state = STORE.state()
    for n,expected in pages.items():
        cached = ROOT/'branches'/f'{n}.html'
        if cached.exists() and not STORE.page_path(n).exists():
            report = ingest(cached.read_text(encoding='utf-8'),f'https://game.technophere.com/monst/char/{n}/',expected)
            write(STORE.page_path(n),report)
    # Revalidate only proven obsolete stat requirements; preserve all other errors.
    for n,expected in pages.items():
        report = read(STORE.page_path(n))
        if not report:
            continue
        for dex in report.get('observed',[]):
            record = read(STORE.character_path(dex))
            if not record:
                continue
            if revalidate_saved_stats(record):
                STORE.put(record)
        report['missing'] = [dex for dex in expected if not (read(STORE.character_path(dex)) or {}).get('stats') or (read(STORE.character_path(dex)) or {}).get('issues')]
        report['complete'] = not report['missing'] and not report['errors'] and bool(report['observed'])
        write(STORE.page_path(n),report)
    def audit():
        missing = []
        for n in target:
            record = read(STORE.character_path(n))
            if not record or record.get('dexNo') != n or not record.get('stats') or record.get('issues'):
                missing.append(n)
        for bucket in sorted({n//100 for n in target}):
            write(STORE.root/'audit'/f'{bucket:04d}.json',{'missing':[n for n in missing if n//100==bucket],
                  'invalidSource':[n for n in invalid if n//100==bucket]})
        write(STORE.root/'audit.json',{'total':len(target),'missing':len(missing),'invalidSource':len(invalid),'pages':len(pages),'pendingPages':sum(not STORE.page_path(n).exists() for n in pages),'reviewPages':sum(1 for n in pages if STORE.page_path(n).exists() and not (read(STORE.page_path(n)) or {}).get('complete'))})
        return missing
    audit()
    selected = retry_candidates(pages, STORE, target)
    print('Approved legacy retry pages:', [n for n, _ in selected], flush=True)
    if args.offline:
        return
    if not state.get('enabled') or time.time()<state.get('notBefore',0):
        return
    net = Network(STORE,checkpoint,time.time()+350*60)
    # Preserve the last actual collection, including interrupted runs, before resetting counters.
    previous = net.state
    if previous.get('startedAt') and previous.get('status') and previous.get('requestCount') is not None:
        snapshot = {k: previous.get(k) for k in ('startedAt','endedAt','status','endReason','elapsed','requestCount')}
        if not snapshot['endedAt']:
            snapshot.update(status='interrupted', endReason='interrupted; last checkpoint only', endedAt=previous.get('heartbeatAt'), estimated=True)
        previous['lastRun'] = snapshot
    net.state.update(complete=False, reviewRequired=False, status='running', startedAt=time.time(), heartbeatAt=time.time(), requestCount=0, elapsed=0, lastError=None, endReason=None, endedAt=None, stoppedAt=None, retryAfter=None)
    STORE.save_state(net.state)
    checkpoint()
    try:
        retry_ids = {n for n, _ in selected}
        pending = selected + ([] if args.retry_legacy_super else [(n,ns) for n,ns in pages.items() if not STORE.page_path(n).exists()])
        if pending:
            net.load_policy()
        consecutive = 0
        for n,ns in pending:
            url = f'https://game.technophere.com/monst/char/{n}/'
            response = net.fetch(url)
            if response.status_code != 200:
                net.state['enabled'] = False
                net.stop(f'HTTP {response.status_code}: {url}',86400)
            if n in retry_ids:
                # A successful retry must provide every expected missing form before replacing the report.
                parsed, errors = parse(response.text, url)
                prior = read(STORE.page_path(n))
                needed = set(prior.get('missing', []))
                clean = {r['dexNo'] for r in parsed if not r.get('issues')}
                if errors or not needed.issubset(clean):
                    prior['legacyRetryAttempted'] = True
                    prior['legacyRetryErrors'] = errors
                    prior['legacyRetryMissing'] = sorted(needed-clean)
                    write(STORE.page_path(n), prior)
                    checkpoint()
                    print('Legacy retry remains under review: '+url, flush=True)
                    continue
            report = ingest(response.text,url,ns)
            if n in retry_ids:
                report['legacyRetryAttempted'] = True
            write(STORE.page_path(n),report)
            audit()
            checkpoint()
            consecutive = consecutive + 1 if not report['observed'] else 0
            if not report['observed']:
                net.state['enabled'] = False
                net.stop('systemic parse review required: '+url,0)
        missing = audit()
        net.state['enabled'] = False
        summary = read(STORE.root/'audit.json')
        clean = bool(target) and all(summary[k] == 0 for k in ('missing','invalidSource','pendingPages','reviewPages'))
        net.state['complete'] = clean
        net.state['reviewRequired'] = not clean
        STORE.save_state(net.state)
    except StopCollection as exc:
        if net.state.get('status') == 'running':
            net.state.update(status='waiting' if str(exc)=='time budget exhausted' else 'stopped', endReason=str(exc), endedAt=time.time())
            if str(exc)!='time budget exhausted':
                net.state['enabled']=False
        print(str(exc),flush=True)
    except Exception as exc:
        net.state.update(enabled=False, status='error', endReason=type(exc).__name__, endedAt=time.time())
        raise
    finally:
        if net.state.get('complete') or net.state.get('reviewRequired') and not net.state.get('enabled') and net.state.get('status')=='running':
            net.state.update(status='complete' if net.state.get('complete') else 'review', endedAt=time.time(), endReason='collection finished')
        net.state.update(requestCount=net.count, elapsed=time.time()-net.started)
        STORE.save_state(net.state)
        audit()
        checkpoint()

if __name__ == '__main__':
    main()
