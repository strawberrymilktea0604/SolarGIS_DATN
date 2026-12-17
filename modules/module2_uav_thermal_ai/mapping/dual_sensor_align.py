#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 2 - Mapping (Đầu việc 3.2 — Thành viên 2):
Thuật toán Ghép cặp Nội tại (Intra-pair RGB–Thermal Alignment) Độc lập theo Từng Độ cao (31m, 35m, 42m).

Chuẩn theo bản đặc tả V6.2, DATA_CONTRACT.md (V6.1) và Kế hoạch phân công Đầu việc 3.2:
1. Tích hợp bước khử méo ống kính `DewarpData` (`DewarpFlag`, gốc tâm `(W/2, H/2)`,
   `cv2.undistortPoints(..., P=K)`) từ Đầu việc 1.4 trước khi đồng trục RGB–Nhiệt.
2. Hiệu chuẩn và quản lý bộ ma trận đồng trục Dual-sensor Homography riêng biệt
   H_thermal->rgb^(h) (3x3) cho 3 tầng độ cao h ∈ {31m, 35m, 42m} (DJI Zenmuse H20T:
   Thermal 640x512 -> RGB 4056x3040) để triệt tiêu lệch thị sai (parallax) theo độ cao.
3. Chiếu 4 đỉnh khung lỗi nhiệt OBB từ ảnh `_T.JPG` sang hệ tọa độ pixel ảnh `_W.JPG`,
   ghép với tấm pin RGB (đầu ra AI 2A) có chỉ số `Skew-IoU` lớn nhất (>= 0.50).
4. Tính khoảng cách từ tâm tấm pin tới tâm quang học của ảnh (`dist_to_image_center_px`)
   phục vụ bước chọn ảnh nadir nhất (Multi-View Deduplication) ở Tuần 5.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from shapely.geometry import Polygon

try:
    from modules.module2_uav_thermal_ai.preprocessing.dewarp_undistort import (
        build_camera_matrices_from_params,
        scale_dewarp_matrix_to_resized_image,
        undistort_obb_normalized_points,
    )
except ImportError:
    # Hỗ trợ chạy trực tiếp script từ thư mục con
    import sys

    _ROOT = Path(__file__).resolve().parents[3]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from modules.module2_uav_thermal_ai.preprocessing.dewarp_undistort import (
        build_camera_matrices_from_params,
        scale_dewarp_matrix_to_resized_image,
        undistort_obb_normalized_points,
    )


FAULT_CLASS_NAMES: Dict[int, str] = {
    0: "SingleHotSpot",
    1: "MultiHotSpot",
    2: "Bypass",
    3: "ModuleOpenCircuit",
}

ALTITUDE_TIERS_M: Dict[str, float] = {
    "20M": 20.0,
    "30M": 30.0,
    "31M": 31.0,
    "35M": 35.0,
    "42M": 42.0,
}

# Thông số quang học đa cảm biến chuẩn DATA_CONTRACT.md (Mục 2.1)
CAMERA_OPTICAL_SPECS: Dict[str, Dict[str, Any]] = {
    "DJI_ZH20T": {
        "homography_profile_key": "zh20t_dual_sensor_h",
        "rgb_size": (4056, 3040),
        "thermal_size": (640, 512),
        "rgb_focal_px": 2950.0,
        "optical_scale_prior": 2.61,
        "default_center_rgb": (2036.0, 1520.0),
    },
    "DJI_M2EA": {
        "homography_profile_key": "m2ea_dual_sensor_h",
        "rgb_size": (8000, 6000),
        "thermal_size": (640, 512),
        "rgb_focal_px": 5950.0,
        "optical_scale_prior": 7.90,
        "default_center_rgb": (4000.0, 3000.0),
    },
}

ZH20T_RGB_SIZE: Tuple[int, int] = (4056, 3040)
ZH20T_THERMAL_SIZE: Tuple[int, int] = (640, 512)
ZH20T_RGB_FOCAL_PX: float = 2950.0  # f_w ≈ 4.5 mm trên cảm biến 1/2.3" (4056 px)
ZH20T_OPTICAL_SCALE_PRIOR: float = 2.61  # f_w_px / f_t_px ≈ 2950 / 1125


def apply_along_track_shift(h_mat: np.ndarray, dcy_px: float) -> np.ndarray:
    """Áp dụng phép tịnh tiến dọc đường bay T_shift(0, dcy_px) @ H trong hệ tọa độ đồng nhất."""
    h_out = np.asarray(h_mat, dtype=np.float64).copy()
    if abs(dcy_px) <= 1e-12:
        return h_out
    t_shift = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, float(dcy_px)], [0.0, 0.0, 1.0]], dtype=np.float64)
    return t_shift @ h_out


@dataclass
class AltitudeHomographyProfile:
    """Lưu ma trận đồng trục Dual-sensor Homography H_thermal->rgb (3x3) cho 1 tầng độ cao."""

    altitude_band: str  # "31M" | "35M" | "42M"
    nominal_altitude_m: float
    camera_model: str
    rgb_size: Tuple[int, int]  # width x height, e.g. 4056x3040
    thermal_size: Tuple[int, int]  # width x height, e.g. 640x512
    homography_matrix: List[List[float]]  # 3x3
    n_calibration_pairs: int = 0
    n_corner_correspondences: int = 0
    n_ransac_inliers: int = 0
    reprojection_rmse_px: float = 0.0
    calibration_mean_skew_iou: float = 0.0
    effective_scale_x: float = 0.0
    effective_scale_y: float = 0.0
    thermal_center_in_rgb: Tuple[float, float] = (2028.0, 1520.0)
    motion_beta_along: float = 0.0  # Hệ số bù lệch chụp động dọc đường bay (inter-shutter Δy = β * d_along / GSD)

    def as_matrix(self, d_along_m: float = 0.0, recorded_agl_m: Optional[float] = None) -> np.ndarray:
        h_mat = np.asarray(self.homography_matrix, dtype=np.float64).copy()
        if abs(h_mat[2, 2]) > 1e-12:
            h_mat = h_mat / h_mat[2, 2]
        if abs(self.motion_beta_along) > 1e-9 and abs(d_along_m) > 1e-6:
            alt_m = float(recorded_agl_m) if recorded_agl_m is not None else self.nominal_altitude_m
            gsd_m = estimate_rgb_gsd_cm(alt_m, camera_model=self.camera_model) / 100.0
            dcy_px = self.motion_beta_along * (float(d_along_m) / max(gsd_m, 1e-4))
            h_mat = apply_along_track_shift(h_mat, dcy_px)
        return h_mat


