#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
switch_pmtiles_source.py (Tuần 7 - Đầu việc 7.0.4 - Module 1 / TV1)

Chuyển đổi linh hoạt cột `solar_plants.pmtiles_url` trong PostGIS giữa 2 tầng lưu trữ:
  1. `--mode local`: Trạm mặt đất hiện trường Field GCS Offline (`/tiles/<plant>_ortho.pmtiles`)
  2. `--mode r2 --base-url https://cdn.<ten-mien>.id.vn`: Cloudflare R2 CDN (HTTP 206 Range Requests)

Hỗ trợ cờ `--dry-run` (xem trước SQL không ghi DB) và `--verify-range` (kiểm chứng HTTP 206 Partial Content).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PLANT_PMTILES_FILES = {
    "TN19": "tn19_ortho.pmtiles",
    "BIM2": "bim2_ortho.pmtiles",
    "TNDL": "tndl_ortho.pmtiles",
    "TT12": "tt12_ortho.pmtiles",
}

SAFE_BASE_URL_RE = re.compile(r"^https?://[A-Za-z0-9._:/-]+$")
SAFE_CLI_IDENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _validate_cli_ident(value: str, label: str) -> str:
    if not SAFE_CLI_IDENT_RE.fullmatch(value):
        raise ValueError(f"Tham so {label} khong hop le: {value!r}")
    return value


def _validate_http_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"URL khong hop le hoac scheme khong duoc phep: {url!r}")
    if not SAFE_BASE_URL_RE.fullmatch(url):
        raise ValueError(f"URL chua ky tu khong an toan: {url!r}")
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


def load_dotenv_defaults(repo_root: Path) -> dict[str, str]:
    """Đọc cấu hình POSTGRES_* mặc định từ file .env ở thư mục gốc nếu có."""
    env_vals: dict[str, str] = {}
    env_file = repo_root / ".env"
    if not env_file.exists():
        return env_vals
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env_vals[k.strip()] = v.strip().strip('"').strip("'")
    return env_vals


