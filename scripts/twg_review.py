# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Build the compact review of visually checked Tianwenge alignment windows."""
import argparse
import base64
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin import visual_index as vi
from src.guqin.dataset import corrections


# Reviewed windows, not an instruction to shift every label by a fixed offset.
WINDOWS = ((1044, 1057), (2352, 2368), (4739, 4759), (5274, 5291), (11849, 11868))
# Freeze the prefilled answers of this published batch, not its subsequent reviews.
READINGS = {key: corrected for key, (_, corrected) in corrections().items() if key in (1049, 1050, 1051)}
# Visually shortlisted after grouping repeated original/nearest-label disagreements.
SINGLES = (1654, 2764, 2789, 3037, 3465, 4137, 4931, 542, 10562, 10727, 11430, 12309)


def segments(rows, held):
    result = []
    for start, end in WINDOWS:
        piece = rows[start-1]['piece']
        if any(rows[i-1]['piece'] != piece for i in range(start-1, end+2)):
            raise ValueError(f'复核范围跨曲：{start}–{end}')
        result.append(dict(id=f'{start}-{end}', piece=piece, start=start, end=end,
                           glyphs=[dict(id=i, label=rows[i-1]['label'], holdout=i in held,
                                        reading=READINGS.get(i), context=i < start or i > end)
                                   for i in range(start-1, end+2)]))
    return result


def shifted(rows, predictions):
    """Flag runs of four consecutive matches to adjacent labels in one direction."""
    by_id = {int(r['index']): r for r in rows}
    hits = set()
    for step in (-1, 1):
        run = []
        for i, row in by_id.items():
            other = by_id.get(i + step)
            if not (other and other['piece'] == row['piece'] and row['label'] != other['label']
                    and predictions.get(i) == other['label']):
                run.clear()
                continue
            if run and run[-1] != i-1:
                run.clear()
            run.append(i)
            if len(run) >= 4:
                hits.update(run[-4:])
    return hits


def screen(rows, vectors, held, reviewed, suspect):
    ids = np.array([int(r['index']) for r in rows])
    pieces = np.array([r['piece'] for r in rows])
    labels = np.array([r['label'] for r in rows])
    eligible = ~np.isin(ids, list(held | suspect))
    candidates, predictions = {}, {}
    for piece in sorted(set(pieces)):
        pool = np.flatnonzero(eligible & (pieces != piece))
        targets = np.flatnonzero(pieces == piece)
        gallery = vectors[pool].T
        for start in range(0, len(targets), 128):
            batch = targets[start:start+128]
            for i, scores in zip(batch, vectors[batch] @ gallery, strict=True):
                key = int(ids[i])
                if key in reviewed:
                    continue
                best = np.argsort(-scores, kind='stable')[:5]
                if not len(best):
                    raise ValueError(f'S{piece} 无异曲参考')
                neighbours = labels[pool[best]].tolist()
                predictions[key] = neighbours[0]
                if labels[i] in neighbours and key not in suspect:
                    continue
                majority, votes = Counter(neighbours).most_common(1)[0]
                index = best[neighbours.index(majority)]
                same = np.flatnonzero(labels[pool] == labels[i])
                sibling = same[scores[same].argmax()] if len(same) else None
                candidates[key] = dict(
                    suspect=key in suspect, votes=votes, reference=int(ids[pool[index]]),
                    closest=int(ids[pool[best[0]]]),
                    similarity=round(float(scores[index]), 5),
                    same=int(ids[pool[sibling]]) if sibling is not None else None,
                    support=round(float(scores[sibling]), 5) if sibling is not None else None)
    runs = shifted(rows, predictions)
    for key, item in candidates.items():
        item['shift'] = key in runs
    return candidates


def priority(candidates, limit=150):
    def rank(i):
        item = candidates[i]
        # Absence of an original-label example is not evidence against a rare reading.
        gap = item['similarity'] - item['support'] if item['support'] is not None else 0
        return (item['suspect'], item['shift'], item['votes'], gap, item['similarity'], -i)
    return set(sorted(candidates, key=rank, reverse=True)[:limit])


