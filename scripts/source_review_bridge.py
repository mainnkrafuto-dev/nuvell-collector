"""Read-only bridge from the Collector's staged two-source review to nuvell.

Produces a review report, not a terminal-plan.json or recognition index.
No automatic retirement, ownership update, asset copying or publication.
"""
import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

RANK = {'進化前': 0, '未進化': 0, '獣神化前': 0, '真獣神化前': 0,
        '進化': 1, '神化': 1, '獣神化': 2, '獣神化・改': 3, '獣神化改': 3, '真獣神化': 4}
ELEMENTS = {'火', '水', '木', '光', '闇'}
GACHA = {'ガチャ（恒常）', 'ガチャ（限定）', 'ガチャ（期間限定）'}
SOURCES = ('bwiki','gamewith')
GW_HOSTS = {'gamewith.jp','xn--eckwa2aa3a9c8j8bve9d.gamewith.jp','モンスターストライク.gamewith.jp'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def index(rows):
    out = {}
    for row in rows:
        n = row.get('dexNo')
        if type(n) is not int or n <= 0 or n in out:
            raise ValueError('invalid or duplicate dexNo')
        out[n] = row
    return out


def signature(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',',':')).encode()).hexdigest()


def name(row):
    v = row.get('fullName') or row.get('name')
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', v)) if isinstance(v,str) else ''


def source_url(source, url):
    if not isinstance(url,str):
        return False
    try:
        u=urlsplit(url)
        if u.scheme!='https' or u.username or u.password or u.port is not None:
            return False
        if source=='bwiki':
            return u.hostname=='wiki.biligame.com' and u.path.startswith('/gwdz/') and len(u.path)>6
        if source=='gamewith':
            return u.hostname in GW_HOSTS and bool(re.fullmatch(r'/article/show/\d+/?',u.path))
    except ValueError:
        return False
    return False


def source_evidence(row):
    e=row.get('sourceEvidence')
    return (isinstance(e,dict) and set(e)==set(SOURCES)
            and all(source_url(s,e[s]) for s in SOURCES)
            and e['bwiki']==row.get('source_url'))


def acquisition(row):
    a=row.get('pageMetadata',{}).get('入手方法')
    if not isinstance(a,list) or not a or any(not isinstance(x,str) or not x.strip() or x in ('不明','未分類','その他','-','—') for x in a):
        return None
    types={'gacha' if x in GACHA else 'other' for x in a}
    return (next(iter(types)),frozenset(a)) if len(types)==1 else None


def same_identity(old,new):
    issues=[]
    for field in ('element','formation'):
        if old.get(field)!=new.get(field):
            if field=='formation' and {old.get(field),new.get(field)}=={'獣神化・改','獣神化改'}:
                continue
            issues.append(field)
    if name(old)!=name(new) or not name(old):
        issues.append('name')
    for field in ('race','shot','battleType','rarity'):
        a,b=old.get(field),new.get(field)
        if a not in (None,'','不明') and b not in (None,'','不明') and a!=b:
            issues.append(field)
    a,b=acquisition(old),acquisition(new)
    if a and b and a!=b:
        issues.append('acquisition')
    return issues


def detail_issues(row):
    # Existing terminal_detail expects raw stats/Tasu before accepting totals.
    # Preserve directly reported totals in review; do NOT invent raw values.
    problems=[]
    raw=row.get('stats',{})
    totals=row.get('statsWithTasu',{})
    if totals and 'タス最大値' not in raw:
        problems.append('totals_without_raw_tasu')
    for level in totals:
        if level not in raw:
            problems.append('total_without_raw_'+level)
    return problems


