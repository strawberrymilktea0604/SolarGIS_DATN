from pathlib import Path
import py_compile

import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box
from shapely.strtree import STRtree

from modules.module1_ortho_pipeline.inference.ortho_gpkg_pipeline import (
    _SpatialHashIndex,
    _overlaps_existing,
    _scan_ortho_windows,
)
from spatial_grid_index.index import _compute_row_locked_pca_axis

ROOT = Path(__file__).resolve().parents[3]


def test_pca_fallback_u_westward_not_flipped():
    """Kiểm chứng khi cov_sum == 0 và fallback_u hướng Tây [-1, 0], không bị lật ngược sang Đông."""
    pts = np.array([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0], [3.0, 0.0]], dtype=np.float64)
    row_ids = np.array([1, 1, 1, 1], dtype=np.int64)
    pin_ids = np.array([5, 5, 5, 5], dtype=np.int64)
    west_u = np.array([-1.0, 0.0], dtype=np.float64)

    u = _compute_row_locked_pca_axis(pts, row_ids, pin_ids, fallback_u=west_u)
    assert float(np.dot(u, west_u)) > 0.99, f"Vector bị đảo dấu sai: u={u}"


def test_spatial_hash_overlap_matches_linear_scan():
    """Kiểm chứng _SpatialHashIndex bắt trùng chồng lấn (>15%) và trùng tâm (<0.35m) chính xác."""
    orig_poly = box(0.0, 0.0, 1.0, 2.0)
    orig_geoms = np.array([orig_poly], dtype=object)
    orig_tree = STRtree(orig_geoms)

    h_idx = _SpatialHashIndex(cell_size_m=4.0)
    p_added = box(5.0, 0.0, 6.0, 2.0)
    h_idx.add(p_added)

    cand_overlap = box(5.2, 0.0, 6.2, 2.0)
    assert _overlaps_existing(cand_overlap, orig_tree, orig_geoms, h_idx) is True

    cand_clean = box(8.0, 0.0, 9.0, 2.0)
    assert _overlaps_existing(cand_clean, orig_tree, orig_geoms, h_idx) is False


def test_scan_ortho_windows_prunes_tiles_outside_aoi(tmp_path: Path):
    """Kiểm chứng _scan_ortho_windows cắt tỉa sớm các cửa sổ trượt không giao aoi_union."""
    tif_path = tmp_path / "mini_ortho.tif"
    arr = np.full((3, 1024, 2048), 120, dtype=np.uint8)
    with rasterio.open(
        tif_path,
        "w",
        driver="GTiff",
        height=1024,
        width=2048,
        count=3,
        dtype="uint8",
        crs="EPSG:32649",
        transform=from_origin(268000.0, 1266000.0, 0.01, 0.01),
    ) as dst:
        dst.write(arr)

    class _DummyDetector:
        def __init__(self) -> None:
            self.calls = 0

        def predict(self, _img):
            self.calls += 1
            return np.zeros((0, 4, 2), dtype=np.float32), np.zeros((0,), dtype=np.float32)

    det_full = _DummyDetector()
    _scan_ortho_windows(tif_path, det_full, tile_size=1024, stride=819, aoi_union=None)

    small_aoi = box(268000.5, 1265995.0, 268002.0, 1265999.0)
    det_pruned = _DummyDetector()
    _scan_ortho_windows(tif_path, det_pruned, tile_size=1024, stride=819, aoi_union=small_aoi)

    assert det_full.calls == 6
    assert det_pruned.calls == 1


def test_all_qgis_scripts_compile_cleanly():
    """Kiểm chứng 100% tập lệnh tiện ích QGIS sạch lỗi cú pháp Python."""
    qgis_dir = ROOT / "modules" / "module1_ortho_pipeline" / "scripts" / "QGIS"
    py_files = sorted(qgis_dir.rglob("*.py"))
    assert len(py_files) >= 12
    for py_file in py_files:
        py_compile.compile(str(py_file), doraise=True)


def test_week6_failure_audit_to_row():
    """Chặn hồi quy P1: TileFailureAudit.to_row() tồn tại và trả đủ khóa cho DataFrame."""
    import importlib.util
    import sys

    script_path = ROOT / "modules" / "module1_ortho_pipeline" / "scripts" / "14_week6_failure_cases_analysis.py"
    spec = importlib.util.spec_from_file_location("m1_w6_fail", script_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["m1_w6_fail"] = mod
    spec.loader.exec_module(mod)

    audit = mod.TileFailureAudit(
        stem="TN19_tile_001",
        plant_code="TN19",
        image_path=Path("TN19_tile_001.png"),
        n_gt=100,
        n_distorted_gt=5,
        n_pred=98,
        tp_total=95,
        tp_distorted=3,
        fn_seamline_severe=2,
        fn_seamline_low_iou=1,
        fn_boundary_truncation=1,
        fn_interior_contrast=1,
        fp_boundary_partial=2,
        fp_localization_jitter=1,
        fp_background_mimicry=0,
        gt_polys=[],
        gt_flags=[],
        gt_matched=[],
        pred_polys=[],
        pred_matched=[],
    )
    row = audit.to_row()
    assert row["plant_code"] == "TN19"
    assert row["fn_total"] == 5
    assert row["fp_total"] == 3
    assert row["fn_seamline_total"] == 3
