# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Three independent image presentations, a locked review queue and delayed scoring."""
import argparse
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.scripts.sqmp_enclosure import ROOT, RUNS, describe, digest, normalize, read, save, truth


def prepare(out, seed, previous=None):
    rows = read(RUNS / 'check-last/frozen.json')
    counts = Counter((r['p'], r['c']) for r in rows)
    rng = random.Random(seed)
    excluded = {tuple(k) for k in read(previous / 'layout.json')['columns']} if previous else set()
    columns = rng.sample(sorted(k for k, n in counts.items() if n >= 9 and k not in excluded), 4)
    targets = [r for k in columns for r in rows if (r['p'], r['c']) == k]
    refs = read(RUNS / 'luansheng/frozen.json')
    labels = truth(refs, 'luansheng', None)
    if set(columns) & {(r['p'], r['c']) for r in refs}:
        raise ValueError('Reference overlap')
    images = {p: Image.open(ROOT / f'output/sqmp/p{p:03}.jpg').convert('L')
              for p in {r['p'] for r in targets + refs}}
    out.mkdir(parents=True)
    orders = {'A': [r['id'] for r in targets]}
    canvas = Image.new('L', (4*230, 2250), 255)
    draw = ImageDraw.Draw(canvas)
    for j, (p, c) in enumerate(columns):
        col = [r for r in targets if (r['p'], r['c']) == (p, c)]
        left, right = min(r['box'][0] for r in col), max(r['box'][2] for r in col)
        canvas.paste(images[p].crop((left, 0, right, 2250)), (230*j+48, 0))
        for r in col:
            draw.text((230*j, r['y']-10), str(orders['A'].index(r['id'])+1), font_size=21, fill=0)
    canvas.save(out / 'A.png')
    matrix = np.stack([describe(r, images)[0] for r in refs])
    examples = {}
    for name in ('B', 'C'):
        rng.shuffle(targets)
        orders[name] = [r['id'] for r in targets]
        width, batch = (1, 24) if name == 'B' else (4, 12)
        for start in range(0, len(targets), batch):
            canvas = Image.new('L', (8*155, (batch*width//8)*196), 255)
            draw = ImageDraw.Draw(canvas)
            for i, r in enumerate(targets[start:start+batch]):
                group = [r]
                if name == 'C':
                    scores = matrix @ describe(r, images)[0]
                    seen = set()
                    for k in np.argsort(-scores, kind='stable'):
                        label = labels[refs[k]['id']]
                        if label not in seen:
                            group.append(refs[k])
                            seen.add(label)
                        if len(group) == width:
                            break
                    examples[str(start+i+1)] = [dict(id=t['id'], label=labels[t['id']]) for t in group[1:]]
                for offset, t in enumerate(group):
                    x, y = (i*width+offset)%8*155, i*width//8*196
                    draw.text((x, y), str(start+i+1) if not offset else 'abc'[offset-1], font_size=18, fill=0)
                    canvas.paste(ImageOps.contain(images[t['p']].crop(t['box']), (152, 172)), (x, y+21))
            canvas.save(out / f'{name}{start//batch}.png')
    save(out / 'examples.json', examples)
    save(out / 'layout.json', dict(seed=seed, columns=columns, orders=orders,
                                   images={p.name: digest(p) for p in out.iterdir()}))


def answers(order, lines, numbers=None):
    parsed = {}
    for line in lines:
        number, text = line.split()
        if number in parsed or not normalize(text):
            raise ValueError(f'Invalid answer: {line}')
        parsed[number] = text
    if numbers is None:
        numbers = range(1, len(order)+1)
    if set(parsed) != {str(i) for i in numbers} or len(set(order)) != len(order):
        raise ValueError('Missing or extra targets')
    return {order[i-1]: parsed[str(i)] for i in numbers}


def needs_review(raw):
    return len(set(map(normalize, raw))) > 1 or any(mark in ''.join(raw) for mark in ('?', '？', '待辨'))


def material(out):
    layout = read(out / 'layout.json')
    for name, sha in layout['images'].items():
        if digest(out / name) != sha:
            raise ValueError(f'Changed material: {name}')
    orders = layout['orders']
    if any(set(orders[name]) != set(orders['A']) or len(set(orders[name])) != len(orders[name])
           for name in 'ABC'):
        raise ValueError('Inconsistent presentation orders')
    return orders


def queue(out):
    orders = material(out)
    readings = {name: answers(orders[name], (out / f'{name}.txt').read_text('utf-8-sig').splitlines())
                for name in 'AB'}
    numbers = None
    if (out / 'shortlist.json').exists():
        saved = read(out / 'shortlist.json')
        numbers = [i for i, uid in enumerate(orders['C'], 1)
                   if needs_review([readings['A'][uid], readings['B'][uid]])]
        if saved['numbers'] != numbers or any(saved['hashes'][s] != digest(out / f'{s}.txt') for s in 'AB'):
            raise ValueError('Changed shortlist or readings')
    guides = answers(orders['C'], (out / 'C.txt').read_text('utf-8-sig').splitlines(), numbers)
    result = {}
    for i, uid in enumerate(orders['A'], 1):
        raw = [readings[name][uid] for name in 'AB']
        if uid in guides:
            raw.append(guides[uid])
        a, b = map(normalize, raw[:2])
        conflict = len(set(map(normalize, raw))) > 1
        result[str(i)] = dict(id=uid, raw=raw, conflict=conflict, review=needs_review(raw),
                              vote=b if uid in guides and b == normalize(guides[uid]) else a,
                              guide=orders['C'].index(uid)+1)
    return result


def lock(out):
    if (out / 'review.txt').exists():
        raise ValueError('Lock the three readings before reviewing')
    rows = queue(out)
    save(out / 'locked.json', rows)
    save(out / 'hashes.json', {p.name: digest(p) for p in out.iterdir()})
    for number, r in rows.items():
        print(number, '*' if r['review'] else '-', *r['raw'], r['guide'])


def shortlist(out):
    if (out / 'locked.json').exists() or (out / 'C.txt').exists():
        raise ValueError('Select targets before receiving C')
    orders = material(out)
    selected = []
    a, b = [answers(orders[name], (out / f'{name}.txt').read_text('utf-8-sig').splitlines())
            for name in 'AB']
    for n, uid in enumerate(orders['C'], 1):
        if needs_review([a[uid], b[uid]]):
            selected.append(n)
    save(out / 'shortlist.json', dict(numbers=selected, hashes={name: digest(out / f'{name}.txt') for name in 'AB'}))
    print(len(selected))


def resolve(rows, lines):
    reviews = {}
    for line in lines:
        number, text, reason = line.split()
        if number in reviews or not normalize(text):
            raise ValueError(f'Invalid review: {line}')
        reviews[number] = dict(text=text, reason=reason)
    if reviews.keys() != {n for n, r in rows.items() if r['review']}:
        raise ValueError('Review must match flagged targets exactly')
    return {n: reviews.get(n, dict(text=r['raw'][0])) for n, r in rows.items()}


def evaluate(rows, final, key):
    counts = Counter()
    misses = {}
    for n, r in rows.items():
        gold = key[r['id']]
        a, b = map(normalize, r['raw'][:2])
        c = normalize(r['raw'][2]) if len(r['raw']) == 3 else None
        counts['guideRead'] += c is not None
        text = final[n]['text']
        current = normalize(text)
        counts['total'] += 1
        for method, candidate in zip(('A', 'B', 'C', 'vote', 'final'), (a, b, c, r['vote'], current)):
            counts[method] += candidate == gold
        counts['available'] += gold in (a, b, c)
        selected = needs_review(r['raw'][:2])
        counts['shortlist'] += selected
        counts['shortCaught'] += selected and a != gold
        counts['thirdOnly'] += selected and c == gold and gold not in (a, b)
        counts['shortReplay'] += (current if selected else a) == gold
        counts['fixed'] += a != gold == current
        counts['broken'] += a == gold != current
        counts['review'] += r['review']
        counts['caught'] += r['review'] and a != gold
        counts['conflict'] += r['conflict']
        counts['conflictCaught'] += r['conflict'] and a != gold
        for name, value in [('initial', r['raw'][0]), ('final', text)]:
            if not any(mark in value for mark in ('?', '？', '待辨')):
                counts[name+'Clear'] += 1
                counts[name+'ClearWrong'] += normalize(value) != gold
        if current != gold:
            misses[n] = dict(id=r['id'], text=text, gold=gold, review=r['review'])
    return dict(counts=counts, misses=misses)


def score(out, source):
    for name, sha in read(out / 'hashes.json').items():
        if digest(out / name) != sha:
            raise ValueError(f'Changed input: {name}')
    rows = read(out / 'locked.json')
    final = resolve(rows, (out / 'review.txt').read_text('utf-8-sig').splitlines())
    save(out / 'final.json', final)
    key = truth(read(RUNS / 'check-last/frozen.json'), 'check-last', source)
    report = evaluate(rows, final, key)
    save(out / 'report.json', report)
    print(report)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('out', type=Path)
    parser.add_argument('stage', choices=('prepare', 'lock', 'score', 'shortlist'))
    parser.add_argument('--source', type=Path, default=RUNS / 'mm-structure01/source.html')
    parser.add_argument('--seed', type=int, default=202612241824)
    parser.add_argument('--exclude', type=Path)
    args = parser.parse_args()
    if args.stage == 'prepare':
        prepare(args.out, args.seed, args.exclude)
    elif args.stage == 'lock':
        lock(args.out)
    elif args.stage == 'shortlist':
        shortlist(args.out)
    else:
        score(args.out, args.source)


if __name__ == '__main__':
    main()
