# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Assemble a glyph-only review, retaining unresolved differences for human review."""
import argparse
import hashlib
import json
import re
import sys
from zipfile import ZipFile
from collections import Counter
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.book_scores import score_book
from scripts.review_sheets import action
from src.guqin import visual_index as vi


STROKE_DIGITS = {'一': 1, '二': 2, '三': 3}
VALID_TOP_MARKS = frozenset({'急', '绰', '无', '待辨'})


def required_checks(first, blind, comparison):
    vals = [t.rstrip('？?') for t in (first, blind, comparison) if isinstance(t, str) and t.strip()]
    needed = []
    if (any(re.search('[勾挑剔][一二三]$', t) for t in vals)
            and len({t[-1] for t in vals if t}) > 1):
        needed.append('innerStrokes')
    if any(re.search('[历歷擘]', t) for t in vals):
        needed.append('topMark')
    actions = {action(t) for t in vals}
    chuo = {'绰' in t or '綽' in t for t in vals}
    if ((len(actions) > 1 and actions & {'勾', '剔', '勾剔'}) or len(chuo) > 1):
        needed.append('actionShape')
    return needed


def has_disagreement(row, blind, comparison):
    old = row['candidate']
    if row.get('confirmedReading'):
        return False
    return not (old == blind == comparison and not row.get('alternatives')
                and '待辨' not in old and '？' not in old and '?' not in old)


def _parse_ruling(ruling):
    if isinstance(ruling, (list, tuple)) and len(ruling) == 2:
        return ruling[0], ruling[1], None, {}
    if isinstance(ruling, dict):
        return ruling.get('reading'), ruling.get('reason'), ruling.get('status'), ruling.get('checks') or {}
    raise ValueError('裁决格式须为 [读法, 依据] 或对象')


def decision(row, blind, comparison, ruling):
    old = row['candidate']
    if row.get('confirmedReading'):
        if ruling:
            text, *_ = _parse_ruling(ruling)
            if text != old:
                raise ValueError('不得覆盖已确认校文')
        return old, '保留', {}
    disagree = has_disagreement(row, blind, comparison)
    if not disagree and not ruling:
        return old, '保留', {}
    if disagree and not ruling:
        raise ValueError(f"{row.get('id', old)} 存在分歧，必须逐框裁决，不能跳过")
    text, reason, explicit_status, checks = _parse_ruling(ruling)
    if not isinstance(text, str) or not text.strip() or not isinstance(reason, str) or not reason.strip() or reason == row['basis']:
        raise ValueError('须明确填写裁决和新笔画依据')
    if not isinstance(checks, dict):
        raise ValueError('checks 须为对象')
    needed = required_checks(old, blind, comparison) if disagree else []
    for key in needed:
        if key not in checks:
            raise ValueError(f"{row.get('id', old)} 缺少必填核验字段：{key}")
        val = checks[key]
        if key == 'innerStrokes':
            if type(val) is not int or val not in (0, 1, 2, 3):
                raise ValueError(f"{row.get('id', old)} innerStrokes 须为 0/1/2/3")
            if explicit_status != '待核' and text[-1] in STROKE_DIGITS and STROKE_DIGITS[text[-1]] != val:
                raise ValueError(f"{row.get('id', old)} innerStrokes={val} 与读法末弦 {text[-1]} 矛盾")
        elif key == 'topMark':
            if val not in VALID_TOP_MARKS:
                raise ValueError(f"{row.get('id', old)} topMark 须为 急/绰/无/待辨")
        elif key == 'actionShape':
            if not isinstance(val, str) or len(val.strip()) < 3:
                raise ValueError(f"{row.get('id', old)} actionShape 须填写具体笔形")
    if explicit_status == '待核':
        return text, '待核', checks
    if explicit_status not in (None, '改判', '保留'):
        raise ValueError(f'无效裁决状态：{explicit_status}')
    return text, ('改判' if text != old else '保留'), checks


def field(*texts):
    fields = []
    for name, extract in (
        ('动作', action),
        ('附笔', lambda t: re.findall('[绰綽注]', t)),
        ('弦序', lambda t: re.findall('[一二三四五六七]+$', t)),
        ('指徽', lambda t: re.split('[绰注勾剔挑抹托打摘擘历撮罨掐]', t)[0]),
    ):
        if len({str(extract(t.rstrip('？?'))) for t in texts}) > 1:
            fields.append(name)
    return '、'.join(fields) or '整字'


