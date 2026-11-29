import random
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
from tqdm import tqdm

SEED = 42
SUBSET_RATIO = 0.30          # 30% Stratified Subset cho khảo sát 4 họ mô hình
AUG_RATIO_TRAIN = 0.50       # Sinh thêm 50% ảnh SeamlineShift + ElasticTransform vào tập train

SRC_ROOT = Path("data/artifacts/dataset_ai1_ortho")
FULL_DIR = Path("data/artifacts/dataset_ai1_full")
SUBSET_DIR = Path("data/artifacts/dataset_ai1_subset30")


def read_obb_labels(lbl_path: Path, w: int, h: int) -> list[tuple[int, np.ndarray]]:
    """Đọc nhãn YOLO-OBB -> list[(cls_id, pts_px shape (4, 2))]."""
    items = []
    if not lbl_path.exists():
        return items
    for line in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) != 9:
            continue
        cls_id = int(parts[0])
        pts = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
        pts[:, 0] *= w
        pts[:, 1] *= h
        items.append((cls_id, pts))
    return items


def write_obb_labels(lbl_path: Path, items: list[tuple[int, np.ndarray]], w: int, h: int):
    lines = []
    for cls_id, pts in items:
        xs = np.clip(pts[:, 0] / w, 0.0, 1.0)
        ys = np.clip(pts[:, 1] / h, 0.0, 1.0)
        # Bỏ hộp quá nhỏ hoặc bị đẩy sát viền mất diện tích
        if (xs.max() - xs.min()) < 0.005 or (ys.max() - ys.min()) < 0.005:
            continue
        coords = " ".join(f"{xs[i]:.6f} {ys[i]:.6f}" for i in range(4))
        lines.append(f"{cls_id} {coords}")
    lbl_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_hbb_from_obb(obb_path: Path, hbb_path: Path):
    """Quy đổi nhãn OBB (8 tọa độ) -> HBB (xc yc w h) cho YOLO-HBB và RT-DETR."""
    lines = []
    if obb_path.exists():
        for line in obb_path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) != 9:
                continue
            cls_id = parts[0]
            coords = [float(v) for v in parts[1:]]
            xs, ys = coords[0::2], coords[1::2]
            xmin, xmax = min(xs), max(xs)
            ymin, ymax = min(ys), max(ys)
            bw, bh = xmax - xmin, ymax - ymin
            if bw < 0.005 or bh < 0.005:
                continue
            xc, yc = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
            lines.append(f"{cls_id} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")
    hbb_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def apply_seamline_shift(
    img: np.ndarray, items: list[tuple[int, np.ndarray]], rng: random.Random
) -> tuple[np.ndarray, list[tuple[int, np.ndarray]]]:
    """Giả lập lỗi ghép mảnh Ortho (SeamlineShift): cắt ngang/dọc và dịch trượt 5-15 px."""
    h, w = img.shape[:2]
    out_img = img.copy()
    shift = rng.choice([-1, 1]) * rng.randint(5, 15)
    horizontal_cut = rng.random() < 0.65

    new_items = []
    if horizontal_cut:
        y_cut = rng.randint(int(0.25 * h), int(0.75 * h))
        M = np.float32([[1, 0, shift], [0, 1, 0]])
        out_img[y_cut:, :] = cv2.warpAffine(
            img[y_cut:, :], M, (w, h - y_cut), borderMode=cv2.BORDER_REFLECT_101
        )
        for cls_id, pts in items:
            p = pts.copy()
            mask = p[:, 1] >= y_cut
            p[mask, 0] += shift
            # Giữ chuẩn hộp xoay ngoại tiếp nếu hộp bị cắt ngang đường seamline
            if mask.any() and (~mask).any():
                rect = cv2.minAreaRect(p.astype(np.float32))
                p = cv2.boxPoints(rect)
            new_items.append((cls_id, p))
    else:
        x_cut = rng.randint(int(0.25 * w), int(0.75 * w))
        M = np.float32([[1, 0, 0], [0, 1, shift]])
        out_img[:, x_cut:] = cv2.warpAffine(
            img[:, x_cut:], M, (w - x_cut, h), borderMode=cv2.BORDER_REFLECT_101
        )
        for cls_id, pts in items:
            p = pts.copy()
            mask = p[:, 0] >= x_cut
            p[mask, 1] += shift
            if mask.any() and (~mask).any():
                rect = cv2.minAreaRect(p.astype(np.float32))
                p = cv2.boxPoints(rect)
            new_items.append((cls_id, p))

    return out_img, new_items


