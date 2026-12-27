#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
redis_consumer.py — Python AI Worker toàn trình (Tuần 3 MOCK -> Tuần 5 REAL_AI 3 Giai đoạn)
Đầu việc 3.3 & Đầu việc 5.2 / 5.2B (Thành viên 2 — Module 2):
  - Chế độ `MOCK`: Luồng giả lập 10 cặp ảnh mẫu kiểm tra khớp nối DB + Trigger + SSE.
  - Chế độ `REAL_AI`: Đường ống bất đồng bộ Producer–Consumer 3 giai đoạn trên Trạm mặt đất:
      + Giai đoạn 1 (`ThreadPoolExecutor`): Giải mã nhiệt độ 16-bit `DJI Thermal SDK (dirp)`
        (đủ 4 tham số chuẩn IEC TS 62446-3: emissivity=0.85, d<=25m, humidity, reflection)
        + nạp song song cặp ảnh `_W.JPG` & `_T.JPG`.
      + Giai đoạn 2 (`Batch Inference`): Chạy mô hình `AI 2A` (RGB Panel OBB) & `AI 2B`
        (Thermal 4-class Fault OBB) hỗ trợ cả PyTorch (`.pt`) và `ONNX Runtime` (`.onnx`).
      + Giai đoạn 3 (`Spatial Mapping + Sync`): Ghép cặp đồng trục RGB–Nhiệt theo độ cao
        (`DualSensorAligner`) -> Phép chiếu 3 bước (`BidirectionalStripHomographyProjector`)
        -> Ghép cặp tối ưu `DualThresholdHungarianMatcher` -> Khử trùng lặp đa góc nhìn
        `MultiViewObservationAggregator` -> Bulk UPSERT vào PostGIS `module_inspection_logs`
        (kích hoạt Trigger `MAX(flight_date)` đồng bộ an toàn về `solar_modules`).

Hợp đồng giao tiếp (DATA_CONTRACT.md - Mục 4):
  - Hàng đợi đầu vào (BLPOP):   `queue:solargis:strip_inspection_jobs`
  - Kênh sự kiện ra (PUBLISH):  `pubsub:solargis:campaign_events`
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import logging
import math
import os
import queue
import signal
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import psycopg
import redis

try:
    from psycopg_pool import ConnectionPool
except ImportError:  # pragma: no cover - fallback khi chạy môi trường tối giản không cài psycopg_pool
    ConnectionPool = None  # type: ignore[assignment]

# Bảo đảm nạp được các gói nội bộ dù chạy trực tiếp hay qua `python -m`
_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
_SGI_PKG = _REPO_ROOT / "packages" / "spatial_grid_index"
if str(_SGI_PKG) not in sys.path:
    sys.path.insert(0, str(_SGI_PKG))

from spatial_grid_index import SpatialGridIndex

from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import (
    DualSensorAligner,
    FaultAlignmentOptions,
    compute_dist_to_optical_center_px,
    extract_pair_intershutter_displacement_m,
    imread_unicode,
)
from modules.module2_uav_thermal_ai.mapping.hungarian_matcher import (
    DualThresholdHungarianMatcher,
    ProjectedDetectionUTM,
)
from modules.module2_uav_thermal_ai.mapping.multiview_agg import (
    MultiViewAggregationSummary,
    MultiViewObservationAggregator,
    RawFaultObservation,
    bbox_dict_from_corners,
    reconcile_latest_campaign_solar_modules,
    upsert_aggregated_faults_to_postgis,
)
from modules.module2_uav_thermal_ai.mapping.strip_homography import (
    BidirectionalStripHomographyProjector,
    StripFrameInput,
    project_thermal_fault_to_utm,
)
from modules.module2_uav_thermal_ai.preprocessing.dji_dirp_decoder import (
    DJIDirpDecoder,
    ThermalEnvParams,
)
from modules.module2_uav_thermal_ai.preprocessing.iec_62446_3_classifier import (
    FAULT_CLASS_ID_TO_NAME,
    compute_delta_t_normalized,
    get_iec_irradiance_exponent,
)

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] [solargis-worker] %(message)s",
)
logger = logging.getLogger("solargis.redis_worker")

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    pg_user = os.environ.get("POSTGRES_USER", "solargis")
    pg_pass = os.environ.get("POSTGRES_PASSWORD", "")
    pg_host = os.environ.get("POSTGRES_HOST", "localhost")
    pg_port = os.environ.get("POSTGRES_PORT", "5432")
    pg_db = os.environ.get("POSTGRES_DB", "solargis_db")
    DATABASE_URL = f"postgresql://{pg_user}:{pg_pass}@{pg_host}:{pg_port}/{pg_db}"

QUEUE_STRIP_JOBS = "queue:solargis:strip_inspection_jobs"
PUBSUB_CAMPAIGN_EVENTS = "pubsub:solargis:campaign_events"
WORKER_MODE = os.environ.get("WORKER_MODE", "MOCK").upper()  # MOCK (Tuần 3) hoặc REAL_AI (Tuần 5-6)

_running = True
_PIPELINE_INSTANCE: Optional["RealAIStripPipeline"] = None


def _collect_default_data_roots() -> List[Path]:
    roots: List[Path] = []
    for env_key in ("UPLOAD_DIR", "SOLARGIS_DATA_DIR", "SOLARGIS_CROPS_DIR"):
        val = os.environ.get(env_key, "").strip()
        if val:
            roots.append(Path(val).resolve())
    roots.append((_REPO_ROOT / "data").resolve())
    app_data = Path("/app/data")
    if app_data.exists():
        roots.append(app_data.resolve())
    return roots


def get_allowed_data_roots() -> List[Path]:
    """
    Trả về danh sách các thư mục gốc hợp lệ (Path Jail) cho mọi tệp ảnh nhận từ hàng đợi Redis.
    Có thể ghi đè qua biến môi trường `SOLARGIS_ALLOWED_DATA_DIRS` (phân tách bằng `os.pathsep`).
    """
    raw_env = os.environ.get("SOLARGIS_ALLOWED_DATA_DIRS", "").strip()
    if raw_env:
        roots = [Path(item.strip()).resolve() for item in raw_env.split(os.pathsep) if item.strip()]
    else:
        roots = _collect_default_data_roots()
    return list(dict.fromkeys(roots))


def validate_path_in_jail(
    raw_path: Optional[str],
    allowed_roots: Sequence[Path],
) -> Optional[Path]:
    """
    Kiểm tra Path Jail bằng `Path.is_relative_to(...)`: chặn path traversal (`..`),
    null byte hoặc đường dẫn nằm ngoài các thư mục dữ liệu được phép.
    """
    if raw_path is None:
        return None
    path_str = str(raw_path).strip()
    if not path_str:
        return None
    if "\x00" in path_str:
        raise ValueError(f"Path Jail violation: đường dẫn chứa ký tự null không hợp lệ: {raw_path!r}")
    if not allowed_roots:
        raise ValueError("Path Jail violation: không có thư mục gốc hợp lệ nào được cấu hình.")

    candidate = Path(path_str).resolve()
    resolved_roots = [Path(r).resolve() for r in allowed_roots]
    if not any(candidate.is_relative_to(root) for root in resolved_roots):
        raise ValueError(
            f"Path Jail violation: đường dẫn '{raw_path}' (resolved='{candidate}') "
            f"nằm ngoài danh sách thư mục được phép {[str(r) for r in resolved_roots]}."
        )
    return candidate


def sanitize_strip_job_paths(
    job: Dict[str, Any],
    allowed_roots: Optional[Sequence[Path]] = None,
) -> Dict[str, Any]:
    """
    Xác thực Path Jail cho toàn bộ `rgb_path` và `thermal_path` trong gói job nhận từ Redis.
    Ném `ValueError` ngay lập tức nếu bất kỳ đường dẫn nào thoát ra khỏi thư mục cho phép.
    """
    roots = list(allowed_roots) if allowed_roots is not None else get_allowed_data_roots()
    for pair in job.get("image_pairs", []):
        if not isinstance(pair, dict):
            continue
        for key in ("rgb_path", "thermal_path"):
            val = pair.get(key)
            if val is not None and str(val).strip() != "":
                validate_path_in_jail(str(val), roots)
    return job


def create_db_connection_pool(
    dsn: str,
    min_size: int = 1,
    max_size: int = 4,
) -> Optional[Any]:
    """Khởi tạo `psycopg_pool.ConnectionPool` cho AI Worker (tái sử dụng kết nối DB an toàn)."""
    if ConnectionPool is None:
        logger.warning("Thư viện `psycopg_pool` chưa được cài đặt; dùng `psycopg.connect` dự phòng.")
        return None
    return ConnectionPool(
        conninfo=dsn,
        min_size=max(1, int(min_size)),
        max_size=max(1, int(max_size)),
        open=True,
    )


@contextmanager
def _acquire_db_connection(pool: Optional[Any], dsn: str) -> Iterator[psycopg.Connection]:
    if pool is not None:
        with pool.connection() as conn:
            yield conn
    else:
        with psycopg.connect(dsn) as conn:
            yield conn


def _handle_signal(signum, _frame):
    global _running
    logger.info("Nhận tín hiệu dừng (%s), đang tắt Python AI Worker an toàn...", signum)
    _running = False


