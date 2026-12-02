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


@dataclass
class OBBPatchDonor:
    cls_id: int
    src_stem: str
    plant_code: str
    camera_model: str
    agl_m: float
    patch_bgr: np.ndarray
    patch_alpha: np.ndarray
    local_corners_px: np.ndarray  # shape (4, 2) float32 trong hệ tọa độ patch
    box_w_px: float
    box_h_px: float


def parse_yolo_obb_file(lbl_path: Path, img_w: int, img_h: int) -> List[Tuple[int, np.ndarray]]:
    """Đọc file nhãn YOLO-OBB -> danh sách `(cls_id, pts_px shape (4, 2))`."""
    items: List[Tuple[int, np.ndarray]] = []
    if not lbl_path.exists():
        return items
    for raw_line in lbl_path.read_text(encoding="utf-8").splitlines():
        parts = raw_line.strip().split()
        if len(parts) != 9:
            continue
        cls_id = int(parts[0])
        coords = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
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


def extract_rare_class_donors(
    train_img_dir: Path,
    train_lbl_dir: Path,
    meta_by_filename: Dict[str, dict],
    target_classes: Tuple[int, ...] = (2, 3),
    max_bypass_donors: int = 120,
    rng: Optional[random.Random] = None,
) -> Dict[int, List[OBBPatchDonor]]:
    """
    Trích xuất ngân hàng mẫu tấm pin lỗi hiếm (`2: Bypass`, `3: ModuleOpenCircuit`) CHỈ TỪ TẬP TRAIN.
    Loại bỏ mọi hộp bị cắt cụt sát mép ảnh (`< 1.5%` hoặc `> 98.5%`) để chỉ nhân bản tấm pin trọn vẹn.
    """
    if rng is None:
        rng = random.Random(SEED)

    donors: Dict[int, List[OBBPatchDonor]] = {c: [] for c in target_classes}
    img_paths = sorted(train_img_dir.glob("*"))

    for img_p in img_paths:
        if img_p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        lbl_p = train_lbl_dir / f"{img_p.stem}.txt"
        if not lbl_p.exists():
            continue

        raw_txt = lbl_p.read_text(encoding="utf-8").strip()
        if not raw_txt:
            continue
        has_target = any(int(line.split()[0]) in target_classes for line in raw_txt.splitlines() if len(line.split()) == 9)
        if not has_target:
            continue

        img = cv2.imread(str(img_p))
        if img is None:
            continue
        h, w = img.shape[:2]
        items = parse_yolo_obb_file(lbl_p, w, h)
        meta = meta_by_filename.get(img_p.name, {})
        plant_code = meta.get("plant_code", "TN19")
        cam_model = meta.get("uav_camera_model", "DJI_ZH20T")
        agl_m = float(meta.get("recorded_agl_m", 35.0))

        for cls_id, pts in items:
            if cls_id not in target_classes:
                continue
            # Lọc bỏ hộp chạm viền ảnh
            nx = pts[:, 0] / float(w)
            ny = pts[:, 1] / float(h)
            if nx.min() < 0.015 or nx.max() > 0.985 or ny.min() < 0.015 or ny.max() > 0.985:
                continue

            canon_pts, long_s, short_s, _ = canonicalize_rect_corners_long_short(pts)
            if short_s < 10.0 or long_s < 16.0:
                continue

            pad = 6
            x0 = max(0, int(math.floor(canon_pts[:, 0].min())) - pad)
            y0 = max(0, int(math.floor(canon_pts[:, 1].min())) - pad)
            x1 = min(w, int(math.ceil(canon_pts[:, 0].max())) + pad)
            y1 = min(h, int(math.ceil(canon_pts[:, 1].max())) + pad)
            if (x1 - x0) < 8 or (y1 - y0) < 8:
                continue

            patch_bgr = img[y0:y1, x0:x1].copy()
            local_pts = canon_pts - np.array([[x0, y0]], dtype=np.float32)

            mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
            cv2.fillConvexPoly(mask, np.round(local_pts).astype(np.int32), 255)
            alpha = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (5, 5), 1.4)
            # Giữ phần lõi bên trong tấm pin đậm đặc 1.0, chỉ làm mềm 2-3px rìa ngoài
            core_mask = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=1)
            alpha[core_mask > 0] = 1.0

            donors[cls_id].append(
                OBBPatchDonor(
                    cls_id=cls_id,
                    src_stem=img_p.stem,
                    plant_code=plant_code,
                    camera_model=cam_model,
                    agl_m=agl_m,
                    patch_bgr=patch_bgr,
                    patch_alpha=alpha,
                    local_corners_px=local_pts,
                    box_w_px=long_s,
                    box_h_px=short_s,
                )
            )

    if len(donors.get(2, [])) > max_bypass_donors:
        donors[2] = rng.sample(donors[2], max_bypass_donors)

    return donors


