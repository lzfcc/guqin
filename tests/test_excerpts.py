import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.excerpts import extract_regions, main


class Cp1252Stream(io.StringIO):
    @property
    def encoding(self):
        return 'cp1252'

    def write(self, value):
        value.encode(self.encoding)
        return super().write(value)


class ExtractRegionsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.image_path = self.root / 'renamed page.png'
        image = Image.new('RGB', (7, 6), 'white')
        image.putpixel((2, 2), (10, 20, 30))
        image.save(self.image_path)

    def tearDown(self):
        self.temporary.cleanup()

    def test_extracts_arbitrary_layout_by_original_pixel_coordinates(self):
        result = {
            'version': 'guqin.result/0.1',
            'coordinates': 'original-pixel-xyxy-exclusive',
            'columns': [{
                'id': 'new-column',
                'source': 'unrelated-source-name.webp',
                'imageSize': None,
                'regions': [{'id': 'new-glyph', 'box': [1, 1, 5, 4]}],
            }],
        }

        paths = extract_regions(self.image_path, result, self.root / 'crops')

        self.assertEqual(len(paths), 1)
        with Image.open(paths[0]) as crop:
            self.assertEqual(crop.size, (4, 3))
            self.assertEqual(crop.getpixel((1, 1)), (10, 20, 30))

    def test_requires_source_when_layout_contains_multiple_images(self):
        result = {
            'version': 'guqin.result/0.1',
            'coordinates': 'original-pixel-xyxy-exclusive',
            'columns': [
                {'id': 'first', 'source': 'page-a', 'regions': []},
                {'id': 'second', 'source': 'page-b', 'regions': []},
            ],
        }

        with self.assertRaisesRegex(ValueError, '指定 --source'):
            extract_regions(self.image_path, result, self.root / 'crops')

        paths = extract_regions(self.image_path, result, self.root / 'a-crops', source='page-a')
        self.assertEqual(paths, [])

    def test_cli_status_is_writable_in_windows_console_encoding(self):
        result = {
            'version': 'guqin.result/0.1',
            'coordinates': 'original-pixel-xyxy-exclusive',
            'columns': [{
                'id': 'column',
                'source': 'page',
                'imageSize': [7, 6],
                'regions': [{'id': 'glyph', 'box': [1, 1, 4, 4]}],
            }],
        }
        result_path = self.root / 'result.json'
        result_path.write_text(json.dumps(result), encoding='utf-8')

        with contextlib.redirect_stdout(Cp1252Stream()):
            status = main([str(self.image_path), str(result_path), str(self.root / '琴谱 裁片')])

        self.assertEqual(status, 0)

    def test_rejects_out_of_bounds_regions_before_writing_crops(self):
        result = {
            'version': 'guqin.result/0.1',
            'coordinates': 'original-pixel-xyxy-exclusive',
            'columns': [{
                'id': 'column',
                'source': 'page',
                'regions': [{'id': 'outside', 'box': [1, 1, 8, 4]}],
            }],
        }
        output = self.root / 'crops'

        with self.assertRaisesRegex(ValueError, '越界'):
            extract_regions(self.image_path, result, output)

        self.assertFalse(output.exists())

    def test_rejects_colliding_filenames_before_writing(self):
        result = {
            'version': 'guqin.result/0.1', 'coordinates': 'original-pixel-xyxy-exclusive',
            'columns': [
                {'id': column, 'source': 'page', 'regions': [{'id': region, 'box': [0, 0, 2, 2]}]}
                for column, region in [('a--b', 'c'), ('a', 'b--c')]
            ],
        }
        output = self.root / 'crops'
        with self.assertRaisesRegex(ValueError, '文件名重复'):
            extract_regions(self.image_path, result, output)
        self.assertFalse(output.exists())

    def test_multiple_columns_and_no_overwrite(self):
        result = {
            'version': 'guqin.result/0.1', 'coordinates': 'original-pixel-xyxy-exclusive',
            'columns': [
                {'id': col, 'source': 'page', 'imageSize': [7, 6],
                 'regions': [{'id': col + '-1', 'box': box}]}
                for col, box in [('right', [3, 0, 7, 6]), ('left', [0, 1, 3, 4])]
            ],
        }
        output = self.root / 'crops'
        paths = extract_regions(self.image_path, result, output)
        self.assertEqual([p.name for p in paths], ['right--right-1.png', 'left--left-1.png'])
        with self.assertRaises(FileExistsError):
            extract_regions(self.image_path, result, output)
        result['columns'][1]['imageSize'] = [8, 6]
        with self.assertRaisesRegex(ValueError, '尺寸'):
            extract_regions(self.image_path, result, self.root / 'wrong')


if __name__ == '__main__':
    unittest.main()
