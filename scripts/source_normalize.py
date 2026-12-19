"""Normalize reviewed, permission-cleared source rows offline.

Does NOT access a website or guess the raw HTML schema. The caller supplies
form-scoped facts and explicitly identifies the measurement basis of stat rows.
Unknown Chinese/Japanese terms are reported and not silently translated.
"""
import argparse
import json
import re
import unicodedata
from pathlib import Path

from source_merge import SOURCES, normalize, normalize_stat

FORMS={
    '进化前':'進化前','未进化':'未進化','兽神化前':'獣神化前','真兽神化前':'真獣神化前',
    '进化':'進化','神化':'神化','兽神化':'獣神化','兽神化改':'獣神化・改',
    '兽神化·改':'獣神化・改','兽神化・改':'獣神化・改','真兽神化':'真獣神化',
}
# Traditional spelling is explicitly listed, not converted using approximate translation.
FORMS.update({'獸神化前':'獣神化前','真獸神化前':'真獣神化前','獸神化':'獣神化',
              '獸神化改':'獣神化・改','獸神化・改':'獣神化・改','獸神化·改':'獣神化・改',
              '真獸神化':'真獣神化','進化前':'進化前','進化':'進化','未進化':'未進化',
              '未進化前':'未進化','神化':'神化'})
ELEMENT={'火':'火','水':'水','木':'木','光':'光','闇':'闇','暗':'闇',
         '火属性':'火','水属性':'水','木属性':'木','光属性':'光','暗属性':'闇',
         '火屬性':'火','水屬性':'水','木屬性':'木','光屬性':'光','暗屬性':'闇'}
SHOT={'反射':'反射','反射聚能':'反射','贯通':'貫通','貫通':'貫通',
      '贯通聚能':'貫通','貫通聚能':'貫通','反射ゲージ':'反射','貫通ゲージ':'貫通'}
# No guessed effect translations. Known base battle-type labels only.
BATTLE={'力量型':'パワー','力量':'パワー','平衡型':'バランス',
        '平衡':'バランス','速度型':'スピード','速度':'スピード',
        '炮击型':'砲撃','炮击':'砲撃','砲擊型':'砲撃','砲擊':'砲撃',
        'パワー':'パワー','パワー型':'パワー','バランス':'バランス','バランス型':'バランス',
        'スピード':'スピード','スピード型':'スピード','砲撃':'砲撃','砲撃型':'砲撃'}
RACE={'亚人':'亜人','亞人':'亜人','亜人':'亜人','神':'神','魔人':'魔人',
      '魔王':'魔王','妖精':'妖精','圣骑士':'聖騎士','聖騎士':'聖騎士',
      'ロボット':'ロボット','ドラゴン':'ドラゴン','幻妖':'幻妖',
      '獣':'獣','ユニバース':'ユニバース',
      'サムライ':'サムライ','魔族':'魔族','鉱物':'鉱物','幻獣':'幻獣','鳥':'鳥','妖怪':'妖怪'}
