#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kiểm thử Tuần 5 — Bước 1:
1. Trích xuất và kiểm tra trực quan các candidate điền khuyết mới (`is_known_grid_node=False`)
   của Module 1 chồng lên bản đồ nền trực giao `.pmtiles` zoom 21 (tạo contact-sheet 20 mẫu).
2. Kiểm tra định lượng các ngưỡng điều kiện thu nhận theo IEC TS 62446-3:2017 (Table 3 & Annex A.1):
   bức xạ G_POA >= 600 W/m2, tốc độ gió <= 4 Bft (7,9 m/s) và mật độ 5x5 px/cell ở góc nadir vs 30 độ.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree

from modules.module2_uav_thermal_ai.mapping.verify_task5_2_hungarian_multiview import (
    _SimplePMTilesV3,
)
from spatial_grid_index import SpatialGridIndex

ROOT = Path(__file__).resolve().parents[3]
GPKG_DIR = ROOT / "data" / "gpkg"
PREDS_DIR = ROOT / "data" / "artifacts" / "ai1_onnx_predictions"
PMTILES_DIR = ROOT / "data" / "artifacts"
OUT_DIR = ROOT / "docs" / "report" / "week5_verification"
FIG_DIR = OUT_DIR / "figures"
MET_DIR = OUT_DIR / "metrics"

PLANT_SPECS: List[Tuple[str, str, str, str]] = [
    ("TN19", "thuannam19_completed.gpkg", "tn19_ai1_onnx_preds.gpkg", "tn19_ortho.pmtiles"),
    ("TNDL", "thuannamduclong_completed.gpkg", "tndl_ai1_onnx_preds.gpkg", "tndl_ortho.pmtiles"),
    ("TT12", "thientan_completed.gpkg", "tt12_ai1_onnx_preds.gpkg", "tt12_ortho.pmtiles"),
    ("BIM2", "BIM2_completed.gpkg", "bim2_ai1_onnx_preds.gpkg", "bim2_ortho.pmtiles"),
]

# Hằng số chuẩn IEC TS 62446-3:2017 & phần cứng cảm biến
CELL_SIZE_CM = 15.6
MIN_PX_PER_CELL = 5.0
OBLIQUE_ANGLE_DEG = 30.0
MIN_IRRADIANCE_WM2 = 600.0
MAX_WIND_4BFT_MS = 7.9
ZOOM_LEVEL = 21
TILE_PX = 256


def _utm_to_tile_px(
    x_utm: float,
    y_utm: float,
    transformer: Transformer,
    zoom: int,
) -> Tuple[float, float]:
    lon, lat = transformer.transform(x_utm, y_utm)
    n = float(1 << zoom)
    tx = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    ty = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return tx * TILE_PX, ty * TILE_PX


def _crop_pmtiles_patch(
    pm: _SimplePMTilesV3,
    center_utm: Tuple[float, float],
    transformer: Transformer,
    half_px: int = 128,
    zoom: int = ZOOM_LEVEL,
) -> Tuple[np.ndarray, float, float]:
    cx_g, cy_g = _utm_to_tile_px(center_utm[0], center_utm[1], transformer, zoom)
    x0_g = cx_g - half_px
    y0_g = cy_g - half_px
    tx_min = int(math.floor(x0_g / TILE_PX))
    tx_max = int(math.floor((cx_g + half_px) / TILE_PX))
    ty_min = int(math.floor(y0_g / TILE_PX))
    ty_max = int(math.floor((cy_g + half_px) / TILE_PX))

    canvas_w = (tx_max - tx_min + 1) * TILE_PX
    canvas_h = (ty_max - ty_min + 1) * TILE_PX
    canvas = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)
    for tx in range(tx_min, tx_max + 1):
        for ty in range(ty_min, ty_max + 1):
            raw = pm.get_tile(zoom, tx, ty)
            if not raw:
                continue
            tile_im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if tile_im is not None:
                ox = (tx - tx_min) * TILE_PX
                oy = (ty - ty_min) * TILE_PX
                canvas[oy : oy + TILE_PX, ox : ox + TILE_PX] = tile_im

    lx0 = int(round(x0_g - tx_min * TILE_PX))
    ly0 = int(round(y0_g - ty_min * TILE_PX))
    patch = canvas[max(0, ly0) : min(canvas_h, ly0 + 2 * half_px), max(0, lx0) : min(canvas_w, lx0 + 2 * half_px)]
    if patch.shape[0] != 2 * half_px or patch.shape[1] != 2 * half_px:
        padded = np.zeros((2 * half_px, 2 * half_px, 3), dtype=np.uint8)
        padded[: patch.shape[0], : patch.shape[1]] = patch
        patch = padded
    return cv2.cvtColor(patch, cv2.COLOR_BGR2RGB), x0_g, y0_g


