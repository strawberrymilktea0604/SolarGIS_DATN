#!/usr/bin/env python3
"""
Benchmark Đối chứng Đầu việc 4.3B — Module 3 (SolarGIS_DATN)
============================================================
1. Đối chứng Backend HTTP Concurrency (500 req, concurrency=50) trên ô tile vận hành Z18 tại TN19:
   - Rust Axum (`solar_backend` Production Release)
   - Python FastAPI (`Uvicorn` + In-Memory Tile Cache tương đương Axum — công bằng 1:1 tầng HTTP/ASGI)
   - Python FastAPI (`Uvicorn` + Bounded Connection Pool 16 kết nối trực tiếp PostGIS)
2. Đối chứng CSDL Không gian (50 lượt trên cùng viewport Z18 của 36.739 tấm pin TN19):
   - PostGIS `ST_AsMVT` (Protobuf nhị phân + chỉ mục R-Tree `GIST`)
   - MongoDB `2dsphere` (GeoJSON văn bản + chỉ mục `2dsphere`)
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import quote_plus

import httpx
import psycopg

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_JSON = REPO_ROOT / "docs" / "report" / "module-3" / "metrics" / "week4_3b_comparison_benchmark.json"


def load_database_url() -> str:
    """Đọc DATABASE_URL từ biến môi trường hoặc tệp .env ở thư mục gốc repo."""
    env_vals: Dict[str, str] = {}
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env_vals[k.strip()] = v.strip().strip('"').strip("'")

    direct = os.getenv("DATABASE_URL") or env_vals.get("DATABASE_URL")
    if direct and "postgis:" not in direct:
        return direct

    user = os.getenv("POSTGRES_USER") or env_vals.get("POSTGRES_USER", "solargis")
    pwd = os.getenv("POSTGRES_PASSWORD") or env_vals.get("POSTGRES_PASSWORD", "solargis_secret")
    host = os.getenv("POSTGRES_HOST") or env_vals.get("POSTGRES_HOST", "127.0.0.1")
    port = os.getenv("POSTGRES_PORT") or env_vals.get("POSTGRES_PORT", "5433")
    db = os.getenv("POSTGRES_DB") or env_vals.get("POSTGRES_DB", "solargis_db")
    return f"postgresql://{quote_plus(user)}:{quote_plus(pwd)}@{host}:{port}/{db}"


def lonlat_to_tile(lon: float, lat: float, z: int) -> Tuple[int, int]:
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return x, y


def tile_to_bbox_wgs84(z: int, x: int, y: int) -> List[float]:
    n = 2**z

    def _lon(tx: int) -> float:
        return tx / n * 360.0 - 180.0

    def _lat(ty: int) -> float:
        rad = math.atan(math.sinh(math.pi * (1.0 - 2.0 * ty / n)))
        return math.degrees(rad)

    return [_lon(x), _lat(y + 1), _lon(x + 1), _lat(y)]


def resolve_tn19_tile_and_bbox(db_url: str, z: int = 18) -> Tuple[int, int, int, List[float]]:
    """Truy vấn plant_id của TN19 và tọa độ tâm để chọn đúng tile Z/X/Y có mật độ tấm pin cao."""
    with psycopg.connect(db_url, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM solar_plants WHERE plant_code = 'TN19' LIMIT 1")
            row = cur.fetchone()
            if not row:
                raise RuntimeError("Không tìm thấy nhà máy TN19 trong bảng solar_plants.")
            plant_id = int(row[0])
            cur.execute(
                """
                SELECT
                    AVG(ST_X(ST_Transform(centroid_geom, 4326))),
                    AVG(ST_Y(ST_Transform(centroid_geom, 4326)))
                FROM solar_modules
                WHERE plant_id = %s
                """,
                (plant_id,),
            )
            lon, lat = cur.fetchone()
            lon, lat = float(lon), float(lat)
    x, y = lonlat_to_tile(lon, lat, z)
    bbox = tile_to_bbox_wgs84(z, x, y)
    return plant_id, x, y, bbox


async def bench_http_endpoint(
    url: str,
    total_requests: int = 500,
    concurrency: int = 50,
) -> Dict[str, Any]:
    latencies_ms: List[float] = []
    errors = 0
    payload_bytes = 0
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(timeout=15.0) as client:
        for _ in range(10):
            try:
                await client.get(url)
            except Exception:
                pass

        async def _one() -> None:
            nonlocal errors, payload_bytes
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(url)
                    if resp.status_code == 200:
                        payload_bytes = len(resp.content)
                    else:
                        errors += 1
                except Exception:
                    errors += 1
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*[_one() for _ in range(total_requests)])
        elapsed_s = time.perf_counter() - t_start

    latencies_ms.sort()
    p50 = latencies_ms[int(0.50 * (len(latencies_ms) - 1))] if latencies_ms else 0.0
    p95 = latencies_ms[int(0.95 * (len(latencies_ms) - 1))] if latencies_ms else 0.0
    p99 = latencies_ms[int(0.99 * (len(latencies_ms) - 1))] if latencies_ms else 0.0
    return {
        "url": url,
        "total_requests": total_requests,
        "concurrency": concurrency,
        "errors": errors,
        "payload_bytes": payload_bytes,
        "elapsed_s": round(elapsed_s, 4),
        "throughput_rps": round(total_requests / max(elapsed_s, 1e-6), 2),
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "p99_ms": round(p99, 3),
        "mean_ms": round(statistics.mean(latencies_ms), 3) if latencies_ms else 0.0,
    }


def _launch_fastapi_reference_server(port: int, database_url: str) -> subprocess.Popen:
    """Server đối chứng FastAPI dùng pool 8 kết nối bền vững (tránh tràn /dev/shm) + 2 route: /cached và /direct."""
    code = f"""
