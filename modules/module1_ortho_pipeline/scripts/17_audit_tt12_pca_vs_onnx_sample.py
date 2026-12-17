#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 1 - Independent Stratified Audit of TT12 Recovered Panels (PCA V3 vs AI 1 ONNX).

Muc tieu:
  1. Lay mau phan tang co dinh (N = 80, seed = 42) theo Block trong 5.219 tam pin
     duoc khoi phuc bang PCA (thientan_completed.gpkg, is_distorted_recovered = 1).
  2. Lay them mau phan tang N = 20 trong nhom ung vien "ONNX-only" (nhung tam co trong
     5.544 ung vien cua tt12_onnx_completed.gpkg nhung khong khop trong 5.219 tam PCA)
     de giai trinh nguon goc chenh lech +325 tam tai TT12.
  3. Doc truc tiep anh nen Ortho Z21 tu data/artifacts/tt12_ortho.pmtiles (PMTiles v3),
     chong da giac PCA (vang/cyan), da giac goc QGIS lan can (xanh la), va box AI 1 ONNX
     (hong dashed) len anh Ortho that de xuat bo anh kiem dinh truc quan (Contact Sheets)
     cung bang chi so doc lap (pho mau pixel, khoang cach tam, Skew-IoU voi ONNX).
"""

from __future__ import annotations

import gzip
import io
import json
import math
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd
from PIL import Image
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import Polygon

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

REPO_ROOT = Path(__file__).resolve().parents[3]
PCA_GPKG = REPO_ROOT / "data" / "gpkg" / "thientan_completed.gpkg"
ONNX_COMP_GPKG = REPO_ROOT / "data" / "artifacts" / "ai1_onnx_completed" / "tt12_onnx_completed.gpkg"
ONNX_PRED_GPKG = REPO_ROOT / "data" / "artifacts" / "ai1_onnx_predictions" / "tt12_ai1_onnx_preds.gpkg"
TT12_PMTILES = REPO_ROOT / "data" / "artifacts" / "tt12_ortho.pmtiles"

OUT_TASK12_METRICS = REPO_ROOT / "docs" / "report" / "module-1" / "task1_2_pca_gap_interp" / "metrics"
OUT_TASK12_FIGURES = REPO_ROOT / "docs" / "report" / "module-1" / "task1_2_pca_gap_interp" / "figures"
OUT_TASK51_FIGURES = REPO_ROOT / "docs" / "report" / "module-1" / "task5_1_onnx_pipeline" / "figures"

SEED = 42
N_PCA_SAMPLE = 80
N_ONNX_ONLY_SAMPLE = 20
ZOOM_LEVEL = 21
HALF_BOX_M = 3.6  # 7.2m x 7.2m context window around each sampled panel


# ---------------------------------------------------------------------------
# Minimal Pure-Python PMTiles v3 Reader (Hilbert ZXY tile lookup)
# ---------------------------------------------------------------------------
def _read_varint(buf: bytes, pos: int) -> Tuple[int, int]:
    result = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7


def _rot(n: int, x: int, y: int, rx: int, ry: int) -> Tuple[int, int]:
    if ry == 0:
        if rx == 1:
            x = n - 1 - x
            y = n - 1 - y
        x, y = y, x
    return x, y


def _zxy_to_tile_id(z: int, x: int, y: int) -> int:
    if z == 0:
        return 0
    base_id = (4**z - 1) // 3
    n = 1 << z
    d = 0
    s = n >> 1
    tx, ty = x, y
    while s > 0:
        rx = 1 if (tx & s) > 0 else 0
        ry = 1 if (ty & s) > 0 else 0
        d += s * s * ((3 * rx) ^ ry)
        tx, ty = _rot(s, tx, ty, rx, ry)
        s >>= 1
    return base_id + d


def _decode_directory(raw: bytes, internal_compression: int) -> List[Tuple[int, int, int, int]]:
    if internal_compression == 2:  # gzip
        raw = gzip.decompress(raw)
    pos = 0
    n_entries, pos = _read_varint(raw, pos)
    tile_ids: List[int] = []
    last_id = 0
    for _ in range(n_entries):
        delta, pos = _read_varint(raw, pos)
        last_id += delta
        tile_ids.append(last_id)
    run_lengths: List[int] = []
    for _ in range(n_entries):
        rl, pos = _read_varint(raw, pos)
        run_lengths.append(rl)
    lengths: List[int] = []
    for _ in range(n_entries):
        ln, pos = _read_varint(raw, pos)
        lengths.append(ln)
    offsets: List[int] = []
    for i in range(n_entries):
        off, pos = _read_varint(raw, pos)
        if off == 0 and i > 0:
            offsets.append(offsets[i - 1] + lengths[i - 1])
        else:
            offsets.append(off - 1)
    return list(zip(tile_ids, offsets, lengths, run_lengths))


def _find_tile_entry(entries: List[Tuple[int, int, int, int]], tile_id: int) -> Optional[Tuple[int, int, int, int]]:
    lo, hi = 0, len(entries) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        tid, _, _, rl = entries[mid]
        if tile_id < tid:
            hi = mid - 1
        elif tile_id > tid:
            if rl > 0 and tile_id < tid + rl:
                return entries[mid]
            lo = mid + 1
        else:
            return entries[mid]
    if hi >= 0:
        hi_tid, _, _, rl = entries[hi]
        if rl == 0:
            return entries[hi]
        if hi_tid <= tile_id < hi_tid + rl:
            return entries[hi]
    return None


class PMTilesReader:
    def __init__(self, path: Path):
        self.path = path
        self.fp = open(path, "rb")
        header = self.fp.read(127)
        if header[:7] != b"PMTiles" or header[7] != 3:
            raise ValueError(f"Unsupported PMTiles header in {path}")
        (
            self.root_dir_offset,
            self.root_dir_length,
            self.json_metadata_offset,
            self.json_metadata_length,
            self.leaf_dirs_offset,
            self.leaf_dirs_length,
            self.tile_data_offset,
            self.tile_data_length,
            self.n_addressed_tiles,
            self.n_tile_entries,
        ) = struct.unpack("<10Q", header[8:88])
        self.internal_compression = header[97]
        self.tile_compression = header[98]
        self.tile_type = header[99]
        self.min_zoom = header[100]
        self.max_zoom = header[101]

        self.fp.seek(self.root_dir_offset)
        self.root_entries = _decode_directory(self.fp.read(self.root_dir_length), self.internal_compression)
        self._leaf_cache: Dict[Tuple[int, int], List[Tuple[int, int, int, int]]] = {}
        self._tile_img_cache: Dict[Tuple[int, int, int], Optional[np.ndarray]] = {}

    def close(self) -> None:
        self.fp.close()

    def get_tile_bytes(self, z: int, x: int, y: int) -> Optional[bytes]:
        tile_id = _zxy_to_tile_id(z, x, y)
        entries = self.root_entries
        for _ in range(4):
            entry = _find_tile_entry(entries, tile_id)
            if entry is None:
                return None
            _tid, off, ln, rl = entry
            if rl > 0:
                self.fp.seek(self.tile_data_offset + off)
                data = self.fp.read(ln)
                if self.tile_compression == 2:
                    data = gzip.decompress(data)
                return data
            key = (off, ln)
            if key not in self._leaf_cache:
                self.fp.seek(self.leaf_dirs_offset + off)
                self._leaf_cache[key] = _decode_directory(self.fp.read(ln), self.internal_compression)
            entries = self._leaf_cache[key]
        return None

    def get_tile_rgb(self, z: int, x: int, y: int) -> Optional[np.ndarray]:
        key = (z, x, y)
        if key not in self._tile_img_cache:
            raw = self.get_tile_bytes(z, x, y)
            if raw is None:
                self._tile_img_cache[key] = None
            else:
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                self._tile_img_cache[key] = np.asarray(img, dtype=np.uint8)
        return self._tile_img_cache[key]


# ---------------------------------------------------------------------------
# Web Mercator <-> EPSG:32649 Coordinate Helpers
# ---------------------------------------------------------------------------
UTM_TO_WGS84 = Transformer.from_crs("EPSG:32649", "EPSG:4326", always_xy=True)


def lonlat_to_tile_px(lon: float, lat: float, z: int, tile_size: int = 256) -> Tuple[float, float]:
    n = float(1 << z)
    x_tile = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y_tile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return x_tile * tile_size, y_tile * tile_size


def utm_to_global_px(x_utm: float, y_utm: float, z: int, tile_size: int = 256) -> Tuple[float, float]:
    lon, lat = UTM_TO_WGS84.transform(x_utm, y_utm)
    return lonlat_to_tile_px(lon, lat, z, tile_size=tile_size)


def crop_ortho_patch_from_pmtiles(
    reader: PMTilesReader,
    cx_utm: float,
    cy_utm: float,
    half_box_m: float = HALF_BOX_M,
    z: int = ZOOM_LEVEL,
) -> Tuple[np.ndarray, float, float, int]:
    """
    Crop an RGB patch from PMTiles around (cx_utm, cy_utm) +- half_box_m.
    Returns (rgb_img_uint8, origin_gx, origin_gy, tile_size).
    """
    # Probe tile size once
    probe_lon, probe_lat = UTM_TO_WGS84.transform(cx_utm, cy_utm)
    n = float(1 << z)
    tx0 = int((probe_lon + 180.0) / 360.0 * n)
    ty0 = int((1.0 - math.asinh(math.tan(math.radians(probe_lat))) / math.pi) / 2.0 * n)
    probe_tile = reader.get_tile_rgb(z, tx0, ty0)
    tile_size = probe_tile.shape[0] if probe_tile is not None else 256

    corners_utm = [
        (cx_utm - half_box_m, cy_utm - half_box_m),
        (cx_utm + half_box_m, cy_utm - half_box_m),
        (cx_utm + half_box_m, cy_utm + half_box_m),
        (cx_utm - half_box_m, cy_utm + half_box_m),
    ]
    gpts = [utm_to_global_px(x, y, z, tile_size=tile_size) for x, y in corners_utm]
    gx_min = int(math.floor(min(p[0] for p in gpts)))
    gx_max = int(math.ceil(max(p[0] for p in gpts)))
    gy_min = int(math.floor(min(p[1] for p in gpts)))
    gy_max = int(math.ceil(max(p[1] for p in gpts)))

    w = max(1, gx_max - gx_min)
    h = max(1, gy_max - gy_min)
    canvas = np.zeros((h, w, 3), dtype=np.uint8)

    tx_min = gx_min // tile_size
    tx_max = (gx_max - 1) // tile_size
    ty_min = gy_min // tile_size
    ty_max = (gy_max - 1) // tile_size

    for ty in range(ty_min, ty_max + 1):
        for tx in range(tx_min, tx_max + 1):
            tile = reader.get_tile_rgb(z, tx, ty)
            if tile is None:
                continue
            tile_gx0 = tx * tile_size
            tile_gy0 = ty * tile_size
            inter_x0 = max(gx_min, tile_gx0)
            inter_x1 = min(gx_max, tile_gx0 + tile_size)
            inter_y0 = max(gy_min, tile_gy0)
            inter_y1 = min(gy_max, tile_gy0 + tile_size)
            if inter_x1 <= inter_x0 or inter_y1 <= inter_y0:
                continue
            canvas[
                inter_y0 - gy_min : inter_y1 - gy_min,
                inter_x0 - gx_min : inter_x1 - gx_min,
            ] = tile[
                inter_y0 - tile_gy0 : inter_y1 - tile_gy0,
                inter_x0 - tile_gx0 : inter_x1 - tile_gx0,
            ]

    return canvas, float(gx_min), float(gy_min), tile_size


def geom_to_local_px(geom: Polygon, gx0: float, gy0: float, z: int, tile_size: int) -> np.ndarray:
    coords = list(geom.exterior.coords)
    pts = []
    for x, y in coords:
        gx, gy = utm_to_global_px(x, y, z, tile_size=tile_size)
        pts.append([gx - gx0, gy - gy0])
    return np.asarray(pts, dtype=np.float32)


def extract_polygon_spectral_stats(
    patch_rgb: np.ndarray,
    poly_px: np.ndarray,
    thresholds: Optional[Dict[str, float]] = None,
) -> Dict[str, float]:
    h, w = patch_rgb.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    pts_i32 = np.round(poly_px).astype(np.int32).reshape(-1, 1, 2)
    cv2.fillPoly(mask, [pts_i32], 1)
    ys, xs = np.nonzero(mask == 1)
    if len(ys) < 5:
        return {
            "n_pixels": int(len(ys)),
            "valid_px_ratio": 0.0,
            "panel_pixel_ratio": 0.0,
            "median_luma": 0.0,
            "median_rb": 0.0,
            "median_exg": 0.0,
        }
    rgb = patch_rgb[ys, xs].astype(np.float64)
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    valid = ((r + g + b) > 15.0) & ((r + g + b) < 755.0)
    valid_ratio = float(valid.mean())
    if valid.sum() < 5:
        return {
            "n_pixels": int(len(ys)),
            "valid_px_ratio": round(valid_ratio, 4),
            "panel_pixel_ratio": 0.0,
            "median_luma": 0.0,
            "median_rb": 0.0,
            "median_exg": 0.0,
        }
    rv, gv, bv = r[valid], g[valid], b[valid]
    luma = 0.299 * rv + 0.587 * gv + 0.114 * bv
    rb = rv - bv
    exg = 2.0 * gv - rv - bv

    panel_ratio = 0.0
    if thresholds is not None:
        is_panel = (
            (luma >= thresholds["min_luma"])
            & (luma <= thresholds["max_luma"])
            & (rb <= thresholds["max_rb"])
            & (exg <= thresholds["max_exg"])
        )
        panel_ratio = float(is_panel.mean())

    return {
        "n_pixels": int(len(ys)),
        "valid_px_ratio": round(valid_ratio, 4),
        "panel_pixel_ratio": round(panel_ratio, 4),
        "median_luma": round(float(np.median(luma)), 2),
        "median_rb": round(float(np.median(rb)), 2),
        "median_exg": round(float(np.median(exg)), 2),
    }


def calibrate_pmtiles_panel_thresholds(
    reader: PMTilesReader,
    orig_gdf: gpd.GeoDataFrame,
    sample_size: int = 300,
) -> Dict[str, float]:
    sample = orig_gdf.sample(n=min(sample_size, len(orig_gdf)), random_state=SEED)
    luma_list, rb_list, exg_list = [], [], []
    for geom in sample.geometry:
        c = geom.centroid
        patch, gx0, gy0, ts = crop_ortho_patch_from_pmtiles(reader, c.x, c.y, half_box_m=2.0)
        poly_px = geom_to_local_px(geom, gx0, gy0, ZOOM_LEVEL, ts)
        st = extract_polygon_spectral_stats(patch, poly_px, thresholds=None)
        if st["valid_px_ratio"] > 0.5:
            luma_list.append(st["median_luma"])
            rb_list.append(st["median_rb"])
            exg_list.append(st["median_exg"])
    return {
        "min_luma": max(float(np.percentile(luma_list, 2)) - 25.0, 20.0),
        "max_luma": min(float(np.percentile(luma_list, 95)) + 38.0, 210.0),
        "max_rb": float(np.percentile(rb_list, 95)) + 12.0,
        "max_exg": float(np.percentile(exg_list, 95)) + 18.0,
    }


def stratified_sample_by_block(df: gpd.GeoDataFrame, n_total: int, seed: int = SEED) -> gpd.GeoDataFrame:
    rng = np.random.default_rng(seed)
    counts = df["layer"].value_counts().sort_index()
    # Proportional allocation with floor >= 1 per non-empty block
    raw_alloc = (counts / counts.sum()) * n_total
    alloc = np.floor(raw_alloc).astype(int).clip(lower=1)
    diff = n_total - int(alloc.sum())
    if diff > 0:
        fracs = (raw_alloc - np.floor(raw_alloc)).sort_values(ascending=False)
        for blk in fracs.index[:diff]:
            alloc[blk] += 1
    elif diff < 0:
        # Trim from largest blocks
        for blk in alloc.sort_values(ascending=False).index:
            while diff < 0 and alloc[blk] > 1:
                alloc[blk] -= 1
                diff += 1

    parts = []
    for blk, k in alloc.items():
        sub = df[df["layer"] == blk]
        k_use = min(int(k), len(sub))
        idx = rng.choice(sub.index.to_numpy(), size=k_use, replace=False)
        parts.append(sub.loc[idx])
    out = pd.concat(parts).sort_values(["layer", "String_ID", "module_id"]).reset_index(drop=True)
    return gpd.GeoDataFrame(out, geometry="geometry", crs=df.crs)


def compute_iou(g1: Polygon, g2: Polygon) -> float:
    try:
        inter = g1.intersection(g2).area
        if inter <= 0.0:
            return 0.0
        union = g1.union(g2).area
        return float(inter / union) if union > 0.0 else 0.0
    except Exception:
        return 0.0


def render_contact_sheet(
    records: List[Dict],
    patches: List[np.ndarray],
    out_path: Path,
    title: str,
    nrows: int,
    ncols: int,
    target_color_label: str = "PCA Recovered (Yellow)",
) -> None:
    fig, axes = plt.subplots(nrows, ncols, figsize=(ncols * 2.55, nrows * 2.75), dpi=160)
    axes_flat = np.asarray(axes).ravel()
    for idx, ax in enumerate(axes_flat):
        if idx >= len(records):
            ax.axis("off")
            continue
        rec = records[idx]
        ax.imshow(patches[idx])
        # Color border by automated cross-check status
        border_col = {
            "CONFIRMED_BOTH": "#00e676",
            "SPECTRAL_ONLY": "#ffd600",
        }.get(rec["auto_status"], "#ff5252")
        for sp in ax.spines.values():
            sp.set_edgecolor(border_col)
            sp.set_linewidth(2.2)
        ax.set_xticks([])
        ax.set_yticks([])
        short_id = str(rec["module_id"]).replace("tt12_", "")
        if len(short_id) > 22:
            short_id = short_id[:10] + ".." + short_id[-10:]
        ax.set_title(
            f"#{rec['sample_idx']:02d} {rec['block']} | px={rec['panel_pixel_ratio']*100:.0f}%\n"
            f"ONNX IoU={rec['max_onnx_pred_iou']:.2f} | {short_id}",
            fontsize=6.8,
            pad=2.5,
        )

    legend_handles = [
        Patch(facecolor="none", edgecolor="#ffd600", linewidth=2.0, label=target_color_label),
        Patch(facecolor="none", edgecolor="#00e676", linewidth=1.6, label="Original QGIS Neighbors (Green)"),
        Patch(facecolor="none", edgecolor="#ff4081", linewidth=1.6, label="AI 1 ONNX Preds (Magenta)"),
        Patch(facecolor="none", edgecolor="#00e676", linewidth=2.4, label="Frame Green: Spectral>=45% + ONNX Confirmed"),
        Patch(facecolor="none", edgecolor="#ffd600", linewidth=2.4, label="Frame Yellow: Spectral>=45% (ONNX missed/shifted)"),
        Patch(facecolor="none", edgecolor="#ff5252", linewidth=2.4, label="Frame Red: Low Spectral (<45%) — Needs Visual Check"),
    ]
    fig.suptitle(title, fontsize=12.5, fontweight="bold", y=0.992)
    fig.legend(handles=legend_handles, loc="lower center", ncol=3, fontsize=8.0, frameon=True, bbox_to_anchor=(0.5, 0.002))
    plt.tight_layout(rect=[0.0, 0.045, 1.0, 0.972])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def draw_overlay_patch(
    patch_rgb: np.ndarray,
    gx0: float,
    gy0: float,
    tile_size: int,
    target_geom: Polygon,
    neighbor_orig_geoms: List[Polygon],
    neighbor_onnx_geoms: List[Polygon],
) -> np.ndarray:
    canvas = patch_rgb.copy()
    # Upscale 2x for crisp polygon anti-aliased strokes
    scale = 2
    canvas = cv2.resize(canvas, (canvas.shape[1] * scale, canvas.shape[0] * scale), interpolation=cv2.INTER_CUBIC)

    def _to_pts(g: Polygon) -> np.ndarray:
        p = geom_to_local_px(g, gx0, gy0, ZOOM_LEVEL, tile_size) * scale
        return np.round(p).astype(np.int32).reshape(-1, 1, 2)

    for g in neighbor_orig_geoms:
        cv2.polylines(canvas, [_to_pts(g)], isClosed=True, color=(0, 230, 118), thickness=1, lineType=cv2.LINE_AA)
    for g in neighbor_onnx_geoms:
        cv2.polylines(canvas, [_to_pts(g)], isClosed=True, color=(255, 64, 129), thickness=1, lineType=cv2.LINE_AA)
    cv2.polylines(canvas, [_to_pts(target_geom)], isClosed=True, color=(255, 214, 0), thickness=2, lineType=cv2.LINE_AA)
    return canvas


def _find_nearest_onnx_pred(
    geom: Any,
    centroid: Any,
    onnx_pred_tree: cKDTree,
    onnx_pred_gdf: gpd.GeoDataFrame,
) -> Tuple[float, float, float]:
    near_pred_idxs = onnx_pred_tree.query_ball_point([centroid.x, centroid.y], r=2.0)
    best_iou = 0.0
    best_conf = 0.0
    min_dist = 99.0
    for j in near_pred_idxs:
        pg = onnx_pred_gdf.geometry.iloc[j]
        d = float(centroid.distance(pg.centroid))
        if d < min_dist:
            min_dist = d
        iou = compute_iou(geom, pg)
        if iou > best_iou:
            best_iou = iou
            best_conf = float(onnx_pred_gdf["confidence"].iloc[j])
    return best_iou, best_conf, min_dist


def _classify_auto_status(spectral_ok: bool, onnx_confirmed: bool) -> str:
    if spectral_ok and onnx_confirmed:
        return "CONFIRMED_BOTH"
    if spectral_ok:
        return "SPECTRAL_ONLY"
    if onnx_confirmed:
        return "ONNX_ONLY_LOW_SPEC"
    return "BORDERLINE_REVIEW"


def _evaluate_sample_group(
    reader: PMTilesReader,
    sample_gdf: gpd.GeoDataFrame,
    group_name: str,
    *,
    thresholds: Dict[str, float],
    orig_tree: cKDTree,
    onnx_pred_tree: cKDTree,
    onnx_rec_tree: cKDTree,
    pca_orig: gpd.GeoDataFrame,
    onnx_pred_gdf: gpd.GeoDataFrame,
) -> Tuple[List[Dict], List[np.ndarray]]:
    records: List[Dict] = []
    overlay_patches: List[np.ndarray] = []
    for i, row in sample_gdf.iterrows():
        geom = row.geometry
        c = geom.centroid
        patch, gx0, gy0, ts = crop_ortho_patch_from_pmtiles(reader, c.x, c.y, half_box_m=HALF_BOX_M, z=ZOOM_LEVEL)
        poly_px = geom_to_local_px(geom, gx0, gy0, ZOOM_LEVEL, ts)
        spec = extract_polygon_spectral_stats(patch, poly_px, thresholds=thresholds)

        best_iou, best_conf, min_dist = _find_nearest_onnx_pred(geom, c, onnx_pred_tree, onnx_pred_gdf)
        d_oc, _ = onnx_rec_tree.query([c.x, c.y], k=1)

        onnx_confirmed = (best_iou >= 0.30) or (min_dist <= 0.524)
        spectral_ok = spec["panel_pixel_ratio"] >= 0.45
        auto_status = _classify_auto_status(spectral_ok, onnx_confirmed)

        n_orig_idxs = orig_tree.query_ball_point([c.x, c.y], r=HALF_BOX_M + 1.5)
        n_pred_idxs = onnx_pred_tree.query_ball_point([c.x, c.y], r=HALF_BOX_M + 1.0)
        ov = draw_overlay_patch(
            patch,
            gx0,
            gy0,
            ts,
            target_geom=geom,
            neighbor_orig_geoms=[pca_orig.geometry.iloc[j] for j in n_orig_idxs],
            neighbor_onnx_geoms=[onnx_pred_gdf.geometry.iloc[j] for j in n_pred_idxs],
        )
        overlay_patches.append(ov)

        records.append(
            {
                "sample_group": group_name,
                "sample_idx": i + 1,
                "module_id": str(row["module_id"]),
                "mvt_id": int(row["mvt_id"]) if pd.notna(row["mvt_id"]) else -1,
                "block": str(row["layer"]),
                "string_id": str(row["String_ID"]),
                "centroid_x_utm": round(float(c.x), 3),
                "centroid_y_utm": round(float(c.y), 3),
                "area_m2": round(float(geom.area), 3),
                "n_pixels": spec["n_pixels"],
                "valid_px_ratio": spec["valid_px_ratio"],
                "panel_pixel_ratio": spec["panel_pixel_ratio"],
                "median_luma": spec["median_luma"],
                "median_rb": spec["median_rb"],
                "nearest_onnx_pred_dist_m": round(float(min_dist), 3) if min_dist < 90 else None,
                "max_onnx_pred_iou": round(float(best_iou), 4),
                "onnx_pred_conf": round(float(best_conf), 4),
                "nearest_onnx_completed_dist_m": round(float(d_oc), 3),
                "onnx_confirmed": bool(onnx_confirmed),
                "spectral_ok": bool(spectral_ok),
                "auto_status": auto_status,
            }
        )
    return records, overlay_patches


def main() -> None:
    print("Loading TT12 GeoPackages...")
    pca_gdf = gpd.read_file(PCA_GPKG, layer="modules")
    onnx_comp_gdf = gpd.read_file(ONNX_COMP_GPKG, layer="modules")
    onnx_pred_gdf = gpd.read_file(ONNX_PRED_GPKG, layer="ai1_predictions")

    pca_orig = pca_gdf[~pca_gdf["is_distorted_recovered"].astype(bool)].copy().reset_index(drop=True)
    pca_rec = pca_gdf[pca_gdf["is_distorted_recovered"].astype(bool)].copy().reset_index(drop=True)
    onnx_rec = onnx_comp_gdf[onnx_comp_gdf["is_distorted_recovered"].astype(bool)].copy().reset_index(drop=True)

    print(f"TT12 PCA: total={len(pca_gdf)}, orig={len(pca_orig)}, recovered={len(pca_rec)}")
    print(f"TT12 ONNX Completed: total={len(onnx_comp_gdf)}, recovered={len(onnx_rec)}")
    print(f"TT12 ONNX Raw Preds: total={len(onnx_pred_gdf)}")

    # Build spatial KD-trees
    orig_pts = np.column_stack([pca_orig.geometry.centroid.x, pca_orig.geometry.centroid.y])
    orig_tree = cKDTree(orig_pts)

    onnx_pred_pts = np.column_stack([onnx_pred_gdf.geometry.centroid.x, onnx_pred_gdf.geometry.centroid.y])
    onnx_pred_tree = cKDTree(onnx_pred_pts)

    onnx_rec_pts = np.column_stack([onnx_rec.geometry.centroid.x, onnx_rec.geometry.centroid.y])
    onnx_rec_tree = cKDTree(onnx_rec_pts)

    pca_rec_pts = np.column_stack([pca_rec.geometry.centroid.x, pca_rec.geometry.centroid.y])
    pca_rec_tree = cKDTree(pca_rec_pts)

    # Full-population cross-check: how many of 5,219 PCA recovered are independently confirmed by AI 1 ONNX?
    d_pca_to_pred, _ = onnx_pred_tree.query(pca_rec_pts, k=1)
    d_pca_to_onnx_rec, _ = onnx_rec_tree.query(pca_rec_pts, k=1)
    full_pca_near_onnx_pred_0524 = int((d_pca_to_pred <= 0.524).sum())
    full_pca_near_onnx_pred_1000 = int((d_pca_to_pred <= 1.0).sum())
    full_pca_near_onnx_rec_0524 = int((d_pca_to_onnx_rec <= 0.524).sum())

    # Identify ONNX-only candidates (in 5,544 ONNX recovered, but > 0.524m away from any of 5,219 PCA recovered)
    d_onnx_to_pca, _ = pca_rec_tree.query(onnx_rec_pts, k=1)
    onnx_only_mask = d_onnx_to_pca > 0.524
    onnx_only_gdf = onnx_rec[onnx_only_mask].copy().reset_index(drop=True)
    print(f"Full TT12 cross-check: PCA->ONNX_pred<=0.524m: {full_pca_near_onnx_pred_0524}/{len(pca_rec)} ({100*full_pca_near_onnx_pred_0524/len(pca_rec):.2f}%), "
          f"PCA->ONNX_rec<=0.524m: {full_pca_near_onnx_rec_0524}/{len(pca_rec)} ({100*full_pca_near_onnx_rec_0524/len(pca_rec):.2f}%), "
          f"ONNX-only excess candidates: {len(onnx_only_gdf)}")

    reader = PMTilesReader(TT12_PMTILES)
    try:
        print("Calibrating spectral thresholds from 300 original QGIS panels on Z21 PMTiles...")
        thresholds = calibrate_pmtiles_panel_thresholds(reader, pca_orig, sample_size=300)
        print("Calibrated thresholds:", thresholds)

        # Stratified sample 80 PCA panels
        pca_sample = stratified_sample_by_block(pca_rec, N_PCA_SAMPLE, seed=SEED)
        # Stratified sample 20 ONNX-only panels
        onnx_only_sample = stratified_sample_by_block(onnx_only_gdf, N_ONNX_ONLY_SAMPLE, seed=SEED)

        eval_kwargs = {
            "thresholds": thresholds,
            "orig_tree": orig_tree,
            "onnx_pred_tree": onnx_pred_tree,
            "onnx_rec_tree": onnx_rec_tree,
            "pca_orig": pca_orig,
            "onnx_pred_gdf": onnx_pred_gdf,
        }
        pca_records, pca_patches = _evaluate_sample_group(reader, pca_sample, "PCA_V3_RECOVERED", **eval_kwargs)
        onnx_records, onnx_patches = _evaluate_sample_group(reader, onnx_only_sample, "ONNX_ONLY_EXCESS", **eval_kwargs)

        # Render 2 sheets for 80 PCA panels + 1 sheet for 20 ONNX-only panels
        render_contact_sheet(
            pca_records[:40],
            pca_patches[:40],
            OUT_TASK12_FIGURES / "tt12_pca_80sample_audit_sheet1.png",
            title="TT12 Independent Stratified Audit (Samples #01-#40 / 80) — PCA V3 Recovered vs Z21 Ortho & AI 1 ONNX",
            nrows=5,
            ncols=8,
        )
        render_contact_sheet(
            pca_records[40:80],
            pca_patches[40:80],
            OUT_TASK12_FIGURES / "tt12_pca_80sample_audit_sheet2.png",
            title="TT12 Independent Stratified Audit (Samples #41-#80 / 80) — PCA V3 Recovered vs Z21 Ortho & AI 1 ONNX",
            nrows=5,
            ncols=8,
        )
        render_contact_sheet(
            onnx_records,
            onnx_patches,
            OUT_TASK51_FIGURES / "tt12_onnx_only_20sample_audit_sheet.png",
            title="TT12 ONNX-Only Excess Candidates Audit (20 Stratified Samples from ONNX 5,544 vs PCA 5,219)",
            nrows=4,
            ncols=5,
            target_color_label="ONNX-Only Candidate (Yellow)",
        )

        # Save CSV & JSON
        OUT_TASK12_METRICS.mkdir(parents=True, exist_ok=True)
        all_df = pd.DataFrame(pca_records + onnx_records)
        csv_path = OUT_TASK12_METRICS / "tt12_stratified_80_sample_audit.csv"
        all_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

        pca_df = pd.DataFrame(pca_records)
        onnx_df = pd.DataFrame(onnx_records)
        summary = {
            "plant_code": "TT12",
            "seed": SEED,
            "ortho_source": str(TT12_PMTILES.relative_to(REPO_ROOT)).replace("\\", "/"),
            "ortho_zoom": ZOOM_LEVEL,
            "population_counts": {
                "pca_total_modules": int(len(pca_gdf)),
                "pca_original_qgis": int(len(pca_orig)),
                "pca_recovered": int(len(pca_rec)),
                "onnx_completed_total": int(len(onnx_comp_gdf)),
                "onnx_completed_recovered": int(len(onnx_rec)),
                "onnx_raw_predictions": int(len(onnx_pred_gdf)),
                "full_pca_confirmed_by_onnx_pred_0524m": full_pca_near_onnx_pred_0524,
                "full_pca_confirmed_by_onnx_pred_0524m_pct": round(100.0 * full_pca_near_onnx_pred_0524 / len(pca_rec), 2),
                "full_pca_confirmed_by_onnx_pred_1000m": full_pca_near_onnx_pred_1000,
                "full_pca_confirmed_by_onnx_pred_1000m_pct": round(100.0 * full_pca_near_onnx_pred_1000 / len(pca_rec), 2),
                "full_pca_confirmed_by_onnx_completed_0524m": full_pca_near_onnx_rec_0524,
                "full_pca_confirmed_by_onnx_completed_0524m_pct": round(100.0 * full_pca_near_onnx_rec_0524 / len(pca_rec), 2),
                "onnx_only_excess_count": int(len(onnx_only_gdf)),
            },
            "spectral_thresholds_z21": thresholds,
            "pca_80_sample_summary": {
                "n_samples": int(len(pca_df)),
                "block_distribution": pca_df["block"].value_counts().sort_index().to_dict(),
                "spectral_ok_count": int(pca_df["spectral_ok"].sum()),
                "spectral_ok_pct": round(100.0 * float(pca_df["spectral_ok"].mean()), 2),
                "onnx_confirmed_count": int(pca_df["onnx_confirmed"].sum()),
                "onnx_confirmed_pct": round(100.0 * float(pca_df["onnx_confirmed"].mean()), 2),
                "confirmed_both_count": int((pca_df["auto_status"] == "CONFIRMED_BOTH").sum()),
                "spectral_only_count": int((pca_df["auto_status"] == "SPECTRAL_ONLY").sum()),
                "onnx_only_low_spec_count": int((pca_df["auto_status"] == "ONNX_ONLY_LOW_SPEC").sum()),
                "borderline_review_count": int((pca_df["auto_status"] == "BORDERLINE_REVIEW").sum()),
                "mean_panel_pixel_ratio": round(float(pca_df["panel_pixel_ratio"].mean()), 4),
                "median_onnx_pred_iou": round(float(pca_df["max_onnx_pred_iou"].median()), 4),
            },
            "onnx_only_20_sample_summary": {
                "n_samples": int(len(onnx_df)),
                "spectral_ok_count": int(onnx_df["spectral_ok"].sum()),
                "spectral_ok_pct": round(100.0 * float(onnx_df["spectral_ok"].mean()), 2),
                "onnx_confirmed_count": int(onnx_df["onnx_confirmed"].sum()),
                "onnx_confirmed_pct": round(100.0 * float(onnx_df["onnx_confirmed"].mean()), 2),
                "borderline_review_count": int((onnx_df["auto_status"] == "BORDERLINE_REVIEW").sum()),
                "mean_panel_pixel_ratio": round(float(onnx_df["panel_pixel_ratio"].mean()), 4),
            },
        }
        json_path = OUT_TASK12_METRICS / "tt12_stratified_80_sample_audit.json"
        json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        print(f"\nSaved CSV: {csv_path}")
        print(f"Saved JSON: {json_path}")
    finally:
        reader.close()


if __name__ == "__main__":
    main()
