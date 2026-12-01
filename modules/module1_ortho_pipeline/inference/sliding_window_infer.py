import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import torch
from rasterio.windows import Window, transform as win_transform
from shapely.geometry import Polygon
from shapely.strtree import STRtree
from tqdm import tqdm
from ultralytics import YOLO

TILE_SIZE = 1024
OVERLAP = 0.20
STRIDE = int(TILE_SIZE * (1.0 - OVERLAP))  # 819 px
CONF_THRES = 0.35
ROT_NMS_IOU = 0.45 # Ngưỡng Skew-IoU khử hộp trùng ở vùng biên chồng lấn 20%
ROT_NMS_IOS = 0.50 # # Ngưỡng IoS (Intersection over Smaller) khử mảnh cắt nửa ở mép ô trượt

WEIGHTS_PATH = Path("data/artifacts/ai1_ortho_obb_best.pt")
OUT_DIR = Path("data/artifacts/ai1_predictions")

ORTHO_PLANTS = {
    "TN19": "data/raw/TN19_SonarPanel.tif",
    "TNDL": "data/raw/TNDL_SonarPanelOrthoGeoTIFF.tif",
    "TT12": "data/raw/TT12_SonarPanelOrthoGeoTIFF.tif",
    "BIM2": "data/raw/BIM2_SonarPanelOrthoGeoTIFF.tif",
}


def rotational_nms_polygons(
    polys: list[Polygon],
    scores: list[float],
    iou_thres: float = ROT_NMS_IOU,
    ios_thres: float = ROT_NMS_IOS,
) -> list[int]:
    """Global Rotational NMS dùng STRtree (O(M log M)) kết hợp IoU và IoS khử mảnh cắt mép."""
    if not polys:
        return []

    areas = np.array([p.area for p in polys], dtype=np.float64)
    median_area = float(np.median(areas))
    # Ưu tiên giữ tấm pin nguyên vẹn (diện tích ~ median_area) hơn mảnh cắt nửa ở mép tile
    rank_scores = np.array(scores, dtype=np.float64) * np.minimum(1.0, areas / max(median_area, 1e-6))
    order = np.argsort(rank_scores)[::-1]
    tree = STRtree(polys)

    suppressed = np.zeros(len(polys), dtype=bool)
    keep: list[int] = []

    for idx in order:
        if suppressed[idx]:
            continue
        keep.append(int(idx))
        p_i = polys[idx]
        a_i = areas[idx]

        # Chỉ kiểm tra các đa giác thực sự giao nhau nhờ STRtree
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

    return keep


def run_sliding_window_for_plant(model: YOLO, plant_code: str, tif_path: Path, device: str):
    if not tif_path.exists():
        print(f"[SKIP] Không tìm thấy {tif_path}")
        return None

    t0 = time.perf_counter()
    raw_polys: list[Polygon] = []
    raw_scores: list[float] = []

    with rasterio.open(tif_path) as src:
        crs = src.crs
        windows = [
            Window(c, r, TILE_SIZE, TILE_SIZE)
            for r in range(0, src.height, STRIDE)
            for c in range(0, src.width, STRIDE)
        ]

        valid_tiles = 0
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
            xyxyxyxy = res.obb.xyxyxyxy.cpu().numpy()  # (K, 4, 2) pixel trong ô 1024x1024
            confs = res.obb.conf.cpu().numpy()

            for pts_px, conf in zip(xyxyxyxy, confs):
                utm_pts = [w_tf * (float(px), float(py)) for px, py in pts_px]
                poly = Polygon(utm_pts)
                if poly.is_valid and poly.area > 0.3:
                    raw_polys.append(poly)
                    raw_scores.append(float(conf))

    t_infer = time.perf_counter() - t0
    t_nms0 = time.perf_counter()
    keep_idxs = rotational_nms_polygons(raw_polys, raw_scores, iou_thres=ROT_NMS_IOU)
    t_nms = time.perf_counter() - t_nms0

    kept_records = []
    for k_i, idx in enumerate(keep_idxs):
        p = raw_polys[idx]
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

    print(
        f"  => [{plant_code}] Ô quét: {valid_tiles} | Thô: {len(raw_polys):,} "
        f"| Sau Rotational NMS: {len(kept_records):,} "
        f"| Infer: {t_infer:.1f}s | NMS: {t_nms:.2f}s -> {out_gpkg}"
    )
    return {
        "plant_code": plant_code,
        "valid_tiles": valid_tiles,
        "raw_detections": len(raw_polys),
        "after_rot_nms": len(kept_records),
        "infer_sec": round(t_infer, 2),
        "nms_sec": round(t_nms, 2),
    }


def main():
    assert WEIGHTS_PATH.exists(), f"Chưa thấy trọng số {WEIGHTS_PATH}. Hãy tải từ Drive về data/artifacts/!"
    device = "0" if torch.cuda.is_available() else "cpu"
    print(f"Đang nạp mô hình AI 1 ({WEIGHTS_PATH.name}) trên thiết bị: {device}")
    model = YOLO(str(WEIGHTS_PATH))

    for code, tif_str in ORTHO_PLANTS.items():
        run_sliding_window_for_plant(model, code, Path(tif_str), device=device)


if __name__ == "__main__":
    main()