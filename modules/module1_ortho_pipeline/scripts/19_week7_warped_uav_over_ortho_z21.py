#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
19_week7_warped_uav_over_ortho_z21.py (Tuần 7 — Đầu việc 7.0B-Geo / TV1)

Xuất bộ ảnh kiểm chứng trực quan Tầng 1:
  - Phủ ảnh lẻ UAV RGB (_W.JPG) đã warp qua mô hình vật lý `build_pinhole_prior_px_to_utm`
    + tinh chỉnh tương quan `CLAHE+Sobel NCC` + `ECC Affine` đè trực tiếp lên nền Ortho Z21
    trích từ `.pmtiles` theo 2 chế độ: Alpha 50% và Checkerboard (64x64 px).
  - Khoanh nổi đa giác `module_id` đích từ bộ .gpkg chuẩn V3.
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image
from pyproj import Transformer

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from modules.module2_uav_thermal_ai.mapping.strip_homography import (
    build_pinhole_prior_px_to_utm,
)
from modules.module2_uav_thermal_ai.mapping.verify_task5_2_hungarian_multiview import (
    _SimplePMTilesV3,
    _build_ortho_struct_feature,
    _match_uav_ncc_and_ecc,
    _stitch_pmtiles_canvas,
)

SAMPLES_ROOT = REPO_ROOT / "data" / "raw" / "uav_overlay_samples"
ARTIFACTS_DIR = REPO_ROOT / "data" / "artifacts"
GPKG_DIR = REPO_ROOT / "data" / "gpkg"
OUT_DIR = REPO_ROOT / "docs" / "report" / "module-1" / "task7_0b_non_iid_and_visual_overlay"
CASES_DIR = OUT_DIR / "figures" / "overlay_cases"
METRICS_DIR = OUT_DIR / "metrics"
FIGURES_DIR = OUT_DIR / "figures"

PMTILES_MAP = {
    "TN19": ARTIFACTS_DIR / "tn19_ortho.pmtiles",
    "BIM2": ARTIFACTS_DIR / "bim2_ortho.pmtiles",
    "TNDL": ARTIFACTS_DIR / "tndl_ortho.pmtiles",
    "TT12": ARTIFACTS_DIR / "tt12_ortho.pmtiles",
}

GPKG_MAP = {
    "TN19": GPKG_DIR / "thuannam19_completed.gpkg",
    "BIM2": GPKG_DIR / "BIM2_completed.gpkg",
    "TNDL": GPKG_DIR / "thuannamduclong_completed.gpkg",
    "TT12": GPKG_DIR / "thientan_completed.gpkg",
}

CAMERA_MAP = {
    "TN19": "DJI_ZH20T",
    "BIM2": "DJI_M2EA",
    "TNDL": "DJI_ZH20T",
    "TT12": "DJI_ZH20T",
}

SELECTED_CASES = [
    ("TN19", "DJI_20260411083008_0068_W.JPG"),
    ("TN19", "DJI_20260411083012_0070_W.JPG"),
    ("BIM2", "DJI_0047_W.JPG"),
    ("BIM2", "DJI_0049_W.JPG"),
    ("TNDL", "DJI_20260411145705_0001_W.JPG"),
    ("TNDL", "DJI_20260411145721_0009_W.JPG"),
    ("TT12", "DJI_20260412085447_0002_W.JPG"),
    ("TT12", "DJI_20260412085449_0003_W.JPG"),
]

TF_WGS_TO_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32649", always_xy=True)
TF_3857_TO_UTM = Transformer.from_crs("EPSG:3857", "EPSG:32649", always_xy=True)


def parse_xmp_metadata(img_path: Path) -> dict[str, float]:
    raw = img_path.read_bytes()
    xmp_m = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", raw, re.S)
    xmp = xmp_m.group(0).decode("utf-8", "ignore") if xmp_m else ""

    def _get(key: str, default: float = 0.0) -> float:
        m = re.search(rf'{key}="([^"]+)"', xmp)
        return float(m.group(1)) if m else default

    with Image.open(img_path) as im:
        w, h = im.size

    return {
        "width": float(w),
        "height": float(h),
        "lat": _get("GpsLatitude"),
        "lon": _get("GpsLongitude"),
        "alt_m": _get("RelativeAltitude", 31.0),
        "lrf_m": _get("LRFTargetDistance", 0.0),
        "yaw_deg": _get("GimbalYawDegree", 0.0),
        "pitch_deg": _get("GimbalPitchDegree", -90.0),
    }


