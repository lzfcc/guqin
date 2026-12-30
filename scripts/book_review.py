# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1", "numpy==2.4.2"]
# ///
"""Prepare original-image checks, then apply a complete review to a separate book draft."""
import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.guqin.visual_index import vectors
from scripts.book_rules import CHECKS, HOOK, PATTERNS, risks
from scripts.book_scores import rescore


def hints_for(book, pages):
    """Advisory only: never use an alternative to impose a gate on the primary reading."""
    frames, rules = {}, {}
    excluded = set(pages)
    for n in pages:
        for row in book['pages'][str(n)]['regions']:
            texts = [re.sub(r'[·？?\s]', '', t) for t in [row['candidate'], *row.get('alternatives', [])]]
            for name, rule in CHECKS.items():
                if rule['kind'] != row['kind'] or not any(PATTERNS[name].search(t) for t in texts):
                    continue
                frames.setdefault(row['id'], []).append(name)
                if name in rules:
                    continue
                examples = []
                for key in rule['examples']:
                    page = int(key[1:4])
                    if page in excluded or str(page) not in book['pages']:
                        continue
                    if any(r['id'] == key for r in book['pages'][str(page)]['regions']):
                        examples.append(key)
                rules[name] = dict(prompt=rule['prompt'], examples=examples)
                if 'source' in rule:
                    rules[name]['source'] = rule['source']
    return dict(frames=frames, rules=rules)


def select(book, seed, count, regression):
    pool = sorted(int(n) for n, p in book['pages'].items()
                  if int(n) >= 20 and int(n) not in regression
                  and any(r['kind'] == '谱字' for r in p['regions']))
    if count <= 0 or len(set(regression)) != len(regression):
        raise ValueError('抽页数须为正，回归页不能重复')
    return random.Random(seed).sample(pool, count)


def tasks(page, seed):
    rows = page['regions']
    middle = [r['id'] for r in rows if r['kind'] == '谱字' and r['confidence'] == '中']
    sample = set(random.Random(seed).sample(middle, min(20, len(middle))))
    for i, row in enumerate(rows):
        if row['kind'] != '谱字':
            continue
        reasons = risks(row['candidate'])
        if (PATTERNS['蠲五'].search(row['candidate']) and i+1 < len(rows)
                and rows[i+1]['kind'] == '谱字' and rows[i+1]['candidate'] == '六'):
            reasons.append('蠲五')
        if any(PATTERNS['涓弦'].search(t) for t in [row['candidate'], *row.get('alternatives', [])]):
            reasons.append('涓弦')
        if row['confidence'] == '低':
            reasons.append('原低')
        elif '待辨' in row['candidate']:
            reasons.append('未辨')
        if row['id'] in sample:
            reasons.append('抽查')
        if reasons:
            yield row, reasons, [r['id'] for r in rows[max(0, i-1):i+2] if r is not row]


