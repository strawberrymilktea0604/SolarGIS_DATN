from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Tuple

import numpy as np
from scipy.spatial import cKDTree

from .mass_spring import EdgeType, SolverType, mass_spring_refine_core


@dataclass(frozen=True)
class StringLattice:
    """Mô hình lưới nội tại PCA đã khóa hướng theo từng hàng Row_ID cho mỗi cụm bàn pin vật lý."""
    lattice_id: str
    plant_code: str
    block_code: str
    string_code: str
    axis_u: np.ndarray                     # Vector đơn vị dọc chiều tăng ID_Pin (shape (2,))
    axis_v: np.ndarray                     # Vector pháp tuyến quy tắc bàn tay phải (-u_y, u_x)
    origin_utm: np.ndarray                 # Tâm tham chiếu của cụm bàn pin (shape (2,))
    du: float                              # Bước cột chuẩn dọc trục u (m)
    dv: float                              # Bước hàng chuẩn dọc trục v (m)
    u0_anchor: float                       # Tọa độ chiếu u tại cột vật lý tham chiếu col 0
    pin0_anchor: int                       # Chỉ số ID_Pin tham chiếu nguyên dương
    row_v_offsets: Dict[int, float]        # Map {row_id: tọa độ v trung vị của hàng đó}
    panel_width_u: float                   # Kích thước chuẩn tấm pin dọc trục u (m)
    panel_height_v: float                  # Kích thước chuẩn tấm pin dọc trục v (m)
    existing_nodes: Dict[Tuple[int, int], Tuple[str, int]]  # {(row_id, col_slot): (module_id, mvt_id)}
    row_u_anchors: Dict[int, Tuple[np.ndarray, np.ndarray, List[str], np.ndarray]] = None  # {row_id: (u_sorted, pin_sorted, mod_ids, mvt_ids)}
    max_seq_num: int = 0


@dataclass(frozen=True)
class SnappedModule:
    pred_index: int
    module_id: str
    mvt_id: Optional[int]
    block_code: str
    string_code: str
    row_id: int
    pin_index: int
    raw_center_utm: Tuple[float, float]
    mass_spring_center_utm: Tuple[float, float]
    snapped_center_utm: Tuple[float, float]
    snapped_corners_utm: np.ndarray        # shape (4, 2) thứ tự [TL, TR, BR, BL]
    lattice_residual_cm: float
    is_known_grid_node: bool


@dataclass(frozen=True)
class TopologicalSnapResult:
    plant_code: str
    num_input_detections: int
    num_matched_to_lattice: int
    num_snapped_unique_nodes: int
    num_known_gt_matched: int
    num_new_gap_candidates: int
    snapped_modules: List[SnappedModule]
    raw_metrics: Dict[str, float]
    mass_spring_metrics: Dict[str, float]
    snapped_metrics: Dict[str, float]


