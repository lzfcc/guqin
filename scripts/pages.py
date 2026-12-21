# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
import argparse
import base64
import hashlib
import json
import subprocess
from pathlib import Path

from PIL import Image

if __package__:
    from .second_read import v2_fingerprint
else:
    from second_read import v2_fingerprint


ROOT = Path(__file__).resolve().parents[1]
KINDS = ('谱字', '小字', '题署', '歌词', '圈记')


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
        with Image.open(ROOT / 'review' / f'{name}.png') as strip:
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


def build(images, folder, output, history=None, second_read=None):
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
            "console.log(JSON.stringify(Object.fromEntries(require('./review/columns.js')"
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
            attach_history(page, im.convert('RGB'), columns, layouts)
            sources.append(f'data:{im.get_format_mimetype()};base64,{base64.b64encode(raw).decode()}')
            pages.append(page)
    data = dict(version='guqin.pages/1', coordinates='original-pixel-xyxy-exclusive',
                pages=pages, kinds=KINDS)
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
    template = (ROOT / 'review' / 'pages.html').read_text('utf8')
    script = (ROOT / 'review' / 'pages.js').read_text('utf8')
    html = template.replace('/* editor */', script).replace('/* images */', json.dumps(sources))
    html = html.replace('/* fingerprint */', fingerprint)
    html = html.replace('/* pages */', payload.replace('<', '\\u003c'))
    output.mkdir(parents=True)
    (output / 'review.html').write_text(html, encoding='utf8')
    (output / 'result.json').write_text(payload, encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='把已判读的整页 TSV 与原图打包成离线复校页')
    parser.add_argument('images', type=Path, nargs='+')
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--history', type=Path)
    parser.add_argument('--second-read', type=Path, help='使用已冻结的 V2 释读预填')
    args = parser.parse_args()
    build(args.images, args.data, args.output, args.history, args.second_read)