def sheet(path, image, rows):
    canvas = Image.new('RGB', (8 * 158, ((len(rows)+7)//8)*185), 'white')
    draw = ImageDraw.Draw(canvas)
    for i, row in enumerate(rows):
        x, y = i % 8 * 158, i // 8 * 185
        draw.text((x+3, y), row['id'], fill='black', font_size=16)
        crop = ImageOps.contain(image.crop(row['box']), (154, 162))
        canvas.paste(crop, (x, y+20))
    canvas.save(path)


def queue_for(book, pages, seed):
    return {r['id']: dict(original=r['candidate'], checks=flags, adjacent=near)
            for n in pages for r, flags, near in tasks(book['pages'][str(n)], seed+n)}


def retire_frames(book, pages, readings):
    for n in pages:
        page = book['pages'][str(n)]
        rows = page['regions']
        for row in rows.copy():
            vote = readings.get(row['id'])
            if not isinstance(vote, dict) or not ('mergeNext' in vote or 'blankBefore' in vote):
                continue
            merge = 'mergeNext' in vote
            i = rows.index(row) + (1 if merge else -1)
            if (page.get('reviewed') or not 0 <= i < len(rows) or 'blankBefore' in vote and merge
                    or rows[i]['id'] != vote['mergeNext' if merge else 'blankBefore']):
                raise ValueError(f"{row['id']} 停用须指定未审页相邻框")
            old = rows[i]
            if (old['id'] in readings or old.get('confirmedReading') or old.get('reviewed')
                    or not isinstance(vote.get('layoutReason'), str) or not vote['layoutReason'].strip()):
                raise ValueError(f"{old['id']} 停用须说明原栏依据，禁止停用手校或仍在识读的框")
            if merge:
                box = vote.get('recutBox')
                x,y,u,v = old['box']
                if (row['column'] != old['column'] or old['kind'] != '谱字' or row['kind'] != '谱字'
                        or not isinstance(box, list) or len(box) != 4 or any(type(a) is not int for a in box)
                        or not (box[0] <= (x+u)/2 < box[2] and box[1] <= (y+v)/2 < box[3])):
                    raise ValueError('合并仅限同栏相邻谱字，新框须覆盖两中心')
            elif old['kind'] != '小字':
                raise ValueError('空框停用仅限误标的小字')
            page.setdefault('retiredFrames', {})[old['id']] = dict(
                original=old, mergedInto=row['id'] if merge else None, reason=vote['layoutReason'])
            rows.pop(i)


def insert_missing_frames(book, pages, readings):
    for key, vote in readings.items():
        if not isinstance(vote, dict) or 'insertBefore' not in vote:
            continue
        match = re.fullmatch(r'p(\d{3})-([1-9]\d*)', key)
        if not match or int(match[1]) not in pages or not vote.get('recutGroup'):
            raise ValueError(f'{key} 补框须指定所选页和重切组')
        page = book['pages'][str(int(match[1]))]
        rows = page['regions']
        anchor = vote['insertBefore']
        i = next((j for j, row in enumerate(rows) if row['id'] == anchor), None)
        if (page.get('reviewed') or i is None or key in page.get('retiredFrames', {})
                or int(match[2]) <= max(int(r['id'].split('-')[1]) for r in rows)
                or not isinstance(readings.get(anchor), dict)
                or readings[anchor].get('recutGroup') != vote['recutGroup']
                or 'insertBefore' in readings[anchor]):
            raise ValueError(f'{key} 补框须使用新号并锚定同组原框')
        target = rows[i]
        rows.insert(i, dict(id=key, column=target['column'], kind='谱字', box=target['box'], added=True,
                            candidate='待辨', confidence='低', basis='原栏漏框，待独立裁决'))


def validate_recut_groups(groups, rows, readings):
    for first, keys in groups.items():
        start, page, i = rows[keys[0]]
        stop = rows[keys[-1]][2]
        span = [r for r in page['regions'][i:stop+1] if r['kind'] != '圈记']
        if (len(keys) < 3 or first != keys[0] or not start.get('column')
                or keys != [r['id'] for r in span]
                or any(r.get('column') != start['column'] or r['kind'] not in ('谱字', '小字')
                       for r in span)):
            raise ValueError(f'{first} 成组重切须从组首起连续覆盖同页同栏，不能跳字')
        inserted = any('insertBefore' in readings[k] for k in keys)
        first_vote = readings[first]
        if 'sectionCircleBox' in first_vote:
            mark = page['regions'][i-1]
            box = first_vote['sectionCircleBox']
            if (inserted or i < 2 or mark['kind'] != '圈记' or mark['column'] != start['column']
                    or mark.get('reviewed') or mark.get('confirmedReading')
                    or page['regions'][i-2]['kind'] != '题署'
                    or not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box)
                    or box[:3] != mark['box'][:3] or not (sum(mark['box'][1::2])/2 < box[3] < mark['box'][3])
                    or first_vote['recutBox'][1] != box[3]
                    or not first_vote['recutBox'][3] <= readings[keys[1]]['recutBox'][1]
                    <= sum(start['box'][1::2])/2 < readings[keys[1]]['recutBox'][3]):
                raise ValueError(f'{first} 段首圈记仅可收底，须保留圈心、首格原中心落在次格')
        last = readings[keys[-1]]
        if any('followingTitleBox' in readings[k] for k in keys[:-1]):
            raise ValueError(f'{first} 题署移位只允许在重切组末格')
        if 'followingTitleBox' in last:
            following = page['regions'][stop+1:stop+3]
            if (inserted or len(following) != 2 or following[0]['kind'] != '圈记'
                    or following[1]['kind'] != '题署'
                    or any(r['column'] != start['column'] or r.get('reviewed') or r.get('confirmedReading')
                           for r in following)):
                raise ValueError(f'{first} 题署移位须紧接重切组末尾圈记且未手校')
            circle, title = following
            box = last['followingTitleBox']
            if (not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box)
                    or box[::2] != title['box'][::2] or box[3] != title['box'][3]
                    or not (last['recutBox'][3] <= circle['box'][1] < circle['box'][3]
                            <= box[1] < title['box'][1])
                    or not box[1] <= sum(span[-1]['box'][1::2])/2 < title['box'][1]):
                raise ValueError(f'{first} 题署只能向上收回圈后误入末格的文字')
        for j, row in enumerate(span):
            top, bottom = readings[row['id']]['recutBox'][1::2]
            old_top, old_bottom = row['box'][1::2]
            if (('sectionCircleBox' not in first_vote and top < span[0]['box'][1] - (span[0]['box'][3]-span[0]['box'][1])/2)
                    or bottom > span[-1]['box'][3] + (span[-1]['box'][3]-span[-1]['box'][1])/2):
                raise ValueError(f'{first} 成组重切外沿不得越出首尾半格')
            if ((j == 0 and 'sectionCircleBox' not in first_vote) or (j == len(span)-1 and 'followingTitleBox' not in last)) and not top <= (old_top+old_bottom)/2 < bottom:
                raise ValueError(f'{first} 成组重切首尾须保留原中心')
            if j and top < readings[keys[j-1]]['recutBox'][3]:
                raise ValueError(f'{first} 成组重切不得重叠或逆序')
            if j and j < len(span)-1 and not inserted and not (
                    span[j-1]['box'][1] <= top and bottom <= span[j+1]['box'][3]):
                raise ValueError(f'{first} 成组重切不得越过相邻格')
            if inserted and not (span[0]['box'][1] <= top < bottom <= span[-1]['box'][3]):
                raise ValueError(f'{first} 补框不得越出原组')


def adjudication_queue(book, pages, seed, readings, frames=None):
    selected = [book['pages'][str(n)] for n in pages]
    targets = set(frames) if frames is not None else None
    if targets is not None:
        if not targets or len(targets) != len(frames):
            raise ValueError('定向补校须指定不重复的框号')
        if not all(page.get('reviewed') and any(r['id'] in targets for r in page['regions'])
                   for page in selected):
            raise ValueError('定向补校仅限已二读且包含目标框的页')
    rows = {}
    for page in selected:
        regions = page['regions']
        title_only = all(r['kind'] == '题署' for r in regions)
        for i, r in enumerate(regions):
            if (title_only or r['kind'] in ('谱字', '小字')) and (targets is None or r['id'] in targets):
                rows[r['id']] = (r, page, i)
    if targets is not None and targets != rows.keys():
        raise ValueError('定向补校框不在所选页或不是可复核类型')
    if not isinstance(readings, dict) or readings.keys() != rows.keys():
        raise ValueError('独读稿必须覆盖本批全部谱字、小字及纯题署页的题署，且不得多出框号')
    queue = queue_for(book, pages, seed)
    if targets is not None:
        queue = {k: v for k, v in queue.items() if k in targets}
    groups = {}
    for key, (row, entry, i) in rows.items():
        page = entry['regions']
        d = readings[key]
        notation = row['kind'] == '谱字' or isinstance(d, dict) and 'notationInstead' in d
        fields = ['first', 'reading'] + (['blind'] if notation else [])
        if (not isinstance(d, dict) or d.get('grade') not in ('低', '中') or
                any(not isinstance(d.get(f), str) or not d[f].strip() for f in fields + ['reason'])):
            raise ValueError(f'{key} 缺初读、二读、盲读或笔画依据')
        texts = [d[f].strip() for f in fields]
        flags = ['题署'] if row['kind'] == '题署' else []
        if (notation and i+1 < len(page) and page[i+1]['candidate'].startswith('至')
                and any(re.search(r'(?:涓六|抹挑?|[滚滾])[五七]$', t)
                        for t in [row['candidate'], *texts])):
            flags.append('滚涓复核')
        if 'notationInstead' in d:
            if (d['notationInstead'] is not True or row['kind'] != '小字' or targets is not None
                    or entry.get('reviewed') or row.get('confirmedReading') or row.get('reviewed')):
                raise ValueError(f'{key} 仅可将未审页未手校的小字纠正为谱字')
            flags.append('小字改谱字')
        if 'mergeNext' in d or 'blankBefore' in d:
            flags.append('原栏纠错')
        if targets is not None:
            flags.append('定向补校')
        if 'recutGroup' in d:
            group = d['recutGroup']
            if not isinstance(group, str) or not group or 'recutBox' not in d or targets is not None:
                raise ValueError(f'{key} 成组重切须在整批锁稿中逐框指定组首和新框')
            groups.setdefault(group, []).append(key)
            flags.append('成组重切')
        if 'sectionCircleBox' in d:
            if d.get('recutGroup') != key or i < 2:
                raise ValueError(f'{key} 段首圈记必须紧接题署并指定组首')
            mark = page[i-1]
            queue[mark['id']] = dict(original=mark['candidate'], checks=['圈记移位'],
                                     adjacent=[page[i-2]['id'],key], circleBox=d['sectionCircleBox'])
        if 'followingTitleBox' in d:
            if 'recutGroup' not in d or i+2 >= len(page):
                raise ValueError(f'{key} 题署移位须指定连续重切组')
            title = page[i+2]
            queue[title['id']] = dict(original=title['candidate'], checks=['题署移位'],
                                      adjacent=[key, page[i+1]['id']], titleBox=d['followingTitleBox'])
        if 'precedingCircleBox' in d:
            box = d['precedingCircleBox']
            if (i < 2 or 'recutGroup' not in d or page[i-1]['kind'] != '圈记'
                    or page[i-1].get('reviewed') or page[i-1].get('confirmedReading')
                    or page[i-1]['column'] != row['column']
                    or page[i-2]['id'] not in groups[d['recutGroup']][:-1]
                    or not isinstance(box, list) or len(box) != 4
                    or any(type(v) is not int for v in box)):
                raise ValueError(f'{key} 圈记须在连续重切组内且未经手校')
            circle = page[i-1]
            queue[circle['id']] = dict(original=circle['candidate'], checks=['圈记移位'],
                                       adjacent=[page[i-2]['id'], key], circleBox=box)
        if 'recutBox' in d:
            box = d['recutBox']
            if row.get('confirmedReading') or row.get('reviewed'):
                raise ValueError(f'{key} 不得重切已确认校文')
            if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box):
                raise ValueError(f'{key} 重切框须为四个整数')
            x, y, u, v = box
            width, height = entry['imageSize']
            l, t, r, b = row['box']
            if not (0 <= x < u <= width and 0 <= y < v <= height
                    and x <= (l+r)/2 < u and ('recutGroup' in d or y <= (t+b)/2 < v)
                    and (box != row['box'] or 'insertBefore' in d)):
                raise ValueError(f'{key} 重切框须在图内、保留原框中心且不同于原框')
            flags.append('重切')
            if 'precedingCircleBox' in d:
                cx, cy, cu, cv = d['precedingCircleBox']
                previous = readings[page[i-2]['id']]['recutBox']
                gap = previous[3] <= cy < cv <= y
                if d.get('cornerCircle') is True:
                    gap = (cx >= max((previous[0]+previous[2])/2, (x+u)/2)
                           and max(cu-cx, cv-cy) <= min(u-x, previous[2]-previous[0])/3
                           and cy < cv and previous[3] <= (cy+cv)/2 <= y)
                if not (max(previous[0], x) <= cx < cu <= min(previous[2], u)
                        and gap and d['precedingCircleBox'] != circle['box']):
                    raise ValueError(f'{key} 圈记必须落在重切两框之间的同栏空隙')
        if len(set(texts + [row['candidate']])) > 1:
            flags.append('异读')
        if (row['confidence'] == '低' or d['grade'] == '低' or row.get('alternatives')
                or d.get('alternatives') or any(re.search(r'[?？]|待辨', t) for t in texts)):
            flags.append('存疑')
        if flags and notation:
            for text in texts:
                flags.extend(risks(text.rstrip('?？')))
        if not flags and key not in queue:
            continue
        task = queue.setdefault(key, dict(original=row['candidate'], checks=[],
                                         adjacent=[r['id'] for r in page[max(0,i-1):i+2] if r is not row]))
        task['checks'] = list(dict.fromkeys(task['checks'] + flags))
        task['readings'] = d
    validate_recut_groups(groups, rows, readings)
    return queue


