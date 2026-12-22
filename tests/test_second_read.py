import json
import tempfile
import unittest
from pathlib import Path

from src.guqin.second_read import compare, freeze, sha, v2_fingerprint


class SecondReadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.baseline = self.folder / 'v1.json'
        self.evidence = self.folder / 'evidence.json'
        self.rows = [dict(id=k, kind='谱字', candidate='甲', box=[i, 0, i+1, 1])
                     for i, k in enumerate('abcdefg')]
        page = dict(source='本页', regions=self.rows)
        self.baseline.write_text(json.dumps(dict(version='guqin.pages/1', pages=[page])))
        refs = [dict(id='ref', source='别页')]
        self.evidence.write_text(json.dumps(dict(index='index', baseline=sha(self.baseline),
            results={r['id']: dict(whole=refs, head=refs) for r in self.rows})))
        self.blind = {r['id']: '乙' for r in self.rows}
        self.review = {k: dict(decision='flag', text='乙', reason='存疑') for k in self.blind}
        self.review['a']['decision'] = 'change'
        (self.folder / 'layout.txt').write_text('ok')
        self.ruling = {'a': dict(text='乙', reason='复核')}

    def run_freeze(self):
        (self.folder / 'blind.json').write_text(json.dumps(self.blind))
        (self.folder / 'review.json').write_text(json.dumps(self.review))
        return freeze(self.baseline, self.evidence, [self.folder], self.ruling)

    def test_no_implicit_changes_or_missing_reviews(self):
        result = self.run_freeze()
        self.assertEqual([r['v2'] for r in result['rows']], ['乙'] + ['甲']*6)
        self.ruling.clear()
        with self.assertRaisesRegex(ValueError, '须裁决'):
            self.run_freeze()
        del self.blind['a']
        with self.assertRaisesRegex(ValueError, '编号'):
            self.run_freeze()

    def test_compare_excludes_known_split_redrawn_and_unconfirmed(self):
        self.ruling['b'] = dict(text='乙', reason='已讨论', known=True)
        self.ruling['c'] = dict(text='乙', reason='复核')
        frozen = self.run_freeze()
        rows = [dict(r, origins=[r['id']], status='已校', reading='甲') for r in self.rows]
        rows[0]['reading'] = '乙'
        rows[3]['status'] = '存疑'
        rows[4]['box'] = [2, 2, 3, 3]
        rows.append(dict(rows[5], id='split'))
        rows[6]['status'] = '未校'
        returned = dict(version='guqin.pages.review/1', fingerprint=frozen['fingerprint'],
                        drafts=[dict(rows=rows)])
        self.assertEqual(compare(frozen, returned)['counts'],
                         dict(v1Only=1, v2Only=1, known=1, 存疑=1, 未校=1, layoutChanged=3, deleted=0))
        returned['fingerprint'] = 'other'
        with self.assertRaisesRegex(ValueError, '指纹'):
            compare(frozen, returned)

    def test_v2_confirmation_reversion_and_alternative(self):
        self.ruling.update(b=dict(text='乙', reason='已知', known=True),
                           c=dict(text='乙', reason='复核'))
        frozen = self.run_freeze()
        rows = [dict(r, origins=[r['id']], status='已校', reading=text)
                for r, text in zip(self.rows, '乙甲丙甲甲甲甲', strict=True)]
        returned = dict(version='guqin.pages.review/1', prefill='V2',
                        fingerprint=v2_fingerprint(frozen), drafts=[dict(rows=rows)])
        result = compare(frozen, returned)
        self.assertEqual(result['changedCandidates'], dict(v2Only=1, v1Only=1, neither=1))
        self.assertEqual(result['counts']['known'], 1)
        returned['prefill'] = 'V1'
        with self.assertRaisesRegex(ValueError, '指纹'):
            compare(frozen, returned)
