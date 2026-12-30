# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
"""Generate public grayscale pages from local full-resolution renders."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', choices=('sqmp', 'wzz'), default='sqmp')
    edition = parser.parse_args().book
    source = ROOT / 'output' / edition
    target = ROOT / 'web' / edition
    target.mkdir(exist_ok=True)
    profile = ROOT / 'data' / 'knowledge' / 'books' / f'{edition}.json'
    config = json.loads(profile.read_bytes())
    pages = json.loads((ROOT / 'data' / 'baselines' / f"{config['baseline']}.json").read_bytes())['pages']
    public = {}
    total = 0
    for number, entry in pages.items():
        name = f'p{int(number):03}'
        original = source / entry.get('source', f'{name}.jpg')
        if entry.get('sha256') and hashlib.sha256(original.read_bytes()).hexdigest() != entry['sha256']:
            raise ValueError(f'原图摘要不符：{original}')
        with Image.open(original) as image:
            size = tuple(round(d * 0.7) for d in image.size)
            page = image.convert('L').resize(size, Image.Resampling.LANCZOS)
        path = target / f'{name}.webp'
        page.save(path, quality=62)
        if 'source' in entry:
            public[entry['sha256']] = hashlib.sha256(path.read_bytes()).hexdigest()
        total += path.stat().st_size
    if public:
        config['publicImages'] = public
        profile.write_text(json.dumps(config, ensure_ascii=False, indent=2)+'\n', encoding='utf8', newline='\n')
    print(f'{len(pages)} pages, {total:,} bytes')


if __name__ == '__main__':
    main()
