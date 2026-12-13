#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
10_benchmark_ai1_onnx.py — Bước 2 (Tuần 5 - Module 1):
Benchmark đối chứng PyTorch FP32 vs ONNX Runtime (CPU Laptop / CUDA FP32 / CUDA FP16 / CPU INT8):
  - Dung lượng tệp mô hình (MB)
  - Tốc độ suy luận (ms/ảnh & FPS)
  - Đỉnh chiếm dụng RAM (MB) & VRAM (MB)
  - Độ chính xác mAP@50, mAP@50:95, Precision, Recall & ΔmAP@50 trên tập Test/Val
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import gc
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_DATASET_DIR = Path("data/artifacts/dataset_ai1_full")
DEFAULT_OUT_DIR = Path("docs/report/module-1/task5_1_onnx_pipeline/metrics")


ALLOWED_SPLITS = ("train", "val", "valid", "test")


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_peak_ram_mb() -> float:
    """Đo Peak Working Set RAM (MB) của tiến trình hiện tại trên Windows (không cần psutil)."""
    if os.name == "nt":
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        handle = k32.GetCurrentProcess()
        if k32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / (1024 * 1024), 2)
    return 0.0


def get_gpu_used_mb() -> float:
    """Đọc tổng VRAM GPU (MB) đang sử dụng từ nvidia-smi (tương thích cả Windows WDDM)."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        vals = [float(line.strip()) for line in out.strip().splitlines() if line.strip()]
        return round(vals[0], 2) if vals else 0.0
    except Exception:
        return 0.0


def get_process_gpu_vram_mb(pid: int, baseline_used_mb: float = 0.0) -> float:
    """Đọc VRAM GPU (MB) theo PID; nếu driver Windows WDDM trả [N/A] thì dùng delta tổng VRAM."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        total = 0.0
        found_pid_mem = False
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) == pid:
                try:
                    total += float(parts[1])
                    found_pid_mem = True
                except ValueError:
                    pass
        if found_pid_mem:
            return round(total, 2)
    except Exception:
        pass
    return round(max(0.0, get_gpu_used_mb() - baseline_used_mb), 2)


def collect_images(img_dir: Path, limit: int) -> List[Path]:
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
    files = sorted([p for p in img_dir.iterdir() if p.is_file() and p.suffix.lower() in exts])
    if not files:
        raise FileNotFoundError(f"Không có ảnh nào trong {img_dir}")
    return files[:limit] if limit > 0 else files


def build_local_dataset_yaml(dataset_dir: Path, tmp_dir: Path) -> Path:
    yaml_path = tmp_dir / "dataset_local_eval.yaml"
    content = (
        f"path: {dataset_dir.resolve().as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        "  0: solar_panel\n"
    )
    yaml_path.write_text(content, encoding="utf-8")
    return yaml_path


def _register_torch_dll_dir() -> None:
    import torch

    torch_lib = Path(torch.__file__).parent / "lib"
    if not torch_lib.exists():
        return
    lib_str = str(torch_lib)
    if lib_str not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = lib_str + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(lib_str)


def _benchmark_pytorch_speed(
    weights_path: Path,
    device: str,
    images: List[np.ndarray],
    warmup: int,
    pid: int,
    vram_baseline_mb: float,
) -> tuple[List[float], List[str], float, float]:
    import torch
    from ultralytics import YOLO

    model = YOLO(str(weights_path), task="obb")
    pt_dev = "cpu" if device == "cpu" else "0"
    use_cuda = pt_dev != "cpu" and torch.cuda.is_available()
    if use_cuda:
        torch.cuda.reset_peak_memory_stats()

    latencies_ms: List[float] = []
    for i, im in enumerate(images):
        if use_cuda:
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        model.predict(im, imgsz=1024, conf=0.35, max_det=600, device=pt_dev, verbose=False)
        if use_cuda:
            torch.cuda.synchronize()
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup:
            latencies_ms.append(dt)

    vram_mb = get_process_gpu_vram_mb(pid, vram_baseline_mb) if pt_dev != "cpu" else 0.0
    torch_peak_mb = round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2) if use_cuda else 0.0
    del model
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return latencies_ms, [f"PyTorch-{pt_dev}"], vram_mb, torch_peak_mb


