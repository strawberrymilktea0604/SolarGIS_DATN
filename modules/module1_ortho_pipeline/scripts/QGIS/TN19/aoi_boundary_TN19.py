import os
import sys
import geopandas as gpd
import pandas as pd
from shapely.geometry import box

# Nhận đường dẫn file từ tham số dòng lệnh, mặc định tìm thientan_completed.gpkg
INPUT_GPKG = sys.argv[1] if len(sys.argv) > 1 else "data/gpkg/thientan_completed.gpkg"
OUTPUT_QC_GPKG = os.path.splitext(INPUT_GPKG)[0] + "_recovered_qc.gpkg"
TOP_N = 20


def find_col(columns, candidates):
    lower_map = {c.lower(): c for c in columns}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    return None


def main():
    if not os.path.exists(INPUT_GPKG):
        print(f"[LỖI] Không thấy file: {INPUT_GPKG}")
        print("Cách chạy: python modules/module1_ortho_pipeline/scripts/qc_check_tt12.py <duong_dan_toi_thientan_completed.gpkg>")
        sys.exit(1)

    # 1. Đọc đúng lớp 'modules' (bỏ qua 'aoi_boundary')
    gdf = gpd.read_file(INPUT_GPKG, layer="modules")
    print(f"[INFO] Đọc {len(gdf):,} tấm pin từ '{INPUT_GPKG}' (layer='modules')")
    print(f"[INFO] Danh sách cột: {list(gdf.columns)}")

    # 2. Lọc đúng các tấm pin do 02_pca_gap_interp.py nội suy bù thêm
    rec_col = find_col(
        gdf.columns,
        ["is_distorted_recovered", "panel_type", "is_recovered", "is_interpolated", "source"],
    )
    if rec_col is None:
        print("[LỖI] Không thấy cột đánh dấu tấm bù! Hãy xem lại danh sách cột in ở trên.")
        sys.exit(1)

    s = gdf[rec_col]
    if s.dtype == bool:
        rec_mask = s.fillna(False)
    elif [invalid URL]_numeric_dtype(s):
        rec_mask = s.fillna(0) != 0
    else:
        rec_mask = s.astype(str).str.lower().isin(
            ["true", "1", "distorted_seamline", "recovered", "interpolated", "in_row", "cross_row"]
        )

    rec_gdf = gdf[rec_mask].copy()
    orig_count = len(gdf) - len(rec_gdf)
    print(f"[THỐNG KÊ] Gốc: {orig_count:,} | Nội suy bù: {len(rec_gdf):,} ({len(rec_gdf)/max(orig_count,1)*100:.2f}%)")

    # 3. Thống kê Top 20 String có số tấm bù nhiều nhất
    block_col = find_col(gdf.columns, ["Block", "block_code", "block_id"])
    string_col = find_col(gdf.columns, ["String_ID", "string_code", "string_id"])
    group_cols = [c for c in [block_col, string_col] if c is not None]

    total_s = gdf.groupby(group_cols, dropna=False).size().rename("total")
    rec_s = rec_gdf.groupby(group_cols, dropna=False).size().rename("recovered")
    summary = pd.concat([total_s, rec_s], axis=1).fillna(0)
    summary["recovered"] = summary["recovered"].astype(int)
    summary["orig"] = (summary["total"] - summary["recovered"]).astype(int)
    summary["pct_added"] = (summary["recovered"] / summary["orig"].clip(lower=1) * 100).round(1)

    top_df = summary.sort_values("recovered", ascending=False).head(TOP_N)
    print(f"\n=== TOP {TOP_N} STRING CÓ SỐ TẤM BÙ CAO NHẤT (THIÊN TÂN 1.2) ===")
    print(top_df.to_string())

    # 4. Tạo lớp khung bao (BBox) của Top 20 String để Zoom thẳng trên QGIS
    bbox_rows = []
    for idx_vals, row in top_df.iterrows():
        if not isinstance(idx_vals, tuple):
            idx_vals = (idx_vals,)
        cond = pd.Series(True, index=rec_gdf.index)
        label = []
        for col, val in zip(group_cols, idx_vals):
            cond &= rec_gdf[col].eq(val)
            label.append(f"{col}={val}")
        sub = rec_gdf[cond]
        if len(sub) > 0:
            minx, miny, maxx, maxy = [invalid URL]_bounds
            bbox_rows.append({
                "string_label": " | ".join(label),
                "orig": int(row["orig"]),
                "recovered": int(row["recovered"]),
                "pct_added": float(row["pct_added"]),
                "geometry": box(minx - 2.0, miny - 2.0, maxx + 2.0, maxy + 2.0),
            })

    bbox_gdf = gpd.GeoDataFrame(bbox_rows, crs=[invalid URL])

    # 5. Xuất ra file GeoPackage riêng chỉ gồm 2 lớp kiểm tra
    if os.path.exists(OUTPUT_QC_GPKG):
        os.remove(OUTPUT_QC_GPKG)
    rec_gdf.to_file(OUTPUT_QC_GPKG, layer="recovered_modules", driver="GPKG")
    bbox_gdf.to_file(OUTPUT_QC_GPKG, layer="top_suspect_strings_bbox", driver="GPKG")
    print(f"\n[OK] Đã xuất file kiểm tra QGIS tại: {OUTPUT_QC_GPKG}")


if __name__ == "__main__":
    main()