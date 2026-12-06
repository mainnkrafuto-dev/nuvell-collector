"""Second stage. Explicit opt-in, after detail collection and review."""
import argparse
import io
import os
import tempfile
import shutil
import subprocess
from git_checkpoint import checkpoint as git_checkpoint
import time
from pathlib import Path
from PIL import Image
from full_storage import Storage, read
from full_network import Network, StopCollection
from image_stage_gate import ready
from plan_images import inventory

ROOT = Path('catalog/full')
IMAGES = Path('catalog/images')
STATE = Storage(Path('catalog/image-state'))

def save_image(data, path):
    if len(data) > 2_000_000:
        raise ValueError('image too large')
    with Image.open(io.BytesIO(data)) as im:
        if im.format != 'WEBP' or not (0 < im.width <= 2048 and 0 < im.height <= 2048):
            raise ValueError('unexpected image format or dimensions')
        im.load()
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(path.parent).free < max(64*1024*1024, len(data)*4):
        raise OSError('Insufficient disk space for image checkpoint')
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        if os.name == 'posix':
            dirfd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--execute', action='store_true')
    cli.add_argument('--existing', nargs='*', type=Path, default=[])
    args = cli.parse_args()
    plan = inventory(ROOT, [IMAGES, *args.existing])
    print(plan['counts'], flush=True)
    if not args.execute:
        return
    if not ready(ROOT):
        raise SystemExit('Detail stage incomplete')
    state = STATE.state()
    detail = read(ROOT / 'progress.json', {})
    state['nextRequestAt'] = max(state.get('nextRequestAt', 0), detail.get('nextRequestAt', 0))
    state['notBefore'] = max(state.get('notBefore', 0), detail.get('notBefore', 0))
    if time.time() < state['notBefore']:
        raise SystemExit('Cooldown active')
    if state.get('endReason') == 'access denied; manual review required' or state.get('endReason') == 'unexpected redirect; manual review required':
        raise SystemExit('Manual review required')
    if state.get('manualReview'):
        raise SystemExit('Manual review required')
    if state.get('requestCount') is not None:
        state['lastRun'] = {k: state[k] for k in ('requestCount','elapsed','endedAt','endReason') if k in state}
    for k in ('endReason','endedAt','heartbeatAt','lastError','retryAfter','stoppedAt'):
        state.pop(k,None)
    state.update(enabled=True,status='starting',startedAt=time.time(),requestCount=0,elapsed=0)
    STATE.save_state(state)
    def checkpoint():
        paths = ['catalog/image-state']
        if IMAGES.exists():
            paths.append(str(IMAGES))
        git_checkpoint(paths, 'Checkpoint image collection', protected_paths=[
            'scripts/collect_images.py', 'scripts/git_checkpoint.py',
            'scripts/full_network.py', 'scripts/full_storage.py',
            'scripts/plan_images.py', 'scripts/image_stage_gate.py',
            '.github/workflows/collect-images.yml',
            'catalog/full/characters', 'catalog/full/audit.json', 'catalog/full/progress.json'
        ])
    net = Network(STATE, checkpoint, time.time() + 350*60, base_interval=max(10, state.get('imageInterval', 10)), jitter=0)
    try:
        pending = [r for r in plan['records'] if r['status'] == 'candidate']
        if pending:
            net.load_policy()
        for row in pending:
            response = net.fetch(row['url'])
            if response.status_code != 200:
                net.stop(f"Image HTTP {response.status_code}", 86400)
            n = row['dexNo']
            save_image(response.content, IMAGES / f'{n//100:04d}' / f'{n}.webp')
            net.state['consecutive429'] = 0
            STATE.save_state(net.state)
            checkpoint()
        final = inventory(ROOT, [IMAGES, *args.existing])
        unresolved = final['counts'].get('review_url',0) + final['counts'].get('candidate',0)
        net.state.update(status='review' if unresolved else 'complete', enabled=False, manualReview=bool(unresolved))
    except StopCollection as exc:
        if str(exc) == 'time budget exhausted' or net.state.get('status') == 'running':
            net.state.update(status='waiting' if str(exc)=='time budget exhausted' else 'stopped', endReason=str(exc))
        if str(exc) == 'HTTP 429':
            net.state['imageInterval'] = min(300, max(10, net.base_interval) * 2)
            net.state['consecutive429'] = net.state.get('consecutive429', 0) + 1
            if net.state['consecutive429'] >= 3:
                net.state.update(manualReview=True, status='review')
        elif str(exc) not in ('time budget exhausted', 'server error', 'ConnectionError', 'Timeout', 'ReadTimeout', 'ConnectTimeout', 'ChunkedEncodingError', 'robots unavailable'):
            net.state['manualReview'] = True
        print(str(exc), flush=True)
    except Exception as exc:
        net.state.update(status='error', endReason=type(exc).__name__, manualReview=True)
        raise
    finally:
        net.state.update(enabled=not net.state.get('manualReview') and net.state.get('status') in ('waiting','cooldown'), endedAt=time.time(), requestCount=net.count)
        STATE.save_state(net.state)
        checkpoint()

if __name__ == '__main__':
    main()
