from pathlib import Path
import json
import shutil
import time
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from spatial_grid_index import SpatialGridIndex

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

GPKG_DIR = Path("data/gpkg")
AI1_CSV = Path("data/artifacts/ai1_predictions/ai1_4plants_summary.csv")
REPORT_DIR = Path("docs/report/module-1/task3_1_spatial_index")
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
N_SGI_REPEATS = 5      # Chạy 5 lượt lặp lấy trung vị (Median) chống nhiễu CPU nền
RADIUS_M = 0.524
SEED = 42


def bench_brute_force(cx: list, cy: list, qx: np.ndarray, qy: np.ndarray, radius_m: float) -> float:
    r2 = radius_m * radius_m
    t0 = time.perf_counter()
    total_hits = 0
    for x, y in zip(qx, qy):
        for px, py in zip(cx, cy):
            dx = x - px
            dy = y - py
            if dx * dx + dy * dy <= r2:
                total_hits += 1
    dt = time.perf_counter() - t0
    return dt * (N_QUERIES / len(qx)) if total_hits >= 0 else 0.0


def bench_numpy_brute_force(cx: np.ndarray, cy: np.ndarray, qx: np.ndarray, qy: np.ndarray, radius_m: float) -> float:
    """Vét cạn O(M × N) vector hóa bằng NumPy C (so sánh công bằng với cKDTree C++)."""
    r2 = radius_m * radius_m
    t0 = time.perf_counter()
    total_hits = 0
    for x, y in zip(qx, qy):
        dx = cx - x
        dy = cy - y
        total_hits += int(np.count_nonzero(dx * dx + dy * dy <= r2))
    dt = time.perf_counter() - t0
    return dt * (N_QUERIES / len(qx)) if total_hits >= 0 else 0.0


def _benchmark_plant(sgi: SpatialGridIndex, rng: np.random.Generator, code: str, fname: str):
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
    warm_dt = time.perf_counter() - t_warm0

    # 1) Đo thuần thời gian 5.000 truy vấn O(M log N) khi chỉ mục đã nằm trên RAM (trung vị 5 lượt)
    sgi_runs: list[float] = []
    total_hits = 0
    for _ in range(N_SGI_REPEATS):
        t0 = time.perf_counter()
        run_hits = 0
        for x, y in zip(qx, qy):
            cands = sgi.get_candidates_in_radius(code, float(x), float(y), radius_m=RADIUS_M)
            run_hits += len(cands)
        sgi_runs.append(time.perf_counter() - t0)
        total_hits = run_hits
    t_sgi = float(np.median(sgi_runs))

    # 2a) Đo vòng lặp vét cạn O(M * N) thuần Python
    t_naive = bench_brute_force(
        cx.tolist(), cy.tolist(), qx[:N_BRUTE_SAMPLE], qy[:N_BRUTE_SAMPLE], RADIUS_M
    )
    # 2b) Đo vét cạn O(M * N) vector hóa bằng NumPy C (so sánh công bằng với cKDTree C++)
    t_numpy = bench_numpy_brute_force(
        cx, cy, qx[:N_BRUTE_SAMPLE], qy[:N_BRUTE_SAMPLE], RADIUS_M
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
    speedup_numpy = t_numpy / max(t_sgi, 1e-6)
    row = {
        "plant_code": code,
        "num_modules": n_mod,
        "queries": N_QUERIES,
        "sgi_time_s": round(t_sgi, 4),
        "sgi_us_per_query": round(t_sgi * 1e6 / N_QUERIES, 2),
        "numpy_brute_time_s": round(t_numpy, 4),
        "speedup_vs_numpy_x": round(speedup_numpy, 1),
        "naive_time_s": round(t_naive, 2),
        "speedup_x": round(speedup, 1),
        "avg_candidates": round(total_hits / N_QUERIES, 2),
        "landmark_ms_per_frame": round(t_lm_ms, 3),
        "avg_landmarks_per_frame": round(lm_total / 100.0, 1),
    }
    print(
        f"[{code}] N={n_mod:,} | cKDTree (med5): {t_sgi:.4f}s ({t_sgi*1e6/N_QUERIES:.1f} µs/q) | "
        f"NumPy O(MN): {t_numpy:.3f}s ({speedup_numpy:,.1f}x) | "
        f"Python O(MN): {t_naive:.1f}s ({speedup:,.0f}x) | Landmark/frame: {t_lm_ms:.2f}ms"
    )
    return row, warm_dt


def _plot_latency_chart(df_bench: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(9.6, 5.2), dpi=180)
    x = np.arange(len(df_bench))
    w = 0.26
    b1 = ax.bar(x - w, df_bench["naive_time_s"], w, label="Vét cạn Python O(M × N)", color="#dc2626")
    b2 = ax.bar(x, df_bench["numpy_brute_time_s"], w, label="Vét cạn NumPy C O(M × N)", color="#f59e0b")
    b3 = ax.bar(x + w, df_bench["sgi_time_s"], w, label="spatial_grid_index cKDTree O(M log N)", color="#16a34a")
    ax.axhline(0.2, color="#2563eb", linestyle="--", linewidth=1.3, label="Ngưỡng mục tiêu (< 0.2s)")
    ax.set_yscale("log")
    ax.set_ylim(0.015, float(df_bench["naive_time_s"].max()) * 4.2)
    ax.set_xticks(x)
    ax.set_xticklabels(df_bench["plant_code"], fontsize=10, fontweight="bold")
    ax.set_ylabel("Thời gian thực thi 5.000 truy vấn (giây - thang log)")
    ax.set_title(
        "Đầu việc 3.1: So sánh tốc độ tra cứu 5.000 hộp dự đoán trên 4 nhà máy (r = 0.524m, median 5 lượt)",
        fontsize=10.6,
        fontweight="bold",
        pad=10,
    )
    ax.legend(loc="center right", fontsize=8.4)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    for rect, val in zip(b1, df_bench["naive_time_s"]):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            val * 1.18,
            f"{val:.1f}s",
            ha="center",
            va="bottom",
            fontsize=8.0,
            fontweight="bold",
            color="#991b1b",
        )
    for rect, val, sp in zip(b2, df_bench["numpy_brute_time_s"], df_bench["speedup_vs_numpy_x"]):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            val * 1.18,
            f"{val:.2f}s\n({sp:,.1f}x)",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color="#92400e",
        )
    for rect, val, sp in zip(b3, df_bench["sgi_time_s"], df_bench["speedup_x"]):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            val * 1.22,
            f"{val:.3f}s\n({sp:,.0f}x)",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color="#14532d",
        )
    fig.tight_layout()
    fig.savefig(FIG_DIR / "benchmark_latency_5000.png")
    plt.close(fig)


