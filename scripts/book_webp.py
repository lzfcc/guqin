# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
"""Generate the public grayscale page images from the local SQMP renders."""
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'output' / 'sqmp'
TARGET = ROOT / 'web' / 'sqmp'


def main():
    TARGET.mkdir(exist_ok=True)
    total = 0
    for number in range(1, 160):
        name = f'p{number:03}'
        with Image.open(SOURCE / f'{name}.jpg') as image:
            size = tuple(round(d * 0.7) for d in image.size)
            page = image.convert('L').resize(size, Image.Resampling.LANCZOS)
        path = TARGET / f'{name}.webp'
        page.save(path, quality=62)
        total += path.stat().st_size
    print(f'{number} pages, {total:,} bytes')


if __name__ == '__main__':
    main()
