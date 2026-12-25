# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Same-edition retrieval on the local Daya development split, never a book edit."""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.guqin.visual_index import digest, vectors

DAYA = ROOT / 'output/runs/daya-test'
BOOK = ROOT / 'data/baselines/sqmp-v13.json'
PAGES = (9, 123, 124, 125)
FIELDS = ('structure', 'finger', 'hui', 'modifier', 'action', 'strings')
PATTERN = re.compile(
    r'([大名中食跪散就]?)([一二三四五六七八九十外半]*)([上下绰注大]*)'
    r'(勾剔打|勾剔勾|勾剔|剔勾|打摘|抹挑|打圆|双弹|虚罨|拶对|对起|掐起|反撮|大撮|'
    r'[撮历拂滚至涓勾剔打摘抹挑擘托蠲罨按])([一二三四五六七散]*)')


def parse(text):
    if re.fullmatch('[一二三四五六七]+', text):
        return ('独弦号', '', '', '', '', text)
    match = PATTERN.fullmatch(text)
    if not match:
        return None
    finger, hui, modifier, action, strings = match.groups()
    if action == '撮' and finger == '大' and not hui and not modifier:
        finger, action = '', '大撮'
    if '撮' in action or action == '双弹':
        kind = '双弦'
    elif action in ('历', '拂', '滚', '至'):
        kind = '范围'
    elif action in ('拶对', '对起', '掐起', '罨', '虚罨', '按'):
        kind = '左手'
    elif len(action) > 1:
        kind = '复合'
    else:
        kind = '单拨'
    return kind, finger, hui, modifier, action, strings


def align(pages, rows):
    found = {}
    for row in rows:
        x, y = (row['box'][0] + row['box'][2]) / 2, row['y']
        matches = [r for r in pages[str(row['p'])]['regions'] if r['kind'] == '谱字'
                   and r['box'][0] <= x < r['box'][2] and r['box'][1] <= y < r['box'][3]]
        if len(matches) != 1 or matches[0]['id'] in found:
            raise ValueError(f"非一一对齐：{row['id']}")
        found[matches[0]['id']] = matches[0]
    return list(found.values())


def save(path, data):
    with path.open('x', encoding='utf8') as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def freeze(folder):
    files = [BOOK, DAYA / 'frozen.json', DAYA / 'errors.json',
             *(ROOT / f'output/sqmp/p{n:03}.jpg' for n in PAGES)]
    pages = json.loads(BOOK.read_bytes())['pages']
    rows = json.loads(files[1].read_bytes())['rows']
    corrections = {r['id']: r['note'] for r in json.loads(files[2].read_bytes())}
    ids = {r['id'] for r in rows}
    if len(ids) != len(rows) or not corrections.keys() <= ids:
        raise ValueError('校本编号重复或订正无对应位置')
    if Counter(r['p'] for r in rows) != {123: 151, 124: 185, 125: 86}:
        raise ValueError('开发集页数或样本数不符')
    bank, quiz, key = [], [], {}
    for row, region in zip(rows, align(pages, rows), strict=True):
        item = dict(id=region['id'], box=region['box'], page=row['p'])
        label = corrections.get(row['id'], row['pred'])
        if row['p'] == 125:
            quiz.append(item)
            key[item['id']] = dict(label=label, old=region['candidate'], grade=region['confidence'])
        else:
            bank.append(dict(item, label=label))
    fallback, = [r for r in pages['9']['regions'] if r['id'] == 'p009-72'
                 and r['confidence'] == '高' and r['candidate'] == '掐起']
    folder.mkdir(parents=True)
    save(folder / 'key.json', key)
    save(folder / 'initial.json', {uid: item['old'] for uid, item in key.items()})
    save(folder / 'input.json', dict(bank=bank, quiz=quiz, fallback=[
        dict(id=fallback['id'], page=9, box=fallback['box'], label=fallback['candidate'], basis=fallback['basis'])]))
    save(folder / 'hashes.json', {p.name: digest(p) for p in files + list(folder.glob('*.json'))})


def load(folder, name):
    path = folder / name
    if digest(path) != json.loads((folder / 'hashes.json').read_bytes())[name]:
        raise ValueError(f'冻结后发生变化：{name}')
    return json.loads(path.read_bytes())


