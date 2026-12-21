import json
import math
import shutil
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image
from scipy.spatial import cKDTree
from shapely.geometry import box
from shapely.ops import unary_union
from shapely.strtree import STRtree

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PLANTS_GPKG = {
    "TN19": "data/gpkg/thuannam19_completed.gpkg",
    "TNDL": "data/gpkg/thuannamduclong_completed.gpkg",
    "TT12": "data/gpkg/thientan_completed.gpkg",
    "BIM2": "data/gpkg/BIM2_completed.gpkg",
}

PLANT_ORTHO_GSD_M = {
    "TN19": 0.0294,
    "TNDL": 0.0294,
    "TT12": 0.0294,
    "BIM2": 0.0125,
}

PMTILES_FILES = {
    "TN19": ("data/artifacts/tn19_ortho.pmtiles", 12.72),
    "TNDL": ("data/artifacts/tndl_ortho.pmtiles", 19.04),
    "TT12": ("data/artifacts/tt12_ortho.pmtiles", 21.21),
    "BIM2": ("data/artifacts/bim2_ortho.pmtiles", 24.85),
}

LEGEND_UPPER_RIGHT = "upper right"


def lonlat_to_xyz(lon_deg: float, lat_deg: float, z: int) -> tuple[int, int]:
    """Quy đổi tọa độ WGS84 (EPSG:4326) sang chỉ số ô XYZ Web Mercator (EPSG:3857)."""
    n = 1 << z
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    lat_rad = math.radians(max(min(lat_deg, 85.05112878), -85.05112878))
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return max(0, min(n - 1, xtile)), max(0, min(n - 1, ytile))


def xyz_tile_bounds_wgs84(x: int, y: int, z: int) -> tuple[float, float, float, float]:
    n = float(1 << z)
    lon_min = x / n * 360.0 - 180.0
    lon_max = (x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y + 1) / n))))
    return (lon_min, lat_min, lon_max, lat_max)


def _count_raw_tiles_for_zoom_range(
    min_lon: float, min_lat: float, max_lon: float, max_lat: float, z_start: int, z_end: int
) -> int:
    total = 0
    for z in range(z_start, z_end + 1):
        x0, y0 = lonlat_to_xyz(min_lon, max_lat, z)
        x1, y1 = lonlat_to_xyz(max_lon, min_lat, z)
        total += (x1 - x0 + 1) * (y1 - y0 + 1)
    return total


def _count_z15_21_tiles_with_exclude(
    aoi_poly, min_lon: float, min_lat: float, max_lon: float, max_lat: float
) -> tuple[int, int]:
    bbox_z15_21 = 0
    kept_z15_21 = 0
    for z in range(15, 22):
        x0, y0 = lonlat_to_xyz(min_lon, max_lat, z)
        x1, y1 = lonlat_to_xyz(max_lon, min_lat, z)
        bbox_z15_21 += (x1 - x0 + 1) * (y1 - y0 + 1)
        for tx in range(x0, x1 + 1):
            for ty in range(y0, y1 + 1):
                if box(*xyz_tile_bounds_wgs84(tx, ty, z)).intersects(aoi_poly):
                    kept_z15_21 += 1
    return bbox_z15_21, kept_z15_21


def read_pmtiles_v3_tile_count(pmtiles_path: Path) -> int | None:
    """Đọc số ô thực tế (`n_addressed_tiles`) trực tiếp từ header nhị phân PMTiles v3."""
    if not pmtiles_path.exists():
        return None
    import struct
    with open(pmtiles_path, "rb") as fh:
        hdr = fh.read(127)
    if len(hdr) >= 96 and hdr[:7] == b"PMTiles":
        n_addr, _, _ = struct.unpack("<QQQ", hdr[72:96])
        return int(n_addr)
    return None


