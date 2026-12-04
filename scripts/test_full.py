import tempfile
import unittest
from pathlib import Path
from full_parser import parse, required_stats, revalidate_saved_stats
from full_storage import Storage, read, write
from full_network import retry_delay

class FullTests(unittest.TestCase):
    def test_cached_eris(self):
        p=Path('catalog/branches/8680.html')
        records,errors=parse(p.read_text(encoding='utf-8'),'https://game.technophere.com/monst/char/8680/')
        self.assertFalse(errors)
        by={r['dexNo']:r for r in records}
        self.assertEqual(set(by),{8680,8681,8682})
        self.assertEqual(by[8681]['statsWithTasu']['Lv120']['attack'],'40219')
        self.assertEqual(by[8681]['race'],'神')
        self.assertFalse(by[8681]['issues'])
    def test_super_types(self):
        html=Path('catalog/branches/8680.html').read_text(encoding='utf-8')
        for kind in ('超バランス','超パワー','超スピード','超砲撃'):
            modified=html.replace('>砲撃<','>'+kind+'<')
            records,errors=parse(modified,'https://example.com/')
            self.assertFalse(errors)
            self.assertEqual(next(r for r in records if r['dexNo']==8681)['battleType'],kind)
    def test_true_evolution_without_lv_max(self):
        html = """<h3 id="f9530">真獣神化：テスト</h3><div class="msl-form">
        <div class="msl-form__basic">""" + ''.join('<span class="msl-tag">'+x+'</span>' for x in ('No.9530','闇','亜人','貫通','超バランス','★6')) + """</div>
        <table class="msl-table--stats"><tr><th>Lv120</th><td>22206</td><td>17292</td><td>258.23</td></tr><tr><th>タス最大値</th><td>4900</td><td>8025</td><td>122.4</td></tr></table>
        <table><tr><th>アビリティ</th><td>テスト</td></tr><tr><th>ストライクショット</th><td>テスト</td></tr><tr><th>友情コンボ</th><td>テスト</td></tr></table></div>"""
        records, errors = parse(html,'https://example.com/')
        self.assertFalse(errors)
        self.assertFalse(records[0]['issues'])
        self.assertEqual(records[0]['statAvailability']['Lv極'],'not_listed')
        self.assertEqual(records[0]['statsWithTasu']['Lv120']['attack'],'25317')
    def test_kai_saved_revalidation(self):
        r = {'formation':'獣神化・改', 'stats':{k:{'hp':'1','attack':'2','speed':'3.1'} for k in ('Lv120','タス最大値')}, 'issues':['missing stat: Lv極','missing row: 友情コンボ'], 'statAvailability':{'Lv極':'required_missing'}}
        self.assertTrue(revalidate_saved_stats(r))
        self.assertEqual(r['issues'], ['missing row: 友情コンボ'])
        self.assertEqual(r['statAvailability']['Lv極'], 'not_listed')
        self.assertFalse(revalidate_saved_stats(r))
        r['issues'] = ['missing stat: Lv極']
        del r['stats']['Lv120']['attack']
        self.assertFalse(revalidate_saved_stats(r))
        self.assertEqual(r['issues'], ['missing stat: Lv極'])

    def test_required_stats_by_formation(self):
        for form in ('獣神化・改','真獣神化'):
            self.assertEqual(required_stats(form), ('Lv120','タス最大値'))
        self.assertEqual(required_stats('獣神化'), ('Lv極','Lv120','タス最大値'))
        self.assertEqual(required_stats('進化前'), ('Lv極',))

    def test_explicit_tasu_dash(self):
        r = {'dexNo':5656,'formation':'進化','stats':{'Lv極':{'hp':'5','attack':'928','speed':'545.27'}},'tables':[{'classes':['msl-table--stats'],'rows':[['タス最大値','−','75','55.25']]}],'issues':['invalid stat: タス最大値','missing stat: タス最大値','unrelated']}
        self.assertTrue(revalidate_saved_stats(r))
        self.assertEqual(r['statsWithTasu']['Lv極'], {'hp':'5','attack':'1003','speed':'600.52'})
        self.assertEqual(r['issues'], ['unrelated'])
        self.assertFalse(revalidate_saved_stats(r))
        for cells, expected in [
            (['−','75','55.25'], {'hp':'0','attack':'75','speed':'55.25'}),
            (['100','−','55.25'], {'hp':'100','attack':'0','speed':'55.25'}),
            (['100','75','−'], {'hp':'100','attack':'75','speed':'0'}),
            (['−','−','−'], {'hp':'0','attack':'0','speed':'0'}),
        ]:
            x = {'dexNo':1234,'formation':'進化','stats':{'Lv極':{'hp':'5','attack':'928','speed':'545.27'}},'tables':[{'classes':['msl-table--stats'],'rows':[['タス最大値']+cells]}],'issues':['invalid stat: タス最大値','missing stat: タス最大値']}
            self.assertTrue(revalidate_saved_stats(x))
            self.assertEqual(x['stats']['タス最大値'], expected)
            self.assertFalse(x['issues'])
        for cells in (['−','','75'], ['−','unknown','75'], ['−','75']):
            x = {'formation':'進化','stats':{'Lv極':{'hp':'5','attack':'928','speed':'545.27'}},'tables':[{'classes':['msl-table--stats'],'rows':[['タス最大値']+cells]}],'issues':['missing stat: タス最大値']}
            self.assertFalse(revalidate_saved_stats(x))
            self.assertEqual(x['issues'], ['missing stat: タス最大値'])
        x['tables'] = []
        self.assertFalse(revalidate_saved_stats(x))

    def test_bad_html(self):
        records,errors=parse('<html>error</html>','https://example.com/')
        self.assertFalse(records)
        self.assertTrue(errors)
    def test_storage(self):
        with tempfile.TemporaryDirectory() as d:
            s=Storage(d)
            self.assertFalse(s.state()['enabled'])
            s.put({'dexNo':8681,'issues':[],'name':'original'})
            self.assertFalse(s.put({'dexNo':8681,'issues':['bad']}))
            self.assertEqual(read(s.character_path(8681))['name'],'original')
            with self.assertRaises(ValueError):
                write(Path(d)/'oversize.json',{'x':'a'*65000})
    def test_cooldown(self):
        self.assertEqual(retry_delay('7200'),7200)
        self.assertEqual(retry_delay('bad'),3600)
        self.assertEqual(retry_delay('5'),3600)

if __name__=='__main__':
    unittest.main()
