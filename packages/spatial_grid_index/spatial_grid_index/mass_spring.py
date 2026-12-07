from dataclasses import dataclass
import time
from typing import List, Literal, Optional, Tuple

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import coo_matrix, csr_matrix, eye as sparse_eye
from scipy.sparse.linalg import cg

EdgeType = Literal["ALONG_U", "ALONG_V"]
SolverType = Literal["cg", "lbfgs", "dense"]


@dataclass(frozen=True)
class MassSpringSolveStats:
    refined_points_utm: np.ndarray
    solver: SolverType
    num_nodes: int
    num_edges: int
    iterations_x: int
    iterations_y: int
    solve_time_ms: float
    assembly_time_ms: float
    matrix_memory_bytes: int
    residual_inf_norm: float


def _estimate_coherent_axis_u(
    pts: np.ndarray,
    u_arr: np.ndarray,
    v_arr: np.ndarray,
    is_along_u: np.ndarray,
) -> Optional[np.ndarray]:
    """
    Tự động ước lượng trục nội tại u từ các cạnh đồ thị lân cận (nếu người gọi không truyền axis_u).
    Giúp vector nghỉ lò xo đồng thời nắn thẳng hàng (Collinearity) và đều bước lưới (Pitch).
    """
    diffs = pts[v_arr] - pts[u_arr]
    norms = np.linalg.norm(diffs, axis=1)
    valid = norms > 1e-6
    if not np.any(valid):
        return None

    # Quy tất cả cạnh hợp lệ về vector tương đương dọc trục u (cạnh ALONG_V xoay -90 độ: (dv_y, -dv_x))
    u_vecs = []
    mask_u = valid & is_along_u
    if np.any(mask_u):
        d_u = diffs[mask_u] / norms[mask_u, None]
        ref = d_u[0]
        signs = np.where((d_u @ ref) >= 0.0, 1.0, -1.0)
        u_vecs.append(d_u * signs[:, None])

    mask_v = valid & (~is_along_u)
    if np.any(mask_v):
        d_v = diffs[mask_v] / norms[mask_v, None]
        # Nếu v = (-u_y, u_x) thì u = (v_y, -v_x)
        rot_v = np.column_stack([d_v[:, 1], -d_v[:, 0]])
        ref = u_vecs[0][0] if u_vecs else rot_v[0]
        signs = np.where((rot_v @ ref) >= 0.0, 1.0, -1.0)
        u_vecs.append(rot_v * signs[:, None])

    if not u_vecs:
        return None

    stacked = np.vstack(u_vecs)
    mean_u = stacked.mean(axis=0)
    norm_mean = float(np.linalg.norm(mean_u))
    if norm_mean < 0.70:
        # Đồ thị gồm nhiều khu có góc xoay khác hẳn nhau -> không ép 1 trục toàn cục duy nhất
        return None
    return mean_u / norm_mean


