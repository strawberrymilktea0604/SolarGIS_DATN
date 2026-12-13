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
import copy
import csv
import gc
import os
import shutil
import tempfile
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
AI2B_PIPELINE_REV = "v2_radiometric_cp_swa"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}

COLAB_HBB_YAML = "colab_hbb.yaml"
BEST_PT_NAME = "best.pt"
LAST_PT_NAME = "last.pt"
RESULTS_CSV_NAME = "results.csv"
EPOCH_PT_GLOB = "epoch*.pt"
YOLO11S_OBB_YAML = "yolo11s-obb.yaml"
YOLO11S_OBB_PT = "yolo11s-obb.pt"
RESULTS_PNG_NAME = "results.png"
CM_PNG_NAME = "confusion_matrix.png"
CM_NORM_PNG_NAME = "confusion_matrix_normalized.png"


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
    Hàm mất mát phân lớp hiệu chuẩn theo `RotatedTaskAlignedAssigner` (TAL-Calibrated Class-Weighted Focal BCE)
    cho 4 lớp lỗi nhiệt mất cân bằng (`SingleHotSpot`, `MultiHotSpot`, `Bypass`, `ModuleOpenCircuit`):
      - Neo hệ số cơ sở tại `1.0` khi `pred_prob -> target_scores` (`cw * (1.0 + alpha * |t - p|^gamma)` cho mẫu dương
        và `1.0 + alpha * p^gamma` cho mẫu âm nền), bảo toàn chính xác điểm cân bằng xác suất Bayes của nhãn mềm TAL
        (khắc phục lỗi hạ trọng số cơ sở `0.50` làm sụt Recall lớp `SingleHotSpot` hoặc vọt `val/cls_loss`).
      - Dùng bộ trọng số lớp cân bằng nhẹ `(1.00, 1.25, 1.05, 1.35)` kết hợp `Ironbow ΔY Copy-Paste` vừa phải
        để tăng độ nhạy trên 2 lớp khó/hiếm (`MultiHotSpot`, `ModuleOpenCircuit`) mà không học vẹt mẫu nhân bản.
    """

    def __init__(
        self,
        class_weights: Sequence[float] = (1.00, 1.25, 1.05, 1.35),
        gamma: float = 1.5,
        alpha: float = 0.30,
    ) -> None:
        super().__init__()
        self.register_buffer("class_weights", torch.tensor(class_weights, dtype=torch.float32).view(1, 1, -1))
        self.gamma = float(gamma)
        self.alpha = float(alpha)
        self.bce = nn.BCEWithLogitsLoss(reduction="none")

    def forward(self, pred_logits: torch.Tensor, target_scores: torch.Tensor) -> torch.Tensor:
        raw_bce = self.bce(pred_logits, target_scores)
        pred_prob = torch.sigmoid(pred_logits)
        cw = self.class_weights.to(device=pred_logits.device, dtype=pred_logits.dtype)
        pos_weight = cw * (1.0 + self.alpha * torch.abs(target_scores - pred_prob).pow(self.gamma))
        neg_weight = 1.0 + self.alpha * pred_prob.pow(self.gamma)
        mod_weight = torch.where(target_scores > 0.0, pos_weight, neg_weight)
        return raw_bce * mod_weight


class ClassWeightedFocalOBBLoss(v8OBBLoss):
    def __init__(
        self,
        model,
        class_weights: Sequence[float] = (1.00, 1.25, 1.05, 1.35),
        gamma: float = 1.5,
        alpha: float = 0.30,
    ) -> None:
        super().__init__(model)
        self.bce = ClassWeightedFocalBCE(class_weights=class_weights, gamma=gamma, alpha=alpha).to(self.device)


class ClassWeightedFocalOBBTrainer(OBBTrainer):
    """
    Custom OBBTrainer cho AI 2B: giữ nguyên `ProbIoU Loss` và thay nhánh phân lớp bằng `ClassWeightedFocalBCE`.
    - Gắn trực tiếp `criterion` trong `_setup_train` (tương thích mọi phiên bản Ultralytics 8.3/8.4+).
    - Gỡ tạm `criterion` tùy chỉnh trước khi `save_model()` và khôi phục lại ở `finally` để:
        1) Không bao giờ lỗi `pickle` (`AttributeError: Can't get local object ...`).
        2) Tệp `best.pt` / `last.pt` là checkpoint `OBBModel` chuẩn Ultralytics 100%, nạp được độc lập
           từ bất kỳ script suy luận nào ở Tuần 3-5 mà không cần import file train này.
    """

    CLASS_WEIGHTS = (1.00, 1.25, 1.05, 1.35)
    FOCAL_GAMMA = 1.5
    FOCAL_ALPHA = 0.30

    def _attach_focal_criterion(self, target_model) -> None:
        if target_model is None:
            return
        raw = target_model.module if hasattr(target_model, "module") else target_model
        raw.criterion = ClassWeightedFocalOBBLoss(
            raw,
            class_weights=self.CLASS_WEIGHTS,
            gamma=self.FOCAL_GAMMA,
            alpha=self.FOCAL_ALPHA,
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
def _sanitize_obb_label_line(ln: str) -> Tuple[Optional[str], int, int, bool]:
    parts = ln.strip().split()
    if not parts:
        return None, 0, 0, False
    if len(parts) == 9:
        return " ".join(parts), 0, 0, False
    if len(parts) == 5:
        cid = parts[0]
        xc, yc, bw, bh = [float(v) for v in parts[1:]]
        x1 = max(0.0, min(1.0, xc - 0.5 * bw))
        y1 = max(0.0, min(1.0, yc - 0.5 * bh))
        x2 = max(0.0, min(1.0, xc + 0.5 * bw))
        y2 = max(0.0, min(1.0, yc + 0.5 * bh))
        if (x2 - x1) > 1e-4 and (y2 - y1) > 1e-4:
            return f"{cid} {x1:.6f} {y1:.6f} {x2:.6f} {y1:.6f} {x2:.6f} {y2:.6f} {x1:.6f} {y2:.6f}", 1, 0, True
        return None, 0, 1, True
    return None, 0, 1, True


def _sanitize_single_obb_file(txt_p: Path) -> Tuple[bool, int, int]:
    new_lines: List[str] = []
    file_changed = False
    converted = 0
    dropped = 0
    for ln in txt_p.read_text(encoding="utf-8").splitlines():
        out_ln, c_inc, d_inc, chg = _sanitize_obb_label_line(ln)
        if out_ln is not None:
            new_lines.append(out_ln)
        converted += c_inc
        dropped += d_inc
        if chg:
            file_changed = True
    if file_changed:
        txt_p.write_text(("\n".join(new_lines) + "\n") if new_lines else "", encoding="utf-8")
    return file_changed, converted, dropped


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
            changed, c_inc, d_inc = _sanitize_single_obb_file(txt_p)
            converted_lines += c_inc
            dropped_lines += d_inc
            if changed:
                fixed_files += 1
                split_modified = True

        if split_modified:
            for cache_f in (*split_dir.glob("*.cache"), *lbl_dir.glob("*.cache")):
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
    zip_path = drive_dir / f"{bundle_name}.zip"
    if target_dir.exists() and any(target_dir.iterdir()):
        # Nếu tệp .zip mới hơn thư mục giải nén cũ trên /content/, tự động giải nén lại bản mới
        if zip_path.exists() and (zip_path.stat().st_mtime > target_dir.stat().st_mtime + 5.0):
            print(f"[REFRESH SSD] Phát hiện '{zip_path.name}' mới cập nhật trên Drive, đang làm mới {target_dir} ...")
            shutil.rmtree(target_dir, ignore_errors=True)
            shutil.rmtree(work_dir / f"{bundle_name}_hbb", ignore_errors=True)
        else:
            print(f"[SSD READY] Đã có sẵn {target_dir} trên ổ NVMe cục bộ.")
            _rewrite_yaml_root_paths(target_dir)
            sanitize_obb_labels_inplace(target_dir)
            return target_dir

    if not zip_path.exists():
        raise FileNotFoundError(
            f"Không tìm thấy '{zip_path}'. Hãy upload '{bundle_name}.zip' vào thư mục '{drive_dir}'."
        )

    print(f"[UNZIP] Đang giải nén siêu tốc {zip_path} -> {work_dir} ...")
    resolved_work_dir = work_dir.resolve()
    resolved_work_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            member_target = (resolved_work_dir / member.filename).resolve()
            if not str(member_target).startswith(str(resolved_work_dir)):
                raise ValueError(f"Zip Slip bị chặn trong tệp nén: {member.filename}")
        zf.extractall(resolved_work_dir)
    _rewrite_yaml_root_paths(target_dir)
    sanitize_obb_labels_inplace(target_dir)
    print(f"[UNZIP DONE] Đã sẵn sàng tại: {target_dir}")
    return target_dir


def _link_or_copy_image(src_img: Path, dst_img: Path) -> None:
    try:
        os.link(src_img, dst_img)
    except OSError:
        shutil.copy2(src_img, dst_img)


def _convert_obb_file_to_hbb_lines(obb_lbl_p: Path) -> List[str]:
    if not obb_lbl_p.exists():
        return []
    hbb_lines: List[str] = []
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
    return hbb_lines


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
    yaml_out = hbb_root / COLAB_HBB_YAML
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
            _link_or_copy_image(img_p, dst_img_dir / img_p.name)
            hbb_lines = _convert_obb_file_to_hbb_lines(src_lbl_dir / f"{img_p.stem}.txt")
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


def _append_gt_obb_for_stem(
    lbl_p: Path,
    stem: str,
    w: int,
    h: int,
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]],
) -> None:
    if not lbl_p.exists():
        return
    for ln in lbl_p.read_text(encoding="utf-8").splitlines():
        parts = ln.strip().split()
        if len(parts) != 9:
            continue
        cid = int(parts[0])
        pts = np.array([float(v) for v in parts[1:]], dtype=np.float32).reshape(4, 2)
        pts[:, 0] *= float(w)
        pts[:, 1] *= float(h)
        gts_by_cls[cid][stem].append(pts)


def _find_best_skew_gt_match(
    p_poly: np.ndarray,
    g_polys: List[np.ndarray],
    used_flags: List[bool],
) -> Tuple[float, int]:
    px0, py0 = float(p_poly[:, 0].min()), float(p_poly[:, 1].min())
    px1, py1 = float(p_poly[:, 0].max()), float(p_poly[:, 1].max())
    best_iou = 0.0
    best_gi = -1
    for gi, g_poly in enumerate(g_polys):
        if used_flags[gi]:
            continue
        gx0, gy0 = float(g_poly[:, 0].min()), float(g_poly[:, 1].min())
        gx1, gy1 = float(g_poly[:, 0].max()), float(g_poly[:, 1].max())
        if px1 < gx0 or px0 > gx1 or py1 < gy0 or py0 > gy1:
            continue
        iou = polygon_skew_iou(p_poly, g_poly)
        if iou > best_iou:
            best_iou = iou
            best_gi = gi
    return best_iou, best_gi


def _compute_skew_curves_for_class(
    preds: List[Tuple[str, float, np.ndarray]],
    gt_map: Dict[str, List[np.ndarray]],
    iou_thresh: float,
    conf_grid: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    rec_row = np.zeros(len(conf_grid), dtype=np.float64)
    f1_row = np.zeros(len(conf_grid), dtype=np.float64)
    if not preds:
        return rec_row, f1_row

    n_gt = sum(len(v) for v in gt_map.values())
    used = {stem: [False] * len(polys) for stem, polys in gt_map.items()}
    tp = np.zeros(len(preds), dtype=np.float64)
    fp = np.zeros(len(preds), dtype=np.float64)
    scores = np.array([p[1] for p in preds], dtype=np.float64)

    for i, (stem, _sc, p_poly) in enumerate(preds):
        g_polys = gt_map.get(stem, [])
        if not g_polys:
            fp[i] = 1.0
            continue
        best_iou, best_gi = _find_best_skew_gt_match(p_poly, g_polys, used[stem])
        if best_iou >= iou_thresh and best_gi >= 0:
            tp[i] = 1.0
            used[stem][best_gi] = True
        else:
            fp[i] = 1.0

    tp_cum = np.cumsum(tp)
    fp_cum = np.cumsum(fp)
    rec_c = tp_cum / float(n_gt)
    prec_c = tp_cum / np.maximum(tp_cum + fp_cum, 1e-9)
    f1_c = 2.0 * prec_c * rec_c / np.maximum(prec_c + rec_c, 1e-9)

    ks = np.searchsorted(-scores, -conf_grid, side="right")
    valid_mask = ks > 0
    rec_row[valid_mask] = rec_c[ks[valid_mask] - 1]
    f1_row[valid_mask] = f1_c[ks[valid_mask] - 1]
    return rec_row, f1_row


def evaluate_hbb_predictions_against_gt_obb(
    pred_boxes_by_stem: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]],
    gt_obb_test_dir: Path,
    iou_thresh: float = 0.50,
) -> float:
    """
    Chứng minh thực nghiệm luận điểm Mục 4.2 Đặc tả V6.1:
    Đo tỷ lệ Macro-Recall (%) tại ngưỡng F1 tối ưu toàn cục (đồng nhất 100% quy ước `m.box.mr` của Ultralytics)
    khi đem hộp ngang HBB `(x1, y1, x2, y2)` so khớp `Skew-IoU >= 0.50` với đa giác 4 đỉnh nghiêng OBB thực tế.
    """
    img_dir = gt_obb_test_dir / "images"
    lbl_dir = gt_obb_test_dir / "labels"
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]] = defaultdict(lambda: defaultdict(list))
    preds_by_cls: Dict[int, List[Tuple[str, float, np.ndarray]]] = defaultdict(list)

    for img_p in list_image_files(img_dir):
        im = cv2.imread(str(img_p))
        if im is None:
            continue
        h, w = im.shape[:2]
        _append_gt_obb_for_stem(lbl_dir / f"{img_p.stem}.txt", img_p.stem, w, h, gts_by_cls)
        for p_cid, conf, (x1, y1, x2, y2) in pred_boxes_by_stem.get(img_p.stem, []):
            p_poly = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
            preds_by_cls[int(p_cid)].append((img_p.stem, float(conf), p_poly))

    active_classes = sorted(cid for cid, m in gts_by_cls.items() if sum(len(v) for v in m.values()) > 0)
    if not active_classes:
        return 0.0

    conf_grid = np.linspace(0.0, 1.0, 1000)
    rec_grid = np.zeros((len(active_classes), len(conf_grid)), dtype=np.float64)
    f1_grid = np.zeros((len(active_classes), len(conf_grid)), dtype=np.float64)

    for c_idx, cid in enumerate(active_classes):
        preds = sorted(preds_by_cls.get(cid, []), key=lambda x: x[1], reverse=True)
        rec_grid[c_idx], f1_grid[c_idx] = _compute_skew_curves_for_class(
            preds, gts_by_cls[cid], iou_thresh, conf_grid
        )

    best_j = int(np.argmax(f1_grid.mean(axis=0)))
    return round(100.0 * float(rec_grid[:, best_j].mean()), 2)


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


def _compute_single_class_voc_ap50_and_pr(
    preds: List[Tuple[str, float, np.ndarray]],
    gt_map: Dict[str, np.ndarray],
    n_gt: int,
) -> Tuple[float, float, float]:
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
    ap = sum(
        float(prec_curve[rec_curve >= r_thr].max()) if (rec_curve >= r_thr).any() else 0.0
        for r_thr in np.linspace(0.0, 1.0, 101)
    ) / 101.0

    f1_curve = 2.0 * prec_curve * rec_curve / np.maximum(prec_curve + rec_curve, 1e-6)
    best_k = int(np.argmax(f1_curve))
    return round(ap * 100.0, 2), float(prec_curve[best_k]) * 100.0, float(rec_curve[best_k]) * 100.0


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

        ap50, p_best, r_best = _compute_single_class_voc_ap50_and_pr(preds, gt_map, n_gt)
        aps[cid] = ap50
        precs.append(p_best)
        recs.append(r_best)

    mean_p = round(float(np.mean(precs)), 2) if precs else 0.0
    mean_r = round(float(np.mean(recs)), 2) if recs else 0.0
    mean_ap50 = round(float(np.mean(list(aps.values()))), 2) if aps else 0.0
    return mean_p, mean_r, mean_ap50, aps


def _build_tv_detector_for_benchmark(
    arch_kind: str, num_classes_with_bg: int, imgsz: int, max_det: int
):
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
        return model, "Họ 2: Faster R-CNN R50-FPN (2-Stage)", round(280.0 * ((imgsz / 1024.0) ** 2), 1)

    model = torchvision.models.detection.retinanet_resnet50_fpn_v2(
        weights="DEFAULT",
        min_size=int(imgsz * 0.75),
        max_size=imgsz,
        detections_per_img=max_det,
    )
    in_ch = model.head.classification_head.conv[0][0].in_channels
    num_anchors = model.head.classification_head.num_anchors
    model.head.classification_head = RetinaNetClassificationHead(in_ch, num_anchors, num_classes_with_bg)
    return model, "Họ 2: RetinaNet R50-FPN (Dense Anchor)", round(205.0 * ((imgsz / 1024.0) ** 2), 1)


def _try_load_tv_resume_state(
    last_state_path: Path,
    model,
    optimizer,
    scheduler,
    scaler,
    device: torch.device,
    display_name: str,
    epochs: int,
) -> int:
    if not last_state_path.exists():
        return 0
    try:
        st = torch.load(last_state_path, map_location=device, weights_only=True)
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
        return start_epoch
    except Exception as exc:
        print(
            f"[RESUME WARN] Không đọc được '{last_state_path}' ({exc}), sẽ train mới từ Epoch 1.",
            flush=True,
        )
        return 0


def _run_tv_train_epoch(
    model,
    arch_kind: str,
    train_loader: DataLoader,
    optimizer,
    scaler,
    device: torch.device,
    accum_steps: int,
    ep: int,
    epochs: int,
) -> float:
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
        tgts_gpu = [{"boxes": t["boxes"].to(device), "labels": t["labels"].to(device)} for t in targets]

        with torch.amp.autocast("cuda", enabled=torch.cuda.is_available()):
            loss_dict = model(imgs_gpu, tgts_gpu)
            loss = sum(loss_dict.values())
        ep_loss += float(loss.item())
        scaler.scale(loss / float(accum_steps)).backward()
        if step_idx % accum_steps == 0 or step_idx == len(train_loader):
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad(set_to_none=True)

        del imgs_gpu, tgts_gpu, loss_dict, loss
        if hasattr(pbar, "set_postfix") and (step_idx % 10 == 0 or step_idx == len(train_loader)):
            mem_now = torch.cuda.memory_allocated() / (1024.0**3) if torch.cuda.is_available() else 0.0
            pbar.set_postfix(loss=f"{ep_loss / step_idx:.4f}", vram=f"{mem_now:.1f}G")
    return ep_loss


def _train_tv_detector(
    model,
    arch_kind: str,
    display_name: str,
    train_loader: DataLoader,
    device: torch.device,
    epochs: int,
    batch_size: int,
    save_dir: Path,
    ckpt_path: Path,
    resume: bool,
) -> None:
    last_state_path = save_dir / f"{arch_kind}_last_state.pth"
    accum_steps = max(1, 4 // max(batch_size, 1))
    torch.manual_seed(42)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=1.5e-4, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(epochs, 1))
    scaler = torch.amp.GradScaler("cuda", enabled=torch.cuda.is_available())

    start_epoch = (
        _try_load_tv_resume_state(last_state_path, model, optimizer, scheduler, scaler, device, display_name, epochs)
        if resume
        else 0
    )
    if start_epoch == 0:
        print(
            f"\n=== [TORCHVISION SURVEY] Huấn luyện {display_name} "
            f"({epochs} epochs, batch={batch_size}, grad_accum={accum_steps}, eff_batch={batch_size * accum_steps}) ===",
            flush=True,
        )

    t_train_start = time.perf_counter()
    for ep in range(start_epoch, epochs):
        t_ep = time.perf_counter()
        ep_loss = _run_tv_train_epoch(model, arch_kind, train_loader, optimizer, scaler, device, accum_steps, ep, epochs)
        scheduler.step()
        ep_sec = time.perf_counter() - t_ep
        done_sess = max(ep - start_epoch + 1, 1)
        avg_ep_sec = (time.perf_counter() - t_train_start) / float(done_sess)
        eta_min = (avg_ep_sec * (epochs - ep - 1)) / 60.0
        peak_now = torch.cuda.max_memory_allocated() / (1024.0**3) if torch.cuda.is_available() else 0.0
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


def _collect_tv_eval_preds(
    out: dict,
    stem: str,
    sx: float,
    sy: float,
    num_classes: int,
    preds_by_cls: Dict[int, List[Tuple[str, float, np.ndarray]]],
) -> List[Tuple[int, float, Tuple[float, float, float, float]]]:
    p_boxes = out["boxes"].cpu().numpy()
    p_scores = out["scores"].cpu().numpy()
    p_lbls = out["labels"].cpu().numpy() - 1
    orig_items: List[Tuple[int, float, Tuple[float, float, float, float]]] = []
    for box, sc, cid in zip(p_boxes, p_scores, p_lbls):
        if sc < 0.05 or cid < 0 or cid >= num_classes:
            continue
        if sc >= 0.15:
            preds_by_cls[int(cid)].append((stem, float(sc), box))
        orig_items.append(
            (int(cid), float(sc), (float(box[0] * sx), float(box[1] * sy), float(box[2] * sx), float(box[3] * sy)))
        )
    return orig_items


def _eval_tv_detector(
    model,
    arch_kind: str,
    test_loader: DataLoader,
    device: torch.device,
    num_classes: int,
):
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

            pred_orig_by_stem[stem] = _collect_tv_eval_preds(out, stem, sx, sy, num_classes, preds_by_cls)
    return preds_by_cls, gts_by_cls, pred_orig_by_stem, latencies_ms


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

        model, display_name, approx_gflops = _build_tv_detector_for_benchmark(
            arch_kind, num_classes + 1, imgsz, max_det
        )
        params_m = round(sum(p.numel() for p in model.parameters()) / 1e6, 2)
        model.to(device)

        train_ds = YoloHbbTorchvisionDataset(hbb_root / "train", imgsz)
        test_ds = YoloHbbTorchvisionDataset(hbb_root / "test", imgsz)
        train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=2, collate_fn=_collate_fn)
        test_loader = DataLoader(test_ds, batch_size=1, shuffle=False, num_workers=2, collate_fn=_collate_fn)

        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()

        if ckpt_path.exists():
            print(f"[SKIP TRAIN] Đã có checkpoint {ckpt_path}, nạp lại để đánh giá.", flush=True)
            model.load_state_dict(torch.load(ckpt_path, map_location=device, weights_only=True))
        else:
            _train_tv_detector(model, arch_kind, display_name, train_loader, device, epochs, batch_size, save_dir, ckpt_path, resume)

        vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
        preds_by_cls, gts_by_cls, pred_orig_by_stem, latencies_ms = _eval_tv_detector(
            model, arch_kind, test_loader, device, num_classes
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


def _load_swa_models(
    weighted_ckpts: Sequence[Tuple[Path, float]],
):
    from ultralytics.nn.tasks import torch_safe_load

    loaded_models = []
    loaded_weights = []
    base_ckpt = None
    for pt_p, w_val in weighted_ckpts:
        if not pt_p.exists() or w_val <= 0.0:
            continue
        try:
            ck, _ = torch_safe_load(str(pt_p))
            m_obj = ck.get("ema") if ck.get("ema") is not None else ck.get("model")
            if m_obj is None:
                continue
            if base_ckpt is None:
                base_ckpt = ck
            loaded_models.append(m_obj.float())
            loaded_weights.append(float(w_val))
        except Exception as exc:
            print(f"[SWA WARN] Bỏ qua '{pt_p.name}' khi tổng hợp SWA ({exc}).", flush=True)
    return loaded_models, loaded_weights, base_ckpt


def _average_swa_state_dict(loaded_models: List, norm_w: List[float]) -> Optional[dict]:
    avg_model = copy.deepcopy(loaded_models[-1]).float()
    avg_sd = avg_model.state_dict()
    src_sds = [m.state_dict() for m in loaded_models]
    for k in avg_sd:
        if not all(k in sd and sd[k].shape == avg_sd[k].shape for sd in src_sds):
            return None
        if avg_sd[k].is_floating_point():
            acc = torch.zeros_like(avg_sd[k], dtype=torch.float32)
            for w_i, sd_i in zip(norm_w, src_sds):
                acc.add_(sd_i[k].float(), alpha=w_i)
            avg_sd[k] = acc
    avg_model.load_state_dict(avg_sd)
    return avg_model


def _build_cosine_trajectory_swa_checkpoint(
    weighted_ckpts: Sequence[Tuple[Path, float]],
    out_pt: Path,
) -> Optional[Path]:
    """
    Tổng hợp trọng số trung bình quỹ đạo Cosine (`Stochastic Weight Averaging - SWA`, Izmailov et al., UAI 2018)
    trên miền `float32` rồi nén lại `FP16`:
      - Triệt tiêu phương sai dao động từng epoch đơn lẻ (đặc biệt trên lớp hiếm `3: ModuleOpenCircuit`
        không xuất hiện trong tập `Valid` do giới hạn địa lý cụm 43.6m < 2 dải đệm 15m).
      - Giữ nguyên 100% kiến trúc `OBBModel`, số tham số (`9.7M`), dung lượng (`~18.8 MB`) và tốc độ suy luận (`0` chi phí phụ).
    """
    loaded_models, loaded_weights, base_ckpt = _load_swa_models(weighted_ckpts)
    if len(loaded_models) < 2 or base_ckpt is None:
        return None

    w_sum = sum(loaded_weights)
    avg_model = _average_swa_state_dict(loaded_models, [w / w_sum for w in loaded_weights])
    if avg_model is None:
        return None

    swa_ckpt = {
        "epoch": -1,
        "best_fitness": None,
        "model": avg_model.half(),
        "ema": None,
        "updates": None,
        "optimizer": None,
        "train_args": base_ckpt.get("train_args", {}),
        "date": base_ckpt.get("date"),
        "version": base_ckpt.get("version"),
    }
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pt") as tmp_fh:
            tmp_path = Path(tmp_fh.name)
        torch.save(swa_ckpt, tmp_path)
        if not _safe_copy_file_to_drive(tmp_path, out_pt):
            return None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    return out_pt


def _parse_csv_float(row: dict, keys: Sequence[str], default: float = 0.0) -> float:
    for k in keys:
        if k in row and row[k] != "":
            try:
                return float(row[k])
            except ValueError:
                pass
    return default


def _parse_results_csv_stats(results_csv: Path) -> Tuple[Dict[int, dict], int, float]:
    rows_raw: List[Dict[str, str]] = []
    with results_csv.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows_raw.append({k.strip(): v.strip() for k, v in r.items() if k is not None})
    if not rows_raw:
        return {}, 1, -1.0

    ep_stats: Dict[int, dict] = {}
    best_fit_ep = 1
    best_fit_val = -1.0
    for r in rows_raw:
        ep = int(round(_parse_csv_float(r, ["epoch"], 0)))
        tr_cls = _parse_csv_float(r, ["train/cls_loss"], 1.0)
        va_cls = _parse_csv_float(r, ["val/cls_loss"], 1.0)
        map50 = _parse_csv_float(r, ["metrics/mAP50(B)", "metrics/mAP50(O)", "metrics/mAP50"], 0.0)
        map95 = _parse_csv_float(r, ["metrics/mAP50-95(B)", "metrics/mAP50-95(O)", "metrics/mAP50-95"], 0.0)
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
    return ep_stats, best_fit_ep, best_fit_val


def _collect_ai2b_ckpt_candidates(
    weights_dir: Path,
    best_pt: Path,
    last_pt: Path,
    best_fit_ep: int,
    last_ep: int,
    ep_stats: Dict[int, dict],
) -> Tuple[List[Tuple[str, Path, int]], List[Tuple[float, int, Path]]]:
    mature_floor_ep = max(25, int(round(0.60 * last_ep)))
    candidates: List[Tuple[str, Path, int]] = []
    if best_pt.exists():
        candidates.append(("ultralytics_val3cls_best", best_pt, best_fit_ep))

    parsed_epochs: List[Tuple[int, Path]] = []
    for ep_file in weights_dir.glob(EPOCH_PT_GLOB):
        digits = "".join(ch for ch in ep_file.stem if ch.isdigit())
        if digits and (ep_num := int(digits)) > 0 and ep_num in ep_stats:
            parsed_epochs.append((ep_num, ep_file))

    periodic_mature: List[Tuple[float, int, Path]] = []
    for ep_num, ep_file in sorted(parsed_epochs, key=lambda x: x[0]):
        candidates.append((ep_file.stem, ep_file, ep_num))
        if mature_floor_ep <= ep_num < last_ep and abs(ep_num - best_fit_ep) >= 5:
            periodic_mature.append((ep_stats[ep_num]["val_fitness_3cls"], ep_num, ep_file))
    if last_pt.exists():
        candidates.append(("cosine_final_last", last_pt, last_ep))
    return candidates, periodic_mature


def _build_and_score_swa_candidate(
    weights_dir: Path,
    best_pt: Path,
    last_pt: Path,
    periodic_mature: List[Tuple[float, int, Path]],
    ep_stats: Dict[int, dict],
    best_fit_ep: int,
    best_fit_val: float,
    last_ep: int,
    max_fit: float,
    scored_audit: List[Dict],
    val_cfg: Tuple[Optional[str], int, int, str],
) -> Optional[Path]:
    val_yaml, imgsz, batch, device = val_cfg
    periodic_mature.sort(key=lambda x: (x[0], x[1]), reverse=True)
    top_per = periodic_mature[:2]
    swa_inputs: List[Tuple[Path, float]] = [(best_pt, 0.30)]
    swa_member_names = {best_pt.name, last_pt.name}
    if len(top_per) == 2:
        swa_inputs.extend([(top_per[0][2], 0.22), (top_per[1][2], 0.18)])
        swa_member_names.update({top_per[0][2].name, top_per[1][2].name})
    elif len(top_per) == 1:
        swa_inputs.append((top_per[0][2], 0.35))
        swa_member_names.add(top_per[0][2].name)
    swa_inputs.append((last_pt, 0.30))

    built_swa = _build_cosine_trajectory_swa_checkpoint(swa_inputs, weights_dir / "swa_best.pt")
    if built_swa is None or not built_swa.exists():
        return None

    swa_val50 = ep_stats[best_fit_ep]["val_mAP50_3cls_pct"]
    swa_val95 = ep_stats[best_fit_ep]["val_mAP50_95_3cls_pct"]
    swa_fit = best_fit_val
    if val_yaml is not None:
        try:
            vm = YOLO(str(built_swa)).val(
                data=val_yaml, split="val", imgsz=imgsz, batch=batch, device=device, plots=False, verbose=False
            )
            swa_val50 = round(float(vm.box.map50) * 100.0, 2)
            swa_val95 = round(float(vm.box.map) * 100.0, 2)
            swa_fit = 0.10 * float(vm.box.map50) + 0.90 * float(vm.box.map)
        except Exception as exc:
            print(f"[SWA VAL WARN] Không đo được val trực tiếp cho swa_best.pt ({exc}).", flush=True)

    for rec in scored_audit:
        if rec["checkpoint_file"] in swa_member_names:
            rec["trajectory_swa_member"] = True

    accept_swa = swa_fit >= (0.95 * best_fit_val)
    scored_audit.append({
        "checkpoint_tag": "cosine_trajectory_swa",
        "checkpoint_file": built_swa.name,
        "epoch": last_ep,
        "train_cls_loss": round(ep_stats[last_ep]["train_cls_loss"], 5),
        "val_cls_loss": round(ep_stats[best_fit_ep]["val_cls_loss"], 5),
        "gen_gap_val_over_train": round(
            ep_stats[best_fit_ep]["val_cls_loss"] / max(ep_stats[last_ep]["train_cls_loss"], 1e-5), 3
        ),
        "val_mAP50_3cls_pct": swa_val50,
        "val_mAP50_95_3cls_pct": swa_val95,
        "trajectory_swa_member": True,
        "composite_score_train_val_only": round(swa_fit / max_fit, 5),
        "selected_for_deployment": accept_swa,
    })
    return built_swa if accept_swa else None


def _ensure_selected_flag_in_audit(scored_audit: List[Dict], selected_name: str) -> None:
    if any(r["selected_for_deployment"] for r in scored_audit):
        return
    for rec in scored_audit:
        if rec["checkpoint_file"] == selected_name:
            rec["selected_for_deployment"] = True
            return


def select_rare_class_aware_ai2b_checkpoint(
    run_dir: Path,
    val_yaml: Optional[str] = None,
    imgsz: int = 640,
    batch: int = 32,
    device: str = "0",
    enable_swa: bool = True,
) -> Tuple[Path, List[Dict]]:
    """
    Chiến lược chọn & tổng hợp checkpoint AI 2B bằng Trung bình Quỹ đạo Hội tụ Cosine (`Cosine-Trajectory SWA`,
    TUYỆT ĐỐI KHÔNG nhìn tập `Test` -> 0% Test Leakage):
      - Do tập `Valid` có `0` hộp `3: ModuleOpenCircuit` (và `79.4%` là `Bypass`), việc lấy một epoch rời rạc giữa
        quá trình train dễ rơi vào vùng nhiễu Mosaic cục bộ, còn `best.pt` đơn lẻ có thể dừng sớm trước khi pha
        `close_mosaic` tinh chỉnh biên hộp khung đầy đủ.
      - Giải pháp chuẩn học thuật: kết hợp `best.pt` (đỉnh 3 lớp trên `Valid`, trọng số `0.30`) + tối đa 2 checkpoint
        định kỳ tốt nhất ở nửa sau chu kỳ Cosine (`epoch >= 0.60 * last_ep`, tổng trọng số `0.40`) + `last.pt`
        (cuối pha `close_mosaic`, trọng số `0.30`) thành `swa_best.pt`, sau đó kiểm tra bảo chứng trực tiếp trên tập `Valid`.
    """
    weights_dir = run_dir / "weights"
    best_pt = weights_dir / BEST_PT_NAME
    last_pt = weights_dir / LAST_PT_NAME
    results_csv = run_dir / RESULTS_CSV_NAME

    fallback_pt = best_pt if best_pt.exists() else last_pt
    if not results_csv.exists():
        return fallback_pt, []

    ep_stats, best_fit_ep, best_fit_val = _parse_results_csv_stats(results_csv)
    if not ep_stats:
        return fallback_pt, []

    last_ep = max(ep_stats.keys())
    candidates, periodic_mature = _collect_ai2b_ckpt_candidates(
        weights_dir, best_pt, last_pt, best_fit_ep, last_ep, ep_stats
    )

    max_fit = max(best_fit_val, 1e-6)
    scored_audit: List[Dict] = [
        {
            "checkpoint_tag": tag,
            "checkpoint_file": c_path.name,
            "epoch": st["epoch"],
            "train_cls_loss": round(st["train_cls_loss"], 5),
            "val_cls_loss": round(st["val_cls_loss"], 5),
            "gen_gap_val_over_train": round(st["val_cls_loss"] / max(st["train_cls_loss"], 1e-5), 3),
            "val_mAP50_3cls_pct": st["val_mAP50_3cls_pct"],
            "val_mAP50_95_3cls_pct": st["val_mAP50_95_3cls_pct"],
            "trajectory_swa_member": False,
            "composite_score_train_val_only": round(st["val_fitness_3cls"] / max_fit, 5),
            "selected_for_deployment": False,
        }
        for tag, c_path, ep_num in candidates
        for st in (ep_stats.get(ep_num, ep_stats[last_ep]),)
    ]

    selected_path = fallback_pt
    if enable_swa and best_pt.exists() and last_pt.exists() and last_ep >= 30:
        swa_selected = _build_and_score_swa_candidate(
            weights_dir, best_pt, last_pt, periodic_mature, ep_stats, best_fit_ep,
            best_fit_val, last_ep, max_fit, scored_audit, (val_yaml, imgsz, batch, device),
        )
        if swa_selected is not None:
            selected_path = swa_selected

    _ensure_selected_flag_in_audit(scored_audit, selected_path.name)

    print(
        f"[AI 2B CHECKPOINT SELECTION] Đã chọn '{selected_path.name}' "
        f"(Cosine-Trajectory SWA={selected_path.name == 'swa_best.pt'}, 0% test leakage)."
    )
    return selected_path, scored_audit


def common_safe_obb_kwargs(is_thermal: bool, hw: dict, is_scratch: bool = False) -> dict:
    """
    Siêu tham số chuẩn Đặc tả V6.1 (Mục 1.1 Nguyên tắc #1):
      - Khóa cứng `shear=0.0` và `perspective=0.0` bảo toàn góc vuông 90° OBB.
      - Bật `cos_lr=True` (Cosine Annealing LR) + `warmup_epochs=5.0` (Linear Warm-up).
      - AI 2A bắt buộc `max_det=1000` (vì ảnh thực tế có tới 634-642 tấm pin/ảnh > ngưỡng mặc định 300).
      - AI 2B mở rộng thu phóng đẳng hướng `scale=0.40` (`[0.60, 1.40]`, vẫn giữ góc vuông 90° tuyệt đối)
        để bao phủ liền mạch chênh lệch kích thước tấm pin từ `20m` (BIM2 M2EA) tới `31m-42m` (ZH20T).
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
        "scale": 0.40 if is_thermal else 0.25,
        "fliplr": 0.50,
        "flipud": 0.50,
        "mosaic": 0.65 if is_scratch else 0.50,
        "close_mosaic": 20 if is_scratch else 15,
        "hsv_h": 0.0 if is_thermal else 0.015,
        "hsv_s": 0.10 if is_thermal else 0.40,
        "hsv_v": 0.18 if is_thermal else 0.30,
    }


