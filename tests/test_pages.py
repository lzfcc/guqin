import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.pages import attach_history, build


class PageTests(unittest.TestCase):
    def test_pack_order_escaping_and_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / 'page.png'
            Image.new('RGB', (20, 30), 'white').save(image)
            data = root / 'page.tsv'
            data.write_text('1\t谱字\t10\t0\t20\t30\t就·挑六\n'
                            '2\t小字\t0\t0\t9\t10\t</script>？\n', encoding='utf8')
            out = root / 'out'
            build([image], root, out)
            result = json.loads((out / 'result.json').read_text('utf8'))
            regions = result['pages'][0]['regions']
            self.assertEqual([r['candidate'] for r in regions], ['就·挑六', '</script>？'])
            html = (out / 'review.html').read_text('utf8')
            self.assertIn('data:image/png;base64,', html)
            self.assertNotIn('</script>？', html)
            with self.assertRaises(FileExistsError):
                build([image], root, out)
            data.write_text('1\t谱字\t10\t0\t21\t30\t撮', encoding='utf8')
            with self.assertRaisesRegex(ValueError, '坐标'):
                build([image], root, root / 'bad')
            self.assertFalse((root / 'bad').exists())

    def test_history_requires_matching_pixels_and_allows_split(self):
        with tempfile.TemporaryDirectory() as tmp, patch('scripts.pages.ROOT', Path(tmp)):
            folder = Path(tmp) / 'review'
            folder.mkdir()
            image = Image.new('RGB', (10, 20), 'white')
            image.crop((2, 4, 8, 18)).save(folder / 'strip.png')
            page = dict(source='a.png', history=[], regions=[
                dict(id='a', kind='小字', box=[2, 4, 8, 10]),
                dict(id='dot', kind='圈记', box=[6, 9, 8, 11]),
                dict(id='b', kind='小字', box=[2, 11, 8, 18]),
                dict(id='c', kind='小字', box=[0, 0, 2, 10])])
            columns = [dict(source='a.png', id='strip', records=[
                dict(id='old', aiKind='小字', originalPixelXYXY=[2, 4, 8, 18], reading='抓起。泛起')])]
            attach_history(page, image, columns, {'strip': [2, 4]})
            self.assertEqual(page['history'][0]['matches'], ['a', 'b'])
            image.putpixel((3, 6), (0, 0, 0))
            with self.assertRaisesRegex(ValueError, '不一致'):
                attach_history(page, image, columns, {'strip': [2, 4]})
