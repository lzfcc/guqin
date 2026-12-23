import argparse
import base64
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

from .library import review_path
from .second_read import v2_fingerprint


ROOT = Path(__file__).resolve().parents[2]
LEGACY_KINDS = ('谱字', '小字', '题署', '歌词', '圈记')
KINDS = (*LEGACY_KINDS, '正文')
REFERENCE_KINDS = ('谱字', '小字')


def region_routes(page):
    routes = {'text': [], 'notation': [], 'marks': []}
    for row in page['regions']:
        kind = row['kind']
        if kind not in KINDS:
            raise ValueError(f'未知区域类别：{kind}')
        route = 'notation' if kind in REFERENCE_KINDS else 'marks' if kind == '圈记' else 'text'
        routes[route].append(row['id'])
    return routes


def read_regions(path, size):
    regions = []
    for line_no, line in enumerate(path.read_text('utf-8-sig').splitlines(), 1):
        if not line.strip():
            continue
        column, kind, *coords, text = line.split('\t')
        x, y, right, bottom = map(int, coords)
        if not (kind in KINDS and text.strip() and int(column) > 0
                and 0 <= x < right <= size[0] and 0 <= y < bottom <= size[1]):
            raise ValueError(f'{path}:{line_no} 类别、栏号、读法或原图坐标无效')
        regions.append(dict(id=f'{path.stem}-{line_no}', column=int(column), kind=kind,
                            box=[x, y, right, bottom], candidate=text.strip()))
    if not regions:
        raise ValueError(f'{path} 没有分框')
    return regions


def attach_history(page, image, columns, layouts):
    for column in columns:
        if column['source'] != page['source']:
            continue
        name = column['id']
        left, top = layouts[name]
        with Image.open(ROOT / 'data' / 'samples' / 'columns' / f'{name}.png') as strip:
            crop = image.crop((left, top, left + strip.width, top + strip.height))
            if crop.tobytes() != strip.convert('RGB').tobytes():
                raise ValueError(f'{name} 与旧列图不一致，无法关联旧评')
        for old in column['records']:
            a, b, c, d = old['originalPixelXYXY']
            overlaps = []
            for region in page['regions']:
                x, y, u, v = region['box']
                area = max(0, min(c, u) - max(a, x)) * max(0, min(d, v) - max(b, y))
                if area >= .55 * min((c-a)*(d-b), (u-x)*(v-y)):
                    overlaps.append(region)
            # A punctuation dot may lie entirely inside the old glyph box.
            same_kind = [r for r in overlaps if r['kind'] == old.get('aiKind')]
            matches = [r['id'] for r in same_kind or overlaps]
            page['history'].append(dict(old, matches=matches))


def reading_checks(text):
    compact = re.sub(r'[\s·?？]', '', text)
    issues = []
    if '撮' in compact:
        # A number before 撮 may be a position; only inspect the two branches after it.
        branches = compact.split('撮', 1)[1]
        if '酉' in branches or len(re.findall('[一二三四五六七]', branches)) < 2:
            issues.append('撮：分两侧核对弦序，检查艹形散记与下方数字是否误合；也可能承前')
    if re.search(r'[勾剔抹挑托擘打摘散潑泼](?:[八九十零0-9]|$)', compact):
        issues.append('核对弦序（一至七），区分徽位、承前和漏读')
    if re.search(r'散[綽绰注]', compact):
        issues.append('散记与滑音相邻：复看上部是否为指形及徽位，或属于不同声部')
    if re.search(r'·[一二三四五六七]·掐起', re.sub(r'[\s?？]', '', text)):
        issues.append('掐起：核对独立数字是否重复拆读巴形内部笔画')
    return issues


