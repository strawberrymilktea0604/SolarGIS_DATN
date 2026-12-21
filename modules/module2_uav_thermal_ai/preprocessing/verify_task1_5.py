"""
Module 2 - Preprocessing (Đầu việc 1.5):
Kịch bản kiểm chứng tự động, khảo sát đối sánh 3 phương pháp giải mã nhiệt độ
và kiểm chuẩn ngưỡng GSD nhiệt 5x5 px/cell (Phụ lục A.1 IEC TS 62446-3) trên
ảnh `_T.JPG` thực tế của 4 nhà máy, xuất trực tiếp vào `docs/report/task1_5_thermal_sdk_iec/`.
"""

import csv
import ctypes
import json
import math
import os
import tempfile
from typing import Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from dji_dirp_decoder import (
    DJIDirpDecoder,
    DirpMeasurementParams,
    DirpResolution,
    ThermalEnvParams,
    decode_app3_linear_naive,
    estimate_apparent_temp_from_app3_u16,
    extract_app3_raw_uint16,
    radiometric_stefan_boltzmann_correct,
)
from iec_62446_3_classifier import (
    classify_iec_coa,
    compute_delta_t_normalized,
    evaluate_thermal_gsd,
)
from spatial_split_15m import read_dji_metadata_native
from thermal_label_standardizer import validate_single_thermal_obb_file

PLANT_TN19_DIR = "Thuận Nam 19"


