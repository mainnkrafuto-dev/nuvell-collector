"""Build a read-only integration candidate keyed by the existing nuvell dex numbers."""
import argparse
import json
from pathlib import Path
from collections import Counter
from decimal import Decimal
from urllib.parse import urldefrag

def load(p):
    return json.loads(p.read_text(encoding='utf-8'))

def rows(p):
    return load(p)['characters']

def index(items):
    out={}
    for c in items:
        n=int(c['dexNo'])
        if n in out:
            raise ValueError('duplicate dexNo '+str(n))
        out[n]=c
    return out

def build(catalog, collected):
    base=index(rows(catalog/'rebuilt-listing.json')+rows(catalog/'branch-additions.json'))
    rarity=index(rows(catalog/'rarity-provisional.json'))
    structured=index(rows(catalog/'structured-metadata.json'))
    audit=load(collected/'audit.json')
    progress=load(collected/'progress.json')
    assert progress['complete'] is True and progress['enabled'] is False
    assert all(audit[k]==0 for k in ('missing','invalidSource','pendingPages','reviewPages'))
    assert len(base)==audit['total']
    result=[]
    differences=[]
    counts=Counter()
    for n,old in sorted(base.items()):
        record=load(collected/'characters'/f'{n//100:04d}'/f'{n}.json')
        assert record['dexNo']==n and not record.get('issues'),n
        assert urldefrag(record['source_url'])[0]==urldefrag(old['source_url'])[0],n
        assert record['element'] in ('火','水','木','光','闇')
        assert record['shot'] in ('反射','貫通')
        assert record['battleType'] in ('バランス','パワー','スピード','砲撃','超バランス','超パワー','超スピード','超砲撃')
        assert record['race']
        for level, values in record['stats'].items():
            assert set(values)=={'hp','attack','speed'},(n,level)
            assert all(Decimal(str(v)).is_finite() and Decimal(str(v))>=0 for v in values.values()),n
        for level,values in record.get('statsWithTasu',{}).items():
            assert all(Decimal(values[k])==Decimal(record['stats'][level][k])+Decimal(record['stats']['タス最大値'][k]) for k in values),n
        newRarity=int(record['rarity'].replace('★','').replace('☆',''))
        previous={**old,**structured.get(n,{})}
        previous['rarity']=rarity.get(n,{}).get('rarity',old.get('rarity'))
        for key in ('element','formation','race','shot','battleType','rarity'):
            new=newRarity if key=='rarity' else record[key]
            oldv=previous.get(key)
            if oldv is None or oldv=='':
                counts['new_'+key]+=1
            elif str(oldv)!=str(new):
                counts['diff_'+key]+=1
                differences.append({'dexNo':n,'name':old['name'],'field':key,'old':oldv,'new':new})
        abilities={k:[a for row in record.get('abilityRows',{}).get(label,[]) for a in row.get('abilities',[])] for k,label in [('base','アビリティ'),('gauge','ゲージショット'),('connect','コネクトスキル'),('shot','ショットスキル'),('assist','アシストスキル')]}
        result.append({'dexNo':n,'fullName':record['name'],'element':record['element'],'formation':record['formation'],'race':record['race'],'shot':record['shot'],'battleType':record['battleType'],'rarity':newRarity,'abilities':abilities,'abilityRows':record['abilityRows'],'stats':record['stats'],'statsWithTasu':record.get('statsWithTasu',{}),'statAvailability':record.get('statAvailability',{}),'pageMetadata':record.get('pageMetadata',{}),'source_url':record['source_url'],'image_source':record['image_source'],'provenance':{k:record[k] for k in ('identityNotes','statNotes','abilityNotes','abilityAvailability','observedAt') if k in record}})
    return {'schema':1,'characters':result}, {'target':len(base),'matched':len(result),'counts':dict(counts),'differences':differences}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--catalog',type=Path,required=True)
    p.add_argument('--collected',type=Path,default=Path('catalog/full'))
    p.add_argument('--output',type=Path,default=Path('integration-output'))
    a=p.parse_args()
    data,report=build(a.catalog,a.collected)
    a.output.mkdir(parents=True,exist_ok=True)
    for name,value in [('character-details.json',data),('integration-report.json',report)]:
        (a.output/name).write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='differences'},ensure_ascii=False))
    for row in report['differences']:
        print(json.dumps(row,ensure_ascii=False))
if __name__=='__main__':
    main()