def _collect_gap_candidates(sgi: SpatialGridIndex) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    all_rows: List[Dict[str, Any]] = []
    per_plant_stats: Dict[str, Any] = {}
    for code, gt_fn, pr_fn, _pm_fn in PLANT_SPECS:
        gt_p = GPKG_DIR / gt_fn
        pr_p = PREDS_DIR / pr_fn
        aoi_union = gpd.read_file(gt_p, layer="aoi_boundary").union_all()
        gdf_pr = gpd.read_file(pr_p)
        in_aoi = gdf_pr.geometry.centroid.within(aoi_union).to_numpy()
        gdf_in = gdf_pr.loc[in_aoi].reset_index(drop=True)
        pts = np.column_stack([gdf_in["Tam_X"].to_numpy(float), gdf_in["Tam_Y"].to_numpy(float)])
        scores = gdf_in["confidence"].to_numpy(float) if "confidence" in gdf_in.columns else np.ones(len(pts))
        res = sgi.snap_ortho_detections(
            plant_code=code,
            pred_centers_utm=pts,
            pred_scores=scores,
            max_match_radius_m=0.85,
            apply_mass_spring=True,
            spring_weight=1.50,
            solver="cg",
        )
        new_cands = [m for m in res.snapped_modules if not m.is_known_grid_node]
        per_plant_stats[code] = {
            "in_aoi_detections": len(pts),
            "known_gt_matched": res.num_known_gt_matched,
            "new_gap_candidates": len(new_cands),
        }
        for sm in new_cands:
            all_rows.append(
                {
                    "plant_code": code,
                    "module_id": sm.module_id,
                    "block_code": sm.block_code,
                    "string_code": sm.string_code,
                    "row_id": sm.row_id,
                    "pin_index": sm.pin_index,
                    "confidence": round(float(scores[sm.pred_index]), 4),
                    "raw_x": round(sm.raw_center_utm[0], 3),
                    "raw_y": round(sm.raw_center_utm[1], 3),
                    "snapped_x": round(sm.snapped_center_utm[0], 3),
                    "snapped_y": round(sm.snapped_center_utm[1], 3),
                    "residual_cm": sm.lattice_residual_cm,
                    "corners_utm": sm.snapped_corners_utm.tolist(),
                }
            )
    return all_rows, per_plant_stats


def _select_20_audit_samples(all_rows: List[Dict[str, Any]], target_n: int = 20) -> List[Dict[str, Any]]:
    by_plant: Dict[str, List[Dict[str, Any]]] = {}
    for row in all_rows:
        by_plant.setdefault(row["plant_code"], []).append(row)
    selected: List[Dict[str, Any]] = []
    # Ưu tiên lấy toàn bộ TN19, BIM2, TNDL trước; phần còn lại lấy đều từ TT12
    for code in ("TN19", "BIM2", "TNDL"):
        selected.extend(by_plant.get(code, []))
    rem = max(0, target_n - len(selected))
    tt12_list = by_plant.get("TT12", [])
    if rem > 0 and tt12_list:
        idxs = np.linspace(0, len(tt12_list) - 1, min(rem, len(tt12_list)), dtype=int)
        for idx in idxs:
            selected.append(tt12_list[int(idx)])
    return selected[:target_n]


