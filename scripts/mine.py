# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Mine exact single-stroke labels and cross-piece contrasts without the S10 holdout."""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

if __package__:
    from . import components as cp
else:
    import components as cp


vi = cp.vi
SLOTS = ('fingerOrOpen', 'hui', 'modifier', 'stroke', 'string')
STROKES = [*cp.RULES['rightHand'], '踢']
SINGLE = re.compile(
    f"(?:(散)|({cp.field_pattern('pressed', 'finger')})({cp.field_pattern('pressed', 'hui')}))?"
    f"({cp.field_pattern('slide', 'modifier')})?({'|'.join(STROKES)})({cp.field_pattern('pressed', 'string')})"
)


def parse(text):
    match = SINGLE.fullmatch(re.sub(r'[\s·]', '', text))
    if not match:
        return None
    mode, finger, position, modifier, stroke, string = match.groups('')
    if mode and modifier:
        return None
    return mode or finger, position, modifier, stroke, string


def compose(parts):
    """Only accept a combination if its rendering preserves every slot."""
    text = ''.join(parts)
    return text if parse(text) == tuple(parts) else None


def cross_piece(rows, vectors):
    """Compare exact sequence availability, slot availability, and visual neighbours."""
    pieces = np.array([r['piece'] for r in rows])
    labels = np.array([r['label'] for r in rows])
    parsed = [parse(label) for label in labels]
    report = {}
    for piece in sorted(set(pieces)):
        train = np.flatnonzero(pieces != piece)
        test = np.flatnonzero(pieces == piece)
        seen = set(labels[train])
        vocabulary = [set() for _ in SLOTS]
        for i in train:
            if parsed[i]:
                for values, value in zip(vocabulary, parsed[i], strict=True):
                    values.add(value)
        stats = Counter(total=len(test))
        gallery = vectors[train].T
        for offset in range(0, len(test), 128):
            batch = test[offset:offset+128]
            scores = vectors[batch] @ gallery
            for i, similarities in zip(batch, scores, strict=True):
                if not parsed[i]:
                    continue
                stats['parsed'] += 1
                if labels[i] not in seen:
                    stats['unseen'] += 1
                    if all(v in vocab for v, vocab in zip(parsed[i], vocabulary, strict=True)):
                        stats['unseenPartsKnown'] += 1
                best = train[similarities.argmax()]
                stats['wholeTop1'] += int(labels[best] == labels[i])
                if parsed[best]:
                    for name, x, y in zip(SLOTS, parsed[i], parsed[best], strict=True):
                        if x and x == y:
                            stats[name + 'Hit'] += 1
                for name, value in zip(SLOTS, parsed[i], strict=True):
                    stats[name + 'Present'] += int(bool(value))
        report[piece] = dict(stats)
    return report


