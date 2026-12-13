#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đầu việc 4.2 (Module 2 — Thành viên 2):
Kịch bản Kiểm định Định lượng Toàn diện Thuật toán Chiếu Tọa độ Không gian
8-DoF DLT Homography (Bidirectional Strip Anchoring + 4-DoF/6-DoF Liên khung + Hartley + Mass-Spring)
trên dữ liệu bay UAV thực tế của CẢ 4 NHÀ MÁY NINH THUẬN (`TN19` 31m/35m/42m, `TNDL`, `TT12`, `BIM2`).

Tuân thủ tuyệt đối Kế hoạch phân công Đầu việc 4.2 (Mục 4):
  1. Đánh giá trên tập **Điểm kiểm tra độc lập (30% Independent Check Points - ICPs)** bị loại hoàn toàn
     khỏi quá trình giải `6-DoF Affine` / `8-DoF DLT Homography` trên từng khung ảnh.
  2. Lập bảng so sánh **5 phương pháp**:
     - M1: GPS/RTK thô (`Pinhole EXIF`)
     - M2: 6-DoF Affine (cục bộ sau Bước 2, không có 2 bậc tự do phối cảnh)
     - M3: 8-DoF Homography nối chuỗi đơn hướng (`Unidirectional 8-DoF Chaining`)
     - M4: 8-DoF Homography + Bidirectional Strip Anchoring (`4-DoF/6-DoF + Hartley DLT`)
     - M5: Bidirectional Strip Homography + Mass-Spring (`spatial_grid_index.mass_spring_refine`)
     theo đủ **7 chỉ số sai số thống kê** (RMSE_X, RMSE_Y, RMSE_2D, MAE_2D, Median, P95, e_max)
     cùng Mean IoU và tỷ lệ trượt cột tuần hoàn (Aliasing Rate >= 52.4 cm).
  3. Kiểm toán định lượng **Chuẩn hóa Hartley** (số điều kiện κ(A) Raw UTM vs Hartley & sai số SVD).
  4. Kiểm toán **Chế độ suy giảm an toàn RTH (`UNIDIRECTIONAL_RTK_CLAMPED`)** & cờ `PENDING_QC`.
  5. Xuất toàn bộ bảng `.csv`, `.json` và 04 biểu đồ kiểm chứng vào `docs/report/task4_2_strip_homography/`.

Chạy từ thư mục gốc repo:
    python modules/module2_uav_thermal_ai/mapping/verify_task4_2_strip_homography.py
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon
import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree
from ultralytics import YOLO

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_PKG = REPO_ROOT / "packages" / "spatial_grid_index"
if str(_PKG) not in sys.path:
    sys.path.insert(0, str(_PKG))

from spatial_grid_index import ModuleCandidate, SpatialGridIndex
from spatial_grid_index.index import PLANT_DEFAULT_SPACING

from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import compute_skew_iou, imread_unicode
from modules.module2_uav_thermal_ai.mapping.strip_homography import (
    BidirectionalStripHomographyProjector,
    StripFrameInput,
    _order_obb_corners_to_utm_reference,
    build_pinhole_prior_px_to_utm,
    chain_unidirectional_8dof_strip,
    compute_spatial_error_metrics,
    filter_clean_panel_obbs,
    fit_local_6dof_affine,
    get_effective_altitude_m,
    project_points_homography,
    solve_dlt_homography_raw,
    valid_panel_area_mask,
)

RAW_BASE = REPO_ROOT / "data" / "raw" / "Dataset gốc"
GPKG_DIR = REPO_ROOT / "data" / "gpkg"
WEIGHTS_AI2A = REPO_ROOT / "data" / "artifacts" / "weights" / "module2" / "ai2a_rgb_panel_yolo11s_obb_best.pt"
ARTIFACT_DIR = REPO_ROOT / "data" / "artifacts" / "task4_2_strip_homography"
REPORT_DIR = REPO_ROOT / "docs" / "report" / "task4_2_strip_homography"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"

WGS84_TO_UTM49N = Transformer.from_crs("EPSG:4326", "EPSG:32649", always_xy=True)

# 6 dải bay liên tiếp thực tế trải khắp 4 nhà máy Ninh Thuận + 3 tầng độ cao trên TN19
STRIP_SCENARIOS: List[Dict[str, Any]] = [
    {
        "scenario_id": "TN19_31M",
        "plant_code": "TN19",
        "camera_model": "DJI_ZH20T",
        "altitude_label": "31m",
        "subdir": "Thuận Nam 19/31M T1",
        "strip_rank": 6,  # Dải bay nội khu hoàn toàn trong .gpkg (cách mép Bắc 33.4m, dài ~180m)
        "stride": 2,  # Bước ~9.8m (~73% chồng lấn, ~22 ảnh liên tiếp)
        "ai2a_conf": 0.35,
    },
    {
        "scenario_id": "TN19_35M",
        "plant_code": "TN19",
        "camera_model": "DJI_ZH20T",
        "altitude_label": "35m",
        "subdir": "Thuận Nam 19/35M T1",
        "strip_rank": 6,  # Dải bay nội khu hoàn toàn trong .gpkg (cách mép Bắc 35.2m, dài ~180m)
        "stride": 2,
        "ai2a_conf": 0.35,
    },
    {
        "scenario_id": "TN19_42M",
        "plant_code": "TN19",
        "camera_model": "DJI_ZH20T",
        "altitude_label": "42m",
        "subdir": "Thuận Nam 19/42M T1",
        "strip_rank": 6,  # Dải bay nội khu hoàn toàn trong .gpkg (cách mép Bắc 33.5m, dài ~180m)
        "stride": 2,
        "ai2a_conf": 0.35,
    },
    {
        "scenario_id": "TNDL_34M",
        "plant_code": "TNDL",
        "camera_model": "DJI_ZH20T",
        "altitude_label": "34m",
        "subdir": "Thuận Nam Đức Long/GSD3 T1",
        "strip_rank": 0,  # Dải 310m -> stride 3 -> ~19 ảnh (~70% chồng lấn)
        "stride": 3,
        "ai2a_conf": 0.35,
    },
    {
        "scenario_id": "TT12_39M",
        "plant_code": "TT12",
        "camera_model": "DJI_ZH20T",
        "altitude_label": "39m (LRF 35m)",
        "subdir": "Thiên Tân/GSD1 T1",
        "strip_rank": 0,  # Dải 160m -> stride 2 -> ~15 ảnh
        "stride": 2,
        "ai2a_conf": 0.25,  # Hạ ngưỡng nhẹ cho ĐMT nổi mặt nước như đã chứng minh ở Đầu việc 3.2
    },
    {
        "scenario_id": "BIM2_30M",
        "plant_code": "BIM2",
        "camera_model": "DJI_M2EA",
        "altitude_label": "30m (Non-RTK)",
        "subdir": "BIM2/GSD3 T1",
        "strip_rank": 0,  # Dải 221m -> stride 2 -> ~21 ảnh
        "stride": 2,
        "ai2a_conf": 0.35,
    },
]


def read_dji_xmp_utm(img_path: Path) -> Optional[Dict[str, Any]]:
    raw = img_path.read_bytes()[:65536].decode("latin1", errors="ignore")

    def _tag(name: str) -> Optional[str]:
        m = re.search(rf'drone-dji:{name}="([^"]+)"', raw)
        if m:
            return m.group(1)
        m = re.search(rf"<drone-dji:{name}>([^<]+)</drone-dji:{name}>", raw)
        return m.group(1) if m else None

    lat_s = _tag("GpsLatitude") or _tag("GPSLatitude")
    lon_s = _tag("GpsLongitude") or _tag("GPSLongitude")
    if lat_s is None or lon_s is None:
        return None
    x_utm, y_utm = WGS84_TO_UTM49N.transform(float(lon_s), float(lat_s))
    alt_s = _tag("RelativeAltitude")
    lrf_s = _tag("LRFTargetDistance")
    yaw_s = _tag("GimbalYawDegree")
    pitch_s = _tag("GimbalPitchDegree")
    roll_s = _tag("GimbalRollDegree")
    rtk_s = _tag("RtkFlag")
    dewarp_s = _tag("DewarpFlag")

    return {
        "rgb_path": str(img_path),
        "filename": img_path.name,
        "gps_x_utm": float(x_utm),
        "gps_y_utm": float(y_utm),
        "recorded_agl_m": float(alt_s) if alt_s is not None else 32.0,
        "lrf_target_distance_m": float(lrf_s) if lrf_s is not None else None,
        "gimbal_yaw": float(yaw_s) if yaw_s is not None else 0.0,
        "gimbal_pitch": float(pitch_s) if pitch_s is not None else -90.0,
        "gimbal_roll": float(roll_s) if roll_s is not None else 0.0,
        "rtk_fix_flag": int(rtk_s) if rtk_s is not None else 0,
        "dewarp_applied_in_camera": (int(dewarp_s) == 1) if dewarp_s is not None else True,
    }


