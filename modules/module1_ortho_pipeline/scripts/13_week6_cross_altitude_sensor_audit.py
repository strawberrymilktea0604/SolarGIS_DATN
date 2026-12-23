#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
13_week6_cross_altitude_sensor_audit.py — Việc nhỏ 1 (Tuần 6 - Đầu việc 6.2A, TV1):
Khảo sát độ nhạy Đa Độ cao (Cross-Altitude: 20m / 30-31m / 35m / 39m / 42m / 87m / 100m)
gắn chuẩn quang học 5×5 pixels/cell (Phụ lục A.1 IEC TS 62446-3:2017) và Kiểm nghiệm chéo
Đa Cảm biến / 4 Nhà máy (DJI_ZH20T, DJI_M2EA, DJI_P1 trên TN19, TNDL, TT12, BIM2).

Đầu ra:
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_cross_altitude_iec_5x5_matrix.csv
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_cross_sensor_4plants_matrix.csv
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/metrics/week6_cross_altitude_sensor_summary.json
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/figures/fig1_iec_5x5_cross_altitude_optics.png
  - docs/report/module-1/task6_1_6_2_end_to_end_and_cross_audit/figures/fig2_cross_sensor_4plants_generalization.png
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = ROOT / "docs" / "report" / "module-1" / "task6_1_6_2_end_to_end_and_cross_audit"
METRICS_DIR = REPORT_DIR / "metrics"
FIGURES_DIR = REPORT_DIR / "figures"

CELL_SIZE_CM = 15.6
IEC_MIN_PX_PER_CELL = 5.0
TURNAROUND_EFFICIENCY = 0.85  # Hệ số hiệu dụng quay đầu hai đầu dải bay (thống nhất với Module 2 Task 6.2)

THERMAL_CAMERA_SPECS: Dict[str, Dict[str, float]] = {
    "DJI_ZH20T": {
        "focal_mm": 13.5,
        "pitch_um": 12.0,
        "sensor_w": 640.0,
        "sensor_h": 512.0,
        "flight_speed_ms": 5.0,
        "sidelap": 0.70,
    },
    "DJI_M2EA": {
        "focal_mm": 9.0,
        "pitch_um": 12.0,
        "sensor_w": 640.0,
        "sensor_h": 512.0,
        "flight_speed_ms": 4.5,
        "sidelap": 0.70,
    },
}

ORTHO_RGB_SPECS: Dict[str, Dict[str, float]] = {
    "DJI_ZH20T": {
        "gsd_cm_px": 2.94,
        "sensor_w": 4056.0,
        "sensor_h": 3040.0,
        "flight_speed_ms": 8.0,
        "sidelap": 0.75,
    },
    "DJI_P1": {
        "gsd_cm_px": 1.25,
        "sensor_w": 8192.0,
        "sensor_h": 5460.0,
        "flight_speed_ms": 10.0,
        "sidelap": 0.75,
    },
}


@dataclass(frozen=True)
class ThermalOpticsResult:
    camera_model: str
    altitude_m: float
    gsd_thermal_cm_px: float
    px_per_cell: float
    passes_iec_5x5: bool
    iec_max_cell_altitude_m: float
    swath_width_m: float
    survey_rate_ha_per_hr: float
    spot_size_risk: str


