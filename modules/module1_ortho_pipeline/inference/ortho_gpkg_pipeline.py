#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ortho_gpkg_pipeline.py — Bước 3 (Tuần 5 - Module 1):
Pipeline tự động suy luận AI 1 thuần ONNX Runtime trên bản đồ Ortho (.tif)
kết hợp thư viện `spatial_grid_index` (Elastic Mass-Spring Sparse CG + Topological Snapping)
để phát hiện và điền khuyết các tấm pin vùng méo vào tệp `.gpkg` hoàn thiện
(`is_distorted_recovered = TRUE`), sẵn sàng đồng bộ vào PostGIS `solar_modules`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window, bounds as win_bounds, transform as win_transform
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import Point, Polygon, box
from shapely.strtree import STRtree

from modules.module1_ortho_pipeline.inference.onnx_obb_infer import OnnxObbDetector
from spatial_grid_index import SpatialGridIndex, normalize_block_code, normalize_string_code

MIN_CENTROID_DIST_M = 0.35
MAX_OVERLAP_RATIO = 0.15

PLANT_MVT_BASE = {
    "TN19": 1,
    "BIM2": 36740,
    "TNDL": 58158,
    "TT12": 108983,
}


@dataclass(frozen=True)
class AutoCompleteStats:
    plant_code: str
    onnx_weights: str
    device: str
    providers: List[str]
    valid_tiles: int
    raw_detections: int
    after_nms_total: int
    inside_aoi: int
    outside_aoi: int
    input_modules: int
    matched_known_modules: int
    recovered_new_modules: int
    rejected_candidates: int
    output_total_modules: int
    raw_collinearity_rms_cm: float
    ms_collinearity_rms_cm: float
    snapped_collinearity_rms_cm: float
    raw_pitch_u_std_cm: float
    snapped_pitch_u_std_cm: float
    infer_sec: float
    nms_sec: float
    snap_sec: float
    total_sec: float
    output_gpkg: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _suppress_intersecting_neighbors(
    idx: int,
    p_i: Polygon,
    a_i: float,
    polys: List[Polygon],
    areas: np.ndarray,
    tree: STRtree,
    suppressed: np.ndarray,
    iou_thres: float,
    ios_thres: float,
) -> None:
    for nbr in tree.query(p_i, predicate="intersects"):
        nbr = int(nbr)
        if suppressed[nbr] or nbr == idx:
            continue
        inter = p_i.intersection(polys[nbr]).area
        if inter <= 0.0:
            continue
        union = a_i + areas[nbr] - inter
        iou = inter / max(union, 1e-9)
        ios = inter / max(min(a_i, areas[nbr]), 1e-9)
        if iou >= iou_thres or ios >= ios_thres:
            suppressed[nbr] = True


def rotational_nms_polygons(
    polys: List[Polygon],
    scores: List[float],
    iou_thres: float = 0.45,
    ios_thres: float = 0.50,
    area_weight: bool = True,
) -> List[int]:
    """Global Rotational NMS dùng STRtree (O(M log M)) kết hợp IoU và IoS khử mảnh cắt mép."""
    if not polys:
        return []

    areas = np.array([p.area for p in polys], dtype=np.float64)
    if area_weight:
        median_area = float(np.median(areas))
        rank_scores = np.array(scores, dtype=np.float64) * np.minimum(1.0, areas / max(median_area, 1e-6))
    else:
        rank_scores = np.array(scores, dtype=np.float64)

    order = np.argsort(rank_scores)[::-1]
    tree = STRtree(polys)
    suppressed = np.zeros(len(polys), dtype=bool)
    keep: List[int] = []

    for idx in order:
        if suppressed[idx]:
            continue
        keep.append(int(idx))
        _suppress_intersecting_neighbors(
            int(idx), polys[idx], areas[idx], polys, areas, tree, suppressed, iou_thres, ios_thres
        )

    return keep


