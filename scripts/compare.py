# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
import hashlib
import json
from collections import Counter, defaultdict
from itertools import combinations
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from retrieve import ORIGINAL, ROOT, features, glyph, table

OUT = ROOT / 'experiments' / 'comparison'


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def contrasts(labels):
    groups = defaultdict(list)
    for label in sorted(set(labels)):
        for pos in range(len(label)):
            groups[label[:pos] + '_' + label[pos+1:]].append(label)
    groups = {key: values for key, values in groups.items() if len(values) > 1}
    pairs = Counter()
    for pattern, values in groups.items():
        pos = pattern.index('_')
        pairs.update(first[pos] + '/' + second[pos] for first, second in combinations(values, 2))
    print('rows, labels, characters, whitespace rows:', len(labels), len(set(labels)), len(set(''.join(labels))), sum(' ' in label for label in labels))
    print('patterns, pairs, participating labels:', len(groups), pairs.total(), len(set().union(*groups.values())))
    print('common substitutions:', pairs.most_common(8))
    save('patterns.json', groups)


def sheets(archive, rows, quiz, prefix=''):
    font = ImageFont.truetype('msyh.ttc', 18)
    for count in (0, 1, 3, 5):
        for start in (0, 10):
            sheet = Image.new('L', ((count + 1) * 156, 10 * 178), 255)
            draw = ImageDraw.Draw(sheet)
            for line, item in enumerate(quiz[start:start+10]):
                cells = [(item['id'], f'Q{start+line+1}'), *item['refs'][:count]]
                for col, (index, text) in enumerate(cells):
                    left, top = col * 156, line * 178
                    sheet.paste(glyph(archive, rows[index-1]).resize((150, 150)), (left, top))
                    draw.text((left+3, top+150), text, font=font, fill=0)
            sheet.save(OUT / f'{prefix}k{count}-{start//10+1}.png')


def external(archive, rows, gallery, pool, labels):
    pages = {
        'test01.webp': [(385,118,432,165), (385,212,432,272), (385,274,432,316)],
        'test02.webp': [(229,3,274,52), (231,55,274,97), (230,109,273,153)],
        'test03.jpg': [(312,55,365,124), (313,129,360,184), (315,191,360,246)],
    }
    if not all((ROOT / name).exists() for name in pages):
        return
    sheet = Image.new('L', (624, 9 * 178), 255)
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype('msyh.ttc', 18)
    line = 0
    for name, boxes in pages.items():
        with Image.open(ROOT / name) as page:
            for box in boxes:
                crop = page.convert('L').crop(box)
                vector = features(crop)[1]
                scores = (vector / max(np.linalg.norm(vector), 1e-8)) @ gallery
                refs = {}
                for index in pool[np.argsort(-scores, kind='stable')]:
                    refs.setdefault(labels[index], index)
                    if len(refs) == 3:
                        break
                cells = [(f'{name} #{line%3+1}', crop)] + [(label, glyph(archive, rows[index])) for label, index in refs.items()]
                for col, (text, image) in enumerate(cells):
                    sheet.paste(image.resize((150, 150)), (col*156, line*178))
                    draw.text((col*156, line*178+150), text, font=font, fill=0)
                line += 1
    sheet.save(OUT / 'local-pages.png')


def run(archive):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = table(archive, 'metadata')
    labels = [row['label'] for row in rows]
    contrasts(labels)
    labels = [''.join(label.split()) for label in labels]
    print('after whitespace normalization:', len(set(labels)), len(set(''.join(labels))))
    held = {int(row['index']) for row in table(archive, 'splits/holdout_S10')}
    queries = [pos for pos, row in enumerate(rows) if row['piece'] == '11']
    pool = np.array([pos for pos, row in enumerate(rows) if row['piece'] != '11' and pos+1 not in held])
    assert len(queries) == 2408 and len(pool) == 10889
    vectors, hashes = [], []
    for pos, row in enumerate(rows):
        assert int(row['index']) == pos+1 and row['filename'] == f'twg-{pos+1}.jpg'
        image = glyph(archive, row)
        vectors.append(features(image)[1])
        hashes.append(hashlib.sha256(image.tobytes()).digest())
    matrix = np.stack(vectors)
    matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)
    gallery = matrix[pool].T
    vocabulary = {labels[index] for index in pool}
    records = []
    for start in range(0, len(queries), 100):
        batch = queries[start:start+100]
        for query, scores in zip(batch, matrix[batch] @ gallery):
            candidates = {}
            for index in pool[np.argsort(-scores, kind='stable')]:
                if hashes[index] != hashes[query]:
                    candidates.setdefault(labels[index], int(index+1))
                if len(candidates) == 5:
                    break
            rank = next((pos for pos, label in enumerate(candidates, 1) if label == labels[query]), None)
            records.append(dict(id=query+1, target=labels[query], covered=labels[query] in vocabulary,
                                rank=rank, refs=[[index, label] for label, index in candidates.items()]))
    print('gallery, coverage, exact pixel overlap:', len(pool), sum(row['covered'] for row in records), len({hashes[index] for index in pool} & {hashes[index] for index in queries}))
    print('rank distribution:', Counter(row['rank'] for row in records))
    save('s11.json', records)
    sheets(archive, rows, records[60::120][:20])
    hard = []
    for covered in (False, True):
        distinct = {}
        for item in records:
            if item['rank'] is None and item['covered'] == covered:
                distinct.setdefault(item['target'], item)
        hard.extend(list(distinct.values())[:10])
    assert len(hard) == 20
    hard.sort(key=lambda item: item['id'])
    save('hard.json', hard)
    sheets(archive, rows, hard, 'hard-')
    external(archive, rows, gallery, pool, labels)


if __name__ == '__main__':
    with ZipFile(ORIGINAL) as archive:
        run(archive)