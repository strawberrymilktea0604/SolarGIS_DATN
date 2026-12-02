"""
Module 2 - Google Colab Pro Training, 4-Family Architecture Survey & Multi-Altitude Benchmark
(Tuần 2: Đầu việc 2.2 & 2.3 — Bám sát 100% Đặc tả ĐATN V6.1 Mục 1.1, Mục 4.2 & CLO3)

Kiến trúc huấn luyện tuân thủ "Cách 1 (Khuyến nghị 100%)":
  - Huấn luyện ĐỘC LẬP 2 mô hình chuyên biệt:
      + AI 2A (`1024x1024` RGB `_W.JPG`): Nhận diện toàn bộ khung xoay OBB tấm pin mặt trời.
      + AI 2B (`640x640` Thermal `_T.JPG`): Nhận diện 4 lớp lỗi nhiệt chuẩn IEC TS 62446-3.
    (Ở Tuần 3-5, đầu ra 2 mô hình được nối khép kín qua `Dual-sensor Homography` + `Skew-IoU`
     -> `Bidirectional Strip Homography + Hungarian` -> gán chính xác `module_id` trên `.gpkg`).

Bám sát 100% Yêu cầu Khảo sát trong Đặc tả V6.1 (Mục 1.1 Nguyên tắc #1 & Mục 4.2):
  1. Khảo sát đủ 04 Họ Kiến trúc trên `Stratified Subset 30%` (`seed=42`):
     - Họ 1 (Hộp ngang HBB): `YOLOv8s-HBB` (đo cả HBB mAP@50 lẫn `Oriented Skew-IoU@50 Recall` với nhãn xoay thật).
     - Họ 2 (R-CNN 2 giai đoạn / Anchor cố định): `Faster R-CNN R50-FPN v2` & `RetinaNet R50-FPN v2` (TorchVision).
     - Họ 3 (Transformer): `RT-DETR-L` (chứng minh thực nghiệm trần cứng `300 queries` bão hòa khi ảnh có ~385 tấm pin).
     - Họ 4 (`YOLO-OBB` Anchor-free + `ProbIoU Loss`): `YOLOv8s-OBB` vs `YOLO11n / YOLO11s / YOLO11m-OBB`.
  2. Đối chứng minh bạch 02 Chế độ Khởi tạo trên tập dữ liệu tự xây dựng:
     - Chế độ 1 (`Pure Scratch / Random Init` - `weights=None`): `300 epochs` + `Cosine Annealing LR` (`cos_lr=True`)
       + `Linear Warm-up` (`warmup_epochs=5.0`) + `Mosaic / OBB Copy-Paste`.
     - Chế độ 2 (`Pretrained Backbone Init` công khai từ Ultralytics, tuyệt đối không dùng `.pt` cũ của dự án):
       `150 epochs` + `Cosine Annealing LR`, chống overfitting vượt trội trên các lớp hiếm (`Bypass`, `ModuleOpenCircuit`).
  3. Tối ưu đặc quyền cho **Google Colab Pro (`A100 40GB/80GB` hoặc `L4 24GB`)**:
     - Tự động nhận diện VRAM & System RAM để cấu hình `batch_size` an toàn chống OOM cho ảnh dày đặc
       (`400-642` tấm pin/ảnh ở `1024x1024`, lên tới `~1800` hộp khi ghép Mosaic), `max_det=1000` cho AI 2A,
       `cache='disk'` trên NVMe cục bộ để bảo toàn tính lặp lại tuyệt đối cho `ablation_4families`, `workers=8`, `TF32/AMP`.
     - Chỉ bỏ qua các mô hình con trong bảng khảo sát khi đã có cờ hoàn tất `.completed` cùng `best.pt` trên Google Drive
       (tránh bỏ qua nhầm checkpoint dở dang nếu phiên Colab bị ngắt giữa chừng).
"""

from __future__ import annotations

import argparse
import csv
import gc
import os
import shutil
import time
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# Giảm phân mảnh bộ nhớ GPU (tránh cảnh báo CUDACachingAllocator OOM khi cấp phát khối lớn như box_iou)
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import cv2
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset
import torchvision
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
from torchvision.models.detection.retinanet import RetinaNetClassificationHead
try:
    from tqdm.auto import tqdm
except Exception:
    def tqdm(it, **_kwargs):  # type: ignore[misc]
        return it
from ultralytics import RTDETR, YOLO
from ultralytics.models.yolo.obb import OBBTrainer
from ultralytics.utils.loss import v8OBBLoss

DEFAULT_DRIVE_DIR = Path("/content/drive/MyDrive/SolarGIS_Colab")
DEFAULT_WORK_DIR = Path("/content")

THERMAL_CLASSES = ["SingleHotSpot", "MultiHotSpot", "Bypass", "ModuleOpenCircuit"]

# Mật độ vật thể thực tế:
# - AI 2A (RGB 1024x1024): avg ~385-460 tấm pin/ảnh, max=634 (subset30 val) / 642 (full test),
#   100% ảnh Valid subset30 (44/44) và 93.8% ảnh Valid full (136/145) vượt ngưỡng mặc định 300 của YOLO.
#   -> Bắt buộc nâng max_det=1000 cho mọi mô hình YOLO/TorchVision (trừ RT-DETR có trần kiến trúc 300 queries).
# - AI 2B (Thermal 640x640): avg ~1.8-5.0 lỗi/ảnh, max=21 lỗi/ảnh -> max_det=300 là dư dả.
AI2A_MAX_DET = 1000
AI2B_MAX_DET = 300
RTDETR_MAX_DET = 300

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def list_image_files(img_dir: Path) -> List[Path]:
    """Chỉ liệt kê tệp ảnh hợp lệ, bỏ qua tệp cache `.npy`/`.cache` do Ultralytics `cache='disk'` ghi vào thư mục `images/`."""
    return sorted(
        p for p in img_dir.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def release_cuda_memory() -> None:
    """Giải phóng triệt để VRAM đệm giữa các mô hình trong vòng lặp khảo sát để tránh OOM tích tụ."""
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.synchronize()
        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()


# ==============================================================================
# 1. TỰ ĐỘNG NHẬN DIỆN CẤU HÌNH PHẦN CỨNG GOOGLE COLAB PRO (A100 / L4 / T4)
# ==============================================================================
def detect_colab_pro_hardware(
    override_batch_ai2a: Optional[int] = None,
    override_batch_ai2b: Optional[int] = None,
    override_cache: Optional[str] = None,
) -> dict:
    gpu_name = "CPU"
    vram_total_gb = 0.0
    if torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        gpu_name = props.name
        vram_total_gb = round(props.total_memory / (1024.0**3), 2)
        # Bật tăng tốc TensorFloat-32 cho GPU Ampere/Ada (A100 / L4) trên Colab Pro
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True

    try:
        ram_gb = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024.0**3), 1)
    except Exception:
        ram_gb = 16.0

    # Lưu ý quan trọng cho AI 2A (1024x1024, ~400-642 tấm pin/ảnh, Mosaic lên tới ~1800 hộp/ảnh):
    # TaskAlignedAssigner / RotatedTaskAlignedAssigner cấp phát tensor (batch, max_num_obj, 21504 anchors).
    # Trên L4 (~22.5 GB VRAM khả dụng), batch=16 gây OOM liên tục -> hạ chuẩn về batch=8 (~10-13 GB VRAM),
    # Ultralytics tự động giữ nguyên effective batch = 64 qua gradient accumulation (nbs=64).
    # Mặc định dùng cache='disk' trên NVMe /content để đảm bảo tính lặp lại tuyệt đối cho ablation_4families.
    if vram_total_gb >= 36.0:  # NVIDIA A100 40GB / 80GB (Colab Pro+)
        b_ai2a, b_ai2b, b_rcnn, workers, cache_mode = 16, 64, 4, 8, "disk"
    elif vram_total_gb >= 20.0:  # NVIDIA L4 24GB (~22.5GB usable - Colab Pro tiêu chuẩn)
        b_ai2a, b_ai2b, b_rcnn, workers, cache_mode = 8, 32, 1, 8, "disk"
    else:  # NVIDIA T4 15GB hoặc thấp hơn
        b_ai2a, b_ai2b, b_rcnn, workers, cache_mode = 4, 16, 1, 4, False

    if override_batch_ai2a is not None:
        b_ai2a = override_batch_ai2a
    if override_batch_ai2b is not None:
        b_ai2b = override_batch_ai2b
    if override_cache is not None:
        cache_mode = False if override_cache.lower() in ("false", "none", "off") else override_cache.lower()

    profile = {
        "gpu_name": gpu_name,
        "vram_total_gb": vram_total_gb,
        "system_ram_gb": ram_gb,
        "batch_ai2a": b_ai2a,
        "batch_ai2b": b_ai2b,
        "batch_rcnn": b_rcnn,
        "workers": workers,
        "cache": cache_mode,
    }
    print(f"[COLAB PRO HARDWARE PROFILE] {profile}")
    return profile


# ==============================================================================
# 2. CLASS-WEIGHTED FOCAL LOSS CHO YOLO-OBB (ĐẦU VIỆC 2.3 - 4 LỚP LỖI NHIỆT)
# ==============================================================================
class ClassWeightedFocalBCE(nn.Module):
    """
    Hàm mất mát phân lớp tích hợp Trọng số Lớp (Class Weights) + Điều biến Focal (`gamma=1.5`)
    cho 4 lớp lỗi nhiệt mất cân bằng (`SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`):
      - Trên mẫu dương (`target_scores > 0`): nhân trọng số lớp `cw` và hệ số tập trung mẫu khó
        `(0.50 + |target_scores - pred_prob|^gamma)` (giữ lực kéo hội tụ đến sát nhãn mềm `TaskAlignedAssigner`).
      - Trên mẫu âm nền (`target_scores == 0`): dùng `0.75 + 1.25 * pred_prob^gamma` để vừa phạt mạnh các
        hộp nền nhiễu khó (`pred_prob > 0.3`), vừa giữ đạo hàm tuyến tính `O(p)` quanh `0` giúp xác suất nền
        hội tụ sạch về `< 0.05` (triệt tiêu hiện tượng vọt False Positives ở ngưỡng mặc định `conf=0.25`).
    """

    def __init__(
        self,
        class_weights: Sequence[float] = (1.0, 1.45, 1.40, 2.40),
        gamma: float = 1.5,
    ) -> None:
        super().__init__()
        self.register_buffer("class_weights", torch.tensor(class_weights, dtype=torch.float32).view(1, 1, -1))
        self.gamma = float(gamma)
        self.bce = nn.BCEWithLogitsLoss(reduction="none")

    def forward(self, pred_logits: torch.Tensor, target_scores: torch.Tensor) -> torch.Tensor:
        raw_bce = self.bce(pred_logits, target_scores)
        pred_prob = torch.sigmoid(pred_logits)
        cw = self.class_weights.to(device=pred_logits.device, dtype=pred_logits.dtype)
        pos_weight = cw * (0.50 + torch.abs(target_scores - pred_prob).pow(self.gamma))
        neg_weight = 0.75 + 1.25 * pred_prob.pow(self.gamma)
        mod_weight = torch.where(target_scores > 0.0, pos_weight, neg_weight)
        return raw_bce * mod_weight


class ClassWeightedFocalOBBLoss(v8OBBLoss):
    def __init__(
        self,
        model,
        class_weights: Sequence[float] = (1.0, 1.45, 1.40, 2.40),
        gamma: float = 1.5,
    ) -> None:
        super().__init__(model)
        self.bce = ClassWeightedFocalBCE(class_weights=class_weights, gamma=gamma).to(self.device)


