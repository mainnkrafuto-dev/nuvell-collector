import unittest
from source_detail_projection import project
from source_merge import merge
from test_full_source_html_extract import wiki,gw,doc,BW,GW,gamewith
from source_html_extract import extract_bwiki,corroborate_maximums
from source_normalize import adapt_batch

def sample():
    w=extract_bwiki(doc(wiki()),BW)['characters'];g=gamewith(gw())['characters']
    corroborate_maximums(w,g)
    return merge(adapt_batch('bwiki',{'characters':w})['characters'],adapt_batch('gamewith',{'characters':g})['characters'])['characters'][0]

class ProjectionTests(unittest.TestCase):
    def test_total_does_not_invent_raw(self):
        r=project(sample());l=r['levels']['Lv極']
        self.assertEqual(l['totalAvailability'],'directly_reported')
        self.assertIsNone(l['raw']);self.assertIsNone(l['tasuBonus'])
        self.assertEqual(l['withTasu']['attack'],'200')
        self.assertTrue(r['legacyCompatibilityBlocked'])
        self.assertFalse(r['publishable'])
    def test_provenance_required(self):
        a=sample();a['fieldSources'].pop('statsWithTasu.Lv極')
        r=project(a);self.assertIsNone(r['levels']['Lv極']['withTasu'])
        self.assertTrue(r['issues'])
    def test_invalid_gauge_total_not_used(self):
        a=sample()
        a['statsWithGauge']['Lv極']={'hp':'101','attack':'240','speed':'300.5'}
        a['fieldSources']['statsWithGauge.Lv極']=['gamewith']
        self.assertIsNone(project(a)['levels']['Lv極']['withGauge'])
    def test_inconsistent_sum_not_used(self):
        a=sample()
        a['stats']={'Lv極':{'hp':'50','attack':'100','speed':'100'},'タス最大値':{'hp':'50','attack':'100','speed':'100'}}
        a['fieldSources'].update({'stats.Lv極':['bwiki'],'stats.タス最大値':['bwiki']})
        self.assertIsNone(project(a)['levels']['Lv極']['withTasu'])
    def test_no_publishable_input(self):
        a=sample();a['publishable']=True
        with self.assertRaises(ValueError):project(a)
if __name__=='__main__':unittest.main()
