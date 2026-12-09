"""Offline parser; no network or catalog mutations."""
import re
from decimal import Decimal, InvalidOperation
from bs4 import BeautifulSoup

# Explicitly reviewed forms only; absence of a source row is not generally proof of no ability.
CONFIRMED_NO_ABILITY = frozenset((134, 138, 142, 150, 164, 168, 170, 172, 174, 176, 178, 180, 706, 759, 824, 1026, 1306, 2104, 2238, 2500, 3173, 3692, 4776, 9105))
CONFIRMED_GAUGE = {706: ['アンチ重力バリア'], 759: ['ダブルブレイカー'], 1026: ['回復S','アンチ重力バリア'], 2104: ['回復S'], 2238: ['アンチ重力バリア','アンチダメージウォール'], 2500: ['SSターン短縮'], 3173: ['SSターン短縮']}
REVIEWED_TASU = {3373: ('3900','5600','86.70'), 3857: ('3900','7250','63.75'), 6301: ('3900','5775','86.70'), 8451: ('3900','10225','79.05'), **dict.fromkeys((5426,6598,6599,7314,9194,3692,9105), ('0','0','0'))}
REVIEWED_LV120 = {4985: ('17939','22906','338.97'),6571: ('17792','25993','393.10'),7588: ('19270','23385','187.33'),7794: ('21889','37939','275.23'),8917: ('17723','28460','412.17')}

def normalize_reviewed_stats(record):
    changed = False
    n = record.get('dexNo')
    stats = record.get('stats', {})
    keys = ('hp','attack','speed')
    for label, values in (('タス最大値', REVIEWED_TASU.get(n)), ('Lv120', REVIEWED_LV120.get(n))):
        if values is None or label in stats:
            continue
        errors = ('missing stat: '+label, 'missing '+label)
        if not any(x in record.get('issues', []) for x in errors):
            continue
        # Preserve source tables and never override a contradictory raw row.
        if any(row and row[0] == label for t in record.get('tables', []) for row in t.get('rows', [])):
            continue
        stats[label] = dict(zip(keys, values))
        record.setdefault('statAvailability', {})[label] = 'user_confirmed_none' if label == 'タス最大値' and all(Decimal(v)==0 for v in values) else 'user_confirmed'
        record.setdefault('statNotes', {})[label] = 'User supplied value (2026-12-06); source row absent.'
        record['issues'] = [x for x in record['issues'] if x not in errors]
        changed = True
    if changed and 'タス最大値' in stats:
        for level in ('Lv極','Lv120'):
            if level in stats:
                record.setdefault('statsWithTasu', {})[level] = {k: str(Decimal(stats[level][k])+Decimal(stats['タス最大値'][k])) for k in keys}
    return changed


def normalize_confirmed_no_ability(record):
    if record.get('dexNo') not in CONFIRMED_NO_ABILITY:
        return False
    rows = record.get('abilityRows', {})
    if 'アビリティ' in rows and rows['アビリティ'] != []:
        return False
    if not all(rows.get(k) for k in ('ストライクショット', '友情コンボ')):
        return False
    if any(r and r[0] == 'アビリティ' for t in record.get('tables', []) for r in t.get('rows', [])):
        return False
    if 'missing row: アビリティ' not in record.get('issues', []):
        return False
    gauge = [a for row in rows.get('ゲージショット', []) for a in row.get('abilities', [])]
    if sorted(gauge) != sorted(CONFIRMED_GAUGE.get(record['dexNo'], [])):
        return False
    rows['アビリティ'] = []
    record['abilityAvailability'] = 'confirmed_none'
    record['abilityNotes'] = 'User confirmed this form has no base ability; original source omits the row. Gauge abilities are preserved.'
    record['issues'] = [x for x in record['issues'] if x != 'missing row: アビリティ']
    return True

def required_stats(formation):
    if formation in ('真獣神化', '獣神化・改'):
        return ('Lv120', 'タス最大値')
    if formation in ('進化前', '真獣神化前'):
        return ('Lv極',)
    if formation == '獣神化':
        return ('Lv極', 'Lv120', 'タス最大値')
    return ('Lv極', 'タス最大値')

