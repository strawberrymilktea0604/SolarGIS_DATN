from pathlib import Path
import time
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.strtree import STRtree

PRED_DIR = Path("data/artifacts/ai1_predictions")
GPKG_DIR = Path("data/gpkg")
PLANTS = [
    ("TN19", "tn19_ai1_preds.gpkg", "thuannam19_completed.gpkg"),
    ("TNDL", "tndl_ai1_preds.gpkg", "thuannamduclong_completed.gpkg"),
    ("TT12", "tt12_ai1_preds.gpkg", "thientan_completed.gpkg"),
    ("BIM2", "bim2_ai1_preds.gpkg", "BIM2_completed.gpkg"),
]

IOU_THRES = 0.45
IOS_THRES = 0.50


def _suppress_overlapping(
    idx: int,
    g_i,
    a_i: float,
    polys: list,
    areas: np.ndarray,
    tree: STRtree,
    suppressed: np.ndarray,
) -> None:
    for cand in tree.query(g_i):
        j = int(cand)
        if j == idx or suppressed[j]:
            continue
        inter = g_i.intersection(polys[j]).area
        if inter <= 0.0:
            continue
        a_j = areas[j]
        union = a_i + a_j - inter
        iou = inter / union if union > 0.0 else 0.0
        min_a = min(a_i, a_j)
        ios = inter / min_a if min_a > 0.0 else 0.0
        if iou >= IOU_THRES or ios >= IOS_THRES:
            suppressed[j] = True


def filter_ios_nms(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if gdf.empty:
        return gdf
    conf_col = "conf" if "conf" in gdf.columns else "confidence"
    polys = list(gdf.geometry.values)
    confs = gdf[conf_col].astype(float).values
    areas = np.array([p.area for p in polys], dtype=np.float64)
    median_area = float(np.median(areas)) if len(areas) > 0 else 1.0

    # Ưu tiên tấm nguyên vẹn (diện tích ~ median_area) hơn mảnh cắt nửa ở mép tile
    scores = np.array(
        [c * min(1.0, a / max(median_area, 1e-6)) for c, a in zip(confs, areas)],
        dtype=np.float64,
    )
    order = np.argsort(-scores)
    tree = STRtree(polys)
    suppressed = np.zeros(len(polys), dtype=bool)
    keep = []

    for idx in order:
        if suppressed[idx]:
            continue
        keep.append(int(idx))
        _suppress_overlapping(int(idx), polys[idx], areas[idx], polys, areas, tree, suppressed)

    return gdf.iloc[keep].reset_index(drop=True)


def main():
    rows = []
    for code, pred_name, gt_name in PLANTS:
        pred_path = PRED_DIR / pred_name
        gt_path = GPKG_DIR / gt_name
        if not pred_path.exists():
            print(f"[SKIP] Không thấy {pred_path}")
            continue

        t0 = time.perf_counter()
        gdf_raw = gpd.read_file(pred_path)
        gdf_clean = filter_ios_nms(gdf_raw)
        gdf_clean.to_file(pred_path, driver="GPKG")

        aoi = gpd.read_file(gt_path, layer="aoi_boundary").union_all()
        gt_count = len(gpd.read_file(gt_path, layer="modules"))
        inside_count = int(gdf_clean.centroid.within(aoi).sum())
        outside_count = len(gdf_clean) - inside_count
        removed = len(gdf_raw) - len(gdf_clean)
        dt = time.perf_counter() - t0

        rows.append(
            {
                "plant": code,
                "before_ios": len(gdf_raw),
                "removed_edge": removed,
                "after_ios_total": len(gdf_clean),
                "inside_aoi": inside_count,
                "outside_aoi": outside_count,
                "gt_completed": gt_count,
                "inside_vs_gt_pct": round(100.0 * inside_count / gt_count, 2),
                "time_s": round(dt, 2),
            }
        )
        print(
            f"[{code}] Trước: {len(gdf_raw):,} | Loại mép: {removed:,} | "
            f"Sau lọc: {len(gdf_clean):,} (Trong AOI: {inside_count:,} / GT: {gt_count:,} = {100.0*inside_count/gt_count:.2f}% | Ngoài AOI: {outside_count:,}) [{dt:.2f}s]"
        )

    df = pd.DataFrame(rows)
    out_csv = PRED_DIR / "ai1_4plants_summary.csv"
    df.to_csv(out_csv, index=False)
    print(f"\n[OK] Đã lưu bảng tổng hợp tại: {out_csv}")


if __name__ == "__main__":
    main()