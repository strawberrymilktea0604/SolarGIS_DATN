#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
14_week6_failure_cases_analysis.py — Việc nhỏ 2 (Tuần 6 - Đầu việc 6.2B, TV1):
Phân tích Định lượng & Định tính các Ca lỗi Điển hình (Worst-case Failure Cases) của Module 1
trên tập Test độc lập (137 mảnh 1024×1024, 24.270 hộp GT, 1.696 tấm vùng méo đường ghép) và
định lượng hiệu quả cứu hộ của tầng hình học (Sliding Window 20% + PCA + Topological Snapping).

Đầu ra:
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_ai1_failure_taxonomy_breakdown.csv
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_worst_case_tiles_top12.csv
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_failure_analysis_summary.json
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/figures/fig3_ai1_failure_taxonomy_and_recovery.png
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/figures/fig4_ai1_worst_case_failure_gallery.png
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.module1_ortho_pipeline.inference.onnx_obb_infer import OnnxObbDetector  # noqa: E402

DEFAULT_DATASET_DIR = ROOT / "data" / "artifacts" / "dataset_ai1_full"
DEFAULT_ONNX_PATH = ROOT / "data" / "artifacts" / "weights" / "module1" / "ai1_ortho_obb_fp32.onnx"
REPORT_DIR = ROOT / "docs" / "report" / "module-1" / "task6_1_6_2_end_to_end_and_cross_audit"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"

BORDER_MARGIN_PX = 28.0
IOU_MATCH_THRES = 0.50
IOU_LOW_DRIFT_THRES = 0.20


@dataclass
class TileFailureAudit:
    stem: str
    plant_code: str
    image_path: Path
    n_gt: int
    n_distorted_gt: int
    n_pred: int
    tp_total: int
    tp_distorted: int
    fn_seamline_severe: int
    fn_seamline_low_iou: int
    fn_boundary_truncation: int
    fn_interior_contrast: int
    fp_boundary_partial: int
    fp_localization_jitter: int
    fp_background_mimicry: int
    gt_polys: List[np.ndarray]
    gt_flags: List[int]
    gt_matched: List[bool]
    pred_polys: List[np.ndarray]
    pred_matched: List[bool]

    @property
    def fn_total(self) -> int:
        return (
            self.fn_seamline_severe
            + self.fn_seamline_low_iou
            + self.fn_boundary_truncation
            + self.fn_interior_contrast
        )

    @property
    def fp_total(self) -> int:
        return self.fp_boundary_partial + self.fp_localization_jitter + self.fp_background_mimicry

    def to_row(self) -> Dict[str, Any]:
        return {
            "tile_stem": self.stem,
            "plant_code": self.plant_code,
            "gt_boxes": int(self.n_gt),
            "distorted_gt": int(self.n_distorted_gt),
            "pred_boxes": int(self.n_pred),
            "tp_total": int(self.tp_total),
            "tp_distorted": int(self.tp_distorted),
            "fn_total": int(self.fn_total),
            "fn_seamline_total": int(self.fn_seamline_severe + self.fn_seamline_low_iou),
            "fn_seamline_severe": int(self.fn_seamline_severe),
            "fn_seamline_low_iou": int(self.fn_seamline_low_iou),
            "fn_boundary_truncation": int(self.fn_boundary_truncation),
            "fn_interior_contrast": int(self.fn_interior_contrast),
            "fp_total": int(self.fp_total),
            "fp_boundary_partial": int(self.fp_boundary_partial),
            "fp_localization_jitter": int(self.fp_localization_jitter),
            "fp_background_mimicry": int(self.fp_background_mimicry),
            "fp_interior_total": int(self.fp_localization_jitter + self.fp_background_mimicry),
        }


from spatial_grid_index.geometry_utils import poly_to_aabb, polygon_skew_iou


def is_near_tile_border(
    poly: np.ndarray,
    tile_w: int = 1024,
    tile_h: int = 1024,
    margin_px: float = BORDER_MARGIN_PX,
) -> bool:
    """Kiểm tra hộp OBB có nằm sát mép mảnh cắt 1024×1024 hay không."""
    min_x, min_y, max_x, max_y = poly_to_aabb(poly)
    return (
        min_x <= margin_px
        or min_y <= margin_px
        or max_x >= (tile_w - margin_px)
        or max_y >= (tile_h - margin_px)
    )


