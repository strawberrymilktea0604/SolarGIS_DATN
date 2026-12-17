import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import torch
from rasterio.windows import Window, transform as win_transform
from scipy.spatial import cKDTree
from shapely.geometry import Polygon
from shapely.strtree import STRtree
from tqdm import tqdm
from ultralytics import YOLO

TILE_SIZE = 1024
OVERLAP = 0.20
STRIDE = int(TILE_SIZE * (1.0 - OVERLAP))  # 819 px
CONF_THRES = 0.35
ROT_NMS_IOU = 0.45 # Ngưỡng Skew-IoU khử hộp trùng ở vùng biên chồng lấn 20%
ROT_NMS_IOS = 0.50 # Ngưỡng IoS (Intersection over Smaller) khử mảnh cắt nửa ở mép ô trượt

WEIGHTS_CANDIDATES = [
    Path("data/artifacts/weights/module1/ai1_ortho_obb_best.pt"),
    Path("data/artifacts/ai1_ortho_obb_best.pt"),
]
WEIGHTS_PATH = next((p for p in WEIGHTS_CANDIDATES if p.exists()), WEIGHTS_CANDIDATES[0])
OUT_DIR = Path("data/artifacts/ai1_predictions")
GPKG_DIR = Path("data/gpkg")

ORTHO_PLANTS = {
    "TN19": "data/raw/TN19_SonarPanel.tif",
    "TNDL": "data/raw/TNDL_SonarPanelOrthoGeoTIFF.tif",
    "TT12": "data/raw/TT12_SonarPanelOrthoGeoTIFF.tif",
    "BIM2": "data/raw/BIM2_SonarPanelOrthoGeoTIFF.tif",
}

GPKG_FILES = {
    "TN19": "thuannam19_completed.gpkg",
    "TNDL": "thuannamduclong_completed.gpkg",
    "TT12": "thientan_completed.gpkg",
    "BIM2": "BIM2_completed.gpkg",
}


from spatial_grid_index.geometry_utils import rotational_nms_polygons as _shared_rotational_nms


def rotational_nms_polygons(
    polys: list[Polygon],
    scores: list[float],
    iou_thres: float = ROT_NMS_IOU,
    ios_thres: float = ROT_NMS_IOS,
    area_weight: bool = True,
) -> list[int]:
    return _shared_rotational_nms(polys, scores, iou_thres=iou_thres, ios_thres=ios_thres, area_weight=area_weight)


def _collect_tile_polygons(
    xyxyxyxy: np.ndarray,
    confs: np.ndarray,
    w_tf,
    raw_polys: list[Polygon],
    raw_scores: list[float],
) -> None:
    for pts_px, conf in zip(xyxyxyxy, confs):
        utm_pts = [w_tf * (float(px), float(py)) for px, py in pts_px]
        poly = Polygon(utm_pts)
        if poly.is_valid and poly.area > 0.3:
            raw_polys.append(poly)
            raw_scores.append(float(conf))


def _infer_plant_windows(model: YOLO, plant_code: str, tif_path: Path, device: str):
    raw_polys: list[Polygon] = []
    raw_scores: list[float] = []
    valid_tiles = 0

    with rasterio.open(tif_path) as src:
        crs = src.crs
        windows = [
            Window(c, r, TILE_SIZE, TILE_SIZE)
            for r in range(0, src.height, STRIDE)
            for c in range(0, src.width, STRIDE)
        ]

        for win in tqdm(windows, desc=f"AI 1 Sliding Inference [{plant_code}]"):
            arr = src.read([1, 2, 3], window=win, boundless=True, fill_value=0)
            rgb = np.transpose(arr, (1, 2, 0))  # (H, W, 3)

            # Bỏ nhanh ô viền đen/trắng rỗng
            non_empty = ((rgb.sum(axis=2) > 15) & (rgb.sum(axis=2) < 755)).mean()
            if non_empty < 0.08:
                continue

            valid_tiles += 1
            # Ultralytics nhận BGR khi truyền numpy array
            bgr = rgb[:, :, ::-1]
            res = model.predict(
                bgr,
                imgsz=TILE_SIZE,
                conf=CONF_THRES,
                max_det=600,
                device=device,
                verbose=False,
            )[0]

            if res.obb is None or len(res.obb) == 0:
                continue

            w_tf = win_transform(win, src.transform)
            _collect_tile_polygons(
                res.obb.xyxyxyxy.cpu().numpy(),
                res.obb.conf.cpu().numpy(),
                w_tf,
                raw_polys,
                raw_scores,
            )

    return crs, valid_tiles, raw_polys, raw_scores


