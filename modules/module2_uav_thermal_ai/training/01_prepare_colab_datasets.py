"""
Module 2 - Training Data Preparation for Google Colab & Local GPU (Tuần 2: Đầu việc 2.2 & 2.3)

Chức năng chính:
  1. Tạo Tập con Đại diện Phân tầng 30% (`Stratified Subset`, cố định `seed=42`) cho cả:
     - Nhánh AI 2A (RGB Solar Panel YOLO-OBB, 1024x1024): phân tầng theo (plant_code, tầng độ cao).
     - Nhánh AI 2B (Thermal 4-Class Fault YOLO-OBB, 640x640): phân tầng theo (plant_code, flight_tier, lớp lỗi hiếm),
       đảm bảo giữ đủ mẫu lớp hiếm `3: ModuleOpenCircuit` & `2: Bypass` để chạy bảng khảo sát đối sánh
       (Random Init vs Pretrained Backbone Init vs Pretrained + OBB Copy-Paste + Class-Weighted Focal Loss).
  2. Thực hiện kỹ thuật `OBB Copy-Paste Augmentation` nghiêm ngặt không rò rỉ dữ liệu (CHỈ trích xuất mẫu
     từ tập `train` để dán vào ảnh `train` cùng hệ màu camera):
     - Trích xuất các tấm pin nguyên vẹn không chạm biên của 2 lớp hiếm (`3: ModuleOpenCircuit`, `2: Bypass`).
     - Biến đổi cứng Đẳng hướng Bảo toàn Góc vuông 90° (`shear=0.0`, `perspective=0.0`): tự động co giãn tỉ lệ
       vật lý theo độ cao bay `(agl_donor / agl_target)` để dạy mạng nhận diện `ModuleOpenCircuit` trên cả 3 tầng
       độ cao `31M`, `35M`, `42M` và xoay khớp hướng dãy pin của ảnh đích.
     - Kiểm tra `0%` chồng lấn đa giác lồi (`cv2.intersectConvexConvex`) và hòa trộn biên mềm Gaussian 2.5px.
  3. Sinh sẵn các tập đánh giá theo từng tầng độ cao (`test_31m`, `test_35m`, `test_42m`) kèm các file cấu hình
     YAML chuẩn đường dẫn `/content/...` trên ổ cứng NVMe cục bộ của Google Colab.
  4. Nén thành 4 gói `.zip` gọn nhẹ trong `data/artifacts/colab_module2_week2/` để tải thẳng lên Google Drive.

Cách chạy trên máy local trước khi upload lên Google Drive:
  python modules/module2_uav_thermal_ai/training/01_prepare_colab_datasets.py
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import shutil
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

SEED = 42
SUBSET_RATIO = 0.30

AI2A_SRC_DIR = Path("data/raw/Datasethaslabel_15m_split")
AI2A_MANIFEST = Path("docs/report/task1_4_rgb_split_dewarp/metrics/split_manifest_15m.csv")

AI2B_SRC_DIR = Path("data/raw/DatasetThermal_15m_split")
AI2B_MANIFEST = Path("docs/report/task1_5_thermal_sdk_iec/metrics/thermal_split_manifest_15m.csv")

OUT_BASE_DIR = Path("data/artifacts/colab_module2_week2")
TRACKED_SUMMARY_JSON = Path("modules/module2_uav_thermal_ai/training/colab_dataset_summary.json")

THERMAL_CLASS_NAMES = {
    0: "SingleHotSpot",
    1: "MultiHotSpot",
    2: "Bypass",
    3: "ModuleOpenCircuit",
}

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")
BANNER_LINE = "=" * 65
TRAIN_IMAGES_REL = "train/images"
VALID_IMAGES_REL = "valid/images"
TEST_IMAGES_REL = "test/images"


@dataclass
class OBBPatchDonor:
    cls_id: int
    src_stem: str
    plant_code: str
    camera_model: str
    agl_m: float
    src_panel_y: float  # Độ chói bức xạ Ironbow trung vị của mặt kính lành trên ảnh nguồn
    patch_bgr: np.ndarray
    patch_alpha: np.ndarray
    local_corners_px: np.ndarray  # shape (4, 2) float32 trong hệ tọa độ patch
    box_w_px: float
    box_h_px: float


def compute_ironbow_luminance(bgr: np.ndarray) -> np.ndarray:
    """
    Tính độ chói đơn điệu `Y ∈ [0, 255]` dọc theo đường cong bảng màu nhiệt DJI Ironbow:
      Đen/Tím lạnh (Y~10-65) -> Đỏ cam (Y~95) -> Cam sáng (Y~115) -> Vàng AGC (Y~170) -> Trắng điểm nóng (Y~245).
    """
    b = bgr[..., 0].astype(np.float32)
    g = bgr[..., 1].astype(np.float32)
    r = bgr[..., 2].astype(np.float32)
    return 0.114 * b + 0.587 * g + 0.299 * r


def estimate_healthy_panel_luminance(bgr_img: np.ndarray) -> float:
    """Ước lượng độ chói Ironbow trung vị của bề mặt kính tấm pin bình thường trên khung hình."""
    y = compute_ironbow_luminance(bgr_img)
    g = bgr_img[:, :, 1].astype(np.float32)
    r = bgr_img[:, :, 2].astype(np.float32)
    # Loại bỏ viền đen (Y <= 32) và nền đất trống/điểm nóng bão hòa (G > 145 & R > 205)
    panel_mask = (y > 32.0) & ~((g > 145.0) & (r > 205.0))
    if int(np.sum(panel_mask)) >= 200:
        return float(np.median(y[panel_mask]))
    valid_mask = y > 25.0
    if int(np.sum(valid_mask)) >= 50:
        return float(np.median(y[valid_mask]))
    return 85.0


def build_empirical_ironbow_lut(train_img_dir: Path, max_sample_imgs: int = 80) -> np.ndarray:
    """
    Trích xuất bảng tra cứu thực nghiệm 1D `Ironbow LUT (256, 3)` CHỈ TỪ TẬP TRAIN (0% rò rỉ dữ liệu),
    phục vụ:
      1) Chuyển đổi độ chênh nhiệt tương đối `ΔY` khi dán mẫu `OBB Copy-Paste` giữa các tầng bay có AGC khác nhau.
      2) Tăng cường bất biến thang tự động cân bằng màu nhiệt (`Ironbow AGC Window-Shift Augmentation`).
    """
    img_paths = [
        p for p in sorted(train_img_dir.glob("*"))
        if p.suffix.lower() in IMAGE_EXTENSIONS
    ]
    if len(img_paths) > max_sample_imgs:
        step = max(1, len(img_paths) // max_sample_imgs)
        img_paths = img_paths[::step][:max_sample_imgs]

    samples: List[np.ndarray] = []
    for p in img_paths:
        im = cv2.imread(str(p))
        if im is not None:
            # Chỉ lấy vùng ảnh nhiệt Ironbow (kênh R và B tách biệt rõ so với ảnh xám)
            diff_rb = float(np.mean(np.abs(im[:, :, 2].astype(np.float32) - im[:, :, 0].astype(np.float32))))
            if diff_rb > 10.0:
                samples.append(im[::4, ::4].reshape(-1, 3))

    lut = np.zeros((256, 3), dtype=np.uint8)
    if not samples:
        for k in range(256):
            lut[k] = [k, k, k]
        return lut

    all_bgr = np.vstack(samples).astype(np.float32)
    y_all = compute_ironbow_luminance(all_bgr)
    filled_mask = np.zeros(256, dtype=bool)
    for k in range(256):
        m = (y_all >= (k - 1.5)) & (y_all <= (k + 1.5))
        if int(np.sum(m)) >= 8:
            lut[k] = np.clip(np.median(all_bgr[m], axis=0), 0.0, 255.0).astype(np.uint8)
            filled_mask[k] = True

    lut[0] = np.array([0, 0, 0], dtype=np.uint8)
    filled_mask[0] = True
    if not filled_mask[255]:
        lut[255] = np.array([225, 255, 255], dtype=np.uint8)
        filled_mask[255] = True

    valid_idx = np.nonzero(filled_mask)[0]
    all_idx = np.arange(256)
    for c in range(3):
        lut[:, c] = np.interp(all_idx, valid_idx, lut[valid_idx, c].astype(np.float32)).round().astype(np.uint8)
    return lut


def apply_ironbow_agc_window_shift(
    src_bgr: np.ndarray,
    ironbow_lut: np.ndarray,
    gamma: float,
    gain: float,
    offset: float,
) -> np.ndarray:
    """
    Mô phỏng vật lý hiệu ứng tự động căng tương phản (Auto-Gain Control - AGC) của camera nhiệt DJI
    khi khung hình đi qua vùng nền lạnh (kênh nước / bóng râm buổi sáng):
      - Giữ nguyên vùng viền đen / bóng tối lạnh (`y_norm <= 0.13`).
      - Ánh xạ đơn điệu tăng dần toàn bộ phổ nhiệt mặt kính và điểm nóng theo đường cong `Ironbow LUT`,
        giúp tấm pin bình thường dịch sang phổ vàng cam AGC còn điểm nóng thật dịch lên trắng vàng rực,
        triệt tiêu False Positives nền trên các dải bay bị căng AGC mà không làm biến dạng hình học OBB.
    """
    y_norm = np.clip(compute_ironbow_luminance(src_bgr) / 255.0, 0.0, 1.0)
    shifted = np.clip(offset + gain * np.power(np.maximum(y_norm, 1e-4), gamma), 0.0, 1.0)
    # Chuyển tiếp mượt quanh ngưỡng nền lạnh y_norm ∈ [0.10, 0.18] để không làm sáng viền đen
    blend_w = np.clip((y_norm - 0.10) / 0.08, 0.0, 1.0)
    y_final = (1.0 - blend_w) * y_norm + blend_w * shifted
    idx = np.clip(np.round(y_final * 255.0), 0, 255).astype(np.int32)
    mapped = ironbow_lut[idx]
    # Pha 85% LUT chuẩn + 15% chi tiết biên gốc để bảo toàn đường gân khung nhôm tấm pin
    out = np.clip(0.85 * mapped.astype(np.float32) + 0.15 * src_bgr.astype(np.float32), 0.0, 255.0)
    return out.astype(np.uint8)


def parse_yolo_obb_file(lbl_path: Path, img_w: int, img_h: int) -> List[Tuple[int, np.ndarray]]:
    """Đọc file nhãn YOLO-OBB (hoặc 5-cột HBB gốc) -> danh sách `(cls_id, pts_px shape (4, 2))`."""
    items: List[Tuple[int, np.ndarray]] = []
    if not lbl_path.exists():
        return items
    for raw_line in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = raw_line.strip().split()
        if len(parts) == 9:
            cls_id = int(parts[0])
            coords = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
        elif len(parts) == 5:
            cls_id = int(parts[0])
            xc, yc, bw, bh = [float(v) for v in parts[1:]]
            x1, y1 = max(0.0, min(1.0, xc - 0.5 * bw)), max(0.0, min(1.0, yc - 0.5 * bh))
            x2, y2 = max(0.0, min(1.0, xc + 0.5 * bw)), max(0.0, min(1.0, yc + 0.5 * bh))
            if (x2 - x1) <= 1e-4 or (y2 - y1) <= 1e-4:
                continue
            coords = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
        else:
            continue
        coords[:, 0] *= float(img_w)
        coords[:, 1] *= float(img_h)
        items.append((cls_id, coords))
    return items


def format_yolo_obb_lines(items: Sequence[Tuple[int, np.ndarray]], img_w: int, img_h: int) -> str:
    """Chuyển danh sách `(cls_id, pts_px)` về chuỗi nhãn YOLO-OBB chuẩn hóa `[0, 1]`."""
    lines: List[str] = []
    for cls_id, pts in items:
        xs = np.clip(pts[:, 0] / float(img_w), 0.0, 1.0)
        ys = np.clip(pts[:, 1] / float(img_h), 0.0, 1.0)
        if (xs.max() - xs.min()) < 0.004 or (ys.max() - ys.min()) < 0.004:
            continue
        coord_str = " ".join(f"{xs[i]:.6f} {ys[i]:.6f}" for i in range(4))
        lines.append(f"{cls_id} {coord_str}")
    return ("\n".join(lines) + "\n") if lines else ""


def order_box_points_clockwise(pts: np.ndarray) -> np.ndarray:
    """Sắp xếp 4 đỉnh theo chiều kim đồng hồ bắt đầu từ góc trên-trái tương đối."""
    c = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    order = np.argsort(angles)
    return pts[order].astype(np.float32)


def max_orthogonal_angle_deviation_deg(pts: np.ndarray) -> float:
    """Kiểm tra độ lệch góc lớn nhất so với góc vuông 90° của tứ giác 4 đỉnh (đơn vị: độ)."""
    p = order_box_points_clockwise(pts)
    max_dev = 0.0
    for i in range(4):
        v1 = p[(i + 1) % 4] - p[i]
        v2 = p[(i - 1) % 4] - p[i]
        n1 = float(np.linalg.norm(v1))
        n2 = float(np.linalg.norm(v2))
        if n1 < 1e-6 or n2 < 1e-6:
            return 90.0
        cos_ang = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
        ang_deg = math.degrees(math.acos(cos_ang))
        max_dev = max(max_dev, abs(ang_deg - 90.0))
    return max_dev


def expand_polygon_from_center(pts: np.ndarray, scale: float = 1.15) -> np.ndarray:
    c = pts.mean(axis=0, keepdims=True)
    return (c + (pts - c) * scale).astype(np.float32)


def polygons_intersect(poly_a: np.ndarray, poly_b: np.ndarray) -> bool:
    """Kiểm tra giao cắt giữa 2 đa giác lồi OBB bằng `cv2.intersectConvexConvex`."""
    a = cv2.convexHull(poly_a.astype(np.float32))
    b = cv2.convexHull(poly_b.astype(np.float32))
    inter_area, _ = cv2.intersectConvexConvex(a, b)
    return float(inter_area) > 0.5


def estimate_dominant_long_edge_angle_deg(items: Sequence[Tuple[int, np.ndarray]]) -> Optional[float]:
    """Ước lượng góc nghiêng cạnh dài chủ đạo (trong `[-90°, 90°)`) của các tấm pin sẵn có trên ảnh đích."""
    angles: List[float] = []
    for _, pts in items:
        rect = cv2.minAreaRect(pts.astype(np.float32))
        box = cv2.boxPoints(rect)
        e01 = box[1] - box[0]
        e12 = box[2] - box[1]
        long_vec = e01 if np.linalg.norm(e01) >= np.linalg.norm(e12) else e12
        ang = math.degrees(math.atan2(float(long_vec[1]), float(long_vec[0])))
        while ang >= 90.0:
            ang -= 180.0
        while ang < -90.0:
            ang += 180.0
        angles.append(ang)
    if not angles:
        return None
    return float(np.median(angles))


def build_oriented_rect_points(cx: float, cy: float, long_side: float, short_side: float, long_angle_deg: float) -> np.ndarray:
    """Dựng chính xác 4 đỉnh hình chữ nhật xoay góc vuông 90.000° tuyệt đối (`shear=0`, `perspective=0`)."""
    rad = math.radians(long_angle_deg)
    u = np.array([math.cos(rad), math.sin(rad)], dtype=np.float32)       # dọc cạnh dài
    v = np.array([-math.sin(rad), math.cos(rad)], dtype=np.float32)      # dọc cạnh ngắn (vuông góc 90°)
    c = np.array([cx, cy], dtype=np.float32)
    hl = 0.5 * float(long_side)
    hs = 0.5 * float(short_side)
    pts = np.stack(
        [
            c - hl * u - hs * v,
            c + hl * u - hs * v,
            c + hl * u + hs * v,
            c - hl * u + hs * v,
        ],
        axis=0,
    )
    return pts.astype(np.float32)


def canonicalize_rect_corners_long_short(pts: np.ndarray) -> Tuple[np.ndarray, float, float, float]:
    """
    Chuẩn hóa 4 đỉnh OBB về hình chữ nhật chuẩn `(tl, tr, br, bl)` theo trục cạnh dài `u` và cạnh ngắn `v`
    để ghép tương ứng 1-1 không lật/xoắn khi biến đổi Affine đẳng hướng.
    """
    rect = cv2.minAreaRect(pts.astype(np.float32))
    box = cv2.boxPoints(rect).astype(np.float32)
    c = box.mean(axis=0)
    e01 = box[1] - box[0]
    e12 = box[2] - box[1]
    l01 = float(np.linalg.norm(e01))
    l12 = float(np.linalg.norm(e12))
    if l01 >= l12:
        long_side, short_side = l01, l12
        long_vec = e01
    else:
        long_side, short_side = l12, l01
        long_vec = e12
    long_ang = math.degrees(math.atan2(float(long_vec[1]), float(long_vec[0])))
    canon = build_oriented_rect_points(float(c[0]), float(c[1]), long_side, short_side, long_ang)
    return canon, long_side, short_side, long_ang


def _extract_donors_from_image(
    img_p: Path,
    lbl_p: Path,
    meta_by_filename: Dict[str, dict],
    target_classes: Tuple[int, ...],
    donors: Dict[int, List[OBBPatchDonor]],
) -> None:
    raw_txt = lbl_p.read_text(encoding="utf-8").strip()
    if not raw_txt:
        return
    has_target = any(int(line.split()[0]) in target_classes for line in raw_txt.splitlines() if len(line.split()) == 9)
    if not has_target:
        return

    img = cv2.imread(str(img_p))
    if img is None:
        return
    h, w = img.shape[:2]
    src_panel_y = estimate_healthy_panel_luminance(img)
    items = parse_yolo_obb_file(lbl_p, w, h)
    meta = meta_by_filename.get(img_p.name, {})
    plant_code = meta.get("plant_code", "TN19")
    cam_model = meta.get("uav_camera_model", "DJI_ZH20T")
    agl_m = float(meta.get("recorded_agl_m", 35.0))

    for cls_id, pts in items:
        if cls_id not in target_classes:
            continue
        donor = _build_donor_from_obb(img, img_p.stem, cls_id, pts, w, h, plant_code, cam_model, agl_m, src_panel_y)
        if donor is not None:
            donors[cls_id].append(donor)


def _build_donor_from_obb(
    img: np.ndarray,
    src_stem: str,
    cls_id: int,
    pts: np.ndarray,
    w: int,
    h: int,
    plant_code: str,
    cam_model: str,
    agl_m: float,
    src_panel_y: float,
) -> Optional[OBBPatchDonor]:
    nx = pts[:, 0] / float(w)
    ny = pts[:, 1] / float(h)
    if nx.min() < 0.015 or nx.max() > 0.985 or ny.min() < 0.015 or ny.max() > 0.985:
        return None

    canon_pts, long_s, short_s, _ = canonicalize_rect_corners_long_short(pts)
    if short_s < 10.0 or long_s < 16.0:
        return None

    pad = 6
    x0 = max(0, int(math.floor(canon_pts[:, 0].min())) - pad)
    y0 = max(0, int(math.floor(canon_pts[:, 1].min())) - pad)
    x1 = min(w, int(math.ceil(canon_pts[:, 0].max())) + pad)
    y1 = min(h, int(math.ceil(canon_pts[:, 1].max())) + pad)
    if (x1 - x0) < 8 or (y1 - y0) < 8:
        return None

    patch_bgr = img[y0:y1, x0:x1].copy()
    local_pts = canon_pts - np.array([[x0, y0]], dtype=np.float32)

    mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
    cv2.fillConvexPoly(mask, np.round(local_pts).astype(np.int32), 255)
    alpha = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (5, 5), 1.4)
    core_mask = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=1)
    alpha[core_mask > 0] = 1.0

    return OBBPatchDonor(
        cls_id=cls_id,
        src_stem=src_stem,
        plant_code=plant_code,
        camera_model=cam_model,
        agl_m=agl_m,
        src_panel_y=src_panel_y,
        patch_bgr=patch_bgr,
        patch_alpha=alpha,
        local_corners_px=local_pts,
        box_w_px=long_s,
        box_h_px=short_s,
    )


def extract_rare_class_donors(
    train_img_dir: Path,
    train_lbl_dir: Path,
    meta_by_filename: Dict[str, dict],
    target_classes: Tuple[int, ...] = (1, 2, 3),
    max_multihotspot_donors: int = 100,
    max_bypass_donors: int = 100,
    rng: Optional[random.Random] = None,
) -> Dict[int, List[OBBPatchDonor]]:
    """
    Trích xuất ngân hàng mẫu tấm pin lỗi (`1: MultiHotSpot`, `2: Bypass`, `3: ModuleOpenCircuit`)
    CHỈ TỪ TẬP TRAIN (0% rò rỉ dữ liệu), lưu kèm độ chói mặt kính nền `src_panel_y` của ảnh nguồn
    để chuẩn hóa độ chênh bức xạ tương đối `ΔY` khi dán sang ảnh đích có thang AGC khác.
    """
    if rng is None:
        rng = random.Random(SEED)

    donors: Dict[int, List[OBBPatchDonor]] = {c: [] for c in target_classes}
    for img_p in sorted(train_img_dir.glob("*")):
        if img_p.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        lbl_p = train_lbl_dir / f"{img_p.stem}.txt"
        if not lbl_p.exists():
            continue
        _extract_donors_from_image(img_p, lbl_p, meta_by_filename, target_classes, donors)

    if len(donors.get(1, [])) > max_multihotspot_donors:
        donors[1] = rng.sample(donors[1], max_multihotspot_donors)
    if len(donors.get(2, [])) > max_bypass_donors:
        donors[2] = rng.sample(donors[2], max_bypass_donors)

    return donors


def is_valid_ironbow_panel_surface(dst_img: np.ndarray, dst_pts: np.ndarray) -> Tuple[bool, float]:
    """
    Kiểm tra phổ màu nhiệt DJI Ironbow bên trong đa giác ứng viên `dst_pts` để ĐẢM BẢO chỉ dán mẫu lỗi
    lên bề mặt kính tấm pin mặt trời khỏe mạnh, trả về `(is_valid, dst_panel_median_y)`.
    TUYỆT ĐỐI KHÔNG dán đè lên:
      - Viền đen hoặc bầu trời/nền lạnh ngoài giàn pin (`mean_gray < 32` hoặc `dark_ratio > 0.15`).
      - Lối đi đất trống / sỏi cát bị nắng đốt nóng rực màu vàng sáng (`G > 125` & `R > 185`).
      - Rìa vắt ngang nửa tấm pin - nửa đường đất (`std_gray > 38.0`).
    """
    h, w = dst_img.shape[:2]
    x0 = max(0, int(math.floor(dst_pts[:, 0].min())))
    y0 = max(0, int(math.floor(dst_pts[:, 1].min())))
    x1 = min(w, int(math.ceil(dst_pts[:, 0].max())))
    y1 = min(h, int(math.ceil(dst_pts[:, 1].max())))
    if (x1 - x0) < 6 or (y1 - y0) < 6:
        return False, 0.0

    roi = dst_img[y0:y1, x0:x1]
    poly_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
    local_poly = np.round(dst_pts - np.array([[x0, y0]], dtype=np.float32)).astype(np.int32)
    cv2.fillConvexPoly(poly_mask, local_poly, 255)
    pix = roi[poly_mask > 0]
    if pix.shape[0] < 25:
        return False, 0.0

    b = pix[:, 0].astype(np.float32)
    g = pix[:, 1].astype(np.float32)
    r = pix[:, 2].astype(np.float32)
    gray = 0.114 * b + 0.587 * g + 0.299 * r

    if float(gray.mean()) < 32.0:
        return False, 0.0
    if float(np.mean(np.maximum(np.maximum(b, g), r) < 25.0)) > 0.15:
        return False, 0.0
    if float(gray.std()) > 38.0:
        return False, 0.0

    if float(np.mean(np.abs(r - b))) > 8.0:
        hot_soil_ratio = float(np.mean((g > 125.0) & (r > 185.0)))
        if hot_soil_ratio > 0.12 or float(np.median(g)) > 105.0:
            return False, 0.0

    return True, float(np.median(gray))


def _warp_and_blend_calibrated_donor(
    dst_img: np.ndarray,
    dst_pts: np.ndarray,
    dst_panel_y: float,
    donor: OBBPatchDonor,
    ironbow_lut: np.ndarray,
    np_rng: np.random.Generator,
) -> bool:
    """
    Chiếu Affine đẳng hướng (`shear=0`, `perspective=0`) và hòa trộn bức xạ tương đối `ΔY = Y_donor - Y_panel_src`
    dọc theo đường cong `Ironbow LUT`:
      - Khắc phục triệt để lỗi lệch thang màu AGC (ví dụ: mẫu `ModuleOpenCircuit` cắt từ ảnh `42M` có nền tím
        `Y_src~76` khi dán sang ảnh `31M` có nền cam `Y_dst~112` sẽ tự động cộng `ΔY` lên mức cam vàng ấm `Y~150`
        thay vì giữ nguyên `Y~118` bị trùng màu với tấm pin lành ở `31M`).
      - Tách riêng tần số cao `detail_bgr` để bảo toàn sắc nét 100% đường gân tế bào quang điện và viền khung nhôm.
    """
    h, w = dst_img.shape[:2]
    M = cv2.getAffineTransform(donor.local_corners_px[:3], dst_pts[:3])

    bx0 = max(0, int(math.floor(dst_pts[:, 0].min())) - 6)
    by0 = max(0, int(math.floor(dst_pts[:, 1].min())) - 6)
    bx1 = min(w, int(math.ceil(dst_pts[:, 0].max())) + 6)
    by1 = min(h, int(math.ceil(dst_pts[:, 1].max())) + 6)
    bw_sub, bh_sub = bx1 - bx0, by1 - by0
    if bw_sub <= 2 or bh_sub <= 2:
        return False

    m_sub = M.copy()
    m_sub[0, 2] -= float(bx0)
    m_sub[1, 2] -= float(by0)

    warped_bgr = cv2.warpAffine(
        donor.patch_bgr,
        m_sub,
        (bw_sub, bh_sub),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )
    warped_alpha = cv2.warpAffine(
        donor.patch_alpha,
        m_sub,
        (bw_sub, bh_sub),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.0,
    )

    warped_f = warped_bgr.astype(np.float32)
    smooth_f = cv2.GaussianBlur(warped_f, (7, 7), 1.6)
    detail_bgr = warped_f - smooth_f
    warped_y = compute_ironbow_luminance(smooth_f)
    delta_y = warped_y - float(donor.src_panel_y)

    if donor.cls_id == 3:
        # ModuleOpenCircuit: toàn bộ bề mặt module ấm đồng nhất cao hơn mặt kính lân cận ΔY ∈ [+24, +52]
        scale_dy = float(np_rng.uniform(0.88, 1.10))
        shifted_dy = np.maximum(delta_y * scale_dy, 24.0)
        target_y = np.clip(dst_panel_y + shifted_dy, 0.0, 222.0)
    else:
        # MultiHotSpot / Bypass: phần cell nguội khớp mượt với nền dãy pin đích, phần điểm nóng giữ đỉnh nhiệt cao
        scale_dy = float(np_rng.uniform(0.92, 1.08))
        shifted_y = dst_panel_y + delta_y * scale_dy
        hot_w = np.clip((warped_y - 165.0) / 45.0, 0.0, 1.0)
        target_y = np.clip((1.0 - hot_w) * shifted_y + hot_w * np.maximum(shifted_y, warped_y), 0.0, 255.0)

    lut_bgr = ironbow_lut[np.clip(np.round(target_y), 0, 255).astype(np.int32)].astype(np.float32)
    calibrated_bgr = np.clip(lut_bgr + 0.85 * detail_bgr, 0.0, 255.0)

    a3 = np.clip(warped_alpha[:, :, None], 0.0, 1.0)
    sub_dst = dst_img[by0:by1, bx0:bx1].astype(np.float32)
    blended = a3 * calibrated_bgr + (1.0 - a3) * sub_dst
    dst_img[by0:by1, bx0:bx1] = np.clip(blended, 0.0, 255.0).astype(np.uint8)
    assert max_orthogonal_angle_deviation_deg(dst_pts) < 1e-2, "Vi phạm góc vuông 90° OBB!"
    return True


def _build_paste_candidate_centers(
    existing_items: List[Tuple[int, np.ndarray]],
    dst_long: float,
    dst_short: float,
    u_vec: np.ndarray,
    v_vec: np.ndarray,
    w: int,
    h: int,
    max_trials: int,
    rng: random.Random,
) -> List[Tuple[float, float]]:
    candidate_centers: List[Tuple[float, float]] = []
    if existing_items:
        anchor_centers = [pts.mean(axis=0) for _, pts in existing_items]
        for _ in range(max_trials // 2 + 12):
            ac = anchor_centers[rng.randrange(len(anchor_centers))]
            k_col = rng.choice([-6, -5, -4, -3, -2, 2, 3, 4, 5, 6])
            m_row = rng.choice([0, 0, -1, 1])
            step_v = float(k_col) * dst_short * float(rng.uniform(1.03, 1.07))
            step_u = float(m_row) * dst_long * float(rng.uniform(1.01, 1.05))
            pos = ac + step_v * v_vec + step_u * u_vec
            candidate_centers.append((float(pos[0] + rng.uniform(-1.2, 1.2)), float(pos[1] + rng.uniform(-1.2, 1.2))))

    while len(candidate_centers) < max_trials:
        candidate_centers.append((float(rng.uniform(0.14 * w, 0.86 * w)), float(rng.uniform(0.14 * h, 0.86 * h))))
    return candidate_centers


def _find_valid_cluster_slots(
    dst_img: np.ndarray,
    base_c: np.ndarray,
    req_k: int,
    col_pitch: float,
    v_vec: np.ndarray,
    dst_long: float,
    dst_short: float,
    dst_ang: float,
    w: int,
    h: int,
    expanded_existing: List[np.ndarray],
) -> Optional[List[Tuple[np.ndarray, float]]]:
    slot_specs: List[Tuple[np.ndarray, float]] = []
    for j in range(req_k):
        cj = base_c + float(j) * col_pitch * v_vec
        pts_j = build_oriented_rect_points(float(cj[0]), float(cj[1]), dst_long, dst_short, dst_ang)
        if (
            pts_j[:, 0].min() < 4.0
            or pts_j[:, 0].max() > (w - 5.0)
            or pts_j[:, 1].min() < 4.0
            or pts_j[:, 1].max() > (h - 5.0)
        ):
            return None

        exp_j = expand_polygon_from_center(pts_j, scale=1.08)
        if any(polygons_intersect(exp_j, ex_poly) for ex_poly in expanded_existing):
            return None

        ok_surf, panel_y = is_valid_ironbow_panel_surface(dst_img, pts_j)
        if not ok_surf:
            return None
        slot_specs.append((pts_j, panel_y))
    return slot_specs if len(slot_specs) >= req_k else None


def _apply_cluster_paste(
    dst_img: np.ndarray,
    slot_specs: List[Tuple[np.ndarray, float]],
    lead_donor: OBBPatchDonor,
    donors_pool: Sequence[OBBPatchDonor],
    ironbow_lut: np.ndarray,
    rng: random.Random,
    np_rng: np.random.Generator,
    existing_items: List[Tuple[int, np.ndarray]],
    expanded_existing: List[np.ndarray],
) -> int:
    pasted_now = 0
    for j, (pts_j, panel_y) in enumerate(slot_specs):
        d_j = lead_donor if j == 0 else rng.choice(donors_pool)
        if _warp_and_blend_calibrated_donor(dst_img, pts_j, panel_y, d_j, ironbow_lut, np_rng):
            existing_items.append((d_j.cls_id, pts_j))
            expanded_existing.append(expand_polygon_from_center(pts_j, scale=1.14))
            pasted_now += 1
    return pasted_now


def paste_obb_donor_onto_image(
    dst_img: np.ndarray,
    existing_items: List[Tuple[int, np.ndarray]],
    donors_pool: Sequence[OBBPatchDonor],
    dst_agl_m: float,
    dominant_ang_deg: Optional[float],
    ironbow_lut: np.ndarray,
    rng: random.Random,
    np_rng: np.random.Generator,
    cluster_size: int = 1,
    max_trials: int = 75,
) -> int:
    """
    Dán `cluster_size` tấm pin lỗi liền kề dọc theo trục hàng pin `v_vec` (`shear=0`, `perspective=0`, góc vuông 90°):
      - Với `3: ModuleOpenCircuit`, `cluster_size ∈ {2, 3}` mô phỏng chính xác hiện tượng hở mạch chuỗi/cụm module
        liền kề ngoài thực địa (như các ảnh `0119_T`, `0192_T`, `0184_T`), thay vì dán 1 ô lẻ loi phi vật lý.
      - Trả về số lượng hộp đã dán thành công (`0 .. cluster_size`).
    """
    if not donors_pool:
        return 0
    h, w = dst_img.shape[:2]
    lead_donor = rng.choice(donors_pool)
    agl_ratio = float(np.clip(lead_donor.agl_m / max(dst_agl_m, 15.0), 0.78, 1.38))
    iso_scale = agl_ratio * float(rng.uniform(0.96, 1.04))

    dst_long = lead_donor.box_w_px * iso_scale
    dst_short = lead_donor.box_h_px * iso_scale

    base_ang = dominant_ang_deg if dominant_ang_deg is not None else -88.0
    flip_180 = 180.0 if rng.random() < 0.5 else 0.0
    dst_ang = base_ang + flip_180 + float(rng.uniform(-1.2, 1.2))

    rad = math.radians(base_ang)
    u_vec = np.array([math.cos(rad), math.sin(rad)], dtype=np.float32)    # trục cạnh dài tấm pin
    v_vec = np.array([-math.sin(rad), math.cos(rad)], dtype=np.float32)   # trục kéo dài của hàng pin

    candidate_centers = _build_paste_candidate_centers(
        existing_items, dst_long, dst_short, u_vec, v_vec, w, h, max_trials, rng
    )
    expanded_existing = [expand_polygon_from_center(pts, scale=1.14) for _, pts in existing_items]
    col_pitch = dst_short * float(rng.uniform(1.03, 1.07))

    # Ưu tiên thử dán đủ cụm `cluster_size` tấm liền kề trước; nếu chật chỗ mới lùi xuống 1 tấm
    target_sizes = [cluster_size, 1] if cluster_size > 1 else [1]
    for req_k in target_sizes:
        for cx, cy in candidate_centers[:max_trials]:
            slot_specs = _find_valid_cluster_slots(
                dst_img, np.array([cx, cy], dtype=np.float32), req_k, col_pitch,
                v_vec, dst_long, dst_short, dst_ang, w, h, expanded_existing,
            )
            if slot_specs is None:
                continue
            pasted_now = _apply_cluster_paste(
                dst_img, slot_specs, lead_donor, donors_pool, ironbow_lut, rng, np_rng, existing_items, expanded_existing
            )
            if pasted_now > 0:
                return pasted_now

    return 0


def copy_split_pair(src_img: Path, src_lbl: Path, dst_split_dir: Path) -> None:
    img_dst = dst_split_dir / "images" / src_img.name
    lbl_dst = dst_split_dir / "labels" / f"{src_img.stem}.txt"
    img_dst.parent.mkdir(parents=True, exist_ok=True)
    lbl_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_img, img_dst)
    if src_lbl.exists():
        # Chuẩn hóa mọi dòng 5-cột HBB (nếu lẫn trong nhãn gốc) sang 9-cột OBB
        out_lines: List[str] = []
        for ln in src_lbl.read_text(encoding="utf-8").splitlines():
            parts = ln.strip().split()
            if len(parts) == 9:
                out_lines.append(" ".join(parts))
            elif len(parts) == 5:
                cid = parts[0]
                xc, yc, bw, bh = [float(v) for v in parts[1:]]
                x1, y1 = max(0.0, min(1.0, xc - 0.5 * bw)), max(0.0, min(1.0, yc - 0.5 * bh))
                x2, y2 = max(0.0, min(1.0, xc + 0.5 * bw)), max(0.0, min(1.0, yc + 0.5 * bh))
                if (x2 - x1) > 1e-4 and (y2 - y1) > 1e-4:
                    out_lines.append(
                        f"{cid} {x1:.6f} {y1:.6f} {x2:.6f} {y1:.6f} {x2:.6f} {y2:.6f} {x1:.6f} {y2:.6f}"
                    )
        lbl_dst.write_text(("\n".join(out_lines) + "\n") if out_lines else "", encoding="utf-8")
    else:
        lbl_dst.write_text("", encoding="utf-8")


def create_rescaled_42m_rgb_eval(
    src_31m_imgs: Sequence[Path],
    src_lbl_dir: Path,
    dst_split_dir: Path,
    scale_factor: float = 31.0 / 42.0,
) -> int:
    """
    Sinh tập kiểm định độ phân giải tương đương 42m (`scale = 31.0 / 42.0 = 0.7381`) từ các ảnh
    chụp thẳng đứng Nadir `TN19 31M` trong tập `test` của AI 2A (phục vụ đánh giá đủ 3 tầng độ cao
    `31m / 35m / 42m` khi bộ nhãn RGB gốc chỉ có dải 30-35m). Giữ nguyên tỷ lệ đẳng hướng 90° (`P=K`).
    """
    img_out_dir = dst_split_dir / "images"
    lbl_out_dir = dst_split_dir / "labels"
    img_out_dir.mkdir(parents=True, exist_ok=True)
    lbl_out_dir.mkdir(parents=True, exist_ok=True)

    count = 0
    for img_p in src_31m_imgs:
        img = cv2.imread(str(img_p))
        if img is None:
            continue
        h, w = img.shape[:2]
        nw = max(16, int(round(w * scale_factor)))
        nh = max(16, int(round(h * scale_factor)))
        x_off = (w - nw) // 2
        y_off = (h - nh) // 2

        resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
        canvas = np.full_like(img, int(np.median(img)), dtype=np.uint8)
        canvas[y_off : y_off + nh, x_off : x_off + nw] = resized

        lbl_p = src_lbl_dir / f"{img_p.stem}.txt"
        items = parse_yolo_obb_file(lbl_p, w, h)
        scaled_items: List[Tuple[int, np.ndarray]] = []
        sx = float(nw) / float(w)
        sy = float(nh) / float(h)
        for cls_id, pts in items:
            p2 = pts.copy()
            p2[:, 0] = p2[:, 0] * sx + float(x_off)
            p2[:, 1] = p2[:, 1] * sy + float(y_off)
            scaled_items.append((cls_id, p2))

        stem_out = f"{img_p.stem}_gsd42m"
        cv2.imwrite(str(img_out_dir / f"{stem_out}.jpg"), canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        (lbl_out_dir / f"{stem_out}.txt").write_text(format_yolo_obb_lines(scaled_items, w, h), encoding="utf-8")
        count += 1
    return count


def count_split_boxes(lbl_dir: Path, num_classes: int) -> dict:
    img_files = (
        [p for p in (lbl_dir.parent / "images").iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
        if (lbl_dir.parent / "images").exists()
        else []
    )
    cls_counts = Counter()
    empty_files = 0
    for txt_p in sorted(lbl_dir.glob("*.txt")):
        lines = [ln.strip() for ln in txt_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            empty_files += 1
            continue
        for ln in lines:
            parts = ln.split()
            if len(parts) in (5, 9):
                cls_counts[int(parts[0])] += 1
    return {
        "images": len(img_files),
        "empty_background_images": empty_files,
        "total_boxes": int(sum(cls_counts.values())),
        "per_class": {str(c): int(cls_counts[c]) for c in range(num_classes)},
    }


def write_colab_yaml(
    yaml_path: Path,
    colab_root: str,
    train_rel: str,
    val_rel: str,
    test_rel: str,
    names: List[str],
) -> None:
    names_lines = "\n".join(f"  {i}: {name}" for i, name in enumerate(names))
    content = (
        f"path: {colab_root}\n"
        f"train: {train_rel}\n"
        f"val: {val_rel}\n"
        f"test: {test_rel}\n"
        f"nc: {len(names)}\n"
        f"names:\n{names_lines}\n"
    )
    yaml_path.write_text(content, encoding="utf-8")


def zip_directory(folder: Path, zip_path: Path) -> float:
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fp in sorted(folder.rglob("*")):
            if fp.is_file():
                zf.write(fp, arcname=fp.relative_to(folder.parent).as_posix())
    size_mb = round(zip_path.stat().st_size / (1024.0 * 1024.0), 2)
    print(f"  [ZIP] {zip_path} ({size_mb} MB)")
    return size_mb


def _copy_and_stratify_ai2a_split(
    split: str,
    meta_by_name: Dict[str, dict],
    full_dir: Path,
    sub_dir: Path,
    rng: random.Random,
    tn19_test_31m_imgs: List[Path],
) -> None:
    img_files = sorted((AI2A_SRC_DIR / split / "images").glob("*"))
    lbl_dir = AI2A_SRC_DIR / split / "labels"

    strata: Dict[Tuple[str, str], List[Path]] = defaultdict(list)
    for img_p in img_files:
        m = meta_by_name.get(img_p.name, {})
        plant = m.get("plant_code", "UNK")
        agl = float(m.get("recorded_agl_m", 31.0))
        alt_tier = "31m" if agl < 33.0 else "35m"
        strata[(plant, alt_tier)].append(img_p)

        # Copy vào bản Full
        copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / split)

        if split == "test":
            copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / f"test_{alt_tier}")
            if plant == "TN19" and alt_tier == "31m":
                tn19_test_31m_imgs.append(img_p)

    # Lấy mẫu Stratified Subset 30% cố định seed=42
    for key in sorted(strata.keys()):
        grp = strata[key]
        k = max(1, int(round(len(grp) * SUBSET_RATIO)))
        chosen = sorted(rng.sample(grp, min(k, len(grp))))
        for img_p in chosen:
            copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", sub_dir / split)


def prepare_ai2a_rgb(out_base: Path, make_zips: bool = True) -> dict:
    print(f"\n{BANNER_LINE}")
    print("[1/2] Chuẩn bị bộ dữ liệu AI 2A (RGB Panel YOLO-OBB, 1024x1024)")
    print(BANNER_LINE)
    rng = random.Random(SEED)

    meta_by_name: Dict[str, dict] = {}
    with AI2A_MANIFEST.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            meta_by_name[row["labeled_filename"]] = row

    sub_dir = out_base / "ai2a_rgb_subset30"
    full_dir = out_base / "ai2a_rgb_full"
    for d in (sub_dir, full_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    tn19_test_31m_imgs: List[Path] = []
    for split in ("train", "valid", "test"):
        _copy_and_stratify_ai2a_split(split, meta_by_name, full_dir, sub_dir, rng, tn19_test_31m_imgs)

    n_42m_sim = create_rescaled_42m_rgb_eval(
        [full_dir / "test_31m" / "images" / p.name for p in tn19_test_31m_imgs],
        full_dir / "test_31m" / "labels",
        full_dir / "test_42m",
        scale_factor=31.0 / 42.0,
    )

    write_colab_yaml(
        sub_dir / "colab_subset30.yaml",
        "/content/ai2a_rgb_subset30",
        TRAIN_IMAGES_REL,
        VALID_IMAGES_REL,
        TEST_IMAGES_REL,
        ["solar_panel"],
    )
    write_colab_yaml(
        full_dir / "colab_full.yaml",
        "/content/ai2a_rgb_full",
        TRAIN_IMAGES_REL,
        VALID_IMAGES_REL,
        TEST_IMAGES_REL,
        ["solar_panel"],
    )
    for tier in ("31m", "35m", "42m"):
        write_colab_yaml(
            full_dir / f"colab_eval_{tier}.yaml",
            "/content/ai2a_rgb_full",
            TRAIN_IMAGES_REL,
            VALID_IMAGES_REL,
            f"test_{tier}/images",
            ["solar_panel"],
        )

    zips = {}
    if make_zips:
        zips["subset30_zip_mb"] = zip_directory(sub_dir, out_base / "ai2a_rgb_subset30.zip")
        zips["full_zip_mb"] = zip_directory(full_dir, out_base / "ai2a_rgb_full.zip")

    return {
        "subset30": {sp: count_split_boxes(sub_dir / sp / "labels", 1) for sp in ("train", "valid", "test")},
        "full": {
            sp: count_split_boxes(full_dir / sp / "labels", 1)
            for sp in ("train", "valid", "test", "test_31m", "test_35m", "test_42m")
        },
        "test_42m_note": f"GSD-rescaled 42m (scale=31/42) from {n_42m_sim} TN19 31m nadir test frames",
        "zips": zips,
    }


def _classify_agl_tier(agl: float) -> str:
    if agl < 33.0:
        return "31m"
    if agl < 38.5:
        return "35m"
    return "42m"


def _select_cp_recipients(
    img_files: List[Path],
    meta_by_name: Dict[str, dict],
    n_aug_images: int,
    seed: int,
    rng: random.Random,
) -> List[Path]:
    recipients_by_tier: Dict[str, List[Path]] = defaultdict(list)
    for img_p in img_files:
        m = meta_by_name.get(img_p.name, {})
        if m.get("uav_camera_model", "DJI_ZH20T") != "DJI_ZH20T":
            continue
        if int(m.get("num_fault_boxes", 0)) > 8:
            continue
        tier = _classify_agl_tier(float(m.get("recorded_agl_m", 35.0)))
        recipients_by_tier[tier].append(img_p)

    # Phân bổ trọng số ưu tiên tầng 42m (45%) & 35m (35%) & 31m (20%) khớp phân bố quy mô vật lý
    tier_weights = [("42m", 0.45), ("35m", 0.35), ("31m", 0.20)]
    chosen_recipients: List[Path] = []
    for t_name, w_ratio in tier_weights:
        pool = recipients_by_tier.get(t_name, [])
        if not pool:
            continue
        q = max(1, int(round(n_aug_images * w_ratio)))
        for i in range(q + 4):
            chosen_recipients.append(pool[(i * 7 + seed) % len(pool)])
    rng.shuffle(chosen_recipients)
    return chosen_recipients[:n_aug_images]


def _augment_single_cp_recipient(
    idx: int,
    rec_img_p: Path,
    src_train_lbl_dir: Path,
    dst_train_dir: Path,
    meta_by_name: Dict[str, dict],
    oc_donors: Sequence[OBBPatchDonor],
    mh_donors: Sequence[OBBPatchDonor],
    bp_donors: Sequence[OBBPatchDonor],
    ironbow_lut: np.ndarray,
    rng: random.Random,
    np_rng: np.random.Generator,
    pasted_counts: Counter,
) -> bool:
    img = cv2.imread(str(rec_img_p))
    if img is None:
        return False
    h, w = img.shape[:2]
    items = parse_yolo_obb_file(src_train_lbl_dir / f"{rec_img_p.stem}.txt", w, h)
    dom_ang = estimate_dominant_long_edge_angle_deg(items)
    dst_agl = float(meta_by_name.get(rec_img_p.name, {}).get("recorded_agl_m", 35.0))

    pasted_any = False
    # Dán 1 cụm liền kề 2 tấm (hoặc 3 tấm ở 42m) cho ModuleOpenCircuit trên 75% ảnh CP
    if rng.random() < 0.78:
        c_sz = rng.choice([2, 2, 3]) if dst_agl >= 34.0 else rng.choice([1, 2])
        n_added_oc = paste_obb_donor_onto_image(
            img, items, oc_donors, dst_agl, dom_ang, ironbow_lut, rng, np_rng, cluster_size=c_sz
        )
        if n_added_oc > 0:
            pasted_counts[3] += n_added_oc
            pasted_any = True

    # Dán bổ trợ 1 mẫu MultiHotSpot (lớp khó dễ nhầm với SingleHotSpot)
    if mh_donors and rng.random() < 0.75:
        n_added_mh = paste_obb_donor_onto_image(
            img, items, mh_donors, dst_agl, dom_ang, ironbow_lut, rng, np_rng, cluster_size=1
        )
        if n_added_mh > 0:
            pasted_counts[1] += n_added_mh
            pasted_any = True

    # Dán nhẹ 0-1 mẫu Bypass
    if bp_donors and rng.random() < 0.55:
        n_added_bp = paste_obb_donor_onto_image(
            img, items, bp_donors, dst_agl, dom_ang, ironbow_lut, rng, np_rng, cluster_size=1
        )
        if n_added_bp > 0:
            pasted_counts[2] += n_added_bp
            pasted_any = True

    if not pasted_any:
        return False

    out_stem = f"{rec_img_p.stem}_cpaug{idx:04d}"
    cv2.imwrite(str(dst_train_dir / "images" / f"{out_stem}.jpg"), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    (dst_train_dir / "labels" / f"{out_stem}.txt").write_text(format_yolo_obb_lines(items, w, h), encoding="utf-8")
    return True


def _build_agc_jobs(
    img_files: List[Path],
    src_train_lbl_dir: Path,
    meta_by_name: Dict[str, dict],
    n_agc_images: int,
    seed: int,
    rng: random.Random,
) -> List[Tuple[Path, bool]]:
    empty_pool: List[Path] = []
    pos_dark_pool: List[Path] = []
    for img_p in img_files:
        lbl_p = src_train_lbl_dir / f"{img_p.stem}.txt"
        has_lbl = lbl_p.exists() and bool(lbl_p.read_text(encoding="utf-8").strip())
        if not has_lbl:
            empty_pool.append(img_p)
        else:
            m = meta_by_name.get(img_p.name, {})
            if int(m.get("cnt_SingleHotSpot", 0)) + int(m.get("cnt_MultiHotSpot", 0)) > 0:
                pos_dark_pool.append(img_p)

    n_empty_target = n_agc_images // 2 if empty_pool else 0
    n_pos_target = n_agc_images - n_empty_target

    agc_jobs: List[Tuple[Path, bool]] = [
        (empty_pool[(i * 3 + seed) % len(empty_pool)], True) for i in range(n_empty_target)
    ]
    if pos_dark_pool:
        rng.shuffle(pos_dark_pool)
        for i in range(n_pos_target):
            agc_jobs.append((pos_dark_pool[i % len(pos_dark_pool)], False))
    return agc_jobs


def _flip_obb_items(
    aug_im: np.ndarray,
    items: List[Tuple[int, np.ndarray]],
    w: int,
    h: int,
    do_fliplr: bool,
    do_flipud: bool,
) -> np.ndarray:
    if do_fliplr:
        aug_im = cv2.flip(aug_im, 1)
        for k_it, (cid, pts) in enumerate(items):
            p2 = pts.copy()
            p2[:, 0] = float(w) - p2[:, 0]
            items[k_it] = (cid, order_box_points_clockwise(p2))
    if do_flipud:
        aug_im = cv2.flip(aug_im, 0)
        for k_it, (cid, pts) in enumerate(items):
            p2 = pts.copy()
            p2[:, 1] = float(h) - p2[:, 1]
            items[k_it] = (cid, order_box_points_clockwise(p2))
    return aug_im


def _run_agc_window_shift_augmentation(
    img_files: List[Path],
    src_train_lbl_dir: Path,
    dst_train_dir: Path,
    meta_by_name: Dict[str, dict],
    ironbow_lut: np.ndarray,
    n_agc_images: int,
    seed: int,
    rng: random.Random,
) -> int:
    if n_agc_images <= 0:
        return 0
    agc_jobs = _build_agc_jobs(img_files, src_train_lbl_dir, meta_by_name, n_agc_images, seed, rng)
    created_agc_imgs = 0
    for idx, (src_p, is_empty_frame) in enumerate(agc_jobs):
        im = cv2.imread(str(src_p))
        if im is None:
            continue
        h, w = im.shape[:2]
        items = [] if is_empty_frame else parse_yolo_obb_file(src_train_lbl_dir / f"{src_p.stem}.txt", w, h)

        gamma = float(rng.uniform(0.54, 0.72))
        gain = float(rng.uniform(0.80, 0.92))
        offset = float(rng.uniform(0.13, 0.24))
        aug_im = apply_ironbow_agc_window_shift(im, ironbow_lut, gamma=gamma, gain=gain, offset=offset)

        # Lật gương bảo toàn tuyệt đối góc vuông 90° OBB để đa dạng hóa bố cục dãy pin
        do_fliplr = rng.random() < 0.5
        do_flipud = rng.random() < 0.5
        aug_im = _flip_obb_items(aug_im, items, w, h, do_fliplr, do_flipud)

        out_stem = f"{src_p.stem}_agcaug{idx:04d}"
        cv2.imwrite(str(dst_train_dir / "images" / f"{out_stem}.jpg"), aug_im, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        (dst_train_dir / "labels" / f"{out_stem}.txt").write_text(
            format_yolo_obb_lines(items, w, h) if items else "",
            encoding="utf-8",
        )
        created_agc_imgs += 1
    return created_agc_imgs


def generate_copypaste_train_set(
    src_train_img_dir: Path,
    src_train_lbl_dir: Path,
    dst_train_dir: Path,
    meta_by_name: Dict[str, dict],
    n_aug_images: int,
    n_agc_images: int,
    seed: int = SEED,
) -> dict:
    """
    Sao chép ảnh `src_train` sang `dst_train` và thực hiện 02 phép tăng cường vật lý không rò rỉ dữ liệu:
      1) `Ironbow ΔY Contiguous OBB Copy-Paste` (`n_aug_images` ảnh):
         - Dán theo cụm liền kề `2-3` module dọc hàng pin cho `3: ModuleOpenCircuit` (hiệu chỉnh độ chênh nhiệt
           tương đối `ΔY` theo `Ironbow LUT`, giữ tỷ lệ nhân bản vừa phải `~3.5x-7.5x` để chống học vẹt mẫu gốc).
         - Dán bổ trợ có kiểm soát cho `1: MultiHotSpot` và `2: Bypass`.
      2) `Ironbow AGC Window-Shift Augmentation` (`n_agc_images` ảnh):
         - Biến đổi đơn điệu phổ chói Ironbow trên các ảnh `Normal (CoA 1)` rỗng và ảnh có lỗi điểm nóng từ `src_train`
           để dạy mạng bất biến với hiệu ứng tự động căng tương phản vàng cam (AGC) khi bay qua vùng nền lạnh.
    """
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    img_files = [
        p for p in sorted(src_train_img_dir.glob("*"))
        if p.suffix.lower() in IMAGE_EXTENSIONS
    ]
    for img_p in img_files:
        copy_split_pair(img_p, src_train_lbl_dir / f"{img_p.stem}.txt", dst_train_dir)

    ironbow_lut = build_empirical_ironbow_lut(src_train_img_dir)
    donors = extract_rare_class_donors(src_train_img_dir, src_train_lbl_dir, meta_by_name, rng=rng)
    mh_donors = donors.get(1, [])
    bp_donors = donors.get(2, [])
    oc_donors = donors.get(3, [])
    print(
        f"  [Donor Bank] Trích xuất từ Train: ModuleOpenCircuit={len(oc_donors)}, "
        f"Bypass={len(bp_donors)}, MultiHotSpot={len(mh_donors)}"
    )

    created_cp_imgs = 0
    pasted_counts = Counter()

    # --- PHẦN 1: IRONBOW ΔY CONTIGUOUS OBB COPY-PASTE ---
    if oc_donors and n_aug_images > 0:
        chosen_recipients = _select_cp_recipients(img_files, meta_by_name, n_aug_images, seed, rng)
        for idx, rec_img_p in enumerate(chosen_recipients):
            if _augment_single_cp_recipient(
                idx, rec_img_p, src_train_lbl_dir, dst_train_dir, meta_by_name,
                oc_donors, mh_donors, bp_donors, ironbow_lut, rng, np_rng, pasted_counts,
            ):
                created_cp_imgs += 1

    # --- PHẦN 2: IRONBOW AGC WINDOW-SHIFT AUGMENTATION (CHỐNG BÁO ĐỘNG GIẢ VÙNG CĂNG MÀU AGC) ---
    created_agc_imgs = _run_agc_window_shift_augmentation(
        img_files, src_train_lbl_dir, dst_train_dir, meta_by_name, ironbow_lut, n_agc_images, seed, rng
    )

    return {
        "augmented_copypaste_images": created_cp_imgs,
        "augmented_agc_window_images": created_agc_imgs,
        "augmented_images_created": created_cp_imgs + created_agc_imgs,
        "pasted_ModuleOpenCircuit": int(pasted_counts[3]),
        "pasted_Bypass": int(pasted_counts[2]),
        "pasted_MultiHotSpot": int(pasted_counts[1]),
    }


def _route_ai2b_test_tier_folder(agl: float, plant: str) -> str:
    if agl < 25.0:
        return "test_20m"
    if agl < 33.0:
        return "test_31m"
    if agl < 38.0:
        return "test_35m"
    return "test_39m_tt12" if plant == "TT12" else "test_42m"


def _copy_ai2b_full_val_test(full_dir: Path, meta_by_name: Dict[str, dict]) -> None:
    for split in ("valid", "test"):
        img_files = sorted((AI2B_SRC_DIR / split / "images").glob("*"))
        lbl_dir = AI2B_SRC_DIR / split / "labels"
        for img_p in img_files:
            copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / split)
            if split == "test":
                m_info = meta_by_name.get(img_p.name, {})
                agl = float(m_info.get("recorded_agl_m", 35.0))
                plant = m_info.get("plant_code", "TN19")
                tier_dir = _route_ai2b_test_tier_folder(agl, plant)
                copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / tier_dir)


def _classify_ai2b_rare_tag(m: dict) -> str:
    if int(m.get("cnt_Bypass", 0)) > 0:
        return "bypass"
    if int(m.get("num_fault_boxes", 0)) == 0:
        return "normal"
    return "hotspot"


def _build_ai2b_stratified_subset(
    sub_dir: Path, meta_by_name: Dict[str, dict], rng: random.Random
) -> None:
    for split, sub_target_name in [("train", "train_raw"), ("valid", "valid"), ("test", "test")]:
        img_files = sorted((AI2B_SRC_DIR / split / "images").glob("*"))
        lbl_dir = AI2B_SRC_DIR / split / "labels"

        must_keep: List[Path] = []
        strata: Dict[Tuple[str, str, str], List[Path]] = defaultdict(list)

        for img_p in img_files:
            m = meta_by_name.get(img_p.name, {})
            if int(m.get("cnt_ModuleOpenCircuit", 0)) > 0:
                must_keep.append(img_p)
                continue
            rare_tag = _classify_ai2b_rare_tag(m)
            key = (m.get("plant_code", "TN19"), m.get("flight_tier", "UNK"), rare_tag)
            strata[key].append(img_p)

        chosen: List[Path] = list(must_keep)
        for key in sorted(strata.keys()):
            grp = strata[key]
            k = max(1, int(round(len(grp) * SUBSET_RATIO)))
            chosen.extend(rng.sample(grp, min(k, len(grp))))

        for img_p in sorted(chosen):
            copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", sub_dir / sub_target_name)


def prepare_ai2b_thermal(out_base: Path, make_zips: bool = True) -> dict:
    print(f"\n{BANNER_LINE}")
    print("[2/2] Chuẩn bị bộ dữ liệu AI 2B (Thermal 4-Class OBB + Ironbow ΔY Copy-Paste)")
    print(BANNER_LINE)
    rng = random.Random(SEED)

    meta_by_name: Dict[str, dict] = {}
    with AI2B_MANIFEST.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            meta_by_name[row["labeled_filename"]] = row

    sub_dir = out_base / "ai2b_thermal_subset30"
    full_dir = out_base / "ai2b_thermal_full_copypaste"
    for d in (sub_dir, full_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    # 1. Copy valid & test cho Full + chia tập đánh giá phân tách rõ:
    #    - 3 độ cao chuẩn cùng cảm biến DJI_ZH20T: `test_31m` (272 ảnh), `test_35m` (65 ảnh), `test_42m` (72 ảnh TN19 42M)
    #    - 2 tập kiểm thử chéo trang trại / chéo cảm biến: `test_39m_tt12` (56 ảnh TT12 39M), `test_20m` (11 ảnh BIM2 M2EA 20M)
    #    Tổng cộng: 11 + 272 + 65 + 72 + 56 = 476 ảnh (bao phủ 100% tập Test độc lập cách ly 15m).
    _copy_ai2b_full_val_test(full_dir, meta_by_name)

    # 2. Tạo Stratified Subset 30% (bảo toàn 100% ảnh chứa lớp hiếm ModuleOpenCircuit trong train & test)
    _build_ai2b_stratified_subset(sub_dir, meta_by_name, rng)

    # 3. Sinh Ironbow ΔY Contiguous Copy-Paste + AGC Window-Shift cho cả Subset30 và Full
    print("  -> Đang sinh Ironbow ΔY Copy-Paste + AGC Shift cho Subset 30% (`train_copypaste`)...")
    sub_cp_stats = generate_copypaste_train_set(
        sub_dir / "train_raw" / "images",
        sub_dir / "train_raw" / "labels",
        sub_dir / "train_copypaste",
        meta_by_name,
        n_aug_images=48,
        n_agc_images=28,
        seed=SEED,
    )

    print("  -> Đang sinh Ironbow ΔY Copy-Paste + AGC Shift cho Full Train (`ai2b_thermal_full_copypaste/train`)...")
    full_cp_stats = generate_copypaste_train_set(
        AI2B_SRC_DIR / "train" / "images",
        AI2B_SRC_DIR / "train" / "labels",
        full_dir / "train",
        meta_by_name,
        n_aug_images=110,
        n_agc_images=90,
        seed=SEED,
    )

    cls_names = [THERMAL_CLASS_NAMES[i] for i in range(4)]
    write_colab_yaml(
        sub_dir / "colab_subset30_raw.yaml",
        "/content/ai2b_thermal_subset30",
        "train_raw/images",
        VALID_IMAGES_REL,
        TEST_IMAGES_REL,
        cls_names,
    )
    write_colab_yaml(
        sub_dir / "colab_subset30_copypaste.yaml",
        "/content/ai2b_thermal_subset30",
        "train_copypaste/images",
        VALID_IMAGES_REL,
        TEST_IMAGES_REL,
        cls_names,
    )
    write_colab_yaml(
        full_dir / "colab_full_copypaste.yaml",
        "/content/ai2b_thermal_full_copypaste",
        TRAIN_IMAGES_REL,
        VALID_IMAGES_REL,
        TEST_IMAGES_REL,
        cls_names,
    )
    eval_tiers = ("20m", "31m", "35m", "42m", "39m_tt12")
    for tier in eval_tiers:
        write_colab_yaml(
            full_dir / f"colab_eval_{tier}.yaml",
            "/content/ai2b_thermal_full_copypaste",
            TRAIN_IMAGES_REL,
            VALID_IMAGES_REL,
            f"test_{tier}/images",
            cls_names,
        )

    zips = {}
    if make_zips:
        zips["subset30_zip_mb"] = zip_directory(sub_dir, out_base / "ai2b_thermal_subset30.zip")
        zips["full_copypaste_zip_mb"] = zip_directory(full_dir, out_base / "ai2b_thermal_full_copypaste.zip")

    return {
        "subset30": {
            "train_raw": count_split_boxes(sub_dir / "train_raw" / "labels", 4),
            "train_copypaste": count_split_boxes(sub_dir / "train_copypaste" / "labels", 4),
            "valid": count_split_boxes(sub_dir / "valid" / "labels", 4),
            "test": count_split_boxes(sub_dir / "test" / "labels", 4),
            "copypaste_stats": sub_cp_stats,
        },
        "full_copypaste": {
            sp: count_split_boxes(full_dir / sp / "labels", 4)
            for sp in ("train", "valid", "test", "test_20m", "test_31m", "test_35m", "test_42m", "test_39m_tt12")
        },
        "full_copypaste_stats": full_cp_stats,
        "zips": zips,
    }


def _resolve_safe_out_dir(raw_out_dir: Path) -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    resolved = (repo_root / raw_out_dir).resolve() if not raw_out_dir.is_absolute() else raw_out_dir.resolve()
    if not resolved.is_relative_to(repo_root):
        raise ValueError(f"Thư mục xuất dữ liệu nằm ngoài dự án: {resolved}")
    return resolved


def main() -> None:
    parser = argparse.ArgumentParser(description="Chuẩn bị dữ liệu Stratified Subset + OBB Copy-Paste cho Google Colab")
    parser.add_argument("--out-dir", type=Path, default=OUT_BASE_DIR, help="Thư mục xuất các gói dữ liệu Colab")
    parser.add_argument("--no-zip", action="store_true", help="Bỏ qua bước nén .zip (chỉ tạo cây thư mục)")
    parser.add_argument("--only", choices=["all", "ai2a", "ai2b"], default="all", help="Chỉ chạy 1 nhánh hoặc cả 2")
    args = parser.parse_args()

    out_dir = _resolve_safe_out_dir(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "colab_dataset_summary.json"
    summary: dict = {"seed": SEED, "subset_ratio": SUBSET_RATIO}
    if args.only != "all" and TRACKED_SUMMARY_JSON.exists():
        try:
            prev = json.loads(TRACKED_SUMMARY_JSON.read_text(encoding="utf-8"))
            if isinstance(prev, dict):
                summary.update(prev)
        except Exception:
            pass

    if args.only in ("all", "ai2a"):
        summary["ai2a_rgb"] = prepare_ai2a_rgb(out_dir, make_zips=not args.no_zip)
    elif (out_dir / "ai2a_rgb_full").exists():
        # Đồng bộ số hộp chuẩn hóa 9-cột thực tế của AI 2A nếu chỉ chạy lại nhánh AI 2B
        ai2a_sub = out_dir / "ai2a_rgb_subset30"
        ai2a_full = out_dir / "ai2a_rgb_full"
        if ai2a_sub.exists() and "ai2a_rgb" in summary:
            summary["ai2a_rgb"]["subset30"] = {
                sp: count_split_boxes(ai2a_sub / sp / "labels", 1) for sp in ("train", "valid", "test")
            }
            summary["ai2a_rgb"]["full"] = {
                sp: count_split_boxes(ai2a_full / sp / "labels", 1)
                for sp in ("train", "valid", "test", "test_31m", "test_35m", "test_42m")
            }

    if args.only in ("all", "ai2b"):
        summary["ai2b_thermal"] = prepare_ai2b_thermal(out_dir, make_zips=not args.no_zip)

    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    TRACKED_SUMMARY_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n{BANNER_LINE}")
    print(f"[HOÀN TẤT] Đã xuất báo cáo chuẩn bị dữ liệu tại: {out_json}")
    print(f"Các gói .zip sẵn sàng upload lên Google Drive nằm tại: {out_dir}")
    print(BANNER_LINE)


if __name__ == "__main__":
    main()
