import argparse
import hashlib
import json
from pathlib import Path

def manifest(root):
    root = Path(root)
    entries = {}
    for p in sorted(root.rglob('*')):
        if p.is_symlink():
            raise ValueError('Unexpected symlink: '+str(p))
        if p.is_file() and p.name != 'recovery-manifest.json':
            h = hashlib.sha256()
            with p.open('rb') as f:
                for chunk in iter(lambda:f.read(65536),b''):
                    h.update(chunk)
            entries[p.relative_to(root).as_posix()] = {'bytes':p.stat().st_size,'sha256':h.hexdigest()}
    if not entries:
        raise ValueError('Empty recovery directory')
    return entries

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('root',type=Path)
    cli.add_argument('--verify',action='store_true')
    args = cli.parse_args()
    p = args.root/'recovery-manifest.json'
    actual = manifest(args.root)
    if args.verify:
        if json.loads(p.read_text()) != actual:
            raise SystemExit('Recovery integrity mismatch')
    else:
        p.write_text(json.dumps(actual,indent=2),encoding='utf-8')
    print('Recovery files:',len(actual))

if __name__ == '__main__':
    main()
