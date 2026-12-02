import subprocess
import time

def checkpoint(paths, message):
    def run(args, check=True):
        return subprocess.run(['git', *args], check=check, timeout=120)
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
        if run(['rebase','origin/main'],False).returncode != 0:
            run(['rebase','--abort'],False)
            raise RuntimeError('Checkpoint conflict; recovery artifact required')
        time.sleep(2**attempt)
    raise RuntimeError('Checkpoint push failed; recovery artifact required')
