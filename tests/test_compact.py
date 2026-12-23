import tempfile
import unittest
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from src.guqin import dataset as retrieve, guide, roles, visual_index as vi


class CompactTests(unittest.TestCase):
    def test_bundled_archive_embeds_reviewed_labels_in_all_tables(self):
        with ZipFile(retrieve.ARCHIVE) as archive:
            raw = retrieve.table(archive, 'metadata')
            effective = retrieve.metadata(archive)
            self.assertEqual(len(effective), 13607)
            self.assertEqual(raw, effective)
            labels = {r['index']: r['label'] for r in raw}
            self.assertEqual(labels['1050'], '散勾一')
            self.assertEqual(labels['1654'], '名外挑四')
            self.assertEqual(labels['5286'], '大三半挑七')
            held = retrieve.table(archive, 'splits/holdout_S10')
            self.assertEqual(len(held), 310)
            self.assertIn('1051', {r['index'] for r in held})
            for row in held:
                self.assertEqual(row['label'], labels[row['index']])
            vocabulary = retrieve.table(archive, 'label_vocabulary')
            self.assertEqual({r['label']: int(r['frequency']) for r in vocabulary}, Counter(labels.values()))

    def test_auto_setup_uses_versioned_indexes(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(vi, 'ROOT', root), patch.object(vi, 'inputs', return_value=({'a':1}, [])), \
                    patch.object(roles, 'signature', return_value={'b':2}), \
                    patch.object(vi, 'build') as visual, patch.object(roles, 'build') as single:
                first = guide.prepare(root, retrieve.ARCHIVE)
                for path in first:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch()
                self.assertEqual(guide.prepare(root, retrieve.ARCHIVE), first)
                visual.assert_called_once()
                single.assert_called_once()
                with patch.object(roles, 'signature', return_value={'b':3}):
                    second = guide.prepare(root, retrieve.ARCHIVE)
                    self.assertNotEqual(first[1], second[1])
                    self.assertTrue(first[1].exists())

    def test_mask_preserves_threshold_and_all_descriptors(self):
        image = Image.new('L', (300, 300), 150)
        image.paste(149, (40, 30, 190, 225))
        image.paste(230, (60, 90, 170, 160))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'compact.zip'
            with ZipFile(path, 'w') as z:
                z.comment = retrieve.MASK_FORMAT
                z.writestr('jianzipu13k/masks/twg-1.bin', retrieve.mask_bytes(image))
            with ZipFile(path) as z:
                restored = vi.glyph(z, {'filename': 'twg-1.jpg'})
            self.assertEqual(restored.getpixel((40, 30)), 0)
            self.assertEqual(restored.getpixel((0, 0)), 255)
            np.testing.assert_array_equal(vi.vectors(image), vi.vectors(restored))
            np.testing.assert_array_equal(roles.describe(image)[0], roles.describe(restored)[0])

    def test_edition_preserves_raw_metadata_and_rejects_wrong_source(self):
        rows = [dict(index='1', label='旧', label_chars='1')]
        updated = retrieve.apply_corrections(rows, {1: ('旧', '散勾一')})
        self.assertEqual(rows[0]['label'], '旧')
        self.assertEqual(updated[0]['label'], '散勾一')
        self.assertEqual(updated[0]['label_chars'], '3')
        with self.assertRaises(ValueError):
            retrieve.apply_corrections(rows, {1: ('不符', '新')})
        with self.assertRaises(ValueError):
            retrieve.apply_corrections(rows, {2: ('旧', '新')})
