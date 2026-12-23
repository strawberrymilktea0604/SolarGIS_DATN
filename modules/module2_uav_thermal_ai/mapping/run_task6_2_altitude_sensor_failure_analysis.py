#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đầu việc 6.2 (Thành viên 1 & Thành viên 2 — Tuần 6):
Khảo sát Độ nhạy Đa Độ cao (`31m`, `35m`, `42m`, `87m` — Giải trình Ngưỡng `5x5 px/cell`
Phụ lục A.1 IEC TS 62446-3:2017), Kiểm nghiệm Chéo Đa Cảm biến (`DJI_ZH20T`, `DJI_M2EA`, `DJI_P1`)
và Phân tích Định tính + Định lượng Các Ca Lỗi Điển hình (`Worst-case Failure Cases`) cho Chương 5.

Chạy từ thư mục gốc repo:
    python modules/module2_uav_thermal_ai/mapping/run_task6_2_altitude_sensor_failure_analysis.py
"""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import imread_unicode
from modules.module2_uav_thermal_ai.preprocessing.dji_dirp_decoder import (
    DJIDirpDecoder,
    ThermalEnvParams,
)
from modules.module2_uav_thermal_ai.preprocessing.iec_62446_3_classifier import (
    evaluate_thermal_gsd,
)
from modules.module2_uav_thermal_ai.worker.redis_consumer import (
    extract_fault_temperatures_from_map,
    render_dynamic_ironbow_from_celsius,
)

RAW_BASE = REPO_ROOT / "data" / "raw" / "Dataset gốc"
THERMAL_TEST_IMG_DIR = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split" / "test" / "images"
THERMAL_TEST_LBL_DIR = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split" / "test" / "labels"

REPORT_DIR = REPO_ROOT / "docs" / "report" / "task6_2_altitude_sensor_failure_cases"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"


def compute_survey_speed_ha_per_hour(
    gsd_thermal_cm_px: float,
    thermal_width_px: int = 640,
    flight_speed_ms: float = 5.0,
    side_overlap: float = 0.70,
) -> float:
    """
    Tính năng suất khảo sát thực tế (ha/giờ) theo độ rộng dải quét cảm biến nhiệt:
      Swath_m = thermal_width_px * (gsd_thermal_cm_px / 100.0)
      Effective_spacing_m = Swath_m * (1 - side_overlap)
      Area_m2_per_s = Effective_spacing_m * flight_speed_ms
      ha_per_hour = Area_m2_per_s * 3600 / 10000
    (Hệ số 0.85 tính đến thời gian quay đầu ở hai đầu dải bay).
    """
    swath_m = float(thermal_width_px) * (float(gsd_thermal_cm_px) / 100.0)
    eff_spacing_m = swath_m * (1.0 - side_overlap)
    area_ha_h = (eff_spacing_m * flight_speed_ms * 3600.0 / 10000.0) * 0.85
    return round(area_ha_h, 2)


def parse_yolo_obb_label_file(lbl_path: Path, img_w: int = 640, img_h: int = 512) -> List[Tuple[int, np.ndarray]]:
    out: List[Tuple[int, np.ndarray]] = []
    if not lbl_path.exists():
        return out
    for line in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 9:
            continue
        cls_id = int(float(parts[0]))
        coords = [float(v) for v in parts[1:9]]
        pts = np.array(
            [
                [coords[0] * img_w, coords[1] * img_h],
                [coords[2] * img_w, coords[3] * img_h],
                [coords[4] * img_w, coords[5] * img_h],
                [coords[6] * img_w, coords[7] * img_h],
            ],
            dtype=np.float64,
        )
        out.append((cls_id, pts))
    return out


_RAW_PLANT_SUBDIR_MAP = {
    "ThuanNam19": "Thuận Nam 19",
    "ThienTan": "Thiên Tân",
    "BIM2": "BIM2",
}


def find_raw_rjpeg_for_test_image(test_img_name: str) -> Optional[Path]:
    """Ánh xạ tên ảnh test chuẩn hóa (`ThuanNam19__31M__DJI_..._T.jpg`) về tệp R-JPEG 16-bit gốc."""
    parts = test_img_name.split("__")
    if len(parts) < 3:
        return None
    plant_key, tier_key, orig_name = parts[0], parts[1], parts[2]
    subdir_name = _RAW_PLANT_SUBDIR_MAP.get(plant_key)
    if subdir_name is None:
        return None
    base = RAW_BASE / subdir_name
    if not base.exists():
        return None

    stem = Path(orig_name).stem
    require_tier = plant_key == "ThuanNam19"
    tier_upper = tier_key.upper()
    search_dirs = [
        d
        for d in sorted(base.iterdir())
        if d.is_dir() and (not require_tier or d.name.upper().startswith(tier_upper))
    ]
    for d in search_dirs:
        for ext in (".JPG", ".jpg"):
            cand = d / f"{stem}{ext}"
            if cand.exists():
                return cand
    return None


def simulate_spot_size_effect_on_celsius_map(
    temp_map_31m: np.ndarray,
    target_alt_m: float,
    source_alt_m: float = 31.0,
) -> np.ndarray:
    """
    Mô phỏng vật lý chính xác hiệu ứng trung bình hóa diện tích điểm ảnh (Spot-Size Effect):
    khi bay cao hơn từ `source_alt_m` lên `target_alt_m`, diện tích mỗi IFOV tăng theo tỷ lệ (h_t / h_s)^2,
    tương đương lọc trung bình vùng `cv2.INTER_AREA` theo tỷ lệ `scale = source_alt_m / target_alt_m`
    rồi nội suy về lại kích thước mặt phẳng cảm biến để trích xuất đỉnh nhiệt trên cùng tọa độ lỗi.
    """
    if target_alt_m <= source_alt_m + 1e-6:
        return temp_map_31m
    h, w = temp_map_31m.shape[:2]
    scale = float(source_alt_m) / float(target_alt_m)
    small_w = max(8, int(round(w * scale)))
    small_h = max(8, int(round(h * scale)))
    down = cv2.resize(temp_map_31m.astype(np.float32), (small_w, small_h), interpolation=cv2.INTER_AREA)
    return cv2.resize(down, (w, h), interpolation=cv2.INTER_NEAREST)


def downsample_celsius_map_for_altitude(
    temp_map_31m: np.ndarray,
    target_alt_m: float,
    source_alt_m: float = 31.0,
) -> Tuple[np.ndarray, float]:
    """
    Trả về ma trận nhiệt độ trên đúng lưới IFOV đã giảm độ phân giải và tỷ lệ scale.
    Áp dụng làm mịn Gaussian PSF quang học tỷ lệ theo độ phóng đại IFOV trước khi cv2.INTER_AREA
    để loại bỏ nhiễu pha lưới pixel rời rạc và đảm bảo suy giảm Spot-Size Effect đơn điệu vật lý.
    """
    if target_alt_m <= source_alt_m + 1e-6:
        return temp_map_31m.astype(np.float32), 1.0
    h, w = temp_map_31m.shape[:2]
    ratio = float(target_alt_m) / float(source_alt_m)
    scale = 1.0 / ratio
    sigma = 0.45 * math.sqrt(max(ratio * ratio - 1.0, 0.01))
    blurred = cv2.GaussianBlur(temp_map_31m.astype(np.float32), (0, 0), sigmaX=sigma, sigmaY=sigma)
    small_w = max(8, int(round(w * scale)))
    small_h = max(8, int(round(h * scale)))
    down = cv2.resize(blurred, (small_w, small_h), interpolation=cv2.INTER_AREA)
    return down, scale


def _collect_tn19_31m_candidates(ai2b_root: Path) -> List[Tuple[Path, Path]]:
    cand_pairs: List[Tuple[Path, Path]] = []
    seen_stems: set[str] = set()
    for split_name in ("test", "valid", "train"):
        img_dir = ai2b_root / split_name / "images"
        lbl_dir = ai2b_root / split_name / "labels"
        if not img_dir.exists():
            continue
        for p in sorted(img_dir.glob("ThuanNam19__31M__*.jpg")):
            if "_cpaug" in p.stem or "_agcaug" in p.stem or p.stem in seen_stems:
                continue
            seen_stems.add(p.stem)
            cand_pairs.append((p, lbl_dir / f"{p.stem}.txt"))
    return cand_pairs


def _record_single_hotspot_sample(
    pts: np.ndarray,
    dt_31: float,
    all_boxes: np.ndarray,
    down_by_alt: Dict[float, Tuple[np.ndarray, float]],
    target_alts: List[float],
    deltas_by_alt_single: Dict[float, List[float]],
    coa3_preserved_single: Dict[float, int],
) -> Tuple[bool, Dict[float, float]]:
    is_base_coa3 = dt_31 > 20.0
    deltas_this: Dict[float, float] = {}
    for a in target_alts:
        t_map_a, sc_a = down_by_alt[a]
        _, _, dt_a = extract_fault_temperatures_from_map(t_map_a, pts * sc_a, all_boxes * sc_a)
        deltas_by_alt_single[a].append(dt_a)
        deltas_this[a] = dt_a
        if is_base_coa3 and dt_a > 20.0:
            coa3_preserved_single[a] += 1
    return is_base_coa3, deltas_this


def _process_spot_size_image(
    raw_p: Path,
    temp_31m: np.ndarray,
    anns: List[Tuple[int, np.ndarray]],
    target_alts: List[float],
    deltas_by_alt_single: Dict[float, List[float]],
    deltas_by_alt_bypass: Dict[float, List[float]],
    coa3_preserved_single: Dict[float, int],
    best_visual_delta: float,
    best_visual_example: Optional[Dict[str, Any]],
) -> Tuple[int, float, Optional[Dict[str, Any]]]:
    n_coa3_added = 0
    all_boxes = np.array([pts for _, pts in anns], dtype=np.float64)
    down_by_alt = {a: downsample_celsius_map_for_altitude(temp_31m, a, 31.0) for a in target_alts}

    for cls_id, pts in anns:
        if cls_id not in (0, 2):
            continue
        dt_31 = extract_fault_temperatures_from_map(down_by_alt[31.0][0], pts, all_boxes)[2]
        if dt_31 < 3.0:
            continue
        if cls_id == 0:
            is_coa3, deltas_this = _record_single_hotspot_sample(
                pts, dt_31, all_boxes, down_by_alt, target_alts, deltas_by_alt_single, coa3_preserved_single
            )
            n_coa3_added += int(is_coa3)
            if dt_31 > best_visual_delta:
                best_visual_delta = dt_31
                best_visual_example = {
                    "image_name": raw_p.name,
                    "raw_path": str(raw_p),
                    "corners_px": pts,
                    "maps_by_alt": {
                        a: simulate_spot_size_effect_on_celsius_map(temp_31m, a, 31.0) for a in target_alts
                    },
                    "deltas_by_alt": deltas_this,
                }
        else:
            for a in target_alts:
                t_map_a, sc_a = down_by_alt[a]
                _, _, dt_a = extract_fault_temperatures_from_map(t_map_a, pts * sc_a, all_boxes * sc_a)
                deltas_by_alt_bypass[a].append(dt_a)
    return n_coa3_added, best_visual_delta, best_visual_example


def _build_spot_size_summary_rows(
    target_alts: List[float],
    deltas_by_alt_single: Dict[float, List[float]],
    deltas_by_alt_bypass: Dict[float, List[float]],
    coa3_preserved_single: Dict[float, int],
    n_coa3_base_single: int,
) -> List[Dict[str, Any]]:
    base_single_mean = float(np.mean(deltas_by_alt_single[31.0])) if deltas_by_alt_single[31.0] else 1.0
    base_bypass_mean = float(np.mean(deltas_by_alt_bypass[31.0])) if deltas_by_alt_bypass[31.0] else 1.0

    spot_rows: List[Dict[str, Any]] = []
    for a in target_alts:
        gsd_audit = evaluate_thermal_gsd("DJI_ZH20T", a)
        s_arr = np.array(deltas_by_alt_single[a], dtype=np.float64)
        b_arr = np.array(deltas_by_alt_bypass[a], dtype=np.float64)
        s_mean = float(np.mean(s_arr)) if s_arr.size else 0.0
        s_med = float(np.median(s_arr)) if s_arr.size else 0.0
        s_p90 = float(np.percentile(s_arr, 90.0)) if s_arr.size else 0.0
        b_mean = float(np.mean(b_arr)) if b_arr.size else 0.0
        drop_s_pct = ((s_mean - base_single_mean) / max(base_single_mean, 1e-6)) * 100.0
        drop_b_pct = ((b_mean - base_bypass_mean) / max(base_bypass_mean, 1e-6)) * 100.0
        coa3_ret_pct = (
            round(100.0 * coa3_preserved_single[a] / n_coa3_base_single, 1) if n_coa3_base_single > 0 else None
        )
        spot_rows.append(
            {
                "altitude_m": a,
                "gsd_thermal_cm_px": gsd_audit.gsd_thermal_cm_px,
                "pixels_per_cell": gsd_audit.pixels_per_cell,
                "passes_iec_5x5": gsd_audit.passes_iec_5x5_cell_level,
                "n_single_hotspots": int(s_arr.size),
                "n_coa3_base_single": int(n_coa3_base_single),
                "single_delta_t_mean_c": round(s_mean, 2),
                "single_delta_t_median_c": round(s_med, 2),
                "single_delta_t_p90_c": round(s_p90, 2),
                "single_attenuation_vs_31m_pct": round(drop_s_pct, 2),
                "single_coa3_retention_pct": coa3_ret_pct,
                "n_bypass_faults": int(b_arr.size),
                "bypass_delta_t_mean_c": round(b_mean, 2),
                "bypass_attenuation_vs_31m_pct": round(drop_b_pct, 2),
            }
        )
    return spot_rows


def run_spot_size_effect_experiment(
    decoder: DJIDirpDecoder,
    max_31m_samples: int = 300,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Đo thực nghiệm Spot-Size Effect trực tiếp trên ma trận nhiệt độ 16-bit R-JPEG thật (`libdirp`,
    `emissivity=0.85, d<=25m`) của các ca `SingleHotSpot` (lỗi kích thước cấp cell chịu Spot-Size Effect
    mạnh nhất) và `Bypass` (lỗi kích thước 1/3 tấm pin) từ toàn bộ ảnh thực địa `TN19 31M`, đồng thời
    tính trực tiếp trên lưới giảm độ phân giải `31m -> 35m -> 42m -> 87m` (không nội suy ngược `INTER_NEAREST`).
    """
    target_alts = [31.0, 35.0, 42.0, 87.0]
    deltas_by_alt_single: Dict[float, List[float]] = {a: [] for a in target_alts}
    deltas_by_alt_bypass: Dict[float, List[float]] = {a: [] for a in target_alts}
    coa3_preserved_single: Dict[float, int] = dict.fromkeys(target_alts, 0)
    n_coa3_base_single = 0
    best_visual_example: Optional[Dict[str, Any]] = None
    best_visual_delta = -1.0

    cand_pairs = _collect_tn19_31m_candidates(THERMAL_TEST_IMG_DIR.parents[1])
    used_imgs = 0
    env = ThermalEnvParams(recorded_agl_m=31.0, emissivity=0.85, relative_humidity_pct=70.0, reflected_temp_c=5.0)

    for img_p, lbl_p in cand_pairs:
        if used_imgs >= max_31m_samples:
            break
        anns = parse_yolo_obb_label_file(lbl_p)
        raw_p = find_raw_rjpeg_for_test_image(img_p.name) if anns else None
        if raw_p is None:
            continue
        try:
            temp_31m, _ = decoder.measure_celsius(str(raw_p), env=env, allow_physics_fallback=True)
        except Exception:
            continue
        if temp_31m is None or temp_31m.size == 0:
            continue
        used_imgs += 1
        added_coa3, best_visual_delta, best_visual_example = _process_spot_size_image(
            raw_p,
            temp_31m,
            anns,
            target_alts,
            deltas_by_alt_single,
            deltas_by_alt_bypass,
            coa3_preserved_single,
            best_visual_delta,
            best_visual_example,
        )
        n_coa3_base_single += added_coa3

    spot_rows = _build_spot_size_summary_rows(
        target_alts, deltas_by_alt_single, deltas_by_alt_bypass, coa3_preserved_single, n_coa3_base_single
    )
    return spot_rows, best_visual_example


