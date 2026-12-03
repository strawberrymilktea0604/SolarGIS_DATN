import random
import shutil
import sqlite3
from pathlib import Path

import cv2
import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from rasterio.features import geometry_mask
from rasterio.windows import Window, bounds as win_bounds, transform as win_transform
from shapely.geometry import box
from shapely.strtree import STRtree
from tqdm import tqdm

TILE_SIZE = 1024
OVERLAP = 0.20
STRIDE = int(TILE_SIZE * (1.0 - OVERLAP))  # 819 px
MIN_VISIBLE_RATIO = 0.60                    # Chỉ giữ nhãn tấm pin còn >= 60% diện tích trong ô cắt
NEG_SAMPLE_RATIO = 0.10                     # Giữ thêm ~10% ô ảnh nền âm tính
NEG_MIN_AOI_RATIO = 0.25                    # Hạ ngưỡng AOI cho ứng viên âm tính xuống >= 0.25
FOREIGN_BUFFER_M = 0.15                     # Khoảng đệm kiểm tra chạm đa giác khác tập (0.15m)
MIN_GT_CENTROID_DIST_PX = 5.5               # Cấm 2 hộp GT có tâm gần nhau < 5px
RANDOM_SEED = 42

OUT_ROOT = Path("data/artifacts/dataset_ai1_ortho")

# Cấu hình nguồn dữ liệu 4 nhà máy (ưu tiên .tif gốc trong data/raw nếu đã tải, fallback sang raster trong _master.gpkg)
PLANTS_CFG = {
    "TN19": {
        "completed_gpkg": "data/gpkg/thuannam19_completed.gpkg",
        "master_gpkg": "data/gpkg/thuannam19_master.gpkg",
        "raw_tif": "data/raw/TN19_SonarPanel.tif",
        "splits": {
            "train": {"Block2", "Block4"},
            "val": {"Block1", "Block3"},
            "test": {"Block5", "Block6"},
        },
    },
    "TNDL": {
        "completed_gpkg": "data/gpkg/thuannamduclong_completed.gpkg",
        "master_gpkg": "data/gpkg/thuannamduclong_master.gpkg",
        "raw_tif": "data/raw/TNDL_SonarPanelOrthoGeoTIFF.tif",
        "splits": None,  # Tự chia 60/15/25 theo thứ tự Block cố định
    },
    "TT12": {
        "completed_gpkg": "data/gpkg/thientan_completed.gpkg",
        "master_gpkg": "data/gpkg/thientan_master.gpkg",
        "raw_tif": "data/raw/TT12_SonarPanelOrthoGeoTIFF.tif",
        "splits": None,
    },
    "BIM2": {
        "completed_gpkg": "data/gpkg/BIM2_completed.gpkg",
        "master_gpkg": "data/gpkg/BIM2_master.gpkg",
        "raw_tif": "data/raw/BIM2_SonarPanelOrthoGeoTIFF.tif",
        "splits": None,
    },
}


def find_raster_layer(gpkg_path: Path) -> str | None:
    con = sqlite3.connect(gpkg_path)
    try:
        rows = con.execute(
            "SELECT table_name FROM gpkg_contents WHERE data_type = 'tiles'"
        ).fetchall()
        return rows[0][0] if rows else None
    finally:
        con.close()


def open_plant_raster(cfg: dict) -> rasterio.DatasetReader:
    raw_tif = Path(cfg["raw_tif"])
    if raw_tif.exists():
        print(f"  -> Đọc ảnh Ortho gốc độ phân giải cao: {raw_tif}")
        return rasterio.open(raw_tif)

    master_gpkg = Path(cfg["master_gpkg"])
    layer = find_raster_layer(master_gpkg)
    if layer is None:
        raise FileNotFoundError(f"Không thấy file {raw_tif} lẫn lớp raster trong {master_gpkg}")
    print(f"  -> Fallback đọc lớp raster '{layer}' trong {master_gpkg.name}")
    return rasterio.open(f"GPKG:{master_gpkg.resolve()}:{layer}")


