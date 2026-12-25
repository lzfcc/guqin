# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Replay paired action checks on frozen first readings, never editing them."""
import argparse
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.scripts.sqmp_enclosure import ROOT, RUNS, action, describe, digest, normalize, parse, read, save, truth


def pair_for(a):
    return next((pair for pair in (('历', '擘'), ('勾', '打')) if a in pair), None)


def compare(bank, scores, pair, strings):
    groups = {a: [] for a in pair}
    for i, ref in enumerate(bank):
        if ref['action'] in groups and (strings is None or ref['strings'] == strings):
            groups[ref['action']].append(i)
    k = min(3, *(len(ids) for ids in groups.values()))
    if not k:
        return dict(missing=[a for a, ids in groups.items() if not ids])
    refs, means = {}, {}
    for a, ids in groups.items():
        nearest = sorted(ids, key=scores.__getitem__, reverse=True)[:k]
        refs[a] = [bank[i]['id'] for i in nearest]
        means[a] = float(np.mean([scores[i] for i in nearest]))
    return dict(refs=refs, means=means, pick=max(means, key=means.get) if len(set(means.values())) > 1 else None)


def predict(rows, bank, images):
    matrices = {mode: np.stack([describe(r, images, mode == 'corner')[1] for r in bank])
                for mode in ('body', 'corner')}
    results = {}
    for row in rows:
        first, second = (normalize(row[k]) for k in ('a', 'b'))
        a, b = action(first), action(second)
        item = dict(first=first, second=second, initial=a, other=b)
        results[row['id']] = item
        pair = pair_for(a)
        if not pair:
            continue
        strings = parse(first)[5]
        for mode, matrix in matrices.items():
            scores = matrix @ describe(row, images, mode == 'corner')[1]
            item[mode] = compare(bank, scores, pair, None)
            item[mode + '_same'] = compare(bank, scores, pair, strings) if strings else dict(missing=list(pair))
    return results


def report(results, key):
    stats = {}
    for mode in ('body', 'corner', 'body_same', 'corner_same', 'selective', 'disagreement'):
        counts = Counter()
        for uid, text in key.items():
            row = results[uid]
            old, gold = row['initial'], action(text)
            pair = pair_for(old)
            changed = old
            if pair:
                method = ('corner_same' if old in '历擘' else 'body_same') if mode == 'selective' else mode
                pick = row['other'] if mode == 'disagreement' else row[method].get('pick')
                if pick in pair:
                    changed = pick
                    counts['covered'] += 1
                counts['routed'] += 1
                counts['alerts'] += changed != old
                counts['outside'] += changed != old and not gold
            if gold:
                counts['targets'] += 1
                counts['initial'] += old == gold
                counts['fixed'] += old != gold == changed
                counts['broken'] += old == gold != changed
                counts['correct'] += changed == gold
        stats[mode] = dict(counts)
    return stats


def routes(row):
    a, b = (normalize(row[k]) for k in ('a', 'b'))
    pair = pair_for(action(a))
    reasons = []
    if action(a) != action(b):
        reasons.append('pair' if pair and action(b) in pair else 'cross')
    elif a != b:
        reasons.append('text')
    if any(c in row['a'] + row['b'] for c in '?？') or not a or not b:
        reasons.append('doubt')
    if row.get('tile') and normalize(row['tile']) not in (a, b):
        reasons.append('tile')
    return reasons


def coverage(rows, queues, key):
    report = {}
    active = set()
    for mode in ('pair', 'cross', 'text', 'doubt', 'tile'):
        active.add(mode)
        counts = Counter()
        for r in rows:
            uid = r['id']
            if uid not in key:
                continue
            gold = key[uid]
            first = normalize(r['a'])
            selected = not active.isdisjoint(queues[uid])
            counts['total'] += 1
            counts['selected'] += selected
            counts['errors'] += first != gold
            counts['caught'] += selected and first != gold
            counts['action_errors'] += bool(action(gold) and action(first) != action(gold))
            counts['action_caught'] += bool(selected and action(gold) and action(first) != action(gold))
        report[mode] = dict(counts)
    return report


