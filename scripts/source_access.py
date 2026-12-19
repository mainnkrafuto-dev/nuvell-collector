"""Permission-scoped network access for the two new sources.

No network at import. Never contacts the former source or official game site.
A neutral, consistent product identifier is used only for the new hosts.
An old project-specific robots denial is also honored locally (not transmitted).
"""
import argparse
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

AGENT = 'CharacterCatalogSync/1.0'
LEGACY_AGENT = 'nuvell-catalog/2.0'
BWIKI = 'wiki.biligame.com'
BWIKI_IMAGE = 'patchwiki.biligame.com'
GAMEWITH = 'xn--eckwa2aa3a9c8j8bve9d.gamewith.jp'
GAMEWITH_IMAGE = 'img.gamewith.jp'
ORIGINS = {'bwiki': (BWIKI, BWIKI_IMAGE), 'gamewith': (GAMEWITH, GAMEWITH_IMAGE)}
SAMPLES = {
    BWIKI: '/gwdz/鲜血·绯红',
    BWIKI_IMAGE: '/images/gwdz/',
    GAMEWITH: '/article/show/595121',
    GAMEWITH_IMAGE: '/article_tools/monst/gacha/9599.jpg',
}
MIN_SPACING = 80.0
MAX_ROBOTS_BYTES = 512 * 1024
MAX_HTML_BYTES = 8_000_000
MAX_IMAGE_BYTES = 2_000_000


class PolicyStop(RuntimeError):
    pass


def normalize_path(value):
    """Normalize ASCII unreserved percent-encoding, retaining reserved bytes."""
    value = quote(value, safe="/%?&=:+;,@!~*'$()-._")
    def sub(match):
        n = int(match.group(0)[1:],16)
        c = chr(n)
        return c if re.fullmatch(r'[A-Za-z0-9._~-]',c) else '%'+format(n,'02X')
    return re.sub(r'%[0-9A-Fa-f]{2}',sub,value)


def scope_url(url):
    """Validate exact HTTPS hosts and purpose-limited paths before any access."""
    if not isinstance(url,str):
        raise PolicyStop('invalid URL')
    try:
        u=urlsplit(url)
        if u.scheme!='https' or u.username or u.password or u.port is not None or u.query or u.fragment:
            raise PolicyStop('unexpected URL components')
        host=u.hostname
    except ValueError as exc:
        raise PolicyStop('invalid URL') from exc
    decoded=unquote(u.path)
    if '\\' in decoded or any(segment in ('.','..') for segment in decoded.split('/')):
        raise PolicyStop('unsafe path')
    if host==BWIKI:
        allowed=u.path.startswith('/gwdz/') and decoded.startswith('/gwdz/') and len(decoded)>6
    elif host==BWIKI_IMAGE:
        allowed=u.path.startswith('/images/gwdz/') and decoded.startswith('/images/gwdz/') and len(decoded)>13
    elif host==GAMEWITH:
        allowed=bool(re.fullmatch(r'/article/show/[0-9]+/?',u.path))
    elif host==GAMEWITH_IMAGE:
        allowed=bool(re.fullmatch(r'/article_tools/monst/gacha/[1-9][0-9]*\.jpg',u.path))
    else:
        allowed=False
    if not allowed:
        raise PolicyStop('outside approved source scope')
    if re.search(r'%(?![0-9A-Fa-f]{2})',u.path) or any(ord(c)<32 for c in decoded):
        raise PolicyStop('invalid path encoding')
    return host,urlunsplit(('https',host,quote(u.path,safe="/%:@!$&'()*+,;=-._~"),'',''))


def retry_after(value, now, minimum):
    try:
        secs=int(value)
    except (ValueError,TypeError):
        try:secs=parsedate_to_datetime(value).timestamp()-now
        except (ValueError,TypeError,OverflowError,AttributeError):secs=minimum
    return max(minimum,secs)