def classify_fn_case(is_distorted: bool, best_any_pred_iou: float, near_border: bool) -> str:
    """Phân loại nguyên nhân vật lý cho 1 hộp Ground-Truth bị bỏ sót (FN)."""
    if is_distorted:
        if best_any_pred_iou >= IOU_LOW_DRIFT_THRES:
            return "FN_SEAMLINE_LOW_IOU_DRIFT"
        return "FN_SEAMLINE_SEVERE_DISTORTION"
    if near_border:
        return "FN_BOUNDARY_TRUNCATION"
    return "FN_INTERIOR_OCCLUSION_OR_CONTRAST"


def classify_fp_case(best_any_gt_iou: float, near_border: bool) -> str:
    """Phân loại nguyên nhân cho 1 hộp dự đoán dư (FP)."""
    if near_border and best_any_gt_iou < IOU_LOW_DRIFT_THRES:
        return "FP_BOUNDARY_PARTIAL_BOX"
    if best_any_gt_iou >= IOU_LOW_DRIFT_THRES:
        return "FP_LOCALIZATION_JITTER_NEAR_GT"
    return "FP_BACKGROUND_STRUCTURAL_MIMICRY"


def infer_plant_from_stem(stem: str) -> str:
    prefix = stem.split("_", 1)[0].upper()
    if prefix in ("TN19", "TNDL", "TT12", "BIM2"):
        return prefix
    return "UNKNOWN"