def adjudicate(results, key, lines):
    expected = {uid for uid, r in results.items() if 'sheet' in r}
    changes = {}
    for line in lines:
        uid, pick, left, right, reason = line.split()
        if uid not in expected or uid in changes:
            raise ValueError(f'Unexpected or duplicate review: {uid}')
        r = results[uid]
        if pick not in (r['initial'], r['other'], '?'):
            raise ValueError(f'Unexpected action: {uid}')
        if [left, right] != r['sheet']['refs']:
            raise ValueError(f'Reference mismatch: {uid}')
        fields = list(parse(r['first']))
        fields[4] = r['initial'] if pick == '?' else pick
        changes[uid] = dict(text=''.join(fields[1:]), reason=reason, unresolved=pick == '?')
    if changes.keys() != expected:
        raise ValueError('Missing paired reviews')
    counts = Counter()
    for uid, gold in key.items():
        old = results[uid]['first']
        new = changes[uid]['text'] if uid in changes else old
        counts['before'] += old == gold
        counts['after'] += new == gold
        counts['fixed'] += old != gold == new
        counts['broken'] += old == gold != new
        if action(gold):
            counts['actions'] += action(new) == action(gold)
    return dict(changes=changes, counts=counts)


def sheets(out, ids, lookup, results, images):
    for start in range(0, len(ids), 8):
        batch = ids[start:start+8]
        sheet = Image.new('L', (4*148, 175*len(batch)), 255)
        draw = ImageDraw.Draw(sheet)
        for j, uid in enumerate(batch):
            row = results[uid]
            mode = 'corner' if row['initial'] in '历擘' else 'body'
            refs = row[mode + '_same'].get('refs')
            exact = bool(refs)
            if not refs:
                refs = row[mode]['refs']
            for i, key in enumerate([uid, *[v[0] for v in refs.values()]]):
                r = lookup[key]
                image = images[r['p']]
                x, y = i*148, j*175
                draw.text((x, y), key, fill=0, font_size=14)
                sheet.paste(ImageOps.contain(image.crop(r['box']), (146, 155)), (x, y+18))
                if not i:
                    l, t, u, v = r['box']
                    context = image.crop((l, t-120, u, v+120))
                    sheet.paste(ImageOps.contain(context, (146, 173)), (444, y))
            row['sheet'] = dict(file=f'{start//8}.png', line=j+1, exact=exact, refs=[v[0] for v in refs.values()])
        sheet.save(out / f'{start//8}.png')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--source', type=Path, default=RUNS / 'mm-structure01/source.html')
    parser.add_argument('--review', type=Path)
    args = parser.parse_args()
    train, test = RUNS / 'luansheng/frozen.json', RUNS / 'check-last/frozen.json'
    refs, rows = read(train), read(test)
    labels = truth(refs, 'luansheng', None)
    bank = [dict(r, action=action(labels[r['id']]), strings=parse(labels[r['id']])[5])
            for r in refs if pair_for(action(labels[r['id']]))]
    lookup = {r['id']: r for r in bank + rows}
    if len(lookup) != len(bank) + len(rows) or {(r['p'], r['c']) for r in refs} & {(r['p'], r['c']) for r in rows}:
        raise ValueError('Duplicate identifier or overlapping columns')
    paths = {p: ROOT / f'output/sqmp/p{p:03}.jpg' for p in {r['p'] for r in lookup.values()}}
    images = {p: Image.open(path).convert('L') for p, path in paths.items()}
    out = args.output
    out.mkdir(parents=True)
    save(out / 'inputs.json', {str(p): digest(p) for p in [train, test, train.with_name('errors.json'),
                                                           args.source, *paths.values()]})
    results = predict(rows, bank, images)
    queues = {r['id']: routes(r) for r in rows}
    other = {r['id']: routes(r) for r in refs}
    save(out / 'queues.json', dict(check=queues, reverse=other))
    ids = [uid for uid in queues if 'pair' in queues[uid]]
    sheets(out, ids, lookup, results, images)
    save(out / 'predictions.json', results)
    key = truth(rows, 'check-last', args.source)
    stats = report(results, key)
    stats['check'] = coverage(rows, queues, key)
    stats['reverse'] = coverage(refs, other, labels)
    if args.review:
        checked = adjudicate(results, key, args.review.read_text('utf-8-sig').splitlines())
        save(out / 'review.json', checked)
        stats['review'] = checked['counts']
    save(out / 'report.json', stats)
    print(stats)


if __name__ == '__main__':
    main()