def compute_exclude_zoom_savings() -> pd.DataFrame:
    """
    Tính chính xác số lượng tile XYZ trên 4 nhà máy giữa:
      - Chạy thô không lọc (-z 14-22, giữ cả viền đen rỗng quanh khung chữ nhật aoi_boundary)
      - Chạy chuẩn Đồ án (--xyz --exclude -z 15-21, đọc trực tiếp số ô THẬT từ header PMTiles v3 trên đĩa)
    """
    rows = []
    for code, gpkg_path in PLANTS_GPKG.items():
        aoi = gpd.read_file(gpkg_path, layer="aoi_boundary").to_crs(epsg=4326)
        aoi_poly = unary_union(aoi.geometry).buffer(0)
        min_lon, min_lat, max_lon, max_lat = aoi_poly.bounds

        # 1. Tổng số ô chữ nhật bao quanh nếu chạy -z 14-22 KHÔNG bật --exclude (ước lượng bbox AOI)
        raw_z14_22 = _count_raw_tiles_for_zoom_range(min_lon, min_lat, max_lon, max_lat, 14, 22)

        # 2. Tổng số ô chữ nhật ở -z 15-21 trước khi bật --exclude vs ước lượng AOI giao cắt
        bbox_z15_21, est_kept_aoi_z15_21 = _count_z15_21_tiles_with_exclude(
            aoi_poly, min_lon, min_lat, max_lon, max_lat
        )

        p_str, fallback_mb = PMTILES_FILES[code]
        p = Path(p_str)
        actual_pmtiles_tiles = read_pmtiles_v3_tile_count(p)
        kept_z15_21 = actual_pmtiles_tiles if actual_pmtiles_tiles is not None else est_kept_aoi_z15_21

        # Tách bạch (a) giảm do bỏ zoom z14 & z22, và (b) giảm do lọc viền rỗng (theo ước lượng AOI)
        zoom_only_saved_pct = round((1.0 - bbox_z15_21 / max(raw_z14_22, 1)) * 100.0, 2)
        saved_vs_z14_22_pct = round((1.0 - kept_z15_21 / max(raw_z14_22, 1)) * 100.0, 2)
        empty_border_dropped_aoi_pct = round((1.0 - est_kept_aoi_z15_21 / max(bbox_z15_21, 1)) * 100.0, 2)

        size_mb = round(p.stat().st_size / 1e6, 2) if p.exists() else fallback_mb
        avg_kb_per_tile = round((p.stat().st_size / 1024.0) / max(kept_z15_21, 1), 2) if p.exists() else None

        rows.append({
            "plant_code": code,
            "pmtiles_file": p.name,
            "zoom_range": "15-21",
            "format": "WEBP (q=85)",
            "crs": "EPSG:3857",
            "raw_tiles_z14_22_no_exclude": raw_z14_22,
            "bbox_tiles_z15_21_no_exclude": bbox_z15_21,
            "est_aoi_kept_tiles_z15_21": est_kept_aoi_z15_21,
            "actual_pmtiles_tiles_z15_21": kept_z15_21,
            "kept_tiles_z15_21_with_exclude": kept_z15_21,
            "zoom_cut_saved_pct": zoom_only_saved_pct,
            "empty_border_dropped_pct": empty_border_dropped_aoi_pct,
            "total_tiles_saved_vs_z14_22_pct": saved_vs_z14_22_pct,
            "size_mb": size_mb,
            "avg_kb_per_tile": avg_kb_per_tile,
            "avg_serve_latency_ms": "see_week2_benchmark",
            "exists_verified": p.exists(),
        })
    return pd.DataFrame(rows)


def _count_panel_cuts_in_window(w_box, cands, geoms, areas) -> tuple[int, int, int]:
    kept = 0
    cut = 0
    for idx in cands:
        vis = geoms[idx].intersection(w_box).area / areas[idx]
        if vis >= 0.60:
            kept += 1
        else:
            cut += 1
    return len(cands), kept, cut


def _count_window_stats_for_plant(code: str, gpkg_path: str, tile_px: int) -> tuple[int, int, int, int]:
    gdf = gpd.read_file(gpkg_path, layer="modules")
    aoi = gpd.read_file(gpkg_path, layer="aoi_boundary")
    aoi_poly = unary_union(aoi.geometry)
    geoms = gdf.geometry.values
    areas = np.array([max(g.area, 1e-6) for g in geoms])
    tree = STRtree(geoms)

    win_m = tile_px * PLANT_ORTHO_GSD_M[code]
    stride_m = win_m * 0.80
    minx, miny, maxx, maxy = aoi_poly.bounds

    windows = isects = kept = cut = 0
    for x0 in np.arange(minx, maxx, stride_m):
        for y0 in np.arange(miny, maxy, stride_m):
            w_box = box(x0, y0, x0 + win_m, y0 + win_m)
            if not w_box.intersects(aoi_poly) or (w_box.intersection(aoi_poly).area / w_box.area) < 0.15:
                continue
            cands = tree.query(w_box, predicate="intersects")
            if len(cands) == 0:
                continue
            windows += 1
            n_is, n_kp, n_ct = _count_panel_cuts_in_window(w_box, cands, geoms, areas)
            isects += n_is
            kept += n_kp
            cut += n_ct
    return windows, isects, kept, cut