def load_test_gt_and_meta(dataset_dir: Path, stem: str, w: int, h: int) -> Tuple[List[np.ndarray], List[int]]:
    lbl_path = dataset_dir / "labels" / "test" / f"{stem}.txt"
    meta_path = dataset_dir / "meta" / "test" / f"{stem}.txt"
    if not lbl_path.exists():
        return [], []
    lbl_lines = [ln.strip() for ln in lbl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    meta_lines = (
        [ln.strip() for ln in meta_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if meta_path.exists()
        else ["0"] * len(lbl_lines)
    )
    polys: List[np.ndarray] = []
    flags: List[int] = []
    for idx, ln in enumerate(lbl_lines):
        parts = ln.split()
        if len(parts) != 9:
            continue
        pts = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
        pts[:, 0] *= float(w)
        pts[:, 1] *= float(h)
        polys.append(pts)
        flags.append(1 if (idx < len(meta_lines) and meta_lines[idx] == "1") else 0)
    return polys, flags


def _compute_pairwise_ious(
    pred_polys: List[np.ndarray],
    gt_polys: List[np.ndarray],
) -> np.ndarray:
    n_p, n_g = len(pred_polys), len(gt_polys)
    iou_mat = np.zeros((n_p, n_g), dtype=np.float32)
    if n_p == 0 or n_g == 0:
        return iou_mat
    p_aabbs = [poly_to_aabb(p) for p in pred_polys]
    g_aabbs = [poly_to_aabb(g) for g in gt_polys]
    for pi, pa in enumerate(p_aabbs):
        for gi, ga in enumerate(g_aabbs):
            if pa[2] <= ga[0] or ga[2] <= pa[0] or pa[3] <= ga[1] or ga[3] <= pa[1]:
                continue
            iou_mat[pi, gi] = polygon_skew_iou(pred_polys[pi], gt_polys[gi])
    return iou_mat


def _greedy_match_preds_to_gt(
    iou_mat: np.ndarray, n_pred: int, n_gt: int
) -> Tuple[List[bool], List[bool]]:
    gt_matched = [False] * n_gt
    pred_matched = [False] * n_pred
    for pi in range(n_pred):
        best_iou, best_gi = 0.0, -1
        for gi in range(n_gt):
            if not gt_matched[gi] and float(iou_mat[pi, gi]) > best_iou:
                best_iou = float(iou_mat[pi, gi])
                best_gi = gi
        if best_gi >= 0 and best_iou >= IOU_MATCH_THRES:
            gt_matched[best_gi] = True
            pred_matched[pi] = True
    return gt_matched, pred_matched


def _tally_tile_failures(
    iou_mat: np.ndarray,
    gt_polys: List[np.ndarray],
    gt_flags: List[int],
    gt_matched: List[bool],
    pred_polys: List[np.ndarray],
    pred_matched: List[bool],
    w: int,
    h: int,
) -> Dict[str, int]:
    counts = {
        "FN_SEAMLINE_SEVERE_DISTORTION": 0,
        "FN_SEAMLINE_LOW_IOU_DRIFT": 0,
        "FN_BOUNDARY_TRUNCATION": 0,
        "FN_INTERIOR_OCCLUSION_OR_CONTRAST": 0,
        "FP_BOUNDARY_PARTIAL_BOX": 0,
        "FP_LOCALIZATION_JITTER_NEAR_GT": 0,
        "FP_BACKGROUND_STRUCTURAL_MIMICRY": 0,
    }
    for gi, matched in enumerate(gt_matched):
        if matched:
            continue
        best_p_iou = float(iou_mat[:, gi].max()) if pred_polys else 0.0
        cat = classify_fn_case(gt_flags[gi] == 1, best_p_iou, is_near_tile_border(gt_polys[gi], w, h))
        counts[cat] += 1

    for pi, matched in enumerate(pred_matched):
        if matched:
            continue
        best_g_iou = float(iou_mat[pi, :].max()) if gt_polys else 0.0
        cat = classify_fp_case(best_g_iou, is_near_tile_border(pred_polys[pi], w, h))
        counts[cat] += 1
    return counts


def audit_single_tile(
    img_path: Path,
    dataset_dir: Path,
    detector: OnnxObbDetector,
) -> TileFailureAudit:
    img_bgr = cv2.imread(str(img_path))
    if img_bgr is None:
        raise RuntimeError(f"Không đọc được ảnh test: {img_path}")
    h, w = img_bgr.shape[:2]
    stem = img_path.stem
    plant_code = infer_plant_from_stem(stem)
    gt_polys, gt_flags = load_test_gt_and_meta(dataset_dir, stem, w, h)

    corners, scores = detector.predict(img_bgr)
    order = np.argsort(scores)[::-1]
    pred_polys = [corners[i] for i in order]

    iou_mat = _compute_pairwise_ious(pred_polys, gt_polys)
    gt_matched, pred_matched = _greedy_match_preds_to_gt(iou_mat, len(pred_polys), len(gt_polys))
    counts = _tally_tile_failures(iou_mat, gt_polys, gt_flags, gt_matched, pred_polys, pred_matched, w, h)

    tp_dist = sum(1 for gi, m in enumerate(gt_matched) if m and gt_flags[gi] == 1)
    return TileFailureAudit(
        stem=stem,
        plant_code=plant_code,
        image_path=img_path,
        n_gt=len(gt_polys),
        n_distorted_gt=sum(gt_flags),
        n_pred=len(pred_polys),
        tp_total=sum(gt_matched),
        tp_distorted=tp_dist,
        fn_seamline_severe=counts["FN_SEAMLINE_SEVERE_DISTORTION"],
        fn_seamline_low_iou=counts["FN_SEAMLINE_LOW_IOU_DRIFT"],
        fn_boundary_truncation=counts["FN_BOUNDARY_TRUNCATION"],
        fn_interior_contrast=counts["FN_INTERIOR_OCCLUSION_OR_CONTRAST"],
        fp_boundary_partial=counts["FP_BOUNDARY_PARTIAL_BOX"],
        fp_localization_jitter=counts["FP_LOCALIZATION_JITTER_NEAR_GT"],
        fp_background_mimicry=counts["FP_BACKGROUND_STRUCTURAL_MIMICRY"],
        gt_polys=gt_polys,
        gt_flags=gt_flags,
        gt_matched=gt_matched,
        pred_polys=pred_polys,
        pred_matched=pred_matched,
    )


def summarize_by_plant(audits: List[TileFailureAudit]) -> pd.DataFrame:
    df_snap = pd.read_csv(
        ROOT / "docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/topological_snapping_4plants.csv"
    ).set_index("plant_code")
    df_onnx = pd.read_csv(
        ROOT / "docs/report/module-1/task5_1_onnx_pipeline/metrics/ai1_onnx_autocomplete_summary.csv"
    ).set_index("plant_code")

    rows: List[Dict[str, Any]] = []
    for pcode in ["TN19", "TNDL", "TT12", "BIM2", "ALL_4PLANTS"]:
        sub = audits if pcode == "ALL_4PLANTS" else [a for a in audits if a.plant_code == pcode]
        n_gt = sum(a.n_gt for a in sub)
        n_dist = sum(a.n_distorted_gt for a in sub)
        tp = sum(a.tp_total for a in sub)
        fn_s_sev = sum(a.fn_seamline_severe for a in sub)
        fn_s_low = sum(a.fn_seamline_low_iou for a in sub)
        fn_bnd = sum(a.fn_boundary_truncation for a in sub)
        fn_int = sum(a.fn_interior_contrast for a in sub)
        fn_tot = fn_s_sev + fn_s_low + fn_bnd + fn_int

        fp_bnd = sum(a.fp_boundary_partial for a in sub)
        fp_jit = sum(a.fp_localization_jitter for a in sub)
        fp_bg = sum(a.fp_background_mimicry for a in sub)
        fp_tot = fp_bnd + fp_jit + fp_bg

        if pcode == "ALL_4PLANTS":
            full_gt = int(df_snap["gt_v3_modules"].sum())
            full_match = int(df_snap["known_module_id_matched"].sum())
            aoi_filtered = int(df_onnx["outside_aoi"].sum() + df_onnx["rejected_candidates"].sum())
        else:
            full_gt = int(df_snap.loc[pcode, "gt_v3_modules"])
            full_match = int(df_snap.loc[pcode, "known_module_id_matched"])
            aoi_filtered = int(df_onnx.loc[pcode, "outside_aoi"] + df_onnx.loc[pcode, "rejected_candidates"])

        tile_miss_pct = (fn_tot / max(n_gt, 1)) * 100.0
        full_miss_pct = ((full_gt - full_match) / max(full_gt, 1)) * 100.0
        rescue_ratio_pct = ((tile_miss_pct - full_miss_pct) / max(tile_miss_pct, 1e-6)) * 100.0 if tile_miss_pct > 0 else 0.0

        rows.append(
            {
                "plant_code": pcode,
                "test_tiles": len(sub),
                "test_gt_boxes": n_gt,
                "test_distorted_gt_boxes": n_dist,
                "tp_matched": tp,
                "fn_total": fn_tot,
                "fn_seamline_severe": fn_s_sev,
                "fn_seamline_low_iou": fn_s_low,
                "fn_boundary_truncation": fn_bnd,
                "fn_interior_contrast": fn_int,
                "fp_total": fp_tot,
                "fp_boundary_partial": fp_bnd,
                "fp_localization_jitter": fp_jit,
                "fp_background_mimicry": fp_bg,
                "tile_miss_rate_pct": round(tile_miss_pct, 2),
                "full_plant_after_snapping_miss_rate_pct": round(full_miss_pct, 2),
                "geometric_error_reduction_pct": round(rescue_ratio_pct, 2),
                "full_plant_non_lattice_fp_filtered": aoi_filtered,
            }
        )
    return pd.DataFrame(rows)


def build_top12_worst_tiles_df(audits: List[TileFailureAudit]) -> pd.DataFrame:
    ranked = sorted(audits, key=lambda a: (a.fn_total + a.fp_total, a.fn_total), reverse=True)[:12]
    rows = []
    for rank, a in enumerate(ranked, start=1):
        rows.append(
            {
                "rank": rank,
                "tile_stem": a.stem,
                "plant_code": a.plant_code,
                "gt_boxes": a.n_gt,
                "distorted_gt": a.n_distorted_gt,
                "tp_total": a.tp_total,
                "fn_total": a.fn_total,
                "fn_seamline_total": a.fn_seamline_severe + a.fn_seamline_low_iou,
                "fn_boundary_truncation": a.fn_boundary_truncation,
                "fp_total": a.fp_total,
                "fp_boundary_partial": a.fp_boundary_partial,
                "fp_interior_total": a.fp_localization_jitter + a.fp_background_mimicry,
            }
        )
    return pd.DataFrame(rows)


def plot_fig3_taxonomy_and_recovery(df_tax: pd.DataFrame, out_png: Path) -> None:
    all_r = df_tax[df_tax["plant_code"] == "ALL_4PLANTS"].iloc[0]
    plants_df = df_tax[df_tax["plant_code"] != "ALL_4PLANTS"].copy()

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.5), dpi=220)
    fig.suptitle(
        "Phân tích Định lượng Ca lỗi AI 1 (Tập Test Độc lập 137 Mảnh) & Hiệu quả Cứu hộ Hình học Toàn trạm",
        fontsize=12.5,
        fontweight="bold",
    )

    # Panel A: Phân rã nhóm lỗi FN & FP
    ax = axes[0]
    cats = [
        "FN: Mất phổ/rách\nSeamline nặng",
        "FN: Trôi góc/hộp\nvùng Seamline",
        "FN: Cắt cụt\nsát mép ô 1024",
        "FN: Mờ biên /\nđộ tương phản",
        "FP: Mảnh tấm pin\ncắt dở ở mép ô",
        "FP: Lệch vị trí /\nchia đôi hộp",
        "FP: Vật thể nền\ngiống tấm pin",
    ]
    vals = [
        int(all_r["fn_seamline_severe"]),
        int(all_r["fn_seamline_low_iou"]),
        int(all_r["fn_boundary_truncation"]),
        int(all_r["fn_interior_contrast"]),
        int(all_r["fp_boundary_partial"]),
        int(all_r["fp_localization_jitter"]),
        int(all_r["fp_background_mimicry"]),
    ]
    colors = ["#dc2626", "#ef4444", "#f97316", "#fb923c", "#0284c7", "#3b82f6", "#6366f1"]
    y_pos = np.arange(len(cats))
    bars = ax.barh(y_pos, vals, color=colors, height=0.62)
    ax.invert_yaxis()
    ax.set_yticks(y_pos)
    ax.set_yticklabels(cats, fontsize=8.5)
    ax.set_xlabel("Số lượng hộp trên 24.270 hộp GT tập Test")
    ax.set_title("(a) Phân loại Nguyên nhân Lỗi Bỏ sót (FN) & Báo giả (FP)", fontweight="bold", fontsize=10.5)
    ax.set_xlim(0, max(vals) * 1.24)
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    for b in bars:
        w_val = int(b.get_width())
        ax.text(w_val + max(vals) * 0.015, b.get_y() + b.get_height() / 2, f"{w_val:,}", va="center", fontsize=8.5, fontweight="bold")

    # Panel B: Tỷ lệ bỏ sót trên ô cắt rời vs Sau Sliding Window 20% + PCA + Topological Snapping
    ax = axes[1]
    p_labels = plants_df["plant_code"].tolist()
    x = np.arange(len(p_labels))
    w = 0.34
    b1 = ax.bar(x - w / 2, plants_df["tile_miss_rate_pct"], width=w, color="#ef4444", label="Ô cắt rời 1024×1024 (Chỉ AI 1)")
    b2 = ax.bar(
        x + w / 2,
        plants_df["full_plant_after_snapping_miss_rate_pct"],
        width=w,
        color="#16a34a",
        label="Toàn trạm (Overlap 20% + PCA + Snapping)",
    )
    ax.set_title("(b) Tỷ lệ Khuyết Lưới Trước & Sau Cứu hộ Hình học (%)", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("Tỷ lệ tấm pin bị khuyết (%) — Thấp hơn là tốt hơn")
    ax.set_xticks(x)
    ax.set_xticklabels(p_labels, fontsize=9.5, fontweight="bold")
    ax.set_ylim(0, float(plants_df["tile_miss_rate_pct"].max()) * 1.28)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=8.3, loc="upper left")
    for b in b1:
        h = b.get_height()
        ax.text(b.get_x() + b.get_width() / 2, h + 0.12, f"{h:.2f}%", ha="center", va="bottom", fontsize=8.2, color="#b91c1c", fontweight="bold")
    for b, red in zip(b2, plants_df["geometric_error_reduction_pct"]):
        h = b.get_height()
        ax.text(
            b.get_x() + b.get_width() / 2,
            h + 0.12,
            f"{h:.2f}%\n(-{red:.0f}%)",
            ha="center",
            va="bottom",
            fontsize=7.8,
            color="#15803d",
            fontweight="bold",
        )

    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def _render_annotated_tile_rgb(audit: TileFailureAudit) -> np.ndarray:
    img = cv2.imread(str(audit.image_path))
    if img is None:
        return np.zeros((1024, 1024, 3), dtype=np.uint8)
    canvas = img.copy()

    # 1. Vẽ hộp GT đã khớp đúng (TP) màu xanh lá mảnh
    for gi, poly in enumerate(audit.gt_polys):
        if audit.gt_matched[gi]:
            pts = np.round(poly).astype(np.int32).reshape((-1, 1, 2))
            cv2.polylines(canvas, [pts], isClosed=True, color=(46, 204, 113), thickness=2)

    # 2. Vẽ hộp dự đoán dư (FP) màu cam/vàng
    for pi, poly in enumerate(audit.pred_polys):
        if not audit.pred_matched[pi]:
            pts = np.round(poly).astype(np.int32).reshape((-1, 1, 2))
            cv2.polylines(canvas, [pts], isClosed=True, color=(0, 180, 255), thickness=3)

    # 3. Vẽ hộp GT bị bỏ sót (FN) màu đỏ đậm nổi bật
    for gi, poly in enumerate(audit.gt_polys):
        if not audit.gt_matched[gi]:
            pts = np.round(poly).astype(np.int32).reshape((-1, 1, 2))
            color = (30, 30, 245) if audit.gt_flags[gi] == 1 else (200, 40, 245)
            cv2.polylines(canvas, [pts], isClosed=True, color=color, thickness=3)

    return cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)


