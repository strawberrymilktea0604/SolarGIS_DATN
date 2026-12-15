#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Đầu việc 4.2B (Module 2 — Vá Lỗ hổng Phương pháp luận #1 & #2, KHÔNG cần train lại Full):
1. Trích xuất bảng đối sánh chọn kiến trúc trên tập `Valid` từ `results.csv` của các run ablation đã lưu
   cho cả AI 2A (`ai2a_ablation_4families`) và AI 2B (`ai2b_ablation_4families`).
2. Tách và chấm độc lập tập `Strict Untouched Test` (`Full Test \\ Subset30 Test`):
   - AI 2A: `244 - 73 = 171` ảnh chưa từng tham gia chọn kiến trúc.
   - AI 2B: `476 - 147 = 329` ảnh chưa từng tham gia chọn kiến trúc.
3. Tạo & chấm tập `Synthetic Val OBB` cho AI 2B (chỉ lấy nguồn cụm `ModuleOpenCircuit` từ `train` dán lên
   ảnh nền lành `valid`, 0% chạm `test`) nhằm kiểm chứng định lượng hiệu quả `Cosine-Trajectory SWA`
   (`swa_best.pt`) so với `val3cls_only` (`best.pt`) trên lớp hiếm thứ 4 trước khi mở khóa tập `Test`.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import random
import shutil
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
import pandas as pd
import torch
import torchvision
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
from torchvision.models.detection.retinanet import RetinaNetClassificationHead
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parents[3]

AI2A_RUNS = ROOT / "data/artifacts/training_runs/module2_week2/ai2a_ablation_4families"
AI2B_RUNS = ROOT / "data/artifacts/training_runs/module2_week2/ai2b_ablation_4families"

AI2A_FULL = ROOT / "data/artifacts/colab_module2_week2/ai2a_rgb_full"
AI2A_SUB = ROOT / "data/artifacts/colab_module2_week2/ai2a_rgb_subset30"
AI2B_FULL = ROOT / "data/artifacts/colab_module2_week2/ai2b_thermal_full_copypaste"
AI2B_SUB = ROOT / "data/artifacts/colab_module2_week2/ai2b_thermal_subset30"

AI2A_WEIGHTS = ROOT / "data/artifacts/weights/module2/ai2a_rgb_panel_yolo11s_obb_best.pt"
AI2B_WEIGHTS = ROOT / "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt"
AI2B_VAL3_WEIGHTS = ROOT / "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_val3cls_only.pt"

AI2A_METRICS_DIR = ROOT / "docs/report/task2_2_ai2a_rgb_panel/metrics"
AI2B_METRICS_DIR = ROOT / "docs/report/task2_3_ai2b_thermal_fault/metrics"

WORK_DIR = ROOT / "data/artifacts/eval_4_2b_methodology_patch"
YAML_NAMES_KEY = "names:"
COL_MAP50 = "metrics/mAP50(B)"


def _convert_obb_label_lines_to_hbb(lbl_p: Path) -> List[str]:
    if not lbl_p.exists():
        return []
    out_lines: List[str] = []
    for ln in lbl_p.read_text(encoding="utf-8").splitlines():
        parts = ln.strip().split()
        if len(parts) == 9:
            cid = int(parts[0])
            coords = [float(v) for v in parts[1:]]
            xs = coords[0::2]
            ys = coords[1::2]
            x1, x2 = max(0.0, min(xs)), min(1.0, max(xs))
            y1, y2 = max(0.0, min(ys)), min(1.0, max(ys))
            bw, bh = x2 - x1, y2 - y1
            if bw > 1e-4 and bh > 1e-4:
                xc, yc = (x1 + x2) * 0.5, (y1 + y2) * 0.5
                out_lines.append(f"{cid} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")
        elif len(parts) == 5:
            out_lines.append(ln.strip())
    return out_lines


def _obb_split_to_hbb_mirror(obb_split_dir: Path, dst_split_dir: Path, names: Dict[int, str]) -> Path:
    """Tạo bản sao nhãn HBB (5 cột) từ nhãn OBB (9 cột) để chấm công bằng cho Họ 1/2/3 trên tập Valid."""
    img_out = dst_split_dir / "images"
    lbl_out = dst_split_dir / "labels"
    if dst_split_dir.exists():
        shutil.rmtree(dst_split_dir)
    img_out.mkdir(parents=True, exist_ok=True)
    lbl_out.mkdir(parents=True, exist_ok=True)

    for img_p in sorted((obb_split_dir / "images").glob("*.*")):
        shutil.copy2(img_p, img_out / img_p.name)
        out_lines = _convert_obb_label_lines_to_hbb(obb_split_dir / "labels" / f"{img_p.stem}.txt")
        (lbl_out / f"{img_p.stem}.txt").write_text(
            "\n".join(out_lines) + ("\n" if out_lines else ""), encoding="utf-8"
        )

    yaml_lines = [
        f"path: {dst_split_dir.as_posix()}",
        "train: images",
        "val: images",
        "test: images",
        YAML_NAMES_KEY,
    ] + [f"  {k}: {v}" for k, v in names.items()]
    yaml_path = dst_split_dir / "data_hbb.yaml"
    yaml_path.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8")
    return yaml_path


def _write_obb_eval_yaml(obb_split_dir: Path, yaml_path: Path, names: Dict[int, str]) -> Path:
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    yaml_lines = [
        f"path: {obb_split_dir.as_posix()}",
        "train: images",
        "val: images",
        "test: images",
        YAML_NAMES_KEY,
    ] + [f"  {k}: {v}" for k, v in names.items()]
    yaml_path.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8")
    return yaml_path


def _polygon_skew_iou(poly1: np.ndarray, poly2: np.ndarray) -> float:
    """Tính Skew-IoU chính xác giữa 2 tứ giác lồi (4, 2) bằng cv2.intersectConvexConvex."""
    p1 = cv2.convexHull(poly1.astype(np.float32))
    p2 = cv2.convexHull(poly2.astype(np.float32))
    a1 = float(cv2.contourArea(p1))
    a2 = float(cv2.contourArea(p2))
    if a1 <= 1e-6 or a2 <= 1e-6:
        return 0.0
    inter, _ = cv2.intersectConvexConvex(p1, p2)
    union = a1 + a2 - float(inter)
    return float(inter) / union if union > 1e-6 else 0.0