def _render_contact_sheet(samples: List[Dict[str, Any]], out_path: Path) -> None:
    transformer = Transformer.from_crs("EPSG:32649", "EPSG:4326", always_xy=True)
    pm_handles: Dict[str, _SimplePMTilesV3] = {}
    gt_trees: Dict[str, Tuple[cKDTree, gpd.GeoDataFrame]] = {}
    try:
        for code, gt_fn, _pr_fn, pm_fn in PLANT_SPECS:
            pm_handles[code] = _SimplePMTilesV3(PMTILES_DIR / pm_fn)
            gdf_gt = gpd.read_file(GPKG_DIR / gt_fn, layer="modules")
            pts_gt = np.column_stack([gdf_gt["Tam_X"].to_numpy(float), gdf_gt["Tam_Y"].to_numpy(float)])
            gt_trees[code] = (cKDTree(pts_gt), gdf_gt)

        cols, rows_n = 5, 4
        fig, axes = plt.subplots(rows_n, cols, figsize=(16.5, 13.5), dpi=150)
        axes_flat = axes.ravel()
        for ax_i, sample in enumerate(samples):
            ax = axes_flat[ax_i]
            code = sample["plant_code"]
            cx, cy = sample["snapped_x"], sample["snapped_y"]
            patch, x0_g, y0_g = _crop_pmtiles_patch(pm_handles[code], (cx, cy), transformer, half_px=128)
            ax.imshow(patch)

            # Vẽ các tấm GT lân cận màu xanh lơ
            tree, gdf_gt = gt_trees[code]
            nbr_idxs = tree.query_ball_point([cx, cy], r=6.5)
            for n_idx in nbr_idxs:
                geom = gdf_gt.geometry.iloc[n_idx]
                xs, ys = geom.exterior.xy
                px_pts = [_utm_to_tile_px(float(x), float(y), transformer, ZOOM_LEVEL) for x, y in zip(xs, ys)]
                ax.plot([p[0] - x0_g for p in px_pts], [p[1] - y0_g for p in px_pts], color="#22d3ee", lw=0.9, alpha=0.85)

            # Vẽ đa giác candidate điền khuyết màu đỏ-vàng
            cand_pts = sample["corners_utm"] + [sample["corners_utm"][0]]
            c_px = [_utm_to_tile_px(float(p[0]), float(p[1]), transformer, ZOOM_LEVEL) for p in cand_pts]
            ax.plot([p[0] - x0_g for p in c_px], [p[1] - y0_g for p in c_px], color="#ef4444", lw=2.0)
            ax.set_xlim(0, 256)
            ax.set_ylim(256, 0)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_title(
                f"#{ax_i + 1} {code} | conf={sample['confidence']:.2f}\nres={sample['residual_cm']:.1f}cm",
                fontsize=8.2,
                fontweight="bold",
            )

        for ax_j in range(len(samples), len(axes_flat)):
            axes_flat[ax_j].axis("off")

        fig.suptitle(
            "Kiểm tra trực quan 20 candidate điền khuyết mới (Module 1 ONNX -> Topological Snap)\n"
            "Đỏ: Candidate mới (is_known_grid_node=False) | Xanh lơ: Đa giác GT lân cận | Nền: PMTiles z=21",
            fontsize=11.5,
            fontweight="bold",
            y=0.99,
        )
        plt.tight_layout(rect=(0, 0, 1, 0.96))
        fig.savefig(out_path, dpi=150, bbox_inches="tight")
        plt.close(fig)
    finally:
        for pm in pm_handles.values():
            pm.close()


