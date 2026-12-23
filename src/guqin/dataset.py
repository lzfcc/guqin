import csv
import io
import json
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / 'guqin-24437901-jianzipu13k_v1.0.zip'
DATA = ROOT / 'data' / 'jianzipu13k'
ARCHIVE = DATA / 'glyphs.zip'
CORRECTIONS = DATA / 'corrections.json'
LEGACY_MASK_FORMAT = b'guqin.mask/1;300x300;black<150'
MASK_FORMAT = b'guqin.mask/2;300x300;black<150'


def table(archive, name):
    with archive.open(f'jianzipu13k/{name}.csv') as stream:
        return list(csv.DictReader(io.TextIOWrapper(stream, encoding='utf-8-sig')))


def corrections():
    data = json.loads(CORRECTIONS.read_bytes())
    if data['dataset'] != 'jianzipu13k_v1.0':
        raise ValueError('修正表数据集版本不匹配')
    changes = {}
    for item in data['corrections']:
        key = item['id']
        if (type(key) is not int or not 1 <= key <= 13607 or key in changes
                or not all(isinstance(item[k], str) and item[k].strip() for k in ('original', 'corrected'))):
            raise ValueError(f'重复或无效的修正：{key}')
        changes[key] = item['original'], item['corrected']
    return changes


def apply_corrections(rows, changes, *, embedded=False):
    result = []
    remaining = changes.copy()
    for row in rows:
        key = int(row['index'])
        if key in changes:
            original, corrected = changes[key]
            if key not in remaining or row['label'] != (corrected if embedded else original):
                raise ValueError(f'修正编号重复或与原标冲突：{key}')
            remaining.pop(key)
            if not embedded:
                row = dict(row, label=corrected, label_chars=str(len(corrected)))
        result.append(row)
    if remaining:
        raise ValueError(f'修正编号不存在：{sorted(remaining)}')
    return result


def metadata(archive):
    rows = table(archive, 'metadata')
    if archive.comment == MASK_FORMAT:
        return apply_corrections(rows, corrections(), embedded=True)
    if archive.comment == LEGACY_MASK_FORMAT or 'jianzipu13k/MANIFEST.csv' in archive.namelist():
        return apply_corrections(rows, corrections())
    return rows


def mask_bytes(image):
    if image.size != (300, 300):
        raise ValueError('原图尺寸必须为 300×300')
    return image.convert('L').point(lambda p: 255 if p >= 150 else 0, mode='1').tobytes()


def glyph(archive, row):
    if archive.comment in (MASK_FORMAT, LEGACY_MASK_FORMAT):
        name = Path(row['filename']).stem
        raw = archive.read(f'jianzipu13k/masks/{name}.bin')
        if len(raw) != 38 * 300:
            raise ValueError(f'位图长度错误：{name}')
        return Image.frombytes('1', (300, 300), raw).convert('L')
    with Image.open(io.BytesIO(archive.read('jianzipu13k/glyphs/' + row['filename']))) as image:
        return image.convert('L')