def _load_gt_obb_and_hbb_preds(
    pred_boxes_by_stem: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]],
    gt_obb_split_dir: Path,
) -> Tuple[Dict[int, Dict[str, List[np.ndarray]]], Dict[int, List[Tuple[str, float, np.ndarray]]]]:
    img_dir = gt_obb_split_dir / "images"
    lbl_dir = gt_obb_split_dir / "labels"
    gts_by_cls: Dict[int, Dict[str, List[np.ndarray]]] = defaultdict(lambda: defaultdict(list))
    preds_by_cls: Dict[int, List[Tuple[str, float, np.ndarray]]] = defaultdict(list)

    for img_p in sorted(img_dir.glob("*.*")):
        im = cv2.imdecode(np.fromfile(str(img_p), dtype=np.uint8), cv2.IMREAD_COLOR)
        if im is None:
            continue
        h, w = im.shape[:2]
        _append_obb_gt_for_image(lbl_dir / f"{img_p.stem}.txt", img_p.stem, w, h, gts_by_cls)
        for p_cid, conf, (x1, y1, x2, y2) in pred_boxes_by_stem.get(img_p.stem, []):
            p_poly = np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)
            preds_by_cls[int(p_cid)].append((img_p.stem, float(conf), p_poly))
    return gts_by_cls, preds_by_cls


def _append_obb_gt_for_image(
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
        iou = _polygon_skew_iou(p_poly, g_poly)
        if iou > best_iou:
            best_iou = iou
            best_gi = gi
    return best_iou, best_gi


def _compute_skew_class_curves(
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
    gt_obb_split_dir: Path,
    iou_thresh: float = 0.50,
) -> float:
    """
    Đo Macro-Recall (%) tại ngưỡng F1 tối ưu toàn cục (đồng nhất quy ước m.box.mr của Ultralytics)
    khi đem hộp ngang HBB (x1, y1, x2, y2) so khớp Skew-IoU >= 0.50 với đa giác xoay 4 đỉnh OBB thật.
    """
    gts_by_cls, preds_by_cls = _load_gt_obb_and_hbb_preds(pred_boxes_by_stem, gt_obb_split_dir)

    active_classes = sorted(cid for cid, m in gts_by_cls.items() if sum(len(v) for v in m.values()) > 0)
    if not active_classes:
        return 0.0

    conf_grid = np.linspace(0.0, 1.0, 1000)
    rec_grid = np.zeros((len(active_classes), len(conf_grid)), dtype=np.float64)
    f1_grid = np.zeros((len(active_classes), len(conf_grid)), dtype=np.float64)

    for c_idx, cid in enumerate(active_classes):
        preds = sorted(preds_by_cls.get(cid, []), key=lambda x: x[1], reverse=True)
        rec_grid[c_idx], f1_grid[c_idx] = _compute_skew_class_curves(
            preds, gts_by_cls[cid], iou_thresh, conf_grid
        )

    best_j = int(np.argmax(f1_grid.mean(axis=0)))
    return round(100.0 * float(rec_grid[:, best_j].mean()), 2)


def collect_ultralytics_hbb_skew_recall(
    weights_path: Path,
    gt_obb_split_dir: Path,
    imgsz: int,
    max_det: int,
    device: str,
) -> float:
    """Chạy predict HBB/RT-DETR trên tập Valid OBB và đo Oriented Skew-IoU@50 Recall."""
    model = YOLO(str(weights_path))
    img_paths = sorted((gt_obb_split_dir / "images").glob("*.*"))
    pred_map: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]] = {}
    results = model.predict(
        source=[str(p) for p in img_paths],
        imgsz=imgsz,
        conf=0.05,
        max_det=max_det,
        device=device,
        stream=True,
        verbose=False,
    )
    for img_p, res in zip(img_paths, results):
        items: List[Tuple[int, float, Tuple[float, float, float, float]]] = []
        if res.boxes is not None and len(res.boxes) > 0:
            xyxy = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            clss = res.boxes.cls.cpu().numpy().astype(int)
            for b, cf, cid in zip(xyxy, confs, clss):
                items.append((int(cid), float(cf), (float(b[0]), float(b[1]), float(b[2]), float(b[3]))))
        pred_map[img_p.stem] = items
    return evaluate_hbb_predictions_against_gt_obb(pred_map, gt_obb_split_dir)


