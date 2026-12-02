import unittest
from unittest.mock import patch
from types import SimpleNamespace
from git_checkpoint import checkpoint

class GitCheckpointTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict('os.environ', {'GITHUB_ACTIONS':'false'})
        env.start()
        self.addCleanup(env.stop)
    def simulate(self, pushes, conflict=False):
        calls=[]
        def run(args, **kwargs):
            calls.append(args[1:])
            code=0
            if args[1]=='diff': code=1
            if args[1]=='push': code=next(pushes)
            if args[1:]==['rebase','origin/main'] and conflict: code=1
            return SimpleNamespace(returncode=code, stdout='')
        return calls,run

    def test_retry(self):
        calls,run=self.simulate(iter([1,0]))
        with patch('git_checkpoint.subprocess.run',side_effect=run), patch('git_checkpoint.time.sleep'):
            checkpoint(['catalog/full'],'test')
        self.assertEqual(sum(c[0]=='push' for c in calls),2)
        self.assertIn(['rebase','origin/main'],calls)

    def test_conflict(self):
        calls,run=self.simulate(iter([1]),True)
        with patch('git_checkpoint.subprocess.run',side_effect=run):
            with self.assertRaises(RuntimeError):
                checkpoint(['catalog/full'],'test')
        self.assertIn(['rebase','--abort'],calls)
        self.assertEqual(sum(c[0]=='push' for c in calls),1)

    def test_retry_limit(self):
        calls,run=self.simulate(iter([1,1,1]))
        with patch('git_checkpoint.subprocess.run',side_effect=run), patch('git_checkpoint.time.sleep'):
            with self.assertRaises(RuntimeError):
                checkpoint(['catalog/full'],'test')
        self.assertEqual(sum(c[0]=='push' for c in calls),3)
        self.assertFalse(any('--force' in c for c in calls))

    def test_ci_code_change(self):
        with patch.dict('os.environ', {'GITHUB_ACTIONS':'true'}), patch('git_checkpoint.subprocess.run') as run, patch('git_checkpoint.subprocess.check_output',return_value='scripts/full_parser.py'):
            with self.assertRaisesRegex(RuntimeError,'Collector code changed'):
                checkpoint(['catalog/full'],'test')
            self.assertFalse(any(call.args[0][1]=='push' for call in run.call_args_list))