def is_valid_ironbow_panel_surface(dst_img: np.ndarray, dst_pts: np.ndarray) -> bool:
    """
    Kiểm tra phổ màu nhiệt DJI Ironbow bên trong đa giác ứng viên `dst_pts` để ĐẢM BẢO chỉ dán mẫu lỗi
    lên bề mặt kính tấm pin mặt trời khỏe mạnh (tím / hồng sẫm / đỏ cam dịu), TUYỆT ĐỐI KHÔNG dán đè lên:
      - Viền đen hoặc bầu trời/nền lạnh ngoài giàn pin (`mean_gray < 32` hoặc `dark_ratio > 0.15`).
      - Lối đi đất trống / sỏi cát bị nắng đốt nóng rực màu vàng sáng (`G > 120` & `R > 180` trong bảng màu Ironbow).
      - Rìa vắt ngang nửa tấm pin - nửa đường đất (`std_gray > 42.0`).
    """
    h, w = dst_img.shape[:2]
    x0 = max(0, int(math.floor(dst_pts[:, 0].min())))
    y0 = max(0, int(math.floor(dst_pts[:, 1].min())))
    x1 = min(w, int(math.ceil(dst_pts[:, 0].max())))
    y1 = min(h, int(math.ceil(dst_pts[:, 1].max())))
    if (x1 - x0) < 6 or (y1 - y0) < 6:
        return False

    roi = dst_img[y0:y1, x0:x1]
    poly_mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
    local_poly = np.round(dst_pts - np.array([[x0, y0]], dtype=np.float32)).astype(np.int32)
    cv2.fillConvexPoly(poly_mask, local_poly, 255)
    pix = roi[poly_mask > 0]
    if pix.shape[0] < 25:
        return False

    b = pix[:, 0].astype(np.float32)
    g = pix[:, 1].astype(np.float32)
    r = pix[:, 2].astype(np.float32)
    gray = 0.114 * b + 0.587 * g + 0.299 * r

    if float(gray.mean()) < 32.0:
        return False
    if float(np.mean(np.maximum(np.maximum(b, g), r) < 25.0)) > 0.15:
        return False
    if float(gray.std()) > 42.0:
        return False

    # Nhận diện bảng màu giả nhiệt Ironbow (kênh R và B chênh lệch rõ so với ảnh xám WhiteHot)
    if float(np.mean(np.abs(r - b))) > 8.0:
        # Đất trống nắng gắt trên Ironbow có màu vàng tươi/trắng vàng (R cao > 180 và G cao > 120),
        # trong khi mặt kính tấm pin bình thường có màu tím/magenta (G rất thấp, trung vị ~20-85).
        hot_soil_ratio = float(np.mean((g > 120.0) & (r > 180.0)))
        if hot_soil_ratio > 0.12 or float(np.median(g)) > 105.0:
            return False

    return True