def _deduplicate_input_gdf(gdf: gpd.GeoDataFrame, min_dist: float = MIN_CENTROID_DIST_M) -> gpd.GeoDataFrame:
    """Khử các đa giác gốc bị vẽ trùng tâm (< min_dist) bằng cKDTree."""
    if len(gdf) < 2:
        return gdf.reset_index(drop=True)
    cents = gdf.geometry.centroid
    pts = np.column_stack([cents.x.to_numpy(dtype=np.float64), cents.y.to_numpy(dtype=np.float64)])
    pairs = cKDTree(pts).query_pairs(r=min_dist)
    if not pairs:
        return gdf.reset_index(drop=True)

    to_drop = set()
    for i, j in sorted(pairs):
        if i not in to_drop:
            to_drop.add(j)
    return gdf.drop(index=gdf.index[list(to_drop)]).reset_index(drop=True)


def load_and_normalize_gpkg(
    gpkg_path: Path,
    plant_code: str,
) -> Tuple[gpd.GeoDataFrame, Optional[gpd.GeoDataFrame]]:
    """Đọc tệp .gpkg đầu vào (master hoặc completed), chuẩn hóa cột và đảm bảo CRS EPSG:32649."""
    if not gpkg_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp .gpkg đầu vào: {gpkg_path}")

    code_upper = plant_code.upper()
    prefix = f"{code_upper.lower()}_"

    gdf = gpd.read_file(gpkg_path, layer="modules")
    if gdf.crs is None or gdf.crs.to_epsg() != 32649:
        raise ValueError(f"{code_upper}: Yêu cầu CRS EPSG:32649, hiện tại là {gdf.crs}")

    gdf = _deduplicate_input_gdf(gdf, min_dist=MIN_CENTROID_DIST_M)

    gdf["layer"] = (
        gdf["layer"]
        .astype(str)
        .str.replace("thientan_master — ", "", regex=False)
        .str.strip()
    )
    gdf["module_id"] = gdf["module_id"].apply(
        lambda s: str(s).strip() if str(s).strip().lower().startswith(prefix) else f"{prefix}{str(s).strip()}"
    )

    if "Tam_X" not in gdf.columns or "Tam_Y" not in gdf.columns:
        cents = gdf.geometry.centroid
        gdf["Tam_X"] = cents.x.to_numpy(dtype=np.float64)
        gdf["Tam_Y"] = cents.y.to_numpy(dtype=np.float64)

    if "path" not in gdf.columns:
        gdf["path"] = ""

    if "is_distorted_recovered" not in gdf.columns:
        gdf["is_distorted_recovered"] = False
    else:
        gdf["is_distorted_recovered"] = gdf["is_distorted_recovered"].astype(bool)

    if "panel_type" not in gdf.columns:
        gdf["panel_type"] = np.where(gdf["is_distorted_recovered"], "distorted_seamline", "original_qgis")

    aoi_gdf: Optional[gpd.GeoDataFrame] = None
    try:
        aoi_gdf = gpd.read_file(gpkg_path, layer="aoi_boundary")
    except Exception:
        aoi_gdf = None

    return gdf, aoi_gdf


def _append_tile_polygons(
    corners_px: np.ndarray,
    confs: np.ndarray,
    w_tf: Any,
    raw_polys: List[Polygon],
    raw_scores: List[float],
) -> None:
    for pts_px, conf in zip(corners_px, confs):
        utm_pts = [w_tf * (float(px), float(py)) for px, py in pts_px]
        poly = Polygon(utm_pts)
        if poly.is_valid and poly.area > 0.3:
            raw_polys.append(poly)
            raw_scores.append(float(conf))


