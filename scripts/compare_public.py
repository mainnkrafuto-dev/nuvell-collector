"""Read-only comparison of public roles and local catalog. No catalog writes."""
import json, re, hashlib, argparse
from pathlib import Path
from collections import Counter
from urllib.request import urlopen
URL='https://docs.google.com/spreadsheets/d/1Yz98dZ_y8jNYJU-lJm1rXC20xYhvwTEfBOwmCDaKaO0/gviz/tq?tqx=out:json&sheet=roles'
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def parse(raw):
    s=raw.decode('utf-8-sig')
    t=json.loads(s[s.index('{'):s.rindex('}')+1])['table']
    labels=[c.get('label','').partition(' ') for c in t['cols']]
    keys=[x[0] for x in labels]
    rows=[dict(zip(keys,[c.get('v') if c else None for c in r['c']])) for r in t['rows']]
    if labels[0][2].isdigit(): rows.insert(0,dict(zip(keys,[x[2] or None for x in labels])))
    result={}
    for r in rows:
        n=str(r.get('role_id',''))
        if not n.isdigit(): continue
        n=int(n)
        if n in result: raise ValueError(f'duplicate public ID {n}')
        result[n]=r
    return result
def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path);p.add_argument('--output',type=Path,default=Path('comparison.json'));args=p.parse_args()
    raw=args.source.read_bytes() if args.source else urlopen(URL,timeout=60).read(30_000_000)
    public=parse(raw)
    target={}
    for name in ('rebuilt-listing.json','branch-additions.json'):
        d=read(Path('catalog')/name)
        for r in d['characters'] if isinstance(d,dict) else d: target[int(r['dexNo'])]=r
    overlap=target.keys() & public.keys()
    fields=sorted(k for k in next(iter(public.values())) if k)
    def present(v): return v is not None and str(v).strip() not in ('','待公開')
    details=[]
    for n in sorted(target):
        t=target[n];r=public.get(n,{})
        path=Path('catalog/full/characters')/f'{n//100:04d}'/f'{n}.json'
        local=read(path) if path.exists() else {}
        details.append({'dexNo':n,'localName':t.get('name'),'publicName':r.get('role_name_jp'),'localForm':t.get('formation'),'publicForm':r.get('role_form'),'localSubtype':t.get('subtype'),'publicTags':r.get('role_class'),'publicBaseId':r.get('base_role_id'),'localComplete':bool(local and not local.get('issues')),'publicPresent':n in public,'publicMissingFields':[k for k in fields if not present(r.get(k))]})
    report={'source':URL,'sourceSha256':hashlib.sha256(raw).hexdigest(),'publicCount':len(public),'targetCount':len(target),'matched':len(overlap),'targetOnly':sorted(target.keys()-public.keys()),'publicOnly':sorted(public.keys()-target.keys()),'fieldCoverage':{k:sum(present(public[n].get(k)) for n in overlap) for k in fields},'publicForms':dict(Counter(str(public[n].get('role_form')) for n in overlap)),'details':details}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('details','publicOnly','targetOnly')},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
