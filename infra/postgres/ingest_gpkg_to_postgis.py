#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ingest_gpkg_to_postgis.py
Nạp siêu tốc toàn bộ đa giác tấm pin từ bộ tệp .gpkg chuẩn V3 đã hoàn thiện vùng méo của 4 trang trại:
  - thuannam19_completed.gpkg (TN19 - 36.739 tấm pin)
  - BIM2_completed.gpkg (BIM2 - 21.418 tấm pin)
  - thuannamduclong_completed.gpkg (TNDL - 50.825 tấm pin)
  - thientan_completed.gpkg (TT12 - 36.997 tấm pin)
vào bảng solar_plants, solar_blocks, solar_strings, solar_modules trong PostGIS (EPSG:32649).

Ưu điểm:
- Đọc trực tiếp chuẩn nhị phân GeoPackage SQLite + WKB (chỉ dùng sqlite3 chuẩn, không cần cài geopandas/fiona/psycopg).
- Tự động truyền luồng SQL nạp hàng loạt (Batch COPY / INSERT) trực tiếp vào container `solargis_postgis`.
- Có cờ `--all` để nạp trọn bộ cả 4 nhà máy (145.979 tấm pin chuẩn V3) chỉ bằng 1 lệnh duy nhất.
"""

from __future__ import print_function
import argparse
import binascii
import math
import os
import re
import sqlite3
import subprocess
import sys

PLANT_META = {
    "TN19": ("Nhà máy Điện mặt trời Thuận Nam 19", 49.0, "data/gpkg/thuannam19_completed.gpkg", 1),
    "BIM2": ("Nhà máy Điện mặt trời BIM 2", 250.0, "data/gpkg/BIM2_completed.gpkg", 36740),
    "TNDL": ("Nhà máy Điện mặt trời Thuận Nam Đức Long", 50.0, "data/gpkg/thuannamduclong_completed.gpkg", 58158),
    "TT12": ("Nhà máy Điện mặt trời Thiên Tân 1.2", 100.0, "data/gpkg/thientan_completed.gpkg", 108983),
}

ENVELOPE_BYTE_LEN = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def gpkg_blob_to_wkb_hex(blob):
    """Tách GeoPackage Binary Header (GP...) để lấy chuỗi WKB Hex chuẩn cho PostGIS (tương thích cả Python 2 & 3)."""
    if not blob:
        return None
    raw = bytearray(blob)
    if raw[0] != 0x47 or raw[1] != 0x50:  # 'G', 'P'
        return binascii.hexlify(bytes(raw)).decode("ascii")
    flags = raw[3]
    env_indicator = (flags >> 1) & 0x07
    env_bytes = ENVELOPE_BYTE_LEN.get(env_indicator, 0)
    wkb = bytes(raw[8 + env_bytes :])
    return binascii.hexlify(wkb).decode("ascii")


def normalize_block_code(layer_val, module_id):
    """Chuẩn hóa mã block_code (VD: 'thientan_master — Block1' -> 'block1')."""
    if module_id:
        parts = str(module_id).split("_")
        if len(parts) >= 4 and parts[1].lower().startswith("block"):
            return parts[1].lower()
    if layer_val:
        m = re.search(r"(block\s*\d+)", str(layer_val), re.IGNORECASE)
        if m:
            return m.group(1).replace(" ", "").lower()
        return re.sub(r"\W", "_", str(layer_val), flags=re.ASCII).lower()
    return "block1"


def normalize_string_code(string_val, module_id):
    """Chuẩn hóa mã string_code (VD: 'string4')."""
    if string_val:
        return str(string_val).strip().lower()
    if module_id:
        parts = str(module_id).split("_")
        if len(parts) >= 4:
            return parts[2].lower()
    return "string1"


def compute_locked_pca_axis(pts_row_pin):
    """
    Tính vector chỉ phương nội tại PCA (ux, uy) bằng giải tích ma trận hiệp phương sai 2x2
    và khóa dấu theo hiệp phương sai từng hàng Row_ID: sum_r Cov_r(u, ID_Pin) >= 0.
    Không phụ thuộc numpy/scipy (chỉ dùng thư viện chuẩn math).
    """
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

    by_row = {}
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


ALLOWED_CONTAINERS = {"solargis_postgis": "solargis_postgis"}
ALLOWED_DB_USERS = {"solargis": "solargis"}
ALLOWED_DB_NAMES = {"solargis_db": "solargis_db"}


def _resolve_safe_gpkg_path(gpkg_path, plant_code):
    repo_root_real = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
    requested_real = os.path.realpath(gpkg_path)
    gpkg_dir = os.path.join(repo_root_real, "data", "gpkg")
    if os.path.isdir(gpkg_dir):
        for fname in sorted(os.listdir(gpkg_dir)):
            if not fname.lower().endswith(".gpkg"):
                continue
            candidate = os.path.join(gpkg_dir, fname)
            if os.path.realpath(candidate) == requested_real:
                return candidate
    default_candidate = os.path.realpath(PLANT_META[plant_code][2])
    if requested_real == default_candidate and os.path.isfile(default_candidate):
        return default_candidate
    raise IOError("Không tìm thấy file GeoPackage hợp lệ trong data/gpkg/: {}".format(requested_real))


def _validate_db_targets(container_name, db_user, db_name):
    if container_name not in ALLOWED_CONTAINERS:
        raise ValueError("Tham số container_name không nằm trong danh sách cho phép: {}".format(container_name))
    if db_user not in ALLOWED_DB_USERS:
        raise ValueError("Tham số db_user không nằm trong danh sách cho phép: {}".format(db_user))
    if db_name not in ALLOWED_DB_NAMES:
        raise ValueError("Tham số db_name không nằm trong danh sách cho phép: {}".format(db_name))
    return ALLOWED_CONTAINERS[container_name], ALLOWED_DB_USERS[db_user], ALLOWED_DB_NAMES[db_name]


def _read_gpkg_modules(safe_gpkg_path):
    conn = sqlite3.connect(safe_gpkg_path, uri=False)
    cur = conn.cursor()
    aoi_wkb_hex = None
    try:
        row_aoi = cur.execute("SELECT geom FROM aoi_boundary LIMIT 1").fetchone()
        if row_aoi and row_aoi[0]:
            aoi_wkb_hex = gpkg_blob_to_wkb_hex(row_aoi[0])
    except Exception:
        pass

    col_names = [c[1] for c in cur.execute('PRAGMA table_info("modules")').fetchall()]
    has_mvt_id = "mvt_id" in col_names
    select_cols = (
        "SELECT fid, geom, ID_Pin, Row_ID, Tam_X, Tam_Y, layer, String_ID, module_id, is_distorted_recovered, mvt_id FROM modules"
        if has_mvt_id
        else "SELECT fid, geom, ID_Pin, Row_ID, Tam_X, Tam_Y, layer, String_ID, module_id, is_distorted_recovered, NULL FROM modules"
    )
    rows = cur.execute(select_cols).fetchall()
    conn.close()
    return aoi_wkb_hex, rows


def _normalize_single_module_row(idx_pos, row, prefix, mvt_base, seen_module_ids):
    fid, geom_blob, id_pin, row_id, tam_x, tam_y, layer_val, string_val, mod_id, is_rec, raw_mvt_id = row
    wkb_hex = gpkg_blob_to_wkb_hex(geom_blob)
    if not wkb_hex:
        return None

    b_code = normalize_block_code(layer_val, mod_id)
    s_code = normalize_string_code(string_val, mod_id)
    r_id = max(1, min(6, int(row_id) if row_id is not None else 1))
    p_idx = max(1, int(id_pin) if id_pin is not None else int(fid))
    mvt_id_val = int(raw_mvt_id) if raw_mvt_id is not None else (mvt_base + idx_pos)

    resolved_mod_id = str(mod_id).strip() if mod_id else "{}_{}_{}_{:05d}".format(prefix, b_code, s_code, p_idx)
    if resolved_mod_id in seen_module_ids:
        resolved_mod_id = "{}_dup{}".format(resolved_mod_id, fid)
    seen_module_ids.add(resolved_mod_id)

    rec_bool = "t" if (is_rec and int(is_rec) != 0) else "f"
    pt = (float(tam_x), float(tam_y), r_id, p_idx) if (tam_x is not None and tam_y is not None) else None
    return (mvt_id_val, resolved_mod_id, b_code, s_code, r_id, p_idx, rec_bool, wkb_hex), pt


def _prepare_clean_modules(rows, prefix, mvt_base):
    blocks_set = set()
    strings_set = set()
    string_pts_map = {}
    seen_module_ids = set()
    clean_modules = []

    for idx_pos, r in enumerate(rows):
        parsed = _normalize_single_module_row(idx_pos, r, prefix, mvt_base, seen_module_ids)
        if parsed is None:
            continue
        mod_tuple, pt = parsed
        b_code, s_code = mod_tuple[2], mod_tuple[3]
        blocks_set.add(b_code)
        strings_set.add((b_code, s_code))
        if pt is not None:
            string_pts_map.setdefault((b_code, s_code), []).append(pt)
        clean_modules.append(mod_tuple)

    string_pca_map = {k: compute_locked_pca_axis(v) for k, v in string_pts_map.items()}
    return blocks_set, strings_set, clean_modules, string_pca_map


def _escape_copy_text(value):
    text = str(value)
    return text.replace("\\", "\\\\").replace("\t", " ").replace("\r", " ").replace("\n", " ")


def _build_ingest_sql(
    plant_code,
    plant_name,
    capacity_mwp,
    prefix,
    aoi_wkb_hex,
    clean_modules,
    string_pca_map,
    replace_existing=False,
):
    sql_lines = [
        "BEGIN;",
        "CREATE TEMP TABLE tmp_ingest_modules (",
        "    mvt_id BIGINT,",
        "    module_id VARCHAR(64),",
        "    block_code VARCHAR(32),",
        "    string_code VARCHAR(32),",
        "    row_id SMALLINT,",
        "    pin_index INT,",
        "    is_distorted_recovered BOOLEAN,",
        "    pca_u_x DOUBLE PRECISION,",
        "    pca_u_y DOUBLE PRECISION,",
        "    wkb_hex TEXT",
        ") ON COMMIT DROP;",
        "COPY tmp_ingest_modules (mvt_id, module_id, block_code, string_code, row_id, pin_index, is_distorted_recovered, pca_u_x, pca_u_y, wkb_hex) FROM STDIN;",
    ]

    for m in clean_modules:
        ux, uy = string_pca_map.get((m[2], m[3]), (1.0, 0.0))
        sql_lines.append("{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}".format(
            m[0],
            _escape_copy_text(m[1]),
            _escape_copy_text(m[2]),
            _escape_copy_text(m[3]),
            m[4],
            m[5],
            m[6],
            ux,
            uy,
            _escape_copy_text(m[7]),
        ))
    sql_lines.append("\\.")

    if aoi_wkb_hex:
        boundary_expr = "ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode('{}', 'hex')), 32649))".format(aoi_wkb_hex)
    else:
        boundary_expr = "(SELECT ST_Multi(ST_ConvexHull(ST_Collect(ST_SetSRID(ST_GeomFromWKB(decode(wkb_hex, 'hex')), 32649)))) FROM tmp_ingest_modules)"

    sql_lines.append("""
