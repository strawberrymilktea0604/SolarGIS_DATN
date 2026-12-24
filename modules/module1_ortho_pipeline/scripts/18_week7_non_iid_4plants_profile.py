#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
18_week7_non_iid_4plants_profile.py (Tuần 7 — Đầu việc 7.0B-Geo / TV1)

Tổng hợp ma trận phân bố Non-IID không gian / hình học / cảm biến / quang phổ nền đất
giữa 04 nhà máy Ninh Thuận (TN19, BIM2, TNDL, TT12) phục vụ thiết kế 4 Client PFL
(FedPer / FedBN + QC-Driven AL) và đồng bộ kết quả kiểm toán mẫu phân tầng độc lập TT12
(79/80 = 98.75% Visual Precision cho PCA V3 vs 16/20 = 80.0% cho ONNX-only dư).

Đầu ra:
  - docs/report/module-1/task7_0b_non_iid_and_visual_overlay/metrics/non_iid_4plants_profile.csv
  - docs/report/module-1/task7_0b_non_iid_and_visual_overlay/metrics/non_iid_and_tt12_summary.json
  - docs/report/module-1/task7_0b_non_iid_and_visual_overlay/figures/fig1_non_iid_4plants_distribution.png
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling

REPO_ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = REPO_ROOT / "docs" / "report" / "module-1" / "task7_0b_non_iid_and_visual_overlay"
METRICS_DIR = OUT_DIR / "metrics"
FIGURES_DIR = OUT_DIR / "figures"

PCA_CSV = REPO_ROOT / "docs" / "report" / "module-1" / "task1_2_pca_gap_interp" / "metrics" / "audit_pca_summary.csv"
SENSOR_CSV = REPO_ROOT / "docs" / "report" / "module-1" / "task6_1_6_2_end_to_end_and_cross_audit" / "metrics" / "week6_cross_sensor_4plants_matrix.csv"
E2E_CSV = REPO_ROOT / "docs" / "report" / "task6_1_real_ai_4plants_e2e" / "metrics" / "task6_1_e2e_4plants_summary.csv"
TT12_AUDIT_CSV = REPO_ROOT / "docs" / "report" / "module-1" / "task1_2_pca_gap_interp" / "metrics" / "tt12_stratified_80_sample_audit.csv"

ORTHO_TIFS = {
    "TN19": REPO_ROOT / "data" / "raw" / "TN19_SonarPanel.tif",
    "BIM2": REPO_ROOT / "data" / "raw" / "BIM2_SonarPanelOrthoGeoTIFF.tif",
    "TNDL": REPO_ROOT / "data" / "raw" / "TNDL_SonarPanelOrthoGeoTIFF.tif",
    "TT12": REPO_ROOT / "data" / "raw" / "TT12_SonarPanelOrthoGeoTIFF.tif",
}

PLANT_ORDER = ["TN19", "BIM2", "TNDL", "TT12"]