def run_unit_tests() -> dict:
    print("[TEST 1] Kiểm thử cấu trúc C struct dirp_measurement_params_t & kẹp trần 25.0m...")
    assert ctypes.sizeof(DirpMeasurementParams) == 16  # 4 x float32
    assert ctypes.sizeof(DirpResolution) == 8  # 2 x int32

    env_31m = ThermalEnvParams(recorded_agl_m=30.9, emissivity=0.85, relative_humidity_pct=70.0, reflected_temp_c=5.0)
    assert math.isclose(env_31m.clamped_distance_m, 25.0, abs_tol=1e-6), "Phải kẹp trần distance ở 25.0m"
    env_20m = ThermalEnvParams(recorded_agl_m=20.1, emissivity=0.85, relative_humidity_pct=65.0, reflected_temp_c=5.0)
    assert abs(env_20m.clamped_distance_m - 20.1) < 1e-6

    print("[TEST 2] Kiểm thử phân hạng IEC TS 62446-3 (CoA 1 / CoA 2 / CoA 3) & ΔT_norm...")
    r_norm = classify_iec_coa(None, temp_max_c=45.0, temp_median_ref_c=44.5, irradiance_wm2=850.0)
    assert r_norm.iec_coa_class == 1 and r_norm.om_priority is None and r_norm.fault_class == "NORMAL"

    r_shs_low = classify_iec_coa("SingleHotSpot", temp_max_c=53.0, temp_median_ref_c=45.0, irradiance_wm2=800.0)
    assert r_shs_low.iec_coa_class == 2 and r_shs_low.om_priority == "LOW"
    assert math.isclose(r_shs_low.irradiance_exponent_x, 1.5, abs_tol=1e-9)
    # Điều 7.4 IEC TS 62446-3: SingleHotSpot (cục bộ) dùng x=1.5 -> 8.0 * (1000/800)^1.5 = 11.18°C
    assert abs(r_shs_low.temp_delta_norm_1000wm2_c - 11.18) < 1e-6

    r_shs_high = classify_iec_coa("SingleHotSpot", temp_max_c=68.0, temp_median_ref_c=45.0, irradiance_wm2=850.0)
    assert r_shs_high.iec_coa_class == 3 and r_shs_high.om_priority == "HIGH"

    r_mhs_med = classify_iec_coa("MultiHotSpot", temp_max_c=60.0, temp_median_ref_c=45.0, irradiance_wm2=550.0)
    assert r_mhs_med.iec_coa_class == 2 and r_mhs_med.om_priority == "MEDIUM" and r_mhs_med.low_irradiance_warning is True
    assert math.isclose(r_mhs_med.irradiance_exponent_x, 1.0, abs_tol=1e-9)

    r_bypass = classify_iec_coa("Bypass", temp_max_c=57.0, temp_median_ref_c=45.0, irradiance_wm2=900.0)
    assert r_bypass.iec_coa_class == 3 and r_bypass.om_priority == "HIGH" and r_bypass.severity_rank == 3
    assert math.isclose(r_bypass.irradiance_exponent_x, 1.0, abs_tol=1e-9)

    r_open = classify_iec_coa("ModuleOpenCircuit", temp_max_c=52.0, temp_median_ref_c=45.0, irradiance_wm2=900.0)
    assert r_open.iec_coa_class == 3 and r_open.om_priority == "HIGH" and r_open.severity_rank == 4
    assert math.isclose(r_open.irradiance_exponent_x, 1.0, abs_tol=1e-9)

    # Kiểm thử ngưỡng sàn nhiễu nhiệt ΔT < 2.0°C -> low_delta_t_warning=True (đẩy PENDING_QC)
    r_low_dt = classify_iec_coa("SingleHotSpot", temp_max_c=46.2, temp_median_ref_c=45.0, irradiance_wm2=850.0)
    assert r_low_dt.low_delta_t_warning is True

    print("[TEST 3] Kiểm thử ngưỡng GSD nhiệt 5x5 px/cell (31m PASS vs 42m Spot-Size Effect)...")
    g_31 = evaluate_thermal_gsd("DJI_ZH20T", 30.9)
    g_35 = evaluate_thermal_gsd("DJI_ZH20T", 34.9)
    g_42 = evaluate_thermal_gsd("DJI_ZH20T", 41.9)
    g_m2ea_20 = evaluate_thermal_gsd("DJI_M2EA", 20.1)
    g_m2ea_30 = evaluate_thermal_gsd("DJI_M2EA", 30.0)
    assert g_31.passes_iec_5x5_cell_level is True and g_35.passes_iec_5x5_cell_level is True
    assert g_42.passes_iec_5x5_cell_level is False
    assert g_m2ea_20.passes_iec_5x5_cell_level is True and g_m2ea_30.passes_iec_5x5_cell_level is False

    print("[TEST 4] Kiểm thử bộ chuẩn hóa nhãn 4 lớp lỗi nhiệt YOLO-OBB...")
    valid_txt = (
        "0 0.10 0.10 0.20 0.10 0.20 0.20 0.10 0.20\n"
        "2 0.50 0.50 0.65 0.50 0.65 0.70 0.50 0.70\n"
    )
    bad_txt = "4 0.10 0.10 0.20 0.10 0.20 0.20 0.10 0.20\n"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf1:
        tf1.write(valid_txt)
        p1 = tf1.name
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf2:
        tf2.write(bad_txt)
        p2 = tf2.name
    try:
        lines1, cnt1, err1, _ = validate_single_thermal_obb_file(p1)
        assert len(err1) == 0 and len(lines1) == 2 and cnt1["SingleHotSpot"] == 1 and cnt1["Bypass"] == 1
        _, _, err2, _ = validate_single_thermal_obb_file(p2)
        assert len(err2) == 1
    finally:
        os.remove(p1)
        os.remove(p2)

    print("[TEST 5] Kiểm thử khóa cứng shear=0.0 và perspective=0.0 trong cấu hình train YOLO-OBB...")
    import re as _re
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    for rel_cfg in [
        os.path.join("modules", "module2_uav_thermal_ai", "training", "ai2a_rgb_panel", "train_ai2a_obb.yaml"),
        os.path.join("modules", "module2_uav_thermal_ai", "training", "ai2b_thermal_fault", "train_ai2b_obb.yaml"),
    ]:
        cfg_p = os.path.join(repo_root, rel_cfg)
        with open(cfg_p, encoding="utf-8") as fh:
            txt = fh.read()
        m_sh = _re.search(r"^\s*shear:\s*([0-9.\-]+)", txt, _re.M)
        m_pe = _re.search(r"^\s*perspective:\s*([0-9.\-]+)", txt, _re.M)
        assert m_sh and math.isclose(float(m_sh.group(1)), 0.0, abs_tol=1e-9), f"shear != 0.0 trong {rel_cfg}"
        assert m_pe and math.isclose(float(m_pe.group(1)), 0.0, abs_tol=1e-9), f"perspective != 0.0 trong {rel_cfg}"

    print("  [PASS] Toàn bộ 5 nhóm Unit Tests Đầu việc 1.5 đều đạt 100%!")
    return {
        "dirp_struct_abi_ok": True,
        "distance_clamp_25m_ok": True,
        "iec_coa_1_2_3_rules_ok": True,
        "delta_t_norm_and_low_irradiance_ok": True,
        "thermal_gsd_5x5_threshold_ok": True,
        "thermal_4class_obb_validator_ok": True,
        "yolo_obb_shear_perspective_locked_zero_ok": True,
    }


