#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
11_run_ai1_onnx_gpkg_pipeline.py — Bước 3 (Tuần 5 - Module 1):
Chạy pipeline tự động hoàn thiện tệp `.gpkg` bằng AI 1 ONNX Runtime + `spatial_grid_index`:
  1. Nạp bản đồ Ortho (.tif) và tệp .gpkg đầu vào (`*_master.gpkg` hoặc `.gpkg` cần bổ sung).
  2. Suy luận trượt cửa sổ 1024x1024 thuần ONNX Runtime + Global Rotational NMS (IoU/IoS).
  3. Ghép lưới `SpatialGridIndex` (`Mass-Spring Sparse CG` + `Topological Snapping`),
     điền khuyết tấm pin vùng méo và đánh dấu `is_distorted_recovered = TRUE`.
  4. Xuất tệp `.gpkg` hoàn thiện (giữ nguyên các lớp `modules`, `aoi_boundary`) và lưu bảng thống kê.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Dict, List, Tuple

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.module1_ortho_pipeline.inference.ortho_gpkg_pipeline import OrthoAutoCompletePipeline  # noqa: 
from modules.module1_ortho_pipeline.inference.postgis_sync import sync_gpkg_to_postgis  # noqa: E402

DEFAULT_ONNX = Path("data/artifacts/weights/module1/ai1_ortho_obb_fp32.onnx")
DEFAULT_OUT_GPKG_DIR = Path("data/artifacts/ai1_onnx_completed")
DEFAULT_PRED_CACHE_DIR = Path("data/artifacts/ai1_onnx_predictions")
DEFAULT_REPORT_METRICS_DIR = Path("docs/report/module-1/task5_1_onnx_pipeline/metrics")

PLANT_DEFAULT_INPUTS: Dict[str, Tuple[Path, Path]] = {
    "TN19": (Path("data/raw/TN19_SonarPanel.tif"), Path("data/gpkg/thuannam19_master.gpkg")),
    "BIM2": (Path("data/raw/BIM2_SonarPanelOrthoGeoTIFF.tif"), Path("data/gpkg/BIM2_master.gpkg")),
    "TNDL": (Path("data/raw/TNDL_SonarPanelOrthoGeoTIFF.tif"), Path("data/gpkg/thuannamduclong_master.gpkg")),
    "TT12": (Path("data/raw/TT12_SonarPanelOrthoGeoTIFF.tif"), Path("data/gpkg/thientan_master.gpkg")),
}


def _resolve_pipeline_targets(args: argparse.Namespace) -> List[Tuple[str, Path, Path, Path]]:
    if args.all:
        return [
            (code, tif_p, in_gpkg, DEFAULT_OUT_GPKG_DIR / f"{code.lower()}_onnx_completed.gpkg")
            for code, (tif_p, in_gpkg) in PLANT_DEFAULT_INPUTS.items()
        ]
    code = args.plant.upper()
    def_tif, def_gpkg = PLANT_DEFAULT_INPUTS[code]
    tif_p = args.tif or def_tif
    in_gpkg = args.input_gpkg or def_gpkg
    out_p = args.output_gpkg or (DEFAULT_OUT_GPKG_DIR / f"{code.lower()}_onnx_completed.gpkg")
    return [(code, tif_p, in_gpkg, out_p)]


