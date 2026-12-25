# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
"""Prepare original-image checks, then apply a complete review to a separate book draft."""
import argparse
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


ROOT = Path(__file__).resolve().parents[1]
RULES = json.loads((ROOT / 'data/knowledge/components.json').read_bytes())
WORDS = set(RULES['roles']['action']) | set(RULES['compound']) | {
    '歷', '至', '涓', '拂', '滚', '滾', '拶对', '蠲', '带', '長鎖', '长锁', '锁', '鎖',
    '散', '就', '绰', '綽', '注', '外', '半', '上', '下', '分', '徽', '待辨',
    *RULES['roles']['finger'], *'一二三四五六七八九十',
}
KNOWN = re.compile('(?:' + '|'.join(sorted(WORDS, key=len, reverse=True)) + ')++')
CHECKS = json.loads((ROOT / 'data/knowledge/sqmp-rules.json').read_bytes())
PATTERNS = {name: re.compile(rule['pattern']) for name, rule in CHECKS.items()}
HOOK = PATTERNS['勾打']


def risks(text):
    result = [name for name, rule in CHECKS.items() if rule.get('gate') and PATTERNS[name].search(text)]
    if not KNOWN.fullmatch(text):
        result.append('词表外')
    return result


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


def adjudication_queue(book, pages, seed, readings):
    selected = [book['pages'][str(n)]['regions'] for n in pages]
    rows = {r['id']: (r, page, i) for page in selected
            for i, r in enumerate(page) if r['kind'] in ('谱字', '小字')}
    if not isinstance(readings, dict) or readings.keys() != rows.keys():
        raise ValueError('独读稿必须覆盖本批全部谱字、小字，且不得多出框号')
    queue = queue_for(book, pages, seed)
    for key, (row, page, i) in rows.items():
        d = readings[key]
        notation = row['kind'] == '谱字'
        fields = ['first', 'reading'] + (['blind'] if notation else [])
        if (not isinstance(d, dict) or d.get('grade') not in ('低', '中') or
                any(not isinstance(d.get(f), str) or not d[f].strip() for f in fields + ['reason'])):
            raise ValueError(f'{key} 缺初读、二读、盲读或笔画依据')
        texts = [d[f].strip() for f in fields]
        flags = []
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