def export_disagreements(base, root, run, out, contrasts):
    """Export all unresolved disagreements as zoomed single-glyph sheets and a structured task list."""
    from PIL import Image, ImageDraw, ImageFont
    book = json.loads(base.read_bytes())
    order = json.loads((run/'key.json').read_bytes())
    blind = json.loads((run/'locked.json').read_bytes())
    answers = dict(zip(order, blind, strict=True))
    compared = {}
    for path in contrasts:
        for line in path.read_text('utf-8-sig').splitlines():
            if not line.strip():
                continue
            k, text, _, obs = line.split(maxsplit=3)
            compared[k] = text, obs
    tasks = {}
    crops = []
    for n, page in book['pages'].items():
        im = Image.open(root / page.get('source', f'p{int(n):03}.jpg'))
        for row in page['regions']:
            if row['kind'] != '谱字':
                continue
            k = row['id']
            b, (c, obs) = answers[k], compared[k]
            if not has_disagreement(row, b, c):
                continue
            needed = required_checks(row['candidate'], b, c)
            tasks[k] = dict(first=row['candidate'], blind=b, comparison=c,
                            observation=obs, requiredChecks=needed)
            x, y, u, v = row['box']
            crops.append((k, im.crop((max(0, x-8), max(0, y-8), min(im.width, u+8), min(im.height, v+8))), needed))
    out.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype('msyh.ttc', 15)
    for i, (k, crop, needed) in enumerate(crops):
        if i % 30 == 0:
            sheet = Image.new('RGB', (1320, 1300), 'white')
            draw = ImageDraw.Draw(sheet)
        col, line = i % 6, (i % 30) // 6
        x, y = col * 220, line * 260
        t = tasks[k]
        draw.text((x+4, y+2), f"{k} {','.join(needed)}", fill='black', font=font)
        draw.text((x+4, y+20), f"首:{t['first']} 盲:{t['blind']}", fill='blue', font=font)
        draw.text((x+4, y+38), f"对:{t['comparison']}", fill='darkred', font=font)
        crop.thumbnail((200, 195))
        sheet.paste(crop, (x+10, y+60))
        if i % 30 == 29 or i == len(crops) - 1:
            sheet.save(out/f'disagree{i//30+1}.jpg', quality=94)
    (out/'disagreements.json').write_text(json.dumps(tasks, ensure_ascii=False, indent=1), 'utf8')
    print(f'分歧待裁决：{len(tasks)} 框，生成 {(len(crops)+29)//30} 张放大卷：{out}')
    return tasks


