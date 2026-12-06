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
import json
import random
import shutil
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import pandas as pd
import torch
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


def extract_valid_ablation_table(runs_dir: Path, out_csv: Path, task_label: str) -> pd.DataFrame:
    """Trích xuất chỉ số `Valid` tại epoch đạt fitness cao nhất từ `results.csv` của từng mô hình Ultralytics."""
    rows: List[Dict[str, Any]] = []
    for run_path in sorted(runs_dir.iterdir()):
        if not run_path.is_dir():
            continue
        res_csv = run_path / "results.csv"
        if not res_csv.exists():
            rows.append(
                {
                    "run_name": run_path.name,
                    "source": "torchvision_pth_no_ultralytics_csv",
                    "best_val_epoch": None,
                    "val_precision_pct": None,
                    "val_recall_pct": None,
                    "val_f1_pct": None,
                    "val_mAP50_pct": None,
                    "val_mAP50_95_pct": None,
                }
            )
            continue

        df = pd.read_csv(res_csv)
        df.columns = [c.strip() for c in df.columns]
        if "metrics/mAP50(B)" not in df.columns:
            continue
        fitness = 0.1 * df["metrics/mAP50(B)"] + 0.9 * df["metrics/mAP50-95(B)"]
        best_idx = int(fitness.idxmax())
        r = df.loc[best_idx]
        p = float(r["metrics/precision(B)"]) * 100.0
        rec = float(r["metrics/recall(B)"]) * 100.0
        f1 = (2.0 * p * rec / (p + rec)) if (p + rec) > 1e-9 else 0.0
        rows.append(
            {
                "run_name": run_path.name,
                "source": "ultralytics_valid_results_csv",
                "best_val_epoch": int(r["epoch"]),
                "val_precision_pct": round(p, 2),
                "val_recall_pct": round(rec, 2),
                "val_f1_pct": round(f1, 2),
                "val_mAP50_pct": round(float(r["metrics/mAP50(B)"]) * 100.0, 2),
                "val_mAP50_95_pct": round(float(r["metrics/mAP50-95(B)"]) * 100.0, 2),
            }
        )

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
    per_class: Dict[int, int] = {k: 0 for k in names}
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
        "names:",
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

    # 1. Tìm toàn bộ nguồn `ModuleOpenCircuit` thật trong `train`
    donors: List[Dict[str, Any]] = []
    train_lbl_dir = AI2B_FULL / "train" / "labels"
    train_img_dir = AI2B_FULL / "train" / "images"
    for lp in sorted(train_lbl_dir.glob("*.txt")):
        if "_cp_" in lp.stem or "_agc_" in lp.stem:
            continue
        lines = [ln.strip() for ln in lp.read_text(encoding="utf-8").splitlines() if ln.strip()]
        oc_boxes = []
        for ln in lines:
            parts = ln.split()
            if len(parts) == 9 and int(parts[0]) == 3:
                oc_boxes.append([float(v) for v in parts[1:]])
        if not oc_boxes:
            continue
        img_p = next((train_img_dir / f"{lp.stem}{ext}" for ext in (".jpg", ".JPG", ".png") if (train_img_dir / f"{lp.stem}{ext}").exists()), None)
        if img_p is not None:
            donors.append({"img_path": img_p, "oc_boxes": oc_boxes})

    # 2. Tìm các ảnh nền lành (`valid` không có hộp lỗi)
    val_img_dir = AI2B_FULL / "valid" / "images"
    val_lbl_dir = AI2B_FULL / "valid" / "labels"
    healthy_vals: List[Path] = []
    for ip in sorted(val_img_dir.glob("*.*")):
        lp = val_lbl_dir / f"{ip.stem}.txt"
        txt = lp.read_text(encoding="utf-8").strip() if lp.exists() else ""
        if not txt:
            healthy_vals.append(ip)

    chosen_vals = rng.sample(healthy_vals, min(n_samples, len(healthy_vals)))
    total_pasted_boxes = 0

    for idx, bg_path in enumerate(chosen_vals):
        bg = cv2.imdecode(np.fromfile(str(bg_path), dtype=np.uint8), cv2.IMREAD_COLOR)
        if bg is None:
            continue
        bh, bw = bg.shape[:2]
        donor = donors[idx % len(donors)]
        src = cv2.imdecode(np.fromfile(str(donor["img_path"]), dtype=np.uint8), cv2.IMREAD_COLOR)
        if src is None:
            continue
        sh, sw = src.shape[:2]

        # Gom bao cụm các hộp ModuleOpenCircuit trong ảnh nguồn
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
            continue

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
        blended = (patch_adj.astype(np.float32) * mask3 + roi * (1.0 - mask3)).astype(np.uint8)
        bg[ty : ty + ph, tx : tx + pw] = blended

        out_lines = []
        for pts in all_pts:
            shifted = pts.copy()
            shifted[:, 0] = np.clip((shifted[:, 0] - x0 + tx) / bw, 0.0, 1.0)
            shifted[:, 1] = np.clip((shifted[:, 1] - y0 + ty) / bh, 0.0, 1.0)
            coord_str = " ".join(f"{shifted[k, 0]:.6f} {shifted[k, 1]:.6f}" for k in range(4))
            out_lines.append(f"3 {coord_str}")
            total_pasted_boxes += 1

        stem = f"synval_oc_{idx:03d}_{bg_path.stem}"
        cv2.imencode(".jpg", bg, [int(cv2.IMWRITE_JPEG_QUALITY), 95])[1].tofile(str(img_out / f"{stem}.jpg"))
        (lbl_out / f"{stem}.txt").write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    names = {0: "SingleHotSpot", 1: "MultiHotSpot", 2: "Bypass", 3: "ModuleOpenCircuit"}
    yaml_lines = [
        f"path: {dst_dir.as_posix()}",
        "train: test/images",
        "val: test/images",
        "test: test/images",
        "names:",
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
    parser.add_argument("--skip-ai2b-strict", action="store_true")
    parser.add_argument("--skip-synthetic-val", action="store_true")
    args = parser.parse_args()

    print(f"=== Chạy Đầu việc 4.2B trên device='{args.device}' ===")

    # 1. Trích xuất bảng chọn kiến trúc trên Valid từ results.csv đã lưu
    extract_valid_ablation_table(AI2A_RUNS, AI2A_METRICS_DIR / "task2_2_ai2a_valid_selection_audit.csv", "AI 2A")
    extract_valid_ablation_table(AI2B_RUNS, AI2B_METRICS_DIR / "task2_3_ai2b_valid_selection_audit.csv", "AI 2B")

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
            "protocol": "Zero-Test-Touch: Dán cụm ModuleOpenCircuit từ train (không có ảnh copy-paste) lên 36 ảnh nền lành CoA 1 của tập valid.",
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
