"""Read-only image inventory. No network requests or catalog changes."""
import json
from pathlib import Path
from urllib.parse import urlsplit
from collections import Counter

def main():
    root=Path('catalog')
    existing={}
    for name in ('rebuilt-listing.json','branch-additions.json'):
        data=json.loads((root/name).read_text(encoding='utf-8'))
        for c in data['characters'] if isinstance(data,dict) else data:
            existing[int(c['dexNo'])]=c
    rows=[]
    for path in sorted((root/'full/characters').glob('*/*.json')):
        c=json.loads(path.read_text(encoding='utf-8'))
        n=int(c['dexNo'])
        url=c.get('image_source') or ''
        u=urlsplit(url)
        status='candidate' if u.scheme=='https' and u.hostname=='game.technophere.com' and u.path.startswith('/monst/wp-content/uploads/monst-lab/icon/') and not u.username and not u.password else 'review_url'
        if n in existing:
            status='existing_catalog_reference'
        rows.append({'dexNo':n,'name':c.get('name'),'formation':c.get('formation'),'url':url,'status':status})
    result={'counts':dict(Counter(r['status'] for r in rows)),'records':rows}
    Path('image-plan.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result['counts'],ensure_ascii=False))
if __name__=='__main__': main()
