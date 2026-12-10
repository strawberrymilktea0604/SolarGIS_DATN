from pathlib import Path
import subprocess
import sys

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _p in (str(_REPO_ROOT), str(_REPO_ROOT / "packages" / "spatial_grid_index")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Polygon, box

from modules.module1_ortho_pipeline.inference.ortho_gpkg_pipeline import (
    complete_gpkg_with_spatial_index,
    load_and_normalize_gpkg,
)
from spatial_grid_index import SpatialGridIndex


def _make_rect_poly(cx: float, cy: float, w: float = 0.95, h: float = 1.95) -> Polygon:
    return box(cx - w * 0.5, cy - h * 0.5, cx + w * 0.5, cy + h * 0.5)


def test_ortho_gpkg_pipeline_has_no_pytorch_dependency():
    code = (
        "import sys; "
        "import modules.module1_ortho_pipeline.inference.ortho_gpkg_pipeline; "
        "assert 'torch' not in sys.modules, 'torch must not be imported'; "
        "assert 'ultralytics' not in sys.modules, 'ultralytics must not be imported'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_synthetic_gap_recovery_marks_is_distorted_recovered(tmp_path: Path):
    du, dv = 1.13, 2.27
    base_x, base_y = 265000.0, 1263000.0
    missing_slots = {(2, 5), (2, 6), (2, 7)}

    rows = []
    all_centers = []
    for r in range(1, 5):
        for c in range(1, 13):
            cx = base_x + (c - 1) * du
            cy = base_y + (r - 1) * dv
            all_centers.append((cx, cy))
            if (r, c) in missing_slots:
                continue
            rows.append(
                {
                    "ID_Pin": c,
                    "Row_ID": r,
                    "Tam_X": cx,
                    "Tam_Y": cy,
                    "layer": "Block1",
                    "path": "",
                    "String_ID": "string1",
                    "module_id": f"tn19_block1_string1_r{r}_{c:05d}",
                    "geometry": _make_rect_poly(cx, cy),
                }
            )

    in_gpkg = tmp_path / "synthetic_master.gpkg"
    out_gpkg = tmp_path / "synthetic_completed.gpkg"
    aoi_poly = box(base_x - 3.0, base_y - 3.0, base_x + 12 * du + 3.0, base_y + 4 * dv + 3.0)

    gdf_master = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:32649")
    gdf_master.to_file(in_gpkg, layer="modules", driver="GPKG")
    gpd.GeoDataFrame({"name": ["aoi"]}, geometry=[aoi_poly], crs="EPSG:32649").to_file(
        in_gpkg, layer="aoi_boundary", driver="GPKG"
    )

    gdf_in, aoi_gdf = load_and_normalize_gpkg(in_gpkg, "TN19")
    assert len(gdf_in) == 45
    assert not gdf_in["is_distorted_recovered"].any()

    rng = np.random.default_rng(123)
    noisy_centers = np.asarray(all_centers, dtype=np.float64) + rng.normal(0.0, 0.04, size=(len(all_centers), 2))
    pred_gdf = gpd.GeoDataFrame(
        {
            "Tam_X": noisy_centers[:, 0],
            "Tam_Y": noisy_centers[:, 1],
            "confidence": np.full(len(noisy_centers), 0.91, dtype=np.float64),
            "geometry": [_make_rect_poly(x, y) for x, y in noisy_centers],
        },
        geometry="geometry",
        crs="EPSG:32649",
    )

    out_gdf, info = complete_gpkg_with_spatial_index(
        plant_code="TN19",
        gdf_in=gdf_in,
        aoi_gdf=aoi_gdf,
        pred_gdf=pred_gdf,
        output_gpkg=out_gpkg,
        min_conf_for_recovery=0.40,
    )

    assert out_gpkg.exists()
    assert info["recovered_new_modules"] == 3
    assert info["output_total_modules"] == 48
    assert info["snapped_collinearity_rms_cm"] <= 0.01

    reloaded = gpd.read_file(out_gpkg, layer="modules")
    assert len(reloaded) == 48
    assert int(reloaded["is_distorted_recovered"].astype(bool).sum()) == 3
    assert reloaded["module_id"].is_unique
    assert reloaded["mvt_id"].is_unique
    assert (reloaded["mvt_id"] > 0).all()

    # Kiểm chứng tương thích ngược trực tiếp với SpatialGridIndex
    sgi_out = SpatialGridIndex.from_geodataframe("TN19", reloaded)
    assert len(sgi_out.get_candidates_in_radius("TN19", base_x + 5 * du, base_y + 1 * dv, radius_m=0.6)) == 1


@pytest.mark.skipif(
    not Path("data/artifacts/ai1_onnx_completed/tn19_onnx_completed.gpkg").exists(),
    reason="Chưa chạy pipeline ONNX thực tế trên TN19",
)
def test_tn19_onnx_completed_gpkg_contract():
    out_p = Path("data/artifacts/ai1_onnx_completed/tn19_onnx_completed.gpkg")
    gdf = gpd.read_file(out_p, layer="modules")
    assert gdf.crs.to_epsg() == 32649
    assert len(gdf) > 36544
    assert int(gdf["is_distorted_recovered"].astype(bool).sum()) > 0
    assert gdf["module_id"].is_unique
    assert gdf["mvt_id"].is_unique
