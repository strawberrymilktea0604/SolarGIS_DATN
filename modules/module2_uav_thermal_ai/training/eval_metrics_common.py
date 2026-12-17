"""Shared OBB / HBB evaluation metric helpers for Module 2 training & verification scripts."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np

_SPATIAL_PKG = Path(__file__).resolve().parents[3] / "packages" / "spatial_grid_index"
if _SPATIAL_PKG.exists() and str(_SPATIAL_PKG) not in sys.path:
    sys.path.insert(0, str(_SPATIAL_PKG))

from spatial_grid_index.geometry_utils import polygon_skew_iou


def max_corner_angle_error_deg(poly4x2: np.ndarray) -> float:
    """Đo độ lệch góc lớn nhất so với góc vuông 90° của 4 đỉnh đa giác OBB dự đoán."""
    c = poly4x2.mean(axis=0)
    ang = np.arctan2(poly4x2[:, 1] - c[1], poly4x2[:, 0] - c[0])
    p = poly4x2[np.argsort(ang)]
    max_err = 0.0
    for i in range(4):
        v1 = p[(i + 1) % 4] - p[i]
        v2 = p[(i - 1) % 4] - p[i]
        n1, n2 = float(np.linalg.norm(v1)), float(np.linalg.norm(v2))
        if n1 < 1e-6 or n2 < 1e-6:
            return 90.0
        cos_a = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
        deg = math.degrees(math.acos(cos_a))
        max_err = max(max_err, abs(deg - 90.0))
    return max_err


def append_gt_obb_for_stem(
    lbl_p: Path,
    stem: str,
    w: int,
    h: int,
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]],
) -> None:
    if not lbl_p.exists():
        return
    for ln in lbl_p.read_text(encoding="utf-8").splitlines():
        parts = ln.strip().split()
        if len(parts) != 9:
            continue
        cid = int(parts[0])
        pts = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
        pts[:, 0] *= float(w)
        pts[:, 1] *= float(h)
        gts_by_cls[cid][stem].append(pts)


def find_best_skew_gt_match(
    p_poly: np.ndarray,
    g_polys: List[np.ndarray],
    used_flags: List[bool],
) -> Tuple[float, int]:
    px0, py0 = float(p_poly[:, 0].min()), float(p_poly[:, 1].min())
    px1, py1 = float(p_poly[:, 0].max()), float(p_poly[:, 1].max())
    best_iou = 0.0
    best_gi = -1
    for gi, g_poly in enumerate(g_polys):
        if used_flags[gi]:
            continue
        gx0, gy0 = float(g_poly[:, 0].min()), float(g_poly[:, 1].min())
        gx1, gy1 = float(g_poly[:, 0].max()), float(g_poly[:, 1].max())
        if px1 < gx0 or px0 > gx1 or py1 < gy0 or py0 > gy1:
            continue
        iou = polygon_skew_iou(p_poly, g_poly)
        if iou > best_iou:
            best_iou = iou
            best_gi = gi
    return best_iou, best_gi


def compute_skew_curves_for_class(
    preds: List[Tuple[str, float, np.ndarray]],
    gt_map: Dict[str, List[np.ndarray]],
    iou_thresh: float,
    conf_grid: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    rec_row = np.zeros(len(conf_grid), dtype=np.float64)
    f1_row = np.zeros(len(conf_grid), dtype=np.float64)
    if not preds:
        return rec_row, f1_row

    n_gt = sum(len(v) for v in gt_map.values())
    used = {stem: [False] * len(polys) for stem, polys in gt_map.items()}
    tp = np.zeros(len(preds), dtype=np.float64)
    fp = np.zeros(len(preds), dtype=np.float64)
    scores = np.array([p[1] for p in preds], dtype=np.float64)

    for i, (stem, _sc, p_poly) in enumerate(preds):
        g_polys = gt_map.get(stem, [])
        if not g_polys:
            fp[i] = 1.0
            continue
        best_iou, best_gi = find_best_skew_gt_match(p_poly, g_polys, used[stem])
        if best_iou >= iou_thresh and best_gi >= 0:
            tp[i] = 1.0
            used[stem][best_gi] = True
        else:
            fp[i] = 1.0

    tp_cum = np.cumsum(tp)
    fp_cum = np.cumsum(fp)
    rec_c = tp_cum / float(n_gt)
    prec_c = tp_cum / np.maximum(tp_cum + fp_cum, 1e-9)
    f1_c = 2.0 * prec_c * rec_c / np.maximum(prec_c + rec_c, 1e-9)

    ks = np.searchsorted(-scores, -conf_grid, side="right")
    valid_mask = ks > 0
    rec_row[valid_mask] = rec_c[ks[valid_mask] - 1]
    f1_row[valid_mask] = f1_c[ks[valid_mask] - 1]
    return rec_row, f1_row


def compute_single_class_voc_ap50_and_pr(
    preds: List[Tuple[str, float, np.ndarray]],
    gt_map: Dict[str, np.ndarray],
    n_gt: int,
) -> Tuple[float, float, float]:
    used = {stem: np.zeros(len(arr), dtype=bool) for stem, arr in gt_map.items()}
    tp = np.zeros(len(preds), dtype=np.float32)
    fp = np.zeros(len(preds), dtype=np.float32)

    for i, (stem, _score, box) in enumerate(preds):
        g_arr = gt_map.get(stem)
        if g_arr is None or len(g_arr) == 0:
            fp[i] = 1.0
            continue
        ix1 = np.maximum(box[0], g_arr[:, 0])
        iy1 = np.maximum(box[1], g_arr[:, 1])
        ix2 = np.minimum(box[2], g_arr[:, 2])
        iy2 = np.minimum(box[3], g_arr[:, 3])
        inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
        area_p = max(0.0, (box[2] - box[0]) * (box[3] - box[1]))
        area_g = np.maximum(0.0, (g_arr[:, 2] - g_arr[:, 0]) * (g_arr[:, 3] - g_arr[:, 1]))
        ious = inter / np.maximum(area_p + area_g - inter, 1e-6)

        best_j = int(np.argmax(ious))
        if ious[best_j] >= 0.50 and not used[stem][best_j]:
            tp[i] = 1.0
            used[stem][best_j] = True
        else:
            fp[i] = 1.0

    tp_cum = np.cumsum(tp)
    fp_cum = np.cumsum(fp)
    rec_curve = tp_cum / float(n_gt)
    prec_curve = tp_cum / np.maximum(tp_cum + fp_cum, 1e-6)

    ap = sum(
        float(prec_curve[rec_curve >= r_thr].max()) if (rec_curve >= r_thr).any() else 0.0
        for r_thr in np.linspace(0.0, 1.0, 101)
    ) / 101.0

    f1_curve = 2.0 * prec_curve * rec_curve / np.maximum(prec_curve + rec_curve, 1e-6)
    best_k = int(np.argmax(f1_curve))
    return round(ap * 100.0, 2), float(prec_curve[best_k]) * 100.0, float(rec_curve[best_k]) * 100.0