def _segment_straight_strips(metas: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    strips: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for m in metas:
        if not cur:
            cur = [m]
            continue
        prev = cur[-1]
        d = math.hypot(m["gps_x_utm"] - prev["gps_x_utm"], m["gps_y_utm"] - prev["gps_y_utm"])
        dyaw = abs(m["gimbal_yaw"] - prev["gimbal_yaw"])
        dyaw = min(dyaw, 360.0 - dyaw)
        if d > 25.0 or dyaw > 15.0:
            strips.append(cur)
            cur = [m]
        else:
            cur.append(m)
    if cur:
        strips.append(cur)
    return strips


def select_real_strip_images(
    folder: Path,
    plant_bounds: Tuple[float, float, float, float],
    strip_rank: int = 0,
    stride: int = 2,
) -> List[Dict[str, Any]]:
    """Phân đoạn các dải bay thẳng liên tiếp từ thư mục ảnh gốc `_W.JPG` và chọn dải chuẩn."""
    metas = [
        m
        for p in sorted(folder.glob("*_W.JPG"))
        if (m := read_dji_xmp_utm(p)) is not None and m["gimbal_pitch"] <= -80.0
    ]
    strips = _segment_straight_strips(metas)

    minx, miny, maxx, maxy = plant_bounds
    good_strips = [
        s
        for s in strips
        if len(s) >= 15
        and sum(1 for m in s if minx - 10 <= m["gps_x_utm"] <= maxx + 10 and miny - 10 <= m["gps_y_utm"] <= maxy + 10)
        >= 12
    ]
    if not good_strips:
        raise RuntimeError(f"Không tìm thấy dải bay hợp lệ (>=15 ảnh) trong {folder}")

    chosen = good_strips[min(strip_rank, len(good_strips) - 1)]
    idxs = list(range(0, len(chosen), max(1, stride)))
    if idxs[-1] != len(chosen) - 1:
        idxs.append(len(chosen) - 1)
    return [chosen[i] for i in idxs]


def load_or_extract_strip_frames(
    scenario: Dict[str, Any],
    grid_index: SpatialGridIndex,
    model: Optional[YOLO],
) -> Tuple[List[StripFrameInput], Optional[YOLO]]:
    """Nạp bộ phát hiện AI 2A từ cache cục bộ hoặc chạy suy luận AI 2A và lưu cache."""
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = ARTIFACT_DIR / f"cache_{scenario['scenario_id']}.json"

    if cache_path.exists():
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        frames: List[StripFrameInput] = []
        seq_clean = 0
        for item in payload["frames"]:
            if float(item["gimbal_pitch"]) > -80.0:
                continue
            seq_clean += 1
            frames.append(
                StripFrameInput(
                    image_pair_id=item["image_pair_id"],
                    strip_sequence_idx=seq_clean,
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
                    camera_model=scenario["camera_model"],
                    rgb_path=item["rgb_path"],
                )
            )
        return frames, model

    if model is None:
        print(f"[INFO] Nạp trọng số AI 2A: {WEIGHTS_AI2A.name} ...")
        model = YOLO(str(WEIGHTS_AI2A))

    pdata = grid_index._get_plant(scenario["plant_code"])
    all_pts = np.array([c.centroid_utm for c in pdata.candidates], dtype=np.float64)
    bounds = (
        float(all_pts[:, 0].min()),
        float(all_pts[:, 1].min()),
        float(all_pts[:, 0].max()),
        float(all_pts[:, 1].max()),
    )

    raw_items = select_real_strip_images(
        folder=RAW_BASE / scenario["subdir"],
        plant_bounds=bounds,
        strip_rank=int(scenario["strip_rank"]),
        stride=int(scenario["stride"]),
    )

    print(
        f"[AI 2A] Đang suy luận {len(raw_items)} ảnh dải bay {scenario['scenario_id']} "
        f"({scenario['subdir']}) ...",
        flush=True,
    )
    frames = []
    cache_items = []
    for seq_i, meta in enumerate(raw_items, start=1):
        img = imread_unicode(meta["rgb_path"])
        h_im, w_im = img.shape[:2]
        res = model.predict(
            img,
            imgsz=1024,
            conf=float(scenario["ai2a_conf"]),
            max_det=1000,
            verbose=False,
        )[0]
        if res.obb is not None and len(res.obb) > 0:
            obbs = res.obb.xyxyxyxy.cpu().numpy().astype(np.float64)
            confs = res.obb.conf.cpu().numpy().astype(np.float64)
        else:
            obbs = np.empty((0, 4, 2), dtype=np.float64)
            confs = np.empty((0,), dtype=np.float64)

        pair_id = f"{scenario['scenario_id']}_{seq_i:03d}_{meta['filename']}"
        f_in = StripFrameInput(
            image_pair_id=pair_id,
            strip_sequence_idx=seq_i,
            rgb_size=(w_im, h_im),
            gps_x_utm=meta["gps_x_utm"],
            gps_y_utm=meta["gps_y_utm"],
            recorded_agl_m=meta["recorded_agl_m"],
            gimbal_yaw=meta["gimbal_yaw"],
            gimbal_pitch=meta["gimbal_pitch"],
            gimbal_roll=meta["gimbal_roll"],
            lrf_target_distance_m=meta["lrf_target_distance_m"],
            rtk_fix_flag=meta["rtk_fix_flag"],
            dewarp_applied_in_camera=meta["dewarp_applied_in_camera"],
            panel_obbs_px=obbs,
            panel_confs=confs,
            camera_model=scenario["camera_model"],
            rgb_path=meta["rgb_path"],
        )
        frames.append(f_in)
        cache_items.append(
            {
                "image_pair_id": pair_id,
                "strip_sequence_idx": seq_i,
                "rgb_size": [w_im, h_im],
                "gps_x_utm": meta["gps_x_utm"],
                "gps_y_utm": meta["gps_y_utm"],
                "recorded_agl_m": meta["recorded_agl_m"],
                "gimbal_yaw": meta["gimbal_yaw"],
                "gimbal_pitch": meta["gimbal_pitch"],
                "gimbal_roll": meta["gimbal_roll"],
                "lrf_target_distance_m": meta["lrf_target_distance_m"],
                "rtk_fix_flag": meta["rtk_fix_flag"],
                "dewarp_applied_in_camera": meta["dewarp_applied_in_camera"],
                "panel_obbs_px": np.round(obbs, 2).tolist(),
                "panel_confs": np.round(confs, 4).tolist(),
                "rgb_path": meta["rgb_path"],
            }
        )

    cache_path.write_text(
        json.dumps({"scenario": scenario, "frames": cache_items}, ensure_ascii=False),
        encoding="utf-8",
    )
    return frames, model


def _verify_frame_candidates(
    frame: StripFrameInput,
    r_fr: Any,
    grid_index: SpatialGridIndex,
    plant_code: str,
    strict_r: float,
) -> List[Tuple[int, ModuleCandidate, float]]:
    n = len(frame.panel_obbs_px)
    proj_c = r_fr.projected_panel_centers_utm
    proj_b = r_fr.projected_panel_corners_utm
    w, h = frame.rgb_size
    margin_x, margin_y = 0.04 * w, 0.04 * h
    centers_px = frame.panel_obbs_px.mean(axis=1) if n > 0 else np.empty((0, 2))
    area_ok = filter_clean_panel_obbs(frame.panel_obbs_px, frame.panel_confs)

    verified_by_mod: Dict[str, Tuple[int, ModuleCandidate, float]] = {}
    for i in range(n):
        in_margin = margin_x <= centers_px[i, 0] <= w - margin_x and margin_y <= centers_px[i, 1] <= h - margin_y
        if not (area_ok[i] and in_margin):
            continue
        xu, yu = float(proj_c[i, 0]), float(proj_c[i, 1])
        cands = grid_index.get_candidates_in_radius(plant_code, xu, yu, radius_m=strict_r)
        if not cands:
            continue
        best_c = min(cands, key=lambda c, x0=xu, y0=yu: math.hypot(c.centroid_utm[0] - x0, c.centroid_utm[1] - y0))
        dist = math.hypot(best_c.centroid_utm[0] - xu, best_c.centroid_utm[1] - yu)
        if dist > strict_r or compute_skew_iou(proj_b[i], best_c.corners_utm) < 0.55:
            continue
        prev = verified_by_mod.get(best_c.module_id)
        if prev is None or dist < prev[2]:
            verified_by_mod[best_c.module_id] = (i, best_c, dist)
    return sorted(verified_by_mod.values(), key=lambda x: x[0])


def build_verified_icp_ground_truth(
    frames: Sequence[StripFrameInput],
    ref_result_frames: Sequence[Any],
    grid_index: SpatialGridIndex,
    plant_code: str,
    icp_fraction: float = 0.30,
    seed: int = 42,
) -> Tuple[List[np.ndarray], List[Dict[int, ModuleCandidate]]]:
    """
    Thiết lập tập Ground Truth 1-đối-1 đã hậu kiểm (IoU >= 0.55 và sai số tâm < 0.32m)
    cho từng khung ảnh và tách ngẫu nhiên cố định (seed=42):
      - 70% Control Points (dùng cho giải Affine / Hartley 8-DoF DLT)
      - 30% Independent Check Points (ICPs) — CÁCH LY TUYỆT ĐỐI khỏi bước khớp ma trận!
    """
    rng = np.random.default_rng(seed)
    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    strict_r = min(0.35, 0.40 * min(du, dv))

    control_masks: List[np.ndarray] = []
    icp_gt_maps: List[Dict[int, ModuleCandidate]] = []

    for frame, r_fr in zip(frames, ref_result_frames):
        n = len(frame.panel_obbs_px)
        verified_items = _verify_frame_candidates(frame, r_fr, grid_index, plant_code, strict_r)
        n_ver = len(verified_items)
        ctrl_mask = np.ones(n, dtype=bool)
        icp_map: Dict[int, ModuleCandidate] = {}

        if n_ver >= 10:
            perm = rng.permutation(n_ver)
            n_icp = max(3, int(round(n_ver * icp_fraction)))
            icp_sel = set(perm[:n_icp].tolist())
            for pos, (det_i, cand, _) in enumerate(verified_items):
                if pos in icp_sel:
                    ctrl_mask[det_i] = False
                    icp_map[det_i] = cand

        control_masks.append(ctrl_mask)
        icp_gt_maps.append(icp_map)

    return control_masks, icp_gt_maps


def _fit_m2_and_raw_dlt_for_frame(
    frame: StripFrameInput,
    fr_bi: Any,
    ctrl_mask: np.ndarray,
    centers_px: np.ndarray,
    grid_index: SpatialGridIndex,
    plant_code: str,
    r_ctrl: float,
) -> Tuple[np.ndarray, np.ndarray]:
    init_c = project_points_homography(centers_px, fr_bi.initial_affine_px_to_utm)
    clean_m = fr_bi.clean_panel_mask if fr_bi.clean_panel_mask is not None else np.ones(len(centers_px), dtype=bool)
    best_ctrl_by_mod: Dict[str, Tuple[int, ModuleCandidate, float]] = {}
    for ci in np.nonzero(ctrl_mask & clean_m)[0]:
        xu, yu = float(init_c[ci, 0]), float(init_c[ci, 1])
        cands = grid_index.get_candidates_in_radius(plant_code, xu, yu, radius_m=r_ctrl)
        if not cands:
            continue
        bc = min(cands, key=lambda c, x0=xu, y0=yu: math.hypot(c.centroid_utm[0] - x0, c.centroid_utm[1] - y0))
        dist = math.hypot(bc.centroid_utm[0] - xu, bc.centroid_utm[1] - yu)
        if bc.module_id not in best_ctrl_by_mod or dist < best_ctrl_by_mod[bc.module_id][2]:
            best_ctrl_by_mod[bc.module_id] = (int(ci), bc, dist)

    src_ctrl = [centers_px[ci] for ci, _, _ in best_ctrl_by_mod.values()]
    dst_ctrl = [np.asarray(bc.centroid_utm, dtype=np.float64) for _, bc, _ in best_ctrl_by_mod.values()]
    if len(src_ctrl) < 6:
        return fr_bi.initial_affine_px_to_utm.copy(), fr_bi.initial_affine_px_to_utm.copy()

    src_arr = np.asarray(src_ctrl, dtype=np.float64)
    dst_arr = np.asarray(dst_ctrl, dtype=np.float64)
    h_m2 = fit_local_6dof_affine(src_arr, dst_arr, ransac_reproj_threshold_m=0.22)
    c_im_chk = np.array([[frame.rgb_size[0] / 2.0, frame.rgb_size[1] / 2.0]], dtype=np.float64)
    if float(np.linalg.norm(project_points_homography(c_im_chk, h_m2)[0] - project_points_homography(c_im_chk, fr_bi.initial_affine_px_to_utm)[0])) > 4.0:
        h_m2 = fr_bi.initial_affine_px_to_utm.copy()
    return h_m2, solve_dlt_homography_raw(src_arr, dst_arr)


def _evaluate_frame_icps(
    t: int,
    frame: StripFrameInput,
    fr_bi: Any,
    fr_6if: Any,
    fr_uni: Any,
    h_m3: np.ndarray,
    ctrl_mask: np.ndarray,
    icp_map: Dict[int, ModuleCandidate],
    grid_index: SpatialGridIndex,
    plant_code: str,
    strip_med_lrf: Optional[float],
    r_ctrl: float,
) -> Tuple[np.ndarray, np.ndarray, Dict[str, Tuple[np.ndarray, np.ndarray]], Dict[str, Any]]:
    from shapely.geometry import Polygon as ShapelyPoly

    icp_det_idxs = sorted(icp_map.keys())
    obbs = frame.panel_obbs_px
    centers_px = obbs.mean(axis=1)

    h_m1_alt = get_effective_altitude_m(frame.recorded_agl_m, frame.lrf_target_distance_m, strip_med_lrf)
    h_m1 = build_pinhole_prior_px_to_utm(
        rgb_size=frame.rgb_size,
        gps_x_utm=frame.gps_x_utm,
        gps_y_utm=frame.gps_y_utm,
        altitude_m=h_m1_alt,
        gimbal_yaw_deg=frame.gimbal_yaw,
        camera_model=frame.camera_model,
        dewarp_params=frame.dewarp_params,
    )
    h_m2, h_raw_dlt = _fit_m2_and_raw_dlt_for_frame(
        frame, fr_bi, ctrl_mask, centers_px, grid_index, plant_code, r_ctrl
    )

    icp_c_px = centers_px[icp_det_idxs]
    icp_b_px = obbs[icp_det_idxs]
    gt_c = np.array([icp_map[i].centroid_utm for i in icp_det_idxs], dtype=np.float64)
    gt_b = np.array([icp_map[i].corners_utm for i in icp_det_idxs], dtype=np.float64)

    frame_preds = {
        "M1_GPS_RTK_Raw": (project_points_homography(icp_c_px, h_m1), project_points_homography(icp_b_px, h_m1)),
        "M2_6DoF_Affine": (project_points_homography(icp_c_px, h_m2), project_points_homography(icp_b_px, h_m2)),
        "M3_Unidir_8DoF_Chain": (project_points_homography(icp_c_px, h_m3), project_points_homography(icp_b_px, h_m3)),
        "M4_Bidir_Hartley_8DoF": (
            fr_bi.projected_panel_centers_utm[icp_det_idxs],
            fr_bi.projected_panel_corners_utm[icp_det_idxs],
        ),
        "M5_Bidir_Hartley_MassSpring": (
            fr_bi.refined_panel_centers_utm[icp_det_idxs],
            fr_bi.refined_panel_corners_utm[icp_det_idxs],
        ),
        "Aux_Step2_OpenLoop_4DoF": (
            project_points_homography(icp_c_px, fr_bi.initial_affine_px_to_utm),
            project_points_homography(icp_b_px, fr_bi.initial_affine_px_to_utm),
        ),
        "Aux_Step2_OpenLoop_6DoF": (
            project_points_homography(icp_c_px, fr_6if.initial_affine_px_to_utm),
            project_points_homography(icp_b_px, fr_6if.initial_affine_px_to_utm),
        ),
        "Aux_Raw_SVD_DLT_NoHartley": (
            project_points_homography(icp_c_px, h_raw_dlt),
            project_points_homography(icp_b_px, h_raw_dlt),
        ),
        "Aux_Unidir_RTH_Clamped": (
            fr_uni.refined_panel_centers_utm[icp_det_idxs],
            fr_uni.refined_panel_corners_utm[icp_det_idxs],
        ),
    }

    def _rmse(p: np.ndarray) -> float:
        return float(np.sqrt(np.mean(np.sum(((p - gt_c) * 100.0) ** 2, axis=1))))

    w_im, h_im = float(frame.rgb_size[0]), float(frame.rgb_size[1])
    quad_px = np.array([[0.25 * w_im, 0.25 * h_im], [0.75 * w_im, 0.25 * h_im], [0.75 * w_im, 0.75 * h_im], [0.25 * w_im, 0.75 * h_im]])
    area_m3 = ShapelyPoly(project_points_homography(quad_px, h_m3)).area
    area_m4 = max(ShapelyPoly(project_points_homography(quad_px, fr_bi.homography_px_to_utm)).area, 1e-6)
    scale_ratio_m3 = math.sqrt(max(area_m3, 0.0) / area_m4)

    trace_row = {
        "frame_idx": t,
        "strip_sequence_idx": frame.strip_sequence_idx,
        "is_anchor": fr_bi.is_boundary_anchor,
        "n_landmarks": fr_bi.n_boundary_landmarks_matched,
        "n_icp": len(icp_det_idxs),
        "rmse_m1_cm": round(_rmse(frame_preds["M1_GPS_RTK_Raw"][0]), 3),
        "rmse_m2_cm": round(_rmse(frame_preds["M2_6DoF_Affine"][0]), 3),
        "rmse_m3_cm": round(_rmse(frame_preds["M3_Unidir_8DoF_Chain"][0]), 3),
        "rmse_m4_cm": round(_rmse(frame_preds["M4_Bidir_Hartley_8DoF"][0]), 3),
        "rmse_m5_cm": round(_rmse(frame_preds["M5_Bidir_Hartley_MassSpring"][0]), 3),
        "rmse_step2_4dof_cm": round(_rmse(frame_preds["Aux_Step2_OpenLoop_4DoF"][0]), 3),
        "rmse_step2_6dof_cm": round(_rmse(frame_preds["Aux_Step2_OpenLoop_6DoF"][0]), 3),
        "scale_ratio_m3": round(scale_ratio_m3, 4),
        "cond_raw": fr_bi.cond_raw_utm,
        "cond_hartley": fr_bi.cond_hartley,
        "uni_qc_pending": fr_uni.qc_flag_pending,
        "uni_drift_m": fr_uni.accumulated_drift_m,
    }
    return gt_c, gt_b, frame_preds, trace_row


def _build_mid_vis_payload(
    frames: Sequence[StripFrameInput],
    res_bi_frames: Sequence[Any],
    hs_m3_chain: Sequence[np.ndarray],
    strip_med_lrf: Optional[float],
) -> Dict[str, Any]:
    mid_idx = len(frames) // 2
    mid_frame = frames[mid_idx]
    mid_bi = res_bi_frames[mid_idx]
    h_m1_mid_alt = get_effective_altitude_m(mid_frame.recorded_agl_m, mid_frame.lrf_target_distance_m, strip_med_lrf)
    h_m1_mid = build_pinhole_prior_px_to_utm(
        mid_frame.rgb_size,
        mid_frame.gps_x_utm,
        mid_frame.gps_y_utm,
        h_m1_mid_alt,
        mid_frame.gimbal_yaw,
        mid_frame.camera_model,
    )
    mid_clean = (
        mid_bi.clean_panel_mask
        if mid_bi.clean_panel_mask is not None
        else filter_clean_panel_obbs(mid_frame.panel_obbs_px, mid_frame.panel_confs)
    )
    center_utm = (
        (
            float(mid_bi.refined_panel_centers_utm[mid_clean, 0].mean()),
            float(mid_bi.refined_panel_centers_utm[mid_clean, 1].mean()),
        )
        if int(np.sum(mid_clean)) > 0
        else (mid_frame.gps_x_utm, mid_frame.gps_y_utm)
    )
    return {
        "frame_idx": mid_idx,
        "filename": Path(mid_frame.rgb_path).name if mid_frame.rgb_path else mid_frame.image_pair_id,
        "m1_boxes": project_points_homography(mid_frame.panel_obbs_px[mid_clean], h_m1_mid),
        "m3_boxes": project_points_homography(mid_frame.panel_obbs_px[mid_clean], hs_m3_chain[mid_idx]),
        "m5_boxes": mid_bi.refined_panel_corners_utm[mid_clean],
        "aisle_intrusion_pct": round(mid_bi.aisle_intrusion_rate * 100.0, 2),
        "neg_shift_uv": mid_bi.negative_space_shift_uv,
        "center_utm": center_utm,
    }


def _aggregate_scenario_icp_results(
    frames: Sequence[StripFrameInput],
    res_bi_frames: Sequence[Any],
    res_6if_frames: Sequence[Any],
    res_uni_frames: Sequence[Any],
    hs_m3_chain: Sequence[np.ndarray],
    control_masks: Sequence[np.ndarray],
    icp_gt_maps: Sequence[Dict[int, ModuleCandidate]],
    grid_index: SpatialGridIndex,
    plant_code: str,
    strip_med_lrf: Optional[float],
    method_keys: Sequence[str],
) -> Tuple[
    Dict[str, List[np.ndarray]],
    Dict[str, List[np.ndarray]],
    List[np.ndarray],
    List[np.ndarray],
    List[Dict[str, Any]],
    List[float],
    List[float],
]:
    preds_c: Dict[str, List[np.ndarray]] = {k: [] for k in method_keys}
    preds_b: Dict[str, List[np.ndarray]] = {k: [] for k in method_keys}
    gt_c_all: List[np.ndarray] = []
    gt_b_all: List[np.ndarray] = []
    per_frame_trace: List[Dict[str, Any]] = []
    cond_raw_list: List[float] = []
    cond_hart_list: List[float] = []

    du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.05, 2.05))
    r_ctrl = min(0.524, 0.49 * min(du, dv))

    for t, (frame, fr_bi, fr_6if, fr_uni, h_m3, ctrl_mask, icp_map) in enumerate(
        zip(frames, res_bi_frames, res_6if_frames, res_uni_frames, hs_m3_chain, control_masks, icp_gt_maps)
    ):
        if fr_bi.cond_raw_utm > 10.0 and fr_bi.cond_hartley > 0.0:
            cond_raw_list.append(fr_bi.cond_raw_utm)
            cond_hart_list.append(fr_bi.cond_hartley)
        if not icp_map:
            continue
        gt_c, gt_b, frame_preds, trace_row = _evaluate_frame_icps(
            t, frame, fr_bi, fr_6if, fr_uni, h_m3, ctrl_mask, icp_map, grid_index, plant_code, strip_med_lrf, r_ctrl
        )
        gt_c_all.append(gt_c)
        gt_b_all.append(gt_b)
        for mk, (pc, pb) in frame_preds.items():
            preds_c[mk].append(pc)
            preds_b[mk].append(pb)
        per_frame_trace.append(trace_row)
    return preds_c, preds_b, gt_c_all, gt_b_all, per_frame_trace, cond_raw_list, cond_hart_list