def _assemble_mass_spring_system(
    pts: np.ndarray,
    neighbor_graph_edges: List[Tuple[int, int, EdgeType]],
    du_target: float,
    dv_target: float,
    anchor_weight: float,
    spring_weight: float,
    axis_u: Optional[np.ndarray] = None,
) -> Tuple[csr_matrix, np.ndarray, np.ndarray, int]:
    """Lắp ráp vector hóa hệ tuyến tính thưa SPD: (w_a * I + w_s * L) p = b trong O(M + |E|)."""
    m = len(pts)
    if m == 0 or not neighbor_graph_edges:
        return sparse_eye(m, format="csr") * anchor_weight, pts[:, 0].copy(), pts[:, 1].copy(), 0

    u_idx_list = np.fromiter((e[0] for e in neighbor_graph_edges), dtype=np.int64, count=len(neighbor_graph_edges))
    v_idx_list = np.fromiter((e[1] for e in neighbor_graph_edges), dtype=np.int64, count=len(neighbor_graph_edges))
    is_u_list = np.fromiter((e[2] == "ALONG_U" for e in neighbor_graph_edges), dtype=bool, count=len(neighbor_graph_edges))

    valid_idx = (
        (u_idx_list >= 0)
        & (u_idx_list < m)
        & (v_idx_list >= 0)
        & (v_idx_list < m)
        & (u_idx_list != v_idx_list)
    )
    u_arr = u_idx_list[valid_idx]
    v_arr = v_idx_list[valid_idx]
    is_u = is_u_list[valid_idx]

    if len(u_arr) == 0:
        return sparse_eye(m, format="csr") * anchor_weight, anchor_weight * pts[:, 0], anchor_weight * pts[:, 1], 0

    diffs = pts[v_arr] - pts[u_arr]
    dists = np.linalg.norm(diffs, axis=1)
    non_zero = dists > 1e-6
    u_arr = u_arr[non_zero]
    v_arr = v_arr[non_zero]
    is_u = is_u[non_zero]
    diffs = diffs[non_zero]
    dists = dists[non_zero]
    n_edges = len(u_arr)

    if n_edges == 0:
        return sparse_eye(m, format="csr") * anchor_weight, anchor_weight * pts[:, 0], anchor_weight * pts[:, 1], 0

    rest_lens = np.where(is_u, float(du_target), float(dv_target))

    # Xác định hướng vector nghỉ chuẩn của lò xo (ưu tiên khóa theo hệ trục nội tại PCA (u, v))
    u_vec: Optional[np.ndarray] = None
    if axis_u is not None:
        arr_u = np.asarray(axis_u, dtype=np.float64)
        nu = float(np.linalg.norm(arr_u))
        if nu > 1e-12:
            u_vec = arr_u / nu
    else:
        u_vec = _estimate_coherent_axis_u(pts, u_arr, v_arr, is_u)

    raw_dirs = diffs / dists[:, None]
    if u_vec is not None:
        v_vec = np.array([-u_vec[1], u_vec[0]], dtype=np.float64)
        target_axes = np.where(is_u[:, None], u_vec[None, :], v_vec[None, :])
        proj_cos = np.sum(raw_dirs * target_axes, axis=1)
        signs = np.where(proj_cos >= 0.0, 1.0, -1.0)
        # Chỉ ép hướng trục PCA cho các cạnh có độ lệch góc hợp lý (< 60 độ, |cos| >= 0.5)
        aligned_dirs = signs[:, None] * target_axes
        use_aligned = np.abs(proj_cos) >= 0.5
        dirs = np.where(use_aligned[:, None], aligned_dirs, raw_dirs)
    else:
        dirs = raw_dirs

    ideal_vecs = dirs * rest_lens[:, None]

    bx = anchor_weight * pts[:, 0].copy()
    by = anchor_weight * pts[:, 1].copy()
    np.add.at(bx, u_arr, -spring_weight * ideal_vecs[:, 0])
    np.add.at(bx, v_arr, +spring_weight * ideal_vecs[:, 0])
    np.add.at(by, u_arr, -spring_weight * ideal_vecs[:, 1])
    np.add.at(by, v_arr, +spring_weight * ideal_vecs[:, 1])

    diag = np.full(m, float(anchor_weight), dtype=np.float64)
    np.add.at(diag, u_arr, float(spring_weight))
    np.add.at(diag, v_arr, float(spring_weight))

    diag_idx = np.arange(m, dtype=np.int64)
    off_vals = np.full(n_edges, -float(spring_weight), dtype=np.float64)
    rows = np.concatenate([diag_idx, u_arr, v_arr])
    cols = np.concatenate([diag_idx, v_arr, u_arr])
    vals = np.concatenate([diag, off_vals, off_vals])

    A_csr = coo_matrix((vals, (rows, cols)), shape=(m, m), dtype=np.float64).tocsr()
    return A_csr, bx, by, n_edges


