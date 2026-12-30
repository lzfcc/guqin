"""Apply a checked guqin.book.diff/1 to a new, immutable book baseline."""
import argparse
import json
from pathlib import Path


def apply_review(book, source, diff, version, pages):
    if (diff.get('version') != 'guqin.book.diff/1' or not book.get('sha256')
            or diff.get('sha256') != book['sha256'] or source.get('sha256') != book['sha256']
            or not isinstance(diff.get('changes'), list) or not diff['changes']):
        raise ValueError('谱本、差异格式或改动列表不符')
    current = {r['id']: (int(n), r) for n, p in book['pages'].items() for r in p['regions']}
    originals = {r['id']: (int(n), r) for n, p in source['pages'].items() for r in p['regions']}
    changes = {}
    for item in diff['changes']:
        key, page, text = item['id'], item['page'], item['reading']
        if type(page) is not int or page not in pages or key in changes or key not in current or key not in originals:
            raise ValueError(f'{key} 重复、停用或超出指定范围')
        n, old = originals[key]
        current_page, row = current[key]
        if (n != page or current_page != page or item['original'] != old['candidate']
                or old['box'] != row['box'] or old['kind'] != row['kind']
                or row['candidate'] not in (item['original'], text)
                or not isinstance(text, str) or not text.strip()):
            raise ValueError(f'{key} 原读、框界或新校文冲突，需人工核对')
        changes[key] = text
    for key, text in changes.items():
        _, row = current[key]
        if row['candidate'] != text:
            row[f'previousV{version}'] = row['candidate']
            row.setdefault('previous', row['candidate'])
        row.pop('formatOnly', None)
        row.pop('alternatives', None)
        row.update(candidate=text, confidence='高', confidenceScore=1.0, confirmedReading=True,
                   basis=f"琴人手校（{diff['baseline']} 回传）。")
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('diff', type=Path)
    parser.add_argument('--pages', nargs=2, type=int, required=True, metavar=('FIRST', 'LAST'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    version = int(args.baseline.stem.removeprefix('sqmp-v'))
    book = json.loads(args.baseline.read_bytes())
    diff = json.loads(args.diff.read_bytes())
    origin = int(diff['baseline'].removeprefix('sqmp-v'))
    if not 1 <= origin <= version or diff['baseline'] != f'sqmp-v{origin}':
        parser.error('导出基线版本不符')
    source = json.loads(args.baseline.with_name(f'sqmp-v{origin}.json').read_bytes())
    changes = apply_review(book, source, diff, version, range(args.pages[0], args.pages[1]+1))
    with args.output.open('x', encoding='utf8') as f:
        json.dump(book, f, ensure_ascii=False, separators=(',', ':'))
    print(f'琴人手校 {len(changes)} 框：{args.output}')


if __name__ == '__main__':
    main()
