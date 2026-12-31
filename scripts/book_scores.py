# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Score an offline book baseline using same-edition visual neighbours."""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin.visual_index import vectors
from src.guqin.editions import frame_crop
from scripts.book_rules import CHECKS, PATTERNS, HOOK, risks


def assessment(row, evidence, whole, head):
    """Rank review priority, not probability. No quota and no prior grade as input."""
    text = row['candidate']
    basis = row['basis']
    d = evidence.get('decision', {})
    if not (d.get('seen') and d.get('reading') == text and d.get('reason') == basis):
        d = {}
    page = evidence.get('reading')
    blind = evidence.get('blind')
    first = evidence.get('first')
    score = .32 + .29 * whole + .10 * head
    score += .10 * (page == text) + .05 * (first == text) + .14 * (blind == text) + .09 * bool(d)
    reasons = []
    if page and page != text:
        score -= .04 if d else .10
        reasons.append('二读分歧')
    if blind and blind != text:
        score -= .04 if d else .12
        reasons.append('盲读分歧')
    if row.get('alternatives'):
        reasons.append('有备读')
        score -= .13
    if row.get('reference') and row['reference'] != text:
        reasons.append('校本分歧')
        score -= .12
    if (re.search('待辨|未辨|[？?]', text) or re.search('未决|未定|难辨|待核|存疑|未清|不清|仍疑|未释|错位', basis)
            or any(d.get(f) == '未辨' for f in ('aboveNine','hook','head'))):
        reasons.append('未决')
        score *= .30
    if re.search('残|疑|淡|断|破|漫漶|漫失|褪墨|暂读|不全|另核|未明|欠清|模糊|墨污|粘', basis):
        reasons.append('笔画存疑')
        score -= .09
    if d.get('grade') == '低':
        reasons.append('裁决存疑')
    if row['kind'] == '谱字':
        flags = set(risks(text))
        if '词表外' in flags and not d.get('source'):
            reasons.append('缺出处')
        if '九上' in flags and d.get('aboveNine') != ('两斜' if text[1] == '八' else '无'):
            reasons.append('九上待核')
        if '就与指徽' in flags and d.get('head') != ('独体' if text.startswith('就') else '分列'):
            reasons.append('指形待核')
        hook = HOOK.search(text)
        if hook and d.get('hook') != {'勾':'勹', '打':'丁'}[hook[0][0]]:
            reasons.append('勾打待核')
        if '历擘' in flags and not (d.get('li') and d.get('bo')):
            reasons.append('历擘待核')
        if '至涓' in flags and not d.get('context'):
            reasons.append('范围待核')
        if re.search('撮|跪|抹剔|合剔|全扶剔|爪|拂历|滚拂|轮拂', text) and not d.get('contrast'):
            reasons.append('复合待核')
        if flags & {'绰按', '撮支漏动作'} or '爪' in text:
            reasons.append('疑漏件')
            score *= .31
    if row['kind'] == '小字' and re.search('才|从丁|[今犭爪]', text):
        reasons.append('夹注待核')
    if '初稿' in basis and not (blind == page == text and whole >= .42):
        reasons.append('缺笔画依据')
    if whole < .17 and not (whole > 0 and head >= .4 and d and blind == page == text):
        reasons.append('近形不足')
    if not blind and whole < .42:
        reasons.append('缺独立旁证')
    if not (page == text or blind == text or d or whole > .78 and head > .65):
        reasons.append('独读不足')
    if reasons and score > .54:
        score = .54 + (score - .54) * .21
    score = round(max(.01, min(.99, score)), 5)
    return ('低' if score < 1/3 else '中' if score < 2/3 else '高'), score, reasons


