"""Form-scoped extraction of factual fields, never publishing or downloading assets."""
import re
from urllib.parse import urljoin, unquote, urlsplit

from lxml import html
from source_access import BWIKI, GAMEWITH, BWIKI_IMAGE, GAMEWITH_IMAGE, scope_url, PolicyStop
from source_layout_probe import BAD_TITLE
from source_normalize import FORMS, ELEMENT, RACE, BATTLE, SHOT, LEVELS, ACQUISITION
from source_merge import normalize_stat, norm_name, norm_form

FORM_RX='|'.join(sorted(map(re.escape,FORMS),key=len,reverse=True))
BW_HEADER=re.compile(r'^NO\.?\s*(\d+)\s*(★{1,6})\s*[-－–—]?\s*('+FORM_RX+r')(?:\s+(.+))?$',re.I)
GW_HEADER=re.compile(r'^[【〖]\s*★([1-6])\s*[】〗]\s*(.+?)\s*[（(]([^（）()]+)[）)]$')
NUM=re.compile(r'^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*km/h)?$')
JP=re.compile(r'[ぁ-ゖァ-ヺー]')
BASIS_GW=re.compile(r'^Lv(99|120)(?:[＆&・+])?タス強化後$',re.I)


def text(e):
    return re.sub(r'\s+',' ',' '.join(e.itertext())).strip()


def cls(e,c):
    return c in (e.get('class') or '').split()


def byclass(e,c,tag=None):
    return [x for x in e.iterdescendants() if isinstance(x.tag,str) and (tag is None or x.tag==tag) and cls(x,c)]


def desc(e,*tags):
    return [x for x in e.iterdescendants() if x.tag in tags]


def parent(e,tag):
    return next((x for x in e.iterancestors(tag)),None)


def ancestors(e,p):
    return any(x is p for x in e.iterancestors())


def after(e,scope):
    seen=False
    for x in scope.iter():
        if x is e:seen=True;continue
        if seen:yield x


def tight(s):
    return re.sub(r'\s+','',s)


def cells(tr):
    return [x for x in tr if x.tag in ('td','th')]


def table_rows(t):
    # Ignore nested tables; otherwise identity/stat rows may be counted twice.
    return [r for r in desc(t,'tr') if parent(r,'table') is t]


def unique(seq):
    return list(dict.fromkeys(seq))


def exactly(values):
    v=unique(values)
    return v[0] if len(v)==1 else None


def numbers(c):
    v=text(c)
    return v.replace(',','').removesuffix('km/h').strip() if NUM.fullmatch(v) else None


def icon_labels(img):
    # MediaWiki can omit alt and expose the file label in the link/title or
    # thumbnail filename. Only exact known labels are consumed by callers.
    vals=[img.get('alt'),img.get('title')]
    a=parent(img,'a')
    if a is not None:vals.append(a.get('title'))
    for attr in ('src','data-src'):
        u=img.get(attr)
        if u:
            vals.append(unquote(urlsplit(u).path.rsplit('/',1)[-1]))
    out=[]
    for v in vals:
        if not v:continue
        v=re.sub(r'^(?:File|文件|ファイル|檔案):','',v.strip(),flags=re.I)
        v=re.sub(r'^\d+px-','',v)
        v=re.sub(r'\.png$','',v,flags=re.I)
        if v:out.append(v)
    return unique(out)


def icon_alt(img):
    return (img.get('alt') or '').strip().removesuffix('.png')


def url_for_icon(img,url,n):
    if f'Q{n}' not in [x.upper() for x in icon_labels(img)]:return None
    v=img.get('data-src') or img.get('src')
    if not v:return None
    try:
        host,absolute=scope_url(urljoin(url,v))
        return absolute if host==BWIKI_IMAGE else None
    except PolicyStop:return None


def parse_document(body,url,host):
    actual,_=scope_url(url)
    if actual!=host:raise ValueError('source host mismatch')
    raw=body.decode('utf-8-sig')
    if not re.search(r'(?i)<(?:html\b|!doctype\s+html)',raw[:8192]):raise ValueError('not HTML')
    s=html.document_fromstring(raw,parser=html.HTMLParser(no_network=True,recover=True))
    title=s.find('.//title')
    if title is not None and BAD_TITLE.search(text(title)):
        raise ValueError('invalid document or access challenge')
    return s


