import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from PIL import Image, ImageDraw

from scripts.book_guide import build
from src.guqin import visual_index as vi
from src.guqin.editions import confirmed, profile, rank


class EditionTests(unittest.TestCase):
    def test_printed_examples_are_separate_from_confirmed_readings(self):
        from src.guqin.editions import printed_examples
        info = profile('wzz')
        rows = list(printed_examples('wzz', info, before=111))
        self.assertIn(('110-5', '谱字', '反撮'), [row[:3] for row in rows])
        self.assertNotIn('110-5', [r[0] for r in printed_examples('wzz', info, before=110)])
        with self.assertRaises(ValueError):
            list(printed_examples('wzz', dict(info, atlasHash='invalid'), before=111))

    def test_wrapped_note_excludes_unrelated_ink_and_stacks_in_reading_order(self):
        from src.guqin.editions import frame_crop
        image = Image.new('L', (10, 12), 0)
        image.paste(50, (6, 6, 10, 12))
        image.paste(100, (0, 0, 4, 6))
        crop = frame_crop(image, dict(box=[0, 0, 10, 12], parts=[[6, 6, 10, 12], [0, 0, 4, 6]]))
        self.assertEqual(crop.size, (4, 12))
        self.assertEqual([crop.getpixel((1, y)) for y in (1, 10)], [50, 100])

    def test_selective_review_keeps_risks_and_samples_only_clean_agreements(self):
        from scripts.selective_review import select
        rows = {str(i): dict(candidate='勾一') for i in range(12)}
        blind = dict.fromkeys(rows, '勾一')
        blind['0'] = '勾二'
        blind['1'] = '勾一？'
        rows['2']['uncertain'] = True
        rows['3']['classifierAlerts'] = ['勾→剔']
        rows['4']['alternatives'] = ['剔一']
        risks, controls = select(rows, blind, ['5'])
        self.assertEqual(risks, set('012345'))
        self.assertEqual(len(set(controls) - risks), 5)
        self.assertEqual(select(rows, blind, ['5']), (risks, controls))
        del blind['0']
        with self.assertRaises(ValueError):
            select(rows, blind, [])

    def test_selective_ruling_is_not_a_vote_or_automatic_confirmation(self):
        from scripts.selective_review import resolve
        row = dict(id='a', candidate='大五六勾剔五', basis='初读', confidence='低',
                   confidenceScore=.2, uncertain=True)
        ruling = dict(reading='大五七剔五', reason='斜穿小口，口上不见独立宽盖',
                      checks={'actionShape':'单口穿撇'}, status='待核')
        resolve(row, '大五七勾剔五？', '大五七勾剔五', ruling, None, 7)
        self.assertEqual(row['candidate'], '大五七剔五')
        self.assertNotIn('confirmedReading', row)
        self.assertEqual(row['auditStatus'], '待核')
        with self.assertRaises(ValueError):
            resolve(row, '勾四', '勾四', ruling, '大五七勾剔五', 7)

    def test_frame_check_stops_repeated_clipping_before_review(self):
        from scripts.review_sheets import check_frames
        image = Image.new('L', (100, 400), 255)
        pen = ImageDraw.Draw(image)
        rows = []
        for y in range(0, 400, 100):
            pen.rectangle((30,y+15,70,y+85), fill=0)
            rows.append(dict(id=str(y), kind='谱字', box=[20,y+5,80,y+95]))
        self.assertEqual(check_frames(image, rows), [])
        for row in rows:
            row['box'][0] = 45
        with self.assertRaisesRegex(ValueError, '截笔'):
            check_frames(image, rows)

    def test_contrasts_preserve_counterexamples_without_nearest_vote(self):
        from scripts.review_sheets import contrasts, action
        self.assertEqual(action('大九注勾踢五'), '勾剔')
        self.assertIn('勾剔', contrasts('绰勾四', ['勾四']))
        self.assertIn('绰挑', contrasts('大六二挑五', ['挑五']))

    def test_agreement_does_not_silence_disagreement(self):
        from scripts.glyph_review import decision, required_checks
        frame = dict(candidate='勾四', basis='初读')
        self.assertEqual(decision(frame, '勾四', '勾四', None), ('勾四', '保留', {}))
        # Disagreements cannot silently fall through without an explicit ruling.
        with self.assertRaises(ValueError):
            decision(frame, '剔四', '剔四', None)
        with self.assertRaises(ValueError):
            decision(frame, '勾四？', '勾四', None)
        # Missing required structured check field must be rejected.
        self.assertIn('innerStrokes', required_checks('大五七勾三', '大五七勾二', '大五七勾三'))
        self.assertIn('topMark', required_checks('名十二历五', '名十二历六五？', '名十二历五？'))
        self.assertIn('actionShape', required_checks('绰勾四', '勾剔四', '绰勾四'))
        with self.assertRaises(ValueError):
            decision(dict(candidate='大五七勾三', basis='初读'), '大五七勾二', '大五七勾三',
                     dict(reading='大五七勾二', reason='勹内两横'))
        # Mismatched innerStrokes vs reading tail must be rejected.
        with self.assertRaises(ValueError):
            decision(dict(candidate='大五七勾三', basis='初读'), '大五七勾二', '大五七勾三',
                     dict(reading='大五七勾二', reason='勹内两横', checks=dict(innerStrokes=3)))
        # Valid structured ruling passes.
        self.assertEqual(
            decision(dict(candidate='大五七勾三', basis='初读'), '大五七勾二', '大五七勾三',
                     dict(reading='大五七勾二', reason='勹顶横不计弦，内仅两横', checks=dict(innerStrokes=2))),
            ('大五七勾二', '改判', dict(innerStrokes=2)),
        )
        # Protected confirmedReading cannot be overwritten.
        with self.assertRaises(ValueError):
            decision(dict(frame, confirmedReading=True), '剔四', '剔四',
                     dict(reading='剔四', reason='穿口有钩', checks=dict(actionShape='单口穿撇')))

    def test_compare_sheet_header_hides_old_reading(self):
        from scripts.review_sheets import compare_header
        header = compare_header('p141-166', '大五七勾三')
        self.assertIn('p141-166', header)
        self.assertNotIn('大五七勾三', header)

    def setUp(self):
        self.book = dict(sha256='abc', pages={'1': dict(regions=[
            dict(id='a', kind='谱字', candidate='勾一', confirmedReading=True),
            dict(id='b', kind='谱字', candidate='勾二', reviewed=True),
            dict(id='c', kind='谱字', candidate='勾三'),
        ])})
        self.entry = dict(page=1, id='b', original='勾二', reading='勾四')
        self.snapshot = dict(version='guqin.book.references/1', baseline='demo-v1',
                             sha256='abc', entries=[self.entry])

    def test_snapshot_replaces_not_appends(self):
        labels = confirmed(self.book, 'demo-v1', self.snapshot)
        self.assertEqual(labels, {'a': '勾一', 'b': '勾四'})
        self.entry['reading'] = '勾二'
        self.assertEqual(confirmed(self.book, 'demo-v1', self.snapshot)['b'], '勾二')
        self.snapshot['entries'] = []
        self.assertEqual(confirmed(self.book, 'demo-v1', self.snapshot), {'a': '勾一'})

    def test_reject_stale_or_ambiguous(self):
        for update in [dict(sha256='other'), dict(baseline='demo-v2'),
                       dict(entries=[self.entry]*2), dict(entries=[dict(self.entry, page=2)]),
                       dict(entries=[dict(self.entry, original='勾三')]),
                       dict(entries=[dict(self.entry, reading='待辨')]),
                       dict(entries=[dict(self.entry, id='a', original='勾一')])]:
            with self.subTest(update=update), self.assertRaises(ValueError):
                confirmed(self.book, 'demo-v1', {**self.snapshot, **update})

    def test_no_implicit_external_rules(self):
        self.assertEqual(profile('unseen'), {})
        self.assertNotIn('prompts', profile('wzz'))
        self.assertTrue(profile('sqmp')['prompts'])
        with self.assertRaises(ValueError):
            profile('..')

    def test_rank_excludes_duplicate_pixels_and_preserves_tie_order(self):
        query = np.array([[[1., 0.], [1., 0.]]])
        bank = np.array([query[0], [[0., 1.], [1., 0.]],
                         [[1., 0.], [0., 1.]], [[1., 0.], [0., 1.]]])
        result = list(rank(query, bank, ['same'], ['same','a','b','c']))
        self.assertEqual(result, [[2, 3, 1]])
        self.assertEqual(list(rank(query, bank[:1], ['same'], ['same'])), [[]])

    def test_guide_reloads_confirmations_and_excludes_current_page(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(vi, 'ROOT', Path(folder)):
            root = Path(folder)
            for name in ('web/demo', 'data/baselines', 'output/references'):
                (root/name).mkdir(parents=True)
            pages = {}
            for n in (1, 2):
                image = Image.new('L', (40, 40), 255)
                ImageDraw.Draw(image).line((3, 5, 16*n, 36), fill=0, width=3)
                path = root/'web'/'demo'/f'p{n:03}.png'
                image.save(path)
                row = dict(id='b' if n == 1 else 'target', box=[0,0,40,40], kind='谱字',
                           candidate='勾二', confirmedReading=n == 2)
                pages[n] = dict(source=path.name, sha256=vi.digest(path),
                                imageSize=[40,40], regions=[row])
            (root/'data'/'baselines'/'demo-v1.json').write_text(json.dumps(dict(
                sha256='abc', pages=pages)))
            source = root/'input.json'
            source.write_text(json.dumps(dict(version='guqin.pages/1',
                coordinates='original-pixel-xyxy-exclusive', pages=[pages[2]])))
            snapshot = root/'output'/'references'/'demo-references.json'
            config = dict(sha256='abc', baseline='demo-v1')
            with patch('scripts.book_guide.editions.profile', return_value=config):
                for i, entries in enumerate([[], [self.entry], []]):
                    snapshot.write_text(json.dumps(dict(self.snapshot, entries=entries)))
                    result = build(source, root/'web'/'demo', root/str(i), 'demo', 2, 'none')
                    self.assertEqual(list(result['banks']), ['demo'])
                    bank = result['banks']['demo']
                    self.assertEqual(bank['eligible'], len(entries))
                    if entries:
                        self.assertEqual(bank['results']['target']['refs'], [dict(id='b', label='勾四')])
                    else:
                        self.assertFalse(bank['results'])
