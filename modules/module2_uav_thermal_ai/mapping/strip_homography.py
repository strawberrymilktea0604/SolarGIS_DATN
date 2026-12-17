#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 2 - Mapping (Đầu việc 4.2 — Thành viên 2):
Thuật toán Chiếu Tọa độ Không gian 8-DoF DLT Homography theo Quy trình 3 Bước:
  - Bước 1 (Bidirectional Boundary-Anchored Ends): Chiếu thô khung nhìn camera xuống
    `spatial_grid_index`, gọi `get_block_string_boundary_landmarks()` để khớp góc biên
    giàn pin / lối đi nội bộ ở hai đầu dải bay (t_start, t_end) và điểm neo trung gian
    (AISLE_GAP_EDGE), khóa cứng chỉ số cột tuyệt đối chống trượt cột tuần hoàn.
  - Bước 2 (Bidirectional Strip Interpolation với 4-DoF Similarity / 6-DoF Affine liên khung):
    Ước lượng phép biến đổi cứng 4-DoF Similarity (hoặc 6-DoF Affine) giữa các khung hình
    chồng lấn 70–80%, nội suy song phương theo trọng số w_t = (a_R - t) / (a_R - a_L) kết hợp
    kẹp cứng tâm bức ảnh trong bán kính sai số RTK (±10 cm) để triệt tiêu Perspective Scale Drift.
    Hỗ trợ chế độ suy giảm an toàn `UNIDIRECTIONAL_RTK_CLAMPED` (khi RTH chỉ thấy 1 đầu biên)
    và tự động gắn cờ `qc_flag_pending` (`PENDING_QC`) nếu `rtk_fix_flag != 50` hoặc độ lệch > 35 cm.
  - Bước 3 (Local 8-DoF DLT Homography có Chuẩn hóa Hartley & Làm mịn Mass-Spring):
    Áp dụng Hartley Isotropic Scaling đưa tọa độ (pixel <-> UTM EPSG:32649) về gốc (0, 0)
    khoảng cách trung bình sqrt(2) (giảm số điều kiện ma trận κ_8(A) > 10^11 lần), giải SVD + RANSAC
    tìm ma trận H_t (3x3) cục bộ, chiếu xuống EPSG:32649 rồi gọi `spatial_grid_index.mass_spring_refine()`.

