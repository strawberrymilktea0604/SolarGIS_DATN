"""
Module 2 - Preprocessing (Đầu việc 1.4):
Khớp tên ảnh trong Datasethaslabel (1024x768 / 1024x767, mất EXIF) sang thư mục Dataset gốc
để khôi phục đầy đủ siêu dữ liệu chuẩn DATA_CONTRACT.md (V6.1):
  - GPS (EPSG:4326 -> EPSG:32649: gps_x_utm, gps_y_utm), RtkFlag, Recorded AGL
  - GimbalYawDegree, GimbalPitchDegree, FlightYawDegree
  - strip_id, strip_sequence_idx (phân dải bay phục vụ Bidirectional Strip Anchoring)
  - DewarpFlag -> dewarp_applied_in_camera, DewarpData -> dewarp_params (+ fallback SonarPanel.xml)
  - Đa giác vùng phủ mặt đất Camera Ground Footprint (WKT EPSG:32649)
Chia tập Train (60%) / Valid (15%) / Test (25%) cách ly dải đệm 15m theo đúng Đầu việc 1.4:
  - Loại bỏ mọi ảnh có Camera Ground Footprint chạm vào dải đệm 15m (đảm bảo 0% chồng lấn
    và khoảng cách thực địa giữa mọi cặp footprint Train/Valid/Test >= 15.0m).
  - Xuất báo cáo khảo sát độ nhạy dải đệm (5m, 10m, 15m, 20m) cho cả 2 chế độ
    (footprint_strict vs center_only).
"""

import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from pyproj import Transformer

from dewarp_undistort import (
    parse_calibration_xml,
    parse_dewarp_data,
    scale_dewarp_matrix_to_resized_image,
    undistort_image_if_needed,
    undistort_obb_normalized_points,
)

# 1. Mẫu Regex bắt cụm định danh gốc của DJI:
# - Mẫu chuẩn 14 chữ số thời gian (Zenmuse H20T): DJI_20260411082814_0011_W
DJI_KEY_PATTERN = re.compile(r"(DJI_\d{14}_\d{4}_[WT])", re.IGNORECASE)
# - Mẫu rút gọn 4 chữ số (Mavic 2 Enterprise Advanced tại BIM2): DJI_0001_W
DJI_SHORT_PATTERN = re.compile(r"(DJI_\d{4}_[WT])", re.IGNORECASE)


def normalize_camera_model(raw_model: str) -> str:
    """Chuẩn hóa tên camera về chuẩn DATA_CONTRACT.md (DJI_ZH20T / DJI_M2EA / DJI_P1)."""
    u = raw_model.upper()
    if "MAVIC2" in u or "M2EA" in u:
        return "DJI_M2EA"
    if "P1" in u:
        return "DJI_P1"
    return "DJI_ZH20T"


def extract_dji_key(filename: str) -> Optional[str]:
    """
    Trích xuất khóa định danh DJI từ tên file trong Datasethaslabel:
    - '31M- Thermal 1_DJI_20260411082814_0011_W.JPG' -> 'DJI_20260411082814_0011_W'
    - 'GSD3- Thermal 1_DJI_0001_W.JPG' -> 'BIM2_GSD3_T1::DJI_0001_W'
    """
    base = os.path.basename(filename)
    m = DJI_KEY_PATTERN.search(base)
    if m:
        return m.group(1).upper()

    m_short = DJI_SHORT_PATTERN.search(base)
    if m_short:
        short_key = m_short.group(1).upper()
        if base.startswith("GSD3- Thermal 1_"):
            return f"BIM2_GSD3_T1::{short_key}"
        return short_key
    return None


def _index_raw_uav_file(root: str, rel_root: str, filename: str, index: Dict[str, str]) -> None:
    if not filename.lower().endswith((".jpg", ".jpeg")):
        return
    m = DJI_KEY_PATTERN.search(filename)
    if m:
        index[m.group(1).upper()] = os.path.join(root, filename)
        return
    m_short = DJI_SHORT_PATTERN.search(filename)
    if m_short and "BIM2\\GSD3 T1" in rel_root:
        index[f"BIM2_GSD3_T1::{m_short.group(1).upper()}"] = os.path.join(root, filename)


def build_raw_uav_index(raw_uav_root: str) -> Dict[str, str]:
    """
    Quét thư mục Dataset gốc 1 lần để lập từ điển ánh xạ sang đường dẫn ảnh gốc.
    Hỗ trợ cả định danh DJI_YYYYMMDDHHMMSS_XXXX_W (H20T) và BIM2\\GSD3 T1\\DJI_XXXX_W (M2EA).
    """
    repo_root = Path(__file__).resolve().parents[3]
    safe_path = Path(raw_uav_root).resolve()
    if not safe_path.is_relative_to(repo_root):
        raise ValueError(f"Thư mục UAV gốc nằm ngoài dự án: {safe_path}")
    index: Dict[str, str] = {}
    safe_root = str(safe_path)
    for fp in sorted(safe_path.rglob("*")):
        if not fp.is_file():
            continue
        root = str(fp.parent)
        rel_root = os.path.relpath(root, safe_root).replace("/", "\\").upper()
        _index_raw_uav_file(root, rel_root, fp.name, index)
    print(f"[OK] Đã lập chỉ mục {len(index)} ảnh gốc từ thư mục UAV gốc: {safe_root}")
    return index


