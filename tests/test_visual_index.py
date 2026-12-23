import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

from src.guqin import guide, visual_index as vi


class VisualIndexTests(unittest.TestCase):
    def test_layout_detects_two_rhythms_without_using_page_numbers(self):
        from PIL import ImageDraw
        from scripts.layout import examples, suggest

        def sample(pitch):
            im = Image.new('L', (200, 896), 255)
            draw = ImageDraw.Draw(im)
            for y in range(40, 830, pitch):
                for x in range(0, 200, 20):
                    draw.rectangle((x, y, x + 14, y + pitch * 2 // 3), outline=0, width=3)
            return im

        mixed = Image.new('L', (400, 896), 255)
        pages = {}
        for number, (pitch, kind) in enumerate([(40, '正文'), (52, '谱字')], 1):
            im = sample(pitch)
            im.save(self.folder / f'p{number:03}.jpg')
            mixed.paste(im, (200 if kind == '正文' else 0, 0))
            pages[str(number)] = dict(imageSize=list(im.size),
                                      regions=[dict(kind=kind, box=[0, 40, 200, 830])])
        bands = suggest(mixed, examples(pages, self.folder, set()))
        self.assertTrue(any(b['route'] == 'text' and b['left'] <= 300 < b['right'] for b in bands))
        self.assertTrue(any(b['route'] == 'notation' and b['left'] <= 100 < b['right'] for b in bands))

    def test_auto_text_page_needs_no_notation_library(self):
        from src.guqin.pages import build
        image = self.folder / 'preface.png'
        Image.new('L', (20, 100), 255).save(image)
        (self.folder / 'preface.tsv').write_text(
            '1\t题署\t0\t0\t20\t100\t神奇秘譜序\n', encoding='utf8')
        initial = self.folder / 'initial'
        out = self.folder / 'out'
        with patch('builtins.print'), patch.object(guide, 'prepare') as prepare:
            build([image], self.folder, initial, cli=True)
            with patch('sys.argv', ['guide', str(initial / 'result.json'), str(out),
                                    '--root', str(self.folder), '--auto']), patch.object(guide.sys, 'stdout'):
                guide.main()
            prepare.assert_not_called()
        self.assertEqual(json.loads((out / 'evidence.json').read_bytes())['results'], {})
        self.assertFalse(list(out.glob('*.png')))

    def test_component_evidence_uses_independent_roles_and_original_coordinates(self):
        from src.guqin import components as cp
        from PIL import ImageDraw
        images = []
        for name, digit in [('test03-2', 2), ('test03-3', 3)]:
            im = Image.new('L', (100, 100), 255)
            draw = ImageDraw.Draw(im)
            draw.line([(0, 35), (20, 0), (99, 10), (95, 99)], 0, 6)
            for i in range(digit):
                draw.line([(12, 40+i*17), (64, 40+i*17)], 0, 4)
            im.save(self.folder / (name + '.png'))
            images.append(im)
        refs = {k: dict(source='other', image=k+'.png', label=v)
                for k, v in [('test03-2', '勾二'), ('test03-3', '勾三')]}
        index = cp.catalog(self.folder, refs)
        result = cp.recognize(index, images[1], (100, 200), {'target'})
        top = result['candidates'][0]
        self.assertEqual(top['text'], '勾三')
        self.assertEqual(top['fields']['string']['id'], 'test03-3')
        self.assertGreaterEqual(top['fields']['string']['box'][0], 100)
        self.assertGreaterEqual(top['fields']['string']['box'][1], 200)
        self.assertFalse(cp.recognize(index, images[1], (0, 0), {'other'})['candidates'])
        self.assertFalse(cp.recognize(index, Image.new('L', (20, 20), 255), (0, 0), set())['candidates'])
        (self.folder / 'library.json').write_text(json.dumps(dict(
            version='guqin.library/0.1', entries=[
                dict(r, id=key, state='reference', kind='谱字', basis='accepted')
                for key, r in refs.items()])), encoding='utf8')
        source = 'test03-3.png'
        pages = self.folder / 'pages.json'
        region = dict(id='q', kind='谱字', box=[0, 0, 100, 100], candidate='错误的题示')
        page = dict(source=source, sha256=vi.digest(self.folder / source), regions=[region])
        pages.write_text(json.dumps(dict(version='guqin.pages/1',
                                        coordinates='original-pixel-xyxy-exclusive', pages=[page])))
        out = self.folder / 'local'
        guide.build(pages, self.folder, out, self.folder)
        data = json.loads((out / 'evidence.json').read_bytes())['results']['q']['components']
        self.assertEqual(data['candidates'][0]['text'], '勾三')
        self.assertNotIn('错误的题示', str(data))
        self.assertTrue((out / data['sheet']).is_file())
        with patch.dict(cp.RULES['sources'], {page['sha256']: 'other'}):
            out = self.folder / 'renamed'
            guide.build(pages, self.folder, out, self.folder)
            row = json.loads((out / 'evidence.json').read_bytes())['results']['q']
            self.assertFalse(row['whole'] or row['components']['candidates'])

    def test_structure_keeps_missing_branches_and_rejects_invalid_roles(self):
        from src.guqin import components as cp
        self.assertIn('？', cp.render('pluckPair', {'left': '六', 'rightMode': '散'}))
        self.assertEqual(cp.render('lift', {'finger': '名', 'hui': '十', 'action': '掐起'}), '名十·掐起')
        with self.assertRaises(ValueError):
            cp.render('lift', {'finger': '名', 'hui': '十', 'action': '掐起', 'string': '四'})
        with self.assertRaises(ValueError):
            cp.render('bare', {'action': '勾', 'string': '九'})

    def test_positions_follow_notation_not_a_sample_whitelist(self):
        from src.guqin import components as cp
        for hui in ('三二', '八半', '十', '十二', '十三', '十一二', '十徽二分', '徽外', '外'):
            with self.subTest(hui=hui):
                values = dict(finger='中', hui=hui, modifier='绰', action='勾', string='四')
                self.assertEqual(cp.render('slide', values), f'中{hui}·绰勾四')
        for hui in ('零', '十十四', '十四徽', '零半', '半半', '六十分'):
            with self.assertRaises(ValueError):
                cp.render('pressed', dict(hui=hui))

    def test_variants_preserve_original_action_and_string_roles(self):
        from src.guqin import components as cp
        for action in ('大撮', '反撮'):
            self.assertEqual(cp.render('leadingPair', dict(action=action, finger='大', hui='六二',
                                                           left='七', rightMode='散', right='三')),
                             action + '·大六二七·散三')
        for action in ('罨', '掩', '虚罨', '虚掩'):
            self.assertEqual(cp.render('mark', dict(action=action)), action)
        self.assertEqual(cp.render('covered', dict(finger='大', hui='九', action='罨', string='三')),
                         '大九·罨三')

    def test_right_hand_strokes_keep_left_finger_and_string_independent(self):
        from src.guqin import components as cp
        for stroke in '擘托抹挑勾剔打摘':
            self.assertEqual(cp.render('pressed', dict(finger='食', hui='七', action=stroke, string='四')),
                             f'食七·{stroke}四')
        self.assertEqual(cp.render('slide', dict(finger='名', hui='十', modifier='綽',
                                                action='打', string='二')), '名十·綽打二')
        with self.assertRaises(ValueError):
            cp.render('pressed', dict(action='打圆', string='四'))
        with self.assertRaises(ValueError):
            cp.render('pressed', dict(action='打', string='八'))

    def test_mining_keeps_source_spelling_and_excludes_ambiguous_sequences(self):
        from src.guqin import grammar as mine
        self.assertEqual(mine.parse('名十八勾三'), ('名', '十八', '', '勾', '三'))
        self.assertEqual(mine.parse('大七注踢二'), ('大', '七', '注', '踢', '二'))
        self.assertEqual(mine.parse('散打四'), ('散', '', '', '打', '四'))
        for text in ('打圆', '名十勾剔三', '撮六散四', '中十打九', '掐起'):
            self.assertIsNone(mine.parse(text))

    def test_strike_reference_is_retrievable_but_excluded_on_its_own_page(self):
        from src.guqin import components as cp
        refs = cp.extra_references()
        index = cp.catalog(self.folder, refs)
        with Image.open(refs['test02-105']['image']) as image:
            found = cp.recognize(index, image, (0, 0), set())
            self.assertEqual(found['candidates'][0]['text'], '打一')
            excluded = cp.recognize(index, image, (0, 0), {'test02.webp'})
            self.assertFalse(any('打' in c['text'] for c in excluded['candidates']))

    def test_reviewed_marks_can_be_queried_without_zip_and_excluded_by_source(self):
        from src.guqin import components as cp
        mark = cp.extra_references()['test08-140']
        with Image.open(mark['image']) as im:
            im.save(self.folder / 'mark.png')
            region = dict(id='m', kind='小字', box=[0, 0, *im.size])
        page = dict(source='mark.png', sha256=vi.digest(self.folder / 'mark.png'), regions=[region])
        pages = self.folder / 'result.json'
        pages.write_text(json.dumps(dict(version='guqin.pages/1',
                                        coordinates='original-pixel-xyxy-exclusive', pages=[page])))
        library = self.folder / 'output' / 'library'
        library.mkdir(parents=True)
        for name in ('library.json', 'sample.png'):
            (library / name).write_bytes((self.folder / name).read_bytes())
        with patch.object(vi, 'ROOT', self.folder):
            out = self.folder / 'guide'
            guide.build(pages, self.folder, out, library)
            row = json.loads((out / 'evidence.json').read_bytes())['results']['m']
            self.assertEqual(row['mark']['candidates'][0]['text'], '掩')
            self.assertTrue((out / row['sheet']).is_file())
            out = self.folder / 'excluded'
            guide.build(pages, self.folder, out, library, exclude=[mark['source']])
            row = json.loads((out / 'evidence.json').read_bytes())['results']['m']
            self.assertNotIn('mark', row)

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

    def test_guide_uses_pixels_not_candidate_and_keeps_sources_separate(self):
        regions = [dict(id=key, kind='谱字', box=[0, 0, 10, 10], candidate='不能泄漏')
                   for key in ('a', 'b')]
        page = dict(source='sample.png', sha256=vi.digest(self.folder / 'sample.png'), regions=regions)
        pages = self.folder / 'result.json'
        pages.write_text(json.dumps(dict(version='guqin.pages/1',
                                        coordinates='original-pixel-xyxy-exclusive', pages=[page])))
        out = self.folder / 'guide'
        guide.build(pages, self.folder, out, self.folder)
        evidence = json.loads((out / 'evidence.json').read_bytes())
        self.assertNotIn('不能泄漏', str(evidence))
        row = evidence['results']['a']
        self.assertEqual(row['components']['candidates'], [])
        self.assertEqual(row['examples'], ['twg-1'])
        self.assertEqual(row['peers'][0]['id'], 'b')
        with Image.open(out / row['sheet']) as sheet:
            self.assertLess(sheet.crop((160, 0, 320, 150)).convert('L').getextrema()[0], 100)
        with self.assertRaises(FileExistsError):
            guide.build(pages, self.folder, out, self.folder)
        vi.build(*self.paths)
        other = self.folder / 'full'
        guide.build(pages, self.folder, other, self.folder, self.cache, self.archive)
        self.assertEqual(set(json.loads((other / 'evidence.json').read_bytes())
                             ['results']['a']['examples']), {'twg-1', 'twg-3'})
        excluded = self.folder / 'excluded'
        guide.build(pages, self.folder, excluded, self.folder, exclude=['Jianzipu-13k'])
        self.assertEqual(json.loads((excluded / 'evidence.json').read_bytes())
                         ['results']['a']['examples'], [])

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
        self.assertEqual(result['a']['wholePeer']['id'], 'b')
        regions[1]['candidate'] = '不应参与检索'
        self.assertEqual(vi.query_pages(index, pages, self.folder), result)