def _best_iou_for_gt(g: Polygon, kept_polys: list[Polygon], ptree: STRtree) -> float:
    ga = g.area
    best_iou = 0.0
    for j in ptree.query(g, predicate="intersects"):
        inter = g.intersection(kept_polys[int(j)]).area
        if inter > 0.0:
            u = ga + kept_polys[int(j)].area - inter
            iou = inter / max(u, 1e-9)
            if iou > best_iou:
                best_iou = iou
    return best_iou


def _evaluate_predictions_against_gt(
    gt_path: Path,
    gdf_out: gpd.GeoDataFrame,
    kept_polys: list[Polygon],
) -> dict:
    if not gt_path.exists() or len(gdf_out) == 0:
        return {
            "inside_count": 0,
            "outside_count": len(gdf_out),
            "gt_count": 0,
            "inside_vs_gt_pct": 0.0,
            "gt_matched_r0524": 0,
            "gt_recall_r0524_pct": 0.0,
            "gt_matched_iou50": 0,
            "gt_recall_iou50_pct": 0.0,
        }

    aoi = gpd.read_file(gt_path, layer="aoi_boundary").union_all()
    gdf_gt = gpd.read_file(gt_path, layer="modules")
    gt_count = len(gdf_gt)
    inside_count = int(gdf_out.geometry.centroid.within(aoi).sum())
    outside_count = len(gdf_out) - inside_count
    inside_vs_gt_pct = round(100.0 * inside_count / max(gt_count, 1), 2)

    pred_pts = np.column_stack([gdf_out["Tam_X"].values, gdf_out["Tam_Y"].values])
    gt_pts = np.column_stack([gdf_gt.geometry.centroid.x.values, gdf_gt.geometry.centroid.y.values])
    dists, _ = cKDTree(pred_pts).query(gt_pts, k=1)
    gt_matched_r0524 = int((dists <= 0.524).sum())
    gt_recall_r0524_pct = round(100.0 * gt_matched_r0524 / max(gt_count, 1), 2)

    ptree = STRtree(kept_polys)
    gt_matched_iou50 = sum(1 for g in gdf_gt.geometry.values if _best_iou_for_gt(g, kept_polys, ptree) >= 0.50)
    gt_recall_iou50_pct = round(100.0 * gt_matched_iou50 / max(gt_count, 1), 2)

    return {
        "inside_count": inside_count,
        "outside_count": outside_count,
        "gt_count": gt_count,
        "inside_vs_gt_pct": inside_vs_gt_pct,
        "gt_matched_r0524": gt_matched_r0524,
        "gt_recall_r0524_pct": gt_recall_r0524_pct,
        "gt_matched_iou50": gt_matched_iou50,
        "gt_recall_iou50_pct": gt_recall_iou50_pct,
    }