def rescore(book, root, pages, evidence, audit, *, targets=None):
    groups = defaultdict(list)
    kinds = {'谱字', '小字'}
    if targets is not None:
        kinds &= {r['kind'] for page in book['pages'].values() for r in page['regions'] if r['id'] in targets}
    for n in pages:
        page = book['pages'][str(n)]
        if not page.get('reviewed') and page['regions']:
            raise ValueError(f'第 {n} 页尚未二读')
        if not any(r['kind'] in kinds for r in page['regions']):
            continue
        with Image.open(root / f'p{n:03}.jpg') as image:
            if list(image.size) != page['imageSize']:
                raise ValueError(f'第 {n} 页原图尺寸不符')
            for i, row in enumerate(page['regions']):
                if row['kind'] not in kinds:
                    continue
                k = row['id']
                if targets is not None and k not in targets:
                    groups[row['kind']].append((n, row, vectors(frame_crop(image, row)), []))
                    continue
                if k not in evidence:
                    raise ValueError(f'{k} 无证据记录，缺失历史须显式标记为空对象')
                next_row = page['regions'][i+1:i+2]
                hits = []
                for name, rule in CHECKS.items():
                    if rule['kind'] != row['kind']:
                        continue
                    if name == '蠲五' and not (next_row and next_row[0]['kind'] == '谱字' and next_row[0]['candidate'] == '六'):
                        continue
                    if any(PATTERNS[name].search(t) for t in [row['candidate'], *row.get('alternatives', [])]):
                        hits.append(name)
                groups[row['kind']].append((n, row, vectors(frame_crop(image, row)), hits))

    with audit.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream, delimiter='\t')
        writer.writerow('页 框号 类别 首选 原级 新级 分数 规则命中 保留原因 初读 二读 盲读 裁决 整字近邻 上部近邻'.split())
        for kind, items in groups.items():
            matrix = np.stack([x[2] for x in items]).transpose(1, 0, 2)
            heads = [re.sub('[勾打抹挑剔摘擘托历歷撮][一二三四五六七]+$', '', x[1]['candidate'])
                     if kind == '谱字' else x[1]['candidate'] for x in items]
            numbers = np.array([x[0] for x in items])
            selected = [i for i, (_, row, _, _) in enumerate(items)
                        if targets is None or row['id'] in targets]
            for start in range(0, len(selected), 128):
                batch = selected[start:start+128]
                scores = matrix[:, batch] @ matrix.transpose(0, 2, 1)
                for j, index in enumerate(batch):
                    n, row, _, hits = items[index]
                    k = row['id']
                    ev = evidence[k]
                    text = row['candidate']
                    support, peers = [], []
                    for part, sim in enumerate(scores[:, j]):
                        sim[numbers == n] = -1
                        indices = np.argsort(-sim, kind='stable')[:3]
                        near = [i for i in indices if sim[i] > 0]
                        peers.append('、'.join(items[i][1]['id'] for i in near))
                        # A different string can still support the same finger and position.
                        support.append(sum(float(sim[i]) for i in near if items[i][1]['candidate'] == text
                                           or (part and heads[i] and heads[i] == heads[index])) / 3)
                    old = row['confidence']
                    if row.get('confirmedReading') or row.get('reviewed'):
                        reasons = ['手校保护']
                    else:
                        grade, score, reasons = assessment(row, ev, *support)
                        row.update(confidence=grade, confidenceScore=score)
                    writer.writerow([n, k, kind, text, old, row['confidence'], row.get('confidenceScore',''),
                                     '、'.join(hits), '、'.join(reasons), ev.get('first'), ev.get('reading'),
                                     ev.get('blind'), ev.get('decision', {}).get('reason'), *peers])


def _within_grade(row, votes):
    if '？' in row['candidate'] or '?' in row['candidate']:
        votes.append(-1)
    support = sum(votes) / (1 + len(votes))
    grade = ('低', '中', '高').index(row['confidence'])
    return round((grade + (1 + support) / 2) / 3, 5)


def score_book(book, root):
    groups = defaultdict(list)
    deskewed = book.get('coordinates') == 'deskewed-webp-pixel-xyxy-exclusive'
    for number, page in book['pages'].items():
        source = root / f'p{int(number):03}.jpg'
        if deskewed or 'source' in page:
            if page.get('source') != f'p{int(number):03}.webp':
                raise ValueError(f'第 {number} 页校斜图 source 不符')
            data = (root / page['source']).read_bytes()
            if hashlib.sha256(data).hexdigest() != page.get('sha256'):
                raise ValueError(f'第 {number} 页校斜图 sha256 不符')
            source = io.BytesIO(data)
        with Image.open(source) as image:
            if list(image.size) != page['imageSize']:
                raise ValueError(f'第 {number} 页原图尺寸不符')
            for row in page['regions']:
                label = row['candidate'].translate(str.maketrans('踢', '剔', '·？? '))
                crop = frame_crop(image, row)
                if row['kind'] == '圈记' and crop.convert('L').getextrema()[0] >= 150:
                    # No ink at the visual index threshold: neither give nor receive votes.
                    if not row.get('confirmedReading'):
                        row['confidenceScore'] = _within_grade(row, [])
                    continue
                feature = vectors(crop)[0]
                groups[row['kind']].append((row, label, feature))

    for items in groups.values():
        features = np.stack([feature for _, _, feature in items])
        for i, (row, label, feature) in enumerate(items):
            if row.get('confirmedReading'):
                continue
            similarity = np.clip(features @ feature, 0, 1)
            # Stay inside the original grade. Similar shapes with different
            # readings lower the score; absence of evidence is neutral.
            neighbours = np.argsort(-similarity, kind='stable')
            votes = [float(similarity[j]) * (1 if label == items[j][1] else -1)
                     for j in neighbours[:4] if j != i and label and items[j][1]][:3]
            row['confidenceScore'] = _within_grade(row, votes)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, help='按框号提供独读、盲读与裁决，启用跨档重评')
    parser.add_argument('--through', type=int, help='只重评从第一页至此页的谱字、小字')
    parser.add_argument('--audit', type=Path, help='逐框重评表 TSV')
    args = parser.parse_args()
    book = json.loads(args.baseline.read_bytes())
    if args.evidence or args.through is not None or args.audit:
        if not (args.evidence and args.audit and args.through and 1 <= args.through <= book['pageCount']):
            parser.error('跨档重评须同时指定 --evidence、--audit 和有效的 --through')
        rescore(book, args.root, range(1, args.through+1), json.loads(args.evidence.read_bytes()), args.audit)
    else:
        score_book(book, args.root)
    with args.output.open('x', encoding='utf8') as out:
        json.dump(book, out, ensure_ascii=False, indent=None if args.evidence else 2)
        out.write('\n')
