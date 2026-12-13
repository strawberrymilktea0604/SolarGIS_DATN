from pathlib import Path
import numpy as np
import pytest
from spatial_grid_index import BoundaryLandmark, ModuleCandidate, SpatialGridIndex

GPKG_DIR = Path("data/gpkg")


@pytest.mark.skipif(not (GPKG_DIR / "thuannam19_completed.gpkg").exists(), reason="Chưa có file .gpkg local")
def test_tn19_candidates_and_landmarks():
    idx = SpatialGridIndex(str(GPKG_DIR))

    # Tọa độ thực tế của 1 tấm pin trong Block1 string4 (Thuận Nam 19)
    cands = idx.get_candidates_in_radius("TN19", 265429.24, 1263838.17, radius_m=1.0)
    assert len(cands) >= 1
    assert isinstance(cands[0], ModuleCandidate)
    assert cands[0].module_id.startswith("tn19_")
    assert cands[0].block_code == cands[0].block_code.lower(), "block_code phải chuẩn hóa chữ thường đồng nhất với PostGIS"
    assert cands[0].corners_utm.shape == (4, 2)
    # Kiểm chứng thứ tự chuẩn [TL, TR, BR, BL] trên hệ trục Đông-Tây (u ≈ +X, v ≈ +Y)
    tl, tr, br, bl = cands[0].corners_utm
    assert tl[1] > bl[1], "TL phải nằm phía trên BL theo trục v"
    assert tr[1] > br[1], "TR phải nằm phía trên BR theo trục v"
    assert tr[0] > tl[0], "TR phải nằm bên phải TL theo trục u"
    assert br[0] > bl[0], "BR phải nằm bên phải BL theo trục u"

    lms = idx.get_block_string_boundary_landmarks("TN19", (265360.0, 1263600.0, 265900.0, 1263900.0))
    assert len(lms) > 0
    assert isinstance(lms[0], BoundaryLandmark)
    assert all(lm.block_code == lm.block_code.lower() for lm in lms)
    # Kiểm chứng khóa hướng PCA: với mọi cụm có đủ START và END, pin_index_anchor(START) <= pin_index_anchor(END)
    pairs = {}
    for lm in lms:
        if lm.landmark_id.endswith("_START"):
            pairs.setdefault(lm.landmark_id[:-6], {})["START"] = lm.pin_index_anchor
        elif lm.landmark_id.endswith("_END"):
            pairs.setdefault(lm.landmark_id[:-4], {})["END"] = lm.pin_index_anchor
    complete_pairs = [p for p in pairs.values() if "START" in p and "END" in p]
    assert len(complete_pairs) > 0
    assert all(p["START"] <= p["END"] for p in complete_pairs)


def test_mass_spring_refine_contract():
    idx = SpatialGridIndex(str(GPKG_DIR))
    pts = np.array([[0.0, 0.0], [2.05, 0.02], [3.80, -0.01]], dtype=np.float64)
    edges = [(0, 1, "ALONG_U"), (1, 2, "ALONG_U")]
    refined = idx.mass_spring_refine("TN19", pts, edges)
    assert refined.shape == pts.shape
    assert np.isfinite(refined).all()


def test_postgis_dsn_detection_and_loader(monkeypatch):
    import geopandas as gpd
    from shapely.geometry import box as shapely_box

    idx = SpatialGridIndex("postgresql://solargis:pass@localhost:5432/solargis_db")
    assert idx._is_postgis_dsn() is True
    assert SpatialGridIndex(str(GPKG_DIR))._is_postgis_dsn() is False

    mock_gdf = gpd.GeoDataFrame(
        {
            "module_id": ["tn19_b1_s1_00001", "tn19_b1_s1_00002"],
            "mvt_id": [1, 2],
            "layer": ["Block1", "Block1"],
            "String_ID": ["string1", "string1"],
            "Row_ID": [1, 1],
            "ID_Pin": [1, 2],
            "Tam_X": [265429.0, 265431.0],
            "Tam_Y": [1263838.0, 1263838.0],
        },
        geometry=[
            shapely_box(265428.5, 1263837.5, 265429.5, 1263838.5),
            shapely_box(265430.5, 1263837.5, 265431.5, 1263838.5),
        ],
        crs="EPSG:32649",
    )
    monkeypatch.setattr(idx, "_load_plant_from_postgis", lambda code: mock_gdf)
    cands = idx.get_candidates_in_radius("TN19", 265429.0, 1263838.0, radius_m=1.0)
    assert len(cands) == 1
    assert cands[0].module_id == "tn19_b1_s1_00001"
    assert cands[0].mvt_id == 1
    assert cands[0].block_code == "block1"