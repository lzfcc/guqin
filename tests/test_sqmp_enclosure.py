import unittest

from experiments.scripts.sqmp_enclosure import LOCAL, choose, directions, rank
from experiments.scripts.sqmp_pairs import adjudicate, compare, routes


class EnclosureTests(unittest.TestCase):
    def test_same_string_requires_both_actions_and_balanced_support(self):
        bank = [dict(id=str(i), action=a, strings=s)
                for i, (a, s) in enumerate(['历六', '历六', '擘七', '擘六'])]
        scores = [.8, .2, .99, .7]
        pair = ('历', '擘')
        self.assertEqual(compare(bank, scores, pair, '七'), {'missing': ['历']})
        result = compare(bank, scores, pair, '六')
        self.assertEqual(result['refs'], {'历': ['0'], '擘': ['3']})
        self.assertEqual(result['pick'], '历')

    def test_pair_routes_and_review_preserve_unrelated_fields(self):
        self.assertEqual(routes(dict(a='大九擘六', b='大七历六?')), ['pair', 'doubt'])
        self.assertEqual(routes(dict(a='散打三', b='散挑三')), ['cross'])
        self.assertEqual(routes(dict(a='勾剔三', b='勾三')), ['cross'])
        rows = {'q': dict(first='大九擘六', initial='擘', other='历', sheet=dict(refs=['r', 's']))}
        gold = {'q': '大七历六'}
        checked = adjudicate(rows, gold, ['q 历 r s 厂下无折'])
        self.assertEqual(checked['changes']['q']['text'], '大九历六')
        self.assertEqual(checked['counts']['after'], 0)
        for lines in ([], ['q 历 s r 无折'], ['q 挑 r s 无折']):
            with self.assertRaises(ValueError):
                adjudicate(rows, gold, lines)

    def test_only_single_enclosing_action_votes(self):
        def record(operator, *children):
            node = dict(content=operator, children=[dict(content=c) for c in children])
            return dict(annotation=dict(type='FULL_JIANZIPU', content=node))

        rows = [record('⿸', 'RIGHT_LI', 6), record('⿸', 'RIGHT_BO', 7),
                record('⿹', 'RIGHT_GOU', 3), record('⿹', 'RIGHT_DA', 4),
                record('⿺', 'RIGHT_TIAO', 5), record('⿹', 6, 'RIGHT_LI'),
                record('⿹', 'RIGHT_LI', 'RIGHT_GOU'), record('⿱', 'RIGHT_LI', 5)]
        mapping, counts = directions(rows)
        self.assertEqual(counts['历'], {'⿸': 1})
        self.assertEqual(mapping['历'], mapping['擘'])

    def test_shared_direction_cannot_decide_li_bo(self):
        votes = {'历': [.9, .5, .4], '擘': [.8, .7, .6]}
        self.assertEqual(choose(votes, ('历', '擘'), LOCAL), '擘')
        pool = {'大九历六': .8, '大九擘六': .79, '散挑五': .78, '待辨': .4}
        support = {'历': .1, '擘': .9, '挑': .5}
        self.assertEqual(rank(pool, support, LOCAL), list(pool)[:3])
        self.assertEqual(rank(pool, support, {a: a for a in LOCAL})[0], '大九擘六')