def _scan_ortho_windows(
    tif_path: Path,
    detector: OnnxObbDetector,
    tile_size: int,
    stride: int,
    aoi_union: Any = None,
) -> Tuple[Any, int, List[Polygon], List[float]]:
    raw_polys: List[Polygon] = []
    raw_scores: List[float] = []
    valid_tiles = 0

    with rasterio.open(tif_path) as src:
        crs = src.crs
        windows = [
            Window(c, r, tile_size, tile_size)
            for r in range(0, src.height, stride)
            for c in range(0, src.width, stride)
        ]
        for win in windows:
            if aoi_union is not None and not box(*win_bounds(win, src.transform)).intersects(aoi_union):
                continue
            arr = src.read([1, 2, 3], window=win, boundless=True, fill_value=0)
            rgb = np.transpose(arr, (1, 2, 0))
            band_sum = rgb.sum(axis=2)
            non_empty = float(((band_sum > 15) & (band_sum < 755)).mean())
            if non_empty < 0.08:
                continue

            valid_tiles += 1
            corners_px, confs = detector.predict(rgb[:, :, ::-1])
            if len(confs) == 0:
                continue
            _append_tile_polygons(corners_px, confs, win_transform(win, src.transform), raw_polys, raw_scores)

    return crs, valid_tiles, raw_polys, raw_scores

def run_onnx_sliding_window(
    detector: OnnxObbDetector,
    plant_code: str,
    tif_path: Path,
    tile_size: int = 1024,
    overlap: float = 0.20,
    iou_thres: float = 0.45,
    ios_thres: float = 0.50,
    aoi_union: Any = None,
    pred_out_gpkg: Optional[Path] = None,
) -> Dict[str, Any]:
    """Chạy suy luận trượt cửa sổ 1024x1024 thuần ONNX Runtime trên bản đồ Ortho .tif."""
    if not tif_path.exists():
        raise FileNotFoundError(f"Không tìm thấy bản đồ Ortho .tif: {tif_path}")

    stride = int(tile_size * (1.0 - overlap))
    t_inf0 = time.perf_counter()
    crs, valid_tiles, raw_polys, raw_scores = _scan_ortho_windows(tif_path, detector, tile_size, stride, aoi_union=aoi_union)
    infer_sec = time.perf_counter() - t_inf0

    t_nms0 = time.perf_counter()
    keep_idxs = rotational_nms_polygons(
        raw_polys, raw_scores, iou_thres=iou_thres, ios_thres=ios_thres, area_weight=True
    )
    nms_sec = time.perf_counter() - t_nms0

    records = []
    for k_i, idx in enumerate(keep_idxs):
        poly = raw_polys[idx]
        c = poly.centroid
        records.append(
            {
                "pred_id": f"{plant_code.lower()}_ai1_onnx_{k_i + 1:06d}",
                "plant_code": plant_code.upper(),
                "confidence": round(float(raw_scores[idx]), 4),
                "area_m2": round(float(poly.area), 3),
                "Tam_X": float(c.x),
                "Tam_Y": float(c.y),
                "geometry": poly,
            }
        )

    gdf_all = (
        gpd.GeoDataFrame(records, geometry="geometry", crs=crs)
        if records
        else gpd.GeoDataFrame(
            columns=["pred_id", "plant_code", "confidence", "area_m2", "Tam_X", "Tam_Y", "geometry"],
            geometry="geometry",
            crs=crs,
        )
    )

    if pred_out_gpkg is not None:
        pred_out_gpkg.parent.mkdir(parents=True, exist_ok=True)
        if pred_out_gpkg.exists():
            pred_out_gpkg.unlink()
        gdf_all.to_file(pred_out_gpkg, layer="ai1_predictions", driver="GPKG")

    if aoi_union is not None and len(gdf_all) > 0:
        in_mask = gdf_all.geometry.centroid.within(aoi_union).to_numpy()
        gdf_in = gdf_all.loc[in_mask].reset_index(drop=True)
        outside_cnt = int((~in_mask).sum())
    else:
        gdf_in = gdf_all
        outside_cnt = 0

    return {
        "pred_gdf": gdf_in,
        "valid_tiles": valid_tiles,
        "raw_detections": len(raw_polys),
        "after_nms_total": len(gdf_all),
        "inside_aoi": len(gdf_in),
        "outside_aoi": outside_cnt,
        "infer_sec": infer_sec,
        "nms_sec": nms_sec,
    }


