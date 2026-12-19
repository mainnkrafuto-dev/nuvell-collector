import unittest
from source_sample_replay import supplement
from source_sample_collect import collect,stage
from test_full_source_sample_collect import NetworkFixture
class ReplayTests(unittest.TestCase):
    def test_exact_review_only(self):
        r=collect(NetworkFixture());row=r['extracted']['bwiki'][0];row.pop('element')
        ev={'reviewed':True,'dexNo':9598,'name_ja':'テスト','formation':'獣神化前','source_url':row['source_url'],'element':'火'}
        out=supplement(r,[ev])
        self.assertEqual(out['extracted']['bwiki'][0]['element'],'火')
        self.assertNotIn('element',row)
        self.assertEqual(out['extracted']['bwiki'][0]['reviewedSourceFields']['element']['method'],'reviewed_source_page')
    def test_wrong_name_or_override_rejected(self):
        r=collect(NetworkFixture());row=r['extracted']['bwiki'][0]
        ev={'reviewed':True,'dexNo':9598,'name_ja':'テスト','formation':'獣神化前','source_url':row['source_url'],'element':'水'}
        with self.assertRaises(ValueError):supplement(r,[ev])
        ev['name_ja']='別名';ev['element']='火'
        with self.assertRaises(ValueError):supplement(r,[ev])
if __name__=='__main__':unittest.main()