def assign_panel_splits(gdf: gpd.GeoDataFrame, explicit_splits: dict | None) -> tuple[np.ndarray, dict]:
    """
    Gán tập (train / val / test) cho từng đa giác tấm pin:
    - Nếu chỉ có 2 Block (VD: BIM2): Block đầu -> train; Block thứ hai tách theo tọa độ Bắc-Nam
      (35% phía Bắc làm val, 65% phía Nam làm test, kèm ranh giới cách ly sạch).
    - Nếu >= 3 Block: chia theo explicit_splits hoặc tỷ lệ cố định 60/15/25 theo Block.
    """
    blocks = sorted(gdf["layer"].unique().tolist())
    if explicit_splits is not None:
        mapping = {}
        for split_name, blk_set in explicit_splits.items():
            for b in blk_set:
                mapping[b] = split_name
        panel_splits = np.array([mapping.get(b, "train") for b in gdf["layer"]], dtype=object)
        return panel_splits, mapping

    n = len(blocks)
    if n == 2:
        train_blk, eval_blk = blocks[0], blocks[1]
        panel_splits = np.full(len(gdf), "train", dtype=object)
        eval_mask = (gdf["layer"] == eval_blk).to_numpy()
        eval_sub = gdf.loc[eval_mask]
        _, miny, _, maxy = eval_sub.total_bounds
        # 35% phía Bắc (Y lớn hơn trong EPSG:32649) -> val, 65% phía Nam -> test
        y_cut = float(miny + 0.65 * (maxy - miny))
        # Vùng đệm cách ly ±1.5m quanh ranh giới cắt (nếu có tấm pin sát vạch cắt sẽ bị gán 'buffer' và loại ô cắt chạm vào)
        iso_half_band = 1.5
        ys = gdf["Tam_Y"].to_numpy(dtype=float)
        panel_splits[eval_mask & (ys >= y_cut + iso_half_band)] = "val"
        panel_splits[eval_mask & (ys <= y_cut - iso_half_band)] = "test"
        panel_splits[eval_mask & (np.abs(ys - y_cut) < iso_half_band)] = "buffer"
        summary = {
            train_blk: "train",
            f"{eval_blk}_North35%(Y>={y_cut:.1f})": "val",
            f"{eval_blk}_South65%(Y<{y_cut:.1f})": "test",
        }
        return panel_splits, summary

    n_train = max(1, int(round(n * 0.60)))
    n_val = max(1, int(round(n * 0.15)))
    mapping = {}
    for i, b in enumerate(blocks):
        if i < n_train:
            mapping[b] = "train"
        elif i < n_train + n_val:
            mapping[b] = "val"
        else:
            mapping[b] = "test"
    panel_splits = np.array([mapping[b] for b in gdf["layer"]], dtype=object)
    return panel_splits, mapping


def is_box_on_valid_pixels(rgb: np.ndarray, pts_px: np.ndarray) -> bool:
    """Đảm bảo hộp GT không nằm trên vùng đen NoData (kiểm tra cả tâm hộp lẫn phần diện tích bên trong)."""
    h, w = rgb.shape[:2]
    xs = np.clip(pts_px[:, 0], 0.0, float(w - 1))
    ys = np.clip(pts_px[:, 1], 0.0, float(h - 1))

    cx = int(round(float(xs.mean())))
    cy = int(round(float(ys.mean())))
    c_patch = rgb[max(0, cy - 1) : min(h, cy + 2), max(0, cx - 1) : min(w, cx + 2)]
    if c_patch.size == 0 or float(c_patch.astype(np.int32).sum(axis=2).max()) <= 30.0:
        return False

    x0 = max(0, int(np.floor(xs.min())))
    x1 = min(w, int(np.ceil(xs.max())) + 1)
    y0 = max(0, int(np.floor(ys.min())))
    y1 = min(h, int(np.ceil(ys.max())) + 1)
    if (x1 - x0) < 6 or (y1 - y0) < 6:
        return False

    sub_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
    local_pts = np.column_stack([xs - x0, ys - y0]).round().astype(np.int32)
    cv2.fillPoly(sub_mask, [local_pts], 1)
    pix = rgb[y0:y1, x0:x1][sub_mask == 1]
    if len(pix) < 16:
        return False

    black_ratio = float((pix.astype(np.int32).sum(axis=1) <= 25).mean())
    if black_ratio > 0.20 or float(pix.mean()) < 15.0:
        return False
    return True