def _audit_iec_thresholds() -> Dict[str, Any]:
    cos30 = math.cos(math.radians(OBLIQUE_ANGLE_DEG))
    cameras = {
        "DJI_ZH20T": 12.0 / 135.0,
        "DJI_M2EA": 12.0 / 90.0,
    }
    matrix: List[Dict[str, Any]] = []
    for cam, factor in cameras.items():
        for alt_m in (20.0, 23.0, 30.0, 31.0, 35.0, 42.0):
            gsd_nadir = alt_m * factor
            gsd_30 = gsd_nadir / cos30
            px_nadir = CELL_SIZE_CM / gsd_nadir
            px_30 = CELL_SIZE_CM / gsd_30
            matrix.append(
                {
                    "camera": cam,
                    "altitude_m": alt_m,
                    "gsd_nadir_cm": round(gsd_nadir, 2),
                    "px_per_cell_nadir": round(px_nadir, 2),
                    "pass_5x5_nadir": px_nadir >= MIN_PX_PER_CELL,
                    "gsd_oblique_30deg_cm": round(gsd_30, 2),
                    "px_per_cell_30deg": round(px_30, 2),
                    "pass_5x5_30deg": px_30 >= MIN_PX_PER_CELL,
                }
            )
    return {
        "iec_standard": "IEC TS 62446-3:2017 (Table 3 & Annex A.1)",
        "min_irradiance_wm2": MIN_IRRADIANCE_WM2,
        "max_wind_4bft_ms": MAX_WIND_4BFT_MS,
        "oblique_angle_deg": OBLIQUE_ANGLE_DEG,
        "current_ui_gap": [
            "GsdIecBadge kiểm tra irradiance < 600 W/m2 và 5x5 px/cell theo độ cao danh nghĩa (nadir).",
            "Chưa có cảnh báo tự động khi wind_speed_ms > 7.9 m/s (4 Bft).",
            "Chưa có hệ số suy giảm cos(30°)=0.866 cho góc nhìn bất lợi 30°.",
        ],
        "camera_altitude_matrix": matrix,
    }


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    MET_DIR.mkdir(parents=True, exist_ok=True)

    sgi = SpatialGridIndex(str(GPKG_DIR))
    all_rows, per_plant_stats = _collect_gap_candidates(sgi)
    df_all = pd.DataFrame([{k: v for k, v in r.items() if k != "corners_utm"} for r in all_rows])
    df_all.to_csv(MET_DIR / "step1_gap_candidates_all.csv", index=False, encoding="utf-8")

    samples_20 = _select_20_audit_samples(all_rows, target_n=20)
    sheet_path = FIG_DIR / "step1_gap_candidates_contact_sheet.png"
    _render_contact_sheet(samples_20, sheet_path)

    iec_audit = _audit_iec_thresholds()
    summary = {
        "step": "Week 5 Step 1 — Gap-Filled Candidates Visual Audit & IEC Threshold Matrix",
        "prediction_source": "data/artifacts/ai1_onnx_predictions/*_ai1_onnx_preds.gpkg",
        "note_vs_task4_1_pytorch": (
            "Task 4.1 README ghi 20 candidate (TN19=1, TT12=17, BIM2=2) từ thư mục PyTorch ai1_predictions "
            "(không lưu cục bộ). Kiểm thử này trích từ bộ ONNX local (tổng 77 candidate) và lấy đủ TN19=1, "
            "BIM2=3 cùng 16 mẫu đại diện đều trên TT12 thành contact-sheet 20 mẫu."
        ),
        "per_plant_onnx_stats": per_plant_stats,
        "total_onnx_gap_candidates": len(all_rows),
        "contact_sheet_samples": len(samples_20),
        "contact_sheet_png": str(sheet_path.relative_to(ROOT)).replace("\\", "/"),
        "iec_threshold_audit": iec_audit,
    }
    out_json = MET_DIR / "step1_gap_candidates_and_iec.json"
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(per_plant_stats, indent=2, ensure_ascii=False))
    print(f"[DONE] Contact sheet: {sheet_path} ({sheet_path.stat().st_size} bytes)")
    print(f"[DONE] Summary JSON : {out_json}")


if __name__ == "__main__":
    main()