def solve_mass_spring_system(
    projected_centers_utm: np.ndarray,
    neighbor_graph_edges: List[Tuple[int, int, EdgeType]],
    du_target: float,
    dv_target: float,
    anchor_weight: float = 1.0,
    spring_weight: float = 0.35,
    axis_u: Optional[np.ndarray] = None,
    solver: SolverType = "cg",
    rtol: float = 1e-7,
    maxiter: int = 200,
) -> MassSpringSolveStats:
    """
    Giải hệ phương trình mạng lò xo đàn hồi với thống kê hiệu năng đầy đủ:
      - solver='cg'    : Conjugate Gradient trên ma trận thưa CSR — O(I * M) thời gian, O(M) bộ nhớ.
      - solver='lbfgs' : Quasi-Newton L-BFGS-B trên hàm năng lượng bậc hai thưa — O(I * M) thời gian, O(M) bộ nhớ.
      - solver='dense' : Khử Gauss trực tiếp np.linalg.solve trên ma trận đặc — O(M^3) thời gian, O(M^2) bộ nhớ.
    """
    pts = np.asarray(projected_centers_utm, dtype=np.float64)
    m = len(pts)
    if m == 0 or not neighbor_graph_edges:
        return MassSpringSolveStats(
            refined_points_utm=pts.copy(),
            solver=solver,
            num_nodes=m,
            num_edges=0,
            iterations_x=0,
            iterations_y=0,
            solve_time_ms=0.0,
            assembly_time_ms=0.0,
            matrix_memory_bytes=0,
            residual_inf_norm=0.0,
        )

    # Dịch gốc tọa độ cục bộ về tâm đám mây (Centroid Shift) + giải trên không gian độ dịch chuyển delta = p - p^(0)
    # để triệt tiêu hoàn toàn sai số khử chữ số có nghĩa float64 và lỗi dừng sớm rtol*||b|| trên tọa độ UTM (~1.26e6 m)!
    origin_shift = pts.mean(axis=0)
    local_pts = pts - origin_shift

    t_asm0 = time.perf_counter()
    A_csr, bx, by, n_edges = _assemble_mass_spring_system(
        pts=local_pts,
        neighbor_graph_edges=neighbor_graph_edges,
        du_target=du_target,
        dv_target=dv_target,
        anchor_weight=anchor_weight,
        spring_weight=spring_weight,
        axis_u=axis_u,
    )
    asm_ms = (time.perf_counter() - t_asm0) * 1000.0

    if n_edges == 0:
        return MassSpringSolveStats(
            refined_points_utm=pts.copy(),
            solver=solver,
            num_nodes=m,
            num_edges=0,
            iterations_x=0,
            iterations_y=0,
            solve_time_ms=0.0,
            assembly_time_ms=asm_ms,
            matrix_memory_bytes=int(A_csr.data.nbytes + A_csr.indices.nbytes + A_csr.indptr.nbytes),
            residual_inf_norm=0.0,
        )

    it_x = 0
    it_y = 0
    x0_ref = local_pts[:, 0]
    y0_ref = local_pts[:, 1]
    rhs_dx = bx - (A_csr @ x0_ref)
    rhs_dy = by - (A_csr @ y0_ref)

    t_sol0 = time.perf_counter()

    if solver == "cg":
        mem_bytes = int(A_csr.data.nbytes + A_csr.indices.nbytes + A_csr.indptr.nbytes)

        def _cb_x(_xk):
            nonlocal it_x
            it_x += 1

        def _cb_y(_yk):
            nonlocal it_y
            it_y += 1

        try:
            dx, _ = cg(A_csr, rhs_dx, rtol=rtol, atol=1e-12, maxiter=maxiter, callback=_cb_x)
            dy, _ = cg(A_csr, rhs_dy, rtol=rtol, atol=1e-12, maxiter=maxiter, callback=_cb_y)
        except TypeError:
            dx, _ = cg(A_csr, rhs_dx, tol=rtol, maxiter=maxiter, callback=_cb_x)
            dy, _ = cg(A_csr, rhs_dy, tol=rtol, maxiter=maxiter, callback=_cb_y)
        rx = x0_ref + dx
        ry = y0_ref + dy

    elif solver == "lbfgs":
        mem_bytes = int(A_csr.data.nbytes + A_csr.indices.nbytes + A_csr.indptr.nbytes)

        def _obj_grad(d_vec: np.ndarray, r_vec: np.ndarray):
            ad = A_csr @ d_vec
            grad = ad - r_vec
            val = 0.5 * float(np.dot(d_vec, ad)) - float(np.dot(r_vec, d_vec))
            return val, grad

        res_x = minimize(
            _obj_grad,
            np.zeros(m, dtype=np.float64),
            args=(rhs_dx,),
            method="L-BFGS-B",
            jac=True,
            options={"gtol": rtol, "ftol": 0.0, "maxiter": maxiter},
        )
        res_y = minimize(
            _obj_grad,
            np.zeros(m, dtype=np.float64),
            args=(rhs_dy,),
            method="L-BFGS-B",
            jac=True,
            options={"gtol": rtol, "ftol": 0.0, "maxiter": maxiter},
        )
        rx = x0_ref + res_x.x
        ry = y0_ref + res_y.x
        it_x = int(res_x.nit)
        it_y = int(res_y.nit)

    elif solver == "dense":
        A_dense = A_csr.toarray()
        mem_bytes = int(A_dense.nbytes)
        rhs = np.column_stack([rhs_dx, rhs_dy])
        sol = np.linalg.solve(A_dense, rhs)
        rx = x0_ref + sol[:, 0]
        ry = y0_ref + sol[:, 1]
        it_x = 1
        it_y = 1
    else:
        raise ValueError(f"solver không hợp lệ: {solver}. Chỉ hỗ trợ 'cg', 'lbfgs', 'dense'.")

    sol_ms = (time.perf_counter() - t_sol0) * 1000.0
    res_x_norm = float(np.max(np.abs((A_csr @ (rx - x0_ref)) - rhs_dx)))
    res_y_norm = float(np.max(np.abs((A_csr @ (ry - y0_ref)) - rhs_dy)))
    res_inf = max(res_x_norm, res_y_norm)
    refined = np.column_stack([rx + origin_shift[0], ry + origin_shift[1]])

    return MassSpringSolveStats(
        refined_points_utm=refined,
        solver=solver,
        num_nodes=m,
        num_edges=n_edges,
        iterations_x=it_x,
        iterations_y=it_y,
        solve_time_ms=sol_ms,
        assembly_time_ms=asm_ms,
        matrix_memory_bytes=mem_bytes,
        residual_inf_norm=res_inf,
    )


def mass_spring_refine_core(
    projected_centers_utm: np.ndarray,
    neighbor_graph_edges: List[Tuple[int, int, EdgeType]],
    du_target: float,
    dv_target: float,
    anchor_weight: float = 1.0,
    spring_weight: float = 0.35,
    axis_u: Optional[np.ndarray] = None,
    solver: SolverType = "cg",
) -> np.ndarray:
    """
    Làm mịn đám mây tâm tấm pin sau phép chiếu bằng mạng lò xo thưa O(I * M).
    Giải tách biệt 2 hệ tuyến tính thưa cho tọa độ X và Y bằng Conjugate Gradient (mặc định).
    Giữ tương thích ngược 100% với chữ ký hàm trong DATA_CONTRACT.md.
    """
    stats = solve_mass_spring_system(
        projected_centers_utm=projected_centers_utm,
        neighbor_graph_edges=neighbor_graph_edges,
        du_target=du_target,
        dv_target=dv_target,
        anchor_weight=anchor_weight,
        spring_weight=spring_weight,
        axis_u=axis_u,
        solver=solver,
    )
    return stats.refined_points_utm
