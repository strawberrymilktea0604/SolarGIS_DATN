from pathlib import Path
import time
from typing import Dict, List

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from spatial_grid_index import (
    SpatialGridIndex,
    compute_grid_quality_metrics,
    snap_cluster_detections_to_lattice,
)

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

GPKG_DIR = Path("data/gpkg")
PREDS_DIR = Path("data/artifacts/ai1_predictions")
REPORT_DIR = Path("docs/report/module-1/task4_1_topological_snapping_mass_spring")
FIG_DIR = REPORT_DIR / "figures"
MET_DIR = REPORT_DIR / "metrics"

LABEL_MASS_SPRING = "+ Mass-Spring (Sparse CG)"
LABEL_TOPO_SNAP = "+ Topological Grid Snap"
LEGEND_UPPER_RIGHT = "upper right"

PLANTS = [
    ("TN19", "thuannam19_completed.gpkg", "tn19_ai1_preds.gpkg"),
    ("TNDL", "thuannamduclong_completed.gpkg", "tndl_ai1_preds.gpkg"),
    ("TT12", "thientan_completed.gpkg", "tt12_ai1_preds.gpkg"),
    ("BIM2", "BIM2_completed.gpkg", "bim2_ai1_preds.gpkg"),
]


def evaluate_plant_snapping(sgi: SpatialGridIndex, plant_code: str, gt_gpkg: Path, pred_gpkg: Path):
    gdf_gt = gpd.read_file(gt_gpkg, layer="modules")
    aoi_union = gpd.read_file(gt_gpkg, layer="aoi_boundary").union_all()
    gdf_pred = gpd.read_file(pred_gpkg, layer="ai1_predictions")

    # Chỉ lọc các hộp dự đoán AI 1 nằm bên trong ranh giới thiết kế aoi_boundary của nhà máy
    in_aoi_mask = gdf_pred.geometry.centroid.within(aoi_union).to_numpy()
    gdf_in = gdf_pred.loc[in_aoi_mask].reset_index(drop=True)

    pred_pts = np.column_stack([gdf_in["Tam_X"].to_numpy(dtype=np.float64), gdf_in["Tam_Y"].to_numpy(dtype=np.float64)])
    pred_scores = gdf_in["confidence"].to_numpy(dtype=np.float64)

    t0 = time.perf_counter()
    snap_res = sgi.snap_ortho_detections(
        plant_code=plant_code,
        pred_centers_utm=pred_pts,
        pred_scores=pred_scores,
        max_match_radius_m=0.85,
        apply_mass_spring=True,
        spring_weight=1.50,
        solver="cg",
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    # Đánh giá riêng trên các cụm bàn pin có chứa tấm vùng méo đường ghép (is_distorted_recovered == True)
    rec_gt = gdf_gt[gdf_gt["is_distorted_recovered"].astype(bool)]
    rec_strings = set(
        zip(
            rec_gt["layer"].astype(str).str.replace("thientan_master — ", "", regex=False).str.strip().str.lower(),
            rec_gt["String_ID"].astype(str).str.strip().str.lower(),
        )
    )

    gt_pts = np.column_stack([gdf_gt["Tam_X"].to_numpy(dtype=np.float64), gdf_gt["Tam_Y"].to_numpy(dtype=np.float64)])
    gt_tree = cKDTree(gt_pts)

    # Đo sai số định vị tâm (Centroid RMSE cm) tới nút lưới chuẩn GT trước -> sau Mass-Spring -> sau Topological Snapping
    raw_matched_pts = np.asarray([sm.raw_center_utm for sm in snap_res.snapped_modules], dtype=np.float64)
    ms_matched_pts = np.asarray([sm.mass_spring_center_utm for sm in snap_res.snapped_modules], dtype=np.float64)
    snap_matched_pts = np.asarray([sm.snapped_center_utm for sm in snap_res.snapped_modules], dtype=np.float64)

    d_raw, _ = gt_tree.query(raw_matched_pts, k=1)
    d_ms, _ = gt_tree.query(ms_matched_pts, k=1)
    d_snap, _ = gt_tree.query(snap_matched_pts, k=1)

    # Trích xuất chỉ số riêng cho các dãy bàn pin có đường ghép ảnh bị méo (Seamline Strings)
    pdata = sgi._get_plant(plant_code)
    dists_nn, nn_idxs = pdata.kdtree.query(pred_pts, k=1, distance_upper_bound=0.85)
    valid_m = np.isfinite(dists_nn) & (nn_idxs < len(pdata.module_lattice_idx))
    lat_ids = np.full(len(pred_pts), -1, dtype=np.int64)
    lat_ids[valid_m] = pdata.module_lattice_idx[nn_idxs[valid_m]]

    seam_w: List[int] = []
    seam_raw_m: List[Dict[str, float]] = []
    seam_ms_m: List[Dict[str, float]] = []
    seam_snap_m: List[Dict[str, float]] = []
    best_demo_cluster = None

    by_lat: Dict[int, List[int]] = {}
    for ii, lid in enumerate(lat_ids.tolist()):
        if lid >= 0:
            by_lat.setdefault(lid, []).append(ii)

    for lid, idx_list in by_lat.items():
        lat = pdata.lattices[lid]
        if (lat.block_code, lat.string_code) not in rec_strings or len(idx_list) < 12:
            continue
        p_arr = np.asarray(idx_list, dtype=np.int64)
        sub_pts = pred_pts[p_arr]
        sub_sc = pred_scores[p_arr]
        _, ms_pts, sn_pts, a_rows = snap_cluster_detections_to_lattice(
            lattice=lat,
            pred_indices=p_arr,
            pred_centers_utm=sub_pts,
            pred_scores=sub_sc,
            apply_mass_spring=True,
            spring_weight=1.50,
        )
        rm = compute_grid_quality_metrics(sub_pts, a_rows, lat.axis_u, lat.du, lat.dv)
        mm = compute_grid_quality_metrics(ms_pts, a_rows, lat.axis_u, lat.du, lat.dv)
        sm = compute_grid_quality_metrics(sn_pts, a_rows, lat.axis_u, lat.du, lat.dv)
        seam_w.append(len(sub_pts))
        seam_raw_m.append(rm)
        seam_ms_m.append(mm)
        seam_snap_m.append(sm)

        # Chọn cụm có biến dạng đường ghép rõ nét nhất (20..120 tấm) để vẽ hình minh họa trực quan trước-sau
        if 24 <= len(sub_pts) <= 120:
            score_demo = rm["collinearity_rms_cm"] + rm["pitch_u_rms_cm"]
            if best_demo_cluster is None or score_demo > best_demo_cluster[0]:
                best_demo_cluster = (score_demo, plant_code, lat, sub_pts, ms_pts, sn_pts, a_rows, rm, mm, sm)

    def _w_rms(mlist: List[Dict[str, float]], wlist: List[int], key: str) -> float:
        if not mlist:
            return 0.0
        w = np.asarray(wlist, dtype=np.float64)
        vals = np.asarray([d[key] for d in mlist], dtype=np.float64)
        return round(float(np.sqrt(np.sum(w * (vals ** 2)) / max(float(np.sum(w)), 1.0))), 3)

    gt_count = len(gdf_gt)
    exact_id_match_pct = round(100.0 * snap_res.num_known_gt_matched / max(gt_count, 1), 2)

    plant_row = {
        "plant_code": plant_code,
        "gt_v3_modules": gt_count,
        "ai1_aoi_detections": len(pred_pts),
        "snapped_unique_modules": snap_res.num_snapped_unique_nodes,
        "known_module_id_matched": snap_res.num_known_gt_matched,
        "module_id_coverage_pct": exact_id_match_pct,
        "new_gap_filled_candidates": snap_res.num_new_gap_candidates,
        "raw_collinearity_rms_cm": snap_res.raw_metrics["collinearity_rms_cm"],
        "ms_collinearity_rms_cm": snap_res.mass_spring_metrics["collinearity_rms_cm"],
        "snapped_collinearity_rms_cm": snap_res.snapped_metrics["collinearity_rms_cm"],
        "raw_pitch_u_std_cm": snap_res.raw_metrics["pitch_u_std_cm"],
        "ms_pitch_u_std_cm": snap_res.mass_spring_metrics["pitch_u_std_cm"],
        "snapped_pitch_u_std_cm": snap_res.snapped_metrics["pitch_u_std_cm"],
        "raw_pitch_v_std_cm": snap_res.raw_metrics["pitch_v_std_cm"],
        "ms_pitch_v_std_cm": snap_res.mass_spring_metrics["pitch_v_std_cm"],
        "snapped_pitch_v_std_cm": snap_res.snapped_metrics["pitch_v_std_cm"],
        "raw_centroid_rmse_to_gt_cm": round(float(np.sqrt(np.mean(d_raw ** 2)) * 100.0), 3),
        "ms_centroid_rmse_to_gt_cm": round(float(np.sqrt(np.mean(d_ms ** 2)) * 100.0), 3),
        "snapped_centroid_rmse_to_gt_cm": round(float(np.sqrt(np.mean(d_snap ** 2)) * 100.0), 3),
        "total_snap_time_ms": round(elapsed_ms, 2),
    }

    seam_row = {
        "plant_code": plant_code,
        "seamline_strings_evaluated": len(seam_w),
        "seamline_detections_evaluated": int(sum(seam_w)),
        "seam_raw_collinearity_rms_cm": _w_rms(seam_raw_m, seam_w, "collinearity_rms_cm"),
        "seam_ms_collinearity_rms_cm": _w_rms(seam_ms_m, seam_w, "collinearity_rms_cm"),
        "seam_snapped_collinearity_rms_cm": _w_rms(seam_snap_m, seam_w, "collinearity_rms_cm"),
        "seam_raw_pitch_u_rms_cm": _w_rms(seam_raw_m, seam_w, "pitch_u_rms_cm"),
        "seam_ms_pitch_u_rms_cm": _w_rms(seam_ms_m, seam_w, "pitch_u_rms_cm"),
        "seam_snapped_pitch_u_rms_cm": _w_rms(seam_snap_m, seam_w, "pitch_u_rms_cm"),
    }

    print(
        f"[{plant_code}] GT={gt_count:,} | Snapped={snap_res.num_snapped_unique_nodes:,} (Khớp ID={exact_id_match_pct:.2f}%) | "
        f"Collinearity RMS: {plant_row['raw_collinearity_rms_cm']:.2f} -> {plant_row['ms_collinearity_rms_cm']:.2f} -> {plant_row['snapped_collinearity_rms_cm']:.2f} cm | "
        f"Pitch-U Std: {plant_row['raw_pitch_u_std_cm']:.2f} -> {plant_row['ms_pitch_u_std_cm']:.2f} -> {plant_row['snapped_pitch_u_std_cm']:.2f} cm | "
        f"Time: {elapsed_ms:.1f} ms"
    )
    return plant_row, seam_row, best_demo_cluster


def plot_4plants_regularization(df_all: pd.DataFrame, df_seam: pd.DataFrame, out_path: Path):
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.2, 5.3), dpi=180)
    fig.suptitle(
        "Đầu việc 4.1: Hiệu quả Khử Biến dạng của Mạng Lò xo Mass-Spring & Nắn Lưới Tô-pô trên 4 Nhà máy",
        fontsize=12.2,
        fontweight="bold",
        y=0.98,
    )

    x = np.arange(len(df_all))
    w = 0.25
    labels = df_all["plant_code"].tolist()

    # Subplot 1: Collinearity RMS toàn nhà máy
    b1 = ax1.bar(x - w, df_all["raw_collinearity_rms_cm"], w, label="Trước nắn (AI 1 OBB thô)", color="#dc2626")
    b2 = ax1.bar(x, df_all["ms_collinearity_rms_cm"], w, label=LABEL_MASS_SPRING, color="#f59e0b")
    b3 = ax1.bar(x + w, df_all["snapped_collinearity_rms_cm"], w, label=LABEL_TOPO_SNAP, color="#16a34a")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontweight="bold")
    ax1.set_ylabel("Collinearity RMS (cm)")
    ax1.set_ylim(0, float(df_all["raw_collinearity_rms_cm"].max()) * 1.28)
    ax1.set_title("Độ thẳng hàng tâm tấm pin (Toàn nhà máy)", fontsize=10.5, fontweight="bold")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc=LEGEND_UPPER_RIGHT, fontsize=8)
    for bars, col in [(b1, "#991b1b"), (b2, "#92400e"), (b3, "#14532d")]:
        for rect in bars:
            v = rect.get_height()
            ax1.text(rect.get_x() + rect.get_width() / 2, v + 0.08, f"{v:.2f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=col)

    # Subplot 2: Độ đồng đều bước cột Pitch-U Std (cm) toàn nhà máy
    p1 = ax2.bar(x - w, df_all["raw_pitch_u_std_cm"], w, label="Trước nắn (AI 1 OBB thô)", color="#dc2626")
    p2 = ax2.bar(x, df_all["ms_pitch_u_std_cm"], w, label=LABEL_MASS_SPRING, color="#f59e0b")
    p3 = ax2.bar(x + w, df_all["snapped_pitch_u_std_cm"], w, label=LABEL_TOPO_SNAP, color="#16a34a")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontweight="bold")
    ax2.set_ylabel("Độ lệch chuẩn bước cột Δu Std (cm)")
    ax2.set_ylim(0, float(df_all["raw_pitch_u_std_cm"].max()) * 1.28)
    ax2.set_title("Độ đồng đều khoảng cách tấm pin dọc dãy (Δu)", fontsize=10.5, fontweight="bold")
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc=LEGEND_UPPER_RIGHT, fontsize=8)
    for bars, col in [(p1, "#991b1b"), (p2, "#92400e"), (p3, "#14532d")]:
        for rect in bars:
            v = rect.get_height()
            ax2.text(rect.get_x() + rect.get_width() / 2, v + 0.12, f"{v:.2f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=col)

    # Subplot 3: Collinearity RMS riêng trên các dãy có đường ghép ảnh bị méo (Seamline Strings)
    s1 = ax3.bar(x - w, df_seam["seam_raw_collinearity_rms_cm"], w, label="Vùng méo Seamline (Thô)", color="#ef4444")
    s2 = ax3.bar(x, df_seam["seam_ms_collinearity_rms_cm"], w, label=LABEL_MASS_SPRING, color="#0284c7")
    s3 = ax3.bar(x + w, df_seam["seam_snapped_collinearity_rms_cm"], w, label=LABEL_TOPO_SNAP, color="#16a34a")
    ax3.set_xticks(x)
    ax3.set_xticklabels(labels, fontweight="bold")
    ax3.set_ylabel("Collinearity RMS vùng méo (cm)")
    ax3.set_ylim(0, float(df_seam["seam_raw_collinearity_rms_cm"].max()) * 1.28)
    ax3.set_title("Riêng trên các String chứa vùng méo Seamline", fontsize=10.5, fontweight="bold")
    ax3.grid(axis="y", linestyle="--", alpha=0.35)
    ax3.legend(loc=LEGEND_UPPER_RIGHT, fontsize=8)
    for bars, col in [(s1, "#991b1b"), (s2, "#075985"), (s3, "#14532d")]:
        for rect in bars:
            v = rect.get_height()
            ax3.text(rect.get_x() + rect.get_width() / 2, v + 0.08, f"{v:.2f}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=col)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out_path)
    plt.close(fig)


def plot_seamline_before_after_demos(demos: List, out_path: Path):
    valid_demos = [d for d in demos if d is not None]
    if not valid_demos:
        return
    n = min(len(valid_demos), 2)
    valid_demos = sorted(valid_demos, key=lambda x: x[0], reverse=True)[:n]

    fig, axes = plt.subplots(n, 1, figsize=(13.8, 4.3 * n), dpi=180)
    if n == 1:
        axes = [axes]
    fig.suptitle(
        "Minh chứng Trực quan trên Hệ trục Nội tại PCA (u, v): Tâm AI 1 Thô -> Làm mịn Mass-Spring -> Nút Lưới Tô-pô",
        fontsize=11.8,
        fontweight="bold",
        y=0.99,
    )

    for ax, (_, pcode, lat, raw_pts, ms_pts, sn_pts, _arows, rm, mm, sm) in zip(axes, valid_demos):
        raw_uv = np.column_stack([(raw_pts - lat.origin_utm) @ lat.axis_u, (raw_pts - lat.origin_utm) @ lat.axis_v])
        ms_uv = np.column_stack([(ms_pts - lat.origin_utm) @ lat.axis_u, (ms_pts - lat.origin_utm) @ lat.axis_v])
        sn_uv = np.column_stack([(sn_pts - lat.origin_utm) @ lat.axis_u, (sn_pts - lat.origin_utm) @ lat.axis_v])

        for rv in lat.row_v_offsets.values():
            ax.axhline(rv, color="#94a3b8", linestyle="--", linewidth=0.9, alpha=0.6)

        for i in range(len(raw_uv)):
            ax.plot([raw_uv[i, 0], sn_uv[i, 0]], [raw_uv[i, 1], sn_uv[i, 1]], color="#cbd5e1", linewidth=0.8, zorder=1)

        ax.scatter(
            raw_uv[:, 0],
            raw_uv[:, 1],
            c="#dc2626",
            marker="x",
            s=36,
            linewidths=1.4,
            label=f"AI 1 OBB thô (Col-RMS={rm['collinearity_rms_cm']:.2f} cm, Δu-RMS={rm['pitch_u_rms_cm']:.2f} cm)",
            zorder=3,
        )
        ax.scatter(
            ms_uv[:, 0],
            ms_uv[:, 1],
            c="#f59e0b",
            marker="o",
            s=26,
            alpha=0.9,
            label=f"+ Mass-Spring CG (Col-RMS={mm['collinearity_rms_cm']:.2f} cm, Δu-RMS={mm['pitch_u_rms_cm']:.2f} cm)",
            zorder=4,
        )
        ax.scatter(
            sn_uv[:, 0],
            sn_uv[:, 1],
            facecolors="none",
            edgecolors="#16a34a",
            marker="s",
            s=52,
            linewidths=1.5,
            label=f"+ Topological Snap (Col-RMS={sm['collinearity_rms_cm']:.2f} cm, Δu-RMS={sm['pitch_u_rms_cm']:.2f} cm)",
            zorder=5,
        )
        ax.set_title(
            f"Trang trại {pcode} — Cụm {lat.block_code}/{lat.string_code} ({len(raw_uv)} tấm pin, du={lat.du:.3f}m, dv={lat.dv:.3f}m)",
            fontsize=10.2,
            fontweight="bold",
        )
        ax.set_xlabel("Tọa độ dọc dãy bàn pin u (m)")
        ax.set_ylabel("Tọa độ pháp tuyến v (m) [Phóng đại trục đứng để thấy rõ độ lệch cm]")
        ax.grid(True, linestyle=":", alpha=0.4)
        ax.legend(loc=LEGEND_UPPER_RIGHT, fontsize=8.3)

    plt.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(out_path)
    plt.close(fig)


def main():
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    MET_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 88)
    print("ĐẦU VIỆC 4.1: NẮN LƯỚI TÔ-PÔ KD-TREE & MẠNG LÒ XO ĐÀN HỒI TRÊN 4 TRANG TRẠI")
    print("=" * 88)

    sgi = SpatialGridIndex(str(GPKG_DIR))
    plant_rows = []
    seam_rows = []
    demos = []

    for code, gt_fn, pred_fn in PLANTS:
        gt_p = GPKG_DIR / gt_fn
        pred_p = PREDS_DIR / pred_fn
        if not gt_p.exists() or not pred_p.exists():
            print(f"[SKIP] Thiếu dữ liệu cho {code}: {gt_p} hoặc {pred_p}")
            continue
        p_row, s_row, demo = evaluate_plant_snapping(sgi, code, gt_p, pred_p)
        plant_rows.append(p_row)
        seam_rows.append(s_row)
        demos.append(demo)

    df_all = pd.DataFrame(plant_rows)
    df_seam = pd.DataFrame(seam_rows)

    csv_all = MET_DIR / "topological_snapping_4plants.csv"
    csv_seam = MET_DIR / "topological_snapping_distorted_seamline.csv"
    df_all.to_csv(csv_all, index=False)
    df_seam.to_csv(csv_seam, index=False)

    plot_4plants_regularization(df_all, df_seam, FIG_DIR / "collinearity_and_pitch_4plants.png")
    plot_seamline_before_after_demos(demos, FIG_DIR / "topological_snapping_seamline_before_after.png")

    print(f"\n[OK] Đã lưu bảng 4 nhà máy tại       : {csv_all}")
    print(f"[OK] Đã lưu bảng vùng méo Seamline  : {csv_seam}")


if __name__ == "__main__":
    main()
