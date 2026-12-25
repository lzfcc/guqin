# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Cross-piece ablation: same scanned examples, different action groupings."""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.scripts.sqmp_parts import ROOT, DAYA, clean, digest, normalize, parse, save, vectors


RUNS = ROOT / 'output/runs'
NAMES = dict(GOU='勾', DA='打', TIAO='挑', BO='擘', LI='历')
LOCAL = {'勾': '右上', '打': '右上', '挑': '左下', '擘': '左上', '历': '左上'}


def read(path):
    return json.loads(path.read_bytes())


def actions(node, parent=None, index=None):
    if not isinstance(node, dict):
        return
    name = str(node.get('content'))
    if name.startswith('RIGHT_'):
        yield name[6:], parent, index
    for i, child in enumerate(node.get('children', [])):
        yield from actions(child, name, i)


def directions(records):
    counts = defaultdict(Counter)
    for record in records:
        ann = record['annotation'] or {}
        if ann.get('type') != 'FULL_JIANZIPU':
            continue
        found = list(actions(ann['content']))
        if len(found) == 1:
            name, parent, index = found[0]
            if name in NAMES and index == 0 and parent in ('⿸', '⿹', '⿺'):
                counts[NAMES[name]][parent] += 1
    if counts.keys() != LOCAL.keys():
        raise ValueError('Missing enclosure class')
    return {a: c.most_common(1)[0][0] for a, c in counts.items()}, counts


def action(text):
    parsed = parse(text)
    return parsed[4] if parsed and parsed[4] in LOCAL else None


