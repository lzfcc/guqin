"""Lightweight NumPy local visual classifiers for high-confusion jianzipu slots."""
import json
import re
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

from . import editions, grammar, guide, roles, visual_index as vi
from .dataset import ARCHIVE, glyph

TASKS = {
    'hui_10_13': {
        'title': '上部徽位(十/十一/十二/十三)',
        'classes': ['十', '十一', '十二', '十三'],
        'slots': [2],
        'use_hui_hp': True,
    },
    'action_core': {
        'title': '核心动作(勾/剔/挑/托)',
        'classes': ['勾', '剔', '挑', '托'],
        'slots': [0, 3, 4],
        'use_hui_hp': False,
    },
}


def otsu_mask(gray_arr):
    """Adaptive Otsu binarization (1=ink, 0=paper) to normalize aged paper tints."""
    if gray_arr.min() == 0 and gray_arr.max() == 255 and len(np.unique(gray_arr)) <= 2:
        return (gray_arr < 128).astype(np.float32)
    hist, _ = np.histogram(gray_arr, bins=256, range=(0, 256))
    total = gray_arr.size
    sum_all = np.dot(np.arange(256), hist)
    w_b, sum_b, best_var, best_ts = 0.0, 0.0, -1.0, [140]
    for t in range(40, 220):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var + 1e-6:
            best_var, best_ts = var, [t]
        elif abs(var - best_var) <= 1e-6:
            best_ts.append(t)
    thresh = (best_ts[0] + best_ts[-1]) / 2.0
    return (gray_arr <= min(thresh, 165.0)).astype(np.float32)


def binarize(image):
    arr = np.asarray(image.convert('L'), dtype=np.uint8)
    return Image.fromarray(np.where(otsu_mask(arr) > 0.5, 0, 255).astype(np.uint8), mode='L')


def hprofile(bin_im, box, inner_x=(0.08, 0.92), inner_y=(0.05, 0.95), bins=24):
    """Horizontal ink projection + vertical crossing statistics inside a slot box."""
    crop = bin_im.convert('L').crop(box)
    w, h = crop.size
    ix0, ix1 = int(w * inner_x[0]), max(int(w * inner_x[0]) + 1, int(w * inner_x[1]))
    iy0, iy1 = int(h * inner_y[0]), max(int(h * inner_y[0]) + 1, int(h * inner_y[1]))
    sub = crop.crop((ix0, iy0, ix1, iy1))
    ink = (np.asarray(sub, dtype=np.uint8) < 128).astype(np.float32)
    ink_img = Image.fromarray((ink * 255).astype(np.uint8)).resize((24, bins), Image.Resampling.BOX)
    m = np.asarray(ink_img, dtype=np.float32) / 255.0
    hp = m.mean(axis=1)
    hp_centered = hp - hp.mean()
    hp_diff = np.diff(hp, prepend=hp[0])
    v_cross = np.abs(np.diff((m > 0.35).astype(np.float32), axis=0)).sum(axis=0) / 2.0
    v_hist = np.array([
        (v_cross >= 0.5).mean(), (v_cross >= 1.5).mean(),
        (v_cross >= 2.5).mean(), (v_cross >= 3.5).mean(),
        v_cross.mean() / 4.0, np.median(v_cross) / 4.0,
    ], dtype=np.float32)
    vec = np.concatenate([hp, hp_centered, hp_diff, v_hist]).astype(np.float32)
    return vec / max(np.linalg.norm(vec), 1e-8)


def extract_features(image):
    bin_im = binarize(image)
    vec, boxes = roles.describe(bin_im)
    hp_hui = hprofile(bin_im, boxes['hui'])
    return vec, hp_hui


def parse_task_label(task_id, text):
    clean = text.replace('踢', '剔').replace('綽', '绰').replace('歷', '历').rstrip('？?')
    if task_id == 'hui_10_13':
        if '十八' in clean or '十九' in clean or '十七' in clean or '十六' in clean:
            return None
        m = re.search('十[一二三]?', clean)
        return m[0] if m else None
    if task_id == 'action_core':
        if any(k in clean for k in ('勾剔', '抹挑', '撮', '掐起', '拂', '滚', '滾', '打圆')):
            return None
        m = re.search('[勾剔挑托]', clean)
        return m[0] if m else None
    raise ValueError(f'未知任务：{task_id}')