def cross_checks(page, checks):
    repeated = {}
    ambiguous, pairs = [], []
    for row in page['regions']:
        if row['kind'] not in REFERENCE_KINDS:
            continue
        text = re.sub(r'[\s·?？]', '', row['candidate'])
        if re.search(r'(?:足|跪)[一二三四五六七]{1,2}$', text):
            ambiguous.append(row['id'])
        elif re.search(r'撮[一二三四五六七]{2}$', text):
            pairs.append(row['id'])
        elif text and text != '待辨' and row['kind'] == '谱字':
            repeated.setdefault(text, []).append(row)

    if ambiguous:
        group = ambiguous + pairs
        for key in group:
            others = '、'.join(i for i in group if i != key)
            issue = '足形：对照左手跪指与双弦撮法，复查独立横画、夹注、正反交替和上下文'
            checks.setdefault(key, []).append(issue + (f'；同页对照 {others}' if others else ''))

    for rows in repeated.values():
        if sum(bool(re.search('[?？]', r['candidate'])) for r in rows) >= 2:
            ids = '、'.join(r['id'] for r in rows[1:])
            checks.setdefault(rows[0]['id'], []).append(
                f'同读多次存疑：对照 {ids} 的原图和夹注，核查是否同形异义或系统性误读')


def cli_checks(data, compare):
    previous = {}
    if compare:
        prior = json.loads(compare.read_bytes())
        if (prior['version'] != data['version'] or prior['coordinates'] != data['coordinates']
                or len(prior['pages']) != len(data['pages'])):
            raise ValueError('初读格式或页数不一致')
        for before, page in zip(prior['pages'], data['pages'], strict=True):
            if before['sha256'] != page['sha256'] or len(before['regions']) != len(page['regions']):
                raise ValueError('初读原图或框数不一致，改框后请重新初读')
            for old, row in zip(before['regions'], page['regions'], strict=True):
                if any(old[k] != row[k] for k in ('id', 'column', 'box')):
                    raise ValueError(f"初读框不一致：{row['id']}，请重新初读")
                previous[row['id']] = old
    checks = {}
    for page in data['pages']:
        for row in page['regions']:
            text = row['candidate']
            issues = reading_checks(text) if row['kind'] == '谱字' else []
            old = previous.get(row['id'])
            if old and (old['kind'] != row['kind'] or old['candidate'] != text):
                issues.append(f"初读 {old['kind']}「{old['candidate']}」→ {row['kind']}「{text}」：核对改判笔画")
                if re.search('[?？]', old['candidate']) and not re.search('[?？]', text):
                    issues.append('撤销存疑需指出新证据；未解决的构件仍应标疑')
            if issues:
                checks[row['id']] = issues
        cross_checks(page, checks)
    return checks


def context_links(page):
    links = {}
    previous = None
    for row in page['regions']:
        if row['kind'] in ('题署', '正文'):
            previous = None
            continue
        crossing = bool(previous and previous['column'] != row['column'])
        note = row['kind'] in ('小字', '圈记')
        if note or (row['kind'] == '谱字' and ('承前' in row['candidate'] or crossing)):
            links[row['id']] = dict(previous=previous['id'] if previous else None,
                                    crossColumn=crossing,
                                    reason='核对夹注或圈记归属' if note else '核对承前，不自动补写')
        if row['kind'] == '谱字':
            previous = row
    return links