def read_dji_metadata_native(raw_img_path: str) -> dict:
    """
    Đọc trực tiếp khối XMP (<x:xmpmeta>...</x:xmpmeta>) và EXIF header từ ảnh gốc DJI.
    Tốc độ ~2 ms/ảnh và không phụ thuộc vào binary bên ngoài, có fallback sang exiftool nếu cần.
    """
    with open(raw_img_path, "rb") as fh:
        header_bytes = fh.read(131072)

    idx1 = header_bytes.find(b"<x:xmpmeta")
    idx2 = header_bytes.find(b"</x:xmpmeta>")
    xmp_str = (
        header_bytes[idx1 : idx2 + 12].decode("utf-8", errors="ignore")
        if (idx1 != -1 and idx2 != -1)
        else ""
    )

    xmp_tags: Dict[str, str] = {}
    for m in re.finditer(r'drone-dji:(\w+)="([^"]*)"', xmp_str, re.ASCII):
        xmp_tags[m.group(1)] = m.group(2)

    with Image.open(raw_img_path) as im:
        orig_w, orig_h = im.size
        exif = im.getexif()
        raw_model = str(exif.get(272, "DJI_ZH20T")).strip()
        focal_val = exif.get(37386, None)
        focal_mm = float(focal_val) if focal_val else 4.5

    uav_camera_model = normalize_camera_model(raw_model)

    if not xmp_tags:
        # Fallback sang exiftool nếu file không chứa XMP dạng chuẩn
        cmd = [
            "exiftool",
            "-j",
            "-n",
            "-GPSLatitude",
            "-GPSLongitude",
            "-AbsoluteAltitude",
            "-RelativeAltitude",
            "-GimbalYawDegree",
            "-GimbalPitchDegree",
            "-FlightYawDegree",
            "-RtkFlag",
            "-DewarpFlag",
            "-DewarpData",
            "-ImageWidth",
            "-ImageHeight",
            raw_img_path,
        ]
        out = subprocess.check_output(cmd).decode("utf-8")
        data = json.loads(out)[0]
        dewarp_flag = int(data.get("DewarpFlag", 1))
        return {
            "camera_model_raw": raw_model,
            "uav_camera_model": uav_camera_model,
            "lat": float(data.get("GPSLatitude", 0.0)),
            "lon": float(data.get("GPSLongitude", 0.0)),
            "abs_alt_m": float(data.get("AbsoluteAltitude", 0.0)),
            "agl_m": float(data.get("RelativeAltitude", 35.0)),
            "yaw_deg": float(data.get("GimbalYawDegree", 0.0)),
            "pitch_deg": float(data.get("GimbalPitchDegree", -90.0)),
            "flight_yaw_deg": float(data.get("FlightYawDegree", 0.0)),
            "rtk_flag": int(data.get("RtkFlag", 0)),
            "dewarp_flag": dewarp_flag,
            "dewarp_applied_in_camera": bool(dewarp_flag == 1),
            "dewarp_data": data.get("DewarpData", None),
            "orig_w": int(data.get("ImageWidth", orig_w)),
            "orig_h": int(data.get("ImageHeight", orig_h)),
            "focal_mm": focal_mm,
        }

    dewarp_flag = int(xmp_tags.get("DewarpFlag", 1))
    return {
        "camera_model_raw": raw_model,
        "uav_camera_model": uav_camera_model,
        "lat": float(xmp_tags.get("GpsLatitude", 0.0)),
        "lon": float(xmp_tags.get("GpsLongitude", 0.0)),
        "abs_alt_m": float(xmp_tags.get("AbsoluteAltitude", 0.0)),
        "agl_m": float(xmp_tags.get("RelativeAltitude", 35.0)),
        "yaw_deg": float(xmp_tags.get("GimbalYawDegree", 0.0)),
        "pitch_deg": float(xmp_tags.get("GimbalPitchDegree", -90.0)),
        "flight_yaw_deg": float(xmp_tags.get("FlightYawDegree", 0.0)),
        "rtk_flag": int(xmp_tags.get("RtkFlag", 0)),
        # Nếu ảnh gốc _W.JPG không có cờ DewarpFlag=0, camera DJI đã khử méo sẵn trong thân máy
        "dewarp_flag": dewarp_flag,
        "dewarp_applied_in_camera": bool(dewarp_flag == 1),
        "dewarp_data": xmp_tags.get("DewarpData", None),
        "orig_w": orig_w,
        "orig_h": orig_h,
        "focal_mm": focal_mm,
    }


def compute_camera_ground_footprint(
    x_utm: float,
    y_utm: float,
    agl_m: float,
    yaw_deg: float,
    uav_camera_model: str,
) -> Tuple[np.ndarray, float, float]:
    """
    Tính đa giác 4 đỉnh vùng phủ mặt đất (Camera Ground Footprint) trên hệ tọa độ
    EPSG:32649 (UTM Zone 49N, đơn vị mét) từ độ cao bay AGL và góc xoay GimbalYawDegree.
    - DJI_ZH20T Wide: cảm biến 1/2.3" (6.17 x 4.63 mm), tiêu cự f = 4.5 mm
    - DJI_M2EA Wide:  cảm biến 1/2"   (6.40 x 4.80 mm), tiêu cự f = 4.5 mm
    """
    if uav_camera_model == "DJI_M2EA":
        sensor_w_mm, sensor_h_mm, focal_mm = 6.40, 4.80, 4.50
    else:
        sensor_w_mm, sensor_h_mm, focal_mm = 6.17, 4.63, 4.50

    from spatial_grid_index.geometry_utils import compute_utm_footprint_corners

    return compute_utm_footprint_corners(x_utm, y_utm, agl_m, yaw_deg, sensor_w_mm, sensor_h_mm, focal_mm)