Tuân thủ tuyệt đối Bản đặc tả V6.2, Kế hoạch phân công Đầu việc 4.2 và DATA_CONTRACT.md (V6.1).
"""

from __future__ import annotations

import math
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

import cv2
import numpy as np
from scipy.optimize import least_squares, linear_sum_assignment
from scipy.spatial import cKDTree
from shapely.geometry import Polygon

try:
    from spatial_grid_index import BoundaryLandmark, ModuleCandidate, SpatialGridIndex
    from spatial_grid_index.index import PLANT_DEFAULT_SPACING
except ImportError:
    _ROOT = Path(__file__).resolve().parents[3]
    _PKG = _ROOT / "packages" / "spatial_grid_index"
    if str(_PKG) not in sys.path:
        sys.path.insert(0, str(_PKG))
    from spatial_grid_index import BoundaryLandmark, ModuleCandidate, SpatialGridIndex
    from spatial_grid_index.index import PLANT_DEFAULT_SPACING

try:
    from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import (
        compute_skew_iou,
        imread_unicode,
        undistort_rgb_panel_boxes_px,
    )
except ImportError:
    _ROOT = Path(__file__).resolve().parents[3]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import (
        compute_skew_iou,
        imread_unicode,
        undistort_rgb_panel_boxes_px,
    )


class StripSiftSession:
    """
    Phiên trích xuất & lưu đệm đặc trưng SIFT cô lập theo từng dải bay (an toàn đa luồng).
    Thay thế hoàn toàn biến toàn cục không khóa để tránh race condition và rò rỉ RAM liên dải.
    """

    def __init__(
        self,
        max_side: int = 1280,
        nfeatures: int = 3000,
        max_feature_entries: int = 256,
        max_pair_entries: int = 512,
    ) -> None:
        self.max_side = int(max_side)
        self.nfeatures = int(nfeatures)
        self.max_feature_entries = int(max_feature_entries)
        self.max_pair_entries = int(max_pair_entries)
        self._lock = threading.RLock()
        self._feature_cache: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
        self._pair_cache: Dict[Tuple[str, str], Tuple[np.ndarray, np.ndarray]] = {}
        self._detector: Optional[Any] = None

    def clear(self) -> None:
        with self._lock:
            self._feature_cache.clear()
            self._pair_cache.clear()
            self._detector = None

    @staticmethod
    def _load_scaled_grayscale(rgb_path: str, eff_max_side: int) -> Optional[Tuple[np.ndarray, float]]:
        p = Path(rgb_path)
        if not p.exists():
            return None
        img = imread_unicode(p)
        if img is None or img.size == 0:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        h, w = gray.shape[:2]
        scale = min(1.0, float(eff_max_side) / float(max(h, w)))
        if scale < 1.0:
            gray_s = cv2.resize(gray, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)
        else:
            gray_s = gray
        return gray_s, scale

    def _detect_sift_locked(self, gray_s: np.ndarray, eff_nfeatures: int):
        with self._lock:
            if self._detector is None or eff_nfeatures != self.nfeatures:
                detector = cv2.SIFT_create(nfeatures=eff_nfeatures)
                if eff_nfeatures == self.nfeatures:
                    self._detector = detector
            else:
                detector = self._detector
            return detector.detectAndCompute(gray_s, None)

    def extract_features(
        self,
        rgb_path: str,
        max_side: Optional[int] = None,
        nfeatures: Optional[int] = None,
    ) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """
        Trích xuất (và lưu đệm trong phạm vi phiên dải bay) tọa độ điểm đặc trưng SIFT
        (ở hệ pixel gốc của ảnh) cùng bộ mô tả descriptor 128 chiều.
        """
        eff_max_side = self.max_side if max_side is None else int(max_side)
        eff_nfeatures = self.nfeatures if nfeatures is None else int(nfeatures)

        with self._lock:
            cached = self._feature_cache.get(rgb_path)
            if cached is not None:
                return cached

        loaded = self._load_scaled_grayscale(rgb_path, eff_max_side)
        if loaded is None:
            return None
        gray_s, scale = loaded

        kps, des = self._detect_sift_locked(gray_s, eff_nfeatures)
        if des is None or len(kps) < 12:
            return None
        pts_full = np.array([kp.pt for kp in kps], dtype=np.float64) / scale

        with self._lock:
            if len(self._feature_cache) >= self.max_feature_entries:
                self._feature_cache.pop(next(iter(self._feature_cache)))
            self._feature_cache[rgb_path] = (pts_full, des)
        return pts_full, des

    def get_pair_matches(
        self,
        rgb_path_prev: str,
        rgb_path_curr: str,
    ) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        pair_key = (rgb_path_prev, rgb_path_curr)
        with self._lock:
            cached = self._pair_cache.get(pair_key)
            if cached is not None:
                return cached

        feat_prev = self.extract_features(rgb_path_prev)
        feat_curr = self.extract_features(rgb_path_curr)
        if feat_prev is None or feat_curr is None:
            return None
        pts_prev, des_prev = feat_prev
        pts_curr, des_curr = feat_curr

        bf = cv2.BFMatcher(cv2.NORM_L2)
        matches = bf.knnMatch(des_curr, des_prev, k=2)
        cand_q: List[int] = []
        cand_t: List[int] = []
        for pair in matches:
            if len(pair) >= 2 and pair[0].distance < 0.78 * pair[1].distance:
                cand_q.append(pair[0].queryIdx)
                cand_t.append(pair[0].trainIdx)
        p_curr_c = pts_curr[cand_q] if cand_q else np.empty((0, 2), dtype=np.float64)
        p_prev_c = pts_prev[cand_t] if cand_t else np.empty((0, 2), dtype=np.float64)

        with self._lock:
            if len(self._pair_cache) >= self.max_pair_entries:
                self._pair_cache.pop(next(iter(self._pair_cache)))
            self._pair_cache[pair_key] = (p_curr_c, p_prev_c)
        return p_curr_c, p_prev_c


def _is_valid_sift_affine(m_mat: np.ndarray, model: str) -> bool:
    if model == "4dof_similarity":
        sc = float(math.hypot(m_mat[0, 0], m_mat[0, 1]))
        return 0.90 <= sc <= 1.12
    det = float(np.linalg.det(m_mat[:, :2]))
    return 0.81 <= det <= 1.25


def _fit_sift_transform_model(
    src_m: np.ndarray,
    dst_m: np.ndarray,
    model: Literal["4dof_similarity", "6dof_affine", "8dof_homography"],
    ransac_thr: float,
    min_inliers: int,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    if model == "8dof_homography":
        h_m, mask = cv2.findHomography(src_m, dst_m, method=cv2.RANSAC, ransacReprojThreshold=ransac_thr)
        if h_m is None or mask is None:
            return None
        inl = mask.ravel().astype(bool)
        return (h_m / h_m[2, 2], inl) if int(np.sum(inl)) >= min_inliers else None

    estimator = cv2.estimateAffinePartial2D if model == "4dof_similarity" else cv2.estimateAffine2D
    m_mat, mask = estimator(
        src_m, dst_m, method=cv2.RANSAC, ransacReprojThreshold=ransac_thr, maxIters=3000, confidence=0.995
    )
    if m_mat is None or mask is None:
        return None
    inl = mask.ravel().astype(bool)
    if int(np.sum(inl)) < min_inliers or not _is_valid_sift_affine(m_mat, model):
        return None
    return np.vstack([m_mat, [0.0, 0.0, 1.0]]), inl


def _estimate_visual_interframe_sift(
    frame_prev: StripFrameInput,
    frame_curr: StripFrameInput,
    t0: np.ndarray,
    model: Literal["4dof_similarity", "6dof_affine", "8dof_homography"] = "4dof_similarity",
    min_inliers: int = 10,
    max_gate_px: Optional[float] = None,
    sift_session: Optional[StripSiftSession] = None,
) -> Optional[Tuple[np.ndarray, int, float]]:
    """
    Khớp đặc trưng thị giác trực tiếp trên cặp ảnh RGB gốc (`_W.JPG`) bằng `SIFT + Lowe Ratio (0.78)
    + T0 Spatial Gating + RANSAC 4-DoF/6-DoF`.
    Lowe Ratio tự động loại các góc tấm pin lặp tuần hoàn (d1/d2 ≈ 0.98) và giữ lại các chi tiết
    vật lý duy nhất (cỏ dưới lối đi, vết bẩn kính, bóng cọc, dây cáp) -> khóa bước cột không bị aliasing!
    """
    if not frame_prev.rgb_path or not frame_curr.rgb_path:
        return None
    session = sift_session if sift_session is not None else StripSiftSession()
    pair_matches = session.get_pair_matches(frame_prev.rgb_path, frame_curr.rgb_path)
    if pair_matches is None:
        return None
    p_curr_c, p_prev_c = pair_matches
    if len(p_curr_c) < min_inliers:
        return None

    both_rtk = (frame_prev.rtk_fix_flag == 50) and (frame_curr.rtk_fix_flag == 50)
    scale_res = float(max(frame_curr.rgb_size)) / 4056.0
    default_gate = 120.0 if both_rtk else 1100.0
    gate_px = float(max_gate_px) if max_gate_px is not None else default_gate * scale_res

    p_curr_proj = project_points_homography(p_curr_c, t0)
    ok = np.linalg.norm(p_curr_proj - p_prev_c, axis=1) <= gate_px
    if int(np.sum(ok)) < min_inliers:
        return None

    src_m = p_curr_c[ok].astype(np.float64)
    dst_m = p_prev_c[ok].astype(np.float64)
    fitted = _fit_sift_transform_model(src_m, dst_m, model, 16.0 * scale_res, min_inliers)
    if fitted is None:
        return None

    t_mat, inl = fitted
    proj_in = project_points_homography(src_m[inl], t_mat)
    rmse_px = float(np.sqrt(np.mean(np.sum((proj_in - dst_m[inl]) ** 2, axis=1))))
    return t_mat, int(np.sum(inl)), rmse_px


# Thông số tiêu cự nội tại chuẩn hóa thực nghiệm (pixel) trên ảnh gốc đã khử méo (DewarpFlag=1)
# DJI_ZH20T Wide (4056x3040): f_px ≈ 3040 px (hiệu chỉnh thực địa trên TN19, TNDL, TT12)
# DJI_M2EA Wide  (8000x6000): f_px ≈ 5150 px (hiệu chỉnh thực địa trên BIM2)
CAMERA_PINHOLE_SPECS: Dict[str, Dict[str, Any]] = {
    "DJI_ZH20T": {
        "rgb_size": (4056, 3040),
        "focal_px": 3040.0,
        "sensor_w_mm": 6.17,
        "sensor_h_mm": 4.63,
        "focal_mm": 4.50,
    },
    "DJI_M2EA": {
        "rgb_size": (8000, 6000),
        "focal_px": 5150.0,
        "sensor_w_mm": 6.40,
        "sensor_h_mm": 4.80,
        "focal_mm": 4.50,
    },
}


@dataclass
class StripFrameInput:
    """Đầu vào của 1 khung ảnh RGB trong dải bay (`raw_image_pairs` chuẩn DATA_CONTRACT.md)."""

    image_pair_id: str
    strip_sequence_idx: int
    rgb_size: Tuple[int, int]  # (W, H)
    gps_x_utm: float
    gps_y_utm: float
    recorded_agl_m: float
    gimbal_yaw: float
    gimbal_pitch: float = -90.0
    gimbal_roll: float = 0.0
    lrf_target_distance_m: Optional[float] = None
    rtk_fix_flag: int = 50
    dewarp_applied_in_camera: bool = True
    dewarp_params: Optional[Dict[str, float]] = None
    panel_obbs_px: np.ndarray = field(default_factory=lambda: np.empty((0, 4, 2), dtype=np.float64))
    panel_confs: Optional[np.ndarray] = None
    camera_model: str = "DJI_ZH20T"
    rgb_path: Optional[str] = None

    @classmethod
    def from_cache_dict(
        cls,
        item: Dict[str, Any],
        strip_sequence_idx: int,
        camera_model: str,
    ) -> "StripFrameInput":
        return cls(
            image_pair_id=item["image_pair_id"],
            strip_sequence_idx=strip_sequence_idx,
            rgb_size=tuple(item["rgb_size"]),
            gps_x_utm=float(item["gps_x_utm"]),
            gps_y_utm=float(item["gps_y_utm"]),
            recorded_agl_m=float(item["recorded_agl_m"]),
            gimbal_yaw=float(item["gimbal_yaw"]),
            gimbal_pitch=float(item["gimbal_pitch"]),
            gimbal_roll=float(item["gimbal_roll"]),
            lrf_target_distance_m=item["lrf_target_distance_m"],
            rtk_fix_flag=int(item["rtk_fix_flag"]),
            dewarp_applied_in_camera=bool(item["dewarp_applied_in_camera"]),
            panel_obbs_px=np.asarray(item["panel_obbs_px"], dtype=np.float64),
            panel_confs=np.asarray(item["panel_confs"], dtype=np.float64),
            camera_model=camera_model,
            rgb_path=item["rgb_path"],
        )


@dataclass
class HomographyFitDiagnostics:
    """Kết quả ước lượng ma trận 8-DoF DLT Homography kèm phân tích số điều kiện Hartley."""

    H: np.ndarray  # (3, 3) float64
    inlier_mask: np.ndarray  # (K,) bool
    n_correspondences: int
    n_inliers: int
    inlier_rmse_m: float
    cond_raw_utm: float  # κ_8(A_raw) trên tọa độ UTM thô (chưa chuẩn hóa Hartley)
    cond_hartley: float  # κ_8(A_hartley) sau chuẩn hóa Hartley Isotropic Scaling
    cond_ratio_improvement: float


@dataclass
class FrameHomographyResult:
    """Kết quả chiếu tọa độ không gian EPSG:32649 của 1 khung ảnh trong dải bay."""

    image_pair_id: str
    strip_sequence_idx: int
    homography_px_to_utm: np.ndarray  # (3, 3) ma trận 8-DoF DLT cục bộ (Bước 3)
    initial_affine_px_to_utm: np.ndarray  # (3, 3) ma trận 4-DoF/6-DoF từ Bước 2
    anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"]
    is_boundary_anchor: bool
    n_boundary_landmarks_matched: int
    n_correspondences: int
    n_ransac_inliers: int
    cond_raw_utm: float
    cond_hartley: float
    rtk_clamp_applied: bool
    rtk_drift_before_clamp_m: float
    accumulated_drift_m: float
    qc_flag_pending: bool
    projected_panel_centers_utm: np.ndarray  # (N, 2) sau Bước 3 (Hartley 8-DoF DLT)
    projected_panel_corners_utm: np.ndarray  # (N, 4, 2) sau Bước 3
    refined_panel_centers_utm: np.ndarray  # (N, 2) sau Mass-Spring
    refined_panel_corners_utm: np.ndarray  # (N, 4, 2) sau Mass-Spring
    reprojection_rmse_cm: float
    aisle_intrusion_rate: float = 0.0  # Tỷ lệ tấm pin nội khung rơi vào lối đi trống (Negative-Space QC)
    gpkg_hole_rate: float = 0.0  # Tỷ lệ tấm .gpkg trong lõi FOV bị bỏ trống không có tấm chiếu phủ
    negative_space_shift_uv: Tuple[int, int] = (0, 0)  # Bước dịch lưới nguyên (ku, kv) đã hiệu chỉnh
    clean_panel_mask: Optional[np.ndarray] = None  # (N,) bool sau hậu xử lý OBB (diện tích + góc xoay + NMS)


@dataclass
class StripProjectionResult:
    """Kết quả toàn dải bay (`strip_id`) sau Quy trình 3 Bước."""

    plant_code: str
    strip_id: str
    anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"]
    interframe_model: Literal["4dof_similarity", "6dof_affine"]
    anchor_frame_indices: List[int]
    lever_arm_offset_utm: Tuple[float, float]
    frames: List[FrameHomographyResult]
    mean_aisle_intrusion_rate: float = 0.0
    mean_gpkg_hole_rate: float = 0.0
    cross_frame_id_agreement_pct: float = 0.0
    strip_closure_error_m: float = 0.0


# =============================================================================
# 1. TIỆN ÍCH CHIẾU TỌA ĐỘ & MÔ HÌNH PINHOLE GPS/RTK THÔ (BASELINE M1)
# =============================================================================


def project_points_homography(pts: np.ndarray, h_mat: np.ndarray) -> np.ndarray:
    """Chiếu tập điểm 2D shape (N, 2) qua ma trận Homography 3x3."""
    arr = np.asarray(pts, dtype=np.float64)
    if arr.size == 0:
        return arr.reshape(0, 2).copy()
    orig_shape = arr.shape
    flat = arr.reshape(-1, 2)
    homog = np.hstack([flat, np.ones((len(flat), 1), dtype=np.float64)])
    proj = homog @ np.asarray(h_mat, dtype=np.float64).T
    w = proj[:, 2:3]
    w = np.where(np.abs(w) < 1e-12, 1e-12, w)
    out = proj[:, :2] / w
    return out.reshape(orig_shape)


def get_effective_altitude_m(
    recorded_agl_m: float,
    lrf_target_distance_m: Optional[float] = None,
    strip_median_lrf_m: Optional[float] = None,
) -> float:
    """
    Xác định độ cao hiệu dụng từ camera tới mặt phẳng giàn pin:
    Ưu tiên trung vị LRF của dải bay (tránh đột biến khi tia laser rơi xuống đường biên/đất)
    hoặc LRF hợp lệ của khung ảnh (5m < LRF < 120m), fallback sang recorded_agl_m.
    """
    if strip_median_lrf_m is not None and 5.0 < strip_median_lrf_m < 120.0:
        return float(strip_median_lrf_m)
    if lrf_target_distance_m is not None and 5.0 < lrf_target_distance_m < 120.0:
        return float(lrf_target_distance_m)
    return float(max(recorded_agl_m, 5.0))


def build_pinhole_prior_px_to_utm(
    rgb_size: Tuple[int, int],
    gps_x_utm: float,
    gps_y_utm: float,
    altitude_m: float,
    gimbal_yaw_deg: float,
    camera_model: str = "DJI_ZH20T",
    dewarp_params: Optional[Dict[str, float]] = None,
    focal_px_override: Optional[float] = None,
) -> np.ndarray:
    """
    Ma trận biến đổi phẳng 4-DoF (3x3) từ pixel ảnh RGB (u, v) sang UTM (X, Y) EPSG:32649
    dựa thuần túy trên dữ liệu EXIF/XMP (GPS/RTK, độ cao, GimbalYawDegree) — dùng làm:
      - Khởi tạo thô cho Bước 1 (tìm FOV và truy vấn `get_block_string_boundary_landmarks`).
      - Phương pháp cơ sở M1 (`GPS/RTK thô`) trong bảng khảo sát 5 phương pháp.

    Quy ước trục đã kiểm chứng thực địa trên cả 4 nhà máy Ninh Thuận:
      - Trục ảnh: u sang phải, v xuống dưới; tâm quang học (cx, cy).
      - Khi gimbal_yaw = 0° (đỉnh ảnh hướng Bắc +Y_UTM): dx_right = +East, dy_up = +North.
      - Khi camera quay theo chiều kim đồng hồ góc yaw_deg: góc quay toán học = -yaw_deg.
    """
    w, h = float(rgb_size[0]), float(rgb_size[1])
    spec = CAMERA_PINHOLE_SPECS.get(camera_model, CAMERA_PINHOLE_SPECS["DJI_ZH20T"])

    if focal_px_override is not None and focal_px_override > 100.0:
        fx = fy = float(focal_px_override)
        cx, cy = w / 2.0, h / 2.0
    elif dewarp_params and "fx" in dewarp_params and "fy" in dewarp_params:
        fx = float(dewarp_params["fx"])
        fy = float(dewarp_params["fy"])
        cx = float(dewarp_params.get("cx_opencv", w / 2.0))
        cy = float(dewarp_params.get("cy_opencv", h / 2.0))
    else:
        base_w = float(spec["rgb_size"][0])
        scale_w = w / base_w
        fx = fy = float(spec["focal_px"]) * scale_w
        cx, cy = w / 2.0, h / 2.0

    gsd_x = float(altitude_m) / fx
    gsd_y = float(altitude_m) / fy

    rad = math.radians(-float(gimbal_yaw_deg))
    c, s = math.cos(rad), math.sin(rad)

    # Chiếu độ lệch pixel quanh tâm quang học sang hệ trục UTM Đông/Bắc theo góc quay yaw
    a11 = c * gsd_x
    a12 = s * gsd_y
    a21 = s * gsd_x
    a22 = -c * gsd_y
    tx = float(gps_x_utm) - (a11 * cx + a12 * cy)
    ty = float(gps_y_utm) - (a21 * cx + a22 * cy)

    return np.array(
        [
            [a11, a12, tx],
            [a21, a22, ty],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )


# =============================================================================
# 2. CHUẨN HÓA HARTLEY & GIẢI 8-DoF DLT HOMOGRAPHY (SVD + RANSAC + LM)
# =============================================================================


def hartley_normalize_points(pts: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """
    Chuẩn hóa đẳng hướng Hartley (Hartley Isotropic Scaling):
    Tịnh tiến trọng tâm về (0, 0) và co giãn tỷ lệ để khoảng cách Euclid trung bình
    tới gốc tọa độ bằng đúng sqrt(2).
    """
    arr = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    if len(arr) == 0:
        return arr.copy(), np.eye(3, dtype=np.float64)

    mean = np.mean(arr, axis=0)
    shifted = arr - mean
    mean_dist = float(np.mean(np.linalg.norm(shifted, axis=1)))
    scale = (math.sqrt(2.0) / mean_dist) if mean_dist > 1e-12 else 1.0

    T = np.array(
        [
            [scale, 0.0, -scale * mean[0]],
            [0.0, scale, -scale * mean[1]],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    pts_norm = shifted * scale
    return pts_norm, T


def build_dlt_design_matrix(src_pts: np.ndarray, dst_pts: np.ndarray) -> np.ndarray:
    """
    Lập ma trận thiết kế DLT A kích thước (2K, 9) cho bài toán A * h = 0:
      [-u, -v, -1,  0,  0,  0,  X*u, X*v, X]
      [ 0,  0,  0, -u, -v, -1,  Y*u, Y*v, Y]
    """
    src = np.asarray(src_pts, dtype=np.float64).reshape(-1, 2)
    dst = np.asarray(dst_pts, dtype=np.float64).reshape(-1, 2)
    k = len(src)
    A = np.zeros((2 * k, 9), dtype=np.float64)

    u, v = src[:, 0], src[:, 1]
    x, y = dst[:, 0], dst[:, 1]

    A[0::2, 0] = -u
    A[0::2, 1] = -v
    A[0::2, 2] = -1.0
    A[0::2, 6] = x * u
    A[0::2, 7] = x * v
    A[0::2, 8] = x

    A[1::2, 3] = -u
    A[1::2, 4] = -v
    A[1::2, 5] = -1.0
    A[1::2, 6] = y * u
    A[1::2, 7] = y * v
    A[1::2, 8] = y
    return A


def compute_dlt_condition_number(src_pts: np.ndarray, dst_pts: np.ndarray) -> Tuple[float, float]:
    """
    Tính số điều kiện của ma trận thiết kế DLT A:
      - kappa_8 = sigma_1 / sigma_8 (độ điều kiện của không gian 8 bậc tự do)
      - kappa_9 = sigma_1 / sigma_9 (toàn ma trận 9 cột; rất lớn khi hội tụ nghiệm null-space)
    """
    A = build_dlt_design_matrix(src_pts, dst_pts)
    sv = np.linalg.svd(A, compute_uv=False)
    s1 = float(sv[0]) if len(sv) > 0 else 1.0
    s8 = float(sv[7]) if len(sv) >= 8 else 1e-18
    s9 = float(sv[8]) if len(sv) >= 9 else 1e-18
    kappa_8 = s1 / max(s8, 1e-30)
    kappa_9 = s1 / max(s9, 1e-30)
    return float(kappa_8), float(kappa_9)


def solve_dlt_homography_raw(src_pts: np.ndarray, dst_pts: np.ndarray) -> np.ndarray:
    """
    Giải SVD DLT trực tiếp trên tọa độ thô KHÔNG chuẩn hóa Hartley.
    Chỉ dùng để đối chứng số điều kiện κ(A) và độ bất ổn định số học với Hartley DLT.
    """
    A = build_dlt_design_matrix(src_pts, dst_pts)
    # Bắt buộc full_matrices=True để luôn lấy đúng vector kỳ dị thứ 9 (null-space) kể cả khi K=4 (A là 8x9)
    _, _, vt = np.linalg.svd(A, full_matrices=True)
    H = vt[-1].reshape(3, 3)
    if abs(H[2, 2]) > 1e-15:
        H = H / H[2, 2]
    return H


def solve_dlt_homography_hartley(src_pts: np.ndarray, dst_pts: np.ndarray) -> np.ndarray:
    """
    Giải 8-DoF DLT Homography với chuẩn hóa đẳng hướng Hartley (Hartley & Zisserman Ch. 4):
      1. Chuẩn hóa src -> t_src, dst -> t_dst sao cho tâm (0,0) và khoảng cách TB = sqrt(2).
      2. Giải SVD trên ma trận a_tilde đã chuẩn hóa (số điều kiện κ(A) giảm ~10^13 lần).
      3. Khử chuẩn hóa: H = inv(t_dst) @ h_tilde @ t_src, chuẩn hóa H /= H[2, 2].
    """
    src_n, t_src = hartley_normalize_points(src_pts)
    dst_n, t_dst = hartley_normalize_points(dst_pts)
    a_tilde = build_dlt_design_matrix(src_n, dst_n)
    _, _, vt = np.linalg.svd(a_tilde, full_matrices=True)
    h_tilde = vt[-1].reshape(3, 3)
    h_mat = np.linalg.inv(t_dst) @ h_tilde @ t_src
    if abs(h_mat[2, 2]) > 1e-15:
        h_mat = h_mat / h_mat[2, 2]
    return h_mat


def _refine_homography_nonlinear_hartley(
    src_pts: np.ndarray,
    dst_pts: np.ndarray,
    h_init: np.ndarray,
) -> np.ndarray:
    """Tinh chỉnh phi tuyến (Levenberg-Marquardt) cực tiểu sai số tái chiếu hình học trong miền Hartley."""
    src_n, t_src = hartley_normalize_points(src_pts)
    dst_n, t_dst = hartley_normalize_points(dst_pts)
    h_tilde0 = t_dst @ h_init @ np.linalg.inv(t_src)
    if abs(h_tilde0[2, 2]) > 1e-12:
        h_tilde0 = h_tilde0 / h_tilde0[2, 2]
    p0 = h_tilde0.ravel()[:8].copy()

    def _residuals(params: np.ndarray) -> np.ndarray:
        h_t = np.array(
            [
                [params[0], params[1], params[2]],
                [params[3], params[4], params[5]],
                [params[6], params[7], 1.0],
            ],
            dtype=np.float64,
        )
        proj = project_points_homography(src_n, h_t)
        return (proj - dst_n).ravel()

    try:
        sol = least_squares(_residuals, p0, method="lm", max_nfev=60)
        p = sol.x
        h_tilde = np.array(
            [[p[0], p[1], p[2]], [p[3], p[4], p[5]], [p[6], p[7], 1.0]],
            dtype=np.float64,
        )
        h_mat = np.linalg.inv(t_dst) @ h_tilde @ t_src
        if abs(h_mat[2, 2]) > 1e-15:
            h_mat = h_mat / h_mat[2, 2]
        return h_mat
    except Exception:
        return h_init


def _is_non_collinear_quad(pts: np.ndarray) -> bool:
    """Kiểm tra 4 điểm không có bộ 3 nào thẳng hàng để tránh suy biến ma trận DLT."""
    for i in range(4):
        idx = [j for j in range(4) if j != i]
        a, b, c = pts[idx[0]], pts[idx[1]], pts[idx[2]]
        area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if area2 < 1e-3:
            return False
    return True


def _update_adaptive_ransac_iters(n_iters: int, cnt: int, n_total: int) -> int:
    w_ratio = cnt / float(n_total)
    if w_ratio <= 0.25:
        return n_iters
    denom = math.log(max(1.0 - w_ratio**4, 1e-12))
    if denom >= -1e-9:
        return n_iters
    return min(n_iters, max(60, int(math.ceil(math.log(1.0 - 0.999) / denom))))


def _ransac_hartley_inliers(
    src_n: np.ndarray,
    dst_n: np.ndarray,
    thr_norm: float,
    max_iters: int,
    seed: int,
) -> np.ndarray:
    n = len(src_n)
    rng = np.random.default_rng(seed)
    best_inliers = np.zeros(n, dtype=bool)
    best_count = 0
    best_err_sum = float("inf")

    a_all = build_dlt_design_matrix(src_n, dst_n)
    _, _, vt_all = np.linalg.svd(a_all, full_matrices=True)
    h_t_all = vt_all[-1].reshape(3, 3)
    err0 = np.linalg.norm(project_points_homography(src_n, h_t_all) - dst_n, axis=1)
    inl0 = err0 < thr_norm
    if int(inl0.sum()) >= 4:
        best_inliers = inl0
        best_count = int(inl0.sum())
        best_err_sum = float(np.sum(err0[inl0]))

    n_iters = max_iters
    it = 0
    while it < n_iters:
        it += 1
        sample = rng.choice(n, size=4, replace=False)
        if not _is_non_collinear_quad(src_n[sample]):
            continue
        a_s = build_dlt_design_matrix(src_n[sample], dst_n[sample])
        _, _, vt_s = np.linalg.svd(a_s, full_matrices=True)
        h_t = vt_s[-1].reshape(3, 3)
        if abs(h_t[2, 2]) < 1e-12:
            continue
        errs = np.linalg.norm(project_points_homography(src_n, h_t) - dst_n, axis=1)
        inliers = errs < thr_norm
        cnt = int(inliers.sum())
        err_sum = float(np.sum(errs[inliers])) if cnt > 0 else float("inf")
        if cnt > best_count or (cnt == best_count and cnt >= 4 and err_sum < best_err_sum):
            best_count = cnt
            best_inliers = inliers
            best_err_sum = err_sum
            n_iters = _update_adaptive_ransac_iters(n_iters, cnt, n)

    if int(best_inliers.sum()) < 4:
        return np.ones(n, dtype=bool)
    return best_inliers


def estimate_homography_hartley_ransac(
    src_pts: np.ndarray,
    dst_pts: np.ndarray,
    reproj_threshold_m: float = 0.25,
    max_iters: int = 1200,
    refine_nonlinear: bool = True,
    seed: int = 42,
) -> HomographyFitDiagnostics:
    """
    Ước lượng 8-DoF DLT Homography bền vững bằng RANSAC + Chuẩn hóa Hartley + Tinh chỉnh LM.
    Đồng thời đo chính xác số điều kiện ma trận κ(A) trước (Raw UTM) và sau (Hartley).
    """
    src = np.asarray(src_pts, dtype=np.float64).reshape(-1, 2)
    dst = np.asarray(dst_pts, dtype=np.float64).reshape(-1, 2)
    n = len(src)
    if n < 4:
        raise ValueError(f"Cần tối thiểu 4 cặp điểm để giải 8-DoF Homography (hiện có {n}).")

    src_n, _ = hartley_normalize_points(src)
    dst_n, t_dst = hartley_normalize_points(dst)
    thr_norm = float(reproj_threshold_m) * float(t_dst[0, 0])

    if n == 4:
        h_best = solve_dlt_homography_hartley(src, dst)
        best_inliers = np.ones(n, dtype=bool)
    else:
        best_inliers = _ransac_hartley_inliers(src_n, dst_n, thr_norm, max_iters, seed)
        h_best = solve_dlt_homography_hartley(src[best_inliers], dst[best_inliers])
        if refine_nonlinear and int(best_inliers.sum()) >= 6:
            h_best = _refine_homography_nonlinear_hartley(src[best_inliers], dst[best_inliers], h_best)

        errs_m = np.linalg.norm(project_points_homography(src, h_best) - dst, axis=1)
        refined_inl = errs_m < reproj_threshold_m
        if int(refined_inl.sum()) >= 4:
            best_inliers = refined_inl

    proj_in = project_points_homography(src[best_inliers], h_best)
    rmse_m = float(np.sqrt(np.mean(np.sum((proj_in - dst[best_inliers]) ** 2, axis=1))))

    cond_raw_in, _ = compute_dlt_condition_number(src[best_inliers], dst[best_inliers])
    src_in_n, _ = hartley_normalize_points(src[best_inliers])
    dst_in_n, _ = hartley_normalize_points(dst[best_inliers])
    cond_hart_in, _ = compute_dlt_condition_number(src_in_n, dst_in_n)

    return HomographyFitDiagnostics(
        H=h_best,
        inlier_mask=best_inliers,
        n_correspondences=n,
        n_inliers=int(best_inliers.sum()),
        inlier_rmse_m=rmse_m,
        cond_raw_utm=cond_raw_in,
        cond_hartley=cond_hart_in,
        cond_ratio_improvement=cond_raw_in / max(cond_hart_in, 1e-12),
    )


# =============================================================================
# 3. BƯỚC 1: KHÓA CỨNG HAI ĐẦU DẢI BAY (BIDIRECTIONAL BOUNDARY-ANCHORED ENDS)
# =============================================================================


def _order_obb_corners_to_utm_reference(
    corners_px: np.ndarray,
    h_approx: np.ndarray,
    ref_corners_utm: np.ndarray,
) -> np.ndarray:
    """
    Sắp xếp 4 đỉnh OBB trên ảnh pixel sao cho khớp thứ tự [TL, TR, BR, BL]
    với `ref_corners_utm` (shape 4x2) thông qua phép chiếu xấp xỉ h_approx.
    """
    proj_c = project_points_homography(corners_px, h_approx)
    cost = np.linalg.norm(proj_c[:, None, :] - ref_corners_utm[None, :, :], axis=2)
    row_ind, col_ind = linear_sum_assignment(cost)
    ordered = np.zeros_like(corners_px, dtype=np.float64)
    for r, c in zip(row_ind, col_ind):
        ordered[c] = corners_px[r]
    return ordered


def _estimate_local_scale_correction(
    centers_px: np.ndarray,
    h_prior: np.ndarray,
    plant_code: str,
) -> float:
    """
    Tự hiệu chuẩn tỷ lệ mét/pixel (scale factor s_corr quanh 1.0) bằng cách so sánh
    bước lưới tấm pin nhỏ nhất trên ảnh sau chiếu thô với bước lưới chuẩn của nhà máy.
    Khử sai số giữa độ cao ghi nhận (AGL/LRF) và cao độ mặt bàn pin thực tế.
    """
    if len(centers_px) < 12:
        return 1.0
    proj = project_points_homography(centers_px, h_prior)
    kt = cKDTree(proj)
    dd, _ = kt.query(proj, k=2)
    nn1_med = float(np.median(dd[:, 1]))
    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    min_spacing = min(du, dv)
    if nn1_med < 0.2:
        return 1.0
    s_corr = min_spacing / nn1_med
    # Chỉ nhận hệ số hiệu chuẩn hợp lý trong biên [0.80, 1.25]
    if 0.80 <= s_corr <= 1.25:
        return float(s_corr)
    return 1.0


def _apply_scale_around_image_center(
    h_mat: np.ndarray,
    rgb_size: Tuple[int, int],
    scale_factor: float,
) -> np.ndarray:
    """Co giãn phép chiếu H quanh tâm ảnh (W/2, H/2) theo hệ số `scale_factor`."""
    cx, cy = rgb_size[0] / 2.0, rgb_size[1] / 2.0
    s_mat = np.array(
        [
            [scale_factor, 0.0, cx * (1.0 - scale_factor)],
            [0.0, scale_factor, cy * (1.0 - scale_factor)],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    return h_mat @ s_mat


def _apply_rotation_around_utm_point(
    h_mat: np.ndarray,
    center_utm: np.ndarray,
    dtheta_rad: float,
) -> np.ndarray:
    """Xoay phép chiếu H quanh 1 điểm tâm UTM một góc nhỏ `dtheta_rad` (khử sai số góc la bàn/gimbal yaw)."""
    cx, cy = float(center_utm[0]), float(center_utm[1])
    c, s = math.cos(dtheta_rad), math.sin(dtheta_rad)
    t1 = np.array([[1.0, 0.0, -cx], [0.0, 1.0, -cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    r_mat = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    t2 = np.array([[1.0, 0.0, cx], [0.0, 1.0, cy], [0.0, 0.0, 1.0]], dtype=np.float64)
    return t2 @ r_mat @ t1 @ h_mat


def _estimate_lattice_axis_angle(pts: np.ndarray, min_spacing_m: float) -> Optional[float]:
    """Ước lượng góc hướng trục ngắn của lưới tấm pin trong [0, pi) từ các láng giềng gần nhất."""
    if len(pts) < 8:
        return None
    kt = cKDTree(pts)
    dd, ii = kt.query(pts, k=2)
    vecs = pts[ii[:, 1]] - pts
    lens = dd[:, 1]
    good = (lens >= 0.72 * min_spacing_m) & (lens <= 1.28 * min_spacing_m)
    if int(np.sum(good)) < 4:
        return None
    ang = np.arctan2(vecs[good, 1], vecs[good, 0]) % math.pi
    return 0.5 * math.atan2(float(np.mean(np.sin(2.0 * ang))), float(np.mean(np.cos(2.0 * ang))))


def valid_panel_area_mask(obbs_px: np.ndarray, min_ratio: float = 0.58, max_ratio: float = 1.55) -> np.ndarray:
    """
    Lọc các hộp OBB phát hiện bị vỡ mảnh/cắt biên (diện tích quá nhỏ < 58% hoặc quá lớn > 155%
    so với trung vị diện tích tấm pin trong khung hình) trước khi giải Homography cục bộ.
    """
    arr = np.asarray(obbs_px, dtype=np.float64)
    n = len(arr)
    if n == 0:
        return np.zeros(0, dtype=bool)
    if n < 6:
        return np.ones(n, dtype=bool)
    # Diện tích tứ giác theo công thức Shoelace (vector hóa nhanh)
    x = arr[:, :, 0]
    y = arr[:, :, 1]
    areas = 0.5 * np.abs(np.sum(x * np.roll(y, -1, axis=1) - y * np.roll(x, -1, axis=1), axis=1))
    med_area = float(np.median(areas))
    if med_area < 1e-3:
        return np.ones(n, dtype=bool)
    return (areas >= min_ratio * med_area) & (areas <= max_ratio * med_area)


def _apply_center_distance_nms(
    arr: np.ndarray,
    keep: np.ndarray,
    confs: Optional[np.ndarray],
    min_dist: float,
) -> None:
    n = len(arr)
    centers = arr.mean(axis=1)
    scores = (
        np.asarray(confs, dtype=np.float64)
        if confs is not None and len(confs) == n
        else np.ones(n, dtype=np.float64)
    )
    cand_idxs = np.nonzero(keep)[0]
    order = cand_idxs[np.argsort(-scores[cand_idxs])]
    accepted_pts: List[np.ndarray] = []
    for idx in order:
        c = centers[idx]
        if accepted_pts:
            dists = np.linalg.norm(np.asarray(accepted_pts) - c[None, :], axis=1)
            if float(np.min(dists)) < min_dist:
                keep[idx] = False
                continue
        accepted_pts.append(c)


def filter_clean_panel_obbs(
    obbs_px: np.ndarray,
    confs: Optional[np.ndarray] = None,
    min_area_ratio: float = 0.58,
    max_area_ratio: float = 1.55,
    max_angle_dev_deg: float = 15.0,
    min_center_dist_ratio: float = 0.45,
) -> np.ndarray:
    """
    Hậu xử lý làm sạch dự đoán AI 2A (YOLO11s-OBB) trước Bước 3 & trước hiển thị/ghép cặp:
      1. Lọc diện tích bất thường (vỡ mảnh / ghép đôi 2 tấm: [0.58×, 1.55×] trung vị).
      2. Lọc đồng thuận góc định hướng (Orientation Consensus): loại các hộp xoay chéo > ±15°
         so với trục chính của giàn pin trong khung hình.
      3. Khử hộp trùng lặp theo tâm (Center-Distance NMS): loại các dự đoán trùng lên cùng 1 tấm
         (khoảng cách tâm < 0.45 × cạnh ngắn trung vị), ưu tiên giữ hộp có `confidence` cao hơn.
    Trả về mặt nạ boolean (N,) giữ nguyên thứ tự chỉ số của `obbs_px`.
    """
    arr = np.asarray(obbs_px, dtype=np.float64)
    n = len(arr)
    if n == 0:
        return np.zeros(0, dtype=bool)
    if n < 6:
        return np.ones(n, dtype=bool)

    keep = valid_panel_area_mask(arr, min_ratio=min_area_ratio, max_ratio=max_area_ratio)
    if int(np.sum(keep)) < 4:
        return keep

    # 2. Lọc đồng thuận góc định hướng theo cạnh dài nhất của từng OBB
    e0 = arr[:, 1, :] - arr[:, 0, :]
    e1 = arr[:, 2, :] - arr[:, 1, :]
    l0 = np.linalg.norm(e0, axis=1)
    l1 = np.linalg.norm(e1, axis=1)
    long_e = np.where((l0 >= l1)[:, None], e0, e1)
    short_len = np.minimum(l0, l1)
    angles = np.arctan2(long_e[:, 1], long_e[:, 0]) % math.pi

    valid_ang = angles[keep]
    dom_ang = 0.5 * math.atan2(
        float(np.mean(np.sin(2.0 * valid_ang))),
        float(np.mean(np.cos(2.0 * valid_ang))),
    )
    ang_diff = np.abs(angles - dom_ang)
    ang_diff = np.minimum(ang_diff, math.pi - ang_diff)
    ang_ok = ang_diff <= math.radians(max_angle_dev_deg)
    if int(np.sum(keep & ang_ok)) >= 4:
        keep = keep & ang_ok

    # 3. Khử hộp trùng lặp (Center-Distance NMS)
    med_short = float(np.median(short_len[keep])) if np.any(keep) else 0.0
    if med_short > 2.0:
        _apply_center_distance_nms(arr, keep, confs, min_center_dist_ratio * med_short)

    return keep


def _apply_utm_translation(h_mat: np.ndarray, dx_utm: float, dy_utm: float) -> np.ndarray:
    """Dịch chuyển phép chiếu H trong hệ tọa độ UTM một đoạn (dx_utm, dy_utm)."""
    t_shift = np.array(
        [[1.0, 0.0, dx_utm], [0.0, 1.0, dy_utm], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )
    return t_shift @ h_mat


def detect_image_boundary_panels(
    centers_px: np.ndarray,
    h_approx: np.ndarray,
    rgb_size: Tuple[int, int],
    plant_code: str,
) -> np.ndarray:
    """
    Nhận diện các tấm pin nằm tại **biên vật lý của bàn pin / lối đi nội bộ** trên ảnh RGB:
    - Nằm hoàn toàn bên trong khung hình (cách mép ảnh >= 6% chiều rộng/cao để loại biên cắt FOV).
    - Khuyết láng giềng ở ít nhất 1 trong 2 phía dọc theo trục dài bàn pin (hoặc khuyết cả hướng ngang)
      nhưng vẫn có láng giềng ở phía đối diện (chứng tỏ là tấm đầu/cuối bàn pin, không phải nhiễu rời).
    Trả về mảng chỉ số của các tấm pin biên trong `centers_px`.
    """
    n = len(centers_px)
    if n < 8:
        return np.empty((0,), dtype=int)

    w, h = float(rgb_size[0]), float(rgb_size[1])
    margin_x = max(0.06 * w, 120.0)
    margin_y = max(0.06 * h, 100.0)
    inside_mask = (
        (centers_px[:, 0] >= margin_x)
        & (centers_px[:, 0] <= w - margin_x)
        & (centers_px[:, 1] >= margin_y)
        & (centers_px[:, 1] <= h - margin_y)
    )

    proj = project_points_homography(centers_px, h_approx)
    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    # Tìm trục chính của lưới tấm pin từ các vector láng giềng gần nhất
    kt = cKDTree(proj)
    dd, ii = kt.query(proj, k=min(5, n))
    # Vector gần nhất ~ min(du, dv)
    min_sp = min(du, dv)
    max_sp = max(du, dv)
    vecs = proj[ii[:, 1]] - proj
    lens = dd[:, 1]
    good_v = (lens > 0.65 * min_sp) & (lens < 1.35 * min_sp)
    if np.sum(good_v) < 5:
        return np.empty((0,), dtype=int)

    angles = np.arctan2(vecs[good_v, 1], vecs[good_v, 0]) % math.pi
    # Trung bình tuần hoàn bậc 2
    mean_ang = 0.5 * math.atan2(float(np.mean(np.sin(2.0 * angles))), float(np.mean(np.cos(2.0 * angles))))
    axis_a = np.array([math.cos(mean_ang), math.sin(mean_ang)], dtype=np.float64)
    axis_b = np.array([-axis_a[1], axis_a[0]], dtype=np.float64)

    # Gán khoảng cách chuẩn cho trục a (min_sp) và trục b (max_sp)
    # Kiểm tra bằng tỷ lệ lân cận dọc theo trục b
    boundary_indices: List[int] = []
    search_r = max_sp * 1.45
    neighbors_all = kt.query_ball_point(proj, r=search_r)

    for i in range(n):
        if not inside_mask[i]:
            continue
        nbrs = neighbors_all[i]
        if len(nbrs) < 2:
            continue
        rel = proj[nbrs] - proj[i]
        pa = rel @ axis_a
        pb = rel @ axis_b

        has_pos_a = bool(np.any((pa > 0.60 * min_sp) & (pa < 1.40 * min_sp) & (np.abs(pb) < 0.45 * max_sp)))
        has_neg_a = bool(np.any((pa < -0.60 * min_sp) & (pa > -1.40 * min_sp) & (np.abs(pb) < 0.45 * max_sp)))
        has_pos_b = bool(np.any((pb > 0.60 * max_sp) & (pb < 1.40 * max_sp) & (np.abs(pa) < 0.45 * min_sp)))
        has_neg_b = bool(np.any((pb < -0.60 * max_sp) & (pb > -1.40 * max_sp) & (np.abs(pa) < 0.45 * min_sp)))

        # Tấm biên bàn pin: có láng giềng 1 phía và hở hoàn toàn phía kia trên ít nhất 1 trục
        is_end_a = has_pos_a ^ has_neg_a
        is_end_b = has_pos_b ^ has_neg_b
        if is_end_a or is_end_b:
            boundary_indices.append(i)

    return np.asarray(boundary_indices, dtype=int)


def _match_panels_mutual_radius(
    proj_centers_utm: np.ndarray,
    gpkg_centers_utm: np.ndarray,
    gpkg_cands: Sequence[ModuleCandidate],
    radius_m: float = 0.524,
) -> List[Tuple[int, ModuleCandidate, float]]:
    """Ghép 1-đối-1 hai chiều (mutual nearest / Hungarian cục bộ) trong bán kính `radius_m`."""
    if len(proj_centers_utm) == 0 or len(gpkg_centers_utm) == 0:
        return []
    kt_g = cKDTree(gpkg_centers_utm)
    dd, ii = kt_g.query(proj_centers_utm, k=1, distance_upper_bound=radius_m)

    # Giữ cặp có khoảng cách nhỏ nhất cho mỗi tấm GPKG để đảm bảo 1-đối-1 tuyệt đối
    best_for_gpkg: Dict[int, Tuple[int, float]] = {}
    for det_idx, (dist, g_idx) in enumerate(zip(dd, ii)):
        if not np.isfinite(dist) or g_idx >= len(gpkg_cands):
            continue
        if g_idx not in best_for_gpkg or dist < best_for_gpkg[g_idx][1]:
            best_for_gpkg[int(g_idx)] = (int(det_idx), float(dist))

    matches: List[Tuple[int, ModuleCandidate, float]] = []
    for g_idx, (det_idx, dist) in best_for_gpkg.items():
        matches.append((det_idx, gpkg_cands[g_idx], dist))
    return matches


def _evaluate_alignment_hypothesis(
    proj_centers: np.ndarray,
    boundary_det_indices: np.ndarray,
    gpkg_centers: np.ndarray,
    gpkg_kdtree: cKDTree,
    landmark_pts: np.ndarray,
    fov_poly_utm: Polygon,
    plant_bounds: Optional[Tuple[float, float, float, float]] = None,
    match_tol_m: float = 0.48,
) -> Tuple[float, int, float]:
    """
    Đánh giá chất lượng 1 giả thuyết dịch chuyển (dx, dy) bằng điểm tổng hợp chống trượt cột tuần hoàn:
      1. Forward coverage: tỷ lệ tấm pin ảnh (trong ranh giới nhà máy) khớp được vào `.gpkg` (< match_tol_m).
      2. Reverse coverage: tỷ lệ tấm pin `.gpkg` nằm trong vùng FOV lõi được ảnh phát hiện phủ khớp.
      3. Boundary landmark score: tỷ lệ điểm neo biên (`BoundaryLandmark`) trong FOV khớp tấm biên ảnh.
    Nếu bị trượt 1 cột tại biên lối đi, forward hoặc reverse coverage lập tức sụt mạnh và mất khớp landmark!
    """
    if len(proj_centers) == 0 or len(gpkg_centers) == 0:
        return -1e9, 0, 1e9

    # Lọc các tấm ảnh nằm trong vùng bao tổng của nhà máy (+1.8m để vẫn phạt trượt cột ra biên đường)
    if plant_bounds is not None:
        pb_minx, pb_miny, pb_maxx, pb_maxy = plant_bounds
        in_plant = (
            (proj_centers[:, 0] >= pb_minx - 1.8)
            & (proj_centers[:, 0] <= pb_maxx + 1.8)
            & (proj_centers[:, 1] >= pb_miny - 1.8)
            & (proj_centers[:, 1] <= pb_maxy + 1.8)
        )
        eval_proj = proj_centers[in_plant] if int(np.sum(in_plant)) >= 10 else proj_centers
    else:
        eval_proj = proj_centers

    # 1. Forward support
    dd_f, _ = gpkg_kdtree.query(eval_proj, k=1)
    inliers_f = dd_f < match_tol_m
    fwd_rate = float(np.mean(inliers_f))
    mean_err_f = float(np.mean(dd_f[inliers_f])) if np.any(inliers_f) else match_tol_m

    # 2. Reverse support (chỉ tính các tấm GPKG nằm gọn trong FOV đã co biên 2.0m)
    minx, miny, maxx, maxy = fov_poly_utm.bounds
    in_box = (
        (gpkg_centers[:, 0] >= minx + 2.0)
        & (gpkg_centers[:, 0] <= maxx - 2.0)
        & (gpkg_centers[:, 1] >= miny + 2.0)
        & (gpkg_centers[:, 1] <= maxy - 2.0)
    )
    g_core = gpkg_centers[in_box]
    if len(g_core) >= 5:
        kt_p = cKDTree(proj_centers)
        dd_r, _ = kt_p.query(g_core, k=1)
        rev_rate = float(np.mean(dd_r < match_tol_m * 1.15))
    else:
        rev_rate = fwd_rate

    # 3. Boundary landmark matching score
    n_lm_matched = 0
    lm_rate = 0.0
    if len(landmark_pts) > 0 and len(boundary_det_indices) > 0:
        in_lm = (
            (landmark_pts[:, 0] >= minx + 0.5)
            & (landmark_pts[:, 0] <= maxx - 0.5)
            & (landmark_pts[:, 1] >= miny + 0.5)
            & (landmark_pts[:, 1] <= maxy - 0.5)
        )
        lm_core = landmark_pts[in_lm]
        if len(lm_core) > 0:
            kt_b = cKDTree(proj_centers[boundary_det_indices])
            dd_lm, _ = kt_b.query(lm_core, k=1)
            n_lm_matched = int(np.sum(dd_lm < match_tol_m * 1.35))
            lm_rate = n_lm_matched / float(len(lm_core))

    # Điểm tổng hợp ưu tiên độ phủ 2 chiều (symmetric) + khóa mốc biên + sai số nhỏ
    score = 0.42 * fwd_rate + 0.38 * rev_rate + 0.20 * lm_rate - 0.15 * (mean_err_f / match_tol_m)
    return float(score), n_lm_matched, mean_err_f


def _align_prior_yaw_to_gpkg(
    h_scaled: np.ndarray,
    centers_px: np.ndarray,
    gpkg_centers: np.ndarray,
    rgb_size: Tuple[int, int],
    min_sp: float,
) -> np.ndarray:
    proj_tmp = project_points_homography(centers_px, h_scaled)
    ang_det = _estimate_lattice_axis_angle(proj_tmp, min_sp)
    ang_gpkg = _estimate_lattice_axis_angle(gpkg_centers, min_sp)
    if ang_det is None or ang_gpkg is None:
        return h_scaled
    dtheta = (ang_gpkg - ang_det + math.pi / 2.0) % math.pi - math.pi / 2.0
    if abs(dtheta) > math.radians(15.0):
        return h_scaled
    w, h = float(rgb_size[0]), float(rgb_size[1])
    img_ctr_utm = project_points_homography(np.array([[w / 2.0, h / 2.0]]), h_scaled)[0]
    return _apply_rotation_around_utm_point(h_scaled, img_ctr_utm, dtheta)


def _generate_quantized_shift_hypotheses(
    lm_pts: np.ndarray,
    b_proj: np.ndarray,
    max_shift: float,
) -> List[Tuple[float, float]]:
    dedup: Dict[Tuple[int, int], Tuple[float, float]] = {(0, 0): (0.0, 0.0)}
    for lp in lm_pts:
        diffs = lp[None, :] - b_proj
        near = np.nonzero(np.linalg.norm(diffs, axis=1) <= max_shift)[0]
        for idx_n in near:
            dx, dy = float(diffs[idx_n, 0]), float(diffs[idx_n, 1])
            key = (int(round(dx / 0.30)), int(round(dy / 0.30)))
            if key not in dedup:
                dedup[key] = (dx, dy)
    return list(dedup.values())


def _rank_coarse_shifts_for_scale(
    h_try: np.ndarray,
    centers_px: np.ndarray,
    img_corners: np.ndarray,
    boundary_det_idx: np.ndarray,
    gpkg_centers: np.ndarray,
    gpkg_kdtree: cKDTree,
    lm_pts: np.ndarray,
    plant_bounds: Tuple[float, float, float, float],
    max_shift: float,
) -> Tuple[float, np.ndarray, int]:
    proj_base = project_points_homography(centers_px, h_try)
    fov_base = project_points_homography(img_corners, h_try)
    hyps = _generate_quantized_shift_hypotheses(lm_pts, proj_base[boundary_det_idx], max_shift)

    pb_minx, pb_miny, pb_maxx, pb_maxy = plant_bounds
    proj_sub = proj_base[:: max(1, len(proj_base) // 120)]
    quick_scored: List[Tuple[float, float, float]] = []
    for dx, dy in hyps:
        sp = proj_sub + np.array([dx, dy], dtype=np.float64)
        in_p = (
            (sp[:, 0] >= pb_minx - 1.8)
            & (sp[:, 0] <= pb_maxx + 1.8)
            & (sp[:, 1] >= pb_miny - 1.8)
            & (sp[:, 1] <= pb_maxy + 1.8)
        )
        ev = sp[in_p] if int(np.sum(in_p)) >= 8 else sp
        dd_q, _ = gpkg_kdtree.query(ev, k=1)
        quick_scored.append((float(np.mean(dd_q < 0.55)), dx, dy))

    quick_scored.sort(key=lambda x: x[0], reverse=True)
    best_score = -1e9
    best_h = h_try.copy()
    best_lm = 0
    for _, dx, dy in quick_scored[:15]:
        shift_vec = np.array([dx, dy], dtype=np.float64)
        score, n_lm, _ = _evaluate_alignment_hypothesis(
            proj_centers=proj_base + shift_vec,
            boundary_det_indices=boundary_det_idx,
            gpkg_centers=gpkg_centers,
            gpkg_kdtree=gpkg_kdtree,
            landmark_pts=lm_pts,
            fov_poly_utm=Polygon(fov_base + shift_vec),
            plant_bounds=plant_bounds,
            match_tol_m=0.50,
        )
        score -= 0.03 * (math.hypot(dx, dy) / max(max_shift, 1.0))
        if score > best_score:
            best_score = score
            best_h = _apply_utm_translation(h_try, dx, dy)
            best_lm = n_lm
    return best_score, best_h, best_lm


def _refine_anchor_homography_iterative(
    h_init: np.ndarray,
    centers_px: np.ndarray,
    gpkg_centers: np.ndarray,
    gpkg_cands: Sequence[ModuleCandidate],
    strict_r: float,
) -> Optional[np.ndarray]:
    h_curr = h_init
    r_gates = (0.65, 0.524, strict_r)
    for it, r_gate in enumerate(r_gates):
        proj_c = project_points_homography(centers_px, h_curr)
        matches = _match_panels_mutual_radius(proj_c, gpkg_centers, gpkg_cands, radius_m=r_gate)
        if len(matches) < 8:
            return None
        src_m = np.array([centers_px[det_i] for det_i, _, _ in matches], dtype=np.float64)
        dst_m = np.array([cand.centroid_utm for _, cand, _ in matches], dtype=np.float64)
        if it < 2:
            m_aff, _ = cv2.estimateAffine2D(
                src_m, dst_m, method=cv2.RANSAC, ransacReprojThreshold=0.35 if it == 0 else 0.25, maxIters=2000
            )
            if m_aff is None:
                return None
            h_curr = np.vstack([m_aff.astype(np.float64), np.array([[0.0, 0.0, 1.0]])])
        else:
            diag = estimate_homography_hartley_ransac(
                src_m, dst_m, reproj_threshold_m=0.22, max_iters=800, refine_nonlinear=True
            )
            h_curr = diag.H
    return h_curr


def _prepare_anchor_context(
    frame: StripFrameInput,
    grid_index: SpatialGridIndex,
    plant_code: str,
    strip_median_lrf_m: Optional[float],
    min_landmarks_required: int,
    lever_arm_prior_utm: Optional[np.ndarray],
    max_shift_override_m: Optional[float],
) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, Sequence[ModuleCandidate], np.ndarray, np.ndarray, np.ndarray, Tuple[float, float, float, float], float]]:
    obbs = np.asarray(frame.panel_obbs_px, dtype=np.float64)
    if len(obbs) < 12 or frame.gimbal_pitch > -75.0:
        return None

    obbs = undistort_rgb_panel_boxes_px(
        obbs,
        rgb_w=frame.rgb_size[0],
        rgb_h=frame.rgb_size[1],
        dewarp_applied_in_camera=frame.dewarp_applied_in_camera,
        dewarp_params=frame.dewarp_params,
    )
    vmask = valid_panel_area_mask(obbs)
    if int(np.sum(vmask)) >= 12:
        obbs = obbs[vmask]
    centers_px = obbs.mean(axis=1)

    h_eff = get_effective_altitude_m(
        frame.recorded_agl_m, frame.lrf_target_distance_m, strip_median_lrf_m
    )
    dx_la = float(lever_arm_prior_utm[0]) if lever_arm_prior_utm is not None else 0.0
    dy_la = float(lever_arm_prior_utm[1]) if lever_arm_prior_utm is not None else 0.0
    h_prior = build_pinhole_prior_px_to_utm(
        rgb_size=frame.rgb_size,
        gps_x_utm=frame.gps_x_utm + dx_la,
        gps_y_utm=frame.gps_y_utm + dy_la,
        altitude_m=h_eff,
        gimbal_yaw_deg=frame.gimbal_yaw,
        camera_model=frame.camera_model,
        dewarp_params=frame.dewarp_params,
    )
    s_corr = _estimate_local_scale_correction(centers_px, h_prior, plant_code)
    h_scaled = _apply_scale_around_image_center(h_prior, frame.rgb_size, s_corr)

    w, h = float(frame.rgb_size[0]), float(frame.rgb_size[1])
    img_corners = np.array([[0.0, 0.0], [w, 0.0], [w, h], [0.0, h]], dtype=np.float64)
    fov_corners = project_points_homography(img_corners, h_scaled)
    default_pad = 9.0 if frame.rtk_fix_flag == 50 else 14.0
    search_pad = float(max_shift_override_m) + 3.0 if max_shift_override_m is not None else default_pad
    bbox_utm = (
        float(fov_corners[:, 0].min() - search_pad),
        float(fov_corners[:, 1].min() - search_pad),
        float(fov_corners[:, 0].max() + search_pad),
        float(fov_corners[:, 1].max() + search_pad),
    )

    landmarks = grid_index.get_block_string_boundary_landmarks(plant_code, bbox_utm)
    if len(landmarks) < min_landmarks_required:
        return None

    cx_utm = 0.5 * (bbox_utm[0] + bbox_utm[2])
    cy_utm = 0.5 * (bbox_utm[1] + bbox_utm[3])
    half_diag = 0.5 * math.hypot(bbox_utm[2] - bbox_utm[0], bbox_utm[3] - bbox_utm[1]) + 2.0
    gpkg_cands = grid_index.get_candidates_in_radius(plant_code, cx_utm, cy_utm, radius_m=half_diag)
    if len(gpkg_cands) < 12:
        return None

    gpkg_centers = np.array([c.centroid_utm for c in gpkg_cands], dtype=np.float64)
    lm_pts = np.array([lm.point_utm for lm in landmarks], dtype=np.float64)
    plant_bounds = (
        float(gpkg_centers[:, 0].min()),
        float(gpkg_centers[:, 1].min()),
        float(gpkg_centers[:, 0].max()),
        float(gpkg_centers[:, 1].max()),
    )
    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    min_sp = min(du, dv)
    h_scaled = _align_prior_yaw_to_gpkg(h_scaled, centers_px, gpkg_centers, frame.rgb_size, min_sp)
    boundary_det_idx = detect_image_boundary_panels(centers_px, h_scaled, frame.rgb_size, plant_code)
    if len(boundary_det_idx) < 2:
        return None
    return centers_px, h_scaled, img_corners, gpkg_cands, gpkg_centers, lm_pts, boundary_det_idx, plant_bounds, min_sp


def anchor_frame_to_boundary_landmarks(
    frame: StripFrameInput,
    grid_index: SpatialGridIndex,
    plant_code: str,
    strip_median_lrf_m: Optional[float] = None,
    min_landmarks_required: int = 2,
    lever_arm_prior_utm: Optional[np.ndarray] = None,
    max_shift_override_m: Optional[float] = None,
) -> Tuple[bool, Optional[np.ndarray], int, float]:
    """
    Bước 1: Kiểm tra xem khung ảnh `frame` có nhìn thấy điểm neo biên giàn pin / lối đi nội bộ
    (`get_block_string_boundary_landmarks`) hay không; nếu có, giải khóa cứng chỉ số cột tuyệt đối
    chống trượt cột tuần hoàn và trả về ma trận neo `H_anchor` (3x3).

    Returns:
        (is_locked_anchor, H_anchor_3x3, n_matched_landmarks, inlier_rmse_m)
    """
    ctx = _prepare_anchor_context(
        frame, grid_index, plant_code, strip_median_lrf_m, min_landmarks_required, lever_arm_prior_utm, max_shift_override_m
    )
    if ctx is None:
        return False, None, 0, float("inf")
    centers_px, h_scaled, img_corners, gpkg_cands, gpkg_centers, lm_pts, boundary_det_idx, plant_bounds, min_sp = ctx
    gpkg_kdtree = cKDTree(gpkg_centers)

    default_shift = 7.5 if frame.rtk_fix_flag == 50 else 12.0
    max_shift = float(max_shift_override_m) if max_shift_override_m is not None else default_shift
    best_score = -1e9
    best_h_coarse = h_scaled.copy()
    best_lm_matched = 0
    for s_mult in (0.95, 1.00, 1.05):
        h_try = (
            _apply_scale_around_image_center(h_scaled, frame.rgb_size, s_mult)
            if not math.isclose(s_mult, 1.0, abs_tol=1e-9)
            else h_scaled
        )
        sc, h_cand, n_lm = _rank_coarse_shifts_for_scale(
            h_try, centers_px, img_corners, boundary_det_idx, gpkg_centers, gpkg_kdtree, lm_pts, plant_bounds, max_shift
        )
        if sc > best_score:
            best_score, best_h_coarse, best_lm_matched = sc, h_cand, n_lm

    if best_lm_matched < min_landmarks_required or best_score < 0.42:
        return False, None, best_lm_matched, float("inf")

    strict_r = min(0.524, 0.49 * min_sp)
    h_curr = _refine_anchor_homography_iterative(best_h_coarse, centers_px, gpkg_centers, gpkg_cands, strict_r)
    if h_curr is None:
        return False, None, best_lm_matched, float("inf")

    proj_final = project_points_homography(centers_px, h_curr)
    final_score, final_lm, _ = _evaluate_alignment_hypothesis(
        proj_centers=proj_final,
        boundary_det_indices=boundary_det_idx,
        gpkg_centers=gpkg_centers,
        gpkg_kdtree=gpkg_kdtree,
        landmark_pts=lm_pts,
        fov_poly_utm=Polygon(project_points_homography(img_corners, h_curr)),
        plant_bounds=plant_bounds,
        match_tol_m=0.38,
    )
    matches_final = _match_panels_mutual_radius(proj_final, gpkg_centers, gpkg_cands, radius_m=strict_r)
    if len(matches_final) < 8 or final_lm < min_landmarks_required or final_score < 0.44:
        return False, None, final_lm, float("inf")

    rmse_m = float(np.sqrt(np.mean(np.array([d for _, _, d in matches_final], dtype=np.float64) ** 2)))
    if rmse_m > 0.30:
        return False, None, final_lm, rmse_m

    return True, h_curr, final_lm, rmse_m


# =============================================================================
# 4. BƯỚC 2: BIẾN ĐỔI 4-DoF/6-DoF LIÊN KHUNG & NỘI SUY SONG PHƯƠNG HAI ĐẦU DẢI BAY
# =============================================================================


def _homography_to_local_affine(h_mat: np.ndarray, rgb_size: Tuple[int, int]) -> np.ndarray:
    """
    Xấp xỉ tuyến tính hóa ma trận 8-DoF H tại tâm ảnh thành ma trận 6-DoF Affine (3x3, hàng cuối [0,0,1])
    phục vụ lan truyền 4-DoF/6-DoF liên khung không bao giờ sinh Perspective Scale Drift.
    """
    w, h = float(rgb_size[0]), float(rgb_size[1])
    pts_px = np.array(
        [
            [0.25 * w, 0.25 * h],
            [0.75 * w, 0.25 * h],
            [0.75 * w, 0.75 * h],
            [0.25 * w, 0.75 * h],
            [0.50 * w, 0.50 * h],
        ],
        dtype=np.float64,
    )
    pts_utm = project_points_homography(pts_px, h_mat)
    a_ls = np.hstack([pts_px, np.ones((len(pts_px), 1), dtype=np.float64)])
    cx, _, _, _ = np.linalg.lstsq(a_ls, pts_utm[:, 0], rcond=None)
    cy, _, _, _ = np.linalg.lstsq(a_ls, pts_utm[:, 1], rcond=None)
    return np.array(
        [[cx[0], cx[1], cx[2]], [cy[0], cy[1], cy[2]], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )


def _compute_interframe_prior_t0(
    frame_prev: StripFrameInput,
    frame_curr: StripFrameInput,
    strip_median_lrf_m: Optional[float],
    calibrated_linear_jacobian: Optional[np.ndarray],
) -> np.ndarray:
    if calibrated_linear_jacobian is not None and abs(float(np.linalg.det(calibrated_linear_jacobian))) > 1e-12:
        d_utm = np.array(
            [frame_curr.gps_x_utm - frame_prev.gps_x_utm, frame_curr.gps_y_utm - frame_prev.gps_y_utm],
            dtype=np.float64,
        )
        d_px = np.linalg.solve(calibrated_linear_jacobian, d_utm)
        dyaw_rad = math.radians(float(frame_curr.gimbal_yaw - frame_prev.gimbal_yaw))
        c_y, s_y = math.cos(dyaw_rad), math.sin(dyaw_rad)
        cx_i, cy_i = frame_curr.rgb_size[0] / 2.0, frame_curr.rgb_size[1] / 2.0
        t_c1 = np.array([[1.0, 0.0, -cx_i], [0.0, 1.0, -cy_i], [0.0, 0.0, 1.0]], dtype=np.float64)
        r_y = np.array([[c_y, -s_y, 0.0], [s_y, c_y, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        t_c2 = np.array([[1.0, 0.0, cx_i + d_px[0]], [0.0, 1.0, cy_i + d_px[1]], [0.0, 0.0, 1.0]], dtype=np.float64)
        return t_c2 @ r_y @ t_c1

    h_prev = get_effective_altitude_m(
        frame_prev.recorded_agl_m, frame_prev.lrf_target_distance_m, strip_median_lrf_m
    )
    h_curr = get_effective_altitude_m(
        frame_curr.recorded_agl_m, frame_curr.lrf_target_distance_m, strip_median_lrf_m
    )
    h_p_prev = build_pinhole_prior_px_to_utm(
        frame_prev.rgb_size,
        frame_prev.gps_x_utm,
        frame_prev.gps_y_utm,
        h_prev,
        frame_prev.gimbal_yaw,
        frame_prev.camera_model,
        frame_prev.dewarp_params,
    )
    h_p_curr = build_pinhole_prior_px_to_utm(
        frame_curr.rgb_size,
        frame_curr.gps_x_utm,
        frame_curr.gps_y_utm,
        h_curr,
        frame_curr.gimbal_yaw,
        frame_curr.camera_model,
        frame_curr.dewarp_params,
    )
    t0 = np.linalg.inv(h_p_prev) @ h_p_curr
    return t0 / t0[2, 2]


def _refine_t0_by_shift_voting(
    t0: np.ndarray,
    c_prev: np.ndarray,
    ov_pts: np.ndarray,
    kt_prev: cKDTree,
    px_step: float,
    search_r: float,
) -> np.ndarray:
    votes: List[np.ndarray] = []
    for j, nbrs in enumerate(kt_prev.query_ball_point(ov_pts, r=search_r)):
        for idx_p in nbrs:
            votes.append(c_prev[idx_p] - ov_pts[j])
    if not votes:
        return t0
    v_arr = np.asarray(votes, dtype=np.float64)
    bin_sz = max(6.0, 0.10 * px_step)
    keys = np.round(v_arr / bin_sz).astype(int)
    uniq, counts = np.unique(keys, axis=0, return_counts=True)
    best_bin = uniq[int(np.argmax(counts))]
    shift_px = np.median(v_arr[np.all(keys == best_bin, axis=1)], axis=0)
    s_shift = np.array([[1.0, 0.0, shift_px[0]], [0.0, 1.0, shift_px[1]], [0.0, 0.0, 1.0]])
    return s_shift @ t0


def _fit_interframe_ransac(
    src_m: np.ndarray,
    dst_m: np.ndarray,
    t0: np.ndarray,
    model: Literal["4dof_similarity", "6dof_affine", "8dof_homography"],
    ransac_thr: float,
) -> Tuple[np.ndarray, int, float]:
    if model in ("4dof_similarity", "6dof_affine"):
        estimator = cv2.estimateAffinePartial2D if model == "4dof_similarity" else cv2.estimateAffine2D
        m_mat, mask = estimator(
            src_m, dst_m, method=cv2.RANSAC, ransacReprojThreshold=ransac_thr, maxIters=3000, confidence=0.995
        )
        if m_mat is None or mask is None:
            return t0, 0, float("inf")
        t_est = np.vstack([m_mat.astype(np.float64), np.array([[0.0, 0.0, 1.0]])])
    elif model == "8dof_homography":
        h_est, mask = cv2.findHomography(
            src_m, dst_m, method=cv2.RANSAC, ransacReprojThreshold=ransac_thr, maxIters=3000, confidence=0.995
        )
        if h_est is None or mask is None:
            return t0, 0, float("inf")
        t_est = h_est.astype(np.float64)
        if abs(t_est[2, 2]) > 1e-12:
            t_est = t_est / t_est[2, 2]
    else:
        raise ValueError(f"Inter-frame model không hợp lệ: {model}")

    inl = mask.ravel() == 1
    n_inl = int(inl.sum())
    if n_inl < 4:
        return t0, n_inl, float("inf")
    proj_in = project_points_homography(src_m[inl], t_est)
    rmse_px = float(np.sqrt(np.mean(np.sum((proj_in - dst_m[inl]) ** 2, axis=1))))
    return t_est, n_inl, rmse_px


def _match_interframe_centers_mutual(
    c_curr_in_prev: np.ndarray,
    c_prev: np.ndarray,
    kt_prev: cKDTree,
    gate_px: float,
) -> Dict[int, Tuple[int, float]]:
    dd_m, ii_m = kt_prev.query(c_curr_in_prev, k=1, distance_upper_bound=gate_px)
    best_prev_map: Dict[int, Tuple[int, float]] = {}
    for curr_i, (dist, prev_i) in enumerate(zip(dd_m, ii_m)):
        if not np.isfinite(dist) or prev_i >= len(c_prev):
            continue
        if prev_i not in best_prev_map or dist < best_prev_map[prev_i][1]:
            best_prev_map[int(prev_i)] = (int(curr_i), float(dist))
    return best_prev_map


def _compute_overlap_points_and_rate(
    c_curr_in_prev: np.ndarray,
    rgb_size: Tuple[int, int],
    kt_prev: cKDTree,
    gate_px: float,
) -> Tuple[np.ndarray, float]:
    w_p, h_p = float(rgb_size[0]), float(rgb_size[1])
    in_ov = (
        (c_curr_in_prev[:, 0] >= 0.0)
        & (c_curr_in_prev[:, 0] <= w_p)
        & (c_curr_in_prev[:, 1] >= 0.0)
        & (c_curr_in_prev[:, 1] <= h_p)
    )
    ov_pts = c_curr_in_prev[in_ov]
    ov_rate = float(np.mean(kt_prev.query(ov_pts, k=1)[0] < gate_px)) if len(ov_pts) > 0 else 0.0
    return ov_pts, ov_rate


def estimate_interframe_transform(
    frame_prev: StripFrameInput,
    frame_curr: StripFrameInput,
    model: Literal["4dof_similarity", "6dof_affine", "8dof_homography"] = "4dof_similarity",
    strip_median_lrf_m: Optional[float] = None,
    calibrated_linear_jacobian: Optional[np.ndarray] = None,
    sift_session: Optional[StripSiftSession] = None,
) -> Tuple[np.ndarray, int, float]:
    """
    Ước lượng phép biến đổi liên khung T_{curr -> prev} (3x3) từ tọa độ pixel khung `curr`
    sang tọa độ pixel khung `prev` (2 ảnh liên tiếp chồng lấn 70–80% trong cùng dải bay).

    Sử dụng đối sánh hình học đám mây tâm tấm pin AI 2A khởi tạo từ ma trận Jacobian hiệu chuẩn
    tại điểm neo biên (`calibrated_linear_jacobian`, chính xác tới ±3 cm) hoặc dịch chuyển GPS/Yaw
    tương đối, sau đó giải RANSAC:
      - `4dof_similarity` (Mặc định Đề xuất): `cv2.estimateAffinePartial2D` — khóa cứng tỷ lệ đồng nhất!
      - `6dof_affine`: `cv2.estimateAffine2D` — khóa cứng hàng phối cảnh `[0, 0, 1]`.
      - `8dof_homography` (Chỉ dùng cho baseline M3): `cv2.findHomography` — minh họa Perspective Scale Drift!
    """
    pts_prev = np.asarray(frame_prev.panel_obbs_px, dtype=np.float64)
    pts_curr = np.asarray(frame_curr.panel_obbs_px, dtype=np.float64)
    if len(pts_prev) < 6 or len(pts_curr) < 6:
        return np.eye(3, dtype=np.float64), 0, float("inf")

    c_prev = pts_prev.mean(axis=1)
    c_curr = pts_curr.mean(axis=1)
    t0 = _compute_interframe_prior_t0(frame_prev, frame_curr, strip_median_lrf_m, calibrated_linear_jacobian)

    kt_prev = cKDTree(c_prev)
    dd_p, _ = kt_prev.query(c_prev, k=2)
    px_step = float(np.median(dd_p[:, 1]))
    gate_px = max(18.0, 0.46 * px_step)

    both_rtk_cal = (
        frame_prev.rtk_fix_flag == 50
        and frame_curr.rtk_fix_flag == 50
        and calibrated_linear_jacobian is not None
    )
    if model in ("4dof_similarity", "6dof_affine"):
        vis_res = _estimate_visual_interframe_sift(
            frame_prev,
            frame_curr,
            t0=t0,
            model=model,
            min_inliers=8 if both_rtk_cal else 20,
            max_gate_px=(0.48 * px_step) if both_rtk_cal else None,
            sift_session=sift_session,
        )
        if vis_res is not None:
            return vis_res

    c_curr_in_prev = project_points_homography(c_curr, t0)
    ov_pts, ov_rate = _compute_overlap_points_and_rate(c_curr_in_prev, frame_prev.rgb_size, kt_prev, gate_px)

    if ov_rate < 0.50 and len(ov_pts) >= 6:
        search_r = (0.65 * px_step) if both_rtk_cal else max(2.2 * px_step, 180.0)
        t0 = _refine_t0_by_shift_voting(t0, c_prev, ov_pts, kt_prev, px_step, search_r)
        c_curr_in_prev = project_points_homography(c_curr, t0)

    best_prev_map = _match_interframe_centers_mutual(c_curr_in_prev, c_prev, kt_prev, gate_px)
    if len(best_prev_map) < 6:
        return t0, len(best_prev_map), float("inf")

    src_m = np.array([c_curr[ci] for ci, _ in best_prev_map.values()], dtype=np.float64)
    dst_m = np.array([c_prev[pi] for pi in best_prev_map.keys()], dtype=np.float64)
    return _fit_interframe_ransac(src_m, dst_m, t0, model, max(6.0, 0.12 * px_step))


def _clamp_affine_to_rtk_radius(
    a_px_to_utm: np.ndarray,
    rgb_size: Tuple[int, int],
    rtk_predicted_center_utm: np.ndarray,
    rtk_fix_flag: int,
    rtk_clamp_radius_m: float = 0.10,
) -> Tuple[np.ndarray, bool, float]:
    """
    Kẹp cứng tâm bức ảnh sau nội suy vào bán kính sai số RTK (±10 cm khi `rtk_fix_flag == 50`).
    """
    img_center = np.array([[rgb_size[0] / 2.0, rgb_size[1] / 2.0]], dtype=np.float64)
    proj_center = project_points_homography(img_center, a_px_to_utm)[0]
    diff = proj_center - rtk_predicted_center_utm
    drift_m = float(np.linalg.norm(diff))

    if rtk_fix_flag == 50 and drift_m > rtk_clamp_radius_m and drift_m > 1e-9:
        clamped_center = rtk_predicted_center_utm + (diff / drift_m) * rtk_clamp_radius_m
        shift = clamped_center - proj_center
        return _apply_utm_translation(a_px_to_utm, float(shift[0]), float(shift[1])), True, drift_m

    return a_px_to_utm.copy(), False, drift_m


# =============================================================================
# 5. BƯỚC 3: ĐỒ THỊ LÂN CẬN MASS-SPRING & CHIẾU CỤC BỘ HARTLEY 8-DoF DLT
# =============================================================================


def build_panel_neighbor_graph(
    centers_utm: np.ndarray,
    plant_code: str,
    spacing_tol_ratio: float = 0.22,
    axis_cos_threshold: float = 0.94,
) -> List[Tuple[int, int, Literal["ALONG_U", "ALONG_V"]]]:
    """
    Xây dựng danh sách cạnh lò xo lân cận `(i, j, "ALONG_U" | "ALONG_V")`
    cho `spatial_grid_index.mass_spring_refine()` tương thích cả giàn đặt ngang (`TN19`: 1.904 x 0.960m)
    và giàn đặt dọc (`TNDL`, `TT12`, `BIM2`: ~1.04 x 2.05m).

    Do tỷ lệ dài/rộng của tấm pin xấp xỉ 2:1 (ví dụ 2 * 0.96m ≈ 1.904m), thuật toán bắt buộc
    ước lượng cặp trực giao `(axis_u, axis_v)` từ các láng giềng ngắn nhất `min(du, dv)` và
    ràng buộc hướng góc `|cos(theta)| >= 0.94` (±20°) để loại bỏ hoàn toàn cạnh chéo và cạnh nhảy 2 hàng.
    """
    pts = np.asarray(centers_utm, dtype=np.float64)
    m = len(pts)
    if m < 2:
        return []

    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    min_sp = min(du, dv)
    max_sp = max(du, dv)

    kt = cKDTree(pts)
    # Ước lượng hướng trục ngắn từ các cặp gần nhất có khoảng cách ~ min_sp
    dd1, ii1 = kt.query(pts, k=2)
    vecs1 = pts[ii1[:, 1]] - pts
    lens1 = dd1[:, 1]
    good1 = (lens1 >= min_sp * (1.0 - spacing_tol_ratio)) & (lens1 <= min_sp * (1.0 + spacing_tol_ratio))
    if np.sum(good1) >= 2:
        ang = np.arctan2(vecs1[good1, 1], vecs1[good1, 0]) % math.pi
        short_ang = 0.5 * math.atan2(float(np.mean(np.sin(2.0 * ang))), float(np.mean(np.cos(2.0 * ang))))
    else:
        short_ang = 0.0

    short_axis = np.array([math.cos(short_ang), math.sin(short_ang)], dtype=np.float64)
    long_axis = np.array([-short_axis[1], short_axis[0]], dtype=np.float64)

    # Gán đúng trục u (du) và trục v (dv) theo cấu hình ngang/dọc của nhà máy
    if du <= dv:
        axis_u, axis_v = short_axis, long_axis
    else:
        axis_u, axis_v = long_axis, short_axis

    max_r = max_sp * (1.0 + spacing_tol_ratio)
    pairs = kt.query_pairs(r=max_r)

    edges: List[Tuple[int, int, Literal["ALONG_U", "ALONG_V"]]] = []
    for i, j in pairs:
        diff = pts[j] - pts[i]
        dist = float(np.linalg.norm(diff))
        if dist < 1e-6:
            continue
        unit = diff / dist
        cos_u = abs(float(np.dot(unit, axis_u)))
        cos_v = abs(float(np.dot(unit, axis_v)))

        err_u = abs(dist - du) / max(du, 1e-6)
        err_v = abs(dist - dv) / max(dv, 1e-6)

        if cos_u >= axis_cos_threshold and err_u <= spacing_tol_ratio:
            edges.append((int(i), int(j), "ALONG_U"))
        elif cos_v >= axis_cos_threshold and err_v <= spacing_tol_ratio:
            edges.append((int(i), int(j), "ALONG_V"))
    return edges


def _points_in_convex_quad(pts: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """Kiểm tra vector hóa siêu nhanh xem tập điểm `pts (M, 2)` có nằm trong tứ giác lồi `quad (4, 2)` không."""
    if len(pts) == 0:
        return np.zeros(0, dtype=bool)
    e = np.roll(quad, -1, axis=0) - quad  # (4, 2)
    # Cross product: e_x * (p_y - q_y) - e_y * (p_x - q_x) cho cả 4 cạnh
    dx = pts[:, None, 0] - quad[None, :, 0]
    dy = pts[:, None, 1] - quad[None, :, 1]
    cross = e[None, :, 0] * dy - e[None, :, 1] * dx  # (M, 4)
    return np.all(cross >= 0.0, axis=1) | np.all(cross <= 0.0, axis=1)


def compute_negative_space_qc(
    proj_centers_utm: np.ndarray,
    centers_px: np.ndarray,
    clean_mask: np.ndarray,
    h_px_to_utm: np.ndarray,
    rgb_size: Tuple[int, int],
    grid_index: SpatialGridIndex,
    plant_code: str,
    margin_ratio: float = 0.08,
) -> Tuple[float, float]:
    """
    Tính 02 chỉ số Kiểm định Không gian Âm (Negative-Space / Label-Free QC) trên từng khung ảnh:
      1. `aisle_intrusion_rate`: Tỷ lệ tấm pin sạch nằm trong vùng nội khung bị chiếu rơi vào
         lối đi trống / khoảng không ngoài lưới `.gpkg` (vượt ra ngoài ô chữ nhật 0.48×du, 0.48×dv).
      2. `gpkg_hole_rate`: Tỷ lệ tấm pin `.gpkg` nằm trọn trong vùng lõi FOV (thu vào 12%)
         nhưng không có tấm chiếu nào phủ khớp (phát hiện hàng `.gpkg` bị bỏ trống do trượt hàng).
    """
    n = len(proj_centers_utm)
    if n < 6:
        return 0.0, 0.0

    w_im, h_im = float(rgb_size[0]), float(rgb_size[1])
    mx, my = margin_ratio * w_im, margin_ratio * h_im
    inside_det = (
        np.asarray(clean_mask, dtype=bool)
        & (centers_px[:, 0] >= mx)
        & (centers_px[:, 0] <= w_im - mx)
        & (centers_px[:, 1] >= my)
        & (centers_px[:, 1] <= h_im - my)
    )
    if int(np.sum(inside_det)) < 6:
        return 0.0, 0.0

    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    sp_short, _ = min(du, dv), max(du, dv)
    tol_m = 0.48 * sp_short

    img_ctr_utm = project_points_homography(np.array([[w_im / 2.0, h_im / 2.0]]), h_px_to_utm)[0]
    local_gpkg = grid_index.get_candidates_in_radius(
        plant_code, float(img_ctr_utm[0]), float(img_ctr_utm[1]), radius_m=32.0
    )
    if len(local_gpkg) < 8:
        return 0.0, 0.0

    g_pts = np.array([c.centroid_utm for c in local_gpkg], dtype=np.float64)
    kt_g = cKDTree(g_pts)

    pdata = grid_index._get_plant(plant_code)
    p_all = np.array([c.centroid_utm for c in pdata.candidates], dtype=np.float64)
    pb_minx, pb_miny = float(p_all[:, 0].min()), float(p_all[:, 1].min())
    pb_maxx, pb_maxy = float(p_all[:, 0].max()), float(p_all[:, 1].max())

    det_pts = proj_centers_utm[inside_det]
    in_farm = (
        (det_pts[:, 0] >= pb_minx - 1.5)
        & (det_pts[:, 0] <= pb_maxx + 1.5)
        & (det_pts[:, 1] >= pb_miny - 1.5)
        & (det_pts[:, 1] <= pb_maxy + 1.5)
    )
    det_eval = det_pts[in_farm]
    if len(det_eval) < 6:
        return 0.0, 0.0

    dd_f, _ = kt_g.query(det_eval, k=1)
    aisle_intrusion_rate = float(np.mean(dd_f > tol_m))

    mx2, my2 = 0.12 * w_im, 0.12 * h_im
    fov_core_px = np.array(
        [[mx2, my2], [w_im - mx2, my2], [w_im - mx2, h_im - my2], [mx2, h_im - my2]],
        dtype=np.float64,
    )
    fov_quad = project_points_homography(fov_core_px, h_px_to_utm)
    in_core = _points_in_convex_quad(g_pts, fov_quad)
    g_in_core = g_pts[in_core]
    if len(g_in_core) < 6:
        return aisle_intrusion_rate, 0.0

    kt_d = cKDTree(proj_centers_utm[np.asarray(clean_mask, dtype=bool)])
    dd_r, _ = kt_d.query(g_in_core, k=1)
    gpkg_hole_rate = float(np.mean(dd_r > tol_m))
    return aisle_intrusion_rate, gpkg_hole_rate


def _eval_negative_space_shift(
    shift_vec: np.ndarray,
    p_in: np.ndarray,
    p_all_clean: np.ndarray,
    g_pts: np.ndarray,
    kt_g: cKDTree,
    base_fov_corners: np.ndarray,
    axes_spacing: Tuple[np.ndarray, np.ndarray, float, float, float, float],
    farm_bounds: Tuple[float, float, float, float],
) -> Tuple[float, float, float, np.ndarray]:
    axis_short, axis_long, sp_short, sp_long, tol_m, r_cell = axes_spacing
    pb_minx, pb_miny, pb_maxx, pb_maxy = farm_bounds

    p_in_s = p_in + shift_vec[None, :]
    dd0, ii0 = kt_g.query(p_in_s, k=1)
    diffs0 = g_pts[ii0] - p_in_s
    ds = np.abs(diffs0 @ axis_short)
    dl = np.abs(diffs0 @ axis_long)
    in_cell = (ds <= 0.49 * sp_short) & (dl <= 0.49 * sp_long) & (dd0 <= r_cell)
    sub_delta = np.zeros(2, dtype=np.float64)
    if int(np.sum(in_cell)) >= 6:
        sub_delta = np.median(diffs0[in_cell], axis=0)
        s_comp = float(np.clip(sub_delta @ axis_short, -0.48 * sp_short, 0.48 * sp_short))
        l_comp = float(np.clip(sub_delta @ axis_long, -0.48 * sp_long, 0.48 * sp_long))
        sub_delta = s_comp * axis_short + l_comp * axis_long
    total_shift = shift_vec + sub_delta

    p_in_f = p_in + total_shift[None, :]
    in_farm = (
        (p_in_f[:, 0] >= pb_minx - 1.5)
        & (p_in_f[:, 0] <= pb_maxx + 1.5)
        & (p_in_f[:, 1] >= pb_miny - 1.5)
        & (p_in_f[:, 1] <= pb_maxy + 1.5)
    )
    p_eval = p_in_f[in_farm]
    if len(p_eval) < 6:
        return 1.0, 1.0, 1.0, total_shift

    dd_f, _ = kt_g.query(p_eval, k=1)
    intr = float(np.mean(dd_f > tol_m))
    med_d = float(np.median(dd_f[dd_f <= tol_m])) if np.any(dd_f <= tol_m) else tol_m

    fov_quad = base_fov_corners + total_shift[None, :]
    g_core = g_pts[_points_in_convex_quad(g_pts, fov_quad)]
    if len(g_core) >= 6:
        kt_d = cKDTree(p_all_clean + total_shift[None, :])
        dd_r, _ = kt_d.query(g_core, k=1)
        hole = float(np.mean(dd_r > tol_m))
    else:
        hole = 0.0
    return intr, hole, med_d, total_shift


def _search_best_lattice_shift(
    eval_fn: Any,
    base_bad: float,
    med0: float,
    shift0: np.ndarray,
    tol_m: float,
    axis_cross: np.ndarray,
    sp_cross: float,
    axis_along: np.ndarray,
    sp_along: float,
    min_gain_cross: float,
    min_gain_along: float,
) -> Tuple[Tuple[int, int], np.ndarray]:
    best_k = (0, 0)
    best_shift = shift0
    best_obj = base_bad + 0.06 * (med0 / max(tol_m, 1e-3))

    grid_offsets = [
        (kc, ka)
        for kc in (-2, -1, 0, 1, 2)
        for ka in (-1, 0, 1)
        if kc != 0 or ka != 0
    ]
    for k_cross, k_along in grid_offsets:
        cand_vec = k_cross * sp_cross * axis_cross + k_along * sp_along * axis_along
        intr_k, hole_k, med_k, tot_shift = eval_fn(cand_vec)
        bad_k = intr_k + hole_k
        req_gain = min_gain_along if k_along != 0 else min_gain_cross
        if (base_bad - bad_k) < req_gain:
            continue
        obj_k = (
            bad_k
            + 0.06 * (med_k / max(tol_m, 1e-3))
            + 0.015 * (k_cross * k_cross)
            + 0.06 * (k_along * k_along)
        )
        if obj_k < best_obj:
            best_obj = obj_k
            best_k = (int(k_cross), int(k_along))
            best_shift = tot_shift
    return best_k, best_shift


def _refine_lattice_negative_space_shift(
    h_init: np.ndarray,
    centers_px: np.ndarray,
    clean_mask: np.ndarray,
    rgb_size: Tuple[int, int],
    grid_index: SpatialGridIndex,
    plant_code: str,
    flight_dir_utm: Optional[np.ndarray] = None,
    min_gain_cross: float = 0.10,
    min_gain_along: float = 0.28,
) -> Tuple[np.ndarray, Tuple[int, int]]:
    """
    Tối ưu khóa lưới bằng Không gian Âm (Negative-Space / Aisle-Gap Occupancy Search) ngay đầu Bước 3:
      1. Tự động phân biệt **trục vuông góc hướng bay (Cross-Track — có lối đi hành lang phân tách)**
         và **trục dọc hướng bay (Along-Track — cột lặp tuần hoàn)** từ vector hành trình `flight_dir_utm`.
      2. Căn pha nội ô bất đẳng hướng theo đúng hình chữ nhật tấm pin `(du, dv)`.
      3. Duyệt bước dịch nguyên ưu tiên khóa hàng qua lối đi trên trục Cross-Track (`min_gain_cross = 0.10`),
         đồng thời bảo vệ tuyệt đối chỉ số cột của Bước 1–2 trên trục Along-Track (`min_gain_along = 0.28` —
         chỉ cho phép dịch khi gặp khe đường/ranh giới Block thực sự, triệt tiêu nhảy cột ngẫu nhiên!).
    """
    if int(np.sum(clean_mask)) < 10:
        return h_init, (0, 0)

    w_im, h_im = float(rgb_size[0]), float(rgb_size[1])
    img_ctr_utm = project_points_homography(np.array([[w_im / 2.0, h_im / 2.0]]), h_init)[0]
    local_gpkg = grid_index.get_candidates_in_radius(
        plant_code, float(img_ctr_utm[0]), float(img_ctr_utm[1]), radius_m=32.0
    )
    if len(local_gpkg) < 12:
        return h_init, (0, 0)

    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    sp_short, sp_long = min(du, dv), max(du, dv)
    tol_m = 0.46 * sp_short
    r_cell = 0.52 * math.hypot(sp_short, sp_long)

    g_pts = np.array([c.centroid_utm for c in local_gpkg], dtype=np.float64)
    ang_g = _estimate_lattice_axis_angle(g_pts, sp_short)
    if ang_g is None:
        return h_init, (0, 0)
    axis_short = np.array([math.cos(ang_g), math.sin(ang_g)], dtype=np.float64)
    axis_long = np.array([-axis_short[1], axis_short[0]], dtype=np.float64)

    if flight_dir_utm is not None and float(np.linalg.norm(flight_dir_utm)) > 1e-6:
        f_unit = flight_dir_utm / float(np.linalg.norm(flight_dir_utm))
        short_is_along = abs(float(np.dot(axis_short, f_unit))) >= abs(float(np.dot(axis_long, f_unit)))
    else:
        short_is_along = du < dv

    axis_along, sp_along = (axis_short, sp_short) if short_is_along else (axis_long, sp_long)
    axis_cross, sp_cross = (axis_long, sp_long) if short_is_along else (axis_short, sp_short)

    mx, my = 0.08 * w_im, 0.08 * h_im
    inside_det = (
        np.asarray(clean_mask, dtype=bool)
        & (centers_px[:, 0] >= mx)
        & (centers_px[:, 0] <= w_im - mx)
        & (centers_px[:, 1] >= my)
        & (centers_px[:, 1] <= h_im - my)
    )
    if int(np.sum(inside_det)) < 8:
        return h_init, (0, 0)

    p_all_clean = project_points_homography(centers_px[clean_mask], h_init)
    p_in = project_points_homography(centers_px[inside_det], h_init)

    pdata = grid_index._get_plant(plant_code)
    farm_pts = np.array([c.centroid_utm for c in pdata.candidates], dtype=np.float64)
    farm_bounds = (
        float(farm_pts[:, 0].min()),
        float(farm_pts[:, 1].min()),
        float(farm_pts[:, 0].max()),
        float(farm_pts[:, 1].max()),
    )

    kt_g = cKDTree(g_pts)
    mx2, my2 = 0.12 * w_im, 0.12 * h_im
    fov_core_px = np.array(
        [[mx2, my2], [w_im - mx2, my2], [w_im - mx2, h_im - my2], [mx2, h_im - my2]],
        dtype=np.float64,
    )
    base_fov_corners = project_points_homography(fov_core_px, h_init)
    axes_spacing = (axis_short, axis_long, sp_short, sp_long, tol_m, r_cell)

    def _eval_shift(sv: np.ndarray) -> Tuple[float, float, float, np.ndarray]:
        return _eval_negative_space_shift(
            sv, p_in, p_all_clean, g_pts, kt_g, base_fov_corners, axes_spacing, farm_bounds
        )

    dd_raw, _ = kt_g.query(p_in, k=1)
    raw_intr = float(np.mean(dd_raw > tol_m))
    intr0, hole0, med0, shift0 = _eval_shift(np.zeros(2, dtype=np.float64))
    base_bad = intr0 + hole0

    if base_bad < 0.14:
        if raw_intr - intr0 >= 0.18:
            return _apply_utm_translation(h_init, float(shift0[0]), float(shift0[1])), (0, 0)
        return h_init, (0, 0)

    best_k, best_shift = _search_best_lattice_shift(
        _eval_shift, base_bad, med0, shift0, tol_m, axis_cross, sp_cross, axis_along, sp_along, min_gain_cross, min_gain_along
    )
    if best_k != (0, 0):
        return _apply_utm_translation(h_init, float(best_shift[0]), float(best_shift[1])), best_k
    if raw_intr - intr0 >= 0.18:
        return _apply_utm_translation(h_init, float(shift0[0]), float(shift0[1])), (0, 0)
    return h_init, (0, 0)


def _count_pair_id_agreement(
    f_prev: StripFrameInput,
    f_curr: StripFrameInput,
    r_prev: FrameHomographyResult,
    r_curr: FrameHomographyResult,
    t_mat: np.ndarray,
    grid_index: SpatialGridIndex,
    plant_code: str,
    snap_r: float,
) -> Tuple[int, int]:
    if len(f_prev.panel_obbs_px) < 6 or len(f_curr.panel_obbs_px) < 6:
        return 0, 0
    m_prev = (
        r_prev.clean_panel_mask
        if r_prev.clean_panel_mask is not None
        else filter_clean_panel_obbs(f_prev.panel_obbs_px, f_prev.panel_confs)
    )
    m_curr = (
        r_curr.clean_panel_mask
        if r_curr.clean_panel_mask is not None
        else filter_clean_panel_obbs(f_curr.panel_obbs_px, f_curr.panel_confs)
    )
    idx_prev = np.nonzero(m_prev)[0]
    idx_curr = np.nonzero(m_curr)[0]
    if len(idx_prev) < 6 or len(idx_curr) < 6:
        return 0, 0

    c_prev_px = f_prev.panel_obbs_px[idx_prev].mean(axis=1)
    c_curr_px = f_curr.panel_obbs_px[idx_curr].mean(axis=1)
    warped_curr_px = project_points_homography(c_curr_px, t_mat)

    kt_p = cKDTree(c_prev_px)
    dd_self, _ = kt_p.query(c_prev_px, k=2)
    px_tol = 0.35 * float(np.median(dd_self[:, 1]))
    dd_match, ii_match = kt_p.query(warped_curr_px, k=1, distance_upper_bound=px_tol)

    n_pairs = 0
    n_agree = 0
    for loc_c, (d_px, loc_p) in enumerate(zip(dd_match, ii_match)):
        if not np.isfinite(d_px) or loc_p >= len(idx_prev):
            continue
        u_prev = r_prev.refined_panel_centers_utm[int(idx_prev[loc_p])]
        u_curr = r_curr.refined_panel_centers_utm[int(idx_curr[loc_c])]
        cands_p = grid_index.get_candidates_in_radius(plant_code, float(u_prev[0]), float(u_prev[1]), radius_m=snap_r)
        cands_c = grid_index.get_candidates_in_radius(plant_code, float(u_curr[0]), float(u_curr[1]), radius_m=snap_r)
        if not cands_p or not cands_c:
            continue
        id_p = min(cands_p, key=lambda c, up=u_prev: math.hypot(c.centroid_utm[0] - up[0], c.centroid_utm[1] - up[1])).module_id
        id_c = min(cands_c, key=lambda c, uc=u_curr: math.hypot(c.centroid_utm[0] - uc[0], c.centroid_utm[1] - uc[1])).module_id
        n_pairs += 1
        if id_p == id_c:
            n_agree += 1
    return n_pairs, n_agree


def compute_cross_frame_id_agreement(
    frames: Sequence[StripFrameInput],
    frame_results: Sequence[FrameHomographyResult],
    t_curr_to_prev: Dict[int, np.ndarray],
    grid_index: SpatialGridIndex,
    plant_code: str,
) -> float:
    """
    Kiểm định nhất quán không cần nhãn (Label-Free Cross-Frame ID Consensus):
    Với mỗi cặp khung ảnh liên tiếp (t-1, t) chồng lấp 70-80%, ánh xạ tâm tấm pin sạch ở khung t
    sang tọa độ pixel khung t-1 bằng phép biến đổi liên khung `t_curr_to_prev[t]` (độc lập với `.gpkg`)
    để xác định đúng cùng 1 tấm pin vật lý; sau đó kiểm tra xem phép chiếu của khung t-1 và khung t
    có gán ra CÙNG MỘT `module_id` trong `.gpkg` hay không.
    """
    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    snap_r = 0.48 * min(du, dv)
    n_pairs = 0
    n_agree = 0

    for t in range(1, len(frames)):
        if t not in t_curr_to_prev:
            continue
        dp, da = _count_pair_id_agreement(
            frames[t - 1], frames[t], frame_results[t - 1], frame_results[t], t_curr_to_prev[t], grid_index, plant_code, snap_r
        )
        n_pairs += dp
        n_agree += da

    if n_pairs == 0:
        return 100.0
    return 100.0 * float(n_agree) / float(n_pairs)


def _prealign_stage1_yaw(
    h_stage1: np.ndarray,
    centers_px: np.ndarray,
    ctrl_indices: np.ndarray,
    rgb_size: Tuple[int, int],
    grid_index: SpatialGridIndex,
    plant_code: str,
    min_sp: float,
) -> np.ndarray:
    w_im, h_im = float(rgb_size[0]), float(rgb_size[1])
    img_ctr_utm = project_points_homography(np.array([[w_im / 2.0, h_im / 2.0]]), h_stage1)[0]
    local_gpkg = grid_index.get_candidates_in_radius(plant_code, float(img_ctr_utm[0]), float(img_ctr_utm[1]), radius_m=22.0)
    if len(local_gpkg) < 12 or len(ctrl_indices) < 12:
        return h_stage1
    g_pts = np.array([c.centroid_utm for c in local_gpkg], dtype=np.float64)
    p_pts = project_points_homography(centers_px[ctrl_indices], h_stage1)
    ang_d = _estimate_lattice_axis_angle(p_pts, min_sp)
    ang_g = _estimate_lattice_axis_angle(g_pts, min_sp)
    if ang_d is None or ang_g is None:
        return h_stage1
    dth = (ang_g - ang_d + math.pi / 2.0) % math.pi - math.pi / 2.0
    if abs(dth) <= math.radians(6.0):
        return _apply_rotation_around_utm_point(h_stage1, img_ctr_utm, dth)
    return h_stage1


def _gather_control_pairs_for_frame(
    h_curr: np.ndarray,
    centers_px: np.ndarray,
    obbs: np.ndarray,
    ctrl_indices: np.ndarray,
    grid_index: SpatialGridIndex,
    plant_code: str,
    radius_m: float,
    include_corners: bool,
) -> Tuple[np.ndarray, np.ndarray]:
    proj_c_curr = project_points_homography(centers_px, h_curr)
    best_by_mod: Dict[str, Tuple[int, ModuleCandidate, float]] = {}
    for i in ctrl_indices:
        x_u, y_u = float(proj_c_curr[i, 0]), float(proj_c_curr[i, 1])
        cands = grid_index.get_candidates_in_radius(plant_code, x_u, y_u, radius_m=radius_m)
        if not cands:
            continue
        best_c = min(cands, key=lambda c, xu=x_u, yu=y_u: math.hypot(c.centroid_utm[0] - xu, c.centroid_utm[1] - yu))
        dist = math.hypot(best_c.centroid_utm[0] - x_u, best_c.centroid_utm[1] - y_u)
        if best_c.module_id not in best_by_mod or dist < best_by_mod[best_c.module_id][2]:
            best_by_mod[best_c.module_id] = (int(i), best_c, dist)

    src_l: List[np.ndarray] = []
    dst_l: List[np.ndarray] = []
    add_c = include_corners or (len(best_by_mod) < 12)
    for det_i, cand, _ in best_by_mod.values():
        src_l.append(centers_px[det_i])
        dst_l.append(np.asarray(cand.centroid_utm, dtype=np.float64))
        if add_c and cand.corners_utm.shape == (4, 2):
            ord_px = _order_obb_corners_to_utm_reference(obbs[det_i], h_curr, cand.corners_utm)
            for k in range(4):
                src_l.append(ord_px[k])
                dst_l.append(cand.corners_utm[k])
    if not src_l:
        return np.empty((0, 2), dtype=np.float64), np.empty((0, 2), dtype=np.float64)
    return np.asarray(src_l, dtype=np.float64), np.asarray(dst_l, dtype=np.float64)


def _fit_stage3_local_homography(
    h_stage1: np.ndarray,
    src_arr: np.ndarray,
    dst_arr: np.ndarray,
    rgb_size: Tuple[int, int],
    ransac_reproj_threshold_m: float,
) -> Tuple[np.ndarray, HomographyFitDiagnostics]:
    if len(src_arr) < 4:
        h_local = h_stage1.copy()
        diag = HomographyFitDiagnostics(
            H=h_local,
            inlier_mask=np.zeros(0, dtype=bool),
            n_correspondences=len(src_arr),
            n_inliers=0,
            inlier_rmse_m=float("inf"),
            cond_raw_utm=1.0,
            cond_hartley=1.0,
            cond_ratio_improvement=1.0,
        )
        return h_local, diag

    diag = estimate_homography_hartley_ransac(
        src_arr,
        dst_arr,
        reproj_threshold_m=min(ransac_reproj_threshold_m, 0.16),
        max_iters=1000,
        refine_nonlinear=True,
        seed=42,
    )
    h_local = diag.H
    w_im, h_im = float(rgb_size[0]), float(rgb_size[1])
    im_corners = np.array([[0.0, 0.0], [w_im, 0.0], [w_im, h_im], [0.0, h_im]], dtype=np.float64)
    c_shift = np.linalg.norm(
        project_points_homography(im_corners, h_local) - project_points_homography(im_corners, h_stage1),
        axis=1,
    )
    if diag.n_inliers < 6 or float(np.max(c_shift)) > 2.0:
        h_local = h_stage1.copy()
    return h_local, diag


def refine_frame_hartley_dlt_and_mass_spring(
    frame: StripFrameInput,
    a_init_px_to_utm: np.ndarray,
    grid_index: SpatialGridIndex,
    plant_code: str,
    control_mask: Optional[np.ndarray] = None,
    use_corners: bool = True,
    apply_mass_spring: bool = True,
    match_radius_m: float = 0.524,
    ransac_reproj_threshold_m: float = 0.22,
    flight_dir_utm: Optional[np.ndarray] = None,
) -> Tuple[
    np.ndarray,
    HomographyFitDiagnostics,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
]:
    """
    Bước 3: Từ ma trận khởi tạo `a_init_px_to_utm` (từ Bước 2 đã khóa chính xác cột pin):
      1. Tra cứu ứng viên `.gpkg` qua `spatial_grid_index.get_candidates_in_radius(r=0.524m)`.
      2. Lập cặp tương ứng (pixel <-> UTM) trên tập kiểm soát `control_mask` (cho phép chừa lại
         Independent Check Points khi kiểm định học thuật!).
      3. Giải `8-DoF DLT Homography` cục bộ có **Chuẩn hóa Hartley** + RANSAC + LM.
      4. Chiếu toàn bộ hộp tấm pin sang `EPSG:32649` và gọi `spatial_grid_index.mass_spring_refine()`.
    """
    obbs = undistort_rgb_panel_boxes_px(
        np.asarray(frame.panel_obbs_px, dtype=np.float64),
        rgb_w=frame.rgb_size[0],
        rgb_h=frame.rgb_size[1],
        dewarp_applied_in_camera=frame.dewarp_applied_in_camera,
        dewarp_params=frame.dewarp_params,
    )
    n = len(obbs)
    if n == 0:
        empty_c = np.empty((0, 2), dtype=np.float64)
        empty_b = np.empty((0, 4, 2), dtype=np.float64)
        dummy_diag = HomographyFitDiagnostics(
            H=a_init_px_to_utm.copy(),
            inlier_mask=np.zeros(0, dtype=bool),
            n_correspondences=0,
            n_inliers=0,
            inlier_rmse_m=0.0,
            cond_raw_utm=1.0,
            cond_hartley=1.0,
            cond_ratio_improvement=1.0,
        )
        return a_init_px_to_utm.copy(), dummy_diag, empty_c, empty_b, empty_c, empty_b

    centers_px = obbs.mean(axis=1)
    clean_mask = filter_clean_panel_obbs(obbs, frame.panel_confs)
    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    r_stage1 = min(float(match_radius_m), 0.49 * min(du, dv))
    r_stage2 = min(0.36, 0.38 * min(du, dv))

    ctrl_indices = (
        np.nonzero(clean_mask)[0]
        if control_mask is None
        else np.nonzero(np.asarray(control_mask, dtype=bool) & clean_mask)[0]
    )

    h_stage1 = _prealign_stage1_yaw(
        a_init_px_to_utm.copy(), centers_px, ctrl_indices, frame.rgb_size, grid_index, plant_code, min(du, dv)
    )
    h_stage1, neg_shift_uv = _refine_lattice_negative_space_shift(
        h_init=h_stage1,
        centers_px=centers_px,
        clean_mask=clean_mask,
        rgb_size=frame.rgb_size,
        grid_index=grid_index,
        plant_code=plant_code,
        flight_dir_utm=flight_dir_utm,
    )

    w_im, h_im = float(frame.rgb_size[0]), float(frame.rgb_size[1])
    c_im = np.array([[w_im / 2.0, h_im / 2.0]], dtype=np.float64)
    src_s1, dst_s1 = np.empty((0, 2)), np.empty((0, 2))
    for r_aff, thr_aff in ((r_stage1, 0.28), (min(0.42, r_stage1), 0.22)):
        src_s1, dst_s1 = _gather_control_pairs_for_frame(
            h_stage1, centers_px, obbs, ctrl_indices, grid_index, plant_code, r_aff, include_corners=False
        )
        if len(src_s1) >= 6:
            h_aff = fit_local_6dof_affine(src_s1, dst_s1, ransac_reproj_threshold_m=thr_aff)
            if float(np.linalg.norm(project_points_homography(c_im, h_aff)[0] - project_points_homography(c_im, h_stage1)[0])) <= 0.65:
                h_stage1 = h_aff

    src_arr, dst_arr = _gather_control_pairs_for_frame(
        h_stage1, centers_px, obbs, ctrl_indices, grid_index, plant_code, r_stage2, include_corners=use_corners
    )
    if len(src_arr) < 6 and len(src_s1) >= 4:
        src_arr, dst_arr = src_s1, dst_s1

    h_local, diag = _fit_stage3_local_homography(h_stage1, src_arr, dst_arr, frame.rgb_size, ransac_reproj_threshold_m)
    proj_corners_utm = project_points_homography(obbs, h_local)
    proj_centers_utm = project_points_homography(centers_px, h_local)

    if apply_mass_spring and n >= 4:
        local_origin = np.mean(proj_centers_utm, axis=0)
        pts_local = proj_centers_utm - local_origin
        edges = build_panel_neighbor_graph(pts_local, plant_code=plant_code)
        refined_local = grid_index.mass_spring_refine(
            plant_code=plant_code,
            projected_centers_utm=pts_local,
            neighbor_graph_edges=edges,
        )
        refined_centers_utm = refined_local + local_origin
        deltas = refined_centers_utm - proj_centers_utm
        refined_corners_utm = proj_corners_utm + deltas[:, None, :]
    else:
        refined_centers_utm = proj_centers_utm.copy()
        refined_corners_utm = proj_corners_utm.copy()

    aisle_intr, gpkg_hole = compute_negative_space_qc(
        proj_centers_utm=refined_centers_utm,
        centers_px=centers_px,
        clean_mask=clean_mask,
        h_px_to_utm=h_local,
        rgb_size=frame.rgb_size,
        grid_index=grid_index,
        plant_code=plant_code,
    )
    diag.aisle_intrusion_rate = aisle_intr  # type: ignore[attr-defined]
    diag.gpkg_hole_rate = gpkg_hole  # type: ignore[attr-defined]
    diag.negative_space_shift_uv = neg_shift_uv  # type: ignore[attr-defined]
    diag.clean_panel_mask = clean_mask  # type: ignore[attr-defined]

    return (
        h_local,
        diag,
        proj_centers_utm,
        proj_corners_utm,
        refined_centers_utm,
        refined_corners_utm,
    )


# =============================================================================
# 6. LỚP ĐIỀU PHỐI TOÀN DẢI BAY (BIDIRECTIONAL STRIP HOMOGRAPHY PROJECTOR)
# =============================================================================


class BidirectionalStripHomographyProjector:
    """
    Điều phối trọn vẹn Quy trình 3 Bước Chiếu Tọa độ Không gian `EPSG:32649` cho 1 dải bay (`strip_id`):
      1. Bước 1: Khóa cứng các khung ảnh đầu/cuối (và trung gian) nhìn thấy `BoundaryLandmark`.
      2. Bước 2: Truyền biến đổi cứng `4-DoF Similarity` (hoặc `6-DoF Affine`) liên khung,
         nội suy song phương theo trọng số w_t = (a_R - t) / (a_R - a_L) kết hợp kẹp tâm RTK (±10 cm).
         Tự động chuyển `UNIDIRECTIONAL_RTK_CLAMPED` + cờ `PENDING_QC` khi mất 1 đầu neo (RTH).
      3. Bước 3: Giải `8-DoF DLT Homography` cục bộ có **Chuẩn hóa Hartley** và làm mịn `Mass-Spring`.
    """

    def __init__(
        self,
        grid_index: SpatialGridIndex,
        interframe_model: Literal["4dof_similarity", "6dof_affine"] = "4dof_similarity",
        rtk_clamp_radius_m: float = 0.10,
        drift_qc_threshold_m: float = 0.35,
        min_boundary_landmarks: int = 2,
        match_radius_m: float = 0.524,
    ) -> None:
        self.grid_index = grid_index
        self.interframe_model = interframe_model
        self.rtk_clamp_radius_m = float(rtk_clamp_radius_m)
        self.drift_qc_threshold_m = float(drift_qc_threshold_m)
        self.min_boundary_landmarks = int(min_boundary_landmarks)
        self.match_radius_m = float(match_radius_m)

    @staticmethod
    def _anchor_lever(frame: StripFrameInput, h_m: np.ndarray) -> np.ndarray:
        c_img = np.array([[frame.rgb_size[0] / 2.0, frame.rgb_size[1] / 2.0]], dtype=np.float64)
        c_utm = project_points_homography(c_img, h_m)[0]
        return c_utm - np.array([frame.gps_x_utm, frame.gps_y_utm], dtype=np.float64)

    @staticmethod
    def _rot2d(rad: float) -> np.ndarray:
        c_r, s_r = math.cos(rad), math.sin(rad)
        return np.array([[c_r, -s_r], [s_r, c_r]], dtype=np.float64)

    @classmethod
    def _jacobian_at_frame_from_anchor(
        cls,
        anchor_affines: Dict[int, np.ndarray],
        ordered_frames: Sequence[StripFrameInput],
        anc_idx: int,
        target_yaw_deg: float,
    ) -> np.ndarray:
        j_anc = anchor_affines[anc_idx][:2, :2]
        dyaw = (target_yaw_deg - ordered_frames[anc_idx].gimbal_yaw + 180.0) % 360.0 - 180.0
        return cls._rot2d(math.radians(-dyaw)) @ j_anc

    @staticmethod
    def _build_affine_from_center_and_jacobian(
        center_utm: np.ndarray, j_2x2: np.ndarray, rgb_size: Tuple[int, int]
    ) -> np.ndarray:
        cx_i, cy_i = rgb_size[0] / 2.0, rgb_size[1] / 2.0
        t_vec = center_utm - j_2x2 @ np.array([cx_i, cy_i], dtype=np.float64)
        return np.array(
            [
                [j_2x2[0, 0], j_2x2[0, 1], t_vec[0]],
                [j_2x2[1, 0], j_2x2[1, 1], t_vec[1]],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    def _detect_initial_anchors(
        self,
        plant_code: str,
        ordered_frames: Sequence[StripFrameInput],
        strip_med_lrf: Optional[float],
        force_single_end_anchor: bool,
    ) -> Tuple[Dict[int, np.ndarray], Dict[int, int]]:
        n_frames = len(ordered_frames)
        candidate_indices = set(range(min(3, n_frames))) | set(range(max(0, n_frames - 3), n_frames))
        for idx in range(3, max(3, n_frames - 3)):
            f = ordered_frames[idx]
            lms_mid = self.grid_index.get_block_string_boundary_landmarks(
                plant_code,
                (f.gps_x_utm - 16.0, f.gps_y_utm - 16.0, f.gps_x_utm + 16.0, f.gps_y_utm + 16.0),
            )
            if len(lms_mid) >= self.min_boundary_landmarks:
                candidate_indices.add(idx)

        anchors_h: Dict[int, np.ndarray] = {}
        anchors_lm_cnt: Dict[int, int] = {}
        for idx in sorted(candidate_indices):
            ok, h_anc, n_lm, _ = anchor_frame_to_boundary_landmarks(
                frame=ordered_frames[idx],
                grid_index=self.grid_index,
                plant_code=plant_code,
                strip_median_lrf_m=strip_med_lrf,
                min_landmarks_required=self.min_boundary_landmarks,
            )
            if ok and h_anc is not None:
                anchors_h[idx] = h_anc
                anchors_lm_cnt[idx] = n_lm

        if force_single_end_anchor and len(anchors_h) >= 2:
            first_k = min(anchors_h.keys())
            return {first_k: anchors_h[first_k]}, {first_k: anchors_lm_cnt[first_k]}
        return anchors_h, anchors_lm_cnt

    def _filter_anchors_by_lever_consensus(
        self,
        ordered_frames: Sequence[StripFrameInput],
        anchors_h: Dict[int, np.ndarray],
        anchors_lm_cnt: Dict[int, int],
        consensus_tol_m: float,
    ) -> Tuple[Dict[int, np.ndarray], Dict[int, int], np.ndarray]:
        if not anchors_h:
            return anchors_h, anchors_lm_cnt, np.zeros(2, dtype=np.float64)
        if len(anchors_h) == 1:
            only_k = next(iter(anchors_h.keys()))
            return anchors_h, anchors_lm_cnt, self._anchor_lever(ordered_frames[only_k], anchors_h[only_k])

        a_keys = sorted(anchors_h.keys())
        levers = {k: self._anchor_lever(ordered_frames[k], anchors_h[k]) for k in a_keys}
        best_cluster: List[int] = []
        for k in a_keys:
            cl = [j for j in a_keys if float(np.linalg.norm(levers[j] - levers[k])) <= consensus_tol_m]
            if len(cl) > len(best_cluster):
                best_cluster = cl
        if best_cluster:
            lever_arm = np.median(np.array([levers[j] for j in best_cluster], dtype=np.float64), axis=0)
            return (
                {k: anchors_h[k] for k in best_cluster},
                {k: anchors_lm_cnt[k] for k in best_cluster},
                lever_arm,
            )
        lever_arm = np.median(np.array(list(levers.values()), dtype=np.float64), axis=0)
        return anchors_h, anchors_lm_cnt, lever_arm

    def _retry_missing_end_anchors(
        self,
        plant_code: str,
        ordered_frames: Sequence[StripFrameInput],
        anchors_h: Dict[int, np.ndarray],
        anchors_lm_cnt: Dict[int, int],
        lever_arm: np.ndarray,
        strip_med_lrf: Optional[float],
        is_rtk_strip: bool,
        consensus_tol_m: float,
    ) -> None:
        n_frames = len(ordered_frames)
        has_left = any(k <= n_frames // 3 for k in anchors_h)
        has_right = any(k >= (2 * n_frames) // 3 for k in anchors_h)
        retry_indices: List[int] = []
        if not has_left:
            retry_indices.extend(range(0, min(4, n_frames)))
        if not has_right:
            retry_indices.extend(range(max(0, n_frames - 4), n_frames))

        for idx in sorted(set(retry_indices)):
            if idx in anchors_h:
                continue
            ok2, h_retry, nlm2, _ = anchor_frame_to_boundary_landmarks(
                frame=ordered_frames[idx],
                grid_index=self.grid_index,
                plant_code=plant_code,
                strip_median_lrf_m=strip_med_lrf,
                min_landmarks_required=self.min_boundary_landmarks,
                lever_arm_prior_utm=lever_arm,
                max_shift_override_m=1.8 if is_rtk_strip else 3.2,
            )
            if ok2 and h_retry is not None:
                lev2 = self._anchor_lever(ordered_frames[idx], h_retry)
                if float(np.linalg.norm(lev2 - lever_arm)) <= consensus_tol_m:
                    anchors_h[idx] = h_retry
                    anchors_lm_cnt[idx] = nlm2

    def _propagate_interframe_affines(
        self,
        ordered_frames: Sequence[StripFrameInput],
        anchor_affines: Dict[int, np.ndarray],
        strip_med_lrf: Optional[float],
        cal_jacobian: Optional[np.ndarray],
        sift_session: Optional[StripSiftSession] = None,
    ) -> Tuple[
        Dict[int, np.ndarray],
        Dict[int, Tuple[np.ndarray, int]],
        Dict[int, Tuple[np.ndarray, int]],
    ]:
        n_frames = len(ordered_frames)
        t_curr_to_prev: Dict[int, np.ndarray] = {}
        t_prev_to_curr: Dict[int, np.ndarray] = {}
        session = sift_session if sift_session is not None else StripSiftSession()
        for t in range(1, n_frames):
            t_c2p, _, _ = estimate_interframe_transform(
                frame_prev=ordered_frames[t - 1],
                frame_curr=ordered_frames[t],
                model=self.interframe_model,
                strip_median_lrf_m=strip_med_lrf,
                calibrated_linear_jacobian=cal_jacobian,
                sift_session=session,
            )
            t_curr_to_prev[t] = t_c2p
            t_inv = np.linalg.inv(t_c2p)
            t_prev_to_curr[t] = t_inv / t_inv[2, 2]

        a_fwd: Dict[int, Tuple[np.ndarray, int]] = {}
        last_anc: Optional[int] = None
        for t in range(n_frames):
            if t in anchor_affines:
                a_fwd[t] = (anchor_affines[t].copy(), t)
                last_anc = t
            elif last_anc is not None:
                a_prev, anc_id = a_fwd[t - 1]
                a_prop = a_prev @ t_curr_to_prev[t]
                a_prop[2, :] = [0.0, 0.0, 1.0]
                a_fwd[t] = (a_prop, anc_id)

        a_bwd: Dict[int, Tuple[np.ndarray, int]] = {}
        next_anc: Optional[int] = None
        for t in range(n_frames - 1, -1, -1):
            if t in anchor_affines:
                a_bwd[t] = (anchor_affines[t].copy(), t)
                next_anc = t
            elif next_anc is not None:
                a_next, anc_id = a_bwd[t + 1]
                a_prop = a_next @ t_prev_to_curr[t + 1]
                a_prop[2, :] = [0.0, 0.0, 1.0]
                a_bwd[t] = (a_prop, anc_id)

        return t_curr_to_prev, a_fwd, a_bwd

    def _interpolate_frame_affine(
        self,
        t: int,
        frame: StripFrameInput,
        ordered_frames: Sequence[StripFrameInput],
        anchor_affines: Dict[int, np.ndarray],
        a_fwd: Dict[int, Tuple[np.ndarray, int]],
        a_bwd: Dict[int, Tuple[np.ndarray, int]],
        rtk_pred_center: np.ndarray,
        strip_med_lrf: Optional[float],
        anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"],
    ) -> Tuple[np.ndarray, float, Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"]]:
        c_img = np.array([[frame.rgb_size[0] / 2.0, frame.rgb_size[1] / 2.0]], dtype=np.float64)
        if t in anchor_affines:
            return anchor_affines[t].copy(), 0.0, anchoring_mode

        if t in a_fwd and t in a_bwd:
            a_f, a_left = a_fwd[t]
            a_b, a_right = a_bwd[t]
            w_t = float(a_right - t) / float(max(a_right - a_left, 1))
            cf = project_points_homography(c_img, a_f)[0]
            cb = project_points_homography(c_img, a_b)[0]
            c_interp = w_t * cf + (1.0 - w_t) * cb
            if self.interframe_model == "4dof_similarity":
                j_left = self._jacobian_at_frame_from_anchor(anchor_affines, ordered_frames, a_left, frame.gimbal_yaw)
                j_right = self._jacobian_at_frame_from_anchor(anchor_affines, ordered_frames, a_right, frame.gimbal_yaw)
                j_interp = w_t * j_left + (1.0 - w_t) * j_right
                a_interp = self._build_affine_from_center_and_jacobian(c_interp, j_interp, frame.rgb_size)
            else:
                a_interp = w_t * a_f + (1.0 - w_t) * a_b
                a_interp[2, :] = [0.0, 0.0, 1.0]
            return a_interp, float(np.linalg.norm(cf - cb)), "BIDIRECTIONAL"

        if t in a_fwd or t in a_bwd:
            a_side, anc_side = a_fwd[t] if t in a_fwd else a_bwd[t]
            c_p = project_points_homography(c_img, a_side)[0]
            if self.interframe_model == "4dof_similarity":
                j_side = self._jacobian_at_frame_from_anchor(anchor_affines, ordered_frames, anc_side, frame.gimbal_yaw)
                a_interp = self._build_affine_from_center_and_jacobian(c_p, j_side, frame.rgb_size)
            else:
                a_interp = a_side.copy()
            return a_interp, float(np.linalg.norm(c_p - rtk_pred_center)), "UNIDIRECTIONAL_RTK_CLAMPED"

        h_eff = get_effective_altitude_m(frame.recorded_agl_m, frame.lrf_target_distance_m, strip_med_lrf)
        a_interp = build_pinhole_prior_px_to_utm(
            frame.rgb_size,
            frame.gps_x_utm,
            frame.gps_y_utm,
            h_eff,
            frame.gimbal_yaw,
            frame.camera_model,
            frame.dewarp_params,
        )
        return a_interp, 1.0, "UNIDIRECTIONAL_RTK_CLAMPED"

    @staticmethod
    def _compute_strip_closure_error(
        ordered_frames: Sequence[StripFrameInput],
        anchor_indices: Sequence[int],
        anchor_affines: Dict[int, np.ndarray],
        t_curr_to_prev: Dict[int, np.ndarray],
    ) -> float:
        if len(anchor_indices) < 2:
            return 0.0
        a_first, a_last = anchor_indices[0], anchor_indices[-1]
        c_last_px = np.array([[ordered_frames[a_last].rgb_size[0] / 2.0, ordered_frames[a_last].rgb_size[1] / 2.0]])
        a_loop = anchor_affines[a_first].copy()
        for k_step in range(a_first + 1, a_last + 1):
            if k_step in t_curr_to_prev:
                a_loop = a_loop @ t_curr_to_prev[k_step]
                a_loop[2, :] = [0.0, 0.0, 1.0]
        p_loop = project_points_homography(c_last_px, a_loop)[0]
        p_true = project_points_homography(c_last_px, anchor_affines[a_last])[0]
        return float(np.linalg.norm(p_loop - p_true))

    def _project_single_frame_stage3(
        self,
        t: int,
        frame: StripFrameInput,
        plant_code: str,
        ordered_frames: Sequence[StripFrameInput],
        strip_state: Tuple[
            Dict[int, np.ndarray],
            Dict[int, int],
            Dict[int, np.ndarray],
            Dict[int, Tuple[np.ndarray, int]],
            Dict[int, Tuple[np.ndarray, int]],
        ],
        lever_arm: np.ndarray,
        strip_med_lrf: Optional[float],
        anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"],
        stage3_opts: Tuple[Optional[np.ndarray], bool, bool, Optional[np.ndarray]],
    ) -> FrameHomographyResult:
        anchors_h, anchors_lm_cnt, anchor_affines, a_fwd, a_bwd = strip_state
        ctrl_mask, use_corners_in_dlt, apply_mass_spring, flight_dir_utm = stage3_opts
        is_anc = t in anchors_h
        rtk_pred_center = np.array([frame.gps_x_utm, frame.gps_y_utm], dtype=np.float64) + lever_arm
        a_interp, accum_drift, frame_mode = self._interpolate_frame_affine(
            t, frame, ordered_frames, anchor_affines, a_fwd, a_bwd, rtk_pred_center, strip_med_lrf, anchoring_mode
        )

        if is_anc:
            a_clamped, clamped, rtk_drift = a_interp.copy(), False, 0.0
        else:
            eff_clamp_r = (
                max(self.rtk_clamp_radius_m, 0.45) if frame_mode == "BIDIRECTIONAL" else self.rtk_clamp_radius_m
            )
            a_clamped, clamped, rtk_drift = _clamp_affine_to_rtk_radius(
                a_interp,
                rgb_size=frame.rgb_size,
                rtk_predicted_center_utm=rtk_pred_center,
                rtk_fix_flag=frame.rtk_fix_flag,
                rtk_clamp_radius_m=eff_clamp_r,
            )

        qc_pending = bool(
            frame_mode == "UNIDIRECTIONAL_RTK_CLAMPED"
            and (frame.rtk_fix_flag != 50 or accum_drift > self.drift_qc_threshold_m)
        )
        h_local, diag, proj_c, proj_b, ref_c, ref_b = refine_frame_hartley_dlt_and_mass_spring(
            frame=frame,
            a_init_px_to_utm=a_clamped,
            grid_index=self.grid_index,
            plant_code=plant_code,
            control_mask=ctrl_mask,
            use_corners=use_corners_in_dlt,
            apply_mass_spring=apply_mass_spring,
            match_radius_m=self.match_radius_m,
            flight_dir_utm=flight_dir_utm,
        )

        aisle_intr = float(getattr(diag, "aisle_intrusion_rate", 0.0))
        gpkg_hole = float(getattr(diag, "gpkg_hole_rate", 0.0))
        neg_shift = tuple(getattr(diag, "negative_space_shift_uv", (0, 0)))
        clean_m = getattr(diag, "clean_panel_mask", None)
        if aisle_intr > 0.08:
            qc_pending = True

        return FrameHomographyResult(
            image_pair_id=frame.image_pair_id,
            strip_sequence_idx=frame.strip_sequence_idx,
            homography_px_to_utm=h_local,
            initial_affine_px_to_utm=a_clamped,
            anchoring_mode=frame_mode,
            is_boundary_anchor=is_anc,
            n_boundary_landmarks_matched=anchors_lm_cnt.get(t, 0),
            n_correspondences=diag.n_correspondences,
            n_ransac_inliers=diag.n_inliers,
            cond_raw_utm=diag.cond_raw_utm,
            cond_hartley=diag.cond_hartley,
            rtk_clamp_applied=clamped,
            rtk_drift_before_clamp_m=round(rtk_drift, 4),
            accumulated_drift_m=round(accum_drift, 4),
            qc_flag_pending=qc_pending,
            projected_panel_centers_utm=proj_c,
            projected_panel_corners_utm=proj_b,
            refined_panel_centers_utm=ref_c,
            refined_panel_corners_utm=ref_b,
            reprojection_rmse_cm=round(diag.inlier_rmse_m * 100.0, 3),
            aisle_intrusion_rate=round(aisle_intr, 4),
            gpkg_hole_rate=round(gpkg_hole, 4),
            negative_space_shift_uv=(int(neg_shift[0]), int(neg_shift[1])),
            clean_panel_mask=clean_m,
        )

    def project_strip(
        self,
        plant_code: str,
        strip_id: str,
        frames: Sequence[StripFrameInput],
        control_masks: Optional[Sequence[Optional[np.ndarray]]] = None,
        force_single_end_anchor: bool = False,
        apply_mass_spring: bool = True,
        use_corners_in_dlt: bool = False,
    ) -> StripProjectionResult:
        """
        Chạy Quy trình 3 Bước trên toàn bộ danh sách ảnh liên tiếp của dải bay.
        Tham số `force_single_end_anchor=True` cho phép kiểm thử kịch bản RTH ngắt dải giữa chừng
        (`UNIDIRECTIONAL_RTK_CLAMPED` chuẩn DATA_CONTRACT.md Mục 3.2).
        """
        ordered_frames = sorted(frames, key=lambda f: f.strip_sequence_idx)
        n_frames = len(ordered_frames)
        if n_frames == 0:
            return StripProjectionResult(
                plant_code=plant_code,
                strip_id=strip_id,
                anchoring_mode="BIDIRECTIONAL",
                interframe_model=self.interframe_model,
                anchor_frame_indices=[],
                lever_arm_offset_utm=(0.0, 0.0),
                frames=[],
            )

        valid_lrfs = [
            float(f.lrf_target_distance_m)
            for f in ordered_frames
            if f.lrf_target_distance_m is not None and 5.0 < float(f.lrf_target_distance_m) < 120.0
        ]
        strip_med_lrf = float(np.median(valid_lrfs)) if valid_lrfs else None

        # Bước 1: Khóa cứng các khung ảnh thấy biên giàn pin / lối đi nội bộ
        anchors_h, anchors_lm_cnt = self._detect_initial_anchors(
            plant_code, ordered_frames, strip_med_lrf, force_single_end_anchor
        )
        is_rtk_strip = any(f.rtk_fix_flag == 50 for f in ordered_frames)
        consensus_tol_m = 1.8 if is_rtk_strip else 8.0
        anchors_h, anchors_lm_cnt, lever_arm = self._filter_anchors_by_lever_consensus(
            ordered_frames, anchors_h, anchors_lm_cnt, consensus_tol_m
        )
        if not force_single_end_anchor and len(anchors_h) >= 1 and n_frames >= 6:
            self._retry_missing_end_anchors(
                plant_code, ordered_frames, anchors_h, anchors_lm_cnt, lever_arm, strip_med_lrf, is_rtk_strip, consensus_tol_m
            )

        anchor_indices = sorted(anchors_h.keys())
        if anchor_indices:
            lever_arm = np.median(
                np.array([self._anchor_lever(ordered_frames[k], anchors_h[k]) for k in anchor_indices], dtype=np.float64),
                axis=0,
            )

        anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"] = (
            "BIDIRECTIONAL" if len(anchor_indices) >= 2 else "UNIDIRECTIONAL_RTK_CLAMPED"
        )
        anchor_affines: Dict[int, np.ndarray] = {
            idx: _homography_to_local_affine(anchors_h[idx], ordered_frames[idx].rgb_size)
            for idx in anchor_indices
        }
        cal_jacobian = (
            np.median(np.array([a_mat[:2, :2] for a_mat in anchor_affines.values()], dtype=np.float64), axis=0)
            if anchor_affines
            else None
        )

        # Bước 2: Ước lượng 4-DoF/6-DoF liên khung & lan truyền xuôi/ngược
        # Cô lập bộ trích xuất & cache SIFT trong phạm vi phiên xử lý dải bay hiện tại
        sift_session = StripSiftSession()
        try:
            t_curr_to_prev, a_fwd, a_bwd = self._propagate_interframe_affines(
                ordered_frames,
                anchor_affines,
                strip_med_lrf,
                cal_jacobian,
                sift_session=sift_session,
            )
        finally:
            sift_session.clear()

        # Bước 3: Nội suy song phương + Kẹp tâm RTK + Hartley 8-DoF DLT + Mass-Spring
        flight_dir_utm = (
            np.array(
                [
                    ordered_frames[-1].gps_x_utm - ordered_frames[0].gps_x_utm,
                    ordered_frames[-1].gps_y_utm - ordered_frames[0].gps_y_utm,
                ],
                dtype=np.float64,
            )
            if n_frames >= 2
            else None
        )

        strip_state = (anchors_h, anchors_lm_cnt, anchor_affines, a_fwd, a_bwd)
        frame_results = [
            self._project_single_frame_stage3(
                t=t,
                frame=frame,
                plant_code=plant_code,
                ordered_frames=ordered_frames,
                strip_state=strip_state,
                lever_arm=lever_arm,
                strip_med_lrf=strip_med_lrf,
                anchoring_mode=anchoring_mode,
                stage3_opts=(
                    control_masks[t] if control_masks is not None else None,
                    use_corners_in_dlt,
                    apply_mass_spring,
                    flight_dir_utm,
                ),
            )
            for t, frame in enumerate(ordered_frames)
        ]

        mean_intr = float(np.mean([fr.aisle_intrusion_rate for fr in frame_results])) if frame_results else 0.0
        mean_hole = float(np.mean([fr.gpkg_hole_rate for fr in frame_results])) if frame_results else 0.0
        cf_agree = compute_cross_frame_id_agreement(
            frames=ordered_frames,
            frame_results=frame_results,
            t_curr_to_prev=t_curr_to_prev,
            grid_index=self.grid_index,
            plant_code=plant_code,
        )
        closure_err_m = self._compute_strip_closure_error(
            ordered_frames, anchor_indices, anchor_affines, t_curr_to_prev
        )

        return StripProjectionResult(
            plant_code=plant_code,
            strip_id=strip_id,
            anchoring_mode=anchoring_mode,
            interframe_model=self.interframe_model,
            anchor_frame_indices=anchor_indices,
            lever_arm_offset_utm=(round(float(lever_arm[0]), 4), round(float(lever_arm[1]), 4)),
            frames=frame_results,
            mean_aisle_intrusion_rate=round(mean_intr, 4),
            mean_gpkg_hole_rate=round(mean_hole, 4),
            cross_frame_id_agreement_pct=round(cf_agree, 2),
            strip_closure_error_m=round(closure_err_m, 3),
        )


# =============================================================================
# 7. PHƯƠNG PHÁP ĐỐI CHỨNG (BASELINE M2: 6-DoF AFFINE, M3: NỐI CHUỖI 8-DoF ĐƠN HƯỚNG)
#    VÀ CẦU NỐI CHIẾU LỖI NHIỆT SANG UTM (PHỤC VỤ ĐẦU VIỆC 5.2)
# =============================================================================


def chain_unidirectional_8dof_strip(
    frames: Sequence[StripFrameInput],
    h_start_anchor: np.ndarray,
    start_anchor_idx: int = 0,
    strip_median_lrf_m: Optional[float] = None,
) -> List[np.ndarray]:
    """
    Phương pháp đối chứng M3 (`Unidirectional 8-DoF Homography Chaining`):
    Chỉ neo tại 1 đầu dải bay và nhân chuỗi trực tiếp các ma trận phối cảnh tự do 8-DoF
    H_t = H_{t-1} @ H_{t -> t-1}^{(8-DoF)} qua toàn bộ dải bay (không khóa 4-DoF/6-DoF,
    không nội suy song phương hai đầu, không kẹp tâm RTK).
    Minh họa trực quan hiện tượng trôi dạt tỷ lệ phối cảnh (Perspective Scale Drift).
    """
    ordered = sorted(frames, key=lambda f: f.strip_sequence_idx)
    n = len(ordered)
    h_list: List[Optional[np.ndarray]] = [None] * n
    h_list[start_anchor_idx] = h_start_anchor.copy()
    cal_jac = _homography_to_local_affine(h_start_anchor, ordered[start_anchor_idx].rgb_size)[:2, :2]

    for t in range(start_anchor_idx + 1, n):
        t_8dof, _, _ = estimate_interframe_transform(
            frame_prev=ordered[t - 1],
            frame_curr=ordered[t],
            model="8dof_homography",
            strip_median_lrf_m=strip_median_lrf_m,
            calibrated_linear_jacobian=cal_jac,
        )
        h_next = h_list[t - 1] @ t_8dof
        if abs(h_next[2, 2]) > 1e-12:
            h_next = h_next / h_next[2, 2]
        h_list[t] = h_next

    for t in range(start_anchor_idx - 1, -1, -1):
        t_8dof, _, _ = estimate_interframe_transform(
            frame_prev=ordered[t],
            frame_curr=ordered[t + 1],
            model="8dof_homography",
            strip_median_lrf_m=strip_median_lrf_m,
            calibrated_linear_jacobian=cal_jac,
        )
        h_prev = h_list[t + 1] @ np.linalg.inv(t_8dof)
        if abs(h_prev[2, 2]) > 1e-12:
            h_prev = h_prev / h_prev[2, 2]
        h_list[t] = h_prev

    return [h if h is not None else np.eye(3, dtype=np.float64) for h in h_list]


def fit_local_6dof_affine(
    src_pts: np.ndarray,
    dst_pts: np.ndarray,
    ransac_reproj_threshold_m: float = 0.25,
) -> np.ndarray:
    """Phương pháp đối chứng M2 (`6-DoF Affine` cục bộ, không có 2 bậc tự do phối cảnh h31, h32)."""
    src = np.asarray(src_pts, dtype=np.float64).reshape(-1, 2)
    dst = np.asarray(dst_pts, dtype=np.float64).reshape(-1, 2)
    if len(src) < 3:
        return np.eye(3, dtype=np.float64)
    m_mat, mask = cv2.estimateAffine2D(
        src, dst, method=cv2.RANSAC, ransacReprojThreshold=ransac_reproj_threshold_m, maxIters=3000
    )
    if m_mat is None:
        a_ls = np.hstack([src, np.ones((len(src), 1), dtype=np.float64)])
        cx, _, _, _ = np.linalg.lstsq(a_ls, dst[:, 0], rcond=None)
        cy, _, _, _ = np.linalg.lstsq(a_ls, dst[:, 1], rcond=None)
        return np.array([[cx[0], cx[1], cx[2]], [cy[0], cy[1], cy[2]], [0.0, 0.0, 1.0]], dtype=np.float64)
    if mask is not None and int(mask.sum()) >= 3:
        inl = mask.ravel() == 1
        a_ls = np.hstack([src[inl], np.ones((int(inl.sum()), 1), dtype=np.float64)])
        cx, _, _, _ = np.linalg.lstsq(a_ls, dst[inl, 0], rcond=None)
        cy, _, _, _ = np.linalg.lstsq(a_ls, dst[inl, 1], rcond=None)
        return np.array([[cx[0], cx[1], cx[2]], [cy[0], cy[1], cy[2]], [0.0, 0.0, 1.0]], dtype=np.float64)
    return np.vstack([m_mat.astype(np.float64), np.array([[0.0, 0.0, 1.0]])])


def project_thermal_fault_to_utm(
    thermal_corners_px: np.ndarray,
    h_thermal_to_rgb: np.ndarray,
    h_rgb_to_utm: np.ndarray,
) -> np.ndarray:
    """
    Chiếu liên hoàn 4 đỉnh hộp lỗi nhiệt OBB (ảnh `_T.JPG` 640x512) -> RGB (`_W.JPG`) -> UTM `EPSG:32649`.
    Cầu nối trực tiếp giữa Đầu việc 3.2 (`DualSensorAligner`), Đầu việc 4.2 (`strip_homography`)
    và Đầu việc 5.2 (`HungarianMatcher`).
    """
    h_total = np.asarray(h_rgb_to_utm, dtype=np.float64) @ np.asarray(h_thermal_to_rgb, dtype=np.float64)
    if abs(h_total[2, 2]) > 1e-12:
        h_total = h_total / h_total[2, 2]
    return project_points_homography(thermal_corners_px, h_total)


def compute_spatial_error_metrics(
    pred_centers_utm: np.ndarray,
    gt_centers_utm: np.ndarray,
    pred_corners_utm: Optional[np.ndarray] = None,
    gt_corners_utm: Optional[np.ndarray] = None,
) -> Dict[str, float]:
    """
    Tính trọn bộ 7 chỉ số sai số thống kê + Mean IoU theo đúng Đầu việc 4.2:
      RMSE_X, RMSE_Y, RMSE_2D, MAE_2D, Median, P95, e_max (đơn vị: cm) và Mean_IoU.
    """
    pred = np.asarray(pred_centers_utm, dtype=np.float64).reshape(-1, 2)
    gt = np.asarray(gt_centers_utm, dtype=np.float64).reshape(-1, 2)
    if len(pred) == 0:
        return {
            "n_icp": 0,
            "rmse_x_cm": float("nan"),
            "rmse_y_cm": float("nan"),
            "rmse_2d_cm": float("nan"),
            "mae_2d_cm": float("nan"),
            "median_2d_cm": float("nan"),
            "p95_2d_cm": float("nan"),
            "e_max_cm": float("nan"),
            "mean_iou": float("nan"),
            "aliasing_rate_pct": float("nan"),
        }

    diff_cm = (pred - gt) * 100.0
    err_2d_cm = np.linalg.norm(diff_cm, axis=1)

    metrics = {
        "n_icp": int(len(pred)),
        "rmse_x_cm": float(np.sqrt(np.mean(diff_cm[:, 0] ** 2))),
        "rmse_y_cm": float(np.sqrt(np.mean(diff_cm[:, 1] ** 2))),
        "rmse_2d_cm": float(np.sqrt(np.mean(err_2d_cm**2))),
        "mae_2d_cm": float(np.mean(err_2d_cm)),
        "median_2d_cm": float(np.median(err_2d_cm)),
        "p95_2d_cm": float(np.percentile(err_2d_cm, 95)),
        "e_max_cm": float(np.max(err_2d_cm)),
        "aliasing_rate_pct": float(np.mean(err_2d_cm >= 52.4) * 100.0),
    }

    if pred_corners_utm is not None and gt_corners_utm is not None and len(pred_corners_utm) == len(gt_corners_utm):
        ious = [
            compute_skew_iou(pred_corners_utm[i], gt_corners_utm[i])
            for i in range(len(pred_corners_utm))
        ]
        metrics["mean_iou"] = float(np.mean(ious)) if ious else float("nan")
    else:
        metrics["mean_iou"] = float("nan")

    return metrics
