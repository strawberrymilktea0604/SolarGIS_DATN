#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
redis_consumer.py — Khung Redis Queue Worker dùng chung (Tuần 3 - Đầu việc 3.3)
Do TV3 & TV1 dựng sẵn khung vận hành + chế độ Mock End-to-End 10 cặp ảnh mẫu
để TV2 chỉ việc gắn hàm AI 2A/2B + Bidirectional Strip Homography + Hungarian vào `process_strip_job()`.

Hợp đồng giao tiếp (DATA_CONTRACT.md - Mục 4):
- Hàng đợi đầu vào (BLPOP):   `queue:solargis:strip_inspection_jobs`
- Kênh sự kiện ra (PUBLISH):  `pubsub:solargis:campaign_events`
"""

import json
import logging
import os
import signal
import sys
import time
from typing import Any, Dict, List, Tuple

import psycopg
import redis

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] [solargis-worker] %(message)s",
)
logger = logging.getLogger("solargis.redis_worker")D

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
WORKER_MODE = os.environ.get("WORKER_MODE", "MOCK").upper()  # MOCK (Tuần 3) hoặc REAL_AI (Tuần 4-6)

_running = True


def _handle_signal(signum, _frame):
    global _running
    logger.info("Nhận tín hiệu dừng (%s), đang tắt Python AI Worker an toàn...", signum)
    _running = False


def check_dji_tsdk_environment() -> Dict[str, Any]:
    """Kiểm tra sự hiện diện của thư viện DJI Thermal SDK trong container linux/amd64."""
    tsdk_dir = os.environ.get("DJI_TSDK_DIR", "/opt/dji_tsdk")
    required = ["libdirp.so", "libv_dirp.so", "libv_iirp.so", "libv_list.ini"]
    present = [f for f in required if os.path.exists(os.path.join(tsdk_dir, f))]
    return {
        "tsdk_dir": tsdk_dir,
        "native_linux_sdk_ready": len(present) == len(required),
        "present_files": present,
    }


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

    # Lấy tối đa 10 tấm pin thực tế trong PostGIS của nhà máy tương ứng với 10 cặp ảnh mẫu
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
        # (fault_class, iec_coa_class, om_priority, temp_max_c, delta_t_measured_c)
        ("SingleHotSpot", 2, "MEDIUM", 54.8, 12.4),
        ("MultiHotSpot", 3, "HIGH", 64.2, 21.8),
        ("Bypass", 3, "HIGH", 68.5, 26.1),
        ("ModuleOpenCircuit", 3, "HIGH", 61.9, 19.5),
        ("SingleHotSpot", 2, "LOW", 51.2, 8.8),
    ]

    updated_modules: List[Dict[str, Any]] = []
    norm_factor = 1000.0 / max(irradiance_wm2, 100.0)

    with conn.cursor() as cur:
        for idx, (mvt_id, module_id, geom_wkt) in enumerate(sample_modules):
            fault_cls, coa_cls, om_prio, t_max, dt_meas = fault_patterns[idx % len(fault_patterns)]
            dt_norm = round(dt_meas * norm_factor, 2)
            t_med = round(t_max - dt_meas, 2)
            best_pair_id = image_pairs[idx]["image_pair_id"] if idx < len(image_pairs) else None
            qc_status = "PENDING_QC" if idx == len(sample_modules) - 1 else "AUTO_VERIFIED"
            bbox_json = json.dumps({"x": 310, "y": 240, "w": 42, "h": 28, "angle_deg": 4.5})

            # UPSERT vào module_inspection_logs -> Kích hoạt Trigger PostGIS tự cập nhật solar_modules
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

        # Đánh dấu chiến dịch hoàn tất nếu là lô mock
        cur.execute(
            "UPDATE flight_campaigns SET status = 'COMPLETED' WHERE id = %s",
            (campaign_id,),
        )
    conn.commit()
    return updated_modules


def process_strip_job(conn: psycopg.Connection, job: Dict[str, Any]) -> Dict[str, Any]:
    """
    Điểm móc (Hook) xử lý 1 dải bay (`strip_id`).
    - Tuần 3 (`WORKER_MODE=MOCK`): Chạy luồng giả lập 10 cặp ảnh mẫu kiểm tra khớp nối DB + Trigger + SSE.
    - Tuần 4–6 (`WORKER_MODE=REAL_AI`): TV2 gắn trực tiếp Pipeline AI 2A + AI 2B + Bidirectional Strip Anchoring
      + Hungarian Matching + Multi-View Deduplication vào nhánh này.
    """
    t0 = time.perf_counter()
    campaign_id = job["campaign_id"]
    plant_id = int(job["plant_id"])
    strip_id = job.get("strip_id", "UNKNOWN_STRIP")
    total_pairs = len(job.get("image_pairs", []))

    logger.info(
        "Đang xử lý Job dải bay strip_id=%s | campaign_id=%s | plant_id=%s | pairs=%d | mode=%s",
        strip_id,
        campaign_id,
        plant_id,
        total_pairs,
        WORKER_MODE,
    )

    if WORKER_MODE == "REAL_AI":
        # TODO (TV2 - Tuần 4/5): Gọi pipeline thật từ modules.module2_uav_thermal_ai.mapping
        logger.warning("REAL_AI chưa được kích hoạt đầy đủ, tạm fallback về luồng kiểm thử MOCK.")

    updated_modules = _mock_detect_faults_for_strip(conn, job)

    # Kiểm tra đợt bay này có phải đợt bay mới nhất của nhà máy không
    is_latest = True
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT (c.flight_date = (SELECT MAX(flight_date) FROM flight_campaigns WHERE plant_id = c.plant_id))
            FROM flight_campaigns c
            WHERE c.id = %s
            """,
            (campaign_id,),
        )
        row = cur.fetchone()
        if row is not None and row[0] is not None:
            is_latest = bool(row[0])

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    logger.info(
        "Hoàn tất strip_id=%s trong %.2f ms -> Cập nhật %d tấm pin vào PostGIS (is_latest=%s).",
        strip_id,
        elapsed_ms,
        len(updated_modules),
        is_latest,
    )

    # Trả về JSON sự kiện chuẩn Mục 4.3 của DATA_CONTRACT.md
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
    }