class _SpatialHashIndex:
    """Lưới băm không gian 2D O(1) thay cho quét tuyến tính O(K^2) trên extra_geoms."""

    def __init__(self, cell_size_m: float = 4.0) -> None:
        self.cell_size_m = float(cell_size_m)
        self._buckets: Dict[Tuple[int, int], List[Polygon]] = {}

    def _cell_key(self, x: float, y: float) -> Tuple[int, int]:
        return int(np.floor(x / self.cell_size_m)), int(np.floor(y / self.cell_size_m))

    def add(self, poly: Polygon) -> None:
        c = poly.centroid
        self._buckets.setdefault(self._cell_key(c.x, c.y), []).append(poly)

    def query_nearby(self, poly: Polygon) -> List[Polygon]:
        c = poly.centroid
        gx, gy = self._cell_key(c.x, c.y)
        nearby: List[Polygon] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                bucket = self._buckets.get((gx + dx, gy + dy))
                if bucket:
                    nearby.extend(bucket)
        return nearby


def _overlaps_existing(
    cand_geom: Polygon,
    orig_tree: STRtree,
    orig_geoms: np.ndarray,
    extra_geoms: Any,
) -> bool:
    """Kiểm tra chồng lấn > 15% diện tích hoặc trùng tâm < 0.35m bằng STRtree + Lưới băm O(1)."""
    cand_area = cand_geom.area
    if cand_area <= 1e-6:
        return True
    cand_c = cand_geom.centroid

    for idx in orig_tree.query(cand_geom, predicate="intersects"):
        other = orig_geoms[int(idx)]
        if cand_c.distance(other.centroid) < MIN_CENTROID_DIST_M:
            return True
        if (cand_geom.intersection(other).area / cand_area) > MAX_OVERLAP_RATIO:
            return True

    nearby_extra = (
        extra_geoms.query_nearby(cand_geom)
        if isinstance(extra_geoms, _SpatialHashIndex)
        else extra_geoms
    )
    for prev_geom in nearby_extra:
        if not cand_geom.intersects(prev_geom):
            continue
        if cand_c.distance(prev_geom.centroid) < MIN_CENTROID_DIST_M:
            return True
        if (cand_geom.intersection(prev_geom).area / cand_area) > MAX_OVERLAP_RATIO:
            return True

    return False


def _build_meta_lookup(gdf_in: gpd.GeoDataFrame) -> Dict[Tuple[str, str], Tuple[str, str]]:
    meta_lookup: Dict[Tuple[str, str], Tuple[str, str]] = {}
    layers = gdf_in["layer"].astype(str).tolist()
    strings = gdf_in["String_ID"].astype(str).tolist()
    mod_ids = gdf_in["module_id"].astype(str).tolist()
    paths = (
        gdf_in["path"].fillna("").astype(str).tolist()
        if "path" in gdf_in.columns
        else [""] * len(gdf_in)
    )
    for layer_val, str_val, mod_id, path_val in zip(layers, strings, mod_ids, paths):
        b_key = normalize_block_code(layer_val, mod_id)
        s_key = normalize_string_code(str_val, mod_id)
        if (b_key, s_key) not in meta_lookup:
            meta_lookup[(b_key, s_key)] = (layer_val, path_val)
    return meta_lookup


def _allocate_unique_module_id(base_id: str, seen_ids: set) -> str:
    cand_id = base_id
    seq_bump = 1
    while cand_id in seen_ids:
        cand_id = f"{base_id}_r{seq_bump}"
        seq_bump += 1
    seen_ids.add(cand_id)
    return cand_id


def _is_valid_recovery_candidate(
    sm: Any,
    pred_scores: np.ndarray,
    min_conf_for_recovery: float,
    aoi_union: Any,
    orig_tree: STRtree,
    orig_geoms: np.ndarray,
    extra_geoms: Any,
) -> Optional[Polygon]:
    if len(pred_scores) > sm.pred_index and float(pred_scores[sm.pred_index]) < min_conf_for_recovery:
        return None
    cand_poly = Polygon(sm.snapped_corners_utm)
    if not cand_poly.is_valid or cand_poly.area <= 0.2:
        return None
    if aoi_union is not None and not aoi_union.contains(Point(sm.snapped_center_utm)):
        return None
    if _overlaps_existing(cand_poly, orig_tree, orig_geoms, extra_geoms):
        return None
    return cand_poly