def check_dji_tsdk_environment() -> Dict[str, Any]:
    """Kiểm tra sự hiện diện của thư viện DJI Thermal SDK (Linux hoặc Windows)."""
    dec = DJIDirpDecoder()
    info = dec.check_dependencies()
    return {
        "tsdk_dir": info.get("sdk_dir"),
        "native_linux_sdk_ready": bool(info.get("native_sdk_ready")),
        "present_files": info.get("libv_files", []),
    }


def render_dynamic_ironbow_from_celsius(
    temp_map_c: np.ndarray,
    p_low: float = 15.0,
    p_high: float = 99.6,
    min_span_c: float = 12.0,
    max_span_c: float = 48.0,
) -> np.ndarray:
    """
    Tái tạo ảnh giả màu Ironbow (BGR uint8 640x512) động trực tiếp từ ma trận nhiệt độ thực 16-bit
    của `DJI Thermal SDK (dirp)` nhằm khắc phục hiện tượng bão hòa AGC (Auto Gain Control) trên
    các cụm ảnh nhiệt có nền mặt nước/mái tôn quá lạnh hoặc quá nóng (như `HardAGC_39M_TT12`).

    Cơ chế:
      - Khóa biên dưới ở phân vị `p_low` (bỏ nền nước/trời lạnh bất thường làm kéo giãn dải AGC)
        và biên trên ở `p_high` (giữ trọn đỉnh điểm nóng lỗi mà không bão hòa trắng).
      - Kẹp dải tương phản `[min_span_c, max_span_c]` để độ tương phản nhiệt giữa tấm lành và tấm lỗi
        đồng nhất với phân bố huấn luyện chuẩn 31M/35M/42M, sau đó ánh xạ bảng màu `COLORMAP_INFERNO`
        (tương đồng phổ Ironbow của DJI).
    """
    t = np.asarray(temp_map_c, dtype=np.float32)
    valid = t[np.isfinite(t)]
    if valid.size == 0:
        return np.zeros((t.shape[0], t.shape[1], 3), dtype=np.uint8)

    # Dùng vùng nhiệt độ tấm pin (trên phân vị p_low, tránh nước/đường bê tông quá lạnh)
    lo = float(np.percentile(valid, p_low))
    hi = float(np.percentile(valid, p_high))
    span = max(min(hi - lo, max_span_c), min_span_c)
    # Neo trần gần đỉnh nóng thực để không cắt ngọn hotspot
    eff_hi = max(hi, lo + min_span_c)
    eff_lo = eff_hi - span

    norm = np.clip((t - eff_lo) / max(eff_hi - eff_lo, 1e-3), 0.0, 1.0)
    gray8 = np.round(norm * 255.0).astype(np.uint8)
    return cv2.applyColorMap(gray8, cv2.COLORMAP_INFERNO)


def _compute_fault_max_temp(
    temp_map_c: np.ndarray,
    fault_mask: np.ndarray,
    poly: np.ndarray,
    ambient_fallback_c: float,
) -> float:
    h, w = temp_map_c.shape[:2]
    f_vals = temp_map_c[fault_mask == 1]
    f_vals = f_vals[np.isfinite(f_vals)]
    if f_vals.size > 0:
        return float(np.percentile(f_vals, 99.0))
    cx = int(np.clip(round(float(poly[:, 0].mean())), 0, w - 1))
    cy = int(np.clip(round(float(poly[:, 1].mean())), 0, h - 1))
    center_val = float(temp_map_c[cy, cx])
    return center_val if math.isfinite(center_val) else float(ambient_fallback_c + 24.0)


def _compute_reference_median_temp(
    temp_map_c: np.ndarray,
    fault_mask: np.ndarray,
    poly_int: np.ndarray,
    all_fault_boxes_thermal_px: Optional[np.ndarray],
    ambient_fallback_c: float,
) -> float:
    h, w = temp_map_c.shape[:2]
    ref_mask = np.zeros((h, w), dtype=np.uint8)
    x1, y1 = int(poly_int[:, 0].min()), int(poly_int[:, 1].min())
    x2, y2 = int(poly_int[:, 0].max()), int(poly_int[:, 1].max())
    pad_x = max(int((x2 - x1) * 2.5), 40)
    pad_y = max(int((y2 - y1) * 2.5), 40)
    ref_mask[max(0, y1 - pad_y) : min(h, y2 + pad_y), max(0, x1 - pad_x) : min(w, x2 + pad_x)] = 1

    if all_fault_boxes_thermal_px is not None and len(all_fault_boxes_thermal_px) > 0:
        for b in all_fault_boxes_thermal_px:
            bi = np.round(np.asarray(b, dtype=np.float64).reshape(-1, 2)).astype(np.int32)
            bi[:, 0] = np.clip(bi[:, 0], 0, w - 1)
            bi[:, 1] = np.clip(bi[:, 1], 0, h - 1)
            cv2.fillPoly(ref_mask, [bi], 0)
    else:
        ref_mask[fault_mask == 1] = 0

    ref_vals = temp_map_c[ref_mask == 1]
    ref_vals = ref_vals[np.isfinite(ref_vals)]
    if ref_vals.size < 25:
        ref_vals = temp_map_c[fault_mask == 0]
        ref_vals = ref_vals[np.isfinite(ref_vals)]
    if ref_vals.size == 0:
        return float(ambient_fallback_c + 12.0)

    q25 = float(np.percentile(ref_vals, 25.0))
    q85 = float(np.percentile(ref_vals, 85.0))
    panel_band = ref_vals[(ref_vals >= q25) & (ref_vals <= q85)]
    return float(np.median(panel_band)) if panel_band.size > 0 else float(np.median(ref_vals))


def extract_fault_temperatures_from_map(
    temp_map_c: Optional[np.ndarray],
    fault_corners_thermal_px: np.ndarray,
    all_fault_boxes_thermal_px: Optional[np.ndarray] = None,
    ambient_fallback_c: float = 32.0,
) -> Tuple[float, float, float]:
    """
    Trích xuất chính xác `(temp_max_c, temp_median_ref_c, temp_delta_measured_c)` từ ma trận nhiệt độ
    thực `float32` (512x640, °C) giải mã bởi `DJI Thermal SDK (dirp)`:
      - `temp_max_c`: Giá trị cực đại (99.5th percentile để chống nhiễu 1 pixel chết) bên trong tứ giác lỗi.
      - `temp_median_ref_c`: Trung vị nhiệt độ vùng tấm pin khỏe mạnh tham chiếu xung quanh (loại trừ
        các hộp lỗi và phần nền ngoài dải phân vị [15%, 90%]).
      - `temp_delta_measured_c = max(0.0, temp_max_c - temp_median_ref_c)`.
    """
    if temp_map_c is None or temp_map_c.size == 0:
        t_med = float(ambient_fallback_c + 12.0)
        t_max = t_med + 12.0
        return round(t_max, 2), round(t_med, 2), round(t_max - t_med, 2)

    h, w = temp_map_c.shape[:2]
    poly = np.asarray(fault_corners_thermal_px, dtype=np.float64).reshape(-1, 2)
    poly_int = np.round(poly).astype(np.int32)
    poly_int[:, 0] = np.clip(poly_int[:, 0], 0, w - 1)
    poly_int[:, 1] = np.clip(poly_int[:, 1], 0, h - 1)

    fault_mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(fault_mask, [poly_int], 1)

    t_max = _compute_fault_max_temp(temp_map_c, fault_mask, poly, ambient_fallback_c)
    t_med = _compute_reference_median_temp(
        temp_map_c, fault_mask, poly_int, all_fault_boxes_thermal_px, ambient_fallback_c
    )

    if not math.isfinite(t_max) or not math.isfinite(t_med):
        t_med = float(ambient_fallback_c + 12.0)
        t_max = t_med + 12.0

    delta_t = max(0.0, t_max - t_med)
    return round(t_max, 2), round(t_med, 2), round(delta_t, 2)


from spatial_grid_index.geometry_utils import letterbox_bgr as _letterbox_bgr
from spatial_grid_index.geometry_utils import xywhr_to_xyxyxyxy as _shared_xywhr_to_xyxyxyxy


def _xywhr_to_xyxyxyxy(xywhr: np.ndarray) -> np.ndarray:
    return _shared_xywhr_to_xyxyxyxy(xywhr, dtype=np.float64)


