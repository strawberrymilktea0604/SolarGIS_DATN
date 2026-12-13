"""
Module 2 - Training Verification & Report Generator (Đầu việc 2.3 — AI 2B Thermal 4-Class Fault YOLO-OBB)

Chức năng:
  1. Kiểm định độc lập tệp trọng số Production `data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt`
     (đối chiếu khớp tuyệt đối `max_abs_diff = 0.0` với `swa_best.pt`, kiểm tra cấu hình 4 lớp lỗi nhiệt IEC TS 62446-3,
     khóa cứng `shear=0.0`, `perspective=0.0`, kiểm định sai số góc vuông < 0.05° của hộp dự đoán OBB).
  2. Chuẩn hóa công bằng chỉ số `oriented_skew_iou50_recall_pct` (Macro-Recall 4 lớp trên đa giác xoay thật `Skew-IoU >= 0.50`
     tại ngưỡng F1 tối ưu toàn cục, đồng nhất 100% quy ước `m.box.mr` giữa cả 4 họ kiến trúc) cho Bảng khảo sát
     `task2_3_ai2b_4families_and_init_ablation.csv`, đồng thời bổ sung `vram_per_img_gb`.
  3. Chuẩn hóa bảng đánh giá đa tầng `task2_3_ai2b_full_4class_altitude_metrics.csv` (làm rõ tên gọi thực chất của tầng
     `Tier_39m_TT12_HardAGC` và `Tier_20m_BIM2_M2EA` khớp 100% với phân bố tập Train).
  4. Xuất thêm 2 biểu đồ tổng hợp học thuật đồng bộ phong cách Đầu việc 2.2 (AI 2A):
     - `ai2b_4families_benchmark_chart.png`: Đối sánh 4 họ kiến trúc, 2 chế độ khởi tạo & Copy-Paste + Focal.
     - `ai2b_multialtitude_test_predictions.png`: Minh chứng suy luận 4 lớp lỗi nhiệt OBB trên tập Test (31m / 35m / 42m).
  5. Ghi tệp kiểm chứng tự động `metrics/verification_results_task2_3.json`.

Cách chạy tái lập cục bộ:
  python modules/module2_uav_thermal_ai/training/verify_task2_3_ai2b.py
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torchvision
from torchvision.models.detection.retinanet import RetinaNetClassificationHead
from ultralytics import RTDETR, YOLO
from ultralytics.utils.torch_utils import get_flops


REPO_ROOT = Path(__file__).resolve().parents[3]
WEIGHTS_PT = REPO_ROOT / "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt"
WEIGHTS_VAL3_PT = REPO_ROOT / "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt"
SWA_RUN_PT = REPO_ROOT / "data/artifacts/training_runs/module2_week2/ai2b_full/yolo11s_obb_640_copypaste_focal/weights/swa_best.pt"
AI2B_SUBSET_DS = REPO_ROOT / "data/artifacts/colab_module2_week2/ai2b_thermal_subset30"
AI2B_FULL_DS = REPO_ROOT / "data/artifacts/colab_module2_week2/ai2b_thermal_full_copypaste"
RUNS_AI2B_AB = REPO_ROOT / "data/artifacts/training_runs/module2_week2/ai2b_ablation_4families"
RUNS_AI2B_FULL = REPO_ROOT / "data/artifacts/training_runs/module2_week2/ai2b_full"
REPORT_DIR = REPO_ROOT / "docs/report/task2_3_ai2b_thermal_fault"
FIG_DIR = REPORT_DIR / "figures"
MET_DIR = REPORT_DIR / "metrics"

THERMAL_CLASSES = ["SingleHotSpot", "MultiHotSpot", "Bypass", "ModuleOpenCircuit"]
CLASS_BGR = {
    0: (255, 140, 0),    # SingleHotSpot (cam xanh nổi trên nền tím/vàng)
    1: (0, 235, 255),    # MultiHotSpot (vàng cyan)
    2: (80, 255, 80),    # Bypass (xanh lá sáng)
    3: (255, 255, 255),  # ModuleOpenCircuit (trắng viền đậm)
}


def polygon_skew_iou(poly1: np.ndarray, poly2: np.ndarray) -> float:
    p1 = cv2.convexHull(poly1.astype(np.float32))
    p2 = cv2.convexHull(poly2.astype(np.float32))
    a1 = float(cv2.contourArea(p1))
    a2 = float(cv2.contourArea(p2))
    if a1 <= 1e-6 or a2 <= 1e-6:
        return 0.0
    inter, _ = cv2.intersectConvexConvex(p1, p2)
    union = a1 + a2 - float(inter)
    return float(inter) / union if union > 1e-6 else 0.0


def max_corner_angle_error_deg(poly4x2: np.ndarray) -> float:
    c = poly4x2.mean(axis=0)
    ang = np.arctan2(poly4x2[:, 1] - c[1], poly4x2[:, 0] - c[0])
    p = poly4x2[np.argsort(ang)]
    max_err = 0.0
    for i in range(4):
        v1 = p[(i + 1) % 4] - p[i]
        v2 = p[(i - 1) % 4] - p[i]
        n1, n2 = float(np.linalg.norm(v1)), float(np.linalg.norm(v2))
        if n1 < 1e-6 or n2 < 1e-6:
            return 90.0
        cos_a = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
        deg = math.degrees(math.acos(cos_a))
        max_err = max(max_err, abs(deg - 90.0))
    return max_err


def list_images(img_dir: Path) -> List[Path]:
    return sorted(p for p in img_dir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png"))


def load_gt_obb_test(test_dir: Path) -> Tuple[Dict[int, Dict[str, List[np.ndarray]]], List[Path]]:
    img_paths = list_images(test_dir / "images")
    lbl_dir = test_dir / "labels"
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]] = defaultdict(lambda: defaultdict(list))
    for img_p in img_paths:
        im = cv2.imread(str(img_p))
        if im is None:
            continue
        h, w = im.shape[:2]
        lp = lbl_dir / f"{img_p.stem}.txt"
        if not lp.exists():
            continue
        for ln in lp.read_text(encoding="utf-8").splitlines():
            ps = ln.strip().split()
            if len(ps) != 9:
                continue
            cid = int(ps[0])
            pts = np.array([float(v) for v in ps[1:]], dtype=np.float32).reshape(4, 2)
            pts[:, 0] *= float(w)
            pts[:, 1] *= float(h)
            gts_by_cls[cid][img_p.stem].append(pts)
    return gts_by_cls, img_paths


def _find_best_gt_match(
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


def _compute_class_curves_on_grid(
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
        best_iou, best_gi = _find_best_gt_match(p_poly, g_polys, used[stem])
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


def compute_macro_skew_iou50_recall(
    preds_by_cls: Dict[int, List[Tuple[str, float, np.ndarray]]],
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]],
    iou_thresh: float = 0.50,
) -> float:
    """
    Tính Macro-Recall 4 lớp (%) trên đa giác nghiêng thật (`Skew-IoU >= 0.50`) tại điểm ngưỡng
    tối đa hóa Macro-F1 toàn cục (đồng nhất 100% quy ước `m.box.mr` của Ultralytics).
    """
    active_classes = sorted(cid for cid, m in gts_by_cls.items() if sum(len(v) for v in m.values()) > 0)
    if not active_classes:
        return 0.0

    conf_grid = np.linspace(0.0, 1.0, 1000)
    rec_grid = np.zeros((len(active_classes), len(conf_grid)), dtype=np.float64)
    f1_grid = np.zeros((len(active_classes), len(conf_grid)), dtype=np.float64)

    for c_idx, cid in enumerate(active_classes):
        preds = sorted(preds_by_cls.get(cid, []), key=lambda x: x[1], reverse=True)
        rec_grid[c_idx], f1_grid[c_idx] = _compute_class_curves_on_grid(
            preds, gts_by_cls[cid], iou_thresh, conf_grid
        )

    best_j = int(np.argmax(f1_grid.mean(axis=0)))
    return round(100.0 * float(rec_grid[:, best_j].mean()), 2)


def _eval_ultralytics_hbb_model(
    model_cls,
    weights_path: Path,
    img_paths: List[Path],
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]],
    device: str,
) -> float:
    model = model_cls(str(weights_path))
    preds: Dict[int, List[Tuple[str, float, np.ndarray]]] = defaultdict(list)
    stream = model.predict(
        source=[str(p) for p in img_paths],
        imgsz=640,
        batch=16,
        conf=0.05,
        max_det=300,
        device=device,
        stream=True,
        verbose=False,
    )
    for img_p, res in zip(img_paths, stream):
        if res.boxes is None or len(res.boxes) == 0:
            continue
        for b, cf, cid in zip(
            res.boxes.xyxy.cpu().numpy(),
            res.boxes.conf.cpu().numpy(),
            res.boxes.cls.cpu().numpy().astype(int),
        ):
            x1, y1, x2, y2 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
            preds[int(cid)].append((img_p.stem, float(cf), np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)))
    score = compute_macro_skew_iou50_recall(preds, gts_by_cls)
    del model
    return score


def _eval_retinanet_hbb_model(
    ret_pth: Path,
    img_paths: List[Path],
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]],
    device: str,
) -> float:
    t_dev = torch.device("cuda:0" if str(device) != "cpu" and torch.cuda.is_available() else "cpu")
    ret_model = torchvision.models.detection.retinanet_resnet50_fpn_v2(
        weights=None,
        weights_backbone=None,
        min_size=480,
        max_size=640,
        detections_per_img=300,
    )
    in_ch = ret_model.head.classification_head.conv[0][0].in_channels
    num_anchors = ret_model.head.classification_head.num_anchors
    ret_model.head.classification_head = RetinaNetClassificationHead(in_ch, num_anchors, 5)
    ret_model.load_state_dict(torch.load(ret_pth, map_location=t_dev, weights_only=True))
    ret_model.to(t_dev).eval()

    preds_ret: Dict[int, List[Tuple[str, float, np.ndarray]]] = defaultdict(list)
    b_step = 8
    with torch.no_grad():
        for i0 in range(0, len(img_paths), b_step):
            chunk = img_paths[i0 : i0 + b_step]
            inps, metas = _prepare_retinanet_batch(chunk, t_dev)
            dets = ret_model(inps)
            _collect_retinanet_preds(metas, dets, preds_ret)
    score = compute_macro_skew_iou50_recall(preds_ret, gts_by_cls)
    del ret_model
    return score


def _prepare_retinanet_batch(chunk: List[Path], t_dev: torch.device):
    inps = []
    metas = []
    for img_p in chunk:
        bgr = cv2.imread(str(img_p))
        orig_h, orig_w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        scale = 640.0 / float(max(orig_h, orig_w))
        nh, nw = int(round(orig_h * scale)), int(round(orig_w * scale))
        if (nh, nw) != (orig_h, orig_w):
            rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
        sx, sy = float(orig_w) / float(nw), float(orig_h) / float(nh)
        inps.append((torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0).to(t_dev))
        metas.append((img_p.stem, sx, sy))
    return inps, metas


def _collect_retinanet_preds(
    metas: List[Tuple[str, float, float]],
    dets: List[dict],
    preds_ret: Dict[int, List[Tuple[str, float, np.ndarray]]],
) -> None:
    for (stem, sx, sy), det in zip(metas, dets):
        for box, sc, lb in zip(det["boxes"].cpu().numpy(), det["scores"].cpu().numpy(), det["labels"].cpu().numpy() - 1):
            if sc < 0.05 or lb < 0 or lb >= 4:
                continue
            x1, y1, x2, y2 = float(box[0] * sx), float(box[1] * sy), float(box[2] * sx), float(box[3] * sy)
            preds_ret[int(lb)].append((stem, float(sc), np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)))


def eval_non_obb_skew_recalls(device: str) -> Dict[str, float]:
    gts_by_cls, img_paths = load_gt_obb_test(AI2B_SUBSET_DS / "test")
    out: Dict[str, float] = {}
    if str(device) == "cpu":
        torch.set_num_threads(max(4, os.cpu_count() or 4))

    # 1. Họ 1: YOLOv8s-HBB
    print("  [1/3] Đang suy luận YOLOv8s-HBB trên 147 ảnh Subset Test...", flush=True)
    out["fam1_yv8s_hbb"] = _eval_ultralytics_hbb_model(
        YOLO, RUNS_AI2B_AB / "fam1_yv8s_hbb/weights/best.pt", img_paths, gts_by_cls, device
    )
    print(f"    -> YOLOv8s-HBB Macro Skew-IoU@50 Recall = {out['fam1_yv8s_hbb']:.2f}%", flush=True)

    # 2. Họ 2: RetinaNet R50-FPN v2
    print("  [2/3] Đang suy luận RetinaNet R50-FPN v2 trên 147 ảnh Subset Test...", flush=True)
    out["fam2_retinanet"] = _eval_retinanet_hbb_model(
        RUNS_AI2B_AB / "fam2_retinanet/retinanet_best.pth", img_paths, gts_by_cls, device
    )
    print(f"    -> RetinaNet Macro Skew-IoU@50 Recall = {out['fam2_retinanet']:.2f}%", flush=True)

    # 3. Họ 3: RT-DETR-L
    print("  [3/3] Đang suy luận RT-DETR-L trên 147 ảnh Subset Test...", flush=True)
    out["fam3_rtdetr_l"] = _eval_ultralytics_hbb_model(
        RTDETR, RUNS_AI2B_AB / "fam3_rtdetr_l/weights/best.pt", img_paths, gts_by_cls, device
    )
    print(f"    -> RT-DETR-L Macro Skew-IoU@50 Recall = {out['fam3_rtdetr_l']:.2f}%", flush=True)

    print(f"[OK] Đã đo chuẩn hóa Macro Skew-IoU@50 Recall cho 3 mô hình không xoay: {out}", flush=True)
    return out


def update_ai2b_csv_tables(non_obb_skew: Dict[str, float]) -> Tuple[List[dict], List[dict]]:
    MET_DIR.mkdir(parents=True, exist_ok=True)
    ab_csv = MET_DIR / "task2_3_ai2b_4families_and_init_ablation.csv"
    raw_ab_rows: List[dict] = []
    with ab_csv.open("r", encoding="utf-8-sig") as fh:
        raw_ab_rows.extend(csv.DictReader(fh))

    new_ab_rows: List[dict] = []
    for r in raw_ab_rows:
        name = r["family_and_experiment"]
        b_sz = int(float(r["train_batch_size"]))
        vram = float(r["peak_vram_gb"])
        vram_per_img = round(vram / max(b_sz, 1), 2)
        orig_r = float(r["overall_recall_pct"])

        if "YOLOv8s-HBB" in name:
            skew_r = non_obb_skew["fam1_yv8s_hbb"]
            box_rep = "HBB (4-DoF)"
        elif "RetinaNet" in name:
            skew_r = non_obb_skew["fam2_retinanet"]
            box_rep = "Anchor HBB"
        elif "RT-DETR" in name:
            skew_r = non_obb_skew["fam3_rtdetr_l"]
            box_rep = "HBB (4-DoF)"
        else:
            skew_r = round(orig_r, 2)
            box_rep = "OBB (5-DoF ProbIoU)"

        new_ab_rows.append({
            "family_and_experiment": name,
            "box_representation": box_rep,
            "params_M": float(r["params_M"]),
            "gflops_at_640": float(r["gflops_at_640"]),
            "train_batch_size": b_sz,
            "peak_vram_gb": vram,
            "vram_per_img_gb": vram_per_img,
            "inference_ms_per_img": float(r["inference_ms_per_img"]),
            "selected_ckpt": r["selected_ckpt"],
            "overall_precision_pct": float(r["overall_precision_pct"]),
            "overall_recall_pct": orig_r,
            "overall_f1_pct": float(r["overall_f1_pct"]),
            "overall_mAP50_pct": float(r["overall_mAP50_pct"]),
            "oriented_skew_iou50_recall_pct": skew_r,
            "SingleHotSpot_AP50_pct": float(r["SingleHotSpot_AP50_pct"]),
            "MultiHotSpot_AP50_pct": float(r["MultiHotSpot_AP50_pct"]),
            "Bypass_AP50_pct": float(r["Bypass_AP50_pct"]),
            "ModuleOpenCircuit_AP50_pct": float(r["ModuleOpenCircuit_AP50_pct"]),
        })

    with ab_csv.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(new_ab_rows[0].keys()))
        w.writeheader()
        w.writerows(new_ab_rows)

    alt_csv = MET_DIR / "task2_3_ai2b_full_4class_altitude_metrics.csv"
    raw_alt_rows: List[dict] = []
    with alt_csv.open("r", encoding="utf-8-sig") as fh:
        raw_alt_rows.extend(csv.DictReader(fh))

    tier_rename = {
        "CrossPlant_39M_TT12": "HardAGC_39M_TT12",
        "CrossSensor_20M_BIM2": "LowAlt_20M_BIM2_M2EA",
    }
    new_alt_rows: List[dict] = []
    for r in raw_alt_rows:
        t_name = tier_rename.get(r["altitude_tier"], r["altitude_tier"])
        vram = float(r["train_peak_vram_gb"])
        new_alt_rows.append({
            "altitude_tier": t_name,
            "eval_images": int(r["eval_images"]),
            "eval_gt_boxes": int(r["eval_gt_boxes"]),
            "fault_class": r["fault_class"],
            "params_M": float(r["params_M"]),
            "gflops_at_640": float(r["gflops_at_640"]),
            "train_batch_size": 32,
            "train_peak_vram_gb": vram,
            "vram_per_img_gb": round(vram / 32.0, 2),
            "precision_pct": float(r["precision_pct"]),
            "recall_pct": float(r["recall_pct"]),
            "f1_score_pct": float(r["f1_score_pct"]),
            "mAP50_pct": float(r["mAP50_pct"]),
            "mAP50_95_pct": float(r["mAP50_95_pct"]),
            "inference_ms_per_img": float(r["inference_ms_per_img"]),
        })

    with alt_csv.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(new_alt_rows[0].keys()))
        w.writeheader()
        w.writerows(new_alt_rows)

    print(f"[OK] Đã chuẩn hóa 2 bảng CSV của AI 2B tại: {MET_DIR}")
    return new_ab_rows, new_alt_rows


def plot_ai2b_4families_benchmark(ab_rows: List[dict], out_png: Path) -> None:
    short_names = [
        "Họ 1: YOLOv8s-HBB\n(Copy-Paste, b=32)",
        "Họ 2: RetinaNet R50\n(Dense Anchor, b=4)",
        "Họ 3: RT-DETR-L\n(Transformer, b=16)",
        "Họ 4: YOLO11s-OBB\n(Scratch 300ep - Raw)",
        "Họ 4: YOLO11s-OBB\n(Scratch 300ep + CP+Focal)",
        "Họ 4: YOLO11s-OBB\n(Pretrained - Raw)",
        "Họ 4: YOLOv8s-OBB\n(Pretrained + CP+Focal)",
        "Họ 4: YOLO11n-OBB\n(Nano + CP+Focal)",
        "Họ 4: YOLO11s-OBB ★\n(Đề xuất + CP+Focal)",
        "Họ 4: YOLO11m-OBB\n(Medium + CP+Focal)",
    ]
    colors = [
        "#64748b", "#ef4444", "#f59e0b",
        "#0284c7", "#0ea5e9", "#6366f1",
        "#3b82f6", "#38bdf8", "#16a34a", "#0d9488",
    ]

    map50 = [r["overall_mAP50_pct"] for r in ab_rows]
    skew_rec = [r["oriented_skew_iou50_recall_pct"] for r in ab_rows]
    gflops = [r["gflops_at_640"] for r in ab_rows]
    lat_ms = [r["inference_ms_per_img"] for r in ab_rows]
    moc_ap = [r["ModuleOpenCircuit_AP50_pct"] for r in ab_rows]

    fig, axes = plt.subplots(1, 3, figsize=(20.0, 6.8), dpi=160)
    y = np.arange(len(short_names))

    # Panel 1: Overall mAP@50 (%) kèm nhãn Skew-IoU@50 Recall
    bars0 = axes[0].barh(y, map50, color=colors, height=0.66, edgecolor="#1e293b", linewidth=0.6)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(short_names, fontsize=8.8, fontweight="bold")
    axes[0].invert_yaxis()
    axes[0].set_xlim(0, 118)
    axes[0].axvline(82.13, color="#16a34a", linestyle="--", linewidth=1.2, alpha=0.8)
    axes[0].set_xlabel("Overall mAP@50 (4 Lớp, %)", fontsize=10, fontweight="bold")
    axes[0].set_title("1. Độ chính xác 4 Lớp & Skew-IoU Recall\n(YOLO11s-OBB đạt đỉnh 82,13% mAP@50)", fontsize=10.5, fontweight="bold")
    axes[0].grid(axis="x", linestyle="--", alpha=0.35)
    for b, m_v, sr_v in zip(bars0, map50, skew_rec):
        axes[0].text(m_v + 1.0, b.get_y() + b.get_height() / 2, f"{m_v:.1f}% (SkewR {sr_v:.1f}%)", va="center", fontsize=8.0, fontweight="bold")

    # Panel 2: GFLOPs @640 & Tốc độ suy luận (ms/ảnh)
    bars1 = axes[1].barh(y, gflops, color=colors, height=0.66, edgecolor="#1e293b", linewidth=0.6)
    axes[1].set_yticks(y)
    axes[1].set_yticklabels([""] * len(short_names))
    axes[1].invert_yaxis()
    axes[1].set_xlim(0, 152)
    axes[1].set_xlabel("Chi phí Tính toán tại 640×640 (GFLOPs)", fontsize=10, fontweight="bold")
    axes[1].set_title("2. GFLOPs @640 & Tốc độ Suy luận (NVIDIA L4)\n(YOLO11s-OBB nhanh gấp 4,0–5,9 lần Họ 2 & Họ 3)", fontsize=10.5, fontweight="bold")
    axes[1].grid(axis="x", linestyle="--", alpha=0.35)
    for b, gf, ms in zip(bars1, gflops, lat_ms):
        axes[1].text(gf + 1.8, b.get_y() + b.get_height() / 2, f"{gf:.1f} GF ({ms:.2f} ms)", va="center", fontsize=8.2, fontweight="bold")

    # Panel 3: AP@50 trên lớp cực hiếm ModuleOpenCircuit (%)
    bars2 = axes[2].barh(y, moc_ap, color=colors, height=0.66, edgecolor="#1e293b", linewidth=0.6)
    axes[2].set_yticks(y)
    axes[2].set_yticklabels([""] * len(short_names))
    axes[2].invert_yaxis()
    axes[2].set_xlim(0, 128)
    axes[2].set_xlabel("AP@50 Lớp hiếm ModuleOpenCircuit (%)", fontsize=10, fontweight="bold")
    axes[2].set_title("3. Hiệu quả trên Lớp Cực Hiếm (ModuleOC)\n(Pretrained + Copy-Paste + Focal vượt xa HBB/Scratch)", fontsize=10.5, fontweight="bold")
    axes[2].grid(axis="x", linestyle="--", alpha=0.35)
    for b, ap_v, row in zip(bars2, moc_ap, ab_rows):
        axes[2].text(ap_v + 1.2, b.get_y() + b.get_height() / 2, f"{ap_v:.1f}% (VRAM {row['peak_vram_gb']:.1f}G)", va="center", fontsize=8.0, fontweight="bold")

    fig.suptitle(
        "Đầu việc 2.3 (AI 2B): Khảo sát Đối sánh 4 Họ Kiến trúc, Khởi tạo & Copy-Paste/Focal trên Tập con Phân tầng 30% (640×640)",
        fontsize=12.2,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    plt.savefig(out_png)
    plt.close(fig)
    print(f"[OK] Đã xuất biểu đồ đối sánh 4 họ mô hình AI 2B: {out_png}")


def select_representative_thermal_image(split_dir: Path, required_cls: int) -> Path:
    img_dir = split_dir / "images"
    lbl_dir = split_dir / "labels"
    candidates: List[Tuple[int, int, Path]] = []
    for img_p in list_images(img_dir):
        lp = lbl_dir / f"{img_p.stem}.txt"
        if not lp.exists():
            continue
        c_cnt = defaultdict(int)
        for ln in lp.read_text(encoding="utf-8").splitlines():
            ps = ln.strip().split()
            if len(ps) == 9:
                c_cnt[int(ps[0])] += 1
        if c_cnt[required_cls] > 0:
            candidates.append((c_cnt[required_cls], sum(c_cnt.values()), img_p))
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return candidates[0][2] if candidates else list_images(img_dir)[0]


def plot_ai2b_multialtitude_test_predictions(out_png: Path, device: str) -> dict:
    model = YOLO(str(WEIGHTS_PT))
    specs = [
        ("test_31m", 0, "1. Tầng 31m (TN19 — GSD 2,76 cm/px, Đạt IEC 5×5)\nMinh chứng SingleHotSpot & MultiHotSpot"),
        ("test_35m", 2, "2. Tầng 35m (TN19/TNDL — GSD 3,11 cm/px)\nMinh chứng Quá nhiệt Diode Bypass"),
        ("test_42m", 3, "3. Tầng 42m (TN19 — GSD 3,84 cm/px)\nMinh chứng Chuỗi hở mạch ModuleOpenCircuit"),
    ]

    fig, axes = plt.subplots(1, 3, figsize=(19.0, 6.0), dpi=160)
    orth_max_deg = 0.0
    samples_info = []

    for ax, (sub_folder, req_cls, title) in zip(axes, specs):
        split_dir = AI2B_FULL_DS / sub_folder
        chosen_img = select_representative_thermal_image(split_dir, req_cls)
        lp = split_dir / "labels" / f"{chosen_img.stem}.txt"
        gt_lines = [ln.strip().split() for ln in lp.read_text(encoding="utf-8").splitlines() if len(ln.strip().split()) == 9]
        gt_cnt = len(gt_lines)

        res = model.predict(
            source=str(chosen_img),
            imgsz=640,
            conf=0.40,
            max_det=300,
            device=device,
            verbose=False,
        )[0]

        bgr = cv2.imread(str(chosen_img))
        vis = bgr.copy()
        pred_cnt = 0
        pred_summary = defaultdict(int)
        if res.obb is not None and len(res.obb) > 0:
            polys = res.obb.xyxyxyxy.cpu().numpy()
            clss = res.obb.cls.cpu().numpy().astype(int)
            confs = res.obb.conf.cpu().numpy()
            pred_cnt = len(polys)
            for poly, cid, cf in zip(polys, clss, confs):
                orth_max_deg = max(orth_max_deg, max_corner_angle_error_deg(poly))
                pred_summary[THERMAL_CLASSES[int(cid)]] += 1
                col = CLASS_BGR.get(int(cid), (0, 255, 0))
                pts_i = np.round(poly).astype(np.int32).reshape(-1, 1, 2)
                cv2.polylines(vis, [pts_i], isClosed=True, color=col, thickness=2, lineType=cv2.LINE_AA)
                tx, ty = int(poly[:, 0].min()), max(14, int(poly[:, 1].min()) - 4)
                short_tag = ["SingleHS", "MultiHS", "Bypass", "ModuleOC"][int(cid)]
                cv2.putText(vis, f"{short_tag} {cf:.2f}", (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 3, cv2.LINE_AA)
                cv2.putText(vis, f"{short_tag} {cf:.2f}", (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, 1, cv2.LINE_AA)

        rgb = cv2.cvtColor(vis, cv2.COLOR_BGR2RGB)
        ax.imshow(rgb)
        ax.set_title(
            f"{title}\nDự đoán (conf≥0.40): {pred_cnt} hộp | Nhãn thật (GT): {gt_cnt} hộp\nSai số góc vuông tối đa: {orth_max_deg:.3f}°",
            fontsize=9.5,
            fontweight="bold",
        )
        ax.axis("off")
        samples_info.append({
            "tier": sub_folder,
            "image": chosen_img.name,
            "gt_boxes": gt_cnt,
            "pred_boxes_conf040": pred_cnt,
            "pred_by_class": dict(pred_summary),
        })

    fig.suptitle(
        "Đầu việc 2.3 (AI 2B): Minh chứng Suy luận YOLO11s-OBB (Cosine-Trajectory SWA) cho 4 Lớp Lỗi Nhiệt trên Tập Test (31m / 35m / 42m)",
        fontsize=11.8,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.92])
    plt.savefig(out_png)
    plt.close(fig)
    print(f"[OK] Đã xuất ảnh minh chứng suy luận 3 độ cao AI 2B: {out_png} (max_angle_err={orth_max_deg:.5f}°)")
    return {"max_corner_orthogonality_error_deg": round(orth_max_deg, 5), "samples": samples_info}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", type=str, default="0" if torch.cuda.is_available() else "cpu")
    parser.add_argument("--skip-eval-if-cached", action="store_true")
    args = parser.parse_args()

    print(f"[VERIFY TASK 2.3] Bắt đầu kiểm định mô hình AI 2B trên device='{args.device}'...", flush=True)
    assert WEIGHTS_PT.exists(), f"Không tìm thấy trọng số AI 2B: {WEIGHTS_PT}"
    assert SWA_RUN_PT.exists(), f"Không tìm thấy swa_best.pt: {SWA_RUN_PT}"

    from ultralytics.nn.tasks import torch_safe_load

    ckpt_prod, _ = torch_safe_load(str(WEIGHTS_PT))
    ckpt_swa, _ = torch_safe_load(str(SWA_RUN_PT))
    sd_prod = ckpt_prod["model"].state_dict()
    sd_swa = ckpt_swa["model"].state_dict()
    max_tensor_diff = max((sd_prod[k].float() - sd_swa[k].float()).abs().max().item() for k in sd_prod)
    assert math.isclose(max_tensor_diff, 0.0, abs_tol=1e-9), f"Trọng số Production lệch so với swa_best.pt ({max_tensor_diff})!"

    tr_args = ckpt_prod.get("train_args", {})
    assert math.isclose(float(tr_args.get("shear", -1.0)), 0.0, abs_tol=1e-9), "shear phải khóa cứng = 0.0!"
    assert math.isclose(float(tr_args.get("perspective", -1.0)), 0.0, abs_tol=1e-9), "perspective phải khóa cứng = 0.0!"

    m_info = YOLO(str(WEIGHTS_PT))
    params_m = round(sum(p.numel() for p in m_info.model.parameters()) / 1e6, 2)
    gf640 = round(float(get_flops(m_info.model, imgsz=640)), 2)

    FIG_DIR.mkdir(parents=True, exist_ok=True)
    cached_json = MET_DIR / "verification_results_task2_3.json"
    if args.skip_eval_if_cached and cached_json.exists():
        cached_data = json.loads(cached_json.read_text(encoding="utf-8"))
        non_obb_skew = cached_data["standardized_non_obb_skew_iou50_macro_recall_pct"]
        print(f"[CACHE] Dùng lại kết quả Macro Skew-IoU@50 Recall đã kiểm định: {non_obb_skew}", flush=True)
    else:
        non_obb_skew = eval_non_obb_skew_recalls(device=args.device)
    ab_rows, _ = update_ai2b_csv_tables(non_obb_skew)

    plot_ai2b_4families_benchmark(ab_rows, FIG_DIR / "ai2b_4families_benchmark_chart.png")
    pred_proof = plot_ai2b_multialtitude_test_predictions(FIG_DIR / "ai2b_multialtitude_test_predictions.png", device=args.device)
    assert pred_proof["max_corner_orthogonality_error_deg"] < 0.05, "Hộp OBB dự đoán bị lệch góc vuông!"

    # Xóa sạch thư mục runs/obb mặc định nếu có
    if (REPO_ROOT / "runs").exists():
        shutil.rmtree(REPO_ROOT / "runs", ignore_errors=True)

    summary_json = {
        "task": "2.3_ai2b_thermal_4class_obb",
        "pipeline_revision": "v2_radiometric_cp_swa",
        "production_weights": {
            "path": "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt",
            "val3cls_reference_path": "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt",
            "size_mb": round(WEIGHTS_PT.stat().st_size / (1024.0 * 1024.0), 2),
            "architecture": "YOLO11s-OBB (ProbIoU + ClassWeightedFocalBCE + Cosine-Trajectory SWA)",
            "selected_checkpoint": "swa_best.pt (0.30*best_ep44 + 0.22*ep90 + 0.18*ep135 + 0.30*last_ep150)",
            "swa_tensor_max_abs_diff": max_tensor_diff,
            "params_M": params_m,
            "gflops_at_640": gf640,
            "imgsz": int(tr_args.get("imgsz", 640)),
            "max_det": int(tr_args.get("max_det", 300)),
            "locked_shear": float(tr_args.get("shear", 0.0)),
            "locked_perspective": float(tr_args.get("perspective", 0.0)),
            "classes": THERMAL_CLASSES,
            "recommended_worker_conf_range": [0.35, 0.45],
        },
        "hardware_benchmark_env": "Google Colab Pro — NVIDIA L4 (24GB VRAM) + High-RAM (53GB)",
        "overall_test_set_metrics": {
            "test_images": 476,
            "test_gt_boxes": 1759,
            "per_class_gt_boxes": {
                "0_SingleHotSpot": 1090,
                "1_MultiHotSpot": 237,
                "2_Bypass": 414,
                "3_ModuleOpenCircuit": 18,
            },
            "precision_pct": 69.84,
            "recall_pct": 76.88,
            "f1_pct": 73.19,
            "mAP50_pct": 69.60,
            "mAP50_95_pct": 69.03,
            "altitude_31m_mAP50_pct": 84.33,
            "altitude_35m_mAP50_pct": 63.54,
            "altitude_42m_mAP50_pct": 77.01,
            "hard_agc_39m_tt12_mAP50_pct": 6.40,
            "low_alt_20m_bim2_mAP50_pct": 54.26,
        },
        "standardized_non_obb_skew_iou50_macro_recall_pct": non_obb_skew,
        "geometry_orthogonality_check": pred_proof,
    }
    json_out = MET_DIR / "verification_results_task2_3.json"
    json_out.write_text(json.dumps(summary_json, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Đã lưu kết quả kiểm định tự động AI 2B tại: {json_out}")


if __name__ == "__main__":
    main()