@dataclass
class FaultAlignmentOptions:
    """Tùy chọn kích thước ảnh, khử méo ống kính và ngưỡng Skew-IoU cho align_faults_to_rgb_panels."""

    rgb_size: Tuple[int, int] = ZH20T_RGB_SIZE
    dewarp_applied_in_camera: bool = True
    dewarp_params: Optional[Dict[str, float]] = None
    dewarp_str: Optional[str] = None
    iou_threshold: Optional[float] = None


@dataclass
class AlignedFaultMatch:
    """Kết quả ghép cặp nội tại 1 hộp lỗi nhiệt (_T.JPG) sang tấm pin RGB (_W.JPG)."""

    fault_index: int
    fault_class_id: int
    fault_class_name: str
    fault_confidence: float
    altitude_band: str
    thermal_corners_px: List[List[float]]  # (4, 2) trên ảnh 640x512
    projected_rgb_corners_px: List[List[float]]  # (4, 2) trên ảnh 4056x3040
    is_matched: bool
    matched_rgb_panel_idx: Optional[int]
    matched_rgb_panel_conf: float
    matched_rgb_panel_corners_px: Optional[List[List[float]]]
    skew_iou: float
    centroid_error_px: float
    centroid_error_cm: float
    dist_to_image_center_px: float  # Khoảng cách tâm tấm pin tới tâm quang học RGB (phục vụ Tuần 5)


def imread_unicode(path: str | Path) -> np.ndarray:
    """Đọc ảnh an toàn với đường dẫn có dấu tiếng Việt trên Windows."""
    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Không thể đọc ảnh: {path}")
    return img


def select_altitude_band(
    recorded_agl_m: float,
    available_bands: Optional[Sequence[str]] = None,
) -> str:
    """Chọn tầng độ cao hiệu chuẩn gần nhất trong `available_bands` (mặc định {31M, 35M, 42M})."""
    bands = list(available_bands) if available_bands else ["31M", "35M", "42M"]
    best_band = bands[0]
    best_diff = float("inf")
    for band in bands:
        alt_m = ALTITUDE_TIERS_M.get(band, 35.0)
        diff = abs(float(recorded_agl_m) - alt_m)
        if diff < best_diff:
            best_diff = diff
            best_band = band
    return best_band


def estimate_rgb_gsd_cm(
    altitude_m: float,
    focal_px: Optional[float] = None,
    camera_model: str = "DJI_ZH20T",
) -> float:
    """Ước lượng GSD ảnh RGB (cm/px) tại độ cao bay `altitude_m` theo đúng cảm biến."""
    f_px = (
        float(focal_px)
        if focal_px is not None
        else float(CAMERA_OPTICAL_SPECS.get(camera_model, CAMERA_OPTICAL_SPECS["DJI_ZH20T"])["rgb_focal_px"])
    )
    return (float(altitude_m) / f_px) * 100.0