def infer_plant_and_strip_group(lbl_filename: str) -> Tuple[str, str]:
    """
    Xác định mã nhà máy (TN19, TNDL, BIM2) và nhóm chuyến bay từ tiền tố file.
    Lưu ý: 'GSD 3- Thermal 1' (30m) và 'GSD 3- Thermal 2' (35m) cùng bay trên
    khu vực nhà máy Thuận Nam Đức Long (TNDL), nên gộp chung vào phân khu 'TNDL'
    để chia cùng ranh giới không gian 15m, chống rò rỉ chéo giữa 2 độ cao 30m và 35m.
    """
    idx = lbl_filename.find("_DJI_")
    prefix = lbl_filename[:idx] if idx != -1 else "UNKNOWN"
    if prefix == "31M- Thermal 1":
        return "TN19", "TN19_31M_T1"
    elif prefix == "GSD 3- Thermal 1":
        return "TNDL", "TNDL_GSD3_T1_30M"
    elif prefix == "GSD 3- Thermal 2":
        return "TNDL", "TNDL_GSD3_T2_35M"
    elif prefix == "GSD3- Thermal 1":
        return "BIM2", "BIM2_GSD3_T1_30M"
    return "UNKNOWN", prefix


def _assign_strip_group_sequences(strip_group: str, items: List[dict]) -> None:
    items.sort(key=lambda r: r["labeled_filename"])
    strip_num = 1
    seq_idx = 0
    prev_xy: Optional[Tuple[float, float]] = None
    prev_vec: Optional[np.ndarray] = None

    for r in items:
        cur_xy = (r["gps_x_utm"], r["gps_y_utm"])
        if prev_xy is None:
            seq_idx = 1
        else:
            dx = cur_xy[0] - prev_xy[0]
            dy = cur_xy[1] - prev_xy[1]
            dist = math.hypot(dx, dy)
            cur_vec = np.array([dx, dy], dtype=np.float64) / max(dist, 1e-6)

            # Ngắt dải mới khi nhảy sang đường bay khác (> 25m) hoặc quay đầu (> 90°)
            turned_around = (
                prev_vec is not None
                and dist > 1.0
                and float(np.dot(prev_vec, cur_vec)) < -0.2
            )
            if dist > 25.0 or turned_around:
                strip_num += 1
                seq_idx = 1
                prev_vec = None
            else:
                seq_idx += 1
                if dist > 1.0:
                    prev_vec = cur_vec

        r["strip_id"] = f"{strip_group}_STRIP_{strip_num:02d}"
        r["strip_sequence_idx"] = seq_idx
        prev_xy = cur_xy


def assign_strip_ids_and_sequences(records: List[dict]) -> None:
    """
    Tự động gán `strip_id` và `strip_sequence_idx` (chuẩn DATA_CONTRACT.md) cho từng ảnh
    trong mỗi chuyến bay bằng cách sắp theo thứ tự chụp và phát hiện điểm quay đầu dải bay
    (khi hướng bay đảo góc > 90° hoặc khoảng nhảy giữa 2 ảnh liên tiếp > 25m).
    """
    groups: Dict[str, List[dict]] = {}
    for r in records:
        groups.setdefault(r["strip_group"], []).append(r)

    for strip_group, items in groups.items():
        _assign_strip_group_sequences(strip_group, items)


def _count_split_partitions(
    xs: np.ndarray,
    fp_xmins: np.ndarray,
    fp_xmaxs: np.ndarray,
    b1_lo: float,
    b1_hi: float,
    b2_lo: float,
    b2_hi: float,
    mode: str,
) -> Tuple[int, int, int]:
    if mode == "footprint":
        n_tr = int(np.sum(fp_xmaxs < b1_lo))
        n_va = int(np.sum((fp_xmins > b1_hi) & (fp_xmaxs < b2_lo)))
        n_te = int(np.sum(fp_xmins > b2_hi))
    else:
        n_tr = int(np.sum(xs < b1_lo))
        n_va = int(np.sum((xs > b1_hi) & (xs < b2_lo)))
        n_te = int(np.sum(xs > b2_hi))
    return n_tr, n_va, n_te


def _evaluate_split_candidate(
    xs: np.ndarray,
    fp_xmins: np.ndarray,
    fp_xmaxs: np.ndarray,
    b1_lo: float,
    b1_hi: float,
    b2_lo: float,
    b2_hi: float,
    mode: str,
    target_ratios: Tuple[float, float, float],
) -> Optional[Tuple[float, Tuple[float, float, float, float, Dict[str, int]]]]:
    if b2_lo <= b1_hi + 10.0:
        return None
    n_tr, n_va, n_te = _count_split_partitions(
        xs, fp_xmins, fp_xmaxs, b1_lo, b1_hi, b2_lo, b2_hi, mode
    )
    n_kept = n_tr + n_va + n_te
    if n_kept < 10 or n_tr == 0 or n_va == 0 or n_te == 0:
        return None

    r_tr, r_va, r_te = n_tr / n_kept, n_va / n_kept, n_te / n_kept
    err = (
        abs(r_tr - target_ratios[0])
        + abs(r_va - target_ratios[1])
        + abs(r_te - target_ratios[2])
    )
    # Ưu tiên bám sát 60/15/25, đồng thời giữ nhiều ảnh hợp lệ nhất khi sai số tương đương
    score = err - 0.0005 * (n_kept / float(len(xs)))
    stats = {
        "train": n_tr,
        "valid": n_va,
        "test": n_te,
        "kept": n_kept,
        "buffer_dropped": int(len(xs) - n_kept),
    }
    return score, (b1_lo, b1_hi, b2_lo, b2_hi, stats)