def parse_robots(body):
    """Parse robots groups, merging equally specific UA groups.
    Unsupported or malformed access directives fail closed rather than allow.
    """
    if not isinstance(body,bytes) or len(body)>MAX_ROBOTS_BYTES:
        raise PolicyStop('robots response too large')
    try:text=body.decode('utf-8-sig')
    except UnicodeDecodeError as exc:raise PolicyStop('robots encoding unavailable') from exc
    if '\x00' in text or re.search(r'(?i)<\s*(?:!doctype|html|head|body)',text[:4096]):
        raise PolicyStop('robots response is not plain text')
    groups=[]
    recognized_metadata=False
    nonblank=False
    current=None
    for line in text.splitlines():
        line=line.split('#',1)[0].strip()
        if not line:continue
        nonblank=True
        key,sep,val=line.partition(':')
        key=key.strip().casefold();val=val.strip()
        if not sep:
            if re.match(r'(?i)(user-agent|allow|disallow|crawl-delay|request-rate)\b',line):
                raise PolicyStop('malformed robots directive')
            continue
        if key in ('sitemap','host') and val:
            recognized_metadata=True
        if key=='user-agent':
            if not val or not re.fullmatch(r'(?:\*|[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?)',val):
                raise PolicyStop('invalid robots agent')
            if current is None or current['has_rules']:
                current={'agents':[],'rules':[],'delays':[],'has_rules':False}
                groups.append(current)
            current['agents'].append(val.casefold())
        elif key in ('allow','disallow','crawl-delay','request-rate'):
            if current is None:raise PolicyStop('orphan robots directive')
            current['has_rules']=True
            if key in ('allow','disallow'):
                if not val:continue
                if not val.startswith('/') or re.search(r'%(?![0-9A-Fa-f]{2})',val):
                    raise PolicyStop('unsupported robots path')
                current['rules'].append((key=='allow',normalize_path(val)))
            else:
                try:
                    if key=='crawl-delay':
                        delay=float(val)
                    else:
                        match=re.fullmatch(r'(\d+)\s*/\s*(\d+)',val)
                        if not match:raise ValueError()
                        delay=int(match[2])/int(match[1])
                    if not (0<=delay<=86400*30):raise ValueError()
                except (ValueError,ZeroDivisionError,OverflowError) as exc:
                    raise PolicyStop('unsupported robots timing') from exc
                current['delays'].append(delay)
    if nonblank and not groups and not recognized_metadata:
        raise PolicyStop('robots response has no recognizable directives')
    return groups


def selected_groups(groups,agent):
    a=agent.casefold()
    matches=[]
    for group in groups:
        ranks=[0 if t=='*' else len(t) for t in group['agents'] if t=='*' or t in a]
        if ranks:matches.append((max(ranks),group))
    if not matches:return []
    high=max(n for n,_ in matches)
    return [g for n,g in matches if n==high]


def robots_allows(groups,agent,path):
    path=normalize_path(path)
    matched=[]
    for group in selected_groups(groups,agent):
        for allowed,rule in group['rules']:
            anchored=rule.endswith('$')
            core=rule[:-1] if anchored else rule
            pattern='^'+'.*'.join(re.escape(x) for x in core.split('*'))+('$' if anchored else '')
            if re.search(pattern,path):
                matched.append((len(core.replace('*','')),allowed))
    if not matched:return True
    top=max(n for n,_ in matched)
    # Conservative same-specificity tie: a denial always prevents collecting.
    return all(allowed for n,allowed in matched if n==top)


def robots_delay(groups):
    return max([MIN_SPACING]+[d for a in (AGENT,LEGACY_AGENT)
                               for g in selected_groups(groups,a) for d in g['delays']])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def transport(url, limit):
    """One request, no redirects, retries, Referer, cookies or login."""
    opener=urllib.request.build_opener(NoRedirect())
    req=urllib.request.Request(url,headers={'User-Agent':AGENT,'Accept':'*/*',
                                            'Accept-Encoding':'identity'})
    try:
        with opener.open(req,timeout=30) as response:
            data=response.read(limit+1)
            if len(data)>limit:raise PolicyStop('response size exceeded')
            return response.status,dict(response.headers.items()),data
    except urllib.error.HTTPError as exc:
        try:return exc.code,dict(exc.headers.items()),b''
        finally:exc.close()


