import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

# Thông số quang học cảm biến theo DATA_CONTRACT.md (Mục 2.1) & header Ortho gốc 4 nhà máy
PLANTS_SPEC = {
    "TN19": {
        "plant_name": "Thuận Nam 19",
        "gpkg": "data/gpkg/thuannam19_completed.gpkg",
        "ortho_tif": "data/raw/TN19_SonarPanel.tif",
        "raw_uav_dir": "data/raw/Dataset gốc/Thuận Nam 19",
        "uav_camera_model": "DJI_ZH20T",
        "ortho_planned_alt_m": 87.0,
        "ortho_gsd_fallback_cm": 2.94,
        "low_planned_alts_m": "31 / 35 / 42",
        "rgb_sensor_w_mm": 6.17,
        "rgb_focal_mm": 4.5,
        "rgb_width_px": 4056,
        "thermal_focal_mm": 13.5,
        "thermal_pitch_um": 12.0,
    },
    "TNDL": {
        "plant_name": "Thuận Nam Đức Long",
        "gpkg": "data/gpkg/thuannamduclong_completed.gpkg",
        "ortho_tif": "data/raw/TNDL_SonarPanelOrthoGeoTIFF.tif",
        "raw_uav_dir": "data/raw/Dataset gốc/Thuận Nam Đức Long",
        "uav_camera_model": "DJI_ZH20T",
        "ortho_planned_alt_m": 87.0,
        "ortho_gsd_fallback_cm": 2.94,
        "low_planned_alts_m": "30 / 35",
        "rgb_sensor_w_mm": 6.17,
        "rgb_focal_mm": 4.5,
        "rgb_width_px": 4056,
        "thermal_focal_mm": 13.5,
        "thermal_pitch_um": 12.0,
    },
    "TT12": {
        "plant_name": "Thiên Tân 1.2",
        "gpkg": "data/gpkg/thientan_completed.gpkg",
        "ortho_tif": "data/raw/TT12_SonarPanelOrthoGeoTIFF.tif",
        "raw_uav_dir": "data/raw/Dataset gốc/Thiên Tân",
        "uav_camera_model": "DJI_ZH20T",
        "ortho_planned_alt_m": 87.0,
        "ortho_gsd_fallback_cm": 2.94,
        "low_planned_alts_m": "39",
        "rgb_sensor_w_mm": 6.17,
        "rgb_focal_mm": 4.5,
        "rgb_width_px": 4056,
        "thermal_focal_mm": 13.5,
        "thermal_pitch_um": 12.0,
    },
    "BIM2": {
        "plant_name": "BIM 2",
        "gpkg": "data/gpkg/BIM2_completed.gpkg",
        "ortho_tif": "data/raw/BIM2_SonarPanelOrthoGeoTIFF.tif",
        "raw_uav_dir": "data/raw/Dataset gốc/BIM2",
        "uav_camera_model": "DJI_M2EA + DJI_P1",
        "ortho_planned_alt_m": 100.0,
        "ortho_gsd_fallback_cm": 1.25,
        "low_planned_alts_m": "20 / 30",
        "rgb_sensor_w_mm": 6.40,
        "rgb_focal_mm": 4.5,
        "rgb_width_px": 8000,
        "thermal_focal_mm": 9.0,
        "thermal_pitch_um": 12.0,
    },
}

XMP_REL_ALT_RE = re.compile(rb'drone-dji:RelativeAltitude="([+-]?[0-9.]+)"')
XMP_RTK_FLAG_RE = re.compile(rb'drone-dji:RtkFlag="(\d+)"', re.ASCII)


def _read_xmp_relative_altitude(jp: Path) -> float | None:
    try:
        with open(jp, "rb") as fh:
            head = fh.read(65536)
        m = XMP_REL_ALT_RE.search(head)
        if not m:
            return None
        val = float(m.group(1))
        return val if val > 1.0 else None
    except Exception:
        return None


