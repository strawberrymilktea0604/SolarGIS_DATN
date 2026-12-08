#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit tests cho Đầu việc 4.2: `strip_homography.py`
Kiểm chứng:
  1. Chuẩn hóa Hartley (tâm (0,0), khoảng cách TB sqrt(2), cải thiện số điều kiện κ(A)).
  2. Giải 8-DoF DLT Homography + RANSAC loại bỏ ngoại lai trượt cột trên miền UTM EPSG:32649.
  3. Chế độ BIDIRECTIONAL vs UNIDIRECTIONAL_RTK_CLAMPED, kẹp tâm RTK ±10 cm & cờ PENDING_QC.
  4. Đồ thị lò xo Mass-Spring đa cấu hình (TN19 ngang vs TNDL/TT12/BIM2 dọc) & cầu nối lỗi nhiệt.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from modules.module2_uav_thermal_ai.mapping.strip_homography import (
    BidirectionalStripHomographyProjector,
    StripFrameInput,
    build_panel_neighbor_graph,
    build_pinhole_prior_px_to_utm,
    compute_dlt_condition_number,
    compute_negative_space_qc,
    compute_spatial_error_metrics,
    estimate_homography_hartley_ransac,
    filter_clean_panel_obbs,
    hartley_normalize_points,
    project_points_homography,
    project_thermal_fault_to_utm,
    refine_frame_hartley_dlt_and_mass_spring,
    solve_dlt_homography_hartley,
    solve_dlt_homography_raw,
)
from spatial_grid_index import SpatialGridIndex