def paste_obb_donor_onto_image(
    dst_img: np.ndarray,
    existing_items: List[Tuple[int, np.ndarray]],
    donor: OBBPatchDonor,
    dst_agl_m: float,
    dominant_ang_deg: Optional[float],
    rng: random.Random,
    np_rng: np.random.Generator,
    max_trials: int = 70,
) -> bool:
    """
    Dán 1 mẫu `OBBPatchDonor` lên `dst_img` bằng phép biến đổi đồng dạng đẳng hướng
    (`shear=0`, `perspective=0`, góc vuông 90.000°), ưu tiên đặt dọc theo trục dãy bàn pin
    hiện hữu và kiểm tra phổ màu Ironbow để không bao giờ dán nhầm ra lối đi đất nóng.
    """
    h, w = dst_img.shape[:2]
    agl_ratio = float(np.clip(donor.agl_m / max(dst_agl_m, 15.0), 0.78, 1.38))
    iso_scale = agl_ratio * float(rng.uniform(0.96, 1.04))

    dst_long = donor.box_w_px * iso_scale
    dst_short = donor.box_h_px * iso_scale

    base_ang = dominant_ang_deg if dominant_ang_deg is not None else -88.0
    flip_180 = 180.0 if rng.random() < 0.5 else 0.0
    dst_ang = base_ang + flip_180 + float(rng.uniform(-1.8, 1.8))

    rad = math.radians(base_ang)
    u_vec = np.array([math.cos(rad), math.sin(rad)], dtype=np.float32)    # trục cạnh dài tấm pin
    v_vec = np.array([-math.sin(rad), math.cos(rad)], dtype=np.float32)   # trục kéo dài của hàng pin

    # Ưu tiên 1: Sinh ứng viên tâm (cx, cy) trượt dọc theo hàng pin từ các tấm hiện có trên ảnh
    candidate_centers: List[Tuple[float, float]] = []
    if existing_items:
        anchor_centers = [pts.mean(axis=0) for _, pts in existing_items]
        for _ in range(max_trials // 2 + 10):
            ac = anchor_centers[rng.randrange(len(anchor_centers))]
            k_col = rng.choice([-6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6])
            m_row = rng.choice([0, 0, 0, -1, 1])
            step_v = float(k_col) * dst_short * float(rng.uniform(1.02, 1.07))
            step_u = float(m_row) * dst_long * float(rng.uniform(1.01, 1.05))
            pos = ac + step_v * v_vec + step_u * u_vec
            jx = float(rng.uniform(-1.5, 1.5))
            jy = float(rng.uniform(-1.5, 1.5))
            candidate_centers.append((float(pos[0] + jx), float(pos[1] + jy)))

    # Ưu tiên 2: Ứng viên ngẫu nhiên (dành cho ảnh Normal hoặc khi hàng neo đã kín) nhưng vẫn phải qua cổng phổ màu kính pin
    while len(candidate_centers) < max_trials:
        candidate_centers.append((float(rng.uniform(0.12 * w, 0.88 * w)), float(rng.uniform(0.12 * h, 0.88 * h))))

    expanded_existing = [expand_polygon_from_center(pts, scale=1.16) for _, pts in existing_items]

    for cx, cy in candidate_centers[:max_trials]:
        dst_pts = build_oriented_rect_points(cx, cy, dst_long, dst_short, dst_ang)

        if (
            dst_pts[:, 0].min() < 4.0
            or dst_pts[:, 0].max() > (w - 5.0)
            or dst_pts[:, 1].min() < 4.0
            or dst_pts[:, 1].max() > (h - 5.0)
        ):
            continue

        cand_expanded = expand_polygon_from_center(dst_pts, scale=1.12)
        if any(polygons_intersect(cand_expanded, ex_poly) for ex_poly in expanded_existing):
            continue

        # Cổng kiểm định vật lý Ironbow: chỉ chấp nhận vùng bề mặt kính tấm pin, loại trừ đường đất nắng nóng
        if not is_valid_ironbow_panel_surface(dst_img, dst_pts):
            continue

        # Biến đổi đồng dạng chính xác từ 3 đỉnh chữ nhật nguồn sang 3 đỉnh chữ nhật đích
        M = cv2.getAffineTransform(donor.local_corners_px[:3], dst_pts[:3])

        bx0 = max(0, int(math.floor(dst_pts[:, 0].min())) - 6)
        by0 = max(0, int(math.floor(dst_pts[:, 1].min())) - 6)
        bx1 = min(w, int(math.ceil(dst_pts[:, 0].max())) + 6)
        by1 = min(h, int(math.ceil(dst_pts[:, 1].max())) + 6)
        bw_sub, bh_sub = bx1 - bx0, by1 - by0
        if bw_sub <= 2 or bh_sub <= 2:
            continue

        M_sub = M.copy()
        M_sub[0, 2] -= float(bx0)
        M_sub[1, 2] -= float(by0)

        warped_bgr = cv2.warpAffine(
            donor.patch_bgr,
            M_sub,
            (bw_sub, bh_sub),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        warped_alpha = cv2.warpAffine(
            donor.patch_alpha,
            M_sub,
            (bw_sub, bh_sub),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )

        # Điều chỉnh nhẹ độ sáng tổng thể ±4% giữ nguyên phổ màu nhiệt Ironbow
        gain = float(np_rng.uniform(0.96, 1.04))
        warped_bgr = np.clip(warped_bgr.astype(np.float32) * gain, 0.0, 255.0)

        a3 = np.clip(warped_alpha[:, :, None], 0.0, 1.0)
        sub_dst = dst_img[by0:by1, bx0:bx1].astype(np.float32)
        blended = a3 * warped_bgr + (1.0 - a3) * sub_dst
        dst_img[by0:by1, bx0:bx1] = np.clip(blended, 0.0, 255.0).astype(np.uint8)

        assert max_orthogonal_angle_deviation_deg(dst_pts) < 1e-2, "Vi phạm góc vuông 90° OBB!"
        existing_items.append((donor.cls_id, dst_pts))
        return True

    return False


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
    img_files = list((lbl_dir.parent / "images").glob("*")) if (lbl_dir.parent / "images").exists() else []
    cls_counts = Counter()
    empty_files = 0
    for txt_p in sorted(lbl_dir.glob("*.txt")):
        lines = [ln.strip() for ln in txt_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            empty_files += 1
            continue
        for ln in lines:
            parts = ln.split()
            if len(parts) == 9:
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


def prepare_ai2a_rgb(out_base: Path, make_zips: bool = True) -> dict:
    print("\n=================================================================")
    print("[1/2] Chuẩn bị bộ dữ liệu AI 2A (RGB Panel YOLO-OBB, 1024x1024)")
    print("=================================================================")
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

    n_42m_sim = create_rescaled_42m_rgb_eval(
        tn19_test_31m_imgs,
        AI2A_SRC_DIR / "test" / "labels",
        full_dir / "test_42m",
        scale_factor=31.0 / 42.0,
    )

    write_colab_yaml(
        sub_dir / "colab_subset30.yaml",
        "/content/ai2a_rgb_subset30",
        "train/images",
        "valid/images",
        "test/images",
        ["solar_panel"],
    )
    write_colab_yaml(
        full_dir / "colab_full.yaml",
        "/content/ai2a_rgb_full",
        "train/images",
        "valid/images",
        "test/images",
        ["solar_panel"],
    )
    for tier in ("31m", "35m", "42m"):
        write_colab_yaml(
            full_dir / f"colab_eval_{tier}.yaml",
            "/content/ai2a_rgb_full",
            "train/images",
            "valid/images",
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


def generate_copypaste_train_set(
    src_train_img_dir: Path,
    src_train_lbl_dir: Path,
    dst_train_dir: Path,
    meta_by_name: Dict[str, dict],
    n_aug_images: int,
    seed: int = SEED,
) -> dict:
    """
    Sao chép ảnh `src_train` sang `dst_train` và sinh thêm `n_aug_images` ảnh nhân bản xoay
    `OBB Copy-Paste` cho 2 lớp hiếm (`3: ModuleOpenCircuit`, `2: Bypass`) không rò rỉ dữ liệu.
    """
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    img_files = sorted(src_train_img_dir.glob("*"))
    for img_p in img_files:
        copy_split_pair(img_p, src_train_lbl_dir / f"{img_p.stem}.txt", dst_train_dir)

    donors = extract_rare_class_donors(src_train_img_dir, src_train_lbl_dir, meta_by_name, rng=rng)
    oc_donors = donors.get(3, [])
    bp_donors = donors.get(2, [])
    print(f"  [Donor Bank] Trích xuất từ Train: ModuleOpenCircuit={len(oc_donors)} mẫu, Bypass={len(bp_donors)} mẫu")

    if not oc_donors:
        return {"augmented_images_created": 0, "pasted_ModuleOpenCircuit": 0, "pasted_Bypass": 0}

    # Chọn ảnh nền nhận từ các dải bay DJI_ZH20T có ít hộp lỗi (<= 8 hộp) trên đủ 3 độ cao 31M/35M/42M
    recipients_by_tier: Dict[str, List[Path]] = defaultdict(list)
    for img_p in img_files:
        m = meta_by_name.get(img_p.name, {})
        if m.get("uav_camera_model", "DJI_ZH20T") != "DJI_ZH20T":
            continue
        n_boxes = int(m.get("num_fault_boxes", 0))
        if n_boxes > 8:
            continue
        agl = float(m.get("recorded_agl_m", 35.0))
        tier = "31m" if agl < 33.0 else ("35m" if agl < 38.5 else "42m")
        recipients_by_tier[tier].append(img_p)

    # Cân bằng số lượng ảnh nhận trên cả 3 tầng 31m, 35m, 42m
    chosen_recipients: List[Path] = []
    tiers_avail = sorted(recipients_by_tier.keys())
    per_tier_quota = max(1, int(math.ceil(n_aug_images / max(len(tiers_avail), 1))))
    for t in tiers_avail:
        pool = recipients_by_tier[t]
        if not pool:
            continue
        for i in range(per_tier_quota):
            chosen_recipients.append(pool[(i * 7 + seed) % len(pool)])
    rng.shuffle(chosen_recipients)
    chosen_recipients = chosen_recipients[:n_aug_images]

    created_imgs = 0
    pasted_counts = Counter()

    for idx, rec_img_p in enumerate(chosen_recipients):
        img = cv2.imread(str(rec_img_p))
        if img is None:
            continue
        h, w = img.shape[:2]
        lbl_p = src_train_lbl_dir / f"{rec_img_p.stem}.txt"
        items = parse_yolo_obb_file(lbl_p, w, h)
        dom_ang = estimate_dominant_long_edge_angle_deg(items)
        dst_agl = float(meta_by_name.get(rec_img_p.name, {}).get("recorded_agl_m", 35.0))

        # Mỗi ảnh tăng cường dán 1-2 tấm ModuleOpenCircuit và 1-2 tấm Bypass
        n_oc = rng.choice([1, 2, 2])
        n_bp = rng.choice([1, 2]) if bp_donors else 0

        pasted_any = False
        for _ in range(n_oc):
            d_oc = rng.choice(oc_donors)
            if paste_obb_donor_onto_image(img, items, d_oc, dst_agl, dom_ang, rng, np_rng):
                pasted_counts[3] += 1
                pasted_any = True

        for _ in range(n_bp):
            d_bp = rng.choice(bp_donors)
            if paste_obb_donor_onto_image(img, items, d_bp, dst_agl, dom_ang, rng, np_rng):
                pasted_counts[2] += 1
                pasted_any = True

        if pasted_any:
            out_stem = f"{rec_img_p.stem}_cpaug{idx:04d}"
            out_img_p = dst_train_dir / "images" / f"{out_stem}.jpg"
            out_lbl_p = dst_train_dir / "labels" / f"{out_stem}.txt"
            cv2.imwrite(str(out_img_p), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            out_lbl_p.write_text(format_yolo_obb_lines(items, w, h), encoding="utf-8")
            created_imgs += 1

    return {
        "augmented_images_created": created_imgs,
        "pasted_ModuleOpenCircuit": int(pasted_counts[3]),
        "pasted_Bypass": int(pasted_counts[2]),
    }


def prepare_ai2b_thermal(out_base: Path, make_zips: bool = True) -> dict:
    print("\n=================================================================")
    print("[2/2] Chuẩn bị bộ dữ liệu AI 2B (Thermal 4-Class OBB + Copy-Paste)")
    print("=================================================================")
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

    # 1. Copy valid & test cho Full + chia test bao phủ 100% 476 ảnh theo tầng độ cao thực tế (20m, 31m, 35m, 42m)
    for split in ("valid", "test"):
        img_files = sorted((AI2B_SRC_DIR / split / "images").glob("*"))
        lbl_dir = AI2B_SRC_DIR / split / "labels"
        for img_p in img_files:
            copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / split)
            if split == "test":
                agl = float(meta_by_name.get(img_p.name, {}).get("recorded_agl_m", 35.0))
                if agl < 25.0:
                    copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / "test_20m")
                elif 25.0 <= agl < 33.0:
                    copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / "test_31m")
                elif 33.0 <= agl < 38.0:
                    copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / "test_35m")
                else:
                    copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", full_dir / "test_42m")

    # 2. Tạo Stratified Subset 30% (bảo toàn 100% ảnh chứa lớp hiếm ModuleOpenCircuit trong train & test)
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
            rare_tag = (
                "bypass"
                if int(m.get("cnt_Bypass", 0)) > 0
                else ("normal" if int(m.get("num_fault_boxes", 0)) == 0 else "hotspot")
            )
            key = (m.get("plant_code", "TN19"), m.get("flight_tier", "UNK"), rare_tag)
            strata[key].append(img_p)

        chosen: List[Path] = list(must_keep)
        for key in sorted(strata.keys()):
            grp = strata[key]
            k = max(1, int(round(len(grp) * SUBSET_RATIO)))
            chosen.extend(rng.sample(grp, min(k, len(grp))))

        for img_p in sorted(chosen):
            copy_split_pair(img_p, lbl_dir / f"{img_p.stem}.txt", sub_dir / sub_target_name)

    # 3. Sinh OBB Copy-Paste cho cả Subset30 (`train_copypaste`) và Full (`train`)
    print("  -> Đang sinh OBB Copy-Paste cho Subset 30% (`train_copypaste`)...")
    sub_cp_stats = generate_copypaste_train_set(
        sub_dir / "train_raw" / "images",
        sub_dir / "train_raw" / "labels",
        sub_dir / "train_copypaste",
        meta_by_name,
        n_aug_images=96,
        seed=SEED,
    )

    print("  -> Đang sinh OBB Copy-Paste cho Full Train (`ai2b_thermal_full_copypaste/train`)...")
    full_cp_stats = generate_copypaste_train_set(
        AI2B_SRC_DIR / "train" / "images",
        AI2B_SRC_DIR / "train" / "labels",
        full_dir / "train",
        meta_by_name,
        n_aug_images=300,
        seed=SEED,
    )

    cls_names = [THERMAL_CLASS_NAMES[i] for i in range(4)]
    write_colab_yaml(
        sub_dir / "colab_subset30_raw.yaml",
        "/content/ai2b_thermal_subset30",
        "train_raw/images",
        "valid/images",
        "test/images",
        cls_names,
    )
    write_colab_yaml(
        sub_dir / "colab_subset30_copypaste.yaml",
        "/content/ai2b_thermal_subset30",
        "train_copypaste/images",
        "valid/images",
        "test/images",
        cls_names,
    )
    write_colab_yaml(
        full_dir / "colab_full_copypaste.yaml",
        "/content/ai2b_thermal_full_copypaste",
        "train/images",
        "valid/images",
        "test/images",
        cls_names,
    )
    for tier in ("20m", "31m", "35m", "42m"):
        write_colab_yaml(
            full_dir / f"colab_eval_{tier}.yaml",
            "/content/ai2b_thermal_full_copypaste",
            "train/images",
            "valid/images",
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
            for sp in ("train", "valid", "test", "test_20m", "test_31m", "test_35m", "test_42m")
        },
        "full_copypaste_stats": full_cp_stats,
        "zips": zips,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Chuẩn bị dữ liệu Stratified Subset + OBB Copy-Paste cho Google Colab")
    parser.add_argument("--out-dir", type=Path, default=OUT_BASE_DIR, help="Thư mục xuất các gói dữ liệu Colab")
    parser.add_argument("--no-zip", action="store_true", help="Bỏ qua bước nén .zip (chỉ tạo cây thư mục)")
    parser.add_argument("--only", choices=["all", "ai2a", "ai2b"], default="all", help="Chỉ chạy 1 nhánh hoặc cả 2")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_json = args.out_dir / "colab_dataset_summary.json"
    summary: dict = {"seed": SEED, "subset_ratio": SUBSET_RATIO}
    if args.only != "all" and TRACKED_SUMMARY_JSON.exists():
        try:
            prev = json.loads(TRACKED_SUMMARY_JSON.read_text(encoding="utf-8"))
            if isinstance(prev, dict):
                summary.update(prev)
        except Exception:
            pass

    if args.only in ("all", "ai2a"):
        summary["ai2a_rgb"] = prepare_ai2a_rgb(args.out_dir, make_zips=not args.no_zip)
    elif (args.out_dir / "ai2a_rgb_full").exists():
        # Đồng bộ số hộp chuẩn hóa 9-cột thực tế của AI 2A nếu chỉ chạy lại nhánh AI 2B
        ai2a_sub = args.out_dir / "ai2a_rgb_subset30"
        ai2a_full = args.out_dir / "ai2a_rgb_full"
        if ai2a_sub.exists() and "ai2a_rgb" in summary:
            summary["ai2a_rgb"]["subset30"] = {
                sp: count_split_boxes(ai2a_sub / sp / "labels", 1) for sp in ("train", "valid", "test")
            }
            summary["ai2a_rgb"]["full"] = {
                sp: count_split_boxes(ai2a_full / sp / "labels", 1)
                for sp in ("train", "valid", "test", "test_31m", "test_35m", "test_42m")
            }

    if args.only in ("all", "ai2b"):
        summary["ai2b_thermal"] = prepare_ai2b_thermal(args.out_dir, make_zips=not args.no_zip)

    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    TRACKED_SUMMARY_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=================================================================")
    print(f"[HOÀN TẤT] Đã xuất báo cáo chuẩn bị dữ liệu tại: {out_json}")
    print(f"Các gói .zip sẵn sàng upload lên Google Drive nằm tại: {args.out_dir.resolve()}")
    print("=================================================================")


if __name__ == "__main__":
    main()
