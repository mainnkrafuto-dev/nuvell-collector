import copy
import unittest

from source_merge import merge

WIKI = 'https://wiki.biligame.com/gwdz/Test'
GW = 'https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/article/show/123'
ICON = 'https://patchwiki.biligame.com/images/gwdz/a/aa/Test.png'


def row(n=101, name='検証キャラ', formation='獣神化', **kw):
    result = dict(dexNo=n, name=name, formation=formation, element='火',
                  source_url=WIKI, image_source=ICON)
    result.update(kw)
    return result


def gw(name='検証キャラ', formation='獣神化', **kw):
    result = dict(name=name, formation=formation, element='火', source_url=GW)
    result.update(kw)
    return result


def stat(hp='100', attack='200', speed='30.00'):
    return dict(hp=hp, attack=attack, speed=speed)


class SourceMergeTests(unittest.TestCase):
    def test_missing_number_in_gamewith_and_field_provenance(self):
        data = merge([row(stats={'Lv極':stat()}, rarity='★6')],
                     [gw(race='亜人', shot='反射', battleType='パワー', rarity=6,
                         stats={'Lv120':stat('120','250','40')})])
        self.assertEqual(len(data['characters']), 1)
        r = data['characters'][0]
        self.assertEqual(r['dexNo'],101)
        self.assertEqual(r['rarity'],6)
        self.assertEqual(r['fieldSources']['stats.Lv極'],['bwiki'])
        self.assertEqual(r['fieldSources']['stats.Lv120'],['gamewith'])
        self.assertEqual(r['image_source'],ICON)
        self.assertFalse(r['publishable'])
        self.assertFalse(data['publishable'])
        self.assertIn('local icon not verified',r['issues'])
        self.assertIn('missing stat: タス最大値',r['issues'])

    def test_shared_article_two_branches_no_guessing(self):
        w = [row(101,'「A」 検証'), row(102,'「B」 検証'),
             row(100,'検証','獣神化前')]
        g = [gw('「B」検証'), gw('検証','獣神化前'), gw('「A」検証')]
        result = merge(w,g)
        self.assertEqual([x['dexNo'] for x in result['characters']],[100,101,102])
        self.assertEqual(len(result['review']),0)
        self.assertTrue(all('familyId' not in r for r in result['characters']))

    def test_complementary_identity_requires_complete_independent_match(self):
        ability={'アビリティ':[{'label':'アビリティ','text':'アンチワープ','abilities':['アンチワープ']}]}
        facts={'rarity':6,'race':'亜人','battleType':'パワー','abilityRows':ability}
        w=row(element=None,normalizationIssues=['missing explicit attribute/hit type'],**facts)
        g=gw(shot='貫通',**facts)
        self.assertEqual(merge([w],[g])['characters'],[])
        r=merge([w],[g],allow_complementary=True)['characters'][0]
        self.assertEqual(r['fieldSources']['element'],['gamewith'])
        self.assertEqual(r['identityVerification'],'unique_exact_form_and_matching_abilities')
        for bad in [{**g,'race':'神'},{**g,'abilityRows':{}},{**g,'dexNo':102},{**g,'abilityRows':{**ability,'ゲージショット':[]}}]:
            self.assertEqual(merge([w],[bad],allow_complementary=True)['characters'],[])
        self.assertEqual(merge([w,w],[g],allow_complementary=True)['characters'],[])
        self.assertEqual(merge([{**w,'element':'水'}],[g],allow_complementary=True)['characters'],[])
        self.assertEqual(merge([{**w,'normalizationIssues':[]}],[g],allow_complementary=True)['characters'],[])
    def test_element_and_explicit_dex_conflicts_quarantine(self):
        for other in [gw(element='水'),gw(dexNo=102)]:
            result=merge([row()],[other])
            self.assertEqual(result['characters'],[])
            self.assertEqual(len(result['review']),1)

    def test_different_form_never_merged(self):
        self.assertEqual(merge([row()],[gw(formation='進化前')])['characters'],[])

    def test_duplicate_bwiki_dex_rejected_even_with_different_names(self):
        data=merge([row(101,'A'),row(101,'B')],[gw('A'),gw('B')])
        self.assertEqual(data['characters'],[])
        self.assertEqual(len(data['review']),2)

    def test_duplicate_gamewith_name_not_arbitrarily_selected(self):
        data=merge([row()],[gw(),gw(race='神')])
        self.assertEqual(data['characters'],[])
        self.assertEqual(len(data['review']),1)

    def test_invalid_duplicate_does_not_make_match_unique(self):
        data=merge([row()],[gw(),gw(source_url='https://example.org/evil')])
        self.assertEqual(data['characters'],[])
        self.assertEqual(len(data['errors']),1)

    def test_conflicting_stats_not_chosen(self):
        data=merge([row(stats={'Lv極':stat()})],[gw(stats={'Lv極':stat('101')})])
        r=data['characters'][0]
        self.assertNotIn('Lv極',r['stats'])
        self.assertIn('conflict: stats.Lv極',r['issues'])

    def test_numeric_equivalence_preserves_zero(self):
        data=merge([row(stats={'タス最大値':stat('0','0','0.0')})],
                   [gw(stats={'タス最大値':stat(0,0,'0.00')})])
        r=data['characters'][0]
        self.assertEqual(r['stats']['タス最大値'],stat('0','0','0'))
        self.assertEqual(r['fieldSources']['stats.タス最大値'],['bwiki','gamewith'])

    def test_combined_stats_never_relabelled_as_base(self):
        r=merge([row()],[gw(statsWithTasu={'Lv120':stat()})])['characters'][0]
        self.assertNotIn('Lv120',r['stats'])
        self.assertIn('Lv120',r['statsWithTasu'])
        self.assertIn('missing stat: Lv120',r['issues'])

    def test_gauge_attack_not_confused_with_tasu_or_raw(self):
        r=merge([row(statsWithGauge={'Lv120':stat('120','300','40')})],
                [gw(statsWithTasu={'Lv120':stat('120','250','40')},
                    statsWithGauge={'Lv120':stat('120','300','40')})])['characters'][0]
        self.assertEqual(r['statsWithGauge']['Lv120']['attack'],'300')
        self.assertEqual(r['statsWithTasu']['Lv120']['attack'],'250')
        self.assertEqual(r['stats'],{})
        self.assertEqual(r['fieldSources']['statsWithGauge.Lv120'],['bwiki','gamewith'])
        self.assertNotIn('conflict: statsWithTasu.Lv120',r['issues'])

    def test_inconsistent_gauge_basis_needs_review(self):
        r=merge([row(statsWithGauge={'Lv120':stat('120','300','40')})],
                [gw(statsWithTasu={'Lv120':stat('121','250','40')})])['characters'][0]
        self.assertNotIn('Lv120',r['statsWithGauge'])
        self.assertIn('conflict: gauge stats Lv120',r['issues'])

    def test_inconsistent_combined_stat_removed(self):
        r=merge([row(stats={'Lv120':stat(),'タス最大値':stat('1','1','1')})],
                [gw(statsWithTasu={'Lv120':stat()})])['characters'][0]
        self.assertNotIn('Lv120',r['statsWithTasu'])
        self.assertIn('conflict: combined stats Lv120',r['issues'])

    def test_explicit_empty_abilities_not_same_as_unknown(self):
        r=merge([row(abilityRows={'アビリティ':[]})],[gw()])['characters'][0]
        self.assertEqual(r['abilityRows']['アビリティ'],[])
        self.assertNotIn('missing row: アビリティ',r['issues'])
        r=merge([row()],[gw()])['characters'][0]
        self.assertIn('missing row: アビリティ',r['issues'])

    def test_invalid_origin_and_numbers(self):
        for bad in (row(image_source='https://game.technophere.com/a.png'),
                    row(source_url='https://www.monster-strike.com/x'),
                    row(stats={'Lv極':stat('NaN')}),
                    row(stats={'Lv極':stat(-1)}),
                    row(dexNo=True)):
            result=merge([bad],[gw()])
            self.assertEqual(result['characters'],[])
            self.assertEqual(len(result['errors']),1)

    def test_inputs_unchanged_and_no_old_records(self):
        w,g=[row()],[gw()]
        before=copy.deepcopy((w,g))
        merge(w,g)
        self.assertEqual(before,(w,g))

if __name__ == '__main__':
    unittest.main()