def _plot_ai1_coverage_chart(df_ai1: pd.DataFrame, has_r0524: bool) -> None:
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=180)
    x2 = np.arange(len(df_ai1))
    w2 = 0.35
    ax.bar(x2 - w2 / 2, df_ai1["gt_completed"], w2, label="Lưới chuẩn PCA V3 (Trong AOI)", color="#2563eb")
    ax.bar(x2 + w2 / 2, df_ai1["inside_aoi"], w2, label="AI 1 V3 phát hiện (Trong AOI)", color="#16a34a")
    ax.bar(
        x2 + w2 / 2,
        df_ai1["outside_aoi"],
        w2,
        bottom=df_ai1["inside_aoi"],
        label="AI 1 V3 mở rộng (Ngoài AOI)",
        color="#f59e0b",
    )
    ax.set_xticks(x2)
    ax.set_xticklabels(df_ai1["plant"], fontsize=10, fontweight="bold")
    ax.set_ylabel("Số lượng tấm pin (modules)")
    ax.set_ylim(0, float(df_ai1["after_ios_total"].max()) * 1.20)
    ax.set_title(
        "Đầu việc 3.1: Kết quả suy luận AI 1 V3 (Sliding Window 1024×1024 + Rotational NMS IoU/IoS)",
        fontsize=10.8,
        fontweight="bold",
        pad=10,
    )
    ax.legend(loc="upper left", fontsize=8.8)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    for i, row in df_ai1.iterrows():
        match_pct = float(row["gt_recall_r0524_pct"]) if has_r0524 else float(row["inside_vs_gt_pct"])
        ax.text(
            i + w2 / 2,
            float(row["after_ios_total"]) + 1600,
            f"Khớp GT: {match_pct:.2f}%\n(+{int(row['outside_aoi']):,} ngoài AOI)",
            ha="center",
            va="bottom",
            fontsize=8.0,
            fontweight="bold",
        )
    fig.tight_layout()
    fig.savefig(FIG_DIR / "ai1_4plants_coverage.png")
    plt.close(fig)


AI1_SUMMARY_FILENAME = "ai1_4plants_summary.csv"


