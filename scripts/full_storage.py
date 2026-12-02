"""Bounded JSON shards with atomic writes and integrity checks."""
import json
import os
import tempfile
import shutil
from pathlib import Path

MAX_BYTES = 64000

def read(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def write(path, value):
    path = Path(path)
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')
    if len(data) > MAX_BYTES:
        raise ValueError(f'shard exceeds limit: {path}: {len(data)}')
    path.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(path.parent).free < max(64*1024*1024, len(data)*4):
        raise OSError('Insufficient disk space for safe checkpoint')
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

class Storage:
    def __init__(self, root):
        self.root = Path(root)

    def character_path(self, n):
        n = int(n)
        if n <= 0:
            raise ValueError('invalid dex number')
        return self.root / 'characters' / f'{n//100:04d}' / f'{n}.json'

    def put(self, record):
        path = self.character_path(record['dexNo'])
        previous = read(path)
        if previous and previous['dexNo'] != record['dexNo']:
            raise ValueError('identity mismatch')
        if previous and not previous.get('issues') and record.get('issues'):
            return False
        write(path, record)
        return True

    def page_path(self, n):
        n = int(n)
        return self.root / 'pages' / f'{n//100:04d}' / f'{n}.json'

    def state(self):
        return read(self.root / 'progress.json', {'enabled': False, 'notBefore': 0, 'failures': 0})

    def save_state(self, state):
        write(self.root / 'progress.json', state)
