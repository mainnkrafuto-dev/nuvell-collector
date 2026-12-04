"""Read-only audit of remaining reviewed pages after offline revalidation."""
import json
from collections import Counter
from pathlib import Path
from full_storage import Storage, read
from collect_full import targets
from urllib.parse import urldefrag

def build(store, target):
    rows = []
    for path in sorted((store.root / 'pages').glob('*/*.json')):
        report = read(path)
        if report.get('complete'):
            continue
        missing = []
        for n in report.get('missing', []):
            record = read(store.character_path(n))
            missing.append({'dexNo': n, 'saved': record is not None,
                            'issues': (record or {}).get('issues', []),
                            'formation': (record or {}).get('formation')})
        errors = report.get('errors', [])
        url = report.get('url')
        expected = report.get('expected', [])
        source_matches = bool(expected) and all(
            n in target and urldefrag(target[n].get('source_url', ''))[0] == url
            for n in expected)
        old_super = bool(errors) and all(
            e.get('reason') == 'no valid forms' or
            (e.get('reason') == 'invalid basic tags' and len(e.get('tags', [])) == 6
             and e['tags'][4] in ('超バランス','超パワー','超スピード','超砲撃')
             and e['tags'][0] == 'No.' + str(e.get('dexNo'))
             and e['tags'][1] in ('火','水','木','光','闇')
             and e['tags'][3] in ('反射','貫通'))
            for e in errors) and any(e.get('reason') == 'invalid basic tags' for e in errors)
        category = ('legacy_super_type_missing' if old_super and source_matches and missing
                    and all(not m['saved'] for m in missing)
                    else 'saved_record_issues' if any(m['saved'] for m in missing)
                    else 'manual_review')
        rows.append({'page': int(path.stem), 'url': url, 'category': category,
                     'expected': expected, 'observed': report.get('observed', []),
                     'missing': missing, 'errors': errors})
    return {'reviewPages': len(rows), 'categories': dict(Counter(r['category'] for r in rows)),
            'pages': rows}

if __name__ == '__main__':
    result = build(Storage('catalog/full'), targets())
    print(json.dumps(result, ensure_ascii=False, indent=2))