def bw_headers(scope):
    result=[]
    for th in desc(scope,'th','td'):
        m=BW_HEADER.fullmatch(text(th))
        if m:result.append((th,m))
    return result


def bw_scope(header,soup):
    # Explicit tab panel; on a single-form page narrowly locate the containing
    # main block if the template does not use tabs. Never use the whole page.
    tab=next((x for x in header.iterancestors() if cls(x,'resp-tab-content')),None)
    if tab is not None:return tab if len(bw_headers(tab))==1 else None
    for p in header.iterancestors():
        if p.tag not in ('div','section','article'):continue
        if len(bw_headers(p))!=1:break
        if byclass(p,'Qlihui','img') and any('最大LV' in tight(text(x)) for x in byclass(p,'juse-f')):
            return p
    return None


def bw_name(header,scope):
    t=parent(header,'table')
    if t is None:return None
    rows=table_rows(t)
    start=parent(header,'tr')
    if start not in rows:return None
    # The full Japanese name is in the next header-table row, not the
    # Chinese display name or a related character/overview elsewhere.
    for row in rows[rows.index(start)+1:rows.index(start)+4]:
        names=[text(c) for c in cells(row) if JP.search(text(c)) and len(text(c))<=120
               and not re.search(r'NO\.|\bCV\b|\d+km/h',text(c),re.I)]
        if names:return exactly(names)
    # Some templates place the Japanese name in the immediately following
    # standalone table. Require the first text row and Japanese script.
    nxt=next((x for x in after(t,scope) if x.tag=='table' and not ancestors(x,t)),None)
    if nxt is not None and ancestors(nxt,scope):
        rs=table_rows(nxt)
        if rs:
            return exactly([text(c) for c in cells(rs[0]) if JP.search(text(c)) and 0<len(text(c))<=120])
    return None


def bw_stat_observations(scope):
    out=[];issues=[]
    for h in byclass(scope,'juse-f'):
        m=re.match(r'^最大LV(99|120)\b',text(h),re.I)
        if not m:
            m=re.match(r'^最大LV(99|120)(?:最大|超)',tight(text(h)),re.I)
        if not m:continue
        level='Lv'+m[1]
        # The stat table follows this heading, within its own pane.
        table=None
        for x in after(h,scope):
            if x.tag=='table':table=x;break
            if cls(x,'juse-f') and re.match(r'^最大LV',text(x),re.I):break
        if table is None:continue
        v={};gauge=False;bad=False
        for r in table_rows(table):
            c=cells(r)
            if len(c)!=2:continue
            field={'HP':'hp','攻击力':'attack','攻撃力':'attack','速度':'speed'}.get(tight(text(c[0])))
            if not field:continue
            value=numbers(c[1])
            if not value or field in v:bad=True;continue
            v[field]=value
            if field=='attack':
                gauge=any(re.fullmatch(r'(反射|贯通|貫通)聚能1',label) for i in desc(c[1],'img') for label in icon_labels(i))
        try:
            if bad:raise ValueError()
            vals=normalize_stat(v)
        except ValueError:
            issues.append('unreadable BWIKI stat '+level);continue
        out.append({'level':level,'gaugeDisplayed':gauge,**vals})
    return out,issues


def bw_abilities(scope):
    result={};invalid=set()
    for tr in desc(scope,'tr'):
        c=cells(tr)
        if len(c)!=1:continue
        k={'被动技能':'base','聚能被动':'gauge','连接技能':'connect','连携技能':'connect',
           '射击技能':'shot','辅助技能':'assist'}.get(tight(text(c[0])))
        if not k or k in invalid:continue
        nextrow=tr.getnext()
        if nextrow is None or nextrow.tag!='tr' or len(cells(nextrow))!=1:continue
        v=text(cells(nextrow)[0])
        parts=[x.strip() for x in re.split(r'[/／]',v) if x.strip()]
        if parts and k not in result:result[k]=parts
        elif k in result and result[k]!=parts:result.pop(k,None);invalid.add(k)
    return result