def build_vector(task_id, vec6, hp_hui):
    cfg = TASKS[task_id]
    parts = [vec6[s] for s in cfg['slots']]
    if cfg['use_hui_hp']:
        parts.append(hp_hui * 2.0)
    return np.hstack(parts).astype(np.float32)


def train_rbf(X_tr, y_tr, n_classes, *, gamma=1.5, lam=0.5, max_anchors=1500, seed=20261230, extra_w=None):
    rng = np.random.default_rng(seed)
    X_n = X_tr / np.maximum(np.linalg.norm(X_tr, axis=1, keepdims=True), 1e-8)
    sel = rng.choice(len(X_n), max_anchors, replace=False) if len(X_n) > max_anchors else np.arange(len(X_n))
    anchors = X_n[sel]
    sq_dist = np.maximum(0.0, 2.0 - 2.0 * (X_n @ anchors.T))
    K = np.exp(-gamma * sq_dist)
    counts = np.bincount(y_tr, minlength=n_classes).astype(np.float32)
    sample_w = (len(y_tr) / (n_classes * np.maximum(counts, 1.0)))[y_tr]
    if extra_w is not None:
        sample_w = sample_w * extra_w
    sw = np.sqrt(sample_w)[:, None]
    Y = np.zeros((len(X_tr), n_classes), dtype=np.float32)
    Y[np.arange(len(X_tr)), y_tr] = 1.0
    Kw, Yw = K * sw, Y * sw
    alpha = np.linalg.solve(Kw.T @ Kw + lam * np.eye(len(anchors), dtype=np.float32), Kw.T @ Yw)
    return dict(anchors=anchors, alpha=alpha, gamma=gamma)


def predict_rbf(model, X):
    X_n = X / np.maximum(np.linalg.norm(X, axis=1, keepdims=True), 1e-8)
    sq_dist = np.maximum(0.0, 2.0 - 2.0 * (X_n @ model['anchors'].T))
    scores = np.exp(-model['gamma'] * sq_dist) @ model['alpha']
    order = np.argsort(-scores, axis=1)
    top1 = order[:, 0]
    margins = scores[np.arange(len(X)), top1] - scores[np.arange(len(X)), order[:, 1]]
    return top1, margins


def load_twg_base(archive=ARCHIVE):
    library = vi.ROOT / 'output' / 'library'
    _, role_index = guide.prepare(library, archive)
    records, matrix = roles.load(role_index, archive)[:2]
    hp_hui = np.zeros((len(records), 78), dtype=np.float32)
    with ZipFile(archive) as z:
        meta = {f"twg-{r['index']}": r for r in vi.metadata(z)}
        for i, r in enumerate(records):
            im = glyph(z, meta[r['id']])
            hp_hui[i] = hprofile(im, r['boxes']['hui'])
    base = {}
    for tid, cfg in TASKS.items():
        c2i = {c: i for i, c in enumerate(cfg['classes'])}
        xs, ys = [], []
        for i, r in enumerate(records):
            p = grammar.parse(r['label'])
            if not p:
                continue
            val = p[1] if tid == 'hui_10_13' else p[3].replace('踢', '剔')
            if val in c2i:
                xs.append(build_vector(tid, matrix[i], hp_hui[i]))
                ys.append(c2i[val])
        base[tid] = (np.stack(xs), np.array(ys, dtype=np.int64))
    return base


def fit_models(base, edition_samples=None, *, edition_weight=15.0):
    models = {}
    for tid, cfg in TASKS.items():
        X_twg, y_twg = base[tid]
        c2i = {c: i for i, c in enumerate(cfg['classes'])}
        extra_x, extra_y = [], []
        if edition_samples:
            for label, vec6, hp_hui in edition_samples:
                val = parse_task_label(tid, label)
                if val in c2i:
                    extra_x.append(build_vector(tid, vec6, hp_hui))
                    extra_y.append(c2i[val])
        if extra_x:
            X = np.vstack([X_twg, np.stack(extra_x)])
            y = np.concatenate([y_twg, np.array(extra_y, dtype=np.int64)])
            ew = np.concatenate([np.ones(len(X_twg), dtype=np.float32),
                                 np.full(len(extra_x), edition_weight, dtype=np.float32)])
        else:
            X, y, ew = X_twg, y_twg, None
        models[tid] = train_rbf(X, y, len(cfg['classes']), extra_w=ew)
    return models


