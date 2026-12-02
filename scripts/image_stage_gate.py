"""Fail closed until the detail stage is complete. No network access."""
from pathlib import Path
from full_storage import read

def ready(root):
    state = read(root / 'progress.json', {})
    audit = read(root / 'audit.json', {})
    return (
        state.get('enabled') is False
        and state.get('complete') is True
        and state.get('status') == 'complete'
        and not state.get('reviewRequired')
        and isinstance(audit.get('total'), int)
        and audit['total'] > 0
        and all(audit.get(k) == 0 for k in ('missing', 'invalidSource', 'pendingPages', 'reviewPages'))
    )

if __name__ == '__main__':
    if not ready(Path('catalog/full')):
        raise SystemExit('Image stage blocked: detail collection or review is incomplete.')
    print('Detail stage complete; image stage eligible.')
