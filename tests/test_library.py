import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from src.guqin.library import column_examples, single_examples


class LibraryTests(unittest.TestCase):
    def test_clean_runtime_without_experiments_supports_existing_commands(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp)
            for folder in ('scripts', 'src', 'data/reviews', 'data/samples'):
                shutil.copytree(root / folder, checkout / folder, ignore=shutil.ignore_patterns('__pycache__'))
            columns = 'guqin-columns-review.json'
            singles = 'jianzipu-review.json'
            subprocess.run([sys.executable, 'scripts/library.py', columns, singles, 'out'],
                           cwd=checkout, check=True, stdout=subprocess.PIPE)
            entries = json.loads((checkout / 'out/library.json').read_bytes())['entries']
            self.assertEqual(sum(e['state'] == 'reference' for e in entries), 95)
            subprocess.run(['node', 'scripts/result.mjs', columns, 'six.json'], cwd=checkout, check=True)
            result = json.loads((checkout / 'six.json').read_bytes())
            self.assertEqual(sum(len(c['regions']) for c in result['columns']), 78)

    def test_original_coordinates_and_review_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = Image.new('RGB', (5, 4), 'white')
            image.putpixel((1, 2), (1, 2, 3))
            image.save(root / 'c.png')
            regions = [
                dict(id=f'c-{i}', kind='小字', box=[11, 22, 15, 24],
                     candidates=[dict(method='direct', text='旧读')],
                     review=dict(boundary=boundary, verdicts=dict(direct=verdict), reading=reading, notes=''))
                for i, (boundary, verdict, reading) in enumerate([
                    ('合适', '不符', '抓起'), ('合适', '相符', ''),
                    ('应拆开', '部分相符', '抓起。泛起'), ('合适', '不符', ''),
                    ('合适', '存疑', '未知'), ('合适', '相符', '甲 / 乙')
                ], 1)
            ]
            column = dict(id='c', source='page', origin=[10, 20], regions=regions)
            entries = list(column_examples(column, root, root))
            self.assertEqual([item['label'] for item in entries], ['抓起', '旧读', None, None, None, None])
            self.assertEqual(entries[2]['state'], 'split')
            self.assertEqual(entries[2]['review']['reading'], '抓起。泛起')
            self.assertEqual(entries[0]['candidates'][0]['text'], '旧读')
            with Image.open(root / entries[0]['image']) as crop:
                self.assertEqual(crop.size, (4, 2))
                self.assertEqual(crop.getpixel((0, 0)), (1, 2, 3))

    def test_wrong_sample_label_rejected(self):
        sample = dict(id=1, piece=10, page='1', label='勾四')
        record = dict(sample, label='打四', filename='twg-1.jpg', status='相符', reading='', notes='')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, '不匹配'):
                list(single_examples([record], [sample], Path(tmp)))
