import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

from experiments.scripts.sqmp_replay import evaluate as evaluate_replay, find
from experiments.scripts.sqmp_three import answers, evaluate, needs_review, resolve


class ThreeReadingTests(unittest.TestCase):
    def test_holdout_gain_does_not_compensate_for_a_lost_correction(self):
        key = {'corrected': {'a':'就挑四','b':'就挑六'}, 'hold': {'c':'历六'}}
        before = {'a':'就挑四', 'b':'大七挑六', 'c':'擘六'}
        after = {'a':'大七挑四', 'b':'就挑六', 'c':'歷六'}
        self.assertFalse(evaluate_replay(key, before, after)['passed'])
        self.assertFalse(evaluate_replay(key, before, before)['passed'])
        self.assertTrue(evaluate_replay(key, before, after | {'a':'就挑四'})['passed'])

    def test_pixel_search_does_not_need_readings_or_return_query(self):
        image = Image.new('L', (180, 60), 255)
        draw = ImageDraw.Draw(image)
        for x in (0, 120):
            draw.line((x+10,10,x+50,50), fill=0, width=5)
        draw.line((70,50,110,10), fill=0, width=5)
        rows = [dict(id=f'p020-{i}', kind='谱字', box=[x,0,x+60,60])
                for i,x in enumerate((0,60,120))]
        with TemporaryDirectory() as tmp:
            image.save(Path(tmp)/'p020.jpg', quality=100)
            _, hits = find({'pages':{'20':{'regions':rows}}}, Path(tmp), 'p020-0', [20], 3)
        self.assertEqual([hit[1] for hit in hits], ['p020-2','p020-1'])

    def test_sparse_guides_keep_original_numbers(self):
        self.assertEqual(answers(['x', 'y', 'z'], ['3 历六'], [3]), {'z': '历六'})
        for lines in ([], ['1 历六'], ['3 历六', '3 擘六']):
            with self.assertRaises(ValueError):
                answers(['x', 'y', 'z'], lines, [3])

    def test_agreement_does_not_erase_doubt(self):
        self.assertFalse(needs_review(['歷六', '历六']))
        self.assertTrue(needs_review(['歷六？', '历六']))
        self.assertTrue(needs_review(['待辨', '待辨']))
        self.assertTrue(needs_review(['擘六', '历六']))

    def test_unread_guides_are_not_votes_or_successes(self):
        rows = {'1': dict(id='y', raw=['打三', '打三'], vote='打三', review=False, conflict=False),
                '2': dict(id='x', raw=['勾三?', '勾三', '勾五'], vote='勾三', review=True, conflict=True)}
        with self.assertRaises(ValueError):
            resolve(rows, [])
        reviewed = resolve(rows, ['2 勾五 框中有折'])
        counts = evaluate(rows, reviewed, {'y': '打三', 'x': '勾五'})['counts']
        self.assertEqual([counts[k] for k in ('guideRead', 'C', 'thirdOnly', 'vote', 'final')], [1, 1, 1, 1, 2])
