#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kiểm thử Tuần 5 — Bước 4 (Ưu tiên học thuật cao nhất):
Đánh giá lại độ chính xác hình học của Task 4.2 (`StripHomographyProjector`) trên
**Ground Truth ĐỘC LẬP 100%** được tạo TRƯỚC khi chạy `project_strip()`:
  - Đối sánh trực tiếp ảnh gốc UAV `_W.JPG` <-> bản đồ nền `Orthomosaic .pmtiles (z=21)`
    bằng `EXIF Pre-Warp + CLAHE/Sobel NCC Peak Margin + ECC Affine` (`_register_uav_frame_to_pmtiles_ortho`).
  - TUYỆT ĐỐI KHÔNG lọc tập kiểm tra bằng đầu ra `project_strip()` hay `IoU >= 0.55`.
  - Đánh giá toàn bộ hộp tấm pin AI 2A trên các khung đã đăng ký độc lập và báo cáo
    tách riêng từng kịch bản / nhà máy (`TN19`, `TNDL`, `TT12`, `BIM2`) kèm `Median`, `P95`,
    `RMSE_2D`, `Mean IoU`, tỷ lệ `UNMATCHED` (> 52,4 cm) và tỷ lệ `PENDING_QC`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import compute_skew_iou
from modules.module2_uav_thermal_ai.mapping.strip_homography import (
    BidirectionalStripHomographyProjector,
    StripFrameInput,
    filter_clean_panel_obbs,
    project_points_homography,
)
from modules.module2_uav_thermal_ai.mapping.verify_task4_2_strip_homography import (
    STRIP_SCENARIOS,
    load_or_extract_strip_frames,
)
from modules.module2_uav_thermal_ai.mapping.verify_task5_2_hungarian_multiview import (
    _PMTILES_BY_PLANT,
    _SimplePMTilesV3,
    _register_uav_frame_to_pmtiles_ortho,
)
from spatial_grid_index import SpatialGridIndex

OUT_DIR = ROOT / "docs" / "report" / "week5_verification" / "metrics"
HALF_PITCH_CM = 52.4
MAX_FRAMES_TO_REGISTER_PER_SCENARIO = 6


def _build_independent_gt_for_scenario(
    pm: _SimplePMTilesV3,
    frames: List[StripFrameInput],
) -> Dict[int, np.ndarray]:
    """Tạo tập GT độc lập (H_uav_to_ortho_utm) TRƯỚC khi gọi project_strip()."""
    if not frames:
        return {}
    # Lấy đều tối đa MAX_FRAMES_TO_REGISTER_PER_SCENARIO khung phủ từ đầu -> giữa -> cuối dải bay
    n = len(frames)
    idxs = np.linspace(0, n - 1, min(MAX_FRAMES_TO_REGISTER_PER_SCENARIO, n), dtype=int).tolist()
    gt_homographies: Dict[int, np.ndarray] = {}
    for idx in sorted(set(idxs)):
        fr = frames[idx]
        if len(fr.panel_obbs_px) == 0:
            continue
        reg = _register_uav_frame_to_pmtiles_ortho(pm, fr, z=21, radius_tiles=2, max_shift_m=8.5)
        if reg is not None:
            h_ortho, _score = reg[0], reg[1]
            gt_homographies[idx] = h_ortho
    return gt_homographies