def build_checkerboard(img_a: np.ndarray, img_b: np.ndarray, block_px: int = 64) -> np.ndarray:
    h, w = img_a.shape[:2]
    yy, xx = np.indices((h, w))
    mask = (((yy // block_px) + (xx // block_px)) % 2) == 0
    out = img_b.copy()
    out[mask] = img_a[mask]
    return out


def _geom_to_crop_pts(
    geom,
    h_utm_to_patch: np.ndarray,
    x1: int,
    y1: int,
) -> np.ndarray:
    coords = np.array(list(geom.exterior.coords), dtype=np.float64)
    hom = np.hstack([coords, np.ones((len(coords), 1))]) @ h_utm_to_patch.T
    pxs = hom[:, :2] / hom[:, 2:3]
    pxs[:, 0] -= x1
    pxs[:, 1] -= y1
    return pxs


def _refine_uav_alignment_ecc(
    uav_bgr: np.ndarray,
    uav_pre: np.ndarray,
    mask_pre: np.ndarray,
    mask_eroded: np.ndarray,
    xs_p: np.ndarray,
    ys_p: np.ndarray,
    canvas_bgr: np.ndarray,
    h_exif_uav_to_patch: np.ndarray,
    mpp_utm: float,
    side: int,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    # Tinh chỉnh 2 tầng chống góc đen & chống loại nhầm hàng pin tuần hoàn:
    # (1) Masked NCC tìm dịch chuyển thô ±6.5m -> (2) ECC Euclidean (khóa góc yaw) -> (3) ECC Affine
    f_uav = _build_ortho_struct_feature(uav_pre)
    f_can = _build_ortho_struct_feature(canvas_bgr)

    # Cắt patch trung tâm nằm trọn trong ảnh UAV (tránh 4 góc đen khi ảnh xoay -42 độ như TNDL 0001)
    cy_u, cx_u = int(np.mean(ys_p)), int(np.mean(xs_p))
    half_box = max(90, int(min(xs_p.max() - xs_p.min(), ys_p.max() - ys_p.min()) * 0.24))
    tx1, tx2 = max(0, cx_u - half_box), min(side, cx_u + half_box)
    ty1, ty2 = max(0, cy_u - half_box), min(side, cy_u + half_box)
    max_shift_px = int(math.ceil(6.5 / max(mpp_utm, 1e-4)))
    rx1, ry1 = max(0, tx1 - max_shift_px), max(0, ty1 - max_shift_px)
    rx2, ry2 = min(side, tx2 + max_shift_px), min(side, ty2 + max_shift_px)

    dx0, dy0 = 0.0, 0.0
    tmpl = f_uav[ty1:ty2, tx1:tx2]
    roi = f_can[ry1:ry2, rx1:rx2]
    if roi.shape[0] > tmpl.shape[0] and roi.shape[1] > tmpl.shape[1]:
        res_map = cv2.matchTemplate(roi, tmpl, cv2.TM_CCOEFF_NORMED)
        _, _, _, max_loc = cv2.minMaxLoc(res_map)
        dx0 = float((rx1 + max_loc[0]) - tx1)
        dy0 = float((ry1 + max_loc[1]) - ty1)

    warp_mat = np.array([[1.0, 0.0, dx0], [0.0, 1.0, dy0]], dtype=np.float32)
    ecc_cc = 0.0
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 80, 1e-4)
    for motion in (cv2.MOTION_EUCLIDEAN, cv2.MOTION_AFFINE):
        try:
            cc_val, warp_mat = cv2.findTransformECC(
                f_uav, f_can, warp_mat, motion, crit, inputMask=mask_eroded, gaussFiltSize=5
            )
            ecc_cc = float(cc_val)
        except cv2.error:
            pass

    if ecc_cc >= 0.15:
        h_delta = np.vstack([warp_mat.astype(np.float64), [0.0, 0.0, 1.0]])
        h_final_uav_to_patch = h_delta @ h_exif_uav_to_patch
        h_final_uav_to_patch /= h_final_uav_to_patch[2, 2]
        shift_px = float(math.hypot(float(warp_mat[0, 2]), float(warp_mat[1, 2])))
        warped_uav = cv2.warpPerspective(uav_bgr, h_final_uav_to_patch, (side, side), flags=cv2.INTER_AREA)
        warped_mask = cv2.warpPerspective(
            np.full(uav_bgr.shape[:2], 255, dtype=np.uint8),
            h_final_uav_to_patch,
            (side, side),
            flags=cv2.INTER_NEAREST,
        ) > 128
    else:
        shift_px = 0.0
        warped_uav = uav_pre
        warped_mask = mask_pre > 128

    return warped_uav, warped_mask, ecc_cc, shift_px


def _extract_target_and_context_polygons(
    gdf_modules: gpd.GeoDataFrame,
    x_utm_c: float,
    y_utm_c: float,
    h_utm_to_patch: np.ndarray,
    x1: int,
    y1: int,
) -> tuple[str, np.ndarray | None, list[np.ndarray], int]:
    # Tìm đa giác module_id đích gần tâm ảnh UAV nhất trong .gpkg chuẩn V3
    sub = gdf_modules.cx[x_utm_c - 22.0 : x_utm_c + 22.0, y_utm_c - 22.0 : y_utm_c + 22.0].copy()
    if len(sub) == 0:
        return "N/A", None, [], 0

    cents = sub.geometry.centroid
    sub["dist_c"] = np.hypot(cents.x - x_utm_c, cents.y - y_utm_c)
    sub = sub.sort_values("dist_c")
    target_row = sub.iloc[0]
    target_module_id = str(target_row.get("module_id", "UNKNOWN"))
    target_poly_px = _geom_to_crop_pts(target_row.geometry, h_utm_to_patch, x1, y1)
    context_polys_px = [
        _geom_to_crop_pts(r.geometry, h_utm_to_patch, x1, y1)
        for _, r in sub.iloc[1:25].iterrows()
    ]
    return target_module_id, target_poly_px, context_polys_px, int(len(sub))


@dataclass(frozen=True)
class _OverlayVisuals:
    crop_ortho: np.ndarray
    alpha_50: np.ndarray
    checker: np.ndarray
    target_module_id: str
    target_poly_px: np.ndarray | None
    context_polys_px: list[np.ndarray]


@dataclass(frozen=True)
class _OverlayMetadata:
    zoom: int
    plant_code: str
    img_path: Path
    alt_m: float
    ecc_cc: float
    shift_px: float
    mpp_utm: float


def _save_overlay_triptych(
    out_fig: Path,
    visuals: _OverlayVisuals,
    info: _OverlayMetadata,
) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15.0, 5.1), dpi=260)
    panels = [
        (cv2.cvtColor(visuals.crop_ortho, cv2.COLOR_BGR2RGB), f"(1) Nền Ortho Z{info.zoom} (.pmtiles) + Target"),
        (cv2.cvtColor(visuals.alpha_50, cv2.COLOR_BGR2RGB), "(2) Phủ Warped UAV RGB (Alpha 50%)"),
        (cv2.cvtColor(visuals.checker, cv2.COLOR_BGR2RGB), "(3) Đối chiếu Bàn cờ Checkerboard (64×64 px)"),
    ]
    for idx_ax, (ax, (rgb_img, title)) in enumerate(zip(axes, panels)):
        ax.imshow(rgb_img)
        if idx_ax == 0:
            for cp in visuals.context_polys_px:
                ax.plot(cp[:, 0], cp[:, 1], color="#38BDF8", linewidth=0.75, alpha=0.65)
        if visuals.target_poly_px is not None:
            ax.plot(visuals.target_poly_px[:, 0], visuals.target_poly_px[:, 1], color="#F43F5E", linewidth=2.2)
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.axis("off")

    fig.suptitle(
        f"{info.plant_code} ({info.alt_m:.1f}m) | {info.img_path.name} | Target: {visuals.target_module_id} | "
        f"ECC={info.ecc_cc:.3f}, Δshift={info.shift_px:.1f} px (~{info.shift_px * info.mpp_utm * 100:.0f} cm)",
        fontsize=10.5,
        fontweight="bold",
        y=0.97,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.92])
    fig.savefig(out_fig, dpi=260)
    plt.close(fig)


