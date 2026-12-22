# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Build a self-contained, two-tier review of suspect Tianwenge image/label pairs."""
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

if __package__:
    from . import visual_index as vi
else:
    import visual_index as vi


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
    prior = json.loads((vi.ROOT / 'jianzipu-review.json').read_bytes())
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
        images, items = {}, []
        for key in sorted(candidates, key=lambda i: (i not in high, i)):
            item = candidates[key]
            adjacent = [i for i in (key-1, key+1) if 1 <= i <= len(rows)
                        and rows[i-1]['piece'] == rows[key-1]['piece']]
            items.append(dict(id=key, tier='优先' if key in high else '可选',
                              holdout=key in held, adjacent=adjacent, **item))
            for i in (key, *adjacent, item['same'], item['reference'], item['closest']):
                if not i or i in images:
                    continue
                row = rows[i-1]
                image = vi.glyph(dataset, row)
                if i not in candidates:
                    image.thumbnail((120, 120))
                stream = io.BytesIO()
                quality = 94 if i in high else 86 if i in candidates else 72
                image.save(stream, 'WEBP', quality=quality)
                images[i] = dict(label=row['label'], piece=row['piece'], page=row['page'],
                                 image=base64.b64encode(stream.getvalue()).decode('ascii'))
    meta = dict(source=prior['source'], archive=vi.digest(archive), total=len(rows),
                reviewed=len(reviewed), items=items)
    fingerprint = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    payload = json.dumps(dict(**meta, images=images, fingerprint=fingerprint),
                         ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    template = (vi.ROOT / 'review' / 'twg.html').read_text('utf8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf8') as stream:
        stream.write(template.replace('/* dataset */', payload))
    print(f'扫描 {len(rows)}，已校 {len(reviewed)}，优先 {len(high)}，可选 {len(items)-len(high)}，'
          f'其中隔离段 {len(suspect & candidates.keys())}；{output.stat().st_size/1e6:.1f} MB')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description='生成天闻阁低置信标注离线复核页')
    parser.add_argument('output', type=Path)
    parser.add_argument('--archive', type=Path, default=vi.ARCHIVE)
    parser.add_argument('--index', type=Path, default=vi.ROOT / 'output' / 'visual.npz')
    parser.add_argument('--library', type=Path, default=vi.ROOT / 'output' / 'library')
    args = parser.parse_args()
    build(args.output, args.archive, args.index, args.library)