def _is_ultralytics_run_done(run_dir: Path) -> bool:
    """Chỉ coi một run khảo sát là hoàn tất nếu có cả `weights/best.pt` lẫn cờ `.completed` (tránh skip nhầm run bị Stop giữa chừng)."""
    return (run_dir / "weights" / BEST_PT_NAME).exists() and (run_dir / ".completed").exists()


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


def _safe_copy_file_to_drive(src: Path, dst: Path, retries: int = 4) -> bool:
    """
    Sao chép tệp từ ổ NVMe cục bộ `/content/` sang Google Drive FUSE (`/content/drive/...`) an toàn tuyệt đối:
      - Trên Colab `drive-fs`, ghi đè trực tiếp (`O_TRUNC`) lên tệp lớn đang đồng bộ ngầm dễ văng
        `OSError: [Errno 95] Operation not supported`.
      - Xóa dentry đích cũ trước (`unlink`) để tạo inode mới sạch và thử lại tối đa `retries` lần.
    """
    if not src.exists():
        return False
    for attempt in range(1, retries + 1):
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                try:
                    dst.unlink()
                except OSError:
                    pass
            shutil.copy2(src, dst)
            return True
        except OSError as exc:
            if attempt == retries:
                print(f"[DRIVE SYNC WARN] Chưa thể đồng bộ '{dst.name}' sang Drive ({exc}).", flush=True)
                return False
            time.sleep(2.0 * attempt)
    return False