def _collect_recovered_rows(
    snapped_modules: List[Any],
    pred_scores: np.ndarray,
    min_conf_for_recovery: float,
    aoi_union: Any,
    orig_tree: STRtree,
    orig_geoms: np.ndarray,
    seen_ids: set,
    meta_lookup: Dict[Tuple[str, str], Tuple[str, str]],
    geom_col: str,
) -> Tuple[List[Dict[str, Any]], int]:
    extra_geoms = _SpatialHashIndex(cell_size_m=4.0)
    recovered_rows: List[Dict[str, Any]] = []
    rejected_cnt = 0

    for sm in snapped_modules:
        if sm.is_known_grid_node:
            continue
        cand_poly = _is_valid_recovery_candidate(
            sm, pred_scores, min_conf_for_recovery, aoi_union, orig_tree, orig_geoms, extra_geoms
        )
        if cand_poly is None:
            rejected_cnt += 1
            continue

        cand_id = _allocate_unique_module_id(sm.module_id, seen_ids)
        layer_val, path_val = meta_lookup.get((sm.block_code, sm.string_code), (sm.block_code, ""))
        extra_geoms.add(cand_poly)
        recovered_rows.append(
            {
                "ID_Pin": int(sm.pin_index),
                "Row_ID": int(sm.row_id),
                "Tam_X": float(sm.snapped_center_utm[0]),
                "Tam_Y": float(sm.snapped_center_utm[1]),
                "layer": layer_val,
                "path": path_val,
                "String_ID": sm.string_code,
                "module_id": cand_id,
                "is_distorted_recovered": True,
                "panel_type": "distorted_seamline",
                geom_col: cand_poly,
            }
        )

    return recovered_rows, rejected_cnt


