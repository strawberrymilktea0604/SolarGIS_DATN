"""Publication-grade Matplotlib figures for Task 7.0B-AI (PFL + QC-Driven AL on AI 2B)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Mapping, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .config import DEFAULT_PLANTS, CommCostSummary

PALETTE = ("#2563EB", "#EA580C", "#16A34A", "#9333EA", "#DC2626", "#0891B2")
BBOX_TIGHT = "tight"
ALIGN_CENTER = "center"
ALIGN_BOTTOM = "bottom"


def plot_non_iid_4clients(manifest_csv: Path, out_png: Path) -> Path:
    """Plot 2-panel Non-IID overview: quantity/class skew & physical domain shift across 4 plants."""
    df = pd.read_csv(manifest_csv)
    plants = list(df["plant_code"])
    x = np.arange(len(plants))

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), dpi=180)

    c0 = df["c0_SingleHotSpot"].to_numpy(dtype=float)
    c1 = df["c1_MultiHotSpot"].to_numpy(dtype=float)
    c2 = df["c2_Bypass"].to_numpy(dtype=float)
    c3 = df["c3_ModuleOpenCircuit"].to_numpy(dtype=float)

    ax1.bar(x, c0, label="SingleHotSpot (0)", color=PALETTE[0])
    ax1.bar(x, c1, bottom=c0, label="MultiHotSpot (1)", color=PALETTE[1])
    ax1.bar(x, c2, bottom=c0 + c1, label="Bypass (2)", color=PALETTE[2])
    ax1.bar(x, c3, bottom=c0 + c1 + c2, label="ModuleOpenCircuit (3)", color=PALETTE[3])
    ax1.set_yscale("log")
    max_boxes = max(float(df["train_boxes_total"].max()), 10.0)
    ax1.set_ylim(0.8, max_boxes * 5.0)
    ax1.set_xticks(x)
    ax1.set_xticklabels(plants, fontweight="bold")
    ax1.set_ylabel("Training OBB Boxes (log scale)")
    ax1.set_title("(a) Extreme Quantity & Class Skew across 4 Plant Silos", pad=10)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(fontsize=8.5, loc="upper right")

    for idx, row in df.iterrows():
        tot = int(row["train_boxes_total"])
        n_img = int(row["train_pool_images"])
        ax1.text(idx, max(tot, 1) * 1.15, f"{n_img} imgs\n({tot} box)", ha=ALIGN_CENTER, va=ALIGN_BOTTOM, fontsize=8)

    width = 0.36
    px_vals = df["mean_px_per_cell"].to_numpy(dtype=float)
    agl_vals = df["mean_agl_m"].to_numpy(dtype=float)
    ax2.bar(x - width / 2, px_vals, width, label="Thermal px/cell (IEC >= 5.0)", color="#0EA5E9")
    ax2.axhline(5.0, color="#DC2626", linestyle="--", linewidth=1.3, label="IEC 62446-3 5x5 Threshold")
    ax2.set_xticks(x)
    ax2.set_xticklabels(
        [f"{p}\n({cam})" for p, cam in zip(plants, df["camera_model"])],
        fontsize=8.5,
        fontweight="bold",
    )
    ax2.set_ylabel("Thermal Resolution (px/cell)")
    ax2.set_title("(b) Sensor, Altitude & IEC 5x5 Non-IID Feature Shift")
    ax2.set_ylim(0, max(float(px_vals.max()) + 1.8, 7.0))
    ax2.grid(axis="y", linestyle="--", alpha=0.35)

    for idx, (px, agl, rtk) in enumerate(zip(px_vals, agl_vals, df["rtk_fix_rate"])):
        rtk_lbl = "RTK" if rtk >= 0.5 else "Non-RTK"
        ax2.text(idx - width / 2, px + 0.15, f"{px:.2f}\n({agl:.0f}m, {rtk_lbl})", ha=ALIGN_CENTER, va=ALIGN_BOTTOM, fontsize=7.5)
    ax2.legend(fontsize=8.5, loc="upper right")

    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches=BBOX_TIGHT)
    plt.close(fig)
    return out_png


def plot_communication_and_privacy(
    comm_summaries: Sequence[CommCostSummary],
    out_png: Path,
) -> Path:
    """Plot communication cost (MB, FP16) per strategy vs centralized raw UAV image transfer."""
    labels = [s.strategy.upper() for s in comm_summaries] + ["RAW UAV\n(Centralized)"]
    values = [s.total_rounds_mb_fp16 for s in comm_summaries] + [
        comm_summaries[0].raw_uav_dataset_mb if comm_summaries else 0.0
    ]
    colors = list(PALETTE[: len(comm_summaries)]) + ["#64748B"]

    fig, ax = plt.subplots(figsize=(9.5, 4.8), dpi=180)
    x = np.arange(len(labels))
    bars = ax.bar(x, values, color=colors, width=0.58)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontweight="bold", fontsize=9)
    ax.set_ylabel("Total Transferred Data (MB, FP16)")
    ax.set_title("Privacy-by-Design Communication Cost: PFL Parameter Sync vs Raw UAV Upload")
    ax.grid(axis="y", linestyle="--", alpha=0.35)

    for bar, val in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + max(values) * 0.015,
            f"{val:.1f} MB",
            ha=ALIGN_CENTER,
            va=ALIGN_BOTTOM,
            fontsize=8.5,
            fontweight="bold",
        )

    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches=BBOX_TIGHT)
    plt.close(fig)
    return out_png


def plot_4config_comparison(summary_csv: Path, out_png: Path) -> Path:
    """Plot per-plant mAP@50 and Macro-4-Plant mAP@50 across the 4 comparative configurations."""
    df = pd.read_csv(summary_csv)
    if df.empty:
        return out_png

    configs = list(df["display_name"])
    metrics_cols = [f"{p}_mAP50_pct" for p in DEFAULT_PLANTS] + [
        "macro_4plants_mAP50_pct",
        "full_test_mAP50_pct",
        "strict_test_mAP50_pct",
    ]
    metric_labels = list(DEFAULT_PLANTS) + [
        "Macro 4-Plant",
        "Full Test\n(Weighted)",
        "Strict Test",
    ]

    x = np.arange(len(metric_labels))
    n_cfg = len(configs)
    width = 0.78 / max(n_cfg, 1)

    fig, ax = plt.subplots(figsize=(13.5, 5.5), dpi=180)
    for idx, (_, row) in enumerate(df.iterrows()):
        vals = [float(row.get(col, 0.0)) for col in metrics_cols]
        offset = (idx - (n_cfg - 1) / 2.0) * width
        bars = ax.bar(x + offset, vals, width=width * 0.92, label=str(row["display_name"]), color=PALETTE[idx % len(PALETTE)])
        for bar, v in zip(bars, vals):
            if v > 0.0:
                ax.text(bar.get_x() + bar.get_width() / 2.0, v + 0.8, f"{v:.1f}", ha=ALIGN_CENTER, va=ALIGN_BOTTOM, fontsize=7.0, rotation=90)

    ax.set_xticks(x)
    ax.set_xticklabels(metric_labels, fontweight="bold")
    ax.set_ylabel("mAP@50 (%)")
    ax.set_ylim(0, 112)
    ax.set_title("Cross-Silo PFL (FedPer/FedBN) + QC-Driven AL vs Baselines on AI 2B", pad=42)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(
        fontsize=8.5,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=3,
        frameon=True,
    )

    fig.tight_layout(rect=[0, 0, 1, 0.96])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, bbox_inches=BBOX_TIGHT)
    plt.close(fig)
    return out_png
