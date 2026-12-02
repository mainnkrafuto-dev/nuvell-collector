import io
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from full_storage import write
from image_stage_gate import ready
from collect_images import save_image
from plan_images import inventory

class ImageStageTests(unittest.TestCase):
    def test_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(ready(root))
            write(root/'progress.json', {'enabled':False,'complete':True,'status':'complete'})
            audit = dict(total=1,missing=0,invalidSource=0,pendingPages=0,reviewPages=0)
            write(root/'audit.json',audit)
            self.assertTrue(ready(root))
            for key in ('missing','invalidSource','pendingPages','reviewPages'):
                write(root/'audit.json',dict(audit, **{key:1}))
                self.assertFalse(ready(root))
            write(root/'audit.json',audit)
            write(root/'progress.json', {'enabled':True,'complete':True,'status':'complete'})
            self.assertFalse(ready(root))

    def test_save_and_resume_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            images = root/'images'
            write(root/'characters/0000/1.json', {'dexNo':1,'image_source':'https://game.technophere.com/monst/wp-content/uploads/monst-lab/icon/1.webp'})
            self.assertEqual(inventory(root,[images])['counts'],{'candidate':1})
            buf = io.BytesIO()
            Image.new('RGB',(32,32)).save(buf,format='WEBP')
            p = images/'1.webp'
            save_image(buf.getvalue(),p)
            self.assertEqual(inventory(root,[images])['counts'],{'present':1})
            with self.assertRaises(Exception):
                save_image(b'not an image',p)
            self.assertEqual(p.read_bytes(),buf.getvalue())
            with patch('collect_images.shutil.disk_usage') as usage:
                usage.return_value.free = 0
                with self.assertRaises(OSError):
                    save_image(buf.getvalue(),p)
            with patch('collect_images.os.replace', side_effect=OSError('simulated failure')):
                with self.assertRaises(OSError):
                    save_image(buf.getvalue(),p)
            self.assertEqual(p.read_bytes(),buf.getvalue())
            self.assertEqual(list(images.iterdir()),[p])
            p.write_bytes(buf.getvalue()[:-1])
            self.assertEqual(inventory(root,[images])['counts'],{'candidate':1})

if __name__ == '__main__':
    unittest.main()