def compute_thermal_optics(
    camera_model: str,
    altitude_m: float,
    cell_size_cm: float = CELL_SIZE_CM,
) -> ThermalOpticsResult:
    """Tính thông số quang học nhiệt theo chuẩn Phụ lục A.1 IEC TS 62446-3:2017."""
    spec = THERMAL_CAMERA_SPECS[camera_model]
    focal_m = spec["focal_mm"] * 1e-3
    pitch_m = spec["pitch_um"] * 1e-6
    gsd_cm = (altitude_m * pitch_m / focal_m) * 100.0
    px_per_cell = cell_size_cm / gsd_cm
    passes = px_per_cell >= IEC_MIN_PX_PER_CELL

    max_gsd_for_5px_m = (cell_size_cm / 100.0) / IEC_MIN_PX_PER_CELL
    max_alt_m = max_gsd_for_5px_m * focal_m / pitch_m

    swath_w_m = spec["sensor_w"] * (gsd_cm / 100.0)
    eff_spacing_m = swath_w_m * (1.0 - spec["sidelap"])
    survey_ha_hr = (eff_spacing_m * spec["flight_speed_ms"] * 3600.0 / 10000.0) * TURNAROUND_EFFICIENCY

    if px_per_cell >= 5.0:
        risk = "LOW (Đạt chuẩn cấp Cell >= 5x5)"
    elif px_per_cell >= 4.0:
        risk = "MEDIUM (Spot-Size Effect nhẹ, chỉ cấp Module/Sub-string)"
    else:
        risk = "HIGH (Vi phạm nặng Spot-Size Effect)"

    return ThermalOpticsResult(
        camera_model=camera_model,
        altitude_m=round(altitude_m, 2),
        gsd_thermal_cm_px=round(gsd_cm, 3),
        px_per_cell=round(px_per_cell, 2),
        passes_iec_5x5=passes,
        iec_max_cell_altitude_m=round(max_alt_m, 2),
        swath_width_m=round(swath_w_m, 2),
        survey_rate_ha_per_hr=round(survey_ha_hr, 2),
        spot_size_risk=risk,
    )


def compute_ortho_survey_rate_ha_hr(camera_model: str) -> Dict[str, float]:
    """Tính độ phân giải RGB và năng suất bay lập bản đồ trực giao (Module 1)."""
    spec = ORTHO_RGB_SPECS[camera_model]
    gsd_m = spec["gsd_cm_px"] / 100.0
    swath_w_m = spec["sensor_w"] * gsd_m
    eff_spacing_m = swath_w_m * (1.0 - spec["sidelap"])
    rate_ha_hr = (eff_spacing_m * spec["flight_speed_ms"] * 3600.0 / 10000.0) * TURNAROUND_EFFICIENCY
    px_per_cell_rgb = CELL_SIZE_CM / spec["gsd_cm_px"]
    return {
        "gsd_rgb_cm_px": round(spec["gsd_cm_px"], 3),
        "px_per_cell_rgb": round(px_per_cell_rgb, 2),
        "swath_width_m": round(swath_w_m, 2),
        "survey_rate_ha_per_hr": round(rate_ha_hr, 2),
    }


def _read_csv_safe(rel_path: str) -> pd.DataFrame:
    path = ROOT / rel_path
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy tệp dữ liệu nguồn bắt buộc: {path}")
    return pd.read_csv(path)


def _lookup_ai2b_metrics(df_ai2b: pd.DataFrame, tier_name: str) -> Dict[str, Optional[float]]:
    sub = df_ai2b[df_ai2b["altitude_tier"] == tier_name]
    if sub.empty:
        return {"ai2b_map50_pct": None, "ai2b_single_hotspot_map50_pct": None}
    all_row = sub[sub["fault_class"] == "ALL_CLASSES_MEAN"]
    shs_row = sub[sub["fault_class"].str.startswith("0:")]
    return {
        "ai2b_map50_pct": float(all_row["mAP50_pct"].iloc[0]) if not all_row.empty else None,
        "ai2b_single_hotspot_map50_pct": float(shs_row["mAP50_pct"].iloc[0]) if not shs_row.empty else None,
    }


def _lookup_ai2a_map50(df_ai2a: pd.DataFrame, prefix: str) -> Optional[float]:
    sub = df_ai2a[df_ai2a["eval_tier"].str.startswith(prefix)]
    if sub.empty:
        return None
    return float(sub["mAP50_pct"].iloc[0])


