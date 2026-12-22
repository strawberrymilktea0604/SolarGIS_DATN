#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kiểm thử Tuần 5 — Bước 3:
Upload 5 cặp ảnh UAV DJI thật (có JPEG SOF header & XMP thực tế, ~6.5 MB RGB + ~1.3 MB R-JPEG),
bật `dispatch_redis=true` để chạy end-to-end qua `solargis_ai_worker (REAL_AI + DJI SDK)`,
kiểm chứng:
  1. Bóc tách metadata XMP + kích thước ảnh SOF thật vào `raw_image_pairs`.
  2. Job được đẩy vào `queue:solargis:strip_inspection_jobs` và Worker xử lý tới `COMPLETED`.
  3. Gửi lặp (retry/replay) cùng 1 lô job -> xác nhận `UNIQUE(campaign_id, module_id, fault_class)`
     giữ số bản ghi `module_inspection_logs` bất biến (idempotent, 0 bản ghi trùng).
  4. Dọn sạch campaign kiểm thử sau khi lưu kết quả JSON.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import quote_plus

import httpx
import psycopg
import redis

ROOT = Path(__file__).resolve().parents[3]
REAL_DIR = ROOT / "data" / "raw" / "Dataset gốc" / "Thuận Nam 19" / "31M T1"
OUT_JSON = ROOT / "docs" / "report" / "week5_verification" / "metrics" / "step3_real_uav_upload_idempotency.json"
DEFAULT_AXUM_URL = "http://127.0.0.1:8080"
QUEUE_STRIP_JOBS = "queue:solargis:strip_inspection_jobs"


def _load_env() -> Dict[str, str]:
    env_vals: Dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env_vals[k.strip()] = v.strip().strip('"').strip("'")
    return env_vals


def _load_db_url(env_vals: Dict[str, str]) -> str:
    direct = os.getenv("DATABASE_URL") or env_vals.get("DATABASE_URL")
    if direct and "@postgis:" not in direct:
        return direct
    user = os.getenv("POSTGRES_USER") or env_vals.get("POSTGRES_USER", "solargis")
    pwd = os.getenv("POSTGRES_PASSWORD") or env_vals.get("POSTGRES_PASSWORD", "")
    host = os.getenv("POSTGRES_HOST") or env_vals.get("POSTGRES_HOST", "127.0.0.1")
    port = os.getenv("POSTGRES_PORT") or env_vals.get("POSTGRES_PORT", "5433")
    db = os.getenv("POSTGRES_DB") or env_vals.get("POSTGRES_DB", "solargis_db")
    return f"postgresql://{quote_plus(user)}:{quote_plus(pwd)}@{host}:{port}/{db}"


def _auth_headers(env_vals: Dict[str, str]) -> Dict[str, str]:
    api_key = os.getenv("SOLARGIS_API_KEY") or env_vals.get("SOLARGIS_API_KEY", "")
    return {"X-API-Key": api_key} if api_key else {}


def _select_real_pairs(n_pairs: int = 5) -> List[Tuple[Path, Path]]:
    all_w = sorted(REAL_DIR.glob("*_W.JPG"))
    all_t = sorted(REAL_DIR.glob("*_T.JPG"))
    # Ghép theo chỉ số khung _0001_, _0002_, ...
    t_by_seq: Dict[str, Path] = {}
    for pt in all_t:
        parts = pt.stem.split("_")
        if len(parts) >= 3:
            t_by_seq[parts[2]] = pt
    pairs: List[Tuple[Path, Path]] = []
    for pw in all_w:
        parts = pw.stem.split("_")
        if len(parts) >= 3 and parts[2] in t_by_seq:
            pairs.append((pw, t_by_seq[parts[2]]))
        if len(pairs) >= n_pairs:
            break
    if len(pairs) < n_pairs:
        raise RuntimeError(f"Chỉ tìm thấy {len(pairs)} cặp ảnh thật tại {REAL_DIR}")
    return pairs


