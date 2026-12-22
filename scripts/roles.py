# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""CPU nearest neighbours for the five fields of a single-stroke jianzipu glyph."""
import argparse
import hashlib
import inspect
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

if __package__:
    from . import mine
else:
    import mine


vi, cp, SLOTS = mine.vi, mine.cp, mine.SLOTS
DEFAULT_INDEX = vi.ROOT / 'output' / 'roles.npz'
# A little whole-glyph context distinguishes a missing upper part from a numeral.
LOCAL_WEIGHT = (0.75, 0.9, 0.65, 0.65, 0.8)


def windows(image):
    ink = cp.bounds(image)
    if not ink:
        raise ValueError('未检测到墨迹')
    x, y, right, bottom = ink
    w, h = right-x, bottom-y
    pressed = cp.LAYOUTS['pressed']['slots']
    regions = (pressed['finger'], pressed['hui'], [0, 22, 90, 62],
               [0, 35, 100, 100], [6, 48, 94, 94])
    return {slot: [x+w*l//100, y+h*t//100, x+(w*r+99)//100, y+(h*b+99)//100]
            for slot, (l, t, r, b) in zip(SLOTS, regions, strict=True)}


def describe(image):
    gray = image.convert('L')
    boxes = windows(gray)
    vectors = np.zeros((len(SLOTS)+1, 512), dtype=np.float32)
    for i, tile in enumerate([gray, *(gray.crop(box) for box in boxes.values())]):
        if cp.bounds(tile):
            gradient = vi.features(tile)[1]
            vectors[i] = gradient / max(np.linalg.norm(gradient), 1e-8)
    return vectors, boxes


def signature(archive):
    rules = ''.join(inspect.getsource(f) for f in
                    (windows, describe, cp.bounds, vi.ink, vi.features, vi.glyph, mine.parse))
    rules += mine.SINGLE.pattern
    return dict(version='guqin.roles/1', archive=vi.digest(archive), corrections=vi.digest(vi.CORRECTIONS),
                dictionary=vi.digest(cp.KNOWLEDGE),
                rules=hashlib.sha256(rules.encode()).hexdigest(), numpy=np.__version__, pillow=Image.__version__)


def build(path, archive):
    if path.exists():
        raise FileExistsError(f'不会覆盖角色索引：{path}')
    records = []
    with ZipFile(archive) as dataset:
        held = {r['index'] for r in vi.table(dataset, 'splits/holdout_S10')}
        rows = [r for r in vi.metadata(dataset) if r['index'] not in held and mine.parse(r['label'])]
        if len(held) != 310 or len(rows) != len({r['index'] for r in rows}) or not rows:
            raise ValueError('保留集或单拨编号无效')
        matrix = np.empty((len(rows), len(SLOTS)+1, 512), dtype=np.float32)
        for i, row in enumerate(rows):
            matrix[i], boxes = describe(vi.glyph(dataset, row))
            records.append(dict(id='twg-' + row['index'], piece=row['piece'], label=row['label'], boxes=boxes))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        np.savez(stream, signature=json.dumps(signature(archive)), records=json.dumps(records, ensure_ascii=False),
                 matrix=matrix)
    return len(records)


def load(path, archive):
    with np.load(path, allow_pickle=False) as cache:
        if json.loads(cache['signature'].item()) != signature(archive):
            raise ValueError('数据、标签语法或特征已变化，请另建角色索引')
        records = json.loads(cache['records'].item())
        matrix = cache['matrix']
    if matrix.shape != (len(records), len(SLOTS)+1, 512) or not np.isfinite(matrix).all():
        raise ValueError('角色索引损坏')
    records, matrix = vi.reviewed_pool(records, matrix)
    labels = np.array([mine.parse(r['label']) for r in records])
    return records, matrix, labels


def neighbours(queries, matrix, labels, pool):
    """Return the three best distinct values per role, not three duplicate crops."""
    shape = (len(queries), len(SLOTS), 3)
    scores = np.zeros(shape, dtype=np.float32)
    indices = np.full(shape, -1, dtype=np.int32)
    if not len(pool):
        return scores, indices
    whole = queries[:, 0] @ matrix[pool, 0].T
    for i, weight in enumerate(LOCAL_WEIGHT):
        local = queries[:, i+1] @ matrix[pool, i+1].T
        ranks = local * weight + whole * (1 - weight)
        ranks[local <= 0] = 0
        _, classes = np.unique(labels[pool, i], return_inverse=True)
        for rank in range(3):
            best = ranks.argmax(axis=1)
            values = ranks[np.arange(len(queries)), best]
            indices[:, i, rank] = np.where(values > 0, pool[best], -1)
            scores[:, i, rank] = values
            ranks[classes[None, :] == classes[best, None]] = 0
    return scores, indices


def combine(labels, scores, indices):
    options = [[(rank, str(labels[j, i]), float(scores[i, rank])) for rank, j in enumerate(row) if j >= 0]
               for i, row in enumerate(indices)]
    candidates = []
    for choice in product(*options):
        ranks, values, similarities = zip(*choice)
        text = mine.compose(values)
        if text:
            candidates.append(dict(text=text, ranks=list(ranks), score=round(sum(similarities)/len(values), 6)))
    return sorted(candidates, key=lambda c: -c['score'])[:3]


def query(index, image, origin, exclude):
    records, matrix, labels = index
    result = dict(fields={}, candidates=[], status='单拨假设，待复核')
    if 'Jianzipu-13k' in exclude:
        result['status'] = '已排除天闻阁同源样本'
        return result
    vectors, boxes = describe(image)
    result['boxes'] = {k: [a+b for a, b in zip(box, (*origin, *origin), strict=True)]
                       for k, box in boxes.items()}
    pool = np.array([i for i, r in enumerate(records) if r['id'] not in exclude
                     and r['id'] + '.jpg' not in exclude], dtype=int)
    scores, indices = neighbours(vectors[None, ...], matrix, labels, pool)
    for i, slot in enumerate(SLOTS):
        result['fields'][slot] = [
            dict(id=records[j]['id'], piece=records[j]['piece'], label=records[j]['label'],
                 value=str(labels[j, i]), refBox=records[j]['boxes'][slot],
                 score=round(float(scores[0, i, rank]), 6))
            for rank, j in enumerate(indices[0, i]) if j >= 0]
    result['candidates'] = combine(labels, scores[0], indices[0])
    if not result['candidates']:
        result['status'] = '缺少局部证据或组合不合法'
    return result


def evaluate(index):
    records, matrix, labels = index
    pieces = np.array([r['piece'] for r in records])
    texts = np.array([r['label'] for r in records])
    report = {}
    for piece in sorted(set(pieces)):
        train, test = np.flatnonzero(pieces != piece), np.flatnonzero(pieces == piece)
        if not len(train):
            raise ValueError('至少需要两首不同曲目')
        seen = set(texts[train])
        counts = Counter(total=len(test))
        slots = {slot: Counter() for slot in SLOTS}
        for start in range(0, len(test), 128):
            ids = test[start:start+128]
            scores, indices = neighbours(matrix[ids], matrix, labels, train)
            for j, slot in enumerate(SLOTS):
                refs = indices[:, j]
                valid = labels[ids, j] != ''
                hits = (refs >= 0) & (labels[refs, j] == labels[ids, j, None])
                slots[slot].update(dict(top1=int(hits[:, 0].sum()), top3=int(hits.any(axis=1).sum()),
                                        present=int(valid.sum()), presentTop1=int(hits[valid, 0].sum()),
                                        presentTop3=int(hits[valid].any(axis=1).sum())))
            for i, score, refs in zip(ids, scores, indices, strict=True):
                options = [c['text'] for c in combine(labels, score, refs)]
                gold = texts[i]
                counts['top1'] += int(gold in options[:1])
                counts['top3'] += int(gold in options)
                if gold not in seen:
                    counts['unseen'] += 1
                    counts['unseenTop1'] += int(gold in options[:1])
                    counts['unseenTop3'] += int(gold in options)
        report[piece] = dict(counts, slots=slots)
    return report


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description='单拨谱字角色索引')
    parser.add_argument('--archive', type=Path, default=vi.ARCHIVE)
    parser.add_argument('--index', type=Path, default=DEFAULT_INDEX)
    modes = parser.add_subparsers(dest='mode', required=True)
    modes.add_parser('build')
    modes.add_parser('evaluate').add_argument('output', type=Path)
    args = parser.parse_args()
    if args.mode == 'build':
        print('单拨参考数：', build(args.index, args.archive))
    else:
        if args.output.exists():
            raise FileExistsError(f'不会覆盖已有评测：{args.output}')
        report = evaluate(load(args.index, args.archive))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf8') as stream:
            json.dump(dict(index=vi.digest(args.index), quarantined=sorted(vi.QUARANTINE),
                           weights=dict(zip(SLOTS, LOCAL_WEIGHT)), pieces=report),
                      stream, ensure_ascii=False, indent=2)
        print('按曲留出：', {k: (v['top1'], v['top3'], v['total']) for k, v in report.items()})
