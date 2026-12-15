from dataclasses import dataclass
from pathlib import Path
import re
from typing import Dict, List, Literal, Optional, Tuple

import geopandas as gpd
import numpy as np
from scipy.spatial import cKDTree
import shapely
from shapely.geometry import Point, Polygon, box
from shapely.strtree import STRtree
from sklearn.cluster import DBSCAN

from .mass_spring import SolverType, mass_spring_refine_core
from .snapping import (
    SnappedModule,
    StringLattice,
    TopologicalSnapResult,
    compute_grid_quality_metrics,
    snap_cluster_detections_to_lattice,
)

PLANT_GPKG_FILES = {
    "TN19": "thuannam19_completed.gpkg",
    "TNDL": "thuannamduclong_completed.gpkg",
    "TT12": "thientan_completed.gpkg",
    "BIM2": "BIM2_completed.gpkg",
}

PLANT_DEFAULT_SPACING = {
    "TN19": (1.904, 0.960),
    "TNDL": (1.049, 2.050),
    "TT12": (1.040, 2.050),
    "BIM2": (1.029, 1.982),
}


@dataclass(frozen=True)
class ModuleCandidate:
    module_id: str
    mvt_id: int
    block_code: str
    string_code: str
    row_id: int                  # 1..6 (khớp CHECK row_id BETWEEN 1 AND 6 trong PostGIS)
    pin_index: int               # ID_Pin tăng dần theo trục u đã khóa hướng
    centroid_utm: Tuple[float, float]
    corners_utm: np.ndarray      # shape (4, 2), float64, thứ tự: TL, TR, BR, BL trên trục (u, v)


@dataclass(frozen=True)
class BoundaryLandmark:
    landmark_id: str
    landmark_type: Literal["TABLE_CORNER", "AISLE_GAP_EDGE", "BLOCK_BOUNDARY"]
    block_code: str
    string_code: str
    pin_index_anchor: int        # Cột pin sát biên dùng để khóa cứng chỉ số cột tuyệt đối
    point_utm: Tuple[float, float]


def normalize_block_code(layer_val: str, module_id: Optional[str] = None) -> str:
    """Chuẩn hóa chữ thường mã block_code đồng nhất 100% giữa .gpkg ('Block1') và PostGIS ('block1')."""
    if module_id:
        parts = str(module_id).strip().split("_")
        if len(parts) >= 4 and parts[1].lower().startswith("block"):
            return parts[1].lower()
    cleaned = str(layer_val).replace("thientan_master — ", "").strip()
    m = re.search(r"(block\s*\d+)", cleaned, re.IGNORECASE)
    if m:
        return m.group(1).replace(" ", "").lower()
    norm = re.sub(r"\W", "_", cleaned, flags=re.ASCII).lower()
    return norm if norm else "block1"


def normalize_string_code(string_val: str, module_id: Optional[str] = None) -> str:
    """Chuẩn hóa chữ thường mã string_code đồng nhất 100% giữa .gpkg và PostGIS."""
    s = str(string_val).strip().lower() if string_val is not None else ""
    if s and s != "none":
        return s
    if module_id:
        parts = str(module_id).strip().split("_")
        if len(parts) >= 4:
            return parts[2].lower()
    return "string1"


