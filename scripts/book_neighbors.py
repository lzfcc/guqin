"""Build a reading-independent visual lookup for the static proofreading page."""
import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.guqin.visual_index import vectors
from experiments.scripts.sqmp_parts import clean


def nearest(matrix, count=16):
    matrix = np.ascontiguousarray(matrix, dtype=np.float32)
    count = min(count, len(matrix)-1)
    for start in range(0, len(matrix), 256):
        scores = matrix[start:start+256] @ matrix.T
        for i, row in enumerate(scores, start):
            row[i] = -np.inf
            best = np.argpartition(-row, count)[:count]
            yield best[np.argsort(-row[best])].tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--book', choices=('sqmp', 'wzz'), default='sqmp')
    edition = parser.parse_args().book
    attr = 'baseline' if edition == 'sqmp' else 'wzz'
    version = re.search(rf'data-{attr}="({edition}-v\d+)"', (ROOT/'index.html').read_text('utf8'))[1]
    book = json.loads((ROOT/'data'/'baselines'/f'{version}.json').read_bytes())
    rows, features = [], []
    for number, page in book['pages'].items():
        glyphs = [r for r in page['regions'] if r['kind'] == '谱字']
        if not glyphs:
            continue
        with Image.open(ROOT/'web'/edition/f'p{int(number):03}.webp') as image:
            gray = image.convert('L').resize(page['imageSize'])
        for r in glyphs:
            rows.append([r['id'], r['box']])
            try:
                whole, head = vectors(clean(gray.crop(r['box'])))
                # Same weighted cosine similarity as sqmp_replay, in one matrix product.
                features.append(np.concatenate((whole * np.sqrt(.65), head * np.sqrt(.35))))
            except ValueError as exc:
                raise ValueError(f"{r['id']}: {exc}") from exc
    for row, peers in zip(rows, nearest(np.stack(features)), strict=True):
        row.append(peers)
    data = json.dumps(dict(sha256=book['sha256'], rows=rows), separators=(',', ':'))
    output = ROOT/'web' if edition == 'sqmp' else ROOT/'web'/edition
    (output/'neighbors.js').write_text(f'window.bookNeighbors={data};\n', encoding='utf8')
    print(f'{version}: {len(rows)} 谱字')


if __name__ == '__main__':
    main()