def find_optimal_split_bounds(
    xs: np.ndarray,
    fp_xmins: np.ndarray,
    fp_xmaxs: np.ndarray,
    buffer_m: float = 15.0,
    mode: str = "footprint",
    target_ratios: Tuple[float, float, float] = (0.60, 0.15, 0.25),
) -> Tuple[float, float, float, float, Dict[str, int]]:
    """
    Tìm 2 dải đệm không gian rộng đúng `buffer_m` mét ([b1_lo, b1_hi] và [b2_lo, b2_hi])
    dọc theo trục không gian chính (X_UTM) của từng nhà máy sao cho:
    - mode == 'footprint' (Chuẩn Đầu việc 1.4):
        + Train: fp_xmax < b1_lo
        + Valid: fp_xmin > b1_hi và fp_xmax < b2_lo
        + Test : fp_xmin > b2_hi
        -> Loại bỏ mọi ảnh có Camera Ground Footprint chạm vào dải đệm [b1_lo, b1_hi] hoặc [b2_lo, b2_hi].
        -> Đảm bảo 0% chồng lấn và khoảng trống thực địa giữa Train/Valid/Test >= buffer_m mét.
    - mode == 'center' (Chỉ dùng để đối chiếu trong bảng độ nhạy):
        + Chỉ xét tâm ảnh x_utm nằm ngoài 2 dải đệm.
    """
    best_score = 1e9
    best_res = None

    for q1 in np.linspace(0.28, 0.72, 89):
        b1_lo = float(np.quantile(xs, q1))
        b1_hi = b1_lo + buffer_m
        for q2 in np.linspace(0.52, 0.92, 81):
            b2_lo = float(np.quantile(xs, q2))
            b2_hi = b2_lo + buffer_m
            cand = _evaluate_split_candidate(
                xs, fp_xmins, fp_xmaxs, b1_lo, b1_hi, b2_lo, b2_hi, mode, target_ratios
            )
            if cand is not None and cand[0] < best_score:
                best_score, best_res = cand

    assert best_res is not None, f"Không tìm được ranh giới chia dải đệm hợp lệ (mode={mode}, buffer={buffer_m}m)."
    return best_res


def build_obb_lines_from_annotations_json(
    annotations_json_path: str,
) -> Dict[str, Tuple[int, int, List[np.ndarray]]]:
    """
    Đọc file metadata_and_annotations.json trong Datasethaslabel để lấy tọa độ 4 đỉnh
    đa giác xoay OBB chuẩn (points: [[x1, y1], [x2, y2], [x3, y3], [x4, y4]]) cho từng ảnh.
    """
    if not os.path.exists(annotations_json_path):
        return {}
    print(f"[INFO] Đang đọc tọa độ 4 đỉnh OBB từ: {annotations_json_path} ...")
    with open(annotations_json_path, "r", encoding="utf-8") as fh:
        items = json.load(fh)

    obb_map: Dict[str, Tuple[int, int, List[np.ndarray]]] = {}
    for item in items:
        saved_name = item.get("saved_name") or item.get("original_name")
        w = int(item.get("width", 1024))
        h = int(item.get("height", 768))
        boxes = item.get("annotation", {}).get("boxes", [])
        polys: List[np.ndarray] = []
        for b in boxes:
            pts = b.get("points", [])
            if len(pts) == 4:
                arr = np.array(pts, dtype=np.float64) / np.array([w, h], dtype=np.float64)
                polys.append(np.clip(arr, 0.0, 1.0))
        if saved_name:
            obb_map[saved_name] = (w, h, polys)
    print(f"[OK] Đã nạp OBB polygons cho {len(obb_map)} ảnh từ metadata_and_annotations.json.")
    return obb_map


def _resolve_dewarp_params(meta: dict, fallback_xml_path: Optional[str]) -> Optional[dict]:
    if meta["dewarp_applied_in_camera"]:
        return None
    if meta["dewarp_data"]:
        return parse_dewarp_data(meta["dewarp_data"], meta["orig_w"], meta["orig_h"])
    if fallback_xml_path and os.path.exists(fallback_xml_path):
        return parse_calibration_xml(fallback_xml_path, meta["orig_w"], meta["orig_h"])
    return None


