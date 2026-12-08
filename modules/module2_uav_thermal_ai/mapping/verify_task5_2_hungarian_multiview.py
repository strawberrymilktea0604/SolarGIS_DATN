#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đầu việc 5.2 & 5.2B (Module 2 — Thành viên 2):
Kịch bản Kiểm định Định lượng Toàn diện trên Dữ liệu Thực tế 4 Nhà máy Ninh Thuận:
  1. So sánh Gán tham lam (`Greedy Nearest Neighbor`) vs `Dual-Threshold Pruned Hungarian`
     trên Bộ Hạt giống Vàng độc lập (`Golden Audit Set`, N = 40 tấm đối sánh độc lập
     `UAV ↔ Orthomosaic .pmtiles z=21` trải đều 4 dải bay `TN19_31M/42M`, `TNDL_34M`, `BIM2_30M`), đo:
       - Top-1 Exact Module-ID Accuracy (%) trên toàn bộ và riêng nhóm `AUTO_VERIFIED`
       - Tỷ lệ `PENDING_QC` (mục tiêu CLO2: 5–15% ca biên/khó/khuyết CAD)
       - Tỷ lệ nhảy nhầm tấm bên cạnh (`Aliasing Rate %`) và xung đột gán trùng (`Duplicate %`)
       - Khảo sát độ nhạy `Decision Margin` ∈ {0.05, 0.10, 0.15, 0.20}.
  2. Chạy toàn trình `AI 2A + AI 2B + DJI Thermal SDK (libdirp) + DualSensorAligner
     + BidirectionalStripHomography + DualThresholdHungarian + MultiViewObservationAggregator`
     trên cả 4 nhà máy (`TN19` 31m/35m/42m, `TNDL`, `TT12`, `BIM2`) VÀ dải bay liên tiếp đầy đủ
     `stride = 1` (~80% chồng lấn trên `TN19_31M` & `TNDL_34M`) để đo:
       - `Cross-Frame ID Agreement (%)` & số cụm xung đột `ID_CONFLICT` đẩy `PENDING_QC`
       - Số bản ghi trùng lặp được khử bỏ nhờ `Multi-View Observation Aggregation`
       - Hiệu quả chọn ảnh gần tâm quang học nadir nhất (`MIN(dist_to_image_center_px)`)
       - Phân hạng chuẩn IEC TS 62446-3 (`CoA 2 / CoA 3`, `om_priority`, `ΔT_measured`, `ΔT_norm`).
  3. Đo độ phức tạp thuật toán thực nghiệm: `Pruned Component Hungarian O(sum m_c^3)` vs
     `Dense Matrix Hungarian O(M^2 N)` trên `36.739` tấm `TN19` (M = 50..1000).
  4. Kiểm chứng trực tiếp PostGIS Trigger `trg_sync_module_health_after_inspection`
     (`MAX(flight_date)`, đa lỗi ưu tiên nặng nhất, `HUMAN_CORRECTED`, `QC_REJECTED`, `reconcile`).
  5. Thực nghiệm Đầu việc 5.2B (Tối ưu Không Phần cứng Nhúng & Khắc phục Bão hòa AGC):
       - Xuất `AI 2A` & `AI 2B` sang `ONNX Runtime` (`FP32` & `INT8 Dynamic` trên CPU Laptop),
         đo dung lượng (MB), độ trễ (ms/ảnh), tốc độ và ΔmAP@50.
       - Đo thông lượng Đường ống `Producer–Consumer 3 Giai đoạn` vs `Tuần tự 1 Luồng`
         (cặp ảnh/giây & phút xử lý 1.000 cặp ảnh).
       - Thực nghiệm tái tạo ảnh `Ironbow` động từ ma trận nhiệt độ 16-bit `libdirp` trên đủ
         `56` ảnh `HardAGC_39M_TT12` (`ThienTan__GSD3__*`).

Chạy từ thư mục gốc repo:
    python modules/module2_uav_thermal_ai/mapping/verify_task5_2_hungarian_multiview.py
