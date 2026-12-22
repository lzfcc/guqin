# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / 'guqin-24437901-jianzipu13k_v1.0.zip'
DATA = ROOT / 'data' / 'jianzipu13k'
ARCHIVE = DATA / 'glyphs.zip'
CORRECTIONS = DATA / 'corrections.json'
MASK_FORMAT = b'guqin.mask/1;300x300;black<150'
OUTPUT = ROOT / 'experiments' / 'retrieval'


def table(archive, name):
    with archive.open(f'jianzipu13k/{name}.csv') as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding='utf-8-sig')))


def corrections():
    data = json.loads(CORRECTIONS.read_bytes())
    if data['dataset'] != 'jianzipu13k_v1.0':
        raise ValueError('修正表数据集版本不匹配')
    changes = {}
    for item in data['corrections']:
        key = item['id']
        if (type(key) is not int or not 1 <= key <= 13607 or key in changes
                or not all(isinstance(item[k], str) and item[k].strip() for k in ('original', 'corrected'))):
            raise ValueError(f'重复或无效的修正：{key}')
        changes[key] = item['original'], item['corrected']
    return changes


def apply_corrections(rows, changes):
    result = []
    remaining = changes.copy()
    for row in rows:
        key = int(row['index'])
        if key in changes:
            original, corrected = changes[key]
            if key not in remaining or row['label'] != original:
                raise ValueError(f'修正编号重复或与原标冲突：{key}')
            remaining.pop(key)
            row = dict(row, label=corrected, label_chars=str(len(corrected)))
        result.append(row)
    if remaining:
        raise ValueError(f'修正编号不存在：{sorted(remaining)}')
    return result


def metadata(archive):
    rows = table(archive, 'metadata')
    if archive.comment == MASK_FORMAT or 'jianzipu13k/MANIFEST.csv' in archive.namelist():
        return apply_corrections(rows, corrections())
    return rows


def mask_bytes(image):
    if image.size != (300, 300):
        raise ValueError('原图尺寸必须为 300×300')
    return image.convert('L').point(lambda p: 255 if p >= 150 else 0, mode='1').tobytes()


def glyph(archive, row):
    if archive.comment == MASK_FORMAT:
        name = Path(row['filename']).stem
        raw = archive.read(f'jianzipu13k/masks/{name}.bin')
        if len(raw) != 38 * 300:
            raise ValueError(f'位图长度错误：{name}')
        return Image.frombytes('1', (300, 300), raw).convert('L')
    with Image.open(io.BytesIO(archive.read('jianzipu13k/glyphs/' + row['filename']))) as image:
        return image.convert('L')


def ink(image, size):
    return 1 - np.asarray(image.resize((size, size), Image.Resampling.BOX), dtype=np.float32) / 255


def features(image):
    mask = image.point(lambda value: 255 if value < 150 else 0)
    cropped = mask.crop(mask.getbbox())
    pixels = 1 - ink(cropped, 48)
    vertical, horizontal = np.gradient(pixels)
    angle = np.arctan2(vertical, horizontal) % np.pi
    magnitude = np.hypot(vertical, horizontal)
    bins = [(magnitude * (np.floor(angle * 8 / np.pi) == direction)).reshape(8, 6, 8, 6).sum(axis=(1, 3)) for direction in range(8)]
    return ink(image, 24).ravel(), np.sqrt(np.stack(bins)).ravel()


def evaluate(scores, rows, probes, fingerprints, mode):
    records = []
    labels = np.array([row['label'] for row in rows])
    indices = np.arange(len(rows))
    eligible = ~np.isin(indices, probes)
    other = np.array([row['piece'] != '10' for row in rows])
    for position, query in enumerate(probes):
        allowed = eligible & (other if mode == 'cross' else (indices < query) & ~other)
        duplicates = allowed & (fingerprints == fingerprints[query])
        pool = indices[allowed & ~duplicates]
        ranked = pool[np.argsort(-scores[position, pool], kind='stable')]
        candidates = {}
        for match in ranked:
            candidates.setdefault(str(labels[match]), int(match + 1))
            if len(candidates) == 5:
                break
        target = str(labels[query])
        records.append(dict(id=int(query + 1), target=target, candidates=candidates,
                            covered=bool(np.any(labels[pool] == target)), excluded=int(duplicates.sum())))
    return records


def summarize(records):
    counts = {f'top{limit}': sum(row['target'] in list(row['candidates'])[:limit] for row in records) for limit in (1, 3, 5)}
    return dict(total=len(records), covered=sum(row['covered'] for row in records),
                excluded=sum(row['excluded'] for row in records), **counts)


def montage(archive, rows, records):
    sheet = Image.new('L', (4 * 150, 6 * 174), 255)
    draw = ImageDraw.Draw(sheet)
    for line, record in enumerate(records):
        for column, index in enumerate([record['id'], *list(record['candidates'].values())[:3]]):
            left, top = column * 150, line * 174
            sheet.paste(glyph(archive, rows[index - 1]).resize((150, 150)), (left, top))
            draw.text((left + 5, top + 151), f'#{index}', fill=0, font_size=16)
    sheet.save(OUTPUT / 'cases.png')


def run(archive):
    rows = table(archive, 'metadata')
    probes = np.array([int(row['index']) - 1 for row in table(archive, 'splits/holdout_S10')])
    assert len(rows) == 13607 and np.array_equal(probes, np.arange(0, 3093, 10))
    assert all(row['filename'] == f'twg-{index}.jpg' and int(row['index']) == index for index, row in enumerate(rows, 1))
    assert all(rows[index]['piece'] == '10' for index in probes)
    vocab = Counter(row['label'] for row in rows)
    print('labels', len(vocab), 'characters', len(set(''.join(vocab))), 'frequent', vocab.most_common(5))
    print('cross-piece vocabulary overlap', len({row['label'] for row in rows[:3093]} & {row['label'] for row in rows[3093:]}))
    descriptors, hashes = [], []
    for row in rows:
        image = glyph(archive, row)
        hashes.append(hashlib.sha256(image.tobytes()).hexdigest())
        descriptors.append(features(image))
    fingerprints = np.array(hashes)
    results = {}
    for method, vectors in zip(('thumbnail', 'gradient'), zip(*descriptors)):
        matrix = np.stack(vectors)
        matrix /= np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)
        scores = matrix[probes] @ matrix.T
        for mode in ('past', 'cross'):
            records = evaluate(scores, rows, probes, fingerprints, mode)
            name = f'{method}_{mode}'
            results[name] = records
            print(name, summarize(records))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / 'results.json').write_text(json.dumps(results, ensure_ascii=False), encoding='utf-8')
    cases = [row for row in results['gradient_cross'] if row['covered'] and row['target'] != next(iter(row['candidates']))][:6]
    for row in cases:
        print(row['id'], row['target'], list(row['candidates'].items())[:3])
    montage(archive, rows, cases)


if __name__ == '__main__':
    with ZipFile(ORIGINAL) as archive:
        run(archive)