-- 1. Upsert nhà máy vào bảng solar_plants
INSERT INTO solar_plants (plant_code, plant_name, capacity_mwp, crs_epsg, pmtiles_url, raster_tile_url_template, boundary_geom)
VALUES (
    '{plant_code}',
    '{plant_name}',
    {capacity_mwp},
    32649,
    '/tiles/{prefix}_ortho.pmtiles',
    '/tiles/{prefix}/{{z}}/{{x}}/{{y}}.webp',
    {boundary_expr}
)
ON CONFLICT (plant_code) DO UPDATE SET
    plant_name = EXCLUDED.plant_name,
    boundary_geom = EXCLUDED.boundary_geom;

-- 2. Mặc định upsert an toàn để KHÔNG xóa nhầm module_inspection_logs qua ON DELETE CASCADE.
-- Chỉ xóa dữ liệu cũ khi truyền tường minh cờ --replace-existing.
{delete_clause}

-- 3. Upsert danh sách Blocks vào solar_blocks
INSERT INTO solar_blocks (plant_id, block_code, geom)
SELECT
    p.id,
    t.block_code,
    ST_Multi(ST_ConvexHull(ST_Collect(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649))))
FROM tmp_ingest_modules t
CROSS JOIN solar_plants p
WHERE p.plant_code = '{plant_code}'
GROUP BY p.id, t.block_code
ON CONFLICT (plant_id, block_code) DO UPDATE SET
    geom = EXCLUDED.geom;

