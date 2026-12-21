#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
benchmark_week6_0_hardening.py — Kiểm chứng & Benchmark Đầu việc 6.0 (Tuần 6 - Module 3)
Kiểm tra toàn diện các hạng mục Contract-Preserving Hardening (100% thư viện chuẩn Python):
  1. Diệt tích Đề-các SQL trên GET /api/plants/{TN19,BIM2,TNDL,TT12}/blocks_summary (= 145.979 tấm)
     và đồng bộ động capacity_mwp trên GET /api/plants.
  2. PostGIS geom_3857 + GIST Index + pg_trgm GIN Index (EXPLAIN ANALYZE + độ trễ API /tiles & /search).
  3. ETag / If-None-Match (304 Not Modified) & xóa cache có chọn lọc theo plant_id khi PATCH QC.
  4. Trigger 02_triggers.sql bỏ qua đợt PENDING rỗng & tự đồng bộ sau ON DELETE CASCADE (0% Ghost State).
  5. Streaming Multipart Upload: chặn tệp sai JPEG magic (400 Bad Request), tải 3 lô × 6 cặp hợp lệ
     kèm XMP/SOF và theo dõi bộ nhớ container backend trước/sau upload.

Cách chạy (khi `solargis_postgis`, `solargis_redis`, `solargis_backend` đang bật):
  python modules/module3_digital_twin_app/scripts/benchmark_week6_0_hardening.py --url http://127.0.0.1:8080
