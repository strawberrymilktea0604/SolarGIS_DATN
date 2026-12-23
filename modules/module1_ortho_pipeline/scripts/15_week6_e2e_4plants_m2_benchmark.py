#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
15_week6_e2e_4plants_m2_benchmark.py — Việc nhỏ 3 (Tuần 6 - Đầu việc 6.1, Cả nhóm / TV1):
Đo kiểm thực nghiệm Toàn trình (End-to-End Throughput & SLA) trên cả 4 nhà máy
(TN19, BIM2, TNDL, TT12) phục vụ nghiệm thu Mốc giữa kỳ M2 (30% điểm):
  1. Kiểm toán trực tiếp CSDL PostGIS (145.979 tấm pin chuẩn V3, 5.955 tấm khôi phục).
  2. Đo độ trễ & dung lượng Vector Tiles động ST_AsMVT(z=16) trực tiếp trên PostGIS 4 nhà máy.
  3. Đo SLA HTTP trên Rust Axum Backend (localhost:8080: /api/health, /api/tiles/*.mvt Cache MISS/HIT).
  4. Hợp nhất thông lượng toàn trình Pipeline 1 (Ortho ONNX) + Pipeline 2 (REAL_AI) + Module 3.
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import psycopg

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.module1_ortho_pipeline.inference.postgis_sync import resolve_database_url  # noqa: E402

REPORT_DIR = ROOT / "docs" / "report" / "module-1" / "task6_1_6_2_end_to_end_and_cross_audit"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"


def lonlat_to_zxy(lon_deg: float, lat_deg: float, zoom: int = 16) -> Tuple[int, int, int]:
    """Đổi tọa độ tâm nhà máy WGS84 sang chỉ số ô Vector Tile (z, x, y) chuẩn Web Mercator."""
    n = 2 ** zoom
    x = int((lon_deg + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat_deg)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return zoom, x, y


ALLOWED_AXUM_HOSTS = {
    "127.0.0.1": "127.0.0.1",
    "localhost": "localhost",
    "::1": "::1",
}


def probe_axum_tile_latency_ms(
    host: str,
    port: int,
    plant_code: str,
    z: int,
    x: int,
    y: int,
) -> Tuple[Optional[float], Optional[float]]:
    """Đo độ trễ HTTP GET /api/tiles/{code}/{z}/{x}/{y}.mvt lần 1 (Cold MISS với ?nocache=1) và lần 2 (Cache HIT)."""
    safe_host = ALLOWED_AXUM_HOSTS.get(host)
    if safe_host is None or not (1 <= int(port) <= 65535):
        raise ValueError(f"Disallowed Axum probe target: {host}:{port}")
    safe_port = int(port)
    probe_paths = (
        f"/api/tiles/{plant_code}/{z}/{x}/{y}.mvt?nocache=1",
        f"/api/tiles/{plant_code}/{z}/{x}/{y}.mvt",
    )
    try:
        latencies: List[float] = []
        for path in probe_paths:
            conn = http.client.HTTPConnection(safe_host, safe_port, timeout=5)
            t0 = time.perf_counter()
            conn.request("GET", path)
            resp = conn.getresponse()
            _ = resp.read()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            conn.close()
            if resp.status != 200:
                return None, None
            latencies.append(round(dt_ms, 2))
        return latencies[0], latencies[1]
    except Exception:
        return None, None


def audit_live_postgis_and_mvt(dsn: str, axum_host: str, axum_port: int) -> List[Dict[str, Any]]:
    """Truy vấn trực tiếp PostGIS kiểm chứng 145.979 tấm pin và đo ST_AsMVT trên cả 4 nhà máy."""
    rows: List[Dict[str, Any]] = []
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT p.id,
                       p.plant_code,
                       COUNT(m.module_id) AS total_v3,
                       COUNT(m.module_id) FILTER (WHERE m.is_distorted_recovered) AS recovered_v3,
                       ST_X(ST_Transform(ST_Centroid(ST_Collect(m.centroid_geom)), 4326)) AS center_lon,
                       ST_Y(ST_Transform(ST_Centroid(ST_Collect(m.centroid_geom)), 4326)) AS center_lat
                FROM solar_plants p
                LEFT JOIN solar_modules m ON m.plant_id = p.id
                GROUP BY p.id, p.plant_code
                ORDER BY p.id;
                """
            )
            plants = cur.fetchall()

            for pid, pcode, total_v3, rec_v3, lon, lat in plants:
                z, tx, ty = lonlat_to_zxy(float(lon), float(lat), zoom=16)
                # Warmup 1 lần + đo trung bình 5 lần ST_AsMVT trực tiếp trong PostGIS
                cur.execute("SELECT OCTET_LENGTH(get_solar_modules_mvt(%s, %s, %s, %s));", (z, tx, ty, pid))
                mvt_bytes = int(cur.fetchone()[0] or 0)

                sql_times: List[float] = []
                for _ in range(5):
                    t0 = time.perf_counter()
                    cur.execute("SELECT OCTET_LENGTH(get_solar_modules_mvt(%s, %s, %s, %s));", (z, tx, ty, pid))
                    _ = cur.fetchone()
                    sql_times.append((time.perf_counter() - t0) * 1000.0)

                axum_first_ms, axum_hit_ms = probe_axum_tile_latency_ms(axum_host, axum_port, str(pcode), z, tx, ty)
                rows.append(
                    {
                        "plant_id": int(pid),
                        "plant_code": str(pcode),
                        "db_total_modules_v3": int(total_v3),
                        "db_recovered_modules_v3": int(rec_v3),
                        "sample_tile_zxy": f"{z}/{tx}/{ty}",
                        "postgis_mvt_size_kb": round(mvt_bytes / 1024.0, 2),
                        "postgis_st_asmvt_mean_ms": round(float(np.mean(sql_times)), 2),
                        "axum_http_first_ms": axum_first_ms,
                        "axum_http_cache_hit_ms": axum_hit_ms,
                    }
                )
    return rows


def build_e2e_m2_table(live_pg_rows: List[Dict[str, Any]]) -> pd.DataFrame:
    df_onnx = pd.read_csv(
        ROOT / "docs/report/module-1/task5_1_onnx_pipeline/metrics/ai1_onnx_autocomplete_summary.csv"
    ).set_index("plant_code")
    df_pm = pd.read_csv(
        ROOT / "docs/report/module-1/task1_3_ortho_tiles/metrics/pmtiles_summary.csv"
    ).set_index("plant_code")
    df_mv = pd.read_csv(
        ROOT / "docs/report/task6_1_real_ai_4plants_e2e/metrics/task6_1_e2e_4plants_summary.csv"
    ).set_index("plant_code")

    m2_scen_map = {
        "TN19": "TN19_31M_STRIDE1",
        "BIM2": "BIM2_30M_STRIDE1",
        "TNDL": "TNDL_34M_STRIDE1",
        "TT12": "TT12_39M_STRIDE1",
    }

    merged: List[Dict[str, Any]] = []
    for r in live_pg_rows:
        code = r["plant_code"]
        mv_row = df_mv.loc[code]
        p1_total_s = float(df_onnx.loc[code, "total_sec"])
        p1_sync_ms = float(df_onnx.loc[code, "postgis_sync_ms"])
        n_frames = int(mv_row["n_pairs"])
        p2_cpu_actual_s = round(float(mv_row["pipeline_total_s"]), 2)

        merged.append(
            {
                **r,
                "pmtiles_size_mb": round(float(df_pm.loc[code, "size_mb"]), 2),
                "p1_valid_ortho_tiles": int(df_onnx.loc[code, "valid_tiles"]),
                "p1_onnx_infer_sec": round(float(df_onnx.loc[code, "infer_sec"]), 2),
                "p1_nms_plus_snap_sec": round(float(df_onnx.loc[code, "nms_sec"] + df_onnx.loc[code, "snap_sec"]), 2),
                "p1_postgis_sync_sec": round(p1_sync_ms / 1000.0, 2),
                "p1_end_to_end_sec": round(p1_total_s + p1_sync_ms / 1000.0, 2),
                "p1_modules_per_sec": round(r["db_total_modules_v3"] / max(p1_total_s, 1e-3), 1),
                "p2_campaign_scenario": m2_scen_map[code],
                "p2_strip_frames": n_frames,
                "p2_unique_faults_logged": int(mv_row["n_api_fault_states"]),
                "p2_aggregated_logs": int(mv_row["n_aggregated_records"]),
                "p2_auto_verified": int(mv_row["n_auto_verified"]),
                "p2_pending_qc": int(mv_row["n_pending_qc"]),
                "p2_3stage_cpu_sec": p2_cpu_actual_s,
            }
        )
    return pd.DataFrame(merged)


def plot_fig5_e2e_m2(df_m2: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(14.2, 5.3), dpi=220)
    fig.suptitle(
        "Kết quả Thực nghiệm Toàn trình 4 Nhà máy — Nghiệm thu Mốc Giữa kỳ M2 (145.979 Tấm pin V3)",
        fontsize=12.5,
        fontweight="bold",
    )

    plants = df_m2["plant_code"].tolist()
    x = np.arange(len(plants))

    # Panel A: Phân rã thời gian Pipeline 1 (ONNX Infer + NMS/Snapping + PostGIS Sync)
    ax = axes[0]
    t_inf = df_m2["p1_onnx_infer_sec"].to_numpy()
    t_geo = df_m2["p1_nms_plus_snap_sec"].to_numpy()
    t_pg = df_m2["p1_postgis_sync_sec"].to_numpy()
    ax.bar(x, t_inf, width=0.52, color="#2563eb", label="ONNX Sliding-Window Infer (s)")
    ax.bar(x, t_geo, width=0.52, bottom=t_inf, color="#10b981", label="Rotational NMS + Topological Snapping (s)")
    ax.bar(x, t_pg, width=0.52, bottom=t_inf + t_geo, color="#f59e0b", label="PostGIS Incremental Upsert (s)")
    ax.set_title("(a) Thời gian Xử lý Toàn trình Pipeline 1 (4 Nhà máy)", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("Thời gian (giây)")
    ax.set_xticks(x)
    ax.set_xticklabels(plants, fontweight="bold")
    tot = t_inf + t_geo + t_pg
    ax.set_ylim(0, float(tot.max()) * 1.22)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=8)
    for xi, tv, mod_cnt in zip(x, tot, df_m2["db_total_modules_v3"]):
        ax.text(xi, tv + 5, f"{tv:.1f}s\n({mod_cnt:,} tấm)", ha="center", va="bottom", fontsize=8, fontweight="bold")

    # Panel B: Độ trễ phục vụ Vector Tiles ST_AsMVT & Axum Cache HIT (< 10 ms SLA)
    ax = axes[1]
    w = 0.34
    b1 = ax.bar(x - w / 2, df_m2["postgis_st_asmvt_mean_ms"], width=w, color="#0284c7", label="PostGIS ST_AsMVT trực tiếp (ms)")
    hit_vals = df_m2["axum_http_cache_hit_ms"].fillna(0.0).to_numpy()
    b2 = ax.bar(x + w / 2, hit_vals, width=w, color="#16a34a", label="Rust Axum HTTP Cache HIT (ms)")
    ax.axhline(8.0, color="#dc2626", linestyle=":", linewidth=1.6, label="Ngưỡng SLA MVT (< 8.0 ms)")
    ax.set_title("(b) Độ trễ Truy vấn Bản đồ Vector Tiles Động (z=16)", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("Độ trễ (ms / tile)")
    ax.set_xticks(x)
    ax.set_xticklabels(plants, fontweight="bold")
    max_lat = max(float(df_m2["postgis_st_asmvt_mean_ms"].max()), float(hit_vals.max()), 10.0)
    ax.set_ylim(0, max_lat * 1.25)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=8)
    for b, kb in zip(b1, df_m2["postgis_mvt_size_kb"]):
        h = b.get_height()
        ax.text(b.get_x() + b.get_width() / 2, h + 0.25, f"{h:.2f}ms\n({kb:.0f}KB)", ha="center", va="bottom", fontsize=7.6)
    for b in b2:
        h = b.get_height()
        if h > 0:
            ax.text(b.get_x() + b.get_width() / 2, h + 0.25, f"{h:.2f}ms", ha="center", va="bottom", fontsize=7.8, fontweight="bold")

    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Việc nhỏ 3: Đo End-to-End Throughput & SLA 4 nhà máy Mốc M2.")
    parser.add_argument("--dsn", type=str, default=None, help="PostgreSQL DSN (mặc định tự đọc .env)")
    parser.add_argument("--axum-host", type=str, default="127.0.0.1")
    parser.add_argument("--axum-port", type=int, default=8080)
    args = parser.parse_args()

    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    dsn = resolve_database_url(args.dsn)
    live_rows = audit_live_postgis_and_mvt(dsn, args.axum_host, args.axum_port)
    df_m2 = build_e2e_m2_table(live_rows)

    out_csv = METRICS_DIR / "week6_e2e_4plants_m2_throughput.csv"
    out_json = METRICS_DIR / "week6_e2e_4plants_m2_sla_summary.json"
    out_png = FIGURES_DIR / "fig5_e2e_4plants_throughput_and_sla.png"

    df_m2.to_csv(out_csv, index=False, encoding="utf-8-sig")

    total_db = int(df_m2["db_total_modules_v3"].sum())
    total_rec = int(df_m2["db_recovered_modules_v3"].sum())
    summary = {
        "milestone": "M2 (30% Mid-term Evaluation - All 4 Solar Plants)",
        "postgis_verified_total_modules": total_db,
        "postgis_verified_recovered_modules": total_rec,
        "matches_v3_contract_145979": total_db == 145979 and total_rec == 5955,
        "pmtiles_total_size_mb": round(float(df_m2["pmtiles_size_mb"].sum()), 2),
        "pipeline1_total_4plants_sec": round(float(df_m2["p1_end_to_end_sec"].sum()), 2),
        "mean_postgis_st_asmvt_ms": round(float(df_m2["postgis_st_asmvt_mean_ms"].mean()), 2),
        "axum_backend_online": bool(df_m2["axum_http_cache_hit_ms"].notna().all()),
        "plants": df_m2.to_dict(orient="records"),
    }
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    plot_fig5_e2e_m2(df_m2, out_png)

    print("=" * 78)
    print("[OK] ĐÃ HOÀN THÀNH ĐO THỰC NGHIỆM TOÀN TRÌNH 4 NHÀ MÁY (MỐC M2)")
    print("=" * 78)
    print(f"  - Tổng tấm pin trong PostGIS : {total_db:,} (Khôi phục vùng méo: {total_rec:,})")
    print(f"  - ST_AsMVT trung bình 4 trạm : {summary['mean_postgis_st_asmvt_ms']:.2f} ms")
    print(f"  - Axum Backend đang mở (8080): {summary['axum_backend_online']}")
    print(f"  - Bảng Throughput CSV        : {out_csv.relative_to(ROOT)}")
    print(f"  - Tổng hợp SLA JSON          : {out_json.relative_to(ROOT)}")
    print(f"  - Biểu đồ 5 (M2 E2E)         : {out_png.relative_to(ROOT)}")


if __name__ == "__main__":
    main()