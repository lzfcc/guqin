import unittest

from experiments.scripts.sqmp_parts import adjudicate, align, parse, score


class SameEditionTests(unittest.TestCase):
    def test_structures_do_not_force_single_pluck(self):
        self.assertEqual(parse('大撮二七'), ('双弦', '', '', '', '大撮', '二七'))
        self.assertEqual(parse('散撮二七')[1], '散')
        self.assertEqual(parse('就历七六'), ('范围', '就', '', '', '历', '七六'))
        self.assertEqual(parse('名十一注勾剔三')[0], '复合')
        self.assertEqual(parse('名十对起')[0], '左手')
        self.assertIsNone(parse('草锁二七'))

    def test_alignment_rejects_duplicates_and_overlaps(self):
        region = dict(id='a', box=[0, 0, 20, 20], kind='谱字')
        row = dict(id='old', box=[1, 1, 19, 19], y=10, p=125)
        for n, m in [(1, 2), (2, 1), (0, 1)]:
            with self.assertRaises(ValueError):
                align({'125': {'regions': [region]*n}}, [row]*m)

    def test_review_requires_cut_check_and_both_references(self):
        cases = {'q': dict(cut=40, refs=[dict(id='a'), dict(id='b')], missing=[])}
        initial = {'q': '大九擘六'}
        line = 'q 范围 合 大九 历六 a,b 厂下横归六'
        self.assertEqual(adjudicate(cases, initial, [line])['q'][0]['text'], '大九历六')
        for lines in ([], [line, line], [line.replace('合', '无')], [line.replace('a,b', 'b')],
                      [line.replace('范围', '单拨')], [line.replace('大九 历六', '大 九历六')]):
            with self.assertRaises(ValueError):
                adjudicate(cases, initial, lines)
        cases['q'].update(missing=['擘'], refs=[dict(id='a')])
        with self.assertRaises(ValueError):
            adjudicate(cases, initial, [line.replace('a,b', 'a')])

    def test_corrected_and_broken_are_counted_separately(self):
        key = {'a': dict(label='历六', old='擘六', grade='中'),
               'b': dict(label='历七', old='歷·七', grade='低')}
        result = score(key, {'a': [dict(text='历六')], 'b': [dict(text='擘七'), dict(text='历七')]})
        self.assertEqual([result[k] for k in ('fixed', 'broken', 'top1', 'top3')], [1, 1, 1, 2])
