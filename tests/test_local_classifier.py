import unittest
import numpy as np
from PIL import Image, ImageDraw

from src.guqin.local_classifier import (
    binarize,
    hprofile,
    otsu_mask,
    parse_task_label,
    predict_rbf,
    train_rbf,
)


class LocalClassifierTests(unittest.TestCase):
    def test_otsu_mask_removes_yellow_paper_tint(self):
        # Simulate aged paper (gray ~185) with dark ink bars (~45)
        arr = np.full((60, 60), 185, dtype=np.uint8)
        arr[15:20, 10:50] = 45
        arr[35:40, 10:50] = 45
        mask = otsu_mask(arr)
        self.assertEqual(mask[0, 0], 0.0)
        self.assertEqual(mask[17, 30], 1.0)
        self.assertLess(mask.mean(), 0.25)

    def test_hprofile_distinguishes_stroke_counts(self):
        def make_bars(count):
            im = Image.new('L', (60, 60), 255)
            d = ImageDraw.Draw(im)
            for i in range(count):
                y = 10 + i * 16
                d.rectangle((8, y, 52, y + 4), fill=0)
            return hprofile(binarize(im), (0, 0, 60, 60))

        v1, v2, v3 = make_bars(1), make_bars(2), make_bars(3)
        self.assertEqual(v1.shape, (78,))
        self.assertLess(float(v1 @ v2), 0.95)
        self.assertLess(float(v2 @ v3), 0.95)

    def test_balanced_rbf_classifies_and_reports_margin(self):
        rng = np.random.default_rng(20261230)
        c0 = rng.normal([1.0, 0.0, 0.0, 0.0], 0.05, size=(30, 4)).astype(np.float32)
        c1 = rng.normal([0.0, 1.0, 0.0, 0.0], 0.05, size=(10, 4)).astype(np.float32)
        X = np.vstack([c0, c1])
        y = np.array([0] * 30 + [1] * 10)
        model = train_rbf(X, y, 2, gamma=1.5, lam=0.2)
        preds, margins = predict_rbf(model, X)
        self.assertEqual(int((preds == y).sum()), 40)
        self.assertTrue((margins > 0.2).all())

    def test_parse_task_label_respects_exclusions(self):
        self.assertEqual(parse_task_label('hui_10_13', '名十三急历三'), '十三')
        self.assertEqual(parse_task_label('hui_10_13', '名十绰勾四'), '十')
        # 十八 is 10th hui 8 fen, must not be conflated with single 十
        self.assertIsNone(parse_task_label('hui_10_13', '名十八注勾三'))
        self.assertEqual(parse_task_label('action_core', '大九注剔四'), '剔')
        self.assertEqual(parse_task_label('action_core', '大五七勾二'), '勾')
        # Compound 勾剔 and 抹挑 must not be forced into single-action classes
        self.assertIsNone(parse_task_label('action_core', '中八勾剔一'))
        self.assertIsNone(parse_task_label('action_core', '大六二抹挑五'))


    def test_apply_alerts_adds_alternative_without_overwriting_confirmed(self):
        from src.guqin.local_classifier import apply_alerts, replace_slot
        self.assertEqual(replace_slot('hui_10_13', '名十二急历三', '十二', '十三'), '名十三急历三')
        self.assertEqual(replace_slot('action_core', '跪六五注勾四', '勾', '剔'), '跪六五注剔四')
        book = {'pages': {'137': {'regions': [
            {'id': 'p137-112', 'kind': '谱字', 'candidate': '名十二急历三', 'confidence': '中', 'confidenceScore': 0.5},
            {'id': 'p137-1', 'kind': '谱字', 'candidate': '名十勾四', 'confidence': '高', 'confidenceScore': 1.0, 'confirmedReading': True},
        ]}}}
        alerts = [
            {'id': 'p137-112', 'task': 'hui_10_13', 'currentSlot': '十二', 'predictedSlot': '十三', 'margin': 0.39},
            {'id': 'p137-1', 'task': 'hui_10_13', 'currentSlot': '十', 'predictedSlot': '十一', 'margin': 0.45},
        ]
        count = apply_alerts(book, alerts)
        self.assertEqual(count, 1)
        r0 = book['pages']['137']['regions'][0]
        self.assertEqual(r0['candidate'], '名十二急历三')
        self.assertIn('名十三急历三', r0['alternatives'])
        self.assertEqual(r0['confidence'], '低')
        self.assertLess(r0['confidenceScore'], 1/3)
        # Confirmed reading must never be touched
        r1 = book['pages']['137']['regions'][1]
        self.assertNotIn('alternatives', r1)
        self.assertEqual(r1['confidence'], '高')


if __name__ == '__main__':
    unittest.main()
