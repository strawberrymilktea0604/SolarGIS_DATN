import json
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image

plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

SUBSET_DIR = Path("data/artifacts/runs_ai1_subset30_v3")
FULL_DIR = Path("data/artifacts/runs_ai1_full_v3_fair")
WEIGHTS_BEST = Path("data/artifacts/ai1_ortho_obb_best.pt")

REPORT_DIR = Path("docs/report/module-1/task2_1_ai1_ortho_obb")
FIG_DIR = REPORT_DIR / "figures"
MET_DIR = REPORT_DIR / "metrics"
LEGEND_LOWER_RIGHT = "lower right"


def plot_subset30_summary(df: pd.DataFrame, out_path: Path) -> None:
    short_labels = {
        "yolo11s_hbb": "YOLO11s-HBB\n(Pretrained)",
        "rtdetr_l": "RT-DETR-L\n(300 queries)",
        "faster_rcnn": "Faster R-CNN\n(R50-FPN)",
        "yolo11s_obb_scratch": "YOLO11s-OBB\n(Scratch 300ep)",
        "yolo11s_obb_pretrained": "YOLO11s-OBB\n(Pretrain 100ep)",
    }
    labels = [short_labels.get(k, m) for k, m in zip(df["model_key"], df["model_name"])]
    x = np.arange(len(df))

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.5, 5.4), dpi=180)
    fig.suptitle(
        "Đầu việc 2.1: Khảo sát 4 Họ Kiến trúc & Đối chứng Khởi tạo trên Stratified Subset 30% V3 (NVIDIA L4, 1024×1024)",
        fontsize=12.5,
        fontweight="bold",
        y=0.98,
    )

    # Subplot 1: Accuracy & Seamline Recall
    w = 0.25
    ax1.bar(x - w, df["val_map50_pct"], w, label="Val mAP@50 (%)", color="#2563eb")
    b_seam = ax1.bar(
        x,
        df["val_recall_distorted_seamline_pct"],
        w,
        label="Recall méo thật Val (meta=1)",
        color="#dc2626",
    )
    ax1.bar(
        x + w,
        df["val_distorted_sim_skew_iou50_recall_pct"],
        w,
        label="Recall val_distorted (Skew-IoU)",
        color="#16a34a",
    )
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.2, fontweight="bold")
    ax1.set_ylabel("Phần trăm (%)")
    ax1.set_ylim(0, 115)
    ax1.set_title("Độ chính xác toàn cục & Kháng méo đường ghép", fontsize=10.5, fontweight="bold", pad=10)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc=LEGEND_LOWER_RIGHT, fontsize=8)
    for rect in b_seam:
        v = rect.get_height()
        ax1.text(
            rect.get_x() + rect.get_width() / 2,
            v + 1.2,
            f"{v:.1f}%",
            ha="center",
            va="bottom",
            fontsize=7.6,
            fontweight="bold",
            color="#991b1b",
        )

    # Subplot 2: Latency breakdown (batch=1)
    w2 = 0.52
    pre = df["preprocess_ms_b1"].to_numpy()
    inf = df["inference_ms_b1"].to_numpy()
    post = df["postprocess_ms_b1"].to_numpy()
    tot = df["e2e_ms_b1"].to_numpy()
    ax2.bar(x, pre, w2, label="Preprocess (ms)", color="#94a3b8")
    ax2.bar(x, inf, w2, bottom=pre, label="Inference (ms)", color="#0284c7")
    ax2.bar(x, post, w2, bottom=pre + inf, label="Postprocess / NMS (ms)", color="#f59e0b")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.2, fontweight="bold")
    ax2.set_ylabel("Độ trễ ở batch=1 (ms/ảnh)")
    ax2.set_ylim(0, float((pre + inf + post).max()) * 1.24)
    ax2.set_title("Phân rã độ trễ batch=1 trên NVIDIA L4", fontsize=10.5, fontweight="bold", pad=10)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc="upper right", fontsize=8)
    for i in range(len(df)):
        top_y = float(pre[i] + inf[i] + post[i])
        ax2.text(
            x[i],
            top_y + 1.2,
            f"Inf: {inf[i]:.1f}ms\nE2E: {tot[i]:.1f}ms",
            ha="center",
            va="bottom",
            fontsize=7.6,
            fontweight="bold",
        )

    # Subplot 3: Hardware cost (Peak Train VRAM & GFLOPs@1024)
    w3 = 0.34
    ax3_r = ax3.twinx()
    ax3.bar(x - w3 / 2, df["peak_train_vram_gb"], w3, label="Peak Train VRAM (GB)", color="#7c3aed")
    b_flops = ax3_r.bar(x + w3 / 2, df["gflops_1024"], w3, label="GFLOPs@1024", color="#ea580c")
    ax3.set_xticks(x)
    ax3.set_xticklabels(labels, fontsize=8.2, fontweight="bold")
    ax3.set_ylabel("Peak Train VRAM (GB)", color="#6d28d9", fontweight="bold")
    ax3_r.set_ylabel("GFLOPs @ 1024×1024", color="#c2410c", fontweight="bold")
    ax3.set_ylim(0, float(df["peak_train_vram_gb"].max()) * 1.25)
    ax3_r.set_ylim(0, float(df["gflops_1024"].max()) * 1.25)
    ax3.set_title("Chi phí Phần cứng (VRAM & GFLOPs@1024)", fontsize=10.5, fontweight="bold", pad=10)
    ax3.grid(axis="y", linestyle="--", alpha=0.35)
    lines1, labels1 = ax3.get_legend_handles_labels()
    lines2, labels2 = ax3_r.get_legend_handles_labels()
    ax3.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=8)
    for rect in b_flops:
        v = rect.get_height()
        ax3_r.text(
            rect.get_x() + rect.get_width() / 2,
            v + 4.0,
            f"{v:.1f}",
            ha="center",
            va="bottom",
            fontsize=7.5,
            fontweight="bold",
            color="#9a3412",
        )

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out_path)
    plt.close(fig)


