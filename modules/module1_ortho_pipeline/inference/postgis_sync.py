#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
postgis_sync.py — Bước 4 (Tuần 5 - Module 1):
Đồng bộ tệp `.gpkg` hoàn thiện (đã điền khuyết vùng méo `is_distorted_recovered = TRUE`)
vào 4 bảng PostGIS (`solar_plants`, `solar_blocks`, `solar_strings`, `solar_modules`)
trực tiếp qua `psycopg` (không phụ thuộc `docker exec`).

Mặc định chạy chế độ Incremental Upsert (`replace_existing=False`) để bảo toàn tuyệt đối
`mvt_id`, `current_health_status`, `current_coa_class` và `module_inspection_logs` của Module 2/3.
"""

from __future__ import annotations

import binascii
from dataclasses import asdict, dataclass
import math
import os
from pathlib import Path
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import psycopg

from spatial_grid_index import normalize_block_code, normalize_string_code

ROOT = Path(__file__).resolve().parents[3]

PLANT_META: Dict[str, Tuple[str, float, int]] = {
    "TN19": ("Nhà máy Điện mặt trời Thuận Nam 19", 49.0, 1),
    "BIM2": ("Nhà máy Điện mặt trời BIM 2", 250.0, 36740),
    "TNDL": ("Nhà máy Điện mặt trời Thuận Nam Đức Long", 50.0, 58158),
    "TT12": ("Nhà máy Điện mặt trời Thiên Tân 1.2", 100.0, 108983),
}

_ENVELOPE_BYTE_LEN = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


@dataclass(frozen=True)
class PostgisSyncStats:
    plant_code: str
    gpkg_path: str
    replace_existing: bool
    dry_run: bool
    gpkg_rows: int
    recovered_in_gpkg: int
    updated_existing: int
    inserted_new: int
    db_total_after: int
    db_recovered_after: int
    elapsed_ms: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _load_dotenv_file(env_path: Path) -> Dict[str, str]:
    vals: Dict[str, str] = {}
    if not env_path.exists():
        return vals
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def resolve_database_url(dsn: Optional[str] = None, env_file: Optional[Path] = None) -> str:
    """Ưu tiên: tham số `dsn` -> biến môi trường `DATABASE_URL` -> đọc `.env` gốc dự án."""
    if dsn:
        return dsn
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        return env_url

    dotenv = _load_dotenv_file(env_file or (ROOT / ".env"))
    user = os.environ.get("POSTGRES_USER") or dotenv.get("POSTGRES_USER", "solargis")
    password = os.environ.get("POSTGRES_PASSWORD") or dotenv.get("POSTGRES_PASSWORD", "")
    host = os.environ.get("POSTGRES_HOST") or dotenv.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT") or dotenv.get("POSTGRES_PORT", "5432")
    db = os.environ.get("POSTGRES_DB") or dotenv.get("POSTGRES_DB", "solargis_db")
    return f"postgresql://{quote_plus(user)}:{quote_plus(password)}@{host}:{port}/{db}"


def gpkg_blob_to_wkb_hex(blob: Optional[bytes]) -> Optional[str]:
    """Tách GeoPackage Binary Header (GP...) lấy chuỗi WKB Hex chuẩn cho PostGIS."""
    if not blob:
        return None
    raw = bytearray(blob)
    if len(raw) >= 8 and raw[0] == 0x47 and raw[1] == 0x50:
        env_indicator = (raw[3] >> 1) & 0x07
        env_bytes = _ENVELOPE_BYTE_LEN.get(env_indicator, 0)
        wkb = bytes(raw[8 + env_bytes :])
        return binascii.hexlify(wkb).decode("ascii")
    return binascii.hexlify(bytes(raw)).decode("ascii")


def compute_locked_pca_axis(pts_row_pin: List[Tuple[float, float, int, int]]) -> Tuple[float, float]:
    """Tính trục nội tại PCA (ux, uy) và khóa dấu theo hiệp phương sai từng hàng Row_ID."""
    n = len(pts_row_pin)
    if n < 2:
        return (1.0, 0.0)
    mx = sum(p[0] for p in pts_row_pin) / float(n)
    my = sum(p[1] for p in pts_row_pin) / float(n)
    sxx = sum((p[0] - mx) ** 2 for p in pts_row_pin)
    syy = sum((p[1] - my) ** 2 for p in pts_row_pin)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts_row_pin)
    if (sxx + syy) < 1e-12:
        return (1.0, 0.0)
    theta = 0.5 * math.atan2(2.0 * sxy, sxx - syy)
    ux, uy = math.cos(theta), math.sin(theta)

    by_row: Dict[int, List[Tuple[float, float]]] = {}
    for x, y, r_id, p_idx in pts_row_pin:
        by_row.setdefault(r_id, []).append(((x - mx) * ux + (y - my) * uy, float(p_idx)))
    cov_sum = 0.0
    for items in by_row.values():
        if len(items) >= 2:
            mu = sum(it[0] for it in items) / float(len(items))
            mp = sum(it[1] for it in items) / float(len(items))
            cov_sum += sum((it[0] - mu) * (it[1] - mp) for it in items)
    if cov_sum < 0.0:
        ux, uy = -ux, -uy
    return (round(ux, 6), round(uy, 6))


def _fetch_gpkg_raw_rows(gpkg_path: Path) -> Tuple[Optional[str], List[Tuple[Any, ...]]]:
    con = sqlite3.connect(str(gpkg_path))
    try:
        cur = con.cursor()
        aoi_wkb_hex = None
        try:
            row_aoi = cur.execute("SELECT geom FROM aoi_boundary LIMIT 1").fetchone()
            if row_aoi and row_aoi[0]:
                aoi_wkb_hex = gpkg_blob_to_wkb_hex(row_aoi[0])
        except Exception:
            aoi_wkb_hex = None

        cols = [c[1] for c in cur.execute('PRAGMA table_info("modules")').fetchall()]
        rec_expr = "is_distorted_recovered" if "is_distorted_recovered" in cols else "0"
        mvt_expr = "mvt_id" if "mvt_id" in cols else "NULL"
        sql = (
            f"SELECT fid, geom, ID_Pin, Row_ID, Tam_X, Tam_Y, layer, String_ID, module_id, "
            f"{rec_expr}, {mvt_expr} FROM modules"
        )
        raw_rows = cur.execute(sql).fetchall()
    finally:
        con.close()
    return aoi_wkb_hex, raw_rows


def _parse_gpkg_row(
    idx_pos: int,
    row: Tuple[Any, ...],
    prefix: str,
    mvt_base: int,
    seen_ids: set,
) -> Optional[Tuple[Tuple[int, str, str, str, int, int, bool, str], Optional[Tuple[float, float, int, int]]]]:
    fid, geom_blob, id_pin, row_id, tam_x, tam_y, layer_val, string_val, mod_id, is_rec, raw_mvt = row
    wkb_hex = gpkg_blob_to_wkb_hex(geom_blob)
    if not wkb_hex:
        return None

    b_code = normalize_block_code(str(layer_val or ""), str(mod_id or ""))
    s_code = normalize_string_code(str(string_val or ""), str(mod_id or ""))
    r_id = max(1, min(6, int(row_id) if row_id is not None else 1))
    p_idx = max(1, int(id_pin) if id_pin is not None else int(fid))
    mvt_val = int(raw_mvt) if raw_mvt is not None else (mvt_base + idx_pos)

    mid = str(mod_id).strip() if mod_id else f"{prefix}_{b_code}_{s_code}_{p_idx:05d}"
    if mid in seen_ids:
        mid = f"{mid}_dup{fid}"
    seen_ids.add(mid)

    rec_bool = bool(int(is_rec) != 0) if is_rec is not None else False
    pt_info = (float(tam_x), float(tam_y), r_id, p_idx) if (tam_x is not None and tam_y is not None) else None
    return (mvt_val, mid, b_code, s_code, r_id, p_idx, rec_bool, wkb_hex), pt_info


def _read_gpkg_records(
    gpkg_path: Path,
    plant_code: str,
) -> Tuple[Optional[str], List[Tuple[int, str, str, str, int, int, bool, float, float, str]]]:
    code = plant_code.upper()
    if code not in PLANT_META:
        raise ValueError(f"plant_code không hợp lệ: {code}. Chỉ nhận TN19, BIM2, TNDL, TT12.")
    if not gpkg_path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp .gpkg: {gpkg_path}")

    _, _, mvt_base = PLANT_META[code]
    prefix = code.lower()
    aoi_wkb_hex, raw_rows = _fetch_gpkg_raw_rows(gpkg_path)

    string_pts: Dict[Tuple[str, str], List[Tuple[float, float, int, int]]] = {}
    parsed: List[Tuple[int, str, str, str, int, int, bool, str]] = []
    seen_ids: set = set()

    for idx_pos, row in enumerate(raw_rows):
        res = _parse_gpkg_row(idx_pos, row, prefix, mvt_base, seen_ids)
        if res is None:
            continue
        record, pt_info = res
        if pt_info is not None:
            string_pts.setdefault((record[2], record[3]), []).append(pt_info)
        parsed.append(record)

    pca_map = {k: compute_locked_pca_axis(v) for k, v in string_pts.items()}
    copy_rows = [
        (m[0], m[1], m[2], m[3], m[4], m[5], m[6], pca_map.get((m[2], m[3]), (1.0, 0.0))[0], pca_map.get((m[2], m[3]), (1.0, 0.0))[1], m[7])
        for m in parsed
    ]
    return aoi_wkb_hex, copy_rows


def sync_gpkg_to_postgis(
    gpkg_path: str | Path,
    plant_code: str,
    dsn: Optional[str] = None,
    replace_existing: bool = False,
    dry_run: bool = False,
    connect_timeout: int = 3,
) -> PostgisSyncStats:
    """
    Nạp hoặc cập nhật tệp `.gpkg` vào PostGIS trong 1 transaction nguyên tử.
    - `replace_existing=False` (mặc định): UPDATE hình học/cờ cho tấm đã có + INSERT tấm khôi phục mới (an toàn cho `module_inspection_logs`).
    - `replace_existing=True`: Xóa toàn bộ `solar_modules` của nhà máy rồi nạp lại theo đúng `mvt_id` trong `.gpkg`.
    - `dry_run=True`: Chạy đủ toàn bộ SQL trên DB thật để kiểm chứng rồi `ROLLBACK`, không làm thay đổi DB.
    """
    t0 = time.perf_counter()
    code = plant_code.upper()
    gpkg_p = Path(gpkg_path)
    plant_name, capacity_mwp, _ = PLANT_META[code]
    prefix = code.lower()

    aoi_wkb_hex, copy_rows = _read_gpkg_records(gpkg_p, code)
    recovered_in_gpkg = sum(1 for r in copy_rows if r[6])
    db_url = resolve_database_url(dsn)

    with psycopg.connect(db_url, connect_timeout=connect_timeout) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TEMP TABLE tmp_ingest_modules (
                    mvt_id BIGINT,
                    module_id VARCHAR(64),
                    block_code VARCHAR(32),
                    string_code VARCHAR(32),
                    row_id SMALLINT,
                    pin_index INT,
                    is_distorted_recovered BOOLEAN,
                    pca_u_x DOUBLE PRECISION,
                    pca_u_y DOUBLE PRECISION,
                    wkb_hex TEXT
                ) ON COMMIT DROP;
                """
            )

            with cur.copy(
                """
                COPY tmp_ingest_modules (
                    mvt_id, module_id, block_code, string_code,
                    row_id, pin_index, is_distorted_recovered,
                    pca_u_x, pca_u_y, wkb_hex
                ) FROM STDIN
                """
            ) as copy:
                for row in copy_rows:
                    copy.write_row(row)

            # 1. Upsert solar_plants
            if aoi_wkb_hex:
                cur.execute(
                    """
                    INSERT INTO solar_plants (
                        plant_code, plant_name, capacity_mwp, crs_epsg,
                        pmtiles_url, raster_tile_url_template, boundary_geom
                    )
                    VALUES (
                        %s, %s, %s, 32649,
                        %s, %s,
                        ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(%s, 'hex')), 32649))
                    )
                    ON CONFLICT (plant_code) DO UPDATE SET
                        plant_name = EXCLUDED.plant_name,
                        boundary_geom = EXCLUDED.boundary_geom;
                    """,
                    (
                        code,
                        plant_name,
                        capacity_mwp,
                        f"/tiles/{prefix}_ortho.pmtiles",
                        f"/tiles/{prefix}/{{z}}/{{x}}/{{y}}.webp",
                        aoi_wkb_hex,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO solar_plants (
                        plant_code, plant_name, capacity_mwp, crs_epsg,
                        pmtiles_url, raster_tile_url_template, boundary_geom
                    )
                    SELECT
                        %s, %s, %s, 32649,
                        %s, %s,
                        ST_Multi(ST_ConvexHull(ST_Collect(ST_SetSRID(ST_GeomFromWKB(decode(wkb_hex, 'hex')), 32649))))
                    FROM tmp_ingest_modules
                    ON CONFLICT (plant_code) DO UPDATE SET
                        plant_name = EXCLUDED.plant_name,
                        boundary_geom = EXCLUDED.boundary_geom;
                    """,
                    (
                        code,
                        plant_name,
                        capacity_mwp,
                        f"/tiles/{prefix}_ortho.pmtiles",
                        f"/tiles/{prefix}/{{z}}/{{x}}/{{y}}.webp",
                    ),
                )

            # 2. Upsert solar_blocks
            cur.execute(
                """
                INSERT INTO solar_blocks (plant_id, block_code, geom)
                SELECT
                    p.id,
                    t.block_code,
                    ST_Multi(ST_ConvexHull(ST_Collect(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649))))
                FROM tmp_ingest_modules t
                CROSS JOIN solar_plants p
                WHERE p.plant_code = %s
                GROUP BY p.id, t.block_code
                ON CONFLICT (plant_id, block_code) DO UPDATE SET
                    geom = EXCLUDED.geom;
                """,
                (code,),
            )

            # 3. Upsert solar_strings (lưu trục PCA khóa hướng từng hàng)
            cur.execute(
                """
                INSERT INTO solar_strings (
                    block_id, string_code, row_count, expected_modules,
                    pca_axis_u_x, pca_axis_u_y, geom
                )
                SELECT
                    b.id,
                    t.string_code,
                    MAX(t.row_id)::SMALLINT,
                    COUNT(*)::INT,
                    MAX(t.pca_u_x),
                    MAX(t.pca_u_y),
                    ST_ConvexHull(ST_Collect(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)))::GEOMETRY(Polygon, 32649)
                FROM tmp_ingest_modules t
                JOIN solar_plants p ON p.plant_code = %s
                JOIN solar_blocks b ON b.plant_id = p.id AND b.block_code = t.block_code
                GROUP BY b.id, t.string_code
                ON CONFLICT (block_id, string_code) DO UPDATE SET
                    row_count = EXCLUDED.row_count,
                    expected_modules = EXCLUDED.expected_modules,
                    pca_axis_u_x = EXCLUDED.pca_axis_u_x,
                    pca_axis_u_y = EXCLUDED.pca_axis_u_y,
                    geom = EXCLUDED.geom;
                """,
                (code,),
            )

            # 4. Cập nhật solar_modules
            if replace_existing:
                cur.execute(
                    "DELETE FROM solar_modules WHERE plant_id = (SELECT id FROM solar_plants WHERE plant_code = %s);",
                    (code,),
                )
                cur.execute(
                    """
                    INSERT INTO solar_modules (
                        mvt_id, module_id, plant_id, block_id, string_id, row_id, pin_index,
                        is_distorted_recovered, current_health_status, current_coa_class,
                        centroid_geom, geom
                    )
                    SELECT
                        t.mvt_id,
                        t.module_id,
                        p.id,
                        b.id,
                        s.id,
                        t.row_id,
                        t.pin_index,
                        t.is_distorted_recovered,
                        'NORMAL',
                        1,
                        ST_Centroid(ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)),
                        ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)
                    FROM tmp_ingest_modules t
                    JOIN solar_plants p ON p.plant_code = %s
                    JOIN solar_blocks b ON b.plant_id = p.id AND b.block_code = t.block_code
                    JOIN solar_strings s ON s.block_id = b.id AND s.string_code = t.string_code;
                    """,
                    (code,),
                )
                updated_existing = 0
                inserted_new = cur.rowcount
            else:
                # Đồng bộ sequence trước khi cấp mvt_id mới cho các tấm vừa khôi phục
                cur.execute(
                    """
                    SELECT setval(
                        pg_get_serial_sequence('solar_modules', 'mvt_id'),
                        GREATEST((SELECT COALESCE(MAX(mvt_id), 1) FROM solar_modules), 1)
                    );
                    """
                )
                # 4a. UPDATE tấm pin đã có (giữ nguyên mvt_id, current_health_status, current_coa_class)
                cur.execute(
                    """
                    UPDATE solar_modules m
                    SET
                        block_id = b.id,
                        string_id = s.id,
                        row_id = t.row_id,
                        pin_index = t.pin_index,
                        is_distorted_recovered = t.is_distorted_recovered,
                        centroid_geom = ST_Centroid(ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)),
                        geom = ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)
                    FROM tmp_ingest_modules t
                    JOIN solar_plants p ON p.plant_code = %s
                    JOIN solar_blocks b ON b.plant_id = p.id AND b.block_code = t.block_code
                    JOIN solar_strings s ON s.block_id = b.id AND s.string_code = t.string_code
                    WHERE m.module_id = t.module_id;
                    """,
                    (code,),
                )
                updated_existing = cur.rowcount

                # 4b. INSERT các tấm khôi phục mới (BIGSERIAL tự cấp mvt_id không trùng nhà máy khác)
                cur.execute(
                    """
                    INSERT INTO solar_modules (
                        module_id, plant_id, block_id, string_id, row_id, pin_index,
                        is_distorted_recovered, current_health_status, current_coa_class,
                        centroid_geom, geom
                    )
                    SELECT
                        t.module_id,
                        p.id,
                        b.id,
                        s.id,
                        t.row_id,
                        t.pin_index,
                        t.is_distorted_recovered,
                        'NORMAL',
                        1,
                        ST_Centroid(ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)),
                        ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)
                    FROM tmp_ingest_modules t
                    JOIN solar_plants p ON p.plant_code = %s
                    JOIN solar_blocks b ON b.plant_id = p.id AND b.block_code = t.block_code
                    JOIN solar_strings s ON s.block_id = b.id AND s.string_code = t.string_code
                    WHERE NOT EXISTS (
                        SELECT 1 FROM solar_modules m WHERE m.module_id = t.module_id
                    )
                    AND NOT EXISTS (
                        SELECT 1
                        FROM solar_modules m2
                        WHERE m2.plant_id = p.id
                          AND m2.block_id = b.id
                          AND m2.string_id = s.id
                          AND m2.row_id = t.row_id
                          AND m2.pin_index = t.pin_index
                    )
                    AND NOT EXISTS (
                        SELECT 1
                        FROM solar_modules m2
                        WHERE m2.plant_id = p.id
                          AND m2.geom && ST_Expand(
                              ST_Centroid(ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)),
                              0.524
                          )
                          AND ST_DWithin(
                              m2.centroid_geom,
                              ST_Centroid(ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)),
                              0.524
                          )
                    )
                    AND NOT EXISTS (
                        SELECT 1
                        FROM solar_modules m2
                        WHERE m2.plant_id = p.id
                          AND ST_Intersects(
                              m2.geom,
                              ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)
                          )
                          AND ST_Area(
                              ST_Intersection(
                                  m2.geom,
                                  ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1)
                              )
                          ) / GREATEST(
                              LEAST(
                                  ST_Area(m2.geom),
                                  ST_Area(ST_GeometryN(ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)), 1))
                              ),
                              1e-6
                          ) > 0.15
                    );
                    """,
                    (code,),
                )
                inserted_new = cur.rowcount

            cur.execute(
                """
                SELECT setval(
                    pg_get_serial_sequence('solar_modules', 'mvt_id'),
                    GREATEST((SELECT COALESCE(MAX(mvt_id), 1) FROM solar_modules), 1)
                );
                """
            )
            cur.execute(
                """
                SELECT COUNT(*), COALESCE(SUM(CASE WHEN m.is_distorted_recovered THEN 1 ELSE 0 END), 0)
                FROM solar_modules m
                JOIN solar_plants p ON p.id = m.plant_id
                WHERE p.plant_code = %s;
                """,
                (code,),
            )
            db_total_after, db_recovered_after = cur.fetchone()

        if dry_run:
            conn.rollback()
        else:
            conn.commit()
            with conn.cursor() as cur_a:
                cur_a.execute("ANALYZE solar_modules;")
            conn.commit()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return PostgisSyncStats(
        plant_code=code,
        gpkg_path=str(gpkg_p),
        replace_existing=replace_existing,
        dry_run=dry_run,
        gpkg_rows=len(copy_rows),
        recovered_in_gpkg=recovered_in_gpkg,
        updated_existing=int(updated_existing),
        inserted_new=int(inserted_new),
        db_total_after=int(db_total_after),
        db_recovered_after=int(db_recovered_after),
        elapsed_ms=elapsed_ms,
    )