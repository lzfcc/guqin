# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Prepare anonymised reading sheets and targeted visual contrasts for locked glyphs."""
import argparse
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin import visual_index as vi
from src.guqin.dataset import glyph
from src.guqin.guide import prepare as prepare_index


def lock(run, inputs):
    order = json.loads((run/'key.json').read_bytes())
    answers = [word for path in inputs for word in path.read_text('utf-8-sig').split()]
    if len(order) != len(answers) or any(not re.fullmatch(r'[\u3400-\u9fff〇]+[？?]?', t) for t in answers):
        raise ValueError('盲读数量不符或格式错误')
    raw = json.dumps(answers, ensure_ascii=False, separators=(',', ':')).encode()
    with (run/'locked.json').open('xb') as stream:
        stream.write(raw)
    with (run/'blind.sha256').open('x') as stream:
        stream.write(hashlib.sha256(raw).hexdigest())


def nearest(crops):
    library = vi.ROOT/'output'/'library'
    index, _ = prepare_index(library, vi.ARCHIVE)
    records, matrix = vi.load(index, vi.ARCHIVE, library)
    keep = [i for i, r in enumerate(records) if r['source'] == 'Jianzipu-13k']
    matrix = matrix[keep]
    result = {}
    keys = list(crops)
    for start in range(0, len(keys), 64):
        batch = keys[start:start+64]
        q = np.stack([vi.vectors(crops[k]) for k in batch])
        scores = .65*(q[:,0] @ matrix[:,0].T) + .35*(q[:,1] @ matrix[:,1].T)
        for k, row in zip(batch, scores):
            hits = {}
            for j in np.argsort(-row, kind='stable'):
                r = records[keep[j]]
                hits.setdefault(r['label'], [r['id'].removeprefix('twg-'), round(float(row[j]), 4)])
                if len(hits) == 5:
                    break
            result[k] = hits
    return result


def compare_header(key, candidate=None):
    """Never print the prior reading on contrast sheets to prevent anchoring bias."""
    return str(key)


def action(text):
    match = re.search('勾剔|抹挑|掐起|[勾剔挑抹托打摘擘历撮罨]', text.replace('踢', '剔'))
    return match[0] if match else ''


def contrasts(text, labels):
    method = action(text)
    if method in ('勾', '剔', '勾剔'):
        return ['勾', '绰勾', '剔', '勾剔']
    if method in ('挑', '托', '抹挑'):
        return ['挑', '绰挑', '托', '抹挑']
    return list(dict.fromkeys([method, *map(action, labels)]))[:4]


def check_frames(image, rows):
    """Flag edge ink on supplied boxes, without moving or inferring any boundary."""
    ink = np.asarray(image.convert('L')) < 120
    flagged = []
    glyphs = [r for r in rows if r['kind'] == '谱字']
    for r in glyphs:
        x, y, u, v = r['box']
        if not (0 <= x < u <= image.width and 0 <= y < v <= image.height):
            raise ValueError(f"{r['id']} 越界")
        tile = ink[y:v, x:u]
        if not tile.any():
            raise ValueError(f"{r['id']} 空框")
        if max(side.mean() for side in (tile[:2], tile[-2:], tile[:, :2], tile[:, -2:])) > .22:
            flagged.append(r['id'])
    if len(flagged) >= 3 and len(flagged) > .15 * len(glyphs):
        raise ValueError(f'疑似批量截笔 {len(flagged)}/{len(glyphs)}，先核对叠框：{flagged[:8]}')
    return flagged