def extract_bwiki(body,url):
    s=parse_document(body,url,BWIKI)
    records=[];errors=[]
    for h,m in bw_headers(s):
        n=int(m[1]);scope=bw_scope(h,s)
        if scope is None:
            errors.append({'dexNo':n,'reason':'ambiguous form scope'});continue
        # Observed live layout places the full Japanese name in the same th
        # as No./stars/form, not in a subsequent table row.
        name=m[4].strip() if m[4] and 0<len(m[4].strip())<=120 else bw_name(h,scope)
        if not name:
            errors.append({'dexNo':n,'reason':'missing Japanese name in identity table'});continue
        r={'dexNo':n,'name_ja':name,'formation':m[3],'rarity':len(m[2]),'source_url':url}
        # Attribute and hit-type must occur together in an identity row.
        combos=[]
        for tr in desc(scope,'tr'):
            a=[label for i in desc(tr,'img') for label in icon_labels(i)]
            e=exactly([x for x in a if x in ELEMENT])
            shot=exactly([x for x in a if x in SHOT])
            if e and shot:combos.append((e,shot))
        ident=exactly(combos)
        identity_tables=[]
        for tr in desc(scope,'tr'):
            vals=[text(c) for c in cells(tr)]
            if len(vals)==2 and vals[0] in RACE and vals[1] in BATTLE:
                t=parent(tr,'table')
                if t is not None and t not in identity_tables:identity_tables.append(t)
        # Use only the same table as the explicit race/battle row, not the
        # entire page (friendship and related forms can carry other attributes).
        if ident is None and len(identity_tables)==1:
            labels=[label for i in desc(identity_tables[0],'img') for label in icon_labels(i)]
            elem=exactly([x for x in labels if x in ELEMENT])
            shot=exactly([x for x in labels if x in SHOT])
            if elem and shot:ident=(elem,shot)
        if ident:r.update(element=ident[0],shot=ident[1])
        else:r['identityImageDiagnostics']=[label for t in identity_tables for i in desc(t,'img') for label in icon_labels(i) if len(label)<=60][:24]
        for tr in desc(scope,'tr'):
            vals=[text(c) for c in cells(tr)]
            if len(vals)==2 and vals[0] in RACE and vals[1] in BATTLE:
                if 'race' in r and (r['race'],r['battleType'])!=tuple(vals):
                    r.pop('race',None);r.pop('battleType',None);break
                r.update(race=vals[0],battleType=vals[1])
        icons=[url_for_icon(i,url,n) for i in byclass(scope,'Qlihui','img')]
        img=exactly([x for x in icons if x])
        if img:r['image_source']=img
        methods=[]
        for tr in desc(scope,'tr'):
            if tight(text(tr)).startswith('入手'):
                methods.extend(text(a) for a in desc(tr,'a') if text(a) in ACQUISITION)
        if not methods:
            # Explicit form-local acquisition icon. Do not infer category
            # merely from the event or rarity.
            labels=[x for img in desc(scope,'img') for x in icon_labels(img)
                    if x in ('联动扭蛋小图','聯動扭蛋小图')]
            if labels:methods=unique(labels)
            else:
                for tr in desc(scope,'tr'):
                    t=tight(text(tr))
                    if t.startswith('入手') and '联动限定池' in t:methods=['联动限定池']
        if methods:r['acquisition']=unique(methods)
        r['abilities']=bw_abilities(scope)
        r['observedMaximums'],r['extractionIssues']=bw_stat_observations(scope)
        if not ident:r['extractionIssues'].append('missing explicit attribute/hit type')
        records.append(r)
    if not records:errors.append({'reason':'no verified BWIKI form headers'})
    evidence=[]
    if errors:
        for cell in desc(s,'th','td'):
            value=text(cell)
            if len(value)<=120 and re.search(r'NO\.?\s*\d+',value,re.I) and '★' in value:
                t=parent(cell,'table')
                next_table=next((x for x in after(t,s) if x.tag=='table' and not ancestors(x,t)),None) if t is not None else None
                evidence.append({'header':value,'classes':[p.get('class','') for p in list(cell.iterancestors())[:7]],
                                 'nearbyJapaneseCells':[text(c) for tr in table_rows(next_table)[:2] for c in cells(tr) if JP.search(text(c)) and len(text(c))<=120] if next_table is not None else []})
                if len(evidence)>=10:break
    # The actual form-selector tab list is explicit relationship evidence,
    # but only if its Q icons exactly identify the parsed panels in the same
    # widget. An arbitrary shared page or nearby number is not evidence.
    groups=[]
    for tabs in byclass(s,'resp-tabs-list'):
        container=tabs.getparent()
        if container is None:continue
        panels=byclass(container,'resp-tabs-content')+byclass(container,'resp-tab-content')
        # Scope to one widget and distinct explicit identity headers.
        actual={int(m[1]) for panel in panels for _,m in bw_headers(panel)}
        numbers=set()
        for i in desc(tabs,'img'):
            for label in icon_labels(i):
                m=re.fullmatch(r'Q([1-9][0-9]*)',label,re.I)
                if m:numbers.add(int(m[1]))
        if len(numbers)>1 and numbers==actual and numbers<={r['dexNo'] for r in records}:
            groups.append({'dexNos':sorted(numbers),'source_url':url,'method':'explicit_form_tabs'})
    return {'characters':records,'errors':errors,'identityDiagnostics':evidence,'formGroups':groups}


