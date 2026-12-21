"""
Module 2 - Preprocessing (Đầu việc 1.5 — Nhánh AI 2B):
Chuẩn hóa Bộ nhãn 4 Lớp Lỗi Nhiệt YOLO-OBB (`_T.JPG` 640x512) và chia tập cách ly 15m:
  - Quét & kiểm tra 100% file nhãn `.txt` 9 cột YOLO-OBB (`class_id x1 y1 x2 y2 x3 y3 x4 y4`)
    với `class_id ∈ {0: SingleHotSpot, 1: MultiHotSpot, 2: Bypass, 3: ModuleOpenCircuit}`.
  - Các tấm pin bình thường không có hộp lỗi (file `.txt` rỗng -> mặc định `CoA 1 = Normal`).
  - Khớp 100% tên ảnh `_T.jpg` (hỗ trợ cả `ThuanNam19__31M__DJI_..._T.jpg`,
    `ThienTan__GSD3__DJI_..._T.jpg`, `ThuanNamDucLong__GSD3__DJI_..._T.jpg`,
    `BIM2__20M__DJI_XXXX_T.jpg`, `BIM2__SGD3__DJI_XXXX_T.jpg`) sang ảnh R-JPEG `_T.JPG` gốc
    trong `data/raw/Dataset gốc` để khôi phục GPS (EPSG:32649), AGL, Yaw, RTK, GSD nhiệt
    và Thermal Camera Ground Footprint.
  - Chia tập Train (60%) / Valid (15%) / Test (25%) cách ly dải đệm 15m (`footprint_strict`,
    0% chồng lấn footprint trên từng nhà máy `TN19`, `TNDL`, `BIM2`, `TT12`).
"""

import argparse
import collections
import csv
import json
import math
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from pyproj import Transformer

from iec_62446_3_classifier import (
    FAULT_CLASS_ID_TO_NAME,
    evaluate_thermal_gsd,
)
from spatial_split_15m import (
    find_optimal_split_bounds,
    read_dji_metadata_native,
)

PAT_LONG_T = re.compile(r"(DJI_\d{14}_\d{4}_T)", re.IGNORECASE)
PAT_SHORT_T = re.compile(r"(DJI_\d{4}_T)", re.IGNORECASE)


@dataclass
class ThermalLabelValidationReport:
    total_label_files: int = 0
    valid_label_files: int = 0
    background_normal_only_files: int = 0  # Không có hộp lỗi -> 100% tấm pin CoA 1 (Normal)
    total_obb_boxes: int = 0
    border_clamped_boxes: int = 0  # Số hộp OBB xoay sát mép ảnh có đỉnh trong [-0.15, 1.15] đã kẹp về [0, 1]
    class_counts: Dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(FAULT_CLASS_ID_TO_NAME.values(), 0)
    )
    errors: List[str] = field(default_factory=list)