def geom_to_yolo_obb_and_pts(geom, inv_transform) -> tuple[str, np.ndarray] | None:
    """Chuyển đa giác EPSG:32649 sang dòng nhãn YOLO-OBB chuẩn hóa [0, 1] và tọa độ pixel (4, 2)."""
    mrr = geom.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)[:4]
    if len(coords) != 4:
        return None

    pts_px = np.zeros((4, 2), dtype=np.float64)
    pts_norm = []
    for i, (x_utm, y_utm) in enumerate(coords):
        col, row = inv_transform * (x_utm, y_utm)
        cx = float(np.clip(col, 0.0, float(TILE_SIZE)))
        cy = float(np.clip(row, 0.0, float(TILE_SIZE)))
        pts_px[i, 0] = cx
        pts_px[i, 1] = cy
        pts_norm.extend([cx / TILE_SIZE, cy / TILE_SIZE])

    xs_n = pts_norm[0::2]
    ys_n = pts_norm[1::2]
    if (max(xs_n) - min(xs_n)) < 0.006 or (max(ys_n) - min(ys_n)) < 0.006:
        return None

    line = "0 " + " ".join(f"{v:.6f}" for v in pts_norm)
    return line, pts_px


def windows_overlap(rc1: tuple[int, int], rc2: tuple[int, int]) -> bool:
    return abs(rc1[0] - rc2[0]) < TILE_SIZE and abs(rc1[1] - rc2[1]) < TILE_SIZE


def save_tile_bundle(
    split: str,
    tile_name: str,
    rgb: np.ndarray,
    label_lines: list[str],
    meta_lines: list[str],
):
    img_dir = OUT_ROOT / "images" / split
    lbl_dir = OUT_ROOT / "labels" / split
    meta_dir = OUT_ROOT / "meta" / split
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)
    meta_dir.mkdir(parents=True, exist_ok=True)

    Image.fromarray(rgb.astype(np.uint8)).save(img_dir / f"{tile_name}.jpg", quality=92)
    (lbl_dir / f"{tile_name}.txt").write_text(
        "\n".join(label_lines) + ("\n" if label_lines else ""), encoding="utf-8"
    )
    (meta_dir / f"{tile_name}.txt").write_text(
        "\n".join(meta_lines) + ("\n" if meta_lines else ""), encoding="utf-8"
    )


