import copy
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.book_manual import apply_review
from scripts.book_scores import score_book
from scripts.book_review import adjudication_queue, hints_for, insert_missing_frames, main, map_skipped_draft, prepare, queue_for, retire_frames, review, select


def frame(key, text, grade='中'):
    return dict(id=key, candidate=text, confidence=grade, kind='谱字')


class BookScoreTests(unittest.TestCase):
    def setUp(self):
        image = Image.new('L', (40, 20), 240)
        image.paste(0, (5, 5, 15, 15))
        image.paste(240, (7, 7, 13, 13))
        image.paste(190, (25, 5, 35, 15))
        stream = io.BytesIO()
        image.save(stream, format='WEBP', lossless=True)
        self.data = stream.getvalue()
        self.page = dict(source='p134.webp', sha256=hashlib.sha256(self.data).hexdigest(),
                         imageSize=[40, 20], regions=[
                             frame('a', '勾四', '高') | dict(box=[0, 0, 20, 20], confirmedReading=True, confidenceScore=1.0),
                             frame('b', '勾四', '低') | dict(box=[0, 0, 20, 20]),
                             frame('c', '○') | dict(kind='圈记', box=[20, 0, 40, 20])])
        self.book = dict(coordinates='deskewed-webp-pixel-xyxy-exclusive', pages={'134': self.page})

    def score(self):
        with patch.object(Path, 'read_bytes', return_value=self.data):
            score_book(self.book, Path('web') / 'wzz')

    def test_corrected_page_preserves_manual_score_and_grades_without_review(self):
        original = copy.deepcopy(self.book)
        self.score()
        a, b, c = self.page['regions']
        self.assertEqual(a['confidenceScore'], 1.0)
        self.assertEqual(b.pop('confidenceScore'), .25)
        self.assertEqual(c.pop('confidenceScore'), .5)
        self.assertEqual(self.book, original)

    def test_corrected_page_requires_matching_source_and_digest(self):
        for field, bad in [('source', 'p135.webp'), ('sha256', '0' * 64)]:
            with self.subTest(field=field), patch.dict(self.page, {field: bad}):
                with self.assertRaisesRegex(ValueError, '134'):
                    self.score()


class ManualReviewTests(unittest.TestCase):
    def setUp(self):
        self.row = frame('p016-1', '涓三', '低') | dict(box=[1, 2, 3, 4], alternatives=['涓二'])
        self.other = frame('p016-2', '勾四', '中') | dict(box=[1, 5, 3, 8])
        self.book = dict(sha256='book', pages={'16':dict(regions=[self.row,self.other])})
        self.source = copy.deepcopy(self.book)
        self.change = dict(id='p016-1', page=16, original='涓三', reading='「涓三·勾四')
        self.diff = dict(version='guqin.book.diff/1', baseline='sqmp-v68', sha256='book', changes=[self.change])

    def test_only_explicit_edits_are_confirmed_verbatim(self):
        apply_review(self.book, self.source, self.diff, 69, range(9,31))
        self.assertEqual(self.row['candidate'], '「涓三·勾四')
        self.assertEqual(self.row['previousV69'], '涓三')
        self.assertEqual(self.row['confidenceScore'], 1.0)
        self.assertTrue(self.row['confirmedReading'])
        self.assertNotIn('alternatives', self.row)
        self.assertEqual(self.other, self.source['pages']['16']['regions'][1])
        task = dict(original=self.row['candidate'], checks=[], adjacent=['p016-2'])
        decision = dict(seen=True, grade='高', reading=self.row['candidate'], reason='琴人校订含复奏记',
                        hook='勹', context=['p016-2'])
        review(self.book, {'p016-1':task}, {'p016-1':decision})
        self.assertEqual(self.row['confidenceScore'], 1.0)

    def test_conflict_does_not_partially_confirm(self):
        self.diff['changes'].append(dict(id='p016-2', page=16, original='勾四', reading='勾五'))
        self.other['box'][0] += 1
        with self.assertRaisesRegex(ValueError, 'p016-2'):
            apply_review(self.book, self.source, self.diff, 69, range(9,31))
        self.assertEqual(self.row, self.source['pages']['16']['regions'][0])


