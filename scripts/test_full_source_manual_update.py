import unittest
from source_access import BWIKI, GAMEWITH, PolicyStop
from source_manual_update import bw_index, gw_index, explicit_urls, collect, stage, BW_INDEX, GW_INDEX
from source_access import scope_url
from test_full_source_html_extract import doc, wiki, gw

B='https://'+BWIKI+'/gwdz/Scarlet'
G='https://'+GAMEWITH+'/article/show/595121'
MANIFEST={'activeDexNos':[9597], 'historicalDexNos':[], 'retiredTo':{}}

def html(s):return ('<html><body>'+s+'</body></html>').encode()
def fake_html_index():return html('<a href="/gwdz/Scarlet"><img alt="Q9598.png"></a>')
class Fake:
    def __init__(self,responses):self.responses=responses;self.calls=[];self.requests=0;self.content_requests=0
    def fetch(self,u):
        _,u=scope_url(u);self.calls.append(u);self.requests+=1;self.content_requests+=1
        value=self.responses[u]
        if isinstance(value,Exception):raise value
        return value

class ManualUpdate(unittest.TestCase):
    def test_explicit_image_link(self):
        v=bw_index(html('<a href="/gwdz/Scarlet"><img alt="Q9598.png"></a>'
                        '<a href="/gwdz/Other"><img alt="Q1.png"><img alt="Q2.png"></a>'
                        '<a href="https://unapproved.test/"><img alt="Q123.png"></a>'))
        self.assertEqual(v,[{'dexNo':9598,'source_url':B}])
    def test_homepage_separate_title_and_numeric_card(self):
        body=html('<div class="cards"><div class="card"><a href="/gwdz/Scarlet">绯红</a>'
                  '<a href="/gwdz/文件:9599.jpg"><img alt="9599.jpg"></a></div>'
                  '<div class="card"><a href="/gwdz/Other">其他</a><img alt="9601.jpg"></div></div>')
        self.assertEqual(bw_index(body),[{'dexNo':9599,'source_url':B},
                                         {'dexNo':9601,'source_url':'https://'+BWIKI+'/gwdz/Other'}])
    def test_gw_article_links_exact_and_ambiguous(self):
        v=gw_index(html('<div id="article-body"><a href="/article/show/595121">スカーレット</a>'
                        '<a href="/article/show/1">スカーレット</a><a href="/article/show/2">別名</a>'
                        '<a href="/article/show/284">一覧</a></div>'))
        self.assertEqual(len(v['スカーレット']),2)
        self.assertNotIn('一覧',v)
    def test_reject_external_explicit(self):
        with self.assertRaises(PolicyStop):explicit_urls('https://evil.test/x',BWIKI,4)
        with self.assertRaises(ValueError):explicit_urls(G,BWIKI,4)
        self.assertEqual(explicit_urls(B+' '+B,BWIKI,4),[B])
    def test_default_discovery_to_two_source_review(self):
        net=Fake({scope_url(BW_INDEX)[1]:fake_html_index(),
                  B:doc(wiki(9598,'スカーレット')),
                  GW_INDEX:html('<div id="article-body"><a href="/article/show/595121">スカーレット</a></div>'),
                  G:doc('<div id="article-body">'+gw('スカーレット')+'</div>')})
        report=collect(net,MANIFEST)
        merged,bridge=stage(report,MANIFEST,[{'dexNo':9597}])
        self.assertEqual(net.calls,[scope_url(BW_INDEX)[1],B,GW_INDEX,G])
        self.assertEqual([r['dexNo'] for r in merged['characters']],[9598])
        self.assertEqual(bridge['preservedActiveDexNos'],[9597])
        self.assertFalse(bridge['publishable'])
        self.assertFalse(report['assetsFetched'])
    def test_empty_index_is_not_no_new(self):
        net=Fake({scope_url(BW_INDEX)[1]:html('<p>index</p>')})
        report=collect(net,MANIFEST)
        self.assertFalse(report['indexCoverageComplete'])
        self.assertFalse(report['publishable'])
        self.assertEqual(report['pages'][0]['status'],'index_unverified')
        self.assertEqual(len(net.calls),1)
    def test_index_details_identity_must_match(self):
        net=Fake({scope_url(BW_INDEX)[1]:fake_html_index(),B:html('<p>not a detail</p>')})
        report=collect(net,MANIFEST)
        self.assertEqual(report['extracted']['bwiki'],[])
        self.assertEqual(report['pages'][-1]['status'],'needs_review')
        self.assertEqual(len(net.calls),2)
    def test_stop_does_not_retry(self):
        other='https://'+BWIKI+'/gwdz/Other'
        net=Fake({B:PolicyStop('HTTP 429')})
        report=collect(net,MANIFEST,[B,other])
        self.assertEqual(net.calls,[B])
        self.assertEqual(report['pages'][1]['status'],'host_stopped')
    def test_existing_catalog_preserved_even_without_candidates(self):
        published=[{'dexNo':9597}]
        r={'extracted':{'bwiki':[],'gamewith':[]}}
        m,b=stage(r,MANIFEST,published)
        self.assertEqual(b['preservedActiveDexNos'],[9597])
        self.assertFalse(m['publishable'])
if __name__=='__main__':unittest.main()
