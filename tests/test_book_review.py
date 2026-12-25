import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.book_review import adjudication_queue, hints_for, main, queue_for, review, select


def frame(key, text, grade='中'):
    return dict(id=key, candidate=text, confidence=grade, kind='谱字')


class BookReviewTests(unittest.TestCase):
    def test_publish_rejects_missing_ruling_and_changed_lock_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline, target = root/'sqmp-v35.json', root/'sqmp-v36.json'
            row = frame('p020-1', '散挑四', '高') | {'box':[0, 0, 16, 16]}
            book = {'pages': {'20': {'regions':[row], 'imageSize':[16,16]}}}
            baseline.write_text(json.dumps(book))
            Image.new('RGB', (16,16), 'white').save(root/'p020.jpg')
            readings, decisions = root/'reads.json', root/'decisions.json'
            data = json.dumps({'p020-1':dict(first='散挑六', reading='散挑六', blind='散挑六',
                                             reason='六脚', grade='中')})
            readings.write_text(data)
            cmd = ['book_review.py', str(baseline), str(root/'run'), '--pages', '20',
                   '--root', tmp, '--readings', str(readings)]
            with patch.object(sys, 'argv', cmd):
                main()
            with patch.object(sys, 'argv', cmd + ['--publish', '--decisions', str(decisions)]):
                decisions.write_text('{}')
                with self.assertRaisesRegex(ValueError, '缺审'):
                    main()
                readings.write_text(data + ' ')
                with self.assertRaisesRegex(ValueError, '锁稿'):
                    main()
                self.assertFalse(target.exists())
                self.assertFalse((root/'run'/'reviewed.json').exists())
                readings.write_text(data)
                decisions.write_text(json.dumps({'p020-1':dict(seen=True, reading='散挑六', grade='中',
                                                                reason='托内点横分脚，不见四框')}))
                main()
            new = json.loads(target.read_bytes())['pages']['20']['regions'][0]
            self.assertEqual((new['previousV35'], new['candidate']), ('散挑四', '散挑六'))
            self.assertEqual(json.loads(baseline.read_bytes()), book)

    def test_overruling_agreement_requires_a_different_frame(self):
        book = {'pages': {'20': {'regions': [frame('a','大七勾五'), frame('b','散挑四','高')]}}}
        readings = {r['id']:dict(first=r['candidate'], reading=r['candidate'], blind=r['candidate'],
                                 grade='中', reason='独读') for r in book['pages']['20']['regions']}
        q = adjudication_queue(book, [20], 42, readings)
        decision = dict(reading='大七绰勾五', grade='低', seen=True, reason='疑有短竖',
                        hook='勹', head='分列')
        for ref in (None, 'a', 'missing'):
            with self.assertRaisesRegex(ValueError, 'contrast'):
                review(book, q, {'a':decision | {'contrast':ref}})

    def test_disagreement_requires_new_evidence_even_if_retaining_baseline(self):
        rows = [frame('a', '散挑四', '高'), frame('b', '吟', '高') | {'kind':'小字'},
                frame('c', '挑五', '高')]
        book = {'pages': {'20': {'regions': rows}}}
        readings = {
            'a': dict(first='散挑四', reading='散挑四', blind='散挑六', grade='中', reason='艹四托'),
            'b': dict(first='猱', reading='猱', grade='中', reason='犭形'),
            'c': dict(first='挑五', reading='挑五', blind='挑五?', grade='中', reason='五底托')}
        for bad in (dict(readings, a={}), dict(readings, c=readings['c'] | {'blind':' '})):
            with self.assertRaises(ValueError):
                adjudication_queue(book, [20], 42, bad)
        with self.assertRaises(ValueError):
            adjudication_queue(book, [20], 42, {k: readings[k] for k in ('a','c')})
        q = adjudication_queue(book, [20], 42, readings)
        self.assertEqual(set(q), {'a','b','c'})
        ds = {r['id']:dict(reading=r['candidate'], grade='中', seen=True, reason='待补') for r in rows}
        with self.assertRaisesRegex(ValueError, '缺审'):
            review(book, q, {k:ds[k] for k in ('a','c')})
        ds['a']['reason'] = '艹四托'
        with self.assertRaisesRegex(ValueError, '独立裁决'):
            review(book, q, ds)
        ds['a']['reason'] = '艹下封框并竖，不是分脚，托底另计'
        ds['b']['reason'] = '今盖下有折，无犭旁'
        ds['c']['reason'] = '五竖转折，排除挑底横'
        review(book, q, ds)

    def test_unanimous_change_and_new_risk_cannot_bypass_review(self):
        book = {'pages': {'20': {'regions': [frame('a','挑四','高')]}}}
        readings = {'a':dict(first='历六', reading='历六', blind='历六', grade='中', reason='厂六')}
        q = adjudication_queue(book, [20], 42, readings)
        self.assertIn('历擘', q['a']['checks'])
        with self.assertRaisesRegex(ValueError, '历、擘'):
            review(book, q, {'a':dict(reading='挑四', grade='中', seen=True, reason='凵内四，不是厂')})

    def test_following_string_and_hidden_juan_require_review_not_replacement(self):
        rows = [frame('a', '至五', '高'), frame('b', '六', '高'),
                frame('c', '勾五', '高'), frame('d', '六', '高') | {'kind': '小字'},
                frame('e', '大七掐起', '高') | {'alternatives': ['大七涓七']},
                frame('f', '大七掐起', '高') | {'alternatives': ['大七涓六七']}]
        book = {'pages': {'54': {'regions': rows}}}
        queue = queue_for(book, [54], 42)
        self.assertIn('蠲五', queue['a']['checks'])
        self.assertNotIn('蠲五', queue['c']['checks'])
        self.assertIn('涓弦', queue['e']['checks'])
        self.assertNotIn('涓弦', queue['f']['checks'])
        self.assertEqual(queue['e']['original'], '大七掐起')

    def test_hints_use_complete_string_and_alternatives_without_editing(self):
        rows = [frame('p050-1', '散涓七'), frame('p050-2', '大九涓六七'),
                frame('p050-3', '名十挑七') | {'alternatives': ['名十涓七', '散涓七']}]
        book = {'pages': {'50': {'regions': rows}}}
        before = copy.deepcopy(book)
        hints = hints_for(book, [50])
        self.assertIn('涓弦', hints['frames']['p050-1'])
        self.assertNotIn('涓弦', hints['frames'].get('p050-2', []))
        self.assertEqual(hints['frames']['p050-3'].count('涓弦'), 1)
        self.assertEqual(before, book)

    def test_hints_scope_by_kind_and_exclude_batch_examples(self):
        rows = [frame('p020-1', '上八今', '高') | {'kind': '小字'},
                frame('p020-2', '古今') | {'kind': '正文'},
                frame('p020-3', '今') | {'kind': '题署'}]
        book = {'pages': {'20': {'regions': rows + [frame('p020-10','吟') | {'kind':'小字'}]},
                          '25': {'regions': [frame('p025-15','吟') | {'kind':'小字'}]}}}
        hints = hints_for(book, [20])
        self.assertEqual(hints['frames'], {'p020-1': ['今吟']})
        self.assertEqual(hints['rules']['今吟']['examples'], ['p025-15'])
        self.assertEqual(hints_for(book, [20,25])['rules']['今吟']['examples'], [])

    def setUp(self):
        self.book = {'pages': {
            '10': {'regions': [frame('p010-1', '历六'), frame('p010-2', '擘六')]},
            '20': {'regions': [frame('p020-1', '大九擘六'), frame('p020-2', '至一', '低'),
                               frame('p020-3', '草锁七', '低')]},
        }}
        self.queue = queue_for(self.book, [20], 42)
        self.decisions = {
            'p020-1': dict(seen=True, reading='大九历六', grade='中', reason='左大与右九分列，厂口不闭', head='分列',
                           li='p010-1', bo='p010-2'),
            'p020-2': dict(seen=True, reading='至一', grade='中', reason='两弦之间单横',
                           context=['p020-1', 'p020-3']),
            'p020-3': dict(seen=True, reading='草锁七', grade='低', reason='两支未清'),
        }

    def test_rejects_incomplete_reviews_before_mutating_any_frame(self):
        before = copy.deepcopy(self.book)
        for key, change in [('p020-1', {'bo': 'p020-1'}), ('p020-1', {'li': 'p010-2'}),
                            ('p020-2', {'context': ['p020-1']}), ('p020-2', {'seen': False}),
                            ('p020-2', {'reason': ' '}), ('p020-3', {'grade': '中'}),
                            ('p020-3', {'reading': '待辨', 'grade': '中'})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                review(self.book, self.queue, {**self.decisions, key: self.decisions[key] | change})
            self.assertEqual(before, self.book)
        del self.decisions['p020-3']
        with self.assertRaisesRegex(ValueError, '缺审'):
            review(self.book, self.queue, self.decisions)

    def test_jiu_requires_head_evidence_even_when_both_readers_agree(self):
        rows = [frame(str(i), t, '高') for i, t in enumerate(
            ('大九挑四', '大七挑六', '九挑四', '就挑六', '大七八挑六', '名九挑四', '大挑六'))]
        book = {'pages': {'69': {'regions': rows}}}
        queue = queue_for(book, [69], 42)
        self.assertEqual([k for k, v in queue.items() if '就与指徽' in v['checks']], ['0', '1', '2', '3', '6'])
        task = {'0': queue['0']}
        d = dict(seen=True, reading='大九挑四', grade='中', reason='右弯，底托四')
        for extra in ({}, {'head':'未辨'}, {'head':'独体'}, {'head':'分列', 'reading':'就挑四'}):
            with self.assertRaisesRegex(ValueError, '就与指徽'):
                review(book, task, {'0': d | extra})
        review(book, task, {'0': d | dict(head='独体', reading='就挑四', reason='横撇右弯同起，四在托内')})
        self.assertEqual(rows[0]['candidate'], '就挑四')

    def test_hook_requires_independent_shape_not_just_a_reading(self):
        rows = [frame('p037-181', '名七勾三', '高'), frame('p037-205', '名注勾三'),
                frame('p037-263', '勾三'), frame('p037-193', '散打摘三')]
        book = {'pages': {'37': {'regions': rows}}}
        queue = queue_for(book, [37], 42)
        for key in ('p037-181', 'p037-205', 'p037-263'):
            self.assertIn('勾打', queue[key]['checks'])
        self.assertNotIn('勾打', queue['p037-193']['checks'])
        key = 'p037-181'
        task = {key: queue[key]}
        decision = dict(seen=True, reading='名七勾三', grade='中', reason='勹右钩包三弦')
        for extra in ({}, {'hook': '丁'}, {'hook': '未辨'}):
            with self.assertRaisesRegex(ValueError, '勾打'):
                review(book, task, {key: decision | extra})
        decision.update(hook='丁', reading='名七打三', reason='横过右竖，左侧无独立撇')
        review(book, task, {key: decision})
        self.assertEqual(rows[0]['candidate'], '名七打三')

    def test_check_modifier_even_outside_middle_sample(self):
        page = self.book['pages']['20']
        page['regions'] += [frame('p020-4','中十按打一','高'), frame('p020-5','名十对按','高')]
        queue = queue_for(self.book, [20], 42)
        self.assertIn('绰按', queue['p020-4']['checks'])
        self.assertNotIn('绰按', queue.get('p020-5', {}).get('checks', []))
        decisions = {'p020-4':dict(seen=True, reading='中十按打一', grade='低', hook='丁', reason='白形待核')}
        task = {'p020-4':queue['p020-4']}
        with self.assertRaisesRegex(ValueError, '绰'):
            review(self.book, task, decisions)
        decisions['p020-4'].update(reading='中十绰打一', reason='卓省形在丁头上，非女寸')
        review(self.book, task, decisions)

    def test_short_chuo_position_does_not_flag_normal_tenth_hui(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('食十上勾三', '大九上勾五', '大七卜历七', '食十十勾四', '名十勾二', '名十一打四', '食十绰勾三'))]
        book = {'pages': {'59': {'regions': rows}}}
        queue = queue_for(book, [59], 42)
        self.assertEqual([k for k, v in queue.items() if '绰位' in v['checks']], ['0', '1', '2', '3'])
        d = dict(seen=True, reading='食十绰勾三', grade='中', hook='勹', reason='勹内三横')
        with self.assertRaisesRegex(ValueError, '绰'):
            review(book, {'0': queue['0']}, {'0': d})
        d['reason'] = '食旁十为徽，勹上另有卓头短竖右横，省日。'
        review(book, {'0': queue['0']}, {'0': d})

    def test_hui_and_tuo_checks_exclude_string_numbers(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('大六七剔四', '名七八掐起', '大九七撮三五', '托撮四七', '散涓六七', '撮七四', '大七挑七',
             '名八对起', '名八抹七', '名八勾五'))]
        queue = queue_for({'pages': {'53': {'regions': rows}}}, [53], 42)
        self.assertEqual([k for k, v in queue.items() if '六七与七八' in v['checks']], ['0', '1'])
        self.assertEqual([k for k, v in queue.items() if '托与七' in v['checks']], ['2', '3'])
        self.assertEqual([k for k, v in queue.items() if '徽下' in v['checks']], ['7', '8'])

    def test_lift_check_distinguishes_separate_dui_and_qiaqi(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('名十二对起', '跪五六對起', '名十掐起', '名十对掐起', '拶对'))]
        queue = queue_for({'pages': {'61': {'regions': rows}}}, [61], 42)
        self.assertEqual([k for k, v in queue.items() if '巴上并笔' in v['checks']], ['0', '1', '2'])

    def test_eight_shang_rechecks_adjacent_hui_but_not_other_strings(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('大八挑七', '大七八挑七', '大八上挑七', '大八挑六', '大六七挑七'))]
        queue = queue_for({'pages': {'69': {'regions': rows}}}, [69], 42)
        self.assertEqual([k for k, v in queue.items() if '八上' in v['checks']], ['0', '1', '2'])

    def test_chuo_and_yan_checks_distinguish_position_from_string(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('大四绰勾三', '大七綽剔三', '四剔三', '罨剔三', '大四剔三', '大四罨五', '勾四', '绰勾剔三'))]
        queue = queue_for({'pages': {'60': {'regions': rows}}}, [60], 42)
        self.assertEqual([k for k, v in queue.items() if '绰勾剔' in v['checks']], ['0', '1', '7'])
        self.assertEqual([k for k, v in queue.items() if '罨与四' in v['checks']], ['2', '3'])

    def test_mo_check_flags_zhu_before_strings_or_tiao_without_rewriting(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('大七注挑三', '名十注六', '大五注挑四', '注历六', '大七抹挑三', '大七注抹三'))]
        queue = queue_for({'pages': {'41': {'regions': rows}}}, [41], 42)
        self.assertEqual([k for k, v in queue.items() if '抹与注' in v['checks']], ['0', '1', '2'])
        self.assertEqual(queue['2']['original'], '大五注挑四')

    def test_suo_and_gun_have_separate_review_queues(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('就小滚', '小鎖七', '滚五', '中外锁待辨', '长锁七', '滚七至一', '滚四三', '小瑣七', '長滾'))]
        queue = queue_for({'pages': {'45': {'regions': rows}}}, [45], 42)
        self.assertEqual([k for k, v in queue.items() if '锁形' in v['checks']], ['1', '3', '7'])
        self.assertEqual([k for k, v in queue.items() if '滚弦' in v['checks']], ['0', '2', '8'])

    def test_recheck_suspect_shapes_even_when_low(self):
        for text in ('就长滚', '長滾', '散焦', '九合同'):
            decision = self.decisions['p020-3'] | {'reading': text}
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, '长锁'):
                review(self.book, self.queue, self.decisions | {'p020-3': decision})
        for text in ('就长锁', '轮七', '滚四三'):
            decision = self.decisions['p020-3'] | {'reading': text}
            review(copy.deepcopy(self.book), self.queue, self.decisions | {'p020-3': decision})

    def test_transitions_are_separate_from_corrections(self):
        stats = review(self.book, self.queue, self.decisions)['p020']
        self.assertEqual((stats['低转中'], stats['改读'], stats['抽查改读仍中']), (1, 1, 1))
        self.assertEqual(self.book['pages']['20']['regions'][0]['candidate'], '大九历六')

    def test_sample_excludes_regression_and_keeps_risks_outside_spot_check(self):
        self.book['pages']['154'] = {'regions': [frame('p154-1', '散挑五')]}
        self.book['pages']['20']['regions'].extend(frame(f'p020-{i}', '擘七') for i in range(4, 40))
        self.assertEqual(select(self.book, 42, 1, [154]), [20])
        queue = queue_for(self.book, [20], 42)
        self.assertEqual(len(queue), 39)
        self.assertEqual(sum('抽查' in t['checks'] for t in queue.values()), 20)