class ClassWeightedFocalOBBTrainer(OBBTrainer):
    """
    Custom OBBTrainer cho AI 2B: giữ nguyên `ProbIoU Loss` và thay nhánh phân lớp bằng `ClassWeightedFocalBCE`.
    - Gắn trực tiếp `criterion` trong `_setup_train` (tương thích mọi phiên bản Ultralytics 8.3/8.4+).
    - Gỡ tạm `criterion` tùy chỉnh trước khi `save_model()` và khôi phục lại ở `finally` để:
        1) Không bao giờ lỗi `pickle` (`AttributeError: Can't get local object ...`).
        2) Tệp `best.pt` / `last.pt` là checkpoint `OBBModel` chuẩn Ultralytics 100%, nạp được độc lập
           từ bất kỳ script suy luận nào ở Tuần 3-5 mà không cần import file train này.
    """

    CLASS_WEIGHTS = (1.0, 1.45, 1.40, 2.40)
    FOCAL_GAMMA = 1.5

    def _attach_focal_criterion(self, target_model) -> None:
        if target_model is None:
            return
        raw = target_model.module if hasattr(target_model, "module") else target_model
        raw.criterion = ClassWeightedFocalOBBLoss(
            raw,
            class_weights=self.CLASS_WEIGHTS,
            gamma=self.FOCAL_GAMMA,
        )

    def _setup_train(self, *args, **kwargs):
        super()._setup_train(*args, **kwargs)
        self._attach_focal_criterion(self.model)
        ema_model = getattr(getattr(self, "ema", None), "ema", None)
        if ema_model is not None:
            self._attach_focal_criterion(ema_model)

    def save_model(self):
        targets = []
        for candidate in (self.model, getattr(getattr(self, "ema", None), "ema", None)):
            if candidate is None:
                continue
            raw = candidate.module if hasattr(candidate, "module") else candidate
            if hasattr(raw, "criterion"):
                targets.append((raw, raw.criterion))
                delattr(raw, "criterion")
        try:
            return super().save_model()
        finally:
            for raw, crit in targets:
                raw.criterion = crit


# ==============================================================================
# 3. GIẢI NÉN SSD & CHUYỂN ĐỔI TỨC THÌ HBB CHO KHẢO SÁT HỌ HBB / RT-DETR / R-CNN
# ==============================================================================
def sanitize_obb_labels_inplace(dataset_dir: Path) -> None:
    """
    Chuẩn hóa toàn bộ nhãn OBB 8 tọa độ ngay trên ổ SSD `/content/`:
    Một số ít tệp nhãn gốc từ Roboflow (1 ảnh train, 4 ảnh test AI 2A) chứa dòng HBB 5 cột
    (`cls xc yc w h`) thay vì OBB 9 cột (`cls x1 y1 x2 y2 x3 y3 x4 y4`), khiến Ultralytics
    văng lỗi `ValueError: OBB dataset requires equal numbers of boxes and segments`.
    Hàm này tự động quy đổi mọi dòng 5 cột hợp lệ sang tứ giác 4 góc chuẩn 9 cột và xóa
    `labels.cache` cũ nếu có thay đổi (tốn < 0.2s, không cần tạo/upload lại file .zip).
    """
    fixed_files = 0
    converted_lines = 0
    dropped_lines = 0

    for split_dir in sorted(dataset_dir.iterdir()):
        lbl_dir = split_dir / "labels"
        if not lbl_dir.is_dir():
            continue
        split_modified = False
        for txt_p in sorted(lbl_dir.glob("*.txt")):
            raw_lines = txt_p.read_text(encoding="utf-8").splitlines()
            new_lines: List[str] = []
            file_changed = False
            for ln in raw_lines:
                parts = ln.strip().split()
                if not parts:
                    continue
                if len(parts) == 9:
                    new_lines.append(" ".join(parts))
                elif len(parts) == 5:
                    cid = parts[0]
                    xc, yc, bw, bh = [float(v) for v in parts[1:]]
                    x1 = max(0.0, min(1.0, xc - 0.5 * bw))
                    y1 = max(0.0, min(1.0, yc - 0.5 * bh))
                    x2 = max(0.0, min(1.0, xc + 0.5 * bw))
                    y2 = max(0.0, min(1.0, yc + 0.5 * bh))
                    if (x2 - x1) > 1e-4 and (y2 - y1) > 1e-4:
                        new_lines.append(
                            f"{cid} {x1:.6f} {y1:.6f} {x2:.6f} {y1:.6f} {x2:.6f} {y2:.6f} {x1:.6f} {y2:.6f}"
                        )
                        converted_lines += 1
                    else:
                        dropped_lines += 1
                    file_changed = True
                else:
                    dropped_lines += 1
                    file_changed = True
            if file_changed:
                txt_p.write_text(("\n".join(new_lines) + "\n") if new_lines else "", encoding="utf-8")
                fixed_files += 1
                split_modified = True

        if split_modified:
            for cache_f in split_dir.glob("*.cache"):
                cache_f.unlink(missing_ok=True)
            for cache_f in lbl_dir.glob("*.cache"):
                cache_f.unlink(missing_ok=True)

    if fixed_files > 0:
        print(
            f"[OBB SANITIZE] Đã chuẩn hóa {fixed_files} tệp nhãn tại {dataset_dir} "
            f"(quy đổi {converted_lines} hộp 5-cột -> OBB 9-cột, bỏ {dropped_lines} dòng lỗi)."
        )


def _rewrite_yaml_root_paths(dataset_dir: Path) -> None:
    """Đồng bộ dòng `path:` trong mọi tệp `colab_*.yaml` khớp với `work_dir` thực tế."""
    for yp in dataset_dir.glob("colab_*.yaml"):
        lines = yp.read_text(encoding="utf-8").splitlines()
        updated = [
            f"path: {dataset_dir.resolve().as_posix()}" if ln.strip().startswith("path:") else ln
            for ln in lines
        ]
        yp.write_text("\n".join(updated) + "\n", encoding="utf-8")


def stage_zip_to_local_ssd(drive_dir: Path, work_dir: Path, bundle_name: str) -> Path:
    target_dir = work_dir / bundle_name
    if target_dir.exists() and any(target_dir.iterdir()):
        print(f"[SSD READY] Đã có sẵn {target_dir} trên ổ NVMe cục bộ.")
        _rewrite_yaml_root_paths(target_dir)
        sanitize_obb_labels_inplace(target_dir)
        return target_dir

    zip_path = drive_dir / f"{bundle_name}.zip"
    if not zip_path.exists():
        raise FileNotFoundError(
            f"Không tìm thấy '{zip_path}'. Hãy upload '{bundle_name}.zip' vào thư mục '{drive_dir}'."
        )

    print(f"[UNZIP] Đang giải nén siêu tốc {zip_path} -> {work_dir} ...")
    work_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(work_dir)
    _rewrite_yaml_root_paths(target_dir)
    sanitize_obb_labels_inplace(target_dir)
    print(f"[UNZIP DONE] Đã sẵn sàng tại: {target_dir}")
    return target_dir


def build_hbb_mirror_dataset(
    obb_root: Path,
    work_dir: Path,
    mirror_name: str,
    split_map: Dict[str, str],
    class_names: List[str],
) -> Path:
    """
    Tạo bản chiếu nhãn hộp ngang HBB `(cls xc yc w h)` từ nhãn xoay OBB 8 tọa độ ngay trên ổ SSD `/content/`
    bằng hardlink (`os.link` - tốn 0 MB dung lượng ảnh và mất < 0.3 giây) để chạy công bằng 100% cho:
      - Họ 1: `YOLOv8s-HBB`
      - Họ 2: `Faster R-CNN` / `RetinaNet` (TorchVision)
      - Họ 3: `RT-DETR-L` (Ultralytics Transformer)
    """
    hbb_root = work_dir / mirror_name
    yaml_out = hbb_root / "colab_hbb.yaml"
    if yaml_out.exists():
        return hbb_root

    if hbb_root.exists():
        shutil.rmtree(hbb_root)

    for dst_split, src_split in split_map.items():
        src_img_dir = obb_root / src_split / "images"
        src_lbl_dir = obb_root / src_split / "labels"
        dst_img_dir = hbb_root / dst_split / "images"
        dst_lbl_dir = hbb_root / dst_split / "labels"
        dst_img_dir.mkdir(parents=True, exist_ok=True)
        dst_lbl_dir.mkdir(parents=True, exist_ok=True)

        for img_p in list_image_files(src_img_dir):
            dst_img_p = dst_img_dir / img_p.name
            try:
                os.link(img_p, dst_img_p)
            except OSError:
                shutil.copy2(img_p, dst_img_p)

            obb_lbl_p = src_lbl_dir / f"{img_p.stem}.txt"
            hbb_lines: List[str] = []
            if obb_lbl_p.exists():
                for ln in obb_lbl_p.read_text(encoding="utf-8").splitlines():
                    parts = ln.strip().split()
                    if len(parts) != 9:
                        continue
                    cid = parts[0]
                    coords = [float(v) for v in parts[1:]]
                    xs, ys = coords[0::2], coords[1::2]
                    xmin, xmax = max(0.0, min(xs)), min(1.0, max(xs))
                    ymin, ymax = max(0.0, min(ys)), min(1.0, max(ys))
                    bw, bh = xmax - xmin, ymax - ymin
                    if bw < 0.004 or bh < 0.004:
                        continue
                    xc, yc = 0.5 * (xmin + xmax), 0.5 * (ymin + ymax)
                    hbb_lines.append(f"{cid} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")

            (dst_lbl_dir / f"{img_p.stem}.txt").write_text(
                ("\n".join(hbb_lines) + "\n") if hbb_lines else "",
                encoding="utf-8",
            )

    names_str = "\n".join(f"  {i}: {n}" for i, n in enumerate(class_names))
    yaml_out.write_text(
        f"path: {hbb_root.as_posix()}\n"
        f"train: train/images\n"
        f"val: valid/images\n"
        f"test: test/images\n"
        f"nc: {len(class_names)}\n"
        f"names:\n{names_str}\n",
        encoding="utf-8",
    )
    return hbb_root


# ==============================================================================
# 4. ĐO SKEW-IOU ĐỐI CHIẾU HỘP DỰ ĐOÁN HBB VỚI ĐA GIÁC XOAY OBB THẬT & HỖ TRỢ R-CNN
# ==============================================================================
def polygon_skew_iou(poly1: np.ndarray, poly2: np.ndarray) -> float:
    """Tính Skew-IoU chính xác giữa 2 tứ giác lồi `(4, 2)` bằng `cv2.intersectConvexConvex`."""
    p1 = cv2.convexHull(poly1.astype(np.float32))
    p2 = cv2.convexHull(poly2.astype(np.float32))
    a1 = float(cv2.contourArea(p1))
    a2 = float(cv2.contourArea(p2))
    if a1 <= 1e-6 or a2 <= 1e-6:
        return 0.0
    inter, _ = cv2.intersectConvexConvex(p1, p2)
    union = a1 + a2 - float(inter)
    return float(inter) / union if union > 1e-6 else 0.0