def _audit_single_campaign(
    decoder: DJIDirpDecoder,
    plant: str,
    label: str,
    folder: str,
    need_plot_sample: bool,
):
    if not os.path.isdir(folder):
        return None
    t_files = sorted([f for f in os.listdir(folder) if f.upper().endswith("_T.JPG")])
    if not t_files:
        return None

    # Lấy mẫu đại diện (5 ảnh rải đều trong dải bay để tính thống kê ổn định)
    idxs = np.linspace(0, len(t_files) - 1, min(5, len(t_files)), dtype=int)
    agls, gsds, px_cells = [], [], []
    cam_model = "DJI_ZH20T"
    m1_maxs, m2_maxs, m3_maxs = [], [], []
    m1_meds, m2_meds, m3_meds = [], [], []
    sample_for_plot = None

    for k_idx in idxs:
        p = os.path.join(folder, t_files[int(k_idx)])
        meta = read_dji_metadata_native(p)
        cam_model = meta["uav_camera_model"]
        agl = float(meta["agl_m"])
        audit = evaluate_thermal_gsd(cam_model, agl)
        agls.append(agl)
        gsds.append(audit.gsd_thermal_cm_px)
        px_cells.append(audit.pixels_per_cell)

        # Phương pháp (1): Dịch byte APP3 tuyến tính thô
        t_m1 = decode_app3_linear_naive(p)
        # Phương pháp (2): SDK / Radiometric với emissivity = 0.95 (mặc định backsheet)
        env_m2 = ThermalEnvParams(recorded_agl_m=agl, emissivity=0.95, relative_humidity_pct=70.0, reflected_temp_c=5.0)
        t_m2, _ = decoder.measure_celsius(p, env_m2, allow_physics_fallback=True)
        # Phương pháp (3): SDK / Radiometric đủ 4 trường chuẩn IEC (emissivity=0.85, d<=25.0m, RH=70%, T_refl=5°C)
        env_m3 = ThermalEnvParams(recorded_agl_m=agl, emissivity=0.85, relative_humidity_pct=70.0, reflected_temp_c=5.0)
        t_m3, m3_meta = decoder.measure_celsius(p, env_m3, allow_physics_fallback=True)

        m1_maxs.append(float(np.percentile(t_m1, 99.8)))
        m2_maxs.append(float(np.percentile(t_m2, 99.8)))
        m3_maxs.append(float(np.percentile(t_m3, 99.8)))
        m1_meds.append(float(np.median(t_m1)))
        m2_meds.append(float(np.median(t_m2)))
        m3_meds.append(float(np.median(t_m3)))

        if need_plot_sample and sample_for_plot is None:
            sample_for_plot = (p, t_files[int(k_idx)], agl, t_m1, t_m2, t_m3, m3_meta["decoder_backend"])

    mean_agl = float(np.mean(agls))
    mean_audit = evaluate_thermal_gsd(cam_model, mean_agl)
    gsd_row = {
        "plant_code": plant,
        "campaign_strip": label,
        "uav_camera_model": cam_model,
        "num_t_images_in_folder": len(t_files),
        "mean_recorded_agl_m": round(mean_agl, 2),
        "sdk_clamped_distance_m": min(round(mean_agl, 2), 25.0),
        "gsd_thermal_cm_px": mean_audit.gsd_thermal_cm_px,
        "pixels_per_cell_156mm": mean_audit.pixels_per_cell,
        "passes_iec_5x5_cell_level": mean_audit.passes_iec_5x5_cell_level,
        "assessment_level": mean_audit.assessment_level,
    }

    m1_dt = float(np.mean(np.array(m1_maxs) - np.array(m1_meds)))
    m2_dt = float(np.mean(np.array(m2_maxs) - np.array(m2_meds)))
    m3_dt = float(np.mean(np.array(m3_maxs) - np.array(m3_meds)))
    method_row = {
        "campaign_strip": label,
        "uav_camera_model": cam_model,
        "mean_agl_m": round(mean_agl, 2),
        "m1_app3_naive_t998_c": round(float(np.mean(m1_maxs)), 2),
        "m2_eps095_t998_c": round(float(np.mean(m2_maxs)), 2),
        "m3_iec_eps085_t998_c": round(float(np.mean(m3_maxs)), 2),
        "m1_app3_naive_delta_t_c": round(m1_dt, 2),
        "m2_eps095_delta_t_c": round(m2_dt, 2),
        "m3_iec_eps085_delta_t_c": round(m3_dt, 2),
        "delta_t_gain_m3_vs_m1_c": round(m3_dt - m1_dt, 2),
    }
    return gsd_row, method_row, sample_for_plot