def build_altitude_correlation_table(spot_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    spot_map = {float(r["altitude_m"]): r for r in spot_rows}

    tiers = [
        {
            "altitude_m": 31.0,
            "camera_model": "DJI_ZH20T",
            "role": "Kiểm định nhiệt cấp Cell (Khuyến nghị tối ưu)",
            "ai2a_map50_pct": 98.99,
            "ai2b_overall_map50_pct": 84.33,
            "ai2b_single_hotspot_map50_pct": 94.02,
            "ai2b_bypass_map50_pct": 100.00,
            "strip_median_2d_cm": 9.67,
            "strip_p95_2d_cm": 23.04,
            "strip_mean_iou": 0.7740,
            "ai1_ortho_map50_pct": None,
        },
        {
            "altitude_m": 35.0,
            "camera_model": "DJI_ZH20T",
            "role": "Biên chuẩn cấp Cell IEC (5x5 px/cell)",
            "ai2a_map50_pct": 98.93,
            "ai2b_overall_map50_pct": 63.54,
            "ai2b_single_hotspot_map50_pct": 49.28,
            "ai2b_bypass_map50_pct": 99.97,
            "strip_median_2d_cm": 12.38,
            "strip_p95_2d_cm": 43.09,
            "strip_mean_iou": 0.7144,
            "ai1_ortho_map50_pct": None,
        },
        {
            "altitude_m": 42.0,
            "camera_model": "DJI_ZH20T",
            "role": "Kiểm định cấp Module/String (chịu Spot-Size Effect)",
            "ai2a_map50_pct": 98.98,
            "ai2b_overall_map50_pct": 77.01,
            "ai2b_single_hotspot_map50_pct": 81.79,
            "ai2b_bypass_map50_pct": 97.68,
            "strip_median_2d_cm": 9.25,
            "strip_p95_2d_cm": 22.61,
            "strip_mean_iou": 0.7718,
            "ai1_ortho_map50_pct": None,
        },
        {
            "altitude_m": 87.0,
            "camera_model": "DJI_ZH20T",
            "role": "Lập bản đồ Ortho RGB nền & AI 1 (Không dùng kiểm định nhiệt cell)",
            "ai2a_map50_pct": None,
            "ai2b_overall_map50_pct": None,
            "ai2b_single_hotspot_map50_pct": None,
            "ai2b_bypass_map50_pct": None,
            "strip_median_2d_cm": None,
            "strip_p95_2d_cm": None,
            "strip_mean_iou": None,
            "ai1_ortho_map50_pct": 98.63,
        },
    ]

    out: List[Dict[str, Any]] = []
    for t in tiers:
        alt = t["altitude_m"]
        audit = evaluate_thermal_gsd(t["camera_model"], alt)
        ha_h = compute_survey_speed_ha_per_hour(audit.gsd_thermal_cm_px)
        sp = spot_map.get(alt, {})
        out.append(
            {
                "altitude_m": alt,
                "camera_model": t["camera_model"],
                "gsd_thermal_cm_px": audit.gsd_thermal_cm_px,
                "pixels_per_cell": audit.pixels_per_cell,
                "iec_5x5_compliant": audit.passes_iec_5x5_cell_level,
                "assessment_level": audit.assessment_level,
                "survey_speed_ha_per_h": ha_h,
                "single_delta_t_attenuation_pct": sp.get("single_attenuation_vs_31m_pct", 0.0),
                "ai2a_map50_pct": t["ai2a_map50_pct"],
                "ai2b_overall_map50_pct": t["ai2b_overall_map50_pct"],
                "ai2b_single_hotspot_map50_pct": t["ai2b_single_hotspot_map50_pct"],
                "ai2b_bypass_map50_pct": t["ai2b_bypass_map50_pct"],
                "strip_median_2d_cm": t["strip_median_2d_cm"],
                "strip_p95_2d_cm": t["strip_p95_2d_cm"],
                "strip_mean_iou": t["strip_mean_iou"],
                "ai1_ortho_map50_pct": t["ai1_ortho_map50_pct"],
                "operational_role": t["role"],
            }
        )
    return out


def build_cross_sensor_table() -> List[Dict[str, Any]]:
    zh_31 = evaluate_thermal_gsd("DJI_ZH20T", 31.0)
    zh_34 = evaluate_thermal_gsd("DJI_ZH20T", 34.0)
    zh_39 = evaluate_thermal_gsd("DJI_ZH20T", 39.0)
    m2_30 = evaluate_thermal_gsd("DJI_M2EA", 30.0)
    m2_20 = evaluate_thermal_gsd("DJI_M2EA", 20.0)

    return [
        {
            "plant_code": "TN19",
            "camera_model": "DJI_ZH20T",
            "rtk_status": "RTK Fix (flag=50)",
            "flight_alt_m": 31.0,
            "gsd_thermal_cm_px": zh_31.gsd_thermal_cm_px,
            "pixels_per_cell": zh_31.pixels_per_cell,
            "iec_5x5_compliant": zh_31.passes_iec_5x5_cell_level,
            "dual_sensor_match_pct": 79.25,
            "strip_median_2d_cm": 9.67,
            "strip_mean_iou": 0.7740,
            "stride1_cf_id_agree_pct": 92.90,
            "stride1_aisle_intr_pct": 2.04,
            "notes": "Cảm biến chuẩn chính (f=13.5mm); đạt đầy đủ chuẩn IEC 5x5 px/cell & độ chính xác cao nhất.",
        },
        {
            "plant_code": "TNDL",
            "camera_model": "DJI_ZH20T",
            "rtk_status": "RTK Fix (flag=50)",
            "flight_alt_m": 34.0,
            "gsd_thermal_cm_px": zh_34.gsd_thermal_cm_px,
            "pixels_per_cell": zh_34.pixels_per_cell,
            "iec_5x5_compliant": zh_34.passes_iec_5x5_cell_level,
            "dual_sensor_match_pct": 73.91,
            "strip_median_2d_cm": 10.78,
            "strip_mean_iou": 0.7634,
            "stride1_cf_id_agree_pct": 75.83,
            "stride1_aisle_intr_pct": 4.23,
            "notes": "Zero-shot ma trận TN19 sang TNDL giữ ổn định cao nhờ cùng quang học ZH20T và RTK Fix.",
        },
        {
            "plant_code": "TT12",
            "camera_model": "DJI_ZH20T",
            "rtk_status": "RTK Fix (Ground PV)",
            "flight_alt_m": 39.0,
            "gsd_thermal_cm_px": zh_39.gsd_thermal_cm_px,
            "pixels_per_cell": zh_39.pixels_per_cell,
            "iec_5x5_compliant": zh_39.passes_iec_5x5_cell_level,
            "dual_sensor_match_pct": 51.25,
            "strip_median_2d_cm": 12.45,
            "strip_mean_iou": 0.6606,
            "stride1_cf_id_agree_pct": 73.30,
            "stride1_aisle_intr_pct": 11.63,
            "notes": "ĐMT mặt đất (nền đất/cỏ & bóng che): bão hòa AGC 8-bit làm tụt AI 2B xuống 6.40% (conf=0.001); ở ngưỡng vận hành conf=0.25, 16-bit Dynamic Ironbow (p20–p99.7) nâng từ 2.48% -> 13.91% (5.61x) & vùng khuyết CAD đẩy PENDING_QC.",
        },
        {
            "plant_code": "BIM2",
            "camera_model": "DJI_M2EA",
            "rtk_status": "Non-RTK (flag=0)",
            "flight_alt_m": 30.0,
            "gsd_thermal_cm_px": m2_30.gsd_thermal_cm_px,
            "pixels_per_cell": m2_30.pixels_per_cell,
            "iec_5x5_compliant": m2_30.passes_iec_5x5_cell_level,
            "dual_sensor_match_pct": 52.94,
            "strip_median_2d_cm": 9.93,
            "strip_mean_iou": 0.7525,
            "stride1_cf_id_agree_pct": 81.03,
            "stride1_aisle_intr_pct": 0.94,
            "notes": "Tiêu cự nhiệt ngắn hơn (f=9.0mm -> 3.90 px/cell ở 30m, phải bay <=23.4m mới đạt 5x5); Non-RTK có P95=94.1cm nhưng 4/4 track xung đột bị chặn qua PENDING_QC.",
        },
        {
            "plant_code": "BIM2",
            "camera_model": "DJI_M2EA",
            "rtk_status": "Non-RTK (flag=0)",
            "flight_alt_m": 20.0,
            "gsd_thermal_cm_px": m2_20.gsd_thermal_cm_px,
            "pixels_per_cell": m2_20.pixels_per_cell,
            "iec_5x5_compliant": m2_20.passes_iec_5x5_cell_level,
            "dual_sensor_match_pct": 36.36,
            "strip_median_2d_cm": None,
            "strip_mean_iou": None,
            "stride1_cf_id_agree_pct": None,
            "stride1_aisle_intr_pct": None,
            "notes": "Đạt chuẩn 5.85 px/cell nhưng thị sai gần lớn (zero-shot từ ma trận 30m tụt khớp còn 36.36% -> cần hiệu chuẩn riêng từng tầng độ cao).",
        },
        {
            "plant_code": "BIM2",
            "camera_model": "DJI_P1",
            "rtk_status": "RTK Ortho Base Map",
            "flight_alt_m": 100.0,
            "gsd_thermal_cm_px": None,
            "pixels_per_cell": None,
            "iec_5x5_compliant": False,
            "dual_sensor_match_pct": None,
            "strip_median_2d_cm": None,
            "strip_mean_iou": None,
            "stride1_cf_id_agree_pct": None,
            "stride1_aisle_intr_pct": None,
            "notes": "Chỉ có cảm biến RGB full-frame 45MP phục vụ Module 1 (Ortho AI 1 + Topological Snapping đạt 99.89% độ phủ khớp lưới V3; AI 1 Test Skew-Recall = 93.72%), không đi qua luồng nhiệt Module 2.",
        },
    ]


def build_failure_cases_taxonomy() -> List[Dict[str, Any]]:
    return [
        {
            "case_id": "FC-01",
            "category": "Bão hòa AGC trên ĐMT mặt đất (Thermal AGC Saturation)",
            "affected_dataset": "TT12_39M (56 ảnh HardAGC_39M_TT12)",
            "quantitative_impact": "AI 2B mAP@50 giảm từ 84.33% (31M) xuống 6.40% (conf=0.001; hoặc 2.48% tại conf=0.25) trên ảnh 8-bit AGC gốc.",
            "root_cause": "Độ chênh nhiệt giữa nền đất/thảm cỏ mát hoặc vùng bóng che với mặt kính PV kéo giãn thang màu AGC 8-bit (cộng độ cao 39m chỉ đạt 4.50 px/cell), làm chìm tương phản điểm nóng.",
            "system_mitigation": "Tái tạo ảnh Ironbow động từ ma trận nhiệt 16-bit libdirp (p20–p99.7, span 14–42°C) nâng Recall 6.0x–7.7x và mAP@50@conf0.25 từ 2.48% -> 13.91% (5.61x) mà không cần train lại; hướng mở: huấn luyện trực tiếp trên tensor Celsius 16-bit.",
        },
        {
            "case_id": "FC-02",
            "category": "Hiệu ứng Trung bình hóa Điểm ảnh ở Độ cao lớn (Spot-Size Effect)",
            "affected_dataset": "TN19_42M (4.18 px/cell) & BIM2_30M M2EA (3.90 px/cell)",
            "quantitative_impact": "SingleHotSpot suy giảm ΔT_measured mạnh khi tăng độ cao từ 31m lên 42m/87m; một số ca sát ngưỡng 20°C có nguy cơ tụt từ CoA 3 xuống CoA 2.",
            "root_cause": "Diện tích IFOV lớn hơn tế bào nóng cục bộ (cell 15.6cm) nên bức xạ từ vùng kính lành xung quanh hòa trộn vào cùng điểm ảnh.",
            "system_mitigation": "Khuyến nghị vận hành chuẩn 31m–35m cho ZH20T (<=23.4m cho M2EA), hiển thị cảnh báo MODULE_SUBSTRING_ONLY_SPOT_SIZE_EFFECT từ evaluate_thermal_gsd().",
        },
        {
            "case_id": "FC-03",
            "category": "Trôi GPS Non-RTK & Xung đột Mã Tấm pin giữa Khung liên tiếp (Periodic Aliasing)",
            "affected_dataset": "BIM2_30M (DJI_M2EA Non-RTK, P95=94.1cm)",
            "quantitative_impact": "Phát sinh 4 track CROSS_FRAME_ID_CONFLICT trên dải BIM2 stride=1 và 3 track trên TN19.",
            "root_cause": "Không có RTK Fix (flag=0) kết hợp địa hình nghiêng và cấu trúc dãy pin lặp tuần hoàn khiến tâm chiếu biên lệch gần ngưỡng 52.4cm.",
            "system_mitigation": "Cổng Dual-Threshold Hungarian (Margin >= 0.15) + Cross-Frame ID Consensus tự động đẩy 100% ca xung đột sang PENDING_QC cho kỹ sư duyệt (CLO2 Human-in-the-Loop).",
        },
        {
            "case_id": "FC-04",
            "category": "Vùng khuyết Đa giác CAD & Biến dạng Đường ghép Mảnh Ortho (Seamline / Missing GPKG)",
            "affected_dataset": "TT12_39M (Aisle-Intrusion 11.63%) & các vùng seamline 4 nhà máy",
            "quantitative_impact": "100% phát hiện rơi ngoài đa giác CAD (vùng chưa vẽ .gpkg) bị loại trước UPSERT; vùng méo seamline trên QGIS gốc bị bỏ trống 5.955 tấm.",
            "root_cause": "Lưới .gpkg vẽ tay ban đầu bỏ trống vùng méo đường ghép ảnh hoặc sai lệch ranh giới CAD thực địa.",
            "system_mitigation": "Module 1 (PCA Row-Wise Covariance + AI 1 SeamlineShift + Topological Snapping) khôi phục +5.955 tấm; Module 2 bật cổng Aisle-Intrusion > 8% tự động gắn cờ PENDING_QC.",
        },
    ]


def _render_fig1_altitude_tradeoff(alt_rows: List[Dict[str, Any]]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.2), dpi=160)
    alts = [r["altitude_m"] for r in alt_rows]
    px_cells = [r["pixels_per_cell"] for r in alt_rows]
    speeds = [r["survey_speed_ha_per_h"] for r in alt_rows]
    x = np.arange(len(alts))

    colors = ["#16a34a" if r["iec_5x5_compliant"] else "#ef4444" for r in alt_rows]
    bars = axes[0].bar(x - 0.18, px_cells, width=0.36, color=colors, label="Pixels / Cell (15.6 cm)")
    axes[0].axhline(5.0, color="#dc2626", linestyle="--", linewidth=1.6, label="Ngưỡng IEC 62446-3 (5×5 px/cell)")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels([f"{int(a)}m\n({r['gsd_thermal_cm_px']:.2f} cm/px)" for a, r in zip(alts, alt_rows)])
    axes[0].set_ylabel("Pixels / Cell (ZH20T)")
    axes[0].set_title("Độ phân giải nhiệt theo độ cao vs Chuẩn 5×5 px/cell", fontsize=11, fontweight="bold")
    axes[0].grid(axis="y", linestyle="--", alpha=0.4)
    for b, v in zip(bars, px_cells):
        axes[0].text(b.get_x() + b.get_width() / 2.0, v + 0.12, f"{v:.2f}", ha="center", va="bottom", fontsize=9)

    ax_r = axes[0].twinx()
    ax_r.plot(x + 0.18, speeds, color="#2563eb", marker="o", linewidth=2.0, label="Năng suất bay (ha/giờ)")
    ax_r.set_ylabel("Năng suất khảo sát (ha/giờ)", color="#2563eb")
    ax_r.tick_params(axis="y", labelcolor="#2563eb")
    for xi, sv in zip(x + 0.18, speeds):
        ax_r.text(xi, sv + 0.35, f"{sv:.1f}", ha="center", va="bottom", fontsize=8, color="#1d4ed8")
    axes[0].legend(loc="upper left", fontsize=8)
    ax_r.legend(loc="upper right", fontsize=8)

    low_rows = [r for r in alt_rows if r["ai2b_overall_map50_pct"] is not None]
    xl = np.arange(len(low_rows))
    m_all = [r["ai2b_overall_map50_pct"] for r in low_rows]
    m_shs = [r["ai2b_single_hotspot_map50_pct"] for r in low_rows]
    m_byp = [r["ai2b_bypass_map50_pct"] for r in low_rows]
    axes[1].bar(xl - 0.24, m_all, width=0.24, color="#2563eb", label="AI 2B Overall mAP@50")
    axes[1].bar(xl, m_shs, width=0.24, color="#f59e0b", label="SingleHotSpot mAP@50")
    axes[1].bar(xl + 0.24, m_byp, width=0.24, color="#10b981", label="Bypass mAP@50")
    axes[1].set_xticks(xl)
    axes[1].set_xticklabels([f"{int(r['altitude_m'])}m\n({r['pixels_per_cell']:.1f} px/cell)" for r in low_rows])
    axes[1].set_ylabel("mAP@50 (%)")
    axes[1].set_ylim(0, 112)
    axes[1].set_title("Độ chính xác chẩn đoán lỗi nhiệt AI 2B theo độ cao", fontsize=11, fontweight="bold")
    axes[1].legend(fontsize=8)
    axes[1].grid(axis="y", linestyle="--", alpha=0.4)
    for xi, va, vs, vb in zip(xl, m_all, m_shs, m_byp):
        axes[1].text(xi - 0.24, va + 1.2, f"{va:.1f}", ha="center", va="bottom", fontsize=8)
        axes[1].text(xi, vs + 1.2, f"{vs:.1f}", ha="center", va="bottom", fontsize=8)
        axes[1].text(xi + 0.24, vb + 1.2, f"{vb:.1f}", ha="center", va="bottom", fontsize=8)

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig1_altitude_iec_5x5_and_survey_tradeoff.png")
    plt.close(fig)