def _build_replay_payload(
    campaign_id: str,
    plant_id: int,
    strip_id: str,
    db_url: str,
) -> Dict[str, Any]:
    with psycopg.connect(db_url, connect_timeout=5) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT id::text, strip_sequence_idx, rgb_path, thermal_path,
                   ST_X(camera_center_geom), ST_Y(camera_center_geom),
                   recorded_agl_m, lrf_target_distance_m,
                   gimbal_yaw, gimbal_pitch, rtk_fix_flag,
                   dewarp_applied_in_camera, dewarp_params
            FROM raw_image_pairs
            WHERE campaign_id = %s
            ORDER BY strip_sequence_idx
            """,
            (campaign_id,),
        )
        rows = cur.fetchall()

    image_pairs = [
        {
            "image_pair_id": r[0],
            "strip_sequence_idx": int(r[1]),
            "rgb_path": r[2],
            "thermal_path": r[3],
            "gps_x_utm": float(r[4]),
            "gps_y_utm": float(r[5]),
            "recorded_agl_m": float(r[6]) if r[6] is not None else 31.0,
            "lrf_target_distance_m": float(r[7]) if r[7] is not None else None,
            "gimbal_yaw": float(r[8]) if r[8] is not None else 0.0,
            "gimbal_pitch": float(r[9]) if r[9] is not None else -90.0,
            "rtk_fix_flag": int(r[10]) if r[10] is not None else 50,
            "dewarp_applied_in_camera": bool(r[11]),
            "dewarp_params": r[12],
        }
        for r in rows
    ]
    return {
        "job_id": f"replay-w5-step3-{campaign_id[:8]}",
        "campaign_id": campaign_id,
        "plant_id": plant_id,
        "plant_code": "TN19",
        "uav_camera_model": "DJI_ZH20T",
        "strip_id": strip_id,
        "is_final_strip": True,
        "env_params": {
            "irradiance_wm2": 850.0,
            "wind_speed_ms": 2.4,
            "ambient_temp_c": 32.0,
            "relative_humidity_pct": 68.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85,
        },
        "image_pairs": image_pairs,
    }


def _wait_for_campaign_status(
    campaign_id: str,
    db_url: str,
    timeout_s: float = 120.0,
) -> Tuple[str, int, float]:
    t0 = time.perf_counter()
    status = "UNKNOWN"
    log_count = 0
    while (time.perf_counter() - t0) < timeout_s:
        with psycopg.connect(db_url, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute("SELECT status FROM flight_campaigns WHERE id = %s", (campaign_id,))
            row = cur.fetchone()
            status = str(row[0]) if row else "MISSING"
            cur.execute("SELECT COUNT(*) FROM module_inspection_logs WHERE campaign_id = %s", (campaign_id,))
            log_count = int(cur.fetchone()[0])
        if status in ("COMPLETED", "FAILED"):
            return status, log_count, round(time.perf_counter() - t0, 2)
        time.sleep(2.0)
    return status, log_count, round(time.perf_counter() - t0, 2)


def _safe_rmtree_within(base_dir: Path, child_name: str) -> None:
    """Safely remove a validated UUID subdirectory strictly inside `base_dir`."""
    safe_name = str(uuid.UUID(child_name))
    base_resolved = base_dir.resolve()
    target_resolved = (base_resolved / safe_name).resolve()
    if target_resolved == base_resolved or not target_resolved.is_relative_to(base_resolved):
        raise ValueError(f"Refusing to remove path outside {base_resolved}: {target_resolved}")
    shutil.rmtree(target_resolved, ignore_errors=True)


def main() -> None:
    env_vals = _load_env()
    db_url = _load_db_url(env_vals)
    axum_base = os.getenv("AXUM_BASE_URL", DEFAULT_AXUM_URL)
    headers = _auth_headers(env_vals)
    redis_pwd = os.getenv("REDIS_PASSWORD") or env_vals.get("REDIS_PASSWORD", "")

    pairs = _select_real_pairs(n_pairs=5)
    total_mb = sum(pw.stat().st_size + pt.stat().st_size for pw, pt in pairs) / 1e6
    strip_id = "TN19_W5_STEP3_REAL_STRIP"

    campaign_id = ""
    result: Dict[str, Any] = {}
    with httpx.Client(timeout=120.0) as client:
        r_create = client.post(
            f"{axum_base}/api/campaigns",
            headers=headers,
            json={
                "plant_code": "TN19",
                "campaign_name": "W5_STEP3_REAL_UAV_IDEMPOTENCY_TEST",
                "flight_date": "2026-04-11T08:30:00Z",
                "uav_camera_model": "DJI_ZH20T",
                "planned_altitude_m": 31.0,
                "irradiance_wm2": 850.0,
                "ambient_temp_c": 32.0,
                "wind_speed_ms": 2.4,
                "relative_humidity_pct": 68.0,
                "reflected_temp_c": 5.0,
                "emissivity": 0.85,
            },
        )
        r_create.raise_for_status()
        created = r_create.json()
        campaign_id = str(uuid.UUID(str(created["campaign_id"])))

        try:
            multipart_files = []
            for pw, pt in pairs:
                multipart_files.append(("files", (pw.name, pw.read_bytes(), "image/jpeg")))
                multipart_files.append(("files", (pt.name, pt.read_bytes(), "image/jpeg")))

            t_up0 = time.perf_counter()
            r_up = client.post(
                f"{axum_base}/api/campaigns/{campaign_id}/upload",
                headers=headers,
                data={
                    "strip_id": strip_id,
                    "dispatch_redis": "true",
                    "is_final_strip": "true",
                },
                files=multipart_files,
            )
            upload_http_ms = round((time.perf_counter() - t_up0) * 1000.0, 2)
            r_up.raise_for_status()
            up_json = r_up.json()

            # Đọc lại metadata đã lưu trong raw_image_pairs để kiểm chứng JPEG SOF & XMP
            with psycopg.connect(db_url, connect_timeout=5) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COUNT(*),
                           SUM(CASE WHEN lrf_target_distance_m IS NOT NULL THEN 1 ELSE 0 END),
                           SUM(CASE WHEN rtk_fix_flag = 50 THEN 1 ELSE 0 END),
                           SUM(CASE WHEN dewarp_applied_in_camera THEN 1 ELSE 0 END),
                           MIN(dewarp_params::text)
                    FROM raw_image_pairs
                    WHERE campaign_id = %s
                    """,
                    (campaign_id,),
                )
                db_pair_meta = cur.fetchone()
                cur.execute("SELECT id FROM solar_plants WHERE plant_code = 'TN19' LIMIT 1")
                plant_id = int(cur.fetchone()[0])

            # Chờ Worker xử lý lần 1 (REAL_AI + DJI SDK)
            status_1, logs_1, wait_s_1 = _wait_for_campaign_status(campaign_id, db_url, timeout_s=150.0)

            # Kiểm thử retry/idempotency: đẩy lại chính job strip này vào Redis queue
            replay_payload = _build_replay_payload(campaign_id, plant_id, strip_id, db_url)
            with psycopg.connect(db_url, connect_timeout=5) as conn, conn.cursor() as cur:
                cur.execute("UPDATE flight_campaigns SET status = 'PROCESSING' WHERE id = %s", (campaign_id,))
            rds = redis.Redis(host="127.0.0.1", port=6379, password=redis_pwd or None, decode_responses=True)
            rds.rpush(QUEUE_STRIP_JOBS, json.dumps(replay_payload))

            status_2, logs_2, wait_s_2 = _wait_for_campaign_status(campaign_id, db_url, timeout_s=150.0)

            result = {
                "step": "Week 5 Step 3 — Real DJI UAV Upload (SOF + XMP + dispatch_redis=true) & Retry Idempotency",
                "pairs_uploaded": len(pairs),
                "total_payload_mb_decimal": round(total_mb, 2),
                "upload_http_ms": upload_http_ms,
                "upload_response": up_json,
                "db_raw_image_pairs_check": {
                    "count": int(db_pair_meta[0]),
                    "with_lrf_distance": int(db_pair_meta[1] or 0),
                    "rtk_fixed_50": int(db_pair_meta[2] or 0),
                    "dewarp_in_camera": int(db_pair_meta[3] or 0),
                    "sample_dewarp_params": json.loads(db_pair_meta[4]) if db_pair_meta[4] else None,
                },
                "first_worker_run": {
                    "status": status_1,
                    "inspection_logs_count": logs_1,
                    "elapsed_wait_s": wait_s_1,
                },
                "retry_replay_run": {
                    "status": status_2,
                    "inspection_logs_count": logs_2,
                    "elapsed_wait_s": wait_s_2,
                    "idempotent_no_duplicates": logs_1 == logs_2,
                },
            }
        finally:
            if campaign_id:
                with psycopg.connect(db_url, connect_timeout=5) as conn, conn.cursor() as cur:
                    cur.execute("DELETE FROM flight_campaigns WHERE id = %s", (campaign_id,))
                _safe_rmtree_within(ROOT / "data" / "uploads" / "TN19", campaign_id)
                _safe_rmtree_within(ROOT / "data" / "crops", campaign_id)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
