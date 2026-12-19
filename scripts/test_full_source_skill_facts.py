import unittest
from source_merge import merge
from source_normalize import adapt_batch
from test_full_source_html_extract import wiki,gw,doc,BW,gamewith
from source_html_extract import extract_bwiki,corroborate_maximums

def rows():
    w=extract_bwiki(doc(wiki()),BW)['characters'];g=gamewith(gw())['characters']
    g[0]['skillFacts']={'ss':{'name':'テストSS','turns':'16+8'},'friendships':[{'name':'テスト友情','slot':'メイン','powers':{'Lv99威力':'1000','Lv120威力':'1200'}}]}
    corroborate_maximums(w,g)
    return w,g
class SkillFactTests(unittest.TestCase):
    def test_facts_and_provenance_do_not_fake_legacy_rows(self):
        w,g=rows()
        m=merge(adapt_batch('bwiki',{'characters':w})['characters'],adapt_batch('gamewith',{'characters':g})['characters'])['characters'][0]
        self.assertEqual(m['skillFacts']['ss']['turns'],'16+8')
        self.assertEqual(m['fieldSources']['skillFacts.friendships'],['gamewith'])
        self.assertNotIn('ストライクショット',m['abilityRows'])
        self.assertIn('missing row: ストライクショット',m['issues'])
    def test_unverified_extra_fields_rejected(self):
        w,g=rows();g[0]['skillFacts']['ss']['description']='Do not save'
        n=adapt_batch('gamewith',{'characters':g})
        self.assertEqual(len(n['normalizationErrors']),1)
    def test_duplicate_friendship_slots_rejected(self):
        w,g=rows();g[0]['skillFacts']['friendships']*=2
        n=adapt_batch('gamewith',{'characters':g})
        self.assertEqual(len(n['normalizationErrors']),1)
    def test_conflicting_fact_not_silently_overwritten(self):
        w,g=rows();w[0]['skillFacts']={'ss':{'name':'別SS','turns':'16+8'}}
        m=merge(adapt_batch('bwiki',{'characters':w})['characters'],adapt_batch('gamewith',{'characters':g})['characters'])['characters'][0]
        self.assertNotIn('ss',m['skillFacts'])
        self.assertIn('conflict: skillFacts.ss',m['issues'])
if __name__=='__main__':unittest.main()