def repair_explicit_tasu(record):
    """Only normalize explicit dash cells in a unique tasu row, never missing cells."""
    keys = ('hp','attack','speed')
    rows = [r for t in record.get('tables', []) if 'msl-table--stats' in t.get('classes', []) for r in t.get('rows', []) if r and r[0] == 'タス最大値']
    if len(rows) != 1 or len(rows[0]) != 4:
        return False
    cells = rows[0][1:]
    dash = ('−','－','-','—','–')
    absent = [k for k,c in zip(keys,cells) if c.strip() in dash]
    if not absent:
        return False
    try:
        values = [Decimal('0' if c.strip() in dash else c.strip().replace(',', '')) for c in cells]
        if any(not v.is_finite() or v < 0 or v > 100000000 for v in values):
            return False
        tasu = dict(zip(keys, map(str, values)))
        combined = {}
        for level in ('Lv極','Lv120'):
            if level in record['stats']:
                base = {k: Decimal(record['stats'][level][k]) for k in keys}
                if any(not v.is_finite() or v < 0 or v > 100000000 for v in base.values()):
                    return False
                combined[level] = {k: str(base[k] + Decimal(tasu[k])) for k in keys}
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return False
    if not combined or record.get('stats', {}).get('タス最大値') == tasu:
        return False
    record['stats']['タス最大値'] = tasu
    record.setdefault('statsWithTasu', {}).update(combined)
    record.setdefault('statAvailability', {})['タス最大値'] = 'present'
    record['issues'] = [x for x in record.get('issues', []) if x not in ('invalid stat: タス最大値','missing stat: タス最大値')]
    notes = record.setdefault('statNotes', {})
    for k in absent:
        notes['タス最大値.' + k] = 'Source explicitly lists a dash; treated as no bonus'
    return True

def revalidate_saved_stats(record):
    """Only remove the proven obsolete Lv-max requirement; never clear unrelated issues."""
    changed = repair_explicit_tasu(record)
    changed = normalize_confirmed_no_ability(record) or changed
    changed = normalize_reviewed_stats(record) or changed
    if record.get('formation') not in ('真獣神化', '獣神化・改'):
        return changed
    stats = record.get('stats', {})
    if not all(label in stats for label in required_stats(record['formation'])):
        return changed
    try:
        for label in required_stats(record['formation']):
            for key in ('hp', 'attack', 'speed'):
                v = Decimal(str(stats[label][key]))
                if not v.is_finite() or v < 0 or v > 100000000:
                    return changed
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return changed
    if 'missing stat: Lv極' not in record.get('issues', []):
        return changed
    record['issues'] = [x for x in record['issues'] if x != 'missing stat: Lv極']
    record.setdefault('statAvailability', {})['Lv極'] = 'present' if 'Lv極' in stats else 'not_listed'
    return True