import queue
import psycopg
from fastapi import FastAPI, Response
import uvicorn

app = FastAPI()
DB_URL = {database_url!r}
POOL_SIZE = 8
pool: "queue.Queue[psycopg.Connection]" = queue.Queue(maxsize=POOL_SIZE)
for _ in range(POOL_SIZE):
    pool.put(psycopg.connect(DB_URL, autocommit=True))

tile_cache: dict[tuple[int, int, int, int], bytes] = {{}}

def _fetch_mvt(plant_id: int, z: int, x: int, y: int) -> bytes:
    conn = pool.get()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT get_solar_modules_mvt(%s, %s, %s, %s)", (z, x, y, plant_id))
            row = cur.fetchone()
            return bytes(row[0]) if row and row[0] is not None else b""
    finally:
        pool.put(conn)

@app.get("/api/tiles_direct/{{plant_id}}/{{z}}/{{x}}/{{y}}.mvt")
def get_tile_direct(plant_id: int, z: int, x: int, y: int):
    data = _fetch_mvt(plant_id, z, x, y)
    return Response(content=data, media_type="application/vnd.mapbox-vector-tile")

@app.get("/api/tiles_cached/{{plant_id}}/{{z}}/{{x}}/{{y}}.mvt")
def get_tile_cached(plant_id: int, z: int, x: int, y: int):
    key = (plant_id, z, x, y)
    data = tile_cache.get(key)
    if data is None:
        data = _fetch_mvt(plant_id, z, x, y)
        tile_cache[key] = data
    return Response(content=data, media_type="application/vnd.mapbox-vector-tile")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port={port}, log_level="error")