def _sync_local_run_to_drive(local_run_dir: Path, drive_run_dir: Path, strip_periodic: bool = False) -> None:
    """Đồng bộ thư mục huấn luyện từ NVMe `/content/` về Google Drive (`drive_run_dir`) không bao giờ văng lỗi FUSE."""
    if not local_run_dir.exists() or local_run_dir.resolve() == drive_run_dir.resolve():
        return
    if strip_periodic and (local_run_dir / "weights").exists():
        try:
            from ultralytics.utils.torch_utils import strip_optimizer

            for ep_pt in (local_run_dir / "weights").glob(EPOCH_PT_GLOB):
                strip_optimizer(str(ep_pt))
        except Exception:
            pass

    for src_p in sorted(local_run_dir.rglob("*")):
        if src_p.is_dir():
            continue
        rel = src_p.relative_to(local_run_dir)
        _safe_copy_file_to_drive(src_p, drive_run_dir / rel)


def _inspect_ultralytics_ckpt_file(pt_path: Path) -> Tuple[bool, bool, int]:
    """
    Kiểm tra một tệp `.pt` của Ultralytics:
      - `(True, False, next_ep)`: còn trạng thái `optimizer` (`epoch >= 0`) -> nối tiếp được từ `epoch + 1`.
      - `(False, True, -1)`: đã chạy xong hết (`strip_optimizer` đặt `epoch = -1`).
      - `(False, False, -1)`: tệp rỗng/lỗi (VD do Google Drive ngắt `Errno 95` giữa lúc mở tệp).
    """
    if not pt_path.exists():
        return False, False, -1
    try:
        if pt_path.stat().st_size < 1024:
            return False, False, -1
        from ultralytics.nn.tasks import torch_safe_load

        ckpt, _ = torch_safe_load(str(pt_path))
    except Exception as exc:
        print(f"[RESUME WARN] Tệp checkpoint '{pt_path.name}' bị lỗi/rỗng ({exc}).", flush=True)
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