-- 4. Upsert danh sách Strings vào solar_strings
-- Lưu trực tiếp vector chỉ phương nội tại PCA (pca_axis_u_x, pca_axis_u_y) đã khóa hướng từng hàng Row_ID
INSERT INTO solar_strings (block_id, string_code, row_count, expected_modules, pca_axis_u_x, pca_axis_u_y, geom)
SELECT
    b.id AS block_id,
    t.string_code,
    MAX(t.row_id)::SMALLINT AS row_count,
    COUNT(*)::INT AS expected_modules,
    MAX(t.pca_u_x) AS pca_axis_u_x,
    MAX(t.pca_u_y) AS pca_axis_u_y,
    ST_ConvexHull(ST_Collect(ST_SetSRID(ST_GeomFromWKB(decode(t.wkb_hex, 'hex')), 32649)))::GEOMETRY(Polygon, 32649) AS geom
FROM tmp_ingest_modules t
JOIN solar_plants p ON p.plant_code = '{plant_code}'
JOIN solar_blocks b ON b.plant_id = p.id AND b.block_code = t.block_code
GROUP BY b.id, t.string_code
ON CONFLICT (block_id, string_code) DO UPDATE SET
    row_count = EXCLUDED.row_count,
    expected_modules = EXCLUDED.expected_modules,
    pca_axis_u_x = EXCLUDED.pca_axis_u_x,
    pca_axis_u_y = EXCLUDED.pca_axis_u_y,
    geom = EXCLUDED.geom;

