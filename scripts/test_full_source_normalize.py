import unittest

from source_normalize import adapt, adapt_batch
from source_merge import merge

WIKI='https://wiki.biligame.com/gwdz/Test'
GW='https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/article/show/123'


def w(**kw):
    r={'name_ja':'検証キャラ','dexNo':109,'formation':'兽神化','element':'火','race':'亚人',
       'shot':'反射聚能','battleType':'力量型','rarity':'★6','source_url':WIKI,
       'image_source':'https://patchwiki.biligame.com/images/gwdz/a/a/test.png'}
    r.update(kw)
    return r


def g(**kw):
    r={'name_ja':'検証キャラ','formation':'獣神化','element':'火','race':'亜人','shot':'反射',
       'battleType':'パワー','rarity':6,'source_url':GW}
    r.update(kw)
    return r


def stat(basis='with_tasu',level='Lv120',hp=100,attack=200,speed='300.05'):
    return dict(basis=basis,level=level,hp=hp,attack=attack,speed=speed)


class SourceNormalizeTests(unittest.TestCase):
    def test_bwiki_traits(self):
        r=adapt('bwiki',w())
        self.assertEqual([r[k] for k in ('dexNo','name','formation','element','race','shot','battleType','rarity')],
                         [109,'検証キャラ','獣神化','火','亜人','反射','パワー',6])

    def test_gamewith_no_number(self):
        r=adapt('gamewith',g())
        self.assertIsNone(r['dexNo'])
        data=merge([adapt('bwiki',w())],[r])
        self.assertEqual(data['characters'][0]['dexNo'],109)

    def test_pre_evolution_not_terminal(self):
        r=adapt('bwiki',w(formation='獸神化前'))
        self.assertEqual(r['formation'],'獣神化前')

    def test_unknown_language_not_invented(self):
        r=adapt('bwiki',w(race='未知种族',battleType='奇妙属性'))
        self.assertNotIn('race',r)
        self.assertNotIn('battleType',r)
        self.assertIn('unmapped race',r['normalizationIssues'])

    def test_no_translated_name_guess(self):
        with self.assertRaises(ValueError):
            adapt('bwiki',w(name_ja=None))

    def test_stats_bases_separate(self):
        r=adapt('bwiki',w(statRows=[stat('gauge_with_tasu','最大LV120',attack=240,speed='300.05km/h')]))
        self.assertEqual(r['statsWithGauge']['Lv120']['attack'],'240')
        self.assertNotIn('stats',r)
        self.assertNotIn('statsWithTasu',r)

    def test_unknown_basis_not_invented(self):
        r=adapt('bwiki',w(statRows=[stat(None,'最大LV120')]))
        self.assertNotIn('stats',r)
        self.assertNotIn('statsWithTasu',r)
        self.assertIn('unknown stat basis or level',r['normalizationIssues'])

    def test_raw_bonus_not_total(self):
        r=adapt('gamewith',g(statRows=[stat('raw','Lv99'),stat('bonus','タス最大値',hp=0,attack=0,speed=0)]))
        self.assertEqual(r['stats']['Lv極']['hp'],'100')
        self.assertEqual(r['stats']['タス最大値']['hp'],'0')
        self.assertNotIn('statsWithTasu',r)

    def test_conflicting_stat_row_removed(self):
        r=adapt('gamewith',g(statRows=[stat(),stat(attack=201),stat(attack=200)]))
        self.assertNotIn('statsWithTasu',r)
        self.assertIn('invalid or conflicting stat: statsWithTasu.Lv120',r['normalizationIssues'])

    def test_ability_canonical_and_explicit_empty(self):
        a=adapt('bwiki',w(abilities={'base':['超反传送'],'gauge':['反板块']}))
        b=adapt('gamewith',g(abilities={'base':['超AW'],'gauge':['AB']}))
        r=merge([a],[b])['characters'][0]
        self.assertEqual(r['abilityRows']['アビリティ'][0]['abilities'],['超アンチワープ'])
        self.assertEqual(r['fieldSources']['abilityRows.ゲージショット'],['bwiki','gamewith'])
        c=adapt('gamewith',g(abilities={'base':[]}))
        self.assertEqual(c['abilityRows']['アビリティ'],[])

    def test_incomplete_ability_group_not_presented_as_complete(self):
        r=adapt('bwiki',w(abilities={'base':['超反传送','未知能力']}))
        self.assertNotIn('abilityRows',r)
        self.assertIn('unmapped ability group: base',r['normalizationIssues'])

    def test_acquisition_not_inferred(self):
        r=adapt('bwiki',w(acquisition='激兽神祭'))
        self.assertEqual(r['pageMetadata']['入手方法'],['ガチャ（限定）'])
        r=adapt('bwiki',w(acquisition='未知来源'))
        self.assertNotIn('pageMetadata',r)
        self.assertIn('unmapped acquisition',r['normalizationIssues'])

    def test_notes_survive_merge(self):
        r=merge([adapt('bwiki',w(race='未知'))],[adapt('gamewith',g())])['characters'][0]
        self.assertEqual(r['race'],'亜人')
        self.assertIn('unmapped race',r['normalizationIssues']['bwiki'])
        self.assertIn('normalization: bwiki: unmapped race',r['issues'])

    def test_invalid_duplicate_identity_kept_for_merge(self):
        a=adapt_batch('bwiki',{'characters':[w(),w(source_url='https://wrong.invalid')]})
        self.assertEqual(len(a['normalizationErrors']),1)
        result=merge(a['characters']+a['rejectedIdentityRows'],[adapt('gamewith',g())])
        self.assertEqual(result['characters'],[])

    def test_bad_source_isolated(self):
        a=adapt_batch('bwiki',{'characters':[w(),w(dexNo=110,name_ja='別',source_url='https://wrong.invalid')]})
        self.assertEqual(len(a['characters']),1)
        result=merge(a['characters']+a['rejectedIdentityRows'],[adapt('gamewith',g())])
        self.assertEqual(len(result['characters']),1)
        self.assertEqual(len(result['errors']),1)

if __name__=='__main__':unittest.main()