def _evaluate_scenario_independent(
    scenario: Dict[str, Any],
    grid_index: SpatialGridIndex,
    pm: _SimplePMTilesV3,
) -> Dict[str, Any]:
    sc_id = str(scenario["scenario_id"])
    plant_code = str(scenario["plant_code"])

    frames, _ = load_or_extract_strip_frames(scenario, grid_index, model=None)
    if not frames:
        return {"scenario_id": sc_id, "plant_code": plant_code, "status": "NO_FRAMES"}

    # BƯỚC A: Tạo GT độc lập TRƯỚC khi chạy StripHomographyProjector
    gt_h_by_frame = _build_independent_gt_for_scenario(pm, frames)

    # BƯỚC B: Chạy projector thực tế (không chạm gt_h_by_frame)
    projector = BidirectionalStripHomographyProjector(grid_index=grid_index, interframe_model="4dof_similarity")
    proj_res = projector.project_strip(plant_code=plant_code, strip_id=sc_id, frames=frames)

    pending_frames = sum(1 for fr in proj_res.frames if fr.qc_flag_pending)
    total_frames = len(proj_res.frames)

    errs_cm: List[float] = []
    ious: List[float] = []
    total_panels = 0
    unmatched_gt_52cm = 0

    for idx, h_gt in gt_h_by_frame.items():
        fr_in = frames[idx]
        fr_out = proj_res.frames[idx]
        clean_mask = filter_clean_panel_obbs(fr_in.panel_obbs_px)
        clean_boxes = fr_in.panel_obbs_px[clean_mask]
        if len(clean_boxes) == 0:
            continue

        # Chiếu tâm & 4 đỉnh bằng GT độc lập (UAV <-> Orthomosaic .pmtiles z=21)
        centers_px = clean_boxes.mean(axis=1)
        gt_centers_utm = project_points_homography(centers_px, h_gt)
        gt_boxes_utm = project_points_homography(clean_boxes.reshape(-1, 2), h_gt).reshape(-1, 4, 2)

        # Chiếu tâm & 4 đỉnh bằng ma trận BidirectionalStripHomographyProjector (4.2)
        pred_centers_utm = project_points_homography(centers_px, fr_out.homography_px_to_utm)
        pred_boxes_utm = project_points_homography(
            clean_boxes.reshape(-1, 2), fr_out.homography_px_to_utm
        ).reshape(-1, 4, 2)

        dists_cm = np.linalg.norm(pred_centers_utm - gt_centers_utm, axis=1) * 100.0
        for j in range(len(dists_cm)):
            d = float(dists_cm[j])
            errs_cm.append(d)
            ious.append(float(compute_skew_iou(pred_boxes_utm[j], gt_boxes_utm[j])))
            total_panels += 1
            if d > HALF_PITCH_CM:
                unmatched_gt_52cm += 1

    if total_panels == 0:
        return {
            "scenario_id": sc_id,
            "plant_code": plant_code,
            "status": "NO_ORTHO_REGISTRATION",
            "n_frames_total": total_frames,
            "n_frames_ortho_registered": len(gt_h_by_frame),
            "pending_qc_frames": pending_frames,
            "pending_qc_rate_pct": round(100.0 * pending_frames / max(total_frames, 1), 2),
        }

    arr = np.asarray(errs_cm, dtype=np.float64)
    return {
        "scenario_id": sc_id,
        "plant_code": plant_code,
        "status": "OK",
        "n_frames_total": total_frames,
        "n_frames_ortho_registered": len(gt_h_by_frame),
        "n_panels_evaluated": total_panels,
        "unmatched_gt_52cm_count": unmatched_gt_52cm,
        "unmatched_rate_pct": round(100.0 * unmatched_gt_52cm / total_panels, 2),
        "pending_qc_frames": pending_frames,
        "pending_qc_rate_pct": round(100.0 * pending_frames / max(total_frames, 1), 2),
        "rmse_2d_cm": round(float(np.sqrt(np.mean(arr ** 2))), 2),
        "mae_2d_cm": round(float(np.mean(arr)), 2),
        "median_2d_cm": round(float(np.median(arr)), 2),
        "p95_2d_cm": round(float(np.percentile(arr, 95)), 2),
        "mean_iou": round(float(np.mean(ious)), 4),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    grid_index = SpatialGridIndex(str(ROOT / "data" / "gpkg"))
    pm_handles: Dict[str, _SimplePMTilesV3] = {}
    rows: List[Dict[str, Any]] = []
    try:
        for sc in STRIP_SCENARIOS:
            pcode = str(sc["plant_code"])
            if pcode not in pm_handles:
                pm_handles[pcode] = _SimplePMTilesV3(ROOT / "data" / "artifacts" / _PMTILES_BY_PLANT[pcode])
            row = _evaluate_scenario_independent(sc, grid_index, pm_handles[pcode])
            rows.append(row)
            print(f"[{row['scenario_id']}] {row.get('status')} | reg={row.get('n_frames_ortho_registered', 0)} | "
                  f"N={row.get('n_panels_evaluated', 0)} | Med={row.get('median_2d_cm')}cm | "
                  f"P95={row.get('p95_2d_cm')}cm | IoU={row.get('mean_iou')} | "
                  f"Unmatched={row.get('unmatched_rate_pct')}% | PENDING_QC={row.get('pending_qc_rate_pct')}%")
    finally:
        for pm in pm_handles.values():
            pm.close()

    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "step4_independent_gt_4_2.csv", index=False, encoding="utf-8")
    summary = {
        "step": "Week 5 Step 4 — Independent Ground-Truth Audit of Task 4.2 (Zero Circular Pre-Filtering)",
        "method": (
            "GT được tạo ĐỘC LẬP trước khi chạy project_strip() bằng đối sánh thị giác "
            "UAV _W.JPG <-> Orthomosaic .pmtiles (z=21) qua EXIF Pre-Warp + CLAHE/Sobel NCC + ECC Affine. "
            "Toàn bộ hộp AI 2A sạch trên các khung đăng ký thành công đều được chấm (không lọc IoU >= 0.55)."
        ),
        "scenarios": rows,
    }
    out_json = OUT_DIR / "step4_independent_gt_4_2.json"
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[DONE] Saved {out_json}")


if __name__ == "__main__":
    main()
