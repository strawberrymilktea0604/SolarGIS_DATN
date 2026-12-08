from sklearn.cluster import DBSCAN
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Dict, List, Literal, Tuple

import geopandas as gpd
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Point, box
from shapely.strtree import STRtree

from .mass_spring import mass_spring_refine_core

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
    row_id: int                  # 1..4
    pin_index: int               # ID_Pin tăng dần theo trục u đã khóa hướng
    centroid_utm: Tuple[float, float]
    corners_utm: np.ndarray      # shape (4, 2), float64


@dataclass(frozen=True)
class BoundaryLandmark:
    landmark_id: str
    landmark_type: Literal["TABLE_CORNER", "AISLE_GAP_EDGE", "BLOCK_BOUNDARY"]
    block_code: str
    string_code: str
    pin_index_anchor: int        # Cột pin sát biên dùng để khóa cứng chỉ số cột tuyệt đối
    point_utm: Tuple[float, float]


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

    # Chia 2 đỉnh phía trên (v lớn hơn: TL, TR) và 2 đỉnh phía dưới (v nhỏ hơn: BL, BR)
    v_order = np.argsort(v_proj)
    bottom_idx = v_order[:2]
    top_idx = v_order[2:]

    # Trong hàng trên: u nhỏ -> TL, u lớn -> TR
    top_sorted = top_idx[np.argsort(u_proj[top_idx])]
    tl, tr = pts[top_sorted[0]], pts[top_sorted[1]]

    # Trong hàng dưới: u lớn -> BR, u nhỏ -> BL
    bot_sorted = bottom_idx[np.argsort(u_proj[bottom_idx])]
    bl, br = pts[bot_sorted[0]], pts[bot_sorted[1]]

    return np.vstack([tl, tr, br, bl]).astype(np.float64)