def complete_gpkg_with_spatial_index(
    plant_code: str,
    gdf_in: gpd.GeoDataFrame,
    aoi_gdf: Optional[gpd.GeoDataFrame],
    pred_gdf: gpd.GeoDataFrame,
    output_gpkg: Path,
    max_match_radius_m: float = 0.95,
    max_gap_extension_m: float = 20.0,
    spring_weight: float = 1.50,
    min_conf_for_recovery: float = 0.40,
) -> Tuple[gpd.GeoDataFrame, Dict[str, Any]]:
    """
    Tích hợp SpatialGridIndex (Mass-Spring + Topological Snapping) để khớp hộp ONNX
    vào lưới tấm pin, điền khuyết vùng méo và đánh dấu `is_distorted_recovered = TRUE`.
    """
    code_upper = plant_code.upper()
    t_snap0 = time.perf_counter()

    sgi = SpatialGridIndex.from_geodataframe(code_upper, gdf_in)
    pred_pts = (
        np.column_stack([pred_gdf["Tam_X"].to_numpy(dtype=np.float64), pred_gdf["Tam_Y"].to_numpy(dtype=np.float64)])
        if len(pred_gdf) > 0
        else np.empty((0, 2), dtype=np.float64)
    )
    conf_col = "confidence" if "confidence" in pred_gdf.columns else "conf"
    pred_scores = (
        pred_gdf[conf_col].to_numpy(dtype=np.float64)
        if len(pred_gdf) > 0 and conf_col in pred_gdf.columns
        else np.ones(len(pred_pts), dtype=np.float64)
    )

    snap_res = sgi.snap_ortho_detections(
        plant_code=code_upper,
        pred_centers_utm=pred_pts,
        pred_scores=pred_scores,
        max_match_radius_m=max_match_radius_m,
        apply_mass_spring=True,
        spring_weight=spring_weight,
        solver="cg",
        allow_gap_corridor_match=True,
        max_gap_extension_m=max_gap_extension_m,
    )

    meta_lookup = _build_meta_lookup(gdf_in)
    aoi_union = aoi_gdf.geometry.union_all() if aoi_gdf is not None and len(aoi_gdf) > 0 else None
    orig_geoms = gdf_in.geometry.to_numpy()
    orig_tree = STRtree(orig_geoms)
    seen_ids = set(gdf_in["module_id"].astype(str).tolist())

    recovered_rows, rejected_cnt = _collect_recovered_rows(
        snap_res.snapped_modules,
        pred_scores,
        min_conf_for_recovery,
        aoi_union,
        orig_tree,
        orig_geoms,
        seen_ids,
        meta_lookup,
        gdf_in.geometry.name,
    )

    if recovered_rows:
        rec_gdf = gpd.GeoDataFrame(recovered_rows, geometry=gdf_in.geometry.name, crs=gdf_in.crs)
        out_gdf = pd.concat([gdf_in, rec_gdf], ignore_index=True)
    else:
        out_gdf = gdf_in.copy()

    # Đảm bảo khóa mvt_id nguyên dương liên tục không trùng lặp
    mvt_start = PLANT_MVT_BASE.get(code_upper, 1)
    out_gdf["mvt_id"] = np.arange(mvt_start, mvt_start + len(out_gdf), dtype=np.int64)

    output_gpkg.parent.mkdir(parents=True, exist_ok=True)
    if output_gpkg.exists():
        output_gpkg.unlink()
    out_gdf.to_file(output_gpkg, layer="modules", driver="GPKG")
    if aoi_gdf is not None and len(aoi_gdf) > 0:
        aoi_gdf.to_file(output_gpkg, layer="aoi_boundary", driver="GPKG")

    snap_sec = time.perf_counter() - t_snap0
    return out_gdf, {
        "matched_known_modules": snap_res.num_known_gt_matched,
        "recovered_new_modules": len(recovered_rows),
        "rejected_candidates": rejected_cnt,
        "output_total_modules": len(out_gdf),
        "raw_collinearity_rms_cm": snap_res.raw_metrics["collinearity_rms_cm"],
        "ms_collinearity_rms_cm": snap_res.mass_spring_metrics["collinearity_rms_cm"],
        "snapped_collinearity_rms_cm": snap_res.snapped_metrics["collinearity_rms_cm"],
        "raw_pitch_u_std_cm": snap_res.raw_metrics["pitch_u_std_cm"],
        "snapped_pitch_u_std_cm": snap_res.snapped_metrics["pitch_u_std_cm"],
        "snap_sec": snap_sec,
    }


