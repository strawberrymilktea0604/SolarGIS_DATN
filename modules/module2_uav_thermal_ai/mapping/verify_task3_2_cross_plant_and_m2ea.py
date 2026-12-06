#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đầu việc 3.2 (Mở rộng Đa Trang trại & Đa Cảm biến — 4 Nhà máy Ninh Thuận):
1. Kiểm nghiệm chéo không hiệu chuẩn lại (Zero-shot Cross-Plant) bộ ma trận `zh20t_dual_sensor_h`
   (hiệu chuẩn từ Thuận Nam 19) sang:
   - Thuận Nam Đức Long (TNDL — DJI_ZH20T, 34–35m)
   - Thiên Tân 1.2 (TT12 — DJI_ZH20T, 39m)
2. Hiệu chuẩn và kiểm thử profile riêng `m2ea_dual_sensor_h` (DATA_CONTRACT.md Mục 2.1)
   cho nhà máy BIM 2 (DJI_M2EA — RGB 8000x6000 <-> Thermal 640x512, độ cao 20m & 30m).

Chạy từ thư mục gốc repo:
    python modules/module2_uav_thermal_ai/mapping/verify_task3_2_cross_plant_and_m2ea.py
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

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
    CAMERA_OPTICAL_SPECS,
    ZH20T_THERMAL_SIZE,
    DualSensorAligner,
    build_optical_prior_homography,
    calibrate_homography_from_correspondences,
    extract_pair_intershutter_displacement_m,
    extract_xmp_altitude_and_dewarp,
    imread_unicode,
)
from modules.module2_uav_thermal_ai.mapping.verify_task3_2_dual_sensor_align import (
    ARTIFACT_DIR,
    FIGURES_DIR,
    IOU_THRESHOLD,
    METRICS_DIR,
    THERMAL_SPLIT_DIR,
    WEIGHTS_AI2A,
    detect_rgb_panels_ai2a,
    load_thermal_gt_obbs,
    summarize_matches,
)

RAW_BASE = REPO_ROOT / "data" / "raw" / "Dataset gốc"
M2EA_RGB_SIZE = tuple(CAMERA_OPTICAL_SPECS["DJI_M2EA"]["rgb_size"])  # (8000, 6000)


def index_zh20t_plant_pairs(plant_folder: Path) -> Dict[str, Tuple[Path, Path, str]]:
    """Lập chỉ mục cặp (_W.JPG, _T.JPG) cho các nhà máy dùng DJI_ZH20T (cùng số thứ tự 4 chữ số)."""
    idx: Dict[str, Tuple[Path, Path, str]] = {}
    for d in sorted(plant_folder.iterdir()):
        if not d.is_dir():
            continue
        ws: Dict[str, Path] = {}
        for p in d.glob("*_W.JPG"):
            m = re.search(r"_(\d{4})_W\.JPG$", p.name, re.I)
            if m:
                ws[m.group(1)] = p
        for p in d.glob("*_T.JPG"):
            m = re.search(r"_(\d{4})_T\.JPG$", p.name, re.I)
            if m and m.group(1) in ws:
                idx[p.name.lower()] = (ws[m.group(1)], p, d.name)
    return idx


def _m2ea_pair_cost(wp: Path, tp: Path) -> float:
    """Chi phí ghép cặp (càng nhỏ càng đúng cặp): kết hợp chênh góc GimbalYaw và khoảng cách GPS."""
    xw = extract_xmp_altitude_and_dewarp(wp)
    xt = extract_xmp_altitude_and_dewarp(tp)
    yaw_w, yaw_t = xw.get("gimbal_yaw_deg"), xt.get("gimbal_yaw_deg")
    lat_w, lon_w = xw.get("gps_lat"), xw.get("gps_lon")
    lat_t, lon_t = xt.get("gps_lat"), xt.get("gps_lon")
    cost = 0.0
    if yaw_w is not None and yaw_t is not None:
        dyaw = abs(yaw_w - yaw_t)
        dyaw = min(dyaw, 360.0 - dyaw)
        cost += dyaw * 5.0  # Phạt nặng nếu khác góc yaw (lượt chụp khác)
    if None not in (lat_w, lon_w, lat_t, lon_t):
        dn = (lat_w - lat_t) * 111320.0
        de = (lon_w - lon_t) * 111320.0 * math.cos(math.radians(lat_w))
        cost += math.hypot(dn, de)
    return cost