def clean(image):
    mask = np.asarray(image.convert('L')) < 135
    h, w = mask.shape
    # Suppress narrow column rules, not the horizontal strokes of string numbers.
    edge = np.minimum(np.arange(w), np.arange(w)[::-1]) < w * .19
    mask[:, edge & (mask.mean(axis=0) > .45)] = False
    y, x = np.where(mask)
    if len(x) < 10:
        raise ValueError('墨迹不足')
    left, right = np.quantile(x, [.02, .98]).astype(int)
    top, bottom = np.quantile(y, [.01, .99]).astype(int)
    return Image.fromarray(np.where(mask, 0, 255).astype('uint8')).crop((left, top, right+1, bottom+1))


def split(image):
    ink = np.asarray(image) < 128
    height = len(ink)
    rows = np.arange(round(.22 * height), round(.62 * height))
    if not len(rows):
        return None
    density = np.convolve(ink.mean(axis=1), np.ones(3)/3, mode='same')
    cut = int(rows[np.argmin(density[rows] + .25 * abs(rows/height - .4))])
    if density[cut] > .17 or min(ink[:cut].sum(), ink[cut:].sum()) < 20:
        return None
    return cut


def guarded_cut(image):
    cut = split(image)
    # A late valley often lies inside a hook or below the action's top stroke.
    return cut if cut and cut < .45 * image.height else None


def describe(image, mode):
    gradient = vectors(image)[0]
    if mode != 'shape':
        return gradient
    ink = ImageOps.invert(image)
    patch = ink.crop(ink.getbbox()).resize((32, 32)).filter(ImageFilter.GaussianBlur(1))
    pixels = np.asarray(patch, dtype=np.float32).ravel()
    return np.concatenate((gradient, pixels / np.linalg.norm(pixels))) / np.sqrt(2)


def parts(image, cut, mode):
    return np.stack([describe(part, mode) for part in
                     (image.crop((0, 0, image.width, cut)), image.crop((0, cut, *image.size)))])


def combine(bank, scores, local, mode):
    candidates = []
    for i in np.argsort(-scores, kind='stable')[:12]:
        ref = bank[i]
        weight = scores[i]
        if mode == 'shape' and local[i].min() >= 0:
            weight = .4 * weight + .6 * local[i].mean()
        candidates.append((float(weight), ref['label'], [ref['id']]))
    ranked = np.argsort(-local, axis=0, kind='stable')
    for a in ranked[:8, 0]:
        for b in ranked[:8, 1]:
            if min(local[a, 0], local[b, 1]) < 0:
                continue
            head, body = parse(bank[a]['label']), parse(bank[b]['label'])
            if not head[1] or not body[1] or body[0] in ('双弦', '独弦号'):
                continue
            if head[1] == '散' and (body[0] == '左手' or body[3]):
                continue
            text = ''.join(head[1:3] + body[3:])
            weight = (local[a, 0] + local[b, 1]) / 2
            if mode == 'shape':
                weight = .8 * weight + .2 * (scores[a] + scores[b]) / 2
            candidates.append((float(weight), text, [bank[a]['id'], bank[b]['id']]))
    hits = {}
    for weight, text, refs in sorted(candidates, reverse=True):
        hits.setdefault(text, dict(text=text, refs=refs, similarity=round(weight, 4)))
        if len(hits) == 3:
            break
    return list(hits.values())


def predict(data, images, mode, out):
    bank = data['bank']
    if {r['page'] for r in bank} & {r['page'] for r in data['quiz']}:
        raise ValueError('参考页与试题重叠')

    def crop(row):
        return clean(images[row['page']].crop(row['box']))

    samples = [crop(r) for r in bank]
    matrix = np.stack([describe(im, mode) for im in samples])
    locate = guarded_cut if mode == 'guarded' else split
    if mode != 'whole':
        cuts = [locate(im) for im in samples]
        regions = np.stack([parts(im, cut, mode) if cut and parse(r['label'])[1] else np.zeros((2, matrix.shape[1]))
                            for im, cut, r in zip(samples, cuts, bank, strict=True)])
    result = {}
    evidence = {}
    for row in data['quiz']:
        im = crop(row)
        scores = matrix @ describe(im, mode)
        cut = locate(im)
        if mode != 'whole' and cut:
            local = np.einsum('ijk,jk->ij', regions, parts(im, cut, mode))
            local[~regions.any(axis=2)] = -1
            result[row['id']] = combine(bank, scores, local, mode)
            evidence[row['id']] = dict(cut=cut, size=im.size)
            continue
        hits = {}
        for i in np.argsort(-scores, kind='stable'):
            ref = bank[i]
            hits.setdefault(ref['label'], dict(text=ref['label'], refs=[ref['id']]))
            if len(hits) == 3:
                break
        result[row['id']] = list(hits.values())
    save(out / 'cuts.json', evidence)
    return result