def evaluate_scenario(
    scenario: Dict[str, Any],
    frames: Sequence[StripFrameInput],
    grid_index: SpatialGridIndex,
) -> Dict[str, Any]:
    """Chạy đầy đủ 5 phương pháp + Hartley Audit + RTH Audit trên 1 dải bay thực tế."""
    plant_code = scenario["plant_code"]
    sid = scenario["scenario_id"]
    n_frames = len(frames)

    valid_lrfs = [
        float(f.lrf_target_distance_m)
        for f in frames
        if f.lrf_target_distance_m is not None and 5.0 < float(f.lrf_target_distance_m) < 120.0
    ]
    strip_med_lrf = float(np.median(valid_lrfs)) if valid_lrfs else None

    projector_4dof = BidirectionalStripHomographyProjector(
        grid_index=grid_index,
        interframe_model="4dof_similarity",
        rtk_clamp_radius_m=0.10,
        drift_qc_threshold_m=0.35,
    )

    ref_full = projector_4dof.project_strip(
        plant_code=plant_code,
        strip_id=f"{sid}_REF",
        frames=frames,
        apply_mass_spring=False,
    )
    control_masks, icp_gt_maps = build_verified_icp_ground_truth(
        frames=frames,
        ref_result_frames=ref_full.frames,
        grid_index=grid_index,
        plant_code=plant_code,
        icp_fraction=0.30,
        seed=42,
    )

    t0 = time.perf_counter()
    res_bi = projector_4dof.project_strip(
        plant_code=plant_code,
        strip_id=f"{sid}_BIDIR",
        frames=frames,
        control_masks=control_masks,
        apply_mass_spring=True,
    )
    bi_elapsed_ms = (time.perf_counter() - t0) * 1000.0

    projector_6dof_if = BidirectionalStripHomographyProjector(
        grid_index=grid_index,
        interframe_model="6dof_affine",
        rtk_clamp_radius_m=0.10,
        drift_qc_threshold_m=0.35,
    )
    res_bi_6dof_if = projector_6dof_if.project_strip(
        plant_code=plant_code,
        strip_id=f"{sid}_BIDIR_6DOF_IF",
        frames=frames,
        control_masks=control_masks,
        apply_mass_spring=False,
    )

    res_uni_rth = projector_4dof.project_strip(
        plant_code=plant_code,
        strip_id=f"{sid}_UNI_RTH",
        frames=frames,
        control_masks=control_masks,
        force_single_end_anchor=True,
        apply_mass_spring=True,
    )

    start_anc_idx = res_bi.anchor_frame_indices[0] if res_bi.anchor_frame_indices else 0
    h_start_anc = res_bi.frames[start_anc_idx].homography_px_to_utm
    hs_m3_chain = chain_unidirectional_8dof_strip(
        frames=frames,
        h_start_anchor=h_start_anc,
        start_anchor_idx=start_anc_idx,
        strip_median_lrf_m=strip_med_lrf,
    )

    method_keys = [
        "M1_GPS_RTK_Raw",
        "M2_6DoF_Affine",
        "M3_Unidir_8DoF_Chain",
        "M4_Bidir_Hartley_8DoF",
        "M5_Bidir_Hartley_MassSpring",
        "Aux_Step2_OpenLoop_4DoF",
        "Aux_Step2_OpenLoop_6DoF",
        "Aux_Raw_SVD_DLT_NoHartley",
        "Aux_Unidir_RTH_Clamped",
    ]
    preds_c, preds_b, gt_c_all, gt_b_all, per_frame_trace, cond_raw_list, cond_hart_list = (
        _aggregate_scenario_icp_results(
            frames,
            res_bi.frames,
            res_bi_6dof_if.frames,
            res_uni_rth.frames,
            hs_m3_chain,
            control_masks,
            icp_gt_maps,
            grid_index,
            plant_code,
            strip_med_lrf,
            method_keys,
        )
    )

    gt_c_cat = np.vstack(gt_c_all) if gt_c_all else np.empty((0, 2))
    gt_b_cat = np.vstack(gt_b_all) if gt_b_all else np.empty((0, 4, 2))

    summary_methods = {
        mk: compute_spatial_error_metrics(
            np.vstack(preds_c[mk]) if preds_c[mk] else np.empty((0, 2)),
            gt_c_cat,
            np.vstack(preds_b[mk]) if preds_b[mk] else np.empty((0, 4, 2)),
            gt_b_cat,
        )
        for mk in method_keys
    }
    mid_vis = _build_mid_vis_payload(frames, res_bi.frames, hs_m3_chain, strip_med_lrf)

    return {
        "scenario": scenario,
        "n_frames": n_frames,
        "anchoring_mode": res_bi.anchoring_mode,
        "anchor_frame_indices": res_bi.anchor_frame_indices,
        "lever_arm_offset_utm": res_bi.lever_arm_offset_utm,
        "processing_ms_total": round(bi_elapsed_ms, 2),
        "processing_ms_per_frame": round(bi_elapsed_ms / max(n_frames, 1), 2),
        "cond_raw_median": float(np.median(cond_raw_list)) if cond_raw_list else 1.0,
        "cond_hartley_median": float(np.median(cond_hart_list)) if cond_hart_list else 1.0,
        "cond_improvement_median": float(np.median(cond_raw_list) / max(np.median(cond_hart_list), 1e-12))
        if cond_raw_list
        else 1.0,
        "mean_aisle_intrusion_pct": round(res_bi.mean_aisle_intrusion_rate * 100.0, 2),
        "mean_gpkg_hole_pct": round(res_bi.mean_gpkg_hole_rate * 100.0, 2),
        "cross_frame_id_agreement_pct": res_bi.cross_frame_id_agreement_pct,
        "strip_closure_error_m": res_bi.strip_closure_error_m,
        "neg_space_corrected_frames": int(sum(1 for fr in res_bi.frames if fr.negative_space_shift_uv != (0, 0))),
        "bidir_qc_pending_frames": int(sum(1 for fr in res_bi.frames if fr.qc_flag_pending)),
        "uni_rth_mode": res_uni_rth.anchoring_mode,
        "uni_rth_qc_pending_frames": int(sum(1 for fr in res_uni_rth.frames if fr.qc_flag_pending)),
        "uni_rth_rtk_clamped_frames": int(sum(1 for fr in res_uni_rth.frames if fr.rtk_clamp_applied)),
        "methods": summary_methods,
        "raw_gt_c": gt_c_cat,
        "raw_gt_b": gt_b_cat,
        "raw_preds_c": {k: (np.vstack(preds_c[k]) if preds_c[k] else np.empty((0, 2))) for k in method_keys},
        "raw_preds_b": {k: (np.vstack(preds_b[k]) if preds_b[k] else np.empty((0, 4, 2))) for k in method_keys},
        "per_frame_trace": per_frame_trace,
        "mid_vis": mid_vis,
    }