def index_m2ea_bim2_pairs(bim2_folder: Path) -> Dict[Tuple[str, str], Tuple[Path, Path, str]]:
    """
    Lập chỉ mục cặp (_W.JPG, _T.JPG) cho DJI Mavic 2 Enterprise Advanced (BIM2)
    theo khóa `(alt_bucket, filename_lower)` và chọn ứng viên `_W.JPG` liền kề (`n-1` hoặc `n+1`)
    có sai lệch XMP (GimbalYaw + GPS) nhỏ nhất (khắc phục ảnh mồ côi đầu thư mục `20M`).
    """
    idx: Dict[Tuple[str, str], Tuple[Path, Path, str]] = {}
    for d in sorted(bim2_folder.iterdir()):
        if not d.is_dir():
            continue
        alt_bucket = "20M" if "20M" in d.name.upper() else "SGD3"
        ws_by_num: Dict[int, Path] = {}
        ts_by_num: Dict[int, Path] = {}
        for p in d.glob("*_W.JPG"):
            m = re.search(r"_(\d{4})_W\.JPG$", p.name, re.I)
            if m:
                ws_by_num[int(m.group(1))] = p
        for p in d.glob("*_T.JPG"):
            m = re.search(r"_(\d{4})_T\.JPG$", p.name, re.I)
            if m:
                ts_by_num[int(m.group(1))] = p

        # Xác định chiều chuẩn (+1 hay -1) của cả thư mục bằng 10 cặp mẫu đầu dựa trên chi phí XMP
        sample_ns = sorted(ts_by_num.keys())[2:12]
        cost_minus, cost_plus = [], []
        for n in sample_ns:
            tp = ts_by_num[n]
            if (n - 1) in ws_by_num:
                cost_minus.append(_m2ea_pair_cost(ws_by_num[n - 1], tp))
            if (n + 1) in ws_by_num:
                cost_plus.append(_m2ea_pair_cost(ws_by_num[n + 1], tp))
        med_m = float(np.median(cost_minus)) if cost_minus else 1e9
        med_p = float(np.median(cost_plus)) if cost_plus else 1e9
        delta = -1 if med_m <= med_p else 1

        for n, tp in ts_by_num.items():
            cands = []
            if (n + delta) in ws_by_num:
                cands.append(ws_by_num[n + delta])
            if (n - delta) in ws_by_num:
                cands.append(ws_by_num[n - delta])
            if not cands:
                continue
            wp = cands[0] if len(cands) == 1 else min(cands, key=lambda w: _m2ea_pair_cost(w, tp))
            idx[(alt_bucket, tp.name.lower())] = (wp, tp, d.name)
    return idx