"""

from __future__ import annotations

import csv
import gzip
import json
import math
import os
import re
import struct
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree
from ultralytics import YOLO

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SGI_PKG = REPO_ROOT / "packages" / "spatial_grid_index"
if str(_SGI_PKG) not in sys.path:
    sys.path.insert(0, str(_SGI_PKG))

from spatial_grid_index import ModuleCandidate, SpatialGridIndex

from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import (
    DualSensorAligner,
    compute_skew_iou,
    extract_pair_intershutter_displacement_m,
    imread_unicode,
)
from modules.module2_uav_thermal_ai.mapping.hungarian_matcher import (
    DualThresholdHungarianMatcher,
    GreedyNearestMatcher,
    ProjectedDetectionUTM,
    solve_dense_hungarian_benchmark,
)
from modules.module2_uav_thermal_ai.mapping.multiview_agg import (
    MultiViewObservationAggregator,
    RawFaultObservation,
    bbox_dict_from_corners,
    reconcile_latest_campaign_solar_modules,
    upsert_aggregated_faults_to_postgis,
)
from modules.module2_uav_thermal_ai.mapping.strip_homography import (
    BidirectionalStripHomographyProjector,
    StripFrameInput,
    build_pinhole_prior_px_to_utm,
    project_thermal_fault_to_utm,
)
from modules.module2_uav_thermal_ai.mapping.verify_task4_2_strip_homography import (
    STRIP_SCENARIOS,
    load_or_extract_strip_frames,
    read_dji_xmp_utm,
    select_real_strip_images,
)
from modules.module2_uav_thermal_ai.preprocessing.dji_dirp_decoder import (
    DJIDirpDecoder,
    ThermalEnvParams,
)
from modules.module2_uav_thermal_ai.preprocessing.iec_62446_3_classifier import (
    FAULT_CLASS_ID_TO_NAME,
)
from modules.module2_uav_thermal_ai.worker.redis_consumer import (
    RealAIStripPipeline,
    extract_fault_temperatures_from_map,
    render_dynamic_ironbow_from_celsius,
)

RAW_BASE = REPO_ROOT / "data" / "raw" / "Dataset gốc"
GPKG_DIR = REPO_ROOT / "data" / "gpkg"
WEIGHTS_DIR = REPO_ROOT / "data" / "artifacts" / "weights" / "module2"
WEIGHTS_AI2A = WEIGHTS_DIR / "ai2a_rgb_panel_yolo11s_obb_best.pt"
WEIGHTS_AI2B = WEIGHTS_DIR / "ai2b_thermal_4class_yolo11s_obb_best.pt"
ALIGN_DIR = REPO_ROOT / "data" / "artifacts" / "task3_2_dual_sensor_align"
ARTIFACT_DIR = REPO_ROOT / "data" / "artifacts" / "task5_2_hungarian_multiview"
REPORT_DIR = REPO_ROOT / "docs" / "report" / "task5_2_hungarian_multiview_sync"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"

THERMAL_TEST_IMAGES = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split" / "test" / "images"
THERMAL_TEST_LABELS = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split" / "test" / "labels"
RGB_VAL_IMAGES = REPO_ROOT / "data" / "raw" / "Datasethaslabel_15m_split" / "valid" / "images"
RGB_VAL_LABELS = REPO_ROOT / "data" / "raw" / "Datasethaslabel_15m_split" / "valid" / "labels_obb"
THERMAL_VAL_IMAGES = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split" / "valid" / "images"
THERMAL_VAL_LABELS = REPO_ROOT / "data" / "raw" / "DatasetThermal_15m_split" / "valid" / "labels"


def resolve_paired_thermal_path(rgb_path: Path, camera_model: str = "DJI_ZH20T") -> Optional[Path]:
    """
    Ghép đúng tệp ảnh nhiệt `_T.JPG` tương ứng với `_W.JPG`:
      - DJI_ZH20T: ưu tiên trùng tên chính xác, sau đó trùng số thứ tự 4 chữ số `_{NNNN}_T.JPG`
        (vì timestamp ghi thẻ trên H20T có thể chênh ±1 giây giữa W và T).
      - DJI_M2EA (BIM2): đánh số xen kẽ lẻ-chẵn (`DJI_0001_W.JPG` <-> `DJI_0002_T.JPG`).
    """
    direct = rgb_path.with_name(rgb_path.name.replace("_W.JPG", "_T.JPG").replace("_W.jpg", "_T.jpg"))
    if direct.exists():
        return direct

    parent = rgb_path.parent
    m_seq = re.search(r"_(\d{4})_W\.JPG$", rgb_path.name, re.IGNORECASE)
    if not m_seq:
        return None
    seq_num = int(m_seq.group(1))

    if camera_model == "DJI_M2EA":
        cand_m2ea = parent / f"DJI_{seq_num + 1:04d}_T.JPG"
        if cand_m2ea.exists():
            return cand_m2ea

    # Tìm theo số thứ tự 4 chữ số (cùng ngày giờ gần nhất nếu có nhiều chu kỳ)
    cands = sorted(parent.glob(f"*_{seq_num:04d}_T.JPG"))
    if len(cands) == 1:
        return cands[0]
    if len(cands) > 1:
        # Chọn tệp có tiền tố timestamp gần nhất với rgb_path
        prefix_w = rgb_path.name[:14]
        return min(cands, key=lambda p: abs(int(re.sub(r"\D", "", p.name[:14]) or 0) - int(re.sub(r"\D", "", prefix_w) or 0)))
    return None


def load_or_extract_thermal_detections(
    cache_key: str,
    frames: Sequence[StripFrameInput],
    camera_model: str,
    ai2b_model: YOLO,
    dirp_decoder: DJIDirpDecoder,
    conf: float = 0.35,
) -> Dict[str, Dict[str, Any]]:
    """
    Chạy AI 2B + giải mã nhiệt độ thực `DJI Thermal SDK (libdirp)` trên từng khung `_T.JPG`
    (có lưu đệm JSON trong `data/artifacts/task5_2_hungarian_multiview/` để tái lập tức thì).
    """
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = ARTIFACT_DIR / f"thermal_det_{cache_key}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    out: Dict[str, Dict[str, Any]] = {}
    t_paths: List[Tuple[StripFrameInput, Path]] = []
    for fr in frames:
        if not fr.rgb_path:
            continue
        tp = resolve_paired_thermal_path(Path(fr.rgb_path), camera_model=camera_model)
        if tp is not None and tp.exists():
            t_paths.append((fr, tp))

    for fr, tp in t_paths:
        img_t = imread_unicode(tp)
        res = ai2b_model.predict(source=[img_t], imgsz=640, conf=conf, verbose=False)[0]
        if res.obb is not None and len(res.obb) > 0:
            boxes = res.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64)
            clss = [int(c) for c in res.obb.cls.detach().cpu().numpy().tolist()]
            confs = [float(c) for c in res.obb.conf.detach().cpu().numpy().tolist()]
        else:
            boxes = np.empty((0, 4, 2), dtype=np.float64)
            clss, confs = [], []

        d_along = 0.0
        try:
            d_along, _ = extract_pair_intershutter_displacement_m(Path(fr.rgb_path), tp)
        except Exception:
            d_along = 0.0

        temps: List[Dict[str, float]] = []
        if len(boxes) > 0:
            t_map: Optional[np.ndarray] = None
            try:
                t_map, _ = dirp_decoder.measure_celsius(
                    str(tp),
                    env=ThermalEnvParams(recorded_agl_m=fr.recorded_agl_m, emissivity=0.85),
                    allow_physics_fallback=True,
                )
            except Exception:
                t_map = None
            for b in boxes:
                t_max, t_med, dt = extract_fault_temperatures_from_map(
                    temp_map_c=t_map,
                    fault_corners_thermal_px=b,
                    all_fault_boxes_thermal_px=boxes,
                )
                temps.append({"temp_max_c": t_max, "temp_median_ref_c": t_med, "temp_delta_measured_c": dt})

        out[fr.image_pair_id] = {
            "thermal_path": str(tp),
            "d_along_m": round(float(d_along), 4),
            "fault_boxes_px": boxes.tolist(),
            "fault_classes": clss,
            "fault_confs": confs,
            "temperatures": temps,
        }

    cache_file.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def load_or_extract_stride1_strip(
    scenario: Dict[str, Any],
    grid_index: SpatialGridIndex,
    ai2a_model: YOLO,
    max_frames: Optional[int] = None,
) -> List[StripFrameInput]:
    """
    Trích xuất dải bay liên tiếp đầy đủ `stride = 1` (~78–85% chồng lấn giữa các khung)
    GIỮ NGUYÊN CẢ HAI ĐẦU BIÊN (t_start & t_end) để đảm bảo chế độ `BIDIRECTIONAL`
    và kiểm chứng `Cross-Frame ID Agreement (%)` + `Multi-View Observation Aggregation`.
    """
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = ARTIFACT_DIR / f"stride1_full_{scenario['scenario_id']}.json"
    if cache_file.exists():
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
        frames: List[StripFrameInput] = []
        for idx, item in enumerate(payload["frames"], start=1):
            frames.append(
                StripFrameInput(
                    image_pair_id=item["image_pair_id"],
                    strip_sequence_idx=idx,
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
        return frames

    # Tận dụng cache cũ (nếu có từ các bước trước theo filename) để không chạy AI 2A lặp lại
    reuse_by_fname: Dict[str, Dict[str, Any]] = {}
    for old_cache in [
        ARTIFACT_DIR / f"stride1_{scenario['scenario_id']}.json",
        REPO_ROOT / "data" / "artifacts" / "task4_2_strip_homography" / f"cache_{scenario['scenario_id']}.json",
    ]:
        if old_cache.exists():
            old_data = json.loads(old_cache.read_text(encoding="utf-8"))
            for fr in old_data.get("frames", []):
                fn = fr.get("filename") or Path(fr.get("rgb_path", "")).name
                if fn:
                    reuse_by_fname[fn] = fr

    pdata = grid_index._get_plant(scenario["plant_code"])
    all_pts = np.array([c.centroid_utm for c in pdata.candidates], dtype=np.float64)
    bounds = (float(all_pts[:, 0].min()), float(all_pts[:, 1].min()), float(all_pts[:, 0].max()), float(all_pts[:, 1].max()))

    raw_items = select_real_strip_images(
        folder=RAW_BASE / scenario["subdir"],
        plant_bounds=bounds,
        strip_rank=int(scenario["strip_rank"]),
        stride=1,
    )
    if max_frames is not None and len(raw_items) > max_frames:
        raw_items = raw_items[:max_frames]

    serialized = []
    frames_out: List[StripFrameInput] = []
    n_reused = 0
    print(f"[INFO] Trích xuất AI 2A cho dải FULL stride=1 ({scenario['scenario_id']}, {len(raw_items)} ảnh)...")
    for idx, meta in enumerate(raw_items, start=1):
        fn = meta["filename"]
        if fn in reuse_by_fname:
            cached = reuse_by_fname[fn]
            w, h = int(cached["rgb_size"][0]), int(cached["rgb_size"][1])
            obbs = np.asarray(cached["panel_obbs_px"], dtype=np.float64)
            confs = np.asarray(cached["panel_confs"], dtype=np.float64)
            n_reused += 1
        else:
            img = imread_unicode(Path(meta["rgb_path"]))
            h, w = img.shape[:2]
            res = ai2a_model.predict(source=[img], imgsz=1024, conf=float(scenario["ai2a_conf"]), verbose=False)[0]
            if res.obb is not None and len(res.obb) > 0:
                obbs = res.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64)
                confs = res.obb.conf.detach().cpu().numpy().astype(np.float64)
            else:
                obbs = np.empty((0, 4, 2), dtype=np.float64)
                confs = np.empty((0,), dtype=np.float64)

        pair_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"stride1full:{scenario['scenario_id']}:{fn}"))
        rec = {
            "image_pair_id": pair_id,
            "strip_sequence_idx": idx,
            "rgb_size": [w, h],
            **meta,
            "panel_obbs_px": obbs.tolist(),
            "panel_confs": confs.tolist(),
        }
        serialized.append(rec)
        frames_out.append(
            StripFrameInput(
                image_pair_id=pair_id,
                strip_sequence_idx=idx,
                rgb_size=(w, h),
                gps_x_utm=float(meta["gps_x_utm"]),
                gps_y_utm=float(meta["gps_y_utm"]),
                recorded_agl_m=float(meta["recorded_agl_m"]),
                gimbal_yaw=float(meta["gimbal_yaw"]),
                gimbal_pitch=float(meta["gimbal_pitch"]),
                gimbal_roll=float(meta["gimbal_roll"]),
                lrf_target_distance_m=meta["lrf_target_distance_m"],
                rtk_fix_flag=int(meta["rtk_fix_flag"]),
                dewarp_applied_in_camera=bool(meta["dewarp_applied_in_camera"]),
                panel_obbs_px=obbs,
                panel_confs=confs,
                camera_model=scenario["camera_model"],
                rgb_path=meta["rgb_path"],
            )
        )

    print(f"       (Đã tái sử dụng {n_reused}/{len(raw_items)} khung từ cache cục bộ)")
    cache_file.write_text(json.dumps({"scenario_id": scenario["scenario_id"], "frames": serialized}, ensure_ascii=False), encoding="utf-8")
    return frames_out


def run_strip_thermal_multiview_evaluation(
    scenario_id: str,
    plant_code: str,
    camera_model: str,
    frames: Sequence[StripFrameInput],
    grid_index: SpatialGridIndex,
    aligner: DualSensorAligner,
    ai2b_model: YOLO,
    dirp_decoder: DJIDirpDecoder,
    irradiance_wm2: float = 850.0,
) -> Dict[str, Any]:
    """
    Chạy toàn trình Đầu việc 4.2 + 5.2 (DualSensorAlign + BidirectionalStripHomography
    + DualThresholdHungarian + MultiViewObservationAggregation) trên 1 dải bay thực tế.
    """
    projector = BidirectionalStripHomographyProjector(grid_index=grid_index)
    matcher = DualThresholdHungarianMatcher(grid_index=grid_index)
    greedy = GreedyNearestMatcher(grid_index=grid_index, allow_duplicate_assignment=True)
    agg = MultiViewObservationAggregator()

    strip_proj = projector.project_strip(plant_code=plant_code, strip_id=scenario_id, frames=frames)
    frame_res_map = {fr.image_pair_id: fr for fr in strip_proj.frames}

    therm_cache = load_or_extract_thermal_detections(
        cache_key=scenario_id,
        frames=frames,
        camera_model=camera_model,
        ai2b_model=ai2b_model,
        dirp_decoder=dirp_decoder,
    )

    camp_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"camp:{scenario_id}"))
    raw_obs: List[RawFaultObservation] = []
    greedy_dup_faults = 0
    greedy_matched_raw = 0

    for fr_in in frames:
        t_info = therm_cache.get(fr_in.image_pair_id)
        if not t_info or not t_info["fault_boxes_px"]:
            continue
        fr_proj = frame_res_map[fr_in.image_pair_id]
        f_boxes = np.asarray(t_info["fault_boxes_px"], dtype=np.float64)
        f_clss = t_info["fault_classes"]
        f_confs = t_info["fault_confs"]
        temps = t_info["temperatures"]
        d_along = float(t_info["d_along_m"])

        aligned = aligner.align_faults_to_rgb_panels(
            thermal_fault_boxes_px=f_boxes,
            thermal_fault_classes=f_clss,
            thermal_fault_confs=f_confs,
            rgb_panel_boxes_px=fr_in.panel_obbs_px,
            rgb_panel_confs=fr_in.panel_confs.tolist() if fr_in.panel_confs is not None else None,
            recorded_agl_m=fr_in.recorded_agl_m,
            d_along_m=d_along,
            rgb_size=fr_in.rgb_size,
            dewarp_applied_in_camera=fr_in.dewarp_applied_in_camera,
            dewarp_params=fr_in.dewarp_params,
        )
        _, H_t2r, _ = aligner.get_homography(recorded_agl_m=fr_in.recorded_agl_m, d_along_m=d_along)

        dets: List[ProjectedDetectionUTM] = []
        aux: List[Tuple[Any, np.ndarray, Dict[str, float]]] = []
        for idx_f, af in enumerate(aligned):
            t_corners = np.asarray(af.thermal_corners_px, dtype=np.float64)
            if (
                af.is_matched
                and af.matched_rgb_panel_idx is not None
                and af.matched_rgb_panel_idx < len(fr_proj.refined_panel_corners_utm)
            ):
                utm_corners = np.asarray(fr_proj.refined_panel_corners_utm[af.matched_rgb_panel_idx], dtype=np.float64)
                utm_center = tuple(float(v) for v in fr_proj.refined_panel_centers_utm[af.matched_rgb_panel_idx])
            else:
                utm_corners = project_thermal_fault_to_utm(t_corners, H_t2r, fr_proj.homography_px_to_utm)
                utm_center = (float(utm_corners[:, 0].mean()), float(utm_corners[:, 1].mean()))

            dets.append(
                ProjectedDetectionUTM(
                    det_idx=af.fault_index,
                    corners_utm=utm_corners,
                    centroid_utm=utm_center,
                    confidence=af.fault_confidence,
                    fault_class=af.fault_class_name,
                    dist_to_image_center_px=af.dist_to_image_center_px,
                )
            )
            aux.append((af, utm_corners, temps[idx_f] if idx_f < len(temps) else {"temp_max_c": 55.0, "temp_median_ref_c": 42.0, "temp_delta_measured_c": 13.0}))

        h_sum = matcher.match_frame(
            plant_code=plant_code,
            detections=dets,
            frame_aisle_intrusion_rate=fr_proj.aisle_intrusion_rate,
            frame_qc_flag_pending=fr_proj.qc_flag_pending,
            irradiance_wm2=irradiance_wm2,
            enforce_irradiance_qc=True,
        )
        g_sum = greedy.match_frame(plant_code=plant_code, detections=dets)
        g_mids = [m.module_id for m in g_sum.matches if m.module_id is not None]
        greedy_matched_raw += len(g_mids)
        greedy_dup_faults += len(g_mids) - len(set(g_mids))

        for (af, utm_corners, t_rec), hm in zip(aux, h_sum.matches):
            t_corners = np.asarray(af.thermal_corners_px, dtype=np.float64)
            raw_obs.append(
                RawFaultObservation(
                    campaign_id=camp_id,
                    image_pair_id=fr_in.image_pair_id,
                    strip_sequence_idx=fr_in.strip_sequence_idx,
                    fault_class=af.fault_class_name,
                    confidence=float(af.fault_confidence),
                    temp_max_c=float(t_rec["temp_max_c"]),
                    temp_median_ref_c=float(t_rec["temp_median_ref_c"]),
                    temp_delta_measured_c=float(t_rec["temp_delta_measured_c"]),
                    dist_to_image_center_px=float(af.dist_to_image_center_px),
                    bbox_thermal_px=bbox_dict_from_corners(t_corners),
                    projected_centroid_utm=(float(utm_corners[:, 0].mean()), float(utm_corners[:, 1].mean())),
                    projected_corners_utm=utm_corners,
                    module_id=hm.module_id,
                    mvt_id=hm.mvt_id,
                    spatial_iou=float(hm.spatial_iou),
                    centroid_error_cm=float(hm.centroid_error_cm),
                    hungarian_margin=float(hm.hungarian_margin),
                    anchoring_mode=fr_proj.anchoring_mode,
                    frame_qc_status=hm.qc_status,
                    frame_qc_reasons=list(hm.qc_reasons),
                    frame_aisle_intrusion_rate=float(fr_proj.aisle_intrusion_rate),
                    rgb_path=fr_in.rgb_path,
                    thermal_path=t_info["thermal_path"],
                    irradiance_wm2=irradiance_wm2,
                )
            )

    agg_sum = agg.aggregate(raw_obs, campaign_id=camp_id, irradiance_wm2=irradiance_wm2)
    coa2 = sum(1 for r in agg_sum.records if r.iec_coa_class == 2)
    coa3 = sum(1 for r in agg_sum.records if r.iec_coa_class == 3)
    mean_raw_dist = float(np.mean([o.dist_to_image_center_px for o in raw_obs if o.module_id is not None])) if agg_sum.n_matched_raw > 0 else 0.0
    mean_nadir_dist = float(np.mean([r.min_dist_to_image_center_px for r in agg_sum.records])) if agg_sum.records else 0.0
    nadir_red_pct = (100.0 * (mean_raw_dist - mean_nadir_dist) / mean_raw_dist) if mean_raw_dist > 1e-6 else 0.0
    max_dt = max((r.temp_delta_measured_c for r in agg_sum.records), default=0.0)
    mean_obs = float(np.mean([r.observation_count for r in agg_sum.records])) if agg_sum.records else 0.0

    return {
        "scenario_id": scenario_id,
        "plant_code": plant_code,
        "camera_model": camera_model,
        "n_frames": len(frames),
        "anchoring_mode": strip_proj.anchoring_mode,
        "mean_aisle_intrusion_pct": round(strip_proj.mean_aisle_intrusion_rate * 100.0, 2),
        "cross_frame_id_agreement_pct": strip_proj.cross_frame_id_agreement_pct,
        "raw_fault_obs": agg_sum.n_raw_observations,
        "matched_raw_obs": agg_sum.n_matched_raw,
        "unmatched_dropped": agg_sum.n_unmatched_dropped,
        "unique_aggregated_records": agg_sum.n_aggregated_records,
        "duplicates_removed": agg_sum.n_duplicates_removed,
        "dedup_ratio_pct": agg_sum.deduplication_ratio_pct,
        "mean_obs_per_fault": round(mean_obs, 2),
        "conflict_tracks": agg_sum.n_conflict_tracks,
        "auto_verified": agg_sum.n_auto_verified,
        "pending_qc": agg_sum.n_pending_qc,
        "coa2_count": coa2,
        "coa3_count": coa3,
        "mean_raw_center_dist_px": round(mean_raw_dist, 1),
        "mean_nadir_center_dist_px": round(mean_nadir_dist, 1),
        "nadir_dist_reduction_pct": round(nadir_red_pct, 2),
        "max_delta_t_measured_c": round(max_dt, 2),
        "greedy_duplicate_fault_conflicts": greedy_dup_faults,
        "strip_proj": strip_proj,
    }


_T_UTM_TO_WGS84 = Transformer.from_crs("EPSG:32649", "EPSG:4326", always_xy=True)
_T_3857_TO_UTM49N = Transformer.from_crs("EPSG:3857", "EPSG:32649", always_xy=True)
_PMTILES_BY_PLANT: Dict[str, str] = {
    "TN19": "tn19_ortho.pmtiles",
    "TNDL": "tndl_ortho.pmtiles",
    "TT12": "tt12_ortho.pmtiles",
    "BIM2": "bim2_ortho.pmtiles",
}


class _SimplePMTilesV3:
    """Bộ đọc PMTiles v3 thuần Python (0 thư viện ngoài) dùng cho kiểm định độc lập UAV ↔ Orthomosaic."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._f = self.path.open("rb")
        hdr = self._f.read(127)
        if hdr[:7] != b"PMTiles" or hdr[7] != 3:
            raise ValueError(f"Không phải tệp PMTiles v3 hợp lệ: {path}")
        (
            self.root_off,
            self.root_len,
            _,
            _,
            self.leaf_off,
            self.leaf_len,
            self.tile_off,
            self.tile_len,
        ) = struct.unpack("<8Q", hdr[8:72])
        self.root_entries = self._parse_dir(self.root_off, self.root_len)
        self._leaf_cache: Dict[Tuple[int, int], List[Tuple[int, int, int, int]]] = {}

    def close(self) -> None:
        self._f.close()

    @staticmethod
    def _read_varint(buf: bytes, pos: int) -> Tuple[int, int]:
        val = 0
        shift = 0
        while True:
            b = buf[pos]
            pos += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                return val, pos
            shift += 7

    @staticmethod
    def _zxy_to_tileid(z: int, x: int, y: int) -> int:
        acc = ((1 << (2 * z)) - 1) // 3
        tx, ty = x, y
        d = 0
        s = (1 << (z - 1)) if z > 0 else 0
        while s > 0:
            rx = 1 if (tx & s) else 0
            ry = 1 if (ty & s) else 0
            d += s * s * ((3 * rx) ^ ry)
            if ry == 0:
                if rx == 1:
                    tx = (1 << z) - 1 - tx
                    ty = (1 << z) - 1 - ty
                tx, ty = ty, tx
            s >>= 1
        return acc + d

    def _parse_dir(self, off: int, length: int) -> List[Tuple[int, int, int, int]]:
        self._f.seek(off)
        raw = gzip.decompress(self._f.read(length))
        pos = 0
        n, pos = self._read_varint(raw, pos)
        tids: List[int] = []
        last = 0
        for _ in range(n):
            delta, pos = self._read_varint(raw, pos)
            last += delta
            tids.append(last)
        rls = []
        for _ in range(n):
            v, pos = self._read_varint(raw, pos)
            rls.append(v)
        lens = []
        for _ in range(n):
            v, pos = self._read_varint(raw, pos)
            lens.append(v)
        offs: List[int] = []
        for i in range(n):
            v, pos = self._read_varint(raw, pos)
            offs.append((offs[-1] + lens[i - 1]) if (v == 0 and i > 0) else (v - 1))
        return list(zip(tids, offs, lens, rls))

    def _find(self, entries: List[Tuple[int, int, int, int]], tid: int) -> Optional[Tuple[int, int, int, int]]:
        lo, hi = 0, len(entries) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            if entries[mid][0] <= tid:
                lo = mid + 1
            else:
                hi = mid - 1
        if hi < 0:
            return None
        e = entries[hi]
        if e[3] == 0:
            key = (e[1], e[2])
            leaf = self._leaf_cache.get(key)
            if leaf is None:
                leaf = self._parse_dir(self.leaf_off + e[1], e[2])
                self._leaf_cache[key] = leaf
            return self._find(leaf, tid)
        if tid < e[0] + e[3]:
            return e
        return None

    def get_tile(self, z: int, x: int, y: int) -> Optional[bytes]:
        e = self._find(self.root_entries, self._zxy_to_tileid(z, x, y))
        if not e:
            return None
        self._f.seek(self.tile_off + e[1])
        return self._f.read(e[2])