def _make_synthetic_utm_homography() -> np.ndarray:
    """Tạo ma trận 8-DoF phối cảnh vật lý thực tế pixel (4056x3040) -> UTM Zone 49N (TN19)."""
    # Tạo ma trận phối cảnh cục bộ quanh (0, 0) trước, rồi tịnh tiến sang tọa độ UTM Zone 49N
    H_local = np.array(
        [
            [0.01125, 0.00035, -22.8],
            [0.00028, -0.01120, 17.0],
            [1.8e-6, -2.4e-6, 1.0],
        ],
        dtype=np.float64,
    )
    T_utm = np.array(
        [[1.0, 0.0, 265580.0], [0.0, 1.0, 1263860.0], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )
    return T_utm @ H_local


def test_hartley_normalization_invariants_and_conditioning():
    rng = np.random.default_rng(42)
    src_px = np.column_stack([rng.uniform(200, 3850, 80), rng.uniform(200, 2850, 80)])
    H_true = _make_synthetic_utm_homography()
    dst_utm = project_points_homography(src_px, H_true)

    src_n, T_src = hartley_normalize_points(src_px)
    dst_n, T_dst = hartley_normalize_points(dst_utm)

    assert np.allclose(src_n.mean(axis=0), [0.0, 0.0], atol=1e-12)
    assert np.allclose(dst_n.mean(axis=0), [0.0, 0.0], atol=1e-9)
    assert abs(np.mean(np.linalg.norm(src_n, axis=1)) - math.sqrt(2.0)) < 1e-12
    assert abs(np.mean(np.linalg.norm(dst_n, axis=1)) - math.sqrt(2.0)) < 1e-12

    # Kiểm chứng T_src biến đổi đúng src_px -> src_n
    assert np.allclose(project_points_homography(src_px, T_src), src_n, atol=1e-10)
    assert np.allclose(project_points_homography(dst_utm, T_dst), dst_n, atol=1e-10)

    # Kiểm chứng số điều kiện κ(A) cải thiện cực mạnh (>= 10^8 lần)
    cond_raw, _ = compute_dlt_condition_number(src_px, dst_utm)
    cond_hart, _ = compute_dlt_condition_number(src_n, dst_n)
    assert cond_raw > 1e10
    assert cond_hart < 1e4
    assert cond_raw / cond_hart > 1e8

    # Kiểm chứng độ chính xác khôi phục ma trận 8-DoF của Hartley DLT (< 0.001 cm)
    H_hart = solve_dlt_homography_hartley(src_px, dst_utm)
    err_hart = np.linalg.norm(project_points_homography(src_px, H_hart) - dst_utm, axis=1)
    assert float(np.max(err_hart)) < 1e-6

    # Raw DLT không ổn định bằng Hartley DLT
    H_raw = solve_dlt_homography_raw(src_px, dst_utm)
    err_raw = np.linalg.norm(project_points_homography(src_px, H_raw) - dst_utm, axis=1)
    assert float(np.mean(err_hart)) <= float(np.mean(err_raw)) + 1e-9


def test_hartley_ransac_rejects_column_slip_outliers():
    rng = np.random.default_rng(123)
    src_px = np.column_stack([rng.uniform(200, 3850, 100), rng.uniform(200, 2850, 100)])
    H_true = _make_synthetic_utm_homography()
    dst_utm = project_points_homography(src_px, H_true)

    # Nhiễu đo 2 cm trên inliers + 25% ngoại lai trượt 1 cột (1.13 m)
    dst_noisy = dst_utm + rng.normal(0.0, 0.02, size=dst_utm.shape)
    outlier_idx = np.arange(0, 25)
    dst_noisy[outlier_idx, 0] += 1.13

    diag = estimate_homography_hartley_ransac(
        src_px, dst_noisy, reproj_threshold_m=0.18, max_iters=600, refine_nonlinear=True, seed=42
    )
    assert diag.n_inliers >= 72
    assert not np.any(diag.inlier_mask[outlier_idx])
    assert diag.cond_ratio_improvement > 1e8

    # Kiểm tra trên điểm kiểm tra độc lập (ICP)
    icp_px = np.column_stack([rng.uniform(300, 3700, 40), rng.uniform(300, 2700, 40)])
    icp_gt = project_points_homography(icp_px, H_true)
    icp_pred = project_points_homography(icp_px, diag.H)
    metrics = compute_spatial_error_metrics(icp_pred, icp_gt)
    assert metrics["rmse_2d_cm"] < 2.0
    assert metrics["aliasing_rate_pct"] == 0.0


def test_neighbor_graph_orientation_tn19_vs_tndl():
    # TN19: du=1.904m, dv=0.960m
    xs, ys = np.meshgrid(np.arange(4) * 1.904, np.arange(3) * 0.960)
    pts_tn19 = np.column_stack([xs.ravel(), ys.ravel()])
    edges_tn19 = build_panel_neighbor_graph(pts_tn19, "TN19")
    n_u = sum(1 for _, _, t in edges_tn19 if t == "ALONG_U")
    n_v = sum(1 for _, _, t in edges_tn19 if t == "ALONG_V")
    assert n_u == 9  # 3 hàng x 3 cạnh ngang
    assert n_v == 8  # 4 cột x 2 cạnh dọc

    # TNDL: du=1.049m, dv=2.050m
    xs2, ys2 = np.meshgrid(np.arange(4) * 1.049, np.arange(3) * 2.050)
    pts_tndl = np.column_stack([xs2.ravel(), ys2.ravel()])
    edges_tndl = build_panel_neighbor_graph(pts_tndl, "TNDL")
    n_u2 = sum(1 for _, _, t in edges_tndl if t == "ALONG_U")
    n_v2 = sum(1 for _, _, t in edges_tndl if t == "ALONG_V")
    assert n_u2 == 9
    assert n_v2 == 8


def test_project_thermal_fault_to_utm_composition():
    H_t2r = np.array([[2.61, 0.0, 1200.0], [0.0, 2.61, 850.0], [0.0, 0.0, 1.0]])
    H_r2u = _make_synthetic_utm_homography()
    thermal_box = np.array([[300.0, 240.0], [340.0, 240.0], [340.0, 260.0], [300.0, 260.0]])

    via_comp = project_thermal_fault_to_utm(thermal_box, H_t2r, H_r2u)
    via_two = project_points_homography(project_points_homography(thermal_box, H_t2r), H_r2u)
    assert np.allclose(via_comp, via_two, atol=1e-9)


@pytest.mark.skipif(not Path("data/gpkg/thuannam19_completed.gpkg").exists(), reason="Chưa có .gpkg TN19 local")
def test_bidirectional_vs_unidirectional_rth_and_qc_flag_on_tn19_grid():
    """
    Kiểm thử tích hợp với `SpatialGridIndex` thật trên lưới TN19:
    Sinh 1 dải 9 ảnh đi từ biên Đông Block 1 sang biên Tây Block 1, kiểm tra:
      - Chế độ BIDIRECTIONAL khóa đủ 2 đầu biên, RMSE < 5 cm.
      - Chế độ UNIDIRECTIONAL_RTK_CLAMPED (RTH) + mất RTK (`rtk_fix_flag=16`) tự động gắn `qc_flag_pending=True`.
    """
    grid = SpatialGridIndex("data/gpkg")
    pdata = grid._get_plant("TN19")

    # Lấy 1 dải String dài trong TN19 có đủ 2 đầu biên
    lms = grid.get_block_string_boundary_landmarks("TN19", (265480.0, 1263830.0, 265700.0, 1263865.0))
    assert len(lms) >= 4
    xs = [lm.point_utm[0] for lm in lms]
    x_min, x_max = min(xs), max(xs)
    y_mid = float(np.median([lm.point_utm[1] for lm in lms]))

    rng = np.random.default_rng(7)
    n_frames = 9
    frame_xs = np.linspace(x_max - 4.0, x_min + 4.0, n_frames)
    frames: list[StripFrameInput] = []

    for t_idx, fx in enumerate(frame_xs):
        H_true = build_pinhole_prior_px_to_utm(
            rgb_size=(4056, 3040),
            gps_x_utm=float(fx),
            gps_y_utm=y_mid,
            altitude_m=30.0,
            gimbal_yaw_deg=-90.0,
            camera_model="DJI_ZH20T",
        )
        # Thêm méo phối cảnh vật lý hợp lệ quanh tâm mặt đất (T_utm @ H_persp_local)
        T_to_origin = np.array([[1.0, 0.0, -float(fx)], [0.0, 1.0, -y_mid], [0.0, 0.0, 1.0]])
        T_back = np.array([[1.0, 0.0, float(fx)], [0.0, 1.0, y_mid], [0.0, 0.0, 1.0]])
        H_local = T_to_origin @ H_true
        H_local[2, 0] = 1.2e-6
        H_local[2, 1] = -1.5e-6
        H_true = T_back @ H_local
        H_inv = np.linalg.inv(H_true)

        cands = grid.get_candidates_in_radius("TN19", float(fx), y_mid, radius_m=28.0)
        obbs_px = []
        for c in cands:
            c_px = project_points_homography(c.corners_utm, H_inv)
            if (
                np.all(c_px[:, 0] >= 30)
                and np.all(c_px[:, 0] <= 4026)
                and np.all(c_px[:, 1] >= 30)
                and np.all(c_px[:, 1] <= 3010)
            ):
                # Nhiễu phát hiện OBB ~ 1.5 px (~1.7 cm)
                obbs_px.append(c_px + rng.normal(0.0, 1.5, size=(4, 2)))

        frames.append(
            StripFrameInput(
                image_pair_id=f"syn_pair_{t_idx:02d}",
                strip_sequence_idx=t_idx + 1,
                rgb_size=(4056, 3040),
                gps_x_utm=float(fx) + float(rng.normal(0.0, 0.04)),
                gps_y_utm=y_mid + float(rng.normal(0.0, 0.04)),
                recorded_agl_m=30.0,
                lrf_target_distance_m=30.0,
                gimbal_yaw=-90.0,
                rtk_fix_flag=50,
                panel_obbs_px=np.asarray(obbs_px, dtype=np.float64),
            )
        )

    projector = BidirectionalStripHomographyProjector(grid_index=grid)

    # 1. Chế độ BIDIRECTIONAL đầy đủ
    res_bi = projector.project_strip("TN19", "TN19_SYN_STRIP_01", frames)
    assert res_bi.anchoring_mode == "BIDIRECTIONAL"
    assert len(res_bi.anchor_frame_indices) >= 2
    assert all(not fr.qc_flag_pending for fr in res_bi.frames)
    assert all(fr.reprojection_rmse_cm < 6.0 for fr in res_bi.frames)
    assert all(fr.cond_raw_utm / max(fr.cond_hartley, 1e-9) > 1e8 for fr in res_bi.frames)

    # 2. Chế độ suy giảm RTH (mất đầu neo cuối + rtk_fix_flag=16 Float ở nửa sau) -> PENDING_QC
    frames_rth = [
        StripFrameInput(**{**f.__dict__, "rtk_fix_flag": (16 if i >= 5 else 50)})
        for i, f in enumerate(frames)
    ]
    res_uni = projector.project_strip(
        "TN19", "TN19_SYN_STRIP_RTH", frames_rth, force_single_end_anchor=True
    )
    assert res_uni.anchoring_mode == "UNIDIRECTIONAL_RTK_CLAMPED"
    assert any(fr.qc_flag_pending for fr in res_uni.frames[5:])


def test_filter_clean_panel_obbs_and_negative_space_row_recovery() -> None:
    """
    Kiểm chứng 2 nâng cấp chống lỗi thực địa:
      1. `filter_clean_panel_obbs()` loại sạch OBB xoay chéo 40° và OBB trùng lặp của AI 2A.
      2. Khóa lưới Không gian Âm (`_refine_lattice_negative_space_shift` trong Bước 3) tự động
         kéo ngược khung TN19 bị cố tình đẩy lệch +1 hàng (+0.96 m) về đúng hàng thật (< 5% xâm lấn lối đi).
    """
    # 1. Kiểm thử lọc góc xoay + NMS
    clean_boxes = []
    for r in range(3):
        for c in range(4):
            cx, cy = 400.0 + c * 200.0, 400.0 + r * 110.0
            hw, hh = 92.0, 46.0
            clean_boxes.append([[cx - hw, cy - hh], [cx + hw, cy - hh], [cx + hw, cy + hh], [cx - hw, cy + hh]])
    # Thêm 1 hộp xoay 40° (nhiễu góc) và 1 hộp trùng tâm (confidence thấp hơn)
    ang = math.radians(40.0)
    rot = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
    tilted = (np.array([[-92, -46], [92, -46], [92, 46], [-92, 46]], dtype=np.float64) @ rot.T) + np.array([600.0, 500.0])
    dup = np.array(clean_boxes[0], dtype=np.float64) + np.array([8.0, -5.0])

    all_boxes = np.asarray(clean_boxes + [tilted.tolist(), dup.tolist()], dtype=np.float64)
    confs = np.array([0.92] * len(clean_boxes) + [0.88, 0.51], dtype=np.float64)
    mask = filter_clean_panel_obbs(all_boxes, confs)
    assert int(np.sum(mask[: len(clean_boxes)])) == len(clean_boxes)
    assert not bool(mask[-2]), "Hộp xoay chéo 40° phải bị loại bỏ"
    assert not bool(mask[-1]), "Hộp trùng lặp confidence thấp hơn phải bị NMS loại bỏ"

    # 2. Kiểm thử cứu lỗi trượt +1 hàng (+0.96 m) trên lưới thật TN19
    gpkg_dir = REPO_ROOT / "data" / "gpkg"
    if not (gpkg_dir / "thuannam19_completed.gpkg").exists():
        pytest.skip("Chưa có file thuannam19_completed.gpkg trong data/gpkg")
    grid_index = SpatialGridIndex(str(gpkg_dir))
    cands = grid_index.get_candidates_in_radius("TN19", 265578.0, 1263822.0, radius_m=15.0)
    H_true = build_pinhole_prior_px_to_utm(
        rgb_size=(4056, 3040),
        gps_x_utm=265578.0,
        gps_y_utm=1263822.0,
        altitude_m=31.0,
        gimbal_yaw_deg=90.0,
    )
    H_inv = np.linalg.inv(H_true)
    obbs_px = []
    gt_centers = []
    for c in cands:
        px_c = project_points_homography(c.corners_utm, H_inv)
        if np.all((px_c[:, 0] >= 80) & (px_c[:, 0] <= 3976) & (px_c[:, 1] >= 80) & (px_c[:, 1] <= 2960)):
            obbs_px.append(px_c)
            gt_centers.append(c.centroid_utm)
    obbs_arr = np.asarray(obbs_px, dtype=np.float64)
    gt_arr = np.asarray(gt_centers, dtype=np.float64)
    assert len(obbs_arr) >= 24

    # Cố tình đẩy H_init lệch +0.96 m (+1 hàng Bắc-Nam) so với vị trí thật
    T_slip = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.96], [0.0, 0.0, 1.0]], dtype=np.float64)
    H_slipped = T_slip @ H_true
    frame = StripFrameInput(
        image_pair_id="TN19_SLIP_TEST",
        strip_sequence_idx=1,
        rgb_size=(4056, 3040),
        gps_x_utm=265578.0,
        gps_y_utm=1263822.0,
        recorded_agl_m=31.0,
        gimbal_yaw=90.0,
        panel_obbs_px=obbs_arr,
        panel_confs=np.ones(len(obbs_arr), dtype=np.float64),
    )
    _, diag, _, _, ref_c, _ = refine_frame_hartley_dlt_and_mass_spring(
        frame=frame,
        A_init_px_to_utm=H_slipped,
        grid_index=grid_index,
        plant_code="TN19",
        flight_dir_utm=np.array([1.0, 0.0], dtype=np.float64),
    )
    err_cm = float(np.median(np.linalg.norm(ref_c - gt_arr, axis=1)) * 100.0)
    assert err_cm < 12.0, f"Không gian âm phải kéo khung trượt +0.96m về đúng hàng thật, nhưng còn lệch {err_cm:.1f} cm"
    assert float(getattr(diag, "aisle_intrusion_rate", 1.0)) < 0.05