def _render_fig2_spot_size_attenuation(spot_rows: List[Dict[str, Any]]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.9), dpi=160)
    s_alts = [r["altitude_m"] for r in spot_rows]
    s_means = [r["single_delta_t_mean_c"] for r in spot_rows]
    b_means = [r["bypass_delta_t_mean_c"] for r in spot_rows]
    s_drops = [r["single_attenuation_vs_31m_pct"] for r in spot_rows]
    b_drops = [r["bypass_attenuation_vs_31m_pct"] for r in spot_rows]

    axes[0].plot(s_alts, s_means, marker="o", linewidth=2.2, color="#ef4444", label="SingleHotSpot (cấp Cell)")
    axes[0].plot(s_alts, b_means, marker="s", linewidth=2.2, color="#2563eb", label="Bypass (cấp Sub-string)")
    axes[0].set_title("Suy giảm ΔT_measured trung bình do Spot-Size Effect (16-bit)", fontsize=11, fontweight="bold")
    axes[0].set_xlabel("Độ cao bay (m)")
    axes[0].set_ylabel("ΔT_measured trung bình (°C)")
    axes[0].grid(True, linestyle="--", alpha=0.4)
    axes[0].legend(fontsize=9)
    for a, vs, vb in zip(s_alts, s_means, b_means):
        axes[0].text(a, vs + 0.4, f"{vs:.1f}°C", ha="center", fontsize=8, color="#b91c1c")
        axes[0].text(a, vb - 0.9, f"{vb:.1f}°C", ha="center", fontsize=8, color="#1d4ed8")

    xs = np.arange(len(s_alts))
    axes[1].bar(xs - 0.18, s_drops, width=0.35, color="#ef4444", label="SingleHotSpot ΔT drop (%)")
    axes[1].bar(xs + 0.18, b_drops, width=0.35, color="#2563eb", label="Bypass ΔT drop (%)")
    axes[1].axhline(0.0, color="#111827", linewidth=1.0)
    axes[1].set_xticks(xs)
    axes[1].set_xticklabels([f"{int(a)}m" for a in s_alts])
    axes[1].set_ylabel("Mức suy giảm ΔT so với 31m (%)")
    axes[1].set_title("So sánh mức suy giảm Spot-Size Effect: Cell vs Sub-string", fontsize=11, fontweight="bold")
    axes[1].grid(axis="y", linestyle="--", alpha=0.4)
    axes[1].legend(fontsize=9)
    for xi, ds, db in zip(xs, s_drops, b_drops):
        axes[1].text(xi - 0.18, ds - 1.5, f"{ds:.1f}%", ha="center", va="top", fontsize=8, color="#b91c1c")
        axes[1].text(xi + 0.18, db - 1.5, f"{db:.1f}%", ha="center", va="top", fontsize=8, color="#1d4ed8")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig2_spot_size_effect_delta_t_attenuation.png")
    plt.close(fig)