# =============================================================================
# BIỂU ĐỒ KIỂM CHỨNG KHOA HỌC (04 HÌNH CHUẨN BÁO CÁO ĐATN)
# =============================================================================


def plot_perspective_scale_drift(tn19_31m_res: Dict[str, Any], out_path: Path) -> None:
    """Hình 1: Diễn biến sai số RMSE_2D và tỷ lệ phình khung hình dọc dải bay 31m (TN19)."""
    trace = tn19_31m_res["per_frame_trace"]
    xs = [r["frame_idx"] for r in trace]
    m1 = [r["rmse_m1_cm"] for r in trace]
    m3 = [r["rmse_m3_cm"] for r in trace]
    m4 = [r["rmse_m4_cm"] for r in trace]
    m5 = [r["rmse_m5_cm"] for r in trace]
    step2 = [r["rmse_step2_4dof_cm"] for r in trace]
    scale_m3 = [r["scale_ratio_m3"] for r in trace]
    anchors = [r["frame_idx"] for r in trace if r["is_anchor"]]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11.5, 7.6), sharex=True, gridspec_kw={"height_ratios": [2.2, 1.1]})

    ax1.plot(xs, m1, "o--", color="#94a3b8", lw=1.6, ms=4.5, label="M1: GPS/RTK thô (Pinhole EXIF)")
    ax1.plot(xs, m3, "s-", color="#ef4444", lw=2.1, ms=5.0, label="M3: 8-DoF Nối chuỗi đơn hướng (Perspective Drift)")
    ax1.plot(xs, step2, "^:", color="#f59e0b", lw=1.8, ms=4.5, label="Bước 2 (Trước DLT cục bộ): Nội suy song phương 4-DoF + Kẹp RTK")
    ax1.plot(xs, m4, "d-", color="#2563eb", lw=2.0, ms=4.8, label="M4: Bidirectional Strip + Hartley 8-DoF DLT")
    ax1.plot(xs, m5, "o-", color="#10b981", lw=2.2, ms=5.2, label="M5 (Đề xuất): Bidirectional Hartley 8-DoF + Mass-Spring")

    ax1.axhline(52.4, color="#b91c1c", ls=":", lw=1.3, label="Ngưỡng trượt cột tuần hoàn (52,4 cm)")
    ax1.axhline(12.0, color="#047857", ls="--", lw=1.2, label="Chỉ tiêu ĐATN (< 12 cm)")

    for a in anchors:
        ax1.axvline(a, color="#0ea5e9", alpha=0.28, lw=5.0)
    if anchors:
        # Đặt nhãn Neo biên ở góc dưới-phải gần khung neo cuối để không bị hộp Legend (upper left) che khuất
        ax1.text(
            anchors[-1] - 0.35,
            3.0,
            "Neo biên\n(Boundary Landmarks)",
            color="#0369a1",
            fontsize=8.5,
            fontweight="bold",
            ha="right",
            va="bottom",
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "#f0f9ff", "edgecolor": "#bae6fd", "alpha": 0.92},
        )

    ax1.set_ylabel("Sai số định vị ICP — RMSE 2D (cm)", fontsize=10.5, fontweight="bold")
    ax1.set_title(
        f"Chống Trôi dạt Phối cảnh & Trượt cột dọc Dải bay thực tế TN19 31m ({tn19_31m_res['n_frames']} khung hình liên tiếp, ~180m)",
        fontsize=11.5,
        fontweight="bold",
        pad=10,
    )
    ax1.grid(True, alpha=0.28)
    ax1.legend(loc="upper left", fontsize=8.3, ncol=2, framealpha=0.92)
    ax1.set_yscale("log")
    ax1.set_ylim(2.0, max(max(m3), max(m1)) * 1.8)

    ax2.plot(xs, scale_m3, "s-", color="#dc2626", lw=2.0, ms=4.5, label="Tỷ lệ co giãn khung hình M3 (8-DoF nối chuỗi đơn hướng)")
    ax2.axhline(1.0, color="#10b981", ls="--", lw=1.5, label="Tỷ lệ chuẩn khóa cứng = 1,00 (4-DoF Bidirectional)")
    for a in anchors:
        ax2.axvline(a, color="#0ea5e9", alpha=0.28, lw=5.0)
    ax2.set_xlabel("Chỉ số khung hình dọc dải bay (strip_sequence_idx, t = 0 .. N-1)", fontsize=10.5, fontweight="bold")
    ax2.set_ylabel("Hệ số tỷ lệ\n(Scale Factor)", fontsize=10, fontweight="bold")
    ax2.grid(True, alpha=0.28)
    ax2.legend(loc="upper left", fontsize=8.5)

    plt.tight_layout()
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_ablation_5methods_4plants(results: Sequence[Dict[str, Any]], out_path: Path) -> None:
    """Hình 2: So sánh 5 phương pháp theo RMSE_2D (cm) và Mean IoU trên cả 6 kịch bản / 4 nhà máy."""
    labels = [r["scenario"]["scenario_id"] for r in results]
    methods = [
        ("M1_GPS_RTK_Raw", "M1: GPS/RTK thô", "#94a3b8"),
        ("M3_Unidir_8DoF_Chain", "M3: 8-DoF Nối chuỗi đơn hướng", "#ef4444"),
        ("M2_6DoF_Affine", "M2: 6-DoF Affine cục bộ", "#f59e0b"),
        ("M4_Bidir_Hartley_8DoF", "M4: Bidir + Hartley 8-DoF", "#2563eb"),
        ("M5_Bidir_Hartley_MassSpring", "M5: Đề xuất (+ Mass-Spring)", "#10b981"),
    ]

    x = np.arange(len(labels))
    width = 0.16

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 5.4))

    for i, (mk, mlabel, color) in enumerate(methods):
        rmses = [r["methods"][mk]["rmse_2d_cm"] for r in results]
        ious = [r["methods"][mk]["mean_iou"] for r in results]
        offset = (i - 2) * width
        b1 = ax1.bar(x + offset, rmses, width, label=mlabel, color=color, edgecolor="white", lw=0.6)
        ax2.bar(x + offset, ious, width, label=mlabel, color=color, edgecolor="white", lw=0.6)
        if mk == "M5_Bidir_Hartley_MassSpring":
            for rect, val in zip(b1, rmses):
                ax1.text(rect.get_x() + rect.get_width() / 2.0, val * 1.12, f"{val:.1f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#065f46")

    ax1.axhline(12.0, color="#047857", ls="--", lw=1.3, label="Chỉ tiêu ĐATN (12 cm)")
    ax1.set_yscale("log")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9, fontweight="bold")
    ax1.set_ylabel("Sai số định vị ICP — RMSE 2D (cm, trục log)", fontsize=10, fontweight="bold")
    ax1.set_title("(a) Sai số định vị RMSE 2D trên 30% Independent Check Points", fontsize=10.8, fontweight="bold")
    ax1.grid(True, axis="y", alpha=0.28)
    ax1.legend(fontsize=7.8, loc="upper right")

    ax2.axhline(0.70, color="#047857", ls="--", lw=1.2, label="Chỉ tiêu ĐATN (IoU ≥ 0,70)")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9, fontweight="bold")
    ax2.set_ylim(0.0, 1.05)
    ax2.set_ylabel("Mean Skew-IoU trên đa giác .gpkg", fontsize=10, fontweight="bold")
    ax2.set_title("(b) Độ chồng khớp hình học Mean IoU (4 Nhà máy Ninh Thuận)", fontsize=10.8, fontweight="bold")
    ax2.grid(True, axis="y", alpha=0.28)
    ax2.legend(fontsize=7.8, loc="lower right")

    fig.suptitle("Khảo sát Ablation 5 Phương pháp Chiếu Tọa độ Không gian trên 4 Trang trại (EPSG:32649)", fontsize=12.5, fontweight="bold", y=1.01)
    plt.tight_layout()
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_hartley_conditioning_audit(results: Sequence[Dict[str, Any]], out_path: Path) -> None:
    """Hình 3: Kiểm toán Chuẩn hóa Hartley — Số điều kiện ma trận κ(A) Raw UTM vs Hartley."""
    labels = [r["scenario"]["scenario_id"] for r in results]
    raw_k = [r["cond_raw_median"] for r in results]
    hart_k = [r["cond_hartley_median"] for r in results]
    raw_rmse = [r["methods"]["Aux_Raw_SVD_DLT_NoHartley"]["rmse_2d_cm"] for r in results]
    hart_rmse = [r["methods"]["M4_Bidir_Hartley_8DoF"]["rmse_2d_cm"] for r in results]

    x = np.arange(len(labels))
    w = 0.34

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.0))
    b1 = ax1.bar(x - w / 2, raw_k, w, color="#ef4444", label="Raw UTM DLT (Chưa chuẩn hóa)")
    b2 = ax1.bar(x + w / 2, hart_k, w, color="#2563eb", label="Hartley Isotropic Scaling DLT")
    ax1.set_yscale("log")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9, fontweight="bold")
    ax1.set_ylabel("Số điều kiện ma trận DLT κ₈(A) (trục log)", fontsize=10, fontweight="bold")
    ax1.set_title("(a) Cải thiện Số điều kiện Ma trận κ(A) nhờ Chuẩn hóa Hartley", fontsize=10.8, fontweight="bold")
    ax1.grid(True, axis="y", alpha=0.3)
    ax1.legend(fontsize=8.5)
    for r1, r2, k1, k2 in zip(b1, b2, raw_k, hart_k):
        ax1.text(r1.get_x() + r1.get_width() / 2, k1 * 1.4, f"{k1:.1e}", ha="center", va="bottom", fontsize=7.2, color="#991b1b", fontweight="bold")
        ax1.text(r2.get_x() + r2.get_width() / 2, k2 * 1.4, f"{k2:.1f}", ha="center", va="bottom", fontsize=7.8, color="#1e40af", fontweight="bold")
    ax1.set_ylim(1.0, max(raw_k) * 50.0)

    ax2.bar(x - w / 2, raw_rmse, w, color="#f97316", label="Raw SVD DLT (Chưa chuẩn hóa)")
    ax2.bar(x + w / 2, hart_rmse, w, color="#10b981", label="Hartley 8-DoF DLT + RANSAC (M4)")
    ax2.set_yscale("log")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9, fontweight="bold")
    ax2.set_ylabel("Sai số tái chiếu ICP — RMSE 2D (cm, trục log)", fontsize=10, fontweight="bold")
    ax2.set_title("(b) Ổn định Nghiệm SVD trên Miền UTM Zone 49N (EPSG:32649)", fontsize=10.8, fontweight="bold")
    ax2.grid(True, axis="y", alpha=0.3)
    ax2.legend(fontsize=8.5)

    plt.tight_layout()
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def _draw_utm_overlay_boxes(
    ax: Any,
    boxes: np.ndarray,
    cx: float,
    cy: float,
    color: str,
    ls: str,
    lw: float,
    label: str,
) -> None:
    added = False
    for b in boxes:
        bc = b.mean(axis=0)
        if abs(bc[0] - cx) <= 8.5 and abs(bc[1] - cy) <= 6.5:
            p = MplPolygon(b, closed=True, facecolor="none", edgecolor=color, ls=ls, lw=lw, label=(label if not added else None))
            ax.add_patch(p)
            added = True