def _compute_row_locked_pca_axis(
    pts: np.ndarray,
    row_ids: np.ndarray,
    pin_ids: np.ndarray,
    fallback_u: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Tính vector riêng PCA dọc bàn pin và khóa dấu theo hiệp phương sai từng hàng Row_ID."""
    if len(pts) < 2:
        return fallback_u.copy() if fallback_u is not None else np.array([1.0, 0.0], dtype=np.float64)
    centered = pts - pts.mean(axis=0)
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    u = vt[0].copy()

    cov_sum = 0.0
    for rid in np.unique(row_ids):
        rmask = row_ids == rid
        if int(rmask.sum()) < 2:
            continue
        ru = centered[rmask] @ u
        rp = pin_ids[rmask].astype(np.float64)
        cov_sum += float(np.sum((ru - ru.mean()) * (rp - rp.mean())))

    if cov_sum < -1e-12:
        u = -u
    elif abs(cov_sum) <= 1e-12:
        if fallback_u is not None:
            if float(np.dot(u, fallback_u)) < 0.0:
                u = -u
        elif u[0] < 0.0:
            u = -u
    return u


def _extract_4_corners(
    geom,
    axis_u: np.ndarray | None = None,
) -> np.ndarray:
    """Trích xuất 4 đỉnh chuẩn thứ tự [TL, TR, BR, BL] trên hệ trục nội tại (u, v) theo DATA_CONTRACT.md."""
    mrr = geom.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)[:4]
    if len(coords) != 4:
        minx, miny, maxx, maxy = geom.bounds
        coords = [(minx, maxy), (maxx, maxy), (maxx, miny), (minx, miny)]
    pts = np.asarray(coords, dtype=np.float64)

    if axis_u is None:
        u = np.array([1.0, 0.0], dtype=np.float64)
    else:
        u = np.asarray(axis_u, dtype=np.float64)
        norm_u = float(np.linalg.norm(u))
        u = (u / norm_u) if norm_u > 1e-12 else np.array([1.0, 0.0], dtype=np.float64)
    v = np.array([-u[1], u[0]], dtype=np.float64)

    rel = pts - pts.mean(axis=0)
    u_proj = rel @ u
    v_proj = rel @ v

    v_order = np.argsort(v_proj)
    bottom_idx = v_order[:2]
    top_idx = v_order[2:]

    top_sorted = top_idx[np.argsort(u_proj[top_idx])]
    tl, tr = pts[top_sorted[0]], pts[top_sorted[1]]

    bot_sorted = bottom_idx[np.argsort(u_proj[bottom_idx])]
    bl, br = pts[bot_sorted[0]], pts[bot_sorted[1]]

    return np.vstack([tl, tr, br, bl]).astype(np.float64)


def _extract_4_corners_batch(geoms: np.ndarray, axes_u: np.ndarray) -> np.ndarray:
    """Trích xuất vector hóa C/GEOS 4 đỉnh [TL, TR, BR, BL] cho N đa giác cùng lúc (nhanh gấp ~50x iterrows)."""
    n = len(geoms)
    if n == 0:
        return np.empty((0, 4, 2), dtype=np.float64)

    mrrs = shapely.minimum_rotated_rectangle(geoms)
    coords, offsets = shapely.get_coordinates(mrrs, return_index=True)
    counts = np.bincount(offsets, minlength=n)

    if np.all(counts == 5):
        pts4 = coords.reshape(n, 5, 2)[:, :4, :].astype(np.float64)
        u = axes_u / np.maximum(np.linalg.norm(axes_u, axis=1, keepdims=True), 1e-12)
        v = np.column_stack([-u[:, 1], u[:, 0]])

        rel = pts4 - pts4.mean(axis=1, keepdims=True)
        u_proj = np.einsum("nkj,nj->nk", rel, u)
        v_proj = np.einsum("nkj,nj->nk", rel, v)

        v_order = np.argsort(v_proj, axis=1)
        bot_idx = v_order[:, :2]
        top_idx = v_order[:, 2:]

        row_ar = np.arange(n)[:, None]
        top_u = u_proj[row_ar, top_idx]
        bot_u = u_proj[row_ar, bot_idx]

        top_sorted = np.take_along_axis(top_idx, np.argsort(top_u, axis=1), axis=1)
        bot_sorted = np.take_along_axis(bot_idx, np.argsort(bot_u, axis=1), axis=1)

        # Thứ tự [TL, TR, BR, BL]: top[0]=TL, top[1]=TR, bot[1]=BR, bot[0]=BL
        final_idx = np.column_stack([top_sorted[:, 0], top_sorted[:, 1], bot_sorted[:, 1], bot_sorted[:, 0]])
        return pts4[row_ar, final_idx]

    out = np.empty((n, 4, 2), dtype=np.float64)
    for i in range(n):
        out[i] = _extract_4_corners(geoms[i], axis_u=axes_u[i])
    return out


def _extract_centroids(gdf_clean: gpd.GeoDataFrame, geoms: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    if "Tam_X" in gdf_clean.columns and "Tam_Y" in gdf_clean.columns:
        return (
            gdf_clean["Tam_X"].to_numpy(dtype=np.float64),
            gdf_clean["Tam_Y"].to_numpy(dtype=np.float64),
        )
    cents = shapely.centroid(geoms)
    return (
        shapely.get_x(cents).astype(np.float64),
        shapely.get_y(cents).astype(np.float64),
    )


def _group_modules_and_axes(
    blk_codes: np.ndarray,
    sid_codes: np.ndarray,
    pts_all_plant: np.ndarray,
    row_ids: np.ndarray,
    pin_ids: np.ndarray,
) -> Tuple[Dict[Tuple[str, str], List[int]], Dict[Tuple[str, str], np.ndarray], np.ndarray]:
    n_mod = len(blk_codes)
    group_map: Dict[Tuple[str, str], List[int]] = {}
    for i in range(n_mod):
        group_map.setdefault((str(blk_codes[i]), str(sid_codes[i])), []).append(i)

    string_axis_u: Dict[Tuple[str, str], np.ndarray] = {}
    axes_per_module = np.zeros((n_mod, 2), dtype=np.float64)
    axes_per_module[:, 0] = 1.0

    for key, idx_list in group_map.items():
        idxs = np.asarray(idx_list, dtype=np.int64)
        u_str = _compute_row_locked_pca_axis(
            pts=pts_all_plant[idxs],
            row_ids=row_ids[idxs],
            pin_ids=pin_ids[idxs],
        )
        string_axis_u[key] = u_str
        axes_per_module[idxs] = u_str

    return group_map, string_axis_u, axes_per_module


def _find_max_seq_number(mod_ids_group: np.ndarray) -> int:
    max_seq = 0
    for mid in mod_ids_group:
        tail = str(mid).rsplit("_", 1)[-1]
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return max_seq


def _estimate_dv_spacing(row_v_offsets: Dict[int, float], default_dv: float) -> float:
    sorted_rkeys = sorted(row_v_offsets.keys())
    if len(sorted_rkeys) < 2:
        return float(default_dv)
    dv_diffs = [
        abs(row_v_offsets[sorted_rkeys[k + 1]] - row_v_offsets[sorted_rkeys[k]])
        for k in range(len(sorted_rkeys) - 1)
        if (sorted_rkeys[k + 1] - sorted_rkeys[k]) == 1
    ]
    return float(np.median(dv_diffs)) if dv_diffs else float(default_dv)


@dataclass(frozen=True)
class _PlantArrays:
    plant_code: str
    pts: np.ndarray
    cx: np.ndarray
    cy: np.ndarray
    row_ids: np.ndarray
    pin_ids: np.ndarray
    mod_ids: np.ndarray
    mvt_ids: np.ndarray
    corners: np.ndarray
    default_du: float
    default_dv: float


@dataclass(frozen=True)
class _ClusterSpec:
    blk_clean: str
    sid_clean: str
    cluster_idx: int
    has_multi_clusters: bool
    max_seq: int
    sub_idxs: np.ndarray
    fallback_u: Optional[np.ndarray]


def _build_row_anchors_and_spacing(
    data: _PlantArrays,
    sub_idxs: np.ndarray,
    u_proj: np.ndarray,
    v_proj: np.ndarray,
) -> Tuple[
    Dict[int, float],
    Dict[int, Tuple[np.ndarray, np.ndarray, List[str], np.ndarray]],
    Dict[Tuple[int, int], Tuple[str, int]],
    float,
    float,
]:
    sub_rows = data.row_ids[sub_idxs]
    sub_pins = data.pin_ids[sub_idxs]
    row_v_offsets: Dict[int, float] = {}
    row_u_anchors: Dict[int, Tuple[np.ndarray, np.ndarray, List[str], np.ndarray]] = {}
    existing_nodes: Dict[Tuple[int, int], Tuple[str, int]] = {}
    du_samples: List[np.ndarray] = []

    for rid in sorted(np.unique(sub_rows).tolist()):
        rmask = sub_rows == rid
        ru = u_proj[rmask]
        rv = v_proj[rmask]
        rp = sub_pins[rmask]
        rmids = data.mod_ids[sub_idxs[rmask]]
        rmvts = data.mvt_ids[sub_idxs[rmask]]
        row_v_offsets[int(rid)] = float(np.median(rv))

        order = np.argsort(ru)
        ru_s = ru[order]
        rp_s = rp[order]
        rmid_s = [str(x) for x in rmids[order]]
        rmvt_s = rmvts[order]
        row_u_anchors[int(rid)] = (ru_s, rp_s, rmid_s, rmvt_s)

        for p_val, m_str, mv_val in zip(rp_s, rmid_s, rmvt_s):
            existing_nodes[(int(rid), int(p_val))] = (m_str, int(mv_val))

        if len(ru_s) >= 2:
            diffs = np.diff(ru_s)
            valid_d = diffs[(diffs > 0.4 * data.default_du) & (diffs < 1.8 * data.default_du)]
            if len(valid_d) > 0:
                du_samples.append(valid_d)

    du_est = float(np.median(np.concatenate(du_samples))) if du_samples else float(data.default_du)
    dv_est = _estimate_dv_spacing(row_v_offsets, data.default_dv)
    return row_v_offsets, row_u_anchors, existing_nodes, du_est, dv_est


def _compute_u_distance(u_obs: float, u_min: float, u_max: float) -> float:
    if u_obs < u_min:
        return u_min - u_obs
    if u_obs > u_max:
        return u_obs - u_max
    return 0.0


class _PlantIndexData:
    def __init__(self, gdf: gpd.GeoDataFrame, plant_code: str):
        gdf_clean = gdf.reset_index(drop=True)
        n_mod = len(gdf_clean)
        geoms = gdf_clean.geometry.to_numpy()

        cx_arr, cy_arr = _extract_centroids(gdf_clean, geoms)
        pts_all_plant = np.column_stack([cx_arr, cy_arr])
        mod_ids = gdf_clean["module_id"].astype(str).to_numpy()
        mvt_ids = (
            gdf_clean["mvt_id"].to_numpy(dtype=np.int64)
            if "mvt_id" in gdf_clean.columns
            else np.arange(1, n_mod + 1, dtype=np.int64)
        )
        raw_layers = gdf_clean["layer"].astype(str).to_numpy()
        raw_sids = gdf_clean["String_ID"].astype(str).to_numpy()
        row_ids = gdf_clean["Row_ID"].to_numpy(dtype=np.int64)
        pin_ids = gdf_clean["ID_Pin"].to_numpy(dtype=np.int64)

        blk_codes = np.array(
            [normalize_block_code(lv, mid) for lv, mid in zip(raw_layers, mod_ids)],
            dtype=object,
        )
        sid_codes = np.array(
            [normalize_string_code(sv, mid) for sv, mid in zip(raw_sids, mod_ids)],
            dtype=object,
        )

        group_map, string_axis_u, axes_per_module = _group_modules_and_axes(
            blk_codes, sid_codes, pts_all_plant, row_ids, pin_ids
        )
        corners_all = _extract_4_corners_batch(geoms, axes_per_module)

        self.candidates: List[ModuleCandidate] = [
            ModuleCandidate(
                module_id=str(mod_ids[i]),
                mvt_id=int(mvt_ids[i]),
                block_code=str(blk_codes[i]),
                string_code=str(sid_codes[i]),
                row_id=int(row_ids[i]),
                pin_index=int(pin_ids[i]),
                centroid_utm=(float(cx_arr[i]), float(cy_arr[i])),
                corners_utm=corners_all[i],
            )
            for i in range(n_mod)
        ]

        self.kdtree = cKDTree(pts_all_plant)

        # Trích xuất đồng thời BoundaryLandmark (_START/_END khóa hướng PCA) & StringLattice (phục vụ Topological Snapping)
        self.landmarks: List[BoundaryLandmark] = []
        self.lattices: List[StringLattice] = []
        self.module_lattice_idx = np.full(n_mod, -1, dtype=np.int64)
        default_du, default_dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.13, 2.27))
        plant_arrays = _PlantArrays(
            plant_code=plant_code,
            pts=pts_all_plant,
            cx=cx_arr,
            cy=cy_arr,
            row_ids=row_ids,
            pin_ids=pin_ids,
            mod_ids=mod_ids,
            mvt_ids=mvt_ids,
            corners=corners_all,
            default_du=default_du,
            default_dv=default_dv,
        )
        lm_points = self._build_landmarks_and_lattices(plant_arrays, group_map, string_axis_u)

        self.landmark_tree = STRtree(lm_points) if lm_points else None
        self._corridor_cache: Optional[Tuple[float, STRtree, List[Tuple[float, float, np.ndarray]]]] = None

    def _build_landmarks_and_lattices(
        self,
        data: _PlantArrays,
        group_map: Dict[Tuple[str, str], List[int]],
        string_axis_u: Dict[Tuple[str, str], np.ndarray],
    ) -> List[Point]:
        lm_points: List[Point] = []
        cluster_idx = 0

        for (blk_clean, sid_clean), idx_list in group_map.items():
            if len(idx_list) < 4:
                continue
            g_idxs = np.asarray(idx_list, dtype=np.int64)
            labels = DBSCAN(eps=3.0, min_samples=2).fit_predict(data.pts[g_idxs])
            valid_cids = sorted(c for c in set(labels) if c >= 0)
            has_multi_clusters = len(valid_cids) > 1
            max_seq = _find_max_seq_number(data.mod_ids[g_idxs])

            for cid in valid_cids:
                sub_idxs = g_idxs[labels == cid]
                if len(sub_idxs) < 4:
                    continue
                spec = _ClusterSpec(
                    blk_clean=blk_clean,
                    sid_clean=sid_clean,
                    cluster_idx=cluster_idx,
                    has_multi_clusters=has_multi_clusters,
                    max_seq=max_seq,
                    sub_idxs=sub_idxs,
                    fallback_u=string_axis_u.get((blk_clean, sid_clean)),
                )
                self._register_cluster(data, spec, lm_points)
                cluster_idx += 1

        return lm_points

    def _register_cluster(
        self,
        data: _PlantArrays,
        spec: _ClusterSpec,
        lm_points: List[Point],
    ) -> None:
        sub_idxs = spec.sub_idxs
        pts = data.pts[sub_idxs]
        sub_rows = data.row_ids[sub_idxs]
        sub_pins = data.pin_ids[sub_idxs]
        origin = pts.mean(axis=0)
        centered = pts - origin

        u = _compute_row_locked_pca_axis(
            pts=pts,
            row_ids=sub_rows,
            pin_ids=sub_pins,
            fallback_u=spec.fallback_u,
        )
        v = np.array([-u[1], u[0]], dtype=np.float64)
        u_proj = centered @ u
        v_proj = centered @ v

        lm_type: Literal["TABLE_CORNER", "AISLE_GAP_EDGE", "BLOCK_BOUNDARY"] = (
            "AISLE_GAP_EDGE" if spec.has_multi_clusters else "TABLE_CORNER"
        )

        for tag, pos in [("START", int(np.argmin(u_proj))), ("END", int(np.argmax(u_proj)))]:
            g_pos = int(sub_idxs[pos])
            pt = (float(data.cx[g_pos]), float(data.cy[g_pos]))
            self.landmarks.append(
                BoundaryLandmark(
                    landmark_id=f"{data.plant_code}_{spec.blk_clean}_{spec.sid_clean}_c{spec.cluster_idx}_{tag}",
                    landmark_type=lm_type,
                    block_code=spec.blk_clean,
                    string_code=spec.sid_clean,
                    pin_index_anchor=int(data.pin_ids[g_pos]),
                    point_utm=pt,
                )
            )
            lm_points.append(Point(pt[0], pt[1]))

        row_v_offsets, row_u_anchors, existing_nodes, du_est, dv_est = _build_row_anchors_and_spacing(
            data, sub_idxs, u_proj, v_proj
        )

        sub_corners = data.corners[sub_idxs]
        w_u_med = float(np.median(np.linalg.norm(sub_corners[:, 1, :] - sub_corners[:, 0, :], axis=1)))
        h_v_med = float(np.median(np.linalg.norm(sub_corners[:, 0, :] - sub_corners[:, 3, :], axis=1)))

        min_pos = int(np.argmin(u_proj))
        lat_idx = len(self.lattices)
        self.lattices.append(
            StringLattice(
                lattice_id=f"{data.plant_code}_{spec.blk_clean}_{spec.sid_clean}_c{spec.cluster_idx}",
                plant_code=data.plant_code,
                block_code=spec.blk_clean,
                string_code=spec.sid_clean,
                axis_u=u,
                axis_v=v,
                origin_utm=origin,
                du=du_est,
                dv=dv_est,
                u0_anchor=float(u_proj[min_pos]),
                pin0_anchor=int(sub_pins[min_pos]),
                row_v_offsets=row_v_offsets,
                panel_width_u=w_u_med,
                panel_height_v=h_v_med,
                existing_nodes=existing_nodes,
                row_u_anchors=row_u_anchors,
                max_seq_num=spec.max_seq,
            )
        )
        self.module_lattice_idx[sub_idxs] = lat_idx

    def _ensure_corridor_cache(self, max_gap_extension_m: float) -> Tuple[STRtree, List[Tuple[float, float, np.ndarray]]]:
        if self._corridor_cache is None or self._corridor_cache[0] != float(max_gap_extension_m):
            corridor_polys: List[Polygon] = []
            corridor_meta: List[Tuple[float, float, np.ndarray]] = []
            for lat in self.lattices:
                all_us = np.concatenate([r[0] for r in lat.row_u_anchors.values()])
                u_min = float(all_us.min())
                u_max = float(all_us.max())
                vs = np.asarray(list(lat.row_v_offsets.values()), dtype=np.float64)
                v_min = float(vs.min()) - 0.55 * lat.dv
                v_max = float(vs.max()) + 0.55 * lat.dv
                u_lo = u_min - max_gap_extension_m
                u_hi = u_max + max_gap_extension_m
                corners_uv = [(u_lo, v_min), (u_hi, v_min), (u_hi, v_max), (u_lo, v_max)]
                poly_utm = Polygon(
                    [lat.origin_utm + cu * lat.axis_u + cv * lat.axis_v for cu, cv in corners_uv]
                )
                corridor_polys.append(poly_utm)
                corridor_meta.append((u_min, u_max, vs))
            self._corridor_cache = (float(max_gap_extension_m), STRtree(corridor_polys), corridor_meta)
        _, ctree, cmeta = self._corridor_cache
        return ctree, cmeta

    def match_gap_corridors(
        self,
        pts: np.ndarray,
        lat_ids: np.ndarray,
        max_gap_extension_m: float = 20.0,
    ) -> None:
        """Gán thêm các hộp AI 1 nằm trong vùng khuyết dài dọc hành lang (u, v) của StringLattice."""
        unmatched = np.flatnonzero(lat_ids < 0)
        if len(unmatched) == 0 or not self.lattices:
            return

        ctree, cmeta = self._ensure_corridor_cache(max_gap_extension_m)
        query_pts = shapely.points(pts[unmatched, 0], pts[unmatched, 1])
        hit_pairs = ctree.query(query_pts, predicate="intersects")
        if hit_pairs.size == 0:
            return

        best_cost: Dict[int, Tuple[float, int]] = {}
        for q_pos, lid in zip(hit_pairs[0].tolist(), hit_pairs[1].tolist()):
            orig_idx = int(unmatched[q_pos])
            lat = self.lattices[lid]
            u_min, u_max, vs = cmeta[lid]
            rel = pts[orig_idx] - lat.origin_utm
            u_obs = float(rel @ lat.axis_u)
            v_obs = float(rel @ lat.axis_v)

            v_err = float(np.min(np.abs(vs - v_obs)))
            if v_err > 0.50 * lat.dv:
                continue

            u_dist = _compute_u_distance(u_obs, u_min, u_max)
            if u_dist > max_gap_extension_m:
                continue

            cost = v_err + 0.15 * u_dist
            prev = best_cost.get(orig_idx)
            if prev is None or cost < prev[0]:
                best_cost[orig_idx] = (cost, lid)

        for orig_idx, (_, lid) in best_cost.items():
            lat_ids[orig_idx] = lid


class SpatialGridIndex:
    def __init__(self, postgis_dsn_or_gpkg_dir: str = "") -> None:
        self._source = postgis_dsn_or_gpkg_dir
        self._cache: Dict[str, _PlantIndexData] = {}

    def register_plant_gdf(self, plant_code: str, gdf: gpd.GeoDataFrame) -> None:
        """Nạp trực tiếp GeoDataFrame của một nhà máy vào chỉ mục không gian trong bộ nhớ."""
        code = plant_code.upper()
        if code not in PLANT_GPKG_FILES:
            raise ValueError(f"plant_code không hợp lệ: {code}. Chỉ nhận TN19, BIM2, TNDL, TT12.")
        self._cache[code] = _PlantIndexData(gdf, code)

    @classmethod
    def from_geodataframe(cls, plant_code: str, gdf: gpd.GeoDataFrame) -> "SpatialGridIndex":
        """Khởi tạo SpatialGridIndex trực tiếp từ GeoDataFrame (.gpkg bất kỳ)."""
        inst = cls("")
        inst.register_plant_gdf(plant_code, gdf)
        return inst

    def _is_postgis_dsn(self) -> bool:
        return self._source.startswith(("postgres://", "postgresql://"))

    def _load_plant_from_postgis(self, plant_code: str) -> gpd.GeoDataFrame:
        sql_wkb = """
            SELECT
                m.module_id,
                m.mvt_id,
                b.block_code AS layer,
                s.string_code AS "String_ID",
                m.row_id AS "Row_ID",
                m.pin_index AS "ID_Pin",
                ST_X(m.centroid_geom) AS "Tam_X",
                ST_Y(m.centroid_geom) AS "Tam_Y",
                ST_AsBinary(m.geom) AS geom_wkb
            FROM solar_modules m
            JOIN solar_plants p ON p.id = m.plant_id
            JOIN solar_blocks b ON b.id = m.block_id
            JOIN solar_strings s ON s.id = m.string_id
            WHERE p.plant_code = %s
            ORDER BY m.mvt_id
        """
        try:
            import psycopg

            with psycopg.connect(self._source) as conn, conn.cursor() as cur:
                cur.execute(sql_wkb, (plant_code,))
                rows = cur.fetchall()
            if not rows:
                return gpd.GeoDataFrame(
                    columns=["module_id", "mvt_id", "layer", "String_ID", "Row_ID", "ID_Pin", "Tam_X", "Tam_Y", "geometry"],
                    geometry="geometry",
                    crs="EPSG:32649",
                )
            geoms = shapely.from_wkb([bytes(r[8]) for r in rows])
            return gpd.GeoDataFrame(
                {
                    "module_id": [r[0] for r in rows],
                    "mvt_id": [int(r[1]) for r in rows],
                    "layer": [r[2] for r in rows],
                    "String_ID": [r[3] for r in rows],
                    "Row_ID": [int(r[4]) for r in rows],
                    "ID_Pin": [int(r[5]) for r in rows],
                    "Tam_X": [float(r[6]) for r in rows],
                    "Tam_Y": [float(r[7]) for r in rows],
                },
                geometry=geoms,
                crs="EPSG:32649",
            )
        except ImportError:
            pass

        sql = sql_wkb.replace("ST_AsBinary(m.geom) AS geom_wkb", "m.geom AS geometry")
        conn = None
        try:
            try:
                import psycopg2

                conn = psycopg2.connect(self._source)
                return gpd.read_postgis(sql, conn, geom_col="geometry", params=(plant_code,))
            except ImportError:
                from sqlalchemy import create_engine

                engine = create_engine(self._source)
                try:
                    return gpd.read_postgis(sql, engine, geom_col="geometry", params=(plant_code,))
                finally:
                    engine.dispose()
        finally:
            if conn is not None:
                conn.close()

    def _get_plant(self, plant_code: str) -> _PlantIndexData:
        code = plant_code.upper()
        if code in self._cache:
            return self._cache[code]

        if code not in PLANT_GPKG_FILES:
            raise ValueError(f"plant_code không hợp lệ: {code}. Chỉ nhận TN19, BIM2, TNDL, TT12.")

        if self._is_postgis_dsn():
            gdf = self._load_plant_from_postgis(code)
            if gdf.empty:
                raise LookupError(f"Không có dữ liệu solar_modules trong PostGIS cho plant_code={code}")
        else:
            gpkg_path = Path(self._source) / PLANT_GPKG_FILES[code]
            if not gpkg_path.exists():
                raise FileNotFoundError(f"Không tìm thấy {gpkg_path}")
            gdf = gpd.read_file(gpkg_path, layer="modules")

        self._cache[code] = _PlantIndexData(gdf, code)
        return self._cache[code]

    def get_candidates_in_radius(
        self,
        plant_code: str,
        x_utm: float,
        y_utm: float,
        radius_m: float = 0.524,
    ) -> List[ModuleCandidate]:
        """Tra cứu KD-Tree trong O(log N). Bán kính mặc định 52.4 cm."""
        pdata = self._get_plant(plant_code)
        idxs = pdata.kdtree.query_ball_point([x_utm, y_utm], r=radius_m)
        return [pdata.candidates[i] for i in idxs]

    def get_block_string_boundary_landmarks(
        self,
        plant_code: str,
        bbox_utm: Tuple[float, float, float, float],
    ) -> List[BoundaryLandmark]:
        """Trả về các điểm neo biên đầu/cuối String nằm trong bbox_utm (min_x, min_y, max_x, max_y)."""
        pdata = self._get_plant(plant_code)
        if pdata.landmark_tree is None:
            return []
        query_box = box(*bbox_utm)
        idxs = pdata.landmark_tree.query(query_box, predicate="intersects")
        return [pdata.landmarks[int(i)] for i in idxs]

    def mass_spring_refine(
        self,
        plant_code: str,
        projected_centers_utm: np.ndarray,
        neighbor_graph_edges: List[Tuple[int, int, Literal["ALONG_U", "ALONG_V"]]],
    ) -> np.ndarray:
        """Làm mịn đám mây tâm tấm pin bằng hệ lò xo thưa O(I * M)."""
        du, dv = PLANT_DEFAULT_SPACING.get(plant_code.upper(), (1.13, 2.27))
        return mass_spring_refine_core(
            projected_centers_utm=projected_centers_utm,
            neighbor_graph_edges=neighbor_graph_edges,
            du_target=du,
            dv_target=dv,
        )

    def get_string_lattices(self, plant_code: str) -> List[StringLattice]:
        """Trả về danh sách toàn bộ mô hình lưới nội tại StringLattice (PCA khóa hướng hàng) của trang trại."""
        return list(self._get_plant(plant_code).lattices)

    def snap_ortho_detections(
        self,
        plant_code: str,
        pred_centers_utm: np.ndarray,
        pred_scores: Optional[np.ndarray] = None,
        max_match_radius_m: float = 0.95,
        apply_mass_spring: bool = True,
        spring_weight: float = 1.50,
        solver: SolverType = "cg",
        allow_gap_corridor_match: bool = False,
        max_gap_extension_m: float = 20.0,
    ) -> TopologicalSnapResult:
        """
        Nắn chỉnh tô-pô kết hợp làm mịn đàn hồi Mass-Spring cho đám mây tâm hộp dự đoán AI 1 trên bản đồ Ortho:
          1. Ghép nhanh từng hộp dự đoán vào cụm bàn pin StringLattice gần nhất bằng cKDTree O(M log N).
          2. Xây đồ thị lân cận tô-pô 4 hướng dọc (u, v) và giải mạng lò xo thưa Conjugate Gradient O(I * M).
          3. Nắn về nút lưới chuẩn (Row_ID, ID_Pin), cấp mã module_id và đo Collinearity RMS / Pitch Std trước-sau.
        """
        pdata = self._get_plant(plant_code)
        pts = np.asarray(pred_centers_utm, dtype=np.float64)
        m_total = len(pts)
        empty_m = {
            "collinearity_rms_cm": 0.0,
            "pitch_u_rms_cm": 0.0,
            "pitch_u_std_cm": 0.0,
            "pitch_v_rms_cm": 0.0,
            "pitch_v_std_cm": 0.0,
        }
        if m_total == 0:
            return TopologicalSnapResult(
                plant_code=plant_code.upper(),
                num_input_detections=0,
                num_matched_to_lattice=0,
                num_snapped_unique_nodes=0,
                num_known_gt_matched=0,
                num_new_gap_candidates=0,
                snapped_modules=[],
                raw_metrics=empty_m,
                mass_spring_metrics=empty_m,
                snapped_metrics=empty_m,
            )

        scores = (
            np.asarray(pred_scores, dtype=np.float64)
            if pred_scores is not None
            else np.ones(m_total, dtype=np.float64)
        )

        dists, nn_mod_idxs = pdata.kdtree.query(pts, k=1, distance_upper_bound=max_match_radius_m)
        valid_mask = np.isfinite(dists) & (nn_mod_idxs < len(pdata.module_lattice_idx))
        lat_ids = np.full(m_total, -1, dtype=np.int64)
        lat_ids[valid_mask] = pdata.module_lattice_idx[nn_mod_idxs[valid_mask]]
        if allow_gap_corridor_match:
            pdata.match_gap_corridors(pts, lat_ids, max_gap_extension_m=max_gap_extension_m)

        matched_count = int((lat_ids >= 0).sum())
        by_lat: Dict[int, List[int]] = {}
        for idx_i, lid in enumerate(lat_ids.tolist()):
            if lid >= 0:
                by_lat.setdefault(lid, []).append(idx_i)

        all_snapped: List[SnappedModule] = []
        weights_n: List[int] = []
        raw_m_list: List[Dict[str, float]] = []
        ms_m_list: List[Dict[str, float]] = []
        snap_m_list: List[Dict[str, float]] = []

        for lid, p_idx_list in by_lat.items():
            lattice = pdata.lattices[lid]
            p_arr = np.asarray(p_idx_list, dtype=np.int64)
            sub_pts = pts[p_arr]
            sub_scores = scores[p_arr]

            snapped_mods, ms_pts, snap_pts, assigned_rows = snap_cluster_detections_to_lattice(
                lattice=lattice,
                pred_indices=p_arr,
                pred_centers_utm=sub_pts,
                pred_scores=sub_scores,
                apply_mass_spring=apply_mass_spring,
                spring_weight=spring_weight,
                solver=solver,
            )
            all_snapped.extend(snapped_mods)

            if len(sub_pts) >= 4:
                weights_n.append(len(sub_pts))
                raw_m_list.append(
                    compute_grid_quality_metrics(sub_pts, assigned_rows, lattice.axis_u, lattice.du, lattice.dv)
                )
                ms_m_list.append(
                    compute_grid_quality_metrics(ms_pts, assigned_rows, lattice.axis_u, lattice.du, lattice.dv)
                )
                snap_m_list.append(
                    compute_grid_quality_metrics(snap_pts, assigned_rows, lattice.axis_u, lattice.du, lattice.dv)
                )

        def _agg_rms(m_list: List[Dict[str, float]], w_list: List[int]) -> Dict[str, float]:
            if not m_list or not w_list:
                return dict(empty_m)
            w = np.asarray(w_list, dtype=np.float64)
            w_sum = float(np.sum(w))
            out = {}
            for k in empty_m:
                vals = np.asarray([d[k] for d in m_list], dtype=np.float64)
                # Gộp chuẩn phương sai có trọng số cho các đại lượng RMS / Std
                out[k] = round(float(np.sqrt(np.sum(w * (vals ** 2)) / max(w_sum, 1.0))), 3)
            return out

        n_known = sum(1 for sm in all_snapped if sm.is_known_grid_node)
        n_new = len(all_snapped) - n_known

        return TopologicalSnapResult(
            plant_code=plant_code.upper(),
            num_input_detections=m_total,
            num_matched_to_lattice=matched_count,
            num_snapped_unique_nodes=len(all_snapped),
            num_known_gt_matched=n_known,
            num_new_gap_candidates=n_new,
            snapped_modules=all_snapped,
            raw_metrics=_agg_rms(raw_m_list, weights_n),
            mass_spring_metrics=_agg_rms(ms_m_list, weights_n),
            snapped_metrics=_agg_rms(snap_m_list, weights_n),
        )
