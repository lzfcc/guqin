import argparse
import hashlib
import json
import sys
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import components, focus, roles, visual_index as vi
from .library import build as build_library
from .pages import region_routes


def prepare(library, archive):
    if not library.exists():
        reviews = vi.ROOT / 'data' / 'reviews'
        build_library(reviews / 'guqin-columns-review.json', reviews / 'jianzipu-review.json', library)
    visual, _ = vi.inputs(archive, library)
    paths = []
    for name, signature, builder, args in (
            ('visual', visual, vi.build, (archive, library)),
            ('roles', roles.signature(archive), roles.build, (archive,))):
        fingerprint = hashlib.sha256(json.dumps(signature, sort_keys=True).encode()).hexdigest()
        path = vi.ROOT / 'output' / 'indexes' / f'{name}-{fingerprint[:16]}.npz'
        if not path.exists():
            print(f'构建 {path.name}：{builder(path, *args)} 条')
        paths.append(path)
    return tuple(paths)


def examples(row):
    # Reserve two slots for upper-component matches; don't repeat a label.
    whole, head = row['whole'], row['head']
    chosen = {}
    for item in whole[:3] + head + whole[3:]:
        key = ''.join(item['label'].split()).replace('·', '')
        chosen.setdefault(key, item)
        if len(chosen) == 5:
            break
    return list(chosen.values())