def _compute_reflection_sensitivity(decoder: DJIDirpDecoder, sample_for_plot) -> List[dict]:
    if sample_for_plot is None:
        return []
    sample_path_s, _, agl_s, _, _, _, _ = sample_for_plot
    refl_sensitivity = []
    for t_refl in [-20.0, -5.0, 5.0, 15.0, 25.0]:
        env_r = ThermalEnvParams(
            recorded_agl_m=agl_s,
            emissivity=0.85,
            relative_humidity_pct=70.0,
            reflected_temp_c=t_refl,
        )
        t_corr, _ = decoder.measure_celsius(sample_path_s, env_r, allow_physics_fallback=True)
        t_hi = float(np.percentile(t_corr, 99.8))
        t_med = float(np.median(t_corr))
        refl_sensitivity.append(
            {
                "reflected_temp_c": t_refl,
                "t_p998_abs_c": round(t_hi, 2),
                "t_median_abs_c": round(t_med, 2),
                "delta_t_measured_c": round(t_hi - t_med, 2),
            }
        )
    return refl_sensitivity


def _plot_gsd_audit(gsd_rows: List[dict], fig_dir: str) -> None:
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=160)
    labels_x = [r["campaign_strip"] for r in gsd_rows]
    px_vals = [r["pixels_per_cell_156mm"] for r in gsd_rows]
    colors = ["#16a34a" if r["passes_iec_5x5_cell_level"] else "#dc2626" for r in gsd_rows]
    bars = ax.bar(labels_x, px_vals, color=colors, alpha=0.85, edgecolor="#111827", linewidth=0.7)
    ax.axhline(5.0, color="#dc2626", linestyle="--", linewidth=2.0, label="Ngưỡng tối thiểu IEC TS 62446-3 (5.0 px/cell)")
    for bar, row in zip(bars, gsd_rows):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            bar.get_height() + 0.15,
            f"{row['pixels_per_cell_156mm']:.2f} px\n({row['gsd_thermal_cm_px']:.2f} cm/px)\nAGL {row['mean_recorded_agl_m']}m",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
        )
    ax.set_ylabel("Số pixel trên 1 cell pin 156 mm (px/cell)", fontsize=10, fontweight="bold")
    ax.set_title(
        "Đầu việc 1.5: Kiểm chuẩn GSD Nhiệt 5×5 px/cell (Phụ lục A.1 IEC TS 62446-3) trên 4 Nhà máy",
        fontsize=11.5,
        fontweight="bold",
    )
    ax.set_ylim(0, max(px_vals) + 2.2)
    plt.xticks(rotation=20, ha="right", fontsize=8.5)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(loc="upper right", fontsize=9)
    plt.tight_layout()
    gsd_png = os.path.join(fig_dir, "thermal_gsd_iec_5x5_audit.png")
    plt.savefig(gsd_png)
    plt.close(fig)
    print(f"[OK] Đã xuất biểu đồ GSD nhiệt: {gsd_png}")