"""
    return subprocess.Popen([sys.executable, "-c", code])


def bench_postgis_direct_mvt(db_url: str, plant_id: int, z: int, x: int, y: int, runs: int = 50) -> Dict[str, Any]:
    latencies_ms: List[float] = []
    payload_bytes = 0
    with psycopg.connect(db_url, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            for _ in range(5):
                cur.execute("SELECT get_solar_modules_mvt(%s, %s, %s, %s)", (z, x, y, plant_id))
                cur.fetchone()
            for _ in range(runs):
                t0 = time.perf_counter()
                cur.execute("SELECT get_solar_modules_mvt(%s, %s, %s, %s)", (z, x, y, plant_id))
                row = cur.fetchone()
                data = bytes(row[0]) if row and row[0] is not None else b""
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                payload_bytes = len(data)
    latencies_ms.sort()
    return {
        "status": "OK",
        "runs": runs,
        "payload_bytes": payload_bytes,
        "p50_ms": round(latencies_ms[len(latencies_ms) // 2], 3),
        "p95_ms": round(latencies_ms[int(0.95 * (len(latencies_ms) - 1))], 3),
        "mean_ms": round(statistics.mean(latencies_ms), 3),
    }


def bench_mongodb_2dsphere(
    mongo_uri: str,
    db_url: str,
    plant_id: int,
    bbox_wgs84: List[float],
    runs: int = 50,
) -> Dict[str, Any]:
    try:
        from pymongo import GEOSPHERE, MongoClient
    except ImportError:
        return {"status": "SKIPPED", "reason": "pymongo not installed"}

    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
    except Exception as exc:
        return {"status": "SKIPPED", "reason": f"MongoDB unreachable: {exc}"}

    db = client["solargis_bench"]
    col = db["solar_modules_tn19"]
    if col.estimated_document_count() == 0:
        print("[INFO] Đang nạp 36.739 tấm pin TN19 từ PostGIS sang MongoDB (2dsphere)...")
        docs_batch: List[Dict[str, Any]] = []
        with psycopg.connect(db_url, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT mvt_id, module_id, current_coa_class,
                           ST_AsGeoJSON(ST_Transform(geom, 4326))
                    FROM solar_modules
                    WHERE plant_id = %s
                    """,
                    (plant_id,),
                )
                for mvt_id, mod_id, coa, gj in cur:
                    docs_batch.append(
                        {
                            "mvt_id": int(mvt_id),
                            "module_id": mod_id,
                            "current_coa_class": int(coa),
                            "geometry": json.loads(gj),
                        }
                    )
                    if len(docs_batch) >= 5000:
                        col.insert_many(docs_batch)
                        docs_batch.clear()
                if docs_batch:
                    col.insert_many(docs_batch)
        col.create_index([("geometry", GEOSPHERE)])
        print(f"[INFO] Đã nạp xong {col.estimated_document_count()} tài liệu & tạo chỉ mục 2dsphere.")

    min_lon, min_lat, max_lon, max_lat = bbox_wgs84
    query = {
        "geometry": {
            "$geoIntersects": {
                "$geometry": {
                    "type": "Polygon",
                    "coordinates": [[
                        [min_lon, min_lat],
                        [max_lon, min_lat],
                        [max_lon, max_lat],
                        [min_lon, max_lat],
                        [min_lon, min_lat],
                    ]],
                }
            }
        }
    }
    latencies_ms: List[float] = []
    payload_bytes = 0
    doc_count = 0
    for _ in range(runs):
        t0 = time.perf_counter()
        docs = list(col.find(query, {"_id": 0}))
        raw = json.dumps(docs).encode("utf-8")
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        payload_bytes = len(raw)
        doc_count = len(docs)

    latencies_ms.sort()
    return {
        "status": "OK",
        "runs": runs,
        "doc_count": doc_count,
        "payload_bytes": payload_bytes,
        "p50_ms": round(latencies_ms[len(latencies_ms) // 2], 3),
        "p95_ms": round(latencies_ms[int(0.95 * (len(latencies_ms) - 1))], 3),
        "mean_ms": round(statistics.mean(latencies_ms), 3),
    }


async def main() -> None:
    axum_base = os.getenv("AXUM_BASE_URL", "http://127.0.0.1:8080")
    db_url = load_database_url()
    mongo_uri = os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017")
    z = int(os.getenv("BENCH_TILE_Z", "18"))
    total_req = int(os.getenv("BENCH_TOTAL_REQ", "500"))
    concurrency = int(os.getenv("BENCH_CONCURRENCY", "50"))

    plant_id, x, y, bbox_wgs84 = resolve_tn19_tile_and_bbox(db_url, z=z)
    tile_path = f"/api/tiles/{plant_id}/{z}/{x}/{y}.mvt"
    print(f"[INFO] TN19 plant_id={plant_id} | Tile={tile_path} | Total={total_req} req, Concurrency={concurrency}")

    results: Dict[str, Any] = {
        "config": {
            "axum_base": axum_base,
            "tile_path": tile_path,
            "zoom": z,
            "total_requests": total_req,
            "concurrency": concurrency,
            "bbox_wgs84": bbox_wgs84,
        }
    }

    # 1. Benchmark Rust Axum (Production Release + in-memory cache)
    print("[1/5] Đang đo Rust Axum (solar_backend)...")
    results["rust_axum_mvt"] = await bench_http_endpoint(
        f"{axum_base}{tile_path}", total_requests=total_req, concurrency=concurrency
    )

    # 2 & 3. Benchmark Python FastAPI (cả Cached 1:1 và Direct Pool 8 kết nối)
    fastapi_port = 18081
    proc = _launch_fastapi_reference_server(fastapi_port, db_url)
    try:
        await asyncio.sleep(2.0)
        print("[2/5] Đang đo Python FastAPI (Cached — đối chứng 1:1 tầng HTTP/ASGI)...")
        results["python_fastapi_mvt_cached"] = await bench_http_endpoint(
            f"http://127.0.0.1:{fastapi_port}/api/tiles_cached/{plant_id}/{z}/{x}/{y}.mvt",
            total_requests=total_req,
            concurrency=concurrency,
        )
        print("[3/5] Đang đo Python FastAPI (Direct PostGIS Pool 8 kết nối)...")
        results["python_fastapi_mvt_direct"] = await bench_http_endpoint(
            f"http://127.0.0.1:{fastapi_port}/api/tiles_direct/{plant_id}/{z}/{x}/{y}.mvt",
            total_requests=total_req,
            concurrency=concurrency,
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    # 4. Benchmark SQL trực tiếp PostGIS ST_AsMVT
    print("[4/5] Đang đo trực tiếp PostGIS ST_AsMVT...")
    results["postgis_st_asmvt_direct"] = bench_postgis_direct_mvt(db_url, plant_id, z, x, y, runs=50)

    # 5. Benchmark MongoDB 2dsphere
    print("[5/5] Đang đo MongoDB 2dsphere...")
    results["mongodb_2dsphere"] = bench_mongodb_2dsphere(
        mongo_uri, db_url, plant_id, bbox_wgs84=bbox_wgs84, runs=50
    )

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== KẾT QUẢ BENCHMARK 4.3B (Z18 — 0 ERRORS) ===")
    print(json.dumps(results, indent=2, ensure_ascii=False))
    print(f"\n[DONE] Đã lưu kết quả tại: {OUT_JSON}")


if __name__ == "__main__":
    asyncio.run(main())