def evaluate_hbb_predictions_against_gt_obb(
    pred_boxes_by_stem: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]],
    gt_obb_test_dir: Path,
    iou_thresh: float = 0.50,
) -> float:
    """
    Chứng minh thực nghiệm luận điểm Mục 4.2 Đặc tả V6.1:
    Đo tỷ lệ Recall (%) khi đem hộp ngang HBB `(x1, y1, x2, y2)` so khớp `Skew-IoU >= 0.50`
    với đa giác 4 đỉnh nghiêng OBB thực tế của tấm pin mặt trời.
    """
    img_dir = gt_obb_test_dir / "images"
    lbl_dir = gt_obb_test_dir / "labels"
    total_gt = 0
    matched_gt = 0

    for img_p in list_image_files(img_dir):
        lbl_p = lbl_dir / f"{img_p.stem}.txt"
        if not lbl_p.exists():
            continue
        im = cv2.imread(str(img_p))
        if im is None:
            continue
        h, w = im.shape[:2]

        gt_polys: List[Tuple[int, np.ndarray]] = []
        for ln in lbl_p.read_text(encoding="utf-8").splitlines():
            parts = ln.strip().split()
            if len(parts) != 9:
                continue
            cid = int(parts[0])
            pts = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
            pts[:, 0] *= float(w)
            pts[:, 1] *= float(h)
            gt_polys.append((cid, pts))

        total_gt += len(gt_polys)
        if not gt_polys:
            continue

        preds = sorted(pred_boxes_by_stem.get(img_p.stem, []), key=lambda x: x[1], reverse=True)
        used_gt = set()
        for p_cid, _conf, (x1, y1, x2, y2) in preds:
            p_poly = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
            best_iou = 0.0
            best_gi = -1
            for gi, (g_cid, g_poly) in enumerate(gt_polys):
                if gi in used_gt or g_cid != p_cid:
                    continue
                # Lọc nhanh bằng bounding box trước khi gọi intersectConvexConvex
                gx0, gy0 = float(g_poly[:, 0].min()), float(g_poly[:, 1].min())
                gx1, gy1 = float(g_poly[:, 0].max()), float(g_poly[:, 1].max())
                if x2 < gx0 or x1 > gx1 or y2 < gy0 or y1 > gy1:
                    continue
                iou = polygon_skew_iou(p_poly, g_poly)
                if iou > best_iou:
                    best_iou = iou
                    best_gi = gi
            if best_iou >= iou_thresh and best_gi >= 0:
                used_gt.add(best_gi)
                matched_gt += 1

    return round(100.0 * matched_gt / max(total_gt, 1), 2)


class YoloHbbTorchvisionDataset(Dataset):
    """Dataset nạp nhãn HBB cho `Faster R-CNN` và `RetinaNet` trong TorchVision."""

    def __init__(self, split_dir: Path, target_size: int) -> None:
        self.img_paths = list_image_files(split_dir / "images")
        self.lbl_dir = split_dir / "labels"
        self.target_size = target_size

    def __len__(self) -> int:
        return len(self.img_paths)

    def __getitem__(self, idx: int):
        img_p = self.img_paths[idx]
        bgr = cv2.imread(str(img_p))
        if bgr is None:
            raise RuntimeError(f"Không đọc được ảnh hợp lệ: {img_p}")
        orig_h, orig_w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        scale = float(self.target_size) / float(max(orig_h, orig_w))
        nh, nw = int(round(orig_h * scale)), int(round(orig_w * scale))
        if (nh, nw) != (orig_h, orig_w):
            rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)

        img_tensor = torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0

        boxes: List[List[float]] = []
        labels: List[int] = []
        lbl_p = self.lbl_dir / f"{img_p.stem}.txt"
        if lbl_p.exists():
            for ln in lbl_p.read_text(encoding="utf-8").splitlines():
                parts = ln.strip().split()
                if len(parts) != 5:
                    continue
                cid = int(parts[0]) + 1  # TorchVision dành nhãn 0 cho background
                xc, yc, bw, bh = [float(v) for v in parts[1:]]
                x1 = max(0.0, (xc - 0.5 * bw) * nw)
                y1 = max(0.0, (yc - 0.5 * bh) * nh)
                x2 = min(float(nw), (xc + 0.5 * bw) * nw)
                y2 = min(float(nh), (yc + 0.5 * bh) * nh)
                if (x2 - x1) > 1.0 and (y2 - y1) > 1.0:
                    boxes.append([x1, y1, x2, y2])
                    labels.append(cid)

        target = {
            "boxes": torch.tensor(boxes, dtype=torch.float32) if boxes else torch.zeros((0, 4), dtype=torch.float32),
            "labels": torch.tensor(labels, dtype=torch.int64) if labels else torch.zeros((0,), dtype=torch.int64),
            "stem": img_p.stem,
            "orig_wh": (orig_w, orig_h),
            "resized_wh": (nw, nh),
        }
        return img_tensor, target


def _collate_fn(batch):
    return tuple(zip(*batch))


def compute_voc_ap50_and_pr(
    preds_by_cls: Dict[int, List[Tuple[str, float, np.ndarray]]],
    gts_by_cls: Dict[int, Dict[str, np.ndarray]],
    num_classes: int,
) -> Tuple[float, float, float, Dict[int, float]]:
    """Tính Precision, Recall và mAP@50 chuẩn VOC/COCO cho đầu ra TorchVision R-CNN / RetinaNet."""
    aps: Dict[int, float] = {}
    precs, recs = [], []

    for cid in range(num_classes):
        gt_map = gts_by_cls.get(cid, {})
        n_gt = sum(len(arr) for arr in gt_map.values())
        if n_gt == 0:
            continue

        preds = sorted(preds_by_cls.get(cid, []), key=lambda x: x[1], reverse=True)
        if not preds:
            aps[cid] = 0.0
            precs.append(0.0)
            recs.append(0.0)
            continue

        used = {stem: np.zeros(len(arr), dtype=bool) for stem, arr in gt_map.items()}
        tp = np.zeros(len(preds), dtype=np.float32)
        fp = np.zeros(len(preds), dtype=np.float32)

        for i, (stem, _score, box) in enumerate(preds):
            g_arr = gt_map.get(stem)
            if g_arr is None or len(g_arr) == 0:
                fp[i] = 1.0
                continue
            ix1 = np.maximum(box[0], g_arr[:, 0])
            iy1 = np.maximum(box[1], g_arr[:, 1])
            ix2 = np.minimum(box[2], g_arr[:, 2])
            iy2 = np.minimum(box[3], g_arr[:, 3])
            inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
            area_p = max(0.0, (box[2] - box[0]) * (box[3] - box[1]))
            area_g = np.maximum(0.0, (g_arr[:, 2] - g_arr[:, 0]) * (g_arr[:, 3] - g_arr[:, 1]))
            ious = inter / np.maximum(area_p + area_g - inter, 1e-6)

            best_j = int(np.argmax(ious))
            if ious[best_j] >= 0.50 and not used[stem][best_j]:
                tp[i] = 1.0
                used[stem][best_j] = True
            else:
                fp[i] = 1.0

        tp_cum = np.cumsum(tp)
        fp_cum = np.cumsum(fp)
        rec_curve = tp_cum / float(n_gt)
        prec_curve = tp_cum / np.maximum(tp_cum + fp_cum, 1e-6)

        # 101-point COCO interpolation
        ap = 0.0
        for r_thr in np.linspace(0.0, 1.0, 101):
            p_at_r = prec_curve[rec_curve >= r_thr]
            ap += float(p_at_r.max()) if p_at_r.size > 0 else 0.0
        ap /= 101.0
        aps[cid] = round(ap * 100.0, 2)

        f1_curve = 2.0 * prec_curve * rec_curve / np.maximum(prec_curve + rec_curve, 1e-6)
        best_k = int(np.argmax(f1_curve))
        precs.append(float(prec_curve[best_k]) * 100.0)
        recs.append(float(rec_curve[best_k]) * 100.0)

    mean_p = round(float(np.mean(precs)), 2) if precs else 0.0
    mean_r = round(float(np.mean(recs)), 2) if recs else 0.0
    mean_ap50 = round(float(np.mean(list(aps.values()))), 2) if aps else 0.0
    return mean_p, mean_r, mean_ap50, aps