"""

from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import shutil
import statistics
import subprocess
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


EXPECTED_PLANT_MODULES: Dict[str, int] = {
    "TN19": 36739,
    "BIM2": 21418,
    "TNDL": 50825,
    "TT12": 36997,
}

TN19_TILE = "/api/tiles/TN19/16/52584/30674.mvt"
BIM2_TILE = "/api/tiles/BIM2/16/52588/30669.mvt"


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
    base_url: str,
    method: str,
    path: str,
    body: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Dict[str, str], bytes, float]:
    safe_host, safe_port = _parse_local_http_target(base_url)
    conn = http.client.HTTPConnection(safe_host, safe_port, timeout=60)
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
) -> Tuple[int, Dict[str, str], Any, float]:
    body = None
    headers: Dict[str, str] = {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    st, hdr, raw, ms = http_req(base_url, method, path, body=body, headers=headers)
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        parsed = {"raw": raw.decode("utf-8", errors="replace")}
    return st, hdr, parsed, ms


SAFE_CONTAINER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
MIME_JPEG = "image/jpeg"


def _validate_container_name(container_name: str) -> str:
    if not SAFE_CONTAINER_RE.fullmatch(container_name):
        raise ValueError(f"Invalid container name: {container_name!r}")
    return container_name


def run_psql(pg_container: str, sql: str) -> str:
    safe_container = _validate_container_name(pg_container)
    return subprocess.check_output(
        [
            "docker",
            "exec",
            safe_container,
            "psql",
            "-U",
            "solargis",
            "-d",
            "solargis_db",
            "-q",
            "-t",
            "-A",
            "-c",
            sql,
        ],
        text=True,
        encoding="utf-8",
    ).strip()


def read_container_mem(container_name: str) -> Optional[str]:
    try:
        out = subprocess.check_output(
            ["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", container_name],
            text=True,
            encoding="utf-8",
            stderr=subprocess.DEVNULL,
        ).strip()
        return out or None
    except Exception:
        return None


def build_minimal_dji_jpeg(width: int, height: int, target_bytes: int, is_thermal: bool) -> bytes:
    """Tạo ảnh JPEG hợp lệ (FFD8FF + APP1 XMP DJI + SOF0 thật + padding) phục vụ benchmark stream."""
    xmp_xml = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description drone-dji:RelativeAltitude="+31.2" '
        'drone-dji:GimbalYawDegree="-90.0" drone-dji:GimbalPitchDegree="-89.5" '
        'drone-dji:RtkFlag="50" drone-dji:DewarpFlag="1" '
        'drone-dji:GpsLatitude="+11.424010" drone-dji:GpsLongitude="+108.851834" '
        'drone-dji:DewarpData="2026-04-11;2850.0,2850.0,0.5,-1.2,-0.01,0.002,0.0,0.0,0.0"/>'
        "</rdf:RDF></x:xmpmeta>"
    ).encode("utf-8")

    parts: List[bytes] = [b"\xFF\xD8"]
    app1_len = len(xmp_xml) + 2
    parts.append(b"\xFF\xE1" + app1_len.to_bytes(2, "big") + xmp_xml)

    sof_payload = (
        b"\x08"
        + height.to_bytes(2, "big")
        + width.to_bytes(2, "big")
        + b"\x01\x01\x11\x00"
    )
    sof_len = len(sof_payload) + 2
    parts.append(b"\xFF\xC0" + sof_len.to_bytes(2, "big") + sof_payload)

    current_len = sum(len(p) for p in parts) + 2
    remaining = max(0, target_bytes - current_len)
    pad_byte = b"\x54" if is_thermal else b"\x57"
    while remaining > 0:
        chunk_data_len = min(remaining, 60000)
        seg_len = chunk_data_len + 2
        parts.append(b"\xFF\xEE" + seg_len.to_bytes(2, "big") + (pad_byte * chunk_data_len))
        remaining -= chunk_data_len

    parts.append(b"\xFF\xD9")
    return b"".join(parts)


def encode_multipart_form(
    fields: Dict[str, str],
    files: List[Tuple[str, str, bytes, str]],
) -> Tuple[bytes, str]:
    boundary = f"----SolarGISBench{uuid.uuid4().hex}"
    chunks: List[bytes] = []
    for k, v in fields.items():
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                f"{v}\r\n"
            ).encode("utf-8")
        )
    for field_name, filename, data, content_type in files:
        chunks.extend(
            [
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                    f"Content-Type: {content_type}\r\n\r\n"
                ).encode("utf-8"),
                data,
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def create_temp_campaign(base_url: str, name: str, flight_date: str, plant_code: str = "TN19") -> str:
    st, _, resp, _ = http_json(
        base_url,
        "POST",
        "/api/campaigns",
        {
            "plant_code": plant_code,
            "campaign_name": name,
            "flight_date": flight_date,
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
    assert st == 201, f"Không tạo được campaign test ({st}): {resp}"
    return str(resp["campaign_id"])


def check_blocks_summary_and_capacity(base_url: str) -> Dict[str, Any]:
    st_p, _, plants_json, plants_ms = http_json(base_url, "GET", "/api/plants")
    assert st_p == 200, f"GET /api/plants thất bại ({st_p})"
    plants = plants_json.get("plants", [])
    capacities = {p["plant_code"]: p.get("capacity_mwp") for p in plants}
    cap_ok = all(
        code in capacities and isinstance(capacities[code], (int, float)) and capacities[code] > 0
        for code in EXPECTED_PLANT_MODULES
    )

    per_plant: Dict[str, Any] = {}
    total_actual = 0
    for code, expected in EXPECTED_PLANT_MODULES.items():
        st_b, _, blocks_json, b_ms = http_json(base_url, "GET", f"/api/plants/{code}/blocks_summary")
        assert st_b == 200, f"GET /api/plants/{code}/blocks_summary thất bại ({st_b})"
        blocks = blocks_json.get("blocks", [])
        mod_sum = sum(int(b.get("module_count", 0)) for b in blocks)
        str_sum = sum(int(b.get("string_count", 0)) for b in blocks)
        total_actual += mod_sum
        per_plant[code] = {
            "blocks_count": len(blocks),
            "string_count_sum": str_sum,
            "module_count_sum": mod_sum,
            "expected_modules": expected,
            "exact_match": mod_sum == expected,
            "latency_ms": b_ms,
        }

    all_match = all(v["exact_match"] for v in per_plant.values()) and total_actual == 145979
    return {
        "passed": bool(cap_ok and all_match),
        "plants_latency_ms": plants_ms,
        "dynamic_capacity_mwp": capacities,
        "total_modules_actual": total_actual,
        "total_modules_expected": 145979,
        "per_plant": per_plant,
    }


def parse_explain_exec_ms(raw_json: str) -> Optional[float]:
    try:
        parsed = json.loads(raw_json)
        return round(float(parsed[0]["Execution Time"]), 3)
    except Exception:
        return None


def check_postgis_geom3857_and_pg_trgm(base_url: str, pg_container: str) -> Dict[str, Any]:
    try:
        counts_raw = run_psql(
            pg_container,
            "SELECT COUNT(*), COUNT(geom_3857) FROM solar_modules;",
        )
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            "Thiếu cột geom_3857 trong PostGIS. Hãy nạp migration trước: "
            "Get-Content infra/postgres/migrations/20261214_task6_0_hardening.sql | "
            f"docker exec -i {pg_container} psql -U solargis -d solargis_db"
        ) from exc
    tot_s, geom3857_s = (counts_raw.split("|") + ["0", "0"])[:2]
    tot_modules = int(tot_s or 0)
    geom3857_populated = int(geom3857_s or 0)

    ext_ok = run_psql(pg_container, "SELECT COUNT(*) FROM pg_extension WHERE extname = 'pg_trgm';")
    idx_count = int(
        run_psql(
            pg_container,
            """
            SELECT COUNT(*) FROM pg_indexes
            WHERE indexname IN (
                'idx_solar_modules_geom_3857',
                'idx_solar_modules_id_trgm',
                'idx_solar_blocks_code_trgm',
                'idx_solar_strings_code_trgm'
            );
            """,
        )
        or 0
    )

    mvt_explain = run_psql(
        pg_container,
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT OCTET_LENGTH(get_solar_modules_mvt(16, 52584, 30674, 1));",
    )
    trgm_explain = run_psql(
        pg_container,
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT module_id FROM solar_modules WHERE module_id ILIKE '%block1_string4%' LIMIT 25;",
    )

    mvt_latencies: List[float] = []
    mvt_bytes = 0
    for _ in range(5):
        st, _, raw, ms = http_req(base_url, "GET", f"{TN19_TILE}?nocache=true")
        assert st == 200, f"MVT nocache request failed ({st})"
        mvt_latencies.append(ms)
        mvt_bytes = len(raw)

    search_latencies: List[float] = []
    search_hits = 0
    for _ in range(10):
        st, _, s_json, ms = http_json(base_url, "GET", "/api/modules/search?plant_key=TN19&q=block1_string4")
        assert st == 200, f"Search failed ({st})"
        search_latencies.append(ms)
        search_hits = len(s_json.get("items", []))

    passed = (
        tot_modules == 145979
        and geom3857_populated == tot_modules
        and int(ext_ok or 0) == 1
        and idx_count == 4
    )
    return {
        "passed": passed,
        "total_modules": tot_modules,
        "geom_3857_populated": geom3857_populated,
        "pg_trgm_enabled": int(ext_ok or 0) == 1,
        "hardening_indexes_present": idx_count,
        "mvt_db_exec_ms": parse_explain_exec_ms(mvt_explain),
        "trgm_search_db_exec_ms": parse_explain_exec_ms(trgm_explain),
        "mvt_http_nocache_p50_ms": round(statistics.median(mvt_latencies), 2),
        "mvt_http_nocache_mean_ms": round(statistics.mean(mvt_latencies), 2),
        "mvt_payload_bytes": mvt_bytes,
        "search_http_p50_ms": round(statistics.median(search_latencies), 2),
        "search_http_mean_ms": round(statistics.mean(search_latencies), 2),
        "search_hits": search_hits,
    }


def check_etag_and_selective_tile_cache(base_url: str, pg_container: str) -> Dict[str, Any]:
    # 1. Nạp cache TN19 và BIM2
    st1, hdr1, _, ms1 = http_req(base_url, "GET", TN19_TILE)
    assert st1 == 200 and hdr1.get("etag"), f"Không lấy được ETag TN19 ({st1})"
    etag_tn19 = hdr1["etag"]

    st2, hdr2, _, ms2 = http_req(base_url, "GET", TN19_TILE)
    assert st2 == 200 and hdr2.get("x-tile-cache") == "HIT", f"Lần 2 phải HIT ({hdr2})"

    st3, _, raw3, ms3 = http_req(
        base_url,
        "GET",
        TN19_TILE,
        headers={"If-None-Match": etag_tn19},
    )
    assert st3 == 304 and len(raw3) == 0, f"Kỳ vọng 304 Not Modified, nhận {st3}"

    st_b1, _, _, _ = http_req(base_url, "GET", BIM2_TILE)
    assert st_b1 == 200
    st_b2, hdr_b2, _, _ = http_req(base_url, "GET", BIM2_TILE)
    assert st_b2 == 200 and hdr_b2.get("x-tile-cache") == "HIT"

    # 2. Tạo 1 log tạm trên TN19 rồi PATCH QC -> chỉ xóa cache TN19 (plant_id=1), BIM2 (plant_id=2) vẫn HIT
    cid = create_temp_campaign(base_url, f"BENCH_CACHE_{uuid.uuid4().hex[:6]}", "2090-01-01T00:00:00Z", "TN19")
    try:
        log_id_raw = run_psql(
            pg_container,
            f"""
            INSERT INTO module_inspection_logs (
                campaign_id, module_id, fault_class, iec_coa_class, om_priority,
                confidence, temp_max_c, temp_median_ref_c, temp_delta_measured_c,
                temp_delta_norm_1000wm2_c, qc_status, bbox_thermal_px
            )
            SELECT '{cid}', m.module_id, 'SingleHotSpot', 2, 'MEDIUM',
                   0.91, 61.0, 44.0, 17.0, 19.8, 'PENDING_QC', '[10,10,20,20]'::jsonb
            FROM solar_modules m
            WHERE m.plant_id = 1 AND m.current_coa_class = 1
            ORDER BY m.mvt_id ASC LIMIT 1
            RETURNING id;
            """,
        )
        log_id = log_id_raw.splitlines()[0].strip() if log_id_raw else ""
        assert log_id, "Không tạo được log test QC"

        st_p, _, patch_resp, patch_ms = http_json(
            base_url,
            "PATCH",
            f"/api/inspections/{log_id}/qc",
            {"qc_status": "HUMAN_CONFIRMED", "reviewer_note": "bench 6.0 cache check"},
        )
        assert st_p == 200, f"PATCH QC thất bại ({st_p}): {patch_resp}"

        _, hdr_tn19_after, _, _ = http_req(base_url, "GET", TN19_TILE)
        _, hdr_bim2_after, _, _ = http_req(base_url, "GET", BIM2_TILE)
    finally:
        run_psql(pg_container, f"DELETE FROM flight_campaigns WHERE id = '{cid}';")

    tn19_invalidated = hdr_tn19_after.get("x-tile-cache") == "MISS"
    bim2_preserved = hdr_bim2_after.get("x-tile-cache") == "HIT"
    return {
        "passed": bool(st3 == 304 and tn19_invalidated and bim2_preserved),
        "etag": etag_tn19,
        "first_fetch_ms": ms1,
        "cached_hit_ms": ms2,
        "etag_304_ms": ms3,
        "qc_patch_ms": patch_ms,
        "tn19_after_qc_cache": hdr_tn19_after.get("x-tile-cache"),
        "bim2_after_qc_cache": hdr_bim2_after.get("x-tile-cache"),
    }


def check_trigger_pending_and_cascade_ghost_state(base_url: str, pg_container: str) -> Dict[str, Any]:
    target_mods_raw = run_psql(
        pg_container,
        """
        SELECT m.module_id
        FROM solar_modules m
        WHERE m.plant_id = 1
          AND m.current_coa_class = 1
          AND NOT EXISTS (SELECT 1 FROM module_inspection_logs l WHERE l.module_id = m.module_id)
        ORDER BY m.mvt_id ASC
        LIMIT 3;
        """,
    )
    target_mods = [line.strip() for line in target_mods_raw.splitlines() if line.strip()]
    assert len(target_mods) == 3, f"Không tìm đủ 3 tấm sạch trên TN19: {target_mods}"
    mods_sql = ", ".join(f"'{m}'" for m in target_mods)

    cid_real = create_temp_campaign(base_url, f"BENCH_REAL_{uuid.uuid4().hex[:6]}", "2090-02-01T00:00:00Z", "TN19")
    cid_pending: Optional[str] = None
    try:
        run_psql(pg_container, f"UPDATE flight_campaigns SET status = 'COMPLETED' WHERE id = '{cid_real}';")
        run_psql(
            pg_container,
            f"""
            INSERT INTO module_inspection_logs (
                campaign_id, module_id, fault_class, iec_coa_class, om_priority,
                confidence, temp_max_c, temp_median_ref_c, temp_delta_measured_c,
                temp_delta_norm_1000wm2_c, qc_status, bbox_thermal_px
            )
            SELECT '{cid_real}', module_id, 'Bypass', 3, 'HIGH',
                   0.95, 72.0, 44.0, 28.0, 32.5, 'AUTO_VERIFIED', '[15,15,25,25]'::jsonb
            FROM solar_modules WHERE module_id IN ({mods_sql});
            """,
        )

        coa_during = int(
            run_psql(
                pg_container,
                f"SELECT COUNT(*) FROM solar_modules WHERE module_id IN ({mods_sql}) AND current_coa_class = 3;",
            )
            or 0
        )

        # Tạo đợt PENDING rỗng có flight_date mới hơn hẳn (2099) để kiểm chứng không cướp is_latest
        cid_pending = create_temp_campaign(
            base_url, f"BENCH_PENDING_{uuid.uuid4().hex[:6]}", "2099-01-01T00:00:00Z", "TN19"
        )
        st_fs, _, fs_json, _ = http_json(base_url, "GET", f"/api/campaigns/{cid_real}/fault_states")
        assert st_fs == 200
        real_still_latest = bool(fs_json.get("is_latest") is True)

        # Xóa thẳng flight_campaigns (ON DELETE CASCADE) KHÔNG xóa log trước -> kiểm chứng trigger AFTER DELETE
        t0 = time.perf_counter()
        run_psql(pg_container, f"DELETE FROM flight_campaigns WHERE id = '{cid_real}';")
        cascade_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        restored_coa1 = int(
            run_psql(
                pg_container,
                f"SELECT COUNT(*) FROM solar_modules WHERE module_id IN ({mods_sql}) AND current_coa_class = 1 AND current_health_status = 'NORMAL';",
            )
            or 0
        )
    finally:
        run_psql(pg_container, f"DELETE FROM flight_campaigns WHERE id = '{cid_real}';")
        if cid_pending:
            run_psql(pg_container, f"DELETE FROM flight_campaigns WHERE id = '{cid_pending}';")

    return {
        "passed": bool(coa_during == 3 and real_still_latest and restored_coa1 == 3),
        "modules_coa3_after_insert": coa_during,
        "real_is_latest_despite_newer_pending": real_still_latest,
        "modules_restored_coa1_after_cascade_delete": restored_coa1,
        "cascade_reconcile_ms": cascade_ms,
    }


def check_streaming_upload_jpeg_magic_and_ram(base_url: str, pg_container: str) -> Dict[str, Any]:
    raw_cid = create_temp_campaign(base_url, f"BENCH_STREAM_{uuid.uuid4().hex[:6]}", "2090-03-01T00:00:00Z", "TN19")
    cid = str(uuid.UUID(raw_cid))
    uploads_root = (Path("data") / "uploads" / "TN19").resolve()
    upload_dir_host = (uploads_root / cid).resolve()
    if os.path.commonpath([str(uploads_root), str(upload_dir_host)]) != str(uploads_root):
        raise ValueError(f"Invalid upload cleanup directory: {upload_dir_host}")
    mem_before = read_container_mem("solargis_backend")

    try:
        # 1. Gửi tệp giả không phải JPEG magic 0xFF 0xD8 0xFF -> phải bị chặn HTTP 400
        bad_body, bad_ct = encode_multipart_form(
            {"dispatch_redis": "false", "is_final_strip": "true"},
            [("files", "FAKE_0001_W.JPG", b"NOT_A_REAL_JPEG_HEADER_PAYLOAD", MIME_JPEG)],
        )
        st_bad, _, bad_raw, bad_ms = http_req(
            base_url,
            "POST",
            f"/api/campaigns/{cid}/upload",
            body=bad_body,
            headers={"Content-Type": bad_ct},
        )

        # 2. Stream 3 lô liên tiếp × 6 cặp (36 tệp, ~256 KB/tệp => ~9 MB tổng) không đẩy Redis
        rgb_bytes = build_minimal_dji_jpeg(4056, 3040, 262_144, is_thermal=False)
        thm_bytes = build_minimal_dji_jpeg(640, 512, 262_144, is_thermal=True)

        total_pairs = 0
        total_files = 0
        total_server_ms = 0.0
        total_http_ms = 0.0
        total_dewarp = 0
        total_rtk = 0
        batch_details: List[Dict[str, Any]] = []

        for b_idx in range(3):
            batch_files: List[Tuple[str, str, bytes, str]] = []
            for p_idx in range(6):
                seq = b_idx * 6 + p_idx + 1
                batch_files.append(("files", f"DJI_BENCH_{seq:04d}_W.JPG", rgb_bytes, MIME_JPEG))
                batch_files.append(("files", f"DJI_BENCH_{seq:04d}_T.JPG", thm_bytes, MIME_JPEG))

            body, ct = encode_multipart_form(
                {
                    "strip_id": f"TN19_BENCH_BATCH_{b_idx + 1:02d}",
                    "dispatch_redis": "false",
                    "is_final_strip": "true" if b_idx == 2 else "false",
                },
                batch_files,
            )
            st_u, _, u_raw, u_http_ms = http_req(
                base_url,
                "POST",
                f"/api/campaigns/{cid}/upload",
                body=body,
                headers={"Content-Type": ct},
            )
            assert st_u == 201, f"Batch {b_idx + 1} upload thất bại ({st_u}): {u_raw.decode(errors='replace')}"
            u_json = json.loads(u_raw.decode("utf-8"))
            total_pairs += int(u_json["paired_count"])
            total_files += int(u_json["uploaded_files"])
            total_server_ms += float(u_json["elapsed_ms"])
            total_http_ms += u_http_ms
            total_dewarp += int(u_json["dewarp_applied_count"])
            total_rtk += int(u_json["rtk_fixed_count"])
            batch_details.append(
                {
                    "batch": b_idx + 1,
                    "pairs": int(u_json["paired_count"]),
                    "server_ms": float(u_json["elapsed_ms"]),
                    "http_ms": u_http_ms,
                }
            )

        mem_after = read_container_mem("solargis_backend")
    finally:
        run_psql(pg_container, f"DELETE FROM flight_campaigns WHERE id = '{cid}';")
        if upload_dir_host.exists():
            shutil.rmtree(upload_dir_host, ignore_errors=True)

    passed = st_bad == 400 and total_pairs == 18 and total_files == 36 and total_dewarp == 18 and total_rtk == 18
    return {
        "passed": passed,
        "invalid_jpeg_rejected_http_status": st_bad,
        "invalid_jpeg_reject_ms": bad_ms,
        "invalid_jpeg_error_msg": bad_raw.decode("utf-8", errors="replace"),
        "batches": 3,
        "total_files": total_files,
        "total_pairs": total_pairs,
        "dewarp_applied_count": total_dewarp,
        "rtk_fixed_count": total_rtk,
        "total_server_ms": round(total_server_ms, 2),
        "total_http_ms": round(total_http_ms, 2),
        "throughput_pairs_per_sec": round(total_pairs / max(total_http_ms / 1000.0, 0.001), 1),
        "backend_mem_before": mem_before,
        "backend_mem_after": mem_after,
        "batch_details": batch_details,
    }


def write_summary_csv(out_csv: Path, report: Dict[str, Any]) -> None:
    b1 = report["blocks_summary_and_capacity"]
    b2 = report["postgis_geom3857_and_pg_trgm"]
    b3 = report["etag_and_selective_tile_cache"]
    b4 = report["trigger_pending_and_cascade_ghost_state"]
    b5 = report["streaming_upload_jpeg_magic_and_ram"]

    rows = [
        {
            "check_id": "6.0-01",
            "category": "SQL Cartesian Fix & Dynamic Capacity",
            "metric": "SUM(module_count) across 4 plants",
            "value": str(b1["total_modules_actual"]),
            "target": "145979 + all capacity_mwp > 0",
            "passed": str(b1["passed"]),
        },
        {
            "check_id": "6.0-02",
            "category": "PostGIS geom_3857 MVT",
            "metric": "DB exec / HTTP nocache P50 (ms)",
            "value": f"{b2['mvt_db_exec_ms']} / {b2['mvt_http_nocache_p50_ms']}",
            "target": "geom_3857=145979 + GIST index",
            "passed": str(b2["passed"]),
        },
        {
            "check_id": "6.0-03",
            "category": "PostGIS pg_trgm Search",
            "metric": "DB exec / HTTP search P50 (ms)",
            "value": f"{b2['trgm_search_db_exec_ms']} / {b2['search_http_p50_ms']}",
            "target": "pg_trgm=1 + 3 GIN indexes",
            "passed": str(b2["passed"]),
        },
        {
            "check_id": "6.0-04",
            "category": "MVT ETag & Selective Cache",
            "metric": "If-None-Match status / TN19 vs BIM2 after QC",
            "value": f"{'304' if b3['passed'] else 'ERR'} | {b3['tn19_after_qc_cache']} vs {b3['bim2_after_qc_cache']}",
            "target": "304 + TN19=MISS + BIM2=HIT",
            "passed": str(b3["passed"]),
        },
        {
            "check_id": "6.0-05",
            "category": "Trigger Ghost State & ON DELETE CASCADE",
            "metric": "CoA3 -> CoA1 restored / reconcile (ms)",
            "value": f"{b4['modules_restored_coa1_after_cascade_delete']}/3 ({b4['cascade_reconcile_ms']} ms)",
            "target": "PENDING ignored + 3/3 CoA1 restored",
            "passed": str(b4["passed"]),
        },
        {
            "check_id": "6.0-06",
            "category": "Streaming Upload & JPEG Magic",
            "metric": "Invalid status | 18 pairs throughput (pairs/s)",
            "value": f"HTTP {b5['invalid_jpeg_rejected_http_status']} | {b5['throughput_pairs_per_sec']} p/s ({b5['backend_mem_before']} -> {b5['backend_mem_after']})",
            "target": "HTTP 400 + 18/18 pairs Dewarp/RTK",
            "passed": str(b5["passed"]),
        },
    ]

    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["check_id", "category", "metric", "value", "target", "passed"])
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark & kiểm chứng Đầu việc 6.0 (SolarGIS Module 3)")
    parser.add_argument("--url", default="http://127.0.0.1:8080", help="Base URL của Rust Axum Backend")
    parser.add_argument("--pg-container", default="solargis_postgis", help="Tên container PostGIS")
    args = parser.parse_args()

    st_h, _, health, _ = http_json(args.url, "GET", "/api/health")
    assert st_h == 200 and health.get("postgis_connected"), f"Backend/PostGIS chưa sẵn sàng: {health}"

    report: Dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "backend_url": args.url,
        "blocks_summary_and_capacity": check_blocks_summary_and_capacity(args.url),
        "postgis_geom3857_and_pg_trgm": check_postgis_geom3857_and_pg_trgm(args.url, args.pg_container),
        "etag_and_selective_tile_cache": check_etag_and_selective_tile_cache(args.url, args.pg_container),
        "trigger_pending_and_cascade_ghost_state": check_trigger_pending_and_cascade_ghost_state(
            args.url, args.pg_container
        ),
        "streaming_upload_jpeg_magic_and_ram": check_streaming_upload_jpeg_magic_and_ram(
            args.url, args.pg_container
        ),
    }
    all_passed = all(
        report[k]["passed"]
        for k in (
            "blocks_summary_and_capacity",
            "postgis_geom3857_and_pg_trgm",
            "etag_and_selective_tile_cache",
            "trigger_pending_and_cascade_ghost_state",
            "streaming_upload_jpeg_magic_and_ram",
        )
    )
    report["all_passed"] = all_passed

    out_dir = Path("docs/report/module-3/metrics")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "week6_0_hardening_benchmark.json"
    out_csv = out_dir / "week6_0_hardening_benchmark.csv"
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    write_summary_csv(out_csv, report)

    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\n[Task 6.0] Saved JSON: {out_json}")
    print(f"[Task 6.0] Saved CSV : {out_csv}")
    if not all_passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