def plot_full_comparison_summary(df: pd.DataFrame, out_path: Path) -> None:
    short_labels = {
        "yolov8s_obb_full": "YOLOv8s-OBB\n(Full V3)",
        "yolo11s_obb_full": "YOLO11s-OBB\n(Full V3 — Đề xuất)",
        "yolo11s_obb_no_seamaug": "YOLO11s-OBB\n(No-SeamAug)",
    }
    labels = [short_labels.get(k, k) for k in df["exp_key"]]
    x = np.arange(len(df))

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(16.5, 5.2), dpi=180)
    fig.suptitle(
        "Đầu việc 2.1: Đối sánh Công bằng YOLOv8s-OBB vs YOLO11s-OBB & Ablation SeamAug trên Full Dataset V3",
        fontsize=12.2,
        fontweight="bold",
        y=0.98,
    )

    # Subplot 1: Test mAP@50, Real Seamline Recall (meta/test), Val_distorted Seamline Recall
    w = 0.24
    b1 = ax1.bar(x - w, df["test_map50_pct"], w, label="Test mAP@50 (%)", color="#2563eb")
    b2 = ax1.bar(
        x,
        df["test_recall_distorted_seamline_pct"],
        w,
        label="Recall méo thật Test (meta/test)",
        color="#dc2626",
    )
    b3 = ax1.bar(
        x + w,
        df["val_distorted_seamline_recall_pct"],
        w,
        label="Recall méo đường ghép (val_distorted)",
        color="#16a34a",
    )
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.8, fontweight="bold")
    ax1.set_ylabel("Phần trăm (%)")
    ax1.set_ylim(0, 115)
    ax1.set_title("Độ chính xác Test độc lập & Kháng biến dạng", fontsize=10.5, fontweight="bold", pad=10)
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc=LEGEND_LOWER_RIGHT, fontsize=8)
    for bars, col in [(b1, "#1e40af"), (b2, "#991b1b"), (b3, "#166534")]:
        for rect in bars:
            v = rect.get_height()
            ax1.text(
                rect.get_x() + rect.get_width() / 2,
                v + 1.0,
                f"{v:.2f}%",
                ha="center",
                va="bottom",
                fontsize=7.5,
                fontweight="bold",
                color=col,
            )

    # Subplot 2: Latency breakdown (batch=1)
    w2 = 0.46
    pre = df["preprocess_ms_b1"].to_numpy()
    inf = df["inference_ms_b1"].to_numpy()
    post = df["postprocess_ms_b1"].to_numpy()
    tot = df["e2e_ms_b1"].to_numpy()
    fps = df["fps_e2e_b1"].to_numpy()
    ax2.bar(x, pre, w2, label="Preprocess (ms)", color="#94a3b8")
    ax2.bar(x, inf, w2, bottom=pre, label="Inference (ms)", color="#0284c7")
    ax2.bar(x, post, w2, bottom=pre + inf, label="Postprocess / Rot-NMS (ms)", color="#f59e0b")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.8, fontweight="bold")
    ax2.set_ylabel("Thời gian (ms/ảnh, batch=1)")
    ax2.set_ylim(0, float((pre + inf + post).max()) * 1.34)
    ax2.set_title("Tốc độ suy luận chuẩn trên NVIDIA L4", fontsize=10.5, fontweight="bold", pad=10)
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc=LEGEND_LOWER_RIGHT, fontsize=8)
    for i in range(len(df)):
        top_y = float(pre[i] + inf[i] + post[i])
        ax2.text(
            x[i],
            top_y + 0.35,
            f"Inf: {inf[i]:.2f}ms\nE2E: {tot[i]:.2f}ms ({fps[i]:.1f} FPS)",
            ha="center",
            va="bottom",
            fontsize=7.8,
            fontweight="bold",
        )

    # Subplot 3: Model complexity (Params & GFLOPs@1024)
    w3 = 0.32
    ax3_r = ax3.twinx()
    b_p = ax3.bar(x - w3 / 2, df["params_M"], w3, label="Params (M)", color="#7c3aed")
    b_g = ax3_r.bar(x + w3 / 2, df["gflops_1024"], w3, label="GFLOPs@1024", color="#ea580c")
    ax3.set_xticks(x)
    ax3.set_xticklabels(labels, fontsize=8.8, fontweight="bold")
    ax3.set_ylabel("Tham số (M)", color="#6d28d9", fontweight="bold")
    ax3_r.set_ylabel("GFLOPs @ 1024×1024", color="#c2410c", fontweight="bold")
    ax3.set_ylim(0, float(df["params_M"].max()) * 1.28)
    ax3_r.set_ylim(0, float(df["gflops_1024"].max()) * 1.28)
    ax3.set_title("Độ phức tạp tính toán (C2f vs C3k2+C2PSA)", fontsize=10.5, fontweight="bold", pad=10)
    ax3.grid(axis="y", linestyle="--", alpha=0.35)
    lines1, labels1 = ax3.get_legend_handles_labels()
    lines2, labels2 = ax3_r.get_legend_handles_labels()
    ax3.legend(lines1 + lines2, labels1 + labels2, loc="upper right", fontsize=8)
    for rect in b_p:
        v = rect.get_height()
        ax3.text(
            rect.get_x() + rect.get_width() / 2,
            v + 0.25,
            f"{v:.2f}M",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            color="#5b21b6",
        )
    for rect in b_g:
        v = rect.get_height()
        ax3_r.text(
            rect.get_x() + rect.get_width() / 2,
            v + 1.5,
            f"{v:.2f}G",
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            color="#9a3412",
        )

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out_path)
    plt.close(fig)