def _find_resumable_ckpt_in_weights(weights_dir: Path) -> Tuple[Optional[Path], bool, int]:
    """
    Tìm checkpoint khôi phục tốt nhất trong `weights/`:
      1) Ưu tiên `last.pt` nếu nguyên vẹn.
      2) Nếu `last.pt` bị hỏng/0-byte do lỗi Google Drive `Errno 95`, tự động lùi về `epoch*.pt`
         mới nhất còn giữ trạng thái `optimizer` để không phải train lại từ Epoch 1.
    """
    last_pt = weights_dir / LAST_PT_NAME
    can_res, finished, next_ep = _inspect_ultralytics_ckpt_file(last_pt)
    if finished:
        return last_pt, True, -1
    if can_res:
        return last_pt, False, next_ep

    ep_candidates: List[Tuple[int, Path]] = []
    if weights_dir.exists():
        for ep_p in weights_dir.glob(EPOCH_PT_GLOB):
            digits = "".join(ch for ch in ep_p.stem if ch.isdigit())
            if digits:
                ep_candidates.append((int(digits), ep_p))
    for _, ep_p in sorted(ep_candidates, key=lambda x: x[0], reverse=True):
        c_ok, _, n_ep = _inspect_ultralytics_ckpt_file(ep_p)
        if c_ok:
            print(f"[RESUME RECOVERY] Khôi phục từ checkpoint định kỳ nguyên vẹn '{ep_p.name}'!", flush=True)
            return ep_p, False, n_ep
    return None, False, -1


