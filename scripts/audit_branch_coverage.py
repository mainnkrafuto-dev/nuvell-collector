"""Offline audit of alternative forms not represented in the current catalog."""
import json
from pathlib import Path
from collections import Counter,defaultdict
from urllib.parse import urldefrag
def read(p):return json.loads(p.read_text())
root=Path('catalog')
target={}
for name in ('rebuilt-listing.json','branch-additions.json'):
    for c in read(root/name)['characters']:target[int(c['dexNo'])]=c
groups=defaultdict(list)
for p in (root/'full/characters').glob('*/*.json'):
    c=read(p)
    groups[urldefrag(c['source_url'])[0]].append(c)
rank={'進化前':0,'獣神化前':0,'未進化':0,'進化':1,'神化':1,'獣神化':2,'獣神化・改':3,'獣神化改':3,'真獣神化':4}
candidates=[]; unknown=[]; covered=0
for url,cs in sorted(groups.items()):
    current=[c for c in cs if c['dexNo'] in target]
    if not current:continue
    ranks=[rank.get(c['formation'],-1) for c in current]
    highest=max(ranks)
    top=[c for c in cs if rank.get(c['formation'],-1)>=highest and rank.get(c['formation'],-1)>0]
    if len([c for c in top if c['dexNo'] in target])>1:covered+=1
    for c in cs:
        if c['dexNo'] in target:continue
        row={k:c.get(k) for k in ('dexNo','name','formation','rarity','race','shot','battleType','element','source_url','image_source','issues')}
        row['existing']=[{k:x.get(k) for k in ('dexNo','name','formation')} for x in current]
        if rank.get(c['formation'],-1)<0:unknown.append(row)
        elif c in top:candidates.append(row)
# Separate modern forms, same-rank legacy pairs, and higher-stage updates.
for c in candidates:
    current=c['existing']
    maxrank=max(rank.get(x['formation'],-1) for x in current)
    c['reviewGroup']='higher_stage' if rank[c['formation']]>maxrank else 'modern_same_stage' if rank[c['formation']]>=2 else 'legacy_same_stage'
    c['sameFullName']=any(x['name']==c['name'] for x in current)
    original=read(root/'full/characters'/f"{c['dexNo']//100:04d}"/f"{c['dexNo']}.json")
    c['acquisition']=original.get('pageMetadata',{}).get('入手方法',[])
    c['statsComplete']=bool(original.get('stats')) and not original.get('issues')
report={'currentCount':len(target),'pagesWithMultipleCurrentTopForms':covered,'candidateCount':len(candidates),'candidateForms':dict(Counter(c['formation'] for c in candidates)),'unknownCount':len(unknown),'candidates':candidates,'unknown':unknown}
report['reviewGroups']=dict(Counter(c['reviewGroup'] for c in candidates))
report['candidateIssues']=dict(Counter(c['reviewGroup'] for c in candidates if not c['statsComplete']))
for c in unknown:
    print('UNKNOWN',c['dexNo'],c['name'],c['formation'],c['rarity'])
Path('branch-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in report.items() if k not in ('candidates','unknown')},ensure_ascii=False))
for c in candidates:print(c['reviewGroup'],c['dexNo'],c['name'],c['formation'],'existing',[(x['dexNo'],x['formation']) for x in c['existing']], 'acquisition',c['acquisition'],'complete',c['statsComplete'])