def collect_plant_split_items(
    prefix: str,
    alt_tag: str,
    splits: List[str],
    raw_idx: Dict[Any, Tuple[Path, Path, str]],
    max_items: int = 45,
) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for sp in splits:
        img_dir = THERMAL_SPLIT_DIR / sp / "images"
        lbl_dir = THERMAL_SPLIT_DIR / sp / "labels"
        for p in sorted(img_dir.glob(f"{prefix}__{alt_tag}__*")):
            parts = p.name.split("__", 2)
            orig_t = parts[2].lower() if len(parts) == 3 else p.name.lower()
            key = (alt_tag, orig_t) if (alt_tag, orig_t) in raw_idx else orig_t
            if key not in raw_idx:
                continue
            t_boxes, t_classes = load_thermal_gt_obbs(lbl_dir / f"{p.stem}.txt", *ZH20T_THERMAL_SIZE)
            if len(t_boxes) == 0:
                continue
            wp, tp, folder_name = raw_idx[key]
            xmp = extract_xmp_altitude_and_dewarp(wp)
            pitch = xmp.get("gimbal_pitch_deg")
            if pitch is not None and abs(pitch + 90.0) > 12.0:
                continue
            d_along_m, d_cross_m = extract_pair_intershutter_displacement_m(wp, tp)
            items.append(
                {
                    "split": sp,
                    "prefix": prefix,
                    "alt_tag": alt_tag,
                    "folder_name": folder_name,
                    "rgb_path": wp,
                    "thermal_path": tp,
                    "thermal_gt_boxes_px": t_boxes,
                    "thermal_gt_classes": t_classes,
                    "recorded_agl_m": xmp.get("recorded_agl_m") or 35.0,
                    "d_along_m": d_along_m,
                    "d_cross_m": d_cross_m,
                }
            )
    if len(items) > max_items:
        idxs = np.linspace(0, len(items) - 1, max_items, dtype=int)
        items = [items[int(i)] for i in idxs]
    return items


def render_cross_plant_overlay(
    vis_items: List[Dict[str, Any]],
    out_path: Path,
) -> None:
    """Vẽ lưới 2x2 kiểm chứng trực quan ghép cặp RGB–Nhiệt trên cả 3 nhà máy mở rộng (TNDL, TT12, BIM2 30m & 20m)."""
    n = len(vis_items)
    if n == 0:
        return
    cols = 2
    rows = (n + 1) // 2
    fig, axes = plt.subplots(rows, cols, figsize=(15.5, 6.0 * rows), dpi=150)
    axes_flat = np.array(axes).reshape(-1)

    for ax_idx, entry in enumerate(vis_items):
        ax = axes_flat[ax_idx]
        iw = imread_unicode(entry["rgb_path"])
        it = imread_unicode(entry["thermal_path"])
        h_img, w_img = iw.shape[:2]
        H = entry["H_mat"]
        matches = entry["matches"]
        r_polys = entry["rgb_panels_px"]

        warped = cv2.warpPerspective(it, H, (w_img, h_img))
        mask = (warped.sum(axis=2) > 0)[..., None]
        vis = np.where(mask, (0.68 * iw + 0.32 * warped).astype(np.uint8), iw)

        lw_panel = max(2, int(round(2 * w_img / 4056.0)))
        lw_fault = max(4, int(round(4 * w_img / 4056.0)))
        for p in r_polys:
            cv2.polylines(vis, [p.astype(np.int32)], True, (0, 210, 0), lw_panel)
        for m in matches:
            proj = np.array(m.projected_rgb_corners_px, dtype=np.int32)
            col = (0, 255, 255) if m.is_matched else (0, 0, 255)
            cv2.polylines(vis, [proj], True, col, lw_fault)
            if m.is_matched and m.matched_rgb_panel_corners_px is not None:
                mp = np.array(m.matched_rgb_panel_corners_px, dtype=np.int32)
                cv2.polylines(vis, [mp], True, (255, 255, 0), lw_fault)

        # Cắt vùng bao quanh FOV nhiệt
        ys, xs = np.where(warped.sum(axis=2) > 0)
        if len(xs) > 0:
            pad_x, pad_y = int(0.08 * w_img), int(0.08 * h_img)
            x0, x1 = max(0, int(xs.min()) - pad_x), min(w_img, int(xs.max()) + pad_x)
            y0, y1 = max(0, int(ys.min()) - pad_y), min(h_img, int(ys.max()) + pad_y)
            crop = vis[y0:y1, x0:x1]
        else:
            crop = vis

        crop_rgb = cv2.cvtColor(cv2.resize(crop, (900, 720)), cv2.COLOR_BGR2RGB)
        n_ok = sum(1 for m in matches if m.is_matched)
        mean_iou = float(np.mean([m.skew_iou for m in matches])) if matches else 0.0
        ax.imshow(crop_rgb)
        ax.set_title(
            f"{entry['label']}\nKhớp: {n_ok}/{len(matches)} | Mean Skew-IoU = {mean_iou:.3f} | AGL={entry['recorded_agl_m']:.1f}m",
            fontsize=10.0,
            fontweight="bold",
        )
        ax.axis("off")

    for j in range(n, len(axes_flat)):
        axes_flat[j].axis("off")

    fig.suptitle(
        "Kiểm chứng Đa Trang trại & Đa Cảm biến (Zero-shot ZH20T: TNDL, TT12 + Hiệu chuẩn M2EA: BIM2)",
        fontsize=12.5,
        fontweight="bold",
        y=1.01,
    )
    plt.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", dpi=150)
    plt.close(fig)