def apply_elastic_transform(
    img: np.ndarray, items: list[tuple[int, np.ndarray]], np_rng: np.random.Generator
) -> tuple[np.ndarray, list[tuple[int, np.ndarray]]]:
    """Biến dạng lưới đàn hồi nhẹ (ElasticTransform) đồng bộ ảnh và 4 đỉnh OBB."""
    h, w = img.shape[:2]
    alpha = float(np_rng.uniform(8.0, 15.0))
    sigma = float(np_rng.uniform(50.0, 75.0))

    dx = cv2.GaussianBlur(
        np_rng.uniform(-1.0, 1.0, (h, w)).astype(np.float32), (0, 0), sigma
    ) * alpha
    dy = cv2.GaussianBlur(
        np_rng.uniform(-1.0, 1.0, (h, w)).astype(np.float32), (0, 0), sigma
    ) * alpha

    grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    map_x = grid_x + dx
    map_y = grid_y + dy
    out_img = cv2.remap(img, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)

    # Dịch chuyển ngược đỉnh nhãn OBB khớp đúng ảnh sau remap
    new_items = []
    for cls_id, pts in items:
        p = pts.copy()
        ix = np.clip(np.round(p[:, 0]).astype(int), 0, w - 1)
        iy = np.clip(np.round(p[:, 1]).astype(int), 0, h - 1)
        p[:, 0] -= dx[iy, ix]
        p[:, 1] -= dy[iy, ix]
        new_items.append((cls_id, p))

    return out_img, new_items


def copy_pair(img_src: Path, dst_root: Path, split: str, also_hbb: bool = False):
    lbl_src = SRC_ROOT / "labels" / img_src.parent.name / f"{img_src.stem}.txt"
    img_dst = dst_root / "images" / split / img_src.name
    lbl_dst = dst_root / "labels" / split / f"{img_src.stem}.txt"
    img_dst.parent.mkdir(parents=True, exist_ok=True)
    lbl_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(img_src, img_dst)
    if lbl_src.exists():
        shutil.copy2(lbl_src, lbl_dst)
    else:
        lbl_dst.write_text("", encoding="utf-8")

    if also_hbb:
        hbb_dst = dst_root / "labels_hbb" / split / f"{img_src.stem}.txt"
        hbb_dst.parent.mkdir(parents=True, exist_ok=True)
        write_hbb_from_obb(lbl_dst, hbb_dst)


def save_augmented_pair(
    img_src: Path,
    dst_root: Path,
    split: str,
    suffix: str,
    rng: random.Random,
    np_rng: np.random.Generator,
    also_hbb: bool = False,
):
    img = cv2.imread(str(img_src))
    h, w = img.shape[:2]
    lbl_src = SRC_ROOT / "labels" / img_src.parent.name / f"{img_src.stem}.txt"
    items = read_obb_labels(lbl_src, w, h)

    # Kết hợp SeamlineShift + ElasticTransform
    aug_img, aug_items = apply_seamline_shift(img, items, rng)
    if rng.random() < 0.70:
        aug_img, aug_items = apply_elastic_transform(aug_img, aug_items, np_rng)

    stem = f"{img_src.stem}_{suffix}"
    img_dst = dst_root / "images" / split / f"{stem}.jpg"
    lbl_dst = dst_root / "labels" / split / f"{stem}.txt"
    img_dst.parent.mkdir(parents=True, exist_ok=True)
    lbl_dst.parent.mkdir(parents=True, exist_ok=True)

    cv2.imwrite(str(img_dst), aug_img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    write_obb_labels(lbl_dst, aug_items, w, h)

    if also_hbb:
        hbb_dst = dst_root / "labels_hbb" / split / f"{stem}.txt"
        hbb_dst.parent.mkdir(parents=True, exist_ok=True)
        write_hbb_from_obb(lbl_dst, hbb_dst)


def zip_folder(folder: Path, zip_path: Path):
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in folder.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(folder.parent))
    print(f"  -> Đã nén: {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)")


def write_yaml(dst_root: Path, filename: str, val_name: str = "val"):
    txt = (
        f"path: /content/{dst_root.name}\n"
        "train: images/train\n"
        f"val: images/{val_name}\n"
        "test: images/test\n\n"
        "names:\n"
        "  0: solar_panel\n"
    )
    (dst_root / filename).write_text(txt, encoding="utf-8")