def hui_probe(dataset, rows, matrix):
    """Controlled comparison with identical known-position galleries for all three views."""
    ids, positions, corners = [], [], []
    for i, r in enumerate(rows):
        fields = parse(r['label'])
        if not fields or not fields[1]:
            continue
        image = vi.glyph(dataset, r)
        x, y, u, v = cp.bounds(image)
        left, _, _, bottom = cp.LAYOUTS['pressed']['slots']['hui']
        corner = image.crop((x+(u-x)*left//100, y, u, y+((v-y)*bottom+99)//100))
        corners.append(vi.vectors(corner)[0] if cp.bounds(corner) else np.zeros(512, dtype=np.float32))
        ids.append(i)
        positions.append(fields[1])
    pieces = np.array([rows[i]['piece'] for i in ids])
    positions = np.array(positions)
    stats = Counter(total=len(ids))
    views = {'whole': matrix[ids, 0], 'head': matrix[ids, 1], 'corner': np.stack(corners)}
    for piece in sorted(set(pieces)):
        train = np.flatnonzero(pieces != piece)
        test = np.flatnonzero(pieces == piece)
        stats['available'] += int(np.isin(positions[test], positions[train]).sum())
        for name, vectors in views.items():
            gallery = vectors[train].T
            for offset in range(0, len(test), 128):
                batch = test[offset:offset+128]
                scores = vectors[batch] @ gallery
                best = train[scores.argmax(axis=1)]
                stats[name] += int(((scores.max(axis=1) > 0) & (positions[best] == positions[batch])).sum())
    return stats


def atlas(dataset, samples, groups, path):
    font = ImageFont.truetype('msyh.ttc', 18) if Path(r'C:\Windows\Fonts\msyh.ttc').exists() else None
    sheet = Image.new('L', (4*180, len(groups)*180), 255)
    draw = ImageDraw.Draw(sheet)
    legend = {}
    for line, labels in enumerate(groups):
        for col, label in enumerate(labels):
            r = samples[parse(label)][0]
            tile = ImageOps.contain(vi.glyph(dataset, r), (146, 146))
            sheet.paste(tile, (col*180+16, line*180))
            caption = '#' + r['index'] + (' ' + label if font else '')
            draw.text((col*180+4, line*180+150), caption, fill=0, font=font)
            legend[r['index']] = label
    sheet.save(path)
    return legend


def mine(archive, cache, library, output):
    if output.exists():
        raise FileExistsError(f'不会覆盖已有分析：{output}')
    records, matrix = vi.load(cache, archive, library)
    lookup = {r['id']: i for i, r in enumerate(records)}
    with ZipFile(archive) as dataset:
        excluded = {r['index'] for r in vi.table(dataset, 'splits/holdout_S10')}
        rows = [r for r in vi.table(dataset, 'metadata') if r['index'] not in excluded]
        if len(excluded) != 310 or len(rows) != 13297 or len({r['index'] for r in rows}) != len(rows):
            raise ValueError('数据集不是预期的 Jianzipu-13k v1.0 划分')
        rows = [r for r in rows if 'twg-' + r['index'] not in vi.QUARANTINE]
        positions = [lookup['twg-' + r['index']] for r in rows]
        counts = Counter(r['label'] for r in rows)
        strokes = {s: Counter() for s in STROKES}
        others = Counter()
        samples = defaultdict(list)
        for r in rows:
            parts = parse(r['label'])
            if parts:
                strokes[parts[3]][r['label']] += 1
                samples[parts].append(r)
            else:
                others[r['label']] += 1
        contrasts = {}
        for i, slot in enumerate(SLOTS):
            groups = defaultdict(dict)
            for parts, examples in samples.items():
                context = ''.join(parts[:i]) + '_' + ''.join(parts[i+1:])
                groups[context][parts[i]] = dict(count=len(examples), id=examples[0]['index'])
            contrasts[slot] = {k: v for k, v in groups.items() if len(v) > 1}
        report = dict(source='https://doi.org/10.5281/zenodo.24437901', archive=vi.digest(archive),
                      excluded=len(excluded), quarantined=sorted(vi.QUARANTINE),
                      total=len(rows), labels=len(counts), strokes=strokes,
                      otherLabels=dict(others.most_common()), contrasts=contrasts,
                      crossPiece=cross_piece(rows, matrix[positions, 0]))
        output.mkdir(parents=True)
        report['huiProbe'] = hui_probe(dataset, rows, matrix[positions])
        groups = [[label for label, _ in counts.most_common(4)] for counts in strokes.values() if counts]
        report['legend'] = atlas(dataset, samples, groups, output / 'strokes.png')
        groups = []
        for role, context in [('stroke', '散_二'), ('stroke', '散_七'), ('modifier', '名十_勾五'),
                              ('modifier', '_勾四'), ('hui', '大_挑七')]:
            labels = [context.replace('_', v) for v in contrasts[role][context]]
            groups.extend(labels[i:i+4] for i in range(0, len(labels), 4))
        report['contrastLegend'] = atlas(dataset, samples, groups, output / 'contrasts.png')
        (output / 'analysis.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    print('逐项可拆', len(rows)-sum(others.values()), '其他', sum(others.values()))
    print({s: sum(counts.values()) for s, counts in strokes.items()})


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description='从天闻阁原标签挖掘单拨指法与跨曲构件对照')
    parser.add_argument('output', type=Path)
    parser.add_argument('--archive', type=Path, default=vi.ARCHIVE)
    parser.add_argument('--index', type=Path, default=vi.ROOT / 'output' / 'visual.npz')
    parser.add_argument('--library', type=Path, default=vi.ROOT / 'output' / 'library')
    args = parser.parse_args()
    mine(args.archive, args.index, args.library, args.output)
