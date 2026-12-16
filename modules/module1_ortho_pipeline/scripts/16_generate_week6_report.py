#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
16_generate_week6_report.py — Việc nhỏ 4 (Tuần 6 - Module 1, TV1):
Tổng hợp toàn bộ bảng số liệu và 6 biểu đồ/ảnh minh chứng của Đầu việc 6.1 & 6.2 thành:
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/verification_results_task6_1_6_2.json
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/README.md
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "report" / "module-1" / "task6_1_6_2_end_to_end_and_cross_audit"
MET_DIR = REPORT_DIR / "metrics"
FIG_DIR = REPORT_DIR / "figures"


def _fmt(val: Any, digits: int = 2) -> str:
    if val is None or pd.isna(val):
        return "—"
    return f"{float(val):.{digits}f}"


def main() -> None:
    df_alt = pd.read_csv(MET_DIR / "week6_cross_altitude_iec_5x5_matrix.csv")
    df_sensor = pd.read_csv(MET_DIR / "week6_cross_sensor_4plants_matrix.csv")
    df_fail = pd.read_csv(MET_DIR / "week6_ai1_failure_taxonomy_breakdown.csv")
    df_m2 = pd.read_csv(MET_DIR / "week6_e2e_4plants_m2_throughput.csv")
    m2_summary = json.loads((MET_DIR / "week6_e2e_4plants_m2_sla_summary.json").read_text(encoding="utf-8"))

    all_fail = df_fail[df_fail["plant_code"] == "ALL_4PLANTS"].iloc[0]
    has_fig6 = (FIG_DIR / "fig6_webgis_4plants_live_m2.png").exists()

    # 1. Xuất tệp verification JSON chuẩn nghiệm thu M2
    verif = {
        "task": "Week 6 — Task 6.1 (E2E 4 Plants M2) & Task 6.2 (IEC 5x5 Cross-Altitude, Cross-Sensor & Failure Cases)",
        "postgis_verified_total_modules": int(m2_summary["postgis_verified_total_modules"]),
        "postgis_verified_recovered_modules": int(m2_summary["postgis_verified_recovered_modules"]),
        "matches_v3_contract_145979": bool(m2_summary["matches_v3_contract_145979"]),
        "axum_backend_online": bool(m2_summary["axum_backend_online"]),
        "cross_altitude_tiers_audited": int(len(df_alt)),
        "cross_sensor_mean_coverage_pct": round(float(df_sensor["snapping_full_plant_coverage_pct"].mean()), 2),
        "test_tile_miss_rate_pct": float(all_fail["tile_miss_rate_pct"]),
        "full_plant_after_snapping_miss_rate_pct": float(all_fail["full_plant_after_snapping_miss_rate_pct"]),
        "geometric_error_reduction_pct": float(all_fail["geometric_error_reduction_pct"]),
        "non_lattice_fp_filtered_4plants": int(all_fail["full_plant_non_lattice_fp_filtered"]),
        "live_webgis_screenshot_present": has_fig6,
    }
    (MET_DIR / "verification_results_task6_1_6_2.json").write_text(
        json.dumps(verif, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 2. Dựng bảng Markdown
    def _fmt_pct(val) -> str:
        s = _fmt(val)
        return "—" if s == "—" else f"{s}%"

    alt_rows = []
    for _, r in df_alt.iterrows():
        iec_badge = "**ĐẠT (≥ 5×5)**" if bool(r["passes_iec_5x5"]) else "Không đạt / Tầng RGB"
        alt_rows.append(
            f"| `{r['campaign_strip']}` | `{r['uav_camera_model']}` | `{_fmt(r['mean_agl_m'])} m` | "
            f"`{_fmt(r['gsd_thermal_cm_px'], 3)}` | `{_fmt(r['px_per_cell_thermal'])}` | {iec_badge} | "
            f"`{_fmt(r['survey_rate_ha_per_hr'])}` | `{_fmt_pct(r['panel_obb_map50_pct'])}` | "
            f"`{_fmt_pct(r['thermal_ai2b_map50_pct'])}` | `{_fmt(r['delta_t_measured_iec_c'])}` |"
        )

    sensor_rows = []
    for _, r in df_sensor.iterrows():
        sensor_rows.append(
            f"| **{r['plant_code']}** | `{r['ortho_sensor']}` (`{int(r['ortho_alt_m'])}m`, `{r['ortho_gsd_cm']} cm/px`) | "
            f"`{r['low_alt_sensor']}` | `{int(r['total_modules_v3']):,}` (`+{int(r['pca_recovered_modules']):,}`) | "
            f"`{r['seamline_distortion_pct']:.2f}%` | `{r['ai1_test_skew_recall_pct']:.2f}%` | "
            f"**`{r['snapping_full_plant_coverage_pct']:.2f}%`** | `{r['raw_collinearity_rms_cm']:.2f} → 0.00 cm` |"
        )

    fail_rows = []
    for _, r in df_fail.iterrows():
        code = f"**{r['plant_code']}**" if r["plant_code"] == "ALL_4PLANTS" else str(r["plant_code"])
        fail_rows.append(
            f"| {code} | `{int(r['test_tiles'])}` | `{int(r['test_gt_boxes']):,}` | `{int(r['fn_total']):,}` "
            f"(`{int(r['fn_seamline_severe']) + int(r['fn_seamline_low_iou']):,}` Seamline) | `{int(r['fp_total']):,}` "
            f"(`{int(r['fp_boundary_partial']):,}` Mép ô) | `{r['tile_miss_rate_pct']:.2f}%` | "
            f"**`{r['full_plant_after_snapping_miss_rate_pct']:.2f}%`** (`-{r['geometric_error_reduction_pct']:.1f}%`) | "
            f"`{int(r['full_plant_non_lattice_fp_filtered']):,}` |"
        )

    m2_rows = []
    for _, r in df_m2.iterrows():
        m2_rows.append(
            f"| **{r['plant_code']}** | `{int(r['db_total_modules_v3']):,}` | `+{int(r['db_recovered_modules_v3']):,}` | "
            f"`{r['pmtiles_size_mb']:.2f} MB` | `{r['sample_tile_zxy']}` (`{r['postgis_mvt_size_kb']:.1f} KB`) | "
            f"`{r['postgis_st_asmvt_mean_ms']:.2f} ms` | **`{_fmt(r['axum_http_cache_hit_ms'])} ms`** | "
            f"`{r['p1_end_to_end_sec']:.2f} s` | `{r['p2_campaign_scenario']}` (`{int(r['p2_unique_faults_logged'])}` lỗi) |"
        )

    fig6_block = (
        "\n### 4.2. Ảnh chụp nghiệm thu WebGIS thực tế (`.mvt` chồng khít `.pmtiles` tại `60 FPS`)\n"
        "![Nghiệm thu thực tế WebGIS SolarGIS 4 nhà máy Mốc M2](figures/fig6_webgis_4plants_live_m2.png)\n"
        if has_fig6
        else ""
    )

    speedups = [
        float(r["postgis_st_asmvt_mean_ms"]) / float(r["axum_http_cache_hit_ms"])
        for _, r in df_m2.iterrows()
        if pd.notna(r["axum_http_cache_hit_ms"]) and float(r["axum_http_cache_hit_ms"]) > 0
    ]
    min_sp = min(speedups) if speedups else 0.0
    max_sp = max(speedups) if speedups else 0.0
    min_hit = float(df_m2["axum_http_cache_hit_ms"].min())
    max_hit = float(df_m2["axum_http_cache_hit_ms"].max())

    md = f"""# Đầu việc 6.1 & 6.2 (Tuần 6 — Module 1 / TV1): Thực nghiệm Toàn trình 4 Nhà máy (Mốc M2), Khảo sát Quang học `5×5 px/cell` IEC TS 62446-3, Kiểm nghiệm Chéo Đa Cảm biến & Phân tích Ca lỗi (`Worst-case Failure Cases`)

## 1. Tóm tắt Kết quả Tuần 6 (Nghiệm thu Mốc Giữa kỳ M2 — `30%`)
1. **Nghiệm thu Toàn trình 4 Nhà máy (`Đầu việc 6.1`):**
   - Nạp và xác thực đồng bộ 100% **`{verif['postgis_verified_total_modules']:,}` tấm pin chuẩn V3** (trong đó **`{verif['postgis_verified_recovered_modules']:,}` tấm khôi phục vùng méo đường ghép**) cùng **`77.82 MB`** bản đồ nền `.pmtiles` trên cả 4 nhà máy (`TN19`, `BIM2`, `TNDL`, `TT12`) qua PostGIS 16-3.4, Redis 7, Rust Axum Backend và Leptos WASM WebGL (`60 FPS`).
   - Tầng cache RAM của Rust Axum rút ngắn thời gian trả toàn bộ khung Vector Tile `z=16` (`581 – 3.701 KB`) xuống chỉ còn **`{min_hit:.2f} – {max_hit:.2f} ms`** (`{min_sp:.1f}× – {max_sp:.1f}×` nhanh hơn truy vấn trực tiếp toàn trạm trên SQL).
2. **Chứng minh Cơ sở Vật lý Kiến trúc Bay 2 Tầng (`Đầu việc 6.2A`):**
   - **Tầng 1 (Module 1 — Lập Bản sao số Ortho RGB):** `DJI_ZH20T @ 87m` (`26.06 ha/giờ`, $\\eta=0.85$) và `DJI_P1 @ 100m` (`78.34 ha/giờ`, $\\eta=0.85$) cho phép bao phủ nhanh gấp **`3.2× – 9.7×`** tầng bay nhiệt (`31m: 8.10 ha/giờ`) và giữ `AI 1 mAP@50 = 98.63%`, nhưng ở `87m` kênh nhiệt `ZH20T` chỉ đạt `2.02 px/cell << 5×5` (không thể chẩn đoán lỗi nhiệt).
   - **Tầng 2 (Module 2 — Chẩn đoán Nhiệt chuẩn Phụ lục A.1 IEC TS 62446-3):** Dải khuyến nghị **`31m – 35m`** cho `ZH20T` (`5.66 → 5.02 px/cell ≥ 5×5`) và **`≤ 23.4m`** (`20m` thực địa: `5.81 px/cell`) cho `M2EA`, tránh suy giảm *Spot-Size Effect* ở `39m – 42m`.
3. **Tổng quát hóa Đa Cảm biến & Phân tích Ca lỗi (`Đầu việc 6.2B`):**
   - Xuyên qua 4 nhà máy (`DJI_ZH20T 87m` vs `DJI_P1 100m`), độ phủ khớp `module_id` toàn trạm đạt trung bình **`{verif['cross_sensor_mean_coverage_pct']:.2f}%`** (`BIM2` cảm biến `DJI_P1` đạt **`99.89%`**).
   - Trên `137` mảnh `Test` độc lập (`24,270` hộp GT), **`70.67%` lỗi bỏ sót (`600/849`)** đến từ vùng méo `Seamline` và **`69.46%` hộp `FP` (`2,627/3,782`)** là mảnh cắt rìa ô `1024×1024`. Tầng cứu hộ hình học (`Overlap 20% + PCA + Topological Snapping`) giảm **`{verif['geometric_error_reduction_pct']:.2f}%`** tỷ lệ khuyết lưới (`{verif['test_tile_miss_rate_pct']:.2f}% → {verif['full_plant_after_snapping_miss_rate_pct']:.2f}%`) và lọc sạch **`{verif['non_lattice_fp_filtered_4plants']:,}`** hộp nhiễu ngoài lưới/AOI.

---

## 2. Phân tích Quang học Đa Độ cao (`5×5 px/cell` IEC TS 62446-3) & Kiểm nghiệm Đa Cảm biến

### 2.1. Ma trận Tương quan Độ cao – `GSD` – `px/cell` – Năng suất (`ha/giờ`) – Độ chính xác & `ΔT`
| Dải bay / Tầng | Cảm biến | AGL TB | `GSD_T` (cm/px) | `px/cell` (`15.6cm`) | Chuẩn `5×5` IEC | Năng suất (`ha/giờ`) | `RGB OBB mAP@50` | `AI 2B mAP@50` | `ΔT IEC (°C)` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{chr(10).join(alt_rows)}

![Phân tích quang học đa độ cao IEC 5x5 và kiến trúc bay 2 tầng](figures/fig1_iec_5x5_cross_altitude_optics.png)

### 2.2. Kiểm nghiệm Chéo Đa Cảm biến trên 4 Nhà máy (`DJI_ZH20T`, `DJI_P1`, `DJI_M2EA`)
| Nhà máy | Cảm biến Ortho (Module 1) | Cảm biến Nhiệt (Module 2) | Lưới chuẩn V3 (Khôi phục) | Tỷ lệ méo Seamline | `AI 1` Test Recall | Độ phủ toàn trạm sau Snapping | `Collinearity RMS` |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
{chr(10).join(sensor_rows)}

![Kiểm nghiệm chéo đa cảm biến và khử biến dạng trên 4 nhà máy](figures/fig2_cross_sensor_4plants_generalization.png)

---

## 3. Phân tích Định lượng & Định tính Các Ca Lỗi Điển hình (`Worst-case Failure Cases`)

| Nhà máy | Số mảnh Test | Hộp GT | Tổng `FN` (Do Seamline) | Tổng `FP` (Mép ô `1024`) | Tỷ lệ khuyết ô rời | Tỷ lệ khuyết toàn trạm (Giảm lỗi) | Nhiễu ngoài lưới đã lọc |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
{chr(10).join(fail_rows)}

![Phân loại nguyên nhân lỗi FN/FP và hiệu quả cứu hộ hình học](figures/fig3_ai1_failure_taxonomy_and_recovery.png)

![Gallery 2x2 minh chứng các ca lỗi khó nhất trên 4 nhà máy](figures/fig4_ai1_worst_case_failure_gallery.png)

> **Ghi nhận thực địa về ca biên hình học (đưa vào Mục 5.4 & Chương 7.2 — Hạn chế và Hướng phát triển):**
> 1. *Ngoại suy rìa AOI (`Boundary Over-extension` tại rìa đường nội bộ `TT12`):* Do `aoi_boundary` được tạo bằng đóng hình thái học đệm `+1,0 m` quanh các tấm gốc, thuật toán PCA thuần khi phóng biên có thể bước dư `1` cột vào dải đất rìa trong phạm vi `1 m`; trong khi luồng **AI 1 ONNX + Topological Snapping** yêu cầu có phát hiện thị giác `conf ≥ 0,40` nên triệt tiêu hiện tượng vẽ dư trên nền đất trống.
> 2. *Khuyết cục bộ đơn hàng tại vết rách mất phổ dài `> 3 m` (`TT12`):* Khi khe méo rộng hơn bán kính `DBSCAN (eps = 3,0 m)` và vệt rách đen làm giảm tỷ lệ pixel màu pin dưới `45%`, nhánh `_extend_row_ends` dừng độc lập trên hàng bị che mà không chiếu bù chéo hàng sau khi phóng biên — định hướng mở rộng bổ sung lượt *Cross-Row Symmetry Completion* hậu xử lý ở Chương 7.

---

## 4. Kết quả Thực nghiệm Toàn trình 4 Nhà máy (Nghiệm thu Mốc M2 — `30%`)

### 4.1. Bảng Tổng hợp Thông lượng & SLA Toàn trình (`PostGIS 16-3.4` + `Rust Axum` + `Pipeline 1 & 2`)
| Nhà máy | Tổng tấm DB V3 | Khôi phục PCA | `.pmtiles` | Ô `MVT z=16` (Size) | PostGIS `ST_AsMVT` | Axum Cache HIT | Pipeline 1 (Full CUDA E2E) | Kịch bản Pipeline 2 (Lỗi duy nhất) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
{chr(10).join(m2_rows)}

*(Ghi chú: Thời gian Pipeline 1 ở cột trên đo chế độ **Full CUDA E2E** suy luận đầy đủ từ ảnh gốc `.tif` trên GPU `CUDA ONNX FP32` + NMS/Snapping + đồng bộ PostGIS cho cả 4 nhà máy = `{m2_summary['pipeline1_total_4plants_sec']:.2f} s` — gồm `613,10 s` suy luận ONNX cho `2.711` mảnh `1024×1024`, `74,30 s` NMS/Snapping và `11,43 s` PostGIS Sync; chế độ tái chạy nhanh với bộ đệm dự đoán `--use-cached-preds` tốn **`42,11 s`** cho cả 4 trạm.)*

![Kết quả thực nghiệm toàn trình 4 nhà máy Mốc M2](figures/fig5_e2e_4plants_throughput_and_sla.png)
{fig6_block}
---

## 5. Lệnh tái lập & Kiểm thử tự động (Reproducibility)
    """
    code_fence = "`" * 3
    repro_block = (
        f"\n{code_fence}powershell\n"
        "python modules/module1_ortho_pipeline/scripts/13_week6_cross_altitude_sensor_audit.py\n"
        "python modules/module1_ortho_pipeline/scripts/14_week6_failure_cases_analysis.py\n"
        "python modules/module1_ortho_pipeline/scripts/15_week6_e2e_4plants_m2_benchmark.py\n"
        "python modules/module1_ortho_pipeline/scripts/16_generate_week6_report.py\n"
        "pytest packages/spatial_grid_index/tests modules/module1_ortho_pipeline/tests -v\n"
        f"{code_fence}\n"
    )
    out_md = REPORT_DIR / "README.md"
    out_md.write_text(md.rstrip() + repro_block, encoding="utf-8")
    print(f"[OK] Đã xuất báo cáo tổng kết Tuần 6 tại: {out_md.relative_to(ROOT)}")
    print(f"[OK] Đã xuất JSON kiểm chứng tại       : {(MET_DIR / 'verification_results_task6_1_6_2.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()