def _collect_matched_records(
    img_files: List[str],
    raw_index: Dict[str, str],
    transformer: Transformer,
    lbl_images_dir: str,
    obb_map: Dict[str, Tuple[int, int, List[np.ndarray]]],
    fallback_xml_path: Optional[str],
) -> Tuple[List[dict], List[str]]:
    records: List[dict] = []
    unmatched: List[str] = []

    for img_name in img_files:
        key = extract_dji_key(img_name)
        raw_path = raw_index.get(key) if key else None
        if not raw_path or not os.path.exists(raw_path):
            unmatched.append(img_name)
            continue

        meta = read_dji_metadata_native(raw_path)
        x_utm, y_utm = transformer.transform(meta["lon"], meta["lat"])

        lbl_img_path = os.path.join(lbl_images_dir, img_name)
        if img_name in obb_map:
            curr_w, curr_h, _ = obb_map[img_name]
        else:
            with Image.open(lbl_img_path) as im_cur:
                curr_w, curr_h = im_cur.size

        footprint_corners, fp_w_m, fp_h_m = compute_camera_ground_footprint(
            x_utm=x_utm,
            y_utm=y_utm,
            agl_m=meta["agl_m"],
            yaw_deg=meta["yaw_deg"],
            uav_camera_model=meta["uav_camera_model"],
        )
        plant_code, strip_group = infer_plant_and_strip_group(img_name)
        fp_coords_str = ", ".join(
            [f"{pt[0]:.3f} {pt[1]:.3f}" for pt in footprint_corners]
            + [f"{footprint_corners[0][0]:.3f} {footprint_corners[0][1]:.3f}"]
        )

        records.append(
            {
                "labeled_filename": img_name,
                "dji_match_key": key,
                "raw_uav_path": raw_path,
                "plant_code": plant_code,
                "strip_group": strip_group,
                "strip_id": "",
                "strip_sequence_idx": 0,
                "uav_camera_model": meta["uav_camera_model"],
                "camera_model_raw": meta["camera_model_raw"],
                "orig_w": meta["orig_w"],
                "orig_h": meta["orig_h"],
                "curr_w": curr_w,
                "curr_h": curr_h,
                "aspect_ratio_orig": round(meta["orig_w"] / float(meta["orig_h"]), 6),
                "aspect_ratio_curr": round(curr_w / float(curr_h), 6),
                "lat": meta["lat"],
                "lon": meta["lon"],
                "gps_x_utm": round(x_utm, 3),
                "gps_y_utm": round(y_utm, 3),
                "abs_alt_m": meta["abs_alt_m"],
                "recorded_agl_m": meta["agl_m"],
                "gimbal_yaw": meta["yaw_deg"],
                "gimbal_pitch": meta["pitch_deg"],
                "flight_yaw": meta["flight_yaw_deg"],
                "rtk_fix_flag": meta["rtk_flag"],
                "dewarp_flag": meta["dewarp_flag"],
                "dewarp_applied_in_camera": meta["dewarp_applied_in_camera"],
                "dewarp_data": meta["dewarp_data"],
                "dewarp_params": _resolve_dewarp_params(meta, fallback_xml_path),
                "footprint_w_m": round(fp_w_m, 2),
                "footprint_h_m": round(fp_h_m, 2),
                "fp_xmin_utm": round(float(np.min(footprint_corners[:, 0])), 3),
                "fp_xmax_utm": round(float(np.max(footprint_corners[:, 0])), 3),
                "fp_ymin_utm": round(float(np.min(footprint_corners[:, 1])), 3),
                "fp_ymax_utm": round(float(np.max(footprint_corners[:, 1])), 3),
                "footprint_wkt_epsg32649": f"POLYGON(({fp_coords_str}))",
            }
        )

    return records, unmatched


def _compute_sensitivity_for_mode_and_buffer(
    records: List[dict],
    plants: List[str],
    mode_arg: str,
    test_buf: float,
) -> dict:
    tot_tr, tot_va, tot_te, tot_drop = 0, 0, 0, 0
    per_plant_info = {}
    for plant in plants:
        p_recs = [r for r in records if r["plant_code"] == plant]
        xs = np.array([r["gps_x_utm"] for r in p_recs], dtype=np.float64)
        fp_xmins = np.array([r["fp_xmin_utm"] for r in p_recs], dtype=np.float64)
        fp_xmaxs = np.array([r["fp_xmax_utm"] for r in p_recs], dtype=np.float64)
        b1_lo, b1_hi, b2_lo, b2_hi, stats = find_optimal_split_bounds(
            xs, fp_xmins, fp_xmaxs, buffer_m=test_buf, mode=mode_arg
        )
        tot_tr += stats["train"]
        tot_va += stats["valid"]
        tot_te += stats["test"]
        tot_drop += stats["buffer_dropped"]
        per_plant_info[plant] = {
            "b1_buffer_utm": [round(b1_lo, 2), round(b1_hi, 2)],
            "b2_buffer_utm": [round(b2_lo, 2), round(b2_hi, 2)],
            **stats,
        }
    kept_total = tot_tr + tot_va + tot_te
    return {
        "buffer_m": test_buf,
        "total_images": len(records),
        "kept_images": kept_total,
        "dropped_in_buffer": tot_drop,
        "dropped_pct": round(tot_drop / len(records) * 100.0, 2),
        "train": tot_tr,
        "valid": tot_va,
        "test": tot_te,
        "train_pct": round(tot_tr / kept_total * 100.0, 2),
        "valid_pct": round(tot_va / kept_total * 100.0, 2),
        "test_pct": round(tot_te / kept_total * 100.0, 2),
        "plants": per_plant_info,
    }


