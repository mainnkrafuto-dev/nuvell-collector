"""Second stage. Explicit opt-in, after detail collection and review."""
import argparse
import io
import os
import tempfile
import time
from pathlib import Path
from PIL import Image
from full_storage import Storage
from full_network import Network, StopCollection
from image_stage_gate import ready
from plan_images import inventory

ROOT = Path('catalog/full')
IMAGES = Path('catalog/images')
STATE = Storage(Path('catalog/image-state'))

def save_image(data, path):
    if len(data) > 2_000_000:
        raise ValueError('image too large')
    with Image.open(io.BytesIO(data)) as im:
        if im.format != 'WEBP' or not (0 < im.width <= 2048 and 0 < im.height <= 2048):
            raise ValueError('unexpected image format or dimensions')
        im.load()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--execute', action='store_true')
    cli.add_argument('--existing', nargs='*', type=Path, default=[])
    args = cli.parse_args()
    plan = inventory(ROOT, [IMAGES, *args.existing])
    print(plan['counts'], flush=True)
    if not args.execute:
        return
    if not ready(ROOT):
        raise SystemExit('Detail stage incomplete')
    # This entry point is deliberately not enabled for unattended execution.
    # A durable checkpoint implementation must be supplied by the runner.
    raise SystemExit('Image execution disabled until durable checkpoint runner is configured')

if __name__ == '__main__':
    main()