def draw_label(sheet, x, y, caption, font, color='black'):
    label = Image.new('RGB', (int(font.getlength(caption)) + 6, 28), 'white')
    ImageDraw.Draw(label).text((2, 0), caption, font=font, fill=color)
    label.thumbnail((156, 28))
    sheet.paste(label, (x + (160-label.width)//2, y))


def cell(sheet, col, line, image, caption, font):
    tile = ImageOps.contain(image.convert('RGB'), (146, 146))
    x, y = col * 160, line * 180
    sheet.paste(tile, (x + (160-tile.width)//2, y + (150-tile.height)//2))
    draw_label(sheet, x, y + 150, caption, font)


def component_row(sheet, line, image, box, result, library, refs, font, labelled):
    y = line * 360
    caption = '待核候选' if labelled else 'hypotheses'
    cell(sheet, 0, line*2, image.crop(box), f'Q{line+1} {caption}', font)
    if not result['candidates']:
        return
    fields = result['candidates'][0]['fields'].copy()
    if 'review' in result and 'modifier' not in fields and len(fields) < 6:
        modifiers = result['matches']['slide']['modifier']
        if modifiers:
            fields['附笔待核' if labelled else 'modifier?'] = modifiers[0]
    for col, (slot, match) in enumerate(fields.items(), 1):
        cell(sheet, col, line*2, image.crop(match['box']), slot, font)
        with Image.open(library / refs[match['id']]['image']) as ref:
            caption = match['id'] + (' ' + match['value'] if labelled else '')
            cell(sheet, col, line*2+1, ref.crop(match['refBox']), caption, font)
    for n, item in enumerate(result['candidates']):
        caption = item['text'] if labelled else item['layout']
        draw_label(sheet, 0, y+190+n*40, caption, font, '#855000')


def role_row(sheet, line, image, box, result, dataset, metadata, font, labelled):
    title = '单拨待核' if labelled else 'single?'
    cell(sheet, 0, 2*line, image.crop(box), f'Q{line+1} {title}', font)
    if not result['candidates']:
        draw_label(sheet, 0, 360*line+190, '无有效组合' if labelled else 'No match', font)
        return
    first = result['candidates'][0]
    for col, (slot, rank) in enumerate(zip(roles.SLOTS, first['ranks'], strict=True), 1):
        ref = result['fields'][slot][rank]
        cell(sheet, col, 2*line, image.crop(result['boxes'][slot]), slot, font)
        example = vi.glyph(dataset, metadata[ref['id']])
        value = ref['value'] or '未写'
        caption = f"{ref['id']} {value}" if labelled else ref['id']
        cell(sheet, col, 2*line+1, example.crop(ref['refBox']), caption, font)
    for n, item in enumerate(result['candidates']):
        text = item['text'] if labelled else f"#{n+1} {item['score']:.3f}"
        draw_label(sheet, 0, line*360+190+n*40, text, font, '#855000')


def focus_sheets(output, page_no, image, boxes, questions, dataset, metadata, font, labelled):
    for start in range(0, len(questions), 5):
        group = questions[start:start+5]
        name = f'focus-{page_no:02}-{start//5+1:03}.png'
        sheet = Image.new('RGB', (960, 180*len(group)), 'white')
        for line, q in enumerate(group):
            q.update(sheet=name, line=line+1)
            cell(sheet, 0, line, image.crop(boxes[q['id']]), q['id'], font)
            cell(sheet, 1, line, image.crop(q['box']), q['slot'], font)
            for col, option in enumerate(q['choices'], 2):
                ref = vi.glyph(dataset, metadata[option['id']])
                caption = option['value'] or '未写'
                if q['slot'] == 'modifier':
                    caption = option['label']
                else:
                    ref = ref.crop(option['box'])
                cell(sheet, col, line, ref, caption if labelled else option['id'], font)
            if q['peer']:
                cell(sheet, 5, line, image.crop(boxes[q['peer']]), 'peer ' + q['peer'], font)
        sheet.save(output / name)


def build(pages_path, root, output, library, index=None, archive=vi.ARCHIVE, exclude=(), *, role_index=None, auto=False):
    if output.exists():
        raise FileExistsError(f'不会覆盖已有图例: {output}')
    pages = json.loads(pages_path.read_bytes())
    routes = {p['source']: region_routes(p) for p in pages['pages']}
    if not any(route['notation'] for route in routes.values()):
        if not pages['pages'] or any(not p['regions'] for p in pages['pages']):
            raise ValueError('没有待复核的区域')
        vi.validate_sources(pages, root)
        output.mkdir(parents=True)
        evidence = dict(baseline=vi.digest(pages_path), routes=routes, results={})
        (output / 'evidence.json').write_text(json.dumps(evidence, ensure_ascii=False), encoding='utf8')
        print('仅有汉字或圈记，跳过谱例检索，按原图复核文字。')
        return
    if auto:
        index, role_index = prepare(library, archive)
    role_data = roles.load(role_index, archive) if role_index else None
    contrasts = focus.contrasts(role_data) if role_data else {}
    questions = []
    refs = {r['id']: r for r in vi.references(library)}
    extra = components.extra_references() if library.resolve() == (vi.ROOT / 'output' / 'library').resolve() else {}
    component_refs = {**extra, **refs}
    parts = components.catalog(library, component_refs)
    if index is None:
        records = [{k: r[k] for k in ('id', 'source', 'kind', 'label', 'basis')} for r in refs.values()]
        features = []
        for r in refs.values():
            with Image.open(library / r['image']) as image:
                features.append(vi.vectors(image))
        matrix = np.stack(features)
    else:
        records, matrix = vi.load(index, archive, library)
    marks = [r for r in extra.values() if r['kind'] == '小字' and r['id'] not in refs]
    if marks:
        mark_vectors = []
        for mark in marks:
            with Image.open(mark['image']) as image:
                mark_vectors.append(vi.vectors(image))
            records.append({k: v for k, v in mark.items() if k != 'image'})
        matrix = np.concatenate((matrix, np.stack(mark_vectors)))
    keep = [i for i, r in enumerate(records) if r['source'] not in exclude]
    sources = components.RULES['sources']
    results = vi.query_pages(([records[i] for i in keep], matrix[keep]), pages, root, sources=sources)
    if not results:
        raise ValueError('没有可供对照的谱字或小字')
    labelled = sys.platform == 'win32' and Path(r'C:\Windows\Fonts\msyh.ttc').exists()
    font = ImageFont.truetype('msyh.ttc', 17) if labelled else ImageFont.load_default(size=17)
    output.mkdir(parents=True)
    with ExitStack() as stack:
        if index is not None or role_data is not None:
            dataset = stack.enter_context(ZipFile(archive))
            metadata = {f"twg-{r['index']}": r for r in vi.table(dataset, 'metadata')}
        sheet_no = 0
        for page_no, page in enumerate(pages['pages'], 1):
            boxes = {r['id']: r['box'] for r in page['regions'] if r['id'] in results}
            glyphs = {r['id'] for r in page['regions'] if r['kind'] == '谱字'}
            excluded = set(exclude) | {page['source'], sources.get(page['sha256'])}
            with Image.open(root / page['source']) as image:
                for start in range(0, len(boxes), 5):
                    sheet_no += 1
                    name = f'guide-{sheet_no:03}.png'
                    keys = list(boxes)[start:start+5]
                    sheet = Image.new('RGB', (1120, 180*len(keys)), 'white')
                    count = len(glyphs.intersection(keys))
                    local = Image.new('RGB', (1120, 360*count), 'white') if count else None
                    local_name = f'parts-{sheet_no:03}.png'
                    single = Image.new('RGB', (960, 360*count), 'white') if count and role_data else None
                    single_name = f'roles-{sheet_no:03}.png'
                    local_line = 0
                    for line, key in enumerate(keys):
                        row = results[key]
                        picks = examples(row)
                        row.update(sheet=name, line=line+1, examples=[r['id'] for r in picks])
                        cell(sheet, 0, line, image.crop(boxes[key]), f'Q{start+line+1}', font)
                        for col, ref in enumerate(picks, 1):
                            caption = chr(64+col)
                            if labelled:
                                caption += ' ' + ref['label']
                            if ref['id'] in component_refs:
                                with Image.open(library / component_refs[ref['id']]['image']) as im:
                                    tile = im.convert('RGB')
                            else:
                                tile = vi.glyph(dataset, metadata[ref['id']])
                            cell(sheet, col, line, tile, caption, font)
                        if row.get('peers'):
                            peer = row['peers'][0]['id']
                            cell(sheet, 6, line, image.crop(boxes[peer]), 'peer', font)
                        if key in glyphs:
                            box = boxes[key]
                            result = components.recognize(parts, image.crop(box), tuple(box[:2]), excluded)
                            result.update(sheet=local_name, line=local_line+1)
                            row['components'] = result
                            component_row(local, local_line, image, box, result, library, component_refs, font, labelled)
                            if single is not None:
                                prediction = roles.query(role_data, image.crop(box), tuple(box[:2]), excluded)
                                prediction.update(sheet=single_name, line=local_line+1)
                                row['roles'] = prediction
                                role_row(single, local_line, image, box, prediction, dataset, metadata, font, labelled)
                            local_line += 1
                        elif row['whole'] and row['whole'][0]['id'] in extra:
                            box = boxes[key]
                            row['mark'] = components.recognize(parts, image.crop(box), tuple(box[:2]),
                                                               excluded, kind='小字')
                    sheet.save(output / name)
                    if local is not None:
                        local.save(output / local_name)
                    if single is not None:
                        single.save(output / single_name)
                if role_data and 'Jianzipu-13k' not in excluded:
                    pending = list(focus.questions(page['regions'], results, contrasts))
                    focus_sheets(output, page_no, image, boxes, pending, dataset, metadata, font, labelled)
                    questions.extend(pending)
    evidence = dict(baseline=vi.digest(pages_path), index=vi.digest(index) if index else None,
                    components=vi.digest(components.KNOWLEDGE),
                    componentImages={k: vi.digest(r['image']) for k, r in extra.items()},
                    library=vi.digest(library / 'library.json'), excluded=list(exclude), results=results)
    if role_index:
        evidence['roleIndex'] = vi.digest(role_index)
        evidence['roleWeights'] = dict(zip(roles.SLOTS, roles.LOCAL_WEIGHT, strict=True))
        (output / 'focus.json').write_text(json.dumps(questions, ensure_ascii=False, indent=2), encoding='utf8')
        print(f'分歧复核：{len(questions)} 项，详见 focus.json')
    evidence['quarantined'] = sorted(vi.QUARANTINE)
    (output / 'evidence.json').write_text(json.dumps(evidence, ensure_ascii=False), encoding='utf8')
    for key, row in results.items():
        labels = {r['id']: r['label'] for r in row['whole'] + row['head']}
        legend = ' '.join(f'{chr(65+i)}={labels[k]}' for i, k in enumerate(row['examples']))
        print(f"{row['sheet']}:{row['line']} {key} {legend or '无异源参考'}")
        if 'components' in row:
            result = row['components']
            options = ' / '.join(c['text'] for c in result['candidates'])
            peer = row.get('wholePeer')
            other = f" 整字对照 {peer['id']} ({peer['score']})" if peer else ''
            print(f"  {result['sheet']}:{result['line']} 构件假设：{options or '无匹配'}{other}")
            if 'review' in result:
                print(f"  {result['review']}")
        if 'roles' in row:
            prediction = row['roles']
            options = ' / '.join(c['text'] for c in prediction['candidates'])
            print(f"  {prediction['sheet']}:{prediction['line']} 单拨假设：{options or prediction['status']}")


def main():
    sys.stdout.reconfigure(encoding='utf8')
    parser = argparse.ArgumentParser(description='拼接目标、带释读的参考例和同页近邻')
    parser.add_argument('pages', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--library', type=Path, default=vi.ROOT / 'output' / 'library')
    parser.add_argument('--auto', action='store_true', help='自动重建缺失的小库及版本化双索引')
    parser.add_argument('--index', type=Path, help='指定时使用已建完整索引，否则仅用已校谱例')
    parser.add_argument('--roles', type=Path, help='额外加载单拨角色索引，保留整字和构件候选')
    parser.add_argument('--archive', type=Path, default=vi.ARCHIVE)
    parser.add_argument('--exclude-source', action='append', default=[])
    args = parser.parse_args()
    if args.auto and (args.index or args.roles):
        parser.error('--auto 与 --index、--roles 不能同时使用')
    build(args.pages, args.root, args.output, args.library, args.index, args.archive, args.exclude_source,
          role_index=args.roles, auto=args.auto)