-- 5. Nạp toàn bộ tấm pin vào solar_modules (giữ nguyên khóa nguyên mvt_id đồng bộ 1-1 với .gpkg & spatial_grid_index)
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
JOIN solar_plants p ON p.plant_code = '{plant_code}'
JOIN solar_blocks b ON b.plant_id = p.id AND b.block_code = t.block_code
JOIN solar_strings s ON s.block_id = b.id AND s.string_code = t.string_code
ON CONFLICT (module_id) DO UPDATE SET
    mvt_id = EXCLUDED.mvt_id,
    row_id = EXCLUDED.row_id,
    pin_index = EXCLUDED.pin_index,
    is_distorted_recovered = EXCLUDED.is_distorted_recovered,
    centroid_geom = EXCLUDED.centroid_geom,
    geom = EXCLUDED.geom;

SELECT setval(
    pg_get_serial_sequence('solar_modules', 'mvt_id'),
    GREATEST((SELECT COALESCE(MAX(mvt_id), 1) FROM solar_modules), 1)
);

COMMIT;
ANALYZE solar_modules;
""".format(
        plant_code=plant_code,
        plant_name=plant_name,
        capacity_mwp=capacity_mwp,
        prefix=prefix,
        boundary_expr=boundary_expr,
        delete_clause=(
            "DELETE FROM solar_modules WHERE plant_id = (SELECT id FROM solar_plants WHERE plant_code = '{}');".format(plant_code)
            if replace_existing
            else "-- (Giữ nguyên các tấm pin và lịch sử kiểm tra nhiệt hiện có)"
        ),
    ))

    joined_sql = "\n".join(sql_lines)
    return joined_sql if isinstance(joined_sql, bytes) else joined_sql.encode("utf-8")


def ingest_single_gpkg(
    gpkg_path,
    plant_code,
    container_name="solargis_postgis",
    db_user="solargis",
    db_name="solargis_db",
    replace_existing=False,
):
    plant_code = plant_code.upper()
    if plant_code not in PLANT_META:
        raise ValueError("Unsupported plant_code: {}".format(plant_code))

    safe_gpkg_path = _resolve_safe_gpkg_path(gpkg_path, plant_code)
    safe_container, safe_db_user, safe_db_name = _validate_db_targets(container_name, db_user, db_name)

    plant_name, capacity_mwp, _, mvt_base = PLANT_META[plant_code]
    prefix = plant_code.lower()

    print("=================================================================")
    print("[1/4] Đang đọc GeoPackage: {} (Mã nhà máy: {})...".format(safe_gpkg_path, plant_code))
    aoi_wkb_hex, rows = _read_gpkg_modules(safe_gpkg_path)
    print("      Đã đọc {} tấm pin từ bảng 'modules'.".format(len(rows)))

    blocks_set, strings_set, clean_modules, string_pca_map = _prepare_clean_modules(rows, prefix, mvt_base)

    mode_label = "REPLACE (--replace-existing)" if replace_existing else "UPSERT AN TOÀN (giữ lịch sử QC/lỗi)"
    print("[2/4] Chuẩn bị luồng nạp {} (COPY) cho {} Blocks, {} Strings, {} Modules...".format(
        mode_label, len(blocks_set), len(strings_set), len(clean_modules)
    ))
    sql_payload = _build_ingest_sql(
        plant_code,
        plant_name,
        capacity_mwp,
        prefix,
        aoi_wkb_hex,
        clean_modules,
        string_pca_map,
        replace_existing=replace_existing,
    )

    print("[3/4] Đang truyền dữ liệu vào container PostGIS '{}'...".format(safe_container))
    cmd = ["docker", "exec", "-i", safe_container, "psql", "-U", safe_db_user, "-d", safe_db_name, "-v", "ON_ERROR_STOP=1"]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    _, err = proc.communicate(input=sql_payload)

    if proc.returncode != 0:
        print("LỖI KHI NẠP POSTGIS:\n", err.decode("utf-8", errors="replace"), file=sys.stderr)
        sys.exit(proc.returncode)

    print("[4/4] Hoàn tất nạp {} tấm pin cho nhà máy {} ({})!".format(len(clean_modules), plant_code, plant_name))


def main():
    parser = argparse.ArgumentParser(description="Nạp file .gpkg 4 trang trại vào PostGIS (Không cần cài geopandas)")
    parser.add_argument("--gpkg", type=str, default=None, help="Đường dẫn tới file .gpkg (VD: data/gpkg/thuannam19_completed.gpkg)")
    parser.add_argument("--plant", type=str, choices=["TN19", "BIM2", "TNDL", "TT12"], default="TN19", help="Mã trang trại")
    parser.add_argument("--all", action="store_true", help="Nạp tự động toàn bộ cả 4 nhà máy trong data/gpkg/")
    parser.add_argument("--container", type=str, choices=list(ALLOWED_CONTAINERS.keys()), default="solargis_postgis", help="Tên container Docker PostGIS")
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="CẢNH BÁO: Xóa toàn bộ solar_modules cũ của nhà máy trước khi nạp (ON DELETE CASCADE sẽ xóa luôn module_inspection_logs liên quan). Chỉ dùng khi làm sạch DB mới/synthetic.",
    )
    args = parser.parse_args()

    if args.all:
        for code, (_, _, default_path, _) in PLANT_META.items():
            if os.path.exists(default_path):
                ingest_single_gpkg(
                    default_path,
                    code,
                    container_name=args.container,
                    replace_existing=args.replace_existing,
                )
            else:
                print("Bỏ qua {} vì chưa có file {}".format(code, default_path))
    else:
        gpkg_path = args.gpkg or PLANT_META[args.plant][2]
        # Tự động fallback nếu người dùng gõ thuannam19_master.gpkg mà trong thư mục là thuannam19_completed.gpkg
        if not os.path.exists(gpkg_path) and os.path.exists(PLANT_META[args.plant][2]):
            print("Lưu ý: Chuyển tự động từ '{}' sang file có sẵn '{}'.".format(gpkg_path, PLANT_META[args.plant][2]))
            gpkg_path = PLANT_META[args.plant][2]
        ingest_single_gpkg(
            gpkg_path,
            args.plant,
            container_name=args.container,
            replace_existing=args.replace_existing,
        )


if __name__ == "__main__":
    main()
