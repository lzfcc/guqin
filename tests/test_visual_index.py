import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

from scripts import visual_index as vi


class VisualIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.archive = self.folder / 'samples.zip'
        self.cache = self.folder / 'gallery.npz'
        self.paths = self.cache, self.archive, self.folder
        im = Image.new('L', (10, 10), 255)
        im.paste(0, (1, 1, 3, 9))
        im.paste(0, (1, 1, 9, 3))
        self.image = im
        im.save(self.folder / 'sample.png')
        with ZipFile(self.archive, 'w') as z:
            z.writestr('jianzipu13k/metadata.csv',
                       'index,filename,label,piece\n1,a.png,旧,1\n2,b.png,留,2\n3,c.png,历五,3\n')
            z.writestr('jianzipu13k/splits/holdout_S10.csv', 'index\n2\n')
            z.write(self.folder / 'sample.png', 'jianzipu13k/glyphs/c.png')
        rows = [dict(id='twg-1', image='sample.png', source='Jianzipu-13k',
                     state='reference', kind='谱字', label='历七', basis='reading'),
                dict(id='b', state='split'), dict(id='c', state='pending')]
        (self.folder / 'library.json').write_text(json.dumps(
            dict(version='guqin.library/0.1', entries=rows)), encoding='utf8')

    def test_review_precedence_holdout_and_reuse(self):
        self.assertEqual(vi.build(*self.paths), 2)
        with patch.object(vi, 'glyph', side_effect=AssertionError('重复解码')):
            index = vi.load(*self.paths)
            results = vi.search(index, self.image, '谱字', None)
        for matches in results.values():
            self.assertEqual({r['id']: r['label'] for r in matches},
                             {'twg-1': '历七', 'twg-3': '历五'})
        self.assertFalse(vi.search(index, self.image, '谱字', 'Jianzipu-13k')['whole'])
        with self.assertRaises(FileExistsError):
            vi.build(*self.paths)

    def test_stale_image_and_feature_rule(self):
        vi.build(*self.paths)
        with patch.object(vi, 'vectors', vi.features):
            with self.assertRaisesRegex(ValueError, '重建'):
                vi.load(*self.paths)

        self.image.transpose(Image.Transpose.FLIP_TOP_BOTTOM).save(self.folder / 'sample.png')
        with self.assertRaisesRegex(ValueError, '重建'):
            vi.load(*self.paths)

    def test_peer_comparison_ignores_candidate_text_and_excludes_self(self):
        vi.build(*self.paths)
        index = vi.load(*self.paths)
        regions = [dict(id=key, kind='谱字', box=[0, 0, 10, 10]) for key in ('a', 'b')]
        page = dict(source='sample.png', sha256=vi.digest(self.folder / 'sample.png'), regions=regions)
        pages = dict(version='guqin.pages/1', coordinates='original-pixel-xyxy-exclusive', pages=[page])
        result = vi.query_pages(index, pages, self.folder)
        self.assertEqual([r['id'] for r in result['a']['peers']], ['b'])
        regions[1]['candidate'] = '不应参与检索'
        self.assertEqual(vi.query_pages(index, pages, self.folder), result)