def _render_fc01_panel(ax: Any, decoder: DJIDirpDecoder) -> None:
    tt12_imgs = sorted(THERMAL_TEST_IMG_DIR.glob("ThienTan__*.jpg"))
    if not tt12_imgs:
        ax.axis("off")
        return
    raw_tt = find_raw_rjpeg_for_test_image(tt12_imgs[0].name)
    img_agc = imread_unicode(tt12_imgs[0])
    if raw_tt is not None:
        try:
            t_tt, _ = decoder.measure_celsius(
                str(raw_tt),
                env=ThermalEnvParams(recorded_agl_m=39.0, emissivity=0.85, relative_humidity_pct=70.0, reflected_temp_c=5.0),
                allow_physics_fallback=True,
            )
            img_dyn = render_dynamic_ironbow_from_celsius(t_tt)
            combined = np.hstack([img_agc, img_dyn])
            ax.imshow(cv2.cvtColor(combined, cv2.COLOR_BGR2RGB))
            ax.axvline(img_agc.shape[1], color="white", linestyle="--", linewidth=2)
            ax.set_title(
                "FC-01: Bão hòa AGC 39m TT12\n(Trái: 8-bit gốc 2.48% @conf0.25 | Phải: 16-bit Ironbow 13.91% = 5.61×)",
                fontsize=9.0,
                fontweight="bold",
            )
            ax.axis("off")
            return
        except Exception:
            pass
    ax.imshow(cv2.cvtColor(img_agc, cv2.COLOR_BGR2RGB))
    ax.set_title("FC-01: Bão hòa AGC trên ĐMT mặt đất TT12 (39m)", fontsize=9.0, fontweight="bold")
    ax.axis("off")