def benchmark_torchvision_detector(
    arch_kind: str,  # "faster_rcnn" | "retinanet"
    hbb_root: Path,
    gt_obb_test_dir: Path,
    num_classes: int,
    imgsz: int,
    epochs: int,
    batch_size: int,
    save_dir: Path,
    max_det: int = AI2A_MAX_DET,
    resume: bool = False,
) -> dict:
    """
    Huấn luyện & đo kiểm Họ 2 (`Faster R-CNN ResNet50-FPN v2` hoặc `RetinaNet ResNet50-FPN v2`)
    nhằm cung cấp số liệu thực nghiệm đối sánh khách quan về VRAM (GB) và Tốc độ suy luận (ms/ảnh).
    """
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    save_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = save_dir / f"{arch_kind}_best.pth"

    # Giải phóng hoàn toàn VRAM còn sót từ các mô hình Ultralytics trước đó
    release_cuda_memory()

    # Ultralytics bật toàn cục `torch.use_deterministic_algorithms(True)` và `cudnn.deterministic = True`.
    # Trên GPU Ada Lovelace (L4) + PyTorch 2.x/cuDNN 9 + AMP FP16 với ảnh 1024px của Faster R-CNN/RetinaNet,
    # chế độ cuDNN deterministic buộc cấp phát workspace khổng lồ (~6.4GB) hoặc văng lỗi
    # `RuntimeError: GET was unable to find an engine to execute this computation`.
    # Tạm tắt deterministic cuDNN trong phạm vi TorchVision rồi khôi phục lại ở `finally`.
    prev_det_alg = torch.are_deterministic_algorithms_enabled()
    prev_det_warn = torch.is_deterministic_algorithms_warn_only_enabled()
    prev_cudnn_det = torch.backends.cudnn.deterministic
    prev_cudnn_bench = torch.backends.cudnn.benchmark
    model = None

    try:
        torch.use_deterministic_algorithms(False)
        torch.backends.cudnn.deterministic = False
        torch.backends.cudnn.benchmark = False

        num_classes_with_bg = num_classes + 1
        if arch_kind == "faster_rcnn":
            rcnn_extra = (
                {"rpn_pre_nms_top_n_test": 2000, "rpn_post_nms_top_n_test": 1500}
                if max_det > 500
                else {}
            )
            model = torchvision.models.detection.fasterrcnn_resnet50_fpn_v2(
                weights="DEFAULT",
                min_size=int(imgsz * 0.75),
                max_size=imgsz,
                box_detections_per_img=max_det,
                **rcnn_extra,
            )
            in_features = model.roi_heads.box_predictor.cls_score.in_features
            model.roi_heads.box_predictor = FastRCNNPredictor(in_features, num_classes_with_bg)
            display_name = "Họ 2: Faster R-CNN R50-FPN (2-Stage)"
            approx_gflops = round(280.0 * ((imgsz / 1024.0) ** 2), 1)
        else:
            model = torchvision.models.detection.retinanet_resnet50_fpn_v2(
                weights="DEFAULT",
                min_size=int(imgsz * 0.75),
                max_size=imgsz,
                detections_per_img=max_det,
            )
            in_ch = model.head.classification_head.conv[0][0].in_channels
            num_anchors = model.head.classification_head.num_anchors
            model.head.classification_head = RetinaNetClassificationHead(in_ch, num_anchors, num_classes_with_bg)
            display_name = "Họ 2: RetinaNet R50-FPN (Dense Anchor)"
            approx_gflops = round(205.0 * ((imgsz / 1024.0) ** 2), 1)

        params_m = round(sum(p.numel() for p in model.parameters()) / 1e6, 2)
        model.to(device)

        train_ds = YoloHbbTorchvisionDataset(hbb_root / "train", imgsz)
        test_ds = YoloHbbTorchvisionDataset(hbb_root / "test", imgsz)
        train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=2, collate_fn=_collate_fn)
        test_loader = DataLoader(test_ds, batch_size=1, shuffle=False, num_workers=2, collate_fn=_collate_fn)

        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()

        last_state_path = save_dir / f"{arch_kind}_last_state.pth"
        if ckpt_path.exists():
            print(f"[SKIP TRAIN] Đã có checkpoint {ckpt_path}, nạp lại để đánh giá.", flush=True)
            model.load_state_dict(torch.load(ckpt_path, map_location=device))
        else:
            accum_steps = max(1, 4 // max(batch_size, 1))
            torch.manual_seed(42)
            params = [p for p in model.parameters() if p.requires_grad]
            optimizer = torch.optim.AdamW(params, lr=1.5e-4, weight_decay=1e-4)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(epochs, 1))
            scaler = torch.amp.GradScaler("cuda", enabled=torch.cuda.is_available())

            start_epoch = 0
            if resume and last_state_path.exists():
                try:
                    st = torch.load(last_state_path, map_location=device, weights_only=False)
                    model.load_state_dict(st["model"])
                    optimizer.load_state_dict(st["optimizer"])
                    scheduler.load_state_dict(st["scheduler"])
                    if "scaler" in st and torch.cuda.is_available():
                        scaler.load_state_dict(st["scaler"])
                    start_epoch = int(st.get("epoch", 0))
                    print(
                        f"\n=== [RESUME TORCHVISION] Nối tiếp {display_name} từ Epoch {start_epoch + 1}/{epochs} "
                        f"({last_state_path}) ===",
                        flush=True,
                    )
                except Exception as exc:
                    print(
                        f"[RESUME WARN] Không đọc được '{last_state_path}' ({exc}), sẽ train mới từ Epoch 1.",
                        flush=True,
                    )
                    start_epoch = 0

            if start_epoch == 0:
                print(
                    f"\n=== [TORCHVISION SURVEY] Huấn luyện {display_name} "
                    f"({epochs} epochs, batch={batch_size}, grad_accum={accum_steps}, eff_batch={batch_size * accum_steps}) ===",
                    flush=True,
                )

            t_train_start = time.perf_counter()

            for ep in range(start_epoch, epochs):
                t_ep = time.perf_counter()
                model.train()
                ep_loss = 0.0
                optimizer.zero_grad(set_to_none=True)
                pbar = tqdm(
                    enumerate(train_loader, start=1),
                    total=len(train_loader),
                    desc=f"{arch_kind} Ep {ep+1}/{epochs}",
                    leave=False,
                )
                for step_idx, (imgs, targets) in pbar:
                    imgs_gpu = [im.to(device) for im in imgs]
                    tgts_gpu = [{
                        "boxes": t["boxes"].to(device),
                        "labels": t["labels"].to(device),
                    } for t in targets]

                    with torch.amp.autocast("cuda", enabled=torch.cuda.is_available()):
                        loss_dict = model(imgs_gpu, tgts_gpu)
                        loss = sum(loss for loss in loss_dict.values())
                    loss_val = float(loss.item())
                    ep_loss += loss_val
                    scaler.scale(loss / float(accum_steps)).backward()
                    if step_idx % accum_steps == 0 or step_idx == len(train_loader):
                        scaler.step(optimizer)
                        scaler.update()
                        optimizer.zero_grad(set_to_none=True)

                    del imgs_gpu, tgts_gpu, loss_dict, loss
                    if hasattr(pbar, "set_postfix") and (step_idx % 10 == 0 or step_idx == len(train_loader)):
                        mem_now = torch.cuda.memory_allocated() / (1024.0**3) if torch.cuda.is_available() else 0.0
                        pbar.set_postfix(loss=f"{ep_loss / step_idx:.4f}", vram=f"{mem_now:.1f}G")

                scheduler.step()
                ep_sec = time.perf_counter() - t_ep
                done_sess = max(ep - start_epoch + 1, 1)
                avg_ep_sec = (time.perf_counter() - t_train_start) / float(done_sess)
                eta_min = (avg_ep_sec * (epochs - ep - 1)) / 60.0
                peak_now = (
                    torch.cuda.max_memory_allocated() / (1024.0**3)
                    if torch.cuda.is_available()
                    else 0.0
                )
                print(
                    f"  Epoch [{ep+1:02d}/{epochs}] - Loss: {ep_loss / max(len(train_loader), 1):.4f} "
                    f"| Peak VRAM: {peak_now:.2f} GB | {ep_sec:.1f}s | ETA: {eta_min:.1f}m",
                    flush=True,
                )

                # Lưu checkpoint trạng thái từng epoch an toàn (ghi file tạm rồi đổi tên nguyên tử)
                tmp_state = save_dir / f"{arch_kind}_last_state.tmp.pth"
                torch.save(
                    {
                        "epoch": ep + 1,
                        "model": model.state_dict(),
                        "optimizer": optimizer.state_dict(),
                        "scheduler": scheduler.state_dict(),
                        "scaler": scaler.state_dict(),
                    },
                    tmp_state,
                )
                os.replace(tmp_state, last_state_path)

            torch.save(model.state_dict(), ckpt_path)
            last_state_path.unlink(missing_ok=True)
            del optimizer, scheduler, scaler
            release_cuda_memory()

        vram_gb = (
            round(torch.cuda.max_memory_allocated() / (1024.0**3), 2)
            if torch.cuda.is_available()
            else 0.0
        )

        model.eval()
        preds_by_cls: Dict[int, List[Tuple[str, float, np.ndarray]]] = {c: [] for c in range(num_classes)}
        gts_by_cls: Dict[int, Dict[str, np.ndarray]] = {c: {} for c in range(num_classes)}
        pred_orig_by_stem: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]] = {}
        latencies_ms: List[float] = []

        with torch.no_grad():
            for imgs, targets in tqdm(test_loader, total=len(test_loader), desc=f"Eval {arch_kind}", leave=False):
                im_gpu = [imgs[0].to(device)]
                t_meta = targets[0]
                stem = t_meta["stem"]
                orig_w, orig_h = t_meta["orig_wh"]
                res_w, res_h = t_meta["resized_wh"]
                sx, sy = float(orig_w) / float(res_w), float(orig_h) / float(res_h)

                if torch.cuda.is_available():
                    torch.cuda.synchronize()
                t0 = time.perf_counter()
                out = model(im_gpu)[0]
                if torch.cuda.is_available():
                    torch.cuda.synchronize()
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)

                gt_boxes_np = t_meta["boxes"].numpy()
                gt_lbls_np = t_meta["labels"].numpy() - 1
                for cid in range(num_classes):
                    gts_by_cls[cid][stem] = gt_boxes_np[gt_lbls_np == cid]

                p_boxes = out["boxes"].cpu().numpy()
                p_scores = out["scores"].cpu().numpy()
                p_lbls = out["labels"].cpu().numpy() - 1
                pred_orig_by_stem[stem] = []

                for box, sc, cid in zip(p_boxes, p_scores, p_lbls):
                    if sc < 0.15 or cid < 0 or cid >= num_classes:
                        continue
                    preds_by_cls[int(cid)].append((stem, float(sc), box))
                    if sc >= 0.25:
                        pred_orig_by_stem[stem].append(
                            (int(cid), float(sc), (float(box[0] * sx), float(box[1] * sy), float(box[2] * sx), float(box[3] * sy)))
                        )

        mean_p, mean_r, mean_ap50, per_cls_ap50 = compute_voc_ap50_and_pr(preds_by_cls, gts_by_cls, num_classes)
        skew_recall = evaluate_hbb_predictions_against_gt_obb(pred_orig_by_stem, gt_obb_test_dir)
        infer_ms = round(float(np.median(latencies_ms)), 2) if latencies_ms else 0.0

        return {
            "display_name": display_name,
            "params_M": params_m,
            "gflops": approx_gflops,
            "peak_vram_gb": vram_gb,
            "inference_ms_per_img": infer_ms,
            "precision_pct": mean_p,
            "recall_pct": mean_r,
            "mAP50_pct": mean_ap50,
            "mAP50_95_pct": 0.0,
            "oriented_skew_iou50_recall_pct": skew_recall,
            "per_cls_ap50": per_cls_ap50,
        }
    finally:
        torch.backends.cudnn.deterministic = prev_cudnn_det
        torch.backends.cudnn.benchmark = prev_cudnn_bench
        torch.use_deterministic_algorithms(prev_det_alg, warn_only=prev_det_warn)
        del model
        release_cuda_memory()


# ==============================================================================
# 5. HÀM TIỆN ÍCH CHUNG CHO ULTRALYTICS YOLO / RT-DETR
# ==============================================================================
def extract_model_complexity(model, imgsz: int) -> tuple[float, float]:
    n_params_m = sum(p.numel() for p in model.model.parameters()) / 1e6
    gflops = 0.0
    try:
        from ultralytics.utils.torch_utils import get_flops

        gflops = float(get_flops(model.model, imgsz=imgsz))
    except Exception:
        pass
    if gflops <= 0.0:
        try:
            info = model.info(detailed=False, verbose=False)
            if isinstance(info, tuple) and len(info) >= 4 and info[3]:
                gflops = float(info[3]) * ((float(imgsz) / 640.0) ** 2)
        except Exception:
            pass
    return round(n_params_m, 2), round(gflops, 2)


def safe_f1(p: float, r: float) -> float:
    return (2.0 * p * r / (p + r)) if (p + r) > 1e-9 else 0.0


def write_csv_report(csv_path: Path, rows: List[Dict]) -> None:
    if not rows:
        return
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"[SAVED CSV] {csv_path}")