def _build_ortho_struct_feature(bgr: np.ndarray) -> np.ndarray:
    """Trích xuất bản đồ cấu trúc bất biến chiếu sáng/mùa (CLAHE + Sobel Gradient) cho đối sánh UAV ↔ Orthomosaic."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
    blur = cv2.GaussianBlur(clahe, (3, 3), 0)
    gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    mag_n = cv2.normalize(mag, None, 0.0, 1.0, cv2.NORM_MINMAX)
    gray_n = blur.astype(np.float32) / 255.0
    return 0.5 * gray_n + 0.5 * mag_n


def _register_uav_frame_to_pmtiles_ortho(
    pm: _SimplePMTilesV3,
    fr_in: StripFrameInput,
    z: int = 21,
    radius_tiles: int = 2,
    max_shift_m: float = 8.5,
    min_cc: float = 0.22,
    min_peak_margin: float = 0.045,
) -> Optional[Tuple[np.ndarray, float]]:
    """
    Đăng ký thị giác ĐỘC LẬP `UAV _W.JPG <-> Orthomosaic (.pmtiles z=21)` bằng:
      1) Tiền chiếu vật lý thuần túy từ EXIF gốc (`build_pinhole_prior_px_to_utm`, KHÔNG dùng `strip_homography.py` hay `.gpkg`);
      2) Đối sánh tương quan chuẩn hóa đa cấu trúc (`CLAHE + Sobel NCC`) trong cửa sổ tìm kiếm `±max_shift_m`;
      3) Tinh chỉnh Affine bằng `Enhanced Correlation Coefficient` (`cv2.findTransformECC`, Evangelidis & Psarakis, TPAMI 2008).
    TUYỆT ĐỐI KHÔNG đọc bất kỳ đầu ra nào của `strip_homography.py` (chống tự quy chiếu vòng tròn 100%).
    Trả về `(H_uav_px_to_utm, cc_ecc)` nếu khớp thành công.
    """
    if not fr_in.rgb_path or not Path(fr_in.rgb_path).exists():
        return None

    lon, lat = _T_UTM_TO_WGS84.transform(fr_in.gps_x_utm, fr_in.gps_y_utm)
    n_tiles = 1 << z
    xt = int((lon + 180.0) / 360.0 * n_tiles)
    lat_r = math.radians(lat)
    yt = int((1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n_tiles)

    side = (2 * radius_tiles + 1) * 256
    canvas = np.zeros((side, side, 3), dtype=np.uint8)
    hits = 0
    for ix, x in enumerate(range(xt - radius_tiles, xt + radius_tiles + 1)):
        for iy, y in enumerate(range(yt - radius_tiles, yt + radius_tiles + 1)):
            raw_tile = pm.get_tile(z, x, y)
            if raw_tile:
                im = cv2.imdecode(np.frombuffer(raw_tile, np.uint8), cv2.IMREAD_COLOR)
                if im is not None:
                    canvas[iy * 256 : (iy + 1) * 256, ix * 256 : (ix + 1) * 256] = im
                    hits += 1
    if hits < 9:
        return None

    origin_m = 20037508.342789244
    tile_span_m = 2.0 * origin_m / n_tiles
    x0_3857 = -origin_m + (xt - radius_tiles) * tile_span_m
    y0_3857 = origin_m - (yt - radius_tiles) * tile_span_m
    mpp_3857 = tile_span_m / 256.0
    pts_px = np.array([[0.0, 0.0], [side, 0.0], [side, side], [0.0, side]], dtype=np.float64)
    pts_utm = np.array(
        [_T_3857_TO_UTM49N.transform(x0_3857 + px * mpp_3857, y0_3857 - py * mpp_3857) for px, py in pts_px],
        dtype=np.float64,
    )
    H_patch_to_utm, _ = cv2.findHomography(pts_px, pts_utm)
    H_utm_to_patch, _ = cv2.findHomography(pts_utm, pts_px)
    if H_patch_to_utm is None or H_utm_to_patch is None:
        return None
    mpp_utm = float(np.linalg.norm(pts_utm[1] - pts_utm[0]) / side)

    # Khởi tạo thuần túy từ EXIF gốc (0% phụ thuộc strip_homography.py)
    H_exif_px_to_utm = build_pinhole_prior_px_to_utm(
        rgb_size=fr_in.rgb_size,
        gps_x_utm=fr_in.gps_x_utm,
        gps_y_utm=fr_in.gps_y_utm,
        altitude_m=float(fr_in.lrf_target_distance_m or fr_in.recorded_agl_m),
        gimbal_yaw_deg=fr_in.gimbal_yaw,
        camera_model=fr_in.camera_model,
        dewarp_params=fr_in.dewarp_params,
    )
    H_exif_uav_to_patch = H_utm_to_patch @ H_exif_px_to_utm
    if abs(H_exif_uav_to_patch[2, 2]) < 1e-12:
        return None
    H_exif_uav_to_patch /= H_exif_uav_to_patch[2, 2]

    uav_img = imread_unicode(Path(fr_in.rgb_path))
    if uav_img is None or uav_img.size == 0:
        return None

    uav_warped = cv2.warpPerspective(uav_img, H_exif_uav_to_patch, (side, side), flags=cv2.INTER_AREA)
    uav_mask = cv2.warpPerspective(
        np.full(uav_img.shape[:2], 255, dtype=np.uint8), H_exif_uav_to_patch, (side, side), flags=cv2.INTER_NEAREST
    )
    uav_mask = cv2.erode(uav_mask, np.ones((9, 9), np.uint8))

    ys, xs = np.where(uav_mask > 0)
    if len(xs) < 1000:
        return None
    x1, x2 = int(xs.min()), int(xs.max())
    y1, y2 = int(ys.min()), int(ys.max())
    pad_x = max(10, int(0.08 * (x2 - x1)))
    pad_y = max(10, int(0.08 * (y2 - y1)))
    tx1, tx2 = x1 + pad_x, x2 - pad_x
    ty1, ty2 = y1 + pad_y, y2 - pad_y
    if tx2 - tx1 < 60 or ty2 - ty1 < 60:
        return None

    f_uav = _build_ortho_struct_feature(uav_warped)
    f_can = _build_ortho_struct_feature(canvas)

    tmpl = f_uav[ty1:ty2, tx1:tx2]
    max_shift_px = int(math.ceil(max_shift_m / mpp_utm))
    rx1 = max(0, tx1 - max_shift_px)
    ry1 = max(0, ty1 - max_shift_px)
    rx2 = min(side, tx2 + max_shift_px)
    ry2 = min(side, ty2 + max_shift_px)
    roi = f_can[ry1:ry2, rx1:rx2]
    if roi.shape[0] <= tmpl.shape[0] or roi.shape[1] <= tmpl.shape[1]:
        return None

    res_map = cv2.matchTemplate(roi, tmpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res_map)
    if float(max_val) < min_cc:
        return None
    # Chống trượt chu kỳ (periodic aliasing) của chính phép đối sánh nền bằng ngưỡng biên đỉnh đơn trị:
    # Chỉ chấp nhận khung có mốc thị giác đặc trưng (đường nội bộ, góc block, khoảng hở) có đỉnh NCC vượt đỉnh phụ >= min_peak_margin
    r_excl = max(6, int(round(0.65 / max(mpp_utm, 1e-4))))
    res_sup = res_map.copy()
    px_m, py_m = int(max_loc[0]), int(max_loc[1])
    res_sup[
        max(0, py_m - r_excl) : min(res_sup.shape[0], py_m + r_excl + 1),
        max(0, px_m - r_excl) : min(res_sup.shape[1], px_m + r_excl + 1),
    ] = -1.0
    second_peak = float(res_sup.max()) if res_sup.size > 0 else -1.0
    if (float(max_val) - second_peak) < min_peak_margin:
        return None
    dx0 = float((rx1 + max_loc[0]) - tx1)
    dy0 = float((ry1 + max_loc[1]) - ty1)

    warp_mat = np.array([[1.0, 0.0, dx0], [0.0, 1.0, dy0]], dtype=np.float32)
    try:
        crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-4)
        cc_ecc, warp_mat = cv2.findTransformECC(
            f_uav, f_can, warp_mat, cv2.MOTION_AFFINE, crit, inputMask=uav_mask, gaussFiltSize=3
        )
    except cv2.error:
        cc_ecc = float(max_val)

    if float(cc_ecc) < 0.18:
        return None

    H_delta = np.vstack([warp_mat.astype(np.float64), [0.0, 0.0, 1.0]])
    H_uav_to_patch = H_delta @ H_exif_uav_to_patch
    H_uav_to_utm = H_patch_to_utm @ H_uav_to_patch
    if abs(H_uav_to_utm[2, 2]) < 1e-12:
        return None
    H_uav_to_utm /= H_uav_to_utm[2, 2]
    return H_uav_to_utm, float(cc_ecc)


def run_golden_audit_and_margin_ablation(
    scenario_frames_and_proj: Dict[str, Tuple[str, Sequence[StripFrameInput], Any]],
    grid_index: SpatialGridIndex,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Xây dựng Bộ Hạt giống Vàng ĐỘC LẬP (`Golden Audit Set`, N = 40..50 tấm pin trải đều 4 nhà máy)
    bằng đối sánh thị giác trực tiếp `UAV _W.JPG <-> Orthomosaic (.pmtiles z=21)`
    (`EXIF Pre-Warp + CLAHE/Sobel NCC Peak Margin >= 0.045 + ECC Affine`):
      - Ground-truth `module_id` được chiếu thẳng từ ảnh gốc UAV qua `H_uav_to_utm_ortho` xuống `.gpkg`,
        TUYỆT ĐỐI KHÔNG phụ thuộc vào đầu ra của `strip_homography.py` (chống tự quy chiếu vòng tròn 100%).
      - Đánh giá trên chính đầu ra thật (không chích nhiễu nhân tạo) của pipeline 4.2 + 5.2:
          (1) `Greedy Nearest Neighbor` vs `Dual-Threshold Pruned Hungarian` (`margin = 0.05..0.20`)
          (2) Đo `Top-1 Exact Module-ID Accuracy (%)`, `AUTO_VERIFIED Acc (%)`, `PENDING_QC (%)`,
              `Aliasing Rate (%)` và `Global Duplicate Conflict (%)` trên toàn bộ 49.945 tấm pin 4 nhà máy.
    """
    golden_samples: List[Dict[str, Any]] = []
    plant_quotas = [
        ("TN19_31M", "TN19", 15),
        ("TN19_42M", "TN19", 10),
        ("TNDL_34M", "TNDL", 10),
        ("TT12_39M", "TT12", 5),
        ("BIM2_30M", "BIM2", 10),
    ]

    global_greedy_total = 0
    global_greedy_dups = 0
    global_hung_total = 0
    global_hung_dups = 0

    pm_cache: Dict[str, _SimplePMTilesV3] = {}
    try:
        for sc_id, pcode, quota in plant_quotas:
            if sc_id not in scenario_frames_and_proj:
                continue
            _, frames, strip_proj = scenario_frames_and_proj[sc_id]
            if pcode not in pm_cache:
                pm_path = REPO_ROOT / "data" / "artifacts" / _PMTILES_BY_PLANT[pcode]
                if pm_path.exists():
                    pm_cache[pcode] = _SimplePMTilesV3(pm_path)
            pm = pm_cache.get(pcode)

            collected_for_sc: List[Dict[str, Any]] = []
            used_mids_sc: set[str] = set()

            for fr_in, fr_res in zip(frames, strip_proj.frames):
                n_p = len(fr_res.refined_panel_centers_utm)
                if n_p == 0:
                    continue

                dets = [
                    ProjectedDetectionUTM(
                        det_idx=i,
                        corners_utm=fr_res.refined_panel_corners_utm[i],
                        centroid_utm=tuple(float(v) for v in fr_res.refined_panel_centers_utm[i]),
                    )
                    for i in range(n_p)
                ]

                # Đo xung đột gán trùng trên toàn bộ 4 nhà máy: Greedy vs Hungarian
                g_res = GreedyNearestMatcher(grid_index, allow_duplicate_assignment=True).match_frame(pcode, dets)
                h_res = DualThresholdHungarianMatcher(grid_index).match_frame(
                    pcode, dets, frame_aisle_intrusion_rate=fr_res.aisle_intrusion_rate, frame_qc_flag_pending=fr_res.qc_flag_pending
                )
                g_mids = [m.module_id for m in g_res.matches if m.module_id is not None]
                h_mids = [m.module_id for m in h_res.matches if m.module_id is not None]
                global_greedy_total += len(g_mids)
                global_greedy_dups += len(g_mids) - len(set(g_mids))
                global_hung_total += len(h_mids)
                global_hung_dups += len(h_mids) - len(set(h_mids))

                if len(collected_for_sc) >= quota or pm is None:
                    continue

                # Đăng ký độc lập UAV _W.JPG <-> Orthomosaic (.pmtiles z=21) bằng EXIF Pre-Warp + NCC đơn trị + ECC
                reg = _register_uav_frame_to_pmtiles_ortho(
                    pm, fr_in, z=21, radius_tiles=2, max_shift_m=8.5, min_cc=0.22, min_peak_margin=0.045
                )
                if reg is None:
                    continue
                H_ortho_gt, cc_ecc = reg

                w_img, h_img = float(fr_in.rgb_size[0]), float(fr_in.rgb_size[1])
                clean_mask = fr_res.clean_panel_mask
                per_frame_cap = max(4, math.ceil(quota / 2))
                picked_this_frame = 0

                for i in range(n_p):
                    if len(collected_for_sc) >= quota or picked_this_frame >= per_frame_cap:
                        break
                    if clean_mask is not None and i < len(clean_mask) and not bool(clean_mask[i]):
                        continue
                    if i >= len(fr_in.panel_obbs_px):
                        continue
                    obb_px = np.asarray(fr_in.panel_obbs_px[i], dtype=np.float64)
                    pc_px = obb_px.mean(axis=0)
                    if not (0.16 * w_img <= pc_px[0] <= 0.84 * w_img and 0.16 * h_img <= pc_px[1] <= 0.84 * h_img):
                        continue

                    # Chiếu 4 đỉnh OBB trực tiếp qua H_ortho_gt (ĐỘC LẬP 100% với strip_homography!)
                    hom = np.hstack([obb_px, np.ones((4, 1))]) @ H_ortho_gt.T
                    ortho_corners = hom[:, :2] / hom[:, 2:3]
                    ortho_ctr = ortho_corners.mean(axis=0)

                    cands_gt = grid_index.get_candidates_in_radius(pcode, float(ortho_ctr[0]), float(ortho_ctr[1]), radius_m=0.80)
                    if not cands_gt:
                        continue
                    gt_cand = max(
                        cands_gt,
                        key=lambda c: (
                            compute_skew_iou(ortho_corners, c.corners_utm),
                            -math.hypot(ortho_ctr[0] - c.centroid_utm[0], ortho_ctr[1] - c.centroid_utm[1]),
                        ),
                    )
                    ortho_iou = compute_skew_iou(ortho_corners, gt_cand.corners_utm)
                    if ortho_iou < 0.60:
                        continue
                    if gt_cand.module_id in used_mids_sc:
                        continue
                    used_mids_sc.add(gt_cand.module_id)
                    picked_this_frame += 1

                    collected_for_sc.append(
                        {
                            "sample_id": len(golden_samples) + len(collected_for_sc) + 1,
                            "scenario_id": sc_id,
                            "plant_code": pcode,
                            "image_pair_id": fr_in.image_pair_id,
                            "is_anchor_frame": bool(fr_res.is_boundary_anchor),
                            "aisle_intrusion_rate": float(fr_res.aisle_intrusion_rate),
                            "frame_qc_pending": bool(fr_res.qc_flag_pending),
                            "gt_module_id": gt_cand.module_id,
                            "gt_source": f"UAV_ORTHO_PMTILES_ECC(cc={cc_ecc:.2f},iou={ortho_iou:.2f})",
                            "det_idx_in_frame": i,
                            "frame_dets": dets,
                            "gt_centroid_utm": gt_cand.centroid_utm,
                            "gt_corners_utm": gt_cand.corners_utm,
                        }
                    )
            golden_samples.extend(collected_for_sc)
    finally:
        for pm_obj in pm_cache.values():
            pm_obj.close()

    # Chạy đối chứng Greedy vs Hungarian ở 4 ngưỡng Decision Margin: 0.05, 0.10, 0.15, 0.20
    margin_grid = [0.05, 0.10, 0.15, 0.20]
    margin_rows: List[Dict[str, Any]] = []

    # 1) Greedy Nearest Neighbor Baseline trên Golden Audit Set độc lập
    g_correct = 0
    g_aliased = 0
    g_unmatched = 0
    for s in golden_samples:
        g_sum = GreedyNearestMatcher(grid_index, allow_duplicate_assignment=True).match_frame(s["plant_code"], s["frame_dets"])
        gm = g_sum.matches[s["det_idx_in_frame"]]
        if not gm.is_matched:
            g_unmatched += 1
        elif gm.module_id == s["gt_module_id"]:
            g_correct += 1
        else:
            g_aliased += 1

    n_gold = len(golden_samples)
    greedy_summary = {
        "method": "Greedy_Nearest_Neighbor",
        "n_golden": n_gold,
        "margin_threshold": 0.0,
        "overall_top1_acc_pct": round(100.0 * g_correct / max(n_gold, 1), 2),
        "auto_verified_count": n_gold - g_unmatched,
        "auto_verified_top1_acc_pct": round(100.0 * g_correct / max(n_gold - g_unmatched, 1), 2),
        "pending_qc_count": g_unmatched,
        "pending_qc_rate_pct": round(100.0 * g_unmatched / max(n_gold, 1), 2),
        "aliasing_rate_pct": round(100.0 * g_aliased / max(n_gold, 1), 2),
        "global_duplicate_conflict_rate_pct": round(100.0 * global_greedy_dups / max(global_greedy_total, 1), 3),
    }

    # 2) Dual-Threshold Pruned Hungarian trên 4 ngưỡng Decision Margin
    best_hung_summary: Dict[str, Any] = {}
    for m_thr in margin_grid:
        matcher = DualThresholdHungarianMatcher(grid_index=grid_index, min_margin=m_thr)
        tot_correct = 0
        auto_cnt = 0
        auto_correct = 0
        pending_cnt = 0
        pending_caught_errors = 0
        aliased_auto = 0
        aliased_all = 0

        for s in golden_samples:
            h_sum = matcher.match_frame(
                s["plant_code"],
                s["frame_dets"],
                frame_aisle_intrusion_rate=s["aisle_intrusion_rate"],
                frame_qc_flag_pending=s["frame_qc_pending"],
            )
            hm = h_sum.matches[s["det_idx_in_frame"]]
            is_right = bool(hm.is_matched and hm.module_id == s["gt_module_id"])
            if is_right:
                tot_correct += 1
            elif hm.is_matched:
                aliased_all += 1

            if hm.qc_status == "AUTO_VERIFIED":
                auto_cnt += 1
                if is_right:
                    auto_correct += 1
                else:
                    aliased_auto += 1
            else:
                pending_cnt += 1
                if not is_right:
                    pending_caught_errors += 1

        row = {
            "method": f"Pruned_Hungarian_margin_{m_thr:.2f}",
            "n_golden": n_gold,
            "margin_threshold": m_thr,
            "overall_top1_acc_pct": round(100.0 * tot_correct / max(n_gold, 1), 2),
            "auto_verified_count": auto_cnt,
            "auto_verified_top1_acc_pct": round(100.0 * auto_correct / max(auto_cnt, 1), 2),
            "pending_qc_count": pending_cnt,
            "pending_qc_rate_pct": round(100.0 * pending_cnt / max(n_gold, 1), 2),
            "aliasing_rate_pct": round(100.0 * aliased_auto / max(auto_cnt, 1), 2),
            "global_duplicate_conflict_rate_pct": round(100.0 * global_hung_dups / max(global_hung_total, 1), 3),
            "aliasing_rate_auto_pct": round(100.0 * aliased_auto / max(auto_cnt, 1), 2),
            "aliasing_rate_all_pct": round(100.0 * aliased_all / max(n_gold, 1), 2),
            "errors_caught_by_qc": pending_caught_errors,
        }
        margin_rows.append(row)
        if abs(m_thr - 0.15) < 1e-6:
            best_hung_summary = row

    comparison_rows = [
        {
            **greedy_summary,
            "aliasing_rate_auto_pct": greedy_summary["aliasing_rate_pct"],
            "aliasing_rate_all_pct": greedy_summary["aliasing_rate_pct"],
            "errors_caught_by_qc": 0,
        },
        *margin_rows,
    ]
    return best_hung_summary, comparison_rows, golden_samples


