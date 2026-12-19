"""Review-only representation of directly listed totals for future detail consumers.

No mutation of the Collector legacy schema or preview/public catalog. The existing
runtime contract still requires separate migration review before publication.
"""
from decimal import Decimal
from source_merge import normalize_stat, STAT_FIELDS, SOURCES
from source_review_bridge import source_evidence

LEVELS=('Lv極','Lv120')


def project(row):
    if row.get('status')!='staged' or row.get('publishable') is not False or not source_evidence(row):
        raise ValueError('requires staged dual-source evidence')
    fields=row.get('fieldSources',{})
    errors=[]
    observations={}
    for group in ('stats','statsWithTasu','statsWithGauge'):
        values=row.get(group,{})
        if not isinstance(values,dict):raise ValueError('invalid stat group')
        observations[group]={}
        for level,v in values.items():
            if level not in LEVELS and not (group=='stats' and level=='タス最大値'):
                errors.append('unknown level: '+group+'.'+level);continue
            evidence=fields.get(group+'.'+level)
            if not isinstance(evidence,list) or not evidence or not set(evidence)<=set(SOURCES):
                errors.append('unverified stat provenance: '+group+'.'+level);continue
            try:observations[group][level]=normalize_stat(v)
            except ValueError:errors.append('invalid stat row: '+group+'.'+level)
    raw=observations['stats'];totals=observations['statsWithTasu'];gauge=observations['statsWithGauge']
    levels={}
    for level in LEVELS:
        b=raw.get(level);t=raw.get('タス最大値');c=totals.get(level);g=gauge.get(level)
        if b and t and c and any(Decimal(b[k])+Decimal(t[k])!=Decimal(c[k]) for k in STAT_FIELDS):
            errors.append('raw/tasu/total conflict: '+level)
            c=None
        if g and c and (any(Decimal(g[k])!=Decimal(c[k]) for k in ('hp','speed')) or Decimal(g['attack'])<Decimal(c['attack'])):
            errors.append('gauge/total conflict: '+level)
            g=None
        levels[level]={
            'raw':b,'tasuBonus':t,'withTasu':c,'withGauge':g,
            'rawAvailability':'reported' if b else 'not_available',
            'tasuAvailability':'reported' if t else 'not_available',
            'totalAvailability':('verified_sum' if b and t and c else 'directly_reported') if c else 'not_available',
            'gaugeAvailability':'reported' if g else 'not_available',
            'fieldSources':{k:fields[k] for k in (f'stats.{level}','stats.タス最大値',f'statsWithTasu.{level}',f'statsWithGauge.{level}') if k in fields},
        }
    return {'dexNo':row['dexNo'],'mode':'direct_total_detail_review','publishable':False,
            'levels':levels,'issues':errors,'legacyCompatibilityBlocked':any(x['withTasu'] is not None and (x['raw'] is None or x['tasuBonus'] is None) for x in levels.values())}


def project_batch(staged):
    if staged.get('mode')!='offline_source_review' or staged.get('publishable') is not False:
        raise ValueError('only staged review output allowed')
    return {'schema':1,'mode':'direct_total_detail_review','publishable':False,
            'characters':[project(row) for row in staged['characters']]}