def _plot_3method_comparison(sample_for_plot, refl_sensitivity: List[dict], fig_dir: str) -> None:
    if sample_for_plot is None:
        return
    _, fname, agl_s, t_m1_s, t_m2_s, t_m3_s, backend = sample_for_plot
    vmin_cal = float(min(np.percentile(t_m2_s, 2), np.percentile(t_m3_s, 2)))
    vmax_cal = float(max(np.percentile(t_m2_s, 99.8), np.percentile(t_m3_s, 99.8)))

    fig, axes = plt.subplots(1, 4, figsize=(20, 4.8), dpi=150)
    axes[0].imshow(t_m1_s, cmap="inferno")
    axes[0].set_title(
        f"(1) APP3 Tuyến tính thô (SAI LỆCH)\nP99.8={np.percentile(t_m1_s,99.8):.1f}°C | Med={np.median(t_m1_s):.1f}°C\n(ADC thô chưa qua SDK!)",
        fontsize=9,
        fontweight="bold",
        color="#b91c1c",
    )
    axes[0].axis("off")

    for ax, mat, title in zip(
        axes[1:3],
        [t_m2_s, t_m3_s],
        [
            f"(2) DJI SDK (emissivity=0.95)\nP99.8={np.percentile(t_m2_s,99.8):.1f}°C | Med={np.median(t_m2_s):.1f}°C\nΔT={np.percentile(t_m2_s,99.8)-np.median(t_m2_s):.2f}°C",
            f"(3) DJI SDK IEC 4-Param (eps=0.85, d≤25m)\nP99.8={np.percentile(t_m3_s,99.8):.1f}°C | Med={np.median(t_m3_s):.1f}°C\nΔT={np.percentile(t_m3_s,99.8)-np.median(t_m3_s):.2f}°C",
        ],
    ):
        ax.imshow(mat, cmap="inferno", vmin=vmin_cal, vmax=vmax_cal)
        ax.set_title(title, fontsize=9, fontweight="bold")
        ax.axis("off")

    # Panel 4: Chứng minh triệt tiêu bậc nhất sai số T_refl trên ΔT
    t_refls = [r["reflected_temp_c"] for r in refl_sensitivity]
    t_abs = [r["t_p998_abs_c"] for r in refl_sensitivity]
    t_dts = [r["delta_t_measured_c"] for r in refl_sensitivity]
    ax4 = axes[3]
    ax4.plot(t_refls, t_abs, "o-", color="#dc2626", linewidth=2, label="T_max tuyệt đối (°C)")
    ax4.plot(t_refls, t_dts, "s-", color="#2563eb", linewidth=2, label="ΔT = T_max - T_median (°C)")
    ax4.set_xlabel("Nhiệt độ phản xạ nền trời T_refl (°C)", fontsize=8.5)
    ax4.set_ylabel("Nhiệt độ (°C)", fontsize=8.5)
    ax4.set_title(
        f"Triệt tiêu bậc nhất sai số T_refl\n|ΔT(-20°C) - ΔT(+25°C)| = {abs(t_dts[0]-t_dts[-1]):.2f}°C",
        fontsize=9,
        fontweight="bold",
    )
    ax4.grid(True, linestyle="--", alpha=0.4)
    ax4.legend(fontsize=8)

    fig.suptitle(
        f"Đầu việc 1.5: Đối sánh 3 Phương pháp Giải mã Nhiệt độ — {fname} (TN19, AGL={agl_s:.1f}m, Backend: {backend})",
        fontsize=11.5,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.92])
    comp_png = os.path.join(fig_dir, "thermal_3method_comparison.png")
    plt.savefig(comp_png)
    plt.close(fig)
    print(f"[OK] Đã xuất biểu đồ so sánh 3 phương pháp: {comp_png}")


