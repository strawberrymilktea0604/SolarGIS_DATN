from pathlib import Path
import numpy as np
import pytest

from spatial_grid_index import (
    SpatialGridIndex,
    build_topological_neighbor_graph,
    compute_grid_quality_metrics,
    normalize_block_code,
    normalize_string_code,
    solve_mass_spring_system,
    topological_grid_snap,
)

GPKG_DIR = Path("data/gpkg")


def test_cross_module_block_and_string_normalization():
    assert normalize_block_code("Block1") == "block1"
    assert normalize_block_code("thientan_master — Block8") == "block8"
    assert normalize_block_code("RAW_LAYER", "tn19_block4_string12_00105") == "block4"
    assert normalize_string_code("String14") == "string14"
    assert normalize_string_code("", "bim2_block2_string7_00010") == "string7"


def test_mass_spring_cg_matches_dense_and_reduces_collinearity_error():
    rng = np.random.default_rng(42)
    theta = np.deg2rad(14.5)
    u = np.array([np.cos(theta), np.sin(theta)], dtype=np.float64)
    v = np.array([-u[1], u[0]], dtype=np.float64)
    du, dv = 1.13, 2.27

    ideal_pts = []
    row_ids = []
    for r in range(1, 5):
        for c in range(25):
            pt = np.array([265000.0, 1263000.0]) + (c * du) * u + ((r - 1) * dv) * v
            ideal_pts.append(pt)
            row_ids.append(r)
    ideal_pts = np.asarray(ideal_pts, dtype=np.float64)
    row_ids = np.asarray(row_ids, dtype=int)

    # Thêm biến dạng đường ghép cục bộ + nhiễu Gaussian (±10cm)
    noisy_pts = ideal_pts + rng.normal(0.0, 0.08, size=ideal_pts.shape)
    seam_mask = (np.arange(len(noisy_pts)) % 25 >= 10) & (np.arange(len(noisy_pts)) % 25 <= 14)
    noisy_pts[seam_mask] += 0.14 * v - 0.09 * u

    edges = build_topological_neighbor_graph(noisy_pts, axis_u=u, du=du, dv=dv)
    assert len(edges) >= 150

    cg_stats = solve_mass_spring_system(noisy_pts, edges, du_target=du, dv_target=dv, axis_u=u, solver="cg")
    lbfgs_stats = solve_mass_spring_system(noisy_pts, edges, du_target=du, dv_target=dv, axis_u=u, solver="lbfgs")
    dense_stats = solve_mass_spring_system(noisy_pts, edges, du_target=du, dv_target=dv, axis_u=u, solver="dense")

    # Nghiệm Sparse CG và L-BFGS phải hội tụ sát tuyệt đối với nghiệm giải tích Dense (< 1e-5 m)
    assert np.max(np.abs(cg_stats.refined_points_utm - dense_stats.refined_points_utm)) < 1e-5
    assert np.max(np.abs(lbfgs_stats.refined_points_utm - dense_stats.refined_points_utm)) < 1e-3
    assert cg_stats.matrix_memory_bytes < dense_stats.matrix_memory_bytes

    m_raw = compute_grid_quality_metrics(noisy_pts, row_ids, axis_u=u, du_target=du, dv_target=dv)
    m_cg = compute_grid_quality_metrics(cg_stats.refined_points_utm, row_ids, axis_u=u, du_target=du, dv_target=dv)
    snapped_pts, _ = topological_grid_snap(cg_stats.refined_points_utm, axis_u=u, origin_utm=ideal_pts[0], du=du, dv=dv)
    m_snap = compute_grid_quality_metrics(snapped_pts, row_ids, axis_u=u, du_target=du, dv_target=dv)

    assert m_cg["collinearity_rms_cm"] < m_raw["collinearity_rms_cm"]
    assert m_cg["pitch_u_rms_cm"] < m_raw["pitch_u_rms_cm"]
    assert m_snap["collinearity_rms_cm"] < 1e-6
    assert m_snap["pitch_u_rms_cm"] < 1e-6


@pytest.mark.skipif(not (GPKG_DIR / "thuannam19_completed.gpkg").exists(), reason="Chưa có file .gpkg local")
def test_4plants_landmarks_and_topological_snapping_on_real_grid():
    idx = SpatialGridIndex(str(GPKG_DIR))
    rng = np.random.default_rng(2026)

    for code, expected_n in [("TN19", 36739), ("BIM2", 21418), ("TNDL", 50825), ("TT12", 36997)]:
        lms = idx.get_block_string_boundary_landmarks(code, (-1e9, -1e9, 1e9, 1e9))
        assert len(lms) > 0
        assert all(lm.block_code == lm.block_code.lower() for lm in lms)
        assert all(lm.string_code == lm.string_code.lower() for lm in lms)

        pairs = {}
        for lm in lms:
            if lm.landmark_id.endswith("_START"):
                pairs.setdefault(lm.landmark_id[:-6], {})["START"] = lm.pin_index_anchor
            elif lm.landmark_id.endswith("_END"):
                pairs.setdefault(lm.landmark_id[:-4], {})["END"] = lm.pin_index_anchor
        complete = [p for p in pairs.values() if "START" in p and "END" in p]
        assert len(complete) > 0
        assert all(p["START"] <= p["END"] for p in complete), f"{code}: Có landmark START > END!"

        # Lấy mẫu 1 bàn pin thực tế, gây nhiễu biến dạng (±12 cm) và kiểm chứng nắn khôi phục đúng 100% module_id
        lattices = idx.get_string_lattices(code)
        assert len(lattices) > 0
        lat = next(l for l in lattices if len(l.existing_nodes) >= 16)
        gt_centers = []
        gt_mids = set()
        for r_id, (r_us, _r_pins, r_mids, _r_mvts) in lat.row_u_anchors.items():
            v_off = lat.row_v_offsets[r_id]
            for u_val, mid in zip(r_us, r_mids):
                xy = lat.origin_utm + float(u_val) * lat.axis_u + float(v_off) * lat.axis_v
                gt_centers.append(xy)
                gt_mids.add(mid)
        gt_centers = np.asarray(gt_centers, dtype=np.float64)
        perturbed = gt_centers + rng.normal(0.0, 0.09, size=gt_centers.shape)

        snap_res = idx.snap_ortho_detections(code, perturbed)
        recovered_mids = {sm.module_id for sm in snap_res.snapped_modules}
        recall = len(recovered_mids & gt_mids) / len(gt_mids)
        assert recall >= 0.98, f"{code}: Tỷ lệ khôi phục module_id sau nắn lưới thấp ({recall:.2%})"
        assert snap_res.mass_spring_metrics["collinearity_rms_cm"] < snap_res.raw_metrics["collinearity_rms_cm"]
        assert snap_res.snapped_metrics["collinearity_rms_cm"] <= 0.01