def register_and_render_case(
    plant_code: str,
    img_path: Path,
    pm: _SimplePMTilesV3,
    gdf_modules: gpd.GeoDataFrame,
    zoom: int = 21,
    radius_tiles: int = 3,
) -> dict[str, object] | None:
    meta = parse_xmp_metadata(img_path)
    if math.isclose(meta["lat"], 0.0, abs_tol=1e-9) or math.isclose(meta["lon"], 0.0, abs_tol=1e-9):
        return None

    x_utm_c, y_utm_c = TF_WGS_TO_UTM.transform(meta["lon"], meta["lat"])
    n_tiles = 1 << zoom
    xt = int((meta["lon"] + 180.0) / 360.0 * n_tiles)
    yt = int((1.0 - math.asinh(math.tan(math.radians(meta["lat"]))) / math.pi) / 2.0 * n_tiles)

    canvas_bgr = _stitch_pmtiles_canvas(pm, zoom, xt, yt, radius_tiles=radius_tiles)
    if canvas_bgr is None:
        return None
    side = canvas_bgr.shape[0]

    # Phép biến đổi chính xác giữa pixel canvas Z21 và hệ UTM EPSG:32649
    origin_m = 20037508.342789244
    tile_span_m = 2.0 * origin_m / n_tiles
    x0_3857 = -origin_m + (xt - radius_tiles) * tile_span_m
    y0_3857 = origin_m - (yt - radius_tiles) * tile_span_m
    mpp_3857 = tile_span_m / 256.0
    pts_px = np.array([[0.0, 0.0], [side, 0.0], [side, side], [0.0, side]], dtype=np.float64)
    pts_utm = np.array(
        [TF_3857_TO_UTM.transform(x0_3857 + px * mpp_3857, y0_3857 - py * mpp_3857) for px, py in pts_px],
        dtype=np.float64,
    )
    h_utm_to_patch, _ = cv2.findHomography(pts_utm, pts_px)
    if h_utm_to_patch is None:
        return None
    mpp_utm = float(np.linalg.norm(pts_utm[1] - pts_utm[0]) / side)

    # Tiền chiếu vật lý chuẩn xác từ EXIF gốc bằng hàm đã hiệu chuẩn thực địa
    alt_eff = meta["lrf_m"] if 10.0 <= meta["lrf_m"] <= 80.0 else meta["alt_m"]
    h_exif_px_to_utm = build_pinhole_prior_px_to_utm(
        rgb_size=(int(meta["width"]), int(meta["height"])),
        gps_x_utm=x_utm_c,
        gps_y_utm=y_utm_c,
        altitude_m=float(alt_eff),
        gimbal_yaw_deg=meta["yaw_deg"],
        camera_model=CAMERA_MAP[plant_code],
        dewarp_params=None,
    )
    h_exif_uav_to_patch = h_utm_to_patch @ h_exif_px_to_utm
    h_exif_uav_to_patch /= h_exif_uav_to_patch[2, 2]

    uav_bgr = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
    if uav_bgr is None:
        return None

    uav_pre = cv2.warpPerspective(uav_bgr, h_exif_uav_to_patch, (side, side), flags=cv2.INTER_AREA)
    mask_pre = cv2.warpPerspective(
        np.full(uav_bgr.shape[:2], 255, dtype=np.uint8),
        h_exif_uav_to_patch,
        (side, side),
        flags=cv2.INTER_NEAREST,
    )
    mask_eroded = cv2.erode(mask_pre, np.ones((9, 9), np.uint8))
    ys_p, xs_p = np.nonzero(mask_eroded > 0)
    if len(xs_p) < 1000:
        return None

    warped_uav, warped_mask, ecc_cc, shift_px = _refine_uav_alignment_ecc(
        uav_bgr, uav_pre, mask_pre, mask_eroded, xs_p, ys_p, canvas_bgr, h_exif_uav_to_patch, mpp_utm, side
    )

    ys, xs = np.nonzero(warped_mask)
    if len(xs) == 0:
        return None
    pad = 50
    x1, x2 = max(0, int(xs.min()) - pad), min(side, int(xs.max()) + pad)
    y1, y2 = max(0, int(ys.min()) - pad), min(side, int(ys.max()) + pad)

    crop_ortho = canvas_bgr[y1:y2, x1:x2]
    crop_uav = warped_uav[y1:y2, x1:x2]
    crop_mask = warped_mask[y1:y2, x1:x2]

    alpha_50 = crop_ortho.copy()
    alpha_50[crop_mask] = cv2.addWeighted(crop_ortho, 0.50, crop_uav, 0.50, 0.0)[crop_mask]

    checker_raw = build_checkerboard(crop_uav, crop_ortho, block_px=64)
    checker = crop_ortho.copy()
    checker[crop_mask] = checker_raw[crop_mask]

    target_module_id, target_poly_px, context_polys_px, n_panels_in_crop = (
        _extract_target_and_context_polygons(gdf_modules, x_utm_c, y_utm_c, h_utm_to_patch, x1, y1)
    )

    case_stem = f"{plant_code}_{img_path.stem}"
    out_fig = CASES_DIR / f"{case_stem}.png"
    _save_overlay_triptych(
        out_fig,
        _OverlayVisuals(
            crop_ortho=crop_ortho,
            alpha_50=alpha_50,
            checker=checker,
            target_module_id=target_module_id,
            target_poly_px=target_poly_px,
            context_polys_px=context_polys_px,
        ),
        _OverlayMetadata(
            zoom=zoom,
            plant_code=plant_code,
            img_path=img_path,
            alt_m=meta["alt_m"],
            ecc_cc=ecc_cc,
            shift_px=shift_px,
            mpp_utm=mpp_utm,
        ),
    )

    return {
        "plant_code": plant_code,
        "image_name": img_path.name,
        "altitude_m": round(meta["alt_m"], 2),
        "pitch_deg": round(meta["pitch_deg"], 2),
        "yaw_deg": round(meta["yaw_deg"], 2),
        "target_module_id": target_module_id,
        "n_panels_in_crop": n_panels_in_crop,
        "ecc_cc": round(ecc_cc, 4),
        "shift_px": round(shift_px, 2),
        "shift_cm": round(shift_px * mpp_utm * 100.0, 1),
        "output_figure": str(out_fig.relative_to(REPO_ROOT)).replace("\\", "/"),
    }