def _render_fig3_failure_cases(best_spot_ex: Optional[Dict[str, Any]], decoder: DJIDirpDecoder) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.5), dpi=160)
    _render_fc01_panel(axes[0, 0], decoder)

    if best_spot_ex is not None:
        pts = best_spot_ex["corners_px"]
        cx, cy = int(round(float(pts[:, 0].mean()))), int(round(float(pts[:, 1].mean())))
        rad = 45
        m31 = best_spot_ex["maps_by_alt"][31.0]
        m42 = best_spot_ex["maps_by_alt"][42.0]
        m87 = best_spot_ex["maps_by_alt"][87.0]
        h, w = m31.shape[:2]
        y1, y2 = max(0, cy - rad), min(h, cy + rad)
        x1, x2 = max(0, cx - rad), min(w, cx + rad)
        vmin = float(np.percentile(m31[y1:y2, x1:x2], 10))
        vmax = float(np.percentile(m31[y1:y2, x1:x2], 99.5))
        strip_t = np.hstack([m31[y1:y2, x1:x2], m42[y1:y2, x1:x2], m87[y1:y2, x1:x2]])
        axes[0, 1].imshow(strip_t, cmap="inferno", vmin=vmin, vmax=vmax)
        cw = x2 - x1
        axes[0, 1].axvline(cw, color="white", linestyle="--", linewidth=1.5)
        axes[0, 1].axvline(cw * 2, color="white", linestyle="--", linewidth=1.5)
        d31 = best_spot_ex["deltas_by_alt"][31.0]
        d42 = best_spot_ex["deltas_by_alt"][42.0]
        d87 = best_spot_ex["deltas_by_alt"][87.0]
        axes[0, 1].set_title(
            f"FC-02: Spot-Size Effect cùng SingleHotSpot\n(31m: ΔT={d31:.1f}°C | 42m: {d42:.1f}°C | 87m: {d87:.1f}°C)",
            fontsize=9.0,
            fontweight="bold",
        )
    axes[0, 1].axis("off")

    bim2_imgs = sorted((RAW_BASE / "BIM2" / "GSD3 T1").glob("*_T.JPG"))
    if bim2_imgs:
        img_b = imread_unicode(bim2_imgs[min(5, len(bim2_imgs) - 1)])
        axes[1, 0].imshow(cv2.cvtColor(img_b, cv2.COLOR_BGR2RGB))
        axes[1, 0].set_title(
            "FC-03: BIM2 DJI_M2EA 30m Non-RTK\n(f=9mm → 3.90 px/cell, P95=94.1cm → 4 track ID_CONFLICT đẩy PENDING_QC)",
            fontsize=9.0,
            fontweight="bold",
        )
    axes[1, 0].axis("off")

    tt12_rgbs = sorted((RAW_BASE / "Thiên Tân" / "GSD1 T1").glob("*_W.JPG"))
    if tt12_rgbs:
        img_w = imread_unicode(tt12_rgbs[min(3, len(tt12_rgbs) - 1)])
        img_w_s = cv2.resize(img_w, (640, 480), interpolation=cv2.INTER_AREA)
        axes[1, 1].imshow(cv2.cvtColor(img_w_s, cv2.COLOR_BGR2RGB))
        axes[1, 1].set_title(
            "FC-04: ĐMT mặt đất TT12 (nền đất/cỏ + vùng khuyết CAD)\n→ Aisle-Intrusion 11.63% tự động khóa PENDING_QC",
            fontsize=9.0,
            fontweight="bold",
        )
    axes[1, 1].axis("off")

    fig.tight_layout(h_pad=2.2, w_pad=1.6)
    fig.savefig(FIGURES_DIR / "fig3_worst_case_failure_cases_4panels.png")
    plt.close(fig)