def prepare(baseline, root, out, near=False, overlay_only=False):
    book = json.loads(baseline.read_bytes())
    rows, crops = {}, {}
    if overlay_only:
        out.mkdir(parents=True, exist_ok=False)
    failures = []
    for number, page in book['pages'].items():
        path = root / page.get('source', f'p{int(number):03}.jpg')
        if page.get('sha256') and vi.digest(path) != page['sha256']:
            raise ValueError(f'图像已变化：{path}')
        with Image.open(path) as image:
            if list(image.size) != page['imageSize']:
                raise ValueError(f'图像尺寸不符：{path}')
            if overlay_only:
                overlay = image.convert('RGB')
                draw = ImageDraw.Draw(overlay)
                colors = {'谱字':'red', '小字':'blue', '圈记':'purple'}
                for r in page['regions']:
                    x,y,u,v = r['box']
                    draw.rectangle((x,y,u-1,v-1), outline=colors.get(r['kind'],'green'), width=3)
                overlay.save(out/f'p{int(number):03}.jpg', quality=95)
                try:
                    flagged = check_frames(image, page['regions'])
                except ValueError as error:
                    failures.append(f'{number}: {error}')
                    continue
                print(f'{number}：边缘需回看 {flagged}')
                continue
            flagged = check_frames(image, page['regions'])
            if flagged:
                print(f'请回看边缘墨迹：{flagged}')
            for row in page['regions']:
                if row['kind'] == '谱字':
                    key = row['id']
                    if key in rows:
                        raise ValueError(f'重复框号：{key}')
                    rows[key] = row
                    crops[key] = image.crop(row['box'])
    if failures:
        raise ValueError('；'.join(failures))
    if overlay_only:
        return
    out.mkdir(parents=True, exist_ok=False)
    order = list(rows)
    random.Random(20261230).shuffle(order)
    (out/'key.json').write_text(json.dumps(order), 'utf8')
    for i, key in enumerate(order):
        if i % 75 == 0:
            sheet = Image.new('RGB', (1500, 1425), 'white')
            draw = ImageDraw.Draw(sheet)
        x, y = i % 75 % 10 * 150, i % 75 // 10 * 177
        draw.text((x, y), str(i+1), 'black', font_size=18)
        sheet.paste(ImageOps.contain(crops[key], (148, 155)), (x, y+20))
        if i % 75 == 74 or i == len(order)-1:
            sheet.save(out/f'blind{i//75+1}.png')
    if not near:
        return
    matches = nearest(crops) if near is True else json.loads(near.read_bytes())
    (out/'near.json').write_text(json.dumps(matches, ensure_ascii=False), 'utf8')
    if rows.keys() != matches.keys():
        raise ValueError('近邻与本批谱字不匹配')
    font = ImageFont.truetype('msyh.ttc', 15)
    with ZipFile(vi.ARCHIVE) as z:
        hold = {r['index'] for r in vi.table(z, 'splits/holdout_S10')}
        refs = {r['index']: r for r in vi.metadata(z)
                if r['index'] not in hold and 'twg-'+r['index'] not in vi.QUARANTINE}
        groups = defaultdict(list)
        for i, r in refs.items():
            label = r['label']
            method = action(label)
            if method:
                groups[('绰' if '绰' in label else '')+method].append(i)
        evidence = {}
        for i, (key, row) in enumerate(rows.items()):
            if i % 12 == 0:
                sheet = Image.new('RGB', (1440, 1620), 'white')
                draw = ImageDraw.Draw(sheet)
            x, y = i % 2 * 720, i % 12 // 2 * 270
            text = row['candidate']
            top = matches[key]
            if any(refs[j]['label'] != label for label, (j, _) in top.items()):
                raise ValueError(f'{key} 近邻来源异常')
            string = text[-1]
            selected = [next(iter(top.values()))[0]]
            for method in contrasts(text, top):
                pool = groups.get(method)
                if pool:
                    ref = min(pool, key=lambda j: (not refs[j]['label'].endswith(string),
                                                   len(refs[j]['label'])))
                    if ref not in selected:
                        selected.append(ref)
            for j, _ in top.values():
                if len(selected) >= 5:
                    break
                if j not in selected:
                    selected.append(j)
            draw.text((x, y), compare_header(key, text), fill='black', font=font)
            sheet.paste(ImageOps.contain(crops[key], (177, 209)), (x, y+35))
            for col, j in enumerate(selected):
                left, top_y = x+185+col%3*174, y+col//3*132
                draw.text((left, top_y), f"{j} {refs[j]['label']}", fill='black', font=font)
                sheet.paste(glyph(z, refs[j]).resize((107,107)), (left, top_y+22))
            alerts = []
            if any(action(label) != action(text) for label in list(top)[:3]):
                alerts.append('动作分歧')
            if any(('绰' in label) != ('绰' in text) for label in list(top)[:3]):
                alerts.append('绰分歧')
            filename = f'compare{i//12+1}.jpg'
            evidence[key] = dict(sheet=filename, refs=['twg-'+j for j in selected],
                                 alerts=alerts, neighbors=list(top)[:3])
            if i % 12 == 11 or i == len(rows)-1:
                sheet.save(out/filename, quality=93)
        (out/'evidence.json').write_text(json.dumps(evidence, ensure_ascii=False), 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    if sys.argv[1:2] == ['lock']:
        parser.add_argument('run', type=Path)
        parser.add_argument('inputs', type=Path, nargs='+')
        lock(**vars(parser.parse_args(sys.argv[2:])))
    elif sys.argv[1:2] == ['disagreements']:
        for arg in ('baseline', 'root', 'run', 'out'):
            parser.add_argument(arg, type=Path)
        parser.add_argument('contrasts', nargs='+', type=Path)
        args = parser.parse_args(sys.argv[2:])
        from scripts.glyph_review import export_disagreements
        export_disagreements(args.baseline, args.root, args.run, args.out, args.contrasts)
    else:
        for arg in ('baseline', 'root', 'out'):
            parser.add_argument(arg, type=Path)
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--near', nargs='?', const=True, type=Path,
                           help='计算天闻阁近邻或指定锁定近邻 JSON；不传仅生成盲卷')
        modes.add_argument('--overlay-only', action='store_true', help='仅叠加已有框并检查截笔，不发卷')
        prepare(**vars(parser.parse_args()))
