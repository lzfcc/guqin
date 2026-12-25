# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Anonymous paired visual replay, separate from book publication."""
import argparse
import csv
import json
import random
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.scripts.sqmp_parts import ROOT, clean, digest, normalize, save, vectors
from experiments.scripts.sqmp_three import answers

BOOK = ROOT / 'data/baselines/sqmp-v35.json'
CORRECTIONS = {
    'p020-94': '大七勾五', 'p041-5': '大七抹挑三', 'p041-7': '大七抹三',
    'p069-3': '就挑四', 'p069-31': '就挑六', 'p069-74': '就挑四',
    'p069-121': '大八上挑七', 'p069-152': '大八上挑七',
    'p060-96': '大四绰剔三', 'p060-141': '罨剔三',
}
PAIRS = [
    ('p030-38', 'p009-25'), ('p030-66', 'p009-101'), ('p042-70', 'p042-53'),
    ('p040-7', 'p040-72'), ('p042-136', 'p066-30'), ('p021-34', 'p066-119'),
    ('p053-44', 'p067-103'), ('p053-126', 'p053-137'), ('p059-69', 'p009-141'),
    ('p034-212', 'p059-213'), ('p053-127', 'p040-55'), ('p045-24', 'p063-195'),
    ('p053-29', 'p010-202'), ('p027-30', 'p026-22'),
]


def read(path):
    return json.loads(path.read_bytes())


def similarities(crop, matrix):
    # Neither the query reading nor a query-dependent shortlist is an input.
    whole, head = (matrix * vectors(clean(crop))).sum(axis=2).T
    return .65 * whole + .35 * head


def nearest(crop, matrix, count=3):
    return np.argsort(-similarities(crop, matrix), kind='stable')[:count].tolist()


def find(book, image_root, uid, pages, count):
    """Rank every glyph of the same kind, including ones with unrelated readings."""
    page = int(uid[1:4])
    query = next((r for r in book['pages'][str(page)]['regions'] if r['id'] == uid), None)
    if query is None or query['kind'] not in ('谱字', '小字'):
        raise ValueError(f'无效查询框：{uid}')
    with Image.open(image_root / f'p{page:03}.jpg') as image:
        crop = image.crop(query['box'])
    best = []
    for n in sorted(set(pages)):
        with Image.open(image_root / f'p{n:03}.jpg') as image:
            rows = [r for r in book['pages'][str(n)]['regions']
                    if r['kind'] == query['kind'] and r['id'] != uid]
            if not rows:
                continue
            crops = [image.crop(r['box']) for r in rows]
            matrix = np.stack([vectors(clean(c)) for c in crops])
            scores = similarities(crop, matrix)
            best.extend((float(s), r['id'], c) for s, r, c in zip(scores, rows, crops))
            best = sorted(best, key=lambda item: (-item[0], item[1]))[:count]
    if not best:
        raise ValueError('未找到可对照的同类框')
    return crop, best


def search(out, baseline, query, pages):
    crop, best = find(read(baseline), ROOT/'output/sqmp', query, pages, 15)
    out.mkdir(parents=True)
    images = {query: crop, **{k: c for _, k, c in best}}
    sheet(out/'matches.png', [(i, [k]) for i, k in enumerate(images)], images)
    save(out/'matches.json', dict(query=query, baseline=digest(baseline), pages=pages,
                                   matches=[dict(id=k, score=s) for s,k,_ in best]))


