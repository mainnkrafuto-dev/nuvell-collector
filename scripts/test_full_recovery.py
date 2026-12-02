import tempfile
import unittest
from pathlib import Path
from recovery_manifest import manifest

class RecoveryTests(unittest.TestCase):
    def test_changed_missing_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/'data.json'
            p.write_bytes(b'abc')
            original=manifest(root)
            p.write_bytes(b'abd')
            self.assertNotEqual(original,manifest(root))
            p.write_bytes(b'abc')
            q=root/'extra'
            q.write_bytes(b'x')
            self.assertNotEqual(original,manifest(root))
            p.unlink()
            self.assertNotEqual(original,manifest(root))

    def test_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                manifest(tmp)
