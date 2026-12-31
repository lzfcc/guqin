"""Edition-specific, human-confirmed visual references for locked first readings."""
import hashlib
import json
import re

import numpy as np
from PIL import Image

from . import visual_index as vi
from .pages import REFERENCE_KINDS


BOOKS = vi.ROOT / 'data' / 'knowledge' / 'books'


def frame_crop(image, row):
    """Stack wrapped notation in reading order without adjacent actions."""
    if not row.get('parts'):
        return image.crop(row['box'])
    pieces = [image.crop(box) for box in row['parts']]
    width = max(piece.width for piece in pieces)
    result = Image.new(image.mode, (width, sum(piece.height for piece in pieces)), 'white')
    y = 0
    for piece in pieces:
        result.paste(piece, ((width - piece.width) // 2, y))
        y += piece.height
    return result


def profile(name):
    if not re.fullmatch('[a-z][a-z0-9-]*', name):
        raise ValueError(f'无效谱本代号：{name}')
    path = BOOKS / f'{name}.json'
    if not path.exists():
        return {}
    data = json.loads(path.read_bytes())
    if not re.fullmatch(rf'{name}-v[1-9]\d*', data['baseline']):
        raise ValueError(f'档案基线与代号不符：{name}')
    if 'rules' in data:
        data['rules'] = (BOOKS / data['rules']).read_text('utf8')
    if 'checks' in data:
        rules = json.loads((BOOKS.parent / data['checks']).read_bytes())
        data['prompts'] = [rule['prompt'] for rule in rules.values() if rule.get('prompt')]
    return data


def printed_examples(name, info, *, before):
    """Read the edition's printed legend, never a source of human confirmations."""
    index = BOOKS / f'{name}-atlas.json'
    image = index.with_suffix('.webp')
    if vi.digest(index) != info['atlasHash']:
        raise ValueError('指法图例索引摘要不符')
    atlas = json.loads(index.read_bytes())
    if vi.digest(image) != atlas['sha256']:
        raise ValueError('指法图版摘要不符')
    w, h = atlas['cell']
    with Image.open(image) as sheet:
        for i, item in enumerate(atlas['items']):
            page = int(item['id'].split('-')[0])
            if page >= before:
                continue
            row, col = divmod(i, sheet.width // w)
            crop = sheet.crop((col*w, row*h, (col+1)*w, (row+1)*h))
            yield item['id'], item['kind'], item['label'], crop


def usable(text):
    return isinstance(text, str) and text.strip() and not re.search('待辨|未辨|待考|[？?]', text)


def confirmed(book, baseline, snapshot=None):
    rows = {r['id']: (int(n), r) for n, page in book['pages'].items()
            for r in page['regions'] if r['kind'] in REFERENCE_KINDS}
    labels = {k: r['candidate'] for k, (_, r) in rows.items()
              if r.get('confirmedReading') is True and usable(r['candidate'])}
    if snapshot is None:
        return labels
    if (snapshot.get('version') != 'guqin.book.references/1'
            or snapshot.get('baseline') != baseline or snapshot.get('sha256') != book['sha256']
            or not isinstance(snapshot.get('entries'), list)):
        raise ValueError('校例快照格式、版本或谱本不符，请重新导出')
    seen = set()
    for entry in snapshot['entries']:
        key = entry['id']
        if key in seen or key not in rows:
            raise ValueError(f'重复或未知校例：{key}')
        seen.add(key)
        n, row = rows[key]
        text = entry['reading']
        if (type(entry['page']) is not int or entry['page'] != n
                or entry['original'] != row['candidate'] or not usable(text)
                or (row.get('confirmedReading') and row['candidate'] != text)):
            raise ValueError(f'校例页码、原读、保护校文或确认读法冲突：{key}')
        labels[key] = text
    return labels


def pixels(image):
    mask = image.convert('L').point(lambda x: 255 if x < 150 else 0)
    return hashlib.sha256(str(mask.size).encode() + mask.tobytes()).digest()


def rank(queries, matrix, query_pixels, bank_pixels, *, limit=3):
    """Rank crops without using candidate labels to order or break ties."""
    for start in range(0, len(queries), 128):
        part = queries[start:start+128]
        scores = .65 * (part[:, 0] @ matrix[:, 0].T) + .35 * (part[:, 1] @ matrix[:, 1].T)
        for j, row in enumerate(scores, start):
            best = []
            for index in np.argsort(-row, kind='stable'):
                if bank_pixels[index] != query_pixels[j]:
                    best.append(int(index))
                    if len(best) == limit:
                        break
            yield best


def load_book(name, config, snapshot_path=None):
    path = snapshot_path or vi.ROOT / 'output' / 'references' / f'{name}-references.json'
    snapshot = json.loads(path.read_bytes()) if snapshot_path or path.exists() else None
    if not config:
        if snapshot is not None:
            raise ValueError(f'{name} 尚未建档，无法核验校例')
        return {}, {}
    book = json.loads((vi.ROOT / 'data' / 'baselines' / f"{config['baseline']}.json").read_bytes())
    if book['sha256'] != config['sha256']:
        raise ValueError(f'{name} 基线与谱本摘要不符')
    return book, confirmed(book, config['baseline'], snapshot)


def examples(name, book, labels, *, before=None, excluded=()):
    public = profile(name).get('publicImages', {})
    for number, page in book.get('pages', {}).items():
        n = int(number)
        if before is not None and n >= before:
            continue
        rows = [r for r in page['regions'] if r['id'] in labels]
        if not rows:
            continue
        filename = page.get('source', f'p{n:03}.jpg')
        path = vi.ROOT / 'output' / name / filename
        preview = not path.exists()
        if preview:
            path = vi.ROOT / 'web' / name / page.get('source', f'p{n:03}.webp')
        digest = vi.digest(path)
        original = page.get('sha256')
        expected = public.get(original, original) if preview else original
        if original and digest != expected:
            raise ValueError(f'校例图摘要不符：{path}')
        if digest in excluded or (original and (original in excluded or public.get(original) in excluded)):
            continue
        with Image.open(path) as source:
            image = source.convert('L')
            if list(image.size) != page['imageSize']:
                if not preview or ('source' in page and original not in public) or path.suffix != '.webp':
                    raise ValueError(f'校例图尺寸不符：{path}')
                image = image.resize(page['imageSize'])
            for row in rows:
                key = row['id']
                yield key, row['kind'], labels[key], frame_crop(image, row)