def slice_plant(plant_code: str, cfg: dict, rng: random.Random) -> dict:
    comp_path = Path(cfg["completed_gpkg"])
    if not comp_path.exists():
        print(f"[SKIP] Không thấy {comp_path}")
        return {}

    gdf = gpd.read_file(comp_path, layer="modules")
    aoi_gdf = gpd.read_file(comp_path, layer="aoi_boundary")
    aoi_union = aoi_gdf.geometry.union_all()

    panel_splits, split_summary = assign_panel_splits(gdf, cfg["splits"])
    print(f"\n=== CẮT MẢNH {plant_code} | Phân chia Block: {split_summary} ===")

    geoms = gdf.geometry.values
    is_recovered = (
        gdf["is_distorted_recovered"].astype(bool).to_numpy()
        if "is_distorted_recovered" in gdf.columns
        else np.zeros(len(gdf), dtype=bool)
    )
    tree = STRtree(geoms)

    raw_pos: dict[str, list[tuple[tuple[int, int], str, np.ndarray, list[str], list[str]]]] = {
        "train": [],
        "val": [],
        "test": [],
    }
    raw_neg: list[tuple[tuple[int, int], str, np.ndarray]] = []
    dropped_boundary_mixed = 0

    with open_plant_raster(cfg) as src:
        minx, miny, maxx, maxy = aoi_union.bounds
        row_top, col_left = src.index(minx, maxy)
        row_bot, col_right = src.index(maxx, miny)

        c_start = max(0, min(col_left, col_right))
        c_end = min(src.width, max(col_left, col_right))
        r_start = max(0, min(row_top, row_bot))
        r_end = min(src.height, max(row_top, row_bot))

        windows = [
            Window(c, r, TILE_SIZE, TILE_SIZE)
            for r in range(r_start, r_end, STRIDE)
            for c in range(c_start, c_end, STRIDE)
        ]

        for win in tqdm(windows, desc=f"Slicing {plant_code}"):
            r_off, c_off = int(win.row_off), int(win.col_off)
            w_minx, w_miny, w_maxx, w_maxy = win_bounds(win, src.transform)
            w_box = box(w_minx, w_miny, w_maxx, w_maxy)

            if not w_box.intersects(aoi_union):
                continue
            inter_aoi_ratio = w_box.intersection(aoi_union).area / w_box.area
            if inter_aoi_ratio < 0.15:
                continue

            # Kiểm tra chạm đa giác khác tập (kèm vùng đệm 0.15m): loại bỏ hẳn ô cắt vùng biên tiếp giáp
            cand_buf_idxs = tree.query(w_box.buffer(FOREIGN_BUFFER_M), predicate="intersects")
            if len(cand_buf_idxs) > 0:
                touched_splits = {str(panel_splits[idx]) for idx in cand_buf_idxs}
                if "buffer" in touched_splits or len(touched_splits) > 1:
                    dropped_boundary_mixed += 1
                    continue

            # Đọc ảnh RGB 1024x1024
            img_arr = src.read([1, 2, 3], window=win, boundless=True, fill_value=0)
            rgb = np.transpose(img_arr, (1, 2, 0)).copy()  # (H, W, 3)

            # Bỏ qua ô gần như đen/trắng rỗng
            non_empty_ratio = ((rgb.sum(axis=2) > 15) & (rgb.sum(axis=2) < 755)).mean()
            if non_empty_ratio < 0.20:
                continue

            # MASKING: Tô đen toàn bộ pixel nằm NGOÀI aoi_boundary để không rò rỉ tấm pin chưa vẽ nhãn
            w_tf = win_transform(win, src.transform)
            if inter_aoi_ratio < 0.999:
                outside_mask = geometry_mask(
                    [aoi_union], out_shape=(TILE_SIZE, TILE_SIZE), transform=w_tf, invert=False
                )
                rgb[outside_mask] = 0

            cand_idxs = tree.query(w_box, predicate="intersects")
            inv_tf = ~w_tf
            tile_name = f"{plant_code.lower()}_r{r_off}_c{c_off}"

            if len(cand_idxs) == 0:
                # Ứng viên ảnh nền âm tính hoàn toàn không chứa tấm pin (inter_aoi_ratio >= 0.25)
                if inter_aoi_ratio >= NEG_MIN_AOI_RATIO:
                    valid_after_mask = ((rgb.sum(axis=2) > 15) & (rgb.sum(axis=2) < 755)).mean()
                    if valid_after_mask >= 0.20:
                        raw_neg.append(((r_off, c_off), tile_name, rgb))
                continue

            split = str(panel_splits[cand_idxs[0]])
            if split not in ("train", "val", "test"):
                continue

            label_lines: list[str] = []
            meta_lines: list[str] = []
            kept_centers: list[tuple[float, float]] = []

            for idx in cand_idxs:
                g = geoms[idx]
                vis_ratio = g.intersection(w_box).area / max(g.area, 1e-6)
                if vis_ratio < MIN_VISIBLE_RATIO:
                    continue
                res = geom_to_yolo_obb_and_pts(g, inv_tf)
                if res is None:
                    continue
                line, pts_px = res
                if not is_box_on_valid_pixels(rgb, pts_px):
                    continue
                cx = float(pts_px[:, 0].mean())
                cy = float(pts_px[:, 1].mean())
                if any(np.hypot(cx - ox, cy - oy) < MIN_GT_CENTROID_DIST_PX for ox, oy in kept_centers):
                    continue
                kept_centers.append((cx, cy))
                label_lines.append(line)
                meta_lines.append("1" if is_recovered[idx] else "0")

            if not label_lines:
                # Nếu ô chỉ mấp mé tấm pin < 60% ở sát rìa, tô đen phần mấp mé + đệm 0.15m trước khi xét làm ảnh âm tính
                if split == "train" and inter_aoi_ratio >= NEG_MIN_AOI_RATIO:
                    sliver_geoms = [geoms[idx].buffer(FOREIGN_BUFFER_M) for idx in cand_idxs]
                    sliver_mask = geometry_mask(
                        sliver_geoms, out_shape=(TILE_SIZE, TILE_SIZE), transform=w_tf, invert=True
                    )
                    rgb[sliver_mask] = 0
                    valid_after_mask = ((rgb.sum(axis=2) > 15) & (rgb.sum(axis=2) < 755)).mean()
                    if valid_after_mask >= 0.20:
                        raw_neg.append(((r_off, c_off), tile_name, rgb))
                continue

            raw_pos[split].append(((r_off, c_off), tile_name, rgb, label_lines, meta_lines))

    # Đảm bảo 0 ô val/test chồng lấn không gian với nhau và 0 ô train (cả pos lẫn neg) chồng lấn với val/test
    final_val = raw_pos["val"]
    val_rcs = [item[0] for item in final_val]

    final_test = [
        item for item in raw_pos["test"] if not any(windows_overlap(item[0], vrc) for vrc in val_rcs)
    ]
    eval_rcs = val_rcs + [item[0] for item in final_test]

    final_train = [
        item for item in raw_pos["train"] if not any(windows_overlap(item[0], erc) for erc in eval_rcs)
    ]
    valid_neg = [
        item for item in raw_neg if not any(windows_overlap(item[0], erc) for erc in eval_rcs)
    ]

    dropped_win_overlap = (
        (len(raw_pos["test"]) - len(final_test))
        + (len(raw_pos["train"]) - len(final_train))
        + (len(raw_neg) - len(valid_neg))
    )

    counts = {"train": 0, "val": 0, "test": 0, "neg": 0}
    for split, items in [("train", final_train), ("val", final_val), ("test", final_test)]:
        for _, tile_name, rgb, label_lines, meta_lines in items:
            save_tile_bundle(split, tile_name, rgb, label_lines, meta_lines)
            counts[split] += 1

    # Bổ sung ảnh nền âm tính vào tập train (~10%)
    n_neg = min(len(valid_neg), int(round(counts["train"] * NEG_SAMPLE_RATIO)))
    if n_neg > 0:
        for _, tile_name, rgb in rng.sample(valid_neg, n_neg):
            save_tile_bundle("train", f"{tile_name}_neg", rgb, [], [])
            counts["neg"] += 1

    print(
        f"  => Xong {plant_code}: {counts} | "
        f"dropped_mixed_boundary={dropped_boundary_mixed}, dropped_window_overlap={dropped_win_overlap}"
    )
    return counts


def write_yolo_yaml():
    yaml_path = OUT_ROOT / "dataset_ai1_ortho.yaml"
    yaml_text = (
        f"path: {OUT_ROOT.resolve().as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n\n"
        "names:\n"
        "  0: solar_panel\n"
    )
    yaml_path.write_text(yaml_text, encoding="utf-8")
    print(f"\nĐã tạo file cấu hình YOLO-OBB tại: {yaml_path}")


def main():
    if OUT_ROOT.exists():
        shutil.rmtree(OUT_ROOT)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    rng = random.Random(RANDOM_SEED)
    total = {"train": 0, "val": 0, "test": 0, "neg": 0}
    for code, cfg in PLANTS_CFG.items():
        c = slice_plant(code, cfg, rng)
        for k in total:
            total[k] += c.get(k, 0)

    write_yolo_yaml()
    print(f"\n=== TỔNG KẾT DATASET AI 1 V3 (1024x1024) ===\n{total}")


if __name__ == "__main__":
    main()