def icon_info(path):
    # Only separately supplied local assets. Never fetch, rewrite or rescale.
    from PIL import Image
    if path.is_symlink() or not path.is_file():
        raise ValueError('missing regular icon')
    data=path.read_bytes()
    if not data or len(data)>2_000_000:
        raise ValueError('invalid icon size')
    try:
        with Image.open(path) as im:
            if im.format not in ('WEBP','PNG','JPEG') or not (0<im.width<=2048 and 0<im.height<=2048):
                raise ValueError('invalid icon format or dimensions')
            if getattr(im,'n_frames',1)!=1:
                raise ValueError('animated icon')
            im.load()
            return {'sha256':hashlib.sha256(data).hexdigest(),'width':im.width,'height':im.height,'format':im.format}
    except Image.DecompressionBombError as exc:
        raise ValueError('icon decompression limit exceeded') from exc


def icon_review(n,row,old_icons,proposed_icons):
    """Audit file hashes and geometry, not identity/authorization or accuracy."""
    old = old_icons/f'{n//100:04d}'/f'{n}.webp' if old_icons else None
    candidates = [proposed_icons/f'{n}.{ext}' for ext in ('webp','png','jpg','jpeg')] if proposed_icons else []
    provided=[p for p in candidates if p.exists() or p.is_symlink()]
    try:
        a=icon_info(old) if old and old.is_file() else None
        if len(provided)>1:
            raise ValueError('multiple proposed icons')
        b=icon_info(provided[0]) if provided else None
    except (OSError,ValueError) as exc:
        return {'state':'invalid_icon','reason':str(exc),'publishable':False}
    if not b:
        state='preserve_existing' if a else 'missing_proposed_icon'
    elif not row.get('image_source'):
        state='missing_source_icon_reference'
    elif a:
        state='identical_bytes_preserve_existing' if a['sha256']==b['sha256'] else 'different_icon_preserve_existing'
    else:
        state='new_icon_requires_identity_and_geometry_review'
    return {'state':state,'existing':a,'proposed':b,'publishable':False}


