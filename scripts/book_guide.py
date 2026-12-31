# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Build separate same-edition and opt-in external contact sheets."""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageFont

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin import editions, guide, visual_index as vi
from src.guqin.dataset import glyph
from src.guqin.pages import REFERENCE_KINDS


def targets(pages, root, first):
    vi.validate_sources(pages, root)
    groups = defaultdict(dict)
    seen = set()
    for page in pages['pages']:
        stem = Path(page['source']).stem
        if re.fullmatch(r'p\d+', stem) and int(stem[1:]) < first:
            raise ValueError(f'目标页早于指定首页：{stem}')
        with Image.open(root / page['source']) as im:
            for row in page['regions']:
                if row['kind'] not in REFERENCE_KINDS:
                    continue
                key = row['id']
                x, y, u, v = row['box']
                if key in seen or not (0 <= x < u <= im.width and 0 <= y < v <= im.height):
                    raise ValueError(f'重复或越界：{key}')
                seen.add(key)
                groups[row['kind']][key] = editions.frame_crop(im, row)
    return groups


def render(out, name, targets, ids, labels, matrix, hashes, crop, font, *, limit=3):
    images = list(targets.values())
    matches = editions.rank(np.stack([vi.vectors(im) for im in images]), matrix,
                            [editions.pixels(im) for im in images], hashes, limit=limit)
    results = {}
    for i, (key, indices) in enumerate(zip(targets, matches, strict=True)):
        line = i % 5
        if not line:
            sheet = Image.new('RGB', (160 * (limit+1), 180 * min(5, len(images)-i)), 'white')
            filename = f'{name}-{i//5+1:03}.png'
        guide.cell(sheet, 0, line, images[i], key, font)
        refs = []
        for col, j in enumerate(indices, 1):
            guide.cell(sheet, col, line, crop(ids[j]), f'{ids[j]} {labels[j]}', font)
            refs.append(dict(id=ids[j], label=labels[j]))
        results[key] = dict(sheet=filename, line=line+1, refs=refs)
        if line == 4 or i == len(images)-1:
            sheet.save(out / filename)
    return results


def build(pages_path, root, out, book, first, style, references=None, *, frozen=None):
    if first < 1 or style == book or book == 'none':
        raise ValueError('首页须为正数，目标版本与外库不能相同')
    config = editions.profile(book)
    pages = json.loads(pages_path.read_bytes())
    queries = targets(pages, root, first)
    excluded = {p['sha256'] for p in pages['pages']}
    banks = {}
    for name in [book] + ([] if style in ('none', 'twg') else [style]):
        info = config if name == book else editions.profile(name)
        if name != book and (not info or info['sha256'] == config.get('sha256')):
            raise ValueError(f'外库不存在或与目标同源：{name}')
        if name == book and frozen is not None:
            data = json.loads(frozen.read_bytes())
            if info and data['sha256'] != info['sha256']:
                raise ValueError('冻结基线与谱本摘要不符')
            snapshot = references or vi.ROOT/'output'/'references'/f'{name}-references.json'
            use_snapshot = references or (info.get('baseline') == frozen.stem and snapshot.exists())
            labels = editions.confirmed(data, frozen.stem, json.loads(snapshot.read_bytes()) if use_snapshot else None)
        else:
            data, labels = editions.load_book(name, info, references if name == book else None)
        rows = list(editions.examples(name, data, labels, before=first if name == book else None,
                                      excluded=excluded))
        banks[name] = (rows, len(labels))

    if config.get('atlasHash'):
        banks[f'{book}-print'] = (list(editions.printed_examples(book, config, before=first)), None)

    out.mkdir(parents=True, exist_ok=False)
    font = (ImageFont.truetype('msyh.ttc', 15) if Path(r'C:\Windows\Fonts\msyh.ttc').exists()
            else ImageFont.load_default(size=15))
    evidence = dict(book=book, first=first, style=style, input=vi.digest(pages_path),
                    profile=config, banks={})
    for name, (rows, total) in banks.items():
        results = {}
        bank = dict(eligible=len(rows), results=results)
        if total is not None:
            bank['confirmed'] = total
        else:
            bank['atlasHash'] = config['atlasHash']
        evidence['banks'][name] = bank
        for kind, targets_by_id in queries.items():
            crops = {k: im for k, category, _, im in rows if category == kind}
            if not crops:
                continue
            labels = [text for _, category, text, _ in rows if category == kind]
            results.update(render(out, f'{name}-{kind}', targets_by_id, list(crops), labels,
                                  np.stack([vi.vectors(im) for im in crops.values()]),
                                  [editions.pixels(im) for im in crops.values()], crops.__getitem__, font,
                                  limit=6 if total is None else 3))
    if style == 'twg' and queries.get('谱字'):
        library = vi.ROOT / 'output' / 'library'
        index, _ = guide.prepare(library, vi.ARCHIVE)
        records, matrix = vi.load(index, vi.ARCHIVE, library)
        keep = [i for i, r in enumerate(records) if r['source'] == 'Jianzipu-13k']
        ids = [records[i]['id'] for i in keep]
        with ZipFile(vi.ARCHIVE) as archive:
            rows = {f"twg-{r['index']}": r for r in vi.metadata(archive)}

            def crop(key):
                return glyph(archive, rows[key])

            results = render(out, style, queries['谱字'], ids, [rows[k]['label'] for k in ids],
                             matrix[keep], [editions.pixels(crop(k)) for k in ids], crop, font)
            evidence['banks'][style] = dict(eligible=len(ids), results=results)
    (out / 'evidence.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), 'utf8')
    for name, bank in evidence['banks'].items():
        print(f"{name}: 可用 {bank['eligible']}，排除 {bank.get('confirmed', bank['eligible'])-bank['eligible']}，"
              f"有图例 {sum(bool(r['refs']) for r in bank['results'].values())} 框")
    return evidence


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pages_path', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--book', required=True)
    parser.add_argument('--first', type=int, required=True)
    parser.add_argument('--style', required=True, help='人工选择：none、twg 或另一份谱本档案代号')
    parser.add_argument('--references', type=Path)
    build(**vars(parser.parse_args()))