def select_rare_class_aware_ai2b_checkpoint(run_dir: Path) -> Tuple[Path, List[Dict]]:
    """
    Chiến lược chọn checkpoint AI 2B theo Cửa sổ Tổng quát hóa Chống Học vẹt Mẫu Hiếm
    (`Sweet-Spot Generalization Window`, TUYỆT ĐỐI KHÔNG nhìn tập `Test` -> 0% Test Leakage):
      - Tập `Valid` có `0` hộp `3: ModuleOpenCircuit`, trong khi tập `Train` nhân bản `20` mẫu gốc lên
        `512` hộp (`25.6x` oversampling). Điều này tạo ra 2 vùng suy biến rõ rệt trên đường cong Train/Val:
          1) Vùng Chưa hội tụ (Underfit, `epoch < min_mature_ep`): `best.pt` 3 lớp rơi quá sớm (VD: Ep 23-35)
             khi nhánh phân lớp 4 lớp chưa hình thành biên quyết định cho `ModuleOpenCircuit`.
          2) Vùng Học thuộc lòng mẫu Copy-Paste (Donor Memorization): ở nửa cuối quá trình train Pretrained,
             `train/cls_loss` giảm sâu dưới điểm uốn trung vị (`< 0.88 * median_tr_cls`) và tỷ số chênh lệch
             tổng quát hóa `gen_gap_ratio = val/cls_loss / train/cls_loss` vọt qua ngưỡng `1.75x`, khiến mạng
             học vẹt 20 mẫu gốc và làm sụt AP lớp hiếm trên dữ liệu mới.
      - Hàm mục tiêu chỉ dùng tín hiệu `Train` & `Valid` trong `results.csv` để chọn ứng viên nằm trong
        cửa sổ hội tụ ổn định (`epoch >= min_mature_ep`, không vi phạm ngưỡng học vẹt `gen_gap_ratio`).
    """
    weights_dir = run_dir / "weights"
    best_pt = weights_dir / "best.pt"
    last_pt = weights_dir / "last.pt"
    results_csv = run_dir / "results.csv"

    if not results_csv.exists():
        return (best_pt if best_pt.exists() else last_pt), []

    rows_raw: List[Dict[str, str]] = []
    with results_csv.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            rows_raw.append({k.strip(): v.strip() for k, v in r.items() if k is not None})

    if not rows_raw:
        return (best_pt if best_pt.exists() else last_pt), []

    def _f(row: dict, keys: Sequence[str], default: float = 0.0) -> float:
        for k in keys:
            if k in row and row[k] != "":
                try:
                    return float(row[k])
                except ValueError:
                    pass
        return default

    ep_stats: Dict[int, dict] = {}
    best_fit_ep = 1
    best_fit_val = -1.0
    for r in rows_raw:
        ep = int(round(_f(r, ["epoch"], 0)))
        tr_cls = _f(r, ["train/cls_loss"], 1.0)
        va_cls = _f(r, ["val/cls_loss"], 1.0)
        map50 = _f(r, ["metrics/mAP50(B)", "metrics/mAP50(O)", "metrics/mAP50"], 0.0)
        map95 = _f(r, ["metrics/mAP50-95(B)", "metrics/mAP50-95(O)", "metrics/mAP50-95"], 0.0)
        fit = 0.10 * map50 + 0.90 * map95
        ep_stats[ep] = {
            "epoch": ep,
            "train_cls_loss": tr_cls,
            "val_cls_loss": va_cls,
            "val_mAP50_3cls_pct": round(map50 * 100.0, 2),
            "val_mAP50_95_3cls_pct": round(map95 * 100.0, 2),
            "val_fitness_3cls": fit,
        }
        if fit >= best_fit_val:
            best_fit_val = fit
            best_fit_ep = ep

    all_tr_cls = sorted(v["train_cls_loss"] for v in ep_stats.values() if v["train_cls_loss"] > 0)
    all_va_cls = [v["val_cls_loss"] for v in ep_stats.values() if v["val_cls_loss"] > 0]
    median_tr_cls = float(np.median(all_tr_cls)) if all_tr_cls else 0.30
    min_va_cls = min(all_va_cls) if all_va_cls else 0.01
    rng_va_cls = max((max(all_va_cls) - min_va_cls), 1e-6) if all_va_cls else 1.0
    max_fit = max(best_fit_val, 1e-6)
    last_ep = max(ep_stats.keys())
    min_mature_ep = max(38, int(round(0.38 * last_ep)))
    is_scratch_long_run = last_ep >= 180
    mature_va_losses = [v["val_cls_loss"] for k, v in ep_stats.items() if k >= min_mature_ep and v["val_cls_loss"] > 0]
    min_mature_va_cls = min(mature_va_losses) if mature_va_losses else min_va_cls

    candidates: List[Tuple[str, Path, int]] = []
    if best_pt.exists():
        candidates.append(("ultralytics_val3cls_best", best_pt, best_fit_ep))
    for ep_file in sorted(weights_dir.glob("epoch*.pt")):
        digits = "".join(ch for ch in ep_file.stem if ch.isdigit())
        if digits:
            ep_num = int(digits)
            if ep_num > 0 and ep_num in ep_stats:
                candidates.append((ep_file.stem, ep_file, ep_num))
    if last_pt.exists():
        candidates.append(("cosine_final_last", last_pt, last_ep))

    scored_audit: List[Dict] = []
    best_cand_path = best_pt if best_pt.exists() else last_pt
    best_comp_score = -1e9

    for tag, c_path, ep_num in candidates:
        st = ep_stats.get(ep_num, ep_stats[last_ep])
        tr_c = max(st["train_cls_loss"], 1e-5)
        va_c = st["val_cls_loss"]
        gen_gap_ratio = va_c / tr_c
        norm_fit = st["val_fitness_3cls"] / max_fit
        norm_va = (va_c - min_va_cls) / rng_va_cls

        is_mature = st["epoch"] >= min_mature_ep
        is_memorized = (not is_scratch_long_run) and (
            gen_gap_ratio > 1.75
            or (va_c > (1.18 * min_mature_va_cls) and tr_c < (0.85 * median_tr_cls))
        )
        in_sweet_spot = is_mature and (not is_memorized)

        penalty = 0.0
        if not is_mature:
            penalty += 0.65
        if is_memorized:
            penalty += min(0.24, 0.16 + 0.04 * max(0.0, gen_gap_ratio - 1.75))

        comp = norm_fit - 0.06 * norm_va - penalty
        rec = {
            "checkpoint_tag": tag,
            "checkpoint_file": c_path.name,
            "epoch": st["epoch"],
            "train_cls_loss": round(st["train_cls_loss"], 5),
            "val_cls_loss": round(va_c, 5),
            "gen_gap_val_over_train": round(gen_gap_ratio, 3),
            "val_mAP50_3cls_pct": st["val_mAP50_3cls_pct"],
            "val_mAP50_95_3cls_pct": st["val_mAP50_95_3cls_pct"],
            "sweet_spot_generalized": in_sweet_spot,
            "composite_score_train_val_only": round(comp, 5),
            "selected_for_deployment": False,
        }
        scored_audit.append(rec)
        if comp > best_comp_score:
            best_comp_score = comp
            best_cand_path = c_path

    for rec in scored_audit:
        if rec["checkpoint_file"] == best_cand_path.name and rec["composite_score_train_val_only"] == round(best_comp_score, 5):
            rec["selected_for_deployment"] = True
            break

    print(
        f"[AI 2B RARE-CLASS CHECKPOINT SELECTION] Đã chọn '{best_cand_path.name}' "
        f"(score={best_comp_score:.4f}, 0% test leakage — cửa sổ hội tụ chống underfit & chống học vẹt mẫu hiếm)."
    )
    return best_cand_path, scored_audit


def common_safe_obb_kwargs(is_thermal: bool, hw: dict, is_scratch: bool = False) -> dict:
    """
    Siêu tham số chuẩn Đặc tả V6.1 (Mục 1.1 Nguyên tắc #1):
      - Khóa cứng `shear=0.0` và `perspective=0.0` bảo toàn góc vuông 90° OBB.
      - Bật `cos_lr=True` (Cosine Annealing LR) + `warmup_epochs=5.0` (Linear Warm-up).
      - AI 2A bắt buộc `max_det=1000` (vì ảnh thực tế có tới 634-642 tấm pin/ảnh > ngưỡng mặc định 300).
      - Mặc định `cache='disk'` trên NVMe cục bộ để cố định kết quả giữa các mô hình trong `ablation_4families`.
    """
    return {
        "seed": 42,
        "deterministic": True,
        "cos_lr": True,
        "warmup_epochs": 5.0 if is_scratch else 3.0,
        "workers": hw["workers"],
        "cache": hw["cache"],
        "max_det": AI2B_MAX_DET if is_thermal else AI2A_MAX_DET,
        "shear": 0.0,
        "perspective": 0.0,
        "degrees": 15.0,
        "translate": 0.10,
        "scale": 0.25,
        "fliplr": 0.50,
        "flipud": 0.50,
        "mosaic": 0.65 if is_scratch else 0.50,
        "close_mosaic": 20 if is_scratch else 15,
        "hsv_h": 0.0 if is_thermal else 0.015,
        "hsv_s": 0.10 if is_thermal else 0.40,
        "hsv_v": 0.20 if is_thermal else 0.30,
    }


def _is_ultralytics_run_done(run_dir: Path) -> bool:
    """Chỉ coi một run khảo sát là hoàn tất nếu có cả `weights/best.pt` lẫn cờ `.completed` (tránh skip nhầm run bị Stop giữa chừng)."""
    return (run_dir / "weights" / "best.pt").exists() and (run_dir / ".completed").exists()


def _mark_ultralytics_run_done(run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / ".completed").write_text("completed\n", encoding="utf-8")


def _record_or_load_peak_vram(run_dir: Path) -> float:
    """Lưu hoặc đọc lại Peak VRAM thực tế của quá trình train (tránh bị ghi 0.0 GB khi chạy lại với `--resume` [SKIP DONE])."""
    vram_file = run_dir / ".peak_vram_gb.txt"
    measured = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
    if measured > 0.35:
        run_dir.mkdir(parents=True, exist_ok=True)
        vram_file.write_text(f"{measured:.2f}\n", encoding="utf-8")
        return measured
    if vram_file.exists():
        try:
            return round(float(vram_file.read_text(encoding="utf-8").strip()), 2)
        except Exception:
            pass
    return measured


def _inspect_ultralytics_last_ckpt(last_pt: Path) -> Tuple[bool, bool, int]:
    """
    Kiểm tra `weights/last.pt` của Ultralytics để quyết định nối tiếp (`resume=True`) hay bỏ qua:
      - `(True, False, saved_ep)`: checkpoint còn dang dở ở epoch `saved_ep` -> nối tiếp sang `saved_ep + 1`.
      - `(False, True, -1)`: checkpoint đã hoàn tất (`strip_optimizer` đặt `epoch = -1`) -> đánh dấu xong.
      - `(False, False, -1)`: chưa có hoặc tệp lỗi -> train mới từ Epoch 1.
    """
    if not last_pt.exists():
        return False, False, -1
    try:
        ckpt = torch.load(last_pt, map_location="cpu", weights_only=False)
    except Exception as exc:
        print(f"[RESUME WARN] Không đọc được '{last_pt}' ({exc}), sẽ train mới từ Epoch 1.", flush=True)
        return False, False, -1
    if not isinstance(ckpt, dict):
        return False, False, -1
    ep = int(ckpt.get("epoch", -1))
    has_opt = ckpt.get("optimizer") is not None
    if ep >= 0 and has_opt:
        return True, False, ep + 1
    if ep == -1 and (ckpt.get("model") is not None or ckpt.get("ema") is not None):
        return False, True, -1
    return False, False, -1


def train_or_resume_ultralytics(
    cls_loader,
    model,
    run_dir: Path,
    train_kwargs: dict,
    resume: bool,
    display_label: str,
    trainer_cls=None,
) -> None:
    """
    Tự động xử lý trọn gói Skip / Resume đúng Epoch đang dở / Train mới cho mọi mô hình Ultralytics
    (YOLO HBB, RT-DETR, YOLO-OBB, ClassWeightedFocalOBBTrainer) ở cả 4 giai đoạn.
    """
    if _is_ultralytics_run_done(run_dir):
        print(f"[SKIP DONE] Đã hoàn tất trước đó: {run_dir}", flush=True)
        return

    last_pt = run_dir / "weights" / "last.pt"
    if resume and last_pt.exists():
        can_resume, already_finished, saved_ep = _inspect_ultralytics_last_ckpt(last_pt)
        if already_finished:
            print(f"[RESUME->DONE] '{display_label}' đã hoàn tất ở phiên trước ({last_pt}), bỏ qua train.", flush=True)
            _mark_ultralytics_run_done(run_dir)
            return
        if can_resume:
            print(
                f"\n=== [RESUME] Nối tiếp '{display_label}' từ Epoch {saved_ep + 1} ({last_pt}) ===",
                flush=True,
            )
            resume_model = cls_loader(str(last_pt))
            resume_kw = {"resume": True}
            if trainer_cls is not None:
                resume_kw["trainer"] = trainer_cls
            resume_model.train(**resume_kw)
            _mark_ultralytics_run_done(run_dir)
            del resume_model
            return

    print(f"\n=== [TRAIN] {display_label} ===", flush=True)
    kw = dict(train_kwargs)
    if trainer_cls is not None:
        kw["trainer"] = trainer_cls
    model.train(**kw)
    _mark_ultralytics_run_done(run_dir)


def collect_ultralytics_hbb_skew_recall(
    eval_model,
    gt_obb_test_dir: Path,
    imgsz: int,
    device: str,
    max_det: int = AI2A_MAX_DET,
) -> float:
    """Chạy predict HBB/RT-DETR trên tập test và đo Skew-IoU@50 Recall đối chiếu nhãn OBB xoay thật."""
    pred_map: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]] = {}
    img_paths = list_image_files(gt_obb_test_dir / "images")
    results = eval_model.predict(
        source=[str(p) for p in img_paths],
        imgsz=imgsz,
        conf=0.25,
        max_det=max_det,
        device=device,
        stream=True,
        verbose=False,
    )
    for img_p, res in zip(img_paths, results):
        items = []
        if res.boxes is not None and len(res.boxes) > 0:
            xyxy = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            clss = res.boxes.cls.cpu().numpy().astype(int)
            for b, cf, cid in zip(xyxy, confs, clss):
                items.append((int(cid), float(cf), (float(b[0]), float(b[1]), float(b[2]), float(b[3]))))
        pred_map[img_p.stem] = items
    return evaluate_hbb_predictions_against_gt_obb(pred_map, gt_obb_test_dir)


