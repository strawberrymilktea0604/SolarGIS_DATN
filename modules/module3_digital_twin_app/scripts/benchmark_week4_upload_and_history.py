#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
benchmark_week4_upload_and_history.py
Kiểm thử thực nghiệm Đầu việc 4.3 & 5.3 (Tuần 4 - Module 3):
1. Đo tốc độ upload đa luồng 500 cặp ảnh DJI (_W.JPG + _T.JPG = 1.000 tệp)
   kèm bóc tách XMP bất đồng bộ bằng Tokio -> ghi raw_image_pairs PostGIS.
2. Kiểm chứng cô lập lịch sử đợt bay (T1 tháng 4 vs T2 tháng 10) & Trigger MAX(flight_date)
   + GET /api/campaigns/{id}/fault_states không bị Ghost State.
3. Xuất kết quả JSON về docs/report/module-3/metrics/week4_upload_and_history_benchmark.json.
"""

import argparse
import http.client
import json
import os
import shutil
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Tuple


CAMPAIGNS_API_PATH = "/api/campaigns"

DJI_XMP_TEMPLATE = (
    b"\xff\xd8\xff\xe1\x02\x00http://ns.adobe.com/xap/1.0/\x00"
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
    b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    b'<rdf:Description xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/" '
    b'drone-dji:RelativeAltitude="+31.05" '
    b'drone-dji:LRFTargetDistance="31.20" '
    b'drone-dji:GimbalYawDegree="-89.4" '
    b'drone-dji:GimbalPitchDegree="-90.0" '
    b'drone-dji:RtkFlag="50" '
    b'drone-dji:DewarpFlag="1" '
    b'drone-dji:DewarpData="2026-04-11;2912.45,2911.88,2032.15,1518.40,-0.0412,0.0185,-0.0003,0.0002,-0.0061" '
    b'drone-dji:GpsLatitude="+11.424010" '
    b'drone-dji:GpsLongitude="+108.851834" />'
    b"</rdf:RDF></x:xmpmeta>"
    + b"\xff\xd9"
)


from spatial_grid_index.geometry_utils import http_json_request


ALLOWED_LOCAL_SCHEMES = {
    "http": "http",
    "https": "https",
}
ALLOWED_LOCAL_HOSTS = {
    "127.0.0.1": "127.0.0.1",
    "localhost": "localhost",
    "::1": "::1",
}


def _parse_local_http_target(base_url: str) -> Tuple[str, str, int]:
    parsed = urllib.parse.urlparse(base_url)
    safe_scheme = ALLOWED_LOCAL_SCHEMES.get(parsed.scheme.lower())
    if safe_scheme is None:
        raise ValueError(f"Unsupported benchmark URL scheme: {parsed.scheme!r}")
    safe_host = ALLOWED_LOCAL_HOSTS.get((parsed.hostname or "").lower())
    if safe_host is None:
        raise ValueError(f"Benchmark URL host must be loopback/localhost, got: {parsed.hostname!r}")
    safe_port = int(parsed.port or (443 if safe_scheme == "https" else 80))
    if not (1 <= safe_port <= 65535):
        raise ValueError(f"Invalid benchmark URL port: {safe_port}")
    return safe_scheme, safe_host, safe_port


def http_json(base_url: str, method: str, path: str, body: Dict[str, Any] = None) -> Tuple[int, Dict[str, Any]]:
    safe_scheme, safe_host, safe_port = _parse_local_http_target(base_url)
    safe_base_url = urllib.parse.urlunparse((safe_scheme, f"{safe_host}:{safe_port}", "", "", "", ""))
    return http_json_request(safe_base_url, method, path, body=body, timeout=120)


def upload_multipart(
    base_url: str,
    campaign_id: str,
    strip_id: str,
    files: List[Tuple[str, bytes]],
    dispatch_redis: bool = False,
) -> Tuple[int, Dict[str, Any], float]:
    boundary = "----SolarGISBenchBoundary7d9e4a"
    chunks: List[bytes] = []

    for name, val in [("strip_id", strip_id), ("dispatch_redis", "true" if dispatch_redis else "false")]:
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode(),
        ])

    for fname, data in files:
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            (
                f'Content-Disposition: form-data; name="files"; filename="{fname}"\r\n'
                f"Content-Type: image/jpeg\r\n\r\n".encode()
            ),
            data,
            b"\r\n",
        ])

    chunks.append(f"--{boundary}--\r\n".encode())
    body = b"".join(chunks)

    _, safe_host, safe_port = _parse_local_http_target(base_url)
    conn = http.client.HTTPConnection(safe_host, safe_port, timeout=180)
    t0 = time.perf_counter()
    conn.request(
        "POST",
        f"/api/campaigns/{campaign_id}/upload",
        body=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(body)),
        },
    )
    resp = conn.getresponse()
    raw = resp.read().decode("utf-8", errors="replace")
    e2e_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    conn.close()
    return resp.status, json.loads(raw), e2e_ms


def run_psql(sql: str) -> str:
    out = subprocess.check_output(
        [
            "docker",
            "exec",
            "solargis_postgis",
            "psql",
            "-U",
            "solargis",
            "-d",
            "solargis_db",
            "-t",
            "-A",
            "-c",
            sql,
        ],
        text=True,
    )
    return out.strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8082")
    parser.add_argument("--pairs", type=int, default=500)
    args = parser.parse_args()

    # 1. Benchmark Upload 500 cặp ảnh (1.000 tệp _W.JPG & _T.JPG)
    status, created = http_json(
        args.url,
        "POST",
        CAMPAIGNS_API_PATH,
        {
            "plant_code": "TN19",
            "campaign_name": f"BENCH_UPLOAD_{args.pairs}PAIRS",
            "uav_camera_model": "DJI_ZH20T",
            "planned_altitude_m": 31.0,
            "irradiance_wm2": 580.0,  # Thử luôn cờ low_irradiance_warning < 600
            "ambient_temp_c": 32.0,
            "wind_speed_ms": 2.4,
            "relative_humidity_pct": 68.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85,
        },
    )
    assert status == 201, f"Create campaign failed: {status} {created}"
    assert created.get("low_irradiance_warning") is True, "Expected low_irradiance_warning=True"
    upload_camp_id = created["campaign_id"]

    files: List[Tuple[str, bytes]] = []
    # Thêm nhiễu vài KB padding cho gần thực tế XMP + ảnh nhỏ (~4 KB/tệp)
    sample_jpeg = DJI_XMP_TEMPLATE + (b"\x00" * 3072)
    for i in range(1, args.pairs + 1):
        files.extend([
            (f"DJI_20260411_{i:04d}_W.JPG", sample_jpeg),
            (f"DJI_20260411_{i:04d}_T.JPG", sample_jpeg),
        ])

    up_status, up_resp, e2e_ms = upload_multipart(
        args.url,
        upload_camp_id,
        f"TN19_BENCH_STRIP_{args.pairs}",
        files,
        dispatch_redis=False,
    )
    assert up_status == 201, f"Upload failed: {up_status} {up_resp}"
    assert up_resp["paired_count"] == args.pairs
    assert up_resp["dewarp_applied_count"] == args.pairs
    assert up_resp["rtk_fixed_count"] == args.pairs

    # Dọn bản ghi & thư mục upload tạm sau khi đo xong
    run_psql(f"DELETE FROM flight_campaigns WHERE id = '{upload_camp_id}';")
    temp_upload_dir = Path("data/uploads/TN19") / upload_camp_id
    if temp_upload_dir.exists():
        shutil.rmtree(temp_upload_dir, ignore_errors=True)

    # 2. Kiểm chứng Chuyển đổi Lịch sử Đợt bay T1 (Tháng 4) vs T2 (Tháng 10) & Trigger MAX(flight_date)
    # Lấy 10 module đang bình thường (CoA = 1) tại TN19
    healthy_mods = run_psql(
        "SELECT module_id || ',' || mvt_id FROM solar_modules "
        "WHERE plant_id = 1 AND current_coa_class = 1 ORDER BY mvt_id DESC LIMIT 10;"
    ).splitlines()
    assert len(healthy_mods) == 10, "Không đủ 10 module CoA 1 tại TN19 để kiểm thử."
    t1_mods = [line.split(",") for line in healthy_mods[:5]]
    t2_mods = [line.split(",") for line in healthy_mods[5:10]]

    st1, c1 = http_json(
        args.url,
        "POST",
        CAMPAIGNS_API_PATH,
        {
            "plant_code": "TN19",
            "campaign_name": "BENCH_HIST_T1_APR",
            "flight_date": "2026-04-15T09:00:00Z",
            "uav_camera_model": "DJI_ZH20T",
            "planned_altitude_m": 31.0,
            "irradiance_wm2": 850.0,
            "ambient_temp_c": 31.0,
            "wind_speed_ms": 2.2,
            "relative_humidity_pct": 65.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85,
        },
    )
    st2, c2 = http_json(
        args.url,
        "POST",
        CAMPAIGNS_API_PATH,
        {
            "plant_code": "TN19",
            "campaign_name": "BENCH_HIST_T2_NEWEST",
            "flight_date": "2027-01-15T09:00:00Z",
            "uav_camera_model": "DJI_ZH20T",
            "planned_altitude_m": 31.0,
            "irradiance_wm2": 880.0,
            "ambient_temp_c": 33.0,
            "wind_speed_ms": 2.6,
            "relative_humidity_pct": 70.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85,
        },
    )
    assert st1 == 201 and st2 == 201
    t1_id, t2_id = c1["campaign_id"], c2["campaign_id"]

    try:
        # Chèn T2 (mới hơn) trước, rồi mới re-upload/chèn T1 (cũ hơn) để thử Trigger MAX(flight_date)
        for mid, _ in t2_mods:
            run_psql(
                f"INSERT INTO module_inspection_logs (campaign_id, module_id, fault_class, iec_coa_class, "
                f"om_priority, confidence, temp_max_c, temp_median_ref_c, temp_delta_measured_c, "
                f"temp_delta_norm_1000wm2_c, bbox_thermal_px) "
                f"VALUES ('{t2_id}', '{mid}', 'Bypass', 3, 'HIGH', 0.94, 71.2, 46.0, 25.2, 28.6, '[20,20,30,30]'::jsonb);"
            )
        for mid, _ in t1_mods:
            run_psql(
                f"INSERT INTO module_inspection_logs (campaign_id, module_id, fault_class, iec_coa_class, "
                f"om_priority, confidence, temp_max_c, temp_median_ref_c, temp_delta_measured_c, "
                f"temp_delta_norm_1000wm2_c, bbox_thermal_px) "
                f"VALUES ('{t1_id}', '{mid}', 'SingleHotSpot', 2, 'MEDIUM', 0.88, 57.5, 45.0, 12.5, 14.7, '[25,25,25,25]'::jsonb);"
            )

        # Kiểm tra solar_modules: T1 KHÔNG được ghi đè lên trạng thái hiện tại, T2 vẫn giữ CoA 3
        t1_coa_in_master = run_psql(
            "SELECT MAX(current_coa_class) FROM solar_modules WHERE module_id IN ("
            + ",".join(f"'{m}'" for m, _ in t1_mods)
            + ");"
        )
        t2_coa_in_master = run_psql(
            "SELECT MIN(current_coa_class) FROM solar_modules WHERE module_id IN ("
            + ",".join(f"'{m}'" for m, _ in t2_mods)
            + ");"
        )
        assert t1_coa_in_master == "1", f"Trigger ghi đè sai đợt cũ T1 -> {t1_coa_in_master}"
        assert t2_coa_in_master == "3", f"Trigger không cập nhật T2 -> {t2_coa_in_master}"

        # Kiểm tra GET /api/campaigns/{id}/fault_states cho T1 (is_latest=False) & T2 (is_latest=True)
        t0_fs = time.perf_counter()
        s1, fs1 = http_json(args.url, "GET", f"/api/campaigns/{t1_id}/fault_states")
        fs1_ms = round((time.perf_counter() - t0_fs) * 1000.0, 2)
        s2, fs2 = http_json(args.url, "GET", f"/api/campaigns/{t2_id}/fault_states")
        assert s1 == 200 and s2 == 200
        assert fs1["is_latest"] is False and len(fs1["faults"]) == 5
        assert fs2["is_latest"] is True and len(fs2["faults"]) == 5
        t1_returned = {f["mvt_id"] for f in fs1["faults"]}
        t2_returned = {f["mvt_id"] for f in fs2["faults"]}
        assert t1_returned.isdisjoint(t2_returned), "Ghost state overlap giữa T1 và T2!"
    finally:
        # Xóa log trước để Trigger AFTER DELETE thấy flight_date và khôi phục solar_modules về CoA 1
        run_psql(f"DELETE FROM module_inspection_logs WHERE campaign_id IN ('{t1_id}', '{t2_id}');")
        run_psql(f"DELETE FROM flight_campaigns WHERE id IN ('{t1_id}', '{t2_id}');")

    t2_restored_coa = run_psql(
        "SELECT MAX(current_coa_class) FROM solar_modules WHERE module_id IN ("
        + ",".join(f"'{m}'" for m, _ in t2_mods)
        + ");"
    )
    assert t2_restored_coa == "1", f"Trigger DELETE chưa trả về CoA 1 -> {t2_restored_coa}"

    result = {
        "upload_benchmark": {
            "pairs": args.pairs,
            "total_files": up_resp["uploaded_files"],
            "server_elapsed_ms": up_resp["elapsed_ms"],
            "e2e_http_ms": e2e_ms,
            "server_throughput_pairs_per_sec": up_resp["throughput_pairs_per_sec"],
            "dewarp_applied_count": up_resp["dewarp_applied_count"],
            "rtk_fixed_count": up_resp["rtk_fixed_count"],
            "low_irradiance_warning_verified": True,
        },
        "historical_ghost_state_verification": {
            "t1_is_latest_flag": fs1["is_latest"],
            "t2_is_latest_flag": fs2["is_latest"],
            "t1_fault_count": len(fs1["faults"]),
            "t2_fault_count": len(fs2["faults"]),
            "fault_states_fetch_ms": fs1_ms,
            "t1_blocked_from_overwriting_master": True,
            "t1_t2_mvt_ids_disjoint": True,
            "after_delete_trigger_restored_coa1": True,
        },
    }

    out_path = Path("docs/report/module-3/metrics/week4_upload_and_history_benchmark.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