def normalize(text):
    return re.sub(r'[·?？\s]', '', text).translate(str.maketrans(
        '歷綽對過間齊齪鎖長搯聲彈雙終虛滾辟案璅', '历绰对过间齐龊锁长掐声弹双终虚滚擘按锁'))


def score(key, predictions):
    if key.keys() != predictions.keys():
        raise ValueError('试题不完整')
    counts = Counter()
    for uid, item in key.items():
        gold = item['label']
        old = normalize(item['old'])
        choices = [normalize(r['text']) for r in predictions[uid]]
        top = choices[0] if choices else ''
        counts['total'] += 1
        counts['old'] += old == gold
        counts['top1'] += top == gold
        counts['top3'] += gold in choices
        counts['fixed'] += old != gold == top
        counts['broken'] += old == gold != top
        counts['old_unflagged_errors'] += old != gold and item['grade'] != '低'
        expected, actual = parse(gold), parse(top)
        if expected:
            counts['parsed'] += 1
            for i, field in enumerate(FIELDS):
                counts[field] += int(bool(actual and actual[i] == expected[i]))
    return dict(counts)


def contrast(data, images, initial, out):
    pairs = [('历', '擘'), ('掐起', '对起'), ('勾剔', '剔'), ('大九', '就')]
    bank = data['bank'] + data['fallback']
    if {r['page'] for r in bank} & {r['page'] for r in data['quiz']}:
        raise ValueError('对照与试题同页')

    def vector(row):
        return vectors(clean(images[row['page']].crop(row['box'])))[0]

    matrix = np.stack([vector(r) for r in bank])
    cases = {}
    for row in data['quiz']:
        uid = row['id']
        fields = parse(initial[uid])
        if not fields:
            continue
        pair = next((p for p in pairs if fields[4] in p), None)
        if not pair and ''.join(fields[1:3]) in pairs[-1]:
            pair = pairs[-1]
        if not pair:
            continue
        scores = matrix @ vector(row)
        refs, missing = [], []
        for value in pair:
            options = []
            for i, ref in enumerate(bank):
                fields_ref = parse(ref['label'])
                group = ''.join(fields_ref[1:3]) if pair == pairs[-1] else fields_ref[4]
                if group == value:
                    options.append((ref['page'] != 9, fields_ref[5] == fields[5], scores[i], i))
            if options:
                refs.append(bank[max(options)[-1]])
            else:
                missing.append(value)
        cases[uid] = dict(pair=pair, refs=refs, target=row, missing=missing)
    for start in range(0, len(cases), 8):
        group = list(cases.values())[start:start+8]
        sheet = Image.new('RGB', (5*156, len(group)*180), 'white')
        draw = ImageDraw.Draw(sheet)
        for line, case in enumerate(group):
            row = case['target']
            x, y, u, v = row['box']
            context = images[row['page']].crop((x, y-100, u, v+100))
            for col, item in enumerate([row, *case['refs']]):
                raw = images[item['page']].crop(item['box'])
                sheet.paste(ImageOps.contain(raw, (154, 157)), (col*156, line*180+20))
                draw.text((col*156, line*180), item['id'], fill='black', font_size=15)
            sheet.paste(ImageOps.contain(context, (154, 179)), (3*156, line*180))
            mask = clean(images[row['page']].crop(row['box']))
            cut = split(mask)
            preview = ImageOps.contain(mask, (154, 179))
            sheet.paste(preview, (4*156, line*180))
            if cut:
                ycut = line*180 + round(cut * preview.height / mask.height)
                draw.line((4*156, ycut, 4*156+preview.width, ycut), fill='red')
            case.update(sheet=f'{start//8}.png', line=line+1, cut=cut)
        sheet.save(out / f'{start//8}.png')
    save(out / 'cases.json', cases)
    save(out / 'hashes.json', {p.name: digest(p) for p in out.iterdir()})
    print(len(cases), 'cases')


