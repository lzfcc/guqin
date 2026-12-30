# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""One frozen page: full blind read, targeted contrasts, explicit visual rulings."""
import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import book_guide, glyph_review, review_sheets
from src.guqin.visual_index import digest


def load(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    with path.open('x', encoding='utf8') as stream:
        json.dump(obj, stream, ensure_ascii=False, separators=(',', ':'))


def evidence_hash(path):
    # Version metadata can change after publication; bind the actual targets and references.
    data = load(path)
    content = [data['input'], data['style'], {k:v['results'] for k,v in data['banks'].items()}]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def select(rows, blind, focus):
    if rows.keys() != blind.keys() or set(focus) - rows.keys():
        raise ValueError('盲卷未覆盖全页或重点框不在该页')
    risks = set(focus)
    for k, r in rows.items():
        if (blind[k] != r['candidate'] or r.get('uncertain') or r.get('classifierAlerts')
                or r.get('alternatives') or r.get('auditStatus') == '待核'
                or re.search('待辨|未辨|[？?]', blind[k])):
            risks.add(k)
    clean = sorted(rows.keys() - risks)
    return risks, random.Random(20261230).sample(clean, min(5, len(clean)))


def resolve(row, blind, comparison, ruling, confirmed, version):
    if not isinstance(ruling, dict) or not ruling.get('reading'):
        raise ValueError(f"{row['id']} 缺独立裁决")
    text, reason = ruling['reading'], ruling['reason']
    old = row['candidate']
    if confirmed is not None and confirmed != text:
        raise ValueError(f"{row['id']} 确认读法与裁决不符")
    if row.get('classifierAlerts') and not confirmed and old != text:
        raise ValueError(f"{row['id']} 分类器争议须先由人工确认")
    if not re.fullmatch(r'[\u3400-\u9fff〇]+', text) or len(reason.strip()) < 5:
        raise ValueError(f"{row['id']} 无效读法或证据")
    reading, status, checks = glyph_review.decision(row, blind, comparison, ruling)
    if row.get('confirmedReading'):
        return
    if reading != old:
        row[f'previousV{version}'] = old
        row.setdefault('previous', old)
    row.update(candidate=reading, basis=reason, blind=blind, comparisonReading=comparison,
               auditField=glyph_review.field(old, blind, comparison, reading), auditStatus=status)
    if confirmed is not None:
        row.update(confirmedReading=True, confidence='高', confidenceScore=1.0,
                   auditStatus='改判' if reading != old else '保留')
        for key in ('uncertain', 'classifierAlerts', 'alternatives'):
            row.pop(key, None)
    elif status == '待核' or row.get('classifierAlerts'):
        row.update(uncertain=True, auditStatus='待核', confidence='低',
                   confidenceScore=min(.32, row['confidenceScore']))
    else:
        row.pop('uncertain', None)


def run(args):
    base, folder = args.base, args.run
    book = load(base)
    name, version = base.stem.rsplit('-v', 1)
    page = book['pages'][str(args.page)]
    rows = {r['id']: r for r in page['regions'] if r['kind'] == '谱字'}
    if not rows:
        raise ValueError('本页无谱字')
    stamp = dict(base=base.stem, baseHash=digest(base), page=args.page)
    if args.stage == 'blind':
        folder.mkdir(parents=True, exist_ok=False)
        save(folder/'source.json', stamp)
        save(folder/'page.json', dict(pages={args.page:page}))
        review_sheets.prepare(folder/'page.json', args.root, folder/'B')
        save(folder/'order.json', load(folder/'B'/'key.json'))
        return
    if load(folder/'source.json') != stamp:
        raise ValueError('基线或页码变化，须重新制卷')
    if load(folder/'B'/'key.json') != load(folder/'order.json'):
        raise ValueError('匿名卷顺序已变更')
    if args.stage == 'contrast' and not (folder/'B'/'locked.json').exists():
        review_sheets.lock(folder/'B', [folder/'blind.txt'])
    locked = folder/'B'/'locked.json'
    if digest(locked) != (folder/'B'/'blind.sha256').read_text().strip():
        raise ValueError('盲读锁定后发生变化')
    blind = dict(zip(load(folder/'B'/'key.json'), load(locked), strict=True))
    if args.stage == 'contrast':
        focus = args.focus or []
        risks, controls = select(rows, blind, focus)
        order = sorted(risks | set(controls))
        random.Random(777).shuffle(order)
        # The contrast reader gets numbered targets, not the first or blind reading.
        targets = [dict(id=str(i), kind='谱字', box=rows[k]['box']) for i,k in enumerate(order,1)]
        save(folder/'targets.json', dict(version='guqin.pages/1',
             coordinates='original-pixel-xyxy-exclusive',
             pages=[dict(source=page['source'], sha256=page['sha256'], regions=targets)]))
        evidence = book_guide.build(folder/'targets.json', args.root, folder/'C',
                                    name, args.page, args.style, args.references, frozen=base)
        if not any(bank['results'] for bank in evidence['banks'].values()):
            raise ValueError('无获准参考图例，只能保留初读和盲读，不能标注对照复核')
        save(folder/'selection.json', dict(order=order, focus=focus, controls=controls,
             style=args.style, evidenceHash=evidence_hash(folder/'C'/'evidence.json'), blind=blind))
        print(f'全页 {len(rows)}，风险 {len(risks)}，随机抽查 {len(controls)}')
        return
    selection = load(folder/'selection.json')
    evidence = folder/'C'/'evidence.json'
    if selection['blind'] != blind or selection['evidenceHash'] != evidence_hash(evidence):
        raise ValueError('盲读或图例已变化')
    risks, controls = select(rows, blind, selection['focus'])
    order = sorted(risks | set(controls))
    random.Random(777).shuffle(order)
    if order != selection['order'] or controls != selection['controls']:
        raise ValueError('选题或顺序改变')
    comparison = (folder/'contrast.txt').read_text('utf-8-sig').split()
    if len(comparison) != len(order) or any(not re.fullmatch(r'[\u3400-\u9fff〇]+[？?]?', t) for t in comparison):
        raise ValueError('对照读法格式或数量不符')
    banks = load(evidence)['banks']
    tasks = {}
    for i,(k,c) in enumerate(zip(order,comparison,strict=True),1):
        a = rows[k]['candidate']
        refs = {source:bank['results'][str(i)]['refs'] for source,bank in banks.items()
                if str(i) in bank['results']}
        tasks[k] = dict(first=a, blind=blind[k], comparison=c, refs=refs,
                        requiredChecks=glyph_review.required_checks(a,blind[k],c))
    if args.stage == 'judge':
        save(folder/'tasks.json', tasks)
        return
    if tasks != load(folder/'tasks.json'):
        raise ValueError('裁决清单变化')
    rulings = load(folder/'rulings.json')
    confirmations = load(args.confirmations) if args.confirmations else {}
    if any(not isinstance(t, str) or not t.strip() for t in confirmations.values()):
        raise ValueError('必须明确给出每个已确认框的校文')
    if rulings.keys() != tasks.keys() or confirmations.keys()-tasks.keys():
        raise ValueError('全部选中框含抽查项均须裁决，确认不得超出范围')
    for k, task in tasks.items():
        protected = rows[k].get('confirmedReading')
        resolve(rows[k], blind[k], task['comparison'], rulings[k], confirmations.get(k), version)
        task['decision'] = rulings[k]
        refs = task['refs'].get(selection['style'], [])
        if refs and not protected:
            rows[k]['contrasts'] = [r['id'] for r in refs]
    page['selectiveReview'] = True
    audit = dict(stamp, version='guqin.selective/1', rows=tasks, confirmations=confirmations, **selection)
    target = f'{name}-v{int(version)+1}.json'
    save(folder/'review.json', audit)
    book['review'] = digest(folder/'review.json')
    save(folder/target, book)
    print(target, digest(folder/target), book['review'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['blind','contrast','judge','finish'])
    parser.add_argument('base', type=Path)
    parser.add_argument('page', type=int)
    parser.add_argument('run', type=Path)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--style', default='none')
    parser.add_argument('--references', type=Path)
    parser.add_argument('--focus', nargs='+')
    parser.add_argument('--confirmations', type=Path)
    run(parser.parse_args())
