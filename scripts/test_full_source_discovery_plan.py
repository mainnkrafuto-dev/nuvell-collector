import unittest
from source_discovery_plan import plan
BASE='https://wiki.biligame.com/gwdz/'
def r(n,p):return {'dexNo':n,'source_url':BASE+p}
class DiscoveryPlanTests(unittest.TestCase):
    def test_new_pages_dedup_and_existing_preserved(self):
        d=plan({'activeDexNos':[100,102],'historicalDexNos':[99]},[r(99,'x'),r(100,'x'),r(101,'a'),r(103,'b'),r(104,'b')])
        self.assertEqual([x['observedDexNos'] for x in d['detailPageCandidates']],[[103,104],[101]])
        self.assertFalse(d['coverageComplete'])
        self.assertEqual(d['automaticRemoval'],[])
    def test_ambiguous_dex_not_scheduled(self):
        d=plan({'activeDexNos':[100],'historicalDexNos':[]},[r(101,'a'),r(101,'b')])
        self.assertEqual(d['detailPageCandidates'],[])
        self.assertEqual(d['entries'][0]['state'],'ambiguous_source_urls')
    def test_missing_old_index_record_never_removes(self):
        d=plan({'activeDexNos':[100,101],'historicalDexNos':[99]},[])
        self.assertEqual(d['priorActiveCount'],2)
        self.assertEqual(d['automaticRemoval'],[])
    def test_invalid_duplicate_cannot_make_a_unique_request(self):
        d=plan({'activeDexNos':[],'historicalDexNos':[]},[r(100,'a'),{'dexNo':100,'source_url':'https://invalid.test/'}])
        self.assertEqual(d['detailPageCandidates'],[])
    def test_old_host_rejected(self):
        d=plan({'activeDexNos':[],'historicalDexNos':[]},[{'dexNo':100,'source_url':'https://game.technophere.com/monst/char/100/'}])
        self.assertEqual(len(d['errors']),1)
        self.assertEqual(d['detailPageCandidates'],[])
if __name__=='__main__':unittest.main()
