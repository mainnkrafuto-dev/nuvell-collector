"""Offline parser; no network or catalog mutations."""
import re
from decimal import Decimal, InvalidOperation
from bs4 import BeautifulSoup

# Explicitly reviewed forms only; absence of a source row is not generally proof of no ability.
CONFIRMED_NO_ABILITY = frozenset((134, 138, 142, 150, 164, 168, 170, 172))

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
    rows['アビリティ'] = []
    record['abilityAvailability'] = 'confirmed_none'
    record['abilityNotes'] = 'User confirmed this form has no ability; original source omits the row.'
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

def parse(html, url):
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
        if len(tags) != 6 or tags[0] != f'No.{n}' or tags[1] not in ('火','水','木','光','闇') or tags[3] not in ('反射','貫通') or tags[4] not in ('バランス','パワー','スピード','砲撃','超バランス','超パワー','超スピード','超砲撃'):
            errors.append({'dexNo': n, 'reason': 'invalid basic tags', 'tags': tags})
            continue
        heading = h.get_text(' ', strip=True)
        formation, _, name = heading.partition('：')
        img = form.select_one('.msl-form__icon img')
        record = dict(dexNo=n, heading=heading, formation=formation if name else None,
                      name=name or heading, element=tags[1], race=tags[2], shot=tags[3],
                      battleType=tags[4], rarity=tags[5], source_url=url+'#f'+str(n),
                      image_source=(img.get('data-src') or img.get('src')) if img else None,
                      pageMetadata=metadata, tables=[], stats={}, abilityRows={}, issues=[])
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
        records.append(record)
    if not records:
        errors.append({'reason':'no valid forms'})
    return records, errors