def _benchmark_onnx_speed(
    weights_path: Path,
    device: str,
    images: List[np.ndarray],
    warmup: int,
    pid: int,
    vram_baseline_mb: float,
) -> tuple[List[float], List[str], float, float]:
    from modules.module1_ortho_pipeline.inference.onnx_obb_infer import OnnxObbDetector

    det = OnnxObbDetector(weights_path, device=device, imgsz=1024, conf_thres=0.35, iou_thres=0.45, max_det=600)
    providers_used = det.active_providers

    latencies_ms: List[float] = []
    for i, im in enumerate(images):
        t0 = time.perf_counter()
        det.predict(im)
        dt = (time.perf_counter() - t0) * 1000.0
        if i >= warmup:
            latencies_ms.append(dt)

    vram_mb = get_process_gpu_vram_mb(pid, vram_baseline_mb) if device != "cpu" else 0.0
    del det
    return latencies_ms, providers_used, vram_mb, 0.0


def _evaluate_map_ultralytics(
    weights_path: Path,
    device: str,
    dataset_dir: Path,
    split: str,
) -> tuple[float, float, float, float]:
    from ultralytics import YOLO

    with tempfile.TemporaryDirectory() as tmp:
        yaml_p = build_local_dataset_yaml(dataset_dir, Path(tmp))
        eval_model = YOLO(str(weights_path), task="obb")
        eval_dev = "cpu" if device == "cpu" else "0"
        metrics = eval_model.val(
            data=str(yaml_p),
            split=split,
            imgsz=1024,
            batch=1,
            rect=False,
            max_det=600,
            device=eval_dev,
            workers=0,
            plots=False,
            verbose=False,
        )
        results_dict = getattr(metrics, "results_dict", {}) or {}
        map50 = round(float(results_dict.get("metrics/mAP50(B)", 0.0)) * 100.0, 4)
        map50_95 = round(float(results_dict.get("metrics/mAP50-95(B)", 0.0)) * 100.0, 4)
        precision = round(float(results_dict.get("metrics/precision(B)", 0.0)) * 100.0, 4)
        recall = round(float(results_dict.get("metrics/recall(B)", 0.0)) * 100.0, 4)
        return map50, map50_95, precision, recall


def run_single_benchmark(
    name: str,
    backend: str,
    weights_path: Path,
    device: str,
    dataset_dir: Path,
    split: str,
    n_speed_imgs: int,
    warmup: int,
    eval_map: bool,
) -> Dict[str, Any]:
    if not weights_path.exists():
        return {"config": name, "status": "MISSING_WEIGHTS", "weights": str(weights_path)}

    # Nếu dùng CUDA với ONNX, đăng ký torch/lib trước khi import onnxruntime
    if device != "cpu" or backend == "pt":
        _register_torch_dll_dir()

    img_files = collect_images(dataset_dir / "images" / split, limit=n_speed_imgs + warmup)
    images = [im for im in (cv2.imread(str(p)) for p in img_files) if im is not None]
    if len(images) <= warmup:
        raise RuntimeError(f"Không đủ ảnh để warmup={warmup} (chỉ có {len(images)} ảnh).")

    size_mb = round(weights_path.stat().st_size / (1024 * 1024), 3)
    pid = os.getpid()
    vram_baseline_mb = get_gpu_used_mb() if device != "cpu" else 0.0

    # 1. Đo tốc độ suy luận (ms/ảnh & FPS)
    if backend == "pt":
        latencies_ms, providers_used, vram_mb, torch_peak_mb = _benchmark_pytorch_speed(
            weights_path, device, images, warmup, pid, vram_baseline_mb
        )
    else:
        latencies_ms, providers_used, vram_mb, torch_peak_mb = _benchmark_onnx_speed(
            weights_path, device, images, warmup, pid, vram_baseline_mb
        )

    mean_ms = float(np.mean(latencies_ms))
    p95_ms = float(np.percentile(latencies_ms, 95))
    fps = 1000.0 / mean_ms if mean_ms > 0 else 0.0
    peak_ram_mb = get_peak_ram_mb()
    gc.collect()

    # 2. Đo mAP@50 & mAP@50:95 trên toàn bộ tập split bằng Ultralytics Val (công bằng rect=False, max_det=600)
    map50 = map50_95 = precision = recall = None
    if eval_map:
        map50, map50_95, precision, recall = _evaluate_map_ultralytics(weights_path, device, dataset_dir, split)

    return {
        "config": name,
        "status": "OK",
        "backend": backend,
        "device": device,
        "providers": ",".join(providers_used),
        "weights": str(weights_path),
        "size_mb": size_mb,
        "n_timed_images": len(latencies_ms),
        "mean_latency_ms": round(mean_ms, 2),
        "p95_latency_ms": round(p95_ms, 2),
        "fps": round(fps, 2),
        "peak_ram_mb": peak_ram_mb,
        "gpu_vram_mb": vram_mb,
        "torch_peak_alloc_mb": torch_peak_mb,
        "eval_split": split if eval_map else None,
        "precision_pct": precision,
        "recall_pct": recall,
        "map50_pct": map50,
        "map50_95_pct": map50_95,
    }


