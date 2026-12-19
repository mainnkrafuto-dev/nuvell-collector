"""Read-only discovery frontier. Never treats latest-form index coverage as full
dex coverage and never infers identity/retirement from missing numbers."""
from collections import defaultdict
from source_access import scope_url,BWIKI,PolicyStop

def plan(manifest,entries):
    active=set(manifest['activeDexNos']);history=set(manifest['historicalDexNos'])
    if active&history or len(active)!=len(manifest['activeDexNos']) or len(history)!=len(manifest['historicalDexNos']):
        raise ValueError('invalid prior manifest')
    max_seen=max(active|history,default=0)
    seen=defaultdict(set);errors=[];invalid_nos=set()
    for r in entries:
        try:
            n=r['dexNo']
            if type(n) is not int or n<=0:raise ValueError('invalid dex number')
            h,u=scope_url(r['source_url'])
            if h!=BWIKI:raise ValueError('not BWIKI identity source')
            seen[n].add(u)
        except (PolicyStop,ValueError,KeyError,TypeError) as exc:
            n=r.get('dexNo') if isinstance(r,dict) else None
            if type(n) is int and n>0:invalid_nos.add(n)
            errors.append({'dexNo':n,'reason':str(exc)})
    items=[];pages=defaultdict(list)
    for n,urls in sorted(seen.items()):
        if len(urls)!=1 or n in invalid_nos:
            items.append({'dexNo':n,'state':'ambiguous_source_urls','urls':sorted(urls)});continue
        url=next(iter(urls))
        state=('existing_active_preserve' if n in active else 'existing_historical_preserve' if n in history else
               'new_dex_review' if n>max_seen else 'unmapped_older_dex_review')
        items.append({'dexNo':n,'state':state,'source_url':url})
        if state in ('new_dex_review','unmapped_older_dex_review'):
            pages[url].append({'dexNo':n,'state':state})
    requests=[{'source_url':url,'observedDexNos':sorted(x['dexNo'] for x in items),
               'priority':'new' if any(x['state']=='new_dex_review' for x in items) else 'older_review'}
              for url,items in pages.items()]
    requests.sort(key=lambda x:(x['priority']!='new',-max(x['observedDexNos']),x['source_url']))
    return {'schema':1,'mode':'discovery_review_plan','publishable':False,
            'priorActiveCount':len(active),'priorHistoricalCount':len(history),'maxPriorDexNo':max_seen,
            'observedDistinctDexNos':len(seen),'coverageComplete':False,
            'entries':items,'detailPageCandidates':requests,'errors':errors,
            'automaticRemoval':[],'automaticRetirement':[],'networkEnabled':False}