def _rewrite_ckpt_save_dir(ckpt_path: Path, local_project: Path, run_name: str, local_run_dir: Path) -> None:
    """Cập nhật `train_args` trong `last.pt` trỏ về ổ NVMe cục bộ `/content/` để quá trình `--resume` không ghi trực tiếp lên FUSE."""
    from ultralytics.nn.tasks import torch_safe_load

    ckpt, _ = torch_safe_load(str(ckpt_path))
    if isinstance(ckpt, dict) and isinstance(ckpt.get("train_args"), dict):
        ckpt["train_args"]["project"] = str(local_project)
        ckpt["train_args"]["name"] = run_name
        ckpt["train_args"]["save_dir"] = str(local_run_dir)
        torch.save(ckpt, ckpt_path)


def _copy_drive_resume_artifacts(run_dir: Path, local_run_dir: Path, local_weights: Path) -> None:
    for meta_f in (RESULTS_CSV_NAME, "args.yaml"):
        if (run_dir / meta_f).exists():
            shutil.copy2(run_dir / meta_f, local_run_dir / meta_f)
    if (run_dir / "weights" / BEST_PT_NAME).exists():
        try:
            shutil.copy2(run_dir / "weights" / BEST_PT_NAME, local_weights / BEST_PT_NAME)
        except OSError:
            pass
    for ep_f in (run_dir / "weights").glob(EPOCH_PT_GLOB):
        if not (local_weights / ep_f.name).exists():
            try:
                shutil.copy2(ep_f, local_weights / ep_f.name)
            except OSError:
                pass


def _try_resume_ultralytics(
    cls_loader,
    run_dir: Path,
    local_project: Path,
    run_name: str,
    local_run_dir: Path,
    display_label: str,
    trainer_cls,
    periodic_cb,
) -> bool:
    src_ckpt, already_finished, next_ep = _find_resumable_ckpt_in_weights(local_run_dir / "weights")
    from_drive = False
    if src_ckpt is None and not already_finished:
        src_ckpt, already_finished, next_ep = _find_resumable_ckpt_in_weights(run_dir / "weights")
        from_drive = True

    if already_finished:
        print(f"[RESUME->DONE] '{display_label}' đã hoàn tất ở phiên trước, bỏ qua train.", flush=True)
        if not from_drive:
            _sync_local_run_to_drive(local_run_dir, run_dir, strip_periodic=True)
        _mark_ultralytics_run_done(run_dir)
        return True

    if src_ckpt is None:
        return False

    local_weights = local_run_dir / "weights"
    local_weights.mkdir(parents=True, exist_ok=True)
    if from_drive:
        _copy_drive_resume_artifacts(run_dir, local_run_dir, local_weights)

    local_last = local_weights / LAST_PT_NAME
    if src_ckpt.resolve() != local_last.resolve():
        shutil.copy2(src_ckpt, local_last)
    _rewrite_ckpt_save_dir(local_last, local_project, run_name, local_run_dir)

    print(
        f"\n=== [RESUME ON NVMe SSD] Nối tiếp '{display_label}' từ Epoch {next_ep} ({local_last}) ===",
        flush=True,
    )
    resume_model = cls_loader(str(local_last))
    resume_model.add_callback("on_model_save", periodic_cb)
    resume_kw = {"resume": True}
    if trainer_cls is not None:
        resume_kw["trainer"] = trainer_cls
    resume_model.train(**resume_kw)
    _sync_local_run_to_drive(local_run_dir, run_dir, strip_periodic=True)
    _mark_ultralytics_run_done(run_dir)
    del resume_model
    shutil.rmtree(local_run_dir, ignore_errors=True)
    return True


def train_or_resume_ultralytics(
    cls_loader,
    model,
    run_dir: Path,
    train_kwargs: dict,
    resume: bool,
    display_label: str,
    trainer_cls=None,
    work_dir: Path = DEFAULT_WORK_DIR,
) -> None:
    """
    Tự động xử lý trọn gói Skip / Resume / Train trên ổ NVMe cục bộ (`/content/local_runs_week2`)
    kèm đồng bộ nền an toàn về Google Drive (`run_dir`), triệt tiêu 100% lỗi `OSError: [Errno 95] Operation not supported`
    của Google Drive FUSE khi ghi đè các file `.pt` dung lượng lớn sau mỗi epoch.
    """
    if _is_ultralytics_run_done(run_dir):
        print(f"[SKIP DONE] Đã hoàn tất trước đó: {run_dir}", flush=True)
        return

    stage_group = run_dir.parent.name
    run_name = run_dir.name
    local_project = work_dir / "local_runs_week2" / stage_group
    local_run_dir = local_project / run_name

    def _periodic_drive_backup_cb(trainer) -> None:
        ep_done = int(getattr(trainer, "epoch", 0)) + 1
        total_ep = int(getattr(trainer, "epochs", 1))
        if ep_done % 10 == 0 and ep_done < total_ep:
            w_local = local_run_dir / "weights"
            w_drive = run_dir / "weights"
            _safe_copy_file_to_drive(local_run_dir / RESULTS_CSV_NAME, run_dir / RESULTS_CSV_NAME, retries=2)
            _safe_copy_file_to_drive(w_local / BEST_PT_NAME, w_drive / BEST_PT_NAME, retries=2)
            _safe_copy_file_to_drive(w_local / LAST_PT_NAME, w_drive / LAST_PT_NAME, retries=2)

    if resume and _try_resume_ultralytics(
        cls_loader, run_dir, local_project, run_name, local_run_dir, display_label, trainer_cls, _periodic_drive_backup_cb
    ):
        return

    if local_run_dir.exists():
        shutil.rmtree(local_run_dir, ignore_errors=True)
    print(f"\n=== [TRAIN ON NVMe SSD] {display_label} ===", flush=True)
    kw = dict(train_kwargs)
    kw["project"] = str(local_project)
    kw["name"] = run_name
    if trainer_cls is not None:
        kw["trainer"] = trainer_cls
    model.add_callback("on_model_save", _periodic_drive_backup_cb)
    model.train(**kw)
    _sync_local_run_to_drive(local_run_dir, run_dir, strip_periodic=True)
    _mark_ultralytics_run_done(run_dir)
    shutil.rmtree(local_run_dir, ignore_errors=True)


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
        conf=0.05,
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
def _run_ai2a_non_obb_spec(
    spec: tuple,
    project_dir: Path,
    yaml_hbb: str,
    ds_obb_test: Path,
    hw: dict,
    device: str,
    resume: bool,
) -> Dict:
    label, kind, weights_name, ep_cnt, b_sz, model_max_det, run_name = spec
    run_dir = project_dir / run_name
    best_pt = run_dir / "weights" / BEST_PT_NAME
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    cls_loader = RTDETR if kind == "rtdetr" else YOLO
    model = cls_loader(weights_name)
    params_m, gflops = extract_model_complexity(model, imgsz=1024)

    train_or_resume_ultralytics(
        cls_loader=cls_loader,
        model=model,
        run_dir=run_dir,
        train_kwargs={
            "data": yaml_hbb,
            "epochs": ep_cnt,
            "imgsz": 1024,
            "batch": b_sz,
            "max_det": model_max_det,
            "device": device,
            "patience": 20,
            "cos_lr": True,
            "deterministic": True,
            "mosaic": 0.50,
            "close_mosaic": 15,
            "workers": hw["workers"],
            "cache": hw["cache"],
            "seed": 42,
            "project": str(project_dir),
            "name": run_name,
            "exist_ok": True,
        },
        resume=resume,
        display_label=f"[AI 2A SURVEY] {label} (batch={b_sz}, max_det={model_max_det}, cache={hw['cache']})",
    )
    vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
    eval_m = cls_loader(str(best_pt)) if best_pt.exists() else model
    m = eval_m.val(data=yaml_hbb, split="test", imgsz=1024, batch=b_sz, max_det=model_max_det, device=device)
    skew_rec = collect_ultralytics_hbb_skew_recall(eval_m, ds_obb_test, 1024, device, max_det=model_max_det)

    p, r = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
    row = {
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
    }
    del eval_m, model, m
    release_cuda_memory()
    return row


