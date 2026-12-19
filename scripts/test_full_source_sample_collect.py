import unittest
from source_sample_collect import collect,stage,PLAN
from source_access import BWIKI,GAMEWITH,PolicyStop
from test_full_source_html_extract import doc,wiki,gw

class NetworkFixture:
    def __init__(self,deny=None):
        self.requests=self.content_requests=self.content_successes=0
        self.calls=[];self.deny=deny
    def policy(self,host):
        self.requests+=1;self.calls.append(('policy',host))
        if host==self.deny:raise PolicyStop('fixture denied')
        return {'sampleAllowed':True}
    def fetch(self,url):
        self.requests+=1;self.content_requests+=1;self.content_successes+=1;self.calls.append(('fetch',url))
        if url==PLAN[0][2]:return doc(wiki(9598,'テスト')+wiki(9599,'鮮血テスト','兽神化'))
        if url==PLAN[2][2]:return doc(wiki(9600,'誓いテスト','兽神化',tab=False))
        return doc('<div id="article-body">'+gw('誓いテスト','獣神化')+gw('鮮血テスト','獣神化')+gw('テスト')+'</div>')
class SampleTests(unittest.TestCase):
    def test_bounded_work_and_review(self):
        n=NetworkFixture();report=collect(n)
        self.assertTrue(report['completeSample'])
        self.assertEqual(n.requests,5)
        self.assertEqual(n.content_requests,3)
        self.assertFalse(report['assetsFetched'])
        m={'activeDexNos':[],'historicalDexNos':[],'retiredTo':{}}
        staged,bridge=stage(report,m,[])
        self.assertEqual([x['dexNo'] for x in staged['characters']],[9598,9599,9600])
        self.assertEqual(bridge['candidateReview'][0]['recognitionTargets'],[9599,9600])
        self.assertFalse(bridge['publishable'])
    def test_reuse_gamewith_without_further_network(self):
        first=collect(NetworkFixture())
        n=NetworkFixture();r=collect(n,first)
        self.assertEqual(n.requests,3)
        self.assertTrue(r['reusedGameWith'])
        self.assertTrue(r['completeSample'])
        self.assertFalse(any(v==GAMEWITH or v==PLAN[1][2] for _,v in n.calls))
    def test_denied_origin_never_retried(self):
        n=NetworkFixture(BWIKI);report=collect(n)
        self.assertFalse(report['completeSample'])
        self.assertEqual([x for x in n.calls if x[0]=='fetch'],[('fetch',PLAN[1][2])])
        self.assertEqual(stage(report,{},[]),(None,None))
if __name__=='__main__':unittest.main()