def polygon_area_shoelace(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _parse_and_validate_obb_line(
    base_name: str,
    line_no: int,
    ln: str,
    clamp_eps: float,
) -> Tuple[Optional[Tuple[int, np.ndarray, bool]], Optional[str]]:
    parts = ln.split()
    if len(parts) != 9:
        return None, f"{base_name}:{line_no} — Cần đúng 9 cột YOLO-OBB, nhận {len(parts)} cột."
    try:
        cls_id = int(float(parts[0]))
        coords = np.array([float(v) for v in parts[1:9]], dtype=np.float64).reshape(4, 2)
    except ValueError:
        return None, f"{base_name}:{line_no} — Lỗi parse số thực."

    if cls_id not in FAULT_CLASS_ID_TO_NAME:
        return (
            None,
            f"{base_name}:{line_no} — class_id={cls_id} ngoài tập {list(FAULT_CLASS_ID_TO_NAME.keys())}.",
        )
    if not np.all(np.isfinite(coords)):
        return None, f"{base_name}:{line_no} — Tọa độ chứa NaN/Inf."
    if np.any(coords < -clamp_eps) or np.any(coords > 1.0 + clamp_eps):
        return None, f"{base_name}:{line_no} — Tọa độ vượt ngoài miền chuẩn hóa [0, 1]."

    was_clamped = bool(np.any(coords < 0.0) or np.any(coords > 1.0))
    coords = np.clip(coords, 0.0, 1.0)
    if polygon_area_shoelace(coords) < 1e-7:
        return None, f"{base_name}:{line_no} — Đa giác suy biến (diện tích ~ 0)."
    return (cls_id, coords, was_clamped), None


def validate_single_thermal_obb_file(
    txt_path: str,
    clamp_eps: float = 0.15,
) -> Tuple[List[str], Dict[str, int], List[str], int]:
    """
    Kiểm tra & chuẩn hóa 1 file nhãn `.txt` 4 lớp lỗi nhiệt YOLO-OBB.
    Trả về: (clean_lines, class_counts, errors, clamped_boxes).
    """
    clean_lines: List[str] = []
    counts: Dict[str, int] = dict.fromkeys(FAULT_CLASS_ID_TO_NAME.values(), 0)
    errors: List[str] = []
    clamped_boxes = 0
    base_name = os.path.basename(txt_path)

    with open(txt_path, "r", encoding="utf-8") as fh:
        for line_no, raw_ln in enumerate(fh, start=1):
            ln = raw_ln.strip()
            if not ln:
                continue
            parsed, err = _parse_and_validate_obb_line(base_name, line_no, ln, clamp_eps)
            if err is not None:
                errors.append(err)
                continue
            cls_id, coords, was_clamped = parsed
            if was_clamped:
                clamped_boxes += 1
            counts[FAULT_CLASS_ID_TO_NAME[cls_id]] += 1
            coords_str = " ".join([f"{pt[0]:.6f} {pt[1]:.6f}" for pt in coords])
            clean_lines.append(f"{cls_id} {coords_str}\n")

    return clean_lines, counts, errors, clamped_boxes


def build_raw_thermal_index(raw_uav_root: str) -> Tuple[Dict[str, str], Dict[Tuple[str, str], str]]:
    """
    Lập chỉ mục toàn bộ ảnh R-JPEG `_T.JPG` gốc trong `Dataset gốc`:
      - idx_long : {'DJI_20260411082753_0001_T': path}
      - idx_short: {('BIM2\\20M', 'DJI_0161_T'): path, ('BIM2\\GSD3 T1', ...), ('BIM2\\GSD3 T2', ...)}
    """
    repo_root = Path(__file__).resolve().parents[3]
    safe_path = Path(raw_uav_root).resolve()
    if not safe_path.is_relative_to(repo_root):
        raise ValueError(f"Thư mục UAV gốc nằm ngoài dự án: {safe_path}")
    idx_long: Dict[str, str] = {}
    idx_short: Dict[Tuple[str, str], str] = {}
    safe_root = str(safe_path)
    for fp in sorted(safe_path.rglob("*")):
        if not fp.is_file():
            continue
        f = fp.name
        if not f.upper().endswith("_T.JPG"):
            continue
        r = str(fp.parent)
        rel = os.path.relpath(r, safe_root).replace("/", "\\").upper()
        m = PAT_LONG_T.search(f)
        if m:
            idx_long[m.group(1).upper()] = os.path.join(r, f)
        else:
            ms = PAT_SHORT_T.search(f)
            if ms:
                idx_short[(rel, ms.group(1).upper())] = os.path.join(r, f)
    print(
        f"[OK] Đã lập chỉ mục {len(idx_long) + len(idx_short)} ảnh R-JPEG _T.JPG gốc "
        f"(H20T: {len(idx_long)}, M2EA BIM2: {len(idx_short)})"
    )
    return idx_long, idx_short


def resolve_raw_thermal_path(
    img_name: str,
    idx_long: Dict[str, str],
    idx_short: Dict[Tuple[str, str], str],
) -> Optional[str]:
    m = PAT_LONG_T.search(img_name)
    if m:
        return idx_long.get(m.group(1).upper())

    ms = PAT_SHORT_T.search(img_name)
    if ms:
        sk = ms.group(1).upper()
        parts = img_name.split("__")
        sub = parts[1].upper() if len(parts) >= 2 else ""
        if sub == "20M":
            return idx_short.get(("BIM2\\20M", sk))
        # Hỗ trợ cả nhãn tiền tố BIM2__SGD3 (typo của GSD3) khớp sang GSD3 T1 hoặc GSD3 T2
        for cand in ("BIM2\\GSD3 T1", "BIM2\\GSD3 T2"):
            if (cand, sk) in idx_short:
                return idx_short[(cand, sk)]
    return None


def infer_thermal_plant_and_tier(filename: str) -> Tuple[str, str]:
    parts = filename.split("__")
    prefix = parts[0].upper() if parts else ""
    tier = parts[1].upper() if len(parts) >= 2 else "UNKNOWN"
    if "THUANNAMDUCLONG" in prefix or "TNDL" in prefix:
        return "TNDL", f"TNDL_{tier}"
    if "THUANNAM19" in prefix or "TN19" in prefix:
        return "TN19", f"TN19_{tier}"
    if "THIENTAN" in prefix or "TT12" in prefix:
        return "TT12", f"TT12_{tier}"
    if "BIM2" in prefix:
        return "BIM2", f"BIM2_{tier.replace('SGD3', 'GSD3')}"
    return "UNKNOWN", tier


def compute_thermal_ground_footprint(
    x_utm: float,
    y_utm: float,
    agl_m: float,
    yaw_deg: float,
    uav_camera_model: str,
) -> Tuple[np.ndarray, float, float]:
    """
    Tính đa giác 4 đỉnh vùng phủ mặt đất của cảm biến nhiệt (640x512, pitch=12µm):
      - DJI_ZH20T Thermal: cảm biến 7.68 x 6.144 mm, tiêu cự f = 13.5 mm
      - DJI_M2EA Thermal : cảm biến 7.68 x 6.144 mm, tiêu cự f = 9.0 mm
    """
    sensor_w_mm = 640 * 0.012
    sensor_h_mm = 512 * 0.012
    focal_mm = 9.0 if uav_camera_model == "DJI_M2EA" else 13.5

    from spatial_grid_index.geometry_utils import compute_utm_footprint_corners

    return compute_utm_footprint_corners(x_utm, y_utm, agl_m, yaw_deg, sensor_w_mm, sensor_h_mm, focal_mm)


def _evaluate_option_a_candidate(
    fp_xmins: np.ndarray,
    fp_xmaxs: np.ndarray,
    moc_mask: np.ndarray,
    moc_counts: np.ndarray,
    bypass_counts: np.ndarray,
    b1_lo: float,
    b1_hi: float,
    b2_lo: float,
    b2_hi: float,
    n_te: int,
    moc_te_boxes: int,
    target_ratios: Tuple[float, float, float],
) -> Optional[Tuple[float, Tuple[float, float, float, float, Dict[str, int]]]]:
    m_tr = (fp_xmins > b1_hi) & (fp_xmaxs < b2_lo)
    m_va = fp_xmins > b2_hi

    moc_tr_imgs = int(np.sum(moc_mask & m_tr))
    moc_tr_boxes = int(np.sum(moc_counts[m_tr]))
    if moc_tr_imgs < 2 or moc_tr_boxes < moc_te_boxes:
        return None
    if int(np.sum(bypass_counts[m_tr])) == 0 or int(np.sum(bypass_counts[m_va])) == 0:
        return None

    n_tr, n_va = int(np.sum(m_tr)), int(np.sum(m_va))
    n_kept = n_tr + n_va + n_te
    if n_kept == 0 or n_va == 0:
        return None

    err = (
        abs(n_tr / n_kept - target_ratios[0])
        + abs(n_va / n_kept - target_ratios[1])
        + abs(n_te / n_kept - target_ratios[2])
    )
    score = err - 0.003 * min(moc_tr_boxes, moc_te_boxes)
    stats = {
        "train": n_tr,
        "valid": n_va,
        "test": n_te,
        "kept": n_kept,
        "buffer_dropped": int(len(fp_xmins) - n_kept),
    }
    return score, (float(b1_lo), float(b1_hi), float(b2_lo), float(b2_hi), stats)


def find_option_a_rare_class_split_bounds(
    fp_xmins: np.ndarray,
    fp_xmaxs: np.ndarray,
    moc_counts: np.ndarray,
    bypass_counts: np.ndarray,
    buffer_m: float = 15.0,
    target_ratios: Tuple[float, float, float] = (0.60, 0.15, 0.25),
) -> Tuple[float, float, float, float, Dict[str, int]]:
    """
    Phương án A (cho nhà máy có cụm hiếm ModuleOpenCircuit như TN19):
    Sắp thứ tự 3 dải không gian theo trục X_UTM:
      Test (Tây: fp_xmax < b1_lo) | Đệm 15m | Train (Giữa: fp_xmin > b1_hi & fp_xmax < b2_lo) | Đệm 15m | Valid (Đông: fp_xmin > b2_hi)
    sao cho:
      - Cả Train và Test đều có >= 2 ảnh (ưu tiên Train >= Test) chứa lớp hiếm `3: ModuleOpenCircuit`.
      - Cả 3 tập Train / Valid / Test đều có lớp `2: Bypass > 0`.
      - Khoảng cách thực địa tối thiểu giữa các footprint của 2 tập liền kề luôn >= buffer_m (0% rò rỉ).
    """
    moc_mask = moc_counts > 0
    moc_lo_search = float(np.min(fp_xmaxs[moc_mask])) + 0.5
    moc_hi_search = float(np.max(fp_xmins[moc_mask])) - buffer_m - 0.5
    x_max_all = float(np.max(fp_xmaxs))

    best_score = 1e9
    best_res = None

    for b1_lo in np.linspace(moc_lo_search, moc_hi_search, 41):
        b1_hi = b1_lo + buffer_m
        m_te = fp_xmaxs < b1_lo
        moc_te_imgs = int(np.sum(moc_mask & m_te))
        moc_te_boxes = int(np.sum(moc_counts[m_te]))
        if moc_te_imgs < 2 or int(np.sum(bypass_counts[m_te])) == 0:
            continue
        n_te = int(np.sum(m_te))

        for b2_lo in np.linspace(b1_hi + 100.0, x_max_all - 40.0, 51):
            b2_hi = b2_lo + buffer_m
            cand = _evaluate_option_a_candidate(
                fp_xmins,
                fp_xmaxs,
                moc_mask,
                moc_counts,
                bypass_counts,
                b1_lo,
                b1_hi,
                b2_lo,
                b2_hi,
                n_te,
                moc_te_boxes,
                target_ratios,
            )
            if cand is not None and cand[0] < best_score:
                best_score, best_res = cand

    assert best_res is not None, "Không tìm được ranh giới Phương án A thỏa mãn đệm 15m cho ModuleOpenCircuit."
    return best_res


def _validate_and_match_thermal_records(
    img_files: List[str],
    labels_dir: str,
    idx_long: Dict[str, str],
    idx_short: Dict[Tuple[str, str], str],
    transformer: Transformer,
) -> Tuple[ThermalLabelValidationReport, Dict[str, List[str]], List[dict], List[str]]:
    val_report = ThermalLabelValidationReport(total_label_files=len(img_files))
    clean_labels_cache: Dict[str, List[str]] = {}
    records: List[dict] = []
    unmatched: List[str] = []

    for img_name in img_files:
        txt_path = os.path.join(labels_dir, os.path.splitext(img_name)[0] + ".txt")
        if os.path.exists(txt_path):
            clean_lines, counts, errs, n_clamped = validate_single_thermal_obb_file(txt_path)
            if errs:
                val_report.errors.extend(errs)
                continue
            val_report.border_clamped_boxes += n_clamped
        else:
            clean_lines = []
            counts = dict.fromkeys(FAULT_CLASS_ID_TO_NAME.values(), 0)

        val_report.valid_label_files += 1
        if len(clean_lines) == 0:
            val_report.background_normal_only_files += 1
        for k, v in counts.items():
            val_report.class_counts[k] += v
            val_report.total_obb_boxes += v
        clean_labels_cache[img_name] = clean_lines

        raw_t_path = resolve_raw_thermal_path(img_name, idx_long, idx_short)
        if not raw_t_path or not os.path.exists(raw_t_path):
            unmatched.append(img_name)
            continue

        meta = read_dji_metadata_native(raw_t_path)
        x_utm, y_utm = transformer.transform(meta["lon"], meta["lat"])
        fp_corners, fp_w_m, fp_h_m = compute_thermal_ground_footprint(
            x_utm, y_utm, meta["agl_m"], meta["yaw_deg"], meta["uav_camera_model"]
        )
        gsd_audit = evaluate_thermal_gsd(meta["uav_camera_model"], meta["agl_m"])
        plant_code, flight_tier = infer_thermal_plant_and_tier(img_name)

        records.append(
            {
                "labeled_filename": img_name,
                "plant_code": plant_code,
                "flight_tier": flight_tier,
                "raw_t_filename": os.path.basename(raw_t_path),
                "raw_t_path": raw_t_path,
                "uav_camera_model": meta["uav_camera_model"],
                "gps_x_utm": round(x_utm, 3),
                "gps_y_utm": round(y_utm, 3),
                "recorded_agl_m": round(meta["agl_m"], 2),
                "sdk_clamped_distance_m": min(round(meta["agl_m"], 2), 25.0),
                "gimbal_yaw": meta["yaw_deg"],
                "rtk_fix_flag": meta["rtk_flag"],
                "gsd_thermal_cm_px": gsd_audit.gsd_thermal_cm_px,
                "pixels_per_cell": gsd_audit.pixels_per_cell,
                "passes_iec_5x5_cell_level": gsd_audit.passes_iec_5x5_cell_level,
                "fp_xmin_utm": round(float(np.min(fp_corners[:, 0])), 3),
                "fp_xmax_utm": round(float(np.max(fp_corners[:, 0])), 3),
                "footprint_w_m": round(fp_w_m, 2),
                "footprint_h_m": round(fp_h_m, 2),
                "num_fault_boxes": len(clean_lines),
                "cnt_SingleHotSpot": counts["SingleHotSpot"],
                "cnt_MultiHotSpot": counts["MultiHotSpot"],
                "cnt_Bypass": counts["Bypass"],
                "cnt_ModuleOpenCircuit": counts["ModuleOpenCircuit"],
            }
        )

    return val_report, clean_labels_cache, records, unmatched


def _assign_footprint_split_labels(
    p_recs: List[dict],
    b1_lo: float,
    b1_hi: float,
    b2_lo: float,
    b2_hi: float,
    left_label: str,
    mid_label: str,
    right_label: str,
) -> None:
    for r in p_recs:
        if r["fp_xmax_utm"] < b1_lo:
            r["split_15m"] = left_label
        elif r["fp_xmin_utm"] > b1_hi and r["fp_xmax_utm"] < b2_lo:
            r["split_15m"] = mid_label
        elif r["fp_xmin_utm"] > b2_hi:
            r["split_15m"] = right_label
        else:
            r["split_15m"] = "buffer_15m_dropped"


def _split_single_thermal_plant(plant: str, p_recs: List[dict], buffer_m: float) -> dict:
    xs = np.array([r["gps_x_utm"] for r in p_recs], dtype=np.float64)
    fp_xmins = np.array([r["fp_xmin_utm"] for r in p_recs], dtype=np.float64)
    fp_xmaxs = np.array([r["fp_xmax_utm"] for r in p_recs], dtype=np.float64)
    moc_arr = np.array([r["cnt_ModuleOpenCircuit"] for r in p_recs], dtype=np.int64)
    byp_arr = np.array([r["cnt_Bypass"] for r in p_recs], dtype=np.int64)

    if int(np.sum(moc_arr > 0)) >= 4:
        # Phương án A: Test (Tây) | 15m | Train (Giữa) | 15m | Valid (Đông)
        # tách lớp hiếm ModuleOpenCircuit vào cả Train và Test với đệm >= 15.0m (0% rò rỉ)
        b1_lo, b1_hi, b2_lo, b2_hi, stats = find_option_a_rare_class_split_bounds(
            fp_xmins, fp_xmaxs, moc_arr, byp_arr, buffer_m=buffer_m
        )
        _assign_footprint_split_labels(p_recs, b1_lo, b1_hi, b2_lo, b2_hi, "test", "train", "valid")
        te_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "test")
        tr_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "train")
        tr_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "train")
        va_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "valid")
        gap_1 = round(tr_min - te_max, 2)
        gap_2 = round(va_min - tr_max, 2)
        assert gap_1 >= buffer_m and gap_2 >= buffer_m
        print(
            f"  [VERIFY THERMAL {plant} - Option A] Train={stats['train']}, Valid={stats['valid']}, "
            f"Test={stats['test']}, Drop={stats['buffer_dropped']} | "
            f"Gap thực: Test-Train={gap_1}m & Train-Valid={gap_2}m (>= {buffer_m}m -> 0% rò rỉ!)"
        )
        return {
            **stats,
            "split_order": "Test | 15m | Train | 15m | Valid (Option A - rare class aware)",
            "min_gap_test_train_m": gap_1,
            "min_gap_train_valid_m": gap_2,
        }

    b1_lo, b1_hi, b2_lo, b2_hi, stats = find_optimal_split_bounds(
        xs, fp_xmins, fp_xmaxs, buffer_m=buffer_m, mode="footprint"
    )
    _assign_footprint_split_labels(p_recs, b1_lo, b1_hi, b2_lo, b2_hi, "train", "valid", "test")
    tr_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "train")
    va_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "valid")
    va_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "valid")
    te_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "test")
    gap_tr_va = round(va_min - tr_max, 2)
    gap_va_te = round(te_min - va_max, 2)
    assert gap_tr_va >= buffer_m and gap_va_te >= buffer_m
    print(
        f"  [VERIFY THERMAL {plant}] Train={stats['train']}, Valid={stats['valid']}, "
        f"Test={stats['test']}, Drop={stats['buffer_dropped']} | "
        f"Gap thực: {gap_tr_va}m & {gap_va_te}m (>= {buffer_m}m -> 0% rò rỉ!)"
    )
    return {
        **stats,
        "split_order": "Train | 15m | Valid | 15m | Test",
        "min_gap_train_valid_m": gap_tr_va,
        "min_gap_valid_test_m": gap_va_te,
    }


