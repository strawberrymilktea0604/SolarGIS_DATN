#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ortho_redis_worker.py — Bước 4 (Tuần 5 - Module 1):
Redis Queue Worker lắng nghe `queue:solargis:ortho_jobs` (DATA_CONTRACT.md - Mục 4.1):
  1. BLPOP job JSON chứa (plant_code, ortho_tif_path, input_gpkg_path, output_gpkg_path).
  2. Chạy `OrthoAutoCompletePipeline` (AI 1 ONNX Runtime + SpatialGridIndex).
  3. Đồng bộ tự động vào PostGIS `solar_modules` qua `sync_gpkg_to_postgis`.
  4. PUBLISH sự kiện hoàn tất lên kênh `pubsub:solargis:ortho_events`.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import signal
import sys
import time
from typing import Any, Dict

import redis

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.module1_ortho_pipeline.inference.ortho_gpkg_pipeline import OrthoAutoCompletePipeline  # noqa: E402
from modules.module1_ortho_pipeline.inference.postgis_sync import sync_gpkg_to_postgis  # noqa: E402

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] [solargis-ortho-worker] %(message)s",
)
logger = logging.getLogger("solargis.ortho_worker")

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
QUEUE_ORTHO_JOBS = "queue:solargis:ortho_jobs"
PUBSUB_ORTHO_EVENTS = "pubsub:solargis:ortho_events"
DEFAULT_ONNX_WEIGHTS = os.environ.get(
    "AI1_ONNX_WEIGHTS", "data/artifacts/weights/module1/ai1_ortho_obb_fp32.onnx"
)
DEFAULT_DEVICE = os.environ.get("AI1_ONNX_DEVICE", "cuda")

_running = True


def _handle_signal(signum, _frame) -> None:
    global _running
    logger.info("Nhận tín hiệu dừng (%s), đang tắt Ortho ONNX Worker an toàn...", signum)
    _running = False


def process_ortho_job(pipeline: OrthoAutoCompletePipeline, job: Dict[str, Any]) -> Dict[str, Any]:
    plant_code = str(job["plant_code"]).upper()
    ortho_tif = Path(job["ortho_tif_path"])
    input_gpkg = Path(job["input_gpkg_path"])
    output_gpkg = Path(
        job.get("output_gpkg_path", f"data/artifacts/ai1_onnx_completed/{plant_code.lower()}_onnx_completed.gpkg")
    )
    pred_cache = Path(
        job.get("pred_gpkg_cache", f"data/artifacts/ai1_onnx_predictions/{plant_code.lower()}_ai1_onnx_preds.gpkg")
    )
    use_cached = bool(job.get("use_cached_preds", False))
    replace_existing = bool(job.get("replace_existing", False))
    dry_run = bool(job.get("dry_run", False))

    logger.info("Bắt đầu xử lý Ortho Job %s | plant=%s | cached=%s", job.get("job_id", "N/A"), plant_code, use_cached)
    stats = pipeline.run(
        plant_code=plant_code,
        ortho_tif=ortho_tif,
        input_gpkg=input_gpkg,
        output_gpkg=output_gpkg,
        pred_gpkg_cache=pred_cache,
        use_cached_preds=use_cached,
    )
    pg_stats = sync_gpkg_to_postgis(
        gpkg_path=output_gpkg,
        plant_code=plant_code,
        replace_existing=replace_existing,
        dry_run=dry_run,
    )
    event = {
        "event_type": "ORTHO_GPKG_COMPLETED",
        "job_id": job.get("job_id"),
        "plant_code": plant_code,
        "output_gpkg": str(output_gpkg),
        "recovered_new_modules": stats.recovered_new_modules,
        "output_total_modules": stats.output_total_modules,
        "postgis": pg_stats.to_dict(),
    }
    logger.info(
        "Hoàn tất Job %s (%s): +%d tấm khôi phục | PostGIS updated=%d, inserted=%d (%.1f ms, dry_run=%s)",
        job.get("job_id", "N/A"),
        plant_code,
        stats.recovered_new_modules,
        pg_stats.updated_existing,
        pg_stats.inserted_new,
        pg_stats.elapsed_ms,
        pg_stats.dry_run,
    )
    return event


def main() -> None:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    pipeline = OrthoAutoCompletePipeline(onnx_weights=DEFAULT_ONNX_WEIGHTS, device=DEFAULT_DEVICE)
    r_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    logger.info("Đang lắng nghe hàng đợi Redis: %s (weights=%s, device=%s)...", QUEUE_ORTHO_JOBS, DEFAULT_ONNX_WEIGHTS, DEFAULT_DEVICE)

    while _running:
        try:
            item = r_client.blpop(QUEUE_ORTHO_JOBS, timeout=3)
            if item is None:
                continue
            _, raw_payload = item
            job = json.loads(raw_payload)
            event = process_ortho_job(pipeline, job)
            r_client.publish(PUBSUB_ORTHO_EVENTS, json.dumps(event, ensure_ascii=False))
            logger.info("Đã PUBLISH sự kiện ORTHO_GPKG_COMPLETED lên kênh %s.", PUBSUB_ORTHO_EVENTS)
        except redis.exceptions.ConnectionError as exc:
            logger.exception("Mất kết nối Redis (%s). Thử lại sau 3s...", exc)
            time.sleep(3)
        except Exception as exc:
            logger.exception("Lỗi khi xử lý Ortho job: %s", exc)
            time.sleep(1)

    logger.info("SolarGIS Ortho ONNX Worker đã dừng an toàn.")


if __name__ == "__main__":
    main()