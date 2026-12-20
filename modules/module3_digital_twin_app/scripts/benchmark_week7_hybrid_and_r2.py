#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
benchmark_week7_hybrid_and_r2.py — Kiểm chứng & Benchmark Đầu việc 7.0 & 7.0B-Web (Tuần 7 - Module 3)
Sử dụng 100% thư viện chuẩn Python để đo các hạng mục Tuần 7:
  1. NGINX Single-Origin (cổng 80) / Backend (cổng 8080): /api/health, /api/plants (pmtiles_url),
     tỷ lệ nén gzip gói .wasm và kiểm tra header SSE /api/events/stream (không buffer).
  2. PMTiles HTTP 206 Partial Content Range Requests: đo độ trễ P50/P95/Mean khi kéo 16 KB header
     và 32 KB chunk từ Local (/tiles/*.pmtiles) và thăm dò Cloudflare R2 (nếu đã public).
  3. Điểm nối 7.0B-Web (GET /api/campaigns/:id/al_dataset_export): kiểm chứng xuất ?format=json
     và ?format=yolo cho mẫu HUMAN_CONFIRMED / HUMAN_CORRECTED mà không sửa ERD 7 bảng.

Cách chạy:
  python modules/module3_digital_twin_app/scripts/benchmark_week7_hybrid_and_r2.py --url http://127.0.0.1:80
  python modules/module3_digital_twin_app/scripts/benchmark_week7_hybrid_and_r2.py --url http://127.0.0.1:8080 --r2-base-url https://cdn.solargis.id.vn
"""

from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import ssl
import statistics
import subprocess
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PLANT_FILES: Dict[str, str] = {
    "TN19": "tn19_ortho.pmtiles",
    "BIM2": "bim2_ortho.pmtiles",
    "TNDL": "tndl_ortho.pmtiles",
    "TT12": "tt12_ortho.pmtiles",
}

SAFE_CLI_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
WASM_PATH_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./-")
CHECK_ID_AL_EXPORT = "7.0B-01"
CHECK_NAME_AL_EXPORT = "GET /api/campaigns/:id/al_dataset_export (JSON & YOLO)"


def http_req(
    base_url: str,
    method: str,
    path: str,
    body: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 15,
) -> Tuple[int, Dict[str, str], bytes, float]:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme == "https":
        ctx = ssl.create_default_context()
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(
            parsed.hostname, parsed.port or 443, timeout=timeout, context=ctx
        )
    else:
        conn = http.client.HTTPConnection(
            parsed.hostname, parsed.port or 80, timeout=timeout
        )
    req_headers = dict(headers or {})
    t0 = time.perf_counter()
    conn.request(method, path, body=body, headers=req_headers)
    resp = conn.getresponse()
    raw = resp.read()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    resp_headers = {k.lower(): v for k, v in resp.getheaders()}
    status = resp.status
    conn.close()
    return status, resp_headers, raw, elapsed_ms


def http_json(
    base_url: str,
    method: str,
    path: str,
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Dict[str, str], Any, float]:
    req_headers = dict(headers or {})
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
    st, hdr, raw, ms = http_req(base_url, method, path, body=body, headers=req_headers)
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        parsed = {"raw": raw.decode("utf-8", errors="replace")}
    return st, hdr, parsed, ms


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def _validate_cli_token(value: str, label: str) -> str:
    if not SAFE_CLI_TOKEN_RE.fullmatch(value):
        raise ValueError(f"Invalid {label}: {value!r}")
    return value


def run_psql(sql: str, container: str, db_user: str, db_name: str) -> str:
    safe_container = _validate_cli_token(container, "container name")
    safe_db_user = _validate_cli_token(db_user, "db_user")
    safe_db_name = _validate_cli_token(db_name, "db_name")
    proc = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            safe_container,
            "psql",
            "-q",
            "-t",
            "-A",
            "-U",
            safe_db_user,
            "-d",
            safe_db_name,
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"psql error: {proc.stderr.strip()}")
    return proc.stdout.strip()


def _extract_wasm_path(html: str) -> Optional[str]:
    search_from = 0
    suffix = ".wasm"
    while True:
        idx = html.find(suffix, search_from)
        if idx == -1:
            return None
        start = idx
        while start > 0 and html[start - 1] in WASM_PATH_CHARS:
            start -= 1
        if start < idx:
            return "/" + html[start : idx + len(suffix)].lstrip("/")
        search_from = idx + len(suffix)


def _probe_wasm_gzip(base_url: str) -> Dict[str, Any]:
    # Kiểm tra nén gzip trên gói WASM nếu truy cập qua NGINX cổng 80 (có index.html)
    try:
        st_idx, _, idx_raw, ms_idx = http_req(base_url, "GET", "/")
        if st_idx != 200:
            return {"tested": False}
        html = idx_raw.decode("utf-8", errors="replace")
        wasm_path = _extract_wasm_path(html)
        if not wasm_path:
            return {"tested": False}
        st_raw, _, body_raw, ms_raw = http_req(
            base_url, "GET", wasm_path, headers={"Accept-Encoding": "identity"}
        )
        st_gz, hdr_gz, body_gz, ms_gz = http_req(
            base_url, "GET", wasm_path, headers={"Accept-Encoding": "gzip"}
        )
        return {
            "tested": True,
            "index_ms": ms_idx,
            "wasm_path": wasm_path,
            "status_raw": st_raw,
            "raw_bytes": len(body_raw),
            "raw_ms": ms_raw,
            "status_gzip": st_gz,
            "content_encoding": hdr_gz.get("content-encoding", ""),
            "gzip_bytes": len(body_gz),
            "gzip_ms": ms_gz,
            "compression_ratio_pct": round(
                (1.0 - (len(body_gz) / len(body_raw))) * 100.0, 2
            )
            if body_raw
            else 0.0,
        }
    except Exception as e:
        return {"tested": False, "error": str(e)}


def _probe_sse_headers(base_url: str) -> Dict[str, Any]:
    # Kiểm tra header SSE (đóng ngay sau khi nhận response headers)
    try:
        parsed = urllib.parse.urlparse(base_url)
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=5)
        t0 = time.perf_counter()
        conn.request("GET", "/api/events/stream", headers={"Accept": "text/event-stream"})
        resp = conn.getresponse()
        sse_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        sse_probe = {
            "ok": resp.status == 200 and "text/event-stream" in hdrs.get("content-type", ""),
            "status": resp.status,
            "content_type": hdrs.get("content-type", ""),
            "cache_control": hdrs.get("cache-control", ""),
            "x_accel_buffering": hdrs.get("x-accel-buffering", ""),
            "connect_ms": sse_ms,
        }
        conn.close()
        return sse_probe
    except Exception as e:
        return {"ok": False, "error": str(e)}


def check_single_origin_and_wasm(base_url: str) -> Dict[str, Any]:
    st_health, _, health_json, ms_health = http_json(base_url, "GET", "/api/health")
    st_plants, _, plants_json, ms_plants = http_json(base_url, "GET", "/api/plants")

    if isinstance(plants_json, dict):
        plants_list = plants_json.get("plants") if isinstance(plants_json.get("plants"), list) else []
    elif isinstance(plants_json, list):
        plants_list = plants_json
    else:
        plants_list = []
    pmtiles_urls = {
        str(p.get("plant_code")): str(p.get("pmtiles_url"))
        for p in plants_list
        if isinstance(p, dict) and p.get("plant_code")
    }

    wasm_probe = _probe_wasm_gzip(base_url)
    sse_probe = _probe_sse_headers(base_url)

    ok = (
        st_health == 200
        and isinstance(health_json, dict)
        and health_json.get("postgis_connected") is True
        and st_plants == 200
        and len(plants_list) == 4
        and sse_probe.get("ok") is True
    )
    return {
        "check_id": "7.0-01",
        "name": "NGINX Single-Origin / Health / Dynamic pmtiles_url / SSE Headers",
        "passed": ok,
        "health_status": st_health,
        "health_ms": ms_health,
        "plants_status": st_plants,
        "plants_ms": ms_plants,
        "plants_count": len(plants_list),
        "pmtiles_urls": pmtiles_urls,
        "wasm_gzip_probe": wasm_probe,
        "sse_probe": sse_probe,
    }


def _benchmark_single_plant_pmtiles(
    source_name: str,
    base_url: str,
    fname: str,
    repeats: int,
    origin_header: Optional[str],
) -> Tuple[Dict[str, Any], List[float], List[float], bool]:
    path = f"/tiles/{fname}" if source_name == "local" else f"/{fname}"
    req_headers = {"Range": "bytes=0-16383"}
    if origin_header:
        req_headers["Origin"] = origin_header
    chk_headers = dict(req_headers)
    chk_headers["Range"] = "bytes=16384-49151"

    plant_hdr_ms: List[float] = []
    plant_chk_ms: List[float] = []
    last_st_hdr = 0
    last_st_chk = 0
    content_range = ""
    cors_acao = ""
    error_msg = None
    plant_all_206 = True

    for _ in range(repeats):
        try:
            st_h, hdr_h, _, ms_h = http_req(base_url, "GET", path, headers=req_headers, timeout=10)
            last_st_hdr = st_h
            content_range = hdr_h.get("content-range", "")
            cors_acao = hdr_h.get("access-control-allow-origin", "")
            if st_h == 206:
                plant_hdr_ms.append(ms_h)
            else:
                plant_all_206 = False

            st_c, _, _, ms_c = http_req(base_url, "GET", path, headers=chk_headers, timeout=10)
            last_st_chk = st_c
            if st_c == 206:
                plant_chk_ms.append(ms_c)
            else:
                plant_all_206 = False
        except Exception as e:
            plant_all_206 = False
            error_msg = str(e)
            break

    plant_summary = {
        "path": path,
        "status_header": last_st_hdr,
        "status_chunk": last_st_chk,
        "content_range": content_range,
        "cors_allow_origin": cors_acao,
        "header_p50_ms": percentile(plant_hdr_ms, 50),
        "chunk_p50_ms": percentile(plant_chk_ms, 50),
        "error": error_msg,
    }
    return plant_summary, plant_hdr_ms, plant_chk_ms, plant_all_206


def benchmark_pmtiles_range_source(
    source_name: str,
    base_url: str,
    repeats: int,
    origin_header: Optional[str] = None,
) -> Dict[str, Any]:
    latencies_header: List[float] = []
    latencies_chunk: List[float] = []
    per_plant: Dict[str, Any] = {}
    all_206 = True

    for code, fname in PLANT_FILES.items():
        plant_summary, plant_hdr_ms, plant_chk_ms, plant_ok = _benchmark_single_plant_pmtiles(
            source_name, base_url, fname, repeats, origin_header
        )
        per_plant[code] = plant_summary
        latencies_header.extend(plant_hdr_ms)
        latencies_chunk.extend(plant_chk_ms)
        all_206 = all_206 and plant_ok

    return {
        "source": source_name,
        "base_url": base_url,
        "repeats_per_plant": repeats,
        "all_206_ok": all_206 and len(latencies_header) > 0,
        "header_16kb_avg_ms": round(statistics.mean(latencies_header), 2) if latencies_header else None,
        "header_16kb_p50_ms": percentile(latencies_header, 50) if latencies_header else None,
        "header_16kb_p95_ms": percentile(latencies_header, 95) if latencies_header else None,
        "chunk_32kb_avg_ms": round(statistics.mean(latencies_chunk), 2) if latencies_chunk else None,
        "chunk_32kb_p50_ms": percentile(latencies_chunk, 50) if latencies_chunk else None,
        "chunk_32kb_p95_ms": percentile(latencies_chunk, 95) if latencies_chunk else None,
        "per_plant": per_plant,
    }


def check_al_dataset_export(
    base_url: str,
    container: str,
    db_user: str,
    db_name: str,
    api_key: str,
    skip_db_seed: bool,
) -> Dict[str, Any]:
    if skip_db_seed:
        return {
            "check_id": CHECK_ID_AL_EXPORT,
            "name": CHECK_NAME_AL_EXPORT,
            "passed": True,
            "skipped": True,
            "reason": "skip_db_seed enabled",
        }

    auth_headers = {"x-api-key": api_key} if api_key else {}
    camp_name = f"BENCH_W7_AL_{uuid.uuid4().hex[:8]}"
    st_c, _, res_c, ms_c = http_json(
        base_url,
        "POST",
        "/api/campaigns",
        payload={
            "plant_code": "TN19",
            "campaign_name": camp_name,
            "uav_camera_model": "DJI_ZH20T",
            "planned_altitude_m": 31.0,
            "irradiance_wm2": 850.0,
            "ambient_temp_c": 32.0,
            "wind_speed_ms": 2.4,
            "relative_humidity_pct": 68.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85,
        },
        headers=auth_headers,
    )
    campaign_id = res_c.get("campaign_id") or res_c.get("id") if isinstance(res_c, dict) else None
    if st_c not in (200, 201) or not campaign_id:
        return {
            "check_id": CHECK_ID_AL_EXPORT,
            "name": CHECK_NAME_AL_EXPORT,
            "passed": False,
            "error": f"create_campaign failed: status={st_c} body={res_c}",
        }
    try:
        # Chèn 2 mẫu đã hậu kiểm (1 HUMAN_CONFIRMED, 1 HUMAN_CORRECTED) và 1 mẫu PENDING_QC (phải bị loại)
        seed_sql = f"""
        WITH target_mods AS (
            SELECT module_id, geom
            FROM solar_modules
            WHERE plant_id = (SELECT id FROM solar_plants WHERE plant_code = 'TN19')
            ORDER BY mvt_id ASC
            LIMIT 3
        ), numbered AS (
            SELECT module_id, geom, ROW_NUMBER() OVER (ORDER BY module_id) AS rn
            FROM target_mods
        )
        INSERT INTO module_inspection_logs (
            campaign_id, module_id, fault_class, iec_coa_class, om_priority,
            confidence, temp_max_c, temp_median_ref_c,
            temp_delta_measured_c, temp_delta_norm_1000wm2_c,
            hungarian_margin, anchoring_mode, qc_status,
            crop_rgb_url, crop_thermal_url, bbox_thermal_px, hotspot_geom
        )
        SELECT
            '{campaign_id}'::uuid,
            module_id,
            CASE rn WHEN 1 THEN 'Bypass' WHEN 2 THEN 'SingleHotSpot' ELSE 'MultiHotSpot' END,
            CASE rn WHEN 1 THEN 3 ELSE 2 END,
            CASE rn WHEN 1 THEN 'HIGH' ELSE 'MEDIUM' END,
            0.89, 64.2, 41.0, 23.2, 27.29,
            0.18, 'BIDIRECTIONAL',
            CASE rn WHEN 1 THEN 'HUMAN_CONFIRMED' WHEN 2 THEN 'HUMAN_CORRECTED' ELSE 'PENDING_QC' END,
            '/data/crops/demo_rgb.jpg',
            '/data/crops/demo_th.jpg',
            '{{"x": 160.0, "y": 128.0, "w": 64.0, "h": 128.0}}'::jsonb,
            geom
        FROM numbered;
        """
        run_psql(seed_sql, container, db_user, db_name)

        st_json, _, res_json, ms_json = http_json(
            base_url, "GET", f"/api/campaigns/{campaign_id}/al_dataset_export?format=json"
        )
        st_yolo, hdr_yolo, raw_yolo, ms_yolo = http_req(
            base_url, "GET", f"/api/campaigns/{campaign_id}/al_dataset_export?format=yolo"
        )
        yolo_txt = raw_yolo.decode("utf-8", errors="replace")

        total_samples = res_json.get("total_samples") if isinstance(res_json, dict) else -1
        confirmed_cnt = res_json.get("human_confirmed_count") if isinstance(res_json, dict) else -1
        corrected_cnt = res_json.get("human_corrected_count") if isinstance(res_json, dict) else -1
        schema_ver = res_json.get("schema_version") if isinstance(res_json, dict) else ""

        ok = (
            st_json == 200
            and st_yolo == 200
            and schema_ver == "solargis.al_export.v1"
            and total_samples == 2
            and confirmed_cnt == 1
            and corrected_cnt == 1
            and "2 0.300000 0.375000 0.100000 0.250000" in yolo_txt
            and "PENDING_QC" not in yolo_txt
        )
        return {
            "check_id": CHECK_ID_AL_EXPORT,
            "name": CHECK_NAME_AL_EXPORT,
            "passed": ok,
            "create_campaign_ms": ms_c,
            "json_status": st_json,
            "json_ms": ms_json,
            "yolo_status": st_yolo,
            "yolo_ms": ms_yolo,
            "yolo_content_type": hdr_yolo.get("content-type", ""),
            "total_samples": total_samples,
            "human_confirmed_count": confirmed_cnt,
            "human_corrected_count": corrected_cnt,
        }
    finally:
        try:
            run_psql(
                f"DELETE FROM flight_campaigns WHERE id = '{campaign_id}'::uuid;",
                container,
                db_user,
                db_name,
            )
        except Exception:
            pass


def _format_check_status(check: Dict[str, Any]) -> str:
    if check.get("passed"):
        return "PASS"
    if check.get("advisory"):
        return "UNPUBLISHED/SKIPPED"
    return "FAIL"


def main() -> int:
    parser = argparse.ArgumentParser(description="SolarGIS Week 7 Hybrid & R2 Benchmark")
    parser.add_argument("--url", default="http://127.0.0.1:80", help="Base URL (NGINX port 80 or Backend 8080)")
    parser.add_argument("--r2-base-url", default="https://cdn.solargis.id.vn", help="Cloudflare R2 public base URL")
    parser.add_argument("--repeats", type=int, default=5, help="Range request repeats per plant")
    parser.add_argument("--container", default="solargis_postgis", help="PostGIS Docker container name")
    parser.add_argument("--db-user", default=os.environ.get("POSTGRES_USER", "solargis"), help="PostgreSQL user")
    parser.add_argument("--db-name", default=os.environ.get("POSTGRES_DB", "solargis_db"), help="PostgreSQL db")
    parser.add_argument("--api-key", default=os.environ.get("SOLARGIS_API_KEY", ""), help="Optional mutating API key")
    parser.add_argument("--skip-db-seed", action="store_true", help="Skip DB seed for al_dataset_export check")
    args = parser.parse_args()

    out_dir = Path("docs/report/module-3/metrics")
    out_dir.mkdir(parents=True, exist_ok=True)

    c1 = check_single_origin_and_wasm(args.url)
    c2_local = benchmark_pmtiles_range_source("local", args.url, args.repeats)
    c2_r2 = benchmark_pmtiles_range_source(
        "cloudflare_r2", args.r2_base_url, max(1, min(2, args.repeats)), origin_header="http://localhost"
    )
    c3 = check_al_dataset_export(
        args.url, args.container, args.db_user, args.db_name, args.api_key, args.skip_db_seed
    )

    checks = [
        c1,
        {
            "check_id": "7.0-02",
            "name": "PMTiles HTTP 206 Range Requests (Local NGINX/Backend)",
            "passed": c2_local["all_206_ok"],
            "details": c2_local,
        },
        {
            "check_id": "7.0-03",
            "name": "PMTiles HTTP 206 Probe (Cloudflare R2 Public)",
            "passed": c2_r2["all_206_ok"],
            "advisory": True,
            "details": c2_r2,
        },
        c3,
    ]

    core_passed = all(c.get("passed") for c in checks if not c.get("advisory"))
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_url": args.url,
        "r2_base_url": args.r2_base_url,
        "core_passed": core_passed,
        "r2_public_ready": c2_r2["all_206_ok"],
        "checks": checks,
    }

    json_path = out_dir / "week7_hybrid_r2_benchmark.json"
    csv_path = out_dir / "week7_hybrid_r2_benchmark.csv"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["check_id", "name", "status", "advisory", "key_metric"])
        for c in checks:
            status = _format_check_status(c)
            if c["check_id"] == "7.0-01":
                gz = c.get("wasm_gzip_probe", {})
                metric = f"plants={c.get('plants_count')} sse_ms={c.get('sse_probe',{}).get('connect_ms')} wasm_gzip={gz.get('gzip_bytes','-')}"
            elif c["check_id"] == "7.0-02":
                d = c["details"]
                metric = f"hdr_p50={d.get('header_16kb_p50_ms')}ms chk_p50={d.get('chunk_32kb_p50_ms')}ms"
            elif c["check_id"] == "7.0-03":
                d = c["details"]
                metric = f"all_206={d.get('all_206_ok')} hdr_p50={d.get('header_16kb_p50_ms')}ms"
            else:
                metric = f"json_ms={c.get('json_ms')} yolo_ms={c.get('yolo_ms')} samples={c.get('total_samples')}"
            writer.writerow([c["check_id"], c["name"], status, bool(c.get("advisory")), metric])

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nSaved: {json_path} and {csv_path}")
    return 0 if core_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
