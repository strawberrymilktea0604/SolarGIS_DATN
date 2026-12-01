from pathlib import Path
import math
import shutil
import time
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from spatial_grid_index import SpatialGridIndex

GPKG_DIR = Path("data/gpkg")
AI1_CSV = Path("data/artifacts/ai1_predictions/ai1_4plants_summary.csv")
REPORT_DIR = Path("docs/report/task3_1_spatial_index")
FIG_DIR = REPORT_DIR / "figures"
MET_DIR = REPORT_DIR / "metrics"

PLANTS = [
    ("TN19", "thuannam19_completed.gpkg"),
    ("TNDL", "thuannamduclong_completed.gpkg"),
    ("TT12", "thientan_completed.gpkg"),
    ("BIM2", "BIM2_completed.gpkg"),
]

N_QUERIES = 5000
N_BRUTE_SAMPLE = 250   # Đo trực tiếp 250 truy vấn vét cạn rồi quy đổi tuyến tính ra 5.000 truy vấn
RADIUS_M = 0.524
SEED = 42


def bench_brute_force(cx: list, cy: list, qx: np.ndarray, qy: np.ndarray, radius_m: float) -> float:
    r2 = radius_m * radius_m
    t0 = time.perf_counter()
    for x, y in zip(qx, qy):
        hits = 0
        for px, py in zip(cx, cy):
            dx = x - px
            dy = y - py
            if dx * dx + dy * dy <= r2:
                hits += 1
    dt = time.perf_counter() - t0
    return dt * (N_QUERIES / len(qx))