def _run_ai2a_obb_spec(
    spec: tuple,
    project_dir: Path,
    yaml_obb: str,
    hw: dict,
    device: str,
    resume: bool,
) -> Dict:
    label, model_spec, is_pre, ep_cnt, run_name = spec
    run_dir = project_dir / run_name
    best_pt = run_dir / "weights" / BEST_PT_NAME
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    model = YOLO(model_spec)
    b_obb = hw["batch_ai2a"]
    train_or_resume_ultralytics(
        cls_loader=YOLO,
        model=model,
        run_dir=run_dir,
        train_kwargs={
            "data": yaml_obb,
            "epochs": ep_cnt,
            "imgsz": 1024,
            "batch": b_obb,
            "device": device,
            "pretrained": is_pre,
            "patience": 50 if not is_pre else 25,
            "project": str(project_dir),
            "name": run_name,
            "exist_ok": True,
            **common_safe_obb_kwargs(is_thermal=False, hw=hw, is_scratch=not is_pre),
        },
        resume=resume,
        display_label=f"[AI 2A SURVEY] {label} (batch={b_obb}, max_det={AI2A_MAX_DET}, cache={hw['cache']})",
    )
    vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
    eval_m = YOLO(str(best_pt)) if best_pt.exists() else model
    params_m, gflops = extract_model_complexity(eval_m, imgsz=1024)
    m = eval_m.val(data=yaml_obb, split="test", imgsz=1024, batch=b_obb, max_det=AI2A_MAX_DET, device=device)

    p, r = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
    row = {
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
        "oriented_skew_iou50_recall_pct": round(r, 2),
    }
    del eval_m, model, m
    release_cuda_memory()
    return row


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
    yaml_hbb = str(ds_hbb / COLAB_HBB_YAML)
    project_dir = drive_dir / "runs_week2" / "ai2a_ablation_4families"

    rows: List[Dict] = []

    # --- HỌ 1 (HBB) & HỌ 3 (RT-DETR Transformer) ---
    non_obb_specs = [
        ("Họ 1: YOLOv8s-HBB (Hộp ngang không xoay)", "yolo", "yolov8s.pt", ablation_epochs, hw["batch_ai2a"], AI2A_MAX_DET, "fam1_yolov8s_hbb"),
        ("Họ 3: RT-DETR-L (Transformer - Trần 300 queries)", "rtdetr", "rtdetr-l.pt", ablation_epochs, max(4, hw["batch_ai2a"] // 2), RTDETR_MAX_DET, "fam3_rtdetr_l"),
    ]
    for spec in non_obb_specs:
        rows.append(_run_ai2a_non_obb_spec(spec, project_dir, yaml_hbb, ds_obb / "test", hw, device, resume))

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
        (f"Họ 4: YOLO11s-OBB (Pure Scratch {scratch_epochs}ep + Cosine LR)", YOLO11S_OBB_YAML, False, scratch_epochs, "fam4_y11s_obb_scratch300"),
        ("Họ 4: YOLOv8s-OBB (Pretrained Backbone)", "yolov8s-obb.pt", True, ablation_epochs, "fam4_yv8s_obb_pretrained"),
        ("Họ 4: YOLO11n-OBB (Pretrained Backbone - Nano)", "yolo11n-obb.pt", True, ablation_epochs, "fam4_y11n_obb_pretrained"),
        ("Họ 4: YOLO11s-OBB (Pretrained Backbone - Đề xuất)", YOLO11S_OBB_PT, True, ablation_epochs, "fam4_y11s_obb_pretrained"),
        ("Họ 4: YOLO11m-OBB (Pretrained Backbone - Medium)", "yolo11m-obb.pt", True, ablation_epochs, "fam4_y11m_obb_pretrained"),
    ]
    for spec in obb_specs:
        rows.append(_run_ai2a_obb_spec(spec, project_dir, yaml_obb, hw, device, resume))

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

    model = YOLO(YOLO11S_OBB_PT)
    train_or_resume_ultralytics(
        cls_loader=YOLO,
        model=model,
        run_dir=run_dir,
        train_kwargs={
            "data": yaml_full,
            "epochs": epochs,
            "imgsz": 1024,
            "batch": hw["batch_ai2a"],
            "device": device,
            "patience": 35,
            "project": str(project_dir),
            "name": run_name,
            "exist_ok": True,
            **common_safe_obb_kwargs(is_thermal=False, hw=hw, is_scratch=False),
        },
        resume=resume,
        display_label=f"[AI 2A FULL] YOLO11s-OBB 1024x1024 ({epochs}ep, batch={hw['batch_ai2a']})",
    )

    vram_gb = round(torch.cuda.max_memory_allocated() / (1024.0**3), 2) if torch.cuda.is_available() else 0.0
    best_pt = project_dir / run_name / "weights" / BEST_PT_NAME
    eval_model = YOLO(str(best_pt))
    params_m, gflops = extract_model_complexity(eval_model, imgsz=1024)

    weights_out = drive_dir / "weights_final" / "ai2a_rgb_panel_yolo11s_obb_best.pt"
    weights_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best_pt, weights_out)

    eval_targets = [
        ("All_Test_15m", yaml_full, 244, 93799),
        ("Tier_31m_Real", str(ds_dir / "colab_eval_31m.yaml"), 185, 68669),
        ("Tier_35m_Real", str(ds_dir / "colab_eval_35m.yaml"), 59, 25130),
        ("Tier_42m_GSD_Scaled", str(ds_dir / "colab_eval_42m.yaml"), 47, 15280),
    ]
    rows: List[Dict] = []
    figs_out_dir = drive_dir / "reports_week2" / "figures_ai2a"
    figs_out_dir.mkdir(parents=True, exist_ok=True)
    if (run_dir / RESULTS_PNG_NAME).exists():
        shutil.copy2(run_dir / RESULTS_PNG_NAME, figs_out_dir / RESULTS_PNG_NAME)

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
                CM_PNG_NAME,
                CM_NORM_PNG_NAME,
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


def _needs_ai2b_pipeline_clean(ai2b_stage_dirs: List[Path], force_fresh: bool, resume: bool) -> bool:
    if force_fresh and not resume:
        return True
    for st_dir in ai2b_stage_dirs:
        rev_file = st_dir / ".pipeline_rev"
        cur_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.exists() else ""
        if st_dir.exists() and cur_rev != AI2B_PIPELINE_REV:
            return True
    return False


def _clean_ai2b_stage_dirs(ai2b_stage_dirs: List[Path], work_dir: Path) -> None:
    print(
        f"[FRESH AI 2B] Dọn sạch các checkpoint AI 2B phiên bản cũ để chạy mới đồng bộ ({AI2B_PIPELINE_REV}) ...",
        flush=True,
    )
    local_dirs = (
        work_dir / "local_runs_week2" / "ai2b_ablation_4families",
        work_dir / "local_runs_week2" / "ai2b_full",
        work_dir / "local_runs_week2" / "ai2b_eval",
        work_dir / "ai2b_thermal_subset30",
        work_dir / "ai2b_thermal_subset30_hbb",
        work_dir / "ai2b_thermal_full_copypaste",
    )
    for p in (*ai2b_stage_dirs, *local_dirs):
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)


def ensure_ai2b_pipeline_rev(drive_dir: Path, work_dir: Path, force_fresh: bool, resume: bool) -> None:
    """
    Bảo vệ tự động chống trộn lẫn checkpoint cũ (v1) với dữ liệu & hàm loss nâng cấp (v2):
      - Nếu thư mục `runs_week2/ai2b_*` trên Google Drive chưa có dấu phiên bản `.pipeline_rev == AI2B_PIPELINE_REV`
        (hoặc người dùng truyền `--fresh-ai2b` mà không truyền `--resume`), tự động dọn sạch các run AI 2B cũ và
        bộ đệm giải nén `/content/ai2b_thermal_*` để chạy mới 100% (không đụng tới AI 2A).
      - Nếu đã có dấu `.pipeline_rev == AI2B_PIPELINE_REV` và có `--resume` (trường hợp Colab ngắt kết nối giữa chừng
        khi đang chạy bản v2 và người dùng bấm chạy lại cell), giữ nguyên tiến độ v2 để nối tiếp đúng Epoch đang dở.
    """
    ai2b_stage_dirs = [
        drive_dir / "runs_week2" / "ai2b_ablation_4families",
        drive_dir / "runs_week2" / "ai2b_full",
    ]
    if _needs_ai2b_pipeline_clean(ai2b_stage_dirs, force_fresh, resume):
        _clean_ai2b_stage_dirs(ai2b_stage_dirs, work_dir)

    for st_dir in ai2b_stage_dirs:
        st_dir.mkdir(parents=True, exist_ok=True)
        rev_file = st_dir / ".pipeline_rev"
        if not rev_file.exists() or rev_file.read_text(encoding="utf-8").strip() != AI2B_PIPELINE_REV:
            rev_file.write_text(f"{AI2B_PIPELINE_REV}\n", encoding="utf-8")


# ==============================================================================
# 8. GIAI ĐOẠN 3: KHẢO SÁT 4 HỌ & CHẾ ĐỘ KHỞI TẠO + COPY-PASTE CHO AI 2B (ĐẦU VIỆC 2.3)
# ==============================================================================
def _extract_4cls_ap(box_metrics) -> Dict[int, float]:
    ap50_arr = box_metrics.ap50 if hasattr(box_metrics, "ap50") else np.zeros(4)
    idx_map = {int(c): i for i, c in enumerate(getattr(box_metrics, "ap_class_index", []))}
    return {cid: (round(float(ap50_arr[idx_map[cid]]) * 100.0, 2) if cid in idx_map else 0.0) for cid in range(4)}


def _format_selected_ckpt_tag(ckpt_name: str, sel_ep: int) -> str:
    if ckpt_name == "swa_best.pt" and sel_ep > 0:
        return f"swa_best.pt (<=ep{sel_ep})"
    if sel_ep > 0:
        return f"{ckpt_name} (ep{sel_ep})"
    return ckpt_name