class OrthoAutoCompletePipeline:
    """Pipeline hoàn thiện .gpkg tự động dùng ONNX Runtime AI 1 + SpatialGridIndex."""

    def __init__(
        self,
        onnx_weights: str | Path,
        device: str = "cuda",
        imgsz: int = 1024,
        conf_thres: float = 0.35,
        iou_thres: float = 0.45,
        ios_thres: float = 0.50,
        max_det: int = 600,
        intra_threads: int = 0,
    ) -> None:
        self.onnx_weights = Path(onnx_weights)
        self.device = device
        self.imgsz = imgsz
        self.conf_thres = conf_thres
        self.iou_thres = iou_thres
        self.ios_thres = ios_thres
        self.max_det = max_det
        self.intra_threads = intra_threads
        self._detector: Optional[OnnxObbDetector] = None

    def _get_detector(self) -> OnnxObbDetector:
        if self._detector is None:
            self._detector = OnnxObbDetector(
                onnx_path=self.onnx_weights,
                device=self.device,
                imgsz=self.imgsz,
                conf_thres=self.conf_thres,
                iou_thres=self.iou_thres,
                max_det=self.max_det,
                intra_threads=self.intra_threads,
            )
        return self._detector

    def run(
        self,
        plant_code: str,
        ortho_tif: Path,
        input_gpkg: Path,
        output_gpkg: Path,
        pred_gpkg_cache: Optional[Path] = None,
        use_cached_preds: bool = False,
        overlap: float = 0.20,
        max_match_radius_m: float = 0.95,
        max_gap_extension_m: float = 20.0,
        spring_weight: float = 1.50,
        min_conf_for_recovery: float = 0.40,
    ) -> AutoCompleteStats:
        """Chạy trọn quy trình nạp Ortho + .gpkg -> ONNX -> SpatialGridIndex -> xuất .gpkg hoàn thiện."""
        t_start = time.perf_counter()
        gdf_in, aoi_gdf = load_and_normalize_gpkg(input_gpkg, plant_code)
        aoi_union = aoi_gdf.geometry.union_all() if aoi_gdf is not None and len(aoi_gdf) > 0 else None

        if use_cached_preds and pred_gpkg_cache is not None and pred_gpkg_cache.exists():
            pred_all = gpd.read_file(pred_gpkg_cache, layer="ai1_predictions")
            if aoi_union is not None and len(pred_all) > 0:
                in_mask = pred_all.geometry.centroid.within(aoi_union).to_numpy()
                pred_gdf = pred_all.loc[in_mask].reset_index(drop=True)
                outside_cnt = int((~in_mask).sum())
            else:
                pred_gdf = pred_all
                outside_cnt = 0
            providers = ["CACHED_GPKG"]
            infer_info = {
                "pred_gdf": pred_gdf,
                "valid_tiles": 0,
                "raw_detections": len(pred_all),
                "after_nms_total": len(pred_all),
                "inside_aoi": len(pred_gdf),
                "outside_aoi": outside_cnt,
                "infer_sec": 0.0,
                "nms_sec": 0.0,
            }
        else:
            det = self._get_detector()
            providers = det.active_providers
            infer_info = run_onnx_sliding_window(
                detector=det,
                plant_code=plant_code,
                tif_path=ortho_tif,
                tile_size=self.imgsz,
                overlap=overlap,
                iou_thres=self.iou_thres,
                ios_thres=self.ios_thres,
                aoi_union=aoi_union,
                pred_out_gpkg=pred_gpkg_cache,
            )

        _, snap_info = complete_gpkg_with_spatial_index(
            plant_code=plant_code,
            gdf_in=gdf_in,
            aoi_gdf=aoi_gdf,
            pred_gdf=infer_info["pred_gdf"],
            output_gpkg=output_gpkg,
            max_match_radius_m=max_match_radius_m,
            max_gap_extension_m=max_gap_extension_m,
            spring_weight=spring_weight,
            min_conf_for_recovery=min_conf_for_recovery,
        )

        total_sec = time.perf_counter() - t_start
        return AutoCompleteStats(
            plant_code=plant_code.upper(),
            onnx_weights=str(self.onnx_weights),
            device=self.device,
            providers=providers,
            valid_tiles=infer_info["valid_tiles"],
            raw_detections=infer_info["raw_detections"],
            after_nms_total=infer_info["after_nms_total"],
            inside_aoi=infer_info["inside_aoi"],
            outside_aoi=infer_info["outside_aoi"],
            input_modules=len(gdf_in),
            matched_known_modules=snap_info["matched_known_modules"],
            recovered_new_modules=snap_info["recovered_new_modules"],
            rejected_candidates=snap_info["rejected_candidates"],
            output_total_modules=snap_info["output_total_modules"],
            raw_collinearity_rms_cm=snap_info["raw_collinearity_rms_cm"],
            ms_collinearity_rms_cm=snap_info["ms_collinearity_rms_cm"],
            snapped_collinearity_rms_cm=snap_info["snapped_collinearity_rms_cm"],
            raw_pitch_u_std_cm=snap_info["raw_pitch_u_std_cm"],
            snapped_pitch_u_std_cm=snap_info["snapped_pitch_u_std_cm"],
            infer_sec=round(infer_info["infer_sec"], 2),
            nms_sec=round(infer_info["nms_sec"], 2),
            snap_sec=round(snap_info["snap_sec"], 2),
            total_sec=round(total_sec, 2),
            output_gpkg=str(output_gpkg),
        )
