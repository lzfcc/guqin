# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Audit a book baseline with lightweight local visual classifiers (hui 10-13 & core action)."""
import argparse
import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin.local_classifier import apply_alerts, audit_book


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--root', type=Path, required=True, help='扫描/校正图目录')
    parser.add_argument('--book', help='可选谱本代号，自动按页隔离加载本谱已确认校例适配')
    parser.add_argument('--min-margin', type=float, default=0.20, help='仅输出高于该置信间隔的矛盾')
    parser.add_argument('--pages', type=int, nargs='+', help='仅扫描指定页码')
    parser.add_argument('--output', type=Path, help='可选 JSON 报告输出路径')
    parser.add_argument('--apply', type=Path, help='将高置信矛盾写入备读并另存到指定基线 JSON')
    args = parser.parse_args()
    report = audit_book(args.baseline, args.root, book_name=args.book,
                        min_margin=args.min_margin, pages=set(args.pages) if args.pages else None)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    if args.apply:
        book = json.loads(args.baseline.read_bytes())
        count = apply_alerts(book, report['alerts'])
        args.apply.write_text(json.dumps(book, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
        print(f'已写入 {count} 条分类器备读 → {args.apply}')
    print(f"{report['baseline']} 扫描完成：{report['scanned']}，高置信矛盾 {report['alertCount']} 项（margin>={args.min_margin}）")
    for item in report['alerts'][:25]:
        flag = ' [手校]' if item['confirmed'] else ''
        print(f"  {item['id']} ({item['taskTitle']}): 现读={item['candidate']}({item['currentSlot']}) vs 分类器={item['predictedSlot']} margin={item['margin']}{flag}")


if __name__ == '__main__':
    main()