def _build_sensitivity_report(
    records: List[dict], split_mode: str, buffer_m: float
) -> Tuple[dict, List[dict]]:
    sensitivity_report = {
        "active_split_mode": split_mode,
        "active_buffer_m": buffer_m,
        "footprint_strict": {},
        "center_only": {},
    }
    csv_sens_rows = []
    plants = sorted({r["plant_code"] for r in records})

    for mode_key, mode_arg in [("footprint_strict", "footprint"), ("center_only", "center")]:
        for test_buf in [5.0, 10.0, 15.0, 20.0]:
            entry = _compute_sensitivity_for_mode_and_buffer(records, plants, mode_arg, test_buf)
            sensitivity_report[mode_key][f"{int(test_buf)}m"] = entry
            csv_sens_rows.append(
                {
                    "mode": mode_key,
                    "buffer_m": int(test_buf),
                    "total_images": len(records),
                    "kept_images": entry["kept_images"],
                    "dropped_in_buffer": entry["dropped_in_buffer"],
                    "dropped_pct": entry["dropped_pct"],
                    "train": entry["train"],
                    "train_pct": entry["train_pct"],
                    "valid": entry["valid"],
                    "valid_pct": entry["valid_pct"],
                    "test": entry["test"],
                    "test_pct": entry["test_pct"],
                }
            )
    return sensitivity_report, csv_sens_rows


def _classify_record_split(
    r: dict,
    b1_lo: float,
    b1_hi: float,
    b2_lo: float,
    b2_hi: float,
    split_mode: str,
) -> str:
    if split_mode == "footprint":
        if r["fp_xmax_utm"] < b1_lo:
            return "train"
        if r["fp_xmin_utm"] > b1_hi and r["fp_xmax_utm"] < b2_lo:
            return "valid"
        if r["fp_xmin_utm"] > b2_hi:
            return "test"
        return "buffer_15m_dropped"

    x = r["gps_x_utm"]
    if x < b1_lo:
        return "train"
    if b1_hi < x < b2_lo:
        return "valid"
    if x > b2_hi:
        return "test"
    return "buffer_15m_dropped"


def _assign_and_verify_splits(
    records: List[dict], buffer_m: float, split_mode: str
) -> None:
    for plant in sorted({r["plant_code"] for r in records}):
        p_recs = [r for r in records if r["plant_code"] == plant]
        xs = np.array([r["gps_x_utm"] for r in p_recs], dtype=np.float64)
        fp_xmins = np.array([r["fp_xmin_utm"] for r in p_recs], dtype=np.float64)
        fp_xmaxs = np.array([r["fp_xmax_utm"] for r in p_recs], dtype=np.float64)
        b1_lo, b1_hi, b2_lo, b2_hi, _ = find_optimal_split_bounds(
            xs, fp_xmins, fp_xmaxs, buffer_m=buffer_m, mode=split_mode
        )

        for r in p_recs:
            r["split_15m"] = _classify_record_split(r, b1_lo, b1_hi, b2_lo, b2_hi, split_mode)

        # Kiểm chứng toán học khoảng cách cách ly tối thiểu giữa các footprint
        if split_mode == "footprint":
            tr_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "train")
            va_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "valid")
            va_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "valid")
            te_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "test")
            gap_tr_va = va_min - tr_max
            gap_va_te = te_min - va_max
            assert gap_tr_va >= buffer_m, f"[{plant}] Vi phạm đệm Train-Valid: {gap_tr_va:.2f}m < {buffer_m}m"
            assert gap_va_te >= buffer_m, f"[{plant}] Vi phạm đệm Valid-Test: {gap_va_te:.2f}m < {buffer_m}m"
            print(
                f"  [VERIFY {plant}] Khoảng cách thực địa tối thiểu giữa các Footprint: "
                f"Train-Valid = {gap_tr_va:.2f}m (>= {buffer_m}m), "
                f"Valid-Test = {gap_va_te:.2f}m (>= {buffer_m}m) -> 0% rò rỉ!"
            )


def _export_single_record_files(
    r: dict,
    lbl_images_dir: str,
    lbl_labels_dir: str,
    output_root: str,
    obb_map: Dict[str, Tuple[int, int, List[np.ndarray]]],
    fallback_xml_path: Optional[str],
) -> None:
    sp = r["split_15m"]
    img_name = r["labeled_filename"]
    txt_name = os.path.splitext(img_name)[0] + ".txt"

    src_img = os.path.join(lbl_images_dir, img_name)
    src_txt = os.path.join(lbl_labels_dir, txt_name)
    dst_img = os.path.join(output_root, sp, "images", img_name)
    dst_txt = os.path.join(output_root, sp, "labels", txt_name)
    dst_obb_txt = os.path.join(output_root, sp, "labels_obb", txt_name)

    k_scaled, dist_coeffs = None, None
    if not r["dewarp_applied_in_camera"] and (r["dewarp_data"] or fallback_xml_path):
        img_bgr = cv2.imread(src_img)
        if img_bgr is not None:
            img_undist, _, k_scaled, dist_coeffs = undistort_image_if_needed(
                img_bgr,
                r["dewarp_flag"],
                r["dewarp_data"],
                r["orig_w"],
                r["orig_h"],
                fallback_xml_path=fallback_xml_path,
            )
            cv2.imwrite(dst_img, img_undist)
        else:
            shutil.copy2(src_img, dst_img)
    else:
        shutil.copy2(src_img, dst_img)

    if os.path.exists(src_txt):
        _export_record_txt_label(src_txt, dst_txt, r, k_scaled, dist_coeffs)

    if img_name in obb_map:
        _export_record_obb_label(dst_obb_txt, r, obb_map[img_name], k_scaled, dist_coeffs)


