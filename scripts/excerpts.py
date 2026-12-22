# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==12.1.1"]
# ///
import argparse
import json
import re
import sys
from pathlib import Path

from PIL import Image


VERSION = 'guqin.result/0.1'
COORDINATES = 'original-pixel-xyxy-exclusive'
SAFE_ID = re.compile(r'[A-Za-z0-9._-]+\Z')


def extract_regions(image_path, result, output_dir, source=None):
    if result.get('version') != VERSION or result.get('coordinates') != COORDINATES:
        raise ValueError('仅支持 guqin.result/0.1 原图像素坐标')
    columns = result.get('columns')
    if not isinstance(columns, list) or not columns:
        raise ValueError('结果中没有谱列')
    if any(not isinstance(column, dict) or not isinstance(column.get('source'), str) or
           not column['source'] for column in columns):
        raise ValueError('谱列缺少来源标识')
    sources = {column['source'] for column in columns}
    if source is None:
        if len(sources) != 1:
            raise ValueError('结果包含多个来源，请指定 --source')
        source = next(iter(sources))
    selected = [column for column in columns if column['source'] == source]
    if not selected:
        raise ValueError(f'结果中没有来源: {source}')

    output_dir = Path(output_dir)
    planned = []
    seen_ids = set()
    with Image.open(image_path) as opened:
        image = opened.convert('RGB')
        width, height = image.size
        for column in selected:
            column_id = column.get('id')
            regions = column.get('regions')
            image_size = column.get('imageSize')
            if not isinstance(column_id, str) or not SAFE_ID.fullmatch(column_id):
                raise ValueError('无效列 ID')
            if not isinstance(regions, list):
                raise ValueError(f'列 {column_id} 缺少区域列表')
            if image_size is not None and (
                not isinstance(image_size, list) or len(image_size) != 2 or
                any(type(value) is not int or value <= 0 for value in image_size) or
                image_size != [width, height]
            ):
                raise ValueError(f'原图尺寸与结果不匹配: {column_id}')
            for region in regions:
                region_id = region.get('id') if isinstance(region, dict) else None
                box = region.get('box') if isinstance(region, dict) else None
                if not isinstance(region_id, str) or not SAFE_ID.fullmatch(region_id) or region_id in seen_ids:
                    raise ValueError(f'无效或重复的区域 ID: {region_id}')
                seen_ids.add(region_id)
                if not isinstance(box, list) or len(box) != 4 or any(type(value) is not int for value in box):
                    raise ValueError(f'无效坐标: {region_id}')
                x1, y1, x2, y2 = box
                if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1 or x2 > width or y2 > height:
                    raise ValueError(f'区域越界: {region_id}')
                planned.append((column_id, region_id, box))
        destinations = [output_dir / f'{column_id}--{region_id}.png'
                        for column_id, region_id, _ in planned]
        if len({path.name.casefold() for path in destinations}) != len(destinations):
            raise ValueError('裁片文件名重复，请调整列或区域 ID')
        if any(path.exists() for path in destinations):
            raise FileExistsError('输出目录中已有同名裁片，不会覆盖')
        output_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for destination, (_, _, box) in zip(destinations, planned):
            crop = image.crop(box)
            crop.info.clear()
            with destination.open('xb') as stream:
                crop.save(stream, format='PNG')
            paths.append(destination)
    return paths


def create_review_excerpts():
    root = Path(__file__).resolve().parents[1]
    for filename, suffix, bounds in [
        ('test01.webp', '', (383, 66, 433, 627)),
        ('test01.webp', 'b', (341, 66, 384, 627)),
        ('test02.webp', '', (276, 0, 328, 710)),
        ('test02.webp', 'b', (227, 0, 280, 710)),
        ('test03.jpg', '', (302, 40, 378, 996)),
        ('test03.jpg', 'b', (236, 40, 307, 996)),
    ]:
        with Image.open(root / filename) as image:
            excerpt = image.convert('RGB').crop(bounds)
            excerpt.info.clear()
            excerpt.save(root / 'data' / 'samples' / 'columns' / (Path(filename).stem + suffix + '.png'))


def main(argv=None):
    parser = argparse.ArgumentParser(description='按 guqin.result/0.1 坐标从原图裁出区域')
    parser.add_argument('image', help='原始页面图片')
    parser.add_argument('result', help='guqin.result/0.1 JSON 文件')
    parser.add_argument('output', help='裁片输出目录')
    parser.add_argument('--source', help='结果中的页面来源标识；多页结果必填')
    args = parser.parse_args(argv)
    result = json.loads(Path(args.result).read_text(encoding='utf-8-sig'))
    paths = extract_regions(args.image, result, args.output, args.source)
    print(f'Extracted {len(paths)} regions')
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 1:
        create_review_excerpts()
    else:
        raise SystemExit(main())