def sample_raw_uav_agl(raw_dir: Path, max_per_subfolder: int = 25) -> tuple[str, float | None, float | None]:
    """Đọc mẫu thẻ XMP RelativeAltitude (tối đa `max_per_subfolder` ảnh đầu/thư mục con — khảo sát mẫu, không phải toàn bộ ảnh)."""
    if not raw_dir.exists():
        return "N/A", None, None

    tier_means = []
    all_agls = []
    for sub in sorted([d for d in raw_dir.iterdir() if d.is_dir()]):
        jpgs = sorted(list(sub.glob("*_T.JPG")) + list(sub.glob("*_W.JPG")))[:max_per_subfolder]
        sub_agls = []
        for jp in jpgs:
            val = _read_xmp_relative_altitude(jp)
            if val is not None:
                sub_agls.append(val)
                all_agls.append(val)
        if sub_agls:
            tier_means.append(f"{sub.name}: {np.mean(sub_agls):.2f}m")

    if not all_agls:
        return "N/A", None, None
    return " | ".join(tier_means), float(np.min(all_agls)), float(np.mean(all_agls))


def audit_all():
    rows = []
    for code, cfg in PLANTS_SPEC.items():
        gp = Path(cfg["gpkg"])
        if not gp.exists():
            print(f"[SKIP] Không thấy {gp}")
            continue

        gdf = gpd.read_file(gp, layer="modules")
        epsg = gdf.crs.to_epsg() if gdf.crs else None

        gsd_ortho_cm = cfg["ortho_gsd_fallback_cm"]
        tp = Path(cfg["ortho_tif"])
        if tp.exists():
            with rasterio.open(tp) as src:
                gsd_ortho_cm = round(abs(src.res[0]) * 100.0, 2)

        tier_str, min_agl_m, _ = sample_raw_uav_agl(Path(cfg["raw_uav_dir"]))
        ref_agl = min_agl_m if min_agl_m is not None else float(str(cfg["low_planned_alts_m"]).split("/")[0].strip())

        # GSD RGB tầm thấp (cm/px) & GSD Nhiệt thực tế (cm/px) ở độ cao bay thấp nhất của nhà máy
        gsd_low_rgb_cm = round((ref_agl * cfg["rgb_sensor_w_mm"] * 100.0) / (cfg["rgb_focal_mm"] * cfg["rgb_width_px"]), 3)
        gsd_thermal_cm = round((ref_agl * cfg["thermal_pitch_um"]) / (cfg["thermal_focal_mm"] * 10.0), 3)

        orig_cnt = int((~gdf["is_distorted_recovered"].astype(bool)).sum())
        rec_cnt = int(gdf["is_distorted_recovered"].astype(bool).sum())
        mvt_range = (
            f"{int(gdf['mvt_id'].min())}..{int(gdf['mvt_id'].max())}"
            if "mvt_id" in gdf.columns
            else "N/A"
        )

        rows.append({
            "plant_code": code,
            "plant_name": cfg["plant_name"],
            "uav_camera_model": cfg["uav_camera_model"],
            "crs_epsg": epsg,
            "ortho_planned_alt_m": cfg["ortho_planned_alt_m"],
            "gsd_ortho_rgb_cm": gsd_ortho_cm,
            "low_flight_planned_alt_m": cfg["low_planned_alts_m"],
            "recorded_agl_by_tier": tier_str,
            "min_recorded_agl_m": round(ref_agl, 2),
            "gsd_low_rgb_cm": gsd_low_rgb_cm,
            "gsd_thermal_min_agl_cm": gsd_thermal_cm,
            "blocks": int(gdf["layer"].nunique()),
            "strings": int(gdf.groupby(["layer", "String_ID"]).ngroups),
            "original_qgis_modules": orig_cnt,
            "pca_recovered_modules": rec_cnt,
            "total_completed_modules": int(len(gdf)),
            "unique_module_ids": bool(gdf["module_id"].is_unique),
            "mvt_id_range": mvt_range,
        })

    df = pd.DataFrame(rows)
    print(df.to_string(index=False))
    out = Path("docs/report/task1_1_audit_4plants.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n[OK] Đã lưu bảng kiểm kê 4 trang trại tại: {out}")


if __name__ == "__main__":
    audit_all()