def gw_sections(s):
    a=s.xpath('//*[@id="article-body"]')
    if len(a)!=1:return []
    # Duplicate #status IDs are intentional on these articles. A section ends
    # before the next h2 (not another same-ID querySelector's first result).
    headers=desc(a[0],'h2')
    sections=[]
    for h in headers:
        if h.get('id')!='status':continue
        m=GW_HEADER.fullmatch(text(h))
        if not m:continue
        try:norm_form(m[3])
        except ValueError:continue
        nodes=[]
        for x in after(h,a[0]):
            if x.tag=='h2':break
            if isinstance(x.tag,str):nodes.append(x)
        sections.append((m,nodes))
    return sections


def gw_stats(t):
    rows=[];issues=[];prior=None
    for tr in table_rows(t):
        c=cells(tr)
        if len(c)!=4:continue
        label=tight(text(c[0]))
        m=BASIS_GW.fullmatch(label)
        if m:
            v=[numbers(x) for x in c[1:]]
            if all(x is not None for x in v):
                prior={'level':'Lv'+m[1],'basis':'with_tasu','hp':v[0],'attack':v[1],'speed':v[2]}
                rows.append(prior)
            else:prior=None;issues.append('unreadable GameWith total')
        elif label=='ゲージ成功':
            attack=numbers(c[2])
            if prior and prior['basis']=='with_tasu' and attack is not None and text(c[1]) in ('-','－','—','') and text(c[3]) in ('-','－','—',''):
                rows.append({**prior,'basis':'gauge_with_tasu','attack':attack})
            else:issues.append('gauge row without explicit preceding total')
            prior=None
        else:prior=None
    return rows,issues