def build_cross_altitude_matrix() -> pd.DataFrame:
    """Tổng hợp ma trận Đa Độ cao gắn chuẩn 5×5 px/cell IEC TS 62446-3 từ dữ liệu thực nghiệm."""
    df_gsd = _read_csv_safe("docs/report/task1_5_thermal_sdk_iec/metrics/thermal_gsd_audit_4plants.csv")
    df_t3m = _read_csv_safe("docs/report/task1_5_thermal_sdk_iec/metrics/thermal_3method_comparison.csv")
    df_ai2a = _read_csv_safe("docs/report/task2_2_ai2a_rgb_panel/metrics/task2_2_ai2a_full_altitude_metrics.csv")
    df_ai2b = _read_csv_safe("docs/report/task2_3_ai2b_thermal_fault/metrics/task2_3_ai2b_full_4class_altitude_metrics.csv")
    df_ai1 = _read_csv_safe("docs/report/module-1/task2_1_ai1_ortho_obb/metrics/compare_v8_vs_v11_v3.csv")

    t3m_map = df_t3m.set_index("campaign_strip")["m3_iec_eps085_delta_t_c"].to_dict()
    ai1_v11_map50 = float(df_ai1[df_ai1["exp_key"] == "yolo11s_obb_full"]["test_map50_pct"].iloc[0])

    strip_to_ai2b_tier = {
        "TN19_31M_T1": "Altitude_31M",
        "TNDL_GSD3_T1_30M": "Altitude_31M",
        "TNDL_GSD3_T2_35M": "Altitude_35M",
        "TN19_35M_T1": "Altitude_35M",
        "TT12_GSD1_T1": "HardAGC_39M_TT12",
        "TN19_42M_T1": "Altitude_42M",
        "BIM2_20M": "LowAlt_20M_BIM2_M2EA",
        # BIM2_GSD3_T1_30M chưa có tập nhãn AI 2B/AI 2A riêng -> không copy proxy từ 20m / ZH20T 31m
    }
    strip_to_ai2a_prefix = {
        "TN19_31M_T1": "Tier_31m_Real",
        "TNDL_GSD3_T1_30M": "Tier_31m_Real",
        "TNDL_GSD3_T2_35M": "Tier_35m_Real",
        "TN19_35M_T1": "Tier_35m_Real",
        "TN19_42M_T1": "Tier_42m_GSD_Scaled",
    }

    rows: List[Dict[str, Any]] = []
    for _, r in df_gsd.iterrows():
        strip = str(r["campaign_strip"])
        cam = str(r["uav_camera_model"])
        agl = float(r["mean_recorded_agl_m"])
        opt = compute_thermal_optics(cam, agl)
        ai2b_m = _lookup_ai2b_metrics(df_ai2b, strip_to_ai2b_tier.get(strip, ""))
        ai2a_m = _lookup_ai2a_map50(df_ai2a, strip_to_ai2a_prefix[strip]) if strip in strip_to_ai2a_prefix else None
        rows.append(
            {
                "tier_role": "TIER2_LOW_ALT_THERMAL",
                "plant_code": str(r["plant_code"]),
                "campaign_strip": strip,
                "uav_camera_model": cam,
                "mean_agl_m": round(agl, 2),
                "gsd_rgb_cm_px": None,
                "gsd_thermal_cm_px": opt.gsd_thermal_cm_px,
                "px_per_cell_thermal": opt.px_per_cell,
                "passes_iec_5x5": opt.passes_iec_5x5,
                "swath_width_m": opt.swath_width_m,
                "survey_rate_ha_per_hr": opt.survey_rate_ha_per_hr,
                "panel_obb_map50_pct": round(ai2a_m, 2) if ai2a_m is not None else None,
                "thermal_ai2b_map50_pct": ai2b_m["ai2b_map50_pct"],
                "single_hotspot_map50_pct": ai2b_m["ai2b_single_hotspot_map50_pct"],
                "delta_t_measured_iec_c": round(float(t3m_map.get(strip, np.nan)), 2),
                "assessment_note": opt.spot_size_risk,
            }
        )

    # Tầng 1: Bay trực giao Ortho độ cao 87m (ZH20T) & 100m (Zenmuse P1) của Module 1
    ortho_zh20t_rgb = compute_ortho_survey_rate_ha_hr("DJI_ZH20T")
    ortho_zh20t_th = compute_thermal_optics("DJI_ZH20T", 87.0)
    rows.append(
        {
            "tier_role": "TIER1_ORTHO_MAPPING",
            "plant_code": "TN19/TNDL/TT12",
            "campaign_strip": "ORTHO_87M_ZH20T",
            "uav_camera_model": "DJI_ZH20T",
            "mean_agl_m": 87.0,
            "gsd_rgb_cm_px": ortho_zh20t_rgb["gsd_rgb_cm_px"],
            "gsd_thermal_cm_px": ortho_zh20t_th.gsd_thermal_cm_px,
            "px_per_cell_thermal": ortho_zh20t_th.px_per_cell,
            "passes_iec_5x5": False,
            "swath_width_m": ortho_zh20t_rgb["swath_width_m"],
            "survey_rate_ha_per_hr": ortho_zh20t_rgb["survey_rate_ha_per_hr"],
            "panel_obb_map50_pct": round(ai1_v11_map50, 2),
            "thermal_ai2b_map50_pct": None,
            "single_hotspot_map50_pct": None,
            "delta_t_measured_iec_c": None,
            "assessment_note": (
                f"Tối ưu lập Bản sao số RGB ({ortho_zh20t_rgb['px_per_cell_rgb']:.2f} px/cell RGB, "
                f"{ortho_zh20t_rgb['survey_rate_ha_per_hr']:.2f} ha/giờ), KHÔNG dùng đo nhiệt (2.02 px/cell << 5x5)"
            ),
        }
    )

    ortho_p1_rgb = compute_ortho_survey_rate_ha_hr("DJI_P1")
    rows.append(
        {
            "tier_role": "TIER1_ORTHO_MAPPING",
            "plant_code": "BIM2",
            "campaign_strip": "ORTHO_100M_DJI_P1",
            "uav_camera_model": "DJI_P1",
            "mean_agl_m": 100.0,
            "gsd_rgb_cm_px": ortho_p1_rgb["gsd_rgb_cm_px"],
            "gsd_thermal_cm_px": None,
            "px_per_cell_thermal": None,
            "passes_iec_5x5": False,
            "swath_width_m": ortho_p1_rgb["swath_width_m"],
            "survey_rate_ha_per_hr": ortho_p1_rgb["survey_rate_ha_per_hr"],
            "panel_obb_map50_pct": round(ai1_v11_map50, 2),
            "thermal_ai2b_map50_pct": None,
            "single_hotspot_map50_pct": None,
            "delta_t_measured_iec_c": None,
            "assessment_note": (
                f"Cảm biến RGB chuyên dụng 45MP (12.48 px/cell RGB, "
                f"{ortho_p1_rgb['survey_rate_ha_per_hr']:.2f} ha/giờ), không có kênh nhiệt"
            ),
        }
    )

    df_out = pd.DataFrame(rows).sort_values(["tier_role", "mean_agl_m"], ascending=[False, True]).reset_index(drop=True)
    return df_out


