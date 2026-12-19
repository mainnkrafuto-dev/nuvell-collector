import unittest
from source_html_extract import extract_bwiki, extract_gamewith, corroborate_maximums
from source_normalize import adapt_batch
from source_merge import merge

BW='https://wiki.biligame.com/gwdz/Test'
GW='https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/article/show/123'
def doc(body):return ('<html><head><title>Test</title></head><body>'+body+'</body></html>').encode()
def wiki(n=123, name='テスト', form='兽神化前', gauge=False, extra='', tab=True):
    return ('<div class="'+('resp-tab-content' if tab else 'main-line-wrap')+'">'
    f'<table><tr><th>NO.{n} ★★★★★★-{form}</th></tr><tr><th>{name}</th></tr></table>'
    f'<table><tr><th><img class="Qlihui" alt="Q{n}.png" src="https://patchwiki.biligame.com/images/gwdz/Q{n}.png"></th></tr>'
    '<tr><td><img alt="火"><img alt="反射.png"></td></tr><tr><td>亚人</td><td>力量型</td></tr></table>'
    '<div class="juse-f">最大LV99 最大99</div><table><tr><th>HP</th><th>100</th></tr>'
    '<tr><th>攻击力</th><th>200'+('<img alt="反射聚能1.png">' if gauge else '')+'</th></tr>'
    '<tr><th>速度</th><th>300.5km/h</th></tr></table>'
    '<table><tr><th>被动技能</th></tr><tr><th><a>反传送</a></th></tr>'
    '<tr><th>入手<a>激兽神祭</a></th></tr></table>'+extra+'</div>')
def gw(name='テスト',form='獣神化前',gauge=False, extra='', att=200):
    return (f'<h2 id="status">〖★6〗{name}（{form}）</h2><div class="q_shousai"><table>'
    '<tr><th>レアリティ</th><td>★★★★★★</td></tr><tr><th>属性</th><td><img alt="火属性アイコン"></td></tr>'
    '<tr><th>種族</th><td>亜人</td></tr><tr><th>撃種</th><td>反射</td></tr><tr><th>戦型</th><td>パワー</td></tr>'
    '<tr><th>アビリティ</th><td><a>AW</a></td></tr></table></div>'
    '<div class="q_shousai_status"><table><tr><th>ステータス</th><th>HP</th><th>攻撃力</th><th>スピード</th></tr>'
    f'<tr><td>Lv99＆<br>タス強化後</td><td>100</td><td>{att}</td><td>300.5</td></tr>'
    +('<tr><td>ゲージ成功</td><td>-</td><td>240</td><td>-</td></tr>' if gauge else '')+
    '</table></div>'+extra)
