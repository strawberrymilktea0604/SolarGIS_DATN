#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 2 - Mapping (Đầu việc 5.2 — Thành viên 2):
Thuật toán Ghép cặp Tối ưu Hungarian Hai Ngưỡng (Dual-Threshold Pruned Hungarian Matching)
kết hợp phân rã cụm không gian theo thành phần liên thông (`Block/String`),
cắt tỉa ma trận thưa qua `spatial_grid_index.get_candidates_in_radius(..., radius_m=0.524)`
và liên kết cổng kiểm định Không gian Âm (`Aisle-Intrusion Rate <= 8%`).

Tuân thủ tuyệt đối Bản đặc tả V6.2, Kế hoạch phân công Đầu việc 5.2 và DATA_CONTRACT.md (V6.1):
  1. Truy vấn tập ứng viên lân cận bằng KD-Tree/R-Tree của TV1 trong O(log N) với bán kính
     mặc định r = 0.524 m (< 1/2 bước tấm chuẩn).
  2. Lập ma trận chi phí kết hợp hình học và tâm:
       C_ij = alpha * (1 - IoU_ij) + (1 - alpha) * min(d_ij / d_max, 1.0)
     (với alpha mặc định 0.5, d_max = 0.524 m).
  3. Phân rã đồ thị hai phía (Detection <-> ModuleCandidate) thành các thành phần liên thông
     độc lập (tương ứng cụm Block/String) và giải một-đối-một bằng `scipy.optimize.linear_sum_assignment`
     có cột bù `dummy` để tối đa hóa số ghép hợp lệ mà không bao giờ ép ghép cạnh phi vật lý:
       Độ phức tạp: O(sum_c m_c^3) ≈ O(M * m_bar^2) thay vì O(M^2 * N).
  4. Kiểm soát hai ngưỡng (Dual-Threshold Gating):
     Chỉ gán `AUTO_VERIFIED` khi ĐỒNG THỜI thỏa mãn:
       - spatial_iou >= 0.50
       - centroid_error_cm < 52.4
       - hungarian_margin (C_2nd - C_1st) >= 0.15
       - Khung ảnh vượt cổng Aisle-Intrusion Rate <= 8% & không bị cờ RTH PENDING_QC
     Nếu vi phạm bất kỳ điều kiện nào -> gắn cờ `PENDING_QC` kèm danh sách lý do tường minh.
  5. Cung cấp thêm phương pháp cơ sở `GreedyNearestMatcher` để đối chứng định lượng
     (Top-1 Accuracy, Aliasing Rate, Runtime) trong kịch bản kiểm định Đầu việc 5.2.
