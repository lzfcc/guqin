"""Replay fixed, page-isolated retrieval with the same ranker as book_guide."""
import argparse
import csv
import json
import random
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.guqin import editions, guide, visual_index as vi
from src.guqin.dataset import glyph


def main(out):
    library = vi.ROOT / 'output' / 'library'
    index, _ = guide.prepare(library, vi.ARCHIVE)
    records, matrix = vi.load(index, vi.ARCHIVE, library)
    features, hashes, labels = {}, {}, {}
    pieces = {}
    with ZipFile(vi.ARCHIVE) as archive:
        metadata = {f"twg-{r['index']}": r for r in vi.metadata(archive)}
        for r, vector in zip(records, matrix, strict=True):
            if r['source'] != 'Jianzipu-13k':
                continue
            key = r['id']
            row = metadata[key]
            features[key] = vector
            hashes[key] = editions.pixels(glyph(archive, row))
            labels[key] = row['label']
            pieces[key] = int(row['piece']), int(row['page'])

    def manual(name, baseline):
        book = json.loads((vi.ROOT/'data'/'baselines'/f'{baseline}.json').read_bytes())
        pool = editions.confirmed(book, baseline)
        ids = []
        for key, kind, label, crop in editions.examples(name, book, pool):
            if kind != '谱字':
                continue
            uid = f'{name}:{key}'
            ids.append(uid)
            features[uid] = vi.vectors(crop)
            hashes[uid] = editions.pixels(crop)
            labels[uid] = label
        return ids

    sqmp = manual('sqmp', 'sqmp-v70')
    wzz = manual('wzz', 'wzz-v2')
    twg = list(pieces)
    if (len(sqmp), len(wzz), len(twg)) != (364, 4, 13279):
        raise ValueError('校例或参考库版本变化，不能与原实验混比')
    seed = 20261230
    def page(uid):
        return int(uid.split(':p')[1][:3])

    sq_order = random.Random(seed).sample([9, 10, 11, 28, 30], 5)
    tw_order = random.Random(seed).sample(sorted({p for song, p in pieces.values() if song == 12}), 5)
    cases = {}
    for name, queries, external, order, pool in (
        ('sqmp', [k for k in sqmp if 13 <= page(k) <= 25], twg, sq_order,
         {k: page(k) for k in sqmp}),
        ('twg', [k for k in twg if pieces[k][0] == 13], sqmp, tw_order,
         {k: p for k, (song, p) in pieces.items() if song == 12}),
    ):
        cases[name+'-external'] = queries, external
        for size in (1, 3, 5):
            support = [k for k, p in pool.items() if p in order[:size]]
            cases[f'{name}-local-{size}'] = queries, support
            cases[f'{name}-mixed-{size}'] = queries, external + support
    cases['wzz-twg'] = wzz, twg
    cases['wzz-sqmp'] = wzz, sqmp
    # Deployment simulation: same-piece repeats are allowed, but never future or current pages.
    numbers = sorted(set(map(page, sqmp)))
    cases['rolling-external'] = [k for k in sqmp if page(k) > numbers[0]], twg
    for n in numbers[1:]:
        earlier = [k for k in sqmp if page(k) < n]
        cases[f'prior-{n}'] = [k for k in sqmp if page(k) == n], earlier
    out.mkdir(parents=True, exist_ok=False)
    manifest = dict(seed=seed, sqmpOrder=sq_order, twgOrder=tw_order,
                    cases=cases, labels=labels, hashes={k: v.hex() for k, v in hashes.items()})
    (out/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), 'utf8')
    results = {}
    prior = dict(queries=0, covered=0, top1=0, top3=0)
    rolling = [set(), set()]
    with (out/'neighbors.tsv').open('x', encoding='utf8', newline='') as stream:
        writer = csv.writer(stream, delimiter='\t')
        writer.writerow(['run', 'query', 'truth', 'covered', 'top1', 'top3', 'first', 'second', 'third'])
        for name, (queries, bank) in cases.items():
            if set(queries) & set(bank) or set(map(hashes.get, queries)) & set(map(hashes.get, bank)):
                raise ValueError(f'{name} 存在重叠试题或重复像素')
            matches = editions.rank(np.stack([features[k] for k in queries]),
                                    np.stack([features[k] for k in bank]),
                                    [hashes[k] for k in queries], [hashes[k] for k in bank])
            hits = [set(), set()]
            possible = set(map(labels.get, bank))
            covered = 0
            for k, indices in zip(queries, matches, strict=True):
                refs = [bank[i] for i in indices]
                seen = labels[k] in possible
                covered += seen
                for bucket, n in zip(hits, (1, 3)):
                    if labels[k] in [labels[r] for r in refs[:n]]:
                        bucket.add(k)
                writer.writerow([name, k, labels[k], int(seen), *(int(k in h) for h in hits), *refs])
            results[name] = dict(queries=len(queries), references=len(bank), covered=covered,
                                 top1=len(hits[0]), top3=len(hits[1]))
            if name == 'rolling-external':
                external_hits = hits
            if name.startswith('prior-'):
                for metric in prior:
                    prior[metric] += results[name][metric]
                for total, group in zip(rolling, hits):
                    total.update(group)
            else:
                print(name, results[name])
    results['prior-total'] = prior
    for metric, local, external in zip(('top1', 'top3'), rolling, external_hits):
        results[f'paired-{metric}'] = dict(localOnly=sorted(local - external),
                                           externalOnly=sorted(external - local),
                                           both=sorted(local & external))
        print(metric, 'local only / external only / both', len(local-external),
              len(external-local), len(local & external))
    print('prior-total', prior)
    (out/'summary.json').write_text(json.dumps(results, indent=2), 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    main(parser.parse_args().output)
