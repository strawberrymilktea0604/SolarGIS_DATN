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
    assert cands[0].corners_utm.shape == (4, 2)
    # Kiểm chứng thứ tự chuẩn [TL, TR, BR, BL] trên hệ trục Đông-Tây (u ≈ +X, v ≈ +Y)
    tl, tr, br, bl = cands[0].corners_utm
    assert tl[1] > bl[1] and tr[1] > br[1], "TL/TR phải nằm phía trên BL/BR theo trục v"
    assert tr[0] > tl[0] and br[0] > bl[0], "TR/BR phải nằm bên phải TL/BL theo trục u"

    lms = idx.get_block_string_boundary_landmarks("TN19", (265360.0, 1263600.0, 265900.0, 1263900.0))
    assert len(lms) > 0
    assert isinstance(lms[0], BoundaryLandmark)


def test_mass_spring_refine_contract():
    idx = SpatialGridIndex(str(GPKG_DIR))
    pts = np.array([[0.0, 0.0], [2.05, 0.02], [3.80, -0.01]], dtype=np.float64)
    edges = [(0, 1, "ALONG_U"), (1, 2, "ALONG_U")]
    refined = idx.mass_spring_refine("TN19", pts, edges)
    assert refined.shape == pts.shape
    assert np.isfinite(refined).all()