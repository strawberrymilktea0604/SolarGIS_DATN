from typing import List, Literal, Tuple
import numpy as np
from scipy.sparse import lil_matrix
from scipy.sparse.linalg import cg


def mass_spring_refine_core(
    projected_centers_utm: np.ndarray,
    neighbor_graph_edges: List[Tuple[int, int, Literal["ALONG_U", "ALONG_V"]]],
    du_target: float,
    dv_target: float,
    anchor_weight: float = 1.0,
    spring_weight: float = 0.35,
) -> np.ndarray:
    """
    Làm mịn đám mây tâm tấm pin sau phép chiếu bằng mạng lò xo thưa O(I * M).
    Giải tách biệt 2 hệ tuyến tính thưa cho tọa độ X và Y bằng Conjugate Gradient.
    """
    pts = np.asarray(projected_centers_utm, dtype=np.float64)
    m = len(pts)
    if m == 0 or not neighbor_graph_edges:
        return pts.copy()

    A = lil_matrix((m, m), dtype=np.float64)
    bx = anchor_weight * pts[:, 0].copy()
    by = anchor_weight * pts[:, 1].copy()

    for i in range(m):
        A[i, i] = anchor_weight

    for u_idx, v_idx, edge_type in neighbor_graph_edges:
        if not (0 <= u_idx < m and 0 <= v_idx < m) or u_idx == v_idx:
            continue
        diff = pts[v_idx] - pts[u_idx]
        dist = float(np.linalg.norm(diff))
        if dist < 1e-6:
            continue

        rest_len = du_target if edge_type == "ALONG_U" else dv_target
        ideal_vec = (diff / dist) * rest_len

        A[u_idx, u_idx] += spring_weight
        A[v_idx, v_idx] += spring_weight
        A[u_idx, v_idx] -= spring_weight
        A[v_idx, u_idx] -= spring_weight

        bx[u_idx] -= spring_weight * ideal_vec[0]
        bx[v_idx] += spring_weight * ideal_vec[0]
        by[u_idx] -= spring_weight * ideal_vec[1]
        by[v_idx] += spring_weight * ideal_vec[1]

    A_csr = A.tocsr()
    rx, _ = cg(A_csr, bx, x0=pts[:, 0], maxiter=200)
    ry, _ = cg(A_csr, by, x0=pts[:, 1], maxiter=200)
    return np.column_stack([rx, ry])