#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
onnx_obb_infer.py — Module suy luận YOLO11-OBB thuần ONNX Runtime (không phụ thuộc PyTorch/Ultralytics khi chạy inference).
Hỗ trợ cả GPU (CUDAExecutionProvider) và CPU Laptop (CPUExecutionProvider).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Tuple

import cv2
import numpy as np


def _register_cuda_dlls_if_present() -> None:
    """Trên Windows, thêm thư mục torch/lib (nếu có) vào PATH & DLL search path để ORT tìm thấy cublas64_12.dll & cudnn64_9.dll."""
    if os.name != "nt":
        return
    import sysconfig

    purelib = Path(sysconfig.get_paths()["purelib"])
    torch_lib = purelib / "torch" / "lib"
    if torch_lib.exists():
        lib_str = str(torch_lib)
        cur_path = os.environ.get("PATH", "")
        if lib_str not in cur_path.split(os.pathsep):
            os.environ["PATH"] = lib_str + os.pathsep + cur_path
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(lib_str)


_register_cuda_dlls_if_present()
import onnxruntime as ort  # noqa: E402


def letterbox_bgr(
    img_bgr: np.ndarray,
    new_shape: int = 1024,
    color: Tuple[int, int, int] = (114, 114, 114),
) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    """Resize giữ tỷ lệ và pad về kích thước vuông (new_shape, new_shape) giống Ultralytics."""
    h, w = img_bgr.shape[:2]
    if h == new_shape and w == new_shape:
        return img_bgr, 1.0, (0.0, 0.0)

    r = min(new_shape / h, new_shape / w)
    new_unpad = (int(round(w * r)), int(round(h * r)))
    dw = (new_shape - new_unpad[0]) / 2.0
    dh = (new_shape - new_unpad[1]) / 2.0

    if (w, h) != new_unpad:
        img_bgr = cv2.resize(img_bgr, new_unpad, interpolation=cv2.INTER_LINEAR)

    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    padded = cv2.copyMakeBorder(img_bgr, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return padded, r, (dw, dh)


def xywhr_to_xyxyxyxy(xywhr: np.ndarray) -> np.ndarray:
    """Chuyển (N, 5) [cx, cy, w, h, angle_rad] -> (N, 4, 2) tọa độ 4 đỉnh theo công thức quay Ultralytics."""
    if len(xywhr) == 0:
        return np.zeros((0, 4, 2), dtype=np.float32)

    cx = xywhr[:, 0:1]
    cy = xywhr[:, 1:2]
    w = xywhr[:, 2:3] * 0.5
    h = xywhr[:, 3:4] * 0.5
    angle = xywhr[:, 4:5]

    cos_a = np.cos(angle)
    sin_a = np.sin(angle)

    vec1_x = w * cos_a
    vec1_y = w * sin_a
    vec2_x = -h * sin_a
    vec2_y = h * cos_a

    p1 = np.concatenate([cx + vec1_x + vec2_x, cy + vec1_y + vec2_y], axis=1)
    p2 = np.concatenate([cx + vec1_x - vec2_x, cy + vec1_y - vec2_y], axis=1)
    p3 = np.concatenate([cx - vec1_x - vec2_x, cy - vec1_y - vec2_y], axis=1)
    p4 = np.concatenate([cx - vec1_x + vec2_x, cy - vec1_y + vec2_y], axis=1)
    return np.stack([p1, p2, p3, p4], axis=1).astype(np.float32)


class OnnxObbDetector:
    """Bộ suy luận YOLO11-OBB dùng ONNX Runtime cho ảnh Ortho 1024x1024."""

    def __init__(
        self,
        onnx_path: str | Path,
        device: str = "cuda",
        imgsz: int = 1024,
        conf_thres: float = 0.35,
        iou_thres: float = 0.45,
        max_det: int = 600,
        intra_threads: int = 0,
    ) -> None:
        self.onnx_path = Path(onnx_path)
        if not self.onnx_path.exists():
            raise FileNotFoundError(f"Không tìm thấy mô hình ONNX: {self.onnx_path}")

        self.imgsz = imgsz
        self.conf_thres = conf_thres
        self.iou_thres = iou_thres
        self.max_det = max_det

        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if intra_threads > 0:
            sess_opts.intra_op_num_threads = intra_threads

        avail = ort.get_available_providers()
        if device.lower() in ("cuda", "gpu", "0") and "CUDAExecutionProvider" in avail:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        else:
            providers = ["CPUExecutionProvider"]

        self.session = ort.InferenceSession(str(self.onnx_path), sess_options=sess_opts, providers=providers)
        self.active_providers = self.session.get_providers()
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.input_dtype = np.float16 if "float16" in inp.type else np.float32

    def preprocess(self, img_bgr: np.ndarray) -> Tuple[np.ndarray, float, Tuple[float, float]]:
        padded, ratio, pad = letterbox_bgr(img_bgr, new_shape=self.imgsz)
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        tensor = np.ascontiguousarray(np.transpose(rgb, (2, 0, 1))[None, ...], dtype=np.float32) / 255.0
        if self.input_dtype == np.float16:
            tensor = tensor.astype(np.float16)
        return tensor, ratio, pad

    def postprocess(
        self,
        raw_output: np.ndarray,
        ratio: float,
        pad: Tuple[float, float],
        orig_hw: Tuple[int, int],
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Decode raw tensor (1, 4+nc+1, N) -> (corners_xyxyxyxy (K,4,2), scores (K,))."""
        preds = np.asarray(raw_output, dtype=np.float32)
        if preds.ndim == 3:
            preds = preds[0]
        # (6, 21504) -> (21504, 6): [cx, cy, w, h, cls0_conf, angle_rad]
        preds = preds.T
        if preds.shape[1] < 6:
            raise ValueError(f"Output shape không hợp lệ cho YOLO-OBB: {preds.shape}")

        num_classes = preds.shape[1] - 5
        scores_mat = preds[:, 4 : 4 + num_classes]
        scores = scores_mat.max(axis=1) if num_classes > 1 else scores_mat[:, 0]

        mask = scores >= self.conf_thres
        if not np.any(mask):
            return np.zeros((0, 4, 2), dtype=np.float32), np.zeros((0,), dtype=np.float32)

        preds = preds[mask]
        scores = scores[mask]

        # Giữ top 3000 trước khi chạy Rotated NMS để tăng tốc
        if len(scores) > 3000:
            top_idx = np.argsort(scores)[::-1][:3000]
            preds = preds[top_idx]
            scores = scores[top_idx]

        xywh = preds[:, :4]
        angles_rad = preds[:, -1]
        angles_deg = angles_rad * (180.0 / np.pi)

        rotated_boxes = [
            ((float(cx), float(cy)), (float(w), float(h)), float(ang))
            for (cx, cy, w, h), ang in zip(xywh, angles_deg)
        ]
        keep = cv2.dnn.NMSBoxesRotated(
            rotated_boxes,
            scores.tolist(),
            self.conf_thres,
            self.iou_thres,
        )
        if len(keep) == 0:
            return np.zeros((0, 4, 2), dtype=np.float32), np.zeros((0,), dtype=np.float32)

        keep_idx = np.asarray(keep, dtype=np.int64).reshape(-1)
        if len(keep_idx) > self.max_det:
            sub_order = np.argsort(scores[keep_idx])[::-1][: self.max_det]
            keep_idx = keep_idx[sub_order]

        kept_xywhr = np.column_stack([xywh[keep_idx], angles_rad[keep_idx]])
        corners = xywhr_to_xyxyxyxy(kept_xywhr)

        # Quy về hệ tọa độ ảnh gốc (nếu có letterbox)
        pad_w, pad_h = pad
        corners[..., 0] = np.clip((corners[..., 0] - pad_w) / ratio, 0.0, float(orig_hw[1]))
        corners[..., 1] = np.clip((corners[..., 1] - pad_h) / ratio, 0.0, float(orig_hw[0]))
        return corners, scores[keep_idx].astype(np.float32)

    def predict(self, img_bgr: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Trả về (corners (K, 4, 2), scores (K,)) trên ảnh BGR đầu vào."""
        tensor, ratio, pad = self.preprocess(img_bgr)
        outputs = self.session.run(None, {self.input_name: tensor})
        return self.postprocess(outputs[0], ratio, pad, img_bgr.shape[:2])