def build(images, folder, output, history=None, second_read=None, *, cli=False, compare=None):
    if compare and not cli:
        raise ValueError('--compare 仅用于 --cli 复读')
    if output.exists():
        raise FileExistsError(f'不会覆盖已有输出: {output}')
    layouts = {}
    columns = []
    if history:
        data = json.loads(history.read_text('utf-8-sig'))
        if data['version'] != 'guqin:columns:20261221:v2':
            raise ValueError('仅支持双列评审 v2 旧评')
        columns = data['columns']
        layouts = json.loads(subprocess.check_output(['node', '-e',
            "console.log(JSON.stringify(Object.fromEntries(require('./data/samples/columns/columns.js')"
            ".map(c=>[c.id,c.origin]))))"], cwd=ROOT))
    if len({p.stem for p in images}) != len(images):
        raise ValueError('页面文件名主干重复')
    pages, sources = [], []
    for path in images:
        raw = path.read_bytes()
        with Image.open(path) as im:
            if im.format not in ('JPEG', 'PNG', 'WEBP') or im.getexif().get(274, 1) != 1:
                raise ValueError(f'请先转为正向 JPEG、PNG 或 WebP: {path}')
            page = dict(source=path.name, sha256=hashlib.sha256(raw).hexdigest(),
                        imageSize=im.size, history=[],
                        regions=read_regions(folder / f'{path.stem}.tsv', im.size))
            if columns:
                attach_history(page, im.convert('RGB'), columns, layouts)
            if cli:
                sources.append(raw)
            else:
                sources.append(f'data:{im.get_format_mimetype()};base64,{base64.b64encode(raw).decode()}')
            pages.append(page)
    # Preserve the fingerprint of previously frozen batches without prose.
    kinds = KINDS if any(r['kind'] == '正文' for p in pages for r in p['regions']) else LEGACY_KINDS
    data = dict(version='guqin.pages/1', coordinates='original-pixel-xyxy-exclusive',
                pages=pages, kinds=kinds)
    payload = json.dumps(data, ensure_ascii=False)
    fingerprint = hashlib.sha256(payload.encode()).hexdigest()
    if second_read:
        frozen = json.loads(second_read.read_text('utf8'))
        if frozen['version'] != 'guqin.second-read/1' or frozen['fingerprint'] != fingerprint:
            raise ValueError('V2 与原始页面指纹不匹配')
        regions = (r for page in pages for r in page['regions'])
        for region, row in zip(regions, frozen['rows'], strict=True):
            if (region['id'] != row['id'] or region['candidate'] != row['v1']
                    or not isinstance(row['v2'], str) or not row['v2'].strip()):
                raise ValueError(f"V2 框号或释读不匹配: {region['id']}")
            region['candidate'] = row['v2']
        data['prefill'] = 'V2'
        payload = json.dumps(data, ensure_ascii=False)
        fingerprint = v2_fingerprint(frozen)
    if cli:
        checks = cli_checks(data, compare)
        context = {}
        output.mkdir(parents=True)
        crops = output / 'crops'
        crops.mkdir()
        for page, raw in zip(pages, sources, strict=True):
            context.update(context_links(page))
            seen = {}
            with Image.open(io.BytesIO(raw)) as image:
                for region in page['regions']:
                    tile = image.crop(region['box'])
                    tile.save(crops / f"{region['id']}.png")
                    low, high = tile.convert('L').getextrema()
                    if region['kind'] == '谱字' and low < 150 <= high:
                        key = tile.size, hashlib.sha256(tile.tobytes()).digest()
                        prior = seen.setdefault(key, region)
                        if prior['candidate'] != region['candidate']:
                            checks.setdefault(region['id'], []).append(f"同像素异读：对照 {prior['id']}")
                    print(f"{region['id']}\t第{region['column']}列\t{region['kind']}\t{region['candidate']}")
        for key, issues in checks.items():
            print(f"复核 {key}：{'；'.join(issues)}")
        routes = {page['source']: region_routes(page) for page in pages}
        (output / 'routes.json').write_text(json.dumps(routes, ensure_ascii=False, indent=2), encoding='utf8')
        (output / 'checks.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2), encoding='utf8')
        (output / 'context.json').write_text(json.dumps(context, ensure_ascii=False, indent=2), encoding='utf8')
        (output / 'result.json').write_text(payload, encoding='utf8')
        return
    template = (ROOT / 'web' / 'pages.html').read_text('utf8')
    script = (ROOT / 'web' / 'pages.js').read_text('utf8')
    html = template.replace('/* editor */', script).replace('/* images */', json.dumps(sources))
    html = html.replace('/* fingerprint */', fingerprint)
    html = html.replace('/* pages */', payload.replace('<', '\\u003c'))
    output.mkdir(parents=True)
    (output / 'review.html').write_text(html, encoding='utf8')
    (output / 'result.json').write_text(payload, encoding='utf8')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='把已判读的整页 TSV 与原图打包成离线复校页')
    parser.add_argument('images', type=Path, nargs='+')
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--history', type=Path)
    parser.add_argument('--cli', action='store_true', help='终端列出释读，只保存 JSON 和原图裁片')
    parser.add_argument('--compare', type=Path, help='同框初读 result.json，列出复读改判')
    parser.add_argument('--second-read', type=Path, help='使用已冻结的 V2 释读预填')
    args = parser.parse_args()
    history = review_path(args.history) if args.history else None
    build(args.images, args.data, args.output, history, args.second_read, cli=args.cli, compare=args.compare)