def extract_gamewith(body,url):
    s=parse_document(body,url,GAMEWITH)
    records=[];errors=[]
    # GameWith's compact status icon is independently numbered and explicitly
    # labelled with the complete Japanese form name. A gallery/portrait,
    # guessed URL, abbreviated label, or conflicting pair is not evidence.
    icons={}
    for i in desc(s,'img'):
        label=(i.get('alt') or '').strip()
        if not label.endswith('アイコン'):continue
        try:key=norm_name(label.removesuffix('アイコン'))
        except ValueError:continue
        for attr in ('data-src','src'):
            u=i.get(attr)
            if not u:continue
            try:host,absolute=scope_url(urljoin(url,u))
            except PolicyStop:continue
            if host!=GAMEWITH_IMAGE:continue
            n=int(re.search(r'/(\d+)\.jpg$',urlsplit(absolute).path)[1])
            icons.setdefault(key,set()).add((n,absolute))
    for m,nodes in gw_sections(s):
        r={'name_ja':m[2],'formation':m[3],'rarity':int(m[1]),'source_url':url,'abilities':{},'statRows':[],'extractionIssues':[]}
        matches=icons.get(norm_name(r['name_ja']),set())
        if len(matches)==1:
            n,icon=next(iter(matches))
            r['iconEvidence']={'dexNo':n,'url':icon,'label':r['name_ja']+'アイコン'}
        blocks=[x for x in nodes if x.tag=='div' and cls(x,'q_shousai')]
        status=[x for x in nodes if x.tag=='div' and cls(x,'q_shousai_status')]
        if len(blocks)!=1:
            r['extractionIssues'].append('ambiguous GameWith detail table')
        else:
            fields={}
            for tr in desc(blocks[0],'tr'):
                c=cells(tr)
                if len(c)!=2:continue
                label=tight(text(c[0]))
                fields.setdefault(label,[]).append(c[1])
            for label,key in [('種族','race'),('撃種','shot'),('戦型','battleType')]:
                v=fields.get(label,[])
                if len(v)==1 and text(v[0]):r[key]=text(v[0])
            v=fields.get('属性',[])
            if len(v)==1:
                a=[icon_alt(i).removesuffix('属性アイコン') for i in desc(v[0],'img')]
                e=exactly([x for x in a if x in ELEMENT])
                if e:r['element']=e
            for label,key in [('アビリティ','base'),('ゲージ','gauge'),('コネクトスキル','connect'),('ショットスキル','shot'),('アシストスキル','assist')]:
                v=fields.get(label,[])
                if len(v)==1:
                    value=text(v[0])
                    if value in ('なし','無し'):r['abilities'][key]=[]
                    elif value not in ('','-','—'):
                        r['abilities'][key]=[x.strip() for x in re.split(r'[/／]',value) if x.strip()]
            rarity=fields.get('レアリティ',[])
            if len(rarity)==1 and tight(text(rarity[0]))!='★'*r['rarity']:
                r['extractionIssues'].append('rarity header/table mismatch');r['rarity']=None
        if len(status)==1 and len(desc(status[0],'table'))==1:
            r['statRows'],notes=gw_stats(desc(status[0],'table')[0])
            r['extractionIssues']+=notes
        else:r['extractionIssues'].append('ambiguous GameWith stat table')
        r['skillFacts']={}
        # Exact labelled SS row maps, in the corresponding h3 section.
        for i,x in enumerate(nodes):
            if x.tag!='h3' or text(x)!='SS':continue
            tables=[]
            for y in nodes[i+1:]:
                if y.tag in ('h2','h3'):break
                if y.tag=='table':tables.append(y)
            if len(tables)!=1:continue
            values={}
            for tr in table_rows(tables[0]):
                c=cells(tr)
                if len(c)==2 and text(c[0]) in ('SS名','ターン数'):
                    values[text(c[0])]=text(c[1])
            if re.fullmatch(r'\d{1,2}(?:\+\d{1,2})?',tight(values.get('ターン数',''))) and values.get('SS名'):
                r['skillFacts']['ss']={'name':values['SS名'],'turns':tight(values['ターン数'])}
        friends=[]
        for i,x in enumerate(nodes):
            if x.tag!='h4':continue
            fm=re.fullmatch(r'(.+?)\s*[（(](メイン|サブ)[）)]',text(x))
            if not fm:continue
            tables=[]
            for y in nodes[i+1:]:
                if y.tag in ('h2','h3','h4'):break
                if y.tag=='table':tables.append(y)
            if len(tables)!=1:continue
            powers={}
            for tr in table_rows(tables[0]):
                c=cells(tr)
                if len(c)==2 and text(c[0]) in ('Lv99威力','Lv120威力') and numbers(c[1]) is not None:
                    powers[text(c[0])]=numbers(c[1])
            if powers:friends.append({'name':fm[1],'slot':fm[2],'powers':powers})
        if friends:r['skillFacts']['friendships']=friends
        records.append(r)
    if not records:errors.append({'reason':'no verified GameWith form headers'})
    return {'characters':records,'errors':errors}


def corroborate_maximums(wiki,gamewith):
    """Only assign a BWIKI maximum a stat basis when an exact same-form
    GameWith explicitly labelled row agrees. Preserve all unverified observations."""
    g={}
    for r in gamewith:
        k=(norm_name(r['name_ja']),norm_form(r['formation']))
        g.setdefault(k,[]).append(r)
    for w in wiki:
        k=(norm_name(w['name_ja']),norm_form(FORMS.get(w['formation'],w['formation'])))
        matches=g.get(k,[])
        w['statRows']=[]
        for obs in w.get('observedMaximums',[]):
            level=obs['level'];basis='gauge_with_tasu' if obs['gaugeDisplayed'] else 'with_tasu'
            candidates=[r for match in matches if ELEMENT.get(match.get('element'))==ELEMENT.get(w.get('element')) and ELEMENT.get(w.get('element')) for r in match.get('statRows',[]) if r['level']==level and r['basis']==basis]
            vals={k:obs[k] for k in ('hp','attack','speed')}
            if len(matches)==len(candidates)==1 and normalize_stat(vals)==normalize_stat({k:candidates[0][k] for k in vals}):
                w['statRows'].append({'level':level,'basis':basis,**vals})
            else:w['extractionIssues'].append('maximum basis not corroborated: '+level)