def prepare(book, root, output, pages, seed, readings=None):
    queue = (queue_for(book, pages, seed) if readings is None
             else adjudication_queue(book, pages, seed, readings))
    output.mkdir(parents=True)
    for n in pages:
        page = book['pages'][str(n)]
        items = [r for r in page['regions'] if r['id'] in queue]
        if not items:
            raise ValueError(f'第 {n} 页无复核项')
        with Image.open(root / f'p{n:03}.jpg') as im:
            if list(im.size) != page['imageSize']:
                raise ValueError(f'第 {n} 页尺寸不符')
            sheet(output / f'{n}.png', im, items)
            context = {key for row in items if {'至涓', '蠲五'} & set(queue[row['id']]['checks'])
                       for key in [row['id'], *queue[row['id']]['adjacent']]}
            if context:
                sheet(output / f'{n}-context.png', im, [r for r in page['regions'] if r['id'] in context])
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
        notation = row['kind'] == '谱字'
        protected = row.get('confirmedReading') or row.get('reviewed')
        if (not isinstance(why, str) or not why.strip() or grade not in (('高', '中', '低') if protected else ('低', '中'))
                or not isinstance(text, str) or not text.strip()
                or (notation and not re.fullmatch(r'[\u3400-\u9fff\U00020000-\U000323af〇]+', text))
                or d.get('seen') is not True or row['candidate'] != task['original']):
            raise ValueError(f'{key} 缺原图复核、有效释读或笔画理由')
        if 'readings' in task:
            contested = {'异读', '存疑'} & set(task['checks']) or text != row['candidate']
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
        if '就与指徽' in flags:
            head = d.get('head')
            if (head not in ('独体', '分列', '未辨') or
                    (head == '未辨' and grade != '低') or
                    (head == '分列' and text.startswith('就')) or
                    (head == '独体' and text.startswith(('大七', '大九')))):
                raise ValueError(f'{key} 就与指徽须独立记录上部独体、分列或未辨，未辨只能低')
        if '勾打' in flags:
            shape = d.get('hook')
            stroke = HOOK.search(text)
            if (shape not in ('丁', '勹', '未辨') or
                    (shape == '未辨' and grade != '低') or
                    (stroke and shape != '未辨' and shape != {'打': '丁', '勾': '勹'}[stroke[0][0]])):
                raise ValueError(f'{key} 勾打须独立记录丁、勹或未辨，核对动作，未辨只能低')
        if {'绰按', '绰位'} & flags and not re.search('[绰綽卓]', why):
            raise ValueError(f'{key} 需说明中间附笔与绰的区别，参59-49、59-69、35-125与35-15')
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
        if {'至涓', '蠲五'} & flags and (d.get('context') != task['adjacent']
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
        if row.get('confirmedReading') or row.get('reviewed'):
            continue
        row.update(candidate=d['reading'], confidence=d['grade'], basis=d['reason'])
        if row.get('alternatives') and d['reading'] in row['alternatives']:
            row['alternatives'].remove(d['reading'])
        row.pop('confidenceScore', None)
    return report


def counts(book, pages):
    return {n: dict(Counter(r['confidence'] for r in book['pages'][str(n)]['regions']
                            if r['kind'] == '谱字')) for n in pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('--root', type=Path, default=ROOT / 'output/sqmp')
    parser.add_argument('--seed', type=int, default=20261224)
    parser.add_argument('--count', type=int, default=3)
    parser.add_argument('--regression', type=int, nargs='*', default=[154])
    parser.add_argument('--pages', type=int, nargs='+', help='指定批次，不另抽页或追加回归页')
    parser.add_argument('--readings', type=Path, help='本批按原 ID 对齐的整页及盲读锁稿')
    parser.add_argument('--publish', action='store_true', help='裁决通过后另存下一版基线，不切换首页')
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--decisions', type=Path)
    action.add_argument('--hints', nargs='+', metavar='ID', help='仅实验：锁读后按旧读匹配规则和异页例图')
    args = parser.parse_args()
    raw = args.baseline.read_bytes()
    book = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    manifest = args.run / 'queue.json'
    if args.decisions and not args.readings:
        parser.error('提交裁决必须传 --readings；仅看图用的抽查清单不能交付')
    if args.publish and (not args.decisions or not args.pages):
        parser.error('发布需同时提供 --pages、--readings 和 --decisions')
    readings = None
    if args.readings:
        locked = args.readings.read_bytes()
        readings = json.loads(locked)
        stamp = hashlib.sha256(locked).hexdigest()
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
        if len(pages) != len(set(pages)) or any(n < 20 or str(n) not in book['pages'] for n in pages):
            raise ValueError('批次页须唯一且在新稿范围内')
        queue = prepare(book, args.root, args.run, pages, args.seed, readings)
        data = dict(sha256=digest, seed=args.seed, sample=sample, regression=regression,
                    before=counts(book, pages), queue=queue)
        if args.readings:
            data['readingsSha256'] = stamp
        manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
        print(sample, '回归', regression, '复核框数', len(queue))
        return
    data = json.loads(manifest.read_bytes())
    pages = data['sample'] + data['regression']
    if args.pages and pages != args.pages:
        raise ValueError('指定页与锁稿批次不一致')
    if data.get('readingsSha256') != stamp:
        raise ValueError('独读锁稿缺失或已改变')
    expected = adjudication_queue(book, pages, data['seed'], readings)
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
            for row in book['pages'][str(n)]['regions']:
                task = expected.get(row['id'])
                if task and row['candidate'] != task['original']:
                    row[f'previousV{version}'] = task['original']
                    row.setdefault('previous', task['original'])
        if target.exists():
            raise FileExistsError(target)
    after = counts(book, pages)
    with (args.run / 'reviewed.json').open('x', encoding='utf8') as f:
        json.dump(book, f, ensure_ascii=False, separators=(',', ':'))
    report = dict(sample=data['sample'], regression=data['regression'], before=data['before'],
                  after=after, stats=stats)
    (args.run / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    if args.publish:
        with target.open('xb') as out:
            out.write((args.run / 'reviewed.json').read_bytes())
        print('另存基线', target)
    print('原始', data['before'], '复核后', after)


if __name__ == '__main__':
    main()