def build_cross_sensor_4plants_matrix() -> pd.DataFrame:
    """Tổng hợp ma trận kiểm nghiệm chéo Đa cảm biến trên 4 nhà máy (Module 1 + nối Module 2)."""
    df_pca = _read_csv_safe("docs/report/module-1/task1_2_pca_gap_interp/metrics/audit_pca_summary.csv").set_index("plant_code")
    df_split = _read_csv_safe("docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/ai1_per_plant_val_test_audit.csv")
    df_snap = _read_csv_safe("docs/report/module-1/task4_1_topological_snapping_mass_spring/metrics/topological_snapping_4plants.csv").set_index("plant_code")
    df_onnx = _read_csv_safe("docs/report/module-1/task5_1_onnx_pipeline/metrics/ai1_onnx_autocomplete_summary.csv").set_index("plant_code")
    df_mv = _read_csv_safe("docs/report/task6_1_real_ai_4plants_e2e/metrics/task6_1_e2e_4plants_summary.csv").set_index("plant_code")

    sensor_zh20t_rtk = "DJI_ZH20T (RTK)"
    plant_profiles = {
        "TN19": ("DJI_ZH20T", 87.0, 2.94, sensor_zh20t_rtk, "31/35/42m", "TN19_31M_STRIDE1"),
        "TNDL": ("DJI_ZH20T", 87.0, 2.94, sensor_zh20t_rtk, "30/35m", "TNDL_34M_STRIDE1"),
        "TT12": ("DJI_ZH20T", 87.0, 2.94, sensor_zh20t_rtk, "39m (HardAGC)", "TT12_39M"),
        "BIM2": ("DJI_P1", 100.0, 1.25, "DJI_M2EA (Non-RTK)", "20/30m", "BIM2_30M"),
    }

    rows: List[Dict[str, Any]] = []
    for code, (ortho_cam, ortho_alt, ortho_gsd, low_cam, low_alts, mv_scen) in plant_profiles.items():
        val_r = df_split[(df_split["plant_code"] == code) & (df_split["split"] == "val")].iloc[0]
        test_r = df_split[(df_split["plant_code"] == code) & (df_split["split"] == "test")].iloc[0]
        mv_r = df_mv.loc[code]

        total_v3 = int(df_pca.loc[code, "total_completed"])
        pca_rec = int(df_pca.loc[code, "recovered_in_row"]) + int(df_pca.loc[code, "recovered_cross_row"])
        seamline_ratio = (pca_rec / max(total_v3, 1)) * 100.0

        rows.append(
            {
                "plant_code": code,
                "ortho_sensor": ortho_cam,
                "ortho_alt_m": ortho_alt,
                "ortho_gsd_cm": ortho_gsd,
                "low_alt_sensor": low_cam,
                "low_alt_tiers": low_alts,
                "total_modules_v3": total_v3,
                "pca_recovered_modules": pca_rec,
                "seamline_distortion_pct": round(seamline_ratio, 2),
                "ai1_val_skew_recall_pct": round(float(val_r["skew_recall_pct"]), 2),
                "ai1_test_skew_recall_pct": round(float(test_r["skew_recall_pct"]), 2),
                "ai1_test_distorted_recall_pct": round(float(test_r["distorted_recall_pct"]), 2),
                "snapping_full_plant_coverage_pct": round(float(df_snap.loc[code, "module_id_coverage_pct"]), 2),
                "raw_collinearity_rms_cm": round(float(df_snap.loc[code, "raw_collinearity_rms_cm"]), 2),
                "snapped_collinearity_rms_cm": round(float(df_snap.loc[code, "snapped_collinearity_rms_cm"]), 2),
                "onnx_recovered_new_modules": int(df_onnx.loc[code, "recovered_new_modules"]),
                "m2_ref_scenario": str(mv_r.get("strip_id", mv_scen)),
                "m2_cross_frame_id_agree_pct": round(float(mv_r["cross_frame_id_agreement_pct"]), 2),
                "m2_aisle_intrusion_pct": round(float(mv_r["mean_aisle_intrusion_rate"]) * 100.0, 2),
            }
        )

    return pd.DataFrame(rows)


