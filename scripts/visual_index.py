# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
import argparse
import hashlib
import inspect
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

if __package__:
    from .retrieve import ARCHIVE, CORRECTIONS, ORIGINAL, ROOT, features, glyph, ink, metadata, table
else:
    from retrieve import ARCHIVE, CORRECTIONS, ORIGINAL, ROOT, features, glyph, ink, metadata, table


# Tianwenge v1.0 S11: consecutive image/label disagreements around #5286.
# Keep the archive and existing feature caches intact pending editorial review.
QUARANTINE = frozenset(f'twg-{i}' for i in range(5274, 5292))


def reviewed_pool(records, matrix):
    keep = [i for i, r in enumerate(records) if r['id'] not in QUARANTINE]
    if len(keep) == len(records):
        return records, matrix
    return [records[i] for i in keep], matrix[keep]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def vectors(image):
    gray = image.convert('L')
    bounds = gray.point(lambda p: 255 if p < 150 else 0).getbbox()
    if not bounds:
        raise ValueError('未检测到墨迹')
    x, y, u, v = bounds
    # A visual proxy for the upper component, not a semantic segmentation.
    head = gray.crop((x, y, u, y + max(1, round((v-y)*0.4))))
    matrix = np.stack([features(part)[1] for part in (gray, head)])
    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)


def references(library):
    path = library / 'library.json'
    manifest = json.loads(path.read_text('utf8'))
    if manifest['version'] != 'guqin.library/0.1':
        raise ValueError('不支持的谱例库版本')
    refs = [r for r in manifest['entries'] if r['state'] == 'reference']
    if len({r['id'] for r in refs}) != len(refs) or any(not r['label'] for r in refs):
        raise ValueError('参考谱例编号重复或缺少标签')
    return refs


def inputs(archive, library):
    path = library / 'library.json'
    refs = references(library)
    rules = ''.join(inspect.getsource(f) for f in (ink, features, vectors, entries))
    signature = dict(version='guqin.index/1', archive=digest(archive), corrections=digest(CORRECTIONS), library=digest(path),
                     images={r['id']: digest(library / r['image']) for r in refs},
                     rules=hashlib.sha256(rules.encode()).hexdigest(),
                     numpy=np.__version__, pillow=Image.__version__)
    return signature, refs


def entries(archive, library, refs):
    reviewed = {r['id'] for r in refs}
    with ZipFile(archive) as dataset:
        reserved = {f"twg-{r['index']}" for r in table(dataset, 'splits/holdout_S10')}
        for r in metadata(dataset):
            key = f"twg-{r['index']}"
            if key in reserved or key in reviewed:
                continue
            yield dict(id=key, source='Jianzipu-13k', kind='谱字', label=r['label'],
                       basis='dataset', piece=r['piece']), glyph(dataset, r)
    for r in refs:
        if r['id'] not in reserved:
            with Image.open(library / r['image']) as im:
                yield {k: r[k] for k in ('id', 'source', 'kind', 'label', 'basis')}, im


def build(path, archive, library):
    if path.exists():
        raise FileExistsError(f'不会覆盖索引，请另选路径: {path}')
    signature, refs = inputs(archive, library)
    records, matrix = [], []
    for record, image in entries(archive, library, refs):
        records.append(record)
        matrix.append(vectors(image))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        np.savez(stream, signature=json.dumps(signature), records=json.dumps(records, ensure_ascii=False),
                 matrix=np.stack(matrix))
    return len(records)


def load(path, archive, library):
    signature, _ = inputs(archive, library)
    with np.load(path, allow_pickle=False) as cache:
        if json.loads(cache['signature'].item()) != signature:
            raise ValueError('谱例数据或特征规则已变化，请重建索引')
        records = json.loads(cache['records'].item())
        matrix = cache['matrix']
        if matrix.shape != (len(records), 2, 512) or not np.isfinite(matrix).all():
            raise ValueError('索引特征损坏，请重建索引')
        return reviewed_pool(records, matrix)