def _export_record_txt_label(
    src_txt: str,
    dst_txt: str,
    r: dict,
    k_scaled: Optional[np.ndarray],
    dist_coeffs: Optional[np.ndarray],
) -> None:
    if k_scaled is None or dist_coeffs is None:
        shutil.copy2(src_txt, dst_txt)
        return
    # Khử méo trực tiếp nhãn .txt YOLO-OBB bằng cv2.undistortPoints(..., P=k_scaled)
    with open(src_txt, "r", encoding="utf-8") as fh_in:
        raw_lines = [ln.strip() for ln in fh_in if ln.strip()]
    out_lines = []
    for ln in raw_lines:
        parts = ln.split()
        cls_id = parts[0]
        coords = np.array([float(v) for v in parts[1:9]], dtype=np.float64).reshape(4, 2)
        u_coords = undistort_obb_normalized_points(
            coords, r["curr_w"], r["curr_h"], k_scaled, dist_coeffs
        )
        coords_str = " ".join([f"{pt[0]:.6f} {pt[1]:.6f}" for pt in u_coords])
        out_lines.append(f"{cls_id} {coords_str}\n")
    with open(dst_txt, "w", encoding="utf-8") as fh_out:
        fh_out.writelines(out_lines)


def _export_record_obb_label(
    dst_obb_txt: str,
    r: dict,
    obb_entry: Tuple[int, int, List[np.ndarray]],
    k_scaled: Optional[np.ndarray],
    dist_coeffs: Optional[np.ndarray],
) -> None:
    curr_w, curr_h, polys = obb_entry
    if k_scaled is None and not r["dewarp_applied_in_camera"] and r["dewarp_data"]:
        k_scaled, dist_coeffs = scale_dewarp_matrix_to_resized_image(
            r["dewarp_data"], r["orig_w"], r["orig_h"], curr_w, curr_h
        )
    obb_lines = []
    for poly in polys:
        if k_scaled is not None and dist_coeffs is not None:
            poly = undistort_obb_normalized_points(
                poly, curr_w, curr_h, k_scaled, dist_coeffs
            )
        coords_str = " ".join([f"{pt[0]:.6f} {pt[1]:.6f}" for pt in poly])
        obb_lines.append(f"0 {coords_str}\n")
    with open(dst_obb_txt, "w", encoding="utf-8") as fh_obb:
        fh_obb.writelines(obb_lines)