def run_all_panels_margin_sensitivity(
    scenario_frames_and_proj: Dict[str, Tuple[str, Sequence[StripFrameInput], Any]],
    grid_index: SpatialGridIndex,
) -> List[Dict[str, Any]]:
    """
    Khảo sát độ nhạy Decision Margin (0.05, 0.10, 0.15, 0.20, 0.30, 0.40) trên TOÀN BỘ
    các tấm pin chiếu thực tế của 4 nhà máy (~49.945 tấm khớp), đồng bộ 100% giữa script,
    CSV, JSON và Hình 1b.
    """
    matcher = DualThresholdHungarianMatcher(grid_index=grid_index, min_margin=0.0)
    all_matched: List[Tuple[float, float, float, bool]] = []  # (margin, iou, err_cm, base_gate_ok)

    for sc_id, (pcode, frames, strip_proj) in scenario_frames_and_proj.items():
        for fr_res in strip_proj.frames:
            n_p = len(fr_res.refined_panel_centers_utm)
            if n_p == 0:
                continue
            dets = [
                ProjectedDetectionUTM(
                    det_idx=i,
                    corners_utm=fr_res.refined_panel_corners_utm[i],
                    centroid_utm=tuple(float(v) for v in fr_res.refined_panel_centers_utm[i]),
                )
                for i in range(n_p)
            ]
            h_sum = matcher.match_frame(
                pcode,
                dets,
                frame_aisle_intrusion_rate=fr_res.aisle_intrusion_rate,
                frame_qc_flag_pending=fr_res.qc_flag_pending,
            )
            for hm in h_sum.matches:
                if not hm.is_matched:
                    continue
                base_ok = (
                    hm.spatial_iou >= 0.50
                    and hm.centroid_error_cm < 52.4
                    and fr_res.aisle_intrusion_rate <= 0.08
                    and not fr_res.qc_flag_pending
                )
                all_matched.append((hm.hungarian_margin, hm.spatial_iou, hm.centroid_error_cm, base_ok))

    arr_m = np.array([x[0] for x in all_matched], dtype=np.float64)
    arr_iou = np.array([x[1] for x in all_matched], dtype=np.float64)
    arr_err = np.array([x[2] for x in all_matched], dtype=np.float64)
    arr_base = np.array([x[3] for x in all_matched], dtype=bool)
    n_tot = len(all_matched)

    rows: List[Dict[str, Any]] = []
    for thr in [0.05, 0.10, 0.15, 0.20, 0.30, 0.40]:
        m_ok = arr_m >= thr
        full_ok = arr_base & m_ok
        rows.append(
            {
                "margin_threshold": thr,
                "n_matched_real_panels": n_tot,
                "margin_only_auto_pct": round(100.0 * float(np.mean(m_ok)), 2) if n_tot else 0.0,
                "margin_only_pending_qc_pct": round(100.0 * float(np.mean(~m_ok)), 2) if n_tot else 0.0,
                "margin_only_mean_iou": round(float(np.mean(arr_iou[m_ok])), 4) if np.any(m_ok) else 0.0,
                "margin_only_median_cm": round(float(np.median(arr_err[m_ok])), 2) if np.any(m_ok) else 0.0,
                "margin_only_p95_cm": round(float(np.percentile(arr_err[m_ok], 95)), 2) if np.any(m_ok) else 0.0,
                "full_dual_gate_auto_pct": round(100.0 * float(np.mean(full_ok)), 2) if n_tot else 0.0,
                "full_dual_gate_p95_cm": round(float(np.percentile(arr_err[full_ok], 95)), 2) if np.any(full_ok) else 0.0,
            }
        )
    return rows