def _copy_training_artifacts(sub_csv_src: Path, cmp_csv_src: Path, best_run_dir: Path) -> None:
    shutil.copy2(sub_csv_src, MET_DIR / "benchmark_ai1_subset30_v3.csv")
    shutil.copy2(cmp_csv_src, MET_DIR / "compare_v8_vs_v11_v3.csv")
    if (best_run_dir / "results.csv").exists():
        shutil.copy2(best_run_dir / "results.csv", MET_DIR / "yolo11s_obb_full_results.csv")
    if (best_run_dir / "eval_test_result.json").exists():
        shutil.copy2(best_run_dir / "eval_test_result.json", MET_DIR / "yolo11s_obb_full_eval_test.json")

    for fig_name in ["results.png", "BoxPR_curve.png", "confusion_matrix.png"]:
        src_fig = best_run_dir / fig_name
        assert src_fig.exists(), f"Thiếu biểu đồ {src_fig}"
        shutil.copy2(src_fig, FIG_DIR / fig_name)

    ceiling_fig = SUBSET_DIR / "rt_detr_300_query_ceiling_audit.png"
    if ceiling_fig.exists():
        shutil.copy2(ceiling_fig, FIG_DIR / "rt_detr_300_query_ceiling_audit.png")

    qual_sub_fig = SUBSET_DIR / "qualitative_distorted_seamline_tt12_r10581_c17516.png"
    if qual_sub_fig.exists():
        shutil.copy2(qual_sub_fig, FIG_DIR / "qualitative_seamline_subset30_tt12.png")


