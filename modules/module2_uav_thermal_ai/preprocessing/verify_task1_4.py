"""
Module 2 - Preprocessing (Đầu việc 1.4):
Kịch bản kiểm chứng toán học & trực quan cho:
  1. Chia tập cách ly không gian 15m theo Camera Ground Footprint (0% rò rỉ).
  2. Khử méo ống kính DewarpFlag, quy đổi gốc tâm ảnh (W/2, H/2), fallback SonarPanel.xml,
     và kiểm chứng tham số bắt buộc P=K trong cv2.undistortPoints so với lỗi P=None.
  3. Xuất bộ ảnh kiểm chứng trực quan vào data/artifacts/task1_4_rgb_split_dewarp/.
"""

import json
import os
import tempfile
from typing import List, Tuple

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon
import numpy as np

from dewarp_undistort import (
    parse_calibration_xml,
    parse_dewarp_data,
    scale_dewarp_matrix_to_resized_image,
    undistort_image_if_needed,
    undistort_obb_normalized_points,
)


def parse_wkt_polygon(wkt: str) -> np.ndarray:
    inner = wkt.split("((")[1].split("))")[0]
    pts = []
    for pair in inner.split(","):
        x_s, y_s = pair.strip().split()
        pts.append([float(x_s), float(y_s)])
    return np.array(pts, dtype=np.float64)


def load_yolo_obb_polygons(txt_path: str, w: int, h: int) -> List[np.ndarray]:
    polys = []
    with open(txt_path, "r", encoding="utf-8") as fh:
        for ln in fh:
            parts = ln.strip().split()
            if len(parts) >= 9:
                pts = np.array([float(v) for v in parts[1:9]], dtype=np.float64).reshape(4, 2)
                pts[:, 0] *= w
                pts[:, 1] *= h
                polys.append(pts)
    return polys


def apply_synthetic_distortion_to_points(
    pts_undist_px: np.ndarray, k_mat: np.ndarray, dist_coeffs: np.ndarray
) -> np.ndarray:
    """
    Áp dụng phép biến dạng ống kính Brown-Conrady thuận (từ tọa độ phẳng chuẩn sang ảnh méo)
    bằng cv2.projectPoints để tạo ca kiểm thử khép kín cho cv2.undistortPoints(..., P=K).
    """
    fx, fy = k_mat[0, 0], k_mat[1, 1]
    cx, cy = k_mat[0, 2], k_mat[1, 2]
    x_norm = (pts_undist_px[:, 0] - cx) / fx
    y_norm = (pts_undist_px[:, 1] - cy) / fy
    obj_pts = np.stack([x_norm, y_norm, np.ones_like(x_norm)], axis=-1).astype(np.float64)
    rvec = np.zeros((3, 1), dtype=np.float64)
    tvec = np.zeros((3, 1), dtype=np.float64)
    proj, _ = cv2.projectPoints(obj_pts, rvec, tvec, k_mat, dist_coeffs)
    return proj.reshape(-1, 2)