def nearest(index, query, kind, exclude):
    records, matrix = index
    scores = np.einsum('ijk,jk->ij', matrix, query)
    result = {}
    for part, name in enumerate(('whole', 'head')):
        matches = {}
        for i in np.argsort(-scores[:, part], kind='stable'):
            r = records[i]
            if r['kind'] != kind or r['source'] == exclude:
                continue
            label = ''.join(r['label'].split()).replace('·', '')
            matches.setdefault(label, dict(r, score=round(float(scores[i, part]), 6)))
            if len(matches) == 5:
                break
        result[name] = list(matches.values())
    return result


def search(index, image, kind, exclude):
    return nearest(index, vectors(image), kind, exclude)


def query_pages(index, pages, root, *, sources=None):
    if pages['version'] != 'guqin.pages/1' or pages['coordinates'] != 'original-pixel-xyxy-exclusive':
        raise ValueError('需要原图像素坐标的 guqin.pages/1')
    results = {}
    for page in pages['pages']:
        path = root / page['source']
        if digest(path) != page['sha256']:
            raise ValueError(f'原图摘要不匹配: {path}')
        source = (sources or {}).get(page['sha256'], page['source'])
        glyphs = {}
        with Image.open(path) as image:
            for r in page['regions']:
                if r['kind'] not in ('谱字', '小字'):
                    continue
                x, y, u, v = r['box']
                if r['id'] in results or not (0 <= x < u <= image.width and 0 <= y < v <= image.height):
                    raise ValueError(f"重复编号或框越界: {r['id']}")
                query = vectors(image.crop(r['box']))
                results[r['id']] = nearest(index, query, r['kind'], source)
                if r['kind'] == '谱字':
                    glyphs[r['id']] = query
        # Same-page comparisons use only pixels and IDs, never the page's proposed labels.
        if glyphs:
            ids = list(glyphs)
            matrix = np.stack(list(glyphs.values()))
            whole, heads = matrix[:, 0], matrix[:, 1]
            for pos, (key, scores) in enumerate(zip(ids, heads @ heads.T)):
                results[key]['peers'] = [
                    dict(id=ids[i], score=round(float(scores[i]), 6))
                    for i in np.argsort(-scores, kind='stable')[:6] if ids[i] != key
                ][:5]
                if len(ids) > 1:
                    similarities = whole @ whole[pos]
                    similarities[pos] = -np.inf
                    best = int(np.argmax(similarities))
                    results[key]['wholePeer'] = dict(id=ids[best], score=round(float(similarities[best]), 6))
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='构建或查询已校谱例与天闻阁视觉索引')
    parser.add_argument('--library', type=Path, default=ROOT / 'output' / 'library')
    parser.add_argument('--archive', type=Path, default=ARCHIVE)
    parser.add_argument('--index', type=Path, default=ROOT / 'output' / 'visual.npz')
    modes = parser.add_subparsers(dest='action', required=True)
    modes.add_parser('build')
    single = modes.add_parser('query')
    single.add_argument('image', type=Path)
    single.add_argument('--kind', choices=['谱字', '小字', '标记'], default='谱字')
    single.add_argument('--exclude-source')
    batch = modes.add_parser('pages')
    batch.add_argument('pages', type=Path)
    batch.add_argument('output', type=Path)
    batch.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    paths = args.index, args.archive, args.library
    if args.action == 'build':
        print('索引条目:', build(*paths))
    elif args.action == 'query':
        with Image.open(args.image) as image:
            result = search(load(*paths), image, args.kind, args.exclude_source)
        sys.stdout.reconfigure(encoding='utf8')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        results = query_pages(load(*paths), json.loads(args.pages.read_text('utf8')), args.root)
        with args.output.open('x', encoding='utf8') as stream:
            json.dump(dict(index=digest(args.index), baseline=digest(args.pages), results=results),
                      stream, ensure_ascii=False)
        print('查询框数:', len(results))
