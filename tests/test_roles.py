import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from src.guqin import grammar as mine, guide, roles, visual_index as vi


class RoleTests(unittest.TestCase):
    def test_suspect_sequence_removed_from_existing_cache_in_lockstep(self):
        records = [dict(id=f'twg-{n}') for n in (5273, 5274, 5286, 5291, 5292)]
        kept, matrix = vi.reviewed_pool(records, np.arange(5))
        self.assertEqual([r['id'] for r in kept], ['twg-5273', 'twg-5292'])
        self.assertEqual(matrix.tolist(), [0, 4])

    def test_focus_checks_modifier_even_if_primary_answers_agree(self):
        from src.guqin import focus
        row = dict(roles=dict(candidates=[dict(text='中十勾四')]),
                   components=dict(candidates=[dict(text='中十·绰勾四')]))
        self.assertEqual(focus.disputes('中十·勾四', row), ['modifier'])
        self.assertIn('string', focus.disputes('中十·勾五？', row))
        self.assertEqual(focus.disputes('撮·七·散四', row), [])
        self.assertEqual(focus.disputes('中十勾四', dict(roles=dict(candidates=[]))), [])

    def test_focus_choices_do_not_copy_another_unconfirmed_reading(self):
        from src.guqin import focus
        rows = [dict(id='a', kind='谱字', candidate='中十勾四'),
                dict(id='b', kind='谱字', candidate='中十勾四？'),
                dict(id='c', kind='谱字', candidate='中十勾五')]
        results = {r['id']: dict(roles=dict(candidates=[dict(text='中十勾四')])) for r in rows}
        self.assertEqual(focus.anchors(rows, results), {'a'})

    def test_modifier_contrast_keeps_other_fields_fixed_despite_string_dispute(self):
        from src.guqin import focus
        texts = ['名十勾五', '名十绰勾五', '名十注勾五', '名十勾二', '名十绰勾二']
        refs = [dict(label=text, id=str(n), boxes={'modifier': [0, 0, 10, 10]})
                for n, text in enumerate(texts)]
        groups = focus.contrasts((refs, None, np.array([mine.parse(t) for t in texts])))
        row = dict(roles=dict(candidates=[dict(text='名十勾二')]))
        picks = focus.choices('modifier', row, groups, mine.parse('散勾五'))
        self.assertEqual([q['label'] for q in picks], texts[:3])

    def test_cli_guide_displays_role_evidence_without_using_initial_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = Image.new('L', (60, 60), 255)
            image.paste(0, (0, 0, 60, 60))
            image.paste(255, (10, 10, 50, 50))
            source = root / 'test.png'
            image.save(source)
            example = dict(id='ref', source='other', kind='谱字', basis='reading',
                           label='散挑六', state='reference', image=source.name)
            (root / 'library.json').write_text(json.dumps(dict(version='guqin.library/0.1', entries=[example])))
            page = dict(source=source.name, sha256=vi.digest(source), regions=[
                dict(id='q', box=[0, 0, 60, 60], kind='谱字', candidate='不可泄漏')])
            path = root / 'pages.json'
            path.write_text(json.dumps(dict(version='guqin.pages/1',
                                            coordinates='original-pixel-xyxy-exclusive', pages=[page])))
            archive = root / 'roles.zip'
            with ZipFile(archive, 'w') as z:
                z.writestr('jianzipu13k/metadata.csv', 'index,piece,filename,label\n1,10,a.png,打三\n2,11,b.png,挑六\n')
                z.writestr('jianzipu13k/splits/holdout_S10.csv',
                           'index\n' + '\n'.join(str(i*10+1) for i in range(310)))
                z.write(source, 'jianzipu13k/glyphs/b.png')
            cache = root / 'roles.npz'
            self.assertEqual(roles.build(cache, archive), 1)
            out = root / 'guide'
            guide.build(path, root, out, root, archive=archive, role_index=cache)
            info = json.loads((out / 'evidence.json').read_bytes())['results']['q']['roles']
            self.assertEqual(info['candidates'][0]['text'], '挑六')
            self.assertNotIn('不可泄漏', str(info))
            self.assertTrue((out / info['sheet']).is_file())
            with self.assertRaises(FileExistsError):
                roles.build(cache, archive)
            with ZipFile(archive, 'a') as z:
                z.writestr('changed', 'changed')
            with self.assertRaisesRegex(ValueError, '另建'):
                roles.load(cache, archive)

    def test_composes_unseen_sequence_and_preserves_evidence(self):
        labels = np.array([mine.parse(s) for s in ('中七挑六', '大十打四', '名九绰勾二')])
        indices = np.array([[0, -1, -1], [1, -1, -1], [2, -1, -1], [2, -1, -1], [1, -1, -1]])
        candidates = roles.combine(labels, np.ones_like(indices, dtype=float), indices)
        self.assertEqual(candidates[0]['text'], '中十绰勾四')
        self.assertEqual(candidates[0]['ranks'], [0]*5)
        indices[4] = -1
        self.assertEqual(roles.combine(labels, np.ones_like(indices, dtype=float), indices), [])

    def test_query_is_separate_from_first_read_and_does_not_use_excluded_source(self):
        img = Image.new('L', (80, 80), 255)
        img.paste(0, (5, 5, 70, 70))
        img.paste(255, (15, 15, 50, 50))
        vector, boxes = roles.describe(img)
        index = ([dict(id='twg-20', label='散勾二', piece='10', boxes=boxes)],
                 vector[None, ...], np.array([mine.parse('散勾二')]))
        result = roles.query(index, img, (100, 200), set())
        self.assertEqual(result['fields']['stroke'][0]['id'], 'twg-20')
        self.assertGreaterEqual(result['boxes']['stroke'][1], 200)
        self.assertFalse(roles.query(index, img, (0, 0), {'Jianzipu-13k'})['candidates'])

    def test_hui_window_uses_original_ink_not_page_padding(self):
        img = Image.new('L', (64, 80), 255)
        img.paste(0, (10, 20, 50, 70))
        self.assertEqual(roles.windows(img)['hui'], [29, 20, 50, 40])
        with self.assertRaisesRegex(ValueError, '墨迹'):
            roles.windows(Image.new('L', (40, 40), 255))

    def test_top_values_are_distinct_and_do_not_use_the_query_piece(self):
        fields = [mine.parse(s) for s in ['中九挑六', '大七挑六', '名七勾一', '名十勾一']]
        samples = np.array(fields)
        vectors = np.ones((4, 6, 2), dtype=np.float32)
        vectors[:, :, 0] = np.array([1, .9, .8, .7])[:, None]
        vectors[:, :, 1] = 0
        scores, indices = roles.neighbours(vectors[:1], vectors, samples, np.array([1, 2, 3]))
        self.assertEqual(indices[0, 1].tolist(), [1, 3, -1])
        self.assertAlmostEqual(scores[0, 1, 0], .9, places=5)

    def test_parse_render_roundtrip(self):
        for text in ('名十·綽·打二', '大八半·挑三', '中十·绰勾四', '散·勾四', '勾二', '注踢六'):
            with self.subTest(text=text):
                parts = mine.parse(text)
                self.assertIsNotNone(parts)
                self.assertEqual(mine.compose(parts), text.replace('·', ''))
        for text in ('大九·挑？', '撮六散四', '名十掐起', '散·绰挑三', '打圆'):
            self.assertIsNone(mine.parse(text))

    def test_invalid_combinations_are_not_guessed(self):
        for parts in [('中', '', '', '勾', '三'), ('散', '七', '', '挑', '二'),
                      ('', '七', '', '勾', '三'), ('', '', '', '打', '八')]:
            self.assertIsNone(mine.compose(parts))
