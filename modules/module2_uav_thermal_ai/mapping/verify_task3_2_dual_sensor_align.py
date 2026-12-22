#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đầu việc 3.2 (Module 2 — Thành viên 2):
Hiệu chuẩn Ma trận Đồng trục Dual-sensor Homography H_thermal->rgb^(h) độc lập theo
từng độ cao (31m, 35m, 42m), thực nghiệm Ablation trên tập Test cách ly 15m (chưa từng
tham gia hiệu chuẩn), kiểm thử tích hợp AI 2A + AI 2B và xuất bộ báo cáo & biểu đồ.

Chạy từ thư mục gốc repo:
    python modules/module2_uav_thermal_ai/mapping/verify_task3_2_dual_sensor_align.py
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from ultralytics import YOLO

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import (
    ALTITUDE_TIERS_M,
    FAULT_CLASS_NAMES,
    ZH20T_RGB_SIZE,
    ZH20T_THERMAL_SIZE,
    DualSensorAligner,
    FaultAlignmentOptions,
    build_optical_prior_homography,
    calibrate_homography_from_correspondences,
    compute_dist_to_optical_center_px,
    compute_skew_iou,
    estimate_rgb_gsd_cm,
    extract_pair_intershutter_displacement_m,
    extract_xmp_altitude_and_dewarp,
    imread_unicode,
    project_thermal_corners_to_rgb,
)
from modules.module2_uav_thermal_ai.preprocessing.dewarp_undistort import (
    build_camera_matrices_from_params,
)

# Đường dẫn chuẩn của dự án
RAW_TN19_DIR = REPO_ROOT / "data" / "raw" / "Dataset gốc" / "Thuận Nam 19"
THERMAL_SPLIT_DIR = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split"
WEIGHTS_AI2A = REPO_ROOT / "data" / "artifacts" / "weights" / "module2" / "ai2a_rgb_panel_yolo11s_obb_best.pt"
WEIGHTS_AI2B = REPO_ROOT / "data" / "artifacts" / "weights" / "module2" / "ai2b_thermal_4class_yolo11s_obb_best.pt"

ARTIFACT_DIR = REPO_ROOT / "data" / "artifacts" / "task3_2_dual_sensor_align"
REPORT_DIR = REPO_ROOT / "docs" / "report" / "task3_2_dual_sensor_align"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"

# Cấu hình số cặp ảnh (đủ lớn để có ý nghĩa thống kê và chạy nhanh trên CPU)
N_CALIB_PAIRS_PER_ALT = 25
N_TEST_PAIRS_PER_ALT = 25
IOU_THRESHOLD = 0.50

# Tham số méo ống kính góc rộng DJI (giả lập nhánh DewarpFlag == 0 để đối chứng M1 vs M4)
SYNTHETIC_DEWARP_PARAMS = {
    "fx": 2950.0,
    "fy": 2950.0,
    "cx_opencv": (ZH20T_RGB_SIZE[0] / 2.0) - 14.5,
    "cy_opencv": (ZH20T_RGB_SIZE[1] / 2.0) + 9.2,
    "k1": -0.12,
    "k2": 0.025,
    "p1": 0.0004,
    "p2": -0.0003,
    "k3": -0.004,
}


def index_raw_tn19_pairs() -> Dict[str, Tuple[Path, Path, str]]:
    """Lập chỉ mục toàn bộ cặp (_W.JPG, _T.JPG) theo số thứ tự 4 chữ số trong từng thư mục bay."""
    pair_by_tname: Dict[str, Tuple[Path, Path, str]] = {}
    for d in sorted(RAW_TN19_DIR.iterdir()):
        if not d.is_dir():
            continue
        ws: Dict[str, Path] = {}
        for p in d.glob("*_W.JPG"):
            m = re.search(r"_(\d{4})_W\.JPG$", p.name)
            if m:
                ws[m.group(1)] = p
        for p in d.glob("*_T.JPG"):
            m = re.search(r"_(\d{4})_T\.JPG$", p.name)
            if m and m.group(1) in ws:
                pair_by_tname[p.name.lower()] = (ws[m.group(1)], p, d.name)
    return pair_by_tname


def load_thermal_gt_obbs(lbl_path: Path, w: int = 640, h: int = 512) -> Tuple[np.ndarray, List[int]]:
    """Đọc nhãn OBB 4 lớp lỗi nhiệt từ file YOLO-OBB (.txt) sang tọa độ pixel (M, 4, 2)."""
    boxes: List[np.ndarray] = []
    classes: List[int] = []
    if not lbl_path.exists():
        return np.empty((0, 4, 2), dtype=np.float64), []
    for line in lbl_path.read_text(encoding="utf-8").strip().splitlines():
        parts = line.strip().split()
        if len(parts) < 9:
            continue
        cls_id = int(parts[0])
        pts = np.array([float(x) for x in parts[1:9]], dtype=np.float64).reshape(4, 2)
        pts[:, 0] *= float(w)
        pts[:, 1] *= float(h)
        boxes.append(pts)
        classes.append(cls_id)
    if not boxes:
        return np.empty((0, 4, 2), dtype=np.float64), []
    return np.stack(boxes, axis=0), classes