def parse(html, url, partial=False):
    doc = BeautifulSoup(html, 'html.parser')
    records, errors = [], []
    metadata = {}
    for dt in doc.select('dt'):
        dd = dt.find_next_sibling()
        if dd and dd.name == 'dd':
            key = dt.get_text(' ', strip=True)
            if key in ('入手方法', '登場'):
                metadata.setdefault(key, []).append(dd.get_text(' ', strip=True))
    seen = set()
    for h in doc.select('h3[id^=f]'):
        if not re.fullmatch(r'f\d+', h['id']):
            continue
        n = int(h['id'][1:])
        form = h.find_next_sibling()
        if n in seen or not form or 'msl-form' not in form.get('class', []):
            errors.append({'dexNo': n, 'reason': 'duplicate or missing form'})
            continue
        seen.add(n)
        tags = [x.get_text(strip=True) for x in form.select('.msl-form__basic .msl-tag')]
        supplied_race = n == 3157 and tags == ['No.3157','水','反射','バランス','★6']
        if supplied_race:
            tags.insert(2, '亜人')
        missing_basic = []
        if partial and tags and tags[0] == f'No.{n}' and len(tags) < 6:
            elements=('火','水','木','光','闇'); shots=('反射','貫通'); types=('バランス','パワー','スピード','砲撃','超バランス','超パワー','超スピード','超砲撃')
            rest=tags[1:]; categories=[elements,None,shots,types,tuple('★'+str(i) for i in range(1,7))]
            values=[]; pos=0; invalid=False
            for key,allowed in zip(('element','race','shot','battleType','rarity'),categories):
                if pos<len(rest) and (rest[pos] in allowed if allowed is not None else rest[pos] not in elements+shots+types+categories[-1] and bool(rest[pos].strip()) and rest[pos] not in ('不明','-','—')):
                    values.append(rest[pos]);pos+=1
                else:
                    values.append(None);missing_basic.append('missing basic: '+key)
            if pos==len(rest) and values[0] in elements:
                tags=[tags[0],values[0],values[1] or '不明',values[2] or '不明',values[3] or '不明',values[4]]
            else:missing_basic=[]
        if len(tags) != 6 or tags[0] != f'No.{n}' or tags[1] not in ('火','水','木','光','闇') or tags[3] not in ('反射','貫通')+ (('不明',) if missing_basic else ()) or tags[4] not in ('バランス','パワー','スピード','砲撃','超バランス','超パワー','超スピード','超砲撃')+(('不明',) if missing_basic else ()):
            errors.append({'dexNo': n, 'reason': 'invalid basic tags', 'tags': tags})
            continue
        heading = h.get_text(' ', strip=True)
        formation, _, name = heading.partition('：')
        img = form.select_one('.msl-form__icon img')
        record = dict(dexNo=n, heading=heading, formation=formation if name else None,
                      name=name or heading, element=tags[1], race=tags[2], shot=tags[3],
                      battleType=tags[4], rarity=tags[5], source_url=url+'#f'+str(n),
                      image_source=(img.get('data-src') or img.get('src')) if img else None,
                      pageMetadata=metadata, tables=[], stats={}, abilityRows={}, issues=missing_basic[:])
        if supplied_race:
            record['identityNotes'] = {'race': 'User confirmed 亜人 (2026-12-06); source tag absent.'}
        for table in form.select('table'):
            raw = []
            for tr in table.select('tr'):
                cells = [c.get_text(' ', strip=True) for c in tr.find_all(['th','td'], recursive=False)]
                raw.append(cells)
                th, td = tr.find('th'), tr.find('td')
                if not th or not td:
                    continue
                label = th.get_text(' ', strip=True)
                if 'msl-table--stats' in table.get('class', []):
                    vals = tr.find_all('td')
                    if len(vals) == 3:
                        try:
                            parsed = [Decimal(v.get_text(strip=True).replace(',', '')) for v in vals]
                            if any(not v.is_finite() or v < 0 or v > 100000000 for v in parsed):
                                raise InvalidOperation('out of range')
                            if label in record['stats']:
                                record['issues'].append('duplicate stat: '+label)
                            nums = [str(v) for v in parsed]
                            record['stats'][label] = dict(zip(('hp','attack','speed'), nums))
                        except InvalidOperation:
                            record['issues'].append('invalid stat: '+label)
                else:
                    entry = {'label': label, 'text': td.get_text(' ', strip=True),
                             'abilities': [x.get_text(strip=True) for x in td.select('.msl-abil')],
                             'subtexts': [x.get_text(' ', strip=True) for x in td.select('.msl-sub')],
                             'lines': [{'text': x.get_text(' ', strip=True), 'annotations': [y.get_text(strip=True) for y in x.select('small')]} for x in td.select('.msl-line')]}
                    record['abilityRows'].setdefault(label, []).append(entry)
            record['tables'].append({'classes': table.get('class', []), 'rows': raw})
        if not record['name'].strip() or not record['race'].strip() or not record['formation']:
            record['issues'].append('missing identity field')
        required = required_stats(formation)
        for label in required:
            if label not in record['stats']:
                record['issues'].append('missing stat: '+label)
        for label in ('アビリティ','ストライクショット','友情コンボ'):
            if label not in record['abilityRows']:
                record['issues'].append('missing row: '+label)
        record['statAvailability'] = {label: ('present' if label in record['stats'] else 'required_missing' if label in required else 'not_listed') for label in ('Lv極','Lv120','タス最大値')}
        record['statsWithTasu'] = {}
        tasu = record['stats'].get('タス最大値')
        if tasu:
            for level in ('Lv極','Lv120'):
                if level in record['stats']:
                    record['statsWithTasu'][level] = {k: str(Decimal(v)+Decimal(tasu[k])) for k,v in record['stats'][level].items()}
        repair_explicit_tasu(record)
        normalize_confirmed_no_ability(record)
        normalize_reviewed_stats(record)
        records.append(record)
    if not records:
        errors.append({'reason':'no valid forms'})
    return records, errors
