# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
"""Replay prompt routing and score two anonymous, paired transcription sheets."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.book_review import CHECKS, hints_for, queue_for


def baseline(version):
    return json.loads((ROOT / f'data/baselines/sqmp-v{version}.json').read_bytes())


def normalize(text):
    return re.sub(r'（承[^）]*）|承前|[「·?？\s]', '', text).translate(
        str.maketrans('歷綽對過間齊齪鎖長搯聲彈雙終辟案璅輪連滾㳙', '历绰对过间齐龊锁长掐声弹双终擘按锁轮连滚涓'))


def sample():
    book = baseline(12)
    edits = json.loads((ROOT / 'sqmp-review.json').read_bytes())
    assert edits['sha256'] == book['sha256'] and edits['baseline'] == 'sqmp-v12'
    changes = {x['id']: x for x in edits['changes']}
    pages = range(9, 20)
    hints = hints_for(book, pages)
    rows = []
    for n in pages:
        for row in book['pages'][str(n)]['regions']:
            key = row['id']
            if row['kind'] != '谱字' or key not in changes or key not in hints['frames']:
                continue
            edit = changes[key]
            assert edit['page'] == n and edit['original'] == row['candidate']
            rows.append(dict(id=key, box=row['box'], rules=hints['frames'][key],
                             old=normalize(row['candidate']), gold=normalize(edit['reading'])))
    return random.Random(20261225).sample(rows, len(rows))


def prepare(out, rows):
    out.mkdir(parents=True)
    for start in range(0, len(rows), 40):
        sheet = Image.new('RGB', (8*176, 5*188), 'white')
        draw = ImageDraw.Draw(sheet)
        for i, row in enumerate(rows[start:start+40]):
            with Image.open(ROOT / 'output/sqmp' / (row['id'][:4]+'.jpg')) as im:
                crop = im.crop(row['box'])
            crop.thumbnail((172, 166))
            x, y = i % 8*176, i//8*188
            draw.text((x, y), str(start+i+1), font_size=16, fill='black')
            sheet.paste(crop, (x, y+20))
        sheet.save(out / f'quiz{1+start//40}.png')
    prompts = {name: rule['prompt'] for name, rule in CHECKS.items()}
    for mode in ('all', 'routed'):
        lines = []
        for name, prompt in prompts.items():
            ids = [str(i) for i, row in enumerate(rows, 1) if name in row['rules']]
            if mode == 'all' or ids:
                prefix = ' '.join(ids) if mode == 'routed' else '全卷'
                lines.append(f'{prefix} | {name}：{prompt}')
        (out / f'{mode}-guide.txt').write_text('\n'.join(lines), encoding='utf8')
    print('题数', len(rows))


def score(out, rows):
    for mode in ('all', 'routed'):
        answers = (out / f'{mode}.txt').read_text('utf8').split()
        for row, answer in zip(rows, answers, strict=True):
            row[mode] = normalize(answer)
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    lock = out / 'lock.txt'
    if lock.exists():
        if lock.read_text() != digest:
            raise ValueError('试题、规则分配或答卷已变')
    else:
        lock.write_text(digest)
    print('与手校一致', {m: sum(r[m] == r['gold'] for r in rows) for m in ('old','all','routed')})
    print('全表→按需', Counter((r['all']==r['gold'], r['routed']==r['gold']) for r in rows))
    (out / 'results.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf8')


def replay():
    # Previous snapshots are development comparisons, not independent ground truth.
    for version, pages in [(12, range(9,20)), (19, range(41,51)), (24, range(51,158))]:
        book = baseline(version)
        hints = hints_for(book, pages)['frames']
        queue = queue_for(book, pages, 20261224)
        counts = Counter(len(v) for v in hints.values())
        eligible = [r for n in pages for r in book['pages'][str(n)]['regions'] if r['kind'] in ('谱字','小字')]
        print(version, len(eligible), '命中', len(hints), '门禁', len(queue),
              '门禁外提示', len(hints.keys()-queue.keys()), '每框提示数', counts)
        if version != 24:
            latest = baseline(24)
            final = {r['id']:r['candidate'] for n in pages for r in latest['pages'][str(n)]['regions']}
            print('原稿与V24不同/提示/入门禁', Counter(
                (normalize(r['candidate']) != normalize(final[r['id']]), r['id'] in hints, r['id'] in queue)
                for r in eligible))
    for v, name, ids in [(23,'涓弦',['p050-159','p050-173','p051-107','p051-110','p052-130']),
                         (21,'九上',['p050-154','p050-170']), (20,'连涓',['p050-153','p050-169']),
                         (17,'历擘',['p040-7']), (17,'摘弦',['p040-61']), (17,'徽数',['p040-197']),
                         (16,'绰按',['p035-125']), (18,'勾打',['p037-181','p037-205']),
                         (15,'轮弦',['p030-235','p030-204']), (15,'长锁',['p030-236','p026-151']),
                         (14,'今吟',['p020-10','p020-16']), (22,'撮头',['p050-28','p050-82'])]:
        frames = hints_for(baseline(v), sorted({int(k[1:4]) for k in ids}))['frames']
        print(name, sum(name in frames.get(k, []) for k in ids), '/', len(ids))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['prepare','score','replay'])
    parser.add_argument('out', nargs='?', type=Path)
    args = parser.parse_args()
    if args.command == 'replay':
        replay()
    elif args.out is None:
        parser.error('请指定试卷目录')
    else:
        (prepare if args.command == 'prepare' else score)(args.out, sample())
