import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.guqin.pages import attach_history, build, cli_checks


class PageTests(unittest.TestCase):
    def test_review_links_ambiguous_forms_to_notes_and_counterexamples(self):
        def check(*pairs):
            rows = [dict(id=f'p-{i}', kind=kind, candidate=text)
                    for i, (kind, text) in enumerate(pairs, 1)]
            return cli_checks({'pages': [{'regions': rows}]}, None)

        issues = check(('谱字', '跪·四'), ('小字', '前後指泛足一三？'),
                       ('谱字', '反撮四六？'), ('谱字', '跪五·掐起'), ('正文', '足一四'))
        self.assertEqual(set(issues), {'p-1', 'p-2', 'p-3'})
        self.assertIn('p-2', str(issues['p-1']))
        self.assertIn('p-3', str(issues['p-1']))
        self.assertFalse(check(('谱字', '反撮四六'), ('谱字', '跪六·勾三')))

    def test_repeated_uncertain_readings_trigger_one_group_per_page(self):
        rows = [dict(id=f'p-{i}', kind='谱字', candidate=text)
                for i, text in enumerate(['散·挑六？', '散挑六?', '散挑六', '勾四？'])]
        issues = cli_checks({'pages': [{'regions': rows}]}, None)
        self.assertEqual(set(issues), {'p-0'})
        self.assertIn('p-1', str(issues['p-0']))
        self.assertIn('p-2', str(issues['p-0']))

    def test_mixed_column_routes_prose_separately_and_breaks_continuation(self):
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.print'):
            root = Path(tmp)
            image = root / 'mixed.png'
            Image.new('L', (30, 140), 255).save(image)
            (root / 'mixed.tsv').write_text(
                '1\t谱字\t0\t0\t30\t30\t勾三\n1\t正文\t0\t30\t30\t100\t散而復合\n'
                '1\t谱字\t0\t100\t30\t140\t四（承前）\n', encoding='utf8')
            build([image], root, root / 'out', cli=True)
            routes = json.loads((root / 'out/routes.json').read_bytes())
            self.assertEqual(routes['mixed.png']['text'], ['mixed-2'])
            self.assertEqual(routes['mixed.png']['notation'], ['mixed-1', 'mixed-3'])
            links = json.loads((root / 'out/context.json').read_bytes())
            self.assertIsNone(links['mixed-3']['previous'])

    def test_context_keeps_cross_column_links_without_rewriting_candidates(self):
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.print'):
            root = Path(tmp)
            image = root / 'p.png'
            source = Image.new('L', (20, 30), 255)
            source.putpixel((1, 1), 0)
            source.putpixel((1, 21), 0)
            source.save(image)
            (root / 'p.tsv').write_text(
                '1\t谱字\t10\t0\t20\t10\t大七·挑六\n1\t小字\t10\t10\t20\t20\t吟\n'
                '2\t歌词\t5\t0\t10\t30\t秋風\n3\t谱字\t0\t0\t5\t10\t六（承前）\n'
                '3\t题署\t0\t10\t5\t20\t第二段\n3\t谱字\t0\t20\t5\t30\t七（承前）\n', encoding='utf8')
            build([image], root, root / 'out', cli=True)
            links = json.loads((root / 'out' / 'context.json').read_bytes())
            self.assertEqual(links['p-2']['previous'], 'p-1')
            self.assertEqual(links['p-4']['previous'], 'p-1')
            self.assertTrue(links['p-4']['crossColumn'])
            self.assertIsNone(links['p-6']['previous'])
            self.assertNotIn('p-3', links)
            checks = json.loads((root / 'out' / 'checks.json').read_bytes())
            self.assertIn('p-4', str(checks['p-6']))

    def test_cli_flags_structure_without_rewriting_or_checking_lyrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / 'p.png'
            Image.new('L', (20, 200)).save(image)
            texts = ['撮·六·酉？', '名十·四·掐起', '大八半·挑三', '撮·大五六·散四',
                     '名七六·掐起', '大九·勾八', '撮七', '勾八', '散挑七', '挑？']
            (root / 'p.tsv').write_text(''.join(
                f'1\t{"歌词" if i == 7 else "谱字"}\t0\t{i*20}\t20\t{i*20+20}\t{text}\n'
                for i, text in enumerate(texts)), encoding='utf8')
            out = root / 'first'
            with patch('builtins.print'):
                build([image], root, out, cli=True)
            checks = json.loads((out / 'checks.json').read_bytes())
            self.assertEqual(set(checks), {'p-1', 'p-2', 'p-6', 'p-7', 'p-10'})
            self.assertIn('散', str(checks['p-1']))
            rows = json.loads((out / 'result.json').read_bytes())['pages'][0]['regions']
            self.assertEqual([r['candidate'] for r in rows], texts)
            (root / 'p.tsv').write_text('1\t谱字\t0\t0\t20\t20\t勾三\n', encoding='utf8')
            with self.assertRaisesRegex(ValueError, '框'):
                build([image], root, root / 'bad', cli=True, compare=out / 'result.json')
            self.assertFalse((root / 'bad').exists())

    def test_cli_rechecks_unflagged_changes_from_first_read(self):
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.print'):
            root = Path(tmp)
            image = root / 'p.png'
            Image.new('L', (20, 20)).save(image)
            for stage, text, prior in [('first', '散·挑六？', None),
                                       ('final', '大九·挑六', root / 'first' / 'result.json')]:
                (root / 'p.tsv').write_text(f'1\t谱字\t10\t0\t20\t20\t{text}\n'
                                            '2\t谱字\t0\t0\t10\t10\t散·注·挑六\n'
                                            '2\t谱字\t0\t10\t10\t20\t大·潑\n', encoding='utf8')
                build([image], root, root / stage, cli=True, compare=prior)
            checks = json.loads((root / 'final' / 'checks.json').read_bytes())
            self.assertIn('散·挑六', str(checks['p-1']))
            self.assertIn('撤销存疑', str(checks['p-1']))
            self.assertIn('滑音', str(checks['p-2']))
            self.assertIn('弦序', str(checks['p-3']))

    def test_cli_keeps_order_and_exports_original_crops_without_html(self):
        with tempfile.TemporaryDirectory() as tmp, patch('src.guqin.pages.ROOT', Path(tmp)):
            root = Path(tmp)
            image = root / '琴 页.png'
            source = Image.new('RGB', (12, 9), 'white')
            source.putpixel((8, 2), (0, 0, 0))
            source.save(image)
            (root / '琴 页.tsv').write_text(
                '1\t谱字\t7\t1\t12\t9\t挑七？\n2\t小字\t0\t2\t6\t8\t吟\n', encoding='utf8')
            out = root / 'out'
            with patch('builtins.print') as log:
                build([image], root, out, cli=True)
            self.assertFalse((out / 'review.html').exists())
            rows = json.loads((out / 'result.json').read_bytes())['pages'][0]['regions']
            self.assertEqual([r['candidate'] for r in rows], ['挑七？', '吟'])
            self.assertIn('挑七？', str(log.call_args_list))
            for row in rows:
                with Image.open(out / 'crops' / (row['id'] + '.png')) as crop:
                    self.assertEqual(crop.tobytes(), source.crop(row['box']).tobytes())
            with self.assertRaises(FileExistsError):
                build([image], root, out, cli=True)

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
        with tempfile.TemporaryDirectory() as tmp, patch('src.guqin.pages.ROOT', Path(tmp)):
            folder = Path(tmp) / 'data' / 'samples' / 'columns'
            folder.mkdir(parents=True)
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