def assemble(base, root, run, out, contrasts, rulings):
    def load(path):
        return json.loads(path.read_bytes())

    book = load(base)
    order = load(run/'key.json')
    blind = load(run/'locked.json')
    answers = dict(zip(order, blind, strict=True))
    sheets = load(run/'sheets'/'evidence.json')
    if order != load(run/'sheets'/'key.json') or len(answers) != len(order):
        raise ValueError('盲读顺序或数量不符')
    if hashlib.sha256((run/'locked.json').read_bytes()).hexdigest() != (run/'blind.sha256').read_text().strip():
        raise ValueError('盲读锁定后被改动')
    decisions = load(rulings)
    compared = {}
    for path in contrasts:
        for line in path.read_text('utf-8-sig').splitlines():
            if not line.strip():
                continue
            k, text, ids, reason = line.split(maxsplit=3)
            refs = ['twg-'+j for j in ids.split(',')]
            if k in compared or len(set(refs)) < 2 or not set(refs) <= set(sheets[k]['refs']):
                raise ValueError(f'{k} 重复、缺正反例或编号不符')
            compared[k] = text, refs, reason
    if compared.keys() != answers.keys() or sheets.keys() != answers.keys() or decisions.keys()-answers.keys():
        raise ValueError(f'复核范围不符：{sorted(compared.keys() ^ answers.keys())}')
    records = {}
    edition, version = base.stem.rsplit('-v', 1)
    for page in book['pages'].values():
        for row in page['regions']:
            if row['kind'] != '谱字':
                continue
            k = row['id']
            first = row['candidate']
            comparison, refs, observation = compared[k]
            reading, status, checks = decision(row, answers[k], comparison, decisions.get(k))
            ruling_obj = decisions.get(k)
            reason = _parse_ruling(ruling_obj)[1] if ruling_obj is not None else observation
            needed = required_checks(first, answers[k], comparison) if has_disagreement(row, answers[k], comparison) else []
            detail = field(first, answers[k], comparison, reading)
            records[k] = dict(first=first, comparison=comparison, observation=observation,
                              ruled=k in decisions, requiredChecks=needed, checks=checks,
                              reading=reading, reason=reason, field=detail, status=status,
                              refs=refs, shown=sheets[k]['refs'], alerts=sheets[k]['alerts'])
            if row.get('confirmedReading'):
                continue
            if reading != first:
                row[f'previousV{version}'] = first
                row.setdefault('previous', first)
                row['candidate'] = reading
            uncertain = status == '待核'
            row.update(basis=reason, confidence='低' if uncertain else '中',
                       auditStatus=status, auditField=detail, blind=answers[k],
                       comparisonReading=comparison, contrasts=refs)
            if uncertain:
                options = [*row.get('alternatives', []), first, answers[k], comparison]
                row['alternatives'] = list(dict.fromkeys(
                    t.rstrip('？?') for t in options if t.rstrip('？?') not in ('', reading, '待辨')))
            else:
                row.pop('alternatives', None)
        page['glyphsReviewed'] = True
    if records.keys() != answers.keys():
        raise ValueError('盲读与基线框号不符')
    # Preserve all non-notation fields, including their earlier scores.
    scoring = dict(book, pages={n: dict(q, regions=[r for r in q['regions'] if r['kind']=='谱字'])
                                for n,q in book['pages'].items()})
    score_book(scoring, root)
    for page in scoring['pages'].values():
        for row in page['regions']:
            k = row['id']
            entry = records[k]
            entry['blind'] = answers[k]
            if row.get('confirmedReading'):
                continue
            # Rank unresolved cases first; agreement is not a calibrated probability.
            if entry['status'] == '待核':
                score = row['confidenceScore']
                if answers[k].rstrip('？?') != row['candidate']:
                    score *= .75
                if entry['comparison'].rstrip('？?') != row['candidate']:
                    score *= .75
                if '动作分歧' in entry['alerts']:
                    score *= .9
                row['confidenceScore'] = round(score, 5)
    with ZipFile(vi.ARCHIVE) as archive:
        reserved = {f"twg-{r['index']}" for r in vi.table(archive, 'splits/holdout_S10')}
        labels = {f"twg-{r['index']}": r['label'] for r in vi.metadata(archive)}
    shown = sorted({ref for entry in records.values() for ref in entry['shown']})
    if set(shown) & (reserved | vi.QUARANTINE):
        raise ValueError('引用保留或隔离字例')
    audit = dict(version='guqin.glyph-review/1', base=base.stem,
                 archiveHash=vi.digest(vi.ARCHIVE), correctionsHash=vi.digest(vi.CORRECTIONS),
                 labels={k:labels[k] for k in shown},
                 orderHash=hashlib.sha256(json.dumps(order,separators=(',',':')).encode()).hexdigest(),
                 baseHash=hashlib.sha256(base.read_bytes()).hexdigest(),
                 blindHash=hashlib.sha256((run/'locked.json').read_bytes()).hexdigest(),
                 order=order, blind=blind, rows=records)
    out.mkdir(parents=True, exist_ok=False)
    audit_path = out/'review.json'
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, separators=(',',':')), 'utf8')
    book['review'] = hashlib.sha256(audit_path.read_bytes()).hexdigest()
    name = f'{edition}-v{int(version)+1}'
    (out/f'{name}.json').write_text(json.dumps(book, ensure_ascii=False, separators=(',',':')), 'utf8')
    print(name, book['review'], Counter(r['status'] for r in records.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('base', 'root', 'run', 'out', 'rulings'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('contrasts', nargs='+', type=Path)
    assemble(**vars(parser.parse_args()))
