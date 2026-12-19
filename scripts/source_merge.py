"""Offline preparation of a BWIKI + GameWith candidate. No network or publication.

Input records must be independently obtained through an authorized route and normalized
to the Collector field names. An unverified source never becomes a published record.
"""
import argparse
import json
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

SOURCES = ('bwiki', 'gamewith')
FORMS = {'進化前', '未進化', '獣神化前', '真獣神化前', '進化', '神化',
         '獣神化', '獣神化・改', '真獣神化'}
ELEMENTS = {'火', '水', '木', '光', '闇'}
BASIC = ('race', 'shot', 'battleType', 'rarity')
GROUPS = ('stats', 'statsWithTasu', 'statsWithGauge', 'abilityRows', 'pageMetadata', 'skillFacts')
IDENTITY_FIELDS = ('element', 'name', 'formation', 'dexNo')
STAT_FIELDS = {'hp', 'attack', 'speed'}
STAT_LABELS = {'Lv極', 'Lv120', 'タス最大値'}
ABILITY_LABELS = {'アビリティ', 'ゲージショット', 'コネクトスキル', 'ショットスキル',
                  'アシストスキル', 'ストライクショット', '友情コンボ', 'ラックスキル'}
HOSTS = {'bwiki': {'wiki.biligame.com'}, 'gamewith': {
    'gamewith.jp', 'xn--eckwa2aa3a9c8j8bve9d.gamewith.jp', 'モンスターストライク.gamewith.jp',
}}


def norm_name(value):
    if not isinstance(value, str):
        raise ValueError('missing Japanese name')
    value = re.sub(r'\s+', '', unicodedata.normalize('NFKC', value))
    if not value or value in ('不明', '-', '—'):
        raise ValueError('missing Japanese name')
    return value


def norm_form(value):
    if not isinstance(value, str):
        raise ValueError('missing formation')
    value = unicodedata.normalize('NFKC', value).strip()
    if value == '獣神化改':
        value = '獣神化・改'
    if value not in FORMS:
        raise ValueError('unknown formation')
    return value


def valid_dex(value):
    return type(value) is int and value > 0


def checked_url(source, value, image=False):
    if not isinstance(value, str):
        raise ValueError('missing source URL')
    u = urlsplit(value)
    if u.scheme != 'https' or u.username or u.password or u.port is not None:
        raise ValueError('invalid source URL')
    if image:
        if source != 'bwiki' or u.hostname != 'patchwiki.biligame.com' or not u.path.startswith('/images/gwdz/'):
            raise ValueError('unexpected BWIKI icon origin')
    elif u.hostname not in HOSTS[source] or (
        source == 'bwiki' and not u.path.startswith('/gwdz/')
    ) or (source == 'gamewith' and not re.fullmatch(r'/article/show/\d+/?', u.path)):
        raise ValueError('unexpected source page')
    return value


def present(value):
    return value is not None and value not in ('', '不明', '-', '—')


def normalize_stat(value):
    if not isinstance(value, dict) or set(value) != STAT_FIELDS:
        raise ValueError('incomplete stat row')
    result = {}
    for key, raw in value.items():
        if isinstance(raw, bool):
            raise ValueError('invalid stat')
        try:
            d = Decimal(str(raw).replace(',', ''))
        except InvalidOperation as exc:
            raise ValueError('invalid stat') from exc
        if not d.is_finite() or d < 0 or d > 100000000 or (
            key != 'speed' and d != d.to_integral_value()
        ):
            raise ValueError('invalid stat')
        result[key] = format(d.normalize(), 'f')
    return result


def basic_value(key, value):
    if key == 'rarity':
        if isinstance(value, str):
            value = value.strip().removeprefix('★')
            if value.isdigit():
                value = int(value)
            elif value and set(value) == {'★'}:
                value = len(value) + 1
        if type(value) is not int or not 1 <= value <= 6:
            raise ValueError('invalid rarity')
    elif not isinstance(value, str) or not value.strip():
        raise ValueError('invalid basic field')
    elif key == 'shot' and value not in ('反射', '貫通'):
        raise ValueError('invalid shot')
    elif key == 'battleType' and value not in (
        'バランス', 'パワー', 'スピード', '砲撃',
        '超バランス', '超パワー', '超スピード', '超砲撃'
    ):
        raise ValueError('invalid battle type')
    return value



