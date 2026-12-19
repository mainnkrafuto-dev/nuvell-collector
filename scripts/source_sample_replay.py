"""Offline replay of a bounded extraction with explicitly reviewed identity/stat
observations. No network, auto-registration, catalog writes or inferred data."""
import argparse
import copy
import json
from pathlib import Path
from source_sample_collect import stage,save
from source_detail_projection import project_batch
from source_discovery_plan import plan
from source_review_bridge import read,source_url
from source_normalize import FORMS,ELEMENT,SHOT
from source_merge import norm_name,normalize_stat

def supplement(report,evidence):
    if report.get('mode')!='bounded_source_sample' or report.get('publishable') is not False:
        raise ValueError('not a factual sample report')
    out=copy.deepcopy(report);rows=out['extracted']['bwiki']
    if not isinstance(evidence,list):raise ValueError('expected explicit reviewed field evidence')
    seen=set()
    for e in evidence:
        if e.get('reviewed') is not True or not source_url('bwiki',e.get('source_url')):
            raise ValueError('missing explicit source review')
        n=e.get('dexNo')
        match=[r for r in rows if r.get('dexNo')==n and r.get('source_url')==e['source_url'] and
               norm_name(r['name_ja'])==norm_name(e['name_ja']) and FORMS.get(r['formation'],r['formation'])==e['formation']]
        if len(match)!=1 or n in seen:raise ValueError('ambiguous identity or duplicate evidence')
        seen.add(n);row=match[0]
        fields={}
        for key,dictionary in (('element',ELEMENT),('shot',SHOT)):
            if key not in e:continue
            v=e[key]
            if v not in dictionary:raise ValueError('unrecognized explicit identity value')
            if key in row and dictionary.get(row[key])!=dictionary[v]:
                raise ValueError('review conflicts with extracted identity')
            if key not in row:
                row[key]=v;fields[key]={'value':v,'method':'reviewed_source_page','url':e['source_url']}
        obs=e.get('observedMaximums',[])
        if obs:
            if row.get('observedMaximums'):raise ValueError('do not replace automatically extracted stat observations')
            for v in obs:
                if v['level'] not in ('Lv99','Lv120') or type(v['gaugeDisplayed']) is not bool:raise ValueError('invalid reviewed stat observation')
                normalize_stat({k:v[k] for k in ('hp','attack','speed')})
            row['observedMaximums']=obs
            fields['observedMaximums']={'method':'reviewed_source_page','url':e['source_url']}
        row['reviewedSourceFields']=fields
        if fields:row['extractionIssues'].append('explicit source-page review used: '+', '.join(fields))
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('extraction','evidence','catalog','output'):p.add_argument('--'+k,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists() or 'catalog' in a.output.resolve().parts:raise SystemExit('new review-only location required')
    report=supplement(read(a.extraction),read(a.evidence))
    m=read(a.catalog/'manifest.json')
    published=[r for path in sorted((a.catalog/'details').glob('*.json')) for r in read(path)['characters']]
    staged,bridge=stage(report,m,published)
    if staged is None:raise SystemExit('incomplete sample; no integration')
    # Keep reviewed-source evidence per identity separate from automatic parser data.
    reviewed={r['dexNo']:r.get('reviewedSourceFields',{}) for r in report['extracted']['bwiki']}
    for row in staged['characters']:row['reviewedSourceFields']=reviewed[row['dexNo']]
    a.output.mkdir(parents=True,exist_ok=False)
    save(a.output,'merged.json',staged);save(a.output,'bridge.json',bridge)
    save(a.output,'detail-projection.json',project_batch(staged))
    save(a.output,'frontier.json',plan(m,report['extracted']['bwiki']))
    summary={'networkRequests':0,'stagedDexNos':[r['dexNo'] for r in staged['characters']],
             'preservedActiveCount':len(bridge['preservedActiveDexNos']),'preservedHistoricalCount':len(bridge['preservedHistoricalDexNos']),
             'candidateReview':bridge['candidateReview'],'normalizationErrors':staged['normalizationErrors'],
             'publishable':False,'reviewedFields':reviewed}
    save(a.output,'summary.json',summary);print(json.dumps(summary,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
