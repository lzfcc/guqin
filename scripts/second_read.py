"""Freeze an independent second reading and compare it to a later pages export."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def read(path):
    return json.loads(path.read_text('utf-8-sig'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(baseline, evidence, groups, decisions):
    first, refs = read(baseline), read(evidence)
    fingerprint = sha(baseline)
    if first['version'] != 'guqin.pages/1' or refs['baseline'] != fingerprint:
        raise ValueError('检索证据与 V1 不一致')
    reviewers, audit = {}, {}
    for folder in groups:
        blind = read(folder / 'blind.json')
        review = read(folder / 'review.json')
        if blind.keys() != review.keys() or reviewers.keys() & blind.keys():
            raise ValueError(f'盲读与复核编号不一致或重复: {folder}')
        audit[folder.name] = dict(blind=sha(folder / 'blind.json'), review=sha(folder / 'review.json'),
                                  layout=(folder / 'layout.txt').read_text('utf-8-sig').strip())
        for key, text in blind.items():
            result = review[key]
            if (not isinstance(text, str) or not text.strip()
                    or result['decision'] not in ('keep', 'change', 'flag')
                    or not result['reason'].strip()
                    or (result['decision'] != 'keep' and not result['text'].strip())):
                raise ValueError(f'复核缺判读、理由或备选: {key}')
            reviewers[key] = dict(group=folder.name, blind=text, review=result)

    rows = []
    for page in first['pages']:
        for region in page['regions']:
            key = region['id']
            if key not in reviewers:
                raise ValueError(f'缺少复核或 V1 编号重复: {key}')
            report = reviewers.pop(key)
            rec = report['review']
            original = region['candidate']
            # A disagreement stays at V1 unless an adjudicator explicitly changes it.
            ruling = decisions.get(key)
            if ruling:
                if not ruling['text'].strip() or not ruling['reason'].strip():
                    raise ValueError(f'裁决缺少读法或理由: {key}')
                report['ruling'] = ruling
            elif rec['decision'] == 'change':
                raise ValueError(f'须裁决改判建议: {key}')
            if region['kind'] in ('谱字', '小字'):
                hits = refs['results'][key]
                for part in ('whole', 'head'):
                    if not hits[part] or any(r['source'] == page['source'] for r in hits[part]):
                        raise ValueError(f'无证据或包含同页标签: {key}')
                if ruling or rec['decision'] != 'keep':
                    report['evidence'] = {part: [r['id'] for r in matches]
                                          for part, matches in hits.items()}
            rows.append(dict(id=key, source=page['source'], kind=region['kind'], box=region['box'],
                             v1=original, v2=ruling['text'] if ruling else original, **report))
    if reviewers or decisions.keys() - {r['id'] for r in rows}:
        raise ValueError('复核或裁决包含未知编号')
    return dict(version='guqin.second-read/1', fingerprint=fingerprint, index=refs['index'],
                evidence=sha(evidence), audit=audit, rows=rows)


def v2_fingerprint(frozen):
    data = ['V2', frozen['fingerprint'], [(r['id'], r['v2']) for r in frozen['rows']]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def compare(frozen, returned):
    edition = returned.get('prefill', 'V1')
    expected = v2_fingerprint(frozen) if edition == 'V2' else frozen['fingerprint']
    if (frozen['version'] != 'guqin.second-read/1' or returned['version'] != 'guqin.pages.review/1'
            or edition not in ('V1', 'V2') or returned['fingerprint'] != expected):
        raise ValueError('复校文件版本或预填指纹不匹配')
    sources = list(dict.fromkeys(r['source'] for r in frozen['rows']))
    if len(returned['drafts']) != len(sources):
        raise ValueError('复校页数不一致')
    counts = Counter()
    changed = Counter()
    differences = []
    for source, draft in zip(sources, returned['drafts']):
        page = {r['id']: r for r in frozen['rows'] if r['source'] == source}
        uses = Counter(key for r in draft['rows'] for key in r['origins'])
        if uses.keys() - page.keys():
            raise ValueError(f'存在未知来源框: {source}')
        counts['deleted'] += len(page.keys() - uses.keys())
        for r in draft['rows']:
            if not r['origins']:
                counts['added'] += 1
                continue
            key = r['origins'][0]
            before = page[key]
            if (len(r['origins']) != 1 or uses[key] != 1 or r['id'] != key
                    or r['box'] != before['box'] or r['kind'] != before['kind']):
                counts['layoutChanged'] += 1
                continue
            if r['status'] in ('存疑', '未校'):
                counts[r['status']] += 1
                continue
            if r['status'] != '已校' or not r['reading'].strip():
                raise ValueError(f'复校状态或释读无效: {key}')
            reading = r['reading'].strip()
            v1, v2 = before['v1'], before['v2']
            match = {(True, True): 'both', (False, False): 'neither',
                     (True, False): 'v1Only', (False, True): 'v2Only'}[v1 == reading, v2 == reading]
            known = before.get('ruling', {}).get('known', False)
            counts['known' if known else match] += 1
            if v1 != v2:
                changed[match] += 1
            if match != 'both':
                differences.append(dict(id=key, v1=v1, v2=v2, v3=reading, match=match, known=known))
    return dict(prefill=edition, changedCandidates=changed,
                metric='exact text after trimming V3; not semantic accuracy',
                counts=counts, differences=differences)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='冻结复核版本，或与琴人 JSON 比较')
    sub = parser.add_subparsers(dest='action', required=True)
    create = sub.add_parser('freeze')
    for name in ('baseline', 'evidence', 'decisions', 'output'):
        create.add_argument(name, type=Path)
    create.add_argument('groups', nargs='+', type=Path)
    evaluate = sub.add_parser('compare')
    for name in ('frozen', 'returned', 'output'):
        evaluate.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.action == 'freeze':
        data = freeze(args.baseline, args.evidence, args.groups, read(args.decisions))
    else:
        data = compare(read(args.frozen), read(args.returned))
    with args.output.open('x', encoding='utf8') as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
    print(sha(args.output))