def skill_value(label,val):
    # Numeric and named skill facts only. No copied ability descriptions or
    # manufactured legacy abilityRows. Explicit, bounded source evidence.
    def name(v):
        if not isinstance(v,str) or not 0<len(v.strip())<=160:raise ValueError('invalid skill name')
        return v.strip()
    if label=='ss':
        if not isinstance(val,dict) or set(val)!={'name','turns'} or not isinstance(val['turns'],str) or not re.fullmatch(r'\d{1,2}(?:\+\d{1,2})?',val['turns']):
            raise ValueError('invalid SS facts')
        return {'name':name(val['name']),'turns':val['turns']}
    if label=='friendships':
        if not isinstance(val,list) or not 1<=len(val)<=2:raise ValueError('invalid friendship facts')
        seen=set();out=[]
        for r in val:
            if not isinstance(r,dict) or set(r)!={'name','slot','powers'} or r['slot'] not in ('メイン','サブ') or r['slot'] in seen:
                raise ValueError('invalid friendship facts')
            powers=r['powers']
            if not isinstance(powers,dict) or not powers or not set(powers)<={'Lv99威力','Lv120威力'}:
                raise ValueError('invalid friendship power')
            normalized={}
            for k,v in powers.items():
                if not isinstance(v,str) or not re.fullmatch(r'\d{1,9}',v):
                    raise ValueError('invalid friendship power')
                normalized[k]=str(int(v))
            out.append({'name':name(r['name']),'slot':r['slot'],'powers':normalized})
            seen.add(r['slot'])
        return sorted(out,key=lambda r:r['slot']!='メイン')
    raise ValueError('unknown skill fact')


def normalize(source, row, *, allow_absent_element=False):
    if not isinstance(row, dict):
        raise ValueError('record is not an object')
    url = checked_url(source, row.get('source_url'))
    key = (norm_name(row.get('name')), norm_form(row.get('formation')))
    n = row.get('dexNo')
    if (source == 'bwiki' or n is not None) and not valid_dex(n):
        raise ValueError('invalid dex number')
    element = row.get('element')
    if element not in ELEMENTS and not (source=='bwiki' and element is None and allow_absent_element):
        raise ValueError('missing or invalid element')
    result = dict(name=row['name'], formation=key[1], element=element,
                  source_url=url, dexNo=n)
    for field in BASIC:
        if present(row.get(field)):
            result[field] = basic_value(field, row[field])
    for field in GROUPS:
        items = row.get(field)
        if items is None:
            continue
        if not isinstance(items, dict):
            raise ValueError('invalid field group: ' + field)
        result[field] = {}
        for label, val in items.items():
            if not present(val):
                continue
            if field in ('stats', 'statsWithTasu', 'statsWithGauge'):
                if label not in STAT_LABELS or (field in ('statsWithTasu', 'statsWithGauge') and label == 'タス最大値'):
                    raise ValueError('unknown stat label: ' + label)
                val = normalize_stat(val)
            elif field == 'abilityRows':
                if label not in ABILITY_LABELS or not isinstance(val, list):
                    raise ValueError('invalid ability row: ' + label)
                # Normalized Collector entries; explicit [] means confirmed absent, not unknown.
                if any(not isinstance(x, dict) or x.get('label') != label or
                       not isinstance(x.get('text'), str) or
                       not isinstance(x.get('abilities'), list) or
                       not all(isinstance(a, str) and a.strip() for a in x['abilities'])
                       for x in val):
                    raise ValueError('invalid ability entry: ' + label)
            elif field == 'skillFacts':
                val = skill_value(label,val)
            elif label not in ('入手方法', '登場') or not isinstance(val, list) or not val or not all(
                    isinstance(x, str) and x.strip() for x in val):
                raise ValueError('invalid metadata: ' + label)
            result[field][label] = val
    notes=row.get('normalizationIssues',[])
    if not isinstance(notes,list) or any(not isinstance(x,str) for x in notes):
        raise ValueError('invalid normalization issues')
    if notes:
        result['normalizationIssues']=list(notes)
    if source == 'bwiki' and row.get('image_source') is not None:
        result['image_source'] = checked_url(source, row['image_source'], image=True)
    return key, result