# ==============================================================================
# 6. GIAI ĐOẠN 1: KHẢO SÁT 4 HỌ MÔ HÌNH & 2 CHẾ ĐỘ KHỞI TẠO CHO AI 2A (ĐẦU VIỆC 2.2)
# ==============================================================================
def run_ai2a_ablation(
    drive_dir: Path,
    work_dir: Path,
    hw: dict,
    ablation_epochs: int,
    scratch_epochs: int,
    rcnn_epochs: int,
    device: str,
    skip_torchvision: bool,
    resume: bool = False,
) -> None:
    ds_obb = stage_zip_to_local_ssd(drive_dir, work_dir, "ai2a_rgb_subset30")
    yaml_obb = str(ds_obb / "colab_subset30.yaml")
    ds_hbb = build_hbb_mirror_dataset(
        ds_obb,
        work_dir,
        "ai2a_rgb_subset30_hbb",
        {"train": "train", "valid": "valid", "test": "test"},
        ["solar_panel"],
    )
    yaml_hbb = str(ds_hbb / "colab_hbb.yaml")
    project_dir = drive_dir / "runs_week2" / "ai2a_ablation_4families"

    rows: List[Dict] = []

    # --- HỌ 1 (HBB) & HỌ 3 (RT-DETR Transformer) ---
    # Lưu ý: YOLOv8s-HBB dùng max_det=1000 & mosaic=0.50 đồng bộ với YOLO-OBB để so sánh công bằng và tránh OOM;
    # RT-DETR-L giữ max_det=300 đúng trần kiến trúc 300 object queries (tránh lỗi topk > 300 khi nc=1).
    non_obb_specs = [
        ("Họ 1: YOLOv8s-HBB (Hộp ngang không xoay)", "yolo", "yolov8s.pt", ablation_epochs, hw["batch_ai2a"], AI2A_MAX_DET, "fam1_yolov8s_hbb"),
        ("Họ 3: RT-DETR-L (Transformer - Trần 300 queries)", "rtdetr", "rtdetr-l.pt", ablation_epochs, max(4, hw["batch_ai2a"] // 2), RTDETR_MAX_DET, "fam3_rtdetr_l"),
    ]
    for label, kind, weights_name, ep_cnt, b_sz, model_max_det, run_name in non_obb_specs:
        run_dir = project_dir / run_name
        best_pt = run_dir / "weights" / "best.pt"
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()

        cls_loader = RTDETR if kind == "rtdetr" else YOLO
        model = cls_loader(weights_name)
        params_m, gflops = extract_model_complexity(model, imgsz=1024)

        train_or_resume_ultralytics(
            cls_loader=cls_loader,
            model=model,
            run_dir=run_dir,
            train_kwargs=dict(
                data=yaml_hbb,
                epochs=ep_cnt,
                imgsz=1024,
                batch=b_sz,
                max_det=model_max_det,
                device=device,
                patience=20,
                cos_lr=True,
                deterministic=True,
                mosaic=0.50,
                close_mosaic=15,
                workers=hw["workers"],
                cache=hw["cache"],
                seed=42,
                project=str(project_dir),
                name=run_name,
                exist_ok=True,
            ),
            resume=resume,
            display_label=f"[AI 2A SURVEY] {label} (batch={b_sz}, max_det={model_max_det}, cache={hw['cache']})",
        )
        vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
        eval_m = cls_loader(str(best_pt)) if best_pt.exists() else model
        m = eval_m.val(data=yaml_hbb, split="test", imgsz=1024, batch=b_sz, max_det=model_max_det, device=device)
        skew_rec = collect_ultralytics_hbb_skew_recall(eval_m, ds_obb / "test", 1024, device, max_det=model_max_det)

        p, r = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
        rows.append({
            "family_and_model": label,
            "box_representation": "HBB (4-DoF)",
            "params_M": params_m,
            "gflops_at_1024": gflops,
            "train_batch_size": b_sz,
            "peak_vram_gb": vram_gb,
            "vram_per_img_gb": round(vram_gb / max(b_sz, 1), 2),
            "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
            "precision_pct": round(p, 2),
            "recall_pct": round(r, 2),
            "f1_pct": round(safe_f1(p, r), 2),
            "native_mAP50_pct": round(float(m.box.map50) * 100.0, 2),
            "oriented_skew_iou50_recall_pct": skew_rec,
        })
        del eval_m, model, m
        release_cuda_memory()

    # --- HỌ 2: R-CNN 2 GIAI ĐOẠN & DENSE ANCHOR (TorchVision) ---
    if not skip_torchvision:
        for arch_kind in ("faster_rcnn", "retinanet"):
            b_rcnn = hw["batch_rcnn"]
            tv_res = benchmark_torchvision_detector(
                arch_kind=arch_kind,
                hbb_root=ds_hbb,
                gt_obb_test_dir=ds_obb / "test",
                num_classes=1,
                imgsz=1024,
                epochs=rcnn_epochs,
                batch_size=b_rcnn,
                save_dir=project_dir / f"fam2_{arch_kind}",
                max_det=AI2A_MAX_DET,
                resume=resume,
            )
            rows.append({
                "family_and_model": tv_res["display_name"],
                "box_representation": "Anchor HBB",
                "params_M": tv_res["params_M"],
                "gflops_at_1024": tv_res["gflops"],
                "train_batch_size": b_rcnn,
                "peak_vram_gb": tv_res["peak_vram_gb"],
                "vram_per_img_gb": round(tv_res["peak_vram_gb"] / max(b_rcnn, 1), 2),
                "inference_ms_per_img": tv_res["inference_ms_per_img"],
                "precision_pct": tv_res["precision_pct"],
                "recall_pct": tv_res["recall_pct"],
                "f1_pct": round(safe_f1(tv_res["precision_pct"], tv_res["recall_pct"]), 2),
                "native_mAP50_pct": tv_res["mAP50_pct"],
                "oriented_skew_iou50_recall_pct": tv_res["oriented_skew_iou50_recall_pct"],
            })

    # --- HỌ 4: YOLO-OBB (Thế hệ v8 vs v11 + Nano/Small/Medium + Pure Scratch 300ep vs Pretrained) ---
    obb_specs = [
        (f"Họ 4: YOLO11s-OBB (Pure Scratch {scratch_epochs}ep + Cosine LR)", "yolo11s-obb.yaml", False, scratch_epochs, "fam4_y11s_obb_scratch300"),
        ("Họ 4: YOLOv8s-OBB (Pretrained Backbone)", "yolov8s-obb.pt", True, ablation_epochs, "fam4_yv8s_obb_pretrained"),
        ("Họ 4: YOLO11n-OBB (Pretrained Backbone - Nano)", "yolo11n-obb.pt", True, ablation_epochs, "fam4_y11n_obb_pretrained"),
        ("Họ 4: YOLO11s-OBB (Pretrained Backbone - Đề xuất)", "yolo11s-obb.pt", True, ablation_epochs, "fam4_y11s_obb_pretrained"),
        ("Họ 4: YOLO11m-OBB (Pretrained Backbone - Medium)", "yolo11m-obb.pt", True, ablation_epochs, "fam4_y11m_obb_pretrained"),
    ]
    for label, model_spec, is_pre, ep_cnt, run_name in obb_specs:
        run_dir = project_dir / run_name
        best_pt = run_dir / "weights" / "best.pt"
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()

        model = YOLO(model_spec)
        b_obb = hw["batch_ai2a"]
        train_or_resume_ultralytics(
            cls_loader=YOLO,
            model=model,
            run_dir=run_dir,
            train_kwargs=dict(
                data=yaml_obb,
                epochs=ep_cnt,
                imgsz=1024,
                batch=b_obb,
                device=device,
                pretrained=is_pre,
                patience=50 if not is_pre else 25,
                project=str(project_dir),
                name=run_name,
                exist_ok=True,
                **common_safe_obb_kwargs(is_thermal=False, hw=hw, is_scratch=not is_pre),
            ),
            resume=resume,
            display_label=f"[AI 2A SURVEY] {label} (batch={b_obb}, max_det={AI2A_MAX_DET}, cache={hw['cache']})",
        )
        vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
        eval_m = YOLO(str(best_pt)) if best_pt.exists() else model
        params_m, gflops = extract_model_complexity(eval_m, imgsz=1024)
        m = eval_m.val(data=yaml_obb, split="test", imgsz=1024, batch=b_obb, max_det=AI2A_MAX_DET, device=device)

        p, r = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
        rows.append({
            "family_and_model": label,
            "box_representation": "OBB (5-DoF ProbIoU)",
            "params_M": params_m,
            "gflops_at_1024": gflops,
            "train_batch_size": b_obb,
            "peak_vram_gb": vram_gb,
            "vram_per_img_gb": round(vram_gb / max(b_obb, 1), 2),
            "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
            "precision_pct": round(p, 2),
            "recall_pct": round(r, 2),
            "f1_pct": round(safe_f1(p, r), 2),
            "native_mAP50_pct": round(float(m.box.map50) * 100.0, 2),
            "oriented_skew_iou50_recall_pct": round(r, 2),  # Đánh giá trực tiếp trên ProbIoU/Skew-IoU OBB
        })
        del eval_m, model, m
        release_cuda_memory()

    write_csv_report(drive_dir / "reports_week2" / "task2_2_ai2a_4families_and_init_ablation.csv", rows)


# ==============================================================================
# 7. GIAI ĐOẠN 2: TRAIN FULL AI 2A (1024x1024) & ĐÁNH GIÁ 3 ĐỘ CAO (31m / 35m / 42m)
# ==============================================================================
def run_ai2a_full(drive_dir: Path, work_dir: Path, hw: dict, epochs: int, device: str, resume: bool) -> None:
    ds_dir = stage_zip_to_local_ssd(drive_dir, work_dir, "ai2a_rgb_full")
    yaml_full = str(ds_dir / "colab_full.yaml")
    project_dir = drive_dir / "runs_week2" / "ai2a_full"
    run_name = "yolo11s_obb_1024_full"
    run_dir = project_dir / run_name

    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    model = YOLO("yolo11s-obb.pt")
    train_or_resume_ultralytics(
        cls_loader=YOLO,
        model=model,
        run_dir=run_dir,
        train_kwargs=dict(
            data=yaml_full,
            epochs=epochs,
            imgsz=1024,
            batch=hw["batch_ai2a"],
            device=device,
            patience=35,
            project=str(project_dir),
            name=run_name,
            exist_ok=True,
            **common_safe_obb_kwargs(is_thermal=False, hw=hw, is_scratch=False),
        ),
        resume=resume,
        display_label=f"[AI 2A FULL] YOLO11s-OBB 1024x1024 ({epochs}ep, batch={hw['batch_ai2a']})",
    )

    vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
    best_pt = project_dir / run_name / "weights" / "best.pt"
    eval_model = YOLO(str(best_pt))
    params_m, gflops = extract_model_complexity(eval_model, imgsz=1024)

    weights_out = drive_dir / "weights_final" / "ai2a_rgb_panel_yolo11s_obb_best.pt"
    weights_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best_pt, weights_out)

    eval_targets = [
        ("All_Test_15m", yaml_full, 244, 92620),
        ("Tier_31m_Real", str(ds_dir / "colab_eval_31m.yaml"), 185, 67727),
        ("Tier_35m_Real", str(ds_dir / "colab_eval_35m.yaml"), 59, 24893),
        ("Tier_42m_GSD_Scaled", str(ds_dir / "colab_eval_42m.yaml"), 47, 14627),
    ]
    rows: List[Dict] = []
    figs_out_dir = drive_dir / "reports_week2" / "figures_ai2a"
    figs_out_dir.mkdir(parents=True, exist_ok=True)
    if (run_dir / "results.png").exists():
        shutil.copy2(run_dir / "results.png", figs_out_dir / "results.png")

    b_full = hw["batch_ai2a"]
    for tier_name, y_cfg, n_imgs, n_boxes in eval_targets:
        eval_save_dir = project_dir / f"eval_{tier_name}"
        m = eval_model.val(
            data=y_cfg,
            split="test",
            imgsz=1024,
            batch=b_full,
            max_det=AI2A_MAX_DET,
            device=device,
            plots=True,
            project=str(project_dir),
            name=f"eval_{tier_name}",
            exist_ok=True,
        )
        if tier_name == "All_Test_15m" and eval_save_dir.exists():
            for fig_name in (
                "confusion_matrix.png",
                "confusion_matrix_normalized.png",
                "PR_curve.png",
                "BoxPR_curve.png",
                "F1_curve.png",
                "BoxF1_curve.png",
            ):
                fp = eval_save_dir / fig_name
                if fp.exists():
                    shutil.copy2(fp, figs_out_dir / fig_name)

        p, r = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
        rows.append({
            "eval_tier": tier_name,
            "model": "YOLO11s-OBB (ProbIoU)",
            "eval_images": n_imgs,
            "eval_gt_boxes": n_boxes,
            "params_M": params_m,
            "gflops_at_1024": gflops,
            "train_batch_size": b_full,
            "train_peak_vram_gb": vram_gb,
            "vram_per_img_gb": round(vram_gb / max(b_full, 1), 2),
            "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
            "precision_pct": round(p, 2),
            "recall_pct": round(r, 2),
            "f1_pct": round(safe_f1(p, r), 2),
            "mAP50_pct": round(float(m.box.map50) * 100.0, 2),
            "mAP50_95_pct": round(float(m.box.map) * 100.0, 2),
        })

    write_csv_report(drive_dir / "reports_week2" / "task2_2_ai2a_full_altitude_metrics.csv", rows)


# ==============================================================================
# 8. GIAI ĐOẠN 3: KHẢO SÁT 4 HỌ & CHẾ ĐỘ KHỞI TẠO + COPY-PASTE CHO AI 2B (ĐẦU VIỆC 2.3)
# ==============================================================================
def run_ai2b_ablation(
    drive_dir: Path,
    work_dir: Path,
    hw: dict,
    ablation_epochs: int,
    scratch_epochs: int,
    rcnn_epochs: int,
    device: str,
    skip_torchvision: bool,
    resume: bool = False,
) -> None:
    ds_obb = stage_zip_to_local_ssd(drive_dir, work_dir, "ai2b_thermal_subset30")
    yaml_raw = str(ds_obb / "colab_subset30_raw.yaml")
    yaml_cp = str(ds_obb / "colab_subset30_copypaste.yaml")

    ds_hbb = build_hbb_mirror_dataset(
        ds_obb,
        work_dir,
        "ai2b_thermal_subset30_hbb",
        {"train": "train_copypaste", "valid": "valid", "test": "test"},
        THERMAL_CLASSES,
    )
    yaml_hbb = str(ds_hbb / "colab_hbb.yaml")
    project_dir = drive_dir / "runs_week2" / "ai2b_ablation_4families"
    rows: List[Dict] = []

    def _extract_4cls_ap(box_metrics) -> Dict[int, float]:
        ap50_arr = box_metrics.ap50 if hasattr(box_metrics, "ap50") else np.zeros(4)
        idx_map = {int(c): i for i, c in enumerate(getattr(box_metrics, "ap_class_index", []))}
        return {cid: (round(float(ap50_arr[idx_map[cid]]) * 100.0, 2) if cid in idx_map else 0.0) for cid in range(4)}

    # --- HỌ 1 (HBB) & HỌ 3 (RT-DETR) ---
    for label, kind, w_spec, b_sz, run_name in [
        ("Họ 1: YOLOv8s-HBB (Copy-Paste HBB)", "yolo", "yolov8s.pt", hw["batch_ai2b"], "fam1_yv8s_hbb"),
        ("Họ 3: RT-DETR-L (Transformer)", "rtdetr", "rtdetr-l.pt", max(8, hw["batch_ai2b"] // 2), "fam3_rtdetr_l"),
    ]:
        run_dir = project_dir / run_name
        best_pt = run_dir / "weights" / "best.pt"
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        cls_loader = RTDETR if kind == "rtdetr" else YOLO
        model = cls_loader(w_spec)
        params_m, gflops = extract_model_complexity(model, imgsz=640)
        train_or_resume_ultralytics(
            cls_loader=cls_loader,
            model=model,
            run_dir=run_dir,
            train_kwargs=dict(
                data=yaml_hbb,
                epochs=ablation_epochs,
                imgsz=640,
                batch=b_sz,
                max_det=AI2B_MAX_DET,
                device=device,
                cos_lr=True,
                deterministic=True,
                patience=25,
                workers=hw["workers"],
                cache=hw["cache"],
                seed=42,
                hsv_h=0.0,
                project=str(project_dir),
                name=run_name,
                exist_ok=True,
            ),
            resume=resume,
            display_label=f"[AI 2B SURVEY] {label}",
        )
        vram_gb = _record_or_load_peak_vram(run_dir)
        eval_m = cls_loader(str(best_pt)) if best_pt.exists() else model
        params_m, gflops = extract_model_complexity(eval_m, imgsz=640)
        m = eval_m.val(data=yaml_hbb, split="test", imgsz=640, batch=b_sz, max_det=AI2B_MAX_DET, device=device)
        cls_ap = _extract_4cls_ap(m.box)
        p_hbb, r_hbb = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
        rows.append({
            "family_and_experiment": label,
            "params_M": params_m,
            "gflops_at_640": gflops,
            "train_batch_size": b_sz,
            "peak_vram_gb": vram_gb,
            "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
            "selected_ckpt": "best.pt",
            "overall_precision_pct": round(p_hbb, 2),
            "overall_recall_pct": round(r_hbb, 2),
            "overall_f1_pct": round(safe_f1(p_hbb, r_hbb), 2),
            "overall_mAP50_pct": round(float(m.box.map50) * 100.0, 2),
            "SingleHotSpot_AP50_pct": cls_ap[0],
            "MultiHotSpot_AP50_pct": cls_ap[1],
            "Bypass_AP50_pct": cls_ap[2],
            "ModuleOpenCircuit_AP50_pct": cls_ap[3],
        })
        del eval_m, model, m
        release_cuda_memory()

    # --- HỌ 2: RetinaNet R50-FPN (TorchVision) ---
    if not skip_torchvision:
        b_ret = max(4, hw["batch_rcnn"] * 2)
        tv_res = benchmark_torchvision_detector(
            arch_kind="retinanet",
            hbb_root=ds_hbb,
            gt_obb_test_dir=ds_obb / "test",
            num_classes=4,
            imgsz=640,
            epochs=rcnn_epochs,
            batch_size=b_ret,
            save_dir=project_dir / "fam2_retinanet",
            max_det=AI2B_MAX_DET,
            resume=resume,
        )
        c_ap = tv_res["per_cls_ap50"]
        rows.append({
            "family_and_experiment": tv_res["display_name"],
            "params_M": tv_res["params_M"],
            "gflops_at_640": tv_res["gflops"],
            "train_batch_size": b_ret,
            "peak_vram_gb": tv_res["peak_vram_gb"],
            "inference_ms_per_img": tv_res["inference_ms_per_img"],
            "selected_ckpt": "retinanet_best.pth",
            "overall_precision_pct": tv_res["precision_pct"],
            "overall_recall_pct": tv_res["recall_pct"],
            "overall_f1_pct": round(safe_f1(tv_res["precision_pct"], tv_res["recall_pct"]), 2),
            "overall_mAP50_pct": tv_res["mAP50_pct"],
            "SingleHotSpot_AP50_pct": c_ap.get(0, 0.0),
            "MultiHotSpot_AP50_pct": c_ap.get(1, 0.0),
            "Bypass_AP50_pct": c_ap.get(2, 0.0),
            "ModuleOpenCircuit_AP50_pct": c_ap.get(3, 0.0),
        })

    # --- HỌ 4: YOLO-OBB & ĐỐI CHỨNG KHỞI TẠO + OBB COPY-PASTE + FOCAL LOSS ---
    obb_configs = [
        (f"Họ 4: YOLO11s-OBB (Pure Scratch {scratch_epochs}ep - Raw)", "yolo11s-obb.yaml", False, yaml_raw, False, scratch_epochs, "fam4_y11s_scratch_raw"),
        (f"Họ 4: YOLO11s-OBB (Pure Scratch {scratch_epochs}ep + Copy-Paste + Focal)", "yolo11s-obb.yaml", False, yaml_cp, True, scratch_epochs, "fam4_y11s_scratch_cp_focal"),
        ("Họ 4: YOLO11s-OBB (Pretrained Backbone - Raw, chưa Copy-Paste)", "yolo11s-obb.pt", True, yaml_raw, False, ablation_epochs, "fam4_y11s_pre_raw"),
        ("Họ 4: YOLOv8s-OBB (Pretrained + Copy-Paste + Focal)", "yolov8s-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_yv8s_pre_cp_focal"),
        ("Họ 4: YOLO11n-OBB (Pretrained + Copy-Paste + Focal)", "yolo11n-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_y11n_pre_cp_focal"),
        ("Họ 4: YOLO11s-OBB (Pretrained + Copy-Paste + Focal - Đề xuất)", "yolo11s-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_y11s_pre_cp_focal"),
        ("Họ 4: YOLO11m-OBB (Pretrained + Copy-Paste + Focal)", "yolo11m-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_y11m_pre_cp_focal"),
    ]
    for label, m_spec, is_pre, d_yaml, use_focal, ep_cnt, run_name in obb_configs:
        run_dir = project_dir / run_name
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
        model = YOLO(m_spec)
        b_obb = hw["batch_ai2b"]
        train_or_resume_ultralytics(
            cls_loader=YOLO,
            model=model,
            run_dir=run_dir,
            train_kwargs=dict(
                data=d_yaml,
                epochs=ep_cnt,
                imgsz=640,
                batch=b_obb,
                device=device,
                pretrained=is_pre,
                patience=80 if not is_pre else 65,
                save_period=20 if is_pre else 50,
                cls=1.25,
                project=str(project_dir),
                name=run_name,
                exist_ok=True,
                **common_safe_obb_kwargs(is_thermal=True, hw=hw, is_scratch=not is_pre),
            ),
            resume=resume,
            display_label=f"[AI 2B SURVEY] {label}",
            trainer_cls=ClassWeightedFocalOBBTrainer if use_focal else None,
        )

        vram_gb = _record_or_load_peak_vram(run_dir)
        selected_ckpt, sel_audit = select_rare_class_aware_ai2b_checkpoint(project_dir / run_name)
        sel_ep = next((x["epoch"] for x in sel_audit if x.get("selected_for_deployment")), -1)
        ckpt_tag = f"{selected_ckpt.name} (ep{sel_ep})" if sel_ep > 0 else selected_ckpt.name
        eval_m = YOLO(str(selected_ckpt)) if selected_ckpt.exists() else model
        params_m, gflops = extract_model_complexity(eval_m, imgsz=640)
        m = eval_m.val(data=yaml_cp, split="test", imgsz=640, batch=b_obb, device=device)
        cls_ap = _extract_4cls_ap(m.box)
        p_obb, r_obb = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
        rows.append({
            "family_and_experiment": label,
            "params_M": params_m,
            "gflops_at_640": gflops,
            "train_batch_size": b_obb,
            "peak_vram_gb": vram_gb,
            "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
            "selected_ckpt": ckpt_tag,
            "overall_precision_pct": round(p_obb, 2),
            "overall_recall_pct": round(r_obb, 2),
            "overall_f1_pct": round(safe_f1(p_obb, r_obb), 2),
            "overall_mAP50_pct": round(float(m.box.map50) * 100.0, 2),
            "SingleHotSpot_AP50_pct": cls_ap[0],
            "MultiHotSpot_AP50_pct": cls_ap[1],
            "Bypass_AP50_pct": cls_ap[2],
            "ModuleOpenCircuit_AP50_pct": cls_ap[3],
        })
        del eval_m, model, m
        release_cuda_memory()

    write_csv_report(drive_dir / "reports_week2" / "task2_3_ai2b_4families_and_init_ablation.csv", rows)


# ==============================================================================
# 9. GIAI ĐOẠN 4: TRAIN FULL AI 2B (640x640) & XUẤT MA TRẬN NHẦM LẪN + 4 TẦNG ĐỘ CAO
# ==============================================================================
def run_ai2b_full(drive_dir: Path, work_dir: Path, hw: dict, epochs: int, device: str, resume: bool) -> None:
    ds_dir = stage_zip_to_local_ssd(drive_dir, work_dir, "ai2b_thermal_full_copypaste")
    yaml_full = str(ds_dir / "colab_full_copypaste.yaml")
    project_dir = drive_dir / "runs_week2" / "ai2b_full"
    run_name = "yolo11s_obb_640_copypaste_focal"
    run_dir = project_dir / run_name
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    model = YOLO("yolo11s-obb.pt")
    train_or_resume_ultralytics(
        cls_loader=YOLO,
        model=model,
        run_dir=run_dir,
        train_kwargs=dict(
            data=yaml_full,
            epochs=epochs,
            imgsz=640,
            batch=hw["batch_ai2b"],
            device=device,
            patience=120,
            save_period=15,
            cls=1.25,
            project=str(project_dir),
            name=run_name,
            exist_ok=True,
            **common_safe_obb_kwargs(is_thermal=True, hw=hw, is_scratch=False),
        ),
        resume=resume,
        display_label=f"[AI 2B FULL] YOLO11s-OBB 640x640 Copy-Paste + Focal ({epochs}ep, batch={hw['batch_ai2b']})",
        trainer_cls=ClassWeightedFocalOBBTrainer,
    )

    vram_gb = _record_or_load_peak_vram(run_dir)
    best_pt = project_dir / run_name / "weights" / "best.pt"
    selected_pt, ckpt_audit_rows = select_rare_class_aware_ai2b_checkpoint(project_dir / run_name)

    weights_out = drive_dir / "weights_final" / "ai2b_thermal_4class_yolo11s_obb_best.pt"
    weights_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(selected_pt, weights_out)
    try:
        from ultralytics.utils.torch_utils import strip_optimizer

        strip_optimizer(weights_out)
    except Exception:
        pass
    if best_pt.exists() and best_pt.resolve() != selected_pt.resolve():
        shutil.copy2(best_pt, drive_dir / "weights_final" / "ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt")

    eval_model = YOLO(str(weights_out))
    params_m, gflops = extract_model_complexity(eval_model, imgsz=640)

    # Đánh giá kiểm chứng cuối cùng trên tập Test (nơi có 18 hộp ModuleOpenCircuit thật cách ly > 15m)
    # cho các ứng viên trong bảng audit để minh chứng tính hiệu quả trước Hội đồng
    if ckpt_audit_rows:
        seen_ckpt_test: Dict[str, Tuple[float, float]] = {}
        for rec in ckpt_audit_rows:
            c_file = project_dir / run_name / "weights" / rec["checkpoint_file"]
            if not c_file.exists():
                continue
            if rec["checkpoint_file"] not in seen_ckpt_test:
                cm = YOLO(str(c_file)).val(
                    data=yaml_full, split="test", imgsz=640, batch=hw["batch_ai2b"], device=device, verbose=False
                )
                ap50_arr = cm.box.ap50 if hasattr(cm.box, "ap50") else np.zeros(4)
                idx_map = {int(c): i for i, c in enumerate(getattr(cm.box, "ap_class_index", []))}
                moc_ap50 = round(float(ap50_arr[idx_map[3]]) * 100.0, 2) if 3 in idx_map else 0.0
                seen_ckpt_test[rec["checkpoint_file"]] = (round(float(cm.box.map50) * 100.0, 2), moc_ap50)
            ov_ap, moc_ap = seen_ckpt_test[rec["checkpoint_file"]]
            rec["unseen_test_overall_mAP50_pct"] = ov_ap
            rec["unseen_test_ModuleOpenCircuit_AP50_pct"] = moc_ap
        write_csv_report(drive_dir / "reports_week2" / "task2_3_ai2b_checkpoint_selection_audit.csv", ckpt_audit_rows)

    eval_suites: List[Tuple[str, str, str]] = [("Overall_Test_15m", yaml_full, "test")]
    if (ds_dir / "colab_eval_20m.yaml").exists():
        eval_suites.append(("Altitude_20M_BIM2", str(ds_dir / "colab_eval_20m.yaml"), "test_20m"))
    eval_suites.extend([
        ("Altitude_31M", str(ds_dir / "colab_eval_31m.yaml"), "test_31m"),
        ("Altitude_35M", str(ds_dir / "colab_eval_35m.yaml"), "test_35m"),
        ("Altitude_42M", str(ds_dir / "colab_eval_42m.yaml"), "test_42m"),
    ])

    rows: List[Dict] = []
    figs_out_dir = drive_dir / "reports_week2" / "figures_ai2b"
    figs_out_dir.mkdir(parents=True, exist_ok=True)
    if (run_dir / "results.png").exists():
        shutil.copy2(run_dir / "results.png", figs_out_dir / "results.png")

    for suite_name, y_cfg, split_folder in eval_suites:
        eval_save_dir = project_dir / f"eval_{suite_name}"
        m = eval_model.val(
            data=y_cfg,
            split="test",
            imgsz=640,
            batch=hw["batch_ai2b"],
            device=device,
            plots=True,
            project=str(project_dir),
            name=f"eval_{suite_name}",
            exist_ok=True,
        )

        if suite_name == "Overall_Test_15m" and eval_save_dir.exists():
            for fig_name in (
                "confusion_matrix.png",
                "confusion_matrix_normalized.png",
                "PR_curve.png",
                "BoxPR_curve.png",
                "F1_curve.png",
                "BoxF1_curve.png",
            ):
                fp = eval_save_dir / fig_name
                if fp.exists():
                    shutil.copy2(fp, figs_out_dir / fig_name)

            # Xuất thêm Ma trận nhầm lẫn tại ngưỡng vận hành F1 (conf=0.45) để đối chiếu trực tiếp với ngưỡng triển khai Worker
            cm_dir = project_dir / "eval_Overall_Test_15m_conf045"
            eval_model.val(
                data=y_cfg,
                split="test",
                imgsz=640,
                batch=hw["batch_ai2b"],
                conf=0.45,
                iou=0.50,
                device=device,
                plots=True,
                project=str(project_dir),
                name="eval_Overall_Test_15m_conf045",
                exist_ok=True,
            )
            for src_n, dst_n in (
                ("confusion_matrix.png", "confusion_matrix_conf045.png"),
                ("confusion_matrix_normalized.png", "confusion_matrix_normalized_conf045.png"),
            ):
                cm_fp = cm_dir / src_n
                if cm_fp.exists():
                    shutil.copy2(cm_fp, figs_out_dir / dst_n)

        n_eval_imgs = len(list_image_files(ds_dir / split_folder / "images"))
        cls_box_cnt = {0: 0, 1: 0, 2: 0, 3: 0}
        for lp in (ds_dir / split_folder / "labels").glob("*.txt"):
            for ln in lp.read_text(encoding="utf-8").splitlines():
                ps = ln.strip().split()
                if len(ps) == 9:
                    cls_box_cnt[int(ps[0])] = cls_box_cnt.get(int(ps[0]), 0) + 1
        total_eval_boxes = sum(cls_box_cnt.values())

        p_all, r_all = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
        rows.append({
            "altitude_tier": suite_name,
            "eval_images": n_eval_imgs,
            "eval_gt_boxes": total_eval_boxes,
            "fault_class": "ALL_CLASSES_MEAN",
            "params_M": params_m,
            "gflops_at_640": gflops,
            "train_peak_vram_gb": vram_gb,
            "precision_pct": round(p_all, 2),
            "recall_pct": round(r_all, 2),
            "f1_score_pct": round(safe_f1(p_all, r_all), 2),
            "mAP50_pct": round(float(m.box.map50) * 100.0, 2),
            "mAP50_95_pct": round(float(m.box.map) * 100.0, 2),
            "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
        })

        cls_indices = list(getattr(m.box, "ap_class_index", []))
        for arr_pos, cid in enumerate(cls_indices):
            cid_int = int(cid)
            cname = THERMAL_CLASSES[cid_int] if cid_int < len(THERMAL_CLASSES) else f"class_{cid_int}"
            p_c, r_c = float(m.box.p[arr_pos]) * 100.0, float(m.box.r[arr_pos]) * 100.0
            rows.append({
                "altitude_tier": suite_name,
                "eval_images": n_eval_imgs,
                "eval_gt_boxes": cls_box_cnt.get(cid_int, 0),
                "fault_class": f"{cid_int}: {cname}",
                "params_M": params_m,
                "gflops_at_640": gflops,
                "train_peak_vram_gb": vram_gb,
                "precision_pct": round(p_c, 2),
                "recall_pct": round(r_c, 2),
                "f1_score_pct": round(safe_f1(p_c, r_c), 2),
                "mAP50_pct": round(float(m.box.ap50[arr_pos]) * 100.0, 2),
                "mAP50_95_pct": round(float(m.box.ap[arr_pos]) * 100.0, 2),
                "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
            })

    write_csv_report(drive_dir / "reports_week2" / "task2_3_ai2b_full_4class_altitude_metrics.csv", rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Google Colab Pro Runner cho Module 2 (Đầu việc 2.2 & 2.3)")
    parser.add_argument(
        "--stage",
        choices=["ai2a_ablation", "ai2a_full", "ai2b_ablation", "ai2b_full", "ai2b_all", "all"],
        required=True,
        help="Giai đoạn cần chạy ('ai2b_all' chỉ chạy trọn bộ khảo sát + train full riêng cho AI 2B, không đụng tới AI 2A)",
    )
    parser.add_argument("--drive-dir", type=Path, default=DEFAULT_DRIVE_DIR)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--ablation-epochs", type=int, default=80, help="Số epochs cho các mô hình Pretrained trên Subset 30%")
    parser.add_argument("--scratch-epochs", type=int, default=300, help="Số epochs cho Pure Scratch (Random Init) theo Đặc tả V6.1")
    parser.add_argument("--rcnn-epochs", type=int, default=20, help="Số epochs khảo sát Faster R-CNN / RetinaNet")
    parser.add_argument("--full-epochs", type=int, default=150, help="Số epochs huấn luyện Full Dataset")
    parser.add_argument("--batch-ai2a", type=int, default=None, help="Ghi đè batch AI 2A (mặc định: L4=8, A100=16 để chống OOM)")
    parser.add_argument("--batch-ai2b", type=int, default=None, help="Ghi đè batch AI 2B (mặc định: L4=32, A100=64)")
    parser.add_argument("--cache", type=str, default=None, choices=["disk", "ram", "false"], help="Chế độ cache ảnh (mặc định 'disk' để ổn định kết quả ablation)")
    parser.add_argument("--device", type=str, default="0")
    parser.add_argument("--skip-torchvision", action="store_true", help="Bỏ qua Faster R-CNN / RetinaNet nếu chỉ muốn chạy Ultralytics")
    parser.add_argument("--resume", action="store_true", help="Tự động nối tiếp đúng Epoch đang dở trên Google Drive cho tất cả 4 giai đoạn (Ultralytics + TorchVision)")
    args = parser.parse_args()

    hw = detect_colab_pro_hardware(args.batch_ai2a, args.batch_ai2b, args.cache)

    if args.stage in ("ai2a_ablation", "all"):
        run_ai2a_ablation(
            args.drive_dir, args.work_dir, hw,
            args.ablation_epochs, args.scratch_epochs, args.rcnn_epochs,
            args.device, args.skip_torchvision, args.resume,
        )
    if args.stage in ("ai2a_full", "all"):
        run_ai2a_full(args.drive_dir, args.work_dir, hw, args.full_epochs, args.device, args.resume)
    if args.stage in ("ai2b_ablation", "ai2b_all", "all"):
        run_ai2b_ablation(
            args.drive_dir, args.work_dir, hw,
            args.ablation_epochs, args.scratch_epochs, args.rcnn_epochs,
            args.device, args.skip_torchvision, args.resume,
        )
    if args.stage in ("ai2b_full", "ai2b_all", "all"):
        run_ai2b_full(args.drive_dir, args.work_dir, hw, args.full_epochs, args.device, args.resume)


if __name__ == "__main__":
    main()