def plot_qualitative_utm_overlay(
    results: Sequence[Dict[str, Any]],
    grid_index: SpatialGridIndex,
    out_path: Path,
) -> None:
    """Hình 4: Chồng lớp trực quan UTM EPSG:32649 tại khung hình GIỮA dải bay (0 landmark biên) trên 4 nhà máy."""
    pick_ids = ["TN19_31M", "TNDL_34M", "TT12_39M", "BIM2_30M"]
    by_id = {r["scenario"]["scenario_id"]: r for r in results}
    chosen = [by_id[k] for k in pick_ids if k in by_id]

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 11.0))
    axes_flat = axes.ravel()

    for ax, res in zip(axes_flat, chosen):
        plant = res["scenario"]["plant_code"]
        mv = res["mid_vis"]
        cx, cy = mv["center_utm"]
        cands = grid_index.get_candidates_in_radius(plant, cx, cy, radius_m=14.5)

        for c in cands:
            poly = MplPolygon(c.corners_utm, closed=True, facecolor="#e2e8f0", edgecolor="#334155", lw=1.0, alpha=0.85)
            ax.add_patch(poly)

        _draw_utm_overlay_boxes(ax, mv["m1_boxes"], cx, cy, "#94a3b8", ":", 1.1, "M1: GPS/RTK thô")
        _draw_utm_overlay_boxes(ax, mv["m3_boxes"], cx, cy, "#ef4444", "--", 1.25, "M3: 8-DoF Nối chuỗi đơn hướng")
        _draw_utm_overlay_boxes(ax, mv["m5_boxes"], cx, cy, "#10b981", "-", 1.6, "M5: Đề xuất (Bidir Hartley + Mass-Spring)")

        ax.set_xlim(cx - 8.2, cx + 8.2)
        ax.set_ylim(cy - 6.2, cy + 6.2)
        ax.set_aspect("equal", adjustable="box")
        m5_rmse = res["methods"]["M5_Bidir_Hartley_MassSpring"]["rmse_2d_cm"]
        m5_iou = res["methods"]["M5_Bidir_Hartley_MassSpring"]["mean_iou"]
        ax.set_title(
            f"{res['scenario']['scenario_id']} — Giữa dải bay (Frame #{mv['frame_idx']}, 0 landmark biên)\n"
            f"M5: RMSE={m5_rmse:.2f} cm, IoU={m5_iou:.4f}  |  Aisle-Intrusion={mv['aisle_intrusion_pct']:.1f}%  |  CF-ID={res['cross_frame_id_agreement_pct']:.1f}%",
            fontsize=9.2,
            fontweight="bold",
        )
        ax.set_xlabel("UTM Easting X (m) — EPSG:32649", fontsize=8.8)
        ax.set_ylabel("UTM Northing Y (m) — EPSG:32649", fontsize=8.8)
        ax.grid(True, alpha=0.25)
        ax.legend(loc="upper right", fontsize=7.6, framealpha=0.92)

    fig.suptitle(
        "Kiểm chứng Chồng lớp Không gian UTM (EPSG:32649) tại Vùng Lõi Giữa Dải bay (4 Nhà máy Ninh Thuận)",
        fontsize=12.5,
        fontweight="bold",
        y=0.995,
    )
    plt.tight_layout(rect=[0.0, 0.0, 1.0, 0.965])
    fig.subplots_adjust(hspace=0.32, wspace=0.20)
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 84)
    print("ĐẦU VIỆC 4.2 — KIỂM ĐỊNH 8-DoF DLT HOMOGRAPHY (BIDIRECTIONAL STRIP ANCHORING)")
    print("=" * 84)

    grid_index = SpatialGridIndex(str(GPKG_DIR))
    model: Optional[YOLO] = None
    all_results: List[Dict[str, Any]] = []

    for sc in STRIP_SCENARIOS:
        frames, model = load_or_extract_strip_frames(sc, grid_index, model)
        res = evaluate_scenario(sc, frames, grid_index)
        all_results.append(res)

        m1 = res["methods"]["M1_GPS_RTK_Raw"]
        m2 = res["methods"]["M2_6DoF_Affine"]
        m3 = res["methods"]["M3_Unidir_8DoF_Chain"]
        m4 = res["methods"]["M4_Bidir_Hartley_8DoF"]
        m5 = res["methods"]["M5_Bidir_Hartley_MassSpring"]
        print(
            f"[{sc['scenario_id']:8s}] frames={res['n_frames']:2d} anchors={res['anchor_frame_indices']} "
            f"mode={res['anchoring_mode']} ICP={m5['n_icp']:4d} | "
            f"RMSE(cm): M1={m1['rmse_2d_cm']:6.1f} M3={m3['rmse_2d_cm']:6.1f} M2={m2['rmse_2d_cm']:5.2f} "
            f"M4={m4['rmse_2d_cm']:5.2f} M5={m5['rmse_2d_cm']:5.2f} | IoU(M5)={m5['mean_iou']:.4f} | "
            f"κ: {res['cond_raw_median']:.2e} -> {res['cond_hartley_median']:.1f}",
            flush=True,
        )

    # Tính tổng hợp toàn cục gộp tất cả Independent Check Points trên cả 4 nhà máy
    method_keys = list(all_results[0]["methods"].keys())
    global_gt_c = np.vstack([r["raw_gt_c"] for r in all_results])
    global_gt_b = np.vstack([r["raw_gt_b"] for r in all_results])
    global_methods: Dict[str, Dict[str, float]] = {}
    for mk in method_keys:
        pc = np.vstack([r["raw_preds_c"][mk] for r in all_results])
        pb = np.vstack([r["raw_preds_b"][mk] for r in all_results])
        global_methods[mk] = compute_spatial_error_metrics(pc, global_gt_c, pb, global_gt_b)

    print("-" * 84)
    print(f"TỔNG HỢP TOÀN CỤC TRÊN 4 NHÀ MÁY ({len(global_gt_c):,} Independent Check Points):")
    for mk in [
        "M1_GPS_RTK_Raw",
        "M2_6DoF_Affine",
        "M3_Unidir_8DoF_Chain",
        "M4_Bidir_Hartley_8DoF",
        "M5_Bidir_Hartley_MassSpring",
        "Aux_Step2_OpenLoop_4DoF",
        "Aux_Step2_OpenLoop_6DoF",
        "Aux_Raw_SVD_DLT_NoHartley",
        "Aux_Unidir_RTH_Clamped",
    ]:
        gm = global_methods[mk]
        print(
            f"  {mk:30s}: RMSE_2D={gm['rmse_2d_cm']:7.2f} cm | MAE={gm['mae_2d_cm']:6.2f} cm | "
            f"Med={gm['median_2d_cm']:6.2f} | P95={gm['p95_2d_cm']:7.2f} | e_max={gm['e_max_cm']:7.2f} | "
            f"IoU={gm['mean_iou']:.4f} | Alias={gm['aliasing_rate_pct']:5.2f}%"
        )

    # 1. Xuất CSV bảng so sánh 5 phương pháp (chi tiết từng kịch bản + ALL)
    ablation_csv = METRICS_DIR / "task4_2_ablation_5methods_4plants.csv"
    with ablation_csv.open("w", newline="", encoding="utf-8") as fh:
        fieldnames = [
            "scenario_id",
            "plant_code",
            "camera_model",
            "altitude_label",
            "method",
            "n_icp",
            "rmse_x_cm",
            "rmse_y_cm",
            "rmse_2d_cm",
            "mae_2d_cm",
            "median_2d_cm",
            "p95_2d_cm",
            "e_max_cm",
            "mean_iou",
            "aliasing_rate_pct",
        ]
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for res in all_results:
            sc = res["scenario"]
            for mk in method_keys:
                m = res["methods"][mk]
                writer.writerow(
                    {
                        "scenario_id": sc["scenario_id"],
                        "plant_code": sc["plant_code"],
                        "camera_model": sc["camera_model"],
                        "altitude_label": sc["altitude_label"],
                        "method": mk,
                        "n_icp": m["n_icp"],
                        "rmse_x_cm": round(m["rmse_x_cm"], 3),
                        "rmse_y_cm": round(m["rmse_y_cm"], 3),
                        "rmse_2d_cm": round(m["rmse_2d_cm"], 3),
                        "mae_2d_cm": round(m["mae_2d_cm"], 3),
                        "median_2d_cm": round(m["median_2d_cm"], 3),
                        "p95_2d_cm": round(m["p95_2d_cm"], 3),
                        "e_max_cm": round(m["e_max_cm"], 3),
                        "mean_iou": round(m["mean_iou"], 4),
                        "aliasing_rate_pct": round(m["aliasing_rate_pct"], 3),
                    }
                )
        for mk in method_keys:
            m = global_methods[mk]
            writer.writerow(
                {
                    "scenario_id": "ALL_4PLANTS",
                    "plant_code": "ALL",
                    "camera_model": "ALL",
                    "altitude_label": "ALL",
                    "method": mk,
                    "n_icp": m["n_icp"],
                    "rmse_x_cm": round(m["rmse_x_cm"], 3),
                    "rmse_y_cm": round(m["rmse_y_cm"], 3),
                    "rmse_2d_cm": round(m["rmse_2d_cm"], 3),
                    "mae_2d_cm": round(m["mae_2d_cm"], 3),
                    "median_2d_cm": round(m["median_2d_cm"], 3),
                    "p95_2d_cm": round(m["p95_2d_cm"], 3),
                    "e_max_cm": round(m["e_max_cm"], 3),
                    "mean_iou": round(m["mean_iou"], 4),
                    "aliasing_rate_pct": round(m["aliasing_rate_pct"], 3),
                }
            )

    # 2. Xuất CSV kiểm toán Chuẩn hóa Hartley & Chế độ suy giảm RTH
    hartley_csv = METRICS_DIR / "task4_2_hartley_and_rth_audit.csv"
    with hartley_csv.open("w", newline="", encoding="utf-8") as fh:
        fieldnames = [
            "scenario_id",
            "plant_code",
            "n_frames",
            "n_anchors",
            "anchoring_mode",
            "cond_raw_median",
            "cond_hartley_median",
            "cond_improvement_ratio",
            "raw_dlt_rmse_cm",
            "hartley_dlt_rmse_cm",
            "step2_4dof_openloop_rmse_cm",
            "step2_6dof_openloop_rmse_cm",
            "uni_rth_rmse_cm",
            "uni_rth_qc_pending_frames",
            "uni_rth_rtk_clamped_frames",
            "mean_aisle_intrusion_pct",
            "mean_gpkg_hole_pct",
            "cross_frame_id_agreement_pct",
            "strip_closure_error_m",
            "neg_space_corrected_frames",
            "bidir_qc_pending_frames",
            "ms_per_frame",
        ]
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for res in all_results:
            sc = res["scenario"]
            writer.writerow(
                {
                    "scenario_id": sc["scenario_id"],
                    "plant_code": sc["plant_code"],
                    "n_frames": res["n_frames"],
                    "n_anchors": len(res["anchor_frame_indices"]),
                    "anchoring_mode": res["anchoring_mode"],
                    "cond_raw_median": f"{res['cond_raw_median']:.4e}",
                    "cond_hartley_median": round(res["cond_hartley_median"], 3),
                    "cond_improvement_ratio": f"{res['cond_improvement_median']:.4e}",
                    "raw_dlt_rmse_cm": round(res["methods"]["Aux_Raw_SVD_DLT_NoHartley"]["rmse_2d_cm"], 3),
                    "hartley_dlt_rmse_cm": round(res["methods"]["M4_Bidir_Hartley_8DoF"]["rmse_2d_cm"], 3),
                    "step2_4dof_openloop_rmse_cm": round(res["methods"]["Aux_Step2_OpenLoop_4DoF"]["rmse_2d_cm"], 3),
                    "step2_6dof_openloop_rmse_cm": round(res["methods"]["Aux_Step2_OpenLoop_6DoF"]["rmse_2d_cm"], 3),
                    "uni_rth_rmse_cm": round(res["methods"]["Aux_Unidir_RTH_Clamped"]["rmse_2d_cm"], 3),
                    "uni_rth_qc_pending_frames": res["uni_rth_qc_pending_frames"],
                    "uni_rth_rtk_clamped_frames": res["uni_rth_rtk_clamped_frames"],
                    "mean_aisle_intrusion_pct": res["mean_aisle_intrusion_pct"],
                    "mean_gpkg_hole_pct": res["mean_gpkg_hole_pct"],
                    "cross_frame_id_agreement_pct": res["cross_frame_id_agreement_pct"],
                    "strip_closure_error_m": res["strip_closure_error_m"],
                    "neg_space_corrected_frames": res["neg_space_corrected_frames"],
                    "bidir_qc_pending_frames": res["bidir_qc_pending_frames"],
                    "ms_per_frame": res["processing_ms_per_frame"],
                }
            )

    # 3. Xuất JSON tổng hợp đầy đủ
    json_out = METRICS_DIR / "verification_results_task4_2.json"
    json_payload = {
        "task": "Task 4.2 — 8-DoF DLT Homography (Bidirectional Strip Anchoring + 4-DoF/6-DoF + Hartley + Mass-Spring)",
        "total_icp_points": int(len(global_gt_c)),
        "global_summary": global_methods,
        "scenarios": [
            {
                "scenario": r["scenario"],
                "n_frames": r["n_frames"],
                "anchoring_mode": r["anchoring_mode"],
                "anchor_frame_indices": r["anchor_frame_indices"],
                "lever_arm_offset_utm": r["lever_arm_offset_utm"],
                "processing_ms_total": r["processing_ms_total"],
                "processing_ms_per_frame": r["processing_ms_per_frame"],
                "cond_raw_median": r["cond_raw_median"],
                "cond_hartley_median": r["cond_hartley_median"],
                "cond_improvement_median": r["cond_improvement_median"],
                "uni_rth_mode": r["uni_rth_mode"],
                "uni_rth_qc_pending_frames": r["uni_rth_qc_pending_frames"],
                "uni_rth_rtk_clamped_frames": r["uni_rth_rtk_clamped_frames"],
                "mean_aisle_intrusion_pct": r["mean_aisle_intrusion_pct"],
                "mean_gpkg_hole_pct": r["mean_gpkg_hole_pct"],
                "cross_frame_id_agreement_pct": r["cross_frame_id_agreement_pct"],
                "strip_closure_error_m": r["strip_closure_error_m"],
                "neg_space_corrected_frames": r["neg_space_corrected_frames"],
                "bidir_qc_pending_frames": r["bidir_qc_pending_frames"],
                "methods": r["methods"],
                "per_frame_trace": r["per_frame_trace"],
            }
            for r in all_results
        ],
    }
    json_out.write_text(json.dumps(json_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # 4. Vẽ 04 biểu đồ khoa học
    plot_perspective_scale_drift(all_results[0], FIGURES_DIR / "perspective_scale_drift_vs_frame.png")
    plot_ablation_5methods_4plants(all_results, FIGURES_DIR / "ablation_5methods_4plants.png")
    plot_hartley_conditioning_audit(all_results, FIGURES_DIR / "hartley_conditioning_audit.png")
    plot_qualitative_utm_overlay(all_results, grid_index, FIGURES_DIR / "qualitative_utm_overlay_4plants.png")

    print("=" * 84)
    print(f"[OK] Đã xuất metrics -> {METRICS_DIR}")
    print(f"[OK] Đã xuất figures -> {FIGURES_DIR}")
    print("=" * 84)


if __name__ == "__main__":
    main()
