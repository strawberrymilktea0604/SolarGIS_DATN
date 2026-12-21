#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
09_export_ai1_onnx.py — Bước 1 (Tuần 5 - Module 1):
Xuất trọng số AI 1 (Ortho-OBB, 1024x1024) từ PyTorch (.pt) sang ONNX (FP32 / FP16 / tùy chọn INT8)
và kiểm chứng đồ thị + đối chiếu sai số đầu ra giữa PyTorch và ONNX Runtime.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

import numpy as np
import onnx
import torch

_torch_lib = Path(torch.__file__).parent / "lib"
if hasattr(os, "add_dll_directory") and _torch_lib.exists():
    os.add_dll_directory(str(_torch_lib))
    
import onnxruntime as ort
from ultralytics import YOLO

DEFAULT_WEIGHTS = Path("data/artifacts/weights/module1/ai1_ortho_obb_best.pt")
DEFAULT_OUT_DIR = Path("data/artifacts/weights/module1")
DEFAULT_MANIFEST = Path("docs/report/module-1/task5_1_onnx_pipeline/metrics/ai1_onnx_export_manifest.json")


def export_variant(
    weights_path: Path,
    out_path: Path,
    imgsz: int,
    opset: int,
    half: bool,
    device: str,
    simplify: bool = True,
) -> Path:
    """Xuất một biến thể ONNX (FP32 hoặc FP16) và lưu về đúng đường dẫn đích."""
    model = YOLO(str(weights_path))
    exported_raw = Path(
        model.export(
            format="onnx",
            imgsz=imgsz,
            opset=opset,
            simplify=simplify,
            half=half,
            dynamic=False,
            batch=1,
            device=device,
        )
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    base_dir = Path.cwd().resolve()
    exported_resolved = exported_raw.resolve()
    out_resolved = out_path.resolve()
    if not exported_resolved.is_relative_to(base_dir):
        raise ValueError(f"Đường dẫn ONNX xuất ra nằm ngoài thư mục làm việc: {exported_resolved}")
    if not out_resolved.is_relative_to(base_dir):
        raise ValueError(f"Đường dẫn ONNX đích nằm ngoài thư mục làm việc: {out_resolved}")
    if exported_resolved != out_resolved:
        if out_resolved.exists():
            out_resolved.unlink()
        shutil.move(str(exported_resolved), str(out_resolved))
    return out_resolved


def quantize_int8_dynamic(
    fp32_onnx: Path,
    int8_onnx: Path,
    calib_dir: Path = Path("data/artifacts/dataset_ai1_full/images/val"),
    imgsz: int = 1024,
    max_calib_imgs: int = 24,
) -> Path:
    """Lượng tử hóa tĩnh QDQ (QUInt8 activation + QInt8 weight) chạy ổn định trên CPU x86_64."""
    import cv2
    import tempfile
    from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static
    from onnxruntime.quantization.shape_inference import quant_pre_process

    class _OrthoCalibReader(CalibrationDataReader):
        def __init__(self, input_name: str, img_paths: list[Path], size: int) -> None:
            self.input_name = input_name
            self.size = size
            self._iter = iter(img_paths)

        def get_next(self):
            for p in self._iter:
                im = cv2.imread(str(p))
                if im is None:
                    continue
                im = cv2.resize(im, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
                rgb = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
                tensor = np.ascontiguousarray(np.transpose(rgb, (2, 0, 1))[None, ...], dtype=np.float32) / 255.0
                return {self.input_name: tensor}
            return None

    exts = {".jpg", ".jpeg", ".png", ".bmp"}
    calib_imgs = sorted([p for p in calib_dir.iterdir() if p.is_file() and p.suffix.lower() in exts])[:max_calib_imgs]
    if not calib_imgs:
        raise FileNotFoundError(f"Không tìm thấy ảnh hiệu chuẩn INT8 tại: {calib_dir}")

    sess = ort.InferenceSession(str(fp32_onnx), providers=["CPUExecutionProvider"])
    input_name = sess.get_inputs()[0].name
    del sess

    int8_onnx.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        prep_onnx = Path(tmp) / "fp32_prep.onnx"
        quant_pre_process(str(fp32_onnx), str(prep_onnx), skip_symbolic_shape=False)
        prep_model = onnx.load(str(prep_onnx))
        # Giữ nguyên FP32 cho OBB Detection Head (/model.23/) để không làm vỡ góc xoay và Sigmoid score
               # Mixed-Precision QDQ INT8: giữ FP32 cho stem, C2PSA (/model.10/), 3 nhánh FPN và OBB Head (/model.23/)
        sensitive_blocks = ("/model.0/", "/model.10/", "/model.16/", "/model.19/", "/model.22/", "/model.23/")
        head_nodes = [n.name for n in prep_model.graph.node if any(b in n.name for b in sensitive_blocks)]
        reader = _OrthoCalibReader(input_name, calib_imgs, imgsz)
        quantize_static(
            model_input=str(prep_onnx),
            model_output=str(int8_onnx),
            calibration_data_reader=reader,
            quant_format=QuantFormat.QDQ,
            activation_type=QuantType.QUInt8,
            weight_type=QuantType.QInt8,
            per_channel=True,
            nodes_to_exclude=head_nodes,
            op_types_to_quantize=["Conv", "MatMul"],
        )
    return int8_onnx


def verify_onnx_against_pytorch(
    pt_weights: Path,
    onnx_path: Path,
    imgsz: int,
    prefer_cuda: bool,
) -> dict:
    """Kiểm tra đồ thị ONNX, chạy inference thử bằng ORT và đo độ lệch với PyTorch FP32."""
    onnx_model = onnx.load(str(onnx_path))
    onnx.checker.check_model(onnx_model)

    available = ort.get_available_providers()
    providers = (
        ["CUDAExecutionProvider", "CPUExecutionProvider"]
        if prefer_cuda and "CUDAExecutionProvider" in available
        else ["CPUExecutionProvider"]
    )
    sess = ort.InferenceSession(str(onnx_path), providers=providers)
    inp_meta = sess.get_inputs()[0]
    out_meta = sess.get_outputs()[0]

    rng = np.random.default_rng(42)
    sample_fp32 = rng.random((1, 3, imgsz, imgsz), dtype=np.float32)

    # Khớp đúng dtype mà ONNX yêu cầu (float16 nếu export half=True, ngược lại float32)
    ort_dtype = np.float16 if "float16" in inp_meta.type else np.float32
    ort_input = sample_fp32.astype(ort_dtype)
    ort_outputs = sess.run(None, {inp_meta.name: ort_input})
    ort_out_fp32 = np.asarray(ort_outputs[0], dtype=np.float32)

    # Lấy raw tensor output từ PyTorch backbone+head để đối chiếu trực tiếp
    yolo_pt = YOLO(str(pt_weights))
    pt_model = yolo_pt.model.eval().cpu()
    with torch.no_grad():
        pt_raw = pt_model(torch.from_numpy(sample_fp32))
        if isinstance(pt_raw, (list, tuple)):
            pt_raw = pt_raw[0]
        pt_out_fp32 = pt_raw.detach().cpu().numpy().astype(np.float32)

    abs_diff = np.abs(pt_out_fp32 - ort_out_fp32)
    return {
        "onnx_file": str(onnx_path),
        "size_mb": round(onnx_path.stat().st_size / (1024 * 1024), 3),
        "providers_used": sess.get_providers(),
        "input_name": inp_meta.name,
        "input_shape": inp_meta.shape,
        "input_type": inp_meta.type,
        "output_name": out_meta.name,
        "output_shape": list(ort_out_fp32.shape),
        "output_type": out_meta.type,
        "max_abs_diff_vs_pt_fp32": float(abs_diff.max()),
        "mean_abs_diff_vs_pt_fp32": float(abs_diff.mean()),
    }


def _resolve_within_base(raw_path: Path, base_dir: Path, label: str) -> Path:
    resolved = (base_dir / raw_path).resolve() if not raw_path.is_absolute() else raw_path.resolve()
    if not resolved.is_relative_to(base_dir):
        raise ValueError(f"Đường dẫn {label} không hợp lệ (nằm ngoài thư mục làm việc): {raw_path}")
    return resolved


def main() -> None:
    parser = argparse.ArgumentParser(description="Export AI 1 Ortho-OBB (.pt) sang ONNX và verify.")
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--imgsz", type=int, default=1024)
    parser.add_argument("--opset", type=int, default=17)
    parser.add_argument("--skip-fp16", action="store_true", help="Bỏ qua xuất FP16 nếu không có CUDA")
    parser.add_argument("--int8", action="store_true", help="Xuất thêm bản INT8 dynamic quantization cho CPU")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()

    base_dir = Path.cwd().resolve()
    weights_path = _resolve_within_base(args.weights, base_dir, "weights")
    out_dir = _resolve_within_base(args.out_dir, base_dir, "out-dir")
    manifest_path = _resolve_within_base(args.manifest, base_dir, "manifest")

    if not weights_path.exists():
        raise FileNotFoundError(f"Không tìm thấy trọng số gốc: {weights_path}")

    pt_size_mb = round(weights_path.stat().st_size / (1024 * 1024), 3)
    has_cuda = torch.cuda.is_available()
    print(f"[INFO] Weights gốc: {weights_path} ({pt_size_mb} MB) | CUDA available: {has_cuda}")

    results = []

    # 1. Xuất ONNX FP32 (luôn chạy trên CPU để ổn định số học)
    fp32_path = out_dir / "ai1_ortho_obb_fp32.onnx"
    print("\n[1/3] Đang xuất ONNX FP32...")
    export_variant(weights_path, fp32_path, args.imgsz, args.opset, half=False, device="cpu")
    res_fp32 = verify_onnx_against_pytorch(weights_path, fp32_path, args.imgsz, prefer_cuda=has_cuda)
    results.append({"variant": "onnx_fp32", **res_fp32})
    print(f"  -> OK: {fp32_path.name} | {res_fp32['size_mb']} MB | max_diff={res_fp32['max_abs_diff_vs_pt_fp32']:.6f}")

    # 2. Xuất ONNX FP16 (cần GPU CUDA)
    if not args.skip_fp16:
        if has_cuda:
            fp16_path = out_dir / "ai1_ortho_obb_fp16.onnx"
            print("\n[2/3] Đang xuất ONNX FP16 trên CUDA...")
            export_variant(weights_path, fp16_path, args.imgsz, args.opset, half=True, device="0")
            res_fp16 = verify_onnx_against_pytorch(weights_path, fp16_path, args.imgsz, prefer_cuda=True)
            results.append({"variant": "onnx_fp16", **res_fp16})
            print(f"  -> OK: {fp16_path.name} | {res_fp16['size_mb']} MB | max_diff={res_fp16['max_abs_diff_vs_pt_fp32']:.6f}")
        else:
            print("\n[2/3] Bỏ qua ONNX FP16 vì không có CUDA GPU.")

    # 3. Tùy chọn xuất INT8 Dynamic Quantization cho CPU
    if args.int8:
        int8_path = out_dir / "ai1_ortho_obb_int8.onnx"
        print("\n[3/3] Đang lượng tử hóa động ONNX INT8 cho CPU...")
        quantize_int8_dynamic(fp32_path, int8_path)
        res_int8 = verify_onnx_against_pytorch(weights_path, int8_path, args.imgsz, prefer_cuda=False)
        results.append({"variant": "onnx_int8_qdq_static", **res_int8})
        print(f"  -> OK: {int8_path.name} | {res_int8['size_mb']} MB | max_diff={res_int8['max_abs_diff_vs_pt_fp32']:.6f}")

    manifest_data = {
        "source_weights": str(weights_path),
        "source_size_mb": pt_size_mb,
        "imgsz": args.imgsz,
        "opset": args.opset,
        "exports": results,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest_data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[DONE] Đã lưu export manifest tại: {manifest_path}")


if __name__ == "__main__":
    main()