def build_summary_gallery(records: list[dict[str, object]], gallery_path: Path) -> None:
    if not records:
        return
    best_by_plant = {}
    for r in records:
        p = r["plant_code"]
        if p not in best_by_plant or float(r["ecc_cc"]) > float(best_by_plant[p]["ecc_cc"]):
            best_by_plant[p] = r

    chosen = [best_by_plant[p] for p in ("TN19", "BIM2", "TNDL", "TT12") if p in best_by_plant]
    fig, axes = plt.subplots(len(chosen), 1, figsize=(14.5, 4.4 * len(chosen)), dpi=220)
    if len(chosen) == 1:
        axes = [axes]
    for ax, rec in zip(axes, chosen):
        im = plt.imread(REPO_ROOT / rec["output_figure"])
        ax.imshow(im)
        ax.axis("off")
    plt.tight_layout()
    fig.savefig(gallery_path, dpi=220)
    plt.close(fig)


def main() -> None:
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    METRICS_DIR.mkdir(parents=True, exist_ok=True)

    pm_cache: dict[str, _SimplePMTilesV3] = {}
    gdf_cache: dict[str, gpd.GeoDataFrame] = {}
    records: list[dict[str, object]] = []

    for plant_code, img_name in SELECTED_CASES:
        img_path = SAMPLES_ROOT / plant_code / img_name
        if not img_path.exists():
            print(f"[SKIP] Khong tim thay anh: {img_path}")
            continue
        if plant_code not in pm_cache:
            pm_cache[plant_code] = _SimplePMTilesV3(PMTILES_MAP[plant_code])
            gdf_cache[plant_code] = gpd.read_file(GPKG_MAP[plant_code], layer="modules")

        rec = register_and_render_case(
            plant_code=plant_code,
            img_path=img_path,
            pm=pm_cache[plant_code],
            gdf_modules=gdf_cache[plant_code],
        )
        if rec is not None:
            records.append(rec)
            print(f"[OK] {rec['plant_code']} | {rec['image_name']} | Target={rec['target_module_id']} | ECC={rec['ecc_cc']} | shift={rec['shift_cm']} cm")

    for pm in pm_cache.values():
        pm.close()

    df = pd.DataFrame(records)
    csv_out = METRICS_DIR / "visual_overlay_cases_summary.csv"
    df.to_csv(csv_out, index=False, encoding="utf-8-sig")

    gallery_out = FIGURES_DIR / "fig2_warped_uav_over_ortho_z21_gallery.png"
    build_summary_gallery(records, gallery_out)

    print(f"\n=== HOAN THANH 7.0B.2 ({len(records)} ca doi chieu Warped UAV over Ortho Z21) ===")
    print(f"Saved CSV: {csv_out}")
    print(f"Saved Gallery: {gallery_out}")


if __name__ == "__main__":
    main()