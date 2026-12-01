from pathlib import Path
import geopandas as gpd
import pandas as pd
import rasterio

PLANTS = {
    "TN19": ("data/gpkg/thuannam19_completed.gpkg", "data/raw/TN19_SonarPanel.tif", "DJI Zenmuse H20T", 87.0),
    "TNDL": ("data/gpkg/thuannamduclong_completed.gpkg", "data/raw/TNDL_SonarPanelOrthoGeoTIFF.tif", "DJI Zenmuse H20T", 87.0),
    "TT12": ("data/gpkg/thientan_completed.gpkg", "data/raw/TT12_SonarPanelOrthoGeoTIFF.tif", "DJI Zenmuse H20T", 87.0),
    "BIM2": ("data/gpkg/BIM2_completed.gpkg", "data/raw/BIM2_SonarPanelOrthoGeoTIFF.tif", "DJI M2EA + P1", 100.0),
}

def audit_all():
    rows = []
    for code, (gpkg_str, tif_str, camera, alt_m) in PLANTS.items():
        gp = Path(gpkg_str)
        if not gp.exists():
            print(f"[SKIP] Không thấy {gp}")
            continue
        gdf = gpd.read_file(gp, layer="modules")
        gsd_cm, width, height = None, None, None
        tp = Path(tif_str)
        if tp.exists():
            with rasterio.open(tp) as src:
                gsd_cm = round(abs(src.res[0]) * 100.0, 2)
                width, height = src.width, src.height

        rows.append({
            "plant_code": code,
            "camera": camera,
            "altitude_m": alt_m,
            "epsg": gdf.crs.to_epsg() if gdf.crs else None,
            "ortho_px": f"{width}x{height}" if width else "N/A",
            "gsd_rgb_cm": gsd_cm,
            "blocks": gdf["layer"].nunique(),
            "strings": gdf.groupby(["layer", "String_ID"]).ngroups,
            "total_modules": len(gdf),
            "unique_ids": int(gdf["module_id"].is_unique),
        })

    df = pd.DataFrame(rows)
    print(df.to_string(index=False))
    out = Path("docs/report/task1_1_audit_4plants.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\nĐã lưu bảng kiểm kê tại: {out}")

if __name__ == "__main__":
    audit_all()