def review(manifest,published,staged,relationships,old_icons=None,proposed_icons=None):
    if staged.get('mode')!='offline_source_review' or staged.get('publishable') is not False:
        raise ValueError('only staged Collector output accepted')
    if not isinstance(relationships,list):
        raise ValueError('relationships must be a list')
    active=set(manifest['activeDexNos'])
    historical=set(manifest['historicalDexNos'])
    previous=index(published)
    if (active&historical or active|historical!=set(previous) or
        len(active)!=len(manifest['activeDexNos']) or len(historical)!=len(manifest['historicalDexNos'])):
        raise ValueError('published record coverage mismatch')
    retired={int(k):v for k,v in manifest.get('retiredTo',{}).items()}
    if set(retired)!=historical or not set(retired.values())<=active:
        raise ValueError('invalid published retired mapping')
    incoming=index(staged['characters'])
    issues=[]
    result={}
    usable={}
    for n,row in sorted(incoming.items()):
        if (row.get('publishable') is not False or row.get('status')!='staged' or
            not source_evidence(row) or not name(row) or row.get('element') not in ELEMENTS
            or row.get('formation') not in RANK):
            issues.append({'dexNo':n,'reason':'invalid staged identity'})
            continue
        old=previous.get(n)
        conflict=same_identity(old,row) if old else []
        # An ambiguous field from the upstream merge must not become identity evidence.
        conflict += [x for x in row.get('issues',[]) if x in (
            'conflict: race','conflict: rarity','conflict: shot','conflict: battleType','conflict: pageMetadata.入手方法')]
        status=('published_identity_conflict' if conflict else
                'existing_active_preserved' if n in active else 'existing_historical_preserved' if n in historical else
                'earlier_form_review' if RANK[row['formation']]==0 else 'new_form_review')
        result[n]={'dexNo':n,'status':status,'conflicts':conflict,'sourceEvidence':row['sourceEvidence'],
                   'existingSourceUrl':old.get('source_url') if old else None,
                   'detailCompatibility':detail_issues(row),'upstreamIssues':list(row.get('issues',[])),
                   'icon':icon_review(n,row,old_icons,proposed_icons),'publishable':False}
        if not conflict:
            usable[n]=row
    # Use existing records for legacy identities, not a replacement copy from a new source.
    identities={**usable,**previous}
    edges=defaultdict(set)
    duplicates=Counter((e.get('from'),e.get('to')) for e in relationships if isinstance(e,dict)
                       and type(e.get('from')) is int and type(e.get('to')) is int)
    for edge in relationships:
        if not isinstance(edge,dict):
            issues.append({'reason':'invalid relationship'})
            continue
        a,b=edge.get('from'),edge.get('to')
        # Explicitly reviewed evidence, never shared article/name or adjacent No. alone.
        evidence=edge.get('evidence')
        proof=(isinstance(evidence,list) and len(evidence)>0 and
               all(isinstance(e,dict) and e.get('source') in SOURCES and
                   source_url(e['source'],e.get('url')) and e.get('from')==a and e.get('to')==b
                   for e in evidence))
        reason=None
        if type(a) is not int or type(b) is not int or a==b or a not in identities or b not in identities:
            reason='unknown relationship endpoint'
        elif a in incoming and a not in usable or b in incoming and b not in usable:
            reason='conflicting staged endpoint'
        elif duplicates[(a,b)]!=1:
            reason='duplicate relationship'
        elif edge.get('kind')!='evolution' or edge.get('reviewed') is not True or not proof:
            reason='relationship not explicitly reviewed'
        else:
            x,y=identities[a],identities[b]
            if RANK.get(x.get('formation'),-1)<0 or RANK.get(y.get('formation'),-1)<=RANK.get(x.get('formation'),-1):
                reason='not a higher evolution stage'
            elif x.get('element')!=y.get('element') or x.get('element') not in ELEMENTS:
                reason='relationship attribute mismatch'
            elif not acquisition(x) or acquisition(x)!=acquisition(y):
                reason='relationship acquisition unknown or different'
        if reason:
            issues.append({'from':a,'to':b,'reason':reason})
        else:
            edges[a].add(b)
    def endpoints(n):
        if not edges[n]:
            return {retired[n]} if n in retired else {n}
        return set().union(*(endpoints(t) for t in edges[n]))
    for n,row in result.items():
        # Never replace an active/historical identity. For a new form, expose
        # all explicit higher-stage endpoints, still requiring review.
        if n in previous or n not in usable:
            row['recognitionTargets']=([n] if n in active else [retired[n]] if n in historical else []) if not row['conflicts'] else []
        else:
            row['recognitionTargets']=sorted(endpoints(n)-{n})
        row['mappingDecision']=('exact_active_preserved' if n in active and not row['conflicts'] else
                                'approved_successor_preserved' if n in historical and not row['conflicts'] else
                                'choose_target_review' if len(row['recognitionTargets'])>1 else
                                'single_target_review' if row['recognitionTargets'] else 'unresolved_review')
        row['automaticRetirement']=False
    return {'schema':1,'mode':'dual_source_bridge_review','publishable':False,
            'previousCatalogRevision':manifest.get('contentRevision'),
            'previousCatalogDigest':signature({'manifest':manifest,'details':[previous[n] for n in sorted(previous)]}),
            'preservedActiveDexNos':sorted(active),'preservedHistoricalDexNos':sorted(historical),
            'candidateReview':[result[n] for n in sorted(result)],'relationshipIssues':issues,
            'upstreamReview':staged.get('review',[]),'upstreamErrors':staged.get('errors',[]),
            'upstreamNormalizationErrors':staged.get('normalizationErrors',{}),
            'automaticRetirements':[],'autoRegister':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('catalog','staged','relationships','output'):
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--proposed-icons',type=Path)
    args=p.parse_args()
    if args.output.exists() or 'catalog' in args.output.resolve().parts or args.catalog.resolve() in args.output.resolve().parents:
        raise SystemExit('choose a new review-only output outside the catalog')
    manifest=read(args.catalog/'manifest.json')
    published=[row for path in sorted((args.catalog/'details').glob('*.json')) for row in read(path)['characters']]
    report=review(manifest,published,read(args.staged),read(args.relationships),args.catalog/'icons',args.proposed_icons)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8') as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
        f.write('\n')
    print('reviewed',len(report['candidateReview']),'rows; publication disabled')

if __name__=='__main__':
    main()
