import unittest

from source_access import PolicyStop
from source_layout_probe import structure

URL='https://wiki.biligame.com/gwdz/Test'


class LayoutProbeTests(unittest.TestCase):
    def test_bounded_locators_and_icon_references(self):
        body=('<!doctype html><html><head><title>Test</title></head><body>'
              '<div class="page"><section id="form"><span>NO.9598</span>'
              '<span>兽神化前</span><img alt="Q9598.png" data-src="https://patchwiki.biligame.com/images/gwdz/a/aa/Q9598.png">'
              '<div>被动技能</div><p>'+('unreported description '*20)+'</p>'
              '</section></div></body></html>').encode()
        r=structure(URL,body)
        self.assertTrue(any(x['marker']=='dex:9598' for x in r['anchors']))
        self.assertEqual(r['iconReferences'][0]['dexNo'],9598)
        self.assertNotIn('unreported description',str(r))
        self.assertFalse(r['htmlSaved'])
        self.assertFalse(r['assetsFetched'])

    def test_wrong_host_icon_ignored(self):
        body=('<html><body><span>NO.9599</span><img alt="Q9599.png" src="https://evil.invalid/asset.png">'
              '<p>'+'x'*150+'</p></body></html>').encode()
        self.assertEqual(structure(URL,body)['iconReferences'],[])

    def test_challenge_never_a_valid_sample(self):
        html='<html><head><title>Just a moment</title></head><body>NO.9598'+('x'*200)+'</body></html>'
        with self.assertRaises(PolicyStop):structure(URL,html.encode())

    def test_non_html_or_no_anchors(self):
        with self.assertRaises(PolicyStop):structure(URL,b'not HTML')
        with self.assertRaises(PolicyStop):structure(URL,('<html><body>'+'x'*200+'</body></html>').encode())

if __name__=='__main__':unittest.main()
