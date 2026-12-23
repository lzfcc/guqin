# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy==2.4.2", "pillow==12.1.1"]
# ///
"""Suggest vertical text/notation bands before transcription using same-edition examples."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


def strips(image):
    gray = image.convert('L').resize((round(896 * image.width / image.height), 896))
    ink = np.asarray(gray) < 140
    for x in range(0, gray.width, 20):
        window = ink[:, max(0, x-10):x+30]
        # Ignore vertical rules; compare rhythm and density, not page numbers or readings.
        window = window[:, window.mean(axis=0) < .45]
        if window.size == 0:
            continue
        line = (window.mean(axis=1) > .08).astype(float)
        if line.mean() < .05:
            continue
        high = line - np.convolve(line, np.ones(75)/75, mode='same')
        rhythm = np.abs(np.fft.rfft(high))[6:46] / len(line)
        density = line.reshape(8, -1).mean(axis=1)
        yield x, np.r_[rhythm, density * .06]


def examples(pages, root, exclude):
    samples = []
    for number, page in pages.items():
        path = root / f'p{int(number):03}.jpg'
        if hashlib.sha256(path.read_bytes()).digest() in exclude:
            continue
        with Image.open(path) as im:
            if list(im.size) != page['imageSize']:
                raise ValueError(f'原图尺寸不符：{path}')
            for x, vector in strips(im):
                center = (x+10) * im.height / 896
                votes = {'text': 0, 'notation': 0}
                for r in page['regions']:
                    left, top, right, bottom = r['box']
                    if left <= center < right and r['kind'] != '圈记':
                        kind = 'notation' if r['kind'] in ('谱字', '小字') else 'text'
                        votes[kind] += bottom-top
                if max(votes.values()) >= im.height * .12:
                    samples.append((vector, max(votes, key=votes.get)))
    if len(samples) < 5 or len({kind for _, kind in samples}) < 2:
        raise ValueError('同版样本需同时包含文字和谱字，且不得用待测页自身')
    return np.stack([v for v, _ in samples]), np.array([kind for _, kind in samples])


def suggest(image, reference):
    features, labels = reference
    # Dense prose can look like a full score column when text examples are sparse.
    # Require a matching vertical beat before proposing the notation path.
    spectra = features[labels == 'notation', :-8]
    peak = spectra.mean(axis=0).argmax()
    threshold = np.median(spectra.max(axis=1)) * .7
    bands = []
    for x, vector in strips(image):
        distances = np.linalg.norm(features-vector, axis=1)
        nearest = labels[np.argsort(distances, kind='stable')[:5]]
        count = np.count_nonzero(nearest == 'notation')
        spectrum = vector[:-8]
        matched = abs(int(spectrum.argmax()) - int(peak)) <= 1 and spectrum.max() >= threshold
        route = 'review'
        if count >= 4 and matched:
            route = 'notation'
        elif count <= 1 and not matched:
            route = 'text'
        left = round(x * image.height / 896)
        right = min(image.width, round((x+20) * image.height / 896))
        if bands and bands[-1]['route'] == route and bands[-1]['right'] == left:
            bands[-1]['right'] = right
        else:
            bands.append(dict(left=left, right=right, route=route))
    # A single narrow strip can straddle a column boundary.
    for band in bands:
        if band['right'] - band['left'] < image.height * 30 / 896:
            band['route'] = 'review'
    return bands[::-1]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('images', type=Path, nargs='+')
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    pages = json.loads(args.baseline.read_bytes())['pages']
    reference = examples(pages, args.root, {hashlib.sha256(path.read_bytes()).digest() for path in args.images})
    for path in args.images:
        with Image.open(path) as image:
            print(json.dumps(dict(source=path.name, bands=suggest(image, reference)), ensure_ascii=False))
