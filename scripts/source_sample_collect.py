"""Explicit, bounded sample through the authorized network gate. No asset downloads
or publication. The sample has manually reviewed identity/relationship evidence."""
import argparse
import json
import time
from pathlib import Path

from source_access import BWIKI, GAMEWITH, Network, PolicyStop
from source_html_extract import extract_bwiki, extract_gamewith, corroborate_maximums
from source_normalize import adapt_batch
from source_merge import merge
from source_review_bridge import read, review
from source_detail_projection import project_batch

FRESH='https://'+BWIKI+'/gwdz/鲜血·绯红'
OATH='https://'+BWIKI+'/gwdz/誓约·绯红'
GW='https://'+GAMEWITH+'/article/show/595121'
PLAN=[('bwiki',BWIKI,FRESH,{9598,9599}),('gamewith',GAMEWITH,GW,None),('bwiki',BWIKI,OATH,{9600})]


def save(out,name,data):
    p=out/name
    with p.open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')


def reusable_gamewith(prior):
    if prior.get('mode')!='bounded_source_sample' or prior.get('publishable') is not False:
        raise ValueError('not a prior bounded extraction')
    pages=[x for x in prior.get('pages',[]) if x.get('url')==GW and x.get('status')=='parsed']
    rows=prior.get('extracted',{}).get('gamewith',[])
    if len(pages)!=1 or len(rows)!=3 or any(x.get('source_url')!=GW for x in rows):
        raise ValueError('previous GameWith sample not verified')
    normalized=adapt_batch('gamewith',{'characters':rows})
    if len(normalized['characters'])!=3 or normalized['normalizationErrors']:
        raise ValueError('prior sample normalization failed')
    return rows


def collect(net,prior=None):
    reused=reusable_gamewith(prior) if prior is not None else None
    policies={};blocked=set()
    for host in (BWIKI,) if reused is not None else (BWIKI,GAMEWITH):
        try:policies[host]=net.policy(host)
        except PolicyStop as exc:blocked.add(host);policies[host]={'error':str(exc)}
    raw={'bwiki':[],'gamewith':[]};pages=[];complete=True
    for source,host,url,expected in PLAN:
        if source=='gamewith' and reused is not None:
            raw[source].extend(reused)
            pages.append({'source':source,'url':url,'status':'reused_verified_sample','rows':len(reused),'errors':[]})
            continue
        if host in blocked:
            complete=False;pages.append({'source':source,'url':url,'status':'not_attempted_host_stopped'});continue
        try:
            body=net.fetch(url)
        except PolicyStop as exc:
            blocked.add(host);complete=False
            pages.append({'source':source,'url':url,'status':'stopped','reason':str(exc)})
            continue
        try:
            data=(extract_bwiki if source=='bwiki' else extract_gamewith)(body,url)
        except (ValueError,UnicodeError) as exc:
            complete=False;pages.append({'source':source,'url':url,'status':'parse_error','reason':str(exc)[:160]})
            continue
        rows=data['characters']
        valid=(len(rows)==len(expected) and set(r.get('dexNo') for r in rows)==expected) if expected is not None else len(rows)==3
        if data['errors'] or not valid:complete=False
        pages.append({'source':source,'url':url,'status':'parsed' if valid and not data['errors'] else 'needs_review',
                      'rows':len(rows),'errors':data['errors'],'identityDiagnostics':data.get('identityDiagnostics',[])})
        raw[source].extend(rows)
    return {'mode':'bounded_source_sample','publishable':False,'completeSample':complete,
            'requests':net.requests,'contentRequests':net.content_requests,'successfulContentResponses':net.content_successes,
            'assetsFetched':False,'reusedGameWith':reused is not None,'origins':policies,'pages':pages,'extracted':raw}


def stage(report,manifest,published):
    """Fail closed on missing/duplicate form scopes. Keep all raw facts separate."""
    if not report['completeSample']:
        return None,None
    raw=report['extracted']
    corroborate_maximums(raw['bwiki'],raw['gamewith'])
    b=adapt_batch('bwiki',{'characters':raw['bwiki']})
    g=adapt_batch('gamewith',{'characters':raw['gamewith']})
    staged=merge(b['characters']+b['rejectedIdentityRows'],g['characters']+g['rejectedIdentityRows'])
    staged['normalizationErrors']={'bwiki':b['normalizationErrors'],'gamewith':g['normalizationErrors']}
    # Prior human-reviewed public-page evidence: first form and its two distinct
    # branch details. Only pass these exact edges when the verified 3 rows exist.
    links=[]
    if {x['dexNo'] for x in staged['characters']}=={9598,9599,9600}:
        links=[{'from':9598,'to':n,'kind':'evolution','reviewed':True,
                'evidence':[{'source':'bwiki','url':url,'from':9598,'to':n},
                            {'source':'gamewith','url':GW,'from':9598,'to':n}]}
               for n,url in ((9599,FRESH),(9600,OATH))]
    bridge=review(manifest,published,staged,links)
    return staged,bridge


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--catalog',type=Path,required=True)
    p.add_argument('--reuse-gamewith',type=Path,help='reuse previously verified factual extraction; no GameWith network request')
    a=p.parse_args()
    if not a.state.is_file():raise SystemExit('persisted network state required')
    if a.output.exists() or 'catalog' in a.output.resolve().parts:raise SystemExit('new review-only output required')
    # Load/validate catalog before network; no image paths or app storage touched.
    manifest=read(a.catalog/'manifest.json')
    published=[row for path in sorted((a.catalog/'details').glob('*.json')) for row in read(path)['characters']]
    # Reuse the bridge's invariant checks before the first external request.
    review(manifest,published,{'mode':'offline_source_review','publishable':False,'characters':[]},[])
    a.output.mkdir(parents=True,exist_ok=False)
    net=Network(('bwiki','gamewith'),a.state,deadline=time.time()+420)
    report=collect(net,read(a.reuse_gamewith) if a.reuse_gamewith else None)
    # Always save extraction and status prior to downstream checks.
    save(a.output,'extraction.json',report)
    staged,bridge=stage(report,manifest,published)
    if staged is not None:
        save(a.output,'merged.json',staged);save(a.output,'bridge.json',bridge)
        save(a.output,'detail-projection.json',project_batch(staged))
    summary={k:v for k,v in report.items() if k!='extracted'}
    summary.update(extractedCounts={k:len(v) for k,v in report['extracted'].items()},
        stagedDexNos=[] if staged is None else [x['dexNo'] for x in staged['characters']],
        preservedActiveCount=0 if bridge is None else len(bridge['preservedActiveDexNos']),
        preservedHistoricalCount=0 if bridge is None else len(bridge['preservedHistoricalDexNos']),
        review=[] if bridge is None else bridge['candidateReview'],
        upstreamReview=[] if staged is None else staged['review'],
        normalizationErrors={} if staged is None else staged['normalizationErrors'])
    save(a.output,'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