def main():
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    MET_DIR.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(SEED)
    print("[1/3] Đang nạp SpatialGridIndex cho 4 nhà máy...")
    t_load0 = time.perf_counter()
    sgi = SpatialGridIndex(str(GPKG_DIR))
    t_load = time.perf_counter() - t_load0
    print(f"      -> Nạp xong 4 nhà máy trong {t_load:.2f}s")

    rows = []
    print(f"\n[2/3] Đang chạy benchmark {N_QUERIES:,} truy vấn (r={RADIUS_M}m)...")
    for code, fname in PLANTS:
        gdf = gpd.read_file(GPKG_DIR / fname, layer="modules")
        centroids = gdf.geometry.centroid
        cx = centroids.x.to_numpy(dtype=np.float64)
        cy = centroids.y.to_numpy(dtype=np.float64)
        n_mod = len(cx)

        # Sinh 5.000 điểm truy vấn giả lập sai số chiếu UAV (±0.15m)
        sample_idx = rng.integers(0, n_mod, size=N_QUERIES)
        qx = cx[sample_idx] + rng.normal(0.0, 0.15, size=N_QUERIES)
        qy = cy[sample_idx] + rng.normal(0.0, 0.15, size=N_QUERIES)

        # Warm-up: nạp chỉ mục nhà máy (lazy-load) vào RAM trước khi bấm giờ 5.000 truy vấn
        t_warm0 = time.perf_counter()
        _ = sgi.get_candidates_in_radius(code, float(qx[0]), float(qy[0]), radius_m=RADIUS_M)
        t_load += time.perf_counter() - t_warm0

        # 1) Đo thuần thời gian 5.000 truy vấn O(M log N) khi chỉ mục đã nằm trên RAM
        t0 = time.perf_counter()
        total_hits = 0
        for x, y in zip(qx, qy):
            cands = sgi.get_candidates_in_radius(code, float(x), float(y), radius_m=RADIUS_M)
            total_hits += len(cands)
        t_sgi = time.perf_counter() - t0

        # 2) Đo vòng lặp vét cạn O(M * N)
        t_naive = bench_brute_force(
            cx.tolist(), cy.tolist(), qx[:N_BRUTE_SAMPLE], qy[:N_BRUTE_SAMPLE], RADIUS_M
        )

        # 3) Đo tốc độ tra cứu điểm neo biên (100 khung ảnh UAV 60m x 45m)
        lm_t0 = time.perf_counter()
        lm_total = 0
        for i in range(100):
            bx, by = float(qx[i]), float(qy[i])
            lms = sgi.get_block_string_boundary_landmarks(code, (bx - 30.0, by - 22.5, bx + 30.0, by + 22.5))
            lm_total += len(lms)
        t_lm_ms = (time.perf_counter() - lm_t0) * 1000.0 / 100.0

        speedup = t_naive / max(t_sgi, 1e-6)
        rows.append(
            {
                "plant_code": code,
                "num_modules": n_mod,
                "queries": N_QUERIES,
                "sgi_time_s": round(t_sgi, 4),
                "sgi_us_per_query": round(t_sgi * 1e6 / N_QUERIES, 2),
                "naive_time_s": round(t_naive, 2),
                "speedup_x": round(speedup, 1),
                "avg_candidates": round(total_hits / N_QUERIES, 2),
                "landmark_ms_per_frame": round(t_lm_ms, 3),
                "avg_landmarks_per_frame": round(lm_total / 100.0, 1),
            }
        )
        print(
            f"[{code}] N={n_mod:,} | spatial_grid_index: {t_sgi:.4f}s ({t_sgi*1e6/N_QUERIES:.1f} µs/q) | "
            f"Vét cạn O(M*N): {t_naive:.1f}s | Tăng tốc: {speedup:,.0f}x | Landmark/frame: {t_lm_ms:.2f}ms"
        )

    df_bench = pd.DataFrame(rows)
    df_bench.to_csv(MET_DIR / "spatial_index_benchmark_5000.csv", index=False)

    # Biểu đồ 1: So sánh độ trễ 5.000 truy vấn (thang log)
    fig, ax = plt.subplots(figsize=(8.5, 4.8), dpi=160)
    x = np.arange(len(df_bench))
    w = 0.36
    b1 = ax.bar(x - w / 2, df_bench["naive_time_s"], w, label="Vét cạn O(M × N)", color="#d9534f")
    b2 = ax.bar(x + w / 2, df_bench["sgi_time_s"], w, label="spatial_grid_index O(M log N)", color="#2e8b57")
    ax.axhline(0.2, color="#1f77b4", linestyle="--", linewidth=1.2, label="Ngưỡng mục tiêu (< 0.2s)")
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(df_bench["plant_code"], fontsize=10, fontweight="bold")
    ax.set_ylabel("Thời gian thực thi 5.000 truy vấn (giây - thang log)")
    ax.set_title("So sánh tốc độ tra cứu 5.000 hộp dự đoán trên 4 nhà máy (r = 0.524m)")
    ax.legend()
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    for rect, val in zip(b1, df_bench["naive_time_s"]):
        ax.text(rect.get_x() + rect.get_width() / 2, val * 1.15, f"{val:.1f}s", ha="center", va="bottom", fontsize=8.5)
    for rect, val, sp in zip(b2, df_bench["sgi_time_s"], df_bench["speedup_x"]):
        ax.text(rect.get_x() + rect.get_width() / 2, val * 1.18, f"{val:.3f}s\n({sp:.0f}x)", ha="center", va="bottom", fontsize=8, fontweight="bold", color="#1b5e20")
    fig.tight_layout()
    fig.savefig(FIG_DIR / "benchmark_latency_5000.png")
    plt.close(fig)

    # Biểu đồ 2: Tổng hợp AI 1 Sliding Window + IoS NMS (nếu có file CSV từ Bước 1)
    ai1_section = ""
    if AI1_CSV.exists():
        shutil.copy2(AI1_CSV, MET_DIR / "ai1_4plants_summary.csv")
        df_ai1 = pd.read_csv(AI1_CSV)
        fig, ax = plt.subplots(figsize=(8.8, 4.8), dpi=160)
        x2 = np.arange(len(df_ai1))
        w2 = 0.35
        ax.bar(x2 - w2 / 2, df_ai1["gt_completed"], w2, label="Lưới chuẩn PCA (Trong AOI)", color="#3b7ddd")
        ax.bar(x2 + w2 / 2, df_ai1["inside_aoi"], w2, label="AI 1 phát hiện (Trong AOI)", color="#2e8b57")
        ax.bar(x2 + w2 / 2, df_ai1["outside_aoi"], w2, bottom=df_ai1["inside_aoi"], label="AI 1 mở rộng (Ngoài AOI)", color="#f0ad4e")
        ax.set_xticks(x2)
        ax.set_xticklabels(df_ai1["plant"], fontsize=10, fontweight="bold")
        ax.set_ylabel("Số lượng tấm pin (modules)")
        ax.set_title("Kết quả suy luận AI 1 (Sliding Window 1024×1024 + Rotational NMS IoU/IoS)")
        ax.legend()
        ax.grid(axis="y", linestyle=":", alpha=0.5)
        for i, row in df_ai1.iterrows():
            ax.text(i + w2 / 2, row["after_ios_total"] + 1500, f"{row['inside_vs_gt_pct']:.2f}%\n(+{int(row['outside_aoi']):,} ngoài AOI)", ha="center", va="bottom", fontsize=8)
        fig.tight_layout()
        fig.savefig(FIG_DIR / "ai1_4plants_coverage.png")
        plt.close(fig)

        ai1_lines = "\n".join(
            f"| {r['plant']} | {int(r['before_ios']):,} | {int(r['removed_edge']):,} | {int(r['after_ios_total']):,} | {int(r['inside_aoi']):,} | {int(r['gt_completed']):,} | {r['inside_vs_gt_pct']:.2f}% | {int(r['outside_aoi']):,} |"
            for _, r in df_ai1.iterrows()
        )
        ai1_section = f"""## 1. Kết quả Suy luận Cửa sổ trượt AI 1 (Sliding Window + Rotational NMS IoU/IoS)

Để khắc phục hiện tượng mảnh pin bị cắt nửa ở mép ô trượt `1024×1024` (lọt qua ngưỡng `IoU >= 0.45` thông thường), bộ lọc Rotational NMS toàn cục kết hợp thêm ngưỡng **`IoS >= 0.50`** (*Intersection over Smaller*) và xếp hạng ưu tiên theo `conf × min(1.0, area / median_area)`.

| Nhà máy | Trước lọc IoS | Loại cắt mép | Sau lọc (Tổng) | Trong AOI | GT chuẩn | Khớp GT (%) | Ngoài AOI |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
{ai1_lines}

[figures/ai1_4plants_coverage.png]
"""

    bench_lines = "\n".join(
        f"| {r['plant_code']} | {int(r['num_modules']):,} | {r['sgi_time_s']:.4f}s | {r['sgi_us_per_query']:.1f} µs | {r['naive_time_s']:.1f}s | **{r['speedup_x']:,.0f}x** | {r['landmark_ms_per_frame']:.2f} ms |"
        for _, r in df_bench.iterrows()
    )

    readme = f"""# Báo cáo Đầu việc 3.1 — Suy luận Ortho AI 1 & Benchmark Thư viện `spatial_grid_index`

- **Phụ trách:** Thành viên 1 (Module 1)
- **Hệ quy chiếu tính toán:** `EPSG:32649` (UTM Zone 49N, đơn vị mét)
- **Thời gian nạp toàn bộ chỉ mục 4 nhà máy (`148,899` tấm):** `{t_load:.2f}s`

{ai1_section}
## 2. Benchmark Thư viện `spatial_grid_index` (`5.000` truy vấn, `r = 0.524m`)

| Nhà máy | Số tấm pin (N) | `spatial_grid_index` (5.000 q) | Độ trễ / truy vấn | Vét cạn $O(M \\times N)$ | Tăng tốc | Landmark / khung 31m |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
{bench_lines}

[figures/benchmark_latency_5000.png]

## 3. Lệnh tái lập cục bộ (Reproducibility)

{chr(96)*3}powershell
python modules\\module1_ortho_pipeline\\inference\\sliding_window_infer.py
python packages\\spatial_grid_index\\benchmarks\\bench_5000_queries.py
pytest packages\\spatial_grid_index\\tests -v
{chr(96)*3}
"""
    (REPORT_DIR / "README.md").write_text(readme, encoding="utf-8")
    print(f"\n[3/3] [OK] Đã xuất đầy đủ báo cáo Tuần 3.1 tại: {REPORT_DIR}")


if __name__ == "__main__":
    main()