class _OnnxObbRunner:
    """
    Bộ suy luận YOLO11-OBB thuần ONNX Runtime (không cần PyTorch / Ultralytics trong container runtime).
    Hỗ trợ cả mô hình 1 lớp (`AI 2A`) và đa lớp (`AI 2B` 4 lớp lỗi nhiệt).
    """

    def __init__(
        self,
        onnx_path: str | Path,
        imgsz: int,
        conf: float,
        iou_thres: float = 0.45,
        max_det: int = 1000,
    ) -> None:
        import onnxruntime as ort

        self.onnx_path = Path(onnx_path)
        self.imgsz = int(imgsz)
        self.conf = float(conf)
        self.iou_thres = float(iou_thres)
        self.max_det = int(max_det)

        sess_opts = ort.SessionOptions()
        sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        avail = ort.get_available_providers()
        providers = (
            ["CUDAExecutionProvider", "CPUExecutionProvider"]
            if "CUDAExecutionProvider" in avail
            else ["CPUExecutionProvider"]
        )
        self.session = ort.InferenceSession(str(self.onnx_path), sess_options=sess_opts, providers=providers)
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.input_dtype = np.float16 if "float16" in inp.type else np.float32

    def _predict_one(self, img_bgr: np.ndarray) -> Tuple[np.ndarray, List[int], List[float]]:
        padded, ratio, (pad_w, pad_h) = _letterbox_bgr(img_bgr, new_shape=self.imgsz)
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        tensor = np.ascontiguousarray(np.transpose(rgb, (2, 0, 1))[None, ...], dtype=np.float32) / 255.0
        if self.input_dtype == np.float16:
            tensor = tensor.astype(np.float16)

        raw_out = self.session.run(None, {self.input_name: tensor})[0]
        preds = np.asarray(raw_out, dtype=np.float32)
        if preds.ndim == 3:
            preds = preds[0]
        preds = preds.T
        if preds.shape[1] < 6:
            return np.empty((0, 4, 2), dtype=np.float64), [], []

        num_classes = preds.shape[1] - 5
        scores_mat = preds[:, 4 : 4 + num_classes]
        if num_classes == 1:
            cls_ids_all = np.zeros(len(preds), dtype=np.int64)
            scores = scores_mat[:, 0]
        else:
            cls_ids_all = np.argmax(scores_mat, axis=1)
            scores = scores_mat[np.arange(len(preds)), cls_ids_all]

        mask = scores >= self.conf
        if not np.any(mask):
            return np.empty((0, 4, 2), dtype=np.float64), [], []

        preds = preds[mask]
        scores = scores[mask]
        cls_ids_all = cls_ids_all[mask]

        if len(scores) > 3000:
            top_idx = np.argsort(scores)[::-1][:3000]
            preds = preds[top_idx]
            scores = scores[top_idx]
            cls_ids_all = cls_ids_all[top_idx]

        xywh = preds[:, :4]
        angles_rad = preds[:, -1]
        angles_deg = angles_rad * (180.0 / np.pi)
        # Class-aware NMS (cộng offset cls_id * max_wh để không xóa mất lỗi lớp thứ 2 trên cùng 1 tấm pin)
        max_wh = 7680.0 if num_classes > 1 else 0.0
        rotated_boxes = [
            ((float(cx) + float(cid) * max_wh, float(cy) + float(cid) * max_wh), (float(w), float(h)), float(ang))
            for (cx, cy, w, h), ang, cid in zip(xywh, angles_deg, cls_ids_all)
        ]
        keep = cv2.dnn.NMSBoxesRotated(rotated_boxes, scores.tolist(), self.conf, self.iou_thres)
        if len(keep) == 0:
            return np.empty((0, 4, 2), dtype=np.float64), [], []

        keep_idx = np.asarray(keep, dtype=np.int64).reshape(-1)
        if len(keep_idx) > self.max_det:
            sub_order = np.argsort(scores[keep_idx])[::-1][: self.max_det]
            keep_idx = keep_idx[sub_order]

        kept_xywhr = np.column_stack([xywh[keep_idx], angles_rad[keep_idx]])
        corners = _xywhr_to_xyxyxyxy(kept_xywhr)
        orig_h, orig_w = img_bgr.shape[:2]
        corners[..., 0] = np.clip((corners[..., 0] - pad_w) / ratio, 0.0, float(orig_w))
        corners[..., 1] = np.clip((corners[..., 1] - pad_h) / ratio, 0.0, float(orig_h))
        return corners, [int(c) for c in cls_ids_all[keep_idx].tolist()], [float(s) for s in scores[keep_idx].tolist()]

    def predict_batch(self, imgs: Sequence[np.ndarray]) -> List[Tuple[np.ndarray, List[int], List[float]]]:
        return [self._predict_one(img) for img in imgs]


class _UltralyticsObbRunner:
    """Bộ suy luận dự phòng cho trọng số PyTorch (`.pt`) trên máy phát triển."""

    def __init__(self, weights_path: str | Path, imgsz: int, conf: float) -> None:
        from ultralytics import YOLO

        self.model = YOLO(str(weights_path), task="obb")
        self.imgsz = int(imgsz)
        self.conf = float(conf)

    def predict_batch(self, imgs: Sequence[np.ndarray]) -> List[Tuple[np.ndarray, List[int], List[float]]]:
        res_list = self.model.predict(
            source=list(imgs),
            imgsz=self.imgsz,
            conf=self.conf,
            rect=False,
            verbose=False,
        )
        out: List[Tuple[np.ndarray, List[int], List[float]]] = []
        for res in res_list:
            if res is None or getattr(res, "obb", None) is None or len(res.obb) == 0:
                out.append((np.empty((0, 4, 2), dtype=np.float64), [], []))
            else:
                pts = res.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64)
                cls_ids = [int(c) for c in res.obb.cls.detach().cpu().numpy().tolist()]
                confs = [float(c) for c in res.obb.conf.detach().cpu().numpy().tolist()]
                out.append((pts, cls_ids, confs))
        return out


ONNX_EXT = ".onnx"
PT_EXT = ".pt"


def _build_obb_runner(weights_path: str | Path, imgsz: int, conf: float) -> Any:
    p = Path(weights_path)
    if p.suffix.lower() == ONNX_EXT:
        return _OnnxObbRunner(p, imgsz=imgsz, conf=conf)
    return _UltralyticsObbRunner(p, imgsz=imgsz, conf=conf)


@dataclass
class _DecodedPairPacket:
    """Gói dữ liệu trung gian từ Giai đoạn 1 (ThreadPool I/O + libdirp) -> Giai đoạn 2 (Batch AI)."""

    pair_meta: Dict[str, Any]
    rgb_img: Optional[np.ndarray]
    rgb_size: Tuple[int, int]
    thermal_img: Optional[np.ndarray]
    temp_map_c: Optional[np.ndarray]
    d_along_m: float
    decode_ms: float


@dataclass
class _InferredPairPacket:
    """Gói dữ liệu trung gian từ Giai đoạn 2 (Batch AI 2A+2B) -> Giai đoạn 3 (Mapping + Hungarian)."""

    pair_meta: Dict[str, Any]
    rgb_size: Tuple[int, int]
    panel_obbs_px: np.ndarray  # (N, 4, 2)
    panel_confs: np.ndarray  # (N,)
    fault_obbs_px: np.ndarray  # (M, 4, 2)
    fault_classes: List[int]
    fault_confs: List[float]
    temp_map_c: Optional[np.ndarray]
    d_along_m: float
    infer_ms: float
    rgb_img: Optional[np.ndarray] = None
    thermal_img: Optional[np.ndarray] = None


@dataclass
class RealAIPipelineConfig:
    """Cấu hình tùy chọn cho đường ống RealAIStripPipeline."""

    io_workers: int = 4
    batch_size: int = 4
    ai2a_conf: float = 0.35
    ai2b_conf: float = 0.35
    ai2a_imgsz: int = 1024
    ai2b_imgsz: int = 640
    use_dynamic_ironbow_for_agc: bool = False
    auto_dynamic_ironbow_on_saturated_agc: bool = True
    crop_output_dir: Optional[str | Path] = None
    min_observations_for_auto_verify: int = 1
    max_cached_fault_frames: int = 16
    allowed_data_roots: Optional[Sequence[Path]] = None


_DIRP_DECODER_LOCK = threading.Lock()