def collect_split_pairs(
    split_name: str,
    alt_band: str,
    raw_index: Dict[str, Tuple[Path, Path, str]],
    max_pairs: int,
) -> List[Dict[str, Any]]:
    """
    Lấy tối đa `max_pairs` cặp ảnh đồng bộ có nhãn lỗi nhiệt non-empty ở tầng `alt_band`
    từ tập `split_name` (`train` hoặc `test`), lọc bỏ các khung cất/hạ cánh lệch góc pitch > 10°.
    """
    img_dir = THERMAL_SPLIT_DIR / split_name / "images"
    lbl_dir = THERMAL_SPLIT_DIR / split_name / "labels"
    all_imgs = sorted(img_dir.glob(f"ThuanNam19__{alt_band}__*"))

    valid_items: List[Dict[str, Any]] = []
    for p in all_imgs:
        orig_t = re.sub(rf"^ThuanNam19__{alt_band}__", "", p.name).lower()
        if orig_t not in raw_index:
            continue
        lbl_path = lbl_dir / f"{p.stem}.txt"
        t_boxes, t_classes = load_thermal_gt_obbs(lbl_path, *ZH20T_THERMAL_SIZE)
        if len(t_boxes) == 0:
            continue
        wp, tp, folder_name = raw_index[orig_t]
        xmp = extract_xmp_altitude_and_dewarp(wp)
        pitch = xmp.get("gimbal_pitch_deg")
        # Chỉ lấy ảnh bay khảo sát nadir (pitch gần -90° +- 10°)
        if pitch is not None and abs(pitch + 90.0) > 10.0:
            continue
        d_along_m, d_cross_m = extract_pair_intershutter_displacement_m(wp, tp)
        valid_items.append(
            {
                "split": split_name,
                "altitude_band": alt_band,
                "dataset_img_name": p.name,
                "folder_name": folder_name,
                "rgb_path": wp,
                "thermal_path": tp,
                "thermal_gt_boxes_px": t_boxes,
                "thermal_gt_classes": t_classes,
                "recorded_agl_m": xmp.get("recorded_agl_m") or ALTITUDE_TIERS_M[alt_band],
                "gimbal_pitch_deg": pitch if pitch is not None else -90.0,
                "dewarp_applied_in_camera": xmp.get("dewarp_applied_in_camera", True),
                "d_along_m": d_along_m,
                "d_cross_m": d_cross_m,
            }
        )

    if len(valid_items) <= max_pairs:
        return valid_items
    # Chọn rải đều trên toàn dải bay để đa dạng vị trí & điều kiện góc chụp
    idxs = np.linspace(0, len(valid_items) - 1, max_pairs, dtype=int)
    return [valid_items[int(i)] for i in idxs]


