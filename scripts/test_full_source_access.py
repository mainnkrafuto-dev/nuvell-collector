import json
import tempfile
import unittest
from pathlib import Path

from source_access import (AGENT, LEGACY_AGENT, BWIKI, BWIKI_IMAGE, GAMEWITH, GAMEWITH_IMAGE,
    Network, PolicyStop, parse_robots, robots_allows, robots_delay, scope_url)

PAGE='https://wiki.biligame.com/gwdz/Test'
ICON='https://patchwiki.biligame.com/images/gwdz/a/aa/Q101.png'
GW='https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/article/show/123'
GW_ICON='https://img.gamewith.jp/article_tools/monst/gacha/9599.jpg'


class Fake:
    def __init__(self):
        self.time=1000.0;self.calls=[];self.replies={}
    def clock(self):return self.time
    def sleep(self,n):self.time+=n
    def send(self,url,limit):
        self.calls.append((url,limit,self.time))
        return self.replies.get(url,(200,{},b'User-agent: *\nDisallow:\n') if url.endswith('/robots.txt') else (200,{},b'data'))


class SourceAccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'state.json'
        self.fake=Fake()
    def tearDown(self):self.tmp.cleanup()
    def net(self,sources=('bwiki',)):
        return Network(sources,self.path,send=self.fake.send,clock=self.fake.clock,
                       sleep=self.fake.sleep,deadline=self.fake.clock()+1000)

    def test_exact_authorized_hosts_and_paths(self):
        for url,host in ((PAGE,BWIKI),(ICON,BWIKI_IMAGE),(GW,GAMEWITH),(GW_ICON,GAMEWITH_IMAGE)):
            self.assertEqual(scope_url(url)[0],host)
        for url in ('https://game.technophere.com/monst/char/123/',
                    'https://www.monster-strike.com/news/x',
                    'https://wiki.biligame.com/other/Test',
                    'https://wiki.biligame.com.evil.test/gwdz/Test',
                    'https://wiki.biligame.com:443/gwdz/Test',
                    'https://wiki.biligame.com/gwdz/../private',
                    'https://wiki.biligame.com/gwdz/%2e%2e/private',
                    'https://wiki.biligame.com/gwdz/Test?private=1',
                    'https://wiki.biligame.com/gwdz/Test#fragment',
                    'https://someone@wiki.biligame.com/gwdz/Test',
                    'http://wiki.biligame.com/gwdz/Test','https://img.gamewith.jp/article_tools/monst/gacha/9599.jpg?x=1','https://img.gamewith.jp/article_tools/other/9599.jpg'):
            with self.subTest(url=url),self.assertRaises(PolicyStop):scope_url(url)

    def test_permission_source_gate(self):
        n=self.net()
        with self.assertRaises(PolicyStop):n.fetch(GW)
        self.assertEqual(self.fake.calls,[])

    def test_no_legacy_project_or_official_requests(self):
        n=self.net(('bwiki','gamewith'))
        for url in ('https://game.technophere.com/monst/char/123/','https://www.monster-strike.com/news/x'):
            with self.assertRaises(PolicyStop):n.fetch(url)
        self.assertEqual(self.fake.calls,[])

    def test_group_and_longest_rules(self):
        g=parse_robots(b'User-agent: *\nDisallow: /\nUser-agent: CharacterCatalogSync\n'
                       b'Disallow: /gwdz/\nAllow: /gwdz/Test$\n')
        self.assertTrue(robots_allows(g,AGENT,'/gwdz/Test'))
        self.assertFalse(robots_allows(g,AGENT,'/gwdz/Test2'))
        self.assertFalse(robots_allows(g,LEGACY_AGENT,'/gwdz/Test'))

    def test_explicit_legacy_denial_is_honored_without_network_retry(self):
        robot='https://'+BWIKI+'/robots.txt'
        self.fake.replies[robot]=(200,{},b'User-agent: *\nDisallow:\nUser-agent: nuvell-catalog\nDisallow: /\n')
        n=self.net()
        report=n.policy(BWIKI)
        self.assertFalse(report['sampleAllowed'])
        with self.assertRaises(PolicyStop):n.fetch(PAGE)
        self.assertEqual([x[0] for x in self.fake.calls],[robot])

    def test_actual_agent_denial(self):
        g=parse_robots(b'User-agent: CharacterCatalogSync\nDisallow: /gwdz/\n')
        self.assertFalse(robots_allows(g,AGENT,'/gwdz/Test'))

    def test_wildcard_end_anchor_and_unicode(self):
        g=parse_robots('User-agent: *\nDisallow: /gwdz/*秘$\nDisallow: /gwdz/%E9%B2%9C\n'.encode())
        self.assertFalse(robots_allows(g,AGENT,'/gwdz/秘密秘'))
        self.assertTrue(robots_allows(g,AGENT,'/gwdz/秘密秘x'))
        self.assertFalse(robots_allows(g,AGENT,'/gwdz/鲜血'))

    def test_tie_denial_and_multiple_matching_groups(self):
        g=parse_robots(b'User-agent: CharacterCatalogSync\nAllow: /gwdz/\n'
                       b'User-agent: CharacterCatalogSync\nDisallow: /gwdz/\n')
        self.assertFalse(robots_allows(g,AGENT,'/gwdz/Test'))

    def test_crawl_delay_respected(self):
        robot='https://'+BWIKI+'/robots.txt'
        self.fake.replies[robot]=(200,{},b'User-agent: *\nCrawl-delay: 120\nRequest-rate: 1/150\n')
        n=self.net()
        self.assertEqual(n.fetch(PAGE),b'data')
        self.assertEqual((n.content_requests,n.content_successes),(1,1))
        self.assertEqual([x[0] for x in self.fake.calls],[robot,PAGE])
        self.assertGreaterEqual(self.fake.calls[1][2]-self.fake.calls[0][2],150)

    def test_independent_host_pacing(self):
        self.net().policy(BWIKI)
        self.net().policy(BWIKI_IMAGE)
        self.assertEqual(self.fake.calls[0][2],self.fake.calls[1][2])
        self.assertIn(BWIKI_IMAGE,json.loads(self.path.read_text()))

    def test_network_state_preserves_spacing_after_reopen(self):
        self.net().policy(BWIKI)
        self.net().policy(BWIKI)
        self.assertGreaterEqual(self.fake.calls[1][2]-self.fake.calls[0][2],80)

    def test_http_429_blocks_origin_and_honors_retry_after(self):
        self.fake.replies['https://'+BWIKI+'/robots.txt']=(429,{'Retry-After':'7200'},b'')
        n=self.net()
        with self.assertRaises(PolicyStop):n.policy(BWIKI)
        self.assertGreaterEqual(n.states[BWIKI]['notBefore'],8200)
        with self.assertRaises(PolicyStop):self.net().policy(BWIKI)
        self.assertEqual(len(self.fake.calls),1)
        self.net().policy(BWIKI_IMAGE)
        self.assertEqual(len(self.fake.calls),2)

    def test_403_requires_manual_review_no_retry(self):
        self.fake.replies['https://'+BWIKI+'/robots.txt']=(403,{},b'')
        with self.assertRaises(PolicyStop):self.net().policy(BWIKI)
        self.assertTrue(json.loads(self.path.read_text())[BWIKI]['manualReview'])
        with self.assertRaises(PolicyStop):self.net().policy(BWIKI)
        self.assertEqual(len(self.fake.calls),1)

    def test_redirect_not_followed(self):
        self.fake.replies['https://'+BWIKI+'/robots.txt']=(301,{'Location':'https://other.invalid/'},b'')
        with self.assertRaises(PolicyStop):self.net().policy(BWIKI)
        self.assertEqual(len(self.fake.calls),1)

    def test_unsuccessful_robots_no_content_fetch(self):
        self.fake.replies['https://'+BWIKI+'/robots.txt']=(404,{},b'')
        with self.assertRaises(PolicyStop):self.net().fetch(PAGE)
        self.assertEqual(len(self.fake.calls),1)

    def test_robots_html_and_malformed_timing_refused(self):
        for b in (b'<html>blocked</html>',b'User-agent: *\nCrawl-delay: NaN',
                  b'Disallow: /',b'User-agent: *\nRequest-rate: 0/2',b'{"error":"denied"}',b'Access denied'):
            with self.subTest(body=b),self.assertRaises(PolicyStop):parse_robots(b)

    def test_image_own_origin_policy_required(self):
        n=self.net()
        n.policy(BWIKI)
        self.fake.replies['https://'+BWIKI_IMAGE+'/robots.txt']=(200,{},b'User-agent: *\nDisallow: /images/')
        with self.assertRaises(PolicyStop):n.fetch(ICON)
        self.assertEqual([x[0] for x in self.fake.calls],
                         ['https://'+BWIKI+'/robots.txt','https://'+BWIKI_IMAGE+'/robots.txt'])

    def test_independent_gamewith_icon_policy(self):
        robot='https://'+GAMEWITH_IMAGE+'/robots.txt'
        n=self.net(('gamewith',))
        self.fake.replies[robot]=(200,{},b'User-agent: *\nDisallow: /article_tools/monst/gacha/')
        with self.assertRaises(PolicyStop):n.fetch(GW_ICON)
        self.assertEqual([v[0] for v in self.fake.calls],[robot])
        self.assertFalse(any(BWIKI_IMAGE in v[0] for v in self.fake.calls))

    def test_gamewith_icon_permission_scope_and_spacing(self):
        n=self.net()
        with self.assertRaises(PolicyStop):n.fetch(GW_ICON)
        self.assertEqual(self.fake.calls,[])
        n=self.net(('gamewith',));self.assertEqual(n.fetch(GW_ICON),b'data')
        self.assertGreaterEqual(self.fake.calls[1][2]-self.fake.calls[0][2],80)
        self.assertEqual(self.fake.calls[1][1],2000000)


if __name__=='__main__':unittest.main()