def build(output, archive, cache, library):
    if output.exists():
        raise FileExistsError(f'不会覆盖复核页：{output}')
    prior = json.loads((vi.ROOT / 'data' / 'reviews' / 'jianzipu-review.json').read_bytes())
    reviewed = {r['id'] for r in prior['records'] if r['status'] != '未校'}
    suspect = {int(key.removeprefix('twg-')) for key in vi.QUARANTINE}
    records, matrix = vi.load(cache, archive, library)
    lookup = {r['id']: i for i, r in enumerate(records)}
    with ZipFile(archive) as dataset:
        rows = vi.table(dataset, 'metadata')
        held = {int(r['index']) for r in vi.table(dataset, 'splits/holdout_S10')}
        if len(rows) != 13607 or len(held) != 310:
            raise ValueError('需要 Jianzipu-13k v1.0 数据')
        vectors = np.empty((len(rows), 512), dtype=np.float32)
        for i, row in enumerate(rows, 1):
            if int(row['index']) != i or row['filename'] != f'twg-{i}.jpg':
                raise ValueError(f'谱序或文件名不符：{i}')
            if i in held or i in suspect:
                vectors[i-1] = vi.vectors(vi.glyph(dataset, row))[0]
            else:
                vectors[i-1] = matrix[lookup[f'twg-{i}'], 0]
        candidates = screen(rows, vectors, held, reviewed, suspect)
        high = priority(candidates)
        # Reproduce the original batch identity for existing browser drafts and JSON.
        images, items = {}, []
        for key in sorted(candidates, key=lambda i: (i not in high, i)):
            item = candidates[key]
            adjacent = [i for i in (key-1, key+1) if 1 <= i <= len(rows)
                        and rows[i-1]['piece'] == rows[key-1]['piece']]
            items.append(dict(id=key, tier='优先' if key in high else '可选',
                              holdout=key in held, adjacent=adjacent, **item))
        groups = segments(rows, held)
        singles = sorted(SINGLES)
        needed = {g['id'] for group in groups for g in group['glyphs']}
        if needed.intersection(singles) or not set(singles) <= candidates.keys():
            raise ValueError('单字复核与错位段重叠或不在原候选中')
        for i in singles:
            needed.update((i-1, i, i+1))
        for i in sorted(needed):
            row = rows[i-1]
            stream = io.BytesIO()
            vi.glyph(dataset, row).save(stream, 'WEBP', quality=94)
            images[i] = dict(label=row['label'], piece=row['piece'], holdout=i in held,
                             image=base64.b64encode(stream.getvalue()).decode('ascii'))
    meta = dict(source=prior['source'], archive=vi.digest(archive), total=len(rows),
                reviewed=len(reviewed), items=items)
    legacy = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    fingerprint = hashlib.sha256(json.dumps([meta['archive'], groups, singles], sort_keys=True).encode()).hexdigest()
    old = {i['id']: rows[i['id']-1]['label'] for i in items}
    payload = json.dumps(dict(source=meta['source'], archive=meta['archive'], legacy=legacy,
                              old=old, groups=groups, singles=singles, images=images, fingerprint=fingerprint),
                         ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    template = (vi.ROOT / 'web' / 'twg.html').read_text('utf8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf8') as stream:
        stream.write(template.replace('/* dataset */', payload))
    print(f'扫描 {len(rows)}，复核 {len(groups)} 段及 {len(singles)} 字，含边界 {len(images)} 图；'
          f'{output.stat().st_size/1e6:.1f} MB，旧批次 {legacy}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description='生成天闻阁低置信标注离线复核页')
    parser.add_argument('output', type=Path)
    parser.add_argument('--archive', type=Path, default=vi.ORIGINAL, help='复核页使用原始 JPEG，避免丢失灰度')
    parser.add_argument('--index', type=Path, default=vi.ROOT / 'output' / 'visual.npz')
    parser.add_argument('--library', type=Path, default=vi.ROOT / 'output' / 'library')
    args = parser.parse_args()
    build(args.output, args.archive, args.index, args.library)