def sheet(path, groups, crops):
    width = len(groups[0][1])
    columns = 8 // width
    canvas = Image.new('RGB', (8*161, ((len(groups)+columns-1)//columns)*195), 'white')
    draw = ImageDraw.Draw(canvas)
    for i, (number, ids) in enumerate(groups):
        for j, uid in enumerate(ids):
            x, y = ((i % columns)*width+j)*161, i//columns*195
            draw.text((x, y), str(number) if not j else 'ABC'[j-1], fill='black', font_size=17)
            canvas.paste(ImageOps.contain(crops[uid], (158, 172)), (x, y+21))
    canvas.save(path)


def prepare(out, seed):
    pages = read(BOOK)['pages']
    rows = {r['id']: r for p in pages.values() for r in p['regions']}
    hold = {k: r['candidate'] for k, r in rows.items()
            if r['kind'] == '谱字' and 11 <= int(k[1:4]) <= 19 and r.get('confirmedReading')
            and not re.fullmatch('[一二三四五六七]+', r['candidate'])}
    order = list(hold) + list(CORRECTIONS)
    random.Random(seed).shuffle(order)
    excluded = {k[:4] for k in order}
    refs = [k for k, r in rows.items() if k[:4] not in excluded and r['kind'] == '谱字'
            and r.get('confirmedReading')]
    bank = list(dict.fromkeys(refs + [k for pair in PAIRS for k in pair]))
    if excluded & {k[:4] for k in bank} or len(order) != len(set(order)):
        raise ValueError('测评页与图例重叠或目标重复')
    crops = {}
    for stem in sorted({k[:4] for k in order+bank}):
        with Image.open(ROOT / 'output/sqmp' / f'{stem}.jpg') as image:
            for k in order+bank:
                if k[:4] == stem:
                    crops[k] = image.crop(rows[k]['box'])
    if {crops[k].tobytes() for k in bank} & {crops[k].tobytes() for k in order}:
        raise ValueError('图例与试题像素重复')
    out.mkdir(parents=True)
    matrix = np.stack([vectors(clean(crops[k])) for k in bank])
    neighbors = [[bank[j] for j in nearest(crops[k], matrix)] for k in order]
    for i in range(0, len(order), 64):
        sheet(out/f'blind{i//64}.png', [(j+1, [k]) for j,k in enumerate(order[i:i+64], i)], crops)
    for i in range(0, len(order), 16):
        sheet(out/f'guide{i//16}.png', [(j+1, [k]+neighbors[j]) for j,k in enumerate(order[i:i+16], i)], crops)
    sheet(out/'atlas.png', list(enumerate(PAIRS, 1)), crops)
    for name, groups in [('atlas', PAIRS), ('guide', neighbors)]:
        lines = [f"{i} " + ' '.join(rows[k]['candidate'] for k in group)
                 for i, group in enumerate(groups, 1)]
        (out/f'{name}.txt').write_text('\n'.join(lines), encoding='utf8')
    save(out/'key.json', dict(seed=seed, order=order, hold=hold, corrected=CORRECTIONS,
                              atlas=PAIRS, neighbors=neighbors, baseline=digest(BOOK),
                              material={f.name: digest(f) for f in out.iterdir()}))
    print(len(order), len(hold), len(CORRECTIONS), len(bank), digest(out/'key.json'))


def evaluate(key, before, after):
    results = {}
    for group in ('corrected', 'hold'):
        gold = key[group]
        def hits(raw):
            return {k for k, t in gold.items() if normalize(raw[k]) == normalize(t)}
        a, b = hits(before), hits(after)
        results[group] = dict(total=len(gold), before=len(a), after=len(b),
                              lost=sorted(a-b), gained=sorted(b-a))
    results['passed'] = not results['corrected']['lost'] and results['hold']['after'] > results['hold']['before']
    return results


def run(out, action):
    key = read(out/'key.json')
    if digest(BOOK) != key['baseline'] or any(digest(out/name) != sha for name,sha in key['material'].items()):
        raise ValueError('基线或试卷已改变')
    def parse(name):
        return answers(key['order'], (out/name).read_text('utf-8-sig').splitlines())
    before = parse('before.txt')
    stamp = [digest(out/'key.json'), digest(out/'before.txt')]
    if action == 'lock':
        if (out/'after.txt').exists():
            raise ValueError('须在二读前锁定初读')
        save(out/'lock.json', stamp)
        return
    if stamp != read(out/'lock.json'):
        raise ValueError('锁稿后答案或映射变更')
    after = parse('after.txt')
    reasons = {}
    for line in (out/'why.txt').read_text('utf-8-sig').splitlines():
        number, reason = line.split(maxsplit=1)
        if number in reasons or not reason.strip():
            raise ValueError(f'重复编号或空理由：{number}')
        reasons[number] = reason
    changes = {str(i) for i, k in enumerate(key['order'], 1) if before[k] != after[k]}
    if reasons.keys() != changes:
        raise ValueError(f'改判记录与两卷不符：{sorted(changes ^ reasons.keys())}')
    result = evaluate(key, before, after)
    report = out/'score.json'
    if report.exists() and result != read(report):
        raise ValueError('本轮已有不同的评分，请勿覆盖原始结果')
    if not report.exists():
        save(report, result)
    with (out/'comparison.tsv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream, delimiter='\t')
        writer.writerow(['匿名号', '原ID', '分组', '初读', '对照后', '参考', '初读相符', '对照后相符', '近邻', '改判理由'])
        for i, uid in enumerate(key['order']):
            group = 'corrected' if uid in key['corrected'] else 'hold'
            gold = key[group][uid]
            writer.writerow([i+1, uid, group, before[uid], after[uid], gold,
                             normalize(before[uid]) == normalize(gold),
                             normalize(after[uid]) == normalize(gold), ' '.join(key['neighbors'][i]),
                             reasons.get(str(i+1), '')])
    print(result)
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'lock', 'score', 'search'])
    parser.add_argument('out', type=Path)
    parser.add_argument('--seed', type=int, default=251225)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--query')
    parser.add_argument('--pages', type=int, nargs='+')
    args = parser.parse_args()
    if args.action == 'search':
        if not args.baseline or not args.query or not args.pages:
            parser.error('search 需要 --baseline、--query 和 --pages')
        search(args.out, args.baseline, args.query, args.pages)
    elif args.action == 'prepare':
        prepare(args.out, args.seed)
    else:
        run(args.out, args.action)