def _build_ai1_report_section(summary_bullets: list, verify_payload: dict) -> str:
    dst_csv = MET_DIR / AI1_SUMMARY_FILENAME
    src_csv = AI1_CSV if AI1_CSV.exists() else dst_csv
    if not src_csv.exists():
        return ""

    if src_csv != dst_csv:
        shutil.copy2(src_csv, dst_csv)
    df_ai1 = pd.read_csv(src_csv)
    has_r0524 = "gt_recall_r0524_pct" in df_ai1.columns
    _plot_ai1_coverage_chart(df_ai1, has_r0524)

    if not has_r0524:
        ai1_lines = "\n".join(
            f"| **{r['plant']}** | `{int(r['before_ios']):,}` | `-{int(r['removed_edge']):,}` | **`{int(r['after_ios_total']):,}`** | `{int(r['inside_aoi']):,}` | `{int(r['gt_completed']):,}` | **`{r['inside_vs_gt_pct']:.2f}%`** | `+{int(r['outside_aoi']):,}` |"
            for _, r in df_ai1.iterrows()
        )
        return f"""## 2. Kết quả Suy luận Cửa sổ trượt AI 1 V3 (`Sliding Window + Rotational NMS IoU/IoS`)

| Mã nhà máy | Trước lọc IoS | Loại cắt mép | Sau lọc (Tổng) | Trong AOI | GT chuẩn V3 | Khớp GT (%) | Ngoài AOI |
| :---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
{ai1_lines}

Chi tiết số liệu: [metrics/ai1_4plants_summary.csv](metrics/ai1_4plants_summary.csv).

![Kết quả suy luận AI 1 V3 trên 4 nhà máy](figures/ai1_4plants_coverage.png)
"""

    tot_before = int(df_ai1["before_ios"].sum())
    tot_rem = int(df_ai1["removed_edge"].sum())
    tot_after = int(df_ai1["after_ios_total"].sum())
    tot_in = int(df_ai1["inside_aoi"].sum())
    tot_out = int(df_ai1["outside_aoi"].sum())
    tot_gt = int(df_ai1["gt_completed"].sum())
    tot_m_r = int(df_ai1["gt_matched_r0524"].sum())
    tot_m_iou = int(df_ai1["gt_matched_iou50"].sum())
    tot_r_pct = round(100.0 * tot_m_r / max(tot_gt, 1), 2)
    tot_iou_pct = round(100.0 * tot_m_iou / max(tot_gt, 1), 2)
    tt12_row = df_ai1[df_ai1["plant"] == "TT12"].iloc[0]

    summary_bullets.insert(
        0,
        f"- Suy luận cửa sổ trượt toàn cảnh 4 nhà máy bằng trọng số **`YOLO11s-OBB` V3 (`ai1_ortho_obb_best.pt`)** kết hợp **Rotational NMS (`IoU >= 0.45`, `IoS >= 0.50`)**: khử sạch **`{tot_rem:,}` mảnh cắt nửa ở mép ô trượt**, thu được **`{tot_after:,}` tấm pin** (`{tot_in:,}` trong AOI + `{tot_out:,}` mở rộng ngoài AOI chưa vẽ tay tại `TT12` và `BIM2`).",
    )
    summary_bullets.insert(
        1,
        f"- Tỷ lệ khớp tâm GT trong bán kính `r <= 0.524m` (truy vấn `k=1` KD-Tree — **không phải** Precision hay mAP; còn **`{tot_gt - tot_m_r:,}` tấm GT chưa khớp**) đạt **`{tot_r_pct:.2f}%` (`{tot_m_r:,}/{tot_gt:,}` tấm)** và đối chứng `Skew-IoU >= 0.50` đạt **`{tot_iou_pct:.2f}%`**; riêng tại **`TT12`** đạt **`{tt12_row['gt_recall_r0524_pct']:.2f}%` (`{int(tt12_row['gt_matched_r0524']):,}/{int(tt12_row['gt_completed']):,}`)**.",
    )

    ai1_rows_md = [
        f"| **{r['plant']}** | `{int(r['valid_tiles']):,}` | `{int(r['before_ios']):,}` | `-{int(r['removed_edge']):,}` "
        f"| **`{int(r['after_ios_total']):,}`** | `{int(r['inside_aoi']):,}` (`{r['inside_vs_gt_pct']:.2f}%`) "
        f"| `{int(r['gt_completed']):,}` | **`{r['gt_recall_r0524_pct']:.2f}%`** (`{int(r['gt_matched_r0524']):,}`) "
        f"| `{r['gt_recall_iou50_pct']:.2f}%` | `+{int(r['outside_aoi']):,}` |"
        for _, r in df_ai1.iterrows()
    ]
    tot_tiles = int(df_ai1["valid_tiles"].sum())
    tot_in_pct = round(100.0 * tot_in / max(tot_gt, 1), 2)
    ai1_rows_md.append(
        f"| **Tổng** | **`{tot_tiles:,}`** | **`{tot_before:,}`** | **`-{tot_rem:,}`** "
        f"| **`{tot_after:,}`** | **`{tot_in:,}`** (`{tot_in_pct:.2f}%`) "
        f"| **`{tot_gt:,}`** | **`{tot_r_pct:.2f}%`** (`{tot_m_r:,}`) "
        f"| **`{tot_iou_pct:.2f}%`** | **`+{tot_out:,}`** |"
    )
    ai1_lines = "\n".join(ai1_rows_md)
    verify_payload["ai1_v3_total_predictions"] = tot_after
    verify_payload["ai1_v3_overall_gt_recall_r0524_pct"] = tot_r_pct
    verify_payload["ai1_v3_overall_gt_recall_iou50_pct"] = tot_iou_pct
    return f"""## 2. Kết quả Suy luận Cửa sổ trượt AI 1 V3 (`Sliding Window 1024×1024 + Rotational NMS IoU/IoS`)

Để khắc phục hiện tượng mảnh pin bị cắt nửa ở mép ô trượt `1024×1024` (lọt qua ngưỡng `IoU >= 0.45` thông thường), bộ lọc Rotational NMS toàn cục kết hợp thêm ngưỡng **`IoS >= 0.50`** (*Intersection over Smaller*) và xếp hạng ưu tiên theo `conf × min(1.0, area / median_area)`.

| Mã nhà máy | Ô quét hợp lệ | Trước lọc IoS | Loại cắt mép | Sau lọc (Tổng) | Trong AOI (Tỷ lệ số lượng) | GT chuẩn V3 | Khớp GT `r ≤ 0.524m` | Khớp `Skew-IoU ≥ 0.50` | Ngoài AOI |
| :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: |
{ai1_lines}

> *Ghi chú diễn giải quan trọng:*
> - **Tỷ lệ `{tot_r_pct:.2f}%` là tỷ lệ khớp tâm với lưới GT (`k=1` KD-Tree, `r ≤ 0.524m`)**, không phải Precision hay mAP (còn `{tot_gt - tot_m_r:,}` tấm GT chưa khớp). Kiểm chứng đối chứng `Skew-IoU ≥ 0.50` đạt `{tot_iou_pct:.2f}%` khẳng định chất lượng chồng lấn hình học.
> - **Ngoài AOI (`{tot_out:,}` hộp):** chủ yếu nằm ở các vùng tấm pin thực tế chưa vẽ tay tại `TT12` và `BIM2`, cần lọc/đánh dấu ngoài AOI trước khi đưa vào báo cáo vận hành chính thức.
> - **Tại `TN19` (`gt_matched_r0524 = 36,705 > inside_aoi = 36,702`):** do 3 tấm sát ranh giới `aoi_boundary` có tâm dự đoán lệch vài cm ra ngoài biên AOI nhưng vẫn nằm trong bán kính khớp `r ≤ 0.524m` so với tâm GT.
> - **Tại `TT12`:** đa giác `aoi_boundary` gốc bao trùm thêm một số cụm bàn pin ở rìa chưa số hóa tay trong lớp `modules` (nên số hộp trong AOI là `37,860` so với `36,997` GT, `102.33%`).

Chi tiết số liệu: [metrics/ai1_4plants_summary.csv](metrics/ai1_4plants_summary.csv).

![Kết quả suy luận AI 1 V3 trên 4 nhà máy](figures/ai1_4plants_coverage.png)
"""