def plot_fig1_iec_optics(df_alt: pd.DataFrame, out_png: Path) -> None:
    """Vẽ biểu đồ 3 panel: Quang học 5x5 px/cell, Đánh đổi ha/giờ, và Suy giảm mAP theo độ cao."""
    fig, axes = plt.subplots(1, 3, figsize=(16.5, 5.4), dpi=220)
    fig.suptitle(
        "Phân tích Quang học Đa Độ cao theo Phụ lục A.1 IEC TS 62446-3 (5×5 px/cell) & Kiến trúc Bay 2 Tầng",
        fontsize=12.5,
        fontweight="bold",
    )

    # Panel A: Đường cong px/cell theo độ cao cho ZH20T và M2EA
    ax = axes[0]
    alts = np.linspace(18, 95, 160)
    px_zh20t = [compute_thermal_optics("DJI_ZH20T", float(h)).px_per_cell for h in alts]
    px_m2ea = [compute_thermal_optics("DJI_M2EA", float(h)).px_per_cell for h in alts]
    ax.plot(alts, px_zh20t, color="#0284c7", linewidth=2.2, label="DJI Zenmuse H20T (f=13.5mm)")
    ax.plot(alts, px_m2ea, color="#ea580c", linewidth=2.2, linestyle="--", label="DJI M2EA (f=9.0mm)")
    ax.axhline(5.0, color="#dc2626", linestyle=":", linewidth=1.8, label="Ngưỡng IEC 5×5 px/cell")
    ax.axvspan(31, 35, color="#22c55e", alpha=0.18, label="Dải khuyến nghị ZH20T (31–35m)")

    sub_th = df_alt[df_alt["px_per_cell_thermal"].notna()]
    for _, row in sub_th.iterrows():
        c = "#16a34a" if bool(row["passes_iec_5x5"]) else "#dc2626"
        ax.scatter(row["mean_agl_m"], row["px_per_cell_thermal"], color=c, s=45, zorder=5, edgecolors="white", linewidth=0.7)
    ax.set_title("(a) Độ phân giải cấp Cell (15.6 cm) theo Độ cao", fontweight="bold", fontsize=10.5)
    ax.set_xlabel("Độ cao bay thực tế AGL (m)")
    ax.set_ylabel("Số pixel / cạnh cell (px/cell)")
    ax.set_ylim(0, 10.5)
    ax.grid(True, linestyle="--", alpha=0.35)
    ax.legend(fontsize=7.8, loc="upper right")

    # Panel B: Năng suất khảo sát (ha/giờ) theo từng tầng bay
    ax = axes[1]
    tier_labels = [
        "BIM2 20m\n(M2EA)",
        "TN19 31m\n(ZH20T)",
        "TNDL 35m\n(ZH20T)",
        "TN19 42m\n(ZH20T)",
        "Ortho 87m\n(ZH20T)",
        "Ortho 100m\n(DJI P1)",
    ]
    strip_keys = [
        "BIM2_20M",
        "TN19_31M_T1",
        "TNDL_GSD3_T2_35M",
        "TN19_42M_T1",
        "ORTHO_87M_ZH20T",
        "ORTHO_100M_DJI_P1",
    ]
    rates = [float(df_alt[df_alt["campaign_strip"] == k]["survey_rate_ha_per_hr"].iloc[0]) for k in strip_keys]
    bar_colors = ["#16a34a", "#16a34a", "#22c55e", "#f59e0b", "#2563eb", "#4f46e5"]
    x = np.arange(len(tier_labels))
    bars = ax.bar(x, rates, color=bar_colors, width=0.58)
    ax.set_title("(b) Năng suất bay (ha/giờ): Vì sao tách 2 Tầng bay?", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("Năng suất ước tính (ha / giờ)")
    ax.set_xticks(x)
    ax.set_xticklabels(tier_labels, fontsize=8)
    ax.set_ylim(0, max(rates) * 1.18)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    for b in bars:
        h = b.get_height()
        ax.text(b.get_x() + b.get_width() / 2, h + 1.5, f"{h:.1f}", ha="center", va="bottom", fontsize=8.2, fontweight="bold")

    # Panel C: Độ chính xác nhận diện theo tầng độ cao (AI 1/2A vs AI 2B)
    ax = axes[2]
    eval_labels = ["31m\n(5.66 px/cell)", "35m\n(5.02 px/cell)", "42m\n(4.06 px/cell)", "39m TT12\n(Hard AGC)", "Ortho 87-100m\n(AI 1 RGB)"]
    rgb_vals = [98.99, 98.93, 98.98, np.nan, 98.63]
    th_all = [84.33, 63.54, 77.01, 6.40, np.nan]
    th_shs = [94.02, 49.28, 81.79, 2.81, np.nan]
    x3 = np.arange(len(eval_labels))
    w = 0.26
    ax.bar(x3 - w, np.nan_to_num(rgb_vals, nan=0.0), width=w, color="#2563eb", label="RGB Panel OBB (AI 1 / AI 2A)")
    ax.bar(x3, np.nan_to_num(th_all, nan=0.0), width=w, color="#ea580c", label="Thermal AI 2B (4-Class mAP@50)")
    ax.bar(x3 + w, np.nan_to_num(th_shs, nan=0.0), width=w, color="#dc2626", label="SingleHotSpot mAP@50")
    ax.set_title("(c) Suy giảm Chẩn đoán Nhiệt vs Độ ổn định RGB OBB", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("mAP@50 (%)")
    ax.set_ylim(0, 112)
    ax.set_xticks(x3)
    ax.set_xticklabels(eval_labels, fontsize=7.8)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=7.5, loc="upper right")

    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def plot_fig2_cross_sensor(df_sensor: pd.DataFrame, out_png: Path) -> None:
    """Vẽ biểu đồ 2 panel kiểm nghiệm chéo Đa cảm biến trên 4 nhà máy."""
    fig, axes = plt.subplots(1, 2, figsize=(13.8, 5.2), dpi=220)
    fig.suptitle(
        "Kiểm nghiệm Chéo Đa Cảm biến & 4 Nhà máy (DJI_ZH20T 87m vs DJI_P1 100m & M2EA Non-RTK)",
        fontsize=12.5,
        fontweight="bold",
    )

    plants = [f"{r.plant_code}\n({r.ortho_sensor})" for r in df_sensor.itertuples()]
    x = np.arange(len(plants))
    w = 0.25

    ax = axes[0]
    b1 = ax.bar(x - w, df_sensor["ai1_val_skew_recall_pct"], width=w, color="#0ea5e9", label="AI 1 Val Skew-Recall (%)")
    b2 = ax.bar(x, df_sensor["ai1_test_skew_recall_pct"], width=w, color="#2563eb", label="AI 1 Test Skew-Recall (%)")
    b3 = ax.bar(x + w, df_sensor["snapping_full_plant_coverage_pct"], width=w, color="#16a34a", label="Toàn trạm sau Snapping (%)")
    ax.set_title("(a) Khả năng tổng quát hóa xuyên cảm biến (ZH20T vs P1)", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("Tỷ lệ khớp / Recall (%)")
    ax.set_ylim(85, 102.5)
    ax.set_xticks(x)
    ax.set_xticklabels(plants, fontsize=9)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=8, loc="lower right")
    for bars in (b1, b2, b3):
        for b in bars:
            h = b.get_height()
            ax.text(b.get_x() + b.get_width() / 2, h + 0.2, f"{h:.2f}", ha="center", va="bottom", fontsize=7.3)

    ax = axes[1]
    w2 = 0.34
    r1 = ax.bar(x - w2 / 2, df_sensor["raw_collinearity_rms_cm"], width=w2, color="#f97316", label="Collinearity RMS Thô (cm)")
    ax.bar(x + w2 / 2, df_sensor["snapped_collinearity_rms_cm"], width=w2, color="#10b981", label="Sau Topological Snapping (0.00 cm)")
    ax.set_title("(b) Khử biến dạng Seamline & Tỷ lệ vùng méo trên 4 Nhà máy", fontweight="bold", fontsize=10.5)
    ax.set_ylabel("Collinearity RMS (cm)")
    ax.set_ylim(0, float(df_sensor["raw_collinearity_rms_cm"].max()) * 1.28)
    ax.set_xticks(x)
    ax.set_xticklabels(plants, fontsize=9)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=8, loc="upper left")
    for b, dist_pct in zip(r1, df_sensor["seamline_distortion_pct"]):
        h = b.get_height()
        ax.text(
            b.get_x() + b.get_width() / 2,
            h + 0.25,
            f"{h:.2f} cm\n(Méo: {dist_pct:.2f}%)",
            ha="center",
            va="bottom",
            fontsize=7.8,
        )

    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=220)
    plt.close(fig)