class RealAIStripPipeline:
    """
    Đường ống xử lý dải bay thật (`WORKER_MODE=REAL_AI`) theo kiến trúc Producer–Consumer 3 Giai đoạn:
      - Stage 1 (ThreadPool): Giải mã R-JPEG 16-bit `DJI Thermal SDK (dirp)` + nạp ảnh `_W.JPG` & `_T.JPG`.
      - Stage 2 (Batch AI):   Suy luận theo lô `AI 2A` (RGB OBB) + `AI 2B` (Thermal 4-class OBB)
                              trên PyTorch (`.pt`) hoặc `ONNX Runtime` (`.onnx`).
      - Stage 3 (Geo + Sync): `DualSensorAligner` -> `BidirectionalStripHomographyProjector`
                              -> `DualThresholdHungarianMatcher` -> `MultiViewObservationAggregator`.
    """

    def __init__(
        self,
        grid_index: SpatialGridIndex,
        ai2a_weights_path: str | Path,
        ai2b_weights_path: str | Path,
        zh20t_aligner_json: str | Path,
        m2ea_aligner_json: Optional[str | Path] = None,
        config: Optional[RealAIPipelineConfig] = None,
    ) -> None:
        cfg = config or RealAIPipelineConfig()
        self.grid_index = grid_index
        self.io_workers = int(max(1, cfg.io_workers))
        self.batch_size = int(max(1, cfg.batch_size))
        self.ai2a_conf = float(cfg.ai2a_conf)
        self.ai2b_conf = float(cfg.ai2b_conf)
        self.ai2a_imgsz = int(cfg.ai2a_imgsz)
        self.ai2b_imgsz = int(cfg.ai2b_imgsz)
        self.use_dynamic_ironbow_for_agc = bool(cfg.use_dynamic_ironbow_for_agc)
        self.auto_dynamic_ironbow_on_saturated_agc = bool(cfg.auto_dynamic_ironbow_on_saturated_agc)
        self.crop_output_dir = cfg.crop_output_dir
        self.max_cached_fault_frames = int(max(0, cfg.max_cached_fault_frames))
        self.allowed_data_roots = (
            [Path(r).resolve() for r in cfg.allowed_data_roots]
            if cfg.allowed_data_roots is not None
            else None
        )

        self.ai2a_model = _build_obb_runner(ai2a_weights_path, imgsz=self.ai2a_imgsz, conf=self.ai2a_conf)
        self.ai2b_model = _build_obb_runner(ai2b_weights_path, imgsz=self.ai2b_imgsz, conf=self.ai2b_conf)
        self.dirp_decoder = DJIDirpDecoder()

        safe_zh20t_json = self._validate_config_path(zh20t_aligner_json, "zh20t_aligner_json")
        self.aligners: Dict[str, DualSensorAligner] = {
            "DJI_ZH20T": DualSensorAligner.from_json(safe_zh20t_json),
        }
        if m2ea_aligner_json:
            safe_m2ea_json = self._validate_config_path(m2ea_aligner_json, "m2ea_aligner_json")
            if safe_m2ea_json.exists():
                self.aligners["DJI_M2EA"] = DualSensorAligner.from_json(safe_m2ea_json)

        self.strip_projector = BidirectionalStripHomographyProjector(grid_index=self.grid_index)
        self.hungarian_matcher = DualThresholdHungarianMatcher(grid_index=self.grid_index)
        self.multiview_agg = MultiViewObservationAggregator(
            min_observations_for_auto_verify=int(max(1, cfg.min_observations_for_auto_verify)),
        )

    def _validate_config_path(self, raw_path: str | Path, label: str) -> Path:
        raw_str = str(raw_path)
        if "\x00" in raw_str:
            raise ValueError(f"Đường dẫn cấu hình {label} không hợp lệ: {raw_path!r}")
        resolved = Path(raw_path).resolve()
        repo_root = _REPO_ROOT.resolve()
        app_root = Path("/app").resolve() if Path("/app").exists() else repo_root
        if not (resolved.is_relative_to(repo_root) or resolved.is_relative_to(app_root)):
            raise ValueError(f"Đường dẫn cấu hình {label} nằm ngoài thư mục cho phép: {resolved}")
        return resolved

    def _decode_thermal_temp_map(
        self,
        thermal_path: str,
        pair: Dict[str, Any],
        env_params: Dict[str, Any],
    ) -> Optional[np.ndarray]:
        t_env = ThermalEnvParams(
            recorded_agl_m=float(pair.get("recorded_agl_m", 31.0)),
            emissivity=float(env_params.get("emissivity", 0.85)),
            relative_humidity_pct=float(env_params.get("relative_humidity_pct", 70.0)),
            reflected_temp_c=float(env_params.get("reflected_temp_c", 5.0)),
        )
        allow_fallback = os.environ.get("ALLOW_DIRP_SIMULATION", "0") == "1"
        try:
            with _DIRP_DECODER_LOCK:
                temp_map_c, meta = self.dirp_decoder.measure_celsius(
                    str(thermal_path),
                    env=t_env,
                    allow_physics_fallback=allow_fallback,
                )
            backend_name = meta.get("decoder_backend") if isinstance(meta, dict) else None
            if backend_name not in (None, "DJI_DIRP_NATIVE_SDK", "dji_dirp_native", "native"):
                logger.error(
                    "CẢNH BÁO: Ảnh %s đang dùng chế độ mô phỏng nhiệt (%s) thay vì libdirp gốc!",
                    thermal_path,
                    backend_name,
                )
            return temp_map_c
        except Exception as exc:
            logger.warning("Không thể giải mã nhiệt độ R-JPEG %s: %s", thermal_path, exc)
            return None

    @staticmethod
    def _extract_intershutter_displacement(rgb_path: Optional[str], thermal_path: Optional[str]) -> float:
        if not (rgb_path and thermal_path and Path(rgb_path).exists() and Path(thermal_path).exists()):
            return 0.0
        try:
            d_along_m, _ = extract_pair_intershutter_displacement_m(rgb_path, thermal_path)
            return float(d_along_m)
        except Exception:
            return 0.0

    def _validate_pair_paths(self, rgb_path: Optional[str], thermal_path: Optional[str]) -> None:
        if self.allowed_data_roots is None:
            return
        if rgb_path:
            validate_path_in_jail(str(rgb_path), self.allowed_data_roots)
        if thermal_path:
            validate_path_in_jail(str(thermal_path), self.allowed_data_roots)

    def _decode_thermal_channel(
        self,
        thermal_path: Optional[str],
        pair: Dict[str, Any],
        env_params: Dict[str, Any],
    ) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        if not (thermal_path and Path(thermal_path).exists()):
            return None, None
        thermal_img = imread_unicode(thermal_path)
        temp_map_c = self._decode_thermal_temp_map(thermal_path, pair, env_params)
        is_agc_saturated = (
            thermal_img is not None
            and self.auto_dynamic_ironbow_on_saturated_agc
            and float(np.median(cv2.cvtColor(thermal_img, cv2.COLOR_BGR2GRAY))) > 155.0
        )
        if (self.use_dynamic_ironbow_for_agc or is_agc_saturated) and temp_map_c is not None:
            thermal_img = render_dynamic_ironbow_from_celsius(temp_map_c, p_low=20.0, p_high=99.7)
        return thermal_img, temp_map_c

    def _decode_one_pair(
        self,
        pair: Dict[str, Any],
        env_params: Dict[str, Any],
    ) -> _DecodedPairPacket:
        t0 = time.perf_counter()
        rgb_path = pair.get("rgb_path")
        thermal_path = pair.get("thermal_path")
        self._validate_pair_paths(rgb_path, thermal_path)

        has_rgb = bool(rgb_path and Path(rgb_path).exists())
        rgb_img = imread_unicode(rgb_path) if has_rgb else None
        rgb_size = (int(rgb_img.shape[1]), int(rgb_img.shape[0])) if rgb_img is not None else (4056, 3040)
        thermal_img, temp_map_c = self._decode_thermal_channel(thermal_path, pair, env_params)
        d_along_m = self._extract_intershutter_displacement(rgb_path, thermal_path)

        return _DecodedPairPacket(
            pair_meta=pair,
            rgb_img=rgb_img,
            rgb_size=rgb_size,
            thermal_img=thermal_img,
            temp_map_c=temp_map_c,
            d_along_m=d_along_m,
            decode_ms=(time.perf_counter() - t0) * 1000.0,
        )

    @staticmethod
    def _extract_obb_from_result(res: Any) -> Tuple[np.ndarray, List[int], List[float]]:
        if res is None or getattr(res, "obb", None) is None or len(res.obb) == 0:
            return np.empty((0, 4, 2), dtype=np.float64), [], []
        pts = res.obb.xyxyxyxy.detach().cpu().numpy().astype(np.float64)
        cls_ids = [int(c) for c in res.obb.cls.detach().cpu().numpy().tolist()]
        confs = [float(c) for c in res.obb.conf.detach().cpu().numpy().tolist()]
        return pts, cls_ids, confs

    def _infer_batch(self, batch: Sequence[_DecodedPairPacket]) -> List[_InferredPairPacket]:
        t0 = time.perf_counter()
        rgb_indices = [i for i, p in enumerate(batch) if p.rgb_img is not None]
        therm_indices = [i for i, p in enumerate(batch) if p.thermal_img is not None]

        rgb_preds: Dict[int, Tuple[np.ndarray, List[float]]] = {}
        if rgb_indices:
            rgb_imgs = [batch[i].rgb_img for i in rgb_indices]
            res_list = self.ai2a_model.predict_batch(rgb_imgs)
            for idx, (pts, _, confs) in zip(rgb_indices, res_list):
                rgb_preds[idx] = (pts, confs)

        therm_preds: Dict[int, Tuple[np.ndarray, List[int], List[float]]] = {}
        if therm_indices:
            therm_imgs = [batch[i].thermal_img for i in therm_indices]
            res_list = self.ai2b_model.predict_batch(therm_imgs)
            for idx, item in zip(therm_indices, res_list):
                therm_preds[idx] = item

        per_item_ms = ((time.perf_counter() - t0) * 1000.0) / max(len(batch), 1)
        out: List[_InferredPairPacket] = []
        for i, pkt in enumerate(batch):
            p_boxes, p_confs = rgb_preds.get(i, (np.empty((0, 4, 2), dtype=np.float64), []))
            f_boxes, f_cls, f_confs = therm_preds.get(i, (np.empty((0, 4, 2), dtype=np.float64), [], []))
            has_faults = len(f_boxes) > 0 and self.crop_output_dir is not None
            out.append(
                _InferredPairPacket(
                    pair_meta=pkt.pair_meta,
                    rgb_size=pkt.rgb_size,
                    panel_obbs_px=p_boxes,
                    panel_confs=np.asarray(p_confs, dtype=np.float64),
                    fault_obbs_px=f_boxes,
                    fault_classes=f_cls,
                    fault_confs=f_confs,
                    temp_map_c=pkt.temp_map_c,
                    d_along_m=pkt.d_along_m,
                    infer_ms=per_item_ms,
                    # Không giữ ảnh full-frame RGB 4056x3040 (~37 MB/ảnh) trên RAM qua Stage 2;
                    # Stage 3 multiview_agg chỉ đọc 1 lần đúng ảnh best_image_pair_id thắng cuộc.
                    rgb_img=None,
                    thermal_img=pkt.thermal_img if has_faults else None,
                )
            )
        return out

    @staticmethod
    def _build_strip_frame_inputs(
        ordered: Sequence[_InferredPairPacket],
        camera_model: str,
    ) -> List[StripFrameInput]:
        return [
            StripFrameInput(
                image_pair_id=str(pkt.pair_meta["image_pair_id"]),
                strip_sequence_idx=int(pkt.pair_meta.get("strip_sequence_idx", 0)),
                rgb_size=pkt.rgb_size,
                gps_x_utm=float(pkt.pair_meta["gps_x_utm"]),
                gps_y_utm=float(pkt.pair_meta["gps_y_utm"]),
                recorded_agl_m=float(pkt.pair_meta.get("recorded_agl_m", 31.0)),
                gimbal_yaw=float(pkt.pair_meta.get("gimbal_yaw", 0.0)),
                gimbal_pitch=float(pkt.pair_meta.get("gimbal_pitch", -90.0)),
                lrf_target_distance_m=pkt.pair_meta.get("lrf_target_distance_m"),
                rtk_fix_flag=int(pkt.pair_meta.get("rtk_fix_flag", 50)),
                dewarp_applied_in_camera=bool(pkt.pair_meta.get("dewarp_applied_in_camera", True)),
                dewarp_params=pkt.pair_meta.get("dewarp_params"),
                panel_obbs_px=pkt.panel_obbs_px,
                panel_confs=pkt.panel_confs,
                camera_model=camera_model,
                rgb_path=pkt.pair_meta.get("rgb_path"),
            )
            for pkt in ordered
        ]

    def _collect_packet_fault_observations(
        self,
        pkt: _InferredPairPacket,
        fr: Any,
        aligner: DualSensorAligner,
        *,
        campaign_id: str,
        plant_code: str,
        irradiance_wm2: float,
        ambient_c: float,
    ) -> List[RawFaultObservation]:
        m = pkt.pair_meta
        pair_id = str(m["image_pair_id"])
        rec_agl = float(m.get("recorded_agl_m", 31.0))
        aligned_faults = aligner.align_faults_to_rgb_panels(
            thermal_fault_boxes_px=pkt.fault_obbs_px,
            thermal_fault_classes=pkt.fault_classes,
            thermal_fault_confs=pkt.fault_confs,
            rgb_panel_boxes_px=pkt.panel_obbs_px,
            rgb_panel_confs=pkt.panel_confs.tolist(),
            recorded_agl_m=rec_agl,
            d_along_m=pkt.d_along_m,
            options=FaultAlignmentOptions(
                rgb_size=pkt.rgb_size,
                dewarp_applied_in_camera=bool(m.get("dewarp_applied_in_camera", True)),
                dewarp_params=m.get("dewarp_params"),
            ),
        )
        _, h_t2r, _ = aligner.get_homography(recorded_agl_m=rec_agl, d_along_m=pkt.d_along_m)

        det_list: List[ProjectedDetectionUTM] = []
        det_aux: List[Tuple[Any, np.ndarray, Optional[np.ndarray]]] = []
        for af in aligned_faults:
            t_corners = np.asarray(af.thermal_corners_px, dtype=np.float64)
            if (
                af.is_matched
                and af.matched_rgb_panel_idx is not None
                and af.matched_rgb_panel_idx < len(fr.refined_panel_corners_utm)
            ):
                utm_corners = np.asarray(fr.refined_panel_corners_utm[af.matched_rgb_panel_idx], dtype=np.float64)
                utm_center = tuple(float(v) for v in fr.refined_panel_centers_utm[af.matched_rgb_panel_idx])
                rgb_corners = np.asarray(af.matched_rgb_panel_corners_px, dtype=np.float64)
            else:
                utm_corners = project_thermal_fault_to_utm(t_corners, h_t2r, fr.homography_px_to_utm)
                utm_center = (float(utm_corners[:, 0].mean()), float(utm_corners[:, 1].mean()))
                rgb_corners = np.asarray(af.projected_rgb_corners_px, dtype=np.float64)

            det_list.append(
                ProjectedDetectionUTM(
                    det_idx=af.fault_index,
                    corners_utm=utm_corners,
                    centroid_utm=utm_center,
                    confidence=af.fault_confidence,
                    fault_class=af.fault_class_name,
                    dist_to_image_center_px=af.dist_to_image_center_px,
                )
            )
            det_aux.append((af, utm_corners, rgb_corners))

        h_summary = self.hungarian_matcher.match_frame(
            plant_code=plant_code,
            detections=det_list,
            frame_aisle_intrusion_rate=fr.aisle_intrusion_rate,
            frame_qc_flag_pending=fr.qc_flag_pending,
            irradiance_wm2=irradiance_wm2,
            enforce_irradiance_qc=True,
        )

        observations: List[RawFaultObservation] = []
        for (af, utm_corners, rgb_corners), hm in zip(det_aux, h_summary.matches):
            t_corners = np.asarray(af.thermal_corners_px, dtype=np.float64)
            t_max, t_med, dt_meas = extract_fault_temperatures_from_map(
                temp_map_c=pkt.temp_map_c,
                fault_corners_thermal_px=t_corners,
                all_fault_boxes_thermal_px=pkt.fault_obbs_px,
                ambient_fallback_c=ambient_c,
            )
            observations.append(
                RawFaultObservation(
                    campaign_id=campaign_id,
                    image_pair_id=pair_id,
                    strip_sequence_idx=int(m.get("strip_sequence_idx", 0)),
                    fault_class=af.fault_class_name,
                    confidence=float(af.fault_confidence),
                    temp_max_c=t_max,
                    temp_median_ref_c=t_med,
                    temp_delta_measured_c=dt_meas,
                    dist_to_image_center_px=float(af.dist_to_image_center_px),
                    bbox_thermal_px=bbox_dict_from_corners(t_corners),
                    projected_centroid_utm=(float(utm_corners[:, 0].mean()), float(utm_corners[:, 1].mean())),
                    projected_corners_utm=utm_corners,
                    module_id=hm.module_id,
                    mvt_id=hm.mvt_id,
                    spatial_iou=float(hm.spatial_iou),
                    centroid_error_cm=float(hm.centroid_error_cm),
                    hungarian_margin=float(hm.hungarian_margin),
                    anchoring_mode=fr.anchoring_mode,
                    frame_qc_status=hm.qc_status,
                    frame_qc_reasons=list(hm.qc_reasons),
                    frame_aisle_intrusion_rate=float(fr.aisle_intrusion_rate),
                    rgb_corners_px=rgb_corners,
                    thermal_corners_px=t_corners,
                    rgb_path=m.get("rgb_path"),
                    thermal_path=m.get("thermal_path"),
                    irradiance_wm2=irradiance_wm2,
                )
            )
        return observations

    def _build_preloaded_crop_images(
        self, ordered: Sequence[_InferredPairPacket]
    ) -> Dict[str, Optional[np.ndarray]]:
        preloaded_images: Dict[str, Optional[np.ndarray]] = {}
        if self.crop_output_dir is None or self.max_cached_fault_frames <= 0:
            return preloaded_images
        cached_frames = 0
        for pkt in ordered:
            if len(pkt.fault_obbs_px) == 0:
                continue
            if cached_frames >= self.max_cached_fault_frames:
                break
            m = pkt.pair_meta
            if pkt.rgb_img is not None and m.get("rgb_path"):
                preloaded_images[str(Path(str(m["rgb_path"])))] = pkt.rgb_img
            if pkt.thermal_img is not None and m.get("thermal_path"):
                preloaded_images[str(Path(str(m["thermal_path"])))] = pkt.thermal_img
            cached_frames += 1
        return preloaded_images

    def _run_stage3_mapping_and_aggregation(
        self,
        job: Dict[str, Any],
        inferred_packets: Sequence[_InferredPairPacket],
    ) -> Tuple[MultiViewAggregationSummary, Dict[str, Any]]:
        t0 = time.perf_counter()
        campaign_id = str(job["campaign_id"])
        plant_code = str(job["plant_code"]).upper()
        camera_model = str(job.get("uav_camera_model", "DJI_ZH20T"))
        strip_id = str(job.get("strip_id", "STRIP_UNKNOWN"))
        env_params = job.get("env_params", {})
        irradiance_wm2 = float(env_params.get("irradiance_wm2", 850.0))
        ambient_c = float(env_params.get("ambient_temp_c", 32.0))

        ordered = sorted(inferred_packets, key=lambda p: int(p.pair_meta.get("strip_sequence_idx", 0)))
        strip_frames = self._build_strip_frame_inputs(ordered, camera_model)

        # Chiếu toàn dải bay bằng Quy trình 3 Bước Đầu việc 4.2
        strip_proj = self.strip_projector.project_strip(
            plant_code=plant_code,
            strip_id=strip_id,
            frames=strip_frames,
        )
        frame_res_by_id = {fr.image_pair_id: fr for fr in strip_proj.frames}
        aligner = self.aligners.get(camera_model, self.aligners["DJI_ZH20T"])

        raw_observations: List[RawFaultObservation] = []
        for pkt in ordered:
            if len(pkt.fault_obbs_px) == 0:
                continue
            fr = frame_res_by_id.get(str(pkt.pair_meta["image_pair_id"]))
            if fr is None:
                continue
            raw_observations.extend(
                self._collect_packet_fault_observations(
                    pkt,
                    fr,
                    aligner,
                    campaign_id=campaign_id,
                    plant_code=plant_code,
                    irradiance_wm2=irradiance_wm2,
                    ambient_c=ambient_c,
                )
            )

        preloaded_images = self._build_preloaded_crop_images(ordered)
        try:
            agg_summary = self.multiview_agg.aggregate(
                observations=raw_observations,
                campaign_id=campaign_id,
                irradiance_wm2=irradiance_wm2,
                crop_output_dir=self.crop_output_dir,
                preloaded_images=preloaded_images if preloaded_images else None,
            )
        finally:
            preloaded_images.clear()
            for pkt in ordered:
                pkt.rgb_img = None
                pkt.thermal_img = None
        stage3_ms = (time.perf_counter() - t0) * 1000.0
        diag = {
            "anchoring_mode": strip_proj.anchoring_mode,
            "mean_aisle_intrusion_rate": strip_proj.mean_aisle_intrusion_rate,
            "cross_frame_id_agreement_pct": strip_proj.cross_frame_id_agreement_pct,
            "stage3_mapping_ms": round(stage3_ms, 2),
        }
        return agg_summary, diag

    @staticmethod
    def _put_with_cancel(
        q_decoded: queue.Queue[Optional[_DecodedPairPacket]],
        item: Optional[_DecodedPairPacket],
        stop_event: threading.Event,
    ) -> bool:
        while not stop_event.is_set():
            try:
                q_decoded.put(item, timeout=0.2)
                return True
            except queue.Full:
                continue
        return False

    @staticmethod
    def _put_sentinel_best_effort(
        q_decoded: queue.Queue[Optional[_DecodedPairPacket]],
        stop_event: threading.Event,
    ) -> None:
        if not stop_event.is_set():
            RealAIStripPipeline._put_with_cancel(q_decoded, None, stop_event)
            return
        try:
            q_decoded.put_nowait(None)
        except queue.Full:
            pass

    @staticmethod
    def _drain_queue(q_decoded: queue.Queue[Optional[_DecodedPairPacket]]) -> None:
        while True:
            try:
                q_decoded.get_nowait()
            except queue.Empty:
                break

    @staticmethod
    def _cancel_pending_futures(futures: Sequence[Any]) -> None:
        for pending in futures:
            pending.cancel()

    def _flush_stage2_batch(
        self,
        buf: List[_DecodedPairPacket],
        inferred_results: List[_InferredPairPacket],
    ) -> List[_DecodedPairPacket]:
        if buf:
            inferred_results.extend(self._infer_batch(buf))
        return []

    def _run_stage1_producer(
        self,
        pairs: List[Dict[str, Any]],
        env_params: Dict[str, Any],
        q_decoded: queue.Queue[Optional[_DecodedPairPacket]],
        stage_errors: queue.Queue[Exception],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        stop_event = cancel_event or threading.Event()
        try:
            with ThreadPoolExecutor(max_workers=self.io_workers) as pool:
                futures = [pool.submit(self._decode_one_pair, p, env_params) for p in pairs]
                for fut in futures:
                    if stop_event.is_set():
                        self._cancel_pending_futures(futures)
                        break
                    self._put_with_cancel(q_decoded, fut.result(), stop_event)
        except Exception as exc:
            stage_errors.put(exc)
            stop_event.set()
        finally:
            self._put_sentinel_best_effort(q_decoded, stop_event)

    def _run_stage2_consumer(
        self,
        q_decoded: queue.Queue[Optional[_DecodedPairPacket]],
        inferred_results: List[_InferredPairPacket],
        stage_errors: queue.Queue[Exception],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        stop_event = cancel_event or threading.Event()
        try:
            buf: List[_DecodedPairPacket] = []
            while not stop_event.is_set():
                try:
                    item = q_decoded.get(timeout=0.2)
                except queue.Empty:
                    continue
                if item is None:
                    self._flush_stage2_batch(buf, inferred_results)
                    break
                buf.append(item)
                if len(buf) >= self.batch_size:
                    buf = self._flush_stage2_batch(buf, inferred_results)
        except Exception as exc:
            stage_errors.put(exc)
            stop_event.set()
            self._drain_queue(q_decoded)

    def run_strip_pipelined(self, job: Dict[str, Any]) -> Tuple[MultiViewAggregationSummary, Dict[str, Any]]:
        """
        Thực thi Đường ống Producer–Consumer 3 Giai đoạn:
          Stage 1 (ThreadPool libdirp + I/O) -> Queue -> Stage 2 (Batch AI 2A+2B) -> Stage 3 (Geo+Hungarian+Agg).
        """
        t_start = time.perf_counter()
        pairs = list(job.get("image_pairs", []))
        env_params = job.get("env_params", {})
        if not pairs:
            return self.multiview_agg.aggregate([], campaign_id=str(job.get("campaign_id", ""))), {
                "pipeline_mode": "PRODUCER_CONSUMER_3STAGE",
                "total_ms": 0.0,
            }

        q_decoded: queue.Queue[Optional[_DecodedPairPacket]] = queue.Queue(maxsize=max(self.batch_size * 2, 8))
        inferred_results: List[_InferredPairPacket] = []
        stage_errors: queue.Queue[Exception] = queue.Queue()
        cancel_event = threading.Event()

        t_prod = threading.Thread(
            target=self._run_stage1_producer,
            args=(pairs, env_params, q_decoded, stage_errors, cancel_event),
            name="stage1-io-dirp",
            daemon=True,
        )
        t_cons = threading.Thread(
            target=self._run_stage2_consumer,
            args=(q_decoded, inferred_results, stage_errors, cancel_event),
            name="stage2-batch-ai",
            daemon=True,
        )
        t_prod.start()
        t_cons.start()
        t_prod.join()
        t_cons.join()

        if not stage_errors.empty():
            raise stage_errors.get_nowait()

        agg_summary, stage3_diag = self._run_stage3_mapping_and_aggregation(job, inferred_results)
        total_ms = (time.perf_counter() - t_start) * 1000.0
        stage3_diag["pipeline_mode"] = "PRODUCER_CONSUMER_3STAGE"
        stage3_diag["total_ms"] = round(total_ms, 2)
        stage3_diag["throughput_pairs_per_sec"] = round(len(pairs) / max(total_ms / 1000.0, 1e-6), 3)
        return agg_summary, stage3_diag

    def run_strip_sequential(self, job: Dict[str, Any]) -> Tuple[MultiViewAggregationSummary, Dict[str, Any]]:
        """
        Chế độ đối chứng chạy tuần tự 1 luồng (`batch=1`, không Producer-Consumer)
        dùng để đo mức tăng tốc của kiến trúc Producer-Consumer 3 giai đoạn trong Đầu việc 5.2B.
        """
        t_start = time.perf_counter()
        pairs = list(job.get("image_pairs", []))
        env_params = job.get("env_params", {})
        inferred_results: List[_InferredPairPacket] = []

        for pair in pairs:
            pkt = self._decode_one_pair(pair, env_params)
            inferred_results.extend(self._infer_batch([pkt]))

        agg_summary, stage3_diag = self._run_stage3_mapping_and_aggregation(job, inferred_results)
        total_ms = (time.perf_counter() - t_start) * 1000.0
        stage3_diag["pipeline_mode"] = "SEQUENTIAL_1THREAD"
        stage3_diag["total_ms"] = round(total_ms, 2)
        stage3_diag["throughput_pairs_per_sec"] = round(len(pairs) / max(total_ms / 1000.0, 1e-6), 3)
        return agg_summary, stage3_diag


def _resolve_align_json_path(
    env_var: str,
    filename: str,
    align_dir: Path,
    align_fallback_dir: Path,
    repo_root: Path,
    app_root: Path,
) -> Path:
    env_val = os.environ.get(env_var)
    if env_val:
        resolved = Path(env_val).resolve()
        if not (resolved.is_relative_to(repo_root) or resolved.is_relative_to(app_root)):
            raise ValueError(f"Biến môi trường {env_var} trỏ ra ngoài phạm vi cho phép: {resolved}")
        return resolved
    primary = align_dir / filename
    if primary.exists():
        return primary
    fallback = align_fallback_dir / filename
    if fallback.exists():
        return fallback
    return primary


def _get_or_init_real_ai_pipeline() -> RealAIStripPipeline:
    global _PIPELINE_INSTANCE
    if _PIPELINE_INSTANCE is not None:
        return _PIPELINE_INSTANCE

    weights_dir = Path(os.environ.get("SOLARGIS_WEIGHTS_DIR", str(_REPO_ROOT / "data" / "artifacts" / "weights" / "module2")))
    use_onnx_env = os.environ.get("USE_ONNX_RUNTIME", "1").lower() in ("1", "true", "yes")
    ext = ONNX_EXT if use_onnx_env else PT_EXT
    alt_ext = PT_EXT if ext == ONNX_EXT else ONNX_EXT
    ai2a_path = Path(os.environ.get("AI2A_WEIGHTS_PATH", str(weights_dir / f"ai2a_rgb_panel_yolo11s_obb_best{ext}")))
    ai2b_path = Path(os.environ.get("AI2B_WEIGHTS_PATH", str(weights_dir / f"ai2b_thermal_4class_yolo11s_obb_best{ext}")))
    if not ai2a_path.exists():
        ai2a_path = weights_dir / f"ai2a_rgb_panel_yolo11s_obb_best{alt_ext}"
    if not ai2b_path.exists():
        ai2b_path = weights_dir / f"ai2b_thermal_4class_yolo11s_obb_best{alt_ext}"

    align_dir = _REPO_ROOT / "data" / "artifacts" / "task3_2_dual_sensor_align"
    align_fallback_dir = _REPO_ROOT / "docs" / "report" / "task3_2_dual_sensor_align" / "metrics"

    repo_root = _REPO_ROOT.resolve()
    app_root = Path("/app").resolve() if Path("/app").exists() else repo_root

    zh20t_json = _resolve_align_json_path(
        "ZH20T_ALIGNER_JSON", "zh20t_dual_sensor_homography.json", align_dir, align_fallback_dir, repo_root, app_root
    )
    m2ea_json = _resolve_align_json_path(
        "M2EA_ALIGNER_JSON", "m2ea_dual_sensor_homography.json", align_dir, align_fallback_dir, repo_root, app_root
    )
    grid_source = os.environ.get("SPATIAL_GRID_SOURCE", str(_REPO_ROOT / "data" / "gpkg"))

    use_dyn_ironbow = os.environ.get("USE_DYNAMIC_IRONBOW_AGC", "0").lower() in ("1", "true", "yes")
    _PIPELINE_INSTANCE = RealAIStripPipeline(
        grid_index=SpatialGridIndex(grid_source),
        ai2a_weights_path=ai2a_path,
        ai2b_weights_path=ai2b_path,
        zh20t_aligner_json=zh20t_json,
        m2ea_aligner_json=m2ea_json,
        config=RealAIPipelineConfig(
            io_workers=int(os.environ.get("WORKER_IO_THREADS", "4")),
            batch_size=int(os.environ.get("WORKER_BATCH_SIZE", "4")),
            use_dynamic_ironbow_for_agc=use_dyn_ironbow,
            crop_output_dir=os.environ.get("SOLARGIS_CROPS_DIR", str(_REPO_ROOT / "data" / "crops")),
            min_observations_for_auto_verify=int(os.environ.get("MIN_OBS_AUTO_VERIFY", "1")),
            allowed_data_roots=get_allowed_data_roots(),
        ),
    )
    return _PIPELINE_INSTANCE


def _mock_detect_faults_for_strip(
    conn: psycopg.Connection, job: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Chế độ MOCK End-to-End (Tuần 3 - Đầu việc 3.3):
    Nhận lô 10 cặp ảnh mẫu của một dải bay (strip_id), truy vấn các tấm pin thật
    trong bảng `solar_modules` của nhà máy đó, tính ΔT_norm theo bức xạ G_POA
    trong `env_params`, sau đó UPSERT vào bảng `module_inspection_logs` để kích hoạt
    Trigger PostGIS `trg_sync_module_health_after_inspection` (kiểm tra MAX(flight_date)).
    """
    campaign_id = job["campaign_id"]
    plant_id = int(job["plant_id"])
    env_params = job.get("env_params", {})
    irradiance_wm2 = float(env_params.get("irradiance_wm2", 850.0))
    image_pairs = job.get("image_pairs", [])

    num_samples = max(1, min(len(image_pairs), 10))
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT mvt_id, module_id, ST_AsText(geom)
            FROM solar_modules
            WHERE plant_id = %s
            ORDER BY mvt_id ASC
            LIMIT %s
            """,
            (plant_id, num_samples),
        )
        sample_modules = cur.fetchall()

    if not sample_modules:
        logger.warning("Nhà máy plant_id=%s chưa có dữ liệu tấm pin trong solar_modules!", plant_id)
        return []

    fault_patterns: List[Tuple[str, int, str, float, float]] = [
        ("SingleHotSpot", 2, "MEDIUM", 54.8, 12.4),
        ("MultiHotSpot", 3, "HIGH", 64.2, 21.8),
        ("Bypass", 3, "HIGH", 68.5, 26.1),
        ("ModuleOpenCircuit", 3, "HIGH", 61.9, 19.5),
        ("SingleHotSpot", 2, "LOW", 51.2, 8.8),
    ]

    updated_modules: List[Dict[str, Any]] = []
    safe_irradiance = max(irradiance_wm2, 100.0)

    with conn.cursor() as cur:
        for idx, (mvt_id, module_id, geom_wkt) in enumerate(sample_modules):
            fault_cls, coa_cls, om_prio, t_max, dt_meas = fault_patterns[idx % len(fault_patterns)]
            exponent_x = get_iec_irradiance_exponent(fault_cls)
            dt_norm = round(compute_delta_t_normalized(dt_meas, safe_irradiance, exponent_x=exponent_x), 2)
            t_med = round(t_max - dt_meas, 2)
            best_pair_id = image_pairs[idx]["image_pair_id"] if idx < len(image_pairs) else None
            qc_status = "PENDING_QC" if idx == len(sample_modules) - 1 else "AUTO_VERIFIED"
            bbox_json = json.dumps({"x": 310, "y": 240, "w": 42, "h": 28, "angle_deg": 4.5})

            cur.execute(
                """
                INSERT INTO module_inspection_logs (
                    campaign_id, module_id, best_image_pair_id, observation_count,
                    fault_class, iec_coa_class, om_priority, confidence,
                    temp_max_c, temp_median_ref_c, temp_delta_measured_c, temp_delta_norm_1000wm2_c,
                    spatial_iou, centroid_error_cm, hungarian_margin,
                    anchoring_mode, qc_status, bbox_thermal_px, hotspot_geom
                )
                VALUES (
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    'BIDIRECTIONAL', %s, %s::jsonb, ST_GeomFromText(%s, 32649)
                )
                ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE SET
                    best_image_pair_id = EXCLUDED.best_image_pair_id,
                    observation_count = module_inspection_logs.observation_count + 1,
                    iec_coa_class = EXCLUDED.iec_coa_class,
                    om_priority = EXCLUDED.om_priority,
                    temp_max_c = GREATEST(module_inspection_logs.temp_max_c, EXCLUDED.temp_max_c),
                    temp_delta_measured_c = GREATEST(module_inspection_logs.temp_delta_measured_c, EXCLUDED.temp_delta_measured_c),
                    temp_delta_norm_1000wm2_c = EXCLUDED.temp_delta_norm_1000wm2_c,
                    qc_status = EXCLUDED.qc_status,
                    updated_at = NOW();
                """,
                (
                    campaign_id,
                    module_id,
                    best_pair_id,
                    3,
                    fault_cls,
                    coa_cls,
                    om_prio,
                    0.94,
                    t_max,
                    t_med,
                    dt_meas,
                    dt_norm,
                    0.87,
                    7.4,
                    0.31 if qc_status == "AUTO_VERIFIED" else 0.11,
                    qc_status,
                    bbox_json,
                    geom_wkt,
                ),
            )

            updated_modules.append(
                {
                    "mvt_id": int(mvt_id),
                    "module_id": module_id,
                    "fault_class": fault_cls,
                    "iec_coa_class": coa_cls,
                    "om_priority": om_prio,
                    "temp_delta_measured_c": dt_meas,
                    "temp_delta_norm_1000wm2_c": dt_norm,
                    "qc_status": qc_status,
                }
            )

        cur.execute(
            "UPDATE flight_campaigns SET status = 'COMPLETED' WHERE id = %s",
            (campaign_id,),
        )
    conn.commit()
    return updated_modules


AISLE_INTRUSION_WARNING_THRESHOLD = 0.08


def build_strip_qc_diagnostics(
    n_raw_observations: int,
    n_matched_raw: int,
    mean_aisle_intrusion_rate: Optional[float],
    aisle_threshold: float = AISLE_INTRUSION_WARNING_THRESHOLD,
) -> Dict[str, Any]:
    """
    Tổng hợp chỉ số QC dải bay (không phá ERD 7 bảng) để ngăn trường hợp
    nhà máy có `0` bản ghi lỗi ghép được (như TT12_39M: 1 quan sát ngoài lưới CAD,
    Aisle-Intrusion = 11,63% > 8%) biến mất im lặng trên giao diện O&M.
    """
    unmatched_count = max(0, int(n_raw_observations) - int(n_matched_raw))
    rate_val: Optional[float] = None
    if mean_aisle_intrusion_rate is not None and np.isfinite(float(mean_aisle_intrusion_rate)):
        rate_val = round(float(mean_aisle_intrusion_rate), 4)
    aisle_warning = bool(rate_val is not None and rate_val > float(aisle_threshold))

    warning_msg: Optional[str] = None
    if aisle_warning and unmatched_count > 0:
        warning_msg = (
            f"Cảnh báo QC dải bay: Aisle-Intrusion={rate_val * 100.0:.1f}% (>8%) và "
            f"{unmatched_count} quan sát ngoài lưới CAD không ghép được — "
            f"Cần bay thấp hơn (31–35m) hoặc bổ sung đa giác CAD .gpkg khu vực này."
        )
    elif aisle_warning:
        warning_msg = (
            f"Cảnh báo QC dải bay: Aisle-Intrusion={rate_val * 100.0:.1f}% (>8%) — "
            f"Độ lệch chiếu vượt ngưỡng, cần bay thấp hơn (31–35m) hoặc kiểm tra lưới CAD khu vực này."
        )
    elif unmatched_count > 0 and int(n_matched_raw) == 0:
        warning_msg = (
            f"Cảnh báo QC dải bay: {unmatched_count} quan sát bất thường nhiệt nằm ngoài lưới CAD "
            f"(0 log ghép được) — Cần bay thấp hơn hoặc bổ sung đa giác CAD .gpkg khu vực này."
        )

    return {
        "unmatched_observations_count": unmatched_count,
        "mean_aisle_intrusion_rate": rate_val,
        "aisle_intrusion_warning": aisle_warning,
        "strip_qc_warning": warning_msg,
    }


def _mark_campaign_processing_ai(conn: psycopg.Connection, campaign_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE flight_campaigns
            SET status = 'PROCESSING_AI'
            WHERE id = %s AND status IN ('PENDING', 'UPLOADED', 'PROCESSING')
            """,
            (campaign_id,),
        )
    conn.commit()


def _mark_campaign_failed(db_pool, campaign_id: str) -> None:
    if not campaign_id:
        return
    try:
        with _acquire_db_connection(db_pool, DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE flight_campaigns
                    SET status = 'FAILED'
                    WHERE id = %s AND status NOT IN ('COMPLETED', 'FAILED')
                    """,
                    (campaign_id,),
                )
            conn.commit()
    except Exception as db_exc:
        logger.warning("Không thể cập nhật status='FAILED' cho campaign_id=%s: %s", campaign_id, db_exc)


def _run_with_db_conn(conn: Optional[psycopg.Connection], db_pool, fn):
    if conn is not None:
        return fn(conn)
    with _acquire_db_connection(db_pool, DATABASE_URL) as short_conn:
        return fn(short_conn)


def _commit_real_ai_strip_results(
    active_conn: psycopg.Connection,
    agg_summary: MultiViewAggregationSummary,
    campaign_id: str,
    is_final_strip: bool,
):
    upd_mods, latest_flag = upsert_aggregated_faults_to_postgis(
        conn=active_conn,
        records=agg_summary.records,
        replace_observation_count=False,
        commit=True,
        campaign_id=campaign_id,
    )
    if is_final_strip:
        with active_conn.cursor() as cur:
            cur.execute(
                "UPDATE flight_campaigns SET status = 'COMPLETED' WHERE id = %s",
                (campaign_id,),
            )
        active_conn.commit()
        logger.info("Hoàn tất chiến dịch %s (trigger PostGIS đã tự động đối soát toàn trạm).", campaign_id)
    return upd_mods, latest_flag


def _run_mock_strip_job(active_conn: psycopg.Connection, job: Dict[str, Any], campaign_id: str):
    upd_mods = _mock_detect_faults_for_strip(active_conn, job)
    latest_flag = True
    with active_conn.cursor() as cur:
        cur.execute(
            """
            SELECT (
                c.status NOT IN ('PENDING', 'FAILED')
                AND c.id = (
                    SELECT fc.id
                    FROM flight_campaigns fc
                    WHERE fc.plant_id = c.plant_id
                      AND fc.status NOT IN ('PENDING', 'FAILED')
                      AND (
                          fc.status = 'COMPLETED'
                          OR EXISTS (
                              SELECT 1 FROM module_inspection_logs l2 WHERE l2.campaign_id = fc.id
                          )
                      )
                    ORDER BY fc.flight_date DESC, fc.created_at DESC
                    LIMIT 1
                )
            )
            FROM flight_campaigns c
            WHERE c.id = %s
            """,
            (campaign_id,),
        )
        row = cur.fetchone()
        if row is not None and row[0] is not None:
            latest_flag = bool(row[0])
    return upd_mods, latest_flag


def process_strip_job(
    conn: Optional[psycopg.Connection],
    job: Dict[str, Any],
    db_pool=None,
) -> Dict[str, Any]:
    """
    Điểm móc (Hook) xử lý 1 dải bay (`strip_id`):
      - `WORKER_MODE=MOCK`: Luồng kiểm thử Mock 10 cặp ảnh mẫu.
      - `WORKER_MODE=REAL_AI`: Đường ống Producer–Consumer 3 giai đoạn (`libdirp` -> `AI 2A+2B`
        -> `DualSensorAlign` + `BidirectionalStripHomography` + `DualThresholdHungarian`
        + `MultiViewAggregation` -> Bulk UPSERT `module_inspection_logs` kích hoạt Trigger `MAX(flight_date)`).
    """
    t0 = time.perf_counter()
    is_real_ai = WORKER_MODE in ("REAL_AI", "REAL")
    if is_real_ai:
        sanitize_strip_job_paths(job)
    campaign_id = job["campaign_id"]
    plant_id = int(job["plant_id"])
    strip_id = job.get("strip_id", "UNKNOWN_STRIP")
    total_pairs = len(job.get("image_pairs", []))
    is_final_strip = bool(job.get("is_final_strip", False))

    logger.info(
        "Đang xử lý Job dải bay strip_id=%s | campaign_id=%s | plant_id=%s | pairs=%d | mode=%s",
        strip_id,
        campaign_id,
        plant_id,
        total_pairs,
        WORKER_MODE,
    )

    qc_diag = build_strip_qc_diagnostics(
        n_raw_observations=0,
        n_matched_raw=0,
        mean_aisle_intrusion_rate=0.0,
    )
    if is_real_ai:
        _run_with_db_conn(conn, db_pool, lambda c: _mark_campaign_processing_ai(c, campaign_id))
        pipeline = _get_or_init_real_ai_pipeline()
        agg_summary, diag = pipeline.run_strip_pipelined(job)
        qc_diag = build_strip_qc_diagnostics(
            n_raw_observations=agg_summary.n_raw_observations,
            n_matched_raw=agg_summary.n_matched_raw,
            mean_aisle_intrusion_rate=diag.get("mean_aisle_intrusion_rate"),
        )
        updated_modules, is_latest = _run_with_db_conn(
            conn,
            db_pool,
            lambda c: _commit_real_ai_strip_results(c, agg_summary, campaign_id, is_final_strip),
        )
        logger.info(
            "REAL_AI strip_id=%s | raw=%d -> agg=%d (dedup=%.1f%%, auto=%d, pending_qc=%d, conflicts=%d) | mode=%s",
            strip_id,
            agg_summary.n_raw_observations,
            agg_summary.n_aggregated_records,
            agg_summary.deduplication_ratio_pct,
            agg_summary.n_auto_verified,
            agg_summary.n_pending_qc,
            agg_summary.n_conflict_tracks,
            diag.get("anchoring_mode"),
        )
    else:
        updated_modules, is_latest = _run_with_db_conn(
            conn, db_pool, lambda c: _run_mock_strip_job(c, job, campaign_id)
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    logger.info(
        "Hoàn tất strip_id=%s trong %.2f ms -> Cập nhật %d tấm pin vào PostGIS (is_latest=%s).",
        strip_id,
        elapsed_ms,
        len(updated_modules),
        is_latest,
    )

    return {
        "event_type": "STRIP_PROCESSED",
        "campaign_id": campaign_id,
        "plant_id": plant_id,
        "strip_id": strip_id,
        "is_latest_campaign": is_latest,
        "processing_ms": elapsed_ms,
        "progress": {
            "processed_pairs": total_pairs,
            "total_pairs": total_pairs,
        },
        "updated_modules": updated_modules,
        "unmatched_observations_count": qc_diag["unmatched_observations_count"],
        "mean_aisle_intrusion_rate": qc_diag["mean_aisle_intrusion_rate"],
        "aisle_intrusion_warning": qc_diag["aisle_intrusion_warning"],
        "strip_qc_warning": qc_diag["strip_qc_warning"],
    }


def _handle_strip_job_exception(
    r_client: redis.Redis,
    db_pool,
    job: Any,
    exc: Exception,
) -> None:
    if not (isinstance(job, dict) and job.get("campaign_id")):
        return
    _mark_campaign_failed(db_pool, str(job["campaign_id"]))
    try:
        fail_evt = {
            "event_type": "STRIP_FAILED",
            "campaign_id": str(job["campaign_id"]),
            "plant_id": job.get("plant_id"),
            "strip_id": str(job.get("strip_id", "STRIP_UNKNOWN")),
            "error": str(exc)[:300],
            "published_at_unix_ms": round(time.time() * 1000.0, 3),
        }
        r_client.publish(PUBSUB_CAMPAIGN_EVENTS, json.dumps(fail_evt, ensure_ascii=False))
    except Exception:
        pass


def main():
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    sdk_info = check_dji_tsdk_environment()
    logger.info(
        "Khởi động SolarGIS Python AI Worker | mode=%s | DJI SDK Ready=%s (%s)",
        WORKER_MODE,
        sdk_info["native_linux_sdk_ready"],
        sdk_info["tsdk_dir"],
    )

    r_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    db_pool = create_db_connection_pool(
        DATABASE_URL,
        min_size=int(os.environ.get("PG_POOL_MIN_SIZE", "1")),
        max_size=int(os.environ.get("PG_POOL_MAX_SIZE", "4")),
    )
    logger.info("Đang lắng nghe hàng đợi Redis: %s ...", QUEUE_STRIP_JOBS)

    try:
        while _running:
            job = None
            try:
                item = r_client.blpop(QUEUE_STRIP_JOBS, timeout=3)
                if item is None:
                    continue
                _queue_name, raw_payload = item
                job = json.loads(raw_payload)

                event_payload = process_strip_job(None, job, db_pool=db_pool)

                event_payload["published_at_unix_ms"] = round(time.time() * 1000.0, 3)
                r_client.publish(PUBSUB_CAMPAIGN_EVENTS, json.dumps(event_payload, ensure_ascii=False))
                logger.info("Đã PUBLISH sự kiện STRIP_PROCESSED lên kênh %s.", PUBSUB_CAMPAIGN_EVENTS)
            except redis.exceptions.ConnectionError as exc:
                logger.exception("Mất kết nối Redis (%s). Thử kết nối lại sau 3s...", exc)
                time.sleep(3)
            except Exception as exc:
                logger.exception("Lỗi khi xử lý job dải bay: %s", exc)
                _handle_strip_job_exception(r_client, db_pool, job, exc)
                time.sleep(1)
    finally:
        if db_pool is not None:
            db_pool.close()

    logger.info("SolarGIS Python AI Worker đã dừng an toàn.")


if __name__ == "__main__":
    main()