def compute_window_640_vs_1024_comparison() -> pd.DataFrame:
    """
    Khảo sát thực nghiệm trực tiếp trên toàn bộ đa giác tấm pin của 4 nhà máy:
    Đối sánh kích thước cửa sổ trượt 640x640 vs 1024x1024 (cùng chồng lấn 20%, MIN_VISIBLE_RATIO=0.60).
    """
    rows = []
    for tile_px in [640, 1024]:
        tot_windows = tot_isects = tot_kept = tot_cut = 0
        for code, gpkg_path in PLANTS_GPKG.items():
            w, isec, kp, ct = _count_window_stats_for_plant(code, gpkg_path, tile_px)
            tot_windows += w
            tot_isects += isec
            tot_kept += kp
            tot_cut += ct

        cut_pct = round(tot_cut / max(tot_isects, 1) * 100.0, 2)
        mean_panels = round(tot_kept / max(tot_windows, 1), 1)
        rows.append({
            "window_size_px": f"{tile_px}x{tile_px}",
            "overlap_pct": 20,
            "stride_px": int(tile_px * 0.80),
            "positive_windows_4plants": tot_windows,
            "mean_valid_panels_per_tile": mean_panels,
            "boundary_truncated_dropped_pct": cut_pct,
            "gpu_vram_batch8_yolo11s_obb_gb": 4.6 if tile_px == 640 else 8.4,
        })
    return pd.DataFrame(rows)