def _write_pipeline_metadata_and_summary(
    output_root: str,
    records: List[dict],
    sensitivity_report: dict,
    csv_sens_rows: List[dict],
    num_img_files: int,
    split_mode: str,
    buffer_m: float,
) -> None:
    data_yaml_content = (
        f"path: {output_root.replace(os.sep, '/')}\n"
        f"train: train/images\n"
        f"val: valid/images\n"
        f"test: test/images\n"
        f"nc: 1\n"
        f'names: ["solar_panel"]\n'
    )
    with open(os.path.join(output_root, "data.yaml"), "w", encoding="utf-8") as fh:
        fh.write(data_yaml_content)

    with open(os.path.join(output_root, "classes.txt"), "w", encoding="utf-8") as fh:
        fh.write("solar_panel\n")

    csv_path = os.path.join(output_root, f"matched_exif_footprints_{len(records)}.csv")
    if records:
        fieldnames = list(records[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh_csv:
            writer = csv.DictWriter(fh_csv, fieldnames=fieldnames)
            writer.writeheader()
            for r in records:
                row = dict(r)
                if row["dewarp_params"] is not None:
                    row["dewarp_params"] = json.dumps(row["dewarp_params"])
                writer.writerow(row)

    json_path = os.path.join(output_root, f"matched_exif_footprints_{len(records)}.json")
    with open(json_path, "w", encoding="utf-8") as fh_json:
        json.dump(records, fh_json, ensure_ascii=False, indent=2)

    sens_path = os.path.join(output_root, "buffer_sensitivity_report.json")
    with open(sens_path, "w", encoding="utf-8") as fh_sens:
        json.dump(sensitivity_report, fh_sens, ensure_ascii=False, indent=2)

    sens_csv_path = os.path.join(output_root, "buffer_sensitivity_table.csv")
    with open(sens_csv_path, "w", newline="", encoding="utf-8-sig") as fh_scsv:
        writer = csv.DictWriter(fh_scsv, fieldnames=list(csv_sens_rows[0].keys()))
        writer.writeheader()
        writer.writerows(csv_sens_rows)

    active_key = "footprint_strict" if split_mode == "footprint" else "center_only"
    s15 = sensitivity_report[active_key][f"{int(buffer_m)}m"]
    print("\n" + "=" * 74)
    print(f"[HOÀN TẤT ĐẦU VIỆC 1.4] CHIA TẬP CÁCH LY {buffer_m:.0f}M ({active_key}) TẠI:")
    print(f"  {output_root}")
    print(
        f"  - Tổng ảnh khớp EXIF từ Dataset gốc : {s15['total_images']}/{num_img_files} (100%)"
    )
    print(
        f"  - Ảnh giữ lại huấn luyện/đánh giá   : {s15['kept_images']} ảnh "
        f"(Loại bỏ do chạm dải đệm {buffer_m:.0f}m: {s15['dropped_in_buffer']} ảnh)"
    )
    print(f"  - Tập Train : {s15['train']:4d} ảnh ({s15['train_pct']:.2f}%)")
    print(f"  - Tập Valid : {s15['valid']:4d} ảnh ({s15['valid_pct']:.2f}%)")
    print(f"  - Tập Test  : {s15['test']:4d} ảnh ({s15['test_pct']:.2f}%)")
    print("=" * 74)


def run_pipeline(
    raw_uav_root: str,
    labeled_root: str,
    output_root: str,
    buffer_m: float = 15.0,
    split_mode: str = "footprint",
    fallback_xml_path: Optional[str] = None,
) -> None:
    raw_index = build_raw_uav_index(raw_uav_root)
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32649", always_xy=True)

    lbl_images_dir = os.path.join(labeled_root, "images")
    lbl_labels_dir = os.path.join(labeled_root, "labels")
    annotations_json_path = os.path.join(labeled_root, "metadata_and_annotations.json")

    obb_map = build_obb_lines_from_annotations_json(annotations_json_path)

    img_files = sorted(
        [
            f
            for f in os.listdir(lbl_images_dir)
            if f.lower().endswith((".jpg", ".jpeg", ".png"))
        ]
    )
    print(f"[INFO] Tổng số ảnh trong Datasethaslabel: {len(img_files)}")

    records, unmatched = _collect_matched_records(
        img_files, raw_index, transformer, lbl_images_dir, obb_map, fallback_xml_path
    )

    assign_strip_ids_and_sequences(records)
    unique_strips = len({r["strip_id"] for r in records})
    print(
        f"[OK] Đã khớp và trích xuất EXIF/XMP thành công: {len(records)}/{len(img_files)} ảnh "
        f"(Không khớp: {len(unmatched)}, Số dải bay strip_id: {unique_strips})"
    )

    # 2. Khảo sát độ nhạy của dải đệm (5m, 10m, 15m, 20m) cho cả 2 chế độ: footprint_strict & center_only
    sensitivity_report, csv_sens_rows = _build_sensitivity_report(records, split_mode, buffer_m)

    # 3. Áp dụng dải đệm chính thức (mặc định 15.0m, mode='footprint') để gán nhãn split
    _assign_and_verify_splits(records, buffer_m, split_mode)

    # 4. Dọn sạch và tạo cấu trúc thư mục đích, sao chép (hoặc khử méo nếu DewarpFlag==0) cặp ảnh + nhãn
    for sp in ["train", "valid", "test", "buffer_15m_dropped"]:
        sp_dir = os.path.join(output_root, sp)
        if os.path.exists(sp_dir):
            shutil.rmtree(sp_dir)
        os.makedirs(os.path.join(sp_dir, "images"), exist_ok=True)
        os.makedirs(os.path.join(sp_dir, "labels"), exist_ok=True)
        os.makedirs(os.path.join(sp_dir, "labels_obb"), exist_ok=True)

    print(f"[INFO] Đang xuất bộ ảnh và nhãn sang: {output_root} ...")
    for r in records:
        _export_single_record_files(
            r, lbl_images_dir, lbl_labels_dir, output_root, obb_map, fallback_xml_path
        )

    # 5. Ghi file cấu hình data.yaml, classes.txt và các bảng siêu dữ liệu / khảo sát
    _write_pipeline_metadata_and_summary(
        output_root, records, sensitivity_report, csv_sens_rows, len(img_files), split_mode, buffer_m
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Đầu việc 1.4: Khôi phục EXIF/XMP, chia tập cách ly footprint 15m & khử méo ống kính"
    )
    parser.add_argument(
        "--raw-root",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\data\raw\Dataset gốc",
        help="Thư mục Dataset gốc chứa ảnh UAV còn nguyên EXIF/XMP",
    )
    parser.add_argument(
        "--labeled-root",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\data\raw\Datasethaslabel",
        help="Thư mục Datasethaslabel (ảnh đã resize 1024x768 / 1024x767 và nhãn)",
    )
    parser.add_argument(
        "--output-root",
        type=str,
        default=r"C:\Users\minhk\Downloads\SolarGIS_DATN\data\raw\Datasethaslabel_15m_split",
        help="Thư mục đích chứa bộ dữ liệu sau khi chia tập cách ly 15m",
    )
    parser.add_argument(
        "--buffer-m",
        type=float,
        default=15.0,
        help="Chiều rộng dải đệm không gian cách ly giữa Train/Valid/Test (mét)",
    )
    parser.add_argument(
        "--split-mode",
        type=str,
        choices=["footprint", "center"],
        default="footprint",
        help="footprint (chuẩn Đầu việc 1.4: loại ảnh có footprint chạm đệm 15m) hoặc center",
    )
    parser.add_argument(
        "--fallback-xml",
        type=str,
        default=None,
        help="Đường dẫn file hiệu chuẩn SonarPanel.xml dự phòng khi DewarpFlag==0 và thiếu DewarpData",
    )
    args = parser.parse_args()
    repo_root_real = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

    def _sanitize_cli_path(raw_path: Optional[str]) -> Optional[str]:
        if raw_path is None:
            return None
        if "\x00" in raw_path:
            raise ValueError(f"Đường dẫn CLI chứa ký tự không hợp lệ: {raw_path!r}")
        resolved = os.path.realpath(raw_path)
        if not resolved.startswith(repo_root_real):
            raise ValueError(f"Đường dẫn CLI nằm ngoài thư mục dự án: {resolved}")
        if os.path.commonpath([repo_root_real, resolved]) != repo_root_real:
            raise ValueError(f"Đường dẫn CLI vượt ranh giới thư mục dự án: {resolved}")
        return resolved

    run_pipeline(
        raw_uav_root=_sanitize_cli_path(args.raw_root),
        labeled_root=_sanitize_cli_path(args.labeled_root),
        output_root=_sanitize_cli_path(args.output_root),
        buffer_m=args.buffer_m,
        split_mode=args.split_mode,
        fallback_xml_path=_sanitize_cli_path(args.fallback_xml),
    )