def describe(row, images, corner=False):
    crop = clean(images[row['p']].crop(row['box']))
    lower = crop.crop((0, crop.height // 3, *crop.size))
    whole, body = (vectors(im)[0] for im in (crop, lower))
    if corner:
        patch = lower.crop((lower.width // 2, 0, lower.width, 2 * lower.height // 3))
        detail = vectors(patch)[0] if patch.getextrema()[0] < 150 else np.zeros_like(body)
        body = np.concatenate([body, detail]) / np.sqrt(2)
    return whole, body


def rank(pool, support, groups):
    def score(text):
        a = action(text)
        if not a:
            return pool[text]
        peers = [value for key, value in support.items() if groups[key] == groups[a]]
        return pool[text] + .35 * (max(peers) - max(support.values()))
    return sorted(pool, key=score, reverse=True)[:3]


def choose(votes, options, groups):
    # Compare equal numbers of neighbours; do not import external action frequencies.
    def evidence(a):
        peers = [s for b in votes if groups[b] == groups[a] for s in votes[b]]
        return sum(sorted(peers, reverse=True)[:3]), sum(votes[a])
    return max(options, key=evidence)


def action_trial(rows, results, mm):
    methods = dict(direct={a: a for a in LOCAL}, local=LOCAL, mm=mm)
    choices = {}
    for row in rows:
        uid = row['id']
        votes = results[uid]['votes']
        a, b = (action(normalize(row[k])) for k in ('a', 'b'))
        picks = {name: choose(votes, LOCAL, groups) for name, groups in methods.items()}
        disputes = {}
        if a and b and a != b:
            disputes = dict(first=a, second=b)
            disputes.update({name: choose(votes, (a, b), groups) for name, groups in methods.items()})
        choices[uid] = dict(picks=picks, disputes=disputes)
    return choices


def action_score(choices, key, mm):
    counts = defaultdict(Counter)
    for uid, text in key.items():
        gold = action(text)
        if not gold:
            continue
        picks, disputes = choices[uid]['picks'], choices[uid]['disputes']
        counts['targets'][gold] += 1
        for name, pick in picks.items():
            counts[name][gold] += pick == gold
        if disputes:
            counts['disputes']['n'] += 1
            counts['disputes']['same_group'] += mm[disputes['first']] == mm[disputes['second']]
            for name, pick in disputes.items():
                counts['disputes'][name] += pick == gold
    return counts


def run(rows, bank, images, mm, corner):
    full, parts = (np.stack(block) for block in zip(*(describe(row, images, corner) for row in bank)))
    labels = [r['label'] for r in bank]
    by_action = {a: [i for i, t in enumerate(labels) if action(t) == a] for a in LOCAL}
    results = {}
    for row in rows:
        query, region = describe(row, images, corner)
        whole, lower = full @ query, parts @ region
        votes = {a: sorted(map(float, lower[ids]), reverse=True)[:3] for a, ids in by_action.items()}
        support = {a: v[0] for a, v in votes.items()}
        pool = {}
        for i in np.argsort(-whole, kind='stable'):
            pool.setdefault(labels[i], float(whole[i]))
            if len(pool) == 12:
                break
        results[row['id']] = dict(pool=pool, votes=votes, whole=list(pool)[:3],
                                  direct=rank(pool, support, {a: a for a in LOCAL}),
                                  local=rank(pool, support, LOCAL), mm=rank(pool, support, mm))
    return results


def truth(rows, section, source):
    if section == 'luansheng':
        errors = read(RUNS / section / 'errors.json')
        return {r['id']: normalize(errors.get(r['id'], r['pred'])).replace('㳙', '涓').replace('輪', '轮')
                for r in rows}
    if digest(source) != read(RUNS / 'qinheng/alignment.json')['sources']['guanglingsan']['sha256']:
        raise ValueError('Calibration source changed')
    body = source.read_text('utf8').split('原譜</h2>')[1].split('<h2')[0]
    paragraphs = re.findall('<p>(.*?)</p>', body, re.S)[1:]
    if len(paragraphs) != 45:
        raise ValueError('Unexpected source sections')
    key = {}
    for n, par in enumerate(paragraphs[22:27] + paragraphs[37:], 1):
        plain = re.sub(r'<n>.*?</n>|〔.*?〕|「|\s', '', par, flags=re.S)
        text = normalize(plain).translate(str.maketrans('㳙輪連圓摟雙潑復聲', '涓轮连圆搂双泼复声'))
        text = text.replace('锁三声大五涓六七', '锁三声，大五涓六七').replace('名十三按拂一至三', '名十三按拂一，至三')
        words = [t for t in re.split('[，。、；]', text) if t]
        if words[-3:] in (list('正声畢'), list('後序畢')):
            words = words[:-3]
        part = [r for r in rows if r['section'] == n]
        if n == 12 and part[-3]['id'] == '25-18-1122':
            part = part[:-3]
        if n == 13 and words[-4] == '擘七':
            words.pop(-4)
        key.update((r['id'], t) for r, t in zip(part, words, strict=True))
    scored = read(RUNS / section / 'scored.json')
    if len(key) != 480 or any(r.get('hit') != (r['pred'] == key[r['id']]) for r in scored if r['id'] in key):
        raise ValueError('Historical alignment mismatch')
    return key


def evaluate(results, key, modes):
    report = {}
    for mode in modes:
        stats = Counter()
        for uid, gold in key.items():
            row = results[uid]
            old, top = row['whole'][0], row[mode][0]
            stats['n'] += 1
            stats['pool'] += gold in row['pool']
            stats['top1'] += gold == top
            stats['top3'] += gold in row[mode]
            stats['fixed'] += old != gold == top
            stats['broken'] += old == gold != top
            if action(gold):
                stats['eligible'] += 1
                stats['action'] += action(top) == action(gold)
        report[mode] = dict(stats)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('section', choices=('luansheng', 'check-last'))
    parser.add_argument('--same', action='store_true')
    parser.add_argument('--corner', action='store_true')
    args = parser.parse_args()
    source = args.folder / 'dataset.json'
    records = read(source)
    if len(records) != 3797 or len({r['image_path'] for r in records}) != 3797:
        raise ValueError('Unexpected guqinMM dataset')
    mm, counts = directions(records)
    rows = read(RUNS / args.section / 'frozen.json')
    origin = RUNS / 'luansheng' if args.same else DAYA
    if args.same:
        refs = read(origin / 'frozen.json')
        labels = truth(refs, 'luansheng', None)
        bank = [dict(r, label=labels[r['id']]) for r in refs]
    else:
        corrections = {r['id']: r['note'] for r in read(DAYA / 'errors.json')}
        bank = [dict(r, label=corrections.get(r['id'], r['pred'])) for r in read(DAYA / 'frozen.json')['rows']]
    if len(bank) != (380 if args.same else 422) or {(r['p'], r['c']) for r in bank} & {(r['p'], r['c']) for r in rows}:
        raise ValueError('Unexpected reference pool or overlap')
    paths = {n: ROOT / f'output/sqmp/p{n:03}.jpg' for n in {r['p'] for r in rows + bank}}
    images = {n: Image.open(path).convert('L') for n, path in paths.items()}
    out = args.folder / (args.section + '-actions' + ('-same' if args.same else '') + ('-corner' if args.corner else ''))
    inputs = [source, origin / 'errors.json', origin / 'frozen.json', RUNS / args.section / 'frozen.json', *paths.values()]
    if args.section == 'luansheng':
        inputs.append(RUNS / args.section / 'errors.json')
    else:
        inputs.extend([args.folder / 'source.html', RUNS / args.section / 'scored.json'])
    hashes = {str(p.resolve().relative_to(ROOT)): digest(p) for p in inputs}
    if hashes[str(source.resolve().relative_to(ROOT))] != '1931bd45b237bf1bbc37569b5b5f0611eb00e0a2fd041867a7fa57caaedbebb3':
        raise ValueError('Unexpected guqinMM revision')
    out.mkdir()
    save(out / 'manifest.json', dict(mm=mm, counts=counts, hashes=hashes))
    results = run([{k: r[k] for k in ('id', 'p', 'box')} for r in rows], bank, images, mm, args.corner)
    save(out / 'predictions.json', results)
    choices = action_trial(rows, results, mm)
    save(out / 'actions.json', choices)
    key = truth(rows, args.section, args.folder / 'source.html')
    report = evaluate(results, key, ('whole', 'direct', 'local', 'mm'))
    report['different'] = sum(r['local'] != r['mm'] for r in results.values())
    report['actions'] = action_score(choices, key, mm)
    save(out / 'report.json', report)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