# Strictly reviewed primitive labels. Do not infer acquisition from rarity.
ACQUISITION={
    '联动扭蛋小图':'ガチャ（期間限定）','聯動扭蛋小图':'ガチャ（期間限定）',
    '联动限定池':'ガチャ（期間限定）','激兽神祭':'ガチャ（限定）','激獸神祭':'ガチャ（限定）','激獣神祭':'ガチャ（限定）',
    '超兽神祭':'ガチャ（限定）','超獸神祭':'ガチャ（限定）','超獣神祭':'ガチャ（限定）',
    'ガチャ（限定）':'ガチャ（限定）','ガチャ（恒常）':'ガチャ（恒常）',
    'ガチャ（期間限定）':'ガチャ（期間限定）','ドロップ（恒常）':'ドロップ（恒常）',
    'ドロップ（期間限定）':'ドロップ（期間限定）',
}
ABILITY={
    'AW':'アンチワープ','超AW':'超アンチワープ','反传送':'アンチワープ',
    '超反传送':'超アンチワープ','反傳送':'アンチワープ','超反傳送':'超アンチワープ',
    'AB':'アンチブロック','反板块':'アンチブロック','反板塊':'アンチブロック',
    'AGB':'アンチ重力バリア','超AGB':'超アンチ重力バリア','反重力护罩':'アンチ重力バリア',
    '超反重力护罩':'超アンチ重力バリア',
    'ADW':'アンチダメージウォール','超ADW':'超アンチダメージウォール',
    '反伤害壁':'アンチダメージウォール','超反伤害壁':'超アンチダメージウォール',
    '反风':'アンチウィンド','超反风':'超アンチウィンド',
    '反風':'アンチウィンド','超反風':'超アンチウィンド',
    '反减速壁':'アンチ減速壁','超反减速壁':'超アンチ減速壁',
    '反減速壁':'アンチ減速壁','超反減速壁':'超アンチ減速壁',
    '反减速板':'アンチ減速床','反減速床':'アンチ減速床',
}
# Reviewed bilingual abbreviations from the Scarlet sample and the existing
# catalog's canonical names; do not extrapolate to other kill/SS variants.
ABILITY.update({
    '外侧位置克星EL':'アウトポジションキラーEL','アウトキラーEL':'アウトポジションキラーEL',
    '壁SS回合缩减':'壁SSターン短縮','壁SS短縮':'壁SSターン短縮',
    '聚能倍率保持':'ゲージ倍率保持','ゲージ倍率保持':'ゲージ倍率保持',
    '初击克星':'ファーストキラー','Fキラー':'ファーストキラー',
    'SS回合急速':'SSターンヘイスト','SSヘイスト':'SSターンヘイスト',
})
# Exact bilingual labels compared on the five 2026 Christmas collaboration
# forms; no generic suffix translation, and unknown groups still fail closed.
ABILITY.update({
    '扫雷者':'マインスイーパー','MS':'マインスイーパー',
    '扫雷者M':'マインスイーパーM','MSM':'マインスイーパーM',
    '超扫雷者M':'超マインスイーパーM','超MSM':'超マインスイーパーM',
    '超扫雷者L':'超マインスイーパーL','超MSL':'超マインスイーパーL',
    '弱点克星L':'弱点キラーL','超阻停镭射M':'超レーザーストップM','超LSM':'超レーザーストップM',
    '反转移壁':'アンチ転送壁','反転送壁':'アンチ転送壁',
    '超反转移壁':'超アンチ転送壁','超反転送壁':'超アンチ転送壁',
    '护罩':'バリア','反魔法阵':'アンチ魔法陣','反魔法陣':'アンチ魔法陣',
    '魔封EL':'魔封じEL','魔封':'魔封じ','灵魂窃取L':'ソウルスティールL',
    'SS回合缩减':'SSターン短縮','SS短縮':'SSターン短縮',
    '长力量模式':'ロングパワーモード','Lパワーモード':'ロングパワーモード',
    '回血M':'リジェネM','墙壁增幅M':'壁ブーストM','反減速床':'アンチ減速床',
    '反減速壁':'アンチ減速壁','超反減速壁':'超アンチ減速壁',
})
ABILITY.update({v:v for v in tuple(ABILITY.values())})
ABILITY_FIELDS={'base':'アビリティ','gauge':'ゲージショット','connect':'コネクトスキル',
                'shot':'ショットスキル','assist':'アシストスキル'}
BASIS={'raw':'stats','bonus':'stats','with_tasu':'statsWithTasu','gauge_with_tasu':'statsWithGauge'}
LEVELS={'Lv99':'Lv極','Lv極':'Lv極','最大LV99':'Lv極','最大Lv99':'Lv極',
        'Lv120':'Lv120','最大LV120':'Lv120','最大Lv120':'Lv120',
        'タス最大値':'タス最大値'}


def token(value):
    return unicodedata.normalize('NFKC',value).strip() if isinstance(value,str) else value