def sample_ortho_spectral_stats(tif_path: Path, max_dim: int = 1024) -> dict[str, float]:
    """Lấy mẫu nhanh bản thu nhỏ của ảnh Ortho .tif để định lượng dịch chuyển quang phổ nền đất/độ sáng."""
    if not tif_path.exists():
        return {
            "ortho_mean_luma": float("nan"),
            "ortho_std_luma": float("nan"),
            "ortho_mean_r": float("nan"),
            "ortho_mean_g": float("nan"),
            "ortho_mean_b": float("nan"),
            "ortho_greenness_exg": float("nan"),
        }

    with rasterio.open(tif_path) as src:
        scale = min(1.0, max_dim / float(max(src.width, src.height)))
        out_h = max(64, int(round(src.height * scale)))
        out_w = max(64, int(round(src.width * scale)))
        rgb = src.read(
            [1, 2, 3],
            out_shape=(3, out_h, out_w),
            resampling=Resampling.bilinear,
        ).astype(np.float32)

    r, g, b = rgb[0], rgb[1], rgb[2]
    # Lọc bỏ viền đen/trắng nodata (r=g=b=0 hoặc r=g=b=255)
    valid = ((r + g + b) > 15.0) & ~((r >= 254.0) & (g >= 254.0) & (b >= 254.0))
    if not np.any(valid):
        valid = np.ones_like(r, dtype=bool)

    rv, gv, bv = r[valid], g[valid], b[valid]
    luma = 0.299 * rv + 0.587 * gv + 0.114 * bv
    # Chỉ số thực vật chuẩn hóa đơn giản ExG_norm = (2G - R - B) / (R + G + B + 1e-6)
    exg_norm = (2.0 * gv - rv - bv) / (rv + gv + bv + 1e-6)

    return {
        "ortho_mean_luma": round(float(np.mean(luma)), 2),
        "ortho_std_luma": round(float(np.std(luma)), 2),
        "ortho_mean_r": round(float(np.mean(rv)), 2),
        "ortho_mean_g": round(float(np.mean(gv)), 2),
        "ortho_mean_b": round(float(np.mean(bv)), 2),
        "ortho_greenness_exg": round(float(np.mean(exg_norm)), 4),
    }


def summarize_tt12_visual_audit(csv_path: Path) -> dict[str, object]:
    """Đọc và tổng hợp kiểm toán phân tầng độc lập TT12 (80 mẫu PCA V3 + 20 mẫu ONNX-only dư)."""
    df = pd.read_csv(csv_path)
    pca_df = df[df["sample_group"] == "PCA_V3_RECOVERED"]
    onnx_df = df[df["sample_group"] == "ONNX_ONLY_EXCESS"]

    pca_real = int((pca_df["visual_verdict"] == "REAL_SOLAR_PANEL").sum())
    pca_total = int(len(pca_df))
    onnx_real = int((onnx_df["visual_verdict"] == "REAL_SOLAR_PANEL").sum())
    onnx_total = int(len(onnx_df))

    return {
        "pca_v3_real_panels": pca_real,
        "pca_v3_total_sampled": pca_total,
        "pca_v3_visual_precision_pct": round(100.0 * pca_real / max(1, pca_total), 2),
        "onnx_only_real_panels": onnx_real,
        "onnx_only_total_sampled": onnx_total,
        "onnx_only_visual_precision_pct": round(100.0 * onnx_real / max(1, onnx_total), 2),
    }