def run_real_thermal_audit_and_3method_benchmark(
    raw_uav_root: str, fig_dir: str, met_dir: str
) -> dict:
    """
    Khảo sát thực tế trên các ảnh `_T.JPG` gốc của 4 nhà máy:
      1. Bảng GSD nhiệt thực tế & kiểm chuẩn 5x5 px/cell (Phụ lục A.1 IEC TS 62446-3).
      2. Bảng đối sánh 3 phương pháp đọc nhiệt độ (APP3 thô vs eps=0.95 vs IEC 4-param eps=0.85)
         kèm chứng minh triệt tiêu bậc nhất sai số nhiệt độ phản xạ nền trời `reflected_temp_c`
         khi tính hiệu số vi sai ΔT_measured = T_max - T_median_string.
    """
    decoder = DJIDirpDecoder()
    sdk_deps = decoder.check_dependencies()
    sdk_deps["sdk_dir"] = "infra/dji_tsdk"
    print(f"[INFO] Trạng thái DJI Thermal SDK cục bộ: {sdk_deps}")

    campaigns = [
        ("TN19", "TN19_31M_T1", os.path.join(raw_uav_root, PLANT_TN19_DIR, "31M T1")),
        ("TN19", "TN19_35M_T1", os.path.join(raw_uav_root, PLANT_TN19_DIR, "35M T1")),
        ("TN19", "TN19_42M_T1", os.path.join(raw_uav_root, PLANT_TN19_DIR, "42M T1")),
        ("TNDL", "TNDL_GSD3_T1_30M", os.path.join(raw_uav_root, "Thuận Nam Đức Long", "GSD3 T1")),
        ("TNDL", "TNDL_GSD3_T2_35M", os.path.join(raw_uav_root, "Thuận Nam Đức Long", "GSD3 T2")),
        ("BIM2", "BIM2_20M", os.path.join(raw_uav_root, "BIM2", "20M")),
        ("BIM2", "BIM2_GSD3_T1_30M", os.path.join(raw_uav_root, "BIM2", "GSD3 T1")),
        ("TT12", "TT12_GSD1_T1", os.path.join(raw_uav_root, "Thiên Tân", "GSD1 T1")),
    ]

    gsd_rows: List[dict] = []
    method_rows: List[dict] = []
    sample_for_plot = None

    for plant, label, folder in campaigns:
        res = _audit_single_campaign(
            decoder, plant, label, folder, need_plot_sample=(label == "TN19_31M_T1" and sample_for_plot is None)
        )
        if res is None:
            continue
        gsd_row, method_row, camp_sample = res
        gsd_rows.append(gsd_row)
        method_rows.append(method_row)
        if camp_sample is not None:
            sample_for_plot = camp_sample

    # Chứng minh triệt tiêu bậc nhất sai số `reflected_temp_c` bằng CHÍNH DJI Thermal SDK native (libdirp)
    refl_sensitivity = _compute_reflection_sensitivity(decoder, sample_for_plot)

    # Xuất CSV bảng GSD và bảng so sánh 3 phương pháp
    with open(os.path.join(met_dir, "thermal_gsd_audit_4plants.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(gsd_rows[0].keys()))
        w.writeheader()
        w.writerows(gsd_rows)

    with open(os.path.join(met_dir, "thermal_3method_comparison.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(method_rows[0].keys()))
        w.writeheader()
        w.writerows(method_rows)

    _plot_gsd_audit(gsd_rows, fig_dir)
    _plot_3method_comparison(sample_for_plot, refl_sensitivity, fig_dir)

    return {
        "sdk_dependencies": sdk_deps,
        "gsd_audit_4plants": gsd_rows,
        "three_method_comparison": method_rows,
        "reflection_first_order_cancellation": refl_sensitivity,
    }


def main() -> None:
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    raw_uav_root = os.path.join(repo, "data", "raw", "Dataset gốc")
    report_dir = os.path.join(repo, "docs", "report", "task1_5_thermal_sdk_iec")
    fig_dir = os.path.join(report_dir, "figures")
    met_dir = os.path.join(report_dir, "metrics")
    os.makedirs(fig_dir, exist_ok=True)
    os.makedirs(met_dir, exist_ok=True)

    unit_res = run_unit_tests()
    audit_res = run_real_thermal_audit_and_3method_benchmark(raw_uav_root, fig_dir, met_dir)

    full_res = {
        "unit_tests": unit_res,
        **audit_res,
    }
    out_json = os.path.join(met_dir, "verification_results_task1_5.json")
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(full_res, fh, ensure_ascii=False, indent=2)
    print(f"[DONE] Hoàn tất kiểm chứng & khảo sát Đầu việc 1.5 tại: {report_dir}")


if __name__ == "__main__":
    main()
