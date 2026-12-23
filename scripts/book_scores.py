# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Score an offline book baseline using same-edition visual neighbours."""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.guqin.visual_index import vectors


def score_book(book, root):
    groups = defaultdict(list)
    for number, page in book['pages'].items():
        with Image.open(root / f'p{int(number):03}.jpg') as image:
            if list(image.size) != page['imageSize']:
                raise ValueError(f'第 {number} 页原图尺寸不符')
            for row in page['regions']:
                label = row['candidate'].translate(str.maketrans('踢', '剔', '·？? '))
                feature = vectors(image.crop(row['box']))[0]
                groups[row['kind']].append((row, label, feature))

    for items in groups.values():
        features = np.stack([feature for _, _, feature in items])
        for i, (row, label, feature) in enumerate(items):
            similarity = np.clip(features @ feature, 0, 1)
            # Stay inside the original grade. Similar shapes with different
            # readings lower the score; absence of evidence is neutral.
            neighbours = np.argsort(-similarity, kind='stable')
            votes = [float(similarity[j]) * (1 if label == items[j][1] else -1)
                     for j in neighbours[:4] if j != i and label and items[j][1]][:3]
            if '？' in row['candidate'] or '?' in row['candidate']:
                votes.append(-1)
            support = sum(votes) / (1 + len(votes))
            grade = ('低', '中', '高').index(row['confidence'])
            row['confidenceScore'] = round((grade + (1 + support) / 2) / 3, 5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    book = json.loads(args.baseline.read_bytes())
    score_book(book, args.root)
    with args.output.open('x', encoding='utf8') as out:
        json.dump(book, out, ensure_ascii=False, indent=2)
        out.write('\n')
