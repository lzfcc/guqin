"""Review prompts only: initial readings never enter the visual index or ranking."""
import re
from collections import defaultdict

if __package__:
    from . import mine
else:
    import mine


def primary(row):
    candidates = row.get('roles', {}).get('candidates', [])
    return mine.parse(candidates[0]['text']) if candidates else None


def anchors(regions, results):
    return {r['id'] for r in regions if r['kind'] == '谱字' and r.get('candidate')
            and not re.search('[？?]', r['candidate'])
            and primary(results[r['id']]) is not None
            and mine.parse(r['candidate']) == primary(results[r['id']])}


def disputes(text, row):
    top = primary(row)
    if not top or not text:
        return []
    plain = re.sub('[？?]', '', text)
    first = mine.parse(plain)
    if not first:
        # A missing string is not an invitation to recast a 撮 or 掐起 as a single stroke.
        if re.search('[？?]$', text) and mine.parse(plain + '一'):
            return ['string', 'modifier']
        return []
    slots = [s for s, a, b in zip(mine.SLOTS, first, top, strict=True) if a != b]
    for candidate in row.get('components', {}).get('candidates', []):
        other = mine.parse(candidate['text'])
        if other and other[2] != first[2] and other[3:] == first[3:] and 'modifier' not in slots:
            slots.append('modifier')
    return slots


def contrasts(index):
    """Group by all fields except the modifier. Never substitute a different stroke/string."""
    groups = defaultdict(dict)
    records, _, labels = index
    for record, fields in zip(records, labels, strict=True):
        finger, hui, modifier, stroke, string = fields.tolist()
        groups[finger, hui, stroke, string].setdefault(modifier, record)
    return {k: v for k, v in groups.items() if len(v) > 1}


def choices(slot, row, groups, first):
    if slot == 'modifier':
        finger, hui, _, stroke, string = primary(row)
        # A disagreement about the string must not silently dictate the modifier comparison.
        endings = {(stroke, string)}
        if first:
            endings.add(first[3:])
        candidates = [(key, examples) for key, examples in groups.items() if key[2:] in endings]
        if candidates:
            _, examples = max(candidates, key=lambda item: (
                len(item[1]), item[0][:2] == (finger, hui), item[0][2:] == (stroke, string)))
            return [dict(id=r['id'], value=m, label=r['label'], box=r['boxes'][slot])
                    for m, r in examples.items()]
    return [dict(id=r['id'], value=r['value'], label=r['label'], box=r['refBox'])
            for r in row['roles']['fields'][slot]]


def questions(regions, results, groups):
    stable = anchors(regions, results)
    for region in regions:
        if region['kind'] != '谱字':
            continue
        key = region['id']
        row = results[key]
        text = region.get('candidate', '')
        first = mine.parse(re.sub('[？?]', '', text))
        for slot in disputes(text, row):
            choices_for_slot = choices(slot, row, groups, first)
            if not choices_for_slot:
                continue
            peers = [row.get('wholePeer', {})] if slot in ('string', 'stroke', 'modifier') else row['peers']
            peer = next((r['id'] for r in peers if r.get('id') in stable and r['id'] != key), None)
            yield dict(id=key, slot=slot, box=row['roles']['boxes'][slot],
                       initial=first[mine.SLOTS.index(slot)] if first else None,
                       suggested=primary(row)[mine.SLOTS.index(slot)],
                       choices=choices_for_slot, peer=peer)
