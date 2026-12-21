#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
benchmark_week6_typst_pdf.py — Kiểm thử Đầu việc 6.3 (Tuần 6 - Module 3)
Đo hiệu năng kết xuất PDF thật bằng Typst (tokio::task::spawn_blocking) tại 50 / 200 / 500 tấm lỗi
đồng thời kiểm chứng không làm nghẽn luồng phục vụ Vector Tiles (.mvt) chạy song song.

Cách chạy (khi Docker `solargis_backend` và `solargis_postgis` đang bật):
  python modules/module3_digital_twin_app/scripts/benchmark_week6_typst_pdf.py --url http://127.0.0.1:8080
"""

import argparse
import concurrent.futures
import http.client
import json
import re
import subprocess
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ALLOWED_LOCAL_HOSTS = {
    "127.0.0.1": "127.0.0.1",
    "localhost": "localhost",
    "::1": "::1",
}


def _parse_local_http_target(base_url: str) -> Tuple[str, int]:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported benchmark URL scheme: {parsed.scheme!r}")
    safe_host = ALLOWED_LOCAL_HOSTS.get((parsed.hostname or "").lower())
    if safe_host is None:
        raise ValueError(f"Benchmark URL host must be loopback/localhost, got: {parsed.hostname!r}")
    safe_port = int(parsed.port or (443 if parsed.scheme == "https" else 80))
    if not (1 <= safe_port <= 65535):
        raise ValueError(f"Invalid benchmark URL port: {safe_port}")
    return safe_host, safe_port


def http_req(
    base_url: str, method: str, path: str, body: Dict[str, Any] = None
) -> Tuple[int, Dict[str, str], bytes, float]:
    safe_host, safe_port = _parse_local_http_target(base_url)
    conn = http.client.HTTPConnection(safe_host, safe_port, timeout=60)
    headers = {}
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    t0 = time.perf_counter()
    conn.request(method, path, body=payload, headers=headers)
    resp = conn.getresponse()
    raw = resp.read()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    resp_headers = {k.lower(): v for k, v in resp.getheaders()}
    status = resp.status
    conn.close()
    return status, resp_headers, raw, elapsed_ms


def run_psql(sql: str, variables: Optional[Dict[str, str]] = None) -> str:
    cmd = [
        "docker",
        "exec",
        "-i",
        "solargis_postgis",
        "psql",
        "-U",
        "solargis",
        "-d",
        "solargis_db",
        "-v",
        "ON_ERROR_STOP=1",
        "-t",
        "-A",
    ]
    if variables:
        for key, val in variables.items():
            cmd.extend(["-v", f"{key}={val}"])
    return subprocess.check_output(cmd, input=sql, text=True).strip()


def parse_mem_mib(raw: str) -> Optional[float]:
    first = raw.split("/")[0].strip()
    if not first:
        return None
    for unit, scale in (("GiB", 1024.0), ("MiB", 1.0), ("KiB", 1.0 / 1024.0), ("GB", 953.674), ("MB", 0.953674), ("kB", 1.0 / 1024.0)):
        if first.endswith(unit):
            try:
                return round(float(first[: -len(unit)].strip()) * scale, 2)
            except ValueError:
                return None
    return None


SAFE_CONTAINER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _validate_container_name(container_name: str) -> str:
    if not SAFE_CONTAINER_RE.fullmatch(container_name):
        raise ValueError(f"Invalid container name: {container_name!r}")
    return container_name


def read_backend_rss_mb(container_name: str) -> Optional[float]:
    """Đọc chính xác VmRSS (MB) của tiến trình PID 1 trong container backend (fallback docker stats)."""
    safe_container = _validate_container_name(container_name)
    try:
        out = subprocess.check_output(
            ["docker", "exec", safe_container, "grep", "-m1", "VmRSS:", "/proc/1/status"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        parts = out.split()
        if len(parts) >= 2 and parts[1].isdigit():
            return round(int(parts[1]) / 1024.0, 2)
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", safe_container],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return parse_mem_mib(out)
    except Exception:
        return None


def mvt_spammer(base_url: str, count: int) -> Dict[str, float]:
    latencies: List[float] = []
    for _ in range(count):
        st, _, _, ms = http_req(base_url, "GET", "/api/tiles/TN19/18/210337/122697.mvt")
        if st == 200:
            latencies.append(ms)
    latencies.sort()
    p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0.0
    avg = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    return {"requests_ok": len(latencies), "avg_ms": avg, "p95_ms": round(p95, 2)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--backend-container", default="solargis_backend")
    args = parser.parse_args()

    results = []
    for fault_count in (50, 200, 500):
        st, _, raw, _ = http_req(
            args.url,
            "POST",
            "/api/campaigns",
            {
                "plant_code": "TN19",
                "campaign_name": f"BENCH_TYPST_{fault_count}",
                "flight_date": "2026-03-01T08:00:00Z",
                "uav_camera_model": "DJI_ZH20T",
                "planned_altitude_m": 31.0,
                "irradiance_wm2": 860.0,
                "ambient_temp_c": 32.0,
                "wind_speed_ms": 2.4,
                "relative_humidity_pct": 68.0,
                "reflected_temp_c": 5.0,
                "emissivity": 0.85,
            },
        )
        assert st == 201, f"Create campaign failed: {st} {raw.decode(errors='replace')}"
        cid = str(uuid.UUID(json.loads(raw)["campaign_id"]))

        try:
            run_psql(
                """
                INSERT INTO module_inspection_logs (
                    campaign_id, module_id, fault_class, iec_coa_class, om_priority,
                    confidence, temp_max_c, temp_median_ref_c, temp_delta_measured_c,
                    temp_delta_norm_1000wm2_c, spatial_iou, centroid_error_cm,
                    hungarian_margin, qc_status, bbox_thermal_px
                )
                SELECT
                    :'cid'::uuid,
                    m.module_id,
                    CASE WHEN row_number() OVER (ORDER BY m.mvt_id) % 4 = 0 THEN 'Bypass'
                         WHEN row_number() OVER (ORDER BY m.mvt_id) % 4 = 1 THEN 'SingleHotSpot'
                         WHEN row_number() OVER (ORDER BY m.mvt_id) % 4 = 2 THEN 'MultiHotSpot'
                         ELSE 'ModuleOpenCircuit' END,
                    CASE WHEN row_number() OVER (ORDER BY m.mvt_id) % 3 = 0 THEN 3 ELSE 2 END,
                    CASE WHEN row_number() OVER (ORDER BY m.mvt_id) % 3 = 0 THEN 'HIGH' ELSE 'MEDIUM' END,
                    0.93,
                    68.5,
                    45.0,
                    23.5,
                    27.3,
                    0.82,
                    11.5,
                    CASE WHEN row_number() OVER (ORDER BY m.mvt_id) <= 3 THEN 0.09 ELSE 0.28 END,
                    CASE WHEN row_number() OVER (ORDER BY m.mvt_id) <= 3 THEN 'PENDING_QC' ELSE 'AUTO_VERIFIED' END,
                    '[20, 20, 30, 30]'::jsonb
                FROM solar_modules m
                WHERE m.plant_id = 1
                ORDER BY m.mvt_id ASC
                LIMIT :fault_count;
                """,
                variables={"cid": cid, "fault_count": str(int(fault_count))},
            )

            # Kiểm tra QC Queue API
            q_st, _, q_raw, q_ms = http_req(args.url, "GET", f"/api/campaigns/{cid}/qc_queue")
            assert q_st == 200, f"qc_queue failed: {q_st}"
            q_json = json.loads(q_raw)

            # Đo RSS RAM trước và ngay sau khi Typst biên dịch song song với .mvt
            rss_before_mb = read_backend_rss_mb(args.backend_container)

            # Đo Typst PDF đồng thời với luồng MVT (.mvt) chạy song song
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                fut_mvt = pool.submit(mvt_spammer, args.url, 40)
                pdf_st, pdf_hdr, pdf_bytes, pdf_e2e_ms = http_req(
                    args.url, "POST", f"/api/campaigns/{cid}/report.pdf"
                )
                mvt_stats = fut_mvt.result()

            rss_after_mb = read_backend_rss_mb(args.backend_container)
            rss_delta_mb = (
                round(rss_after_mb - rss_before_mb, 2)
                if (rss_before_mb is not None and rss_after_mb is not None)
                else None
            )

            assert pdf_st == 200, f"PDF compile failed ({pdf_st}): {pdf_bytes.decode(errors='replace')}"
            assert pdf_bytes.startswith(b"%PDF-"), "Invalid PDF header!"

            compile_ms = float(pdf_hdr.get("x-report-compile-ms", "0") or "0")
            results.append(
                {
                    "fault_count": fault_count,
                    "typst_compile_ms": compile_ms,
                    "http_e2e_ms": pdf_e2e_ms,
                    "pdf_size_kb": round(len(pdf_bytes) / 1024.0, 2),
                    "qc_queue_ms": q_ms,
                    "human_review_ratio_pct": q_json["summary"]["human_review_ratio_pct"],
                    "rss_before_mb": rss_before_mb,
                    "rss_after_mb": rss_after_mb,
                    "rss_delta_mb": rss_delta_mb,
                    "parallel_mvt_during_pdf": mvt_stats,
                }
            )
        finally:
            run_psql(
                "DELETE FROM module_inspection_logs WHERE campaign_id = :'cid'::uuid;",
                variables={"cid": cid},
            )
            run_psql(
                "DELETE FROM flight_campaigns WHERE id = :'cid'::uuid;",
                variables={"cid": cid},
            )

    out_path = Path("docs/report/module-3/metrics/week6_typst_pdf_benchmark.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"typst_benchmarks": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"typst_benchmarks": results}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