def adapt(source, raw, *, allow_absent_element=False):
    if source not in SOURCES or not isinstance(raw,dict):
        raise ValueError('invalid raw source record')
    notes=raw.get('extractionIssues',[])
    if not isinstance(notes,list):raise ValueError('invalid extraction issues')
    issues=list(notes)
    if any(not isinstance(x,str) for x in issues):raise ValueError('invalid extraction issues')
    norm={}
    for key in ('source_url','dexNo'):
        if key in raw:norm[key]=raw[key]
    norm['name']=raw.get('name_ja')
    # Strict identity: the Japanese name is separately observable on both
    # sites. Do not machine-translate the Chinese character name.
    f=token(raw.get('formation'))
    if source=='bwiki': f=FORMS.get(f,f)
    norm['formation']=f
    e=token(raw.get('element'))
    norm['element']=ELEMENT.get(e)
    if source=='bwiki' and raw.get('image_source'):
        norm['image_source']=raw['image_source']
    for k,m in (('race',RACE),('shot',SHOT),('battleType',BATTLE)):
        v=token(raw.get(k))
        if v is None:continue
        if source=='gamewith' and k=='race' and isinstance(v,str) and re.search(r'[ぁ-んァ-ヶ一-龯]',v):
            # GameWith's Japanese race field is authoritative as a string.
            norm[k]=v
        elif isinstance(v,str) and v in m:norm[k]=m[v]
        else:issues.append('unmapped '+k)
    if raw.get('rarity') is not None:
        norm['rarity']=raw['rarity']
    stats={}
    invalid=set()
    items=raw.get('statRows',[])
    if not isinstance(items,list):raise ValueError('invalid statRows')
    for r in items:
        if not isinstance(r,dict):
            issues.append('invalid stat row')
            continue
        level=LEVELS.get(token(r.get('level')))
        basis=r.get('basis')
        group=BASIS.get(basis) if isinstance(basis,str) else None
        if group is None or level is None or (basis=='bonus')!=(level=='タス最大値'):
            issues.append('unknown stat basis or level')
            continue
        key=(group,level)
        if key in invalid:continue
        try:
            def number(k):
                v=r.get(k)
                if k=='speed' and isinstance(v,str):
                    v=re.sub(r'\s*km/h\s*$','',v)
                return v
            values=normalize_stat({k:number(k) for k in ('hp','attack','speed')})
            if key in stats and stats[key]!=values:
                raise ValueError('contradictory duplicate stat')
            stats[key]=values
        except ValueError:
            invalid.add(key)
            stats.pop(key,None)
            issues.append('invalid or conflicting stat: '+group+'.'+level)
    for (group,level),values in stats.items():
        norm.setdefault(group,{})[level]=values
    acq=raw.get('acquisition')
    if acq is not None:
        if isinstance(acq,str):acq=[acq]
        if not isinstance(acq,list) or not acq or any(not isinstance(x,str) or x not in ACQUISITION for x in acq):
            issues.append('unmapped acquisition')
        else:norm['pageMetadata']={'入手方法':sorted(set(ACQUISITION[x] for x in acq))}
    ability=raw.get('abilities',{})
    if not isinstance(ability,dict):raise ValueError('invalid abilities')
    for key,items in ability.items():
        label=ABILITY_FIELDS.get(key)
        if label is None or not isinstance(items,list):
            issues.append('invalid ability group: '+str(key))
            continue
        if any(not isinstance(x,str) or x not in ABILITY for x in items):
            # One unmapped member means the entire set is incomplete; never
            # report a partial ability set as complete.
            issues.append('unmapped ability group: '+key)
            continue
        names=[ABILITY[x] for x in items]
        norm.setdefault('abilityRows',{})[label]=([{'label':label,'text':' / '.join(names),
                                                   'abilities':names,'subtexts':[],'lines':[]}] if names else [])
    if 'skillFacts' in raw:norm['skillFacts']=raw['skillFacts']
    # Reject invalid identity/URL using the same downstream contract.
    _, validated=normalize(source,norm,allow_absent_element=allow_absent_element and source=='bwiki' and raw.get('element') is None)
    validated['normalizationIssues']=issues
    return validated


def adapt_batch(source, data, *, allow_absent_element=False):
    if not isinstance(data,dict) or not isinstance(data.get('characters'),list):
        raise ValueError('expected characters array')
    rows=[];errors=[];rejected=[]
    for row in data['characters']:
        try:rows.append(adapt(source,row,allow_absent_element=allow_absent_element))
        except (ValueError,TypeError,KeyError,AttributeError) as exc:
            errors.append({'dexNo':row.get('dexNo') if isinstance(row,dict) else None,'reason':str(exc)})
            if isinstance(row,dict):
                form=token(row.get('formation'))
                if source=='bwiki' and isinstance(form,str):form=FORMS.get(form,form)
                # Keep the failed row's identity visible to duplicate checks.
                rejected.append({'dexNo':row.get('dexNo'),'name':row.get('name_ja'),
                                 'formation':form,'source_url':row.get('source_url'),'element':None})
    return {'schema':1,'source':source,'characters':rows,'normalizationErrors':errors,
            'rejectedIdentityRows':rejected}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',choices=SOURCES,required=True)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists() or 'catalog' in args.output.resolve().parts:
        raise SystemExit('choose new review-only output outside catalog')
    data=adapt_batch(args.source,json.loads(args.input.read_text(encoding='utf-8')))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2)
        f.write('\n')
    print(f"normalized {len(data['characters'])}; invalid {len(data['normalizationErrors'])}; no publication")


if __name__=='__main__':
    main()