def adjudicate(cases, initial, lines):
    result = {}
    for line in lines:
        uid, kind, cut, upper, lower, refs, reason = line.split()
        case = cases[uid]
        if uid in result or refs.split(',') != [r['id'] for r in case['refs']]:
            raise ValueError(f'{uid} 重复或例字不符')
        if cut not in (('合', '错') if case['cut'] else ('无',)):
            raise ValueError(f'{uid} 分界未核')
        text = ('' if upper == '-' else upper) + lower.rstrip('?')
        fields = parse(text)
        if not fields or fields[0] != kind or ''.join(fields[1:3]) != upper.replace('-', ''):
            raise ValueError(f'{uid} 构件归属与结构不符')
        doubt = lower.endswith('?')
        if case['missing'] and (not doubt or text != initial[uid]):
            raise ValueError(f'{uid} 缺同版对照，只能保留原读标疑')
        result[uid] = [dict(text=text, doubt=doubt, structure=kind, cut=cut, upper=upper,
                            lower=lower, refs=refs.split(','), reason=reason)]
    if result.keys() != cases.keys():
        raise ValueError('未逐框核对全部对照图')
    return result


def review(folder, out):
    source = folder / 'contrast'
    cases = load(source, 'cases.json')
    for name in {r['sheet'] for r in cases.values()}:
        if digest(source / name) != json.loads((source / 'hashes.json').read_bytes())[name]:
            raise ValueError(f'图版已变：{name}')
    initial = load(folder, 'initial.json')
    lines = (folder / 'review.txt').read_text('utf-8-sig').splitlines()
    checked = adjudicate(cases, initial, lines)
    predictions = {uid: checked.get(uid, [dict(text=text)]) for uid, text in initial.items()}
    out.mkdir()
    save(out / 'predictions.json', predictions)
    key = load(folder, 'key.json')
    report = score(key, predictions)
    report['reviewed'] = len(checked)
    report['cuts'] = dict(Counter(items[0]['cut'] for items in checked.values()))
    report['unflagged'] = report['unflagged_errors'] = 0
    for uid, item in key.items():
        top = predictions[uid][0]
        if item['grade'] != '低' and not top.get('doubt'):
            report['unflagged'] += 1
            report['unflagged_errors'] += normalize(top['text']) != item['label']
    save(out / 'report.json', report)
    print(json.dumps(report))


def audit(folder, out):
    initial = load(folder, 'initial.json')
    cases = load(folder / 'contrast', 'cases.json')
    runs = {mode: json.loads((folder / mode / 'predictions.json').read_bytes())
            for mode in ('whole', 'split', 'shape')}
    additional = {}
    for uid, text in initial.items():
        if uid not in cases and all(normalize(text) not in [r['text'] for r in run[uid]] for run in runs.values()):
            additional[uid] = {mode: run[uid] for mode, run in runs.items()}
    out.mkdir()
    save(out / 'additional.json', additional)
    key = load(folder, 'key.json')
    errors = {uid for uid, item in key.items() if normalize(item['old']) != item['label']}
    cuts = json.loads((folder / 'guarded/cuts.json').read_bytes())
    checked = json.loads((folder / 'review/predictions.json').read_bytes())
    retained = Counter()
    for uid, case in cases.items():
        if uid in cuts:
            if cuts[uid]['cut'] != case['cut']:
                raise ValueError(f'{uid} 分界改变，须重新看图')
            retained[checked[uid][0]['cut']] += 1
    report = dict(errors=len(errors), original=len(cases), caught=len(errors & cases.keys()),
                  extra=len(additional), extraCaught=len(errors & additional.keys()), retained=dict(retained))
    save(out / 'report.json', report)
    print(json.dumps(report))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('stage', choices=('freeze', 'whole', 'split', 'shape', 'guarded', 'contrast', 'review', 'audit'))
    args = parser.parse_args()
    folder = args.folder
    if args.stage == 'freeze':
        freeze(folder)
        return
    if args.stage == 'review':
        review(folder, folder / args.stage)
        return
    if args.stage == 'audit':
        audit(folder, folder / args.stage)
        return
    data = load(folder, 'input.json')
    hashes = json.loads((folder / 'hashes.json').read_bytes())
    images = {}
    for n in PAGES:
        path = ROOT / f'output/sqmp/p{n:03}.jpg'
        if digest(path) != hashes[path.name]:
            raise ValueError(f'扫描图不符：{path}')
        images[n] = Image.open(path).convert('L')
    out = folder / args.stage
    out.mkdir()
    if args.stage == 'contrast':
        contrast(data, images, load(folder, 'initial.json'), out)
        return
    predictions = predict(data, images, args.stage, out)
    save(out / 'predictions.json', predictions)
    report = score(load(folder, 'key.json'), predictions)
    save(out / 'report.json', report)
    print(report)


if __name__ == '__main__':
    main()
