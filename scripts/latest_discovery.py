"""Offline listing parser and incremental discovery planning."""
import re
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
BASE='https://game.technophere.com'
LIST=BASE+'/monst/characters/'
RANK={'進化前':0,'未進化':0,'獣神化前':0,'真獣神化前':0,'進化':1,'神化':1,'獣神化':2,'獣神化・改':3,'獣神化改':3,'真獣神化':4}
def cards(html, issues=None):
    invalid=set()
    def reject(n,reason):
        if issues is None:raise ValueError(reason)
        issues.append({'dexNo':n,'reason':reason})
        invalid.add(n)
        out.pop(n,None)
    doc=BeautifulSoup(html,'html.parser')
    out={}
    for a in doc.select('a[href*="/monst/char/"]'):
        t=' '.join(a.stripped_strings)
        m=re.search(r'No\.\s*(\d+)',t)
        f=re.search(r'\s+(真獣神化前|真獣神化|獣神化・改|獣神化改|獣神化前|獣神化|神化|進化前|進化|未進化)\s+([火水木光闇])',t)
        if not m or not f:continue
        n=int(m[1]);url=urljoin(LIST,a['href']);u=urlsplit(url)
        if u.scheme!='https' or u.netloc!='game.technophere.com' or not re.fullmatch(r'/monst/char/\d+/',u.path) or u.query or u.fragment!=f'f{n}':
            reject(n,f'Invalid listing identity {n}');continue
        name=t[:f.start()].strip()
        if re.match(r'^\S\s+\S',name):name=name.split(' ',1)[1]
        row={'dexNo':n,'name':name,'formation':f[1],'element':f[2],'source_url':url}
        if n in invalid:continue
        if not name or n in out and out[n]!=row:
            reject(n,f'Conflicting listing identity {n}');continue
        out[n]=row
    if not out:raise ValueError('No valid latest listing cards')
    return list(out.values())
def pending(rows,store,issues=None):
    result={}
    for c in rows:
        n=c['dexNo'];old=store(n)
        if old and (old.get('source_url')!=c['source_url'] or (not old.get('issues') and old.get('formation')!=c['formation'])):
            reason=f'Source identity or formation changed {n}'
            if issues is None:raise ValueError(reason)
            issues.append({'dexNo':n,'reason':reason});continue
        if not old or old.get('issues') or old.get('formation')!=c['formation']:
            result.setdefault(c['source_url'].split('#')[0],[]).append(c)
    return result