def run_complexity_scaling_benchmark(grid_index: SpatialGridIndex) -> List[Dict[str, Any]]:
    """
    Chứng minh thực nghiệm độ phức tạp thuật toán trên lưới thật TN19 (N = 36.739 tấm pin):
      - Pruned Component Hungarian O(sum m_c^3) + KD-Tree O(M log N)
      - Dense Matrix Hungarian O(M^2 * N_sub)
      - Greedy Nearest Neighbor O(M log N)
    """
    pdata = grid_index._get_plant("TN19")
    rng = np.random.default_rng(42)
    matcher = DualThresholdHungarianMatcher(grid_index=grid_index)
    greedy = GreedyNearestMatcher(grid_index=grid_index)

    rows: List[Dict[str, Any]] = []
    sizes = [10, 50, 150, 300, 500, 1000]
    # Lấy trước danh sách candidate từ 1 vùng liên tục để đo công bằng Dense vs Pruned
    all_cands = pdata.candidates

    for m_size in sizes:
        sel = all_cands[:m_size]
        dets: List[ProjectedDetectionUTM] = []
        for idx, c in enumerate(sel):
            # Nhiễu biên thực địa ~22 cm giúp tạo cụm liên thông cạnh tranh (max_component_size > 1)
            noise = rng.normal(0.0, 0.22, size=(1, 2))
            corners = c.corners_utm + noise
            dets.append(
                ProjectedDetectionUTM(
                    det_idx=idx,
                    corners_utm=corners,
                    centroid_utm=(float(corners[:, 0].mean()), float(corners[:, 1].mean())),
                )
            )

        # Warmup & đo Pruned Hungarian
        h_sum = matcher.match_frame("TN19", dets)
        g_sum = greedy.match_frame("TN19", dets)

        # Với Dense Hungarian O(M^2 * N), đo trực tiếp trên 1 Block điển hình N_dense = 5000 tấm
        n_dense = min(len(all_cands), 5000)
        _, dense_ms = solve_dense_hungarian_benchmark(dets, all_cands[:n_dense])

        speedup = dense_ms / max(h_sum.elapsed_ms, 0.01)
        rows.append(
            {
                "n_detections_M": m_size,
                "n_plant_modules_N": len(all_cands),
                "n_dense_subset_cols": n_dense,
                "pruned_hungarian_ms": round(h_sum.elapsed_ms, 2),
                "dense_hungarian_ms": round(dense_ms, 2),
                "greedy_nearest_ms": round(g_sum.elapsed_ms, 2),
                "speedup_vs_dense_x": round(speedup, 2),
                "n_components": h_sum.n_components,
                "max_component_size": h_sum.max_component_size,
            }
        )
    return rows


def run_live_postgis_trigger_audit() -> Dict[str, Any]:
    """Chạy kiểm toán 6 kịch bản đồng bộ an toàn thời gian trực tiếp trên PostgreSQL/PostGIS."""
    from modules.module2_uav_thermal_ai.mapping.test_hungarian_multiview import (
        _get_live_postgis_dsn,
        test_postgis_trigger_time_safety_multifault_and_qc_lifecycle,
    )

    dsn = _get_live_postgis_dsn()
    if dsn is None:
        return {"postgis_available": False, "all_6_invariants_passed": False, "elapsed_ms": 0.0}

    t0 = time.perf_counter()
    test_postgis_trigger_time_safety_multifault_and_qc_lifecycle()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "postgis_available": True,
        "all_6_invariants_passed": True,
        "scenarios_verified": [
            "1_LATEST_CAMPAIGN_INSERT_SYNC",
            "2_MULTIFAULT_SEVERITY_PRECEDENCE",
            "3_HISTORICAL_CAMPAIGN_NO_OVERWRITE_MAX_DATE",
            "4_QC_HUMAN_CORRECTED_OLD_TO_NEW_MODULE",
            "5_QC_REJECTED_REVERT_TO_NORMAL_COA1",
            "6_CAMPAIGN_COMPLETION_RECONCILE_NO_DB_GHOST",
        ],
        "elapsed_ms": round(elapsed_ms, 2),
    }


def _load_yolo_obb_gt(label_path: Path, img_w: int, img_h: int) -> Tuple[np.ndarray, List[int]]:
    if not label_path.exists():
        return np.empty((0, 4, 2), dtype=np.float64), []
    boxes = []
    clss = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 9:
            continue
        clss.append(int(float(parts[0])))
        coords = [float(x) for x in parts[1:9]]
        pts = np.array(
            [
                [coords[0] * img_w, coords[1] * img_h],
                [coords[2] * img_w, coords[3] * img_h],
                [coords[4] * img_w, coords[5] * img_h],
                [coords[6] * img_w, coords[7] * img_h],
            ],
            dtype=np.float64,
        )
        boxes.append(pts)
    if not boxes:
        return np.empty((0, 4, 2), dtype=np.float64), []
    return np.asarray(boxes, dtype=np.float64), clss


def _evaluate_obb_predictions_ap50(
    gt_records: Sequence[Tuple[np.ndarray, List[int]]],
    pred_records: Sequence[Tuple[np.ndarray, List[int], List[float]]],
    num_classes: int,
    iou_thr: float = 0.50,
) -> Dict[str, float]:
    """Tính Precision, Recall, F1 và mAP@50 (Skew-IoU@50) chuẩn xác, độc lập backend (PyTorch / ONNX)."""
    tp_total = 0
    fp_total = 0
    fn_total = 0
    class_ap: List[float] = []

    for cls_id in range(num_classes):
        all_preds: List[Tuple[float, int, np.ndarray]] = []
        gt_by_img: Dict[int, List[np.ndarray]] = {}
        n_gt_cls = 0

        for img_i, ((gt_b, gt_c), (pr_b, pr_c, pr_s)) in enumerate(zip(gt_records, pred_records)):
            g_list = [gt_b[k] for k in range(len(gt_c)) if gt_c[k] == cls_id]
            gt_by_img[img_i] = g_list
            n_gt_cls += len(g_list)
            for k in range(len(pr_c)):
                if pr_c[k] == cls_id:
                    all_preds.append((float(pr_s[k]), img_i, pr_b[k]))

        if n_gt_cls == 0:
            continue

        all_preds.sort(key=lambda x: x[0], reverse=True)
        matched_gt = {img_i: np.zeros(len(g_list), dtype=bool) for img_i, g_list in gt_by_img.items()}
        tps = np.zeros(len(all_preds), dtype=np.float64)
        fps = np.zeros(len(all_preds), dtype=np.float64)

        for idx_p, (_, img_i, p_box) in enumerate(all_preds):
            g_list = gt_by_img[img_i]
            best_iou = 0.0
            best_g = -1
            for g_j, g_box in enumerate(g_list):
                if matched_gt[img_i][g_j]:
                    continue
                iou = compute_skew_iou(p_box, g_box)
                if iou > best_iou:
                    best_iou = iou
                    best_g = g_j
            if best_iou >= iou_thr and best_g >= 0:
                matched_gt[img_i][best_g] = True
                tps[idx_p] = 1.0
            else:
                fps[idx_p] = 1.0

        tp_c = int(tps.sum())
        fp_c = int(fps.sum())
        tp_total += tp_c
        fp_total += fp_c
        fn_total += max(0, n_gt_cls - tp_c)

        cum_tp = np.cumsum(tps)
        cum_fp = np.cumsum(fps)
        rec = cum_tp / max(n_gt_cls, 1)
        prec = cum_tp / np.maximum(cum_tp + cum_fp, 1e-12)
        # 101-point interpolated AP (chuẩn COCO/Ultralytics)
        ap = 0.0
        for r_thr in np.linspace(0.0, 1.0, 101):
            p_at_r = prec[rec >= r_thr]
            ap += float(p_at_r.max()) if p_at_r.size > 0 else 0.0
        class_ap.append(ap / 101.0)

    precision = tp_total / max(tp_total + fp_total, 1)
    recall = tp_total / max(tp_total + fn_total, 1)
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 1e-12 else 0.0
    map50 = float(np.mean(class_ap)) if class_ap else 0.0
    return {
        "precision_pct": round(precision * 100.0, 2),
        "recall_pct": round(recall * 100.0, 2),
        "f1_pct": round(f1 * 100.0, 2),
        "map50_pct": round(map50 * 100.0, 2),
        "tp": tp_total,
        "fp": fp_total,
        "fn": fn_total,
    }