def show_hints(book, run, root, pages, ids):
    hints = hints_for(book, pages)
    (run / 'hints.json').write_text(json.dumps(hints, ensure_ascii=False, indent=2), encoding='utf8')
    targets = {r['id'] for n in pages for r in book['pages'][str(n)]['regions']}
    names = {}
    for key in dict.fromkeys(ids):
        if key not in targets:
            raise ValueError(f'不在本批：{key}')
        for name in hints['frames'].get(key, []):
            names.setdefault(name, []).append(key)
    for name, keys in names.items():
        rule = hints['rules'][name]
        print('、'.join(keys), name, rule['prompt'], rule.get('source', ''))
        examples = rule['examples']
        if not examples:
            print('本批外无可用对照')
            continue
        canvas = Image.new('RGB', (len(examples)*190, 220), 'white')
        draw = ImageDraw.Draw(canvas)
        for i, key in enumerate(examples):
            page = book['pages'][str(int(key[1:4]))]
            row = next(r for r in page['regions'] if r['id'] == key)
            with Image.open(root / f'{key[:4]}.jpg') as im:
                if list(im.size) != page['imageSize']:
                    raise ValueError(f'{key} 例图尺寸不符')
                crop = ImageOps.contain(im.crop(row['box']), (186, 192))
            canvas.paste(crop, (i*190, 24))
            draw.text((i*190, 0), key, fill='black', font_size=16)
        path = run / f'hint-{name}.png'
        canvas.save(path)
        print(path, '、'.join(examples))
    if not names:
        print('未命中专项提示，仍须按原图复核')