def main() -> None:
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    df_alt = build_cross_altitude_matrix()
    df_sensor = build_cross_sensor_4plants_matrix()

    alt_csv = METRICS_DIR / "week6_cross_altitude_iec_5x5_matrix.csv"
    sensor_csv = METRICS_DIR / "week6_cross_sensor_4plants_matrix.csv"
    summary_json = METRICS_DIR / "week6_cross_altitude_sensor_summary.json"
    fig1_png = FIGURES_DIR / "fig1_iec_5x5_cross_altitude_optics.png"
    fig2_png = FIGURES_DIR / "fig2_cross_sensor_4plants_generalization.png"

    df_alt.to_csv(alt_csv, index=False, encoding="utf-8-sig")
    df_sensor.to_csv(sensor_csv, index=False, encoding="utf-8-sig")

    zh20t_31 = compute_thermal_optics("DJI_ZH20T", 31.0)
    zh20t_35 = compute_thermal_optics("DJI_ZH20T", 35.0)
    zh20t_42 = compute_thermal_optics("DJI_ZH20T", 42.0)
    zh20t_87 = compute_thermal_optics("DJI_ZH20T", 87.0)
    m2ea_20 = compute_thermal_optics("DJI_M2EA", 20.0)
    m2ea_30 = compute_thermal_optics("DJI_M2EA", 30.0)

    ortho_zh20t_rgb = compute_ortho_survey_rate_ha_hr("DJI_ZH20T")
    ortho_p1_rgb = compute_ortho_survey_rate_ha_hr("DJI_P1")

    summary_payload = {
        "iec_standard": "IEC TS 62446-3:2017 Annex A.1 (min 5x5 px/cell, cell=15.6 cm)",
        "theoretical_reference_points": {
            "ZH20T_31m": asdict(zh20t_31),
            "ZH20T_35m": asdict(zh20t_35),
            "ZH20T_42m": asdict(zh20t_42),
            "ZH20T_87m_ortho": asdict(zh20t_87),
            "M2EA_20m": asdict(m2ea_20),
            "M2EA_30m": asdict(m2ea_30),
        },
        "recommended_dual_tier_architecture": {
            "tier1_ortho_mapping": (
                f"87m (DJI_ZH20T, 2.94 cm/px, {ortho_zh20t_rgb['survey_rate_ha_per_hr']:.2f} ha/hr, eta=0.85) "
                f"hoặc 100m (DJI_P1, 1.25 cm/px, {ortho_p1_rgb['survey_rate_ha_per_hr']:.2f} ha/hr, eta=0.85)"
            ),
            "tier2_thermal_inspection_zh20t": "31m – 35m (2.75 – 3.11 cm/px, 5.02 – 5.66 px/cell >= 5x5 IEC)",
            "tier2_thermal_inspection_m2ea": "<= 23.4m (thực địa 20m đạt 2.67 cm/px, 5.85 px/cell >= 5x5 IEC)",
        },
        "cross_sensor_4plants_mean_coverage_pct": round(float(df_sensor["snapping_full_plant_coverage_pct"].mean()), 2),
        "total_modules_v3_4plants": int(df_sensor["total_modules_v3"].sum()),
        "total_pca_recovered_4plants": int(df_sensor["pca_recovered_modules"].sum()),
    }
    summary_json.write_text(json.dumps(summary_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    plot_fig1_iec_optics(df_alt, fig1_png)
    plot_fig2_cross_sensor(df_sensor, fig2_png)

    print("=" * 78)
    print("[OK] ĐÃ HOÀN THÀNH VIỆC NHỎ 1 (ĐẦU VIỆC 6.2A — QUANG HỌC 5x5 & ĐA CẢM BIẾN)")
    print("=" * 78)
    print(f"  - Bảng Đa Độ cao IEC 5x5 : {alt_csv.relative_to(ROOT)} ({len(df_alt)} tầng)")
    print(f"  - Bảng Đa Cảm biến 4 trạm: {sensor_csv.relative_to(ROOT)} ({len(df_sensor)} nhà máy)")
    print(f"  - Tổng hợp JSON          : {summary_json.relative_to(ROOT)}")
    print(f"  - Biểu đồ 1 (IEC 5x5)    : {fig1_png.relative_to(ROOT)}")
    print(f"  - Biểu đồ 2 (4 nhà máy)  : {fig2_png.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
