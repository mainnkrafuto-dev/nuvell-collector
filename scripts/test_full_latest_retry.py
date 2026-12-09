import unittest
from collect_latest import record_problem, merge_partial, listing_observation, record_image_problem, image_due, collect_pending_image, icon_url, RETRY, DAY
from unittest.mock import patch, Mock
import tempfile
from pathlib import Path
from io import BytesIO
from PIL import Image
from latest_discovery import cards,pending

class LatestRetryTest(unittest.TestCase):
    def test_per_character_retry_is_bounded_and_independent(self):
        failed={}
        record_problem(failed,9592,'missing stat: Lv120',100)
        self.assertEqual(failed['9592']['retryAt'],100+RETRY)
        self.assertNotIn('9593',failed)
        record_problem(failed,9592,'missing stat: Lv120',200)
        self.assertEqual(failed['9592']['retryAt'],200+2*RETRY)
        for i in range(1000):record_problem(failed,9592,'missing',300)
        self.assertEqual(failed['9592']['retryAt'],300+DAY)
        self.assertEqual(failed['9592']['attempts'],1002)

    def test_partial_merge_never_erases_known_information(self):
        old=dict(formation='獣神化',race='神',shot='反射',battleType='バランス',rarity='★6',stats={'Lv極':{'hp':'100','attack':'200','speed':'300'}},abilityRows={'アビリティ':[]},pageMetadata={'入手方法':['ガチャ（恒常）']})
        new=dict(formation='獣神化',race='不明',shot='反射',battleType='バランス',rarity=None,stats={'Lv120':{'hp':'110','attack':'210','speed':'310'}},abilityRows={},pageMetadata={})
        m=merge_partial(old,new)
        self.assertEqual(m['race'],'神')
        self.assertEqual(m['rarity'],'★6')
        self.assertEqual(set(m['stats']),{'Lv極','Lv120'})
        self.assertIn('missing stat: タス最大値',m['issues'])
        self.assertNotIn('missing stat: Lv120',m['issues'])
        self.assertIn('アビリティ',m['abilityRows'])
        self.assertEqual(m['pageMetadata'],old['pageMetadata'])

    def test_listing_only_is_explicitly_incomplete(self):
        r=listing_observation({'dexNo':123,'name':'試験','formation':'獣神化','element':'火','source_url':'https://game.technophere.com/monst/char/123/#f123'})
        self.assertEqual(r['name'],'試験')
        self.assertIsNone(r['rarity'])
        self.assertEqual(r['race'],'不明')
        self.assertEqual(r['stats'],{})
        self.assertIn('missing detail',r['issues'])
        self.assertTrue(r['listingOnly'])

    def test_image_independent_of_detail_retry(self):
        n=9592
        l=dict(dexNo=n,name='ドーヴァーオーズ',formation='獣神化',element='木',source_url='https://game.technophere.com/monst/char/9592/#f9592')
        old=listing_observation(l);old['issues'].append('missing image')
        failures={str(n):{'reason':'missing detail; missing image','attempts':2,'retryAt':9999999999}}
        buf=BytesIO();Image.new('RGB',(8,8)).save(buf,'WEBP')
        net=Mock();net.fetch.return_value=Mock(status_code=200,content=buf.getvalue())
        with tempfile.TemporaryDirectory() as tmp, patch('collect_latest.icon_path',return_value=Path(tmp)/'9592.webp'), patch('collect_latest.read',side_effect=[old,{}]), patch('collect_latest.DETAIL') as detail, patch('collect_latest.STATE'):
            self.assertTrue(image_due(l,failures,100))
            self.assertTrue(collect_pending_image(l,failures,net,lambda:None))
            net.fetch.assert_called_once_with(icon_url(n))
            updated=detail.put.call_args.args[0]
            self.assertIn('missing detail',updated['issues'])
            self.assertNotIn('missing image',updated['issues'])
            self.assertEqual(updated['image_source'],icon_url(n))
            self.assertEqual(failures[str(n)]['retryAt'],9999999999)
            self.assertEqual(failures[str(n)]['attempts'],2)
        record_image_problem(failures,n,'image HTTP 404',100)
        self.assertEqual(failures[str(n)]['imageRetryAt'],100+RETRY)
        record_problem(failures,n,'missing detail',200)
        self.assertEqual(failures[str(n)]['imageRetryAt'],100+RETRY)

    def test_bad_listing_card_does_not_block_valid_neighbor(self):
        html='<a href="/monst/char/9592/#f9999">ドーヴァーオーズ 獣神化 木 No.9592</a><a href="/monst/char/9593/#f9593">ヒステリシア 獣神化 水 No.9593</a>'
        issues=[]
        self.assertEqual([r['dexNo'] for r in cards(html,issues)],[9593])
        self.assertEqual(issues[0]['dexNo'],9592)
        with self.assertRaises(ValueError):cards(html)

    def test_changed_existing_identity_does_not_block_new_dex(self):
        rows=[{'dexNo':1,'source_url':'https://game.technophere.com/monst/char/1/#f1','formation':'獣神化'},{'dexNo':2,'source_url':'https://game.technophere.com/monst/char/2/#f2','formation':'進化'}]
        issues=[]
        queue=pending(rows,lambda n:{'source_url':'https://game.technophere.com/monst/char/3/#f1','formation':'獣神化','issues':[]} if n==1 else None,issues)
        self.assertEqual([r['dexNo'] for v in queue.values() for r in v],[2])
        self.assertEqual(issues[0]['dexNo'],1)

if __name__=='__main__':unittest.main()
