import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from full_storage import Storage, read, write

class StorageResilience(unittest.TestCase):
    def test_failed_replace_preserves_old_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'record.json'
            write(p, {'value':1})
            with patch('full_storage.os.replace', side_effect=OSError('simulated failure')):
                with self.assertRaises(OSError):
                    write(p, {'value':2})
            self.assertEqual(read(p), {'value':1})
            self.assertEqual(list(Path(tmp).iterdir()), [p])

    def test_oversize_preserves_old_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'record.json'
            write(p, {'value':1})
            with self.assertRaises(ValueError):
                write(p, {'value':'x'*64001})
            self.assertEqual(read(p), {'value':1})

    def test_incomplete_record_cannot_replace_good_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Storage(tmp)
            s.put({'dexNo':1,'issues':[],'name':'original'})
            self.assertFalse(s.put({'dexNo':1,'issues':['missing'],'name':'bad'}))
            self.assertEqual(read(s.character_path(1))['name'],'original')

    def test_low_disk_preserves_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'record.json'
            write(p, {'value':1})
            with patch('full_storage.shutil.disk_usage') as usage:
                usage.return_value.free = 0
                with self.assertRaises(OSError):
                    write(p, {'value':2})
            self.assertEqual(read(p), {'value':1})