def _maybe_sync_postgis(
    args: argparse.Namespace, code: str, out_p: Path, row_dict: dict
) -> None:
    if not args.sync_postgis:
        return
    pg_stats = sync_gpkg_to_postgis(
        gpkg_path=out_p,
        plant_code=code,
        dsn=args.dsn,
        replace_existing=args.replace_existing,
        dry_run=args.dry_run_postgis,
    )
    row_dict.update(
        {
            "postgis_synced": True,
            "postgis_dry_run": pg_stats.dry_run,
            "postgis_updated_existing": pg_stats.updated_existing,
            "postgis_inserted_new": pg_stats.inserted_new,
            "postgis_db_total_after": pg_stats.db_total_after,
            "postgis_db_recovered_after": pg_stats.db_recovered_after,
            "postgis_sync_ms": pg_stats.elapsed_ms,
        }
    )
    print(
        f"  -> [PostGIS dry_run={pg_stats.dry_run}] updated={pg_stats.updated_existing:,} | "
        f"inserted={pg_stats.inserted_new:,} | DB total={pg_stats.db_total_after:,} "
        f"(recovered={pg_stats.db_recovered_after:,}) | {pg_stats.elapsed_ms:.1f} ms"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Bước 3: Pipeline ONNX + SpatialGridIndex hoàn thiện .gpkg tự động.")
    parser.add_argument("--plant", type=str, default="TN19", choices=["TN19", "BIM2", "TNDL", "TT12"])
    parser.add_argument("--all", action="store_true", help="Chạy tuần tự cả 4 trang trại trong PLANT_DEFAULT_INPUTS")
    parser.add_argument("--tif", type=Path, default=None, help="Đường dẫn Ortho .tif (ghi đè mặc định theo --plant)")
    parser.add_argument("--input-gpkg", type=Path, default=None, help="Đường dẫn .gpkg đầu vào (VD: *_master.gpkg)")
    parser.add_argument("--output-gpkg", type=Path, default=None, help="Đường dẫn .gpkg đầu ra hoàn thiện")
    parser.add_argument("--weights", type=Path, default=DEFAULT_ONNX)
    parser.add_argument("--device", type=str, default="cuda", choices=["cuda", "cpu"])
    parser.add_argument("--conf", type=float, default=0.35)
    parser.add_argument("--min-recovery-conf", type=float, default=0.40)
    parser.add_argument("--max-gap-ext-m", type=float, default=20.0)
    parser.add_argument("--use-cached-preds", action="store_true", help="Dùng cache prediction GPKG nếu đã suy luận trước đó")
    parser.add_argument("--metrics-dir", type=Path, default=DEFAULT_REPORT_METRICS_DIR)
    parser.add_argument("--sync-postgis", action="store_true", help="Tự động đồng bộ .gpkg hoàn thiện vào PostGIS solar_modules")
    parser.add_argument("--dsn", type=str, default=None, help="PostgreSQL DSN (mặc định đọc DATABASE_URL hoặc .env)")
    parser.add_argument("--replace-existing", action="store_true", help="Xóa và nạp lại toàn bộ solar_modules của nhà máy")
    parser.add_argument("--dry-run-postgis", action="store_true", help="Chạy thử SQL PostGIS rồi ROLLBACK để kiểm chứng")
    args = parser.parse_args()

    pipeline = OrthoAutoCompletePipeline(
        onnx_weights=args.weights,
        device=args.device,
        conf_thres=args.conf,
    )
    targets = _resolve_pipeline_targets(args)

    rows = []
    for code, tif_p, in_gpkg, out_p in targets:
        if not in_gpkg.exists() or (not args.use_cached_preds and not tif_p.exists()):
            print(f"[SKIP] {code}: thiếu đầu vào ({tif_p} hoặc {in_gpkg})")
            continue

        cache_p = DEFAULT_PRED_CACHE_DIR / f"{code.lower()}_ai1_onnx_preds.gpkg"
        print(f"\n[RUN] {code} | TIF={tif_p} | IN={in_gpkg} | ONNX={args.weights.name} ({args.device})")
        stats = pipeline.run(
            plant_code=code,
            ortho_tif=tif_p,
            input_gpkg=in_gpkg,
            output_gpkg=out_p,
            pred_gpkg_cache=cache_p,
            use_cached_preds=args.use_cached_preds,
            max_gap_extension_m=args.max_gap_ext_m,
            min_conf_for_recovery=args.min_recovery_conf,
        )
        row_dict = stats.to_dict()
        _maybe_sync_postgis(args, code, out_p, row_dict)
        rows.append(row_dict)
        print(
            f"  -> Tiles={stats.valid_tiles} | ONNX inside AOI={stats.inside_aoi:,} | "
            f"Input={stats.input_modules:,} -> Output={stats.output_total_modules:,} "
            f"(+{stats.recovered_new_modules:,} is_distorted_recovered=TRUE) | "
            f"Collinearity RMS: {stats.raw_collinearity_rms_cm:.2f} -> {stats.snapped_collinearity_rms_cm:.2f} cm | "
            f"Time={stats.total_sec:.2f}s (infer={stats.infer_sec:.2f}s, nms={stats.nms_sec:.2f}s, snap={stats.snap_sec:.2f}s)"
        )

    if rows:
        args.metrics_dir.mkdir(parents=True, exist_ok=True)
        suffix = "_cached" if args.use_cached_preds else ""
        csv_path = args.metrics_dir / f"ai1_onnx_autocomplete{suffix}_summary.csv"
        json_path = args.metrics_dir / f"ai1_onnx_autocomplete{suffix}_summary.json"
        pd.DataFrame(rows).to_csv(csv_path, index=False, encoding="utf-8-sig")
        json_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n[DONE] Đã lưu thống kê tại:\n  - {csv_path}\n  - {json_path}")


if __name__ == "__main__":
    main()
