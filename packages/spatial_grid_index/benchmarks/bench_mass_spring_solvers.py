from pathlib import Path
import time
from typing import Dict, List

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from spatial_grid_index import (
    build_topological_neighbor_graph,
    solve_mass_spring_system,
)

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

REPORT_DIR = Path("docs/report/module-1/task4_1_topological_snapping_mass_spring")
FIG_DIR = REPORT_DIR / "figures"
MET_DIR = REPORT_DIR / "metrics"
GPKG_DIR = Path("data/gpkg")

# Các mốc kích thước đám mây tấm pin M:
# - Từ 250..5000: chạy đủ cả 3 bộ giải (Sparse CG, Sparse L-BFGS, Dense np.linalg.solve O(M^3))
# - Từ 10000, 36739 (toàn trạm TN19), 50825 (toàn trạm TNDL): chỉ chạy Sparse CG & L-BFGS (vì Dense tốn 0.8 -> 20.7 GB RAM)
SIZES_WITH_DENSE = [250, 500, 1000, 2000, 3000, 5000]
SIZES_SPARSE_ONLY = [10000, 36739, 50825]


def generate_realistic_panel_cloud(m_nodes: int, seed: int = 42):
    """Sinh đám mây bàn pin 4 hàng x C cột tại tọa độ thực UTM EPSG:32649 Ninh Thuận kèm nhiễu đường ghép."""
    rng = np.random.default_rng(seed)
    n_rows = 4
    n_cols = int(np.ceil(m_nodes / n_rows))
    theta = np.deg2rad(-0.47)
    u = np.array([np.cos(theta), np.sin(theta)], dtype=np.float64)
    v = np.array([-u[1], u[0]], dtype=np.float64)
    du, dv = 1.049, 2.050
    origin = np.array([265429.24, 1263838.17], dtype=np.float64)

    rr, cc = np.meshgrid(np.arange(n_rows), np.arange(n_cols), indexing="ij")
    rr = rr.ravel()[:m_nodes]
    cc = cc.ravel()[:m_nodes]

    pts = origin[None, :] + np.outer(cc * du, u) + np.outer(rr * dv, v)
    pts += rng.normal(0.0, 0.065, size=pts.shape)
    # Thêm dải biến dạng cục bộ đường ghép mảnh seamline
    seam = (cc % 40 >= 18) & (cc % 40 <= 22)
    pts[seam] += 0.11 * v - 0.08 * u

    edges = build_topological_neighbor_graph(pts, axis_u=u, du=du, dv=dv)
    return pts, edges, u, du, dv


def load_real_plant_cloud(gpkg_name: str, du: float, dv: float, seed: int = 42):
    """Nạp trực tiếp tọa độ tâm thực tế của toàn bộ nhà máy từ .gpkg V3 và thêm nhiễu dự đoán Ortho (±6.5 cm)."""
    rng = np.random.default_rng(seed)
    gdf = gpd.read_file(GPKG_DIR / gpkg_name, layer="modules")
    pts = np.column_stack([gdf["Tam_X"].to_numpy(dtype=np.float64), gdf["Tam_Y"].to_numpy(dtype=np.float64)])
    pts_noisy = pts + rng.normal(0.0, 0.065, size=pts.shape)
    theta = np.deg2rad(-0.45)
    u = np.array([np.cos(theta), np.sin(theta)], dtype=np.float64)
    edges = build_topological_neighbor_graph(pts_noisy, axis_u=u, du=du, dv=dv)
    return pts_noisy, edges, u, du, dv