def render_figures(
    alt_rows: List[Dict[str, Any]],
    spot_rows: List[Dict[str, Any]],
    best_spot_ex: Optional[Dict[str, Any]],
    decoder: DJIDirpDecoder,
) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    _render_fig1_altitude_tradeoff(alt_rows)
    _render_fig2_spot_size_attenuation(spot_rows)
    _render_fig3_failure_cases(best_spot_ex, decoder)


def _format_alt_markdown_row(r: Dict[str, Any]) -> str:
    ai2a = f"{r['ai2a_map50_pct']:.2f}" if r["ai2a_map50_pct"] is not None else "—"
    ai2b = (
        f"**{r['ai2b_overall_map50_pct']:.2f}** / {r['ai2b_single_hotspot_map50_pct']:.2f} / {r['ai2b_bypass_map50_pct']:.2f}"
        if r["ai2b_overall_map50_pct"] is not None
        else f"— (AI 1 Ortho: **{r['ai1_ortho_map50_pct']:.2f}%**)"
    )
    strip = (
        f"{r['strip_median_2d_cm']:.2f} / {r['strip_p95_2d_cm']:.2f}"
        if r["strip_median_2d_cm"] is not None
        else "—"
    )
    ok_str = "**ĐẠT**" if r["iec_5x5_compliant"] else "Không đạt"
    return (
        f"| **{int(r['altitude_m'])}m** | {r['gsd_thermal_cm_px']:.3f} | **{r['pixels_per_cell']:.2f}** | {ok_str} | "
        f"{r['survey_speed_ha_per_h']:.2f} | {r['single_delta_t_attenuation_pct']:+.2f}% | {ai2a} | {ai2b} | {strip} | {r['operational_role']} |"
    )