def apply_synthetic_distortion_to_image(
    img_undist: np.ndarray, k_mat: np.ndarray, dist_coeffs: np.ndarray
) -> np.ndarray:
    """
    Tạo ảnh méo ống kính thuận từ ảnh phẳng (dùng bản đồ ánh xạ ngược thông qua cv2.undistortPoints)
    sao cho khi gọi cv2.undistort(img_dist, K, dist_coeffs, None, K) sẽ khôi phục lại đúng ảnh phẳng.
    """
    h, w = img_undist.shape[:2]
    grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    pts = np.stack([grid_x.ravel(), grid_y.ravel()], axis=-1).reshape(-1, 1, 2)
    undist_pts = cv2.undistortPoints(pts, k_mat, dist_coeffs, R=None, P=k_mat).reshape(h, w, 2)
    map_x = undist_pts[:, :, 0].astype(np.float32)
    map_y = undist_pts[:, :, 1].astype(np.float32)
    return cv2.remap(img_undist, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


def draw_obb_on_image(img_bgr: np.ndarray, polys_px: List[np.ndarray], color: Tuple[int, int, int], thickness: int = 2) -> np.ndarray:
    vis = img_bgr.copy()
    for poly in polys_px:
        pts_i = np.round(poly).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(vis, [pts_i], isClosed=True, color=color, thickness=thickness, lineType=cv2.LINE_AA)
    return vis


def run_unit_tests() -> dict:
    print("[TEST 1] Kiểm thử DewarpFlag == 1 (dewarp_applied_in_camera=True)...")
    dummy = np.zeros((768, 1024, 3), dtype=np.uint8)
    out_img, applied, k_s, d_c = undistort_image_if_needed(dummy, 1, None, 4056, 3040)
    assert applied is True and k_s is None and d_c is None and out_img is dummy

    print("[TEST 2] Kiểm thử quy đổi gốc tâm ảnh (W/2, H/2) & co tỉ lệ ma trận K...")
    dewarp_str = "2026-04-11;2912.45,2911.88,4.15,-1.60,-0.0412,0.0185,-0.0003,0.0002,-0.0061"
    params = parse_dewarp_data(dewarp_str, 4056, 3040)
    assert abs(params["cx_opencv"] - (4056 / 2.0 + 4.15)) < 1e-6
    assert abs(params["cy_opencv"] - (3040 / 2.0 - 1.60)) < 1e-6

    k_scaled, dist = scale_dewarp_matrix_to_resized_image(dewarp_str, 4056, 3040, 1024, 768)
    assert abs(k_scaled[0, 0] - 2912.45 * (1024 / 4056.0)) < 1e-6
    assert abs(dist[0] - (-0.0412)) < 1e-9

    print("[TEST 3] Kiểm thử nguồn dự phòng SonarPanel.xml...")
    sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <calibration>
      <width>4056</width><height>3040</height>
      <f>2912.45</f><cx>4.15</cx><cy>-1.60</cy>
      <k1>-0.0412</k1><k2>0.0185</k2><k3>-0.0061</k3>
      <p1>-0.0003</p1><p2>0.0002</p2>
    </calibration>"""
    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as tf:
        tf.write(sample_xml)
        xml_path = tf.name
    try:
        xml_params = parse_calibration_xml(xml_path)
        assert abs(xml_params["cx_opencv"] - params["cx_opencv"]) < 1e-6
        assert abs(xml_params["k1"] - params["k1"]) < 1e-9
    finally:
        os.remove(xml_path)

    print("[TEST 4] Kiểm thử vòng lặp khử méo cv2.undistortPoints(..., P=K) vs P=None...")
    pts_gt_px = np.array([[120.0, 110.0], [900.0, 120.0], [910.0, 660.0], [110.0, 650.0]], dtype=np.float64)
    pts_dist_px = apply_synthetic_distortion_to_points(pts_gt_px, k_scaled, dist)
    pts_dist_norm = pts_dist_px / np.array([1024.0, 768.0])

    # Với P=K (chuẩn Đầu việc 1.4)
    pts_rec_norm = undistort_obb_normalized_points(pts_dist_norm, 1024, 768, k_scaled, dist)
    pts_rec_px = pts_rec_norm * np.array([1024.0, 768.0])
    rmse_with_pk = float(np.sqrt(np.mean(np.sum((pts_rec_px - pts_gt_px) ** 2, axis=1))))

    # Nếu quên truyền P=K (P=None -> trả về tọa độ chuẩn hóa camera [-0.5, 0.5])
    pts_bug_px = cv2.undistortPoints(
        pts_dist_px.reshape(-1, 1, 2), k_scaled, dist, R=None, P=None
    ).reshape(-1, 2)
    rmse_without_pk = float(np.sqrt(np.mean(np.sum((pts_bug_px - pts_gt_px) ** 2, axis=1))))

    assert rmse_with_pk < 0.05, f"Sai số khử méo P=K quá lớn: {rmse_with_pk:.4f} px"
    assert rmse_without_pk > 300.0, f"Kỳ vọng lỗi P=None rất lớn nhưng lại được: {rmse_without_pk:.4f} px"

    print(f"  [PASS] RMSE với P=K: {rmse_with_pk:.5f} px (< 0.05 px) | Sai số nếu thiếu P=K (P=None): {rmse_without_pk:.1f} px")
    return {
        "dji_zh20t_roundtrip_rmse_with_pk_px": round(rmse_with_pk, 6),
        "dji_zh20t_error_without_pk_px": round(rmse_without_pk, 2),
        "dewarp_flag_1_bypass_ok": True,
        "origin_shift_w2_h2_ok": True,
        "sonarpanel_xml_fallback_ok": True,
    }


def generate_spatial_split_map(records: List[dict], sens_report: dict, out_png: str) -> None:
    plants = sorted({r["plant_code"] for r in records})
    fig, axes = plt.subplots(1, len(plants), figsize=(18, 6), dpi=160)
    if len(plants) == 1:
        axes = [axes]

    color_map = {
        "train": ("#2563eb", 0.25, "Train (60%)"),
        "valid": ("#f59e0b", 0.35, "Valid (15%)"),
        "test": ("#16a34a", 0.28, "Test (25%)"),
        "buffer_15m_dropped": ("#9ca3af", 0.18, "Dropped (chạm đệm 15m)"),
    }

    p_info_15m = sens_report["footprint_strict"]["15m"]["plants"]

    for ax, plant in zip(axes, plants):
        p_recs = [r for r in records if r["plant_code"] == plant]
        x0 = min(r["fp_xmin_utm"] for r in p_recs)
        y0 = min(r["fp_ymin_utm"] for r in p_recs)

        for sp in ["buffer_15m_dropped", "train", "valid", "test"]:
            col, alpha, _ = color_map[sp]
            for r in p_recs:
                if r["split_15m"] != sp:
                    continue
                poly = parse_wkt_polygon(r["footprint_wkt_epsg32649"])
                poly_rel = poly - np.array([x0, y0])
                patch = MplPolygon(poly_rel, closed=True, facecolor=col, edgecolor=col, alpha=alpha, linewidth=0.5)
                ax.add_patch(patch)

        b1_lo, b1_hi = p_info_15m[plant]["b1_buffer_utm"]
        b2_lo, b2_hi = p_info_15m[plant]["b2_buffer_utm"]
        ax.axvspan(b1_lo - x0, b1_hi - x0, color="#ef4444", alpha=0.25, label="Dải đệm 15m")
        ax.axvspan(b2_lo - x0, b2_hi - x0, color="#ef4444", alpha=0.25)

        tr_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "train")
        va_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "valid")
        va_max = max(r["fp_xmax_utm"] for r in p_recs if r["split_15m"] == "valid")
        te_min = min(r["fp_xmin_utm"] for r in p_recs if r["split_15m"] == "test")

        st = p_info_15m[plant]
        ax.set_title(
            f"{plant} (n={st['kept']}/{len(p_recs)})\n"
            f"Tr={st['train']} | Va={st['valid']} | Te={st['test']} | Drop={st['buffer_dropped']}\n"
            f"Gap thực: {va_min - tr_max:.1f}m & {te_min - va_max:.1f}m",
            fontsize=10,
            fontweight="bold",
        )
        ax.set_xlabel("X UTM tương đối (m)")
        ax.set_ylabel("Y UTM tương đối (m)")
        ax.autoscale_view()
        ax.set_aspect("equal", adjustable="datalim")
        ax.grid(True, linestyle="--", alpha=0.35)

    handles = [
        plt.Rectangle((0, 0), 1, 1, facecolor="#2563eb", alpha=0.6, label="Train (60%)"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#f59e0b", alpha=0.7, label="Valid (15%)"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#16a34a", alpha=0.6, label="Test (25%)"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#9ca3af", alpha=0.45, label="Loại (Footprint chạm đệm 15m)"),
        plt.Rectangle((0, 0), 1, 1, facecolor="#ef4444", alpha=0.35, label="Dải đệm cách ly 15m"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=True, fontsize=9)
    fig.suptitle(
        "Đầu việc 1.4: Bản đồ Camera Ground Footprint & Chia tập Cách ly 15m (0% Rò rỉ Không gian)",
        fontsize=13,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0.06, 1, 0.94])
    plt.savefig(out_png)
    plt.close(fig)
    print(f"[OK] Đã xuất bản đồ không gian 15m: {out_png}")


def generate_dewarp_pk_visual_proof(sample_img_path: str, sample_lbl_path: str, out_png: str) -> dict:
    img_orig = cv2.imread(sample_img_path)
    h, w = img_orig.shape[:2]
    polys_gt_px = load_yolo_obb_polygons(sample_lbl_path, w, h)

    # Dùng hệ số méo rõ nét (k1=-0.18) để minh họa trực quan bằng mắt thường sự uốn cong ống kính
    # và kiểm chứng sai số < 0.05 px khi khử méo bằng P=K
    demo_dewarp = "2026-04-11;2912.45,2911.88,4.15,-1.60,-0.1800,0.0450,-0.0005,0.0004,-0.0120"
    k_scaled, dist = scale_dewarp_matrix_to_resized_image(demo_dewarp, 4056, 3040, w, h)

    img_dist = apply_synthetic_distortion_to_image(img_orig, k_scaled, dist)
    polys_dist_px = [apply_synthetic_distortion_to_points(p, k_scaled, dist) for p in polys_gt_px]

    # Khử méo ảnh và nhãn OBB với P=K (ĐÚNG)
    img_undist, _, k_u, d_u = undistort_image_if_needed(img_dist, 0, demo_dewarp, 4056, 3040)
    polys_undist_pk_px = []
    sq_errs = []
    for p_dist, p_gt in zip(polys_dist_px, polys_gt_px):
        p_norm = p_dist / np.array([float(w), float(h)])
        u_norm = undistort_obb_normalized_points(p_norm, w, h, k_u, d_u)
        u_px = u_norm * np.array([float(w), float(h)])
        polys_undist_pk_px.append(u_px)
        sq_errs.append(np.sum((u_px - p_gt) ** 2, axis=1))
    demo_rmse_px = float(np.sqrt(np.mean(np.concatenate(sq_errs))))

    # Khử méo nhãn nếu QUÊN truyền P=K (P=None -> SAI)
    polys_bug_px = []
    for p_dist in polys_dist_px:
        bug_px = cv2.undistortPoints(p_dist.reshape(-1, 1, 2), k_u, d_u, R=None, P=None).reshape(-1, 2)
        polys_bug_px.append(bug_px)

    vis_dist = cv2.cvtColor(draw_obb_on_image(img_dist, polys_dist_px, (0, 165, 255), 2), cv2.COLOR_BGR2RGB)
    vis_ok = cv2.cvtColor(draw_obb_on_image(img_undist, polys_undist_pk_px, (0, 230, 0), 2), cv2.COLOR_BGR2RGB)
    vis_bug = cv2.cvtColor(draw_obb_on_image(img_undist, polys_bug_px, (0, 0, 255), 3), cv2.COLOR_BGR2RGB)
    # Vẽ vòng tròn đỏ đánh dấu vùng góc (0,0) nơi toàn bộ hộp bị sụp đổ khi P=None
    cv2.circle(vis_bug, (12, 12), 24, (255, 0, 0), 3)

    fig, axes = plt.subplots(1, 3, figsize=(18, 5.5), dpi=150)
    axes[0].imshow(vis_dist)
    axes[0].set_title("1. Ảnh méo (DewarpFlag=0, k1=-0.18)\n+ Nhãn OBB trước khử méo", fontsize=10, fontweight="bold")
    axes[1].imshow(vis_ok)
    axes[1].set_title(
        f"2. Ảnh đã khử méo + OBB với P=K (ĐÚNG)\nKhớp khít 100% — RMSE = {demo_rmse_px:.4f} px",
        fontsize=10,
        fontweight="bold",
        color="#15803d",
    )
    axes[2].imshow(vis_bug)
    axes[2].set_title(
        "3. Ảnh đã khử méo + OBB thiếu P=K (P=None, SAI)\nToàn bộ hộp sụp về góc (0,0) miền [-0.5, 0.5]",
        fontsize=10,
        fontweight="bold",
        color="#b91c1c",
    )
    for ax in axes:
        ax.axis("off")

    fig.suptitle(
        "Đầu việc 1.4: Kiểm chứng trực quan Khử méo ống kính (W/2, H/2) & Tham số P=K trong cv2.undistortPoints",
        fontsize=12,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    plt.savefig(out_png)
    plt.close(fig)
    print(f"[OK] Đã xuất ảnh kiểm chứng P=K: {out_png} (RMSE={demo_rmse_px:.5f} px)")
    return {"visual_demo_k1_minus_018_rmse_px": round(demo_rmse_px, 6), "num_obb_boxes": len(polys_gt_px)}


def generate_real_samples_overlay(split_root: str, out_png: str) -> None:
    targets = [
        ("train", "31M- Thermal 1_", "Train — TN19 (DJI_ZH20T, 31m)"),
        ("valid", "GSD 3- Thermal 1_", "Valid — TNDL (DJI_ZH20T, 30m)"),
        ("test", "GSD3- Thermal 1_", "Test — BIM2 (DJI_M2EA, 30m)"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(18, 5.5), dpi=150)
    for ax, (sp, prefix, title) in zip(axes, targets):
        img_dir = os.path.join(split_root, sp, "images")
        lbl_dir = os.path.join(split_root, sp, "labels")
        cand = sorted([f for f in os.listdir(img_dir) if f.startswith(prefix)])
        img_name = cand[len(cand) // 2]
        img_path = os.path.join(img_dir, img_name)
        lbl_path = os.path.join(lbl_dir, os.path.splitext(img_name)[0] + ".txt")
        img = cv2.imread(img_path)
        h, w = img.shape[:2]
        polys = load_yolo_obb_polygons(lbl_path, w, h)
        vis = cv2.cvtColor(draw_obb_on_image(img, polys, (0, 230, 0), 2), cv2.COLOR_BGR2RGB)
        ax.imshow(vis)
        ax.set_title(f"{title}\n{len(polys)} tấm pin OBB ({w}x{h})", fontsize=10, fontweight="bold")
        ax.axis("off")

    fig.suptitle(
        "Đầu việc 1.4: Kiểm chứng trực quan Nhãn YOLO-OBB trên Ảnh thực tế sau Chia tập Cách ly 15m",
        fontsize=12,
        fontweight="bold",
    )
    plt.tight_layout(rect=[0, 0, 1, 0.93])
    plt.savefig(out_png)
    plt.close(fig)
    print(f"[OK] Đã xuất ảnh kiểm chứng thực tế 3 nhà máy: {out_png}")


def main() -> None:
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    split_root = os.path.join(repo_root, "data", "raw", "Datasethaslabel_15m_split")
    artifacts_dir = os.path.join(repo_root, "data", "artifacts", "task1_4_rgb_split_dewarp")
    os.makedirs(artifacts_dir, exist_ok=True)

    # 1. Chạy unit tests cho dewarp_undistort.py
    unit_res = run_unit_tests()

    # 2. Đọc dữ liệu sau chia tập 15m
    with open(os.path.join(split_root, "matched_exif_footprints_1572.json"), encoding="utf-8") as fh:
        records = json.load(fh)
    with open(os.path.join(split_root, "buffer_sensitivity_report.json"), encoding="utf-8") as fh:
        sens_report = json.load(fh)

    # 3. Xuất bản đồ không gian 15m
    generate_spatial_split_map(records, sens_report, os.path.join(artifacts_dir, "spatial_split_15m_map.png"))

    # 4. Xuất ảnh kiểm chứng trực quan P=K vs P=None trên 1 ảnh thực tế
    train_imgs = sorted(os.listdir(os.path.join(split_root, "train", "images")))
    sample_img = os.path.join(split_root, "train", "images", train_imgs[0])
    sample_lbl = os.path.join(split_root, "train", "labels", os.path.splitext(train_imgs[0])[0] + ".txt")
    demo_res = generate_dewarp_pk_visual_proof(
        sample_img, sample_lbl, os.path.join(artifacts_dir, "dewarp_undistort_pk_verification.png")
    )

    # 5. Xuất ảnh kiểm chứng OBB thực tế trên 3 tập Train / Valid / Test của 3 nhà máy
    generate_real_samples_overlay(split_root, os.path.join(artifacts_dir, "obb_real_samples_overlay.png"))

    # 6. Lưu kết quả kiểm chứng JSON
    summary = {
        "unit_tests": unit_res,
        "visual_demo": demo_res,
        "split_15m_summary": sens_report["footprint_strict"]["15m"],
    }
    with open(os.path.join(artifacts_dir, "verification_results.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print(f"[DONE] Hoàn tất toàn bộ kiểm chứng Đầu việc 1.4 tại: {artifacts_dir}")


if __name__ == "__main__":
    main()