def main():
    rng = random.Random(SEED)
    np_rng = np.random.default_rng(SEED)

    for d in [FULL_DIR, SUBSET_DIR]:
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    # 1. Xây dựng dataset_ai1_full (gốc + 50% SeamlineShift/ElasticTransform cho train + val_distorted)
    print("=== [1/3] Tạo dataset_ai1_full (+ Augmentation SeamlineShift & ElasticTransform) ===")
    train_imgs = sorted((SRC_ROOT / "images" / "train").glob("*.jpg"))
    val_imgs = sorted((SRC_ROOT / "images" / "val").glob("*.jpg"))
    test_imgs = sorted((SRC_ROOT / "images" / "test").glob("*.jpg"))

    for p in tqdm(train_imgs, desc="Full train (gốc)"):
        copy_pair(p, FULL_DIR, "train")
    for p in tqdm(val_imgs, desc="Full val (gốc)"):
        copy_pair(p, FULL_DIR, "val")
    for p in tqdm(test_imgs, desc="Full test (gốc)"):
        copy_pair(p, FULL_DIR, "test")

    # Sinh 50% ảnh biến dạng cho tập train (chỉ lấy ảnh dương tính, không lấy _neg)
    pos_train = [p for p in train_imgs if not p.stem.endswith("_neg")]
    aug_sample = rng.sample(pos_train, int(round(len(pos_train) * AUG_RATIO_TRAIN)))
    for p in tqdm(aug_sample, desc="Full train (+Seamline/Elastic)"):
        save_augmented_pair(p, FULL_DIR, "train", "seamaug", rng, np_rng)

    # Tạo tập val_distorted cố định seed=42 để đo Recall riêng trên vùng pin méo
    for p in tqdm(val_imgs, desc="Full val_distorted"):
        save_augmented_pair(p, FULL_DIR, "val_distorted", "dist", rng, np_rng)

    write_yaml(FULL_DIR, "dataset_full.yaml", val_name="val")
    write_yaml(FULL_DIR, "dataset_full_distorted_eval.yaml", val_name="val_distorted")

    # 2. Tạo Stratified Subset 30% (seed=42) phân tầng theo 4 nhà máy + tạo sẵn nhãn HBB
    print("\n=== [2/3] Tạo Stratified Subset 30% (seed=42) kèm nhãn OBB & HBB ===")
    for split, img_list in [("train", train_imgs), ("val", val_imgs), ("test", test_imgs)]:
        by_plant = defaultdict(list)
        for p in img_list:
            plant_key = p.stem.split("_")[0]  # tn19, tndl, tt12, bim2
            by_plant[plant_key].append(p)

        chosen = []
        for plant_key, plist in sorted(by_plant.items()):
            k = max(1, int(round(len(plist) * SUBSET_RATIO)))
            chosen.extend(rng.sample(plist, min(k, len(plist))))

        for p in tqdm(chosen, desc=f"Subset30 {split}"):
            copy_pair(p, SUBSET_DIR, split, also_hbb=True)

        if split == "train":
            pos_sub = [p for p in chosen if not p.stem.endswith("_neg")]
            aug_sub = rng.sample(pos_sub, int(round(len(pos_sub) * AUG_RATIO_TRAIN)))
            for p in tqdm(aug_sub, desc="Subset30 train (+Seamline)"):
                save_augmented_pair(p, SUBSET_DIR, "train", "seamaug", rng, np_rng, also_hbb=True)
        elif split == "val":
            for p in tqdm(chosen, desc="Subset30 val_distorted"):
                save_augmented_pair(p, SUBSET_DIR, "val_distorted", "dist", rng, np_rng, also_hbb=True)

    write_yaml(SUBSET_DIR, "subset30_obb.yaml", val_name="val")
    write_yaml(SUBSET_DIR, "subset30_obb_distorted.yaml", val_name="val_distorted")

    # 3. Đóng gói 2 file .zip đẩy lên Google Drive cho Colab Pro
    print("\n=== [3/3] Đóng gói .zip đẩy lên Google Drive (Colab Pro) ===")
    zip_folder(SUBSET_DIR, Path("data/artifacts/dataset_ai1_subset30.zip"))
    zip_folder(FULL_DIR, Path("data/artifacts/dataset_ai1_full.zip"))

    print("\n=== TỔNG KẾT ===")
    print(f"Full Train     : {len(list((FULL_DIR / 'images/train').glob('*.jpg')))} ảnh (gốc + Seamline/Elastic)")
    print(f"Full Val/Dist  : {len(val_imgs)} ảnh val + {len(val_imgs)} ảnh val_distorted")
    print(f"Subset30 Train : {len(list((SUBSET_DIR / 'images/train').glob('*.jpg')))} ảnh")
    print(f"Subset30 Val   : {len(list((SUBSET_DIR / 'images/val').glob('*.jpg')))} ảnh")


if __name__ == "__main__":
    main()