def _format_spot_markdown_row(r: Dict[str, Any]) -> str:
    coa3_str = (
        f"{r['single_coa3_retention_pct']:.1f}%"
        if r["single_coa3_retention_pct"] is not None
        else "N/A (`0` mẫu >20°C)"
    )
    return (
        f"| **{int(r['altitude_m'])}m** | {r['pixels_per_cell']:.2f} | {r['n_single_hotspots']} | "
        f"**{r['single_delta_t_mean_c']:.2f}** | {r['single_delta_t_median_c']:.2f} / {r['single_delta_t_p90_c']:.2f} | "
        f"**{r['single_attenuation_vs_31m_pct']:+.2f}%** | {coa3_str} | "
        f"{r['n_bypass_faults']} | {r['bypass_delta_t_mean_c']:.2f} | {r['bypass_attenuation_vs_31m_pct']:+.2f}% |"
    )


def _fmt_opt(val: Optional[float], suffix: str = "") -> str:
    return f"{val:.2f}{suffix}" if val is not None else "—"


def _format_sensor_markdown_row(r: Dict[str, Any]) -> str:
    ok_s = "Đạt" if r["iec_5x5_compliant"] else "Không"
    return (
        f"| **{r['plant_code']}** | `{r['camera_model']}` | {r['rtk_status']} | {r['flight_alt_m']:.0f} | "
        f"{_fmt_opt(r['gsd_thermal_cm_px'])} | {_fmt_opt(r['pixels_per_cell'])} | {ok_s} | "
        f"{_fmt_opt(r['dual_sensor_match_pct'], '%')} | {_fmt_opt(r['strip_median_2d_cm'])} | "
        f"{_fmt_opt(r['stride1_cf_id_agree_pct'], '%')} | {_fmt_opt(r['stride1_aisle_intr_pct'], '%')} | {r['notes']} |"
    )