def _render_qualitative_test_fig(qual_test_src: Path, out_path: Path) -> None:
    if not qual_test_src.exists():
        return
    im = Image.open(qual_test_src)
    w_im, h_im = im.size
    # Cắt bỏ dải tiêu đề trên cùng bị đè chữ (top ~42px) và gắn tiêu đề chuẩn 2 dòng thoáng
    cropped = im.crop((0, int(h_im * 0.048), w_im, h_im))
    fig_q, ax_q = plt.subplots(figsize=(15, 5.6), dpi=160)
    ax_q.imshow(cropped)
    ax_q.axis("off")
    ax_q.set_title(
        "Đối chứng định tính trên tập Test độc lập (tt12_r5667_c20792.jpg — Vàng: GT méo thật meta=1 | Xanh lá: Dự đoán OBB)\n"
        "[Trái] YOLOv8s-OBB Full V3 (84/108 = 77.8%)   |   [Giữa] YOLO11s-OBB No-SeamAug (72/108 = 66.7%)   |   [Phải] YOLO11s-OBB Full V3 (80/108 = 74.1%)",
        fontsize=10.2,
        fontweight="bold",
        pad=8,
    )
    plt.tight_layout()
    fig_q.savefig(out_path)
    plt.close(fig_q)


def _build_subset_markdown_lines(df_sub: pd.DataFrame) -> list[str]:
    sub_lines = [
        "| Mô hình khảo sát | Họ kiến trúc | Khởi tạo & `Epochs/Batch` | `Params` / `GFLOPs` | `VRAM Train` | `Infer` / `E2E` (`b=1`) | `Val P` / `R` (%) | `Val mAP@50` / `50-95` | `Recall` méo thật (`Val` / `Test`) | `Recall val_distorted` (Seamline) | `Max Pred` | `Train` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for _, r in df_sub.iterrows():
        is_best = r["model_key"] == "yolo11s_obb_pretrained"
        m_name = f"**{r['model_name']}**" if is_best else r["model_name"]
        p_str = f"{r['val_precision_pct']:.2f}%" if r["val_precision_pct"] > 0 else "N/A*"
        map95_str = f"{r['val_map50_95_pct']:.2f}%" if r["val_map50_95_pct"] > 0 else "N/A*"
        seam_val = f"**`{r['val_recall_distorted_seamline_pct']:.2f}%`**" if is_best else f"`{r['val_recall_distorted_seamline_pct']:.2f}%`"
        sub_lines.append(
            f"| {m_name} | {r['architecture_family']} | `{r['epochs_batch']}` | `{r['params_M']:.2f}M` / `{r['gflops_1024']:.2f}G` "
            f"| `{r['peak_train_vram_gb']:.2f} GB` | `{r['inference_ms_b1']:.2f}` / `{r['e2e_ms_b1']:.2f} ms` "
            f"| `{p_str}` / `{r['val_recall_pct']:.2f}%` | **`{r['val_map50_pct']:.2f}%`** / `{map95_str}` "
            f"| {seam_val} / `{r['test_recall_distorted_seamline_pct']:.2f}%` | `{r['val_distorted_sim_seamline_recall_pct']:.2f}%` "
            f"| `{int(r['max_pred_per_img_val'])}` | `{r['train_time_min']:.1f}p` |"
        )
    return sub_lines


def _build_compare_markdown_lines(df_cmp: pd.DataFrame) -> list[str]:
    cmp_lines = [
        "| Cấu hình thực nghiệm | Tập `train` (`1024x1024`) | `Epochs / Batch` | `Params` / `GFLOPs` | `Infer` / `E2E` (`b=1`) | `FPS` | `Test P` / `R` (%) | `Test mAP@50` / `50-95` | `Recall` thường (`Skew-IoU`) | `Recall` méo thật (`meta/test`) | `Recall val_distorted` (`Skew` / `Seamline`) | `Train` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for _, r in df_cmp.iterrows():
        is_best = r["exp_key"] == "yolo11s_obb_full"
        cfg_name = f"**{r['model_config']}**" if is_best else r["model_config"]
        seam_str = (
            f"**`{r['test_recall_distorted_seamline_pct']:.2f}%`** (`{int(r['test_distorted_seamline_matched'])}/{int(r['test_distorted_seamline_total'])}`)"
            if is_best
            else f"`{r['test_recall_distorted_seamline_pct']:.2f}%` (`{int(r['test_distorted_seamline_matched'])}/{int(r['test_distorted_seamline_total'])}`)"
        )
        cmp_lines.append(
            f"| {cfg_name} | {r['dataset_variant']} | `{r['epochs_batch']}` | `{r['params_M']:.2f}M` / `{r['gflops_1024']:.2f}G` "
            f"| `{r['inference_ms_b1']:.2f}` / `{r['e2e_ms_b1']:.2f} ms` | `{r['fps_e2e_b1']:.1f}` "
            f"| `{r['test_precision_pct']:.2f}%` / `{r['test_recall_pct']:.2f}%` | **`{r['test_map50_pct']:.2f}%`** / `{r['test_map50_95_pct']:.2f}%` "
            f"| `{r['test_recall_normal_skew_pct']:.2f}%` | {seam_str} "
            f"| `{r['val_distorted_skew_iou50_recall_pct']:.2f}%` / `{r['val_distorted_seamline_recall_pct']:.2f}%` | `{r['train_time_min']:.1f}p` |"
        )
    return cmp_lines


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    MET_DIR.mkdir(parents=True, exist_ok=True)

    sub_csv_src = SUBSET_DIR / "benchmark_ai1_subset30_v3.csv"
    cmp_csv_src = FULL_DIR / "compare_v8_vs_v11_v3.csv"
    best_run_dir = FULL_DIR / "yolo11s_obb_full"

    assert sub_csv_src.exists(), f"Thiếu {sub_csv_src}"
    assert cmp_csv_src.exists(), f"Thiếu {cmp_csv_src}"
    assert best_run_dir.exists(), f"Thiếu {best_run_dir}"

    # 1-2. Sao chép CSV, JSON và các biểu đồ huấn luyện
    _copy_training_artifacts(sub_csv_src, cmp_csv_src, best_run_dir)
    df_sub = pd.read_csv(sub_csv_src)
    df_cmp = pd.read_csv(cmp_csv_src)

    # Vẽ lại sạch tiêu đề bị chồng chữ của ảnh định tính test tt12_r5667_c20792
    _render_qualitative_test_fig(
        FULL_DIR / "qualitative_test_seamline_tt12_r5667_c20792.png",
        FIG_DIR / "qualitative_test_seamline_tt12.png",
    )

    # 3. Xuất 2 biểu đồ đối sánh tổng hợp sắc nét từ CSV
    plot_subset30_summary(df_sub, FIG_DIR / "benchmark_ai1_subset30_v3_summary.png")
    plot_full_comparison_summary(df_cmp, FIG_DIR / "compare_v8_vs_v11_v3_summary.png")

    # 4. Lưu JSON xác thực toàn vẹn trọng số & số liệu V3
    r_v11 = df_cmp[df_cmp["exp_key"] == "yolo11s_obb_full"].iloc[0]
    r_v8 = df_cmp[df_cmp["exp_key"] == "yolov8s_obb_full"].iloc[0]
    r_noseam = df_cmp[df_cmp["exp_key"] == "yolo11s_obb_no_seamaug"].iloc[0]

    verify = {
        "weights_path": str(WEIGHTS_BEST.as_posix()),
        "weights_exists": WEIGHTS_BEST.exists(),
        "weights_size_mb": round(WEIGHTS_BEST.stat().st_size / (1024 * 1024), 2) if WEIGHTS_BEST.exists() else 0.0,
        "selected_architecture": "YOLO11s-OBB (Pretrained Backbone + SeamlineShift & ElasticTransform)",
        "gpu_benchmark": str(r_v11["gpu_name"]),
        "input_resolution": int(r_v11["imgsz"]),
        "subset30_models_evaluated": int(len(df_sub)),
        "full_v3_experiments_evaluated": int(len(df_cmp)),
        "yolo11s_obb_full_test_metrics": {
            "params_M": float(r_v11["params_M"]),
            "gflops_1024": float(r_v11["gflops_1024"]),
            "inference_ms_b1": float(r_v11["inference_ms_b1"]),
            "e2e_ms_b1": float(r_v11["e2e_ms_b1"]),
            "fps_e2e_b1": float(r_v11["fps_e2e_b1"]),
            "test_precision_pct": float(r_v11["test_precision_pct"]),
            "test_recall_pct": float(r_v11["test_recall_pct"]),
            "test_map50_pct": float(r_v11["test_map50_pct"]),
            "test_map50_95_pct": float(r_v11["test_map50_95_pct"]),
            "test_recall_normal_skew_pct": float(r_v11["test_recall_normal_skew_pct"]),
            "test_recall_distorted_seamline_pct": float(r_v11["test_recall_distorted_seamline_pct"]),
            "test_distorted_seamline_matched": f"{int(r_v11['test_distorted_seamline_matched'])}/{int(r_v11['test_distorted_seamline_total'])}",
            "val_distorted_seamline_recall_pct": float(r_v11["val_distorted_seamline_recall_pct"]),
        },
        "ablation_seamaug_gain": {
            "test_recall_distorted_seamline_gain_pct": round(
                float(r_v11["test_recall_distorted_seamline_pct"] - r_noseam["test_recall_distorted_seamline_pct"]), 2
            ),
            "extra_distorted_panels_recovered_on_test": int(
                r_v11["test_distorted_seamline_matched"] - r_noseam["test_distorted_seamline_matched"]
            ),
            "val_distorted_seamline_recall_gain_pct": round(
                float(r_v11["val_distorted_seamline_recall_pct"] - r_noseam["val_distorted_seamline_recall_pct"]), 2
            ),
        },
        "v11_vs_v8_efficiency": {
            "params_reduction_pct": round((1.0 - float(r_v11["params_M"]) / float(r_v8["params_M"])) * 100.0, 2),
            "gflops_reduction_pct": round((1.0 - float(r_v11["gflops_1024"]) / float(r_v8["gflops_1024"])) * 100.0, 2),
            "test_seamline_recall_gain_pct": round(
                float(r_v11["test_recall_distorted_seamline_pct"] - r_v8["test_recall_distorted_seamline_pct"]), 2
            ),
        },
    }
    (MET_DIR / "verification_results_task2_1.json").write_text(
        json.dumps(verify, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 5. Dựng bảng Markdown cho README.md
    sub_lines = _build_subset_markdown_lines(df_sub)
    cmp_lines = _build_compare_markdown_lines(df_cmp)

    fence = "`" * 3
    readme = f"""# Đầu việc 2.1 (Module 1 — TV1): Khảo sát 4 Họ Kiến trúc & Huấn luyện Mô hình AI 1 (`YOLO11s-OBB` V3) trên Bản đồ Ortho `1024x1024`

## 1. Tóm tắt kết quả thực hiện
- **Chuẩn hóa bộ dữ liệu huấn luyện V3 (`1024x1024`, chia độc lập không gian theo ranh giới `Block` trên 4 trang trại `TN19`, `TNDL`, `TT12`, `BIM2`):**
  - **Stratified Subset 30% (`dataset_ai1_subset30_v3`):** `322` ảnh `train` (`216` gốc + `106` tăng cường), `21` ảnh `val` gốc (`453` tấm méo thật `meta=1`), `21` ảnh `val_distorted` và `41` ảnh `test` (`518` tấm méo thật), đồng bộ 1-1 giữa nhãn xoay `OBB`, nhãn ngang `HBB` và cờ `meta/`.
  - **Full Dataset V3 (`dataset_ai1_full_v3`):** **`1,076` ảnh `train`** (`722` ảnh gốc gồm `14` ảnh nền âm `*_neg.jpg` + `354` ảnh tăng cường `SeamlineShift + ElasticTransform`), **`68` ảnh `val`** (`15,847` tấm pin, `1,991` tấm méo thật), **`68` ảnh `val_distorted`** (`15,845` tấm pin) và **`137` ảnh `test` độc lập** (`24,270` tấm pin, trong đó **`1,696` tấm vùng méo đường ghép thật `distorted_seamline`**).
- **Khảo sát thực nghiệm 4 họ kiến trúc & đối chứng chế độ khởi tạo trên cùng GPU `NVIDIA L4`:**
  - `YOLO11s-OBB (PretrainedBackbone, 100 epochs)` dẫn đầu toàn diện với **`Val mAP@50 = 98.82%`**, **`Val mAP@50-95 = 91.10%`**, đặc biệt đạt **`81.02%` Recall trên tấm pin méo thật (`meta=1`)** — vượt xa `YOLO11s-OBB RandomInit 300ep` (`71.52%`, rút ngắn **3.0×** thời gian train từ `70.1` xuống `23.2 phút`), `YOLO11s-HBB` (`70.20%`, hộp ngang không trích xuất được góc xoay $\\theta$), `RT-DETR-L` (`59.38%`, bị chặn cứng bởi trần **`300 object queries`** khiến bỏ sót bắt buộc tại các ô mật độ `350–426` tấm/ảnh) và `Faster R-CNN R50-FPN v2` (`55.85%`, chậm **`65.55 ms/ảnh`**).
- **Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB` & Ablation Study `SeamlineShift + ElasticTransform` trên Full Dataset V3:**
  - Mô hình bàn giao **`YOLO11s-OBB (Full V3)`** (`data/artifacts/ai1_ortho_obb_best.pt`, `{verify['weights_size_mb']} MB`) giảm **`14.97%` tham số** (`9.71M` vs `11.42M`) và giảm **`22.90%` GFLOPs@1024** (`58.48` vs `75.85 GFLOPs`) nhờ khối `C3k2 + C2PSA`, đồng thời vượt `YOLOv8s-OBB` trên tập `test` độc lập ở cả `Precision` (**`96.63%`** vs `95.81%`), `Recall` (**`97.86%`** vs `97.61%`), `mAP@50` (**`98.63%`** vs `98.50%`) và **Recall tấm pin méo thật `meta/test`** (**`67.51%`** vs `65.98%`, `+1.53%`), đạt tốc độ **`14.27 ms/ảnh` (`70.1 FPS` End-to-End, `batch=1`)**.
  - **Ablation Study (`Full V3` vs `No-SeamAug`):** Việc bổ sung `354` ảnh `SeamlineShift + ElasticTransform` giúp tăng Recall vùng méo thật trên tập `test` độc lập thêm **`+3.48%`** (`67.51%` [`1,145/1,696`] so với `64.03%` [`1,086/1,696`], cứu thêm **`59` tấm pin bị đứt gãy đường ghép**) và tăng Recall đường ghép trên `val_distorted` thêm **`+6.08%`** (`83.58%` vs `77.50%`).

## 2. Bảng số liệu khảo sát định lượng

### 2.1. Khảo sát 4 họ kiến trúc & chế độ khởi tạo trên Stratified Subset 30% V3 (`NVIDIA L4`, `1024x1024`)
{chr(10).join(sub_lines)}

> *Ghi chú:* `Faster R-CNN R50-FPN v2` (`TorchVision`) đánh giá theo giao thức IoU@0.50 chuẩn VOC/COCO (không xuất tích phân `mAP@50:95` của Ultralytics); bên cạnh đó, phân tích đối sánh với nhánh 2-stage xoay `Oriented R-CNN` / `Rotated RetinaNet` (`MMRotate`) cho thấy `YOLO11s-OBB` nhanh hơn `8–12×` và xuất `.onnx` thuần PyTorch 2.x không phụ thuộc custom CUDA ops `mmcv._ext`.

### 2.2. Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB` & Ablation `SeamAug` trên Full Dataset V3 (`NVIDIA L4`, `seed=42`)
{chr(10).join(cmp_lines)}

Chi tiết số liệu: [metrics/benchmark_ai1_subset30_v3.csv](metrics/benchmark_ai1_subset30_v3.csv), [metrics/compare_v8_vs_v11_v3.csv](metrics/compare_v8_vs_v11_v3.csv), [metrics/yolo11s_obb_full_results.csv](metrics/yolo11s_obb_full_results.csv), [metrics/yolo11s_obb_full_eval_test.json](metrics/yolo11s_obb_full_eval_test.json), [metrics/verification_results_task2_1.json](metrics/verification_results_task2_1.json).

## 3. Hình ảnh & Biểu đồ kiểm chứng trực quan

### 3.1. Quá trình hội tụ huấn luyện (`results.png`) của mô hình bàn giao `YOLO11s-OBB (Full V3)`
![Đường cong hội tụ hàm mất mát và các chỉ số mAP của YOLO11s-OBB Full V3](figures/results.png)

### 3.2. Đường cong Precision–Recall (`BoxPR_curve.png`) & Ma trận nhầm lẫn (`confusion_matrix.png`)
| Đường cong Precision–Recall (`Val mAP@50 = 0.988`) | Ma trận nhầm lẫn (`15,778 / 15,847` tấm bắt đúng) |
| :---: | :---: |
| ![Đường cong Precision-Recall của YOLO11s-OBB Full V3](figures/BoxPR_curve.png) | ![Ma trận nhầm lẫn của YOLO11s-OBB Full V3](figures/confusion_matrix.png) |

### 3.3. Đối sánh thực nghiệm 4 họ kiến trúc & Kiểm chứng trần `300 queries` của `RT-DETR-L`
![Biểu đồ đối sánh 4 họ kiến trúc và chế độ khởi tạo trên Subset 30% V3](figures/benchmark_ai1_subset30_v3_summary.png)

![Kiểm chứng phân bố mật độ tấm pin và trần Recall lý thuyết 300 queries của RT-DETR-L](figures/rt_detr_300_query_ceiling_audit.png)

### 3.4. Đối sánh công bằng `YOLOv8s-OBB` vs `YOLO11s-OBB` & Ablation Study `SeamlineShift + ElasticTransform`
![Biểu đồ đối sánh YOLOv8s-OBB vs YOLO11s-OBB và Ablation No-SeamAug trên Full Dataset V3](figures/compare_v8_vs_v11_v3_summary.png)

### 3.5. Kiểm chứng định tính khả năng bám biên OBB tại vùng tấm pin méo đường ghép thật (`TT12`)
![So sánh định tính 4 mô hình trên vùng pin méo thật tại Thiên Tân 1.2](figures/qualitative_seamline_subset30_tt12.png)

![Đối chứng định tính YOLOv8s-OBB, YOLO11s-OBB No-SeamAug và YOLO11s-OBB Full V3 trên tập Test độc lập](figures/qualitative_test_seamline_tt12.png)

## 4. Lệnh tái lập cục bộ (Reproducibility)
{fence}powershell
python modules\\module1_ortho_pipeline\\training\\01_prepare_training_data.py
python modules\\module1_ortho_pipeline\\scripts\\06_generate_week2_report.py
python modules\\module1_ortho_pipeline\\inference\\sliding_window_infer.py
{fence}
"""
    (REPORT_DIR / "README.md").write_text(readme, encoding="utf-8")
    print(f"[OK] Đã tạo hoàn chỉnh báo cáo Đầu việc 2.1 tại: {REPORT_DIR}")


if __name__ == "__main__":
    main()