def run_task5_2b_onnx_pipeline_and_hardagc(
    grid_index: SpatialGridIndex,
    ai2a_pt: YOLO,
    ai2b_pt: YOLO,
    dirp_decoder: DJIDirpDecoder,
    tn19_frames_sample: Sequence[StripFrameInput],
) -> Dict[str, Any]:
    """
    Thực nghiệm Đầu việc 5.2B (3 hạng mục tối ưu không phần cứng nhúng & xử lý bão hòa AGC):
      1. Xuất AI 2A & AI 2B sang ONNX Runtime (FP32 & INT8 Dynamic trên CPU Laptop),
         đo dung lượng (MB), độ trễ (ms/ảnh) và ΔmAP@50.
      2. Đo thông lượng Đường ống Producer–Consumer 3 Giai đoạn vs Tuần tự 1 Luồng trong `redis_consumer.py`.
      3. Tái tạo ảnh Ironbow động từ ma trận 16-bit `libdirp` trên 56 ảnh `HardAGC_39M_TT12`.
    """
    print("\n[INFO] --- ĐẦU VIỆC 5.2B: ONNX Runtime, Producer-Consumer 3 Giai đoạn & HardAGC 16-bit Ironbow ---")

    # 1) Export ONNX FP32 + INT8 Dynamic Quantization (trực tiếp bằng torch.onnx.export, không gọi AutoUpdate)
    onnx_results: List[Dict[str, Any]] = []
    import onnx
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic

    model_specs = [
        ("AI_2A_RGB_Panel", WEIGHTS_AI2A, 1024, RGB_VAL_IMAGES, RGB_VAL_LABELS, 1, 12, 0.35),
        ("AI_2B_Thermal_4Class", WEIGHTS_AI2B, 640, THERMAL_VAL_IMAGES, THERMAL_VAL_LABELS, 4, 30, 0.25),
    ]

    for tag, pt_path, imgsz, img_dir, lbl_dir, n_cls, n_eval, conf_thr in model_specs:
        onnx_fp32_path = pt_path.with_suffix(".onnx")
        onnx_int8_path = pt_path.with_name(pt_path.stem + "_int8.onnx")

        if not onnx_fp32_path.exists():
            print(f"[INFO] Xuất {tag} -> {onnx_fp32_path.name} (imgsz={imgsz}, dynamic batch)...")
            m_tmp = YOLO(str(pt_path), task="obb")
            m_tmp.fuse()
            net = m_tmp.model.eval().cpu()
            net.model[-1].export = True
            net.model[-1].dynamic = False
            dummy = torch.zeros(1, 3, imgsz, imgsz, dtype=torch.float32)
            torch.onnx.export(
                net,
                dummy,
                str(onnx_fp32_path),
                opset_version=17,
                input_names=["images"],
                output_names=["output0"],
                dynamic_axes={"images": {0: "batch"}, "output0": {0: "batch"}},
                dynamo=False,
            )
            proto = onnx.load(str(onnx_fp32_path))
            meta_pairs = [
                ("stride", str(int(max(net.stride)))),
                ("task", "obb"),
                ("names", str(dict(net.names))),
                ("imgsz", f"[{imgsz}, {imgsz}]"),
                ("batch", "1"),
            ]
            for k, v in meta_pairs:
                p_prop = proto.metadata_props.add()
                p_prop.key = k
                p_prop.value = v
            onnx.save(proto, str(onnx_fp32_path))

        if not onnx_int8_path.exists():
            print(f"[INFO] Lượng tử hóa INT8 Dynamic {tag} -> {onnx_int8_path.name}...")
            quantize_dynamic(
                model_input=str(onnx_fp32_path),
                model_output=str(onnx_int8_path),
                weight_type=QuantType.QUInt8,
            )
            # Bảo toàn metadata Ultralytics trên tệp INT8
            proto_q = onnx.load(str(onnx_int8_path))
            existing_keys = {p.key for p in proto_q.metadata_props}
            proto_src = onnx.load(str(onnx_fp32_path))
            for p_src in proto_src.metadata_props:
                if p_src.key not in existing_keys:
                    p_dst = proto_q.metadata_props.add()
                    p_dst.key = p_src.key
                    p_dst.value = p_src.value
            onnx.save(proto_q, str(onnx_int8_path))

        # Nạp mẫu ảnh Valid thực tế để đo tốc độ CPU + ΔmAP@50
        sample_imgs_paths = sorted(img_dir.glob("*.jpg"))[:n_eval]
        sample_imgs = [imread_unicode(p) for p in sample_imgs_paths]
        gt_recs = []
        for p, im in zip(sample_imgs_paths, sample_imgs):
            h_i, w_i = im.shape[:2]
            gt_recs.append(_load_yolo_obb_gt(lbl_dir / f"{p.stem}.txt", w_i, h_i))

        pt_map50_ref: Optional[float] = None
        pt_lat_ref: Optional[float] = None

        for fmt_name, w_path in [
            ("PyTorch_FP32", pt_path),
            ("ONNX_Runtime_FP32", onnx_fp32_path),
            ("ONNX_Runtime_INT8", onnx_int8_path),
        ]:
            m_eval = YOLO(str(w_path), task="obb")
            # Warmup 1 ảnh
            _ = m_eval.predict(source=[sample_imgs[0]], imgsz=imgsz, conf=conf_thr, rect=False, verbose=False)

            t0 = time.perf_counter()
            pr_recs = []
            for im in sample_imgs:
                r = m_eval.predict(source=[im], imgsz=imgsz, conf=conf_thr, rect=False, verbose=False)[0]
                if r.obb is not None and len(r.obb) > 0:
                    pr_recs.append(
                        (
                            r.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64),
                            [int(c) for c in r.obb.cls.detach().cpu().numpy().tolist()],
                            [float(c) for c in r.obb.conf.detach().cpu().numpy().tolist()],
                        )
                    )
                else:
                    pr_recs.append((np.empty((0, 4, 2), dtype=np.float64), [], []))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            lat_ms = elapsed_ms / max(len(sample_imgs), 1)
            fps = 1000.0 / max(lat_ms, 1e-6)
            metrics = _evaluate_obb_predictions_ap50(gt_recs, pr_recs, num_classes=n_cls)
            size_mb = w_path.stat().st_size / (1024.0 * 1024.0)

            if fmt_name == "PyTorch_FP32":
                pt_map50_ref = metrics["map50_pct"]
                pt_lat_ref = lat_ms

            onnx_results.append(
                {
                    "model": tag,
                    "format": fmt_name,
                    "size_mb": round(size_mb, 2),
                    "latency_ms_per_img": round(lat_ms, 2),
                    "fps_cpu": round(fps, 2),
                    "speedup_vs_pt_x": round((pt_lat_ref or lat_ms) / max(lat_ms, 1e-6), 2),
                    "eval_images": len(sample_imgs),
                    "map50_pct": metrics["map50_pct"],
                    "delta_map50_pct": round(metrics["map50_pct"] - (pt_map50_ref or metrics["map50_pct"]), 2),
                    "f1_pct": metrics["f1_pct"],
                }
            )
            print(
                f"  [{tag} | {fmt_name:18s}] size={size_mb:5.2f}MB | {lat_ms:6.1f} ms/img ({fps:5.2f} FPS) | "
                f"mAP@50={metrics['map50_pct']:5.2f}% (Δ={onnx_results[-1]['delta_map50_pct']:+.2f}%)"
            )

    # 2) Đo thông lượng Đường ống Producer–Consumer 3 Giai đoạn vs Tuần tự 1 Luồng
    # Sử dụng chính ONNX FP32 trên 8 cặp ảnh thật liên tiếp của TN19_31M
    bench_frames = list(tn19_frames_sample[:8])
    job_pairs: List[Dict[str, Any]] = []
    for idx, fr in enumerate(bench_frames, start=1):
        tp = resolve_paired_thermal_path(Path(fr.rgb_path), camera_model="DJI_ZH20T") if fr.rgb_path else None
        job_pairs.append(
            {
                "image_pair_id": fr.image_pair_id,
                "strip_sequence_idx": idx,
                "rgb_path": fr.rgb_path,
                "thermal_path": str(tp) if tp else None,
                "gps_x_utm": fr.gps_x_utm,
                "gps_y_utm": fr.gps_y_utm,
                "recorded_agl_m": fr.recorded_agl_m,
                "lrf_target_distance_m": fr.lrf_target_distance_m,
                "gimbal_yaw": fr.gimbal_yaw,
                "gimbal_pitch": fr.gimbal_pitch,
                "rtk_fix_flag": fr.rtk_fix_flag,
                "dewarp_applied_in_camera": fr.dewarp_applied_in_camera,
                "dewarp_params": fr.dewarp_params,
            }
        )
    bench_job = {
        "job_id": str(uuid.uuid4()),
        "campaign_id": str(uuid.uuid4()),
        "plant_id": 1,
        "plant_code": "TN19",
        "uav_camera_model": "DJI_ZH20T",
        "strip_id": "TN19_31M_BENCH_5_2B",
        "env_params": {
            "irradiance_wm2": 850.0,
            "ambient_temp_c": 32.0,
            "wind_speed_ms": 2.5,
            "relative_humidity_pct": 70.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85,
        },
        "image_pairs": job_pairs,
    }

    ai2a_onnx = WEIGHTS_AI2A.with_suffix(".onnx")
    ai2b_onnx = WEIGHTS_AI2B.with_suffix(".onnx")
    pipeline_rt = RealAIStripPipeline(
        grid_index=grid_index,
        ai2a_weights_path=ai2a_onnx if ai2a_onnx.exists() else WEIGHTS_AI2A,
        ai2b_weights_path=ai2b_onnx if ai2b_onnx.exists() else WEIGHTS_AI2B,
        zh20t_aligner_json=ALIGN_DIR / "zh20t_dual_sensor_homography.json",
        m2ea_aligner_json=ALIGN_DIR / "m2ea_dual_sensor_homography.json",
        io_workers=4,
        batch_size=4,
    )
    print(f"[INFO] Đo thông lượng Đường ống trên {len(job_pairs)} cặp ảnh thật (ONNX Runtime CPU)...")
    _, diag_seq = pipeline_rt.run_strip_sequential(bench_job)
    _, diag_pipe = pipeline_rt.run_strip_pipelined(bench_job)

    seq_tps = float(diag_seq["throughput_pairs_per_sec"])
    pipe_tps = float(diag_pipe["throughput_pairs_per_sec"])
    pipeline_bench = {
        "n_pairs_tested": len(job_pairs),
        "backend": "ONNX_Runtime_FP32_CPU_Laptop",
        "sequential_total_ms": diag_seq["total_ms"],
        "sequential_pairs_per_sec": seq_tps,
        "sequential_min_per_1000_pairs": round((1000.0 / max(seq_tps, 1e-6)) / 60.0, 2),
        "pipelined_total_ms": diag_pipe["total_ms"],
        "pipelined_pairs_per_sec": pipe_tps,
        "pipelined_min_per_1000_pairs": round((1000.0 / max(pipe_tps, 1e-6)) / 60.0, 2),
        "speedup_pct": round(100.0 * (pipe_tps - seq_tps) / max(seq_tps, 1e-6), 2),
    }
    print(
        f"  [Throughput] Sequential={seq_tps:.2f} pairs/s ({pipeline_bench['sequential_min_per_1000_pairs']} min/1000) | "
        f"3-Stage Pipelined={pipe_tps:.2f} pairs/s ({pipeline_bench['pipelined_min_per_1000_pairs']} min/1000) | "
        f"Δ={pipeline_bench['speedup_pct']:+.1f}%"
    )

    # 3) Tái tạo ảnh Ironbow động từ ma trận nhiệt độ 16-bit libdirp trên đủ 56 ảnh HardAGC_39M_TT12
    print("[INFO] Kiểm chứng tái tạo 16-bit libdirp Dynamic Ironbow trên 56 ảnh HardAGC_39M_TT12...")
    raw_tt12_index = {p.name.upper(): p for p in (RAW_BASE / "Thiên Tân").rglob("*_T.JPG")}
    tt_test_imgs = sorted(THERMAL_TEST_IMAGES.glob("ThienTan__GSD3__*"))

    gt_tt: List[Tuple[np.ndarray, List[int]]] = []
    preds_8bit: List[Tuple[np.ndarray, List[int], List[float]]] = []
    preds_16bit_dyn: List[Tuple[np.ndarray, List[int], List[float]]] = []
    preds_16bit_wide: List[Tuple[np.ndarray, List[int], List[float]]] = []
    visual_examples: List[Dict[str, Any]] = []

    for img_p in tt_test_imgs:
        orig_name = img_p.name.split("__")[-1].upper()
        rjpeg_p = raw_tt12_index.get(orig_name)
        im_8bit = imread_unicode(img_p)
        h_i, w_i = im_8bit.shape[:2]
        gt_b, gt_c = _load_yolo_obb_gt(THERMAL_TEST_LABELS / f"{img_p.stem}.txt", w_i, h_i)
        gt_tt.append((gt_b, gt_c))

        # Suy luận trên ảnh 8-bit AGC gốc của camera
        r8 = ai2b_pt.predict(source=[im_8bit], imgsz=640, conf=0.25, verbose=False)[0]
        if r8.obb is not None and len(r8.obb) > 0:
            p8 = (
                r8.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64),
                [int(c) for c in r8.obb.cls.detach().cpu().numpy().tolist()],
                [float(c) for c in r8.obb.conf.detach().cpu().numpy().tolist()],
            )
        else:
            p8 = (np.empty((0, 4, 2), dtype=np.float64), [], [])
        preds_8bit.append(p8)

        # Giải mã 16-bit libdirp thật & tái tạo Ironbow động loại bỏ vùng nước lạnh
        im_16_dyn = im_8bit
        im_16_wide = im_8bit
        if rjpeg_p is not None and rjpeg_p.exists():
            t_map, _ = dirp_decoder.measure_celsius(
                str(rjpeg_p),
                env=ThermalEnvParams(recorded_agl_m=39.0, emissivity=0.85),
                allow_physics_fallback=True,
            )
            # Biến thể A: Panel-Band Dynamic Ironbow (bỏ 20% nền nước lạnh dưới thấp, kẹp dải 14..42°C)
            im_16_dyn = render_dynamic_ironbow_from_celsius(t_map, p_low=20.0, p_high=99.7, min_span_c=14.0, max_span_c=42.0)
            # Biến thể B: High-Contrast Hotspot Ironbow (p_low=35%, khóa chặt dải tấm pin 12..32°C)
            im_16_wide = render_dynamic_ironbow_from_celsius(t_map, p_low=35.0, p_high=99.8, min_span_c=12.0, max_span_c=32.0)

        r16a = ai2b_pt.predict(source=[im_16_dyn], imgsz=640, conf=0.25, verbose=False)[0]
        p16a = (
            (
                r16a.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64),
                [int(c) for c in r16a.obb.cls.detach().cpu().numpy().tolist()],
                [float(c) for c in r16a.obb.conf.detach().cpu().numpy().tolist()],
            )
            if (r16a.obb is not None and len(r16a.obb) > 0)
            else (np.empty((0, 4, 2), dtype=np.float64), [], [])
        )
        preds_16bit_dyn.append(p16a)

        r16b = ai2b_pt.predict(source=[im_16_wide], imgsz=640, conf=0.25, verbose=False)[0]
        p16b = (
            (
                r16b.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64),
                [int(c) for c in r16b.obb.cls.detach().cpu().numpy().tolist()],
                [float(c) for c in r16b.obb.conf.detach().cpu().numpy().tolist()],
            )
            if (r16b.obb is not None and len(r16b.obb) > 0)
            else (np.empty((0, 4, 2), dtype=np.float64), [], [])
        )
        preds_16bit_wide.append(p16b)

        if len(gt_c) > 0:
            # Ưu tiên tuyệt đối các khung ảnh mà 16-bit Dynamic Ironbow cứu sống hộp lỗi bị 8-bit AGC bỏ sót!
            tp8 = sum(1 for pb in p8[0] if any(compute_skew_iou(pb, gb) >= 0.50 for gb in gt_b))
            tp16 = sum(1 for pb in p16a[0] if any(compute_skew_iou(pb, gb) >= 0.50 for gb in gt_b))
            visual_examples.append(
                {
                    "name": orig_name,
                    "im_8bit": im_8bit,
                    "im_16bit": im_16_dyn,
                    "gt_boxes": gt_b,
                    "p8_boxes": p8[0],
                    "p16_boxes": p16a[0],
                    "gain_tp": tp16 - tp8,
                    "tp16": tp16,
                }
            )

    m_8bit = _evaluate_obb_predictions_ap50(gt_tt, preds_8bit, num_classes=4)
    m_16_dyn = _evaluate_obb_predictions_ap50(gt_tt, preds_16bit_dyn, num_classes=4)
    m_16_wide = _evaluate_obb_predictions_ap50(gt_tt, preds_16bit_wide, num_classes=4)
    # Hợp nhất (Union/Ensemble 8-bit + 16-bit Dynamic Ironbow) kiểm tra trần Recall
    preds_hybrid = []
    for (b1, c1, s1), (b2, c2, s2) in zip(preds_8bit, preds_16bit_dyn):
        if len(b1) == 0:
            preds_hybrid.append((b2, c2, s2))
        elif len(b2) == 0:
            preds_hybrid.append((b1, c1, s1))
        else:
            # Gộp NMS nhẹ theo Skew-IoU > 0.45
            keep_b, keep_c, keep_s = list(b1), list(c1), list(s1)
            for j in range(len(b2)):
                dup = any(compute_skew_iou(b2[j], kb) > 0.45 and c2[j] == kc for kb, kc in zip(keep_b, keep_c))
                if not dup:
                    keep_b.append(b2[j])
                    keep_c.append(c2[j])
                    keep_s.append(s2[j])
            preds_hybrid.append((np.asarray(keep_b, dtype=np.float64), keep_c, keep_s))
    m_hybrid = _evaluate_obb_predictions_ap50(gt_tt, preds_hybrid, num_classes=4)

    hardagc_summary = {
        "n_images": len(tt_test_imgs),
        "n_gt_boxes": sum(len(c) for _, c in gt_tt),
        "camera_8bit_agc": m_8bit,
        "libdirp_16bit_dynamic_ironbow_p20": m_16_dyn,
        "libdirp_16bit_dynamic_ironbow_p35": m_16_wide,
        "hybrid_8bit_plus_16bit_ironbow": m_hybrid,
    }
    print(f"  [HardAGC_39M_TT12 (56 imgs)] 8-bit AGC:        {m_8bit}")
    print(f"  [HardAGC_39M_TT12 (56 imgs)] 16-bit Ironbow20: {m_16_dyn}")
    print(f"  [HardAGC_39M_TT12 (56 imgs)] 16-bit Ironbow35: {m_16_wide}")
    print(f"  [HardAGC_39M_TT12 (56 imgs)] Hybrid 8+16-bit:  {m_hybrid}")

    visual_examples.sort(key=lambda x: (x.get("gain_tp", 0), x.get("tp16", 0), len(x["p16_boxes"])), reverse=True)
    visual_examples = visual_examples[:2]

    return {
        "onnx_benchmarks": onnx_results,
        "pipeline_throughput": pipeline_bench,
        "hardagc_16bit_ironbow": hardagc_summary,
        "hardagc_visual_examples": visual_examples,
    }