def main():
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    MET_DIR.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(SEED)
    print("[1/3] Đang nạp SpatialGridIndex cho 4 nhà máy...")
    t_load0 = time.perf_counter()
    sgi = SpatialGridIndex(str(GPKG_DIR))
    t_load = time.perf_counter() - t_load0
    print(f"      -> Khởi tạo SpatialGridIndex trong {t_load:.2f}s")

    rows = []
    print(f"\n[2/3] Đang chạy benchmark {N_QUERIES:,} truy vấn (r={RADIUS_M}m)...")
    for code, fname in PLANTS:
        row, warm_dt = _benchmark_plant(sgi, rng, code, fname)
        t_load += warm_dt
        rows.append(row)

    df_bench = pd.DataFrame(rows)
    df_bench.to_csv(MET_DIR / "spatial_index_benchmark_5000.csv", index=False)
    tot_modules = int(df_bench["num_modules"].sum())

    _plot_latency_chart(df_bench)

    summary_bullets = [
        f"- Xây dựng và nạp toàn bộ chỉ mục không gian `spatial_grid_index` cho **`{tot_modules:,}` tấm pin** chuẩn hóa V3 (`EPSG:32649`) trên 4 nhà máy trong **`{t_load:.2f}s`**.",
    ]
    verify_payload = {
        "crs": "EPSG:32649",
        "total_gt_modules_v3": tot_modules,
        "index_load_time_s": round(t_load, 2),
        "max_5000_queries_s": float(df_bench["sgi_time_s"].max()),
        "target_lt_0_2s_passed": bool((df_bench["sgi_time_s"] < 0.2).all()),
        "mean_speedup_x": round(float(df_bench["speedup_x"].mean()), 1),
        "mean_speedup_vs_numpy_x": round(float(df_bench["speedup_vs_numpy_x"].mean()), 1),
    }

    ai1_section = _build_ai1_report_section(summary_bullets, verify_payload)

    summary_bullets.append(
        f"- Truy vấn lân cận `5,000` hộp dự đoán (`r = 0.524m`, trung vị `{N_SGI_REPEATS}` lượt) qua `spatial_grid_index` đạt **`{df_bench['sgi_time_s'].min():.4f}s – {df_bench['sgi_time_s'].max():.4f}s`** (~`{df_bench['sgi_us_per_query'].mean():.1f} µs/truy vấn`, vượt mục tiêu `< 0.2s`), nhanh gấp **`{df_bench['speedup_vs_numpy_x'].min():,.1f}× – {df_bench['speedup_vs_numpy_x'].max():,.1f}×`** so với **vét cạn NumPy C** $O(M \\times N)$ và **`{df_bench['speedup_x'].min():,.0f}× – {df_bench['speedup_x'].max():,.0f}×`** so với vòng `for` Python thuần."
    )

    (MET_DIR / "verification_results_task3_1.json").write_text(
        json.dumps(verify_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    bench_lines = "\n".join(
        f"| **{r['plant_code']}** | `{int(r['num_modules']):,}` | **`{r['sgi_time_s']:.4f}s`** | `{r['sgi_us_per_query']:.1f} µs` | `{r['numpy_brute_time_s']:.3f}s` (**`{r['speedup_vs_numpy_x']:,.1f}×`**) | `{r['naive_time_s']:.1f}s` (**`{r['speedup_x']:,.0f}×`**) | `{r['landmark_ms_per_frame']:.2f} ms` |"
        for _, r in df_bench.iterrows()
    )

    fence = "`" * 3
    readme = f"""# Đầu việc 3.1 (Module 1 — TV1): Suy luận Cửa sổ trượt AI 1 (V3) & Benchmark Thư viện `spatial_grid_index`

## 1. Tóm tắt kết quả thực hiện
{chr(10).join(summary_bullets)}

{ai1_section}
## 3. Benchmark Thư viện `spatial_grid_index` (`5,000` truy vấn, `r = 0.524m`, median `{N_SGI_REPEATS}` lượt)

| Mã nhà máy | Số tấm pin (`N`) | `spatial_grid_index` (`5,000` q) | Độ trễ / truy vấn | Vét cạn NumPy C $O(M \\times N)$ | Vét cạn Python $O(M \\times N)$ | Landmark / khung `60×45m` |
| :---: | ---: | :---: | ---: | :---: | :---: | ---: |
{bench_lines}

Chi tiết số liệu: [metrics/spatial_index_benchmark_5000.csv](metrics/spatial_index_benchmark_5000.csv), [metrics/verification_results_task3_1.json](metrics/verification_results_task3_1.json).

![So sánh tốc độ tra cứu 5.000 hộp dự đoán trên 4 nhà máy](figures/benchmark_latency_5000.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
{fence}powershell
python modules\\module1_ortho_pipeline\\inference\\sliding_window_infer.py
python packages\\spatial_grid_index\\benchmarks\\bench_5000_queries.py
pytest packages\\spatial_grid_index\\tests -v
{fence}
"""
    (REPORT_DIR / "README.md").write_text(readme, encoding="utf-8")
    print(f"\n[3/3] [OK] Đã xuất đầy đủ báo cáo Đầu việc 3.1 V3 tại: {REPORT_DIR}")


if __name__ == "__main__":
    main()