def run_sliding_window_for_plant(model: YOLO, plant_code: str, tif_path: Path, device: str):
    if not tif_path.exists():
        print(f"[SKIP] Không tìm thấy {tif_path}")
        return None

    t0 = time.perf_counter()
    crs, valid_tiles, raw_polys, raw_scores = _infer_plant_windows(model, plant_code, tif_path, device)
    t_infer = time.perf_counter() - t0

    keep_iou_only = rotational_nms_polygons(
        raw_polys, raw_scores, iou_thres=ROT_NMS_IOU, ios_thres=2.0, area_weight=False
    )
    t_nms0 = time.perf_counter()
    keep_idxs = rotational_nms_polygons(
        raw_polys, raw_scores, iou_thres=ROT_NMS_IOU, ios_thres=ROT_NMS_IOS, area_weight=True
    )
    t_nms = time.perf_counter() - t_nms0

    before_ios = len(keep_iou_only)
    after_ios_total = len(keep_idxs)
    removed_edge = max(0, before_ios - after_ios_total)

    kept_polys: list[Polygon] = []
    kept_records = []
    for k_i, idx in enumerate(keep_idxs):
        p = raw_polys[idx]
        kept_polys.append(p)
        c = p.centroid
        kept_records.append({
            "pred_id": f"{plant_code.lower()}_ai1_{k_i + 1:06d}",
            "plant_code": plant_code,
            "confidence": round(raw_scores[idx], 4),
            "area_m2": round(p.area, 3),
            "Tam_X": float(c.x),
            "Tam_Y": float(c.y),
            "geometry": p,
        })

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_gpkg = OUT_DIR / f"{plant_code.lower()}_ai1_preds.gpkg"
    if out_gpkg.exists():
        out_gpkg.unlink()

    gdf_out = gpd.GeoDataFrame(kept_records, geometry="geometry", crs=crs)
    gdf_out.to_file(out_gpkg, layer="ai1_predictions", driver="GPKG")

    gt_path = GPKG_DIR / GPKG_FILES[plant_code]
    ev = _evaluate_predictions_against_gt(gt_path, gdf_out, kept_polys)

    print(
        f"  => [{plant_code}] Ô quét: {valid_tiles} | Thô: {len(raw_polys):,} "
        f"| Trước IoS: {before_ios:,} (-{removed_edge:,} mép) | Sau NMS IoU/IoS: {len(kept_records):,} "
        f"| Trong AOI: {ev['inside_count']:,}/{ev['gt_count']:,} ({ev['inside_vs_gt_pct']:.2f}%) "
        f"| Khớp tâm<=0.524m: {ev['gt_matched_r0524']:,} ({ev['gt_recall_r0524_pct']:.2f}%) "
        f"| Khớp IoU>=0.5: {ev['gt_matched_iou50']:,} ({ev['gt_recall_iou50_pct']:.2f}%) "
        f"| Ngoài AOI: {ev['outside_count']:,} "
        f"| Infer: {t_infer:.1f}s | NMS: {t_nms:.2f}s -> {out_gpkg}"
    )
    return {
        "plant": plant_code,
        "valid_tiles": valid_tiles,
        "raw_detections": len(raw_polys),
        "before_ios": before_ios,
        "removed_edge": removed_edge,
        "after_ios_total": len(kept_records),
        "inside_aoi": ev["inside_count"],
        "outside_aoi": ev["outside_count"],
        "gt_completed": ev["gt_count"],
        "inside_vs_gt_pct": ev["inside_vs_gt_pct"],
        "gt_matched_r0524": ev["gt_matched_r0524"],
        "gt_recall_r0524_pct": ev["gt_recall_r0524_pct"],
        "gt_matched_iou50": ev["gt_matched_iou50"],
        "gt_recall_iou50_pct": ev["gt_recall_iou50_pct"],
        "infer_sec": round(t_infer, 2),
        "nms_sec": round(t_nms, 2),
        "time_s": round(t_infer + t_nms, 2),
    }


def main():
    assert WEIGHTS_PATH.exists(), f"Chưa thấy trọng số {WEIGHTS_PATH}. Hãy tải từ Drive về data/artifacts/!"
    device = "0" if torch.cuda.is_available() else "cpu"
    print(f"Đang nạp mô hình AI 1 ({WEIGHTS_PATH.name}) trên thiết bị: {device}")
    model = YOLO(str(WEIGHTS_PATH))

    rows = []
    for code, tif_str in ORTHO_PLANTS.items():
        res = run_sliding_window_for_plant(model, code, Path(tif_str), device=device)
        if res is not None:
            rows.append(res)

    if rows:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        out_csv = OUT_DIR / "ai1_4plants_summary.csv"
        pd.DataFrame(rows).to_csv(out_csv, index=False)
        print(f"\n[OK] Đã lưu bảng tổng hợp suy luận 4 nhà máy V3 tại: {out_csv}")


if __name__ == "__main__":
    main()