def build_optical_prior_homography(
    scale: Optional[float] = None,
    center_rgb: Optional[Tuple[float, float]] = None,
    thermal_size: Tuple[int, int] = ZH20T_THERMAL_SIZE,
    camera_model: str = "DJI_ZH20T",
) -> np.ndarray:
    """Ma trận đồng trục khởi tạo từ tỷ lệ tiêu cự quang học của từng dòng camera (`DJI_ZH20T` / `DJI_M2EA`)."""
    spec = CAMERA_OPTICAL_SPECS.get(camera_model, CAMERA_OPTICAL_SPECS["DJI_ZH20T"])
    s = float(scale) if scale is not None else float(spec["optical_scale_prior"])
    c_rgb = center_rgb if center_rgb is not None else tuple(spec["default_center_rgb"])
    wt, ht = thermal_size
    tx = c_rgb[0] - (wt / 2.0) * s
    ty = c_rgb[1] - (ht / 2.0) * s
    return np.array(
        [
            [s, 0.0, tx],
            [0.0, s, ty],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


def compute_skew_iou(poly_a: np.ndarray, poly_b: np.ndarray) -> float:
    """Tính chỉ số Skew-IoU chính xác giữa 2 tứ giác xoay OBB (shape 4x2)."""
    pa = Polygon(np.asarray(poly_a, dtype=np.float64))
    pb = Polygon(np.asarray(poly_b, dtype=np.float64))
    if not pa.is_valid:
        pa = pa.buffer(0)
    if not pb.is_valid:
        pb = pb.buffer(0)
    if pa.is_empty or pb.is_empty:
        return 0.0
    inter = pa.intersection(pb).area
    if inter <= 0.0:
        return 0.0
    union = pa.union(pb).area
    return float(inter / union) if union > 1e-12 else 0.0


def project_thermal_corners_to_rgb(
    corners_thermal_px: np.ndarray,
    h_thermal_to_rgb: np.ndarray,
) -> np.ndarray:
    """
    Chiếu 4 đỉnh (4, 2) hoặc N hộp (N, 4, 2) từ hệ pixel ảnh nhiệt `_T.JPG`
    sang hệ pixel ảnh RGB `_W.JPG` bằng ma trận Homography 3x3.
    """
    pts = np.asarray(corners_thermal_px, dtype=np.float64)
    orig_shape = pts.shape
    pts_flat = pts.reshape(-1, 1, 2)
    proj = cv2.perspectiveTransform(pts_flat, np.asarray(h_thermal_to_rgb, dtype=np.float64))
    return proj.reshape(orig_shape)


def undistort_rgb_panel_boxes_px(
    panel_boxes_px: np.ndarray,
    rgb_w: int,
    rgb_h: int,
    dewarp_applied_in_camera: bool = True,
    dewarp_params: Optional[Dict[str, float]] = None,
    dewarp_str: Optional[str] = None,
    orig_w: Optional[int] = None,
    orig_h: Optional[int] = None,
) -> np.ndarray:
    """
    Khử méo tọa độ 4 đỉnh hộp tấm pin RGB khi ảnh gốc chưa được khử méo trong thân máy
    (`DewarpFlag == 0` / `dewarp_applied_in_camera == False`).
    Bắt buộc dùng `W/2, H/2` và `P=K` trong `cv2.undistortPoints` theo Đầu việc 1.4.
    """
    boxes = np.asarray(panel_boxes_px, dtype=np.float64)
    if boxes.size == 0 or dewarp_applied_in_camera:
        return boxes

    ow = orig_w if orig_w is not None else rgb_w
    oh = orig_h if orig_h is not None else rgb_h

    if dewarp_params is not None:
        k_scaled, dist_coeffs = build_camera_matrices_from_params(
            dewarp_params, orig_w=ow, orig_h=oh, curr_w=rgb_w, curr_h=rgb_h
        )
    elif dewarp_str is not None:
        k_scaled, dist_coeffs = scale_dewarp_matrix_to_resized_image(
            dewarp_str, orig_w=ow, orig_h=oh, curr_w=rgb_w, curr_h=rgb_h
        )
    else:
        return boxes

    scale_wh = np.array([float(rgb_w), float(rgb_h)], dtype=np.float64)
    pts_norm = boxes / scale_wh
    pts_undist_norm = undistort_obb_normalized_points(
        pts_norm, curr_w=rgb_w, curr_h=rgb_h, k_scaled=k_scaled, dist_coeffs=dist_coeffs
    )
    return pts_undist_norm * scale_wh


def compute_dist_to_optical_center_px(
    panel_corners_rgb: np.ndarray,
    rgb_w: int = ZH20T_RGB_SIZE[0],
    rgb_h: int = ZH20T_RGB_SIZE[1],
    dewarp_params: Optional[Dict[str, float]] = None,
) -> float:
    """
    Tính khoảng cách Euclid (pixel) từ tâm tấm pin tới tâm quang học của ảnh RGB.
    Giá trị này được dùng ở Tuần 5 (Multi-View Deduplication) để chọn bức ảnh
    nadir nhất (`MIN(dist_to_image_center_px)`).
    """
    centroid = np.asarray(panel_corners_rgb, dtype=np.float64).reshape(-1, 2).mean(axis=0)
    if dewarp_params and "cx_opencv" in dewarp_params and "cy_opencv" in dewarp_params:
        cx = float(dewarp_params["cx_opencv"])
        cy = float(dewarp_params["cy_opencv"])
    else:
        cx = rgb_w / 2.0
        cy = rgb_h / 2.0
    return float(math.hypot(centroid[0] - cx, centroid[1] - cy))


def decompose_homography_diagnostics(
    h_mat: np.ndarray,
    thermal_size: Tuple[int, int] = ZH20T_THERMAL_SIZE,
) -> Dict[str, Any]:
    """Trích xuất các đặc trưng hình học của ma trận H_thermal->rgb để kiểm định chất lượng."""
    wt, ht = float(thermal_size[0]), float(thermal_size[1])
    pts = np.array(
        [
            [0.0, 0.0],
            [wt, 0.0],
            [0.0, ht],
            [wt / 2.0, ht / 2.0],
        ],
        dtype=np.float64,
    )
    proj = project_thermal_corners_to_rgb(pts, h_mat)
    sx = float(np.linalg.norm(proj[1] - proj[0]) / wt)
    sy = float(np.linalg.norm(proj[2] - proj[0]) / ht)
    center = (float(proj[3, 0]), float(proj[3, 1]))
    return {
        "effective_scale_x": sx,
        "effective_scale_y": sy,
        "thermal_center_in_rgb": center,
    }


def extract_xmp_altitude_and_dewarp(img_path: str | Path) -> Dict[str, Any]:
    """Đọc nhanh các thẻ XMP cốt lõi của DJI từ header JPEG (không cần subprocess exiftool)."""
    raw = Path(img_path).read_bytes()[:65536].decode("latin1", errors="ignore")

    def _tag(name: str) -> Optional[str]:
        m = re.search(rf'drone-dji:{name}="([^"]+)"', raw)
        if m:
            return m.group(1)
        m = re.search(rf"<drone-dji:{name}>([^<]+)</drone-dji:{name}>", raw)
        return m.group(1) if m else None

    dewarp_flag_str = _tag("DewarpFlag")
    dewarp_flag = int(dewarp_flag_str) if dewarp_flag_str is not None else 1
    rel_alt = _tag("RelativeAltitude")
    lrf = _tag("LRFTargetDistance")
    pitch = _tag("GimbalPitchDegree")
    yaw = _tag("GimbalYawDegree")
    lat = _tag("GpsLatitude")
    lon = _tag("GpsLongitude")

    return {
        "dewarp_flag": dewarp_flag,
        "dewarp_applied_in_camera": dewarp_flag == 1,
        "dewarp_data": _tag("DewarpData"),
        "recorded_agl_m": float(rel_alt) if rel_alt is not None else None,
        "lrf_target_distance_m": float(lrf) if lrf is not None else None,
        "gimbal_pitch_deg": float(pitch) if pitch is not None else None,
        "gimbal_yaw_deg": float(yaw) if yaw is not None else None,
        "gps_lat": float(lat) if lat is not None else None,
        "gps_lon": float(lon) if lon is not None else None,
    }


def extract_pair_intershutter_displacement_m(
    rgb_path: str | Path,
    thermal_path: str | Path,
) -> Tuple[float, float]:
    """
    Tính độ dịch chuyển tọa độ GPS giữa ảnh `_W.JPG` và `_T.JPG` chiếu lên hệ trục gimbal:
    `(d_along_m, d_cross_m)` tính bằng mét.
    Dùng để bù trễ chụp động (inter-shutter motion parallax) dọc đường bay trên DJI H20T.
    """
    xw = extract_xmp_altitude_and_dewarp(rgb_path)
    xt = extract_xmp_altitude_and_dewarp(thermal_path)
    lat_w, lon_w, yaw_w = xw.get("gps_lat"), xw.get("gps_lon"), xw.get("gimbal_yaw_deg")
    lat_t, lon_t = xt.get("gps_lat"), xt.get("gps_lon")
    if None in (lat_w, lon_w, lat_t, lon_t, yaw_w):
        return 0.0, 0.0
    dn = (float(lat_w) - float(lat_t)) * 111320.0
    de = (float(lon_w) - float(lon_t)) * 111320.0 * math.cos(math.radians(float(lat_w)))
    rad = math.radians(float(yaw_w))
    d_along = dn * math.cos(rad) + de * math.sin(rad)
    d_cross = dn * (-math.sin(rad)) + de * math.cos(rad)
    return float(d_along), float(d_cross)


def _compute_pair_dcy(
    rec: Dict[str, Any],
    beta: float,
    nominal_alt: float,
    camera_model: str,
) -> float:
    da = float(rec.get("d_along_m", 0.0))
    if abs(beta) < 1e-9 or abs(da) < 1e-6:
        return 0.0
    alt_m = float(rec.get("recorded_agl_m", nominal_alt))
    gsd_m = estimate_rgb_gsd_cm(alt_m, camera_model=camera_model) / 100.0
    return beta * (da / max(gsd_m, 1e-4))


def _score_motion_beta(
    pair_records: Sequence[Dict[str, Any]],
    h_base: np.ndarray,
    beta_cand: float,
    nominal_alt: float,
    camera_model: str,
    search_radius_px: float,
) -> float:
    ious_c: List[float] = []
    for rec in pair_records:
        t_boxes = np.asarray(rec["thermal_boxes_px"], dtype=np.float64)
        r_boxes = np.asarray(rec["rgb_panels_px"], dtype=np.float64)
        if t_boxes.size == 0 or r_boxes.size == 0:
            continue
        dcy_px = _compute_pair_dcy(rec, beta_cand, nominal_alt, camera_model)
        h_c = apply_along_track_shift(h_base, dcy_px)
        r_centers = r_boxes.mean(axis=1)
        for t_poly in t_boxes:
            proj = project_thermal_corners_to_rgb(t_poly, h_c)
            pc = proj.mean(axis=0)
            cands = np.nonzero(np.linalg.norm(r_centers - pc, axis=1) < search_radius_px)[0]
            bi = max((compute_skew_iou(proj, r_boxes[j]) for j in cands), default=0.0)
            ious_c.append(bi)
    return float(np.mean(ious_c)) if ious_c else 0.0


def _optimize_motion_beta(
    pair_records: Sequence[Dict[str, Any]],
    h_base: np.ndarray,
    beta_grid: np.ndarray,
    nominal_alt: float,
    camera_model: str,
    search_radius_px: float,
) -> Tuple[float, float]:
    best_beta = 0.0
    best_score = -1.0
    for beta_cand in beta_grid:
        score = _score_motion_beta(
            pair_records, h_base, float(beta_cand), nominal_alt, camera_model, search_radius_px
        )
        if score > best_score:
            best_score = score
            best_beta = float(beta_cand)
    return best_beta, (best_score if best_score >= 0.0 else 0.0)


def _match_best_rgb_panel(
    proj: np.ndarray,
    r_boxes: np.ndarray,
    r_centers: np.ndarray,
    center_radius: float,
) -> Tuple[float, int]:
    pc = proj.mean(axis=0)
    dists = np.linalg.norm(r_centers - pc, axis=1)
    cands = np.nonzero(dists < center_radius)[0]
    b_iou = 0.0
    b_j = -1
    for j in cands:
        iou = compute_skew_iou(proj, r_boxes[j])
        if iou > b_iou:
            b_iou = iou
            b_j = int(j)
    return b_iou, b_j


def _append_matched_corners(
    t_poly: np.ndarray,
    r_poly: np.ndarray,
    proj: np.ndarray,
    corner_dist_gate: float,
    dcy: float,
    src_pts: List[np.ndarray],
    dst_pts: List[np.ndarray],
) -> None:
    for k in range(4):
        dk = np.linalg.norm(r_poly - proj[k], axis=1)
        mk = int(np.argmin(dk))
        if dk[mk] < corner_dist_gate:
            src_pts.append(t_poly[k])
            pt_static = r_poly[mk].copy()
            pt_static[1] -= dcy
            dst_pts.append(pt_static)


def _collect_corner_correspondences(
    pair_records: Sequence[Dict[str, Any]],
    h_curr: np.ndarray,
    best_beta: float,
    nominal_alt: float,
    camera_model: str,
    iou_gate: float,
    corner_dist_gate: float,
    center_radius: float,
) -> Tuple[List[np.ndarray], List[np.ndarray], List[float]]:
    src_pts: List[np.ndarray] = []
    dst_pts_decompensated: List[np.ndarray] = []
    matched_ious: List[float] = []

    for rec in pair_records:
        t_boxes = np.asarray(rec["thermal_boxes_px"], dtype=np.float64)
        r_boxes = np.asarray(rec["rgb_panels_px"], dtype=np.float64)
        if t_boxes.size == 0 or r_boxes.size == 0:
            continue

        dcy = _compute_pair_dcy(rec, best_beta, nominal_alt, camera_model)
        h_eff = h_curr.copy()
        h_eff[1, 2] += dcy
        r_centers = r_boxes.mean(axis=1)

        for t_poly in t_boxes:
            proj = project_thermal_corners_to_rgb(t_poly, h_eff)
            b_iou, b_j = _match_best_rgb_panel(proj, r_boxes, r_centers, center_radius)
            if b_iou < iou_gate or b_j < 0:
                continue
            matched_ious.append(b_iou)
            _append_matched_corners(
                t_poly, r_boxes[b_j], proj, corner_dist_gate, dcy, src_pts, dst_pts_decompensated
            )

    return src_pts, dst_pts_decompensated, matched_ious


def _estimate_and_refine_homography(
    src_arr: np.ndarray,
    dst_arr: np.ndarray,
    affine_inlier_threshold: int,
    reproj_thresh: float,
) -> Tuple[Optional[np.ndarray], int, float]:
    if len(src_arr) < affine_inlier_threshold:
        m_aff, mask = cv2.estimateAffine2D(
            src_arr,
            dst_arr,
            method=cv2.RANSAC,
            ransacReprojThreshold=reproj_thresh,
            maxIters=4000,
            confidence=0.995,
        )
        if m_aff is None or mask is None:
            return None, 0, float("inf")
        h_est = np.vstack([m_aff.astype(np.float64), np.array([[0.0, 0.0, 1.0]], dtype=np.float64)])
    else:
        h_est, mask = cv2.findHomography(
            src_arr,
            dst_arr,
            method=cv2.RANSAC,
            ransacReprojThreshold=reproj_thresh,
            maxIters=4000,
            confidence=0.995,
        )
        if h_est is None or mask is None:
            return None, 0, float("inf")

    inlier_mask = mask.ravel() == 1
    n_inliers = int(inlier_mask.sum())
    if n_inliers < 4:
        return None, 0, float("inf")

    if n_inliers < affine_inlier_threshold:
        a_ls = np.hstack([src_arr[inlier_mask], np.ones((n_inliers, 1), dtype=np.float64)])
        coef_x, _, _, _ = np.linalg.lstsq(a_ls, dst_arr[inlier_mask, 0], rcond=None)
        coef_y, _, _, _ = np.linalg.lstsq(a_ls, dst_arr[inlier_mask, 1], rcond=None)
        h_est = np.array(
            [
                [coef_x[0], coef_x[1], coef_x[2]],
                [coef_y[0], coef_y[1], coef_y[2]],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
    else:
        h_refined, _ = cv2.findHomography(src_arr[inlier_mask], dst_arr[inlier_mask], method=0)
        if h_refined is not None:
            h_est = h_refined

    h_est = h_est / h_est[2, 2]
    proj_in = cv2.perspectiveTransform(src_arr[inlier_mask].reshape(-1, 1, 2), h_est).reshape(-1, 2)
    rmse = float(np.sqrt(np.mean(np.sum((proj_in - dst_arr[inlier_mask]) ** 2, axis=1))))
    return h_est, n_inliers, rmse


_CALIB_ITER_GATES: Tuple[Tuple[float, float, float], ...] = (
    (0.25, 60.0, 120.0),
    (0.40, 40.0, 85.0),
    (0.50, 28.0, 85.0),
)


def _run_homography_iterations(
    pair_records: Sequence[Dict[str, Any]],
    h_init: np.ndarray,
    best_beta: float,
    nominal_alt: float,
    camera_model: str,
    res_scale: float,
    n_iterations: int,
    affine_inlier_threshold: int,
    ransac_reproj_threshold_px: float,
) -> Tuple[np.ndarray, int, int, float, float]:
    h_curr = h_init.copy()
    best_h = h_init.copy()
    best_inliers = 0
    best_total = 0
    best_rmse = 0.0
    best_mean_iou = 0.0

    for it in range(n_iterations):
        iou_gate, base_corner_gate, base_center_radius = _CALIB_ITER_GATES[min(it, len(_CALIB_ITER_GATES) - 1)]
        src_pts, dst_pts, matched_ious = _collect_corner_correspondences(
            pair_records=pair_records,
            h_curr=h_curr,
            best_beta=best_beta,
            nominal_alt=nominal_alt,
            camera_model=camera_model,
            iou_gate=iou_gate,
            corner_dist_gate=base_corner_gate * res_scale,
            center_radius=base_center_radius * res_scale,
        )
        if len(src_pts) < 8:
            break

        src_arr = np.asarray(src_pts, dtype=np.float64)
        dst_arr = np.asarray(dst_pts, dtype=np.float64)
        h_est, n_inliers, rmse = _estimate_and_refine_homography(
            src_arr, dst_arr, affine_inlier_threshold, ransac_reproj_threshold_px * res_scale
        )
        if h_est is None:
            break

        h_curr = h_est
        best_h = h_est
        best_inliers = n_inliers
        best_total = len(src_arr)
        best_rmse = rmse
        best_mean_iou = float(np.mean(matched_ious)) if matched_ious else 0.0

    return best_h, best_inliers, best_total, best_rmse, best_mean_iou


def calibrate_homography_from_correspondences(
    pair_records: Sequence[Dict[str, Any]],
    altitude_band: str,
    init_h: Optional[np.ndarray] = None,
    n_iterations: int = 4,
    ransac_reproj_threshold_px: float = 8.0,
    camera_model: str = "DJI_ZH20T",
    rgb_size: Tuple[int, int] = ZH20T_RGB_SIZE,
    thermal_size: Tuple[int, int] = ZH20T_THERMAL_SIZE,
    fit_motion_beta: bool = True,
    affine_inlier_threshold: int = 80,
) -> AltitudeHomographyProfile:
    """
    Hiệu chuẩn ma trận tĩnh H_static^(h) (3x3) và hệ số bù lệch chụp động `motion_beta_along`
    cho tầng độ cao `altitude_band` trên tập hiệu chuẩn (`train`).

    Mỗi phần tử trong `pair_records` gồm:
      - `thermal_boxes_px`: np.ndarray shape (M, 4, 2) trên ảnh 640x512
      - `rgb_panels_px`: np.ndarray shape (N, 4, 2) trên ảnh RGB đã khử méo 4056x3040
      - `d_along_m` (optional): độ dịch chuyển GPS dọc hướng gimbal giữa W và T (mét)
      - `recorded_agl_m` (optional): độ cao bay thực tế (mét)
    """
    h_curr = (
        init_h.copy()
        if init_h is not None
        else build_optical_prior_homography(thermal_size=thermal_size, camera_model=camera_model)
    )
    nominal_alt = ALTITUDE_TIERS_M.get(altitude_band, 35.0)
    res_scale = float(rgb_size[0]) / float(ZH20T_RGB_SIZE[0])  # 1.0 cho ZH20T, ~1.97 cho M2EA
    has_motion = fit_motion_beta and any(abs(float(r.get("d_along_m", 0.0))) > 0.05 for r in pair_records)

    # Bước 0: Quét 1D tìm hệ số bù lệch chụp động β^(h) tối ưu trên tập train (không đụng test)
    best_beta = 0.0
    if has_motion:
        best_beta, _ = _optimize_motion_beta(
            pair_records, h_curr, np.linspace(-0.70, 0.10, 17), nominal_alt, camera_model, 120.0 * res_scale
        )

    best_h, best_inliers, best_total, best_rmse, best_mean_iou = _run_homography_iterations(
        pair_records=pair_records,
        h_init=h_curr,
        best_beta=best_beta,
        nominal_alt=nominal_alt,
        camera_model=camera_model,
        res_scale=res_scale,
        n_iterations=n_iterations,
        affine_inlier_threshold=affine_inlier_threshold,
        ransac_reproj_threshold_px=ransac_reproj_threshold_px,
    )

    # Tinh chỉnh mịn lại β^(h) quanh best_beta sau khi H_static đã hội tụ
    if has_motion and best_inliers > 0:
        best_beta, refined_iou = _optimize_motion_beta(
            pair_records,
            best_h,
            np.linspace(best_beta - 0.12, best_beta + 0.12, 25),
            nominal_alt,
            camera_model,
            100.0 * res_scale,
        )
        if refined_iou > 0.0:
            best_mean_iou = refined_iou

    diag = decompose_homography_diagnostics(best_h, thermal_size=thermal_size)
    safe_rmse = round(best_rmse, 4) if math.isfinite(best_rmse) else 0.0
    safe_mean_iou = round(best_mean_iou, 4) if math.isfinite(best_mean_iou) and best_mean_iou >= 0.0 else 0.0
    return AltitudeHomographyProfile(
        altitude_band=altitude_band,
        nominal_altitude_m=nominal_alt,
        camera_model=camera_model,
        rgb_size=rgb_size,
        thermal_size=thermal_size,
        homography_matrix=best_h.tolist(),
        n_calibration_pairs=len(pair_records),
        n_corner_correspondences=best_total,
        n_ransac_inliers=best_inliers,
        reprojection_rmse_px=safe_rmse,
        calibration_mean_skew_iou=safe_mean_iou,
        effective_scale_x=round(diag["effective_scale_x"], 6),
        effective_scale_y=round(diag["effective_scale_y"], 6),
        thermal_center_in_rgb=(
            round(diag["thermal_center_in_rgb"][0], 2),
            round(diag["thermal_center_in_rgb"][1], 2),
        ),
        motion_beta_along=round(best_beta, 4),
    )


class DualSensorAligner:
    """
    Bộ ghép cặp nội tại RGB–Nhiệt độc lập theo từng tầng độ cao (`31M`, `35M`, `42M`).
    Hỗ trợ nạp/lưu profile hiệu chuẩn JSON chuẩn `DATA_CONTRACT.md` (`zh20t_dual_sensor_h`).
    """

    def __init__(
        self,
        profiles: Dict[str, AltitudeHomographyProfile],
        camera_model: str = "DJI_ZH20T",
        iou_threshold: float = 0.50,
    ) -> None:
        self.profiles = profiles
        self.camera_model = camera_model
        self.iou_threshold = float(iou_threshold)

    @classmethod
    def from_json(cls, json_path: str | Path, iou_threshold: float = 0.50) -> "DualSensorAligner":
        payload = json.loads(Path(json_path).read_text(encoding="utf-8"))
        profiles: Dict[str, AltitudeHomographyProfile] = {}
        for band, item in payload["altitudes"].items():
            profiles[band] = AltitudeHomographyProfile(
                altitude_band=item["altitude_band"],
                nominal_altitude_m=float(item["nominal_altitude_m"]),
                camera_model=item["camera_model"],
                rgb_size=tuple(item["rgb_size"]),
                thermal_size=tuple(item["thermal_size"]),
                homography_matrix=item["homography_matrix"],
                n_calibration_pairs=int(item.get("n_calibration_pairs", 0)),
                n_corner_correspondences=int(item.get("n_corner_correspondences", 0)),
                n_ransac_inliers=int(item.get("n_ransac_inliers", 0)),
                reprojection_rmse_px=float(item.get("reprojection_rmse_px", 0.0)),
                calibration_mean_skew_iou=float(item.get("calibration_mean_skew_iou", 0.0)),
                effective_scale_x=float(item.get("effective_scale_x", 0.0)),
                effective_scale_y=float(item.get("effective_scale_y", 0.0)),
                thermal_center_in_rgb=tuple(item.get("thermal_center_in_rgb", (2028.0, 1520.0))),
                motion_beta_along=float(item.get("motion_beta_along", 0.0)),
            )
        return cls(
            profiles=profiles,
            camera_model=payload.get("camera_model", "DJI_ZH20T"),
            iou_threshold=iou_threshold,
        )

    def to_json(self, json_path: str | Path, metadata: Optional[Dict[str, Any]] = None) -> None:
        out_path = Path(json_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        prof_key = CAMERA_OPTICAL_SPECS.get(self.camera_model, CAMERA_OPTICAL_SPECS["DJI_ZH20T"])[
            "homography_profile_key"
        ]
        payload = {
            "homography_profile_key": prof_key,
            "camera_model": self.camera_model,
            "iou_threshold": self.iou_threshold,
            "metadata": metadata or {},
            "altitudes": {band: asdict(prof) for band, prof in self.profiles.items()},
        }
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def _interpolate_homography_by_inv_alt(
        self,
        recorded_agl_m: float,
        d_along_m: float,
    ) -> Optional[Tuple[str, np.ndarray, float]]:
        h_alt = float(recorded_agl_m)
        sorted_profs = sorted(self.profiles.values(), key=lambda p: p.nominal_altitude_m)
        for i in range(len(sorted_profs) - 1):
            p_lo, p_hi = sorted_profs[i], sorted_profs[i + 1]
            if not (p_lo.nominal_altitude_m < h_alt < p_hi.nominal_altitude_m):
                continue
            if (h_alt - p_lo.nominal_altitude_m) <= 1.0 or (p_hi.nominal_altitude_m - h_alt) <= 1.0:
                continue
            inv_lo = 1.0 / p_lo.nominal_altitude_m
            inv_hi = 1.0 / p_hi.nominal_altitude_m
            w_hi = (1.0 / h_alt - inv_lo) / (inv_hi - inv_lo)
            w_lo = 1.0 - w_hi
            h_interp = w_lo * p_lo.as_matrix(0.0) + w_hi * p_hi.as_matrix(0.0)
            h_interp = h_interp / h_interp[2, 2]
            beta_interp = w_lo * p_lo.motion_beta_along + w_hi * p_hi.motion_beta_along
            if abs(beta_interp) > 1e-9 and abs(d_along_m) > 1e-6:
                gsd_m = estimate_rgb_gsd_cm(h_alt, camera_model=self.camera_model) / 100.0
                dcy_px = beta_interp * (float(d_along_m) / max(gsd_m, 1e-4))
                h_interp = apply_along_track_shift(h_interp, dcy_px)
            return f"INTERP({p_lo.altitude_band}-{p_hi.altitude_band})", h_interp, h_alt
        return None

    def get_homography(
        self,
        altitude_band: Optional[str] = None,
        recorded_agl_m: Optional[float] = None,
        d_along_m: float = 0.0,
        interpolate_inverse_alt: bool = True,
    ) -> Tuple[str, np.ndarray, float]:
        """
        Trả về (altitude_band, H_3x3, nominal_alt_m) tương ứng với tầng độ cao & bù tốc độ chụp.
        Khi `altitude_band=None` và `recorded_agl_m` nằm giữa 2 tầng đã hiệu chuẩn (ví dụ 39m nằm giữa
        35m và 42m trên TT12), tự động nội suy tuyến tính theo nghịch đảo độ cao 1/h theo đúng định luật
        homography phẳng song cảm biến H(h) = K_W (R - t n^T / h) K_T^-1.
        """
        if altitude_band is None and recorded_agl_m is not None and interpolate_inverse_alt and len(self.profiles) >= 2:
            interpolated = self._interpolate_homography_by_inv_alt(recorded_agl_m, d_along_m)
            if interpolated is not None:
                return interpolated

        if altitude_band is None:
            if recorded_agl_m is None:
                altitude_band = next(iter(self.profiles.keys()))
            else:
                altitude_band = select_altitude_band(recorded_agl_m, available_bands=list(self.profiles.keys()))
        if altitude_band not in self.profiles:
            raise KeyError(
                f"Chưa có ma trận hiệu chuẩn cho tầng độ cao '{altitude_band}'. "
                f"Các tầng hiện có: {list(self.profiles.keys())}"
            )
        prof = self.profiles[altitude_band]
        alt_m = float(recorded_agl_m) if recorded_agl_m is not None else prof.nominal_altitude_m
        return altitude_band, prof.as_matrix(d_along_m=d_along_m, recorded_agl_m=alt_m), alt_m

    def _resolve_alignment_homography(
        self,
        altitude_band: Optional[str],
        recorded_agl_m: Optional[float],
        d_along_m: float,
        h_override: Optional[np.ndarray],
    ) -> Tuple[str, np.ndarray, float]:
        if h_override is not None:
            band = altitude_band or (select_altitude_band(recorded_agl_m) if recorded_agl_m else "CUSTOM")
            h_mat = np.asarray(h_override, dtype=np.float64)
            alt_m = float(recorded_agl_m) if recorded_agl_m is not None else ALTITUDE_TIERS_M.get(band, 35.0)
            return band, h_mat, alt_m
        return self.get_homography(
            altitude_band=altitude_band,
            recorded_agl_m=recorded_agl_m,
            d_along_m=d_along_m,
        )

    @staticmethod
    def _match_single_fault_to_rgb(
        idx: int,
        t_poly: np.ndarray,
        fault_meta: Tuple[int, float, str],
        h_mat: np.ndarray,
        rgb_context: Tuple[np.ndarray, np.ndarray, List[float]],
        search_radius_px: float,
        gsd_cm: float,
        thr: float,
        opts: FaultAlignmentOptions,
    ) -> AlignedFaultMatch:
        cls_id, f_conf, band = fault_meta
        r_boxes, r_centers, r_confs = rgb_context
        rgb_w, rgb_h = opts.rgb_size
        dewarp_params = opts.dewarp_params
        cls_name = FAULT_CLASS_NAMES.get(cls_id, f"Class_{cls_id}")
        proj_poly = project_thermal_corners_to_rgb(t_poly, h_mat)
        proj_center = proj_poly.mean(axis=0)

        best_iou = 0.0
        best_j: Optional[int] = None
        if len(r_boxes) > 0:
            best_iou, raw_j = _match_best_rgb_panel(proj_poly, r_boxes, r_centers, search_radius_px)
            best_j = raw_j if raw_j >= 0 else None

        if best_j is None:
            dist_opt = compute_dist_to_optical_center_px(
                proj_poly, rgb_w=rgb_w, rgb_h=rgb_h, dewarp_params=dewarp_params
            )
            return AlignedFaultMatch(
                fault_index=idx,
                fault_class_id=cls_id,
                fault_class_name=cls_name,
                fault_confidence=round(f_conf, 4),
                altitude_band=band,
                thermal_corners_px=t_poly.tolist(),
                projected_rgb_corners_px=proj_poly.tolist(),
                is_matched=False,
                matched_rgb_panel_idx=None,
                matched_rgb_panel_conf=0.0,
                matched_rgb_panel_corners_px=None,
                skew_iou=0.0,
                centroid_error_px=float("nan"),
                centroid_error_cm=float("nan"),
                dist_to_image_center_px=round(dist_opt, 2),
            )

        matched_poly = r_boxes[best_j]
        matched_center = r_centers[best_j]
        c_err_px = float(np.linalg.norm(proj_center - matched_center))
        c_err_cm = c_err_px * gsd_cm
        dist_opt = compute_dist_to_optical_center_px(
            matched_poly, rgb_w=rgb_w, rgb_h=rgb_h, dewarp_params=dewarp_params
        )
        is_ok = best_iou >= thr
        return AlignedFaultMatch(
            fault_index=idx,
            fault_class_id=cls_id,
            fault_class_name=cls_name,
            fault_confidence=round(f_conf, 4),
            altitude_band=band,
            thermal_corners_px=t_poly.tolist(),
            projected_rgb_corners_px=proj_poly.tolist(),
            is_matched=is_ok,
            matched_rgb_panel_idx=best_j if is_ok else None,
            matched_rgb_panel_conf=round(r_confs[best_j], 4) if is_ok else 0.0,
            matched_rgb_panel_corners_px=matched_poly.tolist() if is_ok else None,
            skew_iou=round(best_iou, 4),
            centroid_error_px=round(c_err_px, 2),
            centroid_error_cm=round(c_err_cm, 2),
            dist_to_image_center_px=round(dist_opt, 2),
        )

    def align_faults_to_rgb_panels(
        self,
        thermal_fault_boxes_px: np.ndarray,
        thermal_fault_classes: Sequence[int],
        thermal_fault_confs: Sequence[float],
        rgb_panel_boxes_px: np.ndarray,
        rgb_panel_confs: Optional[Sequence[float]] = None,
        altitude_band: Optional[str] = None,
        recorded_agl_m: Optional[float] = None,
        d_along_m: float = 0.0,
        h_override: Optional[np.ndarray] = None,
        options: Optional[FaultAlignmentOptions] = None,
    ) -> List[AlignedFaultMatch]:
        """
        Ghép cặp nội tại toàn bộ hộp lỗi nhiệt (_T.JPG) sang tấm pin tương ứng trên ảnh RGB (_W.JPG):
        1. Nếu `dewarp_applied_in_camera == False`, tự động khử méo hộp tấm pin RGB bằng `DewarpData` (`P=K`).
        2. Chọn ma trận H_thermal->rgb^(h) tương ứng độ cao `31M / 35M / 42M` (+ bù lệch chụp động `d_along_m`).
        3. Chiếu 4 đỉnh hộp lỗi nhiệt sang hệ tọa độ pixel ảnh RGB.
        4. Tìm tấm pin RGB có chỉ số `Skew-IoU` lớn nhất (>= `iou_threshold`, mặc định 0.50).
        5. Tính `centroid_error_px`, `centroid_error_cm` và `dist_to_image_center_px`.
        """
        opts = options or FaultAlignmentOptions()
        rgb_w, rgb_h = opts.rgb_size
        thr = self.iou_threshold if opts.iou_threshold is None else float(opts.iou_threshold)

        band, h_mat, alt_m = self._resolve_alignment_homography(
            altitude_band=altitude_band,
            recorded_agl_m=recorded_agl_m,
            d_along_m=d_along_m,
            h_override=h_override,
        )

        t_boxes = np.asarray(thermal_fault_boxes_px, dtype=np.float64)
        r_boxes = undistort_rgb_panel_boxes_px(
            rgb_panel_boxes_px,
            rgb_w=rgb_w,
            rgb_h=rgb_h,
            dewarp_applied_in_camera=opts.dewarp_applied_in_camera,
            dewarp_params=opts.dewarp_params,
            dewarp_str=opts.dewarp_str,
        )
        r_confs = [1.0] * len(r_boxes) if rgb_panel_confs is None else [float(c) for c in rgb_panel_confs]

        gsd_cm = estimate_rgb_gsd_cm(alt_m, camera_model=self.camera_model)
        search_radius_px = 220.0 * (float(rgb_w) / float(ZH20T_RGB_SIZE[0]))
        r_centers = r_boxes.mean(axis=1) if len(r_boxes) > 0 else np.empty((0, 2), dtype=np.float64)
        rgb_context = (r_boxes, r_centers, r_confs)

        return [
            self._match_single_fault_to_rgb(
                idx=idx,
                t_poly=t_boxes[idx],
                fault_meta=(int(thermal_fault_classes[idx]), float(thermal_fault_confs[idx]), band),
                h_mat=h_mat,
                rgb_context=rgb_context,
                search_radius_px=search_radius_px,
                gsd_cm=gsd_cm,
                thr=thr,
                opts=opts,
            )
            for idx in range(len(t_boxes))
        ]