def write_markdown_report(
    alt_rows: List[Dict[str, Any]],
    spot_rows: List[Dict[str, Any]],
    sensor_rows: List[Dict[str, Any]],
    failure_rows: List[Dict[str, Any]],
) -> None:
    s31 = next(r for r in spot_rows if math.isclose(float(r["altitude_m"]), 31.0))
    s35 = next(r for r in spot_rows if math.isclose(float(r["altitude_m"]), 35.0))
    s42 = next(r for r in spot_rows if math.isclose(float(r["altitude_m"]), 42.0))
    s87 = next(r for r in spot_rows if math.isclose(float(r["altitude_m"]), 87.0))

    lines = [
        "# BÁO CÁO ĐẦU VIỆC 6.2: KHẢO SÁT ĐỘ NHẠY ĐA ĐỘ CAO (`31m / 35m / 42m / 87m` — CHUẨN `5×5 px/cell` IEC TS 62446-3), KIỂM NGHIỆM CHÉO ĐA CẢM BIẾN & PHÂN TÍCH CA LỖI (`FAILURE CASES`)",
        "",
        "- **Mã đầu việc:** Đầu việc `6.2` — Tuần 6 (Phối hợp Thành viên 1 & Thành viên 2, chuẩn bị dữ liệu phân tích Chương 5).",
        "- **Kịch bản đo thực nghiệm:** [run_task6_2_altitude_sensor_failure_analysis.py](../../../modules/module2_uav_thermal_ai/mapping/run_task6_2_altitude_sensor_failure_analysis.py)",
        "- **Chuẩn đối chiếu quốc tế:** Phụ lục A.1 [IEC TS 62446-3:2017](https://datatec.es/wp-content/uploads/2019/09/Normativa-IEC-TS-62446-3.pdf) yêu cầu độ phân giải ảnh nhiệt tối thiểu **`5 × 5 pixels/cell`** (tương đương $\\text{GSD}_{\\text{thermal}} \\le 3,12\\text{ cm/px}$ cho tế bào quang điện chuẩn $15,6 \\times 15,6\\text{ cm}$) để kiểm định chi tiết cấp cell không bị méo nhiệt độ do *Spot-Size Effect*.",
        "",
        "---",
        "",
        "## 1. Bảng Tương quan Đa Độ cao (`31m`, `35m`, `42m`, `87m` — `DJI Zenmuse H20T`: $f=13,5\\text{ mm}, p=12\\ \\mu\\text{m}$)",
        "",
        "| Độ cao (m) | $\\text{GSD}_{\\text{thermal}}$ (cm/px) | Số `px/cell` ($15,6$ cm) | Đạt `5×5` IEC | Năng suất bay (ha/giờ) | Suy giảm $\\Delta T$ `SingleHotSpot` vs 31m | `AI 2A` mAP@50 (%) | `AI 2B` Overall / `SingleHotSpot` / `Bypass` mAP@50 (%) | `Strip` Median / P95 (cm) | Vai trò vận hành chuẩn hóa |",
        "| :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: | :---: | :--- |",
    ]
    lines.extend(_format_alt_markdown_row(r) for r in alt_rows)

    lines.extend(
        [
            "",
            "> **Chứng minh vật lý quang học cho khuyến nghị bay `31m – 35m`:**",
            f"> - Ở **`31m`**: $\\text{{GSD}}_{{\\text{{thermal}}}} = {s31['gsd_thermal_cm_px']:.3f}\\text{{ cm/px}}$ ($\\approx {s31['pixels_per_cell']:.2f} \\times {s31['pixels_per_cell']:.2f}\\text{{ px/cell}} \\ge 5\\times 5$) — đạt chuẩn kiểm định cấp cell, `AI 2B` đạt đỉnh **`84,33% mAP@50`** (`SingleHotSpot = 94,02%`, `Bypass = 100%`).",
            f"> - Ở **`35m`** *(độ cao danh định; thực địa `TN19_35M` bay trung bình `36,60m` tương ứng `4,79 px/cell` như ghi nhận ở Đầu việc `1.5`)*: $\\text{{GSD}}_{{\\text{{thermal}}}} = {s35['gsd_thermal_cm_px']:.3f}\\text{{ cm/px}}$ ($\\approx {s35['pixels_per_cell']:.2f} \\times {s35['pixels_per_cell']:.2f}\\text{{ px/cell}}$) — chạm đúng biên chuẩn cấp cell, tăng năng suất bay thêm `+12,9%` với mức suy giảm $\\Delta T$ trung bình `{s35['single_attenuation_vs_31m_pct']:+.2f}%`.",
            f"> - Ở **`42m`**: $\\text{{GSD}}_{{\\text{{thermal}}}} = {s42['gsd_thermal_cm_px']:.3f}\\text{{ cm/px}}$ ($\\approx {s42['pixels_per_cell']:.2f} \\times {s42['pixels_per_cell']:.2f}\\text{{ px/cell}} < 5\\times 5$) — năng suất bay tăng nhưng chịu **Spot-Size Effect** làm suy giảm $\\Delta T_{{\\text{{measured}}}}$ của `SingleHotSpot` tới **`{s42['single_attenuation_vs_31m_pct']:+.2f}%`** (và `AI 2B SingleHotSpot` giảm `-12,23%` từ `94,02%` xuống `81,79%`).",
            f"> - Ở **`87m`**: $\\text{{GSD}}_{{\\text{{thermal}}}} = {s87['gsd_thermal_cm_px']:.3f}\\text{{ cm/px}}$ (`2,02 px/cell`), `SingleHotSpot` mất tới **`{s87['single_attenuation_vs_31m_pct']:+.2f}%`** biên độ $\\Delta T$ — hoàn toàn không phù hợp kiểm định nhiệt cấp cell, chỉ dùng lập bản đồ Ortho RGB cho **Module 1 (`AI 1` đạt `98,63% mAP@50`)**.",
            "",
            "---",
            "",
            "## 2. Định lượng Spot-Size Effect trên Ma trận Nhiệt độ 16-bit R-JPEG Thật (`DJI Thermal SDK libdirp`, `emissivity=0.85`)",
            "",
            "| Độ cao (m) | `px/cell` | Số mẫu `SingleHotSpot` | $\\Delta T$ TB (`SingleHotSpot`, °C) | Trung vị / P90 (°C) | Suy giảm vs 31m (%) | Tỷ lệ giữ hạng `CoA 3` (>20°C) | Số mẫu `Bypass` | $\\Delta T$ TB (`Bypass`, °C) | Suy giảm `Bypass` vs 31m (%) |",
            "| :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    lines.extend(_format_spot_markdown_row(r) for r in spot_rows)

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Kiểm nghiệm Chéo Đa Cảm biến & Đa Trang trại (`DJI_ZH20T`, `DJI_M2EA`, `DJI_P1`)",
            "",
            "| Nhà máy | Cảm biến | Trạng thái RTK | Độ cao (m) | $\\text{GSD}_{\\text{thermal}}$ (cm/px) | `px/cell` | Đạt `5×5` | Khớp RGB–Nhiệt (%) | `Strip` Median (cm) | `CF-ID Agree` (`stride=1`) | `Aisle-Intr` (%) | Nhận xét kỹ thuật |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    lines.extend(_format_sensor_markdown_row(r) for r in sensor_rows)

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Phân tích Định tính & Định lượng Các Ca Lỗi Điển hình (`Worst-case Failure Cases`)",
            "",
            "| Mã | Nhóm Ca Lỗi (`Failure Case`) | Tập dữ liệu ảnh hưởng | Tác động định lượng | Nguyên nhân gốc | Cơ chế xử lý hiện tại & Hướng mở |",
            "| :---: | :--- | :--- | :--- | :--- | :--- |",
        ]
    )
    lines.extend(
        f"| **{f['case_id']}** | **{f['category']}** | `{f['affected_dataset']}` | {f['quantitative_impact']} | {f['root_cause']} | {f['system_mitigation']} |"
        for f in failure_rows
    )

    lines.extend(
        [
            "",
            "### Bộ Minh họa Trực quan Chương 5",
            "",
            "![Tương quan độ cao, chuẩn 5x5 px/cell và độ chính xác AI 2B](figures/fig1_altitude_iec_5x5_and_survey_tradeoff.png)",
            "",
            "![Suy giảm ΔT_measured do Spot-Size Effect trên dữ liệu 16-bit thật](figures/fig2_spot_size_effect_delta_t_attenuation.png)",
            "",
            "![4 Ca lỗi điển hình thực địa (Worst-case Failure Cases)](figures/fig3_worst_case_failure_cases_4panels.png)",
            "",
            "---",
            "",
            "## 5. Tệp Số liệu Gốc",
            "- [task6_2_altitude_iec_5x5_correlation.csv](metrics/task6_2_altitude_iec_5x5_correlation.csv)",
            "- [task6_2_spot_size_effect_16bit.csv](metrics/task6_2_spot_size_effect_16bit.csv)",
            "- [task6_2_cross_sensor_4plants.csv](metrics/task6_2_cross_sensor_4plants.csv)",
            "- [task6_2_failure_cases_taxonomy.csv](metrics/task6_2_failure_cases_taxonomy.csv)",
            "- [verification_results_task6_2.json](metrics/verification_results_task6_2.json)",
            "",
        ]
    )

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "README.md").write_text("\n".join(lines), encoding="utf-8")


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    decoder = DJIDirpDecoder()
    print("[Task 6.2] Đang đo thực nghiệm Spot-Size Effect trên ma trận nhiệt 16-bit R-JPEG thật (TN19 31M)...")
    spot_rows, best_spot_ex = run_spot_size_effect_experiment(decoder, max_31m_samples=35)
    for r in spot_rows:
        print(
            f"  Alt={int(r['altitude_m'])}m | GSD={r['gsd_thermal_cm_px']:.3f} cm/px | "
            f"px/cell={r['pixels_per_cell']:.2f} | SingleHotSpot ΔT={r['single_delta_t_mean_c']:.2f}°C "
            f"({r['single_attenuation_vs_31m_pct']:+.2f}%) | Bypass ΔT={r['bypass_delta_t_mean_c']:.2f}°C "
            f"({r['bypass_attenuation_vs_31m_pct']:+.2f}%)"
        )

    alt_rows = build_altitude_correlation_table(spot_rows)
    sensor_rows = build_cross_sensor_table()
    failure_rows = build_failure_cases_taxonomy()

    write_csv(METRICS_DIR / "task6_2_altitude_iec_5x5_correlation.csv", alt_rows)
    write_csv(METRICS_DIR / "task6_2_spot_size_effect_16bit.csv", spot_rows)
    write_csv(METRICS_DIR / "task6_2_cross_sensor_4plants.csv", sensor_rows)
    write_csv(METRICS_DIR / "task6_2_failure_cases_taxonomy.csv", failure_rows)

    (METRICS_DIR / "verification_results_task6_2.json").write_text(
        json.dumps(
            {
                "altitude_iec_5x5_correlation": alt_rows,
                "spot_size_effect_16bit": spot_rows,
                "cross_sensor_4plants": sensor_rows,
                "failure_cases_taxonomy": failure_rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print("[Task 6.2] Đang xuất 3 bộ biểu đồ và ảnh minh họa Worst-case Failure Cases...")
    render_figures(alt_rows, spot_rows, best_spot_ex, decoder)
    write_markdown_report(alt_rows, spot_rows, sensor_rows, failure_rows)
    print(f"[Task 6.2] HOÀN TẤT 100%! Báo cáo đã lưu tại: {REPORT_DIR / 'README.md'}")


if __name__ == "__main__":
    main()