class _PlantIndexData:
    def __init__(self, gdf: gpd.GeoDataFrame, plant_code: str):
        self.candidates: List[ModuleCandidate] = []
        centroids = []

        # Tính trước vector chỉ phương nội tại PCA (u) đã khóa dấu theo hiệp phương sai từng hàng Row_ID
        string_axis_u: Dict[Tuple[str, str], np.ndarray] = {}
        for (blk, sid), grp in gdf.groupby(["layer", "String_ID"]):
            if len(grp) < 2:
                string_axis_u[(str(blk), str(sid))] = np.array([1.0, 0.0], dtype=np.float64)
                continue
            pts = np.column_stack([grp["Tam_X"].values, grp["Tam_Y"].values]).astype(np.float64)
            centered = pts - pts.mean(axis=0)
            _, _, vt = np.linalg.svd(centered, full_matrices=False)
            u = vt[0].copy()
            cov_sum = 0.0
            for _, rgrp in grp.groupby("Row_ID"):
                if len(rgrp) < 2:
                    continue
                rpts = np.column_stack([rgrp["Tam_X"].values, rgrp["Tam_Y"].values]).astype(np.float64)
                ru = (rpts - pts.mean(axis=0)) @ u
                rpin = rgrp["ID_Pin"].to_numpy(dtype=np.float64)
                cov_sum += float(np.sum((ru - ru.mean()) * (rpin - rpin.mean())))
            if cov_sum < 0.0:
                u = -u
            string_axis_u[(str(blk), str(sid))] = u

        for idx, row in gdf.reset_index(drop=True).iterrows():
            geom = row.geometry
            cx = float(row["Tam_X"]) if "Tam_X" in row else float(geom.centroid.x)
            cy = float(row["Tam_Y"]) if "Tam_Y" in row else float(geom.centroid.y)
            mvt_id = int(row["mvt_id"]) if "mvt_id" in row else (idx + 1)
            raw_blk = str(row["layer"])
            raw_sid = str(row["String_ID"])
            blk = raw_blk.replace("thientan_master — ", "").strip().lower()
            axis_u = string_axis_u.get((raw_blk, raw_sid))
            cand = ModuleCandidate(
                module_id=str(row["module_id"]),
                mvt_id=mvt_id,
                block_code=blk,
                string_code=raw_sid,
                row_id=int(row["Row_ID"]),
                pin_index=int(row["ID_Pin"]),
                centroid_utm=(cx, cy),
                corners_utm=_extract_4_corners(geom, axis_u=axis_u),
            )
            self.candidates.append(cand)
            centroids.append((cx, cy))

        self.kdtree = cKDTree(np.asarray(centroids, dtype=np.float64))

        # Trích xuất điểm neo biên đầu/cuối từng bàn pin vật lý (tách cụm DBSCAN eps=3.0m tránh trùng String_ID)
        self.landmarks: List[BoundaryLandmark] = []
        lm_points = []
        cluster_idx = 0
        for (blk, sid), grp in gdf.groupby(["layer", "String_ID"]):
            if len(grp) < 4:
                continue
            pts_all = np.column_stack([grp["Tam_X"].values, grp["Tam_Y"].values])
            labels = DBSCAN(eps=3.0, min_samples=2).fit_predict(pts_all)
            blk_clean = str(blk).replace("thientan_master — ", "").strip().lower()
            valid_cids = sorted(c for c in set(labels) if c >= 0)
            has_multi_clusters = len(valid_cids) > 1

            for cid in valid_cids:
                sub = grp.iloc[np.where(labels == cid)[0]]
                if len(sub) < 4:
                    continue
                pts = np.column_stack([sub["Tam_X"].values, sub["Tam_Y"].values]).astype(np.float64)
                centered = pts - pts.mean(axis=0)
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                u = vt[0].copy()
                # Khóa dấu vector chỉ phương PCA theo hiệp phương sai từng hàng Row_ID để _START/_END khớp chiều ID_Pin
                cov_sub = 0.0
                for _, rgrp in sub.groupby("Row_ID"):
                    if len(rgrp) < 2:
                        continue
                    rpts = np.column_stack([rgrp["Tam_X"].values, rgrp["Tam_Y"].values]).astype(np.float64)
                    ru = (rpts - pts.mean(axis=0)) @ u
                    rpin = rgrp["ID_Pin"].to_numpy(dtype=np.float64)
                    cov_sub += float(np.sum((ru - ru.mean()) * (rpin - rpin.mean())))
                if cov_sub < 0.0:
                    u = -u
                elif math.isclose(cov_sub, 0.0, abs_tol=1e-12):
                    locked_u = string_axis_u.get((str(blk), str(sid)))
                    if locked_u is not None and float(np.dot(u, locked_u)) < 0.0:
                        u = -u
                u_proj = centered @ u

                lm_type: Literal["TABLE_CORNER", "AISLE_GAP_EDGE", "BLOCK_BOUNDARY"] = (
                    "AISLE_GAP_EDGE" if has_multi_clusters else "TABLE_CORNER"
                )

                for tag, pos in [("START", int(np.argmin(u_proj))), ("END", int(np.argmax(u_proj)))]:
                    r = sub.iloc[pos]
                    pt = (float(r["Tam_X"]), float(r["Tam_Y"]))
                    self.landmarks.append(
                        BoundaryLandmark(
                            landmark_id=f"{plant_code}_{blk_clean}_{sid}_c{cluster_idx}_{tag}",
                            landmark_type=lm_type,
                            block_code=blk_clean,
                            string_code=str(sid),
                            pin_index_anchor=int(r["ID_Pin"]),
                            point_utm=pt,
                        )
                    )
                    lm_points.append(Point(pt[0], pt[1]))
                cluster_idx += 1

        self.landmark_tree = STRtree(lm_points) if lm_points else None


class SpatialGridIndex:
    def __init__(self, postgis_dsn_or_gpkg_dir: str) -> None:
        self._source = postgis_dsn_or_gpkg_dir
        self._cache: Dict[str, _PlantIndexData] = {}

    def _is_postgis_dsn(self) -> bool:
        return self._source.startswith(("postgres://", "postgresql://"))

    def _load_plant_from_postgis(self, plant_code: str) -> gpd.GeoDataFrame:
        sql = """
            SELECT
                m.module_id,
                m.mvt_id,
                b.block_code AS layer,
                s.string_code AS "String_ID",
                m.row_id AS "Row_ID",
                m.pin_index AS "ID_Pin",
                ST_X(m.centroid_geom) AS "Tam_X",
                ST_Y(m.centroid_geom) AS "Tam_Y",
                m.geom AS geometry
            FROM solar_modules m
            JOIN solar_plants p ON p.id = m.plant_id
            JOIN solar_blocks b ON b.id = m.block_id
            JOIN solar_strings s ON s.id = m.string_id
            WHERE p.plant_code = %s
        """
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