def main():
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    sdk_info = check_dji_tsdk_environment()
    logger.info(
        "Khởi động SolarGIS Python AI Worker | mode=%s | DJI SDK Linux Ready=%s (%s)",
        WORKER_MODE,
        sdk_info["native_linux_sdk_ready"],
        sdk_info["tsdk_dir"],
    )

    r_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    logger.info("Đang lắng nghe hàng đợi Redis: %s ...", QUEUE_STRIP_JOBS)

    while _running:
        try:
            item = r_client.blpop(QUEUE_STRIP_JOBS, timeout=3)
            if item is None:
                continue
            _queue_name, raw_payload = item
            job = json.loads(raw_payload)

            with psycopg.connect(DATABASE_URL) as conn:
                event_payload = process_strip_job(conn, job)

            # Bắn sự kiện ngược về Rust Axum qua Redis Pub/Sub -> SSE lên bản đồ WebGL
            r_client.publish(PUBSUB_CAMPAIGN_EVENTS, json.dumps(event_payload, ensure_ascii=False))
            logger.info("Đã PUBLISH sự kiện STRIP_PROCESSED lên kênh %s.", PUBSUB_CAMPAIGN_EVENTS)
        except redis.exceptions.ConnectionError as exc:
            logger.error("Mất kết nối Redis (%s). Thử kết nối lại sau 3s...", exc)
            time.sleep(3)
        except Exception as exc:
            logger.exception("Lỗi khi xử lý job dải bay: %s", exc)
            time.sleep(1)

    logger.info("SolarGIS Python AI Worker đã dừng an toàn.")


if __name__ == "__main__":
    main()
