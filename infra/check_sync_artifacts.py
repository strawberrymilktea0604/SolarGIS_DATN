#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_sync_artifacts.py — Công cụ kiểm tra & đồng bộ các tệp dữ liệu lớn bị .gitignore
trước khi chạy huấn luyện Tuần 2, khởi chạy WebGL 60 FPS (Module 3) hoặc build Docker.

Tính năng:
  1. Kiểm tra file `.env` (hỗ trợ `--init-env` tự sao chép từ `.env.example` nếu chưa có).
  2. Kiểm tra bộ thư viện gốc `infra/dji_tsdk/linux/` & `windows/` (`libdirp` + `libv_*` + `libv_list.ini`).
  3. Kiểm tra 04 tệp lưới chuẩn `.gpkg` tại `data/gpkg/` (`145.979` tấm pin, `mvt_id = 1..145979`).
  4. Kiểm tra & tự động đồng bộ 04 gói bản đồ nền `.pmtiles` giữa `data/artifacts/`,
     thư mục `--from-dir` (VD: thư mục tải từ Google Drive) và thư mục phục vụ WebGL
     `modules/module3_digital_twin_app/crates/solar_frontend/public/tiles/`.
"""

import argparse
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_GPKGS = [
    ("TN19", "thuannam19_completed.gpkg", 36739),
    ("BIM2", "BIM2_completed.gpkg", 21418),
    ("TNDL", "thuannamduclong_completed.gpkg", 50825),
    ("TT12", "thientan_completed.gpkg", 36997),
]

REQUIRED_PMTILES = [
    "tn19_ortho.pmtiles",
    "bim2_ortho.pmtiles",
    "tndl_ortho.pmtiles",
    "tt12_ortho.pmtiles",
]

REQUIRED_WEIGHTS = [
    ("AI 1 (Ortho-OBB)", "data/artifacts/weights/module1/ai1_ortho_obb_best.pt"),
    ("AI 2A (RGB Panel OBB)", "data/artifacts/weights/module2/ai2a_rgb_panel_yolo11s_obb_best.pt"),
    ("AI 2B (Thermal 4-Class OBB)", "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt"),
]

TSDK_LINUX = ["libdirp.so", "libv_dirp.so", "libv_girp.so", "libv_iirp.so", "libv_list.ini"]
TSDK_WIN = ["libdirp.dll", "libv_dirp.dll", "libv_girp.dll", "libv_iirp.dll", "libv_list.ini"]


REQUIRED_ONNX = [
    ("AI 1 FP32", "data/artifacts/weights/module1/ai1_ortho_obb_fp32.onnx"),
    ("AI 1 INT8", "data/artifacts/weights/module1/ai1_ortho_obb_int8.onnx"),
    ("AI 2A FP32", "data/artifacts/weights/module2/ai2a_rgb_panel_yolo11s_obb_best.onnx"),
    ("AI 2A INT8", "data/artifacts/weights/module2/ai2a_rgb_panel_yolo11s_obb_best_int8.onnx"),
    ("AI 2B FP32", "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.onnx"),
    ("AI 2B INT8", "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best_int8.onnx"),
]


def _check_env_file(init_env: bool, missing_items: list[str]) -> None:
    env_file = ROOT / ".env"
    env_example = ROOT / ".env.example"
    if not env_file.exists() and init_env and env_example.exists():
        shutil.copy2(env_example, env_file)
        print("[AUTO-INIT] Đã khởi tạo '.env' từ '.env.example' (hãy cập nhật POSTGRES_PASSWORD).")
    if env_file.exists():
        print("[OK] 1. Cấu hình môi trường: Đã có file '.env'")
    else:
        print("[WARN] 1. Chưa có file '.env' -> Chạy: cp .env.example .env (hoặc thêm cờ --init-env)")
        missing_items.append(".env")


def _check_dji_tsdk(missing_items: list[str]) -> None:
    linux_dir = ROOT / "infra" / "dji_tsdk" / "linux"
    win_dir = ROOT / "infra" / "dji_tsdk" / "windows"
    miss_linux = [f for f in TSDK_LINUX if not (linux_dir / f).exists()]
    miss_win = [f for f in TSDK_WIN if not (win_dir / f).exists()]
    if not miss_linux and not miss_win:
        print("[OK] 2. DJI Thermal SDK (dirp): Đủ 100% binary Linux (.so) & Windows (.dll) + libv_list.ini")
        return
    if miss_linux:
        print(f"[MISSING] 2a. Thiếu file SDK Linux cho Dockerfile.worker: {miss_linux}")
        missing_items.extend([f"infra/dji_tsdk/linux/{f}" for f in miss_linux])
    if miss_win:
        print(f"[MISSING] 2b. Thiếu file SDK Windows: {miss_win}")
        missing_items.extend([f"infra/dji_tsdk/windows/{f}" for f in miss_win])


def _sanitize_from_dir(from_dir: Path | None) -> Path | None:
    if from_dir is None:
        return None
    if "\x00" in str(from_dir):
        raise ValueError(f"Đường dẫn --from-dir không hợp lệ: {from_dir!r}")
    resolved = from_dir.resolve()
    root_dir = ROOT.resolve()
    cwd_dir = Path.cwd().resolve()
    home_dir = Path.home().resolve()
    if not (
        resolved.is_relative_to(root_dir)
        or resolved.is_relative_to(cwd_dir)
        or resolved.is_relative_to(home_dir)
    ):
        raise ValueError(f"Đường dẫn --from-dir nằm ngoài phạm vi cho phép: {resolved}")
    return resolved


def _safe_child_file(base_dir: Path | None, fname: str) -> Path | None:
    if base_dir is None:
        return None
    if Path(fname).name != fname or ".." in fname:
        raise ValueError(f"Tên tệp không hợp lệ: {fname!r}")
    base_real = base_dir.resolve()
    candidate = (base_real / fname).resolve()
    if not candidate.is_relative_to(base_real):
        raise ValueError(f"Đường dẫn nguồn vượt ra ngoài thư mục cho phép: {candidate}")
    return candidate


def _sync_gpkg_files(from_dir: Path | None, missing_items: list[str]) -> None:
    gpkg_dir = ROOT / "data" / "gpkg"
    gpkg_dir.mkdir(parents=True, exist_ok=True)
    gpkg_ok_all = True
    for code, fname, exp_cnt in REQUIRED_GPKGS:
        dst = gpkg_dir / fname
        src_ext = _safe_child_file(from_dir, fname)
        if not dst.exists() and src_ext is not None and src_ext.exists():
            shutil.copy2(src_ext, dst)
            print(f"  [SYNCED] Đã chép {fname} từ {from_dir} -> data/gpkg/")
        if dst.exists():
            con = sqlite3.connect(dst)
            cur = con.cursor()
            cnt = cur.execute('SELECT COUNT(*) FROM "modules"').fetchone()[0]
            cols = [r[1] for r in cur.execute('PRAGMA table_info("modules")').fetchall()]
            con.close()
            has_mvt = "mvt_id" in cols
            status = "OK" if (cnt == exp_cnt and has_mvt) else "WARN"
            print(f"  [{status}] GPKG {code}: {fname} ({cnt:,}/{exp_cnt:,} tấm pin, mvt_id={has_mvt})")
        else:
            gpkg_ok_all = False
            print(f"  [MISSING] GPKG {code}: Chưa có data/gpkg/{fname} (tải từ Google Drive nhóm)")
            missing_items.append(f"data/gpkg/{fname}")
    if gpkg_ok_all:
        tot_exp = sum(x[2] for x in REQUIRED_GPKGS)
        print(f"[OK] 3. Bộ lưới chuẩn 4 trang trại (.gpkg): Đủ 4/4 nhà máy ({tot_exp:,} tấm pin)")


def _sync_single_pmtiles(
    fname: str,
    art_dir: Path,
    web_tiles_dir: Path,
    from_dir: Path | None,
    missing_items: list[str],
) -> bool:
    p_art = art_dir / fname
    p_web = web_tiles_dir / fname
    p_ext = _safe_child_file(from_dir, fname)

    src_found = next((p for p in [p_art, p_web, p_ext] if p is not None and p.exists()), None)
    if src_found is None:
        print(
            f"  [MISSING] PMTiles: Chưa có '{fname}' "
            f"(Cần tải từ Google Drive của TV1 đặt vào data/artifacts/ nếu chạy WebGL Module 3)"
        )
        missing_items.append(f"data/artifacts/{fname}")
        return False

    if not p_art.exists():
        shutil.copy2(src_found, p_art)
        print(f"  [SYNCED] {fname} -> data/artifacts/")
    if not p_web.exists():
        shutil.copy2(src_found, p_web)
        print(f"  [SYNCED] {fname} -> crates/solar_frontend/public/tiles/")
    mb = p_art.stat().st_size / 1e6
    print(f"  [OK] PMTiles: {fname} ({mb:.2f} MB) — Đã đồng bộ cho cả Axum Backend & Leptos Frontend")
    return True


def _sync_pmtiles_files(from_dir: Path | None, missing_items: list[str]) -> None:
    art_dir = ROOT / "data" / "artifacts"
    web_tiles_dir = ROOT / "modules" / "module3_digital_twin_app" / "crates" / "solar_frontend" / "public" / "tiles"
    art_dir.mkdir(parents=True, exist_ok=True)
    web_tiles_dir.mkdir(parents=True, exist_ok=True)

    pm_ok_all = all(
        _sync_single_pmtiles(fname, art_dir, web_tiles_dir, from_dir, missing_items)
        for fname in REQUIRED_PMTILES
    )
    if pm_ok_all:
        print("[OK] 4. Bản đồ nền trực giao (.pmtiles): Đủ 4/4 nhà máy")


def _sync_single_artifact(
    category: str,
    label: str,
    rel_path: str,
    from_dir: Path | None,
    missing_items: list[str],
) -> bool:
    dst = ROOT / rel_path
    dst.parent.mkdir(parents=True, exist_ok=True)
    fname = dst.name
    if not dst.exists():
        legacy_candidate = ROOT / "data" / "artifacts" / fname
        from_candidate = _safe_child_file(from_dir, fname)
        src_found = next(
            (p for p in [legacy_candidate, from_candidate] if p is not None and p.exists()),
            None,
        )
        if src_found is not None:
            shutil.copy2(src_found, dst)
            print(f"  [SYNCED] {fname} -> {rel_path}")
    if dst.exists():
        mib = dst.stat().st_size / (1024 * 1024)
        print(f"  [OK] {category} {label}: {rel_path} ({mib:.2f} MiB)")
        return True
    print(f"  [MISSING] {category} {label}: Chưa có {rel_path} (tải từ Google Drive nhóm)")
    missing_items.append(rel_path)
    return False


def _sync_weight_files(from_dir: Path | None, missing_items: list[str]) -> None:
    weights_ok_all = all(
        _sync_single_artifact("Weights", label, rel_path, from_dir, missing_items)
        for label, rel_path in REQUIRED_WEIGHTS
    )
    if weights_ok_all:
        print("[OK] 5. Trọng số Production AI (.pt): Đủ 3/3 mô hình (AI 1, AI 2A, AI 2B)")


def _sync_onnx_files(from_dir: Path | None, missing_items: list[str]) -> None:
    onnx_ok_all = all(
        _sync_single_artifact("ONNX", label, rel_path, from_dir, missing_items)
        for label, rel_path in REQUIRED_ONNX
    )
    if onnx_ok_all:
        print(f"[OK] 6. Trọng số tăng tốc ONNX Runtime (.onnx): Đủ {len(REQUIRED_ONNX)}/{len(REQUIRED_ONNX)} tệp bắt buộc")


def _print_summary(missing_items: list[str]) -> None:
    print("=" * 76)
    if not missing_items:
        print("[READY 100%] Môi trường đã đủ toàn bộ tệp dữ liệu và thư viện liên máy!")
    else:
        print(f"[INFO] Còn {len(missing_items)} mục cục bộ (bị chặn bởi .gitignore) cần chép từ Drive nếu dùng tới:")
        for item in missing_items:
            print(f"   - {item}")
        print("Gợi ý: Tải thư mục dữ liệu từ Google Drive về máy rồi chạy:")
        print("   python infra/check_sync_artifacts.py --from-dir <duong_dan_thu_muc_Drive> --init-env")
    print("=" * 76)


def check_and_sync(from_dir: Path | None = None, init_env: bool = False) -> int:
    print("=" * 76)
    print("SOLARGIS DIGITAL TWIN — KIỂM TRA ĐỒNG BỘ DỮ LIỆU & HẠ TẦNG LIÊN MÁY")
    print("=" * 76)
    missing_items: list[str] = []

    _check_env_file(init_env, missing_items)
    _check_dji_tsdk(missing_items)
    _sync_gpkg_files(from_dir, missing_items)
    _sync_pmtiles_files(from_dir, missing_items)
    _sync_weight_files(from_dir, missing_items)
    _sync_onnx_files(from_dir, missing_items)
    _print_summary(missing_items)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Kiểm tra & đồng bộ các tệp .gpkg / .pmtiles / DJI SDK liên máy")
    parser.add_argument("--from-dir", type=Path, default=None, help="Thư mục nguồn (VD: bản tải từ Google Drive) để tự chép vào đúng chỗ")
    parser.add_argument("--init-env", action="store_true", help="Tự tạo file .env từ .env.example nếu chưa có")
    args = parser.parse_args()
    safe_from_dir = _sanitize_from_dir(args.from_dir)
    check_and_sync(from_dir=safe_from_dir, init_env=args.init_env)


if __name__ == "__main__":
    main()
