# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Reproduce and verify the portable Tianwenge mask archive from the publisher's ZIP."""
import argparse
import csv
import io
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin import dataset, roles, visual_index as vi


SOURCE_SHA256 = 'f260ce63e31f0c380b71473c353ec2d723a7c9ed89e18290f2d5e5568af83938'


def csv_bytes(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('utf8')


def tables(source):
    rows = dataset.metadata(source)
    labels = {r['index']: r['label'] for r in rows}
    held = vi.table(source, 'splits/holdout_S10')
    for row in held:
        row['label'] = labels[row['index']]
    pieces = defaultdict(set)
    for row in rows:
        pieces[row['label']].add('S' + row['piece'])
    vocabulary = [
        dict(label=label, frequency=count, pieces=' '.join(sorted(pieces[label])), label_chars=len(label))
        for label, count in Counter(labels.values()).most_common()
    ]
    return {
        'jianzipu13k/metadata.csv': csv_bytes(rows),
        'jianzipu13k/splits/holdout_S10.csv': csv_bytes(held),
        'jianzipu13k/label_vocabulary.csv': csv_bytes(vocabulary),
        'jianzipu13k/MANIFEST.csv': source.read('jianzipu13k/MANIFEST.csv'),
        'jianzipu13k/README.md': source.read('jianzipu13k/README.md'),
        'LICENSE.txt': (dataset.DATA / 'LICENSE.txt').read_text('utf8').encode(),
    }


def write(source, target):
    with ZipFile(target, 'x') as dest:
        dest.comment = dataset.MASK_FORMAT
        for key, content in tables(source).items():
            dest.writestr(ZipInfo(key), content, ZIP_DEFLATED)
        for row in vi.table(source, 'metadata'):
            name = Path(row['filename']).stem
            bits = dataset.mask_bytes(vi.glyph(source, row))
            dest.writestr(ZipInfo(f'jianzipu13k/masks/{name}.bin'), bits, ZIP_DEFLATED)


def verify(source, target):
    with ZipFile(target) as compact:
        rows = vi.table(source, 'metadata')
        if len(rows) != 13607 or compact.comment != dataset.MASK_FORMAT:
            raise ValueError('版本或数量错误')
        for key, content in tables(source).items():
            if content != compact.read(key):
                raise ValueError(f'修订包数据不一致：{key}')
        for row in rows:
            original, mask = vi.glyph(source, row), vi.glyph(compact, row)
            if not np.array_equal(np.asarray(original) < 150, np.asarray(mask) < 150):
                raise ValueError(f"墨迹不一致：{row['filename']}")
            a, boxes = roles.describe(original)
            b, restored = roles.describe(mask)
            if (boxes != restored or not np.array_equal(a, b)
                    or not np.array_equal(vi.vectors(original), vi.vectors(mask))):
                raise ValueError(f"检索特征不一致：{row['filename']}")
        print(f'Verified {len(rows)} masks, whole/head vectors and all five role windows/vectors.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=dataset.ORIGINAL)
    parser.add_argument('--output', type=Path, default=dataset.ARCHIVE)
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    if vi.digest(args.source) != SOURCE_SHA256:
        raise ValueError('原始 ZIP 的 SHA-256 与 Zenodo v1.0 不一致')
    with ZipFile(args.source) as source:
        if args.verify_only:
            verify(source, args.output)
        else:
            if args.output.exists():
                raise FileExistsError(f'不会覆盖已有数据：{args.output}')
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
                target = Path(tmp) / 'glyphs.zip'
                write(source, target)
                verify(source, target)
                target.rename(args.output)
    print(args.output.stat().st_size, vi.digest(args.output))
