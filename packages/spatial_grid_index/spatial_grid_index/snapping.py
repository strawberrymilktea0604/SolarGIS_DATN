from typing import Tuple
import numpy as np


def topological_grid_snap(
    points_utm: np.ndarray,
    axis_u: np.ndarray,
    origin_utm: np.ndarray,
    du: float,
    dv: float,
) -> Tuple[np.ndarray, np.ndarray]:
    """Nắn tọa độ tâm tấm pin về nút lưới tô-pô gần nhất trên hệ trục PCA (u, v)."""
    pts = np.asarray(points_utm, dtype=np.float64)
    u = np.asarray(axis_u, dtype=np.float64)
    u = u / np.linalg.norm(u)
    v = np.array([-u[1], u[0]], dtype=np.float64)

    rel = pts - origin_utm
    col_idx = np.round((rel @ u) / du).astype(int)
    row_idx = np.round((rel @ v) / dv).astype(int)

    snapped = origin_utm + np.outer(col_idx * du, u) + np.outer(row_idx * dv, v)
    return snapped, np.column_stack([col_idx, row_idx])