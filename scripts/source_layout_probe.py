"""Bounded, read-only structural investigation of an authorized sample page.

The report contains DOM locators and short factual identifiers, not the HTML,
editorial text, game assets, cookies or personal data. It does not publish.
"""
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urljoin

from source_access import BWIKI, GAMEWITH, BWIKI_IMAGE, scope_url, PolicyStop

VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
DEXS={9598,9599,9600}
MARKERS=('獣神化前','獣神化','兽神化前','兽神化','レアリティ','アビリティ','ステータス',
         '友情コンボ','ストライクショット','角色性能','被动技能','最大LV99','最大LV120')
BAD_TITLE=re.compile(r'(?:access denied|just a moment|captcha|verify you are human|禁止访问|安全验证)',re.I)
SAFE_TOKEN=re.compile(r'^[A-Za-z0-9_:-]{1,80}$')


def locator(tag,attrs):
    ident=attrs.get('id','')
    classes=[x for x in (attrs.get('class') or '').split() if SAFE_TOKEN.fullmatch(x)][:8]
    return {'tag':tag,**({'id':ident} if SAFE_TOKEN.fullmatch(ident or '') else {}),
            **({'classes':classes} if classes else {})}


class Layout(HTMLParser):
    def __init__(self,url):
        super().__init__(convert_charrefs=True)
        self.url=url;self.stack=[];self.counts=Counter()
        self.anchors=[];self.icons=[];self.title=[];self.text_count=0

    def handle_starttag(self,tag,attrs):
        a=dict(attrs);node=locator(tag,a)
        self.counts[tag]+=1
        if tag=='img':
            alt=a.get('alt') or ''
            m=re.fullmatch(r'Q(\d+)\.png',alt,re.I)
            if m and int(m.group(1)) in DEXS:
                raw=a.get('data-src') or a.get('src')
                if raw:
                    try:
                        host,url=scope_url(urljoin(self.url,raw))
                        if host==BWIKI_IMAGE:
                            item={'dexNo':int(m.group(1)),'iconReference':url,'context':self.stack[-5:]+[node]}
                            if item not in self.icons and len(self.icons)<12:self.icons.append(item)
                    except PolicyStop:pass
        if tag not in VOID:self.stack.append(node)

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)

    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i]['tag']==tag:
                del self.stack[i:]
                break

    def handle_data(self,data):
        if not self.stack:return
        if any(x['tag'] in ('script','style','noscript') for x in self.stack):return
        self.text_count+=len(data)
        if self.stack[-1]['tag']=='title':
            self.title.append(data[:200])
        markers=[]
        for m in re.finditer(r'(?i)NO\.?\s*(\d+)',data):
            if int(m.group(1)) in DEXS:markers.append('dex:'+m.group(1))
        for token in MARKERS:
            if token in data:markers.append(token)
        # Record locators only. No copied article text or descriptions.
        for token in markers:
            item={'marker':token,'context':self.stack[-7:]}
            if item not in self.anchors and len(self.anchors)<56:self.anchors.append(item)


def structure(url,body):
    host,_=scope_url(url)
    if host not in (BWIKI,GAMEWITH):raise PolicyStop('not a sample page host')
    try:html=body.decode('utf-8-sig')
    except UnicodeDecodeError as exc:raise PolicyStop('sample HTML encoding unavailable') from exc
    if not re.search(r'(?i)<(?:!doctype\s+html|html\b|head\b|body\b)',html[:8192]):
        raise PolicyStop('sample response is not HTML')
    p=Layout(url);p.feed(html);p.close()
    if BAD_TITLE.search(' '.join(p.title)):
        raise PolicyStop('sample appears to be an access challenge')
    if not p.anchors or p.text_count<100:
        raise PolicyStop('sample page structure not confirmed')
    return {'bytes':len(body),'tagCounts':dict(p.counts),'anchors':p.anchors,
            'iconReferences':p.icons,'htmlSaved':False,'assetsFetched':False}


def inspect(net, host):
    if host==BWIKI:url='https://'+BWIKI+'/gwdz/鲜血·绯红'
    elif host==GAMEWITH:url='https://'+GAMEWITH+'/article/show/595121'
    else:raise PolicyStop('no sample page for this origin')
    body=net.fetch(url)
    return {'url':url,**structure(url,body)}