def _run_ai2b_hbb_or_rtdetr_family(
    label: str,
    kind: str,
    w_spec: str,
    b_sz: int,
    run_name: str,
    project_dir: Path,
    yaml_hbb: str,
    ds_obb_test: Path,
    ablation_epochs: int,
    hw: dict,
    device: str,
    resume: bool,
    work_dir: Path,
) -> Dict:
    run_dir = project_dir / run_name
    best_pt = run_dir / "weights" / BEST_PT_NAME
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    cls_loader = RTDETR if kind == "rtdetr" else YOLO
    model = cls_loader(w_spec)
    train_or_resume_ultralytics(
        cls_loader=cls_loader,
        model=model,
        run_dir=run_dir,
        train_kwargs={
            "data": yaml_hbb,
            "epochs": ablation_epochs,
            "imgsz": 640,
            "batch": b_sz,
            "max_det": AI2B_MAX_DET,
            "device": device,
            "cos_lr": True,
            "deterministic": True,
            "patience": 30,
            "mosaic": 0.50,
            "close_mosaic": 15,
            "workers": hw["workers"],
            "cache": hw["cache"],
            "seed": 42,
            "hsv_h": 0.0,
            "hsv_s": 0.10,
            "hsv_v": 0.18,
            "project": str(project_dir),
            "name": run_name,
            "exist_ok": True,
        },
        resume=resume,
        display_label=f"[AI 2B SURVEY] {label}",
        work_dir=work_dir,
    )
    vram_gb = _record_or_load_peak_vram(run_dir)
    eval_m = cls_loader(str(best_pt)) if best_pt.exists() else model
    params_m, gflops = extract_model_complexity(eval_m, imgsz=640)
    m = eval_m.val(data=yaml_hbb, split="test", imgsz=640, batch=b_sz, max_det=AI2B_MAX_DET, device=device)
    skew_rec = collect_ultralytics_hbb_skew_recall(eval_m, ds_obb_test, 640, device, max_det=AI2B_MAX_DET)
    cls_ap = _extract_4cls_ap(m.box)
    p_hbb, r_hbb = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
    row = {
        "family_and_experiment": label,
        "params_M": params_m,
        "gflops_at_640": gflops,
        "train_batch_size": b_sz,
        "peak_vram_gb": vram_gb,
        "inference_ms_per_img": round(float(m.speed.get("inference", 0.0)), 2),
        "selected_ckpt": BEST_PT_NAME,
        "overall_precision_pct": round(p_hbb, 2),
        "overall_recall_pct": round(r_hbb, 2),
        "overall_f1_pct": round(safe_f1(p_hbb, r_hbb), 2),
        "overall_mAP50_pct": round(float(m.box.map50) * 100.0, 2),
        "oriented_skew_iou50_recall_pct": skew_rec,
        "SingleHotSpot_AP50_pct": cls_ap[0],
        "MultiHotSpot_AP50_pct": cls_ap[1],
        "Bypass_AP50_pct": cls_ap[2],
        "ModuleOpenCircuit_AP50_pct": cls_ap[3],
    }
    del eval_m, model, m
    release_cuda_memory()
    return row