def complementary_identity(w,g):
    # Missing (not contradictory) primary attribute can be complemented only
    # on exact unique full-name/form pairs with independent matching rarity,
    # species, battle type and the complete same non-empty base ability set.
    if w.get('element') is not None or g.get('element') not in ELEMENTS:return False
    if not all(present(w.get(k)) and w[k]==g.get(k) for k in ('race','battleType','rarity')):return False
    if w.get('shot') is not None and w['shot']!=g.get('shot'):return False
    if not present(g.get('shot')):return False
    a,b=(r.get('abilityRows',{}) for r in (w,g))
    labels={'アビリティ','ゲージショット','コネクトスキル','ショットスキル','アシストスキル'}
    if not a.get('アビリティ') or any(a.get(k)!=b.get(k) for k in labels):return False
    if any('unmapped ability' in note or 'unmapped shot' in note for r in (w,g) for note in r.get('normalizationIssues',[])):return False
    return True


def merge(bwiki, gamewith, *, allow_complementary=False):
    """Return non-publishable candidates, conflicts and unmatched source rows.

    BWIKI owns dex/image identity; GameWith supplies Japanese traits where available.
    Exact full Japanese name + formation, unique on both sides, and attribute must agree.
    Never match solely by adjacent numbers or base names. No inferred family/retirement.
    """
    results = {s: defaultdict(list) for s in SOURCES}
    errors = []
    invalid_keys = set()
    dex_counts = defaultdict(int)
    for source, rows in zip(SOURCES, (bwiki, gamewith)):
        if not isinstance(rows, list):
            raise ValueError('expected source arrays')
        for row in rows:
            # Invalid duplicates must not accidentally turn ambiguous matches into unique ones.
            if isinstance(row, dict):
                n = row.get('dexNo')
                if source == 'bwiki' and valid_dex(n):
                    dex_counts[n] += 1
            try:
                key, record = normalize(source, row,allow_absent_element=allow_complementary and source=='bwiki' and row.get('element') is None and "missing explicit attribute/hit type" in row.get('normalizationIssues',[]))
                results[source][key].append(record)
            except (ValueError, TypeError, KeyError, AttributeError) as exc:
                if isinstance(row, dict):
                    try:
                        invalid_keys.add((source, norm_name(row.get('name')), norm_form(row.get('formation'))))
                    except (ValueError, TypeError):
                        pass
                errors.append({'source': source, 'dexNo': row.get('dexNo') if isinstance(row, dict) else None,
                               'reason': str(exc)})
    candidates, review = [], []
    for key in sorted(set(results['bwiki']) | set(results['gamewith'])):
        w, g = (results[s][key] for s in SOURCES)
        if any((s, *key) in invalid_keys for s in SOURCES) or len(w) != 1 or len(g) != 1:
            review.append(dict(name=key[0], formation=key[1], dexNos=[r['dexNo'] for r in w],
                               sourceEvidence={s:[r['source_url'] for r in rows] for s, rows in zip(SOURCES,(w,g))},
                               reason='ambiguous or unmatched source identity'))
            continue
        w, g = w[0], g[0]
        n = w['dexNo']
        complement=allow_complementary and complementary_identity(w,g)
        if dex_counts[n] != 1 or (w['element'] != g['element'] and not complement) or (g['dexNo'] is not None and g['dexNo'] != n):
            review.append(dict(dexNo=n, reason='conflicting dex or element'))
            continue
        sources = {s: r['source_url'] for s, r in zip(SOURCES, (w, g))}
        row = dict(dexNo=n, name=g['name'], element=g['element'] if complement else w['element'], formation=w['formation'],
                   source_url=w['source_url'], image_source=w.get('image_source'),
                   sourceEvidence=sources, fieldSources={**dict.fromkeys(('dexNo', 'formation'), ['bwiki']),
                   **dict.fromkeys(('name', 'element'), list(SOURCES))},
                   status='staged', publishable=False, issues=[])
        if complement:
            row['fieldSources']['element']=['gamewith']
            row['identityVerification']='unique_exact_form_and_matching_abilities'
        row['normalizationIssues']={s:list(r.get('normalizationIssues',[])) for s,r in zip(SOURCES,(w,g))}
        for source,notes in row['normalizationIssues'].items():
            row['issues'].extend('normalization: '+source+': '+note for note in notes)
        if row['image_source']:
            row['fieldSources']['image_source'] = ['bwiki']
        else:
            row['issues'].append('missing image reference')
        for field in BASIC + GROUPS:
            def choose(path, a, b):
                if present(a) and present(b) and a != b:
                    row['issues'].append('conflict: ' + path)
                    return None
                if not present(a) and not present(b):
                    return None
                row['fieldSources'][path] = [s for s,v in zip(SOURCES,(a,b)) if present(v)]
                return b if present(b) else a
            if field in GROUPS:
                a, b = w.get(field, {}), g.get(field, {})
                row[field] = {}
                for label in sorted(set(a) | set(b)):
                    val = choose(field + '.' + label, a.get(label), b.get(label))
                    if val is not None:
                        row[field][label] = val
            else:
                val = choose(field, w.get(field), g.get(field))
                if val is not None:
                    row[field] = val
                elif not any(x == 'conflict: ' + field for x in row['issues']):
                    row['issues'].append('missing basic: ' + field)
        for level, val in list(row['statsWithTasu'].items()):
            base, tasu = row['stats'].get(level), row['stats'].get('タス最大値')
            if base and tasu and any(Decimal(base[k]) + Decimal(tasu[k]) != Decimal(val[k]) for k in STAT_FIELDS):
                row['issues'].append('conflict: combined stats ' + level)
                del row['statsWithTasu'][level]
                row['fieldSources'].pop('statsWithTasu.' + level, None)
        for level, val in list(row['statsWithGauge'].items()):
            combined = row['statsWithTasu'].get(level)
            # Gauge attack has a different basis. Never infer a pre-gauge attack by division.
            if combined and (any(Decimal(combined[k]) != Decimal(val[k]) for k in ('hp','speed'))
                             or Decimal(val['attack']) < Decimal(combined['attack'])):
                row['issues'].append('conflict: gauge stats ' + level)
                del row['statsWithGauge'][level]
                row['fieldSources'].pop('statsWithGauge.' + level, None)
        required = ('Lv120', 'タス最大値') if row['formation'] in ('真獣神化', '獣神化・改') else (
            ('Lv極', 'Lv120', 'タス最大値') if row['formation'] == '獣神化' else (
                ('Lv極',) if row['formation'] in ('進化前','未進化','獣神化前','真獣神化前') else ('Lv極','タス最大値')))
        for label in required:
            if label not in row['stats']:
                row['issues'].append('missing stat: ' + label)
        for label in ('アビリティ', 'ストライクショット', '友情コンボ'):
            if label not in row['abilityRows'] or (label != 'アビリティ' and not row['abilityRows'][label]):
                row['issues'].append('missing row: ' + label)
        if '入手方法' not in row['pageMetadata']:
            row['issues'].append('missing acquisition')
        # URL evidence is not a decoded, permission-cleared local image and does not pass publication.
        row['issues'].append('local icon not verified')
        candidates.append(row)
    return {'schema': 1, 'mode': 'offline_source_review', 'publishable': False,
            'characters': sorted(candidates, key=lambda r:r['dexNo']), 'review': review, 'errors': errors}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for source in SOURCES:
        p.add_argument('--' + source, required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    args = p.parse_args()
    if args.output.exists():
        raise SystemExit('Output already exists; choose a fresh review file')
    # Output is deliberately separate from every published/Collector catalog.
    if 'catalog' in args.output.resolve().parts:
        raise SystemExit('Use a separate review directory, not catalog/')
    def read(path,source):
        payload=json.loads(path.read_text(encoding='utf-8'))
        if payload.get('source',source)!=source:
            raise ValueError('source batch mismatch')
        rejected=payload.get('rejectedIdentityRows',[])
        if not isinstance(rejected,list) or len(rejected)>len(payload.get('normalizationErrors',[])):
            raise ValueError('invalid rejected identities')
        return payload['characters']+rejected, payload.get('normalizationErrors',[])
    b,be=read(args.bwiki,'bwiki')
    g,ge=read(args.gamewith,'gamewith')
    data=merge(b,g)
    data['normalizationErrors']={'bwiki':be,'gamewith':ge}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(f"Staged {len(data['characters'])}; review {len(data['review'])}; invalid {len(data['errors'])}. No publication.")


if __name__ == '__main__':
    main()