def plot_fig4_worst_case_gallery(audits: List[TileFailureAudit], out_png: Path) -> None:
    """Chọn mảnh khó nhất của mỗi nhà máy (TT12, BIM2, TN19, TNDL) vẽ Gallery 2x2 trực quan."""
    selected: List[TileFailureAudit] = []
    for pcode in ["TT12", "BIM2", "TN19", "TNDL"]:
        plant_audits = [a for a in audits if a.plant_code == pcode]
        if plant_audits:
            worst = max(plant_audits, key=lambda a: (a.fn_total * 2 + a.fp_total, a.n_distorted_gt))
            selected.append(worst)

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 13.0), dpi=220)
    fig.suptitle(
        "Minh chứng Định tính Các Ca Lỗi Khó Nhất (Worst-case Failure Cases) trên 4 Nhà máy (Tập Test Độc lập)",
        fontsize=13,
        fontweight="bold",
    )

    case_titles = {
        "TT12": "Ca lỗi #1 — TT12 (ZH20T 87m): Rách & mất phổ nặng dọc đường ghép Seamline",
        "BIM2": "Ca lỗi #2 — BIM2 (DJI_P1 100m): Biến dạng đường ghép xiên & rìa mảnh cắt",
        "TN19": "Ca lỗi #3 — TN19 (ZH20T 87m): Cắt cụt tấm pin sát biên cửa sổ 1024×1024",
        "TNDL": "Ca lỗi #4 — TNDL (ZH20T 87m): Nhiễu cục bộ biên dãy & mảnh cắt dở mép ô",
    }

    for ax, audit in zip(axes.flat, selected):
        rgb = _render_annotated_tile_rgb(audit)
        ax.imshow(rgb)
        subtitle = (
            f"{case_titles.get(audit.plant_code, audit.plant_code)}\n"
            f"Tile: {audit.stem} | GT={audit.n_gt} (Méo={audit.n_distorted_gt}) | "
            f"TP={audit.tp_total} | FN={audit.fn_total} (Seamline={audit.fn_seamline_severe + audit.fn_seamline_low_iou}) | FP={audit.fp_total}"
        )
        ax.set_title(subtitle, fontsize=9.0, fontweight="bold")
        ax.set_xticks([])
        ax.set_yticks([])

    legend_handles = [
        Line2D([0], [0], color="#2ecc71", lw=2.5, label="TP: Tấm pin bắt đúng (Skew-IoU >= 0.50)"),
        Line2D([0], [0], color="#f51e1e", lw=3.0, label="FN (Seamline): Bỏ sót do biến dạng đường ghép"),
        Line2D([0], [0], color="#f528c8", lw=3.0, label="FN (Biên/Tương phản): Bỏ sót sát mép ô / mờ biên"),
        Line2D([0], [0], color="#ffb400", lw=3.0, label="FP: Hộp dư (mảnh cắt mép ô / lệch hộp / nền)"),
    ]
    fig.legend(handles=legend_handles, loc="lower center", ncol=2, fontsize=9.5, frameon=True)
    fig.tight_layout(rect=[0, 0.045, 1, 0.955])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Việc nhỏ 2: Phân tích Worst-case Failure Cases của AI 1 trên tập Test.")
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--onnx-weights", type=Path, default=DEFAULT_ONNX_PATH)
    parser.add_argument("--device", type=str, default="cuda", choices=["cuda", "cpu"])
    parser.add_argument("--conf", type=float, default=0.35)
    args = parser.parse_args()

    test_img_dir = args.dataset_dir / "images" / "test"
    test_imgs = sorted(test_img_dir.glob("*.jpg"))
    if not test_imgs:
        raise FileNotFoundError(f"Không tìm thấy ảnh test tại: {test_img_dir}")

    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    detector = OnnxObbDetector(onnx_path=args.onnx_weights, device=args.device, conf_thres=args.conf)
    print(f"[INFO] Đang quét phân tích lỗi trên {len(test_imgs)} ảnh Test | providers={detector.active_providers}...")

    audits = [audit_single_tile(img_p, args.dataset_dir, detector) for img_p in test_imgs]
    df_tax = summarize_by_plant(audits)
    df_top12 = build_top12_worst_tiles_df(audits)

    tax_csv = METRICS_DIR / "week6_ai1_failure_taxonomy_breakdown.csv"
    top12_csv = METRICS_DIR / "week6_worst_case_tiles_top12.csv"
    summary_json = METRICS_DIR / "week6_failure_analysis_summary.json"
    fig3_png = FIGURES_DIR / "fig3_ai1_failure_taxonomy_and_recovery.png"
    fig4_png = FIGURES_DIR / "fig4_ai1_worst_case_failure_gallery.png"

    df_tax.to_csv(tax_csv, index=False, encoding="utf-8-sig")
    df_top12.to_csv(top12_csv, index=False, encoding="utf-8-sig")

    all_row = df_tax[df_tax["plant_code"] == "ALL_4PLANTS"].iloc[0].to_dict()
    df_all_audits = pd.DataFrame([a.to_row() for a in audits]).sort_values(
        by=["fn_total", "fp_total"], ascending=[False, False]
    )
    summary_payload = {
        "eval_split": "dataset_ai1_full/test (137 independent tiles)",
        "onnx_weights": str(args.onnx_weights.relative_to(ROOT)),
        "overall_taxonomy": all_row,
        "worst_tile_per_plant": {
            r["plant_code"]: r for r in df_all_audits.drop_duplicates(subset=["plant_code"]).to_dict(orient="records")
        },
    }
    summary_json.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    plot_fig3_taxonomy_and_recovery(df_tax, fig3_png)
    plot_fig4_worst_case_gallery(audits, fig4_png)

    print("=" * 78)
    print("[OK] ĐÃ HOÀN THÀNH VIỆC NHỎ 2 (ĐẦU VIỆC 6.2B — PHÂN TÍCH CA LỖI FAILURE CASES)")
    print("=" * 78)
    print(f"  - Bảng phân loại lỗi FN/FP : {tax_csv.relative_to(ROOT)}")
    print(f"  - Top 12 mảnh khó nhất     : {top12_csv.relative_to(ROOT)}")
    print(f"  - Tổng hợp JSON            : {summary_json.relative_to(ROOT)}")
    print(f"  - Biểu đồ 3 (Taxonomy)     : {fig3_png.relative_to(ROOT)}")
    print(f"  - Biểu đồ 4 (Gallery 2x2)  : {fig4_png.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