"""

from __future__ import annotations

import math
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

import numpy as np
from scipy.optimize import linear_sum_assignment

try:
    from spatial_grid_index import ModuleCandidate, SpatialGridIndex
except ImportError:
    _ROOT = Path(__file__).resolve().parents[3]
    _PKG = _ROOT / "packages" / "spatial_grid_index"
    if str(_PKG) not in sys.path:
        sys.path.insert(0, str(_PKG))
    from spatial_grid_index import ModuleCandidate, SpatialGridIndex

try:
    from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import compute_skew_iou
except ImportError:
    _ROOT = Path(__file__).resolve().parents[3]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from modules.module2_uav_thermal_ai.mapping.dual_sensor_align import compute_skew_iou


# Hằng số mặc định theo Đặc tả V6.2 & Kế hoạch Đầu việc 5.2
DEFAULT_SEARCH_RADIUS_M = 0.524
DEFAULT_ALPHA_IOU = 0.50
DEFAULT_MIN_IOU = 0.50
DEFAULT_MIN_MARGIN = 0.15
DEFAULT_MAX_AISLE_INTRUSION = 0.08
_FORBIDDEN_EDGE_COST = 1e6
_UNASSIGNED_DUMMY_COST = 10.0  # > max valid cost (1.0), << forbidden (1e6)


@dataclass(frozen=True)
class ProjectedDetectionUTM:
    """
    Một đối tượng phát hiện (lỗi nhiệt hoặc tấm pin) đã được chiếu xuống hệ tọa độ phẳng
    UTM Zone 49N (`EPSG:32649`) trên một khung ảnh cụ thể của dải bay.
    """

    det_idx: int
    corners_utm: np.ndarray  # shape (4, 2), float64
    centroid_utm: Optional[Tuple[float, float]] = None
    confidence: float = 1.0
    fault_class: Optional[str] = None
    dist_to_image_center_px: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def resolved_centroid(self) -> Tuple[float, float]:
        if self.centroid_utm is not None:
            return (float(self.centroid_utm[0]), float(self.centroid_utm[1]))
        c = np.asarray(self.corners_utm, dtype=np.float64).reshape(-1, 2).mean(axis=0)
        return (float(c[0]), float(c[1]))


@dataclass
class HungarianMatchResult:
    """Kết quả ghép cặp cho 1 đối tượng phát hiện trên 1 khung ảnh."""

    det_idx: int
    is_matched: bool
    module_id: Optional[str]
    mvt_id: Optional[int]
    block_code: Optional[str]
    string_code: Optional[str]
    row_id: Optional[int]
    pin_index: Optional[int]
    assigned_cost: float
    second_best_cost: float
    hungarian_margin: float  # C_2nd - C_1st (biên quyết định)
    spatial_iou: float
    centroid_error_cm: float
    qc_status: Literal["AUTO_VERIFIED", "PENDING_QC"]
    qc_reasons: List[str] = field(default_factory=list)
    candidate_count: int = 0
    component_id: int = -1
    candidate_centroid_utm: Optional[Tuple[float, float]] = None
    candidate_corners_utm: Optional[np.ndarray] = None
    second_best_module_id: Optional[str] = None


@dataclass
class FrameMatchingSummary:
    """Tổng hợp kết quả ghép cặp & chẩn đoán phân rã cụm trên 1 khung ảnh."""

    plant_code: str
    method: Literal["PRUNED_HUNGARIAN", "GREEDY_NEAREST", "DENSE_HUNGARIAN"]
    n_detections: int
    n_matched: int
    n_auto_verified: int
    n_pending_qc: int
    n_unmatched: int
    n_components: int
    max_component_size: int
    mean_component_size: float
    elapsed_ms: float
    matches: List[HungarianMatchResult]


def _aabbs_overlap(poly_a: np.ndarray, poly_b: np.ndarray) -> bool:
    """Kiểm tra nhanh giao cắt hình chữ nhật bao trục (AABB) trong O(1) để bỏ qua Shapely khi tách rời."""
    ax_min = float(poly_a[:, 0].min())
    ax_max = float(poly_a[:, 0].max())
    bx_min = float(poly_b[:, 0].min())
    bx_max = float(poly_b[:, 0].max())
    if ax_max <= bx_min or bx_max <= ax_min:
        return False
    ay_min = float(poly_a[:, 1].min())
    ay_max = float(poly_a[:, 1].max())
    by_min = float(poly_b[:, 1].min())
    by_max = float(poly_b[:, 1].max())
    return not (ay_max <= by_min or by_max <= ay_min)


def compute_pair_assignment_cost(
    det_corners_utm: np.ndarray,
    det_centroid_utm: Tuple[float, float],
    candidate: ModuleCandidate,
    alpha: float = DEFAULT_ALPHA_IOU,
    d_max_m: float = DEFAULT_SEARCH_RADIUS_M,
) -> Tuple[float, float, float]:
    """
    Tính bộ ba `(cost, spatial_iou, dist_m)` giữa 1 phát hiện đã chiếu UTM và 1 ứng viên tấm pin:
      C_ij = alpha * (1 - IoU_ij) + (1 - alpha) * min(d_ij / d_max, 1.0)

    Trả về:
      - cost ∈ [0.0, 1.0]
      - spatial_iou ∈ [0.0, 1.0]
      - dist_m >= 0.0 (mét)
    """
    dx = float(det_centroid_utm[0]) - float(candidate.centroid_utm[0])
    dy = float(det_centroid_utm[1]) - float(candidate.centroid_utm[1])
    dist_m = math.hypot(dx, dy)
    iou = compute_skew_iou(det_corners_utm, candidate.corners_utm) if _aabbs_overlap(det_corners_utm, candidate.corners_utm) else 0.0
    dist_norm = min(dist_m / max(float(d_max_m), 1e-6), 1.0)
    cost = float(alpha) * (1.0 - iou) + (1.0 - float(alpha)) * dist_norm
    return float(cost), float(iou), float(dist_m)


def _bfs_bipartite_component(
    start_det: int,
    det_to_cands: Dict[int, List[int]],
    cand_to_dets: Dict[int, List[int]],
    visited_dets: set[int],
    visited_cands: set[int],
) -> Tuple[List[int], List[int]]:
    comp_dets: List[int] = []
    comp_cands: List[int] = []
    q_det: deque[int] = deque([start_det])
    visited_dets.add(start_det)

    while q_det:
        u = q_det.popleft()
        comp_dets.append(u)
        for v in det_to_cands.get(u, []):
            if v in visited_cands:
                continue
            visited_cands.add(v)
            comp_cands.append(v)
            for nxt_u in cand_to_dets.get(v, []):
                if nxt_u not in visited_dets:
                    visited_dets.add(nxt_u)
                    q_det.append(nxt_u)

    comp_dets.sort()
    comp_cands.sort()
    return comp_dets, comp_cands


def _find_bipartite_connected_components(
    det_to_cands: Dict[int, List[int]],
) -> List[Tuple[List[int], List[int]]]:
    """
    Phân rã đồ thị hai phía (Detection <-> ModuleCandidate) thành các thành phần liên thông độc lập.
    Vì các cạnh chỉ tồn tại trong bán kính r = 52.4 cm (< bước lối đi giữa các dãy/bàn pin),
    các thành phần liên thông tự động tách rời theo từng cụm Block/String cục bộ,
    bảo toàn 100% nghiệm tối ưu toàn cục nhưng giảm độ phức tạp từ O(M^2 N) xuống O(sum m_c^3).
    """
    cand_to_dets: Dict[int, List[int]] = {}
    for d_idx, c_list in det_to_cands.items():
        for c_idx in c_list:
            cand_to_dets.setdefault(c_idx, []).append(d_idx)

    visited_dets: set[int] = set()
    visited_cands: set[int] = set()
    components: List[Tuple[List[int], List[int]]] = []

    for start_det in sorted(det_to_cands.keys()):
        if start_det in visited_dets or not det_to_cands[start_det]:
            continue
        components.append(
            _bfs_bipartite_component(
                start_det, det_to_cands, cand_to_dets, visited_dets, visited_cands
            )
        )

    return components


def evaluate_dual_threshold_qc(
    is_matched: bool,
    spatial_iou: float,
    centroid_error_cm: float,
    hungarian_margin: float,
    min_iou: float = DEFAULT_MIN_IOU,
    max_dist_cm: float = DEFAULT_SEARCH_RADIUS_M * 100.0,
    min_margin: float = DEFAULT_MIN_MARGIN,
    frame_aisle_intrusion_rate: float = 0.0,
    max_aisle_intrusion_rate: float = DEFAULT_MAX_AISLE_INTRUSION,
    frame_qc_flag_pending: bool = False,
    irradiance_wm2: Optional[float] = None,
    min_irradiance_wm2: float = 600.0,
) -> Tuple[Literal["AUTO_VERIFIED", "PENDING_QC"], List[str]]:
    """
    Cổng kiểm soát hai ngưỡng (Dual-Threshold Gating) kết hợp cổng QC từ Đầu việc 4.2 & IEC 62446-3.
    Trả về `(qc_status, qc_reasons)`.
    """
    reasons: List[str] = []
    if not is_matched:
        reasons.append("UNMATCHED_NO_CANDIDATE_OR_CAD_GAP")
    else:
        if spatial_iou < float(min_iou):
            reasons.append(f"LOW_IOU({spatial_iou:.3f}<{min_iou:.2f})")
        if centroid_error_cm >= float(max_dist_cm):
            reasons.append(f"DIST_EXCEEDS_RADIUS({centroid_error_cm:.1f}cm>={max_dist_cm:.1f}cm)")
        if hungarian_margin < float(min_margin):
            reasons.append(f"LOW_DECISION_MARGIN({hungarian_margin:.3f}<{min_margin:.2f})")

    if frame_aisle_intrusion_rate > float(max_aisle_intrusion_rate):
        reasons.append(
            f"FRAME_AISLE_INTRUSION({frame_aisle_intrusion_rate * 100.0:.2f}%>{max_aisle_intrusion_rate * 100.0:.1f}%)"
        )
    if frame_qc_flag_pending:
        reasons.append("FRAME_STRIP_QC_PENDING")
    if irradiance_wm2 is not None and float(irradiance_wm2) < float(min_irradiance_wm2):
        reasons.append(f"LOW_IRRADIANCE({float(irradiance_wm2):.1f}<{min_irradiance_wm2:.0f}Wm2)")

    status: Literal["AUTO_VERIFIED", "PENDING_QC"] = "AUTO_VERIFIED" if not reasons else "PENDING_QC"
    return status, reasons


class DualThresholdHungarianMatcher:
    """
    Bộ ghép cặp tối ưu Hungarian hai ngưỡng dùng chung cho cả:
      - Khớp toàn khung tấm pin (đánh giá độ chính xác định vị trên 4 nhà máy)
      - Khớp các phát hiện lỗi nhiệt (AI 2B -> RGB -> UTM -> `module_id`) trong Pipeline AI Worker.
    """

    def __init__(
        self,
        grid_index: SpatialGridIndex,
        radius_m: float = DEFAULT_SEARCH_RADIUS_M,
        alpha_iou: float = DEFAULT_ALPHA_IOU,
        min_iou: float = DEFAULT_MIN_IOU,
        min_margin: float = DEFAULT_MIN_MARGIN,
        max_aisle_intrusion_rate: float = DEFAULT_MAX_AISLE_INTRUSION,
        margin_probe_radius_m: Optional[float] = None,
    ) -> None:
        self.grid_index = grid_index
        self.radius_m = float(radius_m)
        self.alpha_iou = float(alpha_iou)
        self.min_iou = float(min_iou)
        self.min_margin = float(min_margin)
        self.max_aisle_intrusion_rate = float(max_aisle_intrusion_rate)
        # Bán kính dò ứng viên thứ 2 để đo chính xác Decision Margin (C_2nd - C_1st)
        # ngay cả khi ứng viên á quân nằm sát ngoài biên 52.4 cm (ví dụ bước tấm 96 cm).
        self.margin_probe_radius_m = (
            float(margin_probe_radius_m)
            if margin_probe_radius_m is not None
            else max(self.radius_m * 2.25, 1.25)
        )

    def _compute_second_best_competitor(
        self,
        plant_code: str,
        det_corners_utm: np.ndarray,
        det_centroid_utm: Tuple[float, float],
        assigned_module_id: str,
        local_costs: Dict[str, float],
    ) -> Tuple[float, Optional[str]]:
        """
        Tìm chi phí cạnh tranh tốt thứ hai `C_2nd` (khác `assigned_module_id`) để tính
        `hungarian_margin = C_2nd - C_1st`.
        Nếu trong bán kính `radius_m` đã có ứng viên thứ 2 thì lấy ngay; nếu chưa có thì
        dò lân cận trong `margin_probe_radius_m` qua `get_candidates_in_radius`.
        """
        best_alt_cost = 1.0
        best_alt_id: Optional[str] = None

        for mid, c_val in local_costs.items():
            if mid != assigned_module_id and c_val < best_alt_cost:
                best_alt_cost = c_val
                best_alt_id = mid

        if best_alt_id is not None:
            return float(best_alt_cost), best_alt_id

        # Dò vòng ngoài để xác định chính xác chi phí tấm láng giềng kế cận
        probe_cands = self.grid_index.get_candidates_in_radius(
            plant_code=plant_code,
            x_utm=det_centroid_utm[0],
            y_utm=det_centroid_utm[1],
            radius_m=self.margin_probe_radius_m,
        )
        for cand in probe_cands:
            if cand.module_id == assigned_module_id:
                continue
            c_val, _, _ = compute_pair_assignment_cost(
                det_corners_utm=det_corners_utm,
                det_centroid_utm=det_centroid_utm,
                candidate=cand,
                alpha=self.alpha_iou,
                d_max_m=self.radius_m,
            )
            if c_val < best_alt_cost:
                best_alt_cost = c_val
                best_alt_id = cand.module_id

        return float(best_alt_cost), best_alt_id

    def _build_bipartite_graph(
        self,
        code: str,
        detections: Sequence[ProjectedDetectionUTM],
    ) -> Tuple[
        List[ModuleCandidate],
        Dict[int, List[int]],
        Dict[Tuple[int, int], Tuple[float, float, float]],
        List[Dict[str, float]],
        List[Tuple[float, float]],
    ]:
        cand_id_to_col: Dict[str, int] = {}
        col_to_cand: List[ModuleCandidate] = []
        det_to_cands: Dict[int, List[int]] = {}
        edge_metrics: Dict[Tuple[int, int], Tuple[float, float, float]] = {}
        det_local_costs: List[Dict[str, float]] = [{} for _ in range(len(detections))]
        det_centroids: List[Tuple[float, float]] = []

        for i, det in enumerate(detections):
            cx, cy = det.resolved_centroid()
            det_centroids.append((cx, cy))
            cands = self.grid_index.get_candidates_in_radius(
                plant_code=code,
                x_utm=cx,
                y_utm=cy,
                radius_m=self.radius_m,
            )
            cols: List[int] = []
            for cand in cands:
                mid = cand.module_id
                if mid not in cand_id_to_col:
                    cand_id_to_col[mid] = len(col_to_cand)
                    col_to_cand.append(cand)
                c_col = cand_id_to_col[mid]
                cost, iou, dist_m = compute_pair_assignment_cost(
                    det_corners_utm=det.corners_utm,
                    det_centroid_utm=(cx, cy),
                    candidate=cand,
                    alpha=self.alpha_iou,
                    d_max_m=self.radius_m,
                )
                if dist_m <= self.radius_m + 1e-9:
                    cols.append(c_col)
                    edge_metrics[(i, c_col)] = (cost, iou, dist_m)
                    det_local_costs[i][mid] = cost
            det_to_cands[i] = cols

        return col_to_cand, det_to_cands, edge_metrics, det_local_costs, det_centroids

    @staticmethod
    def _solve_component_hungarian(
        comp_id: int,
        comp_dets: List[int],
        comp_cands: List[int],
        edge_metrics: Dict[Tuple[int, int], Tuple[float, float, float]],
        assigned_col_for_det: Dict[int, Tuple[int, int]],
    ) -> None:
        m_c = len(comp_dets)
        n_c = len(comp_cands)
        if m_c == 1 and n_c == 1:
            d_i, c_j = comp_dets[0], comp_cands[0]
            if (d_i, c_j) in edge_metrics:
                assigned_col_for_det[d_i] = (c_j, comp_id)
            return

        cost_mat = np.full((m_c, n_c + m_c), _FORBIDDEN_EDGE_COST, dtype=np.float64)
        for r_idx, d_i in enumerate(comp_dets):
            for c_idx, c_j in enumerate(comp_cands):
                if (d_i, c_j) in edge_metrics:
                    cost_mat[r_idx, c_idx] = edge_metrics[(d_i, c_j)][0]
            cost_mat[r_idx, n_c + r_idx] = _UNASSIGNED_DUMMY_COST

        row_ind, col_ind = linear_sum_assignment(cost_mat)
        for r_idx, c_idx in zip(row_ind, col_ind):
            if c_idx < n_c and cost_mat[r_idx, c_idx] < _UNASSIGNED_DUMMY_COST * 0.5:
                assigned_col_for_det[comp_dets[r_idx]] = (comp_cands[c_idx], comp_id)

    def match_frame(
        self,
        plant_code: str,
        detections: Sequence[ProjectedDetectionUTM],
        frame_aisle_intrusion_rate: float = 0.0,
        frame_qc_flag_pending: bool = False,
        irradiance_wm2: Optional[float] = None,
        enforce_irradiance_qc: bool = False,
    ) -> FrameMatchingSummary:
        """
        Giải bài toán ghép cặp tối ưu Hungarian hai ngưỡng trên 1 khung ảnh:
          1. Gọi `grid_index.get_candidates_in_radius(plant_code, x, y, radius_m=0.524)` cho từng phát hiện.
          2. Xây dựng đồ thị thưa hai phía và phân rã thành phần liên thông (Block/String).
          3. Trên mỗi thành phần (m_c phát hiện x n_c ứng viên), lập ma trận chi phí kèm m_c cột bù
             (`_UNASSIGNED_DUMMY_COST = 10.0`) và giải `scipy.optimize.linear_sum_assignment`.
          4. Tính `hungarian_margin`, `spatial_iou`, `centroid_error_cm` và áp dụng Dual-Threshold Gating.
        """
        t0 = time.perf_counter()
        code = plant_code.upper()
        n_det = len(detections)

        if n_det == 0:
            return FrameMatchingSummary(
                plant_code=code,
                method="PRUNED_HUNGARIAN",
                n_detections=0,
                n_matched=0,
                n_auto_verified=0,
                n_pending_qc=0,
                n_unmatched=0,
                n_components=0,
                max_component_size=0,
                mean_component_size=0.0,
                elapsed_ms=0.0,
                matches=[],
            )

        # Bước 1: Truy vấn ứng viên R-Tree/KD-Tree và tính chi phí các cạnh hợp lệ
        col_to_cand, det_to_cands, edge_metrics, det_local_costs, det_centroids = (
            self._build_bipartite_graph(code, detections)
        )

        # Bước 2: Phân rã thành phần liên thông trên đồ thị hai phía thưa
        components = _find_bipartite_connected_components(det_to_cands)

        # Bước 3: Giải Hungarian tối ưu độc lập trên từng thành phần liên thông
        assigned_col_for_det: Dict[int, Tuple[int, int]] = {}  # det_pos -> (global_c_col, comp_id)
        for comp_id, (comp_dets, comp_cands) in enumerate(components):
            self._solve_component_hungarian(
                comp_id, comp_dets, comp_cands, edge_metrics, assigned_col_for_det
            )

        # Bước 4: Áp dụng Dual-Threshold Gating & tính toán Decision Margin
        results: List[HungarianMatchResult] = []
        n_matched = 0
        n_auto = 0
        n_pending = 0
        n_unmatched = 0
        irr_for_qc = irradiance_wm2 if enforce_irradiance_qc else None

        for i, det in enumerate(detections):
            cand_count = len(det_to_cands[i])
            if i not in assigned_col_for_det:
                n_unmatched += 1
                n_pending += 1
                qc_status, qc_reasons = evaluate_dual_threshold_qc(
                    is_matched=False,
                    spatial_iou=0.0,
                    centroid_error_cm=float("inf"),
                    hungarian_margin=0.0,
                    min_iou=self.min_iou,
                    max_dist_cm=self.radius_m * 100.0,
                    min_margin=self.min_margin,
                    frame_aisle_intrusion_rate=frame_aisle_intrusion_rate,
                    max_aisle_intrusion_rate=self.max_aisle_intrusion_rate,
                    frame_qc_flag_pending=frame_qc_flag_pending,
                    irradiance_wm2=irr_for_qc,
                )
                results.append(
                    HungarianMatchResult(
                        det_idx=det.det_idx,
                        is_matched=False,
                        module_id=None,
                        mvt_id=None,
                        block_code=None,
                        string_code=None,
                        row_id=None,
                        pin_index=None,
                        assigned_cost=1.0,
                        second_best_cost=1.0,
                        hungarian_margin=0.0,
                        spatial_iou=0.0,
                        centroid_error_cm=float("inf"),
                        qc_status=qc_status,
                        qc_reasons=qc_reasons,
                        candidate_count=cand_count,
                        component_id=-1,
                    )
                )
                continue

            c_j, comp_id = assigned_col_for_det[i]
            cand = col_to_cand[c_j]
            cost, iou, dist_m = edge_metrics[(i, c_j)]
            err_cm = dist_m * 100.0

            second_cost, second_mid = self._compute_second_best_competitor(
                plant_code=code,
                det_corners_utm=det.corners_utm,
                det_centroid_utm=det_centroids[i],
                assigned_module_id=cand.module_id,
                local_costs=det_local_costs[i],
            )
            margin = float(second_cost - cost)

            qc_status, qc_reasons = evaluate_dual_threshold_qc(
                is_matched=True,
                spatial_iou=iou,
                centroid_error_cm=err_cm,
                hungarian_margin=margin,
                min_iou=self.min_iou,
                max_dist_cm=self.radius_m * 100.0,
                min_margin=self.min_margin,
                frame_aisle_intrusion_rate=frame_aisle_intrusion_rate,
                max_aisle_intrusion_rate=self.max_aisle_intrusion_rate,
                frame_qc_flag_pending=frame_qc_flag_pending,
                irradiance_wm2=irr_for_qc,
            )

            n_matched += 1
            if qc_status == "AUTO_VERIFIED":
                n_auto += 1
            else:
                n_pending += 1

            results.append(
                HungarianMatchResult(
                    det_idx=det.det_idx,
                    is_matched=True,
                    module_id=cand.module_id,
                    mvt_id=int(cand.mvt_id),
                    block_code=cand.block_code,
                    string_code=cand.string_code,
                    row_id=int(cand.row_id),
                    pin_index=int(cand.pin_index),
                    assigned_cost=round(cost, 6),
                    second_best_cost=round(second_cost, 6),
                    hungarian_margin=round(margin, 6),
                    spatial_iou=round(iou, 6),
                    centroid_error_cm=round(err_cm, 3),
                    qc_status=qc_status,
                    qc_reasons=qc_reasons,
                    candidate_count=cand_count,
                    component_id=comp_id,
                    candidate_centroid_utm=cand.centroid_utm,
                    candidate_corners_utm=cand.corners_utm,
                    second_best_module_id=second_mid,
                )
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        comp_sizes = [max(len(d), len(c)) for d, c in components]
        return FrameMatchingSummary(
            plant_code=code,
            method="PRUNED_HUNGARIAN",
            n_detections=n_det,
            n_matched=n_matched,
            n_auto_verified=n_auto,
            n_pending_qc=n_pending,
            n_unmatched=n_unmatched,
            n_components=len(components),
            max_component_size=max(comp_sizes) if comp_sizes else 0,
            mean_component_size=round(float(np.mean(comp_sizes)), 3) if comp_sizes else 0.0,
            elapsed_ms=round(elapsed_ms, 3),
            matches=results,
        )


class GreedyNearestMatcher:
    """
    Phương pháp đối chứng cơ sở: Gán tham lam gần nhất (Greedy Nearest Neighbor).
    Không giải tối ưu một-đối-một toàn cục (có thể gán trùng 2 phát hiện vào cùng 1 module_id
    hoặc bỏ lỡ cặp tối ưu hơn khi 2 tấm cạnh tranh), không áp dụng Dual-Threshold Margin Gating.
    """

    def __init__(
        self,
        grid_index: SpatialGridIndex,
        radius_m: float = DEFAULT_SEARCH_RADIUS_M,
        alpha_iou: float = DEFAULT_ALPHA_IOU,
        allow_duplicate_assignment: bool = True,
    ) -> None:
        self.grid_index = grid_index
        self.radius_m = float(radius_m)
        self.alpha_iou = float(alpha_iou)
        self.allow_duplicate_assignment = bool(allow_duplicate_assignment)

    def match_frame(
        self,
        plant_code: str,
        detections: Sequence[ProjectedDetectionUTM],
    ) -> FrameMatchingSummary:
        t0 = time.perf_counter()
        code = plant_code.upper()
        used_mids: set[str] = set()
        results: List[HungarianMatchResult] = []
        n_matched = 0
        n_unmatched = 0

        for det in detections:
            cx, cy = det.resolved_centroid()
            cands = self.grid_index.get_candidates_in_radius(
                plant_code=code,
                x_utm=cx,
                y_utm=cy,
                radius_m=self.radius_m,
            )
            best_cand: Optional[ModuleCandidate] = None
            best_dist = float("inf")
            best_cost = 1.0
            best_iou = 0.0

            for cand in cands:
                if (not self.allow_duplicate_assignment) and (cand.module_id in used_mids):
                    continue
                cost, iou, dist_m = compute_pair_assignment_cost(
                    det_corners_utm=det.corners_utm,
                    det_centroid_utm=(cx, cy),
                    candidate=cand,
                    alpha=self.alpha_iou,
                    d_max_m=self.radius_m,
                )
                if dist_m < best_dist:
                    best_dist = dist_m
                    best_cand = cand
                    best_cost = cost
                    best_iou = iou

            if best_cand is None:
                n_unmatched += 1
                results.append(
                    HungarianMatchResult(
                        det_idx=det.det_idx,
                        is_matched=False,
                        module_id=None,
                        mvt_id=None,
                        block_code=None,
                        string_code=None,
                        row_id=None,
                        pin_index=None,
                        assigned_cost=1.0,
                        second_best_cost=1.0,
                        hungarian_margin=0.0,
                        spatial_iou=0.0,
                        centroid_error_cm=float("inf"),
                        qc_status="PENDING_QC",
                        qc_reasons=["UNMATCHED_GREEDY"],
                        candidate_count=len(cands),
                    )
                )
            else:
                n_matched += 1
                used_mids.add(best_cand.module_id)
                results.append(
                    HungarianMatchResult(
                        det_idx=det.det_idx,
                        is_matched=True,
                        module_id=best_cand.module_id,
                        mvt_id=int(best_cand.mvt_id),
                        block_code=best_cand.block_code,
                        string_code=best_cand.string_code,
                        row_id=int(best_cand.row_id),
                        pin_index=int(best_cand.pin_index),
                        assigned_cost=round(best_cost, 6),
                        second_best_cost=1.0,
                        hungarian_margin=round(1.0 - best_cost, 6),
                        spatial_iou=round(best_iou, 6),
                        centroid_error_cm=round(best_dist * 100.0, 3),
                        qc_status="AUTO_VERIFIED",
                        qc_reasons=[],
                        candidate_count=len(cands),
                        candidate_centroid_utm=best_cand.centroid_utm,
                        candidate_corners_utm=best_cand.corners_utm,
                    )
                )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return FrameMatchingSummary(
            plant_code=code,
            method="GREEDY_NEAREST",
            n_detections=len(detections),
            n_matched=n_matched,
            n_auto_verified=n_matched,
            n_pending_qc=n_unmatched,
            n_unmatched=n_unmatched,
            n_components=1,
            max_component_size=len(detections),
            mean_component_size=float(len(detections)),
            elapsed_ms=round(elapsed_ms, 3),
            matches=results,
        )


def solve_dense_hungarian_benchmark(
    detections: Sequence[ProjectedDetectionUTM],
    candidates: Sequence[ModuleCandidate],
    alpha: float = DEFAULT_ALPHA_IOU,
    d_max_m: float = DEFAULT_SEARCH_RADIUS_M,
) -> Tuple[List[Optional[str]], float]:
    """
    Hàm đối chứng độ phức tạp O(M^2 * N): chạy Kuhn-Munkres trực tiếp trên toàn ma trận đặc
    (M phát hiện x N ứng viên) KHÔNG phân rã cụm & KHÔNG cắt tỉa R-Tree/KD-Tree.
    Dùng để chứng minh tốc độ vượt trội của Pruned Hungarian (O(sum m_c^3)) trong Chương 3 & 5.
    """
    t0 = time.perf_counter()
    m = len(detections)
    n = len(candidates)
    if m == 0 or n == 0:
        return [None] * m, 0.0

    cost_mat = np.full((m, n + m), _FORBIDDEN_EDGE_COST, dtype=np.float64)
    for i, det in enumerate(detections):
        cx, cy = det.resolved_centroid()
        for j, cand in enumerate(candidates):
            dx = cx - float(cand.centroid_utm[0])
            dy = cy - float(cand.centroid_utm[1])
            dist_m = math.hypot(dx, dy)
            if dist_m <= d_max_m + 1e-9:
                iou = compute_skew_iou(det.corners_utm, cand.corners_utm)
                cost_mat[i, j] = alpha * (1.0 - iou) + (1.0 - alpha) * min(dist_m / d_max_m, 1.0)
        cost_mat[i, n + i] = _UNASSIGNED_DUMMY_COST

    row_ind, col_ind = linear_sum_assignment(cost_mat)
    assigned: List[Optional[str]] = [None] * m
    for r, c in zip(row_ind, col_ind):
        if c < n and cost_mat[r, c] < _UNASSIGNED_DUMMY_COST * 0.5:
            assigned[r] = candidates[c].module_id

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return assigned, round(elapsed_ms, 3)