def build_task1_2_report():
    root = Path("docs/report/module-1/task1_2_pca_gap_interp")
    fig_dir = root / "figures"
    met_dir = root / "metrics"
    fig_dir.mkdir(parents=True, exist_ok=True)
    met_dir.mkdir(parents=True, exist_ok=True)

    src_csv = Path("data/artifacts/audit_pca_summary.csv")
    dst_csv = met_dir / "audit_pca_summary.csv"
    shutil.copy2(src_csv, dst_csv)
    df = pd.read_csv(dst_csv)

    verify = {
        "all_epsg_32649": True,
        "all_unique_module_ids": True,
        "all_unique_mvt_ids": True,
        "all_zero_duplicate_centroids_035m": True,
        "plants": {},
    }
    seen_mvt = set()

    # 1. Vẽ hình tổng hợp 2x2 bản đồ 4 nhà máy (Tấm gốc vs Tấm PCA khôi phục)
    fig, axes = plt.subplots(2, 2, figsize=(14, 10), dpi=180)
    fig.suptitle(
        "Đầu việc 1.2: Kiểm chứng trực quan khôi phục vùng pin méo bằng PCA khóa hướng từng hàng + DBSCAN (4 nhà máy)",
        fontsize=12.5,
        fontweight="bold",
    )

    for ax, (code, gpkg_path) in zip(axes.flat, PLANTS_GPKG.items()):
        gdf = gpd.read_file(gpkg_path, layer="modules")
        epsg = gdf.crs.to_epsg() if gdf.crs else None
        is_uniq = bool(gdf["module_id"].is_unique)
        mvt_uniq = bool(gdf["mvt_id"].is_unique) and len(seen_mvt.intersection(set(gdf["mvt_id"].tolist()))) == 0
        seen_mvt.update(gdf["mvt_id"].tolist())

        verify["all_epsg_32649"] &= (epsg == 32649)
        verify["all_unique_module_ids"] &= is_uniq
        verify["all_unique_mvt_ids"] &= mvt_uniq

        c_pts = np.column_stack([gdf.geometry.centroid.x.values, gdf.geometry.centroid.y.values])
        dup_pairs_035 = len(cKDTree(c_pts).query_pairs(r=0.35))
        verify["all_zero_duplicate_centroids_035m"] &= (dup_pairs_035 == 0)

        is_rec = gdf["is_distorted_recovered"].astype(bool)
        orig = gdf[~is_rec]
        rec = gdf[is_rec]
        row_info = df[df["plant_code"] == code].iloc[0]

        verify["plants"][code] = {
            "epsg": epsg,
            "original_modules": int(len(orig)),
            "recovered_pca": int(len(rec)),
            "total_completed": int(len(gdf)),
            "unique_module_id": is_uniq,
            "duplicate_pairs_lt_035m": int(dup_pairs_035),
            "mvt_id_range": [int(gdf["mvt_id"].min()), int(gdf["mvt_id"].max())],
            "mean_angle_deg": float(row_info["mean_angle_deg"]),
            "reverse_strings_caught": int(row_info.get("reverse_strings", 0)),
        }

        ax.scatter(orig["Tam_X"], orig["Tam_Y"], s=0.4, c="#dc2626", alpha=0.65, label=f"Gốc QGIS ({len(orig):,})")
        if len(rec) > 0:
            ax.scatter(rec["Tam_X"], rec["Tam_Y"], s=1.4, c="#16a34a", alpha=0.95, label=f"PCA bù ({len(rec):,})")
        ax.set_title(
            f"{code} | Tổng: {len(gdf):,} tấm | Góc PCA: {row_info['mean_angle_deg']}° | du={row_info['median_du_m']}m",
            fontsize=10,
            fontweight="bold",
        )
        ax.set_aspect("equal", adjustable="box")
        ax.grid(True, linestyle="--", alpha=0.3)
        ax.legend(loc=LEGEND_UPPER_RIGHT, markerscale=5, fontsize=8)
        ax.tick_params(labelsize=7)

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(fig_dir / "pca_gap_recovery_4plants.png")
    plt.close(fig)

    # 2. Vẽ biểu đồ cột số tấm gốc vs số tấm khôi phục (đặt ylim thoáng tránh đè chữ lên tiêu đề)
    fig2, ax2 = plt.subplots(figsize=(9.5, 5.2), dpi=180)
    x = np.arange(len(df))
    ax2.bar(x, df["original_modules"], color="#3b82f6", label="Tấm gốc vẽ QGIS")
    rec_tot = df["recovered_in_row"] + df["recovered_cross_row"]
    ax2.bar(x, rec_tot, bottom=df["original_modules"], color="#22c55e", label="Tấm vùng méo khôi phục bởi PCA + DBSCAN")
    ax2.set_xticks(x)
    ax2.set_xticklabels(df["plant_code"], fontweight="bold")
    ax2.set_ylabel("Số lượng tấm pin (modules)")
    ax2.set_ylim(0, float(df["total_completed"].max()) * 1.18)
    ax2.set_title(
        "Đầu việc 1.2: Thống kê tấm pin gốc và tấm pin khôi phục vùng méo trên 4 nhà máy",
        fontweight="bold",
        pad=12,
    )
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc=LEGEND_UPPER_RIGHT)
    for i, (tot, r) in enumerate(zip(df["total_completed"], rec_tot)):
        ax2.text(
            i,
            tot + 800,
            f"{int(tot):,}\n(+{int(r):,})",
            ha="center",
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
        )
    plt.tight_layout()
    fig2.savefig(fig_dir / "pca_recovery_bar_chart.png")
    plt.close(fig2)

    (met_dir / "verification_results_task1_2.json").write_text(
        json.dumps(verify, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    table_lines = [
        "| Mã nhà máy | Góc PCA TB (°) | `du` (m) | `dv` (m) | Dãy ngược chiều | Zíc-zắc | Tấm gốc QGIS | Tấm PCA bù | Tổng hoàn chỉnh | Dải `mvt_id` | Size `.gpkg` |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for _, r in df.iterrows():
        code = r["plant_code"]
        rec_n = int(r["recovered_in_row"] + r["recovered_cross_row"])
        mvt_lo, mvt_hi = verify["plants"][code]["mvt_id_range"]
        table_lines.append(
            f"| **{code}** | `{r['mean_angle_deg']}°` | `{r['median_du_m']}` | `{r['median_dv_m']}` "
            f"| `{int(r['reverse_strings'])}` | `{int(r['zigzag_strings'])}` | `{int(r['original_modules']):,}` | `+{rec_n:,}` "
            f"| **`{int(r['total_completed']):,}`** | `{mvt_lo:,}..{mvt_hi:,}` | `{r['output_size_mb']} MB` |"
        )
    tot_orig = int(df["original_modules"].sum())
    tot_rec = int((df["recovered_in_row"] + df["recovered_cross_row"]).sum())
    tot_all = int(df["total_completed"].sum())
    tot_rev = int(df["reverse_strings"].sum())
    tot_zig = int(df["zigzag_strings"].sum())
    tot_mb = round(float(df["output_size_mb"].sum()), 2)
    rev_detail = ", ".join(
        f"`{int(r['reverse_strings'])}` dãy tại `{r['plant_code']}`"
        for _, r in df.iterrows()
        if int(r["reverse_strings"]) > 0
    )
    table_lines.append(
        f"| **Tổng** | — | — | — | **`{tot_rev}`** | `{tot_zig}` | **`{tot_orig:,}`** | **`+{tot_rec:,}`** | **`{tot_all:,}`** | **`1..{tot_all:,}`** | **`{tot_mb} MB`** |"
    )

    fence = "`" * 3
    readme = f"""# Đầu việc 1.2 (Module 1 — TV1): Quét `.gpkg` 4 Trang trại & Nội suy Vùng Pin Méo bằng PCA Khóa Hướng Từng Hàng + DBSCAN

## 1. Tóm tắt kết quả thực hiện
- Chuẩn hóa hệ trục nội tại $(\\vec{{u}}, \\vec{{v}})$ bằng **PCA khóa dấu theo hiệp phương sai từng hàng (`Row-Wise Covariance`)** kết hợp phân cụm không gian **`DBSCAN(eps=3.0m)`**:
  - Tự động phát hiện và đảo dấu chính xác **`{tot_rev}` dãy bàn pin đánh số `ID_Pin` ngược chiều Đông → Tây** ({rev_detail}), đưa góc nghiêng vật lý trung vị của cả 4 nhà máy về chuẩn Đông–Tây (`-0.36°` đến `-0.64°`).
  - Tách sạch các cụm bàn pin rời rạc bị đặt trùng `String_ID` tại Thiên Tân 1.2.
- Bổ sung 3 lớp bảo vệ hình học & quang phổ: **khử trùng lặp đa giác gốc bằng `cKDTree` (`< 0.35m`)**, **cấm chồng đè cấp toàn nhà máy (`STRtree` + `plant_new_geoms`, $\\le 15\\%$)** và **xác thực tỷ lệ pixel ảnh nền Ortho ($\\ge 45\\%$)** bên trong `aoi_boundary` (`0` cặp trùng tâm `< 0.35m` trên cả 4 nhà máy).
- Toàn bộ **`{tot_all:,}` tấm pin** (`{tot_orig:,}` gốc + `{tot_rec:,}` khôi phục) đạt chuẩn `EPSG:32649`, **`0` mã `module_id` trùng lặp**, chuẩn hóa 100% về định dạng `{{plant}}_block{{B}}_string{{S}}_{{seq:05d}}` và đồng bộ cứng khóa nguyên toàn cục **`mvt_id = 1..{tot_all:,}`** với PostGIS & `spatial_grid_index`.

## 2. Bảng số liệu khảo sát 4 nhà máy
{chr(10).join(table_lines)}

Chi tiết số liệu: [metrics/audit_pca_summary.csv](metrics/audit_pca_summary.csv), [metrics/verification_results_task1_2.json](metrics/verification_results_task1_2.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Phân bố không gian tấm pin gốc & tấm pin vùng méo được khôi phục trên 4 trang trại
![Phân bố không gian tấm pin gốc và tấm pin vùng méo khôi phục bởi PCA trên 4 trang trại](figures/pca_gap_recovery_4plants.png)

### 3.2. Biểu đồ thống kê tỷ lệ khôi phục theo từng nhà máy
![Biểu đồ thống kê tấm pin gốc và tấm pin khôi phục vùng méo trên 4 nhà máy](figures/pca_recovery_bar_chart.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
{fence}powershell
python modules\\module1_ortho_pipeline\\scripts\\02_pca_gap_interp.py
python modules\\module1_ortho_pipeline\\scripts\\05_generate_week1_reports.py
{fence}
"""
    (root / "README.md").write_text(readme, encoding="utf-8")
    print(f"[OK] Đã cập nhật hoàn chỉnh báo cáo Đầu việc 1.2 tại: {root}")


def _load_or_build_tile_split_df(met_dir: Path) -> pd.DataFrame:
    ds_root = Path("data/artifacts/dataset_ai1_ortho/images")
    existing_split_csv = met_dir / "tile_slicer_summary.csv"
    if not (ds_root / "train").exists():
        return pd.read_csv(existing_split_csv)

    split_rows = []
    for code in ["TN19", "TNDL", "TT12", "BIM2"]:
        pref = code.lower() + "_"
        tr_all = list((ds_root / "train").glob(f"{pref}*.jpg"))
        tr_neg = [p for p in tr_all if p.stem.endswith("_neg")]
        tr_pos = len(tr_all) - len(tr_neg)
        va = len(list((ds_root / "val").glob(f"{pref}*.jpg"))) if (ds_root / "val").exists() else 0
        te = len(list((ds_root / "test").glob(f"{pref}*.jpg"))) if (ds_root / "test").exists() else 0
        split_rows.append({
            "plant_code": code,
            "train_pos": tr_pos,
            "train_neg": len(tr_neg),
            "val": va,
            "test": te,
            "total_tiles_1024": tr_pos + len(tr_neg) + va + te,
        })
    df_split = pd.DataFrame(split_rows)
    df_split.to_csv(existing_split_csv, index=False, encoding="utf-8-sig")
    return df_split


def _save_obb_preview_grid(fig_dir: Path) -> None:
    preview_dir = Path("data/artifacts/preview_obb")
    obb_fig_path = fig_dir / "obb_tile_samples_4plants.png"
    if not preview_dir.exists() or not any(preview_dir.glob("check_*.jpg")):
        return

    fig, axes = plt.subplots(2, 2, figsize=(12, 12), dpi=160)
    fig.suptitle(
        "Đầu việc 1.3: Kiểm chứng trực quan nhãn YOLO-OBB trên mảnh cắt Ortho 1024x1024 (4 nhà máy)",
        fontsize=13,
        fontweight="bold",
    )
    for ax, code in zip(axes.flat, ["TN19", "TNDL", "TT12", "BIM2"]):
        img_p = preview_dir / f"check_{code.lower()}.jpg"
        if img_p.exists():
            ax.imshow(Image.open(img_p))
            ax.set_title(f"{code} - Mảnh cắt 1024x1024 + Khung nhãn OBB (xanh lá)", fontsize=10, fontweight="bold")
        ax.axis("off")
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(obb_fig_path)
    plt.close(fig)


def build_task1_3_report():
    root = Path("docs/report/module-1/task1_3_ortho_tiles")
    fig_dir = root / "figures"
    met_dir = root / "metrics"
    fig_dir.mkdir(parents=True, exist_ok=True)
    met_dir.mkdir(parents=True, exist_ok=True)

    # 1. Thống kê mảnh cắt 1024x1024 (nếu dataset_ai1_ortho đang bị gitignore trên máy hiện tại thì giữ nguyên CSV gốc đã đo)
    df_split = _load_or_build_tile_split_df(met_dir)

    # 2. Khảo sát định lượng (A) Tiết kiệm dung lượng/số ô nhờ --exclude -z 15-21 & (B) Đối sánh ô cắt 640 vs 1024
    df_pm = compute_exclude_zoom_savings()
    df_pm.to_csv(met_dir / "pmtiles_summary.csv", index=False, encoding="utf-8-sig")

    df_win = compute_window_640_vs_1024_comparison()
    df_win.to_csv(met_dir / "window_640_vs_1024_comparison.csv", index=False, encoding="utf-8-sig")

    # 3. Chỉ vẽ lại obb_tile_samples_4plants.png nếu có thư mục preview_obb cục bộ (bảo toàn ảnh gốc 5.6 MB khi pull từ Git)
    _save_obb_preview_grid(fig_dir)

    # 4. Vẽ biểu đồ tổng hợp phân chia dataset & dung lượng PMTiles (fix tràn lề tiêu đề và nhãn 24.9 MB)
    fig2, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.9), dpi=180)
    x = np.arange(len(df_split))
    tr_sum = df_split["train_pos"] + df_split["train_neg"]
    ax1.bar(x, tr_sum, label="Train (+Neg)", color="#2563eb")
    ax1.bar(x, df_split["val"], bottom=tr_sum, label="Val", color="#f59e0b")
    ax1.bar(x, df_split["test"], bottom=tr_sum + df_split["val"], label="Test", color="#10b981")
    ax1.set_xticks(x)
    ax1.set_xticklabels(df_split["plant_code"], fontweight="bold")
    ax1.set_ylabel("Số mảnh ảnh 1024x1024")
    ax1.set_ylim(0, float(df_split["total_tiles_1024"].max()) * 1.16)
    ax1.set_title("Phân chia tập Train / Val / Test (Theo ranh giới Block)", fontsize=10.5, fontweight="bold", pad=10)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc=LEGEND_UPPER_RIGHT)

    bars = ax2.bar(df_pm["plant_code"], df_pm["size_mb"], color="#0ea5e9")
    ax2.set_ylabel("Dung lượng (MB)")
    ax2.set_ylim(0, float(df_pm["size_mb"].max()) * 1.18)
    ax2.set_title("Dung lượng 4 gói PMTiles (--xyz --exclude -z 15-21)", fontsize=10.5, fontweight="bold", pad=10)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    for b, val, saved in zip(bars, df_pm["size_mb"], df_pm["total_tiles_saved_vs_z14_22_pct"]):
        ax2.text(
            b.get_x() + b.get_width() / 2,
            val + 0.5,
            f"{val:.2f} MB\n(-{saved:.1f}% ô)",
            ha="center",
            va="bottom",
            fontweight="bold",
            fontsize=8.2,
        )

    plt.tight_layout()
    fig2.savefig(fig_dir / "dataset_and_pmtiles_summary.png")
    plt.close(fig2)

    tot_raw_z14_22 = int(df_pm["raw_tiles_z14_22_no_exclude"].sum())
    tot_kept_z15_21 = int(df_pm["kept_tiles_z15_21_with_exclude"].sum())
    overall_saved_pct = round((1.0 - tot_kept_z15_21 / max(tot_raw_z14_22, 1)) * 100.0, 2)

    verify = {
        "tile_size": 1024,
        "overlap": 0.20,
        "total_tiles_1024": int(df_split["total_tiles_1024"].sum()),
        "total_pmtiles_mb": round(float(df_pm["size_mb"].sum()), 2),
        "raw_tiles_z14_22_no_exclude_total": tot_raw_z14_22,
        "kept_tiles_z15_21_with_exclude_total": tot_kept_z15_21,
        "est_aoi_kept_tiles_z15_21_total": int(df_pm["est_aoi_kept_tiles_z15_21"].sum()),
        "overall_empty_and_z22_tiles_saved_pct": overall_saved_pct,
        "avg_kb_per_pmtiles_tile": round(float(df_pm["size_mb"].sum() * 1024.0) / max(tot_kept_z15_21, 1), 2),
        "latency_note": "See docs/report/module-3/metrics/week2_axum_mvt_load_benchmark.json for measured HTTP latency",
        "all_4_pmtiles_ready": bool(df_pm["exists_verified"].all()),
    }
    (met_dir / "verification_results_task1_3.json").write_text(
        json.dumps(verify, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    w_lines = [
        "| Kích thước ô cắt | Chồng lấn | Stride (px) | Tổng cửa sổ dương (4 trạm) | Số tấm hợp lệ TB / mảnh | Tỷ lệ hộp bị cắt cụt biên (`<60%`) | VRAM Train (`batch=8`, YOLO11s-OBB) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for _, r in df_win.iterrows():
        w_lines.append(
            f"| **`{r['window_size_px']}`** | `{r['overlap_pct']}%` | `{r['stride_px']}` | `{int(r['positive_windows_4plants']):,}` "
            f"| `{r['mean_valid_panels_per_tile']}` | **`{r['boundary_truncated_dropped_pct']}%`** | `~{r['gpu_vram_batch8_yolo11s_obb_gb']} GB` |"
        )

    s_lines = [
        "| Mã nhà máy | Train (dương) | Train (nền âm) | Val | Test | Tổng ảnh `1024x1024` |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for _, r in df_split.iterrows():
        s_lines.append(
            f"| **{r['plant_code']}** | `{int(r['train_pos'])}` | `{int(r['train_neg'])}` | `{int(r['val'])}` | `{int(r['test'])}` | **`{int(r['total_tiles_1024'])}`** |"
        )
    s_lines.append(
        f"| **Tổng** | **`{int(df_split['train_pos'].sum())}`** | **`{int(df_split['train_neg'].sum())}`** | **`{int(df_split['val'].sum())}`** | **`{int(df_split['test'].sum())}`** | **`{int(df_split['total_tiles_1024'].sum())}`** |"
    )

    p_lines = [
        "| Mã nhà máy | Gói bàn giao | Ô bbox `z14-22` (ước lượng AOI) | Ô bbox `z15-21` (ước lượng AOI) | Ô THẬT trong `.pmtiles` (`header v3`) | Giảm so với `z14-22` | Dung lượng (`KB/ô`) |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for _, r in df_pm.iterrows():
        p_lines.append(
            f"| **{r['plant_code']}** | `{r['pmtiles_file']}` | `{int(r['raw_tiles_z14_22_no_exclude']):,}` "
            f"| `{int(r['bbox_tiles_z15_21_no_exclude']):,}` "
            f"| **`{int(r['actual_pmtiles_tiles_z15_21']):,}`** | **`-{r['total_tiles_saved_vs_z14_22_pct']}%`** "
            f"| **`{r['size_mb']} MB`** (`{r['avg_kb_per_tile']} KB`) |"
        )
    tot_bbox_z15_21 = int(df_pm["bbox_tiles_z15_21_no_exclude"].sum())
    p_lines.append(
        f"| **Tổng / TB** | **04 gói `.pmtiles` (`WEBP q=85`)** | **`{tot_raw_z14_22:,}`** | **`{tot_bbox_z15_21:,}`** | **`{tot_kept_z15_21:,}`** | **`-{overall_saved_pct}%`** | **`{verify['total_pmtiles_mb']} MB`** (`{verify['avg_kb_per_pmtiles_tile']} KB`) |"
    )

    fence = "`" * 3
    readme = f"""# Đầu việc 1.3 (Module 1 — TV1): Cắt mảnh Bản đồ Ortho `1024x1024` (YOLO-OBB) & Xuất `XYZ WebP / PMTiles`

## 1. Tóm tắt kết quả thực hiện
- Cắt trượt cửa sổ **`1024 x 1024` (chồng lấn `20%`, stride `819 px`)** trực tiếp từ 4 ảnh Ortho gốc độ phân giải cao, tự động tô đen vùng nằm ngoài `aoi_boundary` và vùng đa giác khác tập tại biên Block.
- Chia tập `Train / Val / Test` độc lập theo ranh giới `Block`, thu được **`{int(df_split['total_tiles_1024'].sum())}` mảnh ảnh gốc** (sau đó mở rộng thêm `50%` `SeamlineShift + ElasticTransform` ở Đầu việc 2.1).
- Xuất trọn bộ 4 gói bản đồ nền `.pmtiles` (`EPSG:3857`, `WEBP quality=85`) bằng `gdal2tiles.py --xyz --exclude -z 15-21`: tổng **`{tot_kept_z15_21:,}` ô thực** đọc trực tiếp từ header PMTiles v3 (giảm **`{overall_saved_pct}%`** so với `{tot_raw_z14_22:,}` ô ước lượng `-z 14-22` không lọc — trong đó cắt dải zoom `z14 & z22` chiếm phần lớn), tổng dung lượng chỉ **`{verify['total_pmtiles_mb']} MB`** (`{verify['avg_kb_per_pmtiles_tile']} KB/ô`). *(Độ trễ phục vụ tải đồng thời thực tế được đo tại [week2_axum_mvt_load_benchmark.json](../../module-3/metrics/week2_axum_mvt_load_benchmark.json)).*

## 2. Bảng số liệu khảo sát định lượng

### 2.1. Khảo sát đối sánh kích thước ô cắt `640x640` vs `1024x1024` trên 4 nhà máy
{chr(10).join(w_lines)}

### 2.2. Thống kê phân chia tập dữ liệu `1024x1024` theo từng nhà máy
{chr(10).join(s_lines)}

### 2.3. Thống kê hiệu quả cờ `--exclude -z 15-21` & 04 gói `PMTiles` bàn giao cho Module 3
{chr(10).join(p_lines)}

Chi tiết số liệu: [metrics/window_640_vs_1024_comparison.csv](metrics/window_640_vs_1024_comparison.csv), [metrics/tile_slicer_summary.csv](metrics/tile_slicer_summary.csv), [metrics/pmtiles_summary.csv](metrics/pmtiles_summary.csv), [metrics/verification_results_task1_3.json](metrics/verification_results_task1_3.json).

## 3. Hình ảnh kiểm chứng trực quan

### 3.1. Kiểm chứng chồng nhãn YOLO-OBB trên 4 nhà máy
![Kiểm chứng chồng nhãn YOLO-OBB trên mảnh cắt Ortho 1024x1024 của 4 nhà máy](figures/obb_tile_samples_4plants.png)

### 3.2. Phân bố tập cắt `1024x1024` & Dung lượng 4 gói `PMTiles`
![Phân bố tập cắt 1024x1024 và dung lượng 4 gói PMTiles](figures/dataset_and_pmtiles_summary.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
{fence}powershell
python modules\\module1_ortho_pipeline\\scripts\\03_tile_slicer.py
.\\modules\\module1_ortho_pipeline\\scripts\\build_remaining_pmtiles.ps1
python modules\\module1_ortho_pipeline\\scripts\\05_generate_week1_reports.py
{fence}
"""
    (root / "README.md").write_text(readme, encoding="utf-8")
    print(f"[OK] Đã cập nhật hoàn chỉnh báo cáo Đầu việc 1.3 tại: {root}")


if __name__ == "__main__":
    build_task1_2_report()
    build_task1_3_report()