def build_non_iid_dataframe() -> tuple[pd.DataFrame, dict[str, object]]:
    pca_df = pd.read_csv(PCA_CSV).set_index("plant_code")
    sensor_df = pd.read_csv(SENSOR_CSV).set_index("plant_code")
    e2e_df = pd.read_csv(E2E_CSV).set_index("plant_code")
    tt12_audit = summarize_tt12_visual_audit(TT12_AUDIT_CSV)

    rows = []
    for idx, code in enumerate(PLANT_ORDER, start=1):
        p = pca_df.loc[code]
        s = sensor_df.loc[code]
        e = e2e_df.loc[code]
        spec = sample_ortho_spectral_stats(ORTHO_TIFS[code])

        du = float(p["median_du_m"])
        dv = float(p["median_dv_m"])
        layout_mode = "Landscape (du > dv)" if du > dv else "Portrait (dv > du)"

        rows.append(
            {
                "client_id": f"Client_{idx}_{code}",
                "plant_code": code,
                "ortho_sensor": str(s["ortho_sensor"]),
                "ortho_alt_m": float(s["ortho_alt_m"]),
                "ortho_gsd_cm": float(s["ortho_gsd_cm"]),
                "low_alt_sensor": str(s["low_alt_sensor"]),
                "low_alt_tiers": str(s["low_alt_tiers"]),
                "panel_layout_mode": layout_mode,
                "mean_angle_deg": float(p["mean_angle_deg"]),
                "median_du_m": du,
                "median_dv_m": dv,
                "aspect_ratio_du_dv": round(du / dv, 3),
                "reverse_strings": int(p["reverse_strings"]),
                "total_modules_v3": int(p["total_completed"]),
                "pca_recovered_modules": int(p["recovered_in_row"]),
                "seamline_distortion_pct": float(s["seamline_distortion_pct"]),
                "w6_real_ai_unique_faults": int(e["n_aggregated_records"]),
                "w6_coa2_count": int(e["n_coa2"]),
                "w6_coa3_count": int(e["n_coa3"]),
                "w6_aisle_intrusion_pct": round(float(e["mean_aisle_intrusion_rate"]) * 100.0, 2),
                **spec,
            }
        )

    out_df = pd.DataFrame(rows)
    summary = {
        "total_v3_modules_4plants": int(out_df["total_modules_v3"].sum()),
        "total_pca_recovered_4plants": int(out_df["pca_recovered_modules"].sum()),
        "non_iid_dimensions": {
            "geometric_layout_shift": "TN19 su dung bo tri Landscape (du=1.904m, dv=0.960m) trong khi BIM2/TNDL/TT12 dung Portrait (du~1.04m, dv~2.02m)",
            "sensor_and_altitude_shift": "BIM2 dung DJI_P1 (100m, 1.25 cm/px) + M2EA Non-RTK (20/30m); TN19/TNDL/TT12 dung ZH20T (87m, 2.94 cm/px) + RTK (31-42m)",
            "seamline_distortion_shift": f"TT12 chiem {float(out_df.loc[out_df['plant_code']=='TT12', 'seamline_distortion_pct'].iloc[0]):.2f}% meo duong ghep (gap ~27x so voi TNDL 0.51%)",
            "label_quantity_skew_w6": {
                row["plant_code"]: int(row["w6_real_ai_unique_faults"]) for _, row in out_df.iterrows()
            },
        },
        "tt12_independent_visual_audit": tt12_audit,
    }
    return out_df, summary


