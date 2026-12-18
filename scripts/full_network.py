"""Network policy helpers. No requests are made on import."""
import time
import random
import hashlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import requests

BASE = 'https://game.technophere.com'
AGENT = 'nuvell-catalog/2.0'

class StopCollection(Exception):
    pass

def retry_delay(value, minimum=3600):
    try:
        return max(minimum, int(value))
    except (ValueError, TypeError):
        try:
            return max(minimum, int((parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds())+1)
        except (ValueError, TypeError, OverflowError):
            return minimum

class Network:
    def __init__(self, storage, checkpoint, deadline, base_interval=60, jitter=30):
        self.storage = storage
        self.checkpoint = checkpoint
        self.deadline = deadline
        self.state = storage.state()
        self.session = requests.Session()
        self.session.headers['User-Agent'] = AGENT
        self.policy = None
        self.policy_report = None
        self.base_interval = base_interval
        self.jitter = jitter
        self.interval = base_interval
        self.started = time.time()
        self.count = 0

    def stop(self, reason, delay, retry=None):
        self.state.update(status='cooldown' if delay and self.state.get('enabled') else 'stopped', endedAt=time.time(), endReason=reason, notBefore=max(self.state.get('notBefore',0), time.time()+delay),
                          lastError=reason, retryAfter=retry, stoppedAt=time.time(),
                          requestCount=self.count, elapsed=time.time()-self.started)
        self.storage.save_state(self.state)
        self.checkpoint()
        raise StopCollection(reason)

    def request(self, url):
        if not self.state.get('enabled') or time.time() < self.state.get('notBefore',0):
            raise StopCollection('disabled or cooldown active')
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc != 'game.technophere.com':
            raise StopCollection('unexpected origin')
        wait = max(0, self.state.get('nextRequestAt',0)-time.time())
        if time.time()+wait+60 >= self.deadline:
            raise StopCollection('time budget exhausted')
        time.sleep(wait)
        self.state.update(status='running', heartbeatAt=time.time(), requestCount=self.count+1, elapsed=time.time()-self.started)
        self.state['nextRequestAt'] = time.time()+self.interval+random.uniform(0,self.jitter)
        self.storage.save_state(self.state)
        self.checkpoint()
        if time.time()+60 >= self.deadline:
            raise StopCollection('time budget exhausted')
        self.count += 1
        try:
            response = self.session.get(url, timeout=(10,30), allow_redirects=False, stream=True)
        except requests.RequestException as exc:
            self.stop(type(exc).__name__,3600)
        if response.status_code != 200:
            response.close()
        if response.status_code == 429:
            self.state['rateLimitStreak'] = self.state.get('rateLimitStreak',0)+1
            if self.state['rateLimitStreak'] >= 3:
                self.state.update(enabled=False, manualReview=True)
            self.stop('HTTP 429',retry_delay(response.headers.get('Retry-After'), minimum=min(86400,3600*2**min(5,self.state['rateLimitStreak']-1))),response.headers.get('Retry-After'))
        if response.status_code in (401,403):
            self.state.update(enabled=False, manualReview=True)
            self.stop('access denied; manual review required',86400)
        if response.status_code >= 500:
            self.stop('server error',retry_delay(response.headers.get('Retry-After')))
        if 300 <= response.status_code < 400:
            self.state.update(enabled=False, manualReview=True)
            self.stop('unexpected redirect; manual review required',86400)
        if response.status_code == 200:
            limit = 2_000_000 if '/icon/' in parts.path else 8_000_000
            chunks = bytearray()
            try:
                for chunk in response.iter_content(65536):
                    chunks.extend(chunk)
                    if len(chunks) > limit or time.time() >= self.deadline:
                        self.state['enabled'] = False
                        self.stop('response size or time limit exceeded', 0)
                response._content = bytes(chunks)
                response._content_consumed = True
            except requests.RequestException as exc:
                self.stop(type(exc).__name__,3600)
            finally:
                response.close()
        self.state['nextRequestAt'] = max(self.state.get('nextRequestAt',0), time.time()+self.interval+random.uniform(0,self.jitter))
        self.storage.save_state(self.state)
        if response.status_code == 200 and url != BASE+'/robots.txt':
            self.state['rateLimitStreak'] = 0
        return response

    def load_policy(self):
        response = self.request(BASE+'/robots.txt')
        self.policy = RobotFileParser()
        if response.status_code == 404:
            body = ''
        elif response.status_code == 200:
            body = response.text
        else:
            self.stop('robots unavailable',3600)
        # Keep a bounded, inspectable record of the public robots directives.
        if len(body.encode('utf-8'))>512*1024 or '<html' in body[:4096].lower() or '<!doctype html' in body[:4096].lower():
            self.policy = None
            self.stop('robots response is not a usable policy',3600)
        lines = body.splitlines()
        self.policy.parse(lines)
        directives = [line.split('#',1)[0].strip() for line in lines]
        directives = [line for line in directives if line.partition(':')[0].strip().lower() in ('user-agent','allow','disallow','crawl-delay','request-rate')]
        samples = {'listing':'/monst/characters/','detail':'/monst/char/9592/','image':'/monst/wp-content/uploads/monst-lab/icon/9592.webp'}
        self.policy_report = {'checkedAt':time.time(),'httpStatus':response.status_code,'agent':AGENT,'sha256':hashlib.sha256(body.encode('utf-8')).hexdigest(),'directives':directives[:200],'truncated':len(directives)>200,'checks':{key:{'path':path,'allowed':self.policy.can_fetch(AGENT,BASE+path)} for key,path in samples.items()}}
        self.state['policyDiagnostics'] = self.policy_report
        delay = self.policy.crawl_delay(AGENT)
        rate = self.policy.request_rate(AGENT)
        self.interval = max(self.base_interval, delay or 0, rate.seconds/rate.requests if rate and rate.requests else 0)
        self.policy_report['minimumIntervalSeconds'] = self.interval
        self.state['nextRequestAt'] = max(self.state.get('nextRequestAt',0),time.time()+self.interval)
        self.storage.save_state(self.state)
        self.checkpoint()

    def fetch(self, url):
        if self.policy is None or not self.policy.can_fetch(AGENT,url):
            raise StopCollection('robots policy disallows or unavailable')
        return self.request(url)
