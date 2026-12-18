import tempfile
import time
import unittest
from unittest.mock import Mock
import requests
from full_storage import Storage
from full_network import Network, StopCollection, BASE

class ResilienceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Storage(self.tmp.name)
        self.store.save_state({'enabled':True,'notBefore':0})
        self.net = Network(self.store, Mock(), time.time()+600, base_interval=10, jitter=0)
        self.net.session = Mock()

    def response(self, code, headers=None, body=b'ok'):
        r = Mock()
        r.status_code = code
        r.headers = headers or {}
        r.iter_content.return_value = iter([body])
        self.net.session.get.return_value = r
        return r

    def test_429_persisted_and_bounded(self):
        for i in range(3):
            self.net.state.update(notBefore=0,nextRequestAt=0)
            self.response(429,{'Retry-After':'7200'})
            with self.assertRaises(StopCollection):
                self.net.request(BASE+'/test')
            s = self.store.state()
            self.assertGreaterEqual(s['notBefore'],time.time()+7198)
            self.assertEqual(s['rateLimitStreak'],i+1)
        self.assertFalse(s['enabled'])
        self.assertTrue(s['manualReview'])

    def test_access_denied(self):
        self.response(403)
        with self.assertRaises(StopCollection):
            self.net.request(BASE+'/test')
        self.assertFalse(self.store.state()['enabled'])

    def test_redirect(self):
        self.response(302)
        with self.assertRaises(StopCollection):
            self.net.request(BASE+'/test')
        self.assertFalse(self.store.state()['enabled'])

    def test_connection_failure(self):
        self.net.session.get.side_effect = requests.ConnectionError()
        with self.assertRaises(StopCollection):
            self.net.request(BASE+'/test')
        self.assertEqual(self.store.state()['status'],'cooldown')

    def test_wrong_origin(self):
        with self.assertRaises(StopCollection):
            self.net.request('https://example.com/test')
        self.net.session.get.assert_not_called()

    def test_budget(self):
        self.net.deadline = time.time()+1
        with self.assertRaises(StopCollection):
            self.net.request(BASE+'/test')
        self.net.session.get.assert_not_called()

    def test_oversized_response(self):
        self.response(200,body=b'x'*2000001)
        with self.assertRaises(StopCollection):
            self.net.request(BASE+'/icon/1.webp')
        self.assertFalse(self.store.state()['enabled'])

    def test_policy_diagnostic_records_rules_and_never_fetches_denied_page(self):
        r=self.response(200,body=b'User-agent: *\nDisallow: /monst/\n')
        r.text='User-agent: *\nDisallow: /monst/\n'
        self.net.load_policy()
        report=self.store.state()['policyDiagnostics']
        self.assertEqual(report['httpStatus'],200)
        self.assertEqual(report['directives'],['User-agent: *','Disallow: /monst/'])
        self.assertFalse(any(v['allowed'] for v in report['checks'].values()))
        with self.assertRaises(StopCollection):
            self.net.fetch(BASE+'/monst/characters/')
        self.net.session.get.assert_called_once()

    def test_html_policy_response_fails_closed(self):
        r=self.response(200,body=b'<html>challenge</html>')
        r.text='<html>challenge</html>'
        with self.assertRaises(StopCollection):
            self.net.load_policy()
        self.assertIsNone(self.net.policy)

    def test_cooldown_blocks_requests(self):
        self.net.state['notBefore'] = time.time()+3600
        with self.assertRaises(StopCollection):
            self.net.request(BASE+'/test')
        self.net.session.get.assert_not_called()

if __name__ == '__main__':
    unittest.main()