def run_psql(sql: str, container: str, pg_user: str, pg_db: str) -> str:
    """Thực thi câu lệnh SQL trực tiếp qua container PostGIS (không cần cài psycopg)."""
    safe_container = _validate_cli_ident(container, "container")
    safe_user = _validate_cli_ident(pg_user, "pg_user")
    safe_db = _validate_cli_ident(pg_db, "pg_db")
    cmd = [
        "docker",
        "exec",
        "-i",
        safe_container,
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        safe_user,
        "-d",
        safe_db,
    ]
    proc = subprocess.run(cmd, input=sql, text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Loi psql (exit={proc.returncode}):\n{proc.stderr.strip()}")
    return proc.stdout


def build_target_urls(mode: str, base_url: str | None) -> dict[str, str]:
    if mode == "local":
        return {code: f"/tiles/{fname}" for code, fname in PLANT_PMTILES_FILES.items()}
    if mode == "r2":
        if not base_url:
            raise ValueError("Che do --mode r2 bat buoc truyen --base-url (VD: https://cdn.example.id.vn)")
        cleaned = base_url.strip().rstrip("/")
        if not SAFE_BASE_URL_RE.match(cleaned):
            raise ValueError(f"URL khong hop le hoac chua ky tu khong an toan: {cleaned}")
        return {code: f"{cleaned}/{fname}" for code, fname in PLANT_PMTILES_FILES.items()}
    raise ValueError(f"Che do khong ho tro: {mode}")


def verify_http_range(urls: dict[str, str], local_origin: str) -> bool:
    """Gửi yêu cầu HTTP Range bytes=0-16383 để kiểm chứng phản hồi 206 Partial Content."""
    all_ok = True
    print("\n--- KIEM CHUNG HTTP 206 PARTIAL CONTENT (BYTES 0-16383) ---")
    safe_origin = _validate_http_url(local_origin.rstrip("/"))
    for code, url in urls.items():
        raw_probe_url = f"{safe_origin}{url}" if url.startswith("/") else url
        probe_url = _validate_http_url(raw_probe_url)
        req = urllib.request.Request(
            probe_url,
            method="GET",
            headers={
                "Range": "bytes=0-16383",
                "User-Agent": "SolarGIS-PMTiles-Verifier/1.0",
            },
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                content_range = resp.headers.get("Content-Range", "N/A")
                accept_ranges = resp.headers.get("Accept-Ranges", "N/A")
                ok = resp.status == 206 and len(body) > 0
                status_tag = "PASS" if ok else "WARN"
                if not ok:
                    all_ok = False
                print(
                    f"[{status_tag}] {code:4s} | HTTP {resp.status} | {len(body):5d} B | "
                    f"{elapsed_ms:6.2f} ms | Content-Range: {content_range} | Accept-Ranges: {accept_ranges}"
                )
        except (urllib.error.URLError, TimeoutError) as exc:
            all_ok = False
            print(f"[FAIL] {code:4s} | {probe_url} -> {exc}")
    return all_ok


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    env_defaults = load_dotenv_defaults(repo_root)

    parser = argparse.ArgumentParser(
        description="Chuyển đổi nguồn pmtiles_url trong PostGIS giữa Local Field GCS và Cloudflare R2 CDN."
    )
    parser.add_argument(
        "--mode",
        choices=["status", "local", "r2"],
        default="status",
        help="status: xem URL hiện tại | local: /tiles/*.pmtiles | r2: https://cdn.../ *.pmtiles",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("PMTILES_CDN_BASE_URL", env_defaults.get("PMTILES_CDN_BASE_URL")),
        help="Tên miền công khai của bucket Cloudflare R2 (VD: https://cdn.solargis.id.vn)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ in câu lệnh SQL dự kiến, không cập nhật PostGIS.",
    )
    parser.add_argument(
        "--verify-range",
        action="store_true",
        help="Kiểm chứng trực tiếp phản hồi HTTP 206 Range Requests và đo độ trễ (ms).",
    )
    parser.add_argument(
        "--local-origin",
        default="http://127.0.0.1:8080",
        help="Origin dùng khi chạy --verify-range với --mode local (mặc định http://127.0.0.1:8080).",
    )
    parser.add_argument(
        "--container",
        default="solargis_postgis",
        help="Tên container PostGIS (mặc định solargis_postgis).",
    )
    parser.add_argument(
        "--pg-user",
        default=os.getenv("POSTGRES_USER", env_defaults.get("POSTGRES_USER", "solargis")),
    )
    parser.add_argument(
        "--pg-db",
        default=os.getenv("POSTGRES_DB", env_defaults.get("POSTGRES_DB", "solargis_db")),
    )
    args = parser.parse_args()

    if args.mode == "status":
        sql = "SELECT id, plant_code, pmtiles_url FROM solar_plants ORDER BY id;"
        print(run_psql(sql, args.container, args.pg_user, args.pg_db))
        return 0

    target_urls = build_target_urls(args.mode, args.base_url)
    sql_lines = ["BEGIN;"]
    for code, url in target_urls.items():
        sql_lines.append(
            f"UPDATE solar_plants SET pmtiles_url = '{url}' WHERE plant_code = '{code}';"
        )
    sql_lines.append("COMMIT;")
    sql_lines.append("SELECT id, plant_code, pmtiles_url FROM solar_plants ORDER BY id;")
    sql_script = "\n".join(sql_lines) + "\n"

    if args.dry_run:
        print("--- DRY-RUN SQL (KHONG GHI VAO POSTGIS) ---")
        print(sql_script)
    else:
        output = run_psql(sql_script, args.container, args.pg_user, args.pg_db)
        print(output)

    if args.verify_range:
        ok = verify_http_range(target_urls, args.local_origin)
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())