def replace_slot(task_id, candidate, current_slot, predicted_slot):
    """Replace only the conflicting slot in candidate to propose a classifier alternative."""
    if task_id == 'hui_10_13':
        return candidate.replace(current_slot, predicted_slot, 1)
    if task_id == 'action_core':
        idx = candidate.rfind(current_slot)
        if idx >= 0:
            return candidate[:idx] + predicted_slot + candidate[idx + len(current_slot):]
    return candidate


def apply_alerts(book, alerts):
    """Attach high-confidence classifier conflicts as alternatives and lower confidence; never overwrite confirmed readings."""
    by_id = {r['id']: r for page in book['pages'].values() for r in page['regions']}
    applied = 0
    for item in alerts:
        row = by_id.get(item['id'])
        if not row or row.get('confirmedReading'):
            continue
        alt = replace_slot(item['task'], row['candidate'], item['currentSlot'], item['predictedSlot'])
        if not alt or alt == row['candidate']:
            continue
        alts = list(row.get('alternatives', []))
        if alt not in alts:
            alts.append(alt)
        row['alternatives'] = alts
        notes = list(row.get('classifierAlerts', []))
        note = f"{item['currentSlot']}→{item['predictedSlot']}({item['margin']:.2f})"
        if note not in notes:
            notes.append(note)
        row['classifierAlerts'] = notes
        row['confidence'] = '低'
        score = row.get('confidenceScore', 0.25)
        if not isinstance(score, (int, float)) or score >= 1 / 3:
            row['confidenceScore'] = round(min(0.31, max(0.05, 0.30 - item['margin'] * 0.2)), 5)
        applied += 1
    return applied


def audit_book(baseline_path, image_root, *, book_name=None, min_margin=0.20, archive=ARCHIVE, pages=None):
    """Run local visual classifiers on a baseline and report high-confidence conflicts."""
    book = json.loads(Path(baseline_path).read_bytes())
    base = load_twg_base(archive)
    edition_by_page = {}
    if book_name:
        config = editions.profile(book_name)
        data, labels = editions.load_book(book_name, config)
        for key, kind, label, crop in editions.examples(book_name, data, labels):
            if kind != '谱字':
                continue
            pg = int(key[1:4])
            vec6, hp_hui = extract_features(crop)
            edition_by_page.setdefault(pg, []).append((label, vec6, hp_hui))

    default_models = None if edition_by_page else fit_models(base)
    alerts = []
    scanned = {tid: 0 for tid in TASKS}
    for number, page in book['pages'].items():
        n = int(number)
        if pages is not None and n not in pages:
            continue
        if edition_by_page:
            other = [item for pg, items in edition_by_page.items() if pg != n for item in items]
            models = fit_models(base, other)
        else:
            models = default_models
        img_path = Path(image_root) / page.get('source', f'p{n:03}.jpg')
        with Image.open(img_path) as im:
            im_l = im.convert('L')
            if list(im_l.size) != page['imageSize']:
                im_l = im_l.resize(page['imageSize'])
            for row in page['regions']:
                if row['kind'] != '谱字':
                    continue
                cur = row['candidate']
                vec6 = hp_hui = None
                for tid, cfg in TASKS.items():
                    gt = parse_task_label(tid, cur)
                    if gt is None:
                        continue
                    scanned[tid] += 1
                    if vec6 is None:
                        vec6, hp_hui = extract_features(im_l.crop(row['box']))
                    x = build_vector(tid, vec6, hp_hui)[None, :]
                    pred_idx, margin = predict_rbf(models[tid], x)
                    pred = cfg['classes'][int(pred_idx[0])]
                    m = float(margin[0])
                    if pred != gt and m >= min_margin:
                        alerts.append(dict(
                            id=row['id'], page=n, task=tid, taskTitle=cfg['title'],
                            candidate=cur, currentSlot=gt, predictedSlot=pred,
                            margin=round(m, 4), confirmed=bool(row.get('confirmedReading')),
                        ))
    alerts.sort(key=lambda item: -item['margin'])
    return dict(baseline=Path(baseline_path).name, book=book_name, minMargin=min_margin,
                scanned=scanned, alertCount=len(alerts), alerts=alerts)
