# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Paired whole/local stroke audit; freeze anonymous observations before scoring."""
import argparse
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SEED = 20261225


def read(path):
    return json.loads(path.read_bytes())


def hook(text):
    match = re.search(r'(?<![抹剔蠲涓])([勾打])([一二三四五六七])$', re.sub('[·？?「 ]', '', text))
    if match:
        return {'勾': '勹', '打': '丁'}[match[1]] + str('〇一二三四五六七'.index(match[2]))


def questions():
    book = read(ROOT / 'data/baselines/sqmp-v12.json')
    manual = read(ROOT / 'sqmp-review.json')
    refs = read(ROOT / 'output/runs/v14/dunshi-reference.json')
    if manual['sha256'] != book['sha256'] or manual['baseline'] != 'sqmp-v12':
        raise ValueError('人工校订版本不符')
    changes = {x['id']: x for x in manual['changes']}
    result = []
    for n, page in book['pages'].items():
        for x in page['regions']:
            key = x['id']
            edit = changes.get(key)
            if edit and (edit['page'] != int(n) or edit['original'] != x['candidate']):
                raise ValueError(key)
            label = hook(edit['reading'] if edit else refs.get(key, ''))
            if x['kind'] == '谱字' and label:
                result.append(dict(id=key, page=int(n), box=x['box'], gold=label,
                                   source='人工' if edit else '琴衡', old=hook(x['candidate'])))
    return result


def order(rows, mode):
    return random.Random(SEED + int(mode == 'local')).sample(rows, len(rows))


def prepare(out, rows):
    out.mkdir(parents=True)
    for mode in ('whole', 'local'):
        items = order(rows, mode)
        for start in range(0, len(rows), 40):
            sheet = Image.new('RGB', (8*180, 5*190), 'white')
            draw = ImageDraw.Draw(sheet)
            for i, item in enumerate(items[start:start+40]):
                with Image.open(ROOT / f"output/sqmp/p{item['page']:03}.jpg") as im:
                    crop = im.crop(item['box'])
                if mode == 'local':
                    crop = crop.crop((0, round(crop.height*.32), *crop.size))
                crop = crop.resize((2*crop.width, 2*crop.height))
                crop.thumbnail((176, 166))
                x, y = i % 8 * 180, i // 8 * 190
                draw.text((x+4, y), str(start+i+1), fill='black', font_size=16)
                sheet.paste(crop, (x+(180-crop.width)//2, y+21))
            sheet.save(out / f'{mode}{start//40+1}.png')


def observations(out, rows, mode):
    path = out / f'{mode}.txt'
    values = path.read_text('utf8').split()
    if len(values) != len(rows) or not all(re.fullmatch('[丁勹?][1-7?]', v) for v in values):
        raise ValueError(f'{mode}: 需要{len(rows)}项，实得{len(values)}')
    return {r['id']: v for r, v in zip(order(rows, mode), values, strict=True)}


def projection(im):
    # Exclude the right hook and bottom tip. Remove the first long band (stroke roof).
    ink = np.asarray(im.convert('L')) < 128
    h, w = ink.shape
    counts = ink[round(.30*h):round(.92*h), round(.13*w):round(.69*w)].sum(axis=1)
    active = counts >= .24*w
    starts = np.flatnonzero(active & ~np.r_[False, active[:-1]])
    ends = np.flatnonzero(active & ~np.r_[active[1:], False])
    peaks = [a for a, b in zip(starts, ends, strict=True) if b-a >= 1]
    return str(len(peaks)-1) if 2 <= len(peaks) <= 4 else '?'


def score(out, rows):
    for mode in ('whole', 'local'):
        values = observations(out, rows, mode)
        for r in rows:
            r[mode] = values[r['id']]
    for r in rows:
        with Image.open(ROOT / f"output/sqmp/p{r['page']:03}.jpg") as im:
            r['bars'] = projection(im.crop(r['box']))
    for source in ('全部', '人工', '琴衡'):
        group = [r for r in rows if source in ('全部', r['source'])]
        print(source, len(group))
        for name, field in [('动作', slice(0, 1)), ('弦数', slice(1, 2)), ('两项', slice(None))]:
            def status(r, mode):
                value = r[mode][field]
                return '未决' if '?' in value else '对' if value == r['gold'][field] else '错'
            print(name, '整图→局部', Counter((status(r, 'whole'), status(r, 'local')) for r in group))
        queue = [r for r in group if r['whole'] != r['local'] or '?' in r['whole']]
        errors = [r for r in group if r['whole'] != r['gold']]
        print('分歧复核量', len(queue), '整图不符或未决', len(errors), '入队其中', sum(r in queue for r in errors))
    digits = [r for r in rows if r['gold'][1] in '123']
    print('一二三弦投影', len(digits), Counter('未决' if r['bars']=='?' else
          '相符' if r['bars']==r['gold'][1] else '不符' for r in digits))
    for method in ('whole', 'local'):
        print(method, '动作按类', Counter((r['gold'][0], r[method][0]==r['gold'][0]) for r in rows),
              '弦号一二三', sum(r[method][1]==r['gold'][1] for r in digits), '/', len(digits))
    # The reference never selects cases for this deployable disagreement check.
    agreed = [r for r in rows if r['whole']==r['local'] and '?' not in r['whole']]
    extra = [r for r in agreed if r['whole'][1] in '123' and r['bars'] not in ('?', r['whole'][1])]
    print('两路同错', sum(r['whole']!=r['gold'] for r in agreed),
          '投影额外入队', len(extra), '其中同错', sum(r['whole']!=r['gold'] for r in extra))
    (out/'results.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('out', type=Path)
    parser.add_argument('command', choices=['prepare', 'lock', 'score'])
    args = parser.parse_args()
    rows = questions()
    if args.command == 'prepare':
        prepare(args.out, rows)
        print(len(rows), Counter(r['source'] for r in rows))
    else:
        lock = args.out / 'lock.json'
        data = {m: observations(args.out, rows, m) for m in ('whole', 'local')}
        digest = hashlib.sha256(json.dumps([rows, data], sort_keys=True).encode()).hexdigest()
        if args.command == 'lock':
            with lock.open('x', encoding='utf8') as f:
                json.dump(digest, f)
        elif read(lock) != digest:
            raise ValueError('题目或答卷与锁卷不符')
        else:
            score(args.out, rows)
