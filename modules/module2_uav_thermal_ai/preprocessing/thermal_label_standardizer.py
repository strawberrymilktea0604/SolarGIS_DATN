"""
Module 2 - Preprocessing (Đầu việc 1.5 — Nhánh AI 2B):
Chuẩn hóa Bộ nhãn 4 Lớp Lỗi Nhiệt (`0: SingleHotSpot`, `1: MultiHotSpot`, `2: Bypass`,
`3: ModuleOpenCircuit`) và chia tập cách ly không gian 15m cho ảnh nhiệt `_T.JPG` (640x512).

Hỗ trợ đầy đủ 2 định dạng đầu vào:
  - Định dạng A (`Dataset SolarGIS - Thermal` thực tế): các thư mục dải bay (`31M_T3`, `35M_T3`,
    `35M_T4`, `35M_T5`, `TNDL_GSD3_T2`, `TT_GSD3_T1`) chứa `anh_khung/*.jpg` và `nhan_tay.json`
    (chuẩn hóa trạng thái kiểm duyệt `tt`: `dung` / `null` / `sai`, ánh xạ sang `class_id` 0..3,
    khớp 100% ảnh `_T.JPG` gốc trong `Dataset gốc` để khôi phục GPS/AGL/Yaw/GSD nhiệt và chia tập 15m).
  - Định dạng B (YOLO-OBB phẳng): thư mục chứa trực tiếp `images/` và `labels/*.txt` 9 cột.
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
from typing import Dict, List, Optional, Tuple

import numpy as np
from pyproj import Transformer

from iec_62446_3_classifier import (
    FAULT_CLASS_ID_TO_NAME,
    FAULT_CLASS_NAME_TO_ID,
    SEVERITY_RANK,
    evaluate_thermal_gsd,
)
from spatial_split_15m import (
    build_raw_uav_index,
    extract_dji_key,
    find_optimal_split_bounds,
    read_dji_metadata_native,
)

# Ánh xạ cố định giữa thư mục dải bay trong `Dataset SolarGIS - Thermal` và `Dataset gốc`
THERMAL_STRIP_TO_RAW_SUBDIR: Dict[str, Tuple[str, str]] = {
    "31M_T3": ("TN19", os.path.join("Thuận Nam 19", "31M T3")),
    "35M_T3": ("TN19", os.path.join("Thuận Nam 19", "35M T3")),
    "35M_T4": ("TN19", os.path.join("Thuận Nam 19", "35M T4")),
    "35M_T5": ("TN19", os.path.join("Thuận Nam 19", "35M T5")),
    "TNDL_GSD3_T2": ("TNDL", os.path.join("Thuận Nam Đức Long", "GSD3 T2")),
    "TT_GSD3_T1": ("TT12", os.path.join("Thiên Tân", "GSD1 T1")),
}

RAW_THERMAL_SEQ_PATTERN = re.compile(r"_(\d{4})_T\.JPG$", re.IGNORECASE)


@dataclass
class ThermalLabelValidationReport:
    total_label_files: int = 0
    valid_label_files: int = 0
    background_normal_only_files: int = 0  # Không có hộp lỗi -> 100% tấm pin CoA 1 (Normal)
    total_obb_boxes: int = 0
    class_counts: Dict[str, int] = field(
        default_factory=lambda: {name: 0 for name in FAULT_CLASS_ID_TO_NAME.values()}
    )
    errors: List[str] = field(default_factory=list)


def polygon_area_shoelace(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def validate_single_thermal_obb_file(
    txt_path: str,
    clamp_eps: float = 1e-4,
) -> Tuple[List[str], Dict[str, int], List[str]]:
    """
    Kiểm tra & chuẩn hóa 1 file nhãn `.txt` 4 lớp lỗi nhiệt YOLO-OBB.
    Trả về: (clean_lines, class_counts, errors).
    """
    clean_lines: List[str] = []
    counts: Dict[str, int] = {name: 0 for name in FAULT_CLASS_ID_TO_NAME.values()}
    errors: List[str] = []

    with open(txt_path, "r", encoding="utf-8") as fh:
        for line_no, raw_ln in enumerate(fh, start=1):
            ln = raw_ln.strip()
            if not ln:
                continue
            parts = ln.split()
            if len(parts) != 9:
                errors.append(
                    f"{os.path.basename(txt_path)}:{line_no} — Cần đúng 9 cột YOLO-OBB, nhận {len(parts)} cột."
                )
                continue

            try:
                cls_id = int(float(parts[0]))
                coords = np.array([float(v) for v in parts[1:9]], dtype=np.float64).reshape(4, 2)
            except ValueError:
                errors.append(f"{os.path.basename(txt_path)}:{line_no} — Lỗi parse số thực.")
                continue

            if cls_id not in FAULT_CLASS_ID_TO_NAME:
                errors.append(
                    f"{os.path.basename(txt_path)}:{line_no} — class_id={cls_id} ngoài tập {list(FAULT_CLASS_ID_TO_NAME.keys())}."
                )
                continue

            if not np.all(np.isfinite(coords)):
                errors.append(f"{os.path.basename(txt_path)}:{line_no} — Tọa độ chứa NaN/Inf.")
                continue

            if np.any(coords < -clamp_eps) or np.any(coords > 1.0 + clamp_eps):
                errors.append(
                    f"{os.path.basename(txt_path)}:{line_no} — Tọa độ vượt ngoài miền chuẩn hóa [0, 1]."
                )
                continue

            coords = np.clip(coords, 0.0, 1.0)
            if polygon_area_shoelace(coords) < 1e-7:
                errors.append(
                    f"{os.path.basename(txt_path)}:{line_no} — Đa giác suy biến (diện tích ~ 0)."
                )
                continue

            cls_name = FAULT_CLASS_ID_TO_NAME[cls_id]
            counts[cls_name] += 1
            coords_str = " ".join([f"{pt[0]:.6f} {pt[1]:.6f}" for pt in coords])
            clean_lines.append(f"{cls_id} {coords_str}\n")

    return clean_lines, counts, errors


def validate_thermal_label_directory(labels_dir: str) -> ThermalLabelValidationReport:
    """Quét toàn bộ thư mục nhãn `.txt` 4 lớp lỗi nhiệt và lập báo cáo chuẩn hóa."""
    report = ThermalLabelValidationReport()
    txt_files = sorted([f for f in os.listdir(labels_dir) if f.lower().endswith(".txt")])
    report.total_label_files = len(txt_files)

    for fn in txt_files:
        p = os.path.join(labels_dir, fn)
        clean_lines, counts, errs = validate_single_thermal_obb_file(p)
        if errs:
            report.errors.extend(errs)
        else:
            report.valid_label_files += 1
            if len(clean_lines) == 0:
                report.background_normal_only_files += 1
            for k, v in counts.items():
                report.class_counts[k] += v
                report.total_obb_boxes += v

    return report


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
    sensor_w_mm = 640 * 0.012  # 7.680 mm
    sensor_h_mm = 512 * 0.012  # 6.144 mm
    focal_mm = 9.0 if uav_camera_model == "DJI_M2EA" else 13.5

    ground_w_m = agl_m * (sensor_w_mm / focal_mm)
    ground_h_m = agl_m * (sensor_h_mm / focal_mm)
    hw, hh = ground_w_m / 2.0, ground_h_m / 2.0
    local_corners = np.array(
        [[-hw, hh], [hw, hh], [hw, -hh], [-hw, -hh]], dtype=np.float64
    )

    theta_rad = math.radians(-yaw_deg)
    cos_t, sin_t = math.cos(theta_rad), math.sin(theta_rad)
    rot_mat = np.array([[cos_t, -sin_t], [sin_t, cos_t]], dtype=np.float64)
    utm_corners = (local_corners @ rot_mat.T) + np.array([x_utm, y_utm], dtype=np.float64)
    return utm_corners, ground_w_m, ground_h_m


def run_thermal_strip_dataset_standardization(
    raw_uav_root: str,
    thermal_dataset_root: str,
    output_root: str,
    report_metrics_dir: Optional[str] = None,
    buffer_m: float = 15.0,
) -> dict:
    """
    Xử lý chuẩn hóa trực tiếp bộ `Dataset SolarGIS - Thermal` (cấu trúc dải bay `anh_khung` + `nhan_tay.json`):
      1. Chuẩn hóa 100% nhãn `nhan_tay.json` về 4 lớp chuẩn (`0..3`), ánh xạ `tt` (`dung`/`null`/`sai`)
         sang chuẩn QC (`HUMAN_CONFIRMED` / `PENDING_QC` / `QC_REJECTED`) và phân hạng `iec_coa_class`.
      2. Khớp 100% ảnh khung nhiệt sang ảnh R-JPEG `_T.JPG` gốc trong `Dataset gốc` để khôi phục
         tọa độ GPS (EPSG:32649), AGL, Yaw, RTK, GSD nhiệt và Camera Ground Footprint.
      3. Chia tập cách ly không gian 15m (`footprint_strict`, 0% rò rỉ) theo từng nhà máy
         (`TN19`, `TNDL`, `TT12`) và sao chép ảnh R-JPEG `_T.JPG` gốc vào `train/valid/test`.
    """
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32649", always_xy=True)

    standardized_annotations: List[dict] = []
    ann_summary_by_strip: Dict[str, dict] = {}
    qc_map = {"dung": "HUMAN_CONFIRMED", None: "PENDING_QC", "sai": "QC_REJECTED"}

    frame_records: List[dict] = []
    unmatched_frames: List[str] = []

    for strip_name, (plant_code, raw_rel_dir) in THERMAL_STRIP_TO_RAW_SUBDIR.items():
        strip_dir = os.path.join(thermal_dataset_root, strip_name)
        if not os.path.isdir(strip_dir):
            continue

        # 1. Chuẩn hóa nhãn `nhan_tay.json`
        json_path = os.path.join(strip_dir, "nhan_tay.json")
        if os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as fh:
                raw_anns = json.load(fh)
            cls_cnt = collections.Counter()
            qc_cnt = collections.Counter()
            valid_cls_cnt = collections.Counter()

            for item in raw_anns:
                lop = str(item.get("lop", "")).strip()
                if lop not in FAULT_CLASS_NAME_TO_ID:
                    raise ValueError(f"[{strip_name}] Lớp lỗi không hợp lệ trong nhan_tay.json: {lop}")
                cls_id = FAULT_CLASS_NAME_TO_ID[lop]
                tt_raw = item.get("tt", None)
                qc_status = qc_map.get(tt_raw, "PENDING_QC")
                # Phân hạng CoA tối thiểu dựa theo hình thái (Bypass/ModuleOpenCircuit luôn là CoA 3)
                min_coa = 3 if lop in ("Bypass", "ModuleOpenCircuit") else 2

                cls_cnt[lop] += 1
                qc_cnt[qc_status] += 1
                if qc_status != "QC_REJECTED":
                    valid_cls_cnt[lop] += 1

                standardized_annotations.append(
                    {
                        "plant_code": plant_code,
                        "strip_name": strip_name,
                        "ann_id": str(item.get("id", "")),
                        "panel_code_raw": str(item.get("ma_tam", "")),
                        "class_id": cls_id,
                        "fault_class": lop,
                        "severity_rank": SEVERITY_RANK[lop],
                        "min_iec_coa_class": min_coa,
                        "qc_status": qc_status,
                        "manual_drawn": bool(item.get("tu_ve", False)),
                        "quad_ortho_px": json.dumps(item.get("q_px_nen", [])),
                    }
                )

            ann_summary_by_strip[strip_name] = {
                "plant_code": plant_code,
                "total_raw_annotations": len(raw_anns),
                "qc_counts": dict(qc_cnt),
                "raw_class_counts": dict(cls_cnt),
                "retained_non_rejected_class_counts": dict(valid_cls_cnt),
            }

        # 2. Khớp 100% ảnh `anh_khung/*.jpg` sang ảnh R-JPEG `_T.JPG` gốc trong `Dataset gốc`
        raw_dir = os.path.join(raw_uav_root, raw_rel_dir)
        raw_by_seq: Dict[str, str] = {}
        for fn in os.listdir(raw_dir):
            m = RAW_THERMAL_SEQ_PATTERN.search(fn)
            if m:
                raw_by_seq[m.group(1)] = os.path.join(raw_dir, fn)

        ak_dir = os.path.join(strip_dir, "anh_khung")
        ak_files = sorted([f for f in os.listdir(ak_dir) if f.lower().endswith(".jpg")])
        for seq_idx, ak_fn in enumerate(ak_files, start=1):
            seq_str = os.path.splitext(ak_fn)[0]
            raw_t_path = raw_by_seq.get(seq_str)
            if not raw_t_path:
                unmatched_frames.append(f"{strip_name}/{ak_fn}")
                continue

            meta = read_dji_metadata_native(raw_t_path)
            x_utm, y_utm = transformer.transform(meta["lon"], meta["lat"])
            fp_corners, fp_w_m, fp_h_m = compute_thermal_ground_footprint(
                x_utm, y_utm, meta["agl_m"], meta["yaw_deg"], meta["uav_camera_model"]
            )
            gsd_audit = evaluate_thermal_gsd(meta["uav_camera_model"], meta["agl_m"])

            frame_records.append(
                {
                    "thermal_frame_id": f"{plant_code}__{strip_name}__{os.path.basename(raw_t_path)}",
                    "plant_code": plant_code,
                    "strip_name": strip_name,
                    "strip_sequence_idx": seq_idx,
                    "anh_khung_name": ak_fn,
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
                }
            )

    print(
        f"[OK] Đã khớp ảnh nhiệt gốc R-JPEG: {len(frame_records)}/{len(frame_records) + len(unmatched_frames)} "
        f"(Không khớp: {len(unmatched_frames)})"
    )

    # 3. Chia tập cách ly 15m theo Thermal Camera Ground Footprint (0% rò rỉ) trên từng nhà máy
    per_plant_split_stats: Dict[str, dict] = {}
    for plant in sorted(set(r["plant_code"] for r in frame_records)):
        p_recs = [r for r in frame_records if r["plant_code"] == plant]
        xs = np.array([r["gps_x_utm"] for r in p_recs], dtype=np.float64)
        fp_xmins = np.array([r["fp_xmin_utm"] for r in p_recs], dtype=np.float64)
        fp_xmaxs = np.array([r["fp_xmax_utm"] for r in p_recs], dtype=np.float64)
        b1_lo, b1_hi, b2_lo, b2_hi, stats = find_optimal_split_bounds(
            xs, fp_xmins, fp_xmaxs, buffer_m=buffer_m, mode="footprint"
        )
        for r in p_recs:
            if r["fp_xmax_utm"] < b1_lo:
                r["split_15m"] = "train"
            elif r["fp_xmin_utm"] > b1_hi and r["fp_xmax_utm"] < b2_lo:
                r["split_15m"] = "valid"
            elif r["fp_xmin_utm"] > b2_hi:
                r["split_15m"] = "test"
            else:
                r["split_15m"] = "buffer_15m_dropped"

        tr_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "train")
        va_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "valid")
        va_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "valid")
        te_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "test")
        gap_tr_va = round(va_min - tr_max, 2)
        gap_va_te = round(te_min - va_max, 2)
        assert gap_tr_va >= buffer_m and gap_va_te >= buffer_m
        per_plant_split_stats[plant] = {
            **stats,
            "min_gap_train_valid_m": gap_tr_va,
            "min_gap_valid_test_m": gap_va_te,
        }
        print(
            f"  [VERIFY THERMAL {plant}] Train={stats['train']}, Valid={stats['valid']}, "
            f"Test={stats['test']}, Drop={stats['buffer_dropped']} | "
            f"Gap thực: {gap_tr_va}m & {gap_va_te}m (>= {buffer_m}m -> 0% rò rỉ!)"
        )

    # 4. Xuất bộ ảnh R-JPEG `_T.JPG` gốc đã chia tập 15m vào `output_root` (cục bộ, gitignored)
    for sp in ["train", "valid", "test", "buffer_15m_dropped"]:
        sp_dir = os.path.join(output_root, sp)
        if os.path.exists(sp_dir):
            shutil.rmtree(sp_dir)
        os.makedirs(os.path.join(sp_dir, "images"), exist_ok=True)
        os.makedirs(os.path.join(sp_dir, "labels"), exist_ok=True)

    for r in frame_records:
        sp = r["split_15m"]
        dst_img = os.path.join(output_root, sp, "images", r["thermal_frame_id"])
        shutil.copy2(r["raw_t_path"], dst_img)

    with open(os.path.join(output_root, "data.yaml"), "w", encoding="utf-8") as fh:
        fh.write(
            f"path: {output_root.replace(os.sep, '/')}\n"
            f"train: train/images\n"
            f"val: valid/images\n"
            f"test: test/images\n"
            f"nc: 4\n"
            f'names: ["SingleHotSpot", "MultiHotSpot", "Bypass", "ModuleOpenCircuit"]\n'
        )

    # Xuất manifest & nhãn chuẩn hóa (không chứa đường dẫn máy cá nhân)
    manifest_cols = [
        "thermal_frame_id",
        "plant_code",
        "strip_name",
        "strip_sequence_idx",
        "anh_khung_name",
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
        "split_15m",
    ]
    export_dirs = [output_root]
    if report_metrics_dir:
        os.makedirs(report_metrics_dir, exist_ok=True)
        export_dirs.append(report_metrics_dir)

    tot_tr = sum(1 for r in frame_records if r["split_15m"] == "train")
    tot_va = sum(1 for r in frame_records if r["split_15m"] == "valid")
    tot_te = sum(1 for r in frame_records if r["split_15m"] == "test")
    tot_drop = sum(1 for r in frame_records if r["split_15m"] == "buffer_15m_dropped")
    kept = tot_tr + tot_va + tot_te

    total_qc = collections.Counter(a["qc_status"] for a in standardized_annotations)
    total_raw_cls = collections.Counter(a["fault_class"] for a in standardized_annotations)
    total_retained_cls = collections.Counter(
        a["fault_class"] for a in standardized_annotations if a["qc_status"] != "QC_REJECTED"
    )
    total_confirmed_cls = collections.Counter(
        a["fault_class"] for a in standardized_annotations if a["qc_status"] == "HUMAN_CONFIRMED"
    )

    summary = {
        "dataset_format": "THERMAL_STRIP_ANH_KHUNG_NHAN_TAY_JSON",
        "total_thermal_frames_matched": len(frame_records),
        "unmatched_frames": len(unmatched_frames),
        "buffer_m": buffer_m,
        "split_15m_overall": {
            "kept_frames": kept,
            "dropped_in_buffer": tot_drop,
            "train": tot_tr,
            "train_pct": round(tot_tr / kept * 100.0, 2) if kept else 0.0,
            "valid": tot_va,
            "valid_pct": round(tot_va / kept * 100.0, 2) if kept else 0.0,
            "test": tot_te,
            "test_pct": round(tot_te / kept * 100.0, 2) if kept else 0.0,
        },
        "split_15m_per_plant": per_plant_split_stats,
        "annotations_4class_standardized": {
            "total_raw_annotations": len(standardized_annotations),
            "qc_status_counts": dict(total_qc),
            "raw_class_counts": dict(total_raw_cls),
            "retained_non_rejected_class_counts": dict(total_retained_cls),
            "human_confirmed_class_counts": dict(total_confirmed_cls),
            "per_strip": ann_summary_by_strip,
        },
    }

    for d in export_dirs:
        with open(os.path.join(d, "thermal_split_manifest_15m.csv"), "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=manifest_cols)
            w.writeheader()
            for r in frame_records:
                w.writerow({k: r[k] for k in manifest_cols})

        with open(os.path.join(d, "thermal_4class_standardized_annotations.csv"), "w", newline="", encoding="utf-8-sig") as fh:
            if standardized_annotations:
                w = csv.DictWriter(fh, fieldnames=list(standardized_annotations[0].keys()))
                w.writeheader()
                w.writerows(standardized_annotations)

        with open(os.path.join(d, "thermal_dataset_standardization_summary.json"), "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Đầu việc 1.5: Chuẩn hóa bộ nhãn 4 lớp lỗi nhiệt & chia tập cách ly 15m"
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

    res = run_thermal_strip_dataset_standardization(
        raw_uav_root=args.raw_root,
        thermal_dataset_root=args.thermal_labeled_root,
        output_root=args.output_root,
        report_metrics_dir=args.report_metrics_dir,
        buffer_m=args.buffer_m,
    )
    print("\n" + "=" * 72)
    print("[HOÀN TẤT CHUẨN HÓA DATASET NHIỆT & CHIA TẬP CÁCH LY 15M]")
    print(json.dumps(res["split_15m_overall"], ensure_ascii=False, indent=2))
    print(json.dumps(res["annotations_4class_standardized"]["qc_status_counts"], ensure_ascii=False, indent=2))
    print(json.dumps(res["annotations_4class_standardized"]["human_confirmed_class_counts"], ensure_ascii=False, indent=2))
    print("=" * 72)