def peer_sheets(output, groups):
    peers = {}
    for kind, entries in groups.items():
        if not entries:
            continue
        keys = list(entries)
        images = [entries[k][1] for k in keys]
        matrix = np.stack([vectors(im) for im in images]) if len(keys) > 1 else None
        pages = np.array([k.split('-')[0] for k in keys])
        for start in range(0, len(keys), 24):
            name = f'peers-{kind}-{start//24+1}.png'
            batch = keys[start:start+24]
            canvas = Image.new('RGB', (1440, 210*((len(batch)+2)//3)), 'white')
            draw = ImageDraw.Draw(canvas)
            if matrix is not None:
                scores = matrix[start:start+24].transpose(1, 0, 2) @ matrix.transpose(1, 2, 0)
            for j, key in enumerate(batch):
                i = start+j
                other = np.flatnonzero(pages != pages[i])
                if not len(other):
                    other = np.flatnonzero(np.arange(len(keys)) != i)
                row = dict(sheet=name, group=j+1, box=entries[key][0], whole=None, head=None)
                peers[key] = row
                indices = [i]
                if matrix is not None:
                    for field, score in zip(('whole', 'head'), scores[:, j]):
                        near = other[score[other].argmax()]
                        row[field] = keys[near]
                        indices.append(near)
                x, y = j%3*480, j//3*210
                for col, index in enumerate(indices):
                    left = x+col*155
                    draw.text((left, y), f'{"QWH"[col]} {keys[index]}', fill='blue' if not col else 'black')
                    canvas.paste(ImageOps.contain(images[index], (150, 188)), (left, y+17))
            canvas.save(output/name)
    (output/'peers.json').write_text(json.dumps(peers, ensure_ascii=False, indent=2), encoding='utf8')


def prepare(book, root, output, pages, seed, readings=None, frames=None):
    queue = (queue_for(book, pages, seed) if readings is None
             else adjudication_queue(book, pages, seed, readings, frames))
    output.mkdir(parents=True)
    groups = {'谱字': {}, '小字': {}}
    for n in pages:
        page = book['pages'][str(n)]
        regions = [r | {'box': queue[r['id']]['titleBox']} if 'titleBox' in queue.get(r['id'], {})
                   else r | {'box': queue[r['id']]['circleBox']} if 'circleBox' in queue.get(r['id'], {})
                   else r | {'box': readings[r['id']]['recutBox']}
                   if readings and 'recutBox' in readings.get(r['id'], {}) else r
                   for r in page['regions']]
        items = [r for r in regions if r['id'] in queue]
        if not items:
            raise ValueError(f'第 {n} 页无复核项')
        with Image.open(root / f'p{n:03}.jpg') as im:
            if list(im.size) != page['imageSize']:
                raise ValueError(f'第 {n} 页尺寸不符')
            sheet(output / f'{n}.png', im, items)
            if readings and not frames:
                for r in regions:
                    if r['id'] in readings and r['kind'] in groups:
                        kind = '谱字' if readings[r['id']].get('notationInstead') else r['kind']
                        groups[kind][r['id']] = (r['box'], im.crop(r['box']))
            context = {key for row in items if {'至涓', '蠲五', '重切'} & set(queue[row['id']]['checks'])
                       for key in [row['id'], *queue[row['id']]['adjacent']]}
            if context:
                sheet(output / f'{n}-context.png', im, [r for r in regions if r['id'] in context])
    if readings and not frames:
        peer_sheets(output, groups)
    criteria = {name: rule['prompt'] for name, rule in CHECKS.items()}
    (output / 'criteria.json').write_text(json.dumps(criteria, ensure_ascii=False, indent=2), encoding='utf8')
    return queue


def review(book, queue, decisions):
    frames = {r['id']: r for p in book['pages'].values() for r in p['regions']}
    if decisions.keys() != queue.keys():
        raise ValueError(f'缺审或多余框号：{sorted(decisions.keys() ^ queue.keys())}')
    updates, report = [], {}
    for key, task in queue.items():
        row, d = frames[key], decisions[key]
        text, grade, why = d['reading'], d['grade'], d['reason']
        notation = row['kind'] == '谱字' or '小字改谱字' in task['checks']
        protected = row.get('confirmedReading') or row.get('reviewed')
        if 'circleBox' in task or 'titleBox' in task:
            kind = '圈记' if 'circleBox' in task else '题署'
            if (protected or row['kind'] != kind or text != row['candidate']
                    or grade != row['confidence'] or d.get('seen') is not True
                    or not isinstance(why, str) or not why.strip() or why == row.get('basis')):
                raise ValueError(f'{key} {kind}移位须独立核对且仅改坐标')
            updates.append((row, d))
            continue
        if (not isinstance(why, str) or not why.strip() or grade not in (('高', '中', '低') if protected else ('低', '中'))
                or not isinstance(text, str) or not text.strip()
                or (notation and not protected and not re.fullmatch(r'[\u3400-\u9fff\U00020000-\U000323af〇]+', text))
                or d.get('seen') is not True or row['candidate'] != task['original']):
            raise ValueError(f'{key} 缺原图复核、有效释读或笔画理由')
        alternatives = d.get('alternatives', [])
        if not isinstance(alternatives, list) or any(
                not isinstance(a, str) or not a.strip() or a == text for a in alternatives):
            raise ValueError(f'{key} 备读须为非空字符串列表，且不得包含首选')
        if 'readings' in task:
            contested = {'异读', '存疑', '重切', '定向补校'} & set(task['checks']) or text != row['candidate']
            if contested and why.strip() in {
                    task['readings']['reason'].strip(), row.get('basis', '').strip(), '待补', '同上', '沿用原读'}:
                raise ValueError(f'{key} 需独立裁决，不能沿用旧稿或读者的理由')
            if text != row['candidate'] and '异读' not in task['checks']:
                ref = frames.get(d.get('contrast'))
                if not ref or ref is row or ref['kind'] != row['kind']:
                    raise ValueError(f'{key} 推翻一致项必须提供同类反例框号 contrast')
        if protected and (text != row['candidate'] or grade != row['confidence']):
            raise ValueError(f'{key} 不得覆盖已确认校文')
        flags = set(task['checks']) | (set(risks(text)) if notation else set())
        if notation and not protected:
            votes = task.get('readings', {})
            forms = [text, row['candidate'], *(votes.get(f, '') for f in ('first', 'reading', 'blind'))]
            endings = {m[1] for t in forms if (m := re.search(r'[历歷](六?五)[?？]?$', t))}
            if len(endings) == 2 and not ('六' in why and '五' in why and re.search('分脚|两斜|双脚', why)):
                raise ValueError(f'{key} 历五与历六五须核对五上有无六的分脚')
            if '拨剌与撮' in flags and not (re.search('癶|交斜', why) and '早' in why):
                raise ValueError(f'{key} 须说明拨剌的癶与撮的早形区别')
        if notation and not protected and any(PATTERNS['齐蠲'].search(t) for t in [text, *alternatives]):
            ref = frames.get(d.get('contrast'))
            if (not ref or ref is row or ref['kind'] != '谱字' or '蠲' not in why
                    or not d.get('source', '').strip()):
                raise ValueError(f'{key} 齐后直接接弦号须说明与蠲的区别，提供对照 contrast 和出处 source')
        if notation and not protected and any(PATTERNS['散绰复核'].search(t) for t in [text, *alternatives]):
            ref = frames.get(d.get('contrast'))
            if (not ref or ref is row or ref['kind'] != '谱字' or not d.get('source', '').strip()
                    or '竖' not in why or '横' not in why):
                raise ValueError(f'{key} 散绰须另证独立竖横、同版对照 contrast 和奏法出处 source')
        if '十二十三' in flags:
            ref = frames.get(d.get('contrast'))
            if (not ref or ref is row or ref['kind'] != '谱字'
                    or not re.search('横', why) or not re.search('勹|钩|勾', why)):
                raise ValueError(f'{key} 十二十三须另列谱字对照 contrast，说明徽数横画与勹顶的分界')
        if {'跪旁徽位', '抹绰叠写'} & flags:
            ref = frames.get(d.get('contrast'))
            if not ref or ref is row or ref['kind'] != '谱字':
                raise ValueError(f'{key} 需另列同版谱字对照 contrast，核足旁徽位或抹绰层次')
        if '就与指徽' in flags:
            head = d.get('head')
            if (head not in ('独体', '分列', '未辨') or
                    (head == '未辨' and grade != '低') or
                    (head == '分列' and text.startswith('就')) or
                    (head == '独体' and text.startswith(('大七', '大九')))):
                raise ValueError(f'{key} 就与指徽须独立记录上部独体、分列或未辨，未辨只能低')
        if notation and PATTERNS['九上'].search(text):
            strokes = d.get('aboveNine')
            if (strokes not in ('两斜', '无', '未辨') or
                    (strokes == '未辨' and grade != '低') or
                    (strokes != '未辨' and (strokes == '两斜') != (text[1] == '八'))):
                raise ValueError(f'{key} 九上须独立记录两斜、无或未辨，未辨只能低')
        if '勾打' in flags:
            shape = d.get('hook')
            stroke = HOOK.search(text)
            if (shape not in ('丁', '勹', '未辨', '非单拨') or
                    (shape == '未辨' and grade != '低') or
                    (stroke and shape != '未辨' and shape != {'打': '丁', '勾': '勹'}[stroke[0][0]])):
                raise ValueError(f'{key} 勾打须独立记录丁、勹、非单拨或未辨，核对动作，未辨只能低')
        if '密横绰' in flags:
            ref = frames.get(d.get('contrast'))
            if not ref or ref is row or ref['kind'] != '谱字' or not re.search('[竖豎]', why):
                raise ValueError(f'{key} 密横绰须另列同版谱字对照 contrast 并说明中间短竖有无及归属')
        if {'绰按', '绰位', '密横绰'} & flags and not re.search('[绰綽卓]', why):
            raise ValueError(f'{key} 需说明中间附笔与绰的区别，参59-49、59-69、35-125与35-15')
        if notation and not protected and any('爪' in t for t in [text, *alternatives]):
            raise ValueError(f'{key} 爪形只记在依据，核对掐拂历、掐撮或掐起，未定留待辨')
        if notation and not protected and PATTERNS['拂顶散记'].search(text):
            ref = frames.get(d.get('contrast'))
            if (not ref or ref is row or ref['kind'] != '谱字'
                    or not all(c in why for c in '散横折')):
                raise ValueError(f'{key} 拂顶散记须对照另一谱字，说明散横与弗首折的分界')
        if '连涓' in flags and re.search('[连連][涓历歷]|拂[至历歷]', text + ' ' + row['candidate']):
            if not re.search('双竖|两竖|单竖|一竖|中竖|贯竖不清', why) or not re.search('車|车|弗', why):
                raise ValueError(f'{key} 须说明車与弗的贯竖数及折笔区别')
        if notation and re.search(r'[长長][滚滾]|散焦|合同', text):
            raise ValueError(f'{key} 请核对长锁（9-82、26-151）或轮与弦号（30-235）；未能确定请记待辨')
        if grade == '中' and ('待辨' in text or (
                notation and '词表外' in risks(text) and not d.get('source', '').strip())):
            raise ValueError(f'{key} 未辨或词表外无出处，只能待核')
        if '历擘' in flags:
            if d.get('li') == d.get('bo'):
                raise ValueError(f'{key} 需两个不同的历、擘对照框')
            for field, pattern in [('li', '[历歷]'), ('bo', '擘')]:
                ref = frames.get(d.get(field))
                if (not ref or ref is row or ref['kind'] != '谱字'
                        or ref['confidence'] == '低' or not re.search(pattern, ref['candidate'])):
                    raise ValueError(f'{key} 缺历、擘正反例')
        if '急历' in flags and not re.search('[急刍]', why):
            raise ValueError(f'{key} 须说明刍形急记与勾包弦的区别')
        if '滚涓复核' in flags and not ('厶' in why and re.search('分脚|两斜|双斜', why)):
            raise ValueError(f'{key} 滚涓须核对分脚与厶的上下次序')
        if {'至涓', '蠲五', '急历', '滚涓复核'} & flags and (d.get('context') != task['adjacent']
                              or (grade == '中' and not task['adjacent'])):
            raise ValueError(f'{key} 缺相邻框核对')
        stats = report.setdefault(key.split('-')[0], Counter())
        stats['复核'] += 1
        if grade != row['confidence']:
            stats[f"{row['confidence']}转{grade}"] += 1
        if text != row['candidate']:
            stats['改读'] += 1
        if '抽查' in flags:
            stats['原中抽查'] += 1
            if grade == '低':
                stats['抽查未决'] += 1
            elif text != row['candidate']:
                stats['抽查改读仍中'] += 1
        updates.append((row, d))
    for row, d in updates:
        task = queue[row['id']]
        if 'circleBox' in task or 'titleBox' in task:
            row['box'] = task['circleBox'] if 'circleBox' in task else task['titleBox']
            continue
        if row.get('confirmedReading') or row.get('reviewed'):
            continue
        if '小字改谱字' in task['checks']:
            row['kind'] = '谱字'
        row.update(candidate=d['reading'], confidence=d['grade'], basis=d['reason'])
        if '重切' in queue[row['id']]['checks']:
            row['box'] = queue[row['id']]['readings']['recutBox']
        if 'alternatives' in d:
            row['alternatives'] = d['alternatives']
        elif row.get('alternatives') and d['reading'] in row['alternatives']:
            row['alternatives'].remove(d['reading'])
        row.pop('confidenceScore', None)
    return report


def counts(book, pages):
    return {n: dict(Counter(r['confidence'] for r in book['pages'][str(n)]['regions']
                            if r['kind'] == '谱字')) for n in pages}


def map_skipped_draft(book, draft, version):
    """Keep the published readings while making both intervening restore steps explicit."""
    if book['sha256'] != draft['sha256'] or book['pages'].keys() != draft['pages'].keys():
        raise ValueError('草稿谱本或页码不一致')
    for n, page in book['pages'].items():
        for row, other in zip(page['regions'], draft['pages'][n]['regions'], strict=True):
            if row['id'] != other['id'] or row['kind'] != other['kind']:
                raise ValueError(f'草稿框不一致：{row["id"]}')
            original = row.get(f'previousV{version-1}', row['candidate'])
            if other['candidate'] != row['candidate']:
                row[f'previousV{version}'] = other['candidate']
            if original != other['candidate']:
                row[f'previousV{version-1}'] = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('--root', type=Path, default=ROOT / 'output/sqmp')
    parser.add_argument('--seed', type=int, default=20261224)
    parser.add_argument('--count', type=int, default=3)
    parser.add_argument('--regression', type=int, nargs='*', default=[154])
    parser.add_argument('--pages', type=int, nargs='+', help='指定批次，不另抽页或追加回归页')
    parser.add_argument('--frames', nargs='+', help='仅对已二读页定向补校，逐框提供原锁稿与裁决')
    parser.add_argument('--readings', type=Path, help='本批按原 ID 对齐的整页及盲读锁稿')
    parser.add_argument('--publish', action='store_true', help='裁决通过后另存下一版基线，不切换首页')
    parser.add_argument('--skip-draft', type=int, help='跳过紧邻的未上线草稿版本号，仅为其保留恢复映射')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--decisions', type=Path)
    action.add_argument('--hints', nargs='+', metavar='ID', help='仅实验：锁读后按旧读匹配规则和异页例图')
    args = parser.parse_args()
    if args.frames and (not args.pages or not args.readings or args.hints):
        parser.error('定向补校须显式传 --pages、--readings，不使用动态提示')
    raw = args.baseline.read_bytes()
    book = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    manifest = args.run / 'queue.json'
    if args.decisions and not args.readings:
        parser.error('提交裁决必须传 --readings；仅看图用的抽查清单不能交付')
    if args.publish and (not args.decisions or not args.pages):
        parser.error('发布需同时提供 --pages、--readings 和 --decisions')
    if args.skip_draft is not None and not args.publish:
        parser.error('--skip-draft 仅用于发布')
    readings = None
    if args.readings:
        locked = args.readings.read_bytes()
        readings = json.loads(locked)
        stamp = hashlib.sha256(locked).hexdigest()
        if isinstance(readings, dict) and any(isinstance(v, dict) and
                ('insertBefore' in v or 'mergeNext' in v or 'blankBefore' in v) for v in readings.values()):
            if not args.pages or args.frames or args.skip_draft:
                parser.error('补框只允许整批显式页且不得跳版')
            retire_frames(book, args.pages, readings)
            insert_missing_frames(book, args.pages, readings)
    if args.hints:
        data = json.loads(manifest.read_bytes())
        if data['sha256'] != digest:
            raise ValueError('基线摘要不一致')
        show_hints(book, args.run, args.root, data['sample'] + data['regression'], args.hints)
        return
    if args.decisions is None:
        sample = args.pages or select(book, args.seed, args.count, args.regression)
        regression = [] if args.pages else args.regression
        pages = sample + regression
        minimum = 1 if args.frames else 20
        if len(pages) != len(set(pages)) or any(n < minimum or str(n) not in book['pages'] for n in pages):
            raise ValueError('批次页须唯一且在新稿范围内')
        queue = prepare(book, args.root, args.run, pages, args.seed, readings, args.frames)
        data = dict(sha256=digest, seed=args.seed, sample=sample, regression=regression,
                    before=counts(book, pages), queue=queue)
        if args.readings:
            data['readingsSha256'] = stamp
        if args.frames:
            data['frames'] = args.frames
        manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
        print(sample, '回归', regression, '复核框数', len(queue))
        return
    data = json.loads(manifest.read_bytes())
    pages = data['sample'] + data['regression']
    if args.pages and pages != args.pages:
        raise ValueError('指定页与锁稿批次不一致')
    if data.get('readingsSha256') != stamp:
        raise ValueError('独读锁稿缺失或已改变')
    if data.get('frames') != args.frames:
        raise ValueError('定向补校框号与锁稿不一致')
    expected = adjudication_queue(book, pages, data['seed'], readings, args.frames)
    if not expected or digest != data['sha256'] or expected != data['queue']:
        raise ValueError('基线或复核清单不一致')
    decisions = json.loads(args.decisions.read_bytes())
    stats = review(book, expected, decisions)
    if args.publish:
        match = re.fullmatch(r'sqmp-v([1-9]\d*)\.json', args.baseline.name)
        if not match or data['regression']:
            raise ValueError('只允许按显式页批从版本基线另存')
        version = int(match[1])
        target = args.baseline.with_name(f'sqmp-v{version+1}.json')
        for n in pages:
            book['pages'][str(n)]['reviewed'] = True
            for row in book['pages'][str(n)]['regions']:
                task = expected.get(row['id'])
                if 'insertBefore' in readings.get(row['id'], {}):
                    row['addedIn'] = version + 1
                elif task and row['candidate'] != task['original']:
                    row[f'previousV{version}'] = task['original']
                    row.setdefault('previous', task['original'])
        if args.skip_draft is not None:
            if args.skip_draft != version + 1:
                raise ValueError('只允许跳过紧邻的草稿版本')
            map_skipped_draft(book, json.loads(target.read_bytes()), args.skip_draft)
            target = args.baseline.with_name(f'sqmp-v{version+2}.json')
        if target.exists():
            raise FileExistsError(target)
        evidence = {k: {**reading, 'decision': decisions.get(k, {})} for k, reading in readings.items()}
        references = [int(n) for n, page in book['pages'].items() if page.get('reviewed')]
        rescore(book, args.root, references, evidence, args.run / 'scores.tsv', targets=set(readings))
    after = counts(book, pages)
    with (args.run / 'reviewed.json').open('x', encoding='utf8') as f:
        json.dump(book, f, ensure_ascii=False, separators=(',', ':'))
    report = dict(sample=data['sample'], regression=data['regression'], before=data['before'],
                  after=after, stats=stats)
    if args.frames:
        report['frames'] = args.frames
    (args.run / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    if args.publish:
        with target.open('xb') as out:
            out.write((args.run / 'reviewed.json').read_bytes())
        print('另存基线', target)
    print('原始', data['before'], '复核后', after)


if __name__ == '__main__':
    main()