def _run_ai2b_obb_config(
    cfg: tuple,
    project_dir: Path,
    yaml_cp: str,
    hw: dict,
    device: str,
    resume: bool,
    work_dir: Path,
) -> Dict:
    label, m_spec, is_pre, d_yaml, use_focal, ep_cnt, run_name = cfg
    run_dir = project_dir / run_name
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    model = YOLO(m_spec)
    b_obb = hw["batch_ai2b"]
    run_patience = max(250, ep_cnt - 40) if not is_pre else max(70, ep_cnt - 10)
    run_save_period = 50 if not is_pre else 20
    train_or_resume_ultralytics(
        cls_loader=YOLO,
        model=model,
        run_dir=run_dir,
        train_kwargs={
            "data": d_yaml,
            "epochs": ep_cnt,
            "imgsz": 640,
            "batch": b_obb,
            "device": device,
            "pretrained": is_pre,
            "patience": run_patience,
            "save_period": run_save_period,
            "cls": 0.85,
            "project": str(project_dir),
            "name": run_name,
            "exist_ok": True,
            **common_safe_obb_kwargs(is_thermal=True, hw=hw, is_scratch=not is_pre),
        },
        resume=resume,
        display_label=f"[AI 2B SURVEY] {label}",
        trainer_cls=ClassWeightedFocalOBBTrainer if use_focal else None,
        work_dir=work_dir,
    )

    vram_gb = _record_or_load_peak_vram(run_dir)
    selected_ckpt, sel_audit = select_rare_class_aware_ai2b_checkpoint(
        project_dir / run_name,
        val_yaml=d_yaml,
        imgsz=640,
        batch=b_obb,
        device=device,
        enable_swa=use_focal,
    )
    sel_ep = next((x["epoch"] for x in sel_audit if x.get("selected_for_deployment")), -1)
    ckpt_tag = _format_selected_ckpt_tag(selected_ckpt.name, sel_ep)
    eval_m = YOLO(str(selected_ckpt)) if selected_ckpt.exists() else model
    params_m, gflops = extract_model_complexity(eval_m, imgsz=640)
    m = eval_m.val(data=yaml_cp, split="test", imgsz=640, batch=b_obb, max_det=AI2B_MAX_DET, device=device)
    cls_ap = _extract_4cls_ap(m.box)
    p_obb, r_obb = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
    row = {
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
        "oriented_skew_iou50_recall_pct": round(r_obb, 2),
        "SingleHotSpot_AP50_pct": cls_ap[0],
        "MultiHotSpot_AP50_pct": cls_ap[1],
        "Bypass_AP50_pct": cls_ap[2],
        "ModuleOpenCircuit_AP50_pct": cls_ap[3],
    }
    del eval_m, model, m
    release_cuda_memory()
    return row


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
    yaml_hbb = str(ds_hbb / COLAB_HBB_YAML)
    project_dir = drive_dir / "runs_week2" / "ai2b_ablation_4families"
    rows: List[Dict] = []

    # --- HỌ 1: YOLOv8s-HBB (Hộp ngang không xoay) ---
    rows.append(_run_ai2b_hbb_or_rtdetr_family(
        "Họ 1: YOLOv8s-HBB (Copy-Paste HBB)", "yolo", "yolov8s.pt", hw["batch_ai2b"], "fam1_yv8s_hbb",
        project_dir, yaml_hbb, ds_obb / "test", ablation_epochs, hw, device, resume, work_dir,
    ))

    # --- HỌ 2: RetinaNet R50-FPN (TorchVision Dense Anchor) ---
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
            "oriented_skew_iou50_recall_pct": tv_res["oriented_skew_iou50_recall_pct"],
            "SingleHotSpot_AP50_pct": c_ap.get(0, 0.0),
            "MultiHotSpot_AP50_pct": c_ap.get(1, 0.0),
            "Bypass_AP50_pct": c_ap.get(2, 0.0),
            "ModuleOpenCircuit_AP50_pct": c_ap.get(3, 0.0),
        })

    # --- HỌ 3: RT-DETR-L (Transformer) ---
    rows.append(_run_ai2b_hbb_or_rtdetr_family(
        "Họ 3: RT-DETR-L (Transformer)", "rtdetr", "rtdetr-l.pt", max(8, hw["batch_ai2b"] // 2), "fam3_rtdetr_l",
        project_dir, yaml_hbb, ds_obb / "test", ablation_epochs, hw, device, resume, work_dir,
    ))

    # --- HỌ 4: YOLO-OBB & ĐỐI CHỨNG KHỞI TẠO + IRONBOW ΔY COPY-PASTE + FOCAL LOSS ---
    obb_configs = [
        (f"Họ 4: YOLO11s-OBB (Pure Scratch {scratch_epochs}ep - Raw)", YOLO11S_OBB_YAML, False, yaml_raw, False, scratch_epochs, "fam4_y11s_scratch_raw"),
        (f"Họ 4: YOLO11s-OBB (Pure Scratch {scratch_epochs}ep + Copy-Paste + Focal)", YOLO11S_OBB_YAML, False, yaml_cp, True, scratch_epochs, "fam4_y11s_scratch_cp_focal"),
        ("Họ 4: YOLO11s-OBB (Pretrained Backbone - Raw, chưa Copy-Paste)", YOLO11S_OBB_PT, True, yaml_raw, False, ablation_epochs, "fam4_y11s_pre_raw"),
        ("Họ 4: YOLOv8s-OBB (Pretrained + Copy-Paste + Focal)", "yolov8s-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_yv8s_pre_cp_focal"),
        ("Họ 4: YOLO11n-OBB (Pretrained + Copy-Paste + Focal)", "yolo11n-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_y11n_pre_cp_focal"),
        ("Họ 4: YOLO11s-OBB (Pretrained + Copy-Paste + Focal - Đề xuất)", YOLO11S_OBB_PT, True, yaml_cp, True, ablation_epochs, "fam4_y11s_pre_cp_focal"),
        ("Họ 4: YOLO11m-OBB (Pretrained + Copy-Paste + Focal)", "yolo11m-obb.pt", True, yaml_cp, True, ablation_epochs, "fam4_y11m_pre_cp_focal"),
    ]
    for cfg in obb_configs:
        rows.append(_run_ai2b_obb_config(cfg, project_dir, yaml_cp, hw, device, resume, work_dir))

    write_csv_report(drive_dir / "reports_week2" / "task2_3_ai2b_4families_and_init_ablation.csv", rows)


# ==============================================================================
# 9. GIAI ĐOẠN 4: TRAIN FULL AI 2B (640x640) & XUẤT MA TRẬN NHẦM LẪN + ĐA TẦNG ĐỘ CAO
# ==============================================================================
def _audit_ai2b_ckpts_on_test(
    ckpt_audit_rows: List[Dict],
    weights_dir: Path,
    yaml_full: str,
    batch: int,
    device: str,
    drive_dir: Path,
) -> None:
    if not ckpt_audit_rows:
        return
    seen_ckpt_test: Dict[str, Tuple[float, float]] = {}
    for rec in ckpt_audit_rows:
        c_file = weights_dir / rec["checkpoint_file"]
        if not c_file.exists():
            continue
        if rec["checkpoint_file"] not in seen_ckpt_test:
            cm = YOLO(str(c_file)).val(
                data=yaml_full,
                split="test",
                imgsz=640,
                batch=batch,
                max_det=AI2B_MAX_DET,
                device=device,
                verbose=False,
            )
            ap50_arr = cm.box.ap50 if hasattr(cm.box, "ap50") else np.zeros(4)
            idx_map = {int(c): i for i, c in enumerate(getattr(cm.box, "ap_class_index", []))}
            moc_ap50 = round(float(ap50_arr[idx_map[3]]) * 100.0, 2) if 3 in idx_map else 0.0
            seen_ckpt_test[rec["checkpoint_file"]] = (round(float(cm.box.map50) * 100.0, 2), moc_ap50)
        ov_ap, moc_ap = seen_ckpt_test[rec["checkpoint_file"]]
        rec["unseen_test_overall_mAP50_pct"] = ov_ap
        rec["unseen_test_ModuleOpenCircuit_AP50_pct"] = moc_ap
    write_csv_report(drive_dir / "reports_week2" / "task2_3_ai2b_checkpoint_selection_audit.csv", ckpt_audit_rows)


def _export_ai2b_overall_figures(
    eval_model,
    y_cfg: str,
    eval_save_dir: Path,
    local_eval_root: Path,
    project_dir: Path,
    figs_out_dir: Path,
    batch: int,
    device: str,
) -> None:
    if not eval_save_dir.exists():
        return
    for fig_name in (
        CM_PNG_NAME,
        CM_NORM_PNG_NAME,
        "PR_curve.png",
        "BoxPR_curve.png",
        "F1_curve.png",
        "BoxF1_curve.png",
    ):
        fp = eval_save_dir / fig_name
        if fp.exists():
            _safe_copy_file_to_drive(fp, figs_out_dir / fig_name)

    # Xuất thêm Ma trận nhầm lẫn tại ngưỡng vận hành F1 (conf=0.45) để đối chiếu trực tiếp với ngưỡng triển khai Worker
    cm_dir = local_eval_root / "eval_Overall_Test_15m_conf045"
    eval_model.val(
        data=y_cfg,
        split="test",
        imgsz=640,
        batch=batch,
        max_det=AI2B_MAX_DET,
        conf=0.45,
        iou=0.50,
        device=device,
        plots=True,
        project=str(local_eval_root),
        name="eval_Overall_Test_15m_conf045",
        exist_ok=True,
    )
    _sync_local_run_to_drive(cm_dir, project_dir / "eval_Overall_Test_15m_conf045")
    for src_n, dst_n in (
        (CM_PNG_NAME, "confusion_matrix_conf045.png"),
        (CM_NORM_PNG_NAME, "confusion_matrix_normalized_conf045.png"),
    ):
        cm_fp = cm_dir / src_n
        if cm_fp.exists():
            _safe_copy_file_to_drive(cm_fp, figs_out_dir / dst_n)


def _count_thermal_obb_gt_boxes(lbl_dir: Path) -> Dict[int, int]:
    cls_box_cnt = {0: 0, 1: 0, 2: 0, 3: 0}
    for lp in lbl_dir.glob("*.txt"):
        for ln in lp.read_text(encoding="utf-8").splitlines():
            ps = ln.strip().split()
            if len(ps) == 9:
                cls_box_cnt[int(ps[0])] = cls_box_cnt.get(int(ps[0]), 0) + 1
    return cls_box_cnt


def _evaluate_ai2b_suite(
    suite_name: str,
    y_cfg: str,
    split_folder: str,
    eval_model,
    ds_dir: Path,
    local_eval_root: Path,
    project_dir: Path,
    figs_out_dir: Path,
    batch: int,
    device: str,
    params_m: float,
    gflops: float,
    vram_gb: float,
) -> List[Dict]:
    eval_save_dir = local_eval_root / f"eval_{suite_name}"
    m = eval_model.val(
        data=y_cfg,
        split="test",
        imgsz=640,
        batch=batch,
        max_det=AI2B_MAX_DET,
        device=device,
        plots=True,
        project=str(local_eval_root),
        name=f"eval_{suite_name}",
        exist_ok=True,
    )
    _sync_local_run_to_drive(eval_save_dir, project_dir / f"eval_{suite_name}")

    if suite_name == "Overall_Test_15m":
        _export_ai2b_overall_figures(
            eval_model, y_cfg, eval_save_dir, local_eval_root, project_dir, figs_out_dir, batch, device
        )

    n_eval_imgs = len(list_image_files(ds_dir / split_folder / "images"))
    cls_box_cnt = _count_thermal_obb_gt_boxes(ds_dir / split_folder / "labels")
    total_eval_boxes = sum(cls_box_cnt.values())

    p_all, r_all = float(m.box.mp) * 100.0, float(m.box.mr) * 100.0
    suite_rows: List[Dict] = [{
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
    }]

    for arr_pos, cid in enumerate(getattr(m.box, "ap_class_index", [])):
        cid_int = int(cid)
        cname = THERMAL_CLASSES[cid_int] if cid_int < len(THERMAL_CLASSES) else f"class_{cid_int}"
        p_c, r_c = float(m.box.p[arr_pos]) * 100.0, float(m.box.r[arr_pos]) * 100.0
        suite_rows.append({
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
    return suite_rows


def run_ai2b_full(drive_dir: Path, work_dir: Path, hw: dict, epochs: int, device: str, resume: bool) -> None:
    ds_dir = stage_zip_to_local_ssd(drive_dir, work_dir, "ai2b_thermal_full_copypaste")
    yaml_full = str(ds_dir / "colab_full_copypaste.yaml")
    project_dir = drive_dir / "runs_week2" / "ai2b_full"
    run_name = "yolo11s_obb_640_copypaste_focal"
    run_dir = project_dir / run_name
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    model = YOLO(YOLO11S_OBB_PT)
    train_or_resume_ultralytics(
        cls_loader=YOLO,
        model=model,
        run_dir=run_dir,
        train_kwargs={
            "data": yaml_full,
            "epochs": epochs,
            "imgsz": 640,
            "batch": hw["batch_ai2b"],
            "device": device,
            "patience": max(120, epochs - 20),
            "save_period": 15,
            "cls": 0.85,
            "project": str(project_dir),
            "name": run_name,
            "exist_ok": True,
            **common_safe_obb_kwargs(is_thermal=True, hw=hw, is_scratch=False),
        },
        resume=resume,
        display_label=f"[AI 2B FULL] YOLO11s-OBB 640x640 Ironbow ΔY Copy-Paste + Focal + SWA ({epochs}ep, batch={hw['batch_ai2b']})",
        trainer_cls=ClassWeightedFocalOBBTrainer,
        work_dir=work_dir,
    )

    vram_gb = _record_or_load_peak_vram(run_dir)
    best_pt = project_dir / run_name / "weights" / BEST_PT_NAME
    selected_pt, ckpt_audit_rows = select_rare_class_aware_ai2b_checkpoint(
        project_dir / run_name,
        val_yaml=yaml_full,
        imgsz=640,
        batch=hw["batch_ai2b"],
        device=device,
        enable_swa=True,
    )

    local_eval_root = work_dir / "local_runs_week2" / "ai2b_eval"
    local_eval_root.mkdir(parents=True, exist_ok=True)
    local_stripped_pt = local_eval_root / "ai2b_thermal_4class_yolo11s_obb_best.pt"
    shutil.copy2(selected_pt, local_stripped_pt)
    try:
        from ultralytics.utils.torch_utils import strip_optimizer

        strip_optimizer(str(local_stripped_pt))
    except Exception:
        pass

    weights_out = drive_dir / "weights_final" / "ai2b_thermal_4class_yolo11s_obb_best.pt"
    _safe_copy_file_to_drive(local_stripped_pt, weights_out)
    if best_pt.exists() and best_pt.resolve() != selected_pt.resolve():
        _safe_copy_file_to_drive(best_pt, drive_dir / "weights_final" / "ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt")

    eval_model = YOLO(str(local_stripped_pt))
    params_m, gflops = extract_model_complexity(eval_model, imgsz=640)

    _audit_ai2b_ckpts_on_test(
        ckpt_audit_rows, project_dir / run_name / "weights", yaml_full, hw["batch_ai2b"], device, drive_dir
    )

    eval_suites: List[Tuple[str, str, str]] = [
        ("Overall_Test_15m", yaml_full, "test"),
        ("Altitude_31M", str(ds_dir / "colab_eval_31m.yaml"), "test_31m"),
        ("Altitude_35M", str(ds_dir / "colab_eval_35m.yaml"), "test_35m"),
        ("Altitude_42M", str(ds_dir / "colab_eval_42m.yaml"), "test_42m"),
    ]
    if (ds_dir / "colab_eval_39m_tt12.yaml").exists():
        eval_suites.append(("CrossPlant_39M_TT12", str(ds_dir / "colab_eval_39m_tt12.yaml"), "test_39m_tt12"))
    if (ds_dir / "colab_eval_20m.yaml").exists():
        eval_suites.append(("CrossSensor_20M_BIM2", str(ds_dir / "colab_eval_20m.yaml"), "test_20m"))

    figs_out_dir = drive_dir / "reports_week2" / "figures_ai2b"
    figs_out_dir.mkdir(parents=True, exist_ok=True)
    if (run_dir / RESULTS_PNG_NAME).exists():
        _safe_copy_file_to_drive(run_dir / RESULTS_PNG_NAME, figs_out_dir / RESULTS_PNG_NAME)

    rows: List[Dict] = []
    for suite_name, y_cfg, split_folder in eval_suites:
        rows.extend(
            _evaluate_ai2b_suite(
                suite_name, y_cfg, split_folder, eval_model, ds_dir, local_eval_root,
                project_dir, figs_out_dir, hw["batch_ai2b"], device, params_m, gflops, vram_gb,
            )
        )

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
    parser.add_argument("--fresh-ai2b", action="store_true", help="Làm sạch các run AI 2B phiên bản cũ trước khi train lại (an toàn với AI 2A và tương thích với --resume)")
    parser.add_argument("--resume", action="store_true", help="Tự động nối tiếp đúng Epoch đang dở trên Google Drive cho tất cả 4 giai đoạn (Ultralytics + TorchVision)")
    args = parser.parse_args()

    hw = detect_colab_pro_hardware(args.batch_ai2a, args.batch_ai2b, args.cache)

    if args.stage in ("ai2b_ablation", "ai2b_full", "ai2b_all", "all"):
        ensure_ai2b_pipeline_rev(args.drive_dir, args.work_dir, force_fresh=args.fresh_ai2b, resume=args.resume)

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