class BookReviewTests(unittest.TestCase):
    def test_blind_longer_li_requires_string_evidence(self):
        rows = [frame('a','大五历五','中'), frame('b','历七六','中'), frame('c','擘六','中')]
        book = {'pages': {'157': dict(regions=rows)}}
        votes = {r['id']:dict(first=r['candidate'], reading=r['candidate'], blind=r['candidate'],
                              grade='中', reason='独读') for r in rows}
        votes['a']['blind'] = '大五历六五？'
        q = adjudication_queue(book, [157], 42, votes)
        d = dict(seen=True, reading='大五历五', grade='中', reason='大右五，下厂五', li='b', bo='c')
        with self.assertRaisesRegex(ValueError, '分脚'):
            review(book, {'a':q['a']}, {'a':d})
        d.update(reading='大五历六五', reason='厂内六的分脚下另有五折')
        review(book, {'a':q['a']}, {'a':d})

    def test_bola_and_cuo_need_distinct_heads(self):
        book = {'pages': {'157': dict(regions=[frame('a','名八撮二散四','中')])}}
        q = queue_for(book, [157], 42)
        d = dict(seen=True, reading='名八撮二散四', grade='低', reason='中竖分两支')
        with self.assertRaisesRegex(ValueError, '癶'):
            review(book, q, {'a':d})
        d.update(reading='拨剌二散', reason='癶下贯口，无早，右双竖不封底')
        review(book, q, {'a':d})

    def test_qi_before_string_needs_juan_contrast_not_qicuo(self):
        rows = [frame(str(i), t, '中') for i,t in enumerate(('散齐三', '齐撮', '齊齪', '蠲三'))]
        book = {'pages': {'44': dict(regions=rows)}}
        q = queue_for(book, [44], 42)
        self.assertEqual([k for k,v in q.items() if '齐蠲' in v['checks']], ['0'])
        d = dict(seen=True, reading='散齐三', grade='低', reason='交叉形下三横')
        with self.assertRaisesRegex(ValueError, '蠲'):
            review(book, {'0':q['0']}, {'0':d})
        d.update(reading='散蠲三', reason='艹下兴形腰横分脚，下三横')
        review(book, {'0':q['0']}, {'0':d})

    def test_fu_range_checks_top_bar_with_and_without_san(self):
        for text in ('散拂至', '拂至'):
            with self.subTest(text=text):
                rows = [frame('a', text, '中'), frame('b', '拂至', '中')]
                book = {'pages': {'83': dict(regions=rows)}}
                q = queue_for(book, [83], 42)
                task = {'a': q['a']}
                d = dict(seen=True, reading=text, grade='中', contrast='b', context=['b'], reason='弗双竖下横厶')
                with self.assertRaisesRegex(ValueError, '拂顶散记'):
                    review(book, task, {'a':d})
                d['reason'] = '弗双竖首折上' + ('另有散横' if text.startswith('散') else '无散横')
                review(book, task, {'a':d})

    def test_open_string_cannot_borrow_strokes_for_chuo(self):
        rows = [frame(str(i), t, '高') for i,t in enumerate(('散绰挑五', '散挑五', '大七绰历四'))]
        book = {'pages': {'153': dict(regions=rows)}}
        q = queue_for(book, [153], 42)
        self.assertIn('散绰复核', q['0']['checks'])
        self.assertNotIn('散绰复核', q.get('2', {}).get('checks', []))
        d = dict(seen=True, reading='散绰挑五', grade='低', reason='散下疑卓头')
        with self.assertRaisesRegex(ValueError, '散绰'):
            review(book, {'0':q['0']}, {'0':d})
        d.update(reading='散挑五', reason='双竖下是五首横，底托另起')
        with self.assertRaisesRegex(ValueError, '散绰'):
            review(book, {'0':q['0']}, {'0':d | {'alternatives':['散綽挑五']}})
        review(book, {'0':q['0']}, {'0':d})

    def test_fu_and_lian_require_stroke_evidence(self):
        row = frame('a', '急连历六', '高')
        book = {'pages': {'153': dict(regions=[row])}}
        votes = {'a': dict(first='急连历六', reading='急连历六', blind='急连历六', grade='中', reason='初读')}
        queue = adjudication_queue(book, [153], 1, votes)
        self.assertIn('连涓', queue['a']['checks'])
        with self.assertRaisesRegex(ValueError, '贯竖'):
            review(book, queue, {'a': dict(seen=True, reading='急连历六', grade='低', reason='顶斜分疑急，車下厂六')})

    def test_gun_and_juan_order_checked_before_range(self):
        rows = [frame(str(i), t, '高') for i,t in enumerate(('涓六七','至一','涓六七','勾六'))]
        votes = {r['id']:dict(first=r['candidate'], reading=r['candidate'], blind=r['candidate'],
                              grade='中', reason='初读') for r in rows}
        book = {'pages':{'156':dict(regions=rows)}}
        queue = adjudication_queue(book,[156],1,votes)
        self.assertIn('滚涓复核', queue['0']['checks'])
        self.assertNotIn('滚涓复核', queue['2']['checks'])
        decision = dict(seen=True, grade='中', reading='滚七', reason='底七另折', contrast='2', context=['1'])
        with self.assertRaisesRegex(ValueError, '分脚'):
            review(book, {'0':queue['0']}, {'0':decision})
        decision['reason'] = '两斜在厶上作公，七另弯'
        review(book, {'0':queue['0']}, {'0':decision})
    def test_mislabeled_notation_needs_blind_reading_and_notation_checks(self):
        row = frame('a', '上十') | dict(kind='小字')
        book = {'pages': {'151': dict(regions=[row])}}
        votes = {'a':dict(first='散勾四', reading='散勾四', grade='中', reason='双竖', notationInstead=True)}
        with self.assertRaisesRegex(ValueError, '盲读'):
            adjudication_queue(book,[151],1,votes)
        votes['a']['blind'] = '散勾四'
        queue = adjudication_queue(book,[151],1,votes)
        self.assertIn('勾打', queue['a']['checks'])
        review(book, queue, {'a':dict(seen=True, reading='散勾四', grade='中', reason='散下斜撇包四', hook='勹')})
        self.assertEqual(row['kind'], '谱字')

    def test_section_circle_can_release_first_note_but_not_its_center(self):
        rows = [dict(id='title', kind='题署', column=1, box=[0,0,10,5]),
                dict(id='dot', kind='圈记', column=1, box=[0,5,10,25], candidate='包', confidence='中')]
        rows += [frame(k, '四') | dict(column=1, box=[0,y,10,y+10])
                 for k,y in [('a',25), ('b',35), ('c',45)]]
        book = {'pages': {'147': dict(regions=rows, imageSize=[10,55])}}
        votes = {k:dict(first='四', reading='四', blind='四', grade='中', reason='口内两竖',
                        recutGroup='a', recutBox=[0,t,10,b]) for k,t,b in [('a',16,28),('b',28,41),('c',41,55)]}
        votes['a']['sectionCircleBox'] = [0,5,10,16]
        queue = adjudication_queue(book,[147],1,votes)
        self.assertEqual(queue['dot']['circleBox'], [0,5,10,16])
        votes['a']['sectionCircleBox'][3] = votes['a']['recutBox'][1] = 15
        with self.assertRaisesRegex(ValueError, '保留圈心'):
            adjudication_queue(book,[147],1,votes)

    def test_title_reclaims_only_text_below_stationary_circle(self):
        rows = [frame(k, '四') | dict(column=1, box=[0,y,10,y+20])
                for k,y in [('a',0),('b',20),('c',40)]]
        rows.extend([dict(id='dot', kind='圈记', column=1, box=[6,43,9,46], candidate='○'),
                     dict(id='title', kind='题署', column=1, box=[0,60,10,100], candidate='入本調', confidence='中')])
        book = {'pages': {'146': dict(regions=rows, imageSize=[10,100])}}
        votes = {k:dict(first='四', reading='四', blind='四', grade='中', reason='口内两竖',
                        recutGroup='a', recutBox=[0,t,10,b]) for k,t,b in [('a',0,14),('b',14,27),('c',27,42)]}
        votes['c']['followingTitleBox'] = [0,45,10,100]
        with self.assertRaisesRegex(ValueError, '圈后'):
            adjudication_queue(book,[146],1,votes)
        votes['c']['followingTitleBox'][1] = 47
        queue = adjudication_queue(book,[146],1,votes)
        review(book, {'title':queue['title']}, {'title':dict(seen=True, reading='入本調', grade='中', reason='入在圈下')})
        self.assertEqual(rows[-1]['box'], [0,47,10,100])

    def test_retire_preserves_original_and_checks_the_second_half(self):
        rows = [frame(k, '四') | dict(column=1, box=[0,y,8,y+10]) for k,y in [('a',0),('b',10)]]
        book = {'pages': {'133': dict(regions=rows)}}
        votes = {'a':dict(mergeNext='b', recutBox=[0,0,8,14], layoutReason='勾尾误拆')}
        with self.assertRaisesRegex(ValueError, '两中心'):
            retire_frames(book, [133], votes)
        votes['a']['recutBox'][3] = 20
        rows[1]['reviewed'] = True
        with self.assertRaisesRegex(ValueError, '手校'):
            retire_frames(book, [133], votes)
        rows[1].pop('reviewed')
        retire_frames(book, [133], votes)
        self.assertEqual(len(rows), 1)
        info = book['pages']['133']['retiredFrames']['b']
        self.assertEqual((info['mergedInto'],info['original']['box']), ('a',[0,10,8,20]))

    def test_missing_frame_preserves_old_ids_and_requires_blind_vote(self):
        rows = [frame(f'p129-{i}', '四') | dict(column=1, box=[0, y, 8, y+20])
                for i, y in [(1, 0), (2, 20)]]
        book = {'pages': {'129': dict(regions=rows, imageSize=[8, 40])}}
        votes = {f'p129-{i}': dict(first='四', reading='四', grade='中', reason='框内两笔',
                                    blind='四', recutGroup='p129-3', recutBox=[0, y, 8, z])
                 for i, y, z in [(3, 0, 12), (1, 12, 25), (2, 25, 40)]}
        votes['p129-3']['insertBefore'] = 'p129-1'
        insert_missing_frames(book, [129], votes)
        self.assertEqual([r['id'] for r in rows], ['p129-3', 'p129-1', 'p129-2'])
        self.assertTrue(rows[0]['added'])
        self.assertIn('p129-3', adjudication_queue(book, [129], 1, votes))
        with self.assertRaisesRegex(ValueError, '新号'):
            insert_missing_frames(book, [129], votes)
        del votes['p129-3']['blind']
        with self.assertRaisesRegex(ValueError, '盲读'):
            adjudication_queue(book, [129], 1, votes)

    def test_early_pages_allow_only_targeted_review_on_reviewed_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = frame('p009-1', '散挑四') | {'box': [0, 0, 16, 16]}
            book = {'pages': {'9': {'regions': [row], 'reviewed': True, 'imageSize': [16, 16]}}}
            (root/'base.json').write_text(json.dumps(book))
            Image.new('RGB', (16, 16), 'white').save(root/'p009.jpg')
            (root/'readings.json').write_text(json.dumps({'p009-1': dict(
                first='散挑四', reading='散挑四', blind='散挑四', grade='中', reason='艹下四')}))
            cmd = ['book_review.py', str(root/'base.json'), str(root/'run'), '--root', tmp,
                   '--pages', '9', '--readings', str(root/'readings.json')]
            with patch.object(sys, 'argv', cmd), self.assertRaises(ValueError):
                main()
            with patch.object(sys, 'argv', cmd + ['--frames', 'p009-1']):
                main()
            self.assertIn('定向补校', json.loads((root/'run'/'queue.json').read_bytes())['queue']['p009-1']['checks'])

    def test_rejected_hook_hypothesis_does_not_force_low(self):
        row = frame('x', '勾五')
        book = {'pages': {'20': {'regions':[row]}}}
        q = queue_for(book, [20], 1)
        d = dict(seen=True, reading='散五', grade='中', reason='艹下五独立，右边为栏线', hook='非单拨')
        with self.assertRaisesRegex(ValueError, '勾打'):
            review(book, q, {'x':d | {'reading':'打五'}})
        review(book, q, {'x':d})

    def test_confidence_uses_evidence_not_old_grade_or_agreement_alone(self):
        from scripts.book_scores import assessment
        row = frame('x', '散挑四', '低') | dict(basis='艹下四框，外有仰底')
        votes = dict(first='散挑四', reading='散挑四', blind='散挑四')
        self.assertEqual(assessment(row, votes, .95, .94)[0], '高')
        self.assertNotEqual(assessment(row, votes, 0, 0)[0], '高')
        self.assertEqual(assessment(row | dict(candidate='待辨'), votes, .99, .99)[0], '低')
        self.assertNotEqual(assessment(row | dict(alternatives=['散挑五']), votes, .99, .99)[0], '高')
        note = frame('m', '压爪起') | dict(kind='小字', basis='下分三笔')
        self.assertNotEqual(assessment(note, dict(reading='压爪起'), .99, .99)[0], '高')
        nine = row | dict(candidate='大九挑七')
        same = dict(first='大九挑七', reading='大九挑七', blind='大九挑七')
        self.assertNotEqual(assessment(nine, same, .95, .94)[0], '高')
        same['decision'] = dict(seen=True, reading='大九挑七', reason=nine['basis'], aboveNine='无', head='分列')
        self.assertEqual(assessment(nine, same, .95, .94)[0], '高')

    def test_claw_shape_is_not_a_compound_reading_even_at_low_confidence(self):
        for text in ('爪拂历五', '爪撮四散七', '爪撮擘三'):
            with self.subTest(text=text):
                row = frame('a', text)
                book = {'pages': {'120': {'regions': [row]}}}
                queue = queue_for(book, [120], 1)
                d = dict(seen=True, reading=text, grade='低', reason='爪头下分笔')
                with self.assertRaisesRegex(ValueError, '爪形'):
                    review(book, queue, {'a': d})
        row = frame('a', '掐撮三声', '低')
        book = {'pages': {'120': {'regions': [row]}}}
        review(book, queue_for(book, [120], 1),
               {'a': dict(seen=True, reading='掐撮三声', grade='中', reason='三横与尸分列')})

    def test_locked_peers_include_unanimous_unsampled_and_use_recuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = {'pages': {}}
            reads = {}
            for n in (20, 21):
                im = Image.new('RGB', (96, 48), 'white')
                im.paste('black', (25, 3, 30, 42))
                im.paste('black', (65, 20, 93, 25))
                im.save(root/f'p{n:03}.jpg', quality=100)
                rows = []
                for i, text in enumerate(('散挑四', '散挑五')):
                    k = f'p{n:03}-{i}'
                    rows.append(frame(k, text, '高') | {'box':[i*48, 0, (i+1)*48, 48]})
                    reads[k] = dict(first=text, reading=text, blind=text, grade='中', reason='仰底')
                book['pages'][str(n)] = dict(regions=rows, imageSize=[96,48])
            reads['p020-0']['recutBox'] = [8, 0, 48, 48]
            reads['p021-1']['grade'] = '低'
            queue = prepare(book, root, root/'run', [20,21], 42, reads)
            self.assertNotIn('p021-0', queue)
            peers = json.loads((root/'run'/'peers.json').read_bytes())
            self.assertEqual(set(peers), set(reads))
            self.assertEqual(peers['p021-0']['whole'], 'p020-0')
            self.assertEqual(peers['p020-0']['box'], [8, 0, 48, 48])
            self.assertTrue((root/'run'/peers['p020-0']['sheet']).is_file())

    def test_unresolved_hui_and_stacked_strokes_need_a_separate_contrast(self):
        for text in ('跪勾五', '跪对起', '大七抹剔三', '合剔五', '抹勾剔五'):
            with self.subTest(text=text):
                rows = [frame('a', text, '高'), frame('b', '跪七挑六', '高')]
                book = {'pages': {'120': {'regions': rows}}}
                queue = queue_for(book, [120], 1)
                self.assertEqual(list(queue), ['a'])
                decision = dict(seen=True, reading=text, grade='低', reason='右侧笔画残损', hook='勹', head='分列')
                for contrast in (None, 'a'):
                    with self.assertRaisesRegex(ValueError, 'contrast'):
                        review(book, queue, {'a': decision | {'contrast': contrast}})
                review(book, queue, {'a': decision | {'contrast': 'b'}})

    def test_targeted_correction_requires_reviewed_page_and_all_target_votes(self):
        page = {'regions':[frame('a','名七对'), frame('b','散勾四')]}
        book = {'pages':{'94':page}}
        reads = {'a':dict(first='名七锁打', reading='名七对', blind='名七猱？',
                          grade='低', reason='三曲右寸')}
        with self.assertRaisesRegex(ValueError, '已二读'):
            adjudication_queue(book, [94], 1, reads, frames=['a'])
        page['reviewed'] = True
        q = adjudication_queue(book, [94], 1, reads, frames=['a'])
        self.assertEqual(list(q), ['a'])
        self.assertIn('拶对', q['a']['checks'])
        for ids in (['a','a'], ['a','b'], ['a','missing']):
            with self.assertRaises(ValueError):
                adjudication_queue(book, [94], 1, reads, frames=ids)
        with self.assertRaisesRegex(ValueError, '覆盖'):
            adjudication_queue(book, [94], 1, reads)

    def test_title_only_page_requires_visual_ruling_but_no_notation_vote(self):
        title = frame('p110-1', '神奇秘譜下') | {'kind':'题署'}
        book = {'pages': {'110': {'regions':[title]}}}
        with self.assertRaisesRegex(ValueError, '覆盖'):
            adjudication_queue(book, [110], 1, {})
        reads = {'p110-1':dict(first='神奇秘譜下', reading='神奇秘譜下',
                               reason='题签独列', grade='中')}
        queue = adjudication_queue(book, [110], 1, reads)
        self.assertIn('题署', queue['p110-1']['checks'])
        with self.assertRaisesRegex(ValueError, '缺审'):
            review(book, queue, {})

    def test_recut_is_local_and_requires_a_new_ruling(self):
        rows = [frame('a', '挑四', '高') | {'box':[0, 0, 8, 8]},
                frame('b', '挑六', '高') | {'box':[0, 8, 8, 16]}]
        book = {'pages': {'20': {'regions':rows, 'imageSize':[16,16]}}}
        reads = {r['id']:dict(first=r['candidate'], reading=r['candidate'], blind=r['candidate'],
                              grade='中', reason='右弯') for r in rows}
        reads['b']['recutBox'] = [2, 8, 12, 16]
        queue = adjudication_queue(book, [20], 1, reads)
        self.assertEqual(list(queue), ['b'])
        self.assertIn('重切', queue['b']['checks'])
        self.assertEqual(rows[1]['box'], [0, 8, 8, 16])
        with self.assertRaisesRegex(ValueError, '缺审'):
            review(book, queue, {})
        review(book, queue, {'b':dict(seen=True, reading='挑六', grade='中', reason='补出右托底')})
        self.assertEqual([r['box'] for r in rows], [[0, 0, 8, 8], [2, 8, 12, 16]])
        for box in ([0, 8, 17, 16], [0, 8, 0, 9], [0, 0, 8, 8], [1.5, 8, 10, 16]):
            reads['b']['recutBox'] = box
            with self.assertRaisesRegex(ValueError, '重切'):
                adjudication_queue(book, [20], 1, reads)
        rows[1]['confirmedReading'] = True
        reads['b']['recutBox'] = [1, 8, 12, 16]
        with self.assertRaisesRegex(ValueError, '重切'):
            adjudication_queue(book, [20], 1, reads)

    def test_grouped_recut_needs_contiguous_rows_and_two_anchors(self):
        rows = [frame(k, '挑四', '高') | dict(column=1, box=[0, y, 8, y+10])
                for k, y in zip('abc', (0, 10, 20))]
        book = {'pages': {'20': dict(regions=rows, imageSize=[16, 30])}}
        reads = {k: dict(first='挑四', reading='挑四', blind='挑四', grade='中',
                         reason='仰底', recutGroup='a', recutBox=[0, y, 8, z])
                 for k, y, z in [('a', 0, 6), ('b', 6, 14), ('c', 14, 30)]}
        queue = adjudication_queue(book, [20], 1, reads)
        self.assertEqual(list(queue), list('abc'))
        for change in [dict(recutBox=[0, 5, 8, 14]), dict(recutGroup='b'),
                       dict(recutBox=[9, 6, 16, 14])]:
            with self.assertRaisesRegex(ValueError, '重切'):
                adjudication_queue(book, [20], 1, reads | {'b': reads['b'] | change})
        with self.assertRaisesRegex(ValueError, '首尾'):
            adjudication_queue(book, [20], 1, reads | {'a': reads['a'] | dict(recutBox=[0, 0, 8, 5])})
        rows.insert(1, frame('gap', '四', '高') | dict(column=1, kind='正文'))
        with self.assertRaisesRegex(ValueError, '跳字'):
            adjudication_queue(book, [20], 1, reads)
        rows.pop(1)
        circle = dict(id='mark', kind='圈记', column=1, box=[4, 16, 7, 19], candidate='○', confidence='中')
        rows.insert(1, circle)
        corrected = reads | {'b': reads['b'] | dict(recutBox=[0, 9, 8, 14], precedingCircleBox=[4, 6, 7, 9])}
        task = adjudication_queue(book, [20], 1, corrected)['mark']
        review(book, {'mark': task}, {'mark': dict(seen=True, reading='○', grade='中', reason='两格之间右侧空心圈')})
        self.assertEqual(circle['box'], [4, 6, 7, 9])
        corrected['b']['precedingCircleBox'] = [4, 6, 7, 10]
        with self.assertRaisesRegex(ValueError, '圈记'):
            adjudication_queue(book, [20], 1, corrected)
        rows.pop(1)
        rows[1]['column'] = 2
        with self.assertRaisesRegex(ValueError, '重切'):
            adjudication_queue(book, [20], 1, reads)
        rows[1]['column'] = 1
        rows[0]['reviewed'] = True
        with self.assertRaisesRegex(ValueError, '重切'):
            adjudication_queue(book, [20], 1, reads)

    def test_skipped_draft_restores_both_versions_without_importing_readings(self):
        rows = [frame('a', '挑四'), frame('b', '挑六') | {'previousV35': '挑五'}]
        book = {'sha256': 'same', 'pages': {'20': {'regions': rows}}}
        draft = {'sha256': 'same', 'pages': {'20': {'regions': [frame('a', '挑七'), frame('b', '挑五')]}}}
        map_skipped_draft(book, draft, 36)
        self.assertEqual([r['candidate'] for r in rows], ['挑四', '挑六'])
        self.assertEqual([r['previousV36'] for r in rows], ['挑七', '挑五'])
        self.assertEqual([r['previousV35'] for r in rows], ['挑四', '挑五'])
        draft['pages']['20']['regions'].reverse()
        with self.assertRaisesRegex(ValueError, '框不一致'):
            map_skipped_draft(book, draft, 36)

    def test_publish_rejects_missing_ruling_and_changed_lock_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline, target = root/'sqmp-v35.json', root/'sqmp-v36.json'
            row = frame('p020-1', '散挑四', '高') | {'box':[0, 0, 16, 16]}
            book = {'pages': {'20': {'regions':[row], 'imageSize':[16,16]}}}
            baseline.write_text(json.dumps(book))
            glyph = Image.new('RGB', (16,16), 'white')
            glyph.paste('black', (2, 2, 5, 14))
            glyph.paste('black', (5, 10, 14, 14))
            glyph.save(root/'p020.jpg')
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
                                                                reason='托内点横分脚，不见四框', alternatives=['散挑四'])}))
                main()
            published = json.loads(target.read_bytes())['pages']['20']
            self.assertTrue(published['reviewed'])
            new = published['regions'][0]
            self.assertEqual((new['previousV35'], new['candidate']), ('散挑四', '散挑六'))
            self.assertEqual(new['alternatives'], ['散挑四'])
            self.assertIn('confidenceScore', new)
            self.assertTrue((root/'run'/'scores.tsv').is_file())
            self.assertEqual(json.loads(baseline.read_bytes()), book)

    def test_publish_scores_only_targets_with_reviewed_pages_as_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = {'pages': {}}
            for n in (19, 20, 21):
                row = frame(f'p{n:03}-1', '散挑四') | dict(box=[0, 0, 16, 16], basis='艹下四')
                book['pages'][str(n)] = dict(regions=[row], imageSize=[16,16], reviewed=n != 21)
            other = frame('p020-2', '散挑五') | dict(box=[0,0,16,16], basis='艹下五')
            book['pages']['20']['regions'].append(other)
            (root/'sqmp-v57.json').write_text(json.dumps(book))
            (root/'reads.json').write_text(json.dumps({'p020-1':dict(
                first='散挑四', reading='散挑四', blind='散挑四', reason='托四', grade='中')}))
            (root/'decisions.json').write_text(json.dumps({'p020-1':dict(
                reading='散挑四', reason='双竖下四外有仰底', grade='中', seen=True)}))
            glyph = Image.new('RGB', (16,16), 'white')
            glyph.paste('black', (2, 2, 5, 14))
            glyph.paste('black', (5, 10, 14, 14))
            glyph.save(root/'p020.jpg')
            cmd = ['book_review.py', str(root/'sqmp-v57.json'), str(root/'run'), '--pages', '20',
                   '--frames', 'p020-1', '--root', tmp, '--readings', str(root/'reads.json')]
            with patch.object(sys, 'argv', cmd):
                main()
            target = root/'sqmp-v58.json'
            with patch.object(sys, 'argv', cmd + ['--publish', '--decisions', str(root/'decisions.json')]):
                with self.assertRaises(FileNotFoundError):
                    main()
                self.assertFalse(target.exists())
                glyph.save(root/'p019.jpg')
                main()
            pages = json.loads(target.read_bytes())['pages']
            self.assertIn('p019-1', (root/'run'/'scores.tsv').read_text(encoding='utf8'))
            self.assertIn('confidenceScore', pages['20']['regions'][0])
            self.assertEqual(pages['20']['regions'][1], other)
            for n in ('19', '21'):
                self.assertEqual(pages[n], book['pages'][n])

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
        self.assertEqual(hints['frames'], {'p020-1': ['今吟'], 'p020-10': ['今吟']})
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
                           li='p010-1', bo='p010-2', aboveNine='无'),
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

    def test_eight_above_nine_requires_independent_strokes(self):
        rows = [frame(str(i), t, '高') for i, t in enumerate(
            ('大九挑七', '中八九挑七', '大七八挑七'))]
        book = {'pages': {'120': {'regions': rows}}}
        q = queue_for(book, [120], 42)
        self.assertEqual([k for k,v in q.items() if '九上' in v['checks']], ['0', '1'])
        d = dict(seen=True, reading='大九挑七', grade='中', reason='大与九分列', head='分列')
        for extra in ({}, {'aboveNine':'两斜'}, {'aboveNine':'未辨'},
                      {'aboveNine':'无', 'reading':'大八九挑七'}):
            with self.assertRaisesRegex(ValueError, '九上'):
                review(book, {'0':q['0']}, {'0':d | extra})
        review(book, {'0':q['0']}, {'0':d | dict(reading='大八九挑七', aboveNine='两斜')})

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

    def test_ji_li_requires_distinguishing_stacked_hook_and_following_strings(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('名十勾三历五', '四', '三', '勾二擘七', '急历七', '名十勾三', '历五'))]
        queue = queue_for({'pages': {'128': {'regions': rows}}}, [128], 42)
        self.assertEqual([k for k,v in queue.items() if '急历' in v['checks']], ['0','3','4'])

    def test_count_hui_strokes_separately_from_outer_hook(self):
        rows = [frame(str(i), t, '高') for i, t in enumerate(
            ('名十三勾剔一', '名十二注勾三', '名十三勾剔三', '名十二对起'))]
        book = {'pages': {'132': {'regions': rows}}}
        queue = queue_for(book, [132], 42)
        self.assertEqual([k for k,v in queue.items() if '十二十三' in v['checks']], ['0','1','2'])
        d = dict(seen=True, reading='名十二勾剔一', grade='中', hook='非单拨', reason='日上另有外钩')
        with self.assertRaisesRegex(ValueError, '十二十三'):
            review(book, {'0': queue['0']}, {'0': d | {'contrast':'2'}})
        d['reason'] = '十下二横，日上外勹顶横另计'
        with self.assertRaisesRegex(ValueError, '十二十三'):
            review(book, {'0': queue['0']}, {'0': d})
        review(book, {'0': queue['0']}, {'0': d | {'contrast':'2'}})

    def test_dense_hui_needs_contrast_even_when_chuo_was_missed(self):
        rows = [frame(str(i), t, '高') for i, t in enumerate(
            ('名十三挑四', '中十二上勾四', '食十三上打一', '名十二绰挑四', '名十三对起'))]
        book = {'pages': {'128': {'regions': rows}}}
        queue = queue_for(book, [128], 42)
        self.assertEqual([k for k,v in queue.items() if '密横绰' in v['checks']], ['0','1','2'])
        d = dict(seen=True, reading='名十二绰挑四', grade='中', reason='居中短竖右横为卓头')
        with self.assertRaisesRegex(ValueError, '密横绰'):
            review(book, {'0': queue['0']}, {'0': d})
        review(book, {'0': queue['0']}, {'0': d | {'contrast':'3'}})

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

    def test_cuo_branch_missing_action_requires_review(self):
        rows = [frame(str(i), text, '高') for i, text in enumerate(
            ('撮名六散三', '撮名七散勾五', '撮名十三擘六散勾二', '撮名十挑七散勾五', '撮散挑四名十勾二'))]
        queue = queue_for({'pages': {'104': {'regions': rows}}}, [104], 42)
        self.assertEqual([k for k, v in queue.items() if '撮支漏动作' in v['checks']], ['0', '1'])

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