def gamewith(s):return extract_gamewith(doc('<div id="article-body">'+s+'</div>'),GW)
class ExtractTests(unittest.TestCase):
    def test_bwiki_forms_scoped(self):
        a=extract_bwiki(doc(wiki()+wiki(124,'別テスト','兽神化')+'<img alt="Q999.png">'),BW)
        self.assertEqual([r['dexNo'] for r in a['characters']],[123,124])
        self.assertEqual(a['characters'][0]['element'],'火')
        self.assertEqual(a['characters'][0]['race'],'亚人')
        self.assertEqual(a['characters'][0]['observedMaximums'][0]['attack'],'200')
        self.assertEqual(a['characters'][0]['abilities']['base'],['反传送'])
        self.assertTrue(a['characters'][0]['image_source'].endswith('Q123.png'))
    def test_form_tabs_explicit_not_shared_page(self):
        a=extract_bwiki(doc('<div><ul class="resp-tabs-list"><li><img alt="Q123.png"></li>'
                            '<li><img alt="Q124.png"></li></ul><div class="resp-tabs-container">'
                            +wiki()+wiki(124,'別テスト','兽神化')+'</div></div>'),BW)
        self.assertEqual(a['formGroups'],[{'dexNos':[123,124],'source_url':BW,'method':'explicit_form_tabs'}])
        self.assertEqual(extract_bwiki(doc(wiki()+wiki(124,'別テスト','兽神化')),BW)['formGroups'],[])
    def test_live_header_name_in_same_cell(self):
        a=extract_bwiki(doc(wiki().replace('兽神化前</th></tr><tr><th>テスト','兽神化前 テスト')),BW)
        self.assertEqual(a['characters'][0]['name_ja'],'テスト')
    def test_file_title_and_thumbnail_label_fallback(self):
        body=wiki().replace('<img alt="火"><img alt="反射.png">','<a title="文件:火.png"><img alt=""></a><img alt="" src="https://patchwiki.biligame.com/images/gwdz/50px-反射.png">')
        x=extract_bwiki(doc(body),BW)['characters'][0]
        self.assertEqual((x['element'],x['shot']),('火','反射'))
    def test_bwiki_single_scope(self):
        self.assertEqual(extract_bwiki(doc(wiki(tab=False)),BW)['characters'][0]['dexNo'],123)
    def test_bwiki_foreign_icon_never_adopted(self):
        a=extract_bwiki(doc(wiki().replace('Q123.png','Q999.png')),BW)
        self.assertNotIn('image_source',a['characters'][0])
    def test_gamewith_duplicate_ids_and_article_boundary(self):
        a=gamewith('<h2 id="stat-simple">要約</h2>'+gw()+gw('別テスト','獣神化',True)+'<h2>関連記事</h2><div class="q_shousai"></div>')
        self.assertEqual([r['name_ja'] for r in a['characters']],['テスト','別テスト'])
        self.assertEqual(a['characters'][1]['statRows'][1]['attack'],'240')
        self.assertEqual(a['characters'][1]['statRows'][1]['hp'],'100')
    def test_exact_labelled_icon(self):
        icon='<img alt="テストアイコン" src="https://img.gamewith.jp/article_tools/monst/gacha/123.jpg">'
        a=gamewith(gw()+icon)['characters'][0]
        self.assertEqual(a['iconEvidence']['dexNo'],123)
        self.assertNotIn('iconEvidence',gamewith(gw()+icon.replace('テストアイコン','別テストアイコン'))['characters'][0])
        self.assertNotIn('iconEvidence',gamewith(gw()+icon+icon.replace('/123.jpg','/124.jpg'))['characters'][0])
    def test_gamewith_ambiguous_detail_is_not_identity(self):
        a=gamewith(gw(extra='<div class="q_shousai"></div>'))['characters'][0]
        self.assertNotIn('element',a)
        self.assertTrue(a['extractionIssues'])
    def test_combined_match_and_merge(self):
        w=extract_bwiki(doc(wiki()),BW)['characters'];g=gamewith(gw())['characters']
        corroborate_maximums(w,g)
        self.assertEqual(w[0]['statRows'][0]['basis'],'with_tasu')
        a=adapt_batch('bwiki',{'characters':w});b=adapt_batch('gamewith',{'characters':g})
        m=merge(a['characters'],b['characters'])
        self.assertEqual(m['characters'][0]['dexNo'],123)
        self.assertEqual(m['characters'][0]['fieldSources']['statsWithTasu.Lv極'],['bwiki','gamewith'])
        self.assertFalse(m['characters'][0]['publishable'])
    def test_mismatch_does_not_guess_basis(self):
        w=extract_bwiki(doc(wiki()),BW)['characters'];g=gamewith(gw(att=199))['characters']
        corroborate_maximums(w,g)
        self.assertEqual(w[0]['statRows'],[])
        self.assertTrue(w[0]['extractionIssues'])
    def test_gauge_never_used_as_nongauge(self):
        w=extract_bwiki(doc(wiki(gauge=True)),BW)['characters'];g=gamewith(gw())['characters']
        corroborate_maximums(w,g)
        self.assertEqual(w[0]['statRows'],[])
    def test_challenge_rejected(self):
        with self.assertRaises(ValueError):extract_gamewith(b'<html><title>Access denied</title></html>',GW)
    def test_skill_facts_without_editorial_prose(self):
        r=gamewith(gw(extra='<h3>SS</h3><table><tr><th>SS名</th><td>テストSS</td></tr><tr><th>ターン数</th><td>12+8</td></tr><tr><th>効果</th><td>説明</td></tr></table><h3>友情</h3><h4>友情テスト(メイン)</h4><table><tr><th>Lv99威力</th><td>1000</td></tr></table>'))['characters'][0]
        self.assertEqual(r['skillFacts']['ss']['turns'],'12+8')
        self.assertEqual(r['skillFacts']['friendships'][0]['powers'],{'Lv99威力':'1000'})
        self.assertNotIn('説明',str(r['skillFacts']))
if __name__=='__main__':unittest.main()