def plot_non_iid_figure(df: pd.DataFrame, tt12_audit: dict[str, object], save_path: Path) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9.5})
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.2), dpi=300)
    colors = ["#2563EB", "#F59E0B", "#10B981", "#EF4444"]
    x = np.arange(len(df))
    plants = df["plant_code"].tolist()

    # Panel A: Bước lưới hình học (du vs dv) -> chứng minh Non-IID hướng đặt tấm pin
    ax = axes[0, 0]
    w = 0.36
    b1 = ax.bar(x - w / 2, df["median_du_m"], width=w, color="#2563EB", label="Bước dọc hàng Δu (m)")
    b2 = ax.bar(x + w / 2, df["median_dv_m"], width=w, color="#F97316", label="Bước ngang hàng Δv (m)")
    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, h + 0.04, f"{h:.2f}", ha="center", va="bottom", fontsize=8.5)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{p}\n({m.split()[0]})" for p, m in zip(plants, df["panel_layout_mode"])])
    ax.set_ylim(0, 2.55)
    ax.set_ylabel("Khoảng cách tâm (m)")
    ax.set_title("(a) Dị biệt Hình học Non-IID: Bước lưới Δu vs Δv", fontweight="bold")
    ax.legend(frameon=False, loc="upper right")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    # Panel B: Tỷ lệ biến dạng đường ghép Seamline (%) & Độ lệch số lỗi thực địa Tuần 6
    ax = axes[0, 1]
    bars = ax.bar(x, df["seamline_distortion_pct"], color=colors, width=0.52)
    for bar, rec in zip(bars, df["pca_recovered_modules"]):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 0.35, f"{h:.2f}%\n(+{rec:,})", ha="center", va="bottom", fontsize=8.5)
    ax.set_xticks(x)
    ax.set_xticklabels(plants)
    ax.set_ylim(0, 17.5)
    ax.set_ylabel("Tỷ lệ vùng méo đường ghép (%)")
    ax.set_title("(b) Mức độ Biến dạng Đường ghép & Quy mô Khôi phục V3", fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    # Panel C: Dịch chuyển Quang phổ Nền đất / Độ sáng trên Ortho 4 trạm
    ax = axes[1, 0]
    luma_vals = df["ortho_mean_luma"].fillna(0).tolist()
    luma_stds = df["ortho_std_luma"].fillna(0).tolist()
    bars = ax.bar(x, luma_vals, yerr=luma_stds, capsize=5, color=colors, alpha=0.88, width=0.52)
    for bar, std, exg in zip(bars, luma_stds, df["ortho_greenness_exg"].fillna(0)):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + std + 4.0, f"Y={h:.1f}\nExG={exg:+.3f}", ha="center", va="bottom", fontsize=8.2)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{p}\n({s})" for p, s in zip(plants, df["ortho_sensor"])])
    ax.set_ylim(0, 275)
    ax.set_ylabel("Độ sáng trung bình Luminance (0–255)")
    ax.set_title("(c) Dịch chuyển Quang phổ Nền đất & Cảm biến (Domain Shift)", fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    # Panel D: Kiểm toán mẫu phân tầng độc lập TT12 (79/80 vs 16/20) & Phân bố lỗi 4 Client
    ax = axes[1, 1]
    labels = [
        f"PCA V3 Recovered\n({tt12_audit['pca_v3_real_panels']}/{tt12_audit['pca_v3_total_sampled']})",
        f"ONNX-Only Excess\n({tt12_audit['onnx_only_real_panels']}/{tt12_audit['onnx_only_total_sampled']})",
    ]
    vals = [tt12_audit["pca_v3_visual_precision_pct"], tt12_audit["onnx_only_visual_precision_pct"]]
    bars = ax.bar([0, 1], vals, color=["#10B981", "#F59E0B"], width=0.48)
    for bar in bars:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 1.5, f"{h:.2f}%", ha="center", va="bottom", fontweight="bold", fontsize=10)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Độ chính xác kiểm toán thị giác (%)")
    ax.set_title("(d) Kiểm toán Độc lập TT12: PCA V3 vs Ứng viên ONNX-only dư", fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    fig.suptitle(
        "Hồ sơ Phân bố Non-IID Không gian — 04 Client Nhà máy Ninh Thuận (Đầu việc 7.0B-Geo / TV1)",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(save_path, dpi=300)
    plt.close(fig)


def main() -> None:
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    df, summary = build_non_iid_dataframe()
    csv_out = METRICS_DIR / "non_iid_4plants_profile.csv"
    json_out = METRICS_DIR / "non_iid_and_tt12_summary.json"
    fig_out = FIGURES_DIR / "fig1_non_iid_4plants_distribution.png"

    df.to_csv(csv_out, index=False, encoding="utf-8-sig")
    json_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    plot_non_iid_figure(df, summary["tt12_independent_visual_audit"], fig_out)

    print("=== HOAN THANH DAU VIEC 7.0B.1 (NON-IID 4 CLIENTS + TT12 AUDIT) ===")
    print(df[["client_id", "ortho_sensor", "panel_layout_mode", "median_du_m", "median_dv_m", "seamline_distortion_pct", "ortho_mean_luma", "w6_real_ai_unique_faults"]].to_string(index=False))
    print(f"\nTT12 Visual Precision: PCA V3 = {summary['tt12_independent_visual_audit']['pca_v3_visual_precision_pct']}% | ONNX-only = {summary['tt12_independent_visual_audit']['onnx_only_visual_precision_pct']}%")
    print(f"Saved: {csv_out}")
    print(f"Saved: {json_out}")
    print(f"Saved: {fig_out}")


if __name__ == "__main__":
    main()