def detect_rgb_panels_ai2a(
    model_2a: YOLO,
    rgb_path: Path,
    conf: float = 0.45,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Chạy AI 2A (YOLO11s-OBB) trên ảnh RGB resize về 1024x768 (đúng tỷ lệ huấn luyện)
    và quy đổi ngược 4 đỉnh OBB về hệ tọa độ gốc 4056x3040.
    """
    iw = imread_unicode(rgb_path)
    orig_h, orig_w = iw.shape[:2]
    iw_r = cv2.resize(iw, (1024, 768), interpolation=cv2.INTER_AREA)
    res = model_2a.predict(iw_r, imgsz=1024, conf=conf, max_det=650, verbose=False)[0]
    if res.obb is None or len(res.obb) == 0:
        return np.empty((0, 4, 2), dtype=np.float64), np.empty((0,), dtype=np.float64)
    polys = res.obb.xyxyxyxy.cpu().numpy().astype(np.float64)
    confs = res.obb.conf.cpu().numpy().astype(np.float64)
    polys[:, :, 0] *= orig_w / 1024.0
    polys[:, :, 1] *= orig_h / 768.0
    return polys, confs


def detect_thermal_faults_ai2b(
    model_2b: YOLO,
    thermal_path: Path,
    conf: float = 0.35,
) -> Tuple[np.ndarray, List[int], List[float]]:
    """Chạy AI 2B (YOLO11s-OBB 4 lớp lỗi nhiệt) trên ảnh `_T.JPG` (640x512)."""
    it = imread_unicode(thermal_path)
    res = model_2b.predict(it, imgsz=640, conf=conf, max_det=100, verbose=False)[0]
    if res.obb is None or len(res.obb) == 0:
        return np.empty((0, 4, 2), dtype=np.float64), [], []
    polys = res.obb.xyxyxyxy.cpu().numpy().astype(np.float64)
    classes = [int(c) for c in res.obb.cls.cpu().numpy()]
    confs = [float(c) for c in res.obb.conf.cpu().numpy()]
    return polys, classes, confs


def apply_forward_lens_distortion_px(
    pts_undist_px: np.ndarray,
    k_mat: np.ndarray,
    dist_coeffs: np.ndarray,
) -> np.ndarray:
    """
    Áp dụng mô hình méo Brown–Conrady thuận (undistorted -> distorted) lên tọa độ pixel RGB
    để tạo tập kiểm chứng định lượng cho nhánh `DewarpFlag == 0` (ảnh chưa khử méo).
    """
    pts = np.asarray(pts_undist_px, dtype=np.float64)
    orig_shape = pts.shape
    flat = pts.reshape(-1, 2)
    fx, fy = k_mat[0, 0], k_mat[1, 1]
    cx, cy = k_mat[0, 2], k_mat[1, 2]
    k1, k2, p1, p2, k3 = dist_coeffs

    x = (flat[:, 0] - cx) / fx
    y = (flat[:, 1] - cy) / fy
    r2 = x * x + y * y
    radial = 1.0 + k1 * r2 + k2 * (r2 ** 2) + k3 * (r2 ** 3)
    x_d = x * radial + 2.0 * p1 * x * y + p2 * (r2 + 2.0 * x * x)
    y_d = y * radial + p1 * (r2 + 2.0 * y * y) + 2.0 * p2 * x * y

    out = np.column_stack([x_d * fx + cx, y_d * fy + cy])
    return out.reshape(orig_shape)


def summarize_matches(matches: List[Any], total_faults: int) -> Dict[str, Any]:
    """Tổng hợp các chỉ số đánh giá định lượng cho một nhóm kết quả ghép cặp."""
    if total_faults == 0:
        return {
            "n_faults": 0,
            "n_matched": 0,
            "match_rate_pct": 0.0,
            "mean_skew_iou": 0.0,
            "median_skew_iou": 0.0,
            "centroid_err_mean_px": 0.0,
            "centroid_err_rmse_px": 0.0,
            "centroid_err_p95_px": 0.0,
            "centroid_err_mean_cm": 0.0,
            "centroid_err_rmse_cm": 0.0,
            "mean_dist_to_center_px": 0.0,
        }
    matched = [m for m in matches if m.is_matched]
    all_ious = [m.skew_iou for m in matches]
    valid_px = [m.centroid_error_px for m in matches if not math.isnan(m.centroid_error_px)]
    valid_cm = [m.centroid_error_cm for m in matches if not math.isnan(m.centroid_error_cm)]
    dists_c = [m.dist_to_image_center_px for m in matches]

    return {
        "n_faults": total_faults,
        "n_matched": len(matched),
        "match_rate_pct": round(100.0 * len(matched) / total_faults, 2),
        "mean_skew_iou": round(float(np.mean(all_ious)), 4),
        "median_skew_iou": round(float(np.median(all_ious)), 4),
        "centroid_err_mean_px": round(float(np.mean(valid_px)), 2) if valid_px else 0.0,
        "centroid_err_rmse_px": round(float(np.sqrt(np.mean(np.square(valid_px)))), 2) if valid_px else 0.0,
        "centroid_err_p95_px": round(float(np.percentile(valid_px, 95)), 2) if valid_px else 0.0,
        "centroid_err_mean_cm": round(float(np.mean(valid_cm)), 2) if valid_cm else 0.0,
        "centroid_err_rmse_cm": round(float(np.sqrt(np.mean(np.square(valid_cm)))), 2) if valid_cm else 0.0,
        "mean_dist_to_center_px": round(float(np.mean(dists_c)), 1) if dists_c else 0.0,
    }


def _format_ablation_bar_label(m_key: str, val: float) -> Tuple[str, float]:
    if m_key == "match_rate_pct":
        return f"{val:.1f}%", 1.5
    if m_key == "mean_skew_iou":
        return f"{val:.2f}", 0.02
    return f"{val:.1f}", 1.2


def _plot_ablation_subplot(
    ax: Any,
    x: np.ndarray,
    width: float,
    alts: List[str],
    methods: List[Tuple[str, str, str]],
    lookup: Dict[Tuple[str, str], Dict[str, Any]],
    m_key: str,
    title: str,
    ylabel: str,
    ylim: Any,
) -> None:
    for i, (m_id, m_label, color) in enumerate(methods):
        vals = [lookup[(m_id, a)][m_key] for a in alts]
        offset = (i - (len(methods) - 1) / 2.0) * width
        bars = ax.bar(x + offset, vals, width, label=m_label, color=color, edgecolor="black", linewidth=0.5)
        for b, v in zip(bars, vals):
            fmt, y_off = _format_ablation_bar_label(m_key, v)
            ax.text(
                b.get_x() + b.get_width() / 2.0,
                b.get_height() + y_off,
                fmt,
                ha="center",
                va="bottom",
                fontsize=6.6,
                fontweight="bold",
                rotation=0 if len(methods) <= 3 else 45,
            )
    ax.set_xticks(x)
    ax.set_xticklabels(["31m", "35m", "42m", "Tổng 3 tầng"], fontsize=9.5, fontweight="bold")
    ax.set_title(title, fontsize=10.5, fontweight="bold", pad=10)
    ax.set_ylabel(ylabel, fontsize=9.5)
    if ylim:
        ax.set_ylim(*ylim)
    ax.grid(axis="y", linestyle="--", alpha=0.35)


def render_ablation_chart(ablation_rows: List[Dict[str, Any]], out_path: Path) -> None:
    """Biểu đồ so sánh 4 phương pháp (M1, M3, M3b Multi-Alt Static β=0, M4 Multi-Alt + β)."""
    alts = ["31M", "35M", "42M", "ALL"]
    methods = [
        ("M1_FixedH_NoDewarp", "M1: Fixed H (Chưa khử méo)", "#dc2626"),
        ("M3_FixedH_Dewarp_PK", "M3: Fixed H + Dewarp (P=K)", "#f59e0b"),
        ("M3b_MultiAltH_Static_NoBeta", "M3b: Multi-Alt H (β=0) + Dewarp", "#3b82f6"),
        ("M4_MultiAltH_Dewarp_PK", "M4: Multi-Alt H + β + Dewarp", "#16a34a"),
    ]
    lookup = {(r["method"], r["altitude_band"]): r for r in ablation_rows}

    fig, axes = plt.subplots(1, 3, figsize=(18.5, 5.6), dpi=180)
    x = np.arange(len(alts))
    width = 0.20

    metrics_cfg = [
        ("match_rate_pct", "Tỷ lệ Ghép cặp Đúng (Skew-IoU >= 0.50)", "Match Rate (%)", (0, 112)),
        ("mean_skew_iou", "Chỉ số Chồng lấn Xoay Trung bình (Mean Skew-IoU)", "Mean Skew-IoU", (0, 1.08)),
        ("centroid_err_rmse_cm", "Sai số Tâm Chiếu (Centroid RMSE, cm)", "RMSE (cm)", None),
    ]

    for ax, (m_key, title, ylabel, ylim) in zip(axes, metrics_cfg):
        _plot_ablation_subplot(ax, x, width, alts, methods, lookup, m_key, title, ylabel, ylim)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.02), ncol=4, frameon=True, fontsize=9.2)
    fig.suptitle(
        "Khảo sát Định lượng Ghép cặp Nội tại RGB–Nhiệt (Tập Test Cách ly 15m — Thuận Nam 19)",
        fontsize=12.5,
        fontweight="bold",
        y=1.08,
    )
    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", dpi=180)
    plt.close(fig)


def _draw_overlay_subplot(
    ax: Any,
    iw: np.ndarray,
    it: np.ndarray,
    r_polys: np.ndarray,
    matches: List[Any],
    h_mat: np.ndarray,
    title_prefix: str,
    alt: str,
    rgb_name: str,
) -> None:
    warped = cv2.warpPerspective(it, h_mat, ZH20T_RGB_SIZE)
    mask = (warped.sum(axis=2) > 0)[..., None]
    vis = np.where(mask, (0.68 * iw + 0.32 * warped).astype(np.uint8), iw)

    for p in r_polys:
        cv2.polylines(vis, [p.astype(np.int32)], True, (0, 210, 0), 2)

    for m in matches:
        proj = np.array(m.projected_rgb_corners_px, dtype=np.int32)
        color_proj = (0, 255, 255) if m.is_matched else (0, 0, 255)
        cv2.polylines(vis, [proj], True, color_proj, 4)
        if m.is_matched and m.matched_rgb_panel_corners_px is not None:
            mp = np.array(m.matched_rgb_panel_corners_px, dtype=np.int32)
            cv2.polylines(vis, [mp], True, (255, 255, 0), 4)
        c_pt = proj.mean(axis=0).astype(int)
        tag = f"IoU={m.skew_iou:.2f} | d_c={m.dist_to_image_center_px:.0f}px"
        cv2.putText(vis, tag, (max(10, c_pt[0] - 90), max(30, c_pt[1] - 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 0, 0), 4)
        cv2.putText(vis, tag, (max(10, c_pt[0] - 90), max(30, c_pt[1] - 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (255, 255, 255), 2)

    x0, y0, x1, y1 = 1050, 620, 3020, 2400
    crop_rgb = cv2.cvtColor(vis[y0:y1, x0:x1], cv2.COLOR_BGR2RGB)
    mean_iou = float(np.mean([m.skew_iou for m in matches])) if matches else 0.0
    n_ok = sum(1 for m in matches if m.is_matched)

    ax.imshow(crop_rgb)
    ax.set_title(
        f"[{alt}] {title_prefix}\nKhớp: {n_ok}/{len(matches)} lỗi | Mean Skew-IoU = {mean_iou:.3f} ({rgb_name})",
        fontsize=9.5,
        fontweight="bold",
    )
    ax.axis("off")


def render_visual_overlay_3altitudes(
    sample_vis_data: List[Dict[str, Any]],
    aligner: DualSensorAligner,
    h_fixed: np.ndarray,
    out_path: Path,
) -> None:
    """
    Vẽ hình kiểm chứng trực quan 3 hàng (31m, 35m, 42m) x 2 cột:
    - Cột trái: Baseline Fixed H (35m)
    - Cột phải: Proposed Altitude-Specific H^(h) + Dewarp P=K
    Hiển thị rõ tấm pin RGB (xanh lá), hộp lỗi nhiệt chiếu sang RGB (đỏ/vàng),
    tấm pin ghép khớp (cyan), chỉ số Skew-IoU và dist_to_image_center_px.
    """
    fig, axes = plt.subplots(len(sample_vis_data), 2, figsize=(15, 5.2 * len(sample_vis_data)), dpi=160)
    if len(sample_vis_data) == 1:
        axes = np.array([axes])

    for row_idx, item in enumerate(sample_vis_data):
        alt = item["altitude_band"]
        iw = imread_unicode(item["rgb_path"])
        it = imread_unicode(item["thermal_path"])
        r_polys = item["rgb_panels_px"]
        t_boxes = item["thermal_gt_boxes_px"]
        t_classes = item["thermal_gt_classes"]

        _, h_alt, _ = aligner.get_homography(
            altitude_band=alt,
            recorded_agl_m=item["recorded_agl_m"],
            d_along_m=item["d_along_m"],
        )
        configs = [
            ("Baseline: 1 Ma trận cố định (H_static)", h_fixed),
            (f"Đề xuất: H^({alt}) + Bù động β + Dewarp P=K", h_alt),
        ]

        for col_idx, (title_prefix, h_mat) in enumerate(configs):
            matches = aligner.align_faults_to_rgb_panels(
                thermal_fault_boxes_px=t_boxes,
                thermal_fault_classes=t_classes,
                thermal_fault_confs=[1.0] * len(t_boxes),
                rgb_panel_boxes_px=r_polys,
                altitude_band=alt,
                recorded_agl_m=item["recorded_agl_m"],
                h_override=h_mat,
                options=FaultAlignmentOptions(iou_threshold=IOU_THRESHOLD),
            )
            _draw_overlay_subplot(
                axes[row_idx, col_idx], iw, it, r_polys, matches, h_mat, title_prefix, alt, item["rgb_path"].name
            )

    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", dpi=160)
    plt.close(fig)


def render_radial_nadir_chart(all_m4_matches: List[Any], out_path: Path) -> None:
    """Biểu đồ phân bố `dist_to_image_center_px` và độ ổn định `Skew-IoU` theo bán kính tâm ảnh."""
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8), dpi=170)
    colors = {"31M": "#2563eb", "35M": "#16a34a", "42M": "#9333ea"}

    for alt in ["31M", "35M", "42M"]:
        sub = [m for m in all_m4_matches if m.altitude_band == alt]
        d_c = [m.dist_to_image_center_px for m in sub]
        ious = [m.skew_iou for m in sub]
        axes[0].scatter(d_c, ious, alpha=0.65, s=28, label=f"{alt} (n={len(sub)})", color=colors[alt])
        axes[1].hist(d_c, bins=16, alpha=0.45, label=f"{alt} (med={np.median(d_c):.0f}px)", color=colors[alt], edgecolor="black", linewidth=0.4)

    axes[0].axhline(IOU_THRESHOLD, color="#dc2626", linestyle="--", linewidth=1.4, label="Ngưỡng Skew-IoU = 0.50")
    axes[0].set_title("Độ ổn định Skew-IoU theo Khoảng cách tới Tâm Quang học", fontsize=10.5, fontweight="bold")
    axes[0].set_xlabel("dist_to_image_center_px (pixel RGB)", fontsize=9.5)
    axes[0].set_ylabel("Skew-IoU", fontsize=9.5)
    axes[0].set_ylim(0.0, 1.02)
    axes[0].grid(True, linestyle="--", alpha=0.35)
    axes[0].legend(fontsize=8.5)

    axes[1].set_title("Phân bố dist_to_image_center_px (Đầu vào Chọn Ảnh Nadir Tuần 5)", fontsize=10.5, fontweight="bold")
    axes[1].set_xlabel("dist_to_image_center_px (pixel RGB)", fontsize=9.5)
    axes[1].set_ylabel("Số lượng hộp lỗi nhiệt", fontsize=9.5)
    axes[1].grid(axis="y", linestyle="--", alpha=0.35)
    axes[1].legend(fontsize=8.5)

    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", dpi=170)
    plt.close(fig)


def _calibrate_tn19_profiles(
    model_2a: YOLO,
    raw_index: Dict[str, Any],
) -> Dict[str, Any]:
    profiles: Dict[str, Any] = {}
    for alt in ["31M", "35M", "42M"]:
        items = collect_split_pairs("train", alt, raw_index, N_CALIB_PAIRS_PER_ALT)
        recs = []
        for it in items:
            r_polys, r_confs = detect_rgb_panels_ai2a(model_2a, it["rgb_path"], conf=0.45)
            if len(r_polys) == 0:
                continue
            recs.append(
                {
                    "thermal_boxes_px": it["thermal_gt_boxes_px"],
                    "rgb_panels_px": r_polys,
                    "rgb_confs": r_confs,
                    "d_along_m": it["d_along_m"],
                    "recorded_agl_m": it["recorded_agl_m"],
                }
            )
        prof = calibrate_homography_from_correspondences(
            recs,
            altitude_band=alt,
            init_h=build_optical_prior_homography(),
            n_iterations=4,
            ransac_reproj_threshold_px=8.0,
            fit_motion_beta=True,
            # Giữ 8-DoF cho ZH20T (tầng 42M có 60 inliers trong JSON đã khóa);
            # riêng M2EA (BIM2, 57 inliers) giữ mặc định 80 để tránh méo keystone.
            affine_inlier_threshold=50,
        )
        profiles[alt] = prof
        print(
            f"  -> {alt}: pairs={prof.n_calibration_pairs} | inliers={prof.n_ransac_inliers}/{prof.n_corner_correspondences} "
            f"| RMSE={prof.reprojection_rmse_px:.2f}px | Calib_IoU={prof.calibration_mean_skew_iou:.4f} "
            f"| beta={prof.motion_beta_along:+.3f} | scale=({prof.effective_scale_x:.4f}, {prof.effective_scale_y:.4f}) "
            f"| center=({prof.thermal_center_in_rgb[0]:.1f}, {prof.thermal_center_in_rgb[1]:.1f})"
        )
    return profiles


def _align_ablation_item(
    aligner: DualSensorAligner,
    m_id: str,
    alt: str,
    item: Dict[str, Any],
    h_fixed: np.ndarray,
    k_syn: np.ndarray,
    dist_syn: np.ndarray,
) -> List[Any]:
    t_boxes = item["thermal_gt_boxes_px"]
    t_classes = item["thermal_gt_classes"]
    r_polys = item["rgb_panels_px"]
    r_confs = item["rgb_panel_confs"]
    r_dist = apply_forward_lens_distortion_px(r_polys, k_syn, dist_syn)

    if m_id == "M1_FixedH_NoDewarp":
        return aligner.align_faults_to_rgb_panels(
            t_boxes,
            t_classes,
            [1.0] * len(t_boxes),
            r_dist,
            r_confs,
            altitude_band=alt,
            recorded_agl_m=item["recorded_agl_m"],
            h_override=h_fixed,
            options=FaultAlignmentOptions(dewarp_applied_in_camera=True),
        )
    if m_id == "M2_FixedH_Dewarp_NoPK":
        r_nopk = (
            cv2.undistortPoints(r_dist.reshape(-1, 1, 2), cameraMatrix=k_syn, distCoeffs=dist_syn).reshape(r_dist.shape)
            if len(r_dist) > 0
            else r_dist
        )
        return aligner.align_faults_to_rgb_panels(
            t_boxes,
            t_classes,
            [1.0] * len(t_boxes),
            r_nopk,
            r_confs,
            altitude_band=alt,
            recorded_agl_m=item["recorded_agl_m"],
            h_override=h_fixed,
            options=FaultAlignmentOptions(dewarp_applied_in_camera=True),
        )
    if m_id == "M3_FixedH_Dewarp_PK":
        return aligner.align_faults_to_rgb_panels(
            t_boxes,
            t_classes,
            [1.0] * len(t_boxes),
            r_dist,
            r_confs,
            altitude_band=alt,
            recorded_agl_m=item["recorded_agl_m"],
            h_override=h_fixed,
            options=FaultAlignmentOptions(dewarp_applied_in_camera=False, dewarp_params=SYNTHETIC_DEWARP_PARAMS),
        )
    if m_id == "M3b_MultiAltH_Static_NoBeta":
        return aligner.align_faults_to_rgb_panels(
            t_boxes,
            t_classes,
            [1.0] * len(t_boxes),
            r_dist,
            r_confs,
            altitude_band=alt,
            recorded_agl_m=item["recorded_agl_m"],
            d_along_m=0.0,
            options=FaultAlignmentOptions(dewarp_applied_in_camera=False, dewarp_params=SYNTHETIC_DEWARP_PARAMS),
        )
    return aligner.align_faults_to_rgb_panels(
        t_boxes,
        t_classes,
        [1.0] * len(t_boxes),
        r_dist,
        r_confs,
        altitude_band=alt,
        recorded_agl_m=item["recorded_agl_m"],
        d_along_m=item["d_along_m"],
        options=FaultAlignmentOptions(dewarp_applied_in_camera=False, dewarp_params=SYNTHETIC_DEWARP_PARAMS),
    )


def _run_ablation_suite(
    aligner: DualSensorAligner,
    test_cache_by_alt: Dict[str, List[Dict[str, Any]]],
    h_fixed: np.ndarray,
    k_syn: np.ndarray,
    dist_syn: np.ndarray,
) -> Tuple[List[Dict[str, Any]], List[Any]]:
    ablation_rows: List[Dict[str, Any]] = []
    all_m4_matches: List[Any] = []
    method_ids = [
        "M1_FixedH_NoDewarp",
        "M2_FixedH_Dewarp_NoPK",
        "M3_FixedH_Dewarp_PK",
        "M3b_MultiAltH_Static_NoBeta",
        "M4_MultiAltH_Dewarp_PK",
    ]
    for m_id in method_ids:
        all_matches_method: List[Any] = []
        all_faults_method = 0
        for alt in ["31M", "35M", "42M"]:
            alt_matches: List[Any] = []
            alt_faults = 0
            for item in test_cache_by_alt[alt]:
                alt_faults += len(item["thermal_gt_boxes_px"])
                ms = _align_ablation_item(aligner, m_id, alt, item, h_fixed, k_syn, dist_syn)
                alt_matches.extend(ms)
                if m_id == "M4_MultiAltH_Dewarp_PK":
                    all_m4_matches.extend(ms)
            ablation_rows.append({"method": m_id, "altitude_band": alt, **summarize_matches(alt_matches, alt_faults)})
            all_matches_method.extend(alt_matches)
            all_faults_method += alt_faults
        ablation_rows.append({"method": m_id, "altitude_band": "ALL", **summarize_matches(all_matches_method, all_faults_method)})
    return ablation_rows, all_m4_matches


def _run_e2e_ai2b_eval(
    aligner: DualSensorAligner,
    test_cache_by_alt: Dict[str, List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    e2e_rows: List[Dict[str, Any]] = []
    all_e2e_matches: List[Any] = []
    all_e2e_faults = 0
    for alt in ["31M", "35M", "42M"]:
        alt_ms: List[Any] = []
        alt_n = 0
        for item in test_cache_by_alt[alt]:
            b_boxes = item["ai2b_boxes_px"]
            if len(b_boxes) == 0:
                continue
            alt_n += len(b_boxes)
            ms = aligner.align_faults_to_rgb_panels(
                b_boxes,
                item["ai2b_classes"],
                item["ai2b_confs"],
                item["rgb_panels_px"],
                item["rgb_panel_confs"],
                altitude_band=alt,
                recorded_agl_m=item["recorded_agl_m"],
                d_along_m=item["d_along_m"],
                options=FaultAlignmentOptions(dewarp_applied_in_camera=True),
            )
            alt_ms.extend(ms)
        e2e_rows.append({"pipeline": "AI2B_to_AI2A_MultiAltH", "altitude_band": alt, **summarize_matches(alt_ms, alt_n)})
        all_e2e_matches.extend(alt_ms)
        all_e2e_faults += alt_n
    e2e_rows.append({"pipeline": "AI2B_to_AI2A_MultiAltH", "altitude_band": "ALL", **summarize_matches(all_e2e_matches, all_e2e_faults)})
    return e2e_rows


def main() -> None:
    t_start = time.perf_counter()
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 80)
    print("ĐẦU VIỆC 3.2 (MODULE 2 - TV2): GHÉP CẶP NỘI TẠI RGB–NHIỆT ĐỘC LẬP THEO ĐỘ CAO")
    print("=" * 80)

    raw_index = index_raw_tn19_pairs()
    print(f"[1/6] Đã lập chỉ mục {len(raw_index)} cặp ảnh đồng bộ (_W.JPG, _T.JPG) tại Thuận Nam 19.")

    model_2a = YOLO(str(WEIGHTS_AI2A))
    model_2b = YOLO(str(WEIGHTS_AI2B))
    print("[2/6] Đã nạp trọng số AI 2A (RGB Panel OBB) & AI 2B (Thermal 4-Class Fault OBB).")

    print(f"\n[3/6] Hiệu chuẩn ma trận H^(31M), H^(35M), H^(42M) trên tập TRAIN ({N_CALIB_PAIRS_PER_ALT} cặp/độ cao)...")
    profiles = _calibrate_tn19_profiles(model_2a, raw_index)

    aligner = DualSensorAligner(profiles=profiles, camera_model="DJI_ZH20T", iou_threshold=IOU_THRESHOLD)
    profile_meta = {
        "calibration_split": "DatasetThermal_15m_split/train (strictly isolated from test)",
        "n_calib_pairs_per_altitude": N_CALIB_PAIRS_PER_ALT,
        "plant_code": "TN19",
    }
    artifact_json = ARTIFACT_DIR / "zh20t_dual_sensor_homography.json"
    metrics_json = METRICS_DIR / "zh20t_dual_sensor_homography.json"
    aligner.to_json(artifact_json, metadata=profile_meta)
    aligner.to_json(metrics_json, metadata=profile_meta)
    print(f"  -> Đã lưu ma trận hiệu chuẩn tại: {artifact_json.relative_to(REPO_ROOT)}")

    h_fixed = profiles["35M"].as_matrix(d_along_m=0.0)

    print(f"\n[4/6] Chạy khảo sát Ablation trên tập TEST cách ly 15m ({N_TEST_PAIRS_PER_ALT} cặp/độ cao)...")
    test_cache_by_alt: Dict[str, List[Dict[str, Any]]] = {}
    for alt in ["31M", "35M", "42M"]:
        items = collect_split_pairs("test", alt, raw_index, N_TEST_PAIRS_PER_ALT)
        cached = []
        for it in items:
            r_polys, r_confs = detect_rgb_panels_ai2a(model_2a, it["rgb_path"], conf=0.45)
            ai2b_polys, ai2b_cls, ai2b_confs = detect_thermal_faults_ai2b(model_2b, it["thermal_path"], conf=0.35)
            it["rgb_panels_px"] = r_polys
            it["rgb_panel_confs"] = r_confs
            it["ai2b_boxes_px"] = ai2b_polys
            it["ai2b_classes"] = ai2b_cls
            it["ai2b_confs"] = ai2b_confs
            cached.append(it)
        test_cache_by_alt[alt] = cached
        print(f"  -> {alt} TEST: {len(cached)} cặp ảnh, {sum(len(x['thermal_gt_boxes_px']) for x in cached)} hộp lỗi GT, {sum(len(x['ai2b_boxes_px']) for x in cached)} hộp lỗi AI 2B.")

    k_syn, dist_syn = build_camera_matrices_from_params(
        SYNTHETIC_DEWARP_PARAMS,
        orig_w=ZH20T_RGB_SIZE[0],
        orig_h=ZH20T_RGB_SIZE[1],
    )

    ablation_rows, all_m4_matches = _run_ablation_suite(aligner, test_cache_by_alt, h_fixed, k_syn, dist_syn)
    e2e_ai2b_rows = _run_e2e_ai2b_eval(aligner, test_cache_by_alt)

    print("\n[5/6] Xuất bảng số liệu CSV & hình ảnh kiểm chứng...")
    ablation_csv = METRICS_DIR / "task3_2_ablation_comparison.csv"
    with ablation_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(ablation_rows[0].keys()))
        writer.writeheader()
        writer.writerows(ablation_rows)

    e2e_csv = METRICS_DIR / "task3_2_e2e_ai2b_ai2a_test.csv"
    with e2e_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(e2e_ai2b_rows[0].keys()))
        writer.writeheader()
        writer.writerows(e2e_ai2b_rows)

    render_ablation_chart(ablation_rows, FIGURES_DIR / "ablation_alignment_3altitudes.png")

    vis_samples = []
    for alt in ["31M", "35M", "42M"]:
        cands = sorted(test_cache_by_alt[alt], key=lambda x: -len(x["thermal_gt_boxes_px"]))
        if cands:
            vis_samples.append(cands[0])
    render_visual_overlay_3altitudes(vis_samples, aligner, h_fixed, FIGURES_DIR / "alignment_visual_overlay_3altitudes.png")
    render_radial_nadir_chart(all_m4_matches, FIGURES_DIR / "dist_to_center_distribution.png")

    print("\n[6/6] Chạy bộ kiểm thử tự động & in bảng tổng kết...")
    lookup = {(r["method"], r["altitude_band"]): r for r in ablation_rows}
    m1_all = lookup[("M1_FixedH_NoDewarp", "ALL")]
    m2_all = lookup[("M2_FixedH_Dewarp_NoPK", "ALL")]
    m3_all = lookup[("M3_FixedH_Dewarp_PK", "ALL")]
    m3b_all = lookup[("M3b_MultiAltH_Static_NoBeta", "ALL")]
    m4_all = lookup[("M4_MultiAltH_Dewarp_PK", "ALL")]

    reloaded = DualSensorAligner.from_json(artifact_json)
    _, h31_re, _ = reloaded.get_homography(recorded_agl_m=30.93)
    _, h35_re, _ = reloaded.get_homography(recorded_agl_m=34.94)
    _, h42_re, _ = reloaded.get_homography(recorded_agl_m=41.89)

    checks = {
        "all_3_altitudes_calibrated": all(a in profiles for a in ["31M", "35M", "42M"]),
        "json_roundtrip_ok": bool(
            np.allclose(h31_re, profiles["31M"].as_matrix())
            and np.allclose(h35_re, profiles["35M"].as_matrix())
            and np.allclose(h42_re, profiles["42M"].as_matrix())
        ),
        "m4_beats_m1_match_rate": m4_all["match_rate_pct"] > m1_all["match_rate_pct"],
        "m4_beats_m3_match_rate": m4_all["match_rate_pct"] >= m3_all["match_rate_pct"],
        "m4_beats_m3_on_31m": lookup[("M4_MultiAltH_Dewarp_PK", "31M")]["match_rate_pct"]
        > lookup[("M3_FixedH_Dewarp_PK", "31M")]["match_rate_pct"],
        "m2_no_pk_collapses_as_expected": math.isclose(m2_all["match_rate_pct"], 0.0, abs_tol=1e-9),
        "dist_to_image_center_valid": all(
            0.0 <= m.dist_to_image_center_px <= 2600.0 for m in all_m4_matches
        ),
        "e2e_ai2b_ai2a_match_rate_above_75pct": e2e_ai2b_rows[-1]["match_rate_pct"] >= 75.0,
    }

    verification = {
        "task": "Task 3.2 - Intra-pair RGB-Thermal Alignment (31m, 35m, 42m)",
        "elapsed_sec": round(time.perf_counter() - t_start, 2),
        "all_checks_passed": all(checks.values()),
        "checks": checks,
        "overall_summary": {
            "M1_FixedH_NoDewarp": m1_all,
            "M2_FixedH_Dewarp_NoPK": m2_all,
            "M3_FixedH_Dewarp_PK": m3_all,
            "M3b_MultiAltH_Static_NoBeta": m3b_all,
            "M4_MultiAltH_Dewarp_PK": m4_all,
            "E2E_AI2B_to_AI2A_MultiAltH": e2e_ai2b_rows[-1],
        },
    }
    ver_path = METRICS_DIR / "verification_results_task3_2.json"
    ver_path.write_text(json.dumps(verification, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n--- BẢNG KẾT QUẢ ABLATION TRÊN TẬP TEST CÁCH LY 15M ---")
    print(f"{'Phương pháp':<26} | {'Độ cao':<6} | {'Khớp >=0.5':<11} | {'Mean IoU':<9} | {'RMSE (px)':<10} | {'RMSE (cm)':<9}")
    print("-" * 86)
    for r in ablation_rows:
        print(
            f"{r['method']:<26} | {r['altitude_band']:<6} | "
            f"{r['match_rate_pct']:>6.2f}% ({r['n_matched']:>3}/{r['n_faults']:<3}) | "
            f"{r['mean_skew_iou']:>8.4f} | {r['centroid_err_rmse_px']:>9.2f} | {r['centroid_err_rmse_cm']:>8.2f}"
        )

    print("\n--- KẾT QUẢ TÍCH HỢP END-TO-END (AI 2B -> DualSensorAligner -> AI 2A) ---")
    for r in e2e_ai2b_rows:
        print(
            f"  {r['altitude_band']:<4}: Match={r['match_rate_pct']:.2f}% ({r['n_matched']}/{r['n_faults']}) "
            f"| Mean Skew-IoU={r['mean_skew_iou']:.4f} | RMSE={r['centroid_err_rmse_cm']:.2f} cm "
            f"| Mean dist_center={r['mean_dist_to_center_px']:.1f} px"
        )

    print(f"\nTất cả kiểm thử đạt chuẩn: {verification['all_checks_passed']} (thời gian: {verification['elapsed_sec']}s)")


if __name__ == "__main__":
    main()