def main():
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    MET_DIR.mkdir(parents=True, exist_ok=True)

    rows: List[Dict] = []
    all_sizes = SIZES_WITH_DENSE + SIZES_SPARSE_ONLY

    print("=" * 88)
    print("BENCHMARK MẠNG LÒ XO ĐÀN HỒI (MASS-SPRING): SPARSE CG O(I*M) vs L-BFGS vs DENSE O(M^3)")
    print("=" * 88)

    for m in all_sizes:
        if m == 36739 and (GPKG_DIR / "thuannam19_completed.gpkg").exists():
            pts, edges, u, du, dv = load_real_plant_cloud("thuannam19_completed.gpkg", 1.904, 0.960)
            tag = "TN19_Full_Plant"
        elif m == 50825 and (GPKG_DIR / "thuannamduclong_completed.gpkg").exists():
            pts, edges, u, du, dv = load_real_plant_cloud("thuannamduclong_completed.gpkg", 1.049, 2.050)
            tag = "TNDL_Full_Plant"
        else:
            pts, edges, u, du, dv = generate_realistic_panel_cloud(m)
            tag = f"Strip_Cloud_{m}"

        # Warm-up ngắn ở mốc đầu tiên
        if m == all_sizes[0]:
            _ = solve_mass_spring_system(pts, edges, du, dv, axis_u=u, solver="cg")
            _ = solve_mass_spring_system(pts, edges, du, dv, axis_u=u, solver="dense")

        # 1. Đo Sparse CG (lấy trung vị 5 lần chạy để ổn định micro-benchmark)
        cg_times = []
        cg_stats = None
        for _ in range(5):
            st = solve_mass_spring_system(pts, edges, du, dv, axis_u=u, solver="cg")
            cg_times.append(st.solve_time_ms)
            cg_stats = st
        cg_ms = float(np.median(cg_times))
        cg_total_ms = cg_ms + float(cg_stats.assembly_time_ms)
        cg_mem_mb = cg_stats.matrix_memory_bytes / (1024 ** 2)

        # 2. Đo Sparse L-BFGS-B (trung vị 3 lần chạy)
        lbfgs_times = []
        lbfgs_stats = None
        for _ in range(3):
            st_l = solve_mass_spring_system(pts, edges, du, dv, axis_u=u, solver="lbfgs")
            lbfgs_times.append(st_l.solve_time_ms)
            lbfgs_stats = st_l
        lbfgs_ms = float(np.median(lbfgs_times))

        # 3. Đo Dense np.linalg.solve O(M^3) nếu M <= 5000
        dense_ms = None
        dense_mem_mb = (m * m * 8) / (1024 ** 2)
        max_diff_cg_vs_dense_m = None
        speedup_vs_dense = None

        if m in SIZES_WITH_DENSE:
            n_rep = 3 if m <= 2000 else 1
            d_times = []
            dense_stats = None
            for _ in range(n_rep):
                st_d = solve_mass_spring_system(pts, edges, du, dv, axis_u=u, solver="dense")
                d_times.append(st_d.solve_time_ms)
                dense_stats = st_d
            dense_ms = float(np.median(d_times))
            dense_mem_mb = dense_stats.matrix_memory_bytes / (1024 ** 2)
            max_diff_cg_vs_dense_m = float(
                np.max(np.abs(cg_stats.refined_points_utm - dense_stats.refined_points_utm))
            )
            speedup_vs_dense = dense_ms / max(cg_ms, 1e-6)

        mem_saving_x = dense_mem_mb / max(cg_mem_mb, 1e-9)

        rows.append({
            "scenario": tag,
            "num_modules_M": m,
            "num_edges_E": cg_stats.num_edges,
            "assembly_csr_ms": round(cg_stats.assembly_time_ms, 3),
            "sparse_cg_solve_ms": round(cg_ms, 3),
            "sparse_cg_total_ms": round(cg_total_ms, 3),
            "sparse_cg_iters": max(cg_stats.iterations_x, cg_stats.iterations_y),
            "sparse_lbfgs_solve_ms": round(lbfgs_ms, 3),
            "sparse_lbfgs_iters": max(lbfgs_stats.iterations_x, lbfgs_stats.iterations_y),
            "dense_solve_ms": round(dense_ms, 3) if dense_ms is not None else np.nan,
            "speedup_cg_vs_dense_x": round(speedup_vs_dense, 2) if speedup_vs_dense is not None else np.nan,
            "sparse_csr_mem_mb": round(cg_mem_mb, 4),
            "dense_matrix_mem_mb": round(dense_mem_mb, 2),
            "memory_reduction_x": round(mem_saving_x, 1),
            "max_error_cg_vs_dense_m": max_diff_cg_vs_dense_m if max_diff_cg_vs_dense_m is not None else np.nan,
        })

        d_str = f"{dense_ms:.2f} ms ({speedup_vs_dense:.1f}x)" if dense_ms is not None else f"OOM/Skip ({dense_mem_mb:,.0f} MB RAM)"
        err_str = f"{max_diff_cg_vs_dense_m:.2e} m" if max_diff_cg_vs_dense_m is not None else "—"
        print(
            f"[{tag:16s}] M={m:6,d} | E={cg_stats.num_edges:6,d} | "
            f"Sparse CG: {cg_ms:6.2f} ms ({max(cg_stats.iterations_x, cg_stats.iterations_y):2d} it, {cg_mem_mb:.3f} MB) | "
            f"L-BFGS: {lbfgs_ms:6.2f} ms | Dense O(M^3): {d_str} | Err: {err_str}"
        )

    df = pd.DataFrame(rows)
    out_csv = MET_DIR / "mass_spring_solver_benchmark.csv"
    df.to_csv(out_csv, index=False)

    # Vẽ biểu đồ đối chứng độ phức tạp thời gian O(I*M) vs O(M^3) và bộ nhớ O(M) vs O(M^2)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 5.4), dpi=180)
    fig.suptitle(
        "Đầu việc 4.1: Đối chứng Độ phức tạp Giải thuật Mạng Lò xo Mass-Spring — Sparse CG O(I·M) vs Dense O(M³)",
        fontsize=12.0,
        fontweight="bold",
        y=0.98,
    )

    df_d = df.dropna(subset=["dense_solve_ms"])
    ax1.plot(
        df_d["num_modules_M"],
        df_d["dense_solve_ms"],
        "o-",
        color="#dc2626",
        linewidth=2.2,
        markersize=7,
        label="Dense np.linalg.solve — O(M³)",
    )
    ax1.plot(
        df["num_modules_M"],
        df["sparse_lbfgs_solve_ms"],
        "s--",
        color="#f59e0b",
        linewidth=1.9,
        markersize=6,
        label="Sparse L-BFGS-B — O(I·M)",
    )
    ax1.plot(
        df["num_modules_M"],
        df["sparse_cg_solve_ms"],
        "^-",
        color="#16a34a",
        linewidth=2.4,
        markersize=7,
        label="Sparse Conjugate Gradient (Đề xuất) — O(I·M)",
    )
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Số lượng tấm pin trong hệ phương trình M (log scale)", fontweight="bold")
    ax1.set_ylabel("Thời gian giải hệ phương trình (ms — log scale)", fontweight="bold")
    ax1.set_title("Thời gian thực thi: Tuyến tính O(I·M) vs Bậc ba O(M³)", fontsize=10.5, fontweight="bold")
    ax1.grid(True, which="both", linestyle="--", alpha=0.35)
    ax1.legend(loc="upper left", fontsize=8.5)

    for _, r in df_d.iloc[[-2, -1]].iterrows():
        ax1.annotate(
            f"M={int(r['num_modules_M']):,}\nDense: {r['dense_solve_ms']:.0f}ms\n({r['speedup_cg_vs_dense_x']:.0f}× chậm hơn)",
            xy=(r["num_modules_M"], r["dense_solve_ms"]),
            xytext=(r["num_modules_M"] * 0.45, r["dense_solve_ms"] * 1.35),
            fontsize=7.8,
            fontweight="bold",
            color="#991b1b",
            arrowprops=dict(arrowstyle="->", color="#dc2626", lw=1.0),
        )
    last_r = df.iloc[-1]
    ax1.annotate(
        f"Toàn trạm TNDL\nM={int(last_r['num_modules_M']):,}\nCG: {last_r['sparse_cg_solve_ms']:.1f}ms",
        xy=(last_r["num_modules_M"], last_r["sparse_cg_solve_ms"]),
        xytext=(last_r["num_modules_M"] * 0.28, last_r["sparse_cg_solve_ms"] * 3.8),
        fontsize=8.0,
        fontweight="bold",
        color="#14532d",
        arrowprops=dict(arrowstyle="->", color="#16a34a", lw=1.1),
    )

    # Subplot 2: Dung lượng RAM ma trận O(M) vs O(M^2)
    ax2.plot(
        df["num_modules_M"],
        df["dense_matrix_mem_mb"],
        "o-",
        color="#dc2626",
        linewidth=2.2,
        markersize=7,
        label="Ma trận đặc Dense (M × M float64) — O(M²)",
    )
    ax2.plot(
        df["num_modules_M"],
        df["sparse_csr_mem_mb"],
        "^-",
        color="#2563eb",
        linewidth=2.4,
        markersize=7,
        label="Ma trận thưa CSR (Bậc lân cận ≤ 4) — O(M)",
    )
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlabel("Số lượng tấm pin M (log scale)", fontweight="bold")
    ax2.set_ylabel("Bộ nhớ lưu trữ ma trận hệ số A (MB — log scale)", fontweight="bold")
    ax2.set_title("Chi phí Bộ nhớ RAM: Tuyến tính O(M) vs Bậc hai O(M²)", fontsize=10.5, fontweight="bold")
    ax2.grid(True, which="both", linestyle="--", alpha=0.35)
    ax2.legend(loc="upper left", fontsize=8.5)
    ax2.annotate(
        f"M={int(last_r['num_modules_M']):,}\nDense: {last_r['dense_matrix_mem_mb']:,.0f} MB (~20.2 GB!)\nCSR: {last_r['sparse_csr_mem_mb']:.2f} MB (-{last_r['memory_reduction_x']:,.0f}×)",
        xy=(last_r["num_modules_M"], last_r["dense_matrix_mem_mb"]),
        xytext=(last_r["num_modules_M"] * 0.12, last_r["dense_matrix_mem_mb"] * 0.18),
        fontsize=8.0,
        fontweight="bold",
        color="#991b1b",
        arrowprops=dict(arrowstyle="->", color="#dc2626", lw=1.1),
    )

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    out_fig = FIG_DIR / "mass_spring_cg_vs_dense_benchmark.png"
    fig.savefig(out_fig)
    plt.close(fig)
    print(f"\n[OK] Đã lưu CSV benchmark tại: {out_csv}")
    print(f"[OK] Đã lưu biểu đồ tại     : {out_fig}")


if __name__ == "__main__":
    main()
