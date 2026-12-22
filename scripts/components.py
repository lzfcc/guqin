"""Visual hypotheses from reviewed whole glyphs, not verified component annotations."""
import json
import re
from itertools import product
from pathlib import Path

from PIL import Image

if __package__:
    from . import visual_index as vi
else:
    import visual_index as vi


KNOWLEDGE = vi.ROOT / 'data' / 'components.json'
RULES = json.loads(KNOWLEDGE.read_bytes())
LAYOUTS = RULES['layouts']
ROLES = {'left': 'string', 'right': 'string', 'rightMode': 'mode'}


def field_pattern(layout, slot):
    if slot == 'hui':
        hui = RULES['roles']['hui']
        return f"(?:{hui['outside']}|{hui['number']}徽?{hui['fraction']}?)"
    values = RULES['actions'][layout] if slot == 'action' else RULES['roles'][ROLES.get(slot, slot)]
    if values == 'rightHand':
        values = RULES['rightHand']
    return '|'.join(map(re.escape, values))


def extra_references():
    sources = {Path(name).stem: name for name in RULES['sources'].values()}
    refs = {}
    for spec in LAYOUTS.values():
        for key, label in spec['examples'].items():
            stem, _, _ = key.partition('-')
            if stem not in sources:
                continue
            path = KNOWLEDGE.parent / 'component-examples' / f'{key}.png'
            if path.is_file():
                refs[key] = dict(id=key, source=sources[stem], image=path, label=label,
                                 kind=spec.get('kind', '谱字'), basis='reading')
    return refs


def render(layout, values):
    slots = LAYOUTS[layout]['slots']
    for slot, value in values.items():
        if slot not in slots or not re.fullmatch(field_pattern(layout, slot), value):
            raise ValueError(f'构形与字段不符：{layout} {slot}={value}')
    parts = []
    for slot in slots:
        if parts and (slot in ('modifier', 'rightMode') or
                      (slot == 'action' and 'modifier' not in slots) or
                      (slot == 'finger' and layout == 'leadingPair')):
            parts.append('·')
        parts.append(values.get(slot, '？'))
    return ''.join(parts)


def bounds(image):
    return image.convert('L').point(lambda p: 255 if p < 150 else 0).getbbox()


def regions(image, layout):
    ink = bounds(image)
    if not ink:
        return
    x, y, u, v = ink
    for slot, (l, t, r, b) in LAYOUTS[layout]['slots'].items():
        if not (0 <= l < r <= 100 and 0 <= t < b <= 100):
            raise ValueError(f'构件框越界：{layout}.{slot}')
        box = [x + (u-x)*l//100, y + (v-y)*t//100,
               x + ((u-x)*r+99)//100, y + ((v-y)*b+99)//100]
        tile = image.crop(box)
        if bounds(tile):
            yield slot, box, vi.vectors(tile)[0]


def catalog(library: Path, refs):
    if RULES['version'] != 'guqin.components/1' or RULES['coordinates'] != 'ink-percent-xyxy-exclusive':
        raise ValueError('不兼容的构件字典')
    samples = []
    for layout, spec in LAYOUTS.items():
        pattern = ''.join(f"(?P<{s}>{field_pattern(layout, s)})" for s in spec['slots'])
        for key, label in spec['examples'].items():
            match = re.fullmatch(pattern, label)
            if not match:
                raise ValueError(f'构件示例不符合构形：{key} {label}')
            if key not in refs:
                continue
            ref = refs[key]
            if re.sub(r'[\s·]', '', ref['label']) != label:
                raise ValueError(f'构件示例与已校释读冲突：{key}')
            with Image.open(library / ref['image']) as image:
                parts = list(regions(image, layout))
                samples.append((layout, key, ref['source'], match.groupdict(), vi.vectors(image)[0], parts))
    return samples


def recognize(index, image, origin, exclude, kind='谱字'):
    """Rank layouts using whole shapes, then compare only like roles in local windows."""
    result = dict(matches={}, candidates=[], status='待复核')
    samples = [s for s in index if s[2] not in exclude and LAYOUTS[s[0]].get('kind', '谱字') == kind]
    if not samples or not bounds(image):
        return result
    whole = vi.vectors(image)[0]
    anchors = {}
    for layout, key, source, _, vector, _ in samples:
        score = float(whole @ vector)
        if layout not in anchors or score > anchors[layout]['score']:
            anchors[layout] = dict(id=key, source=source, score=score)
    proposals = []
    for layout in sorted(anchors, key=lambda k: -anchors[k]['score'])[:3]:
        matches = {s: [] for s in LAYOUTS[layout]['slots']}
        result['matches'][layout] = matches
        for slot, box, vector in regions(image, layout):
            best = {}
            for other, key, source, values, _, parts in samples:
                for role, ref_box, ref_vector in parts:
                    if ROLES.get(role, role) != ROLES.get(slot, slot):
                        continue
                    value = values[role]
                    if not re.fullmatch(field_pattern(layout, slot), value):
                        continue
                    score = round(float(vector @ ref_vector), 6)
                    if score > 0 and (value not in best or score > best[value]['score']):
                        best[value] = dict(id=key, source=source, value=value, score=score,
                                           box=[a+b for a, b in zip(box, (*origin, *origin), strict=True)],
                                           refBox=ref_box, refLayout=other, refSlot=role)
            matches[slot] = sorted(best.values(), key=lambda m: -m['score'])[:3]
        if not matches['action']:
            continue
        for choices in product(*(items or [None] for items in matches.values())):
            fields = {k: m for k, m in zip(matches, choices, strict=True) if m}
            if 'left' in fields and 'right' in fields and fields['left']['value'] == fields['right']['value']:
                continue
            local = sum(m['score'] for m in fields.values()) / len(matches)
            text = render(layout, {k: m['value'] for k, m in fields.items()})
            proposals.append(dict(layout=layout, text=text, fields=fields,
                                  rightHand=RULES['rightHand'].get(fields['action']['value']),
                                  missing=[k for k in matches if k not in fields],
                                  anchor=anchors[layout],
                                  score=round((local + anchors[layout]['score'])/2, 6)))
    # Different shapes are more useful for review than three variants of one digit.
    ranked = sorted(proposals, key=lambda p: -p['score'])
    by_layout = {}
    for candidate in ranked:
        by_layout.setdefault(candidate['layout'], candidate)
    selected = list(by_layout.values())
    selected.extend(c for c in ranked if c is not by_layout[c['layout']])
    result['candidates'] = selected[:3]
    if {'pressed', 'slide'} <= by_layout.keys():
        result['review'] = '对照有无绰、注：回看上部指位与下部动作之间的附笔，不按整字相似度省略。'
    return result
