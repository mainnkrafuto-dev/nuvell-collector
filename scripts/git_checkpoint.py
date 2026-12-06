import subprocess
import time
import os

def checkpoint(paths, message, protected_paths=None):
    protected_paths = ['scripts', '.github/workflows'] if protected_paths is None else list(protected_paths)
    def run(args, check=True):
        return subprocess.run(['git', *args], check=check, timeout=120)
    # Never continue collecting after a code-changing rebase.
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        run(['fetch','origin','main'])
        changed = subprocess.check_output(['git','diff','--name-only','HEAD','origin/main','--',*protected_paths],text=True,timeout=120).strip()
        if changed:
            raise RuntimeError('Collector code changed; restart with latest checkout')
    run(['add','--',*paths])
    diff = run(['diff','--cached','--quiet'],False).returncode
    if diff == 1:
        run(['commit','-m',message])
    elif diff != 0:
        raise RuntimeError('Cannot inspect staged changes')
    for attempt in range(3):
        if run(['push','origin','HEAD:main'],False).returncode == 0:
            return
        if attempt == 2:
            break
        run(['fetch','origin','main'])
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            changed = subprocess.check_output(['git','diff','--name-only','HEAD','origin/main','--',*protected_paths],text=True,timeout=120).strip()
            if changed:
                raise RuntimeError('Collector code changed during checkpoint; restart required')
        if run(['rebase','origin/main'],False).returncode != 0:
            run(['rebase','--abort'],False)
            raise RuntimeError('Checkpoint conflict; recovery artifact required')
        time.sleep(2**attempt)
    raise RuntimeError('Checkpoint push failed; recovery artifact required')