def _export_thermal_dataset_and_manifests(
    images_dir: str,
    output_root: str,
    report_metrics_dir: Optional[str],
    records: List[dict],
    clean_labels_cache: Dict[str, List[str]],
    summary: dict,
) -> None:
    for sp in ["train", "valid", "test", "buffer_15m_dropped"]:
        sp_dir = os.path.join(output_root, sp)
        if os.path.exists(sp_dir):
            shutil.rmtree(sp_dir)
        os.makedirs(os.path.join(sp_dir, "images"), exist_ok=True)
        os.makedirs(os.path.join(sp_dir, "labels"), exist_ok=True)

    for r in records:
        sp = r["split_15m"]
        img_name = r["labeled_filename"]
        txt_name = os.path.splitext(img_name)[0] + ".txt"
        shutil.copy2(
            os.path.join(images_dir, img_name),
            os.path.join(output_root, sp, "images", img_name),
        )
        with open(os.path.join(output_root, sp, "labels", txt_name), "w", encoding="utf-8") as fh:
            fh.writelines(clean_labels_cache[img_name])

    with open(os.path.join(output_root, "data.yaml"), "w", encoding="utf-8") as fh:
        fh.write(
            f"path: {output_root.replace(os.sep, '/')}\n"
            f"train: train/images\n"
            f"val: valid/images\n"
            f"test: test/images\n"
            f"nc: 4\n"
            f'names: ["SingleHotSpot", "MultiHotSpot", "Bypass", "ModuleOpenCircuit"]\n'
        )

    manifest_cols = [
        "labeled_filename",
        "plant_code",
        "flight_tier",
        "raw_t_filename",
        "uav_camera_model",
        "gps_x_utm",
        "gps_y_utm",
        "recorded_agl_m",
        "sdk_clamped_distance_m",
        "gimbal_yaw",
        "rtk_fix_flag",
        "gsd_thermal_cm_px",
        "pixels_per_cell",
        "passes_iec_5x5_cell_level",
        "footprint_w_m",
        "footprint_h_m",
        "num_fault_boxes",
        "cnt_SingleHotSpot",
        "cnt_MultiHotSpot",
        "cnt_Bypass",
        "cnt_ModuleOpenCircuit",
        "split_15m",
    ]

    export_dirs = [output_root]
    if report_metrics_dir:
        os.makedirs(report_metrics_dir, exist_ok=True)
        export_dirs.append(report_metrics_dir)

    for d in export_dirs:
        with open(os.path.join(d, "thermal_split_manifest_15m.csv"), "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=manifest_cols)
            w.writeheader()
            for r in records:
                w.writerow({k: r[k] for k in manifest_cols})

        with open(os.path.join(d, "thermal_dataset_standardization_summary.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)


def run_yolo_obb_thermal_standardization_and_split(
    raw_uav_root: str,
    thermal_labeled_root: str,
    output_root: str,
    report_metrics_dir: Optional[str] = None,
    buffer_m: float = 15.0,
) -> dict:
    """
    Pipeline chuẩn hóa hoàn chỉnh cho bộ `Dataset SolarGIS - Thermal` (images/ + labels/):
      1. Kiểm tra 100% file nhãn `.txt` 4 lớp lỗi nhiệt YOLO-OBB (0..3, 9 cột, [0,1]).
      2. Khớp 100% ảnh `_T.jpg` sang ảnh R-JPEG `_T.JPG` gốc trong `Dataset gốc` lấy GPS/AGL/Yaw/GSD.
      3. Chia tập Train (60%) / Valid (15%) / Test (25%) cách ly dải đệm 15m theo footprint
         trên từng nhà máy (`TN19`, `TNDL`, `BIM2`, `TT12`), đảm bảo 0% chồng lấn.
      4. Xuất bộ dữ liệu train tại `output_root` (giữ nguyên cặp ảnh + nhãn sạch; kèm đường dẫn
         ảnh R-JPEG gốc để giải mã nhiệt độ bằng Native DJI Thermal SDK).
    """
    images_dir = os.path.join(thermal_labeled_root, "images")
    labels_dir = os.path.join(thermal_labeled_root, "labels")
    idx_long, idx_short = build_raw_thermal_index(raw_uav_root)
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32649", always_xy=True)

    img_files = sorted(
        [f for f in os.listdir(images_dir) if f.lower().endswith((".jpg", ".jpeg", ".png"))]
    )
    print(f"[INFO] Tổng số ảnh trong Dataset SolarGIS - Thermal/images: {len(img_files)}")

    val_report, clean_labels_cache, records, unmatched = _validate_and_match_thermal_records(
        img_files, labels_dir, idx_long, idx_short, transformer
    )

    if val_report.errors:
        raise ValueError(
            f"Phát hiện {len(val_report.errors)} lỗi định dạng nhãn OBB. Ví dụ: {val_report.errors[:5]}"
        )

    print(
        f"[OK] Kiểm tra nhãn OBB: {val_report.valid_label_files}/{val_report.total_label_files} file hợp lệ, "
        f"{val_report.total_obb_boxes} hộp OBB, {val_report.background_normal_only_files} ảnh Normal-only (CoA 1)"
    )
    print(f"[OK] Khớp R-JPEG gốc: {len(records)}/{len(img_files)} ảnh (Không khớp: {len(unmatched)})")

    # Chia tập cách ly 15m theo Thermal Camera Ground Footprint trên từng nhà máy
    per_plant_stats: Dict[str, dict] = {}
    for plant in sorted({r["plant_code"] for r in records}):
        p_recs = [r for r in records if r["plant_code"] == plant]
        per_plant_stats[plant] = _split_single_thermal_plant(plant, p_recs, buffer_m)

    # Thống kê hộp OBB theo từng tập split
    class_counts_by_split: Dict[str, Dict[str, int]] = {}
    for sp in ["train", "valid", "test", "buffer_15m_dropped"]:
        sp_recs = [r for r in records if r["split_15m"] == sp]
        class_counts_by_split[sp] = {
            "images": len(sp_recs),
            "normal_only_images": sum(1 for r in sp_recs if r["num_fault_boxes"] == 0),
            "total_boxes": sum(r["num_fault_boxes"] for r in sp_recs),
            "SingleHotSpot": sum(r["cnt_SingleHotSpot"] for r in sp_recs),
            "MultiHotSpot": sum(r["cnt_MultiHotSpot"] for r in sp_recs),
            "Bypass": sum(r["cnt_Bypass"] for r in sp_recs),
            "ModuleOpenCircuit": sum(r["cnt_ModuleOpenCircuit"] for r in sp_recs),
        }

    tot_tr = class_counts_by_split["train"]["images"]
    tot_va = class_counts_by_split["valid"]["images"]
    tot_te = class_counts_by_split["test"]["images"]
    tot_drop = class_counts_by_split["buffer_15m_dropped"]["images"]
    kept = tot_tr + tot_va + tot_te

    summary = {
        "dataset_format": "YOLO_OBB_4CLASS_THERMAL_IMAGES_LABELS",
        "total_images": len(img_files),
        "matched_raw_rjpeg": len(records),
        "unmatched_images": len(unmatched),
        "buffer_m": buffer_m,
        "validation": {
            "valid_label_files": val_report.valid_label_files,
            "background_normal_only_files_coa1": val_report.background_normal_only_files,
            "total_obb_boxes": val_report.total_obb_boxes,
            "border_clamped_boxes": val_report.border_clamped_boxes,
            "class_counts_total": val_report.class_counts,
        },
        "split_15m_overall": {
            "kept_images": kept,
            "dropped_in_buffer": tot_drop,
            "train": tot_tr,
            "train_pct": round(tot_tr / kept * 100.0, 2) if kept else 0.0,
            "valid": tot_va,
            "valid_pct": round(tot_va / kept * 100.0, 2) if kept else 0.0,
            "test": tot_te,
            "test_pct": round(tot_te / kept * 100.0, 2) if kept else 0.0,
        },
        "split_15m_per_plant": per_plant_stats,
        "class_counts_by_split": class_counts_by_split,
    }

    _export_thermal_dataset_and_manifests(
        images_dir, output_root, report_metrics_dir, records, clean_labels_cache, summary
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Đầu việc 1.5: Chuẩn hóa bộ nhãn 4 lớp lỗi nhiệt YOLO-OBB & chia tập cách ly 15m"
    )
    parser.add_argument(
        "--raw-root",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\data\raw\Dataset gốc",
    )
    parser.add_argument(
        "--thermal-labeled-root",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\data\raw\Dataset SolarGIS - Thermal",
    )
    parser.add_argument(
        "--output-root",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\data\raw\DatasetThermal_15m_split",
    )
    parser.add_argument(
        "--report-metrics-dir",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\docs\report\task1_5_thermal_sdk_iec\metrics",
    )
    parser.add_argument("--buffer-m", type=float, default=15.0)
    args = parser.parse_args()
    repo_root_real = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

    def _sanitize_cli_path(raw_path: str) -> str:
        if "\x00" in raw_path:
            raise ValueError(f"Đường dẫn CLI chứa ký tự không hợp lệ: {raw_path!r}")
        resolved = os.path.realpath(raw_path)
        if not resolved.startswith(repo_root_real):
            raise ValueError(f"Đường dẫn CLI nằm ngoài thư mục dự án: {resolved}")
        if os.path.commonpath([repo_root_real, resolved]) != repo_root_real:
            raise ValueError(f"Đường dẫn CLI vượt ranh giới thư mục dự án: {resolved}")
        return resolved

    res = run_yolo_obb_thermal_standardization_and_split(
        raw_uav_root=_sanitize_cli_path(args.raw_root),
        thermal_labeled_root=_sanitize_cli_path(args.thermal_labeled_root),
        output_root=_sanitize_cli_path(args.output_root),
        report_metrics_dir=_sanitize_cli_path(args.report_metrics_dir),
        buffer_m=args.buffer_m,
    )
    print("\n" + "=" * 72)
    print("[HOÀN TẤT CHUẨN HÓA 3.000 ẢNH NHIỆT YOLO-OBB & CHIA TẬP CÁCH LY 15M]")
    print(json.dumps(res["split_15m_overall"], ensure_ascii=False, indent=2))
    print(json.dumps(res["validation"], ensure_ascii=False, indent=2))
    print("=" * 72)