def generate_figures(
    comparison_rows: Sequence[Dict[str, Any]],
    margin_sens_rows: Sequence[Dict[str, Any]],
    multiview_rows: Sequence[Dict[str, Any]],
    complexity_rows: Sequence[Dict[str, Any]],
    task5_2b: Dict[str, Any],
) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9.5, "axes.grid": True, "grid.alpha": 0.3})

    # -------------------------------------------------------------------------
    # Hình 1: Golden Audit Set (Greedy vs Hungarian) & Decision Margin Sensitivity (49.945 panels)
    # -------------------------------------------------------------------------
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.6, 5.2), dpi=160)
    greedy_r = comparison_rows[0]
    hung_015 = next(r for r in comparison_rows if abs(r["margin_threshold"] - 0.15) < 1e-6)
    n_gold = int(greedy_r["n_golden"])

    labels = ["Top-1 Acc\n(AUTO_VERIFIED)", "Top-1 Acc\n(All Golden)", "Aliasing Rate\n(AUTO_VERIFIED)", "Global Dup\nConflict (%)"]
    g_vals = [
        greedy_r["auto_verified_top1_acc_pct"],
        greedy_r["overall_top1_acc_pct"],
        greedy_r["aliasing_rate_auto_pct"],
        greedy_r["global_duplicate_conflict_rate_pct"],
    ]
    h_vals = [
        hung_015["auto_verified_top1_acc_pct"],
        hung_015["overall_top1_acc_pct"],
        hung_015["aliasing_rate_auto_pct"],
        hung_015["global_duplicate_conflict_rate_pct"],
    ]
    x = np.arange(len(labels))
    w = 0.35
    b1 = ax1.bar(x - w / 2, g_vals, w, label="Greedy Nearest Neighbor", color="#ef4444", alpha=0.85)
    b2 = ax1.bar(x + w / 2, h_vals, w, label="Dual-Threshold Hungarian (m=0.15)", color="#2563eb", alpha=0.90)
    for bar in list(b1) + list(b2):
        h_v = bar.get_height()
        fmt = f"{h_v:.2f}%" if h_v < 10.0 else f"{h_v:.1f}%"
        ax1.text(bar.get_x() + bar.get_width() / 2, h_v + 1.2, fmt, ha="center", va="bottom", fontsize=8)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels)
    ax1.set_ylim(0, 114)
    ax1.set_ylabel("Tỷ lệ (%)")
    ax1.set_title(f"(a) Đối chứng Greedy vs Hungarian — Bộ Hạt giống Vàng UAV↔Ortho (N={n_gold})")
    ax1.legend(loc="upper right", fontsize=8.3)

    ms = [r["margin_threshold"] for r in margin_sens_rows]
    p95_vals = [r["margin_only_p95_cm"] for r in margin_sens_rows]
    pend_vals = [r["margin_only_pending_qc_pct"] for r in margin_sens_rows]
    n_tot_p = int(margin_sens_rows[0]["n_matched_real_panels"]) if margin_sens_rows else 0

    l1 = ax2.plot(ms, p95_vals, "o-", color="#2563eb", linewidth=2.2, label="P95 Centroid Error — AUTO_VERIFIED (cm)")
    ax2.set_xlabel("Ngưỡng Biên quyết định (Decision Margin = C_2nd - C_1st)")
    ax2.set_ylabel("Sai số P95 của nhóm AUTO_VERIFIED (cm)", color="#1d4ed8")
    ax2.tick_params(axis="y", labelcolor="#1d4ed8")
    ax2.set_xticks(ms)
    ax2.set_ylim(min(p95_vals) - 4.0, max(p95_vals) + 4.0)
    for xv, yv in zip(ms, p95_vals):
        ax2.text(xv, yv + 0.6, f"{yv:.1f}cm", ha="center", fontsize=8, color="#1d4ed8")

    ax2_r = ax2.twinx()
    ax2_r.grid(False)
    l2 = ax2_r.plot(ms, pend_vals, "s--", color="#f59e0b", linewidth=2.0, label="Tỷ lệ đẩy PENDING_QC bởi Margin (%)")
    ax2_r.set_ylabel("Tỷ lệ đẩy PENDING_QC bởi cổng Margin (%)", color="#b45309")
    ax2_r.tick_params(axis="y", labelcolor="#b45309")
    ax2_r.set_ylim(0.0, max(pend_vals) + 3.0)
    for xv, yp in zip(ms, pend_vals):
        ax2_r.text(xv, yp + 0.45, f"{yp:.1f}%", ha="center", fontsize=8, color="#b45309")

    l3 = ax2.axvline(0.15, color="#16a34a", linestyle=":", linewidth=1.8, label="Ngưỡng chuẩn ĐATN (Margin = 0.15)")
    ax2.set_title(f"(b) Độ nhạy Decision Margin trên {n_tot_p:,} Tấm pin Thực tế (4 Nhà máy)".replace(",", "."))
    lines = l1 + l2 + [l3]
    ax2.legend(lines, [ln.get_label() for ln in lines], loc="upper center", fontsize=8.0, framealpha=0.92)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig1_golden_audit_and_margin_sensitivity.png", dpi=160)
    plt.close(fig)

    # -------------------------------------------------------------------------
    # Hình 2: Multi-View Deduplication & Nadir-Best Selection trên 4 Nhà máy + Stride=1
    # -------------------------------------------------------------------------
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.6, 5.0), dpi=160)
    sc_labels = [r["scenario_id"].replace("_", "\n") for r in multiview_rows]
    raw_c = [r["matched_raw_obs"] for r in multiview_rows]
    agg_c = [r["unique_aggregated_records"] for r in multiview_rows]
    x = np.arange(len(sc_labels))
    ax1.bar(x - 0.18, raw_c, 0.36, label="Quan sát thô đa khung (Matched Raw)", color="#94a3b8")
    ax1.bar(x + 0.18, agg_c, 0.36, label="Bản ghi duy nhất sau Khử trùng lặp", color="#0ea5e9")
    for i, (rv, av) in enumerate(zip(raw_c, agg_c)):
        ax1.text(i - 0.18, rv + 1.5, str(rv), ha="center", fontsize=8)
        ax1.text(i + 0.18, av + 1.5, str(av), ha="center", fontsize=8, fontweight="bold", color="#0369a1")
    ax1.set_xticks(x)
    ax1.set_xticklabels(sc_labels, fontsize=8)
    ax1.set_ylabel("Số lượng bản ghi lỗi nhiệt")
    ax1.set_title("(a) Hiệu quả Khử trùng lặp Đa góc nhìn (Multi-View Deduplication)")
    ax1.legend(fontsize=8.2)

    valid_dist = [r for r in multiview_rows if r["mean_raw_center_dist_px"] > 0]
    if valid_dist:
        d_labels = [r["scenario_id"].replace("_", "\n") for r in valid_dist]
        xd = np.arange(len(d_labels))
        raw_d = [r["mean_raw_center_dist_px"] for r in valid_dist]
        nad_d = [r["mean_nadir_center_dist_px"] for r in valid_dist]
        ax2.bar(xd - 0.18, raw_d, 0.36, label="TB mọi khung quan sát (px)", color="#f97316", alpha=0.82)
        ax2.bar(xd + 0.18, nad_d, 0.36, label="Ảnh đại diện Nadir nhất MIN(dist) (px)", color="#16a34a", alpha=0.90)
        for i, (rd, nd) in enumerate(zip(raw_d, nad_d)):
            red_pct = float(valid_dist[i]["nadir_dist_reduction_pct"])
            if red_pct > 0.05:
                lbl_txt = f"-{red_pct:.0f}%"
            elif red_pct < -0.05:
                lbl_txt = f"+{abs(red_pct):.1f}%"
            else:
                lbl_txt = "0%"
            ax2.text(i + 0.18, nd + 18, lbl_txt, ha="center", fontsize=8, color="#15803d", fontweight="bold")
        ax2.set_xticks(xd)
        ax2.set_xticklabels(d_labels, fontsize=8)
    ax2.set_ylabel("Khoảng cách tâm tấm pin tới tâm quang học RGB (px)")
    ax2.set_title("(b) Tối ưu Góc nhìn Nadir nhất (Giảm méo phối cảnh ảnh cắt minh chứng)")
    ax2.legend(fontsize=8.2)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig2_multiview_dedup_and_nadir_selection.png", dpi=160)
    plt.close(fig)

    # -------------------------------------------------------------------------
    # Hình 3: Độ phức tạp thuật toán O(sum m_c^3) vs O(M^2 N) & Tối ưu 5.2B (ONNX + 3-Stage)
    # -------------------------------------------------------------------------
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.0), dpi=160)
    ms_c = [r["n_detections_M"] for r in complexity_rows]
    t_dense = [r["dense_hungarian_ms"] for r in complexity_rows]
    t_pruned = [r["pruned_hungarian_ms"] for r in complexity_rows]
    t_greedy = [r["greedy_nearest_ms"] for r in complexity_rows]
    ax1.plot(ms_c, t_dense, "o-", color="#ef4444", linewidth=2.2, label="Dense Matrix Hungarian O(M²·N)")
    ax1.plot(ms_c, t_pruned, "s-", color="#2563eb", linewidth=2.2, label="Pruned Component Hungarian O(Σ m_c³)")
    ax1.plot(ms_c, t_greedy, "^--", color="#64748b", linewidth=1.6, label="Greedy Nearest Neighbor O(M log N)")
    ax1.set_yscale("log")
    ax1.set_xlabel("Số hộp phát hiện trên khung / lô (M)")
    ax1.set_ylabel("Thời gian thực thi (ms, thang Log)")
    ax1.set_title("(a) Đối chứng Độ phức tạp Thuật toán trên Lưới 36.739 Tấm TN19")
    ax1.legend(fontsize=8.2)

    onnx_b = task5_2b["onnx_benchmarks"]
    ai2a_rows = [r for r in onnx_b if r["model"] == "AI_2A_RGB_Panel"]
    ai2b_rows = [r for r in onnx_b if r["model"] == "AI_2B_Thermal_4Class"]
    fmts = ["PyTorch\nFP32", "ONNX RT\nFP32", "ONNX RT\nINT8"]
    xo = np.arange(len(fmts))
    la = [r["latency_ms_per_img"] for r in ai2a_rows]
    lb = [r["latency_ms_per_img"] for r in ai2b_rows]
    ax2.bar(xo - 0.18, la, 0.36, label="AI 2A RGB OBB (1024×1024)", color="#3b82f6")
    ax2.bar(xo + 0.18, lb, 0.36, label="AI 2B Thermal OBB (640×640)", color="#f59e0b")
    for i, (va, vb) in enumerate(zip(la, lb)):
        ax2.text(i - 0.18, va + 5, f"{va:.0f}ms", ha="center", fontsize=8)
        ax2.text(i + 0.18, vb + 5, f"{vb:.0f}ms", ha="center", fontsize=8)
    ax2.set_xticks(xo)
    ax2.set_xticklabels(fmts)
    ax2.set_ylabel("Độ trễ suy luận CPU Laptop (ms/ảnh)")
    tp_info = task5_2b["pipeline_throughput"]
    ax2.set_title(
        f"(b) Tối ưu Không Phần cứng Nhúng: ONNX Runtime CPU\n"
        f"(3-Stage Pipelined: {tp_info['pipelined_pairs_per_sec']:.2f} vs Seq {tp_info['sequential_pairs_per_sec']:.2f} cặp/s, {tp_info['speedup_pct']:+.1f}%)"
    )
    ax2.legend(fontsize=8.2)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig3_complexity_and_pipeline_throughput.png", dpi=160)
    plt.close(fig)

    # -------------------------------------------------------------------------
    # Hình 4: HardAGC_39M_TT12 — 8-bit Camera AGC vs 16-bit libdirp Dynamic Ironbow
    # -------------------------------------------------------------------------
    hg = task5_2b["hardagc_16bit_ironbow"]
    vis = task5_2b.get("hardagc_visual_examples", [])
    fig = plt.figure(figsize=(13.2, 6.2), dpi=160)
    gs = fig.add_gridspec(2, 3, height_ratios=[1.15, 1.0])

    # Hàng 1: 3 ô minh họa trực quan (8-bit gốc vs 16-bit Ironbow tái tạo)
    if vis:
        ex = vis[0]
        ax_v1 = fig.add_subplot(gs[0, 0])
        ax_v1.imshow(cv2.cvtColor(ex["im_8bit"], cv2.COLOR_BGR2RGB))
        for b in ex["gt_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v1.plot(pts[:, 0], pts[:, 1], "g-", linewidth=1.6)
        for b in ex["p8_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v1.plot(pts[:, 0], pts[:, 1], "r--", linewidth=1.4)
        ax_v1.set_title(f"8-bit Camera AGC ({ex['name']})\nXanh=GT, Đỏ=Pred", fontsize=8.5)
        ax_v1.axis("off")

        ax_v2 = fig.add_subplot(gs[0, 1])
        ax_v2.imshow(cv2.cvtColor(ex["im_16bit"], cv2.COLOR_BGR2RGB))
        for b in ex["gt_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v2.plot(pts[:, 0], pts[:, 1], "g-", linewidth=1.6)
        for b in ex["p16_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v2.plot(pts[:, 0], pts[:, 1], "c--", linewidth=1.4)
        ax_v2.set_title("16-bit libdirp Dynamic Ironbow\n(Khử nền nước lạnh 25°C)", fontsize=8.5)
        ax_v2.axis("off")

    ax_bar = fig.add_subplot(gs[0, 2] if vis else gs[0, :])
    modes = ["8-bit\nAGC gốc", "16-bit\nIronbow(p20)", "16-bit\nIronbow(p35)", "Hybrid\n8+16-bit"]
    m_list = [
        hg["camera_8bit_agc"],
        hg["libdirp_16bit_dynamic_ironbow_p20"],
        hg["libdirp_16bit_dynamic_ironbow_p35"],
        hg["hybrid_8bit_plus_16bit_ironbow"],
    ]
    xm = np.arange(len(modes))
    rec_v = [m["recall_pct"] for m in m_list]
    map_v = [m["map50_pct"] for m in m_list]
    ax_bar.bar(xm - 0.18, rec_v, 0.36, label="Recall (%)", color="#0ea5e9")
    ax_bar.bar(xm + 0.18, map_v, 0.36, label="mAP@50 (%)", color="#8b5cf6")
    for i, (rv, mv) in enumerate(zip(rec_v, map_v)):
        ax_bar.text(i - 0.18, rv + 1.0, f"{rv:.1f}", ha="center", fontsize=7.5)
        ax_bar.text(i + 0.18, mv + 1.0, f"{mv:.1f}", ha="center", fontsize=7.5)
    ax_bar.set_xticks(xm)
    ax_bar.set_xticklabels(modes, fontsize=8)
    ax_bar.set_ylim(0, max(max(rec_v + map_v) + 14, 60))
    ax_bar.set_ylabel("(%)")
    ax_bar.set_title("HardAGC_39M_TT12 (56 ảnh, ĐMT nổi)")
    ax_bar.legend(fontsize=7.8)

    # Hàng 2: Nếu có thêm mẫu thứ 2 & 3 hiển thị so sánh trực quan
    if len(vis) >= 2:
        ex2 = vis[1]
        ax_v3 = fig.add_subplot(gs[1, 0])
        ax_v3.imshow(cv2.cvtColor(ex2["im_8bit"], cv2.COLOR_BGR2RGB))
        for b in ex2["gt_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v3.plot(pts[:, 0], pts[:, 1], "g-", linewidth=1.6)
        for b in ex2["p8_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v3.plot(pts[:, 0], pts[:, 1], "r--", linewidth=1.4)
        ax_v3.set_title(f"8-bit AGC gốc ({ex2['name']})\nXanh=GT, Đỏ=Pred", fontsize=8.5)
        ax_v3.axis("off")

        ax_v4 = fig.add_subplot(gs[1, 1])
        ax_v4.imshow(cv2.cvtColor(ex2["im_16bit"], cv2.COLOR_BGR2RGB))
        for b in ex2["gt_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v4.plot(pts[:, 0], pts[:, 1], "g-", linewidth=1.6)
        for b in ex2["p16_boxes"]:
            pts = np.vstack([b, b[0]])
            ax_v4.plot(pts[:, 0], pts[:, 1], "c--", linewidth=1.4)
        ax_v4.set_title("16-bit libdirp Dynamic Ironbow\n(Xanh=GT, Cyan=Pred cứu sống)", fontsize=8.5)
        ax_v4.axis("off")

    ax_f1 = fig.add_subplot(gs[1, 2])
    prec_v = [m["precision_pct"] for m in m_list]
    f1_v = [m["f1_pct"] for m in m_list]
    ax_f1.bar(xm - 0.18, prec_v, 0.36, label="Precision (%)", color="#10b981")
    ax_f1.bar(xm + 0.18, f1_v, 0.36, label="F1-Score (%)", color="#f97316")
    for i, (pv, fv) in enumerate(zip(prec_v, f1_v)):
        ax_f1.text(i - 0.18, pv + 1.0, f"{pv:.1f}", ha="center", fontsize=7.5)
        ax_f1.text(i + 0.18, fv + 1.0, f"{fv:.1f}", ha="center", fontsize=7.5)
    ax_f1.set_xticks(xm)
    ax_f1.set_xticklabels(modes, fontsize=8)
    ax_f1.set_ylim(0, max(max(prec_v + f1_v) + 14, 60))
    ax_f1.set_ylabel("(%)")
    ax_f1.set_title("Precision & F1 trên HardAGC_39M_TT12")
    ax_f1.legend(fontsize=7.8)

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig4_hardagc_16bit_ironbow_comparison.png", dpi=160)
    plt.close(fig)


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    keys = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in keys})


def main() -> None:
    t_all = time.perf_counter()
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    print("=== ĐẦU VIỆC 5.2 & 5.2B: KIỂM ĐỊNH ĐỊNH LƯỢNG HUNGARIAN, MULTI-VIEW & POSTGIS SYNC ===")
    grid_index = SpatialGridIndex(str(GPKG_DIR))
    dirp_decoder = DJIDirpDecoder()
    print(f"[INFO] DJI Thermal SDK Native Ready: {dirp_decoder.is_native_sdk_available} ({dirp_decoder.sdk_dir})")

    ai2a_model = YOLO(str(WEIGHTS_AI2A), task="obb")
    ai2b_model = YOLO(str(WEIGHTS_AI2B), task="obb")
    aligners = {
        "DJI_ZH20T": DualSensorAligner.from_json(ALIGN_DIR / "zh20t_dual_sensor_homography.json"),
        "DJI_M2EA": DualSensorAligner.from_json(ALIGN_DIR / "m2ea_dual_sensor_homography.json"),
    }

    # 1) Chạy 6 kịch bản dải bay trên 4 nhà máy + 2 dải liên tiếp đầy đủ stride=1 (TN19_31M & TNDL_34M)
    multiview_rows: List[Dict[str, Any]] = []
    scenario_frames_and_proj: Dict[str, Tuple[str, Sequence[StripFrameInput], Any]] = {}
    tn19_stride1_frames: List[StripFrameInput] = []

    for sc in STRIP_SCENARIOS:
        sc_id = sc["scenario_id"]
        pcode = sc["plant_code"]
        cam = sc["camera_model"]
        frames, ai2a_model = load_or_extract_strip_frames(sc, grid_index, ai2a_model)
        res = run_strip_thermal_multiview_evaluation(
            scenario_id=sc_id,
            plant_code=pcode,
            camera_model=cam,
            frames=frames,
            grid_index=grid_index,
            aligner=aligners[cam],
            ai2b_model=ai2b_model,
            dirp_decoder=dirp_decoder,
        )
        scenario_frames_and_proj[sc_id] = (pcode, frames, res.pop("strip_proj"))
        multiview_rows.append(res)
        print(
            f"  [{sc_id:16s}] frames={res['n_frames']:2d} | raw={res['raw_fault_obs']:3d} -> unique={res['unique_aggregated_records']:2d} "
            f"(dedup={res['dedup_ratio_pct']:5.1f}%, auto={res['auto_verified']:2d}, pend_qc={res['pending_qc']:2d}, "
            f"CF-ID={res['cross_frame_id_agreement_pct']:5.1f}%)"
        )

    # Chạy dải bay liên tiếp FULL stride=1 (~80% chồng lấn, giữ đủ 2 đầu biên!) trên TN19_31M & TNDL_34M
    for sc in [STRIP_SCENARIOS[0], STRIP_SCENARIOS[3]]:
        s1_id = f"{sc['scenario_id']}_STRIDE1"
        s1_frames = load_or_extract_stride1_strip(sc, grid_index, ai2a_model, max_frames=None)
        if sc["scenario_id"] == "TN19_31M":
            tn19_stride1_frames = s1_frames
        res_s1 = run_strip_thermal_multiview_evaluation(
            scenario_id=s1_id,
            plant_code=sc["plant_code"],
            camera_model=sc["camera_model"],
            frames=s1_frames,
            grid_index=grid_index,
            aligner=aligners[sc["camera_model"]],
            ai2b_model=ai2b_model,
            dirp_decoder=dirp_decoder,
        )
        res_s1.pop("strip_proj")
        multiview_rows.append(res_s1)
        print(
            f"  [{s1_id:16s}] frames={res_s1['n_frames']:2d} | raw={res_s1['raw_fault_obs']:3d} -> unique={res_s1['unique_aggregated_records']:2d} "
            f"(dedup={res_s1['dedup_ratio_pct']:5.1f}%, auto={res_s1['auto_verified']:2d}, pend_qc={res_s1['pending_qc']:2d}, "
            f"CF-ID={res_s1['cross_frame_id_agreement_pct']:5.1f}%)"
        )

    # 2) Golden Audit Set độc lập UAV↔Orthomosaic & Decision Margin Sensitivity trên toàn bộ ~49.945 tấm
    print("\n[INFO] Đánh giá Bộ Hạt giống Vàng độc lập UAV↔Orthomosaic (.pmtiles z=21) & Độ nhạy Decision Margin...")
    best_hung, comparison_rows, _ = run_golden_audit_and_margin_ablation(scenario_frames_and_proj, grid_index)
    for r in comparison_rows:
        print(
            f"  [{r['method']:28s}] N={r['n_golden']:2d} | Overall={r['overall_top1_acc_pct']:5.1f}% | "
            f"AUTO_VERIFIED={r['auto_verified_top1_acc_pct']:5.1f}% (n={r['auto_verified_count']}) | "
            f"PENDING_QC={r['pending_qc_rate_pct']:5.1f}% | Aliasing(Auto)={r['aliasing_rate_auto_pct']:4.1f}% | "
            f"DupConflict={r['global_duplicate_conflict_rate_pct']:.3f}%"
        )

    margin_sens_rows = run_all_panels_margin_sensitivity(scenario_frames_and_proj, grid_index)

    # 3) Độ phức tạp thuật toán O(sum m_c^3) vs O(M^2 N)
    print("\n[INFO] Đo độ phức tạp Pruned Component Hungarian vs Dense Hungarian trên TN19 (36.739 tấm)...")
    complexity_rows = run_complexity_scaling_benchmark(grid_index)
    for r in complexity_rows:
        print(
            f"  [M={r['n_detections_M']:4d}] Pruned={r['pruned_hungarian_ms']:6.2f} ms ({r['n_components']:3d} comps, max={r['max_component_size']:2d}) | "
            f"Dense({r['n_dense_subset_cols']})={r['dense_hungarian_ms']:7.2f} ms | Speedup={r['speedup_vs_dense_x']:5.1f}x"
        )

    # 4) Kiểm chứng trực tiếp PostGIS Trigger (6 kịch bản)
    print("\n[INFO] Kiểm chứng trực tiếp PostGIS Trigger trg_sync_module_health_after_inspection...")
    postgis_audit = run_live_postgis_trigger_audit()
    print(f"  [PostGIS Trigger Audit] {postgis_audit}")

    # 5) Đầu việc 5.2B (ONNX Runtime CPU + 3-Stage Producer-Consumer + HardAGC 16-bit Ironbow)
    task5_2b = run_task5_2b_onnx_pipeline_and_hardagc(
        grid_index=grid_index,
        ai2a_pt=ai2a_model,
        ai2b_pt=ai2b_model,
        dirp_decoder=dirp_decoder,
        tn19_frames_sample=tn19_stride1_frames or scenario_frames_and_proj["TN19_31M"][1],
    )

    # 6) Xuất CSV, JSON & 04 Biểu đồ kiểm chứng khoa học
    write_csv(METRICS_DIR / "task5_2_multiview_4plants.csv", multiview_rows)
    write_csv(METRICS_DIR / "task5_2_golden_audit_and_margin_ablation.csv", comparison_rows)
    write_csv(METRICS_DIR / "task5_2_margin_sensitivity_49945_panels.csv", margin_sens_rows)
    write_csv(METRICS_DIR / "task5_2_complexity_scaling.csv", complexity_rows)
    write_csv(METRICS_DIR / "task5_2b_onnx_benchmarks.csv", task5_2b["onnx_benchmarks"])

    generate_figures(comparison_rows, margin_sens_rows, multiview_rows, complexity_rows, task5_2b)

    summary_payload = {
        "task": "5.2 & 5.2B — Dual-Threshold Hungarian, Multi-View Observation Aggregation, Time-Safe PostGIS Sync & Zero-Hardware Runtime Optimization",
        "elapsed_total_sec": round(time.perf_counter() - t_all, 2),
        "dji_sdk_native_ready": dirp_decoder.is_native_sdk_available,
        "multiview_4plants_and_stride1": multiview_rows,
        "golden_audit_protocol": "Independent UAV (_W.JPG) <-> Orthomosaic (.pmtiles z=21) EXIF Pre-Warp + CLAHE/Sobel NCC (Peak Margin >= 0.045) + ECC Affine registration (zero circularity with strip_homography)",
        "golden_audit_best_hungarian_m015": best_hung,
        "golden_audit_and_margin_ablation": comparison_rows,
        "margin_sensitivity_all_49945_panels": margin_sens_rows,
        "complexity_scaling": complexity_rows,
        "postgis_trigger_audit": postgis_audit,
        "task5_2b": {
            "onnx_benchmarks": task5_2b["onnx_benchmarks"],
            "pipeline_throughput": task5_2b["pipeline_throughput"],
            "hardagc_16bit_ironbow": task5_2b["hardagc_16bit_ironbow"],
        },
    }
    (METRICS_DIR / "verification_results_task5_2.json").write_text(
        json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\n[DONE] Hoàn tất toàn bộ Đầu việc 5.2 & 5.2B trong {summary_payload['elapsed_total_sec']}s!")
    print(f"       Số liệu: {METRICS_DIR}")
    print(f"       Biểu đồ: {FIGURES_DIR}")


if __name__ == "__main__":
    main()
