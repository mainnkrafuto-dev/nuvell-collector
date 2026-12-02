"""Offline image inventory. No network requests or catalog changes."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter
from PIL import Image

def valid_webp(path):
    with path.open('rb') as f:
        header = f.read(12)
    if not (len(header) == 12 and header[:4] == b'RIFF' and header[8:] == b'WEBP' and int.from_bytes(header[4:8], 'little') + 8 == path.stat().st_size):
        return False
    try:
        with Image.open(path) as im:
            if im.format != 'WEBP' or not (0 < im.width <= 2048 and 0 < im.height <= 2048):
                return False
            im.load()
        return True
    except (OSError, ValueError, Image.DecompressionBombError):
        return False

def inventory(root, folders):
    existing = set()
    for folder in folders:
        for p in folder.rglob('*.webp'):
            if p.stem.isdecimal() and valid_webp(p):
                existing.add(int(p.stem))
    rows = []
    for path in sorted((root/'characters').glob('*/*.json')):
        c = json.loads(path.read_text(encoding='utf-8'))
        n = int(c['dexNo'])
        url = c.get('image_source') or ''
        u = urlsplit(url)
        expected = f'/monst/wp-content/uploads/monst-lab/icon/{n}.webp'
        valid = (u.scheme, u.netloc, u.path, u.query, u.fragment) == ('https', 'game.technophere.com', expected, '', '')
        status = 'review_url' if not valid else 'present' if n in existing else 'candidate'
        rows.append({'dexNo': n, 'name': c.get('name'), 'formation': c.get('formation'), 'url': url, 'status': status})
    return {'counts': dict(Counter(r['status'] for r in rows)), 'records': rows}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path('catalog/full'))
    parser.add_argument('--existing', type=Path, nargs='*', default=[Path('catalog/images')])
    parser.add_argument('--output', type=Path, default=Path('image-plan.json'))
    args = parser.parse_args()
    result = inventory(args.root, args.existing)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result['counts'], ensure_ascii=False))

if __name__ == '__main__':
    main()
