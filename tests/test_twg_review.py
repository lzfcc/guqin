import unittest

import numpy as np

from scripts import twg_review as review


class ReviewTests(unittest.TestCase):
    def test_segment_context_and_confirmed_readings_do_not_replace_source(self):
        rows = [dict(piece='10', label='原标') for _ in range(13607)]
        groups = review.segments(rows, {1051})
        ids = [g['id'] for s in groups for g in s['glyphs'] if not g['context']]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(len(groups), 5)
        for group in groups:
            self.assertTrue(group['glyphs'][0]['context'] and group['glyphs'][-1]['context'])
        known = [g for g in groups[0]['glyphs'] if g['reading']]
        self.assertEqual([(g['id'],g['reading']) for g in known],
                         [(1049,'大九托七'),(1050,'散勾一'),(1051,'中九勾二')])
        self.assertEqual(known[1]['label'], '原标')
        self.assertTrue(known[2]['holdout'])

    def test_excludes_own_piece_and_prior_review_but_checks_holdout_as_target(self):
        rows = [dict(index=str(i), piece='10' if i <= 3 else '11', label='挑六' if i <= 3 else '勾四')
                for i in range(1, 10)]
        vectors = np.ones((9, 1), dtype=np.float32)
        candidates = review.screen(rows, vectors, held={1, 4}, reviewed={2, 3}, suspect={5})
        self.assertIn(1, candidates)
        self.assertFalse({2, 3}.intersection(candidates))
        self.assertEqual(candidates[1]['votes'], 4)
        self.assertNotIn(candidates[1]['reference'], {1, 2, 3, 4, 5})
        self.assertIn(5, candidates)

    def test_shift_detection_requires_independent_neighbours_within_piece(self):
        rows = [dict(index=str(i), piece='10' if i < 6 else '11', label=str(i)) for i in range(1, 9)]
        predictions = {i: str(i + 1) for i in range(1, 8)}
        self.assertEqual(review.shifted(rows, predictions), {1, 2, 3, 4})
        self.assertFalse(review.shifted(rows, {1: '2', 2: '3', 3: '4'}))

    def test_priority_keeps_suspect_sequence_and_all_remaining_items(self):
        candidates = {i: dict(suspect=i in (3, 4), shift=False, votes=5-i,
                              similarity=.9, support=.65) for i in range(1, 5)}
        self.assertEqual(review.priority(candidates, 3), {1, 3, 4})
        self.assertEqual(len(candidates), 4)