def main() -> None:
    t0 = time.perf_counter()
    print("=" * 84)
    print("MỞ RỘNG ĐẦU VIỆC 3.2: KIỂM NGHIỆM CHÉO ĐA TRANG TRẠI (TNDL, TT12) & M2EA (BIM2)")
    print("=" * 84)

    zh20t_aligner = DualSensorAligner.from_json(ARTIFACT_DIR / "zh20t_dual_sensor_homography.json", iou_threshold=IOU_THRESHOLD)
    model_2a = YOLO(str(WEIGHTS_AI2A))

    tndl_idx = index_zh20t_plant_pairs(RAW_BASE / "Thuận Nam Đức Long")
    tt12_idx = index_zh20t_plant_pairs(RAW_BASE / "Thiên Tân")
    bim2_idx = index_m2ea_bim2_pairs(RAW_BASE / "BIM2")
    print(f"[1/4] Chỉ mục cặp ảnh: TNDL={len(tndl_idx)}, TT12={len(tt12_idx)}, BIM2(M2EA)={len(bim2_idx)}.")

    results_rows: List[Dict[str, Any]] = []
    vis_entries: List[Dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # PHẦN A: ZERO-SHOT CROSS-PLANT CHO ZH20T (TNDL 34-35m & TT12 39m)
    # -------------------------------------------------------------------------
    print("\n[2/4] Kiểm nghiệm chéo Zero-shot bộ ma trận ZH20T (từ TN19) sang TNDL & TT12...")
    for plant_code, prefix, alt_tag, splits, raw_idx, label, ai2a_conf in [
        ("TNDL", "ThuanNamDucLong", "GSD3", ["train", "valid", "test"], tndl_idx, "TNDL (Zero-shot ZH20T -> 35M)", 0.35),
        ("TT12", "ThienTan", "GSD3", ["valid", "test"], tt12_idx, "TT12 (Zero-shot ZH20T -> Interp 1/h 35M-42M)", 0.25),
    ]:
        items = collect_plant_split_items(prefix, alt_tag, splits, raw_idx, max_items=25)
        all_ms = []
        total_f = 0
        best_vis = None
        for it in items:
            r_polys, r_confs = detect_rgb_panels_ai2a(model_2a, it["rgb_path"], conf=ai2a_conf)
            t_boxes = it["thermal_gt_boxes_px"]
            t_cls = it["thermal_gt_classes"]
            total_f += len(t_boxes)
            ms = zh20t_aligner.align_faults_to_rgb_panels(
                t_boxes,
                t_cls,
                [1.0] * len(t_boxes),
                r_polys,
                r_confs,
                recorded_agl_m=it["recorded_agl_m"],
                d_along_m=it["d_along_m"],
                dewarp_applied_in_camera=True,
            )
            all_ms.extend(ms)
            if best_vis is None or len(t_boxes) > len(best_vis["matches"]):
                band, H_used, _ = zh20t_aligner.get_homography(
                    recorded_agl_m=it["recorded_agl_m"], d_along_m=it["d_along_m"]
                )
                best_vis = {
                    "label": f"{plant_code} — Zero-shot ZH20T (chọn tầng {band})",
                    "rgb_path": it["rgb_path"],
                    "thermal_path": it["thermal_path"],
                    "H_mat": H_used,
                    "matches": ms,
                    "rgb_panels_px": r_polys,
                    "recorded_agl_m": it["recorded_agl_m"],
                }

        s = summarize_matches(all_ms, total_f)
        row = {
            "plant_code": plant_code,
            "camera_model": "DJI_ZH20T",
            "eval_mode": "Zero-shot (Calibrated on TN19)",
            "altitude_desc": f"~{np.median([x['recorded_agl_m'] for x in items]):.1f}m" if items else "N/A",
            "n_pairs": len(items),
            **s,
        }
        results_rows.append(row)
        if best_vis:
            vis_entries.append(best_vis)
        print(
            f"  -> {label}: pairs={len(items)} | Match={s['match_rate_pct']:.2f}% ({s['n_matched']}/{s['n_faults']}) "
            f"| Mean Skew-IoU={s['mean_skew_iou']:.4f} | RMSE={s['centroid_err_rmse_cm']:.2f} cm"
        )

    # -------------------------------------------------------------------------
    # PHẦN B: HIỆU CHUẨN & ĐÁNH GIÁ PROFILE RIÊNG `m2ea_dual_sensor_h` CHO BIM 2
    # -------------------------------------------------------------------------
    print("\n[3/4] Hiệu chuẩn profile `m2ea_dual_sensor_h` cho BIM 2 (DJI_M2EA 8000x6000) trên tập TRAIN...")
    bim2_train = collect_plant_split_items("BIM2", "SGD3", ["train"], bim2_idx, max_items=45)
    calib_recs = []
    for it in bim2_train:
        r_polys, r_confs = detect_rgb_panels_ai2a(model_2a, it["rgb_path"], conf=0.35)
        if len(r_polys) == 0:
            continue
        calib_recs.append(
            {
                "thermal_boxes_px": it["thermal_gt_boxes_px"],
                "rgb_panels_px": r_polys,
                "rgb_confs": r_confs,
                "d_along_m": it["d_along_m"],
                "recorded_agl_m": it["recorded_agl_m"],
            }
        )

    prof_30m = calibrate_homography_from_correspondences(
        calib_recs,
        altitude_band="30M",
        init_H=build_optical_prior_homography(camera_model="DJI_M2EA"),
        n_iterations=4,
        ransac_reproj_threshold_px=10.0,
        camera_model="DJI_M2EA",
        rgb_size=M2EA_RGB_SIZE,
        thermal_size=ZH20T_THERMAL_SIZE,
        fit_motion_beta=True,
    )
    print(
        f"  -> BIM2 M2EA 30M (train): pairs={prof_30m.n_calibration_pairs} "
        f"| inliers={prof_30m.n_ransac_inliers}/{prof_30m.n_corner_correspondences} "
        f"| RMSE={prof_30m.reprojection_rmse_px:.2f}px (trên 8000x6000) "
        f"| beta={prof_30m.motion_beta_along:+.3f} "
        f"| scale=({prof_30m.effective_scale_x:.4f}, {prof_30m.effective_scale_y:.4f}) "
        f"| center=({prof_30m.thermal_center_in_rgb[0]:.1f}, {prof_30m.thermal_center_in_rgb[1]:.1f})"
    )

    m2ea_aligner = DualSensorAligner(profiles={"30M": prof_30m}, camera_model="DJI_M2EA", iou_threshold=IOU_THRESHOLD)
    m2ea_meta = {
        "calibration_split": "DatasetThermal_15m_split/train (BIM2__SGD3, strictly isolated from test)",
        "plant_code": "BIM2",
        "note": "BIM2__20M chỉ có trong tập test (11 ảnh) -> đánh giá Zero-shot từ profile M2EA 30M.",
    }
    m2ea_aligner.to_json(ARTIFACT_DIR / "m2ea_dual_sensor_homography.json", metadata=m2ea_meta)
    m2ea_aligner.to_json(METRICS_DIR / "m2ea_dual_sensor_homography.json", metadata=m2ea_meta)

    # Đánh giá trên tập TEST cách ly 15m của BIM2 (30M và 20M)
    for alt_tag, alt_label, eval_mode in [
        ("SGD3", "~30.0m", "Calibrated M2EA (Train -> Test 15m)"),
        ("20M", "~20.1m", "Zero-shot Altitude (30M -> 20M Test)"),
    ]:
        test_items = collect_plant_split_items("BIM2", alt_tag, ["test"], bim2_idx, max_items=25)
        all_ms = []
        total_f = 0
        best_vis = None
        for it in test_items:
            r_polys, r_confs = detect_rgb_panels_ai2a(model_2a, it["rgb_path"], conf=0.35)
            t_boxes = it["thermal_gt_boxes_px"]
            t_cls = it["thermal_gt_classes"]
            total_f += len(t_boxes)
            ms = m2ea_aligner.align_faults_to_rgb_panels(
                t_boxes,
                t_cls,
                [1.0] * len(t_boxes),
                r_polys,
                r_confs,
                altitude_band="30M",
                recorded_agl_m=it["recorded_agl_m"],
                d_along_m=it["d_along_m"],
                rgb_size=M2EA_RGB_SIZE,
                dewarp_applied_in_camera=True,
            )
            all_ms.extend(ms)
            if best_vis is None or len(t_boxes) > len(best_vis["matches"]):
                _, H_used, _ = m2ea_aligner.get_homography(
                    altitude_band="30M", recorded_agl_m=it["recorded_agl_m"], d_along_m=it["d_along_m"]
                )
                best_vis = {
                    "label": f"BIM2 ({alt_label}) — Profile M2EA (8000x6000)",
                    "rgb_path": it["rgb_path"],
                    "thermal_path": it["thermal_path"],
                    "H_mat": H_used,
                    "matches": ms,
                    "rgb_panels_px": r_polys,
                    "recorded_agl_m": it["recorded_agl_m"],
                }

        s = summarize_matches(all_ms, total_f)
        results_rows.append(
            {
                "plant_code": "BIM2",
                "camera_model": "DJI_M2EA",
                "eval_mode": eval_mode,
                "altitude_desc": alt_label,
                "n_pairs": len(test_items),
                **s,
            }
        )
        if best_vis:
            vis_entries.append(best_vis)
        print(
            f"  -> BIM2 {alt_tag} TEST: pairs={len(test_items)} | Match={s['match_rate_pct']:.2f}% ({s['n_matched']}/{s['n_faults']}) "
            f"| Mean Skew-IoU={s['mean_skew_iou']:.4f} | RMSE={s['centroid_err_rmse_cm']:.2f} cm"
        )

    # -------------------------------------------------------------------------
    # PHẦN C: XUẤT CSV, JSON VÀ HÌNH MINH HỌA 4 NHÀ MÁY
    # -------------------------------------------------------------------------
    print("\n[4/4] Xuất bảng tổng hợp đa trang trại & hình kiểm chứng trực quan...")
    out_csv = METRICS_DIR / "task3_2_cross_plant_4plants.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results_rows[0].keys()))
        writer.writeheader()
        writer.writerows(results_rows)

    render_cross_plant_overlay(vis_entries, FIGURES_DIR / "cross_plant_4plants_overlay.png")

    ver_cross = {
        "task": "Task 3.2 Extension - Cross-Plant (TNDL, TT12) & Multi-Camera M2EA (BIM2)",
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "m2ea_profile_saved": str((ARTIFACT_DIR / "m2ea_dual_sensor_homography.json").relative_to(REPO_ROOT)),
        "results": results_rows,
    }
    (METRICS_DIR / "verification_cross_plant_task3_2.json").write_text(
        json.dumps(ver_cross, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Hoàn tất mở rộng 4 nhà máy trong {ver_cross['elapsed_sec']}s.")


if __name__ == "__main__":
    main()