def _compute_single_class_voc_metrics(
    preds: List[tuple],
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
    ap = sum(
        float(prec_curve[rec_curve >= r_thr].max()) if (rec_curve >= r_thr).any() else 0.0
        for r_thr in np.linspace(0.0, 1.0, 101)
    ) / 101.0
    f1_curve = 2.0 * prec_curve * rec_curve / np.maximum(prec_curve + rec_curve, 1e-6)
    best_k = int(np.argmax(f1_curve))
    return round(ap * 100.0, 2), float(prec_curve[best_k]) * 100.0, float(rec_curve[best_k]) * 100.0


def _compute_voc_ap50_and_pr(
    preds_by_cls: Dict[int, List[tuple]],
    gts_by_cls: Dict[int, Dict[str, np.ndarray]],
    num_classes: int,
) -> tuple:
    """Tính Precision, Recall, F1 và mAP@50 chuẩn 101-point COCO cho TorchVision .pth."""
    aps: Dict[int, float] = {}
    precs: List[float] = []
    recs: List[float] = []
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
        ap50, p_best, r_best = _compute_single_class_voc_metrics(preds, gt_map, n_gt)
        aps[cid] = ap50
        precs.append(p_best)
        recs.append(r_best)

    mean_p = round(float(np.mean(precs)), 2) if precs else 0.0
    mean_r = round(float(np.mean(recs)), 2) if recs else 0.0
    mean_f1 = round((2.0 * mean_p * mean_r / (mean_p + mean_r)) if (mean_p + mean_r) > 1e-9 else 0.0, 2)
    mean_ap50 = round(float(np.mean(list(aps.values()))), 2) if aps else 0.0
    return mean_p, mean_r, mean_f1, mean_ap50, aps


def _build_torchvision_detector(
    arch_kind: str,
    num_classes_with_bg: int,
    imgsz: int,
    max_det: int,
):
    if arch_kind == "faster_rcnn":
        rcnn_extra = (
            {"rpn_pre_nms_top_n_test": 2000, "rpn_post_nms_top_n_test": 1500}
            if max_det > 500
            else {}
        )
        model = torchvision.models.detection.fasterrcnn_resnet50_fpn_v2(
            weights=None,
            weights_backbone=None,
            min_size=int(imgsz * 0.75),
            max_size=imgsz,
            box_detections_per_img=max_det,
            **rcnn_extra,
        )
        in_features = model.roi_heads.box_predictor.cls_score.in_features
        model.roi_heads.box_predictor = FastRCNNPredictor(in_features, num_classes_with_bg)
        return model

    model = torchvision.models.detection.retinanet_resnet50_fpn_v2(
        weights=None,
        weights_backbone=None,
        min_size=int(imgsz * 0.75),
        max_size=imgsz,
        detections_per_img=max_det,
    )
    in_ch = model.head.classification_head.conv[0][0].in_channels
    num_anchors = model.head.classification_head.num_anchors
    model.head.classification_head = RetinaNetClassificationHead(in_ch, num_anchors, num_classes_with_bg)
    return model


def _load_hbb_gt_boxes_for_image(
    lbl_p: Path,
    stem: str,
    nw: int,
    nh: int,
    gts_by_cls: Dict[int, Dict[str, np.ndarray]],
) -> None:
    if not lbl_p.exists():
        return
    gt_per_c: Dict[int, List[List[float]]] = {}
    for ln in lbl_p.read_text(encoding="utf-8").splitlines():
        parts = ln.strip().split()
        if len(parts) != 5:
            continue
        cid = int(parts[0])
        xc, yc, bw, bh = [float(v) for v in parts[1:]]
        x1, y1 = max(0.0, (xc - 0.5 * bw) * nw), max(0.0, (yc - 0.5 * bh) * nh)
        x2, y2 = min(float(nw), (xc + 0.5 * bw) * nw), min(float(nh), (yc + 0.5 * bh) * nh)
        if (x2 - x1) > 1.0 and (y2 - y1) > 1.0:
            gt_per_c.setdefault(cid, []).append([x1, y1, x2, y2])
    for cid, blist in gt_per_c.items():
        gts_by_cls[cid][stem] = np.asarray(blist, dtype=np.float32)


def _collect_torchvision_image_preds(
    out: dict,
    stem: str,
    orig_w: int,
    orig_h: int,
    nw: int,
    nh: int,
    num_classes: int,
    preds_by_cls: Dict[int, List[tuple]],
) -> List[Tuple[int, float, Tuple[float, float, float, float]]]:
    boxes = out["boxes"].cpu().numpy()
    scores = out["scores"].cpu().numpy()
    labels = out["labels"].cpu().numpy()
    inv_sx = float(orig_w) / max(float(nw), 1.0)
    inv_sy = float(orig_h) / max(float(nh), 1.0)
    orig_items: List[Tuple[int, float, Tuple[float, float, float, float]]] = []
    for box, sc, lb in zip(boxes, scores, labels):
        if float(sc) < 0.05:
            continue
        cid = int(lb) - 1
        if 0 <= cid < num_classes:
            preds_by_cls[cid].append((stem, float(sc), box))
            orig_items.append(
                (
                    cid,
                    float(sc),
                    (
                        float(box[0]) * inv_sx,
                        float(box[1]) * inv_sy,
                        float(box[2]) * inv_sx,
                        float(box[3]) * inv_sy,
                    ),
                )
            )
    return orig_items


def eval_torchvision_pth_on_split(
    ckpt_path: Path,
    arch_kind: str,
    hbb_split_dir: Path,
    num_classes: int,
    imgsz: int,
    max_det: int,
    device_str: str,
) -> Dict[str, Any]:
    """Chấm trực tiếp checkpoint TorchVision (.pth) trên tập Valid HBB (không cần tải weights ngoài)."""
    device = torch.device("cuda:0" if (device_str != "cpu" and torch.cuda.is_available()) else "cpu")
    model = _build_torchvision_detector(arch_kind, num_classes + 1, imgsz, max_det)
    state = torch.load(ckpt_path, map_location=device, weights_only=True)
    model.load_state_dict(state)
    model.to(device)
    model.eval()

    preds_by_cls: Dict[int, List[tuple]] = {c: [] for c in range(num_classes)}
    gts_by_cls: Dict[int, Dict[str, np.ndarray]] = {c: {} for c in range(num_classes)}
    pred_orig_by_stem: Dict[str, List[Tuple[int, float, Tuple[float, float, float, float]]]] = {}
    img_paths = sorted((hbb_split_dir / "images").glob("*.*"))
    lbl_dir = hbb_split_dir / "labels"

    with torch.no_grad():
        for img_p in img_paths:
            bgr = cv2.imdecode(np.fromfile(str(img_p), dtype=np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                continue
            orig_h, orig_w = bgr.shape[:2]
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            scale = float(imgsz) / float(max(orig_h, orig_w))
            nh, nw = int(round(orig_h * scale)), int(round(orig_w * scale))
            if (nh, nw) != (orig_h, orig_w):
                rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
            tensor = (torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0).to(device)

            _load_hbb_gt_boxes_for_image(lbl_dir / f"{img_p.stem}.txt", img_p.stem, nw, nh, gts_by_cls)
            out = model([tensor])[0]
            pred_orig_by_stem[img_p.stem] = _collect_torchvision_image_preds(
                out, img_p.stem, orig_w, orig_h, nw, nh, num_classes, preds_by_cls
            )

    p, r, f1, map50, per_cls = _compute_voc_ap50_and_pr(preds_by_cls, gts_by_cls, num_classes)
    return {
        "precision_pct": p,
        "recall_pct": r,
        "f1_pct": f1,
        "mAP50_pct": map50,
        "per_class_ap50_pct": per_cls,
        "pred_orig_by_stem": pred_orig_by_stem,
    }


def _eval_torchvision_ablation_run(
    run_path: Path,
    task_label: str,
    hbb_val_dir: Path,
    hbb_syn_dir: Path | None,
    valid_obb_dir: Path,
    num_classes: int,
    imgsz: int,
    max_det: int,
    device: str,
) -> Dict[str, Any] | None:
    rname = run_path.name
    arch_kind = "faster_rcnn" if "faster_rcnn" in rname else "retinanet"
    ckpt_p = run_path / f"{arch_kind}_best.pth"
    if not ckpt_p.exists():
        return None
    print(f"  [Valid Eval] {task_label} | {rname} ({ckpt_p.name})...", flush=True)
    m_val = eval_torchvision_pth_on_split(
        ckpt_p, arch_kind, hbb_val_dir, num_classes, imgsz, max_det, device
    )
    skew_rec = evaluate_hbb_predictions_against_gt_obb(
        m_val["pred_orig_by_stem"], valid_obb_dir
    )
    row: Dict[str, Any] = {
        "run_name": rname,
        "box_format": "HBB_4DoF",
        "evaluated_ckpt": ckpt_p.name,
        "source": "torchvision_direct_valid_eval",
        "best_val_epoch": 20,
        "val_precision_pct": m_val["precision_pct"],
        "val_recall_pct": m_val["recall_pct"],
        "val_f1_pct": m_val["f1_pct"],
        "val_mAP50_pct": m_val["mAP50_pct"],
        "val_mAP50_95_pct": None,
        "val_oriented_skew_iou50_recall_pct": skew_rec,
    }
    if hbb_syn_dir is not None:
        m_syn = eval_torchvision_pth_on_split(
            ckpt_p, arch_kind, hbb_syn_dir, num_classes, imgsz, max_det, device
        )
        syn_oc = float(m_syn["per_class_ap50_pct"].get(3, m_syn["mAP50_pct"]))
        row["syn_val_oc_ap50_pct"] = round(syn_oc, 2)
        row["val_4cls_composite_mAP50_pct"] = round((3.0 * m_val["mAP50_pct"] + syn_oc) / 4.0, 2)
    return row


def _build_ultralytics_direct_valid_row(
    rname: str,
    is_hbb_ultralytics: bool,
    eval_pt: Path,
    best_epoch: int,
    task_label: str,
    valid_obb_dir: Path,
    val_yaml: Path,
    syn_yaml: Path | None,
    names: Dict[int, str],
    imgsz: int,
    max_det: int,
    device: str,
) -> Dict[str, Any]:
    print(f"  [Valid+SynVal Eval] {task_label} | {rname} ({eval_pt.name})...", flush=True)
    m_val = eval_yolo_obb(eval_pt, val_yaml, imgsz=imgsz, max_det=max_det, batch=8, device=device, names=names)
    m_syn = eval_yolo_obb(eval_pt, syn_yaml, imgsz=imgsz, max_det=max_det, batch=8, device=device, names=names)
    syn_oc = float(m_syn.get("per_class_ap50_pct", {}).get("3_ModuleOpenCircuit", m_syn["mAP50_pct"]))
    skew_rec = (
        collect_ultralytics_hbb_skew_recall(eval_pt, valid_obb_dir, imgsz, max_det, device)
        if is_hbb_ultralytics
        else m_val["recall_pct"]
    )
    return {
        "run_name": rname,
        "box_format": "HBB_4DoF" if is_hbb_ultralytics else "OBB_5DoF",
        "evaluated_ckpt": eval_pt.name,
        "source": "ultralytics_direct_valid_and_synval_eval",
        "best_val_epoch": best_epoch,
        "val_precision_pct": m_val["precision_pct"],
        "val_recall_pct": m_val["recall_pct"],
        "val_f1_pct": m_val["f1_pct"],
        "val_mAP50_pct": m_val["mAP50_pct"],
        "val_mAP50_95_pct": m_val["mAP50_95_pct"],
        "val_oriented_skew_iou50_recall_pct": skew_rec,
        "syn_val_oc_ap50_pct": round(syn_oc, 2),
        "val_4cls_composite_mAP50_pct": round((3.0 * m_val["mAP50_pct"] + syn_oc) / 4.0, 2),
    }


def _eval_ultralytics_ablation_run(
    run_path: Path,
    res_csv: Path,
    task_label: str,
    valid_obb_dir: Path,
    hbb_val_yaml: Path,
    obb_val_yaml: Path,
    hbb_syn_yaml: Path | None,
    obb_syn_yaml: Path | None,
    syn_val_obb_dir: Path | None,
    names: Dict[int, str],
    imgsz: int,
    max_det: int,
    device: str,
) -> Dict[str, Any] | None:
    rname = run_path.name
    is_hbb_ultralytics = ("_hbb" in rname) or ("rtdetr" in rname)
    df = pd.read_csv(res_csv)
    df.columns = [c.strip() for c in df.columns]
    if COL_MAP50 not in df.columns:
        return None
    fitness = 0.1 * df[COL_MAP50] + 0.9 * df["metrics/mAP50-95(B)"]
    r = df.loc[int(fitness.idxmax())]

    swa_pt = run_path / "weights" / "swa_best.pt"
    best_pt = run_path / "weights" / "best.pt"
    eval_pt = swa_pt if (syn_val_obb_dir is not None and swa_pt.exists()) else best_pt

    if syn_val_obb_dir is not None and eval_pt.exists():
        # Với AI 2B: chấm trực tiếp checkpoint triển khai (swa_best.pt / best.pt) trên cả Valid 3 lớp & Synthetic Val lớp 4
        val_yaml = hbb_val_yaml if is_hbb_ultralytics else obb_val_yaml
        syn_yaml = hbb_syn_yaml if is_hbb_ultralytics else obb_syn_yaml
        return _build_ultralytics_direct_valid_row(
            rname,
            is_hbb_ultralytics,
            eval_pt,
            int(r["epoch"]),
            task_label,
            valid_obb_dir,
            val_yaml,
            syn_yaml,
            names,
            imgsz,
            max_det,
            device,
        )

    p = float(r["metrics/precision(B)"]) * 100.0
    rec = float(r["metrics/recall(B)"]) * 100.0
    f1 = (2.0 * p * rec / (p + rec)) if (p + rec) > 1e-9 else 0.0
    skew_rec = (
        collect_ultralytics_hbb_skew_recall(best_pt, valid_obb_dir, imgsz, max_det, device)
        if (is_hbb_ultralytics and best_pt.exists())
        else round(rec, 2)
    )
    return {
        "run_name": rname,
        "box_format": "HBB_4DoF" if is_hbb_ultralytics else "OBB_5DoF",
        "evaluated_ckpt": best_pt.name,
        "source": "ultralytics_valid_results_csv",
        "best_val_epoch": int(r["epoch"]),
        "val_precision_pct": round(p, 2),
        "val_recall_pct": round(rec, 2),
        "val_f1_pct": round(f1, 2),
        "val_mAP50_pct": round(float(r[COL_MAP50]) * 100.0, 2),
        "val_mAP50_95_pct": round(float(r["metrics/mAP50-95(B)"]) * 100.0, 2),
        "val_oriented_skew_iou50_recall_pct": skew_rec,
    }


def extract_valid_ablation_table(
    runs_dir: Path,
    out_csv: Path,
    task_label: str,
    valid_obb_dir: Path,
    names: Dict[int, str],
    imgsz: int,
    max_det: int,
    device: str,
    syn_val_obb_dir: Path | None = None,
) -> pd.DataFrame:
    """
    Xuất bảng đối sánh chọn kiến trúc 100% trên tập `Valid` (gồm cả TorchVision `.pth`).
    Với AI 2B (có `syn_val_obb_dir`), chấm trực tiếp checkpoint triển khai (`swa_best.pt` nếu có,
    ngược lại `best.pt` / `retinanet_best.pth`) trên cả `Valid 3 lớp` và `Synthetic Val OBB lớp 4`
    để tính `val_4cls_composite_mAP50_pct` nhất quán không chạm `Test`.
    """
    hbb_val_dir = WORK_DIR / f"{task_label.lower().replace(' ', '_')}_valid_hbb"
    hbb_val_yaml = _obb_split_to_hbb_mirror(valid_obb_dir, hbb_val_dir, names)
    obb_val_yaml = _write_obb_eval_yaml(
        valid_obb_dir, WORK_DIR / f"{task_label.lower().replace(' ', '_')}_valid_obb.yaml", names
    )

    hbb_syn_dir = None
    hbb_syn_yaml = None
    obb_syn_yaml = None
    if syn_val_obb_dir is not None and (syn_val_obb_dir / "images").exists():
        hbb_syn_dir = WORK_DIR / f"{task_label.lower().replace(' ', '_')}_synval_hbb"
        hbb_syn_yaml = _obb_split_to_hbb_mirror(syn_val_obb_dir, hbb_syn_dir, names)
        obb_syn_yaml = _write_obb_eval_yaml(
            syn_val_obb_dir, WORK_DIR / f"{task_label.lower().replace(' ', '_')}_synval_obb.yaml", names
        )

    rows: List[Dict[str, Any]] = []
    for run_path in sorted(runs_dir.iterdir()):
        if not run_path.is_dir():
            continue
        res_csv = run_path / "results.csv"
        if not res_csv.exists():
            row = _eval_torchvision_ablation_run(
                run_path, task_label, hbb_val_dir, hbb_syn_dir, valid_obb_dir, len(names), imgsz, max_det, device
            )
        else:
            row = _eval_ultralytics_ablation_run(
                run_path,
                res_csv,
                task_label,
                valid_obb_dir,
                hbb_val_yaml,
                obb_val_yaml,
                hbb_syn_yaml,
                obb_syn_yaml,
                syn_val_obb_dir,
                names,
                imgsz,
                max_det,
                device,
            )
        if row is not None:
            rows.append(row)

    out_df = pd.DataFrame(rows)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_csv, index=False)
    print(f"[OK] {task_label} Valid selection audit -> {out_csv} ({len(out_df)} runs)")
    return out_df


def build_strict_test_dataset(full_dir: Path, sub_dir: Path, dst_dir: Path, names: Dict[int, str]) -> Dict[str, Any]:
    """Tạo thư mục tập `Strict Untouched Test` = Full Test \\ Subset30 Test."""
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    img_out = dst_dir / "test" / "images"
    lbl_out = dst_dir / "test" / "labels"
    img_out.mkdir(parents=True, exist_ok=True)
    lbl_out.mkdir(parents=True, exist_ok=True)

    full_imgs = sorted((full_dir / "test" / "images").glob("*.*"))
    sub_names = {p.name for p in (sub_dir / "test" / "images").glob("*.*")}
    strict_imgs = [p for p in full_imgs if p.name not in sub_names]

    total_boxes = 0
    per_class: Dict[int, int] = dict.fromkeys(names, 0)
    for img_p in strict_imgs:
        shutil.copy2(img_p, img_out / img_p.name)
        lbl_p = full_dir / "test" / "labels" / f"{img_p.stem}.txt"
        dst_lbl = lbl_out / f"{img_p.stem}.txt"
        if lbl_p.exists():
            shutil.copy2(lbl_p, dst_lbl)
            for ln in lbl_p.read_text(encoding="utf-8").splitlines():
                parts = ln.strip().split()
                if len(parts) >= 9:
                    cid = int(parts[0])
                    per_class[cid] = per_class.get(cid, 0) + 1
                    total_boxes += 1
        else:
            dst_lbl.write_text("", encoding="utf-8")

    yaml_lines = [
        f"path: {dst_dir.as_posix()}",
        "train: test/images",
        "val: test/images",
        "test: test/images",
        YAML_NAMES_KEY,
    ]
    for k, v in names.items():
        yaml_lines.append(f"  {k}: {v}")
    yaml_path = dst_dir / "strict_test.yaml"
    yaml_path.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8")

    return {
        "yaml_path": yaml_path,
        "full_test_images": len(full_imgs),
        "subset_test_images": len(sub_names),
        "strict_untouched_images": len(strict_imgs),
        "strict_untouched_gt_boxes": total_boxes,
        "per_class_gt_boxes": {f"{k}_{names[k]}": per_class.get(k, 0) for k in names},
    }


def eval_yolo_obb(
    weights_path: Path,
    yaml_path: Path,
    imgsz: int,
    max_det: int,
    batch: int,
    device: str,
    names: Dict[int, str],
) -> Dict[str, Any]:
    from ultralytics.utils import ops as ul_ops

    orig_nms = ul_ops.non_max_suppression
    if str(device).lower() == "cpu":
        def _cpu_safe_nms(*nms_args, **nms_kwargs):
            nms_kwargs["max_time_img"] = max(float(nms_kwargs.get("max_time_img", 0.05)), 10.0)
            return orig_nms(*nms_args, **nms_kwargs)

        ul_ops.non_max_suppression = _cpu_safe_nms

    try:
        model = YOLO(str(weights_path))
        m = model.val(
            data=str(yaml_path),
            split="test",
            imgsz=imgsz,
            batch=batch,
            max_det=max_det,
            device=device,
            workers=0,
            plots=False,
            verbose=False,
        )
    finally:
        ul_ops.non_max_suppression = orig_nms
    p = float(m.box.mp) * 100.0
    r = float(m.box.mr) * 100.0
    f1 = (2.0 * p * r / (p + r)) if (p + r) > 1e-9 else 0.0
    res: Dict[str, Any] = {
        "precision_pct": round(p, 2),
        "recall_pct": round(r, 2),
        "f1_pct": round(f1, 2),
        "mAP50_pct": round(float(m.box.map50) * 100.0, 2),
        "mAP50_95_pct": round(float(m.box.map) * 100.0, 2),
    }
    if len(names) > 1 and hasattr(m.box, "ap50") and m.box.ap50 is not None:
        ap_idx = list(getattr(m.box, "ap_class_index", []))
        per_cls_ap50: Dict[str, float] = {}
        for i, cid in enumerate(ap_idx):
            cname = names.get(int(cid), str(cid))
            per_cls_ap50[f"{int(cid)}_{cname}"] = round(float(m.box.ap50[i]) * 100.0, 2)
        res["per_class_ap50_pct"] = per_cls_ap50
    return res


def _collect_oc_donors_from_train() -> List[Dict[str, Any]]:
    donors: List[Dict[str, Any]] = []
    train_lbl_dir = AI2B_FULL / "train" / "labels"
    train_img_dir = AI2B_FULL / "train" / "images"
    for lp in sorted(train_lbl_dir.glob("*.txt")):
        if any(tok in lp.stem for tok in ("_cpaug", "_agcaug", "_cp_", "_agc_")):
            continue
        lines = [ln.strip() for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()]
        oc_boxes = [
            [float(v) for v in parts[1:]]
            for ln in lines
            if len(parts := ln.split()) == 9 and int(parts[0]) == 3
        ]
        if not oc_boxes:
            continue
        img_p = next(
            (train_img_dir / f"{lp.stem}{ext}" for ext in (".jpg", ".JPG", ".png") if (train_img_dir / f"{lp.stem}{ext}").exists()),
            None,
        )
        if img_p is not None:
            donors.append({"img_path": img_p, "oc_boxes": oc_boxes})
    return donors


def _collect_healthy_valid_images() -> List[Path]:
    val_img_dir = AI2B_FULL / "valid" / "images"
    val_lbl_dir = AI2B_FULL / "valid" / "labels"
    healthy_vals: List[Path] = []
    for ip in sorted(val_img_dir.glob("*.*")):
        lp = val_lbl_dir / f"{ip.stem}.txt"
        txt = lp.read_text(encoding="utf-8").strip() if lp.exists() else ""
        if not txt:
            healthy_vals.append(ip)
    return healthy_vals


def _paste_oc_donor_onto_valid_bg(
    idx: int,
    bg_path: Path,
    donor: Dict[str, Any],
    rng: random.Random,
    img_out: Path,
    lbl_out: Path,
) -> int:
    bg = cv2.imdecode(np.fromfile(str(bg_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    if bg is None:
        return 0
    bh, bw = bg.shape[:2]
    src = cv2.imdecode(np.fromfile(str(donor["img_path"]), dtype=np.uint8), cv2.IMREAD_COLOR)
    if src is None:
        return 0
    sh, sw = src.shape[:2]

    all_pts = []
    for coords in donor["oc_boxes"]:
        pts = np.array(coords, dtype=np.float32).reshape(4, 2)
        pts[:, 0] *= sw
        pts[:, 1] *= sh
        all_pts.append(pts)
    stacked = np.vstack(all_pts)
    pad = 10
    x0 = max(0, int(np.floor(stacked[:, 0].min())) - pad)
    y0 = max(0, int(np.floor(stacked[:, 1].min())) - pad)
    x1 = min(sw, int(np.ceil(stacked[:, 0].max())) + pad)
    y1 = min(sh, int(np.ceil(stacked[:, 1].max())) + pad)
    pw, ph = x1 - x0, y1 - y0
    if pw < 16 or ph < 16 or pw >= bw - 20 or ph >= bh - 20:
        return 0

    patch = src[y0:y1, x0:x1].copy()
    tx = rng.randint(10, bw - pw - 10)
    ty = rng.randint(10, bh - ph - 10)

    # Căn chỉnh độ chói nền ΔY nhẹ trên kênh Y (YCrCb) để hòa vào dải nhiệt khung ảnh valid
    patch_y = cv2.cvtColor(patch, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    bg_roi_y = cv2.cvtColor(bg[ty : ty + ph, tx : tx + pw], cv2.COLOR_BGR2YCrCb).astype(np.float32)
    dy = float(np.median(bg_roi_y[:, :, 0]) - np.median(patch_y[:, :, 0])) * 0.35
    patch_y[:, :, 0] = np.clip(patch_y[:, :, 0] + dy, 0, 255)
    patch_adj = cv2.cvtColor(patch_y.astype(np.uint8), cv2.COLOR_YCrCb2BGR)

    # Feather alpha viền 6px tránh đường cắt cứng
    mask = np.ones((ph, pw), dtype=np.float32)
    border = min(6, pw // 6, ph // 6)
    if border >= 2:
        mask = cv2.copyMakeBorder(
            np.ones((ph - 2 * border, pw - 2 * border), dtype=np.float32),
            border, border, border, border, cv2.BORDER_CONSTANT, value=0.0,
        )
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=border / 2.0)
    mask3 = mask[:, :, None]
    roi = bg[ty : ty + ph, tx : tx + pw].astype(np.float32)
    bg[ty : ty + ph, tx : tx + pw] = (patch_adj.astype(np.float32) * mask3 + roi * (1.0 - mask3)).astype(np.uint8)

    out_lines = []
    for pts in all_pts:
        shifted = pts.copy()
        shifted[:, 0] = np.clip((shifted[:, 0] - x0 + tx) / bw, 0.0, 1.0)
        shifted[:, 1] = np.clip((shifted[:, 1] - y0 + ty) / bh, 0.0, 1.0)
        coord_str = " ".join(f"{shifted[k, 0]:.6f} {shifted[k, 1]:.6f}" for k in range(4))
        out_lines.append(f"3 {coord_str}")

    stem = f"synval_oc_{idx:03d}_{bg_path.stem}"
    cv2.imencode(".jpg", bg, [int(cv2.IMWRITE_JPEG_QUALITY), 95])[1].tofile(str(img_out / f"{stem}.jpg"))
    (lbl_out / f"{stem}.txt").write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return len(out_lines)


def build_synthetic_val_obb_ai2b(dst_dir: Path, n_samples: int = 36, seed: int = 42) -> Dict[str, Any]:
    """
    Vá Lỗ hổng #2: Tạo tập `Synthetic Val OBB` cho AI 2B hoàn toàn không chạm `Test`:
    - Lấy mẫu cắt cụm `ModuleOpenCircuit` (class 3) từ ảnh gốc trong `train` (không lấy ảnh `*_cp_*`).
    - Dán có căn chỉnh độ chói nền (ΔY luminance matching) lên các ảnh nền lành (`CoA 1`, không có nhãn) của `valid`.
    """
    rng = random.Random(seed)
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    img_out = dst_dir / "test" / "images"
    lbl_out = dst_dir / "test" / "labels"
    img_out.mkdir(parents=True, exist_ok=True)
    lbl_out.mkdir(parents=True, exist_ok=True)

    donors = _collect_oc_donors_from_train()
    healthy_vals = _collect_healthy_valid_images()
    chosen_vals = rng.sample(healthy_vals, min(n_samples, len(healthy_vals)))
    total_pasted_boxes = 0

    for idx, bg_path in enumerate(chosen_vals):
        donor = donors[idx % len(donors)]
        total_pasted_boxes += _paste_oc_donor_onto_valid_bg(idx, bg_path, donor, rng, img_out, lbl_out)

    names = {0: "SingleHotSpot", 1: "MultiHotSpot", 2: "Bypass", 3: "ModuleOpenCircuit"}
    yaml_lines = [
        f"path: {dst_dir.as_posix()}",
        "train: test/images",
        "val: test/images",
        "test: test/images",
        YAML_NAMES_KEY,
    ] + [f"  {k}: {v}" for k, v in names.items()]
    yaml_path = dst_dir / "synthetic_val_obb.yaml"
    yaml_path.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8")

    return {
        "yaml_path": yaml_path,
        "donor_train_images": len(donors),
        "healthy_valid_candidates": len(healthy_vals),
        "synthetic_val_images": len(list(img_out.glob("*.jpg"))),
        "synthetic_val_module_oc_boxes": total_pasted_boxes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Đầu việc 4.2B: Vá Lỗ hổng #1 & #2 cho AI 2A & AI 2B")
    parser.add_argument("--device", type=str, default="0" if torch.cuda.is_available() else "cpu")
    parser.add_argument("--skip-strict-test", action="store_true")
    parser.add_argument("--skip-ai2a-valid", action="store_true")
    parser.add_argument("--skip-ai2b-strict", action="store_true")
    parser.add_argument("--skip-synthetic-val", action="store_true")
    args = parser.parse_args()

    print(f"=== Chạy Đầu việc 4.2B trên device='{args.device}' ===")

    # 1. Đảm bảo có tập Synthetic Val OBB (không chạm Test) trước khi chấm bảng Valid 4 lớp AI 2B
    names_2a = {0: "solar_panel"}
    names_2b = {0: "SingleHotSpot", 1: "MultiHotSpot", 2: "Bypass", 3: "ModuleOpenCircuit"}
    syn_val_dir = WORK_DIR / "ai2b_synthetic_val_obb"
    if not (syn_val_dir / "test" / "images").exists():
        build_synthetic_val_obb_ai2b(syn_val_dir, n_samples=36, seed=42)

    # 2. Xuất bảng chọn kiến trúc 100% trên tập Valid (bao gồm TorchVision .pth, Oriented Skew-IoU@50 & SWA 4 lớp)
    if not args.skip_ai2a_valid:
        extract_valid_ablation_table(
            AI2A_RUNS,
            AI2A_METRICS_DIR / "task2_2_ai2a_valid_selection_audit.csv",
            "AI 2A",
            valid_obb_dir=AI2A_SUB / "valid",
            names=names_2a,
            imgsz=1024,
            max_det=1000,
            device=args.device,
            syn_val_obb_dir=None,
        )
    extract_valid_ablation_table(
        AI2B_RUNS,
        AI2B_METRICS_DIR / "task2_3_ai2b_valid_selection_audit.csv",
        "AI 2B",
        valid_obb_dir=AI2B_SUB / "valid",
        names=names_2b,
        imgsz=640,
        max_det=300,
        device=args.device,
        syn_val_obb_dir=syn_val_dir / "test",
    )

    # 2. Chấm Strict Untouched Test (Full Test \ Subset30 Test)
    if not args.skip_strict_test:
        names_2a = {0: "solar_panel"}
        meta_2a = build_strict_test_dataset(AI2A_FULL, AI2A_SUB, WORK_DIR / "ai2a_strict_test", names_2a)
        print(f"[AI 2A] Đang chấm Strict Untouched Test ({meta_2a['strict_untouched_images']} ảnh, {meta_2a['strict_untouched_gt_boxes']} hộp)...")
        m2a = eval_yolo_obb(AI2A_WEIGHTS, meta_2a["yaml_path"], imgsz=1024, max_det=1000, batch=4, device=args.device, names=names_2a)
        out_2a = {
            "task": "4.2B_ai2a_strict_untouched_test",
            "weights": str(AI2A_WEIGHTS.relative_to(ROOT).as_posix()),
            "full_test_images": meta_2a["full_test_images"],
            "subset_test_images": meta_2a["subset_test_images"],
            "strict_untouched_images": meta_2a["strict_untouched_images"],
            "strict_untouched_gt_boxes": meta_2a["strict_untouched_gt_boxes"],
            "metrics": m2a,
        }
        p2a = AI2A_METRICS_DIR / "task2_2_ai2a_strict_untouched_test.json"
        p2a.write_text(json.dumps(out_2a, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[OK] AI 2A Strict Untouched Test -> {p2a} | {m2a}")

        if not args.skip_ai2b_strict:
            names_2b = {0: "SingleHotSpot", 1: "MultiHotSpot", 2: "Bypass", 3: "ModuleOpenCircuit"}
            meta_2b = build_strict_test_dataset(AI2B_FULL, AI2B_SUB, WORK_DIR / "ai2b_strict_test", names_2b)
            print(f"[AI 2B] Đang chấm Strict Untouched Test ({meta_2b['strict_untouched_images']} ảnh, {meta_2b['strict_untouched_gt_boxes']} hộp)...")
            m2b = eval_yolo_obb(AI2B_WEIGHTS, meta_2b["yaml_path"], imgsz=640, max_det=300, batch=8, device=args.device, names=names_2b)
            out_2b = {
                "task": "4.2B_ai2b_strict_untouched_test",
                "weights": str(AI2B_WEIGHTS.relative_to(ROOT).as_posix()),
                "full_test_images": meta_2b["full_test_images"],
                "subset_test_images": meta_2b["subset_test_images"],
                "strict_untouched_images": meta_2b["strict_untouched_images"],
                "strict_untouched_gt_boxes": meta_2b["strict_untouched_gt_boxes"],
                "per_class_gt_boxes": meta_2b["per_class_gt_boxes"],
                "note": "Toàn bộ 18 hộp ModuleOpenCircuit nằm trong 147 ảnh Subset Test nên Strict Untouched Test (329 ảnh) đánh giá độc lập 3 lớp còn lại.",
                "metrics": m2b,
            }
            p2b = AI2B_METRICS_DIR / "task2_3_ai2b_strict_untouched_test.json"
            p2b.write_text(json.dumps(out_2b, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"[OK] AI 2B Strict Untouched Test -> {p2b} | {m2b}")

    # 3. Synthetic Val OBB cho AI 2B (Vá Lỗ hổng #2: Valid có 0 hộp ModuleOpenCircuit)
    if not args.skip_synthetic_val:
        names_2b = {0: "SingleHotSpot", 1: "MultiHotSpot", 2: "Bypass", 3: "ModuleOpenCircuit"}
        syn_meta = build_synthetic_val_obb_ai2b(WORK_DIR / "ai2b_synthetic_val_obb", n_samples=36, seed=42)
        print(f"[AI 2B] Đang chấm Synthetic Val OBB ({syn_meta['synthetic_val_images']} ảnh, {syn_meta['synthetic_val_module_oc_boxes']} hộp ModuleOpenCircuit)...")
        m_swa = eval_yolo_obb(AI2B_WEIGHTS, syn_meta["yaml_path"], imgsz=640, max_det=300, batch=8, device=args.device, names=names_2b)
        m_val3 = eval_yolo_obb(AI2B_VAL3_WEIGHTS, syn_meta["yaml_path"], imgsz=640, max_det=300, batch=8, device=args.device, names=names_2b)
        syn_out = {
            "task": "4.2B_ai2b_synthetic_val_obb_module_open_circuit",
            "protocol": f"Zero-Test-Touch: Dán cụm ModuleOpenCircuit từ train gốc (loại 100% ảnh *_cpaug/*_agcaug) lên {syn_meta['synthetic_val_images']} ảnh nền lành CoA 1 của tập valid.",
            "donor_train_images": syn_meta["donor_train_images"],
            "synthetic_val_images": syn_meta["synthetic_val_images"],
            "synthetic_val_module_oc_boxes": syn_meta["synthetic_val_module_oc_boxes"],
            "val3cls_only_best_ep44": m_val3,
            "proposed_cosine_swa_best": m_swa,
        }
        p_syn = AI2B_METRICS_DIR / "task2_3_ai2b_synthetic_val_obb.json"
        p_syn.write_text(json.dumps(syn_out, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[OK] AI 2B Synthetic Val OBB -> {p_syn}")
        print("     val3cls_only:", m_val3)
        print("     swa_best    :", m_swa)


if __name__ == "__main__":
    main()
