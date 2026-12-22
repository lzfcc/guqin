import argparse
import base64
import json
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
REVIEWS = ROOT / 'data' / 'reviews'


def review_path(path):
    """Accept the former repository-root paths, never shadow an explicit file."""
    if (path.name in ('guqin-columns-review.json', 'jianzipu-review.json')
            and path.resolve().parent == ROOT and not path.exists()):
        return REVIEWS / path.name
    return path


def classify(boundary, verdict, reading, original):
    if boundary == '应拆开':
        return 'split', None, None
    if boundary != '合适' or verdict not in ('相符', '部分相符', '不符', '修订'):
        return 'pending', None, None
    label = reading.strip()
    if not label and verdict == '相符':
        label = original.strip()
    if not label or any(mark in label for mark in ('？', '?', '/', '／', '待辨')):
        return 'pending', None, None
    return 'reference', label, 'reading' if reading.strip() else 'accepted'


def column_examples(column, strips, output):
    left, top = column['origin']
    with Image.open(strips / f"{column['id']}.png") as strip:
        for region in column['regions']:
            x1, y1, x2, y2 = region['box']
            if not (left <= x1 < x2 <= left + strip.width and top <= y1 < y2 <= top + strip.height):
                raise ValueError(f"区域超出列图: {region['id']}")
            review = region['review']
            candidate = region['candidates'][-1]
            verdict = review['verdicts'][candidate['method']]
            state, label, basis = classify(review['boundary'], verdict, review['reading'], candidate['text'])
            name = f"{region['id']}.png"
            crop = strip.crop((x1-left, y1-top, x2-left, y2-top))
            crop.info.clear()
            with (output / name).open('xb') as stream:
                crop.save(stream, format='PNG')
            yield dict(region, columnId=column['id'], source=column['source'], image=name,
                       state=state, label=label, basis=basis)


def single_examples(records, samples, output):
    by_id = {row['id']: row for row in records}
    if len(by_id) != len(records) or set(by_id) != {sample['id'] for sample in samples}:
        raise ValueError('单字评审编号重复或与样本不匹配')
    for sample in samples:
        row = by_id[sample['id']]
        key = f"twg-{sample['id']}"
        name = key + '.jpg'
        if row['filename'] != name or any(row[field] != sample[field] for field in ('piece', 'page', 'label')):
            raise ValueError(f'单字出处或标签不匹配: {key}')
        if row['status'] not in ('未校', '相符', '修订', '存疑'):
            raise ValueError(f'无效单字状态: {key}')
        state, label, basis = classify('合适', row['status'], row['reading'], row['label'])
        with (output / name).open('xb') as stream:
            stream.write(base64.b64decode(sample['jpeg'], validate=True))
        yield dict(id=key, kind='谱字', source='Jianzipu-13k', image=name, review=row,
                   state=state, label=label, basis=basis)


def build(columns_path, singles_path, output):
    if output.exists():
        raise FileExistsError(f'不会覆盖已有谱例库: {output}')
    singles = json.loads(singles_path.read_text(encoding='utf-8-sig'))
    if singles['version'] != 1 or singles['source'] != 'https://doi.org/10.5281/zenodo.24437901':
        raise ValueError('不支持的单字评审版本或来源')
    # Use the same conversion and fixed-layout checks as the offline review page.
    data = json.loads(subprocess.check_output(['node', '-e', r"""
        const fs = require('node:fs');
        const columns = require('./data/samples/columns/columns.js');
        const {fromReview, draftsFromResult} = require('./src/guqin/result.js');
        const review = JSON.parse(fs.readFileSync(process.argv[1], 'utf8').replace(/^\uFEFF/, ''));
        const result = fromReview(review, require('./data/samples/columns/refs.json'));
        draftsFromResult(result, columns);
        result.columns.forEach((col,i) => col.origin = columns[i].origin);
        const samples = require('node:vm').runInNewContext(fs.readFileSync('data/samples/samples.js','utf8')+';samples');
        process.stdout.write(JSON.stringify({result,samples}));
    """, str(columns_path.resolve())], cwd=ROOT))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / 'library'
        stage.mkdir()
        result = data['result']
        entries = [item for col in result['columns'] for item in column_examples(col, ROOT / 'data' / 'samples' / 'columns', stage)]
        entries.extend(single_examples(singles['records'], data['samples'], stage))
        manifest = {
            'version': 'guqin.library/0.1',
            'coordinates': result['coordinates'],
            'columns': [{k: v for k, v in col.items() if k != 'regions'} for col in result['columns']],
            'Jianzipu-13k': {k: singles[k] for k in ('source', 'creator', 'license')},
            'entries': entries,
        }
        (stage / 'library.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf8')
        # Windows can briefly hold a newly written image open during directory rename.
        for attempt in range(4):
            try:
                stage.rename(output)
                break
            except PermissionError as error:
                if getattr(error, 'winerror', None) not in (5, 32) or attempt == 3 or output.exists():
                    raise
                time.sleep(0.1 * (attempt + 1))
    return Counter(item['state'] for item in entries)


def main():
    parser = argparse.ArgumentParser(description='由六列与天闻阁单字评审建立本地谱例库')
    parser.add_argument('columns', type=Path, help='六列 v2 评审 JSON')
    parser.add_argument('singles', type=Path, help='天闻阁单字评审 JSON')
    parser.add_argument('output', type=Path, help='新建的本地谱例目录')
    args = parser.parse_args()
    print(json.dumps(build(review_path(args.columns), review_path(args.singles), args.output)))