def _validate_benchmark_args(args: argparse.Namespace) -> tuple[Path, str, int, int]:
    if args.split not in ALLOWED_SPLITS:
        raise ValueError(f"split không hợp lệ: {args.split}. Chỉ chấp nhận {ALLOWED_SPLITS}.")
    safe_split = next(s for s in ALLOWED_SPLITS if s == args.split)

    safe_n_speed = int(args.n_speed_imgs)
    safe_warmup = int(args.warmup)
    if safe_n_speed <= 0 or safe_warmup < 0:
        raise ValueError(f"n_speed_imgs ({safe_n_speed}) phải > 0 và warmup ({safe_warmup}) phải >= 0.")

    base_dir = Path.cwd().resolve()
    safe_dataset_dir = (
        (base_dir / args.dataset_dir).resolve()
        if not args.dataset_dir.is_absolute()
        else args.dataset_dir.resolve()
    )
    if not safe_dataset_dir.is_relative_to(base_dir) or not safe_dataset_dir.is_dir():
        raise ValueError(f"dataset_dir không hợp lệ hoặc nằm ngoài thư mục làm việc: {args.dataset_dir}")

    return safe_dataset_dir, safe_split, safe_n_speed, safe_warmup


def _run_worker_subprocess(
    cfg: Dict[str, Any],
    safe_dataset_dir: Path,
    safe_split: str,
    safe_n_speed: int,
    safe_warmup: int,
    skip_map: bool,
) -> Dict[str, Any]:
    cmd = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--dataset-dir", str(safe_dataset_dir),
        "--split", safe_split,
        "--n-speed-imgs", str(safe_n_speed),
        "--warmup", str(safe_warmup),
        "--worker-json", json.dumps(cfg),
    ]
    if skip_map:
        cmd.append("--skip-map")

    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print(f"  [ERR] returncode={proc.returncode}")
        print(proc.stdout)
        print(proc.stderr)
        return {"config": cfg["name"], "status": f"FAILED({proc.returncode})"}

    result_line = next((l for l in proc.stdout.splitlines() if l.startswith("__BENCH_RESULT__")), None)
    if not result_line:
        print(proc.stdout)
        return {"config": cfg["name"], "status": "NO_OUTPUT"}

    row = json.loads(result_line.replace("__BENCH_RESULT__", "", 1))
    print(
        f"  -> {row.get('status')} | {row.get('size_mb')} MB | "
        f"{row.get('mean_latency_ms')} ms/img ({row.get('fps')} FPS) | "
        f"RAM={row.get('peak_ram_mb')} MB | VRAM={row.get('gpu_vram_mb')} MB | "
        f"mAP@50={row.get('map50_pct')}%"
    )
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark PyTorch vs ONNX Runtime cho AI 1 Ortho-OBB.")
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--split", type=str, default="test", choices=["val", "test"])
    parser.add_argument("--n-speed-imgs", type=int, default=40)
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--skip-map", action="store_true", help="Chỉ đo tốc độ + RAM/VRAM, bỏ qua chạy val mAP")
    parser.add_argument("--include-int8", action="store_true", help="Đo thêm ai1_ortho_obb_int8.onnx trên CPU")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    # Tham số nội bộ khi chạy từng subprocess độc lập
    parser.add_argument("--worker-json", type=str, default=None)
    args = parser.parse_args()

    if args.worker_json:
        spec = json.loads(args.worker_json)
        res = run_single_benchmark(
            name=spec["name"],
            backend=spec["backend"],
            weights_path=Path(spec["weights"]),
            device=spec["device"],
            dataset_dir=args.dataset_dir,
            split=args.split,
            n_speed_imgs=args.n_speed_imgs,
            warmup=args.warmup,
            eval_map=not args.skip_map,
        )
        print("__BENCH_RESULT__" + json.dumps(res, ensure_ascii=False))
        return

    configs = [
        {"name": "PyTorch GPU FP32", "backend": "pt", "weights": "data/artifacts/weights/module1/ai1_ortho_obb_best.pt", "device": "cuda"},
        {"name": "ONNX GPU FP32", "backend": "onnx", "weights": "data/artifacts/weights/module1/ai1_ortho_obb_fp32.onnx", "device": "cuda"},
        {"name": "ONNX GPU FP16", "backend": "onnx", "weights": "data/artifacts/weights/module1/ai1_ortho_obb_fp16.onnx", "device": "cuda"},
        {"name": "ONNX CPU FP32 (Laptop)", "backend": "onnx", "weights": "data/artifacts/weights/module1/ai1_ortho_obb_fp32.onnx", "device": "cpu"},
        {"name": "PyTorch CPU FP32 (Laptop)", "backend": "pt", "weights": "data/artifacts/weights/module1/ai1_ortho_obb_best.pt", "device": "cpu"},
    ]
    if args.include_int8:
        configs.append(
            {"name": "ONNX CPU INT8 (QDQ)", "backend": "onnx", "weights": "data/artifacts/weights/module1/ai1_ortho_obb_int8.onnx", "device": "cpu"}
        )

    safe_dataset_dir, safe_split, safe_n_speed, safe_warmup = _validate_benchmark_args(args)

    rows: List[Dict[str, Any]] = []
    for idx, cfg in enumerate(configs, start=1):
        print(f"\n[{idx}/{len(configs)}] Đang benchmark: {cfg['name']} ...")
        rows.append(
            _run_worker_subprocess(cfg, safe_dataset_dir, safe_split, safe_n_speed, safe_warmup, args.skip_map)
        )

    # Tính ΔmAP@50 so với baseline PyTorch GPU FP32
    baseline_map = next(
        (r["map50_pct"] for r in rows if r.get("config") == "PyTorch GPU FP32" and r.get("map50_pct") is not None),
        None,
    )
    for r in rows:
        if baseline_map is not None and r.get("map50_pct") is not None:
            r["delta_map50_pct"] = round(r["map50_pct"] - baseline_map, 4)
        else:
            r["delta_map50_pct"] = None

    args.out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    csv_path = args.out_dir / "ai1_onnx_benchmark.csv"
    json_path = args.out_dir / "ai1_onnx_benchmark.json"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    json_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== BẢNG TỔNG HỢP BENCHMARK AI 1 (PyTorch vs ONNX Runtime) ===")
    cols = [c for c in ["config", "size_mb", "mean_latency_ms", "fps", "peak_ram_mb", "gpu_vram_mb", "map50_pct", "delta_map50_pct"] if c in df.columns]
    print(df[cols].to_string(index=False))
    print(f"\n[DONE] Đã lưu CSV: {csv_path}\n[DONE] Đã lưu JSON: {json_path}")


if __name__ == "__main__":
    main()