class Network:
    def __init__(self,authorized_sources,state_path,*,send=transport,clock=time.time,sleep=time.sleep,deadline=None):
        sources=set(authorized_sources)
        if not sources or not sources<=set(ORIGINS):raise PolicyStop('approved source required')
        self.hosts={host for s in sources for host in ORIGINS[s]}
        self.path=Path(state_path)
        self.send=send;self.clock=clock;self.sleep=sleep
        self.deadline=deadline if deadline is not None else self.clock()+300
        self.states=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else {}
        if not isinstance(self.states,dict):raise PolicyStop('invalid persisted network state')
        self.policies={}
        self.requests=0
        self.content_requests=0
        self.content_successes=0

    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_name(self.path.name+'.tmp')
        tmp.write_text(json.dumps(self.states,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        tmp.replace(self.path)

    def state(self,host):
        if host not in self.hosts:raise PolicyStop('source not authorized')
        return self.states.setdefault(host,{})

    def mark(self,host,reason,delay,manual=False):
        s=self.state(host);s.update(lastError=reason,notBefore=max(s.get('notBefore',0),self.clock()+delay))
        if manual:s['manualReview']=True
        self.save()
        raise PolicyStop(reason)

    def request(self,host,url,limit):
        s=self.state(host)
        if s.get('manualReview'):raise PolicyStop('manual review required')
        now=self.clock()
        if now<s.get('notBefore',0):raise PolicyStop('origin cooldown active')
        wait=max(0,s.get('nextRequestAt',0)-now)
        if now+wait+35>self.deadline:raise PolicyStop('time budget exhausted')
        if wait:self.sleep(wait)
        # Persist before making a request; interrupted runs also respect spacing.
        interval=max(MIN_SPACING,s.get('minimumIntervalSeconds',MIN_SPACING))
        s['nextRequestAt']=self.clock()+interval
        s['lastRequestAt']=self.clock()
        self.save();self.requests+=1
        try: status,headers,body=self.send(url,limit)
        except (OSError,urllib.error.URLError,TimeoutError,PolicyStop) as exc:
            self.mark(host,'request failed: '+str(exc)[:100],3600)
        s['nextRequestAt']=max(s['nextRequestAt'],self.clock()+interval)
        self.save()
        h={str(k).casefold():v for k,v in headers.items()}
        if status==429:self.mark(host,'HTTP 429',retry_after(h.get('retry-after'),self.clock(),3600))
        if status in (401,403):self.mark(host,'HTTP access denied',86400,manual=True)
        if 300<=status<400:self.mark(host,'redirect not followed',86400,manual=True)
        if status>=500:self.mark(host,'HTTP server error',retry_after(h.get('retry-after'),self.clock(),3600))
        if len(body)>limit:self.mark(host,'response too large',3600)
        return status,body

    def policy(self,host):
        s=self.state(host)
        status,body=self.request(host,'https://'+host+'/robots.txt',MAX_ROBOTS_BYTES)
        if status!=200:self.mark(host,'robots unavailable: HTTP '+str(status),86400)
        try:groups=parse_robots(body)
        except PolicyStop as exc:self.mark(host,str(exc),86400)
        delay=robots_delay(groups)
        sample=SAMPLES[host]
        report={'httpStatus':status,'sha256':hashlib.sha256(body).hexdigest(),
                'checkedAt':datetime.fromtimestamp(self.clock(),timezone.utc).isoformat(),
                'minimumIntervalSeconds':delay,
                'samplePath':sample,
                'prefixCheckOnly':host==BWIKI_IMAGE,
                'sampleAllowed':all(robots_allows(groups,a,sample) for a in (AGENT,LEGACY_AGENT))}
        s.update(policy=report,minimumIntervalSeconds=delay,
                 nextRequestAt=max(s['nextRequestAt'],self.clock()+delay))
        self.policies[host]=groups
        self.save()
        return report

    def fetch(self,url):
        host,url=scope_url(url)
        self.state(host)
        if host not in self.policies:self.policy(host)
        path=urlsplit(url).path
        if not all(robots_allows(self.policies[host],a,path) for a in (AGENT,LEGACY_AGENT)):
            # Path denial is not bypassed using another UA, host, redirect or mirror.
            raise PolicyStop('robots disallows this path')
        limit=MAX_IMAGE_BYTES if host in (BWIKI_IMAGE,GAMEWITH_IMAGE) else MAX_HTML_BYTES
        before=self.requests
        try:status,body=self.request(host,url,limit)
        finally:self.content_requests+=self.requests-before
        if status!=200:raise PolicyStop('content unavailable: HTTP '+str(status))
        self.content_successes+=1
        return body


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',choices=tuple(ORIGINS),action='append',required=True)
    p.add_argument('--state',type=Path,required=True)
    p.add_argument('--report',type=Path,required=True)
    p.add_argument('--inspect-sample',action='store_true',help='at most one metadata-only page per authorized data host, if robots permits')
    args=p.parse_args()
    # Diagnostic command only; optional bounded sample after each host's policy.
    net=Network(args.source,args.state,deadline=time.time()+420)
    reports={}
    for host in sorted(net.hosts):
        try:reports[host]=net.policy(host)
        except PolicyStop as exc:reports[host]={'error':str(exc),'sampleAllowed':False}
    samples={}
    if args.inspect_sample:
        from source_layout_probe import inspect, PolicyStop as LayoutPolicyStop
        for host in (BWIKI,GAMEWITH):
            if host not in net.hosts:continue
            if not reports.get(host,{}).get('sampleAllowed'):
                samples[host]={'status':'not_attempted_policy'}
                continue
            try:samples[host]={'status':'inspected',**inspect(net,host)}
            except (PolicyStop,LayoutPolicyStop) as exc:samples[host]={'status':'not_inspected','reason':str(exc)}
    out={'mode':'bounded_sample' if args.inspect_sample else 'robots_only','requests':net.requests,
         'agent':AGENT,'origins':reports,'samples':samples,
         'contentRequests':net.content_requests,'contentFetched':net.content_successes>0,
         'successfulContentResponses':net.content_successes,
         'assetsFetched':False}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(out,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