def topological_grid_snap(
    points_utm: np.ndarray,
    axis_u: np.ndarray,
    origin_utm: np.ndarray,
    du: float,
    dv: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Nắn tọa độ tâm tấm pin về nút lưới tô-pô gần nhất trên hệ trục PCA (u, v) trong O(M).
    Giữ nguyên chữ ký hàm công khai theo DATA_CONTRACT.md.
    """
    pts = np.asarray(points_utm, dtype=np.float64)
    if pts.ndim == 1:
        pts = pts.reshape(1, 2)
    if len(pts) == 0:
        return pts.copy(), np.empty((0, 2), dtype=int)

    u = np.asarray(axis_u, dtype=np.float64)
    norm_u = float(np.linalg.norm(u))
    u = (u / norm_u) if norm_u > 1e-12 else np.array([1.0, 0.0], dtype=np.float64)
    v = np.array([-u[1], u[0]], dtype=np.float64)
    orig = np.asarray(origin_utm, dtype=np.float64)

    rel = pts - orig
    col_idx = np.round((rel @ u) / float(du)).astype(int)
    row_idx = np.round((rel @ v) / float(dv)).astype(int)

    snapped = orig + np.outer(col_idx * float(du), u) + np.outer(row_idx * float(dv), v)
    return snapped, np.column_stack([col_idx, row_idx])


def _select_best_directed_neighbors(
    i_idx: np.ndarray,
    j_idx: np.ndarray,
    primary_proj: np.ndarray,
    cross_abs: np.ndarray,
    target_step: float,
) -> Dict[int, Tuple[float, int]]:
    best: Dict[int, Tuple[float, int]] = {}
    for ii, jj, d_prim, d_cross in zip(i_idx, j_idx, primary_proj, cross_abs):
        src, dst = (int(ii), int(jj)) if d_prim >= 0.0 else (int(jj), int(ii))
        score = abs(abs(float(d_prim)) - target_step) + 1.5 * float(d_cross)
        prev = best.get(src)
        if prev is None or score < prev[0]:
            best[src] = (score, dst)
    return best


def _collect_undirected_edges(
    best_map: Dict[int, Tuple[float, int]],
    edge_type: EdgeType,
    edges_set: set[Tuple[int, int, EdgeType]],
) -> None:
    for src, (_, dst) in best_map.items():
        a, b = (src, dst) if src < dst else (dst, src)
        edges_set.add((a, b, edge_type))


def build_topological_neighbor_graph(
    points_utm: np.ndarray,
    axis_u: np.ndarray,
    du: float,
    dv: float,
    u_tol_ratio: float = 0.45,
    v_tol_ratio: float = 0.42,
) -> List[Tuple[int, int, EdgeType]]:
    """
    Dùng cKDTree xây dựng đồ thị lân cận tô-pô 4 hướng chuẩn trên hệ trục nội tại PCA (u, v) trong O(M log M):
      - Cạnh 'ALONG_U': nối 2 tấm pin kế tiếp cùng hàng Row_ID (|du_ij - du| <= u_tol_ratio*du, |dv_ij| <= v_tol_ratio*dv)
      - Cạnh 'ALONG_V': nối 2 tấm pin kế tiếp cùng cột ID_Pin (|dv_ij - dv| <= v_tol_ratio*dv, |du_ij| <= u_tol_ratio*du)
    Mỗi nút chỉ giữ tối đa 1 láng giềng gần nhất ở mỗi hướng (+u, -u, +v, -v) để tránh cạnh chéo nhiễu.
    """
    pts = np.asarray(points_utm, dtype=np.float64)
    m = len(pts)
    if m < 2:
        return []

    u = np.asarray(axis_u, dtype=np.float64)
    nu = float(np.linalg.norm(u))
    u = (u / nu) if nu > 1e-12 else np.array([1.0, 0.0], dtype=np.float64)
    v = np.array([-u[1], u[0]], dtype=np.float64)

    max_u = float(du) * (1.0 + u_tol_ratio)
    min_u = float(du) * max(0.25, 1.0 - u_tol_ratio)
    cross_v_for_u = float(dv) * v_tol_ratio

    max_v = float(dv) * (1.0 + v_tol_ratio)
    min_v = float(dv) * max(0.25, 1.0 - v_tol_ratio)
    cross_u_for_v = float(du) * u_tol_ratio

    r_search = float(np.hypot(max(max_u, cross_u_for_v), max(max_v, cross_v_for_u)))
    pair_arr = cKDTree(pts).query_pairs(r=r_search, output_type="ndarray")
    if len(pair_arr) == 0:
        return []

    i_idx = pair_arr[:, 0]
    j_idx = pair_arr[:, 1]
    diffs = pts[j_idx] - pts[i_idx]
    du_proj = diffs @ u
    dv_proj = diffs @ v
    abs_du = np.abs(du_proj)
    abs_dv = np.abs(dv_proj)

    # 1. Chọn láng giềng trực tiếp dọc trục +u (cùng hàng Row_ID)
    mask_u = (abs_du >= min_u) & (abs_du <= max_u) & (abs_dv <= cross_v_for_u)
    best_plus_u = _select_best_directed_neighbors(
        i_idx[mask_u], j_idx[mask_u], du_proj[mask_u], abs_dv[mask_u], float(du)
    )

    # 2. Chọn láng giềng trực tiếp dọc trục +v (cùng cột ID_Pin)
    mask_v = (abs_dv >= min_v) & (abs_dv <= max_v) & (abs_du <= cross_u_for_v)
    best_plus_v = _select_best_directed_neighbors(
        i_idx[mask_v], j_idx[mask_v], dv_proj[mask_v], abs_du[mask_v], float(dv)
    )

    edges_set: set[Tuple[int, int, EdgeType]] = set()
    _collect_undirected_edges(best_plus_u, "ALONG_U", edges_set)
    _collect_undirected_edges(best_plus_v, "ALONG_V", edges_set)

    return sorted(edges_set)


def make_oriented_box_corners(
    center_utm: Tuple[float, float] | np.ndarray,
    axis_u: np.ndarray,
    width_u: float,
    height_v: float,
) -> np.ndarray:
    """Tái tạo 4 đỉnh hộp xoay chuẩn [TL, TR, BR, BL] trên hệ trục nội tại (u, v)."""
    c = np.asarray(center_utm, dtype=np.float64)
    u = np.asarray(axis_u, dtype=np.float64)
    u = u / max(float(np.linalg.norm(u)), 1e-12)
    v = np.array([-u[1], u[0]], dtype=np.float64)
    hu = 0.5 * float(width_u) * u
    hv = 0.5 * float(height_v) * v
    tl = c - hu + hv
    tr = c + hu + hv
    br = c + hu - hv
    bl = c - hu - hv
    return np.vstack([tl, tr, br, bl]).astype(np.float64)


def _collect_row_metrics(
    rows: np.ndarray,
    u_coords: np.ndarray,
    v_coords: np.ndarray,
    du_target: float,
) -> Tuple[List[np.ndarray], List[np.ndarray], Dict[int, Tuple[np.ndarray, np.ndarray]]]:
    collinear_errs_m: List[np.ndarray] = []
    du_steps_m: List[np.ndarray] = []
    row_u_sorted: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}

    for r in np.unique(rows):
        mask = rows == r
        if int(mask.sum()) < 2:
            continue
        ru = u_coords[mask]
        rv = v_coords[mask]
        collinear_errs_m.append(rv - float(np.mean(rv)))

        order = np.argsort(ru)
        ru_s = ru[order]
        rv_s = rv[order]
        row_u_sorted[int(r)] = (ru_s, rv_s)

        diffs_u = np.diff(ru_s)
        # Chỉ tính bước lưới giữa 2 tấm pin liền kề trong cùng một khung giàn (loại trừ khe cột trụ thép > 14 cm)
        adj_mask = (diffs_u >= 0.65 * du_target) & (diffs_u <= (du_target + 0.14))
        if np.any(adj_mask):
            du_steps_m.append(diffs_u[adj_mask])

    return collinear_errs_m, du_steps_m, row_u_sorted


def _collect_inter_row_dv_steps(
    row_u_sorted: Dict[int, Tuple[np.ndarray, np.ndarray]],
    du_target: float,
    dv_target: float,
) -> List[float]:
    dv_steps_m: List[float] = []
    sorted_row_keys = sorted(row_u_sorted.keys())
    for r_a, r_b in zip(sorted_row_keys[:-1], sorted_row_keys[1:]):
        if (r_b - r_a) != 1:
            continue
        ua, va = row_u_sorted[r_a]
        ub, vb = row_u_sorted[r_b]
        if len(ua) == 0 or len(ub) == 0:
            continue
        idx_b = np.clip(np.searchsorted(ub, ua), 0, len(ub) - 1)
        idx_prev = np.maximum(idx_b - 1, 0)
        choose_prev = np.abs(ub[idx_prev] - ua) < np.abs(ub[idx_b] - ua)
        best_idx = np.where(choose_prev, idx_prev, idx_b)
        same_col = np.abs(ub[best_idx] - ua) <= 0.35 * du_target
        if np.any(same_col):
            dv_vals = np.abs(vb[best_idx[same_col]] - va[same_col])
            valid_dv = dv_vals[(dv_vals >= 0.55 * dv_target) & (dv_vals <= 1.45 * dv_target)]
            dv_steps_m.extend(valid_dv.tolist())
    return dv_steps_m


def compute_grid_quality_metrics(
    points_utm: np.ndarray,
    row_ids: np.ndarray,
    axis_u: np.ndarray,
    du_target: float,
    dv_target: float,
) -> Dict[str, float]:
    """
    Tính bộ chỉ số chất lượng hình học lưới tấm pin cho một cụm String:
      - collinearity_rms_cm : Sai số thẳng hàng RMS (cm) theo phương pháp tuyến v từng hàng Row_ID.
      - pitch_u_rms_cm      : Sai số RMS khoảng cách dọc hàng (Delta u so với du_target, cm).
      - pitch_u_std_cm      : Độ lệch chuẩn khoảng cách dọc hàng (cm).
      - pitch_v_rms_cm      : Sai số RMS khoảng cách liên hàng (Delta v so với dv_target, cm).
      - pitch_v_std_cm      : Độ lệch chuẩn khoảng cách liên hàng (cm).
    """
    pts = np.asarray(points_utm, dtype=np.float64)
    rows = np.asarray(row_ids, dtype=int)
    if len(pts) < 2:
        return {
            "collinearity_rms_cm": 0.0,
            "pitch_u_rms_cm": 0.0,
            "pitch_u_std_cm": 0.0,
            "pitch_v_rms_cm": 0.0,
            "pitch_v_std_cm": 0.0,
        }

    u = np.asarray(axis_u, dtype=np.float64)
    u = u / max(float(np.linalg.norm(u)), 1e-12)
    v = np.array([-u[1], u[0]], dtype=np.float64)

    origin = pts.mean(axis=0)
    rel = pts - origin
    u_coords = rel @ u
    v_coords = rel @ v

    collinear_errs_m, du_steps_m, row_u_sorted = _collect_row_metrics(rows, u_coords, v_coords, du_target)
    dv_steps_m = _collect_inter_row_dv_steps(row_u_sorted, du_target, dv_target)

    col_rms_cm = (
        float(np.sqrt(np.mean(np.concatenate(collinear_errs_m) ** 2)) * 100.0)
        if collinear_errs_m
        else 0.0
    )
    if du_steps_m:
        du_cat = np.concatenate(du_steps_m)
        du_rms_cm = float(np.sqrt(np.mean((du_cat - du_target) ** 2)) * 100.0)
        du_std_cm = float(np.std(du_cat) * 100.0)
    else:
        du_rms_cm, du_std_cm = 0.0, 0.0

    if dv_steps_m:
        dv_arr = np.asarray(dv_steps_m, dtype=np.float64)
        dv_rms_cm = float(np.sqrt(np.mean((dv_arr - dv_target) ** 2)) * 100.0)
        dv_std_cm = float(np.std(dv_arr) * 100.0)
    else:
        dv_rms_cm, dv_std_cm = 0.0, 0.0

    return {
        "collinearity_rms_cm": round(col_rms_cm, 4),
        "pitch_u_rms_cm": round(du_rms_cm, 4),
        "pitch_u_std_cm": round(du_std_cm, 4),
        "pitch_v_rms_cm": round(dv_rms_cm, 4),
        "pitch_v_std_cm": round(dv_std_cm, 4),
    }


def _regularize_single_row_u(r_us: np.ndarray, du: float) -> np.ndarray:
    reg_u = np.empty_like(r_us, dtype=np.float64)
    breaks = [0]
    for j in range(len(r_us) - 1):
        if (r_us[j + 1] - r_us[j]) > (du + 0.14):
            breaks.append(j + 1)
    breaks.append(len(r_us))
    for b0, b1 in zip(breaks[:-1], breaks[1:]):
        seg = r_us[b0:b1]
        k_local = np.arange(len(seg), dtype=np.float64)
        du_seg = float(np.median(np.diff(seg))) if len(seg) >= 3 else float(du)
        u0_seg = float(np.median(seg - k_local * du_seg))
        reg_u[b0:b1] = u0_seg + k_local * du_seg
    return reg_u


def _regularize_row_u_anchors(lattice: StringLattice) -> Dict[int, np.ndarray]:
    if not lattice.row_u_anchors:
        return {}
    row_regularized_us: Dict[int, np.ndarray] = {}
    for rk, (r_us, _rp, _rm, _rv) in lattice.row_u_anchors.items():
        if len(r_us) == 0:
            continue
        row_regularized_us[int(rk)] = _regularize_single_row_u(r_us, lattice.du)
    return row_regularized_us


def _match_row_u_anchor(
    lattice: StringLattice,
    r_id: int,
    u_obs: float,
    row_regularized_us: Dict[int, np.ndarray],
) -> Optional[Tuple[float, int, str, Optional[int], bool, Tuple[int, int]]]:
    if not (lattice.row_u_anchors and r_id in lattice.row_u_anchors):
        return None
    r_us, r_pins, r_mids, r_mvts = lattice.row_u_anchors[r_id]
    if len(r_us) == 0:
        return None

    reg_us = row_regularized_us[r_id]
    pos = int(np.searchsorted(r_us, u_obs))
    cand_positions = [p for p in (pos - 1, pos) if 0 <= p < len(r_us)]
    best_p = min(cand_positions, key=lambda p, _r_us=r_us, _u_obs=u_obs: abs(float(_r_us[p]) - _u_obs))
    if abs(float(r_us[best_p]) - u_obs) <= 0.49 * lattice.du:
        return (
            float(reg_us[best_p]),
            int(r_pins[best_p]),
            str(r_mids[best_p]),
            int(r_mvts[best_p]),
            True,
            (r_id, 1_000_000 + best_p),
        )

    step_k = int(round((u_obs - float(reg_us[best_p])) / lattice.du))
    u_ideal = float(reg_us[best_p]) + step_k * lattice.du
    p_idx = max(1, int(r_pins[best_p]) + step_k)
    u_slot = int(round((u_ideal - lattice.u0_anchor) / max(lattice.du, 1e-6)))
    return u_ideal, p_idx, "", None, False, (r_id, 2_000_000 + u_slot)


def _resolve_lattice_node(
    lattice: StringLattice,
    r_id: int,
    u_obs: float,
    row_regularized_us: Dict[int, np.ndarray],
    new_seq_offset: int,
) -> Tuple[float, int, str, Optional[int], bool, Tuple[int, int], int]:
    matched = _match_row_u_anchor(lattice, r_id, u_obs, row_regularized_us)
    if matched is not None:
        u_ideal, p_idx, mod_id, mvt_id, is_known, node_key = matched
    else:
        c_slot = int(round((u_obs - lattice.u0_anchor) / lattice.du))
        u_ideal = lattice.u0_anchor + c_slot * lattice.du
        p_idx = max(1, int(lattice.pin0_anchor + c_slot))
        mod_id = ""
        mvt_id = None
        is_known = False
        node_key = (r_id, c_slot)

    if not is_known:
        has_row_anchor = bool(lattice.row_u_anchors and r_id in lattice.row_u_anchors)
        known = None if has_row_anchor else lattice.existing_nodes.get((r_id, p_idx))
        if known is not None:
            mod_id, mvt_id = known[0], known[1]
            is_known = True
        else:
            new_seq_offset += 1
            seq_num = (lattice.max_seq_num + new_seq_offset) if lattice.max_seq_num > 0 else p_idx
            mod_id = f"{lattice.plant_code.lower()}_{lattice.block_code}_{lattice.string_code}_{seq_num:05d}"
            mvt_id = None

    return u_ideal, p_idx, mod_id, mvt_id, is_known, node_key, new_seq_offset


def snap_cluster_detections_to_lattice(
    lattice: StringLattice,
    pred_indices: np.ndarray,
    pred_centers_utm: np.ndarray,
    pred_scores: Optional[np.ndarray] = None,
    apply_mass_spring: bool = True,
    spring_weight: float = 0.45,
    solver: SolverType = "cg",
    max_v_snap_m: Optional[float] = None,
) -> Tuple[List[SnappedModule], np.ndarray, np.ndarray, np.ndarray]:
    """
    Chu trình 2 bước chuẩn hóa đám mây hộp dự đoán trên một cụm bàn pin StringLattice:
      1. Xây đồ thị lân cận tô-pô cKDTree + làm mịn đàn hồi Elastic Mass-Spring (CG O(I*M)).
      2. Chiếu lên hệ trục nội tại PCA (u, v) đã khóa hướng hàng để nắn về nút lưới (Row_ID, ID_Pin),
         khử trùng lặp nút và tự động cấp mã module_id + đa giác 4 đỉnh [TL, TR, BR, BL].
    """
    pts = np.asarray(pred_centers_utm, dtype=np.float64)
    m = len(pts)
    if m == 0:
        empty = np.empty((0, 2), dtype=np.float64)
        return [], empty, empty, np.empty((0,), dtype=int)

    scores = (
        np.asarray(pred_scores, dtype=np.float64)
        if pred_scores is not None
        else np.ones(m, dtype=np.float64)
    )

    if apply_mass_spring and m >= 2:
        edges = build_topological_neighbor_graph(
            points_utm=pts,
            axis_u=lattice.axis_u,
            du=lattice.du,
            dv=lattice.dv,
            u_tol_ratio=0.25,
            v_tol_ratio=0.30,
        )
        ms_pts = mass_spring_refine_core(
            projected_centers_utm=pts,
            neighbor_graph_edges=edges,
            du_target=lattice.du,
            dv_target=lattice.dv,
            anchor_weight=1.0,
            spring_weight=spring_weight,
            axis_u=lattice.axis_u,
            solver=solver,
        )
    else:
        ms_pts = pts.copy()

    rel_ms = ms_pts - lattice.origin_utm
    u_vals = rel_ms @ lattice.axis_u
    v_vals = rel_ms @ lattice.axis_v

    row_keys = np.asarray(sorted(lattice.row_v_offsets.keys()), dtype=int)
    row_vs = np.asarray([lattice.row_v_offsets[int(rk)] for rk in row_keys], dtype=np.float64)
    v_tol = max_v_snap_m if max_v_snap_m is not None else (0.58 * lattice.dv)

    # Gán hàng Row_ID gần nhất trên trục pháp tuyến v
    v_diff_mat = np.abs(v_vals[:, None] - row_vs[None, :])
    nearest_r_pos = np.argmin(v_diff_mat, axis=1)
    nearest_v_err = v_diff_mat[np.arange(m), nearest_r_pos]
    assigned_rows = row_keys[nearest_r_pos]

    # Tách từng hàng thành các khung bàn con liên tục (Sub-Frame Phase Locking) tại các khe cột trụ / giãn nở nhiệt (> du + 0.14m)
    row_regularized_us = _regularize_row_u_anchors(lattice)

    # Khử va chạm nếu 2 hộp nhiễu rơi vào cùng một nút lưới vật lý (row_id, node_key)
    best_per_node: Dict[Tuple[int, int], Tuple[float, SnappedModule]] = {}
    snapped_pts_all = np.zeros_like(ms_pts)
    new_seq_offset = 0
    max_res_m = 0.65 * max(lattice.du, lattice.dv)

    for local_i in range(m):
        r_id = int(assigned_rows[local_i])
        u_obs = float(u_vals[local_i])
        v_ideal = lattice.row_v_offsets[r_id]

        u_ideal, p_idx, mod_id, mvt_id, is_known, node_key, new_seq_offset = _resolve_lattice_node(
            lattice, r_id, u_obs, row_regularized_us, new_seq_offset
        )

        snap_xy = lattice.origin_utm + u_ideal * lattice.axis_u + v_ideal * lattice.axis_v
        snapped_pts_all[local_i] = snap_xy

        res_m = float(np.linalg.norm(ms_pts[local_i] - snap_xy))
        if float(nearest_v_err[local_i]) > v_tol or res_m > max_res_m:
            continue

        corners = make_oriented_box_corners(
            center_utm=snap_xy,
            axis_u=lattice.axis_u,
            width_u=lattice.panel_width_u,
            height_v=lattice.panel_height_v,
        )
        cand_mod = SnappedModule(
            pred_index=int(pred_indices[local_i]),
            module_id=mod_id,
            mvt_id=mvt_id,
            block_code=lattice.block_code,
            string_code=lattice.string_code,
            row_id=r_id,
            pin_index=p_idx,
            raw_center_utm=(float(pts[local_i, 0]), float(pts[local_i, 1])),
            mass_spring_center_utm=(float(ms_pts[local_i, 0]), float(ms_pts[local_i, 1])),
            snapped_center_utm=(float(snap_xy[0]), float(snap_xy[1])),
            snapped_corners_utm=corners,
            lattice_residual_cm=round(res_m * 100.0, 3),
            is_known_grid_node=is_known,
        )

        rank_cost = res_m - 0.10 * float(scores[local_i])
        prev = best_per_node.get(node_key)
        if prev is None or rank_cost < prev[0]:
            best_per_node[node_key] = (rank_cost, cand_mod)

    snapped_list = [v[1] for _, v in sorted(best_per_node.items(), key=lambda kv: (kv[1][1].row_id, kv[1][1].pin_index))]
    return snapped_list, ms_pts, snapped_pts_all, assigned_rows
