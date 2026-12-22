#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Module 2 - Mapping (Đầu việc 5.2 — Thành viên 2):
Hợp nhất Khử Trùng lặp Đa Góc nhìn (`Multi-View Observation Aggregation`),
Liên kết Đồng thuận Đa khung (`Cross-Frame ID Consensus` / phát hiện `ID_CONFLICT`)
& Đồng bộ An toàn Thời gian về bảng `solar_modules` qua Trigger PostGIS (`MAX(flight_date)`).

Tuân thủ tuyệt đối Bản đặc tả V6.2, Kế hoạch phân công Đầu việc 5.2 và DATA_CONTRACT.md (V6.1):
  1. Liên kết các quan sát cùng lỗi vật lý trên chuỗi khung chồng lấn 70–80% để kiểm chứng
     `Cross-Frame ID Consensus`:
       - Nếu cùng 1 điểm lỗi nhiệt nhìn thấy trên >= 2 khung liên tiếp có xung đột `module_id`
         (`ID_CONFLICT`) -> gộp về `module_id` thắng đa số (phá hòa theo góc nhìn nadir nhất &
         Decision Margin lớn nhất) và tự động gắn cờ `qc_status = 'PENDING_QC'`.
  2. Gom nhóm toàn bộ quan sát theo khóa duy nhất `UNIQUE (campaign_id, module_id, fault_class)`:
       - Chọn bức ảnh có góc nhìn gần tâm quang học nhất (`MIN(dist_to_image_center_px)`)
         làm cặp ảnh minh chứng đại diện (`best_image_pair_id`, `RGB Crop`, `Thermal Crop`).
       - Giữ giá trị `MAX(temp_delta_measured_c)` và đếm `observation_count` (số khung quan sát).
       - Phân hạng chuẩn IEC TS 62446-3 (`iec_coa_class IN (2, 3)`, `om_priority IN ('LOW','MEDIUM','HIGH')`)
         và tính song song `temp_delta_norm_1000wm2_c`.
  3. Bulk UPSERT vào `module_inspection_logs` (`ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE`)
     để kích hoạt Trigger PL/pgSQL `trg_sync_module_health_after_inspection` (kiểm tra `flight_date = MAX(flight_date)`
     và chọn lỗi có mức độ nghiêm trọng cao nhất cập nhật về `solar_modules`).
  4. Hỗ trợ đối soát sạch bóng ma CSDL khi đợt bay mới nhất hoàn tất (`reconcile_latest_campaign_solar_modules`).
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

import cv2
import numpy as np

try:
    from modules.module2_uav_thermal_ai.preprocessing.iec_62446_3_classifier import (
        FAULT_CLASS_NAME_TO_ID,
        IEC_MIN_ANOMALY_DELTA_T_C,
        IEC_MIN_IRRADIANCE_WM2,
        SEVERITY_RANK,
        classify_iec_coa,
    )
except ImportError:
    _ROOT = Path(__file__).resolve().parents[3]
    if str(_ROOT) not in sys.path:
        sys.path.insert(0, str(_ROOT))
    from modules.module2_uav_thermal_ai.preprocessing.iec_62446_3_classifier import (
        FAULT_CLASS_NAME_TO_ID,
        IEC_MIN_ANOMALY_DELTA_T_C,
        IEC_MIN_IRRADIANCE_WM2,
        SEVERITY_RANK,
        classify_iec_coa,
    )


OM_PRIORITY_RANK: Dict[str, int] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
}


@dataclass
class RawFaultObservation:
    """
    Một quan sát lỗi nhiệt đơn lẻ trên 1 khung ảnh (`image_pair_id`) sau khi đã qua:
      AI 2B -> DJI Thermal SDK (dirp) -> DualSensorAligner -> BidirectionalStripHomography -> HungarianMatcher.
    """

    campaign_id: str
    image_pair_id: str
    strip_sequence_idx: int
    fault_class: str  # 'SingleHotSpot' | 'MultiHotSpot' | 'Bypass' | 'ModuleOpenCircuit'
    confidence: float
    temp_max_c: float
    temp_median_ref_c: float
    temp_delta_measured_c: float
    dist_to_image_center_px: float
    bbox_thermal_px: Dict[str, Any]  # {"corners": [[x,y],...], "x": ..., "y": ..., "w": ..., "h": ...}
    projected_centroid_utm: Tuple[float, float]
    projected_corners_utm: np.ndarray  # shape (4, 2)
    module_id: Optional[str]
    mvt_id: Optional[int]
    spatial_iou: float
    centroid_error_cm: float
    hungarian_margin: float
    anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"] = "BIDIRECTIONAL"
    frame_qc_status: Literal["AUTO_VERIFIED", "PENDING_QC"] = "AUTO_VERIFIED"
    frame_qc_reasons: List[str] = field(default_factory=list)
    frame_aisle_intrusion_rate: float = 0.0
    rgb_corners_px: Optional[np.ndarray] = None  # shape (4, 2) trên ảnh RGB _W.JPG
    thermal_corners_px: Optional[np.ndarray] = None  # shape (4, 2) trên ảnh nhiệt _T.JPG
    rgb_path: Optional[str] = None
    thermal_path: Optional[str] = None
    crop_rgb_url: Optional[str] = None
    crop_thermal_url: Optional[str] = None
    irradiance_wm2: float = 850.0


@dataclass
class AggregatedFaultRecord:
    """
    Bản ghi kết quả chẩn đoán tinh gọn cuối cùng sau khử trùng lặp đa góc nhìn,
    khớp 100% lược đồ bảng `module_inspection_logs` trong `01_schema.sql` & `DATA_CONTRACT.md`.
    """

    campaign_id: str
    module_id: str
    mvt_id: int
    best_image_pair_id: Optional[str]
    observation_count: int
    fault_class: str
    iec_coa_class: int  # 2 hoặc 3
    om_priority: str  # 'LOW' | 'MEDIUM' | 'HIGH'
    confidence: float
    temp_max_c: float
    temp_median_ref_c: float
    temp_delta_measured_c: float
    temp_delta_norm_1000wm2_c: float
    spatial_iou: float
    centroid_error_cm: float
    hungarian_margin: float
    anchoring_mode: Literal["BIDIRECTIONAL", "UNIDIRECTIONAL_RTK_CLAMPED"]
    qc_status: Literal["AUTO_VERIFIED", "PENDING_QC"]
    qc_reasons: List[str]
    reviewer_note: Optional[str]
    crop_rgb_url: Optional[str]
    crop_thermal_url: Optional[str]
    bbox_thermal_px: Dict[str, Any]
    hotspot_geom_wkt: Optional[str]
    min_dist_to_image_center_px: float
    cross_frame_conflict: bool = False
    observed_module_ids: List[str] = field(default_factory=list)
    source_image_pair_ids: List[str] = field(default_factory=list)
    best_rgb_path: Optional[str] = None
    best_thermal_path: Optional[str] = None
    best_rgb_corners_px: Optional[np.ndarray] = None
    best_thermal_corners_px: Optional[np.ndarray] = None

    def to_pubsub_module_item(self) -> Dict[str, Any]:
        """Chuyển đổi sang phần tử trong `updated_modules` chuẩn Mục 4.3 `DATA_CONTRACT.md`."""
        return {
            "mvt_id": int(self.mvt_id),
            "module_id": self.module_id,
            "fault_class": self.fault_class,
            "iec_coa_class": int(self.iec_coa_class),
            "om_priority": self.om_priority,
            "temp_delta_measured_c": round(float(self.temp_delta_measured_c), 2),
            "temp_delta_norm_1000wm2_c": round(float(self.temp_delta_norm_1000wm2_c), 2),
            "qc_status": self.qc_status,
        }


@dataclass
class MultiViewAggregationSummary:
    """Thống kê tổng hợp bước Khử trùng lặp Đa góc nhìn & Đồng thuận Đa khung."""

    campaign_id: str
    n_raw_observations: int
    n_matched_raw: int
    n_unmatched_dropped: int
    n_physical_tracks: int
    n_conflict_tracks: int
    n_aggregated_records: int
    n_duplicates_removed: int
    deduplication_ratio_pct: float
    n_auto_verified: int
    n_pending_qc: int
    records: List[AggregatedFaultRecord]


def corners_to_polygon_wkt(corners_utm: Optional[np.ndarray]) -> Optional[str]:
    """Chuyển 4 đỉnh tứ giác UTM (4, 2) thành chuỗi WKT `POLYGON((...))` khép kín cho PostGIS EPSG:32649."""
    if corners_utm is None:
        return None
    pts = np.asarray(corners_utm, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 3 or not np.all(np.isfinite(pts)):
        return None
    ring = list(pts) + [pts[0]]
    coord_str = ", ".join(f"{float(p[0]):.4f} {float(p[1]):.4f}" for p in ring)
    return f"POLYGON(({coord_str}))"


def bbox_dict_from_corners(corners_px: np.ndarray) -> Dict[str, Any]:
    """Đóng gói 4 đỉnh OBB (4, 2) trên ảnh nhiệt thành dict JSONB chuẩn lưu vào `bbox_thermal_px`."""
    pts = np.asarray(corners_px, dtype=np.float64).reshape(-1, 2)
    min_xy = pts.min(axis=0)
    max_xy = pts.max(axis=0)
    v = pts[1] - pts[0] if len(pts) >= 2 else np.array([1.0, 0.0])
    angle_deg = float(math.degrees(math.atan2(v[1], v[0])))
    return {
        "x": round(float(min_xy[0]), 2),
        "y": round(float(min_xy[1]), 2),
        "w": round(float(max_xy[0] - min_xy[0]), 2),
        "h": round(float(max_xy[1] - min_xy[1]), 2),
        "angle_deg": round(angle_deg, 2),
        "corners": [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in pts],
    }


def _score_track_for_obs(
    obs: RawFaultObservation,
    track: Sequence[RawFaultObservation],
    ox: float,
    oy: float,
    track_link_radius_m: float,
    max_frame_gap: int,
) -> Optional[float]:
    last = track[-1]
    if last.fault_class != obs.fault_class:
        return None
    same_mid = obs.module_id is not None and any(o.module_id == obs.module_id for o in track)
    same_frame = any(o.image_pair_id == obs.image_pair_id for o in track)
    if same_frame and not same_mid:
        return None
    frame_gap = abs(int(obs.strip_sequence_idx) - int(last.strip_sequence_idx))
    if frame_gap > max_frame_gap:
        return None
    min_d = min(
        math.hypot(ox - float(o.projected_centroid_utm[0]), oy - float(o.projected_centroid_utm[1]))
        for o in track[-3:]
    )
    if same_mid:
        return min_d * 0.5
    if min_d <= float(track_link_radius_m):
        return min_d
    return None


def _link_physical_defect_tracks(
    observations: Sequence[RawFaultObservation],
    track_link_radius_m: float = 1.25,
    max_frame_gap: int = 3,
) -> List[List[RawFaultObservation]]:
    """
    Liên kết các quan sát lỗi nhiệt trên các khung ảnh chồng lấn liên tiếp thành các chuỗi
    quỹ đạo vật lý (`physical defect tracks`) để kiểm tra `Cross-Frame ID Consensus`.

    Hai quan sát (trên 2 khung khác nhau cách nhau <= max_frame_gap, cùng `fault_class`)
    được liên kết cùng một khuyết tật vật lý nếu:
      - Đã cùng gán về 1 `module_id`, HOẶC
      - Tâm chiếu UTM nằm trong khoảng cách `track_link_radius_m` (mặc định 1.25 m,
        đủ bắt trường hợp trượt ±1 tấm giữa 2 khung liên tiếp trên mọi nhà máy).
    """
    if not observations:
        return []

    ordered = sorted(observations, key=lambda o: (o.strip_sequence_idx, o.image_pair_id, o.dist_to_image_center_px))
    tracks: List[List[RawFaultObservation]] = []

    for obs in ordered:
        best_track_idx: Optional[int] = None
        best_score = float("inf")
        ox, oy = float(obs.projected_centroid_utm[0]), float(obs.projected_centroid_utm[1])

        for t_idx, track in enumerate(tracks):
            score = _score_track_for_obs(obs, track, ox, oy, track_link_radius_m, max_frame_gap)
            if score is not None and score < best_score:
                best_score = score
                best_track_idx = t_idx

        if best_track_idx is not None:
            tracks[best_track_idx].append(obs)
        else:
            tracks.append([obs])

    return tracks


def _resolve_track_consensus(
    track: Sequence[RawFaultObservation],
) -> Tuple[Optional[str], Optional[int], bool, List[str]]:
    """
    Kiểm tra đồng thuận đa khung cho 1 track vật lý:
      - Nếu mọi quan sát đã ghép đều cùng 1 `module_id` -> không xung đột (`has_conflict = False`).
      - Nếu có >= 2 `module_id` khác nhau trên các khung chồng lấn -> `has_conflict = True` (`ID_CONFLICT`),
        chọn `module_id` thắng đa số (phá hòa bằng tổng `hungarian_margin`, rồi `MIN(dist_to_image_center_px)`).
    """
    matched_obs = [o for o in track if o.module_id is not None and o.mvt_id is not None]
    if not matched_obs:
        return None, None, False, []

    mid_counts = Counter(o.module_id for o in matched_obs)
    unique_mids = list(mid_counts.keys())
    has_conflict = len(unique_mids) > 1

    if not has_conflict:
        winner = unique_mids[0]
        winner_mvt = next(int(o.mvt_id) for o in matched_obs if o.module_id == winner)
        return winner, winner_mvt, False, unique_mids

    # Phá hòa khi có xung đột giữa các khung chồng lấn
    def _rank_key(mid: str) -> Tuple[int, float, float]:
        sub = [o for o in matched_obs if o.module_id == mid]
        count = len(sub)
        margin_sum = sum(float(o.hungarian_margin) for o in sub)
        min_nadir_dist = min(float(o.dist_to_image_center_px) for o in sub)
        return (count, margin_sum, -min_nadir_dist)

    winner = max(unique_mids, key=_rank_key)
    winner_mvt = next(int(o.mvt_id) for o in matched_obs if o.module_id == winner)
    ordered_mids = sorted(unique_mids, key=_rank_key, reverse=True)
    return winner, winner_mvt, True, ordered_mids


def _load_crop_source_image(
    img_path: str,
    image_cache: Optional[Dict[str, Optional[np.ndarray]]],
) -> Optional[np.ndarray]:
    p = Path(img_path)
    cache_key = str(p)
    if image_cache is not None and cache_key in image_cache:
        return image_cache[cache_key]
    if not p.exists():
        if image_cache is not None:
            image_cache[cache_key] = None
        return None
    raw = np.fromfile(str(p), dtype=np.uint8)
    img = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        img = None
    if image_cache is not None:
        image_cache[cache_key] = img
    return img


def _compute_normalized_pct_in_crop(
    raw_box: Tuple[float, float, float, float],
    crop_box: Tuple[int, int, int, int],
) -> Dict[str, Any]:
    x1, y1, x2, y2 = raw_box
    ix1, iy1, ix2, iy2 = crop_box
    cw = max(float(ix2 - ix1), 1.0)
    ch = max(float(iy2 - iy1), 1.0)
    return {
        "normalized_pct": True,
        "x": round(max(0.0, (x1 - ix1) / cw * 100.0), 2),
        "y": round(max(0.0, (y1 - iy1) / ch * 100.0), 2),
        "w": round(max(1.0, (x2 - x1) / cw * 100.0), 2),
        "h": round(max(1.0, (y2 - y1) / ch * 100.0), 2),
    }


def _write_nadir_crop(
    img_path: Optional[str],
    corners: Optional[np.ndarray],
    suffix: str,
    *,
    out_root: Path,
    base_name: str,
    safe_camp: str,
    url_prefix: str,
    pad_ratio: float,
    image_cache: Optional[Dict[str, Optional[np.ndarray]]],
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    if not img_path or corners is None:
        return None, None
    img = _load_crop_source_image(img_path, image_cache)
    if img is None or img.size == 0:
        return None, None
    h_img, w_img = img.shape[:2]
    pts = np.asarray(corners, dtype=np.float64).reshape(-1, 2)
    x1, y1 = float(pts[:, 0].min()), float(pts[:, 1].min())
    x2, y2 = float(pts[:, 0].max()), float(pts[:, 1].max())
    pw = max(x2 - x1, 16.0) * pad_ratio
    ph = max(y2 - y1, 16.0) * pad_ratio
    ix1 = max(0, int(math.floor(x1 - pw)))
    iy1 = max(0, int(math.floor(y1 - ph)))
    ix2 = min(w_img, int(math.ceil(x2 + pw)))
    iy2 = min(h_img, int(math.ceil(y2 + ph)))
    if ix2 <= ix1 or iy2 <= iy1:
        return None, None
    crop = img[iy1:iy2, ix1:ix2]
    ok, buf = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    if not ok:
        return None, None
    fname = f"{base_name}_{suffix}.jpg"
    target_path = (out_root / fname).resolve()
    if not target_path.is_relative_to(out_root):
        raise ValueError(f"Path Jail violation cho tệp crop: {target_path}")
    target_path.write_bytes(buf.tobytes())
    pct_box = _compute_normalized_pct_in_crop((x1, y1, x2, y2), (ix1, iy1, ix2, iy2))
    return f"{url_prefix.rstrip('/')}/{safe_camp}/{fname}", pct_box


def save_nadir_fault_crops(
    record: AggregatedFaultRecord,
    output_dir: str | Path,
    url_prefix: str = "/data/crops",
    pad_ratio: float = 0.35,
    image_cache: Optional[Dict[str, Optional[np.ndarray]]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Cắt và lưu cặp ảnh minh chứng RGB + Nhiệt từ bức ảnh gần tâm quang học nadir nhất.
    An toàn với đường dẫn Unicode trên Windows (dùng `cv2.imencode` + `Path.write_bytes`).
    Hỗ trợ `image_cache` để đọc mỗi tệp ảnh thô tối đa 1 lần trên RAM khi nhiều lỗi cùng nằm trên 1 khung.
    """
    base_dir = Path(output_dir).resolve()
    safe_camp = str(record.campaign_id).replace("/", "_").replace("\\", "_").replace("..", "_")
    out_root = (base_dir / safe_camp).resolve()
    if not out_root.is_relative_to(base_dir):
        raise ValueError(f"Path Jail violation cho thư mục crop: {out_root}")
    out_root.mkdir(parents=True, exist_ok=True)
    safe_mid = record.module_id.replace("/", "_").replace("\\", "_").replace("..", "_")
    safe_fault = str(record.fault_class).replace("/", "_").replace("\\", "_").replace("..", "_")
    base_name = f"{safe_mid}_{safe_fault}"

    crop_kwargs = {
        "out_root": out_root,
        "base_name": base_name,
        "safe_camp": safe_camp,
        "url_prefix": url_prefix,
        "pad_ratio": pad_ratio,
        "image_cache": image_cache,
    }
    rgb_url, _ = _write_nadir_crop(record.best_rgb_path, record.best_rgb_corners_px, "rgb", **crop_kwargs)
    therm_url, therm_pct_box = _write_nadir_crop(record.best_thermal_path, record.best_thermal_corners_px, "thermal", **crop_kwargs)
    if rgb_url:
        record.crop_rgb_url = rgb_url
    if therm_url:
        record.crop_thermal_url = therm_url
    if therm_pct_box is not None and isinstance(record.bbox_thermal_px, dict):
        # Preserve original thermal pixel coords under raw_px while exposing clipped crop-relative %
        raw_px = {
            k: record.bbox_thermal_px[k]
            for k in ("x", "y", "w", "h")
            if k in record.bbox_thermal_px and not record.bbox_thermal_px.get("normalized_pct")
        }
        updated_bbox = dict(record.bbox_thermal_px)
        if raw_px:
            updated_bbox["raw_px"] = raw_px
        updated_bbox.update(therm_pct_box)
        record.bbox_thermal_px = updated_bbox
    return rgb_url, therm_url


class MultiViewObservationAggregator:
    """
    Bộ hợp nhất khử trùng lặp đa góc nhìn (`Multi-View Observation Aggregation`)
    đảm bảo tính duy nhất `UNIQUE(campaign_id, module_id, fault_class)` trước khi UPSERT vào PostGIS.
    """

    def __init__(
        self,
        track_link_radius_m: float = 1.25,
        max_frame_gap: int = 3,
        enforce_irradiance_qc: bool = True,
        min_observations_for_auto_verify: int = 1,
    ) -> None:
        self.track_link_radius_m = float(track_link_radius_m)
        self.max_frame_gap = int(max_frame_gap)
        self.enforce_irradiance_qc = bool(enforce_irradiance_qc)
        self.min_observations_for_auto_verify = int(max(1, min_observations_for_auto_verify))

    @staticmethod
    def _group_tracks_by_key(
        tracks: Sequence[Sequence[RawFaultObservation]],
    ) -> Tuple[
        Dict[Tuple[str, str, str], List[RawFaultObservation]],
        Dict[Tuple[str, str, str], int],
        Dict[Tuple[str, str, str], bool],
        Dict[Tuple[str, str, str], set[str]],
        int,
    ]:
        grouped: Dict[Tuple[str, str, str], List[RawFaultObservation]] = defaultdict(list)
        group_mvt: Dict[Tuple[str, str, str], int] = {}
        group_conflict: Dict[Tuple[str, str, str], bool] = defaultdict(bool)
        group_observed_mids: Dict[Tuple[str, str, str], set[str]] = defaultdict(set)
        n_conflict_tracks = 0

        for track in tracks:
            winner_mid, winner_mvt, has_conflict, obs_mids = _resolve_track_consensus(track)
            if winner_mid is None or winner_mvt is None:
                continue
            if has_conflict:
                n_conflict_tracks += 1
            key = (track[0].campaign_id, winner_mid, track[0].fault_class)
            grouped[key].extend(track)
            group_mvt[key] = winner_mvt
            if has_conflict:
                group_conflict[key] = True
            group_observed_mids[key].update(obs_mids)

        return grouped, group_mvt, group_conflict, group_observed_mids, n_conflict_tracks

    def _build_aggregated_record(
        self,
        key: Tuple[str, str, str],
        obs_list: List[RawFaultObservation],
        mvt_id: int,
        has_conflict: bool,
        obs_mids: List[str],
        irradiance_wm2: Optional[float],
        crop_output_dir: Optional[str | Path],
        image_cache: Optional[Dict[str, Optional[np.ndarray]]] = None,
    ) -> AggregatedFaultRecord:
        camp_id, mid, fault_cls = key
        aligned_obs = [o for o in obs_list if o.module_id == mid] or obs_list
        best_nadir = min(
            aligned_obs,
            key=lambda o: (float(o.dist_to_image_center_px), -float(o.hungarian_margin), -float(o.spatial_iou)),
        )
        peak_thermal = max(
            obs_list,
            key=lambda o: (float(o.temp_delta_measured_c), float(o.temp_max_c)),
        )
        eff_irr = float(irradiance_wm2) if irradiance_wm2 is not None else float(peak_thermal.irradiance_wm2)
        iec = classify_iec_coa(
            fault_class=fault_cls,
            temp_max_c=peak_thermal.temp_max_c,
            temp_median_ref_c=peak_thermal.temp_median_ref_c,
            irradiance_wm2=eff_irr,
        )

        distinct_pairs = sorted({o.image_pair_id for o in obs_list})
        obs_count = len(distinct_pairs)
        max_conf = max(float(o.confidence) for o in obs_list)

        reasons: List[str] = list(best_nadir.frame_qc_reasons)
        if best_nadir.frame_qc_status != "AUTO_VERIFIED" and not reasons:
            reasons.append("NADIR_VIEW_PENDING_QC")
        if has_conflict:
            reasons.append(f"CROSS_FRAME_ID_CONFLICT({' vs '.join(obs_mids)})")
        if obs_count < self.min_observations_for_auto_verify:
            reasons.append(f"SINGLE_VIEW_ONLY(obs={obs_count}<{self.min_observations_for_auto_verify})")
        if (
            self.enforce_irradiance_qc
            and eff_irr < IEC_MIN_IRRADIANCE_WM2
            and not any(r.startswith("LOW_IRRADIANCE") for r in reasons)
        ):
            reasons.append(f"LOW_IRRADIANCE({eff_irr:.1f}<{IEC_MIN_IRRADIANCE_WM2:.0f}Wm2)")
        if iec.low_delta_t_warning and not any(r.startswith("LOW_DELTA_T") for r in reasons):
            reasons.append(
                f"LOW_DELTA_T({iec.temp_delta_measured_c:.2f}<{IEC_MIN_ANOMALY_DELTA_T_C:.1f}C)"
            )

        dedup_reasons = list(dict.fromkeys(reasons))
        final_qc: Literal["AUTO_VERIFIED", "PENDING_QC"] = "AUTO_VERIFIED" if not dedup_reasons else "PENDING_QC"
        reviewer_note = "; ".join(dedup_reasons) if final_qc == "PENDING_QC" else None

        rec = AggregatedFaultRecord(
            campaign_id=camp_id,
            module_id=mid,
            mvt_id=int(mvt_id),
            best_image_pair_id=best_nadir.image_pair_id,
            observation_count=obs_count,
            fault_class=fault_cls,
            iec_coa_class=int(iec.iec_coa_class),
            om_priority=str(iec.om_priority or "MEDIUM"),
            confidence=round(max_conf, 4),
            temp_max_c=round(float(iec.temp_max_c), 2),
            temp_median_ref_c=round(float(iec.temp_median_ref_c), 2),
            temp_delta_measured_c=round(float(iec.temp_delta_measured_c), 2),
            temp_delta_norm_1000wm2_c=round(float(iec.temp_delta_norm_1000wm2_c), 2),
            spatial_iou=round(float(best_nadir.spatial_iou), 4),
            centroid_error_cm=round(float(best_nadir.centroid_error_cm), 2),
            hungarian_margin=round(float(best_nadir.hungarian_margin), 4),
            anchoring_mode=best_nadir.anchoring_mode,
            qc_status=final_qc,
            qc_reasons=dedup_reasons,
            reviewer_note=reviewer_note,
            crop_rgb_url=best_nadir.crop_rgb_url,
            crop_thermal_url=best_nadir.crop_thermal_url,
            bbox_thermal_px=best_nadir.bbox_thermal_px,
            hotspot_geom_wkt=corners_to_polygon_wkt(best_nadir.projected_corners_utm),
            min_dist_to_image_center_px=round(float(best_nadir.dist_to_image_center_px), 2),
            cross_frame_conflict=has_conflict,
            observed_module_ids=obs_mids,
            source_image_pair_ids=distinct_pairs,
            best_rgb_path=best_nadir.rgb_path,
            best_thermal_path=best_nadir.thermal_path,
            best_rgb_corners_px=best_nadir.rgb_corners_px,
            best_thermal_corners_px=best_nadir.thermal_corners_px,
        )
        if crop_output_dir is not None:
            save_nadir_fault_crops(rec, output_dir=crop_output_dir, image_cache=image_cache)
        return rec

    def aggregate(
        self,
        observations: Sequence[RawFaultObservation],
        campaign_id: Optional[str] = None,
        irradiance_wm2: Optional[float] = None,
        crop_output_dir: Optional[str | Path] = None,
        preloaded_images: Optional[Dict[str, Optional[np.ndarray]]] = None,
    ) -> MultiViewAggregationSummary:
        """
        Thực hiện quy trình 3 bước khử trùng lặp đa góc nhìn:
          1. Liên kết track vật lý đa khung và phát hiện `CROSS_FRAME_ID_CONFLICT`.
          2. Gom nhóm theo bộ khóa duy nhất `(campaign_id, module_id, fault_class)`.
          3. Với mỗi nhóm:
             - Chọn ảnh đại diện gần tâm quang học nadir nhất (`MIN(dist_to_image_center_px)`).
             - Chọn `MAX(temp_delta_measured_c)` và phân hạng IEC TS 62446-3 (`CoA 2 / 3`, `om_priority`, `ΔT_norm`).
             - Chốt trạng thái `AUTO_VERIFIED` hoặc `PENDING_QC` (nếu có vi phạm Dual-Threshold,
               Aisle-Intrusion > 8%, `CROSS_FRAME_ID_CONFLICT`, hoặc bức xạ G_POA < 600 W/m²).
        """
        n_raw = len(observations)
        resolved_campaign = campaign_id or (observations[0].campaign_id if observations else "UNKNOWN")

        if n_raw == 0:
            return MultiViewAggregationSummary(
                campaign_id=resolved_campaign,
                n_raw_observations=0,
                n_matched_raw=0,
                n_unmatched_dropped=0,
                n_physical_tracks=0,
                n_conflict_tracks=0,
                n_aggregated_records=0,
                n_duplicates_removed=0,
                deduplication_ratio_pct=0.0,
                n_auto_verified=0,
                n_pending_qc=0,
                records=[],
            )

        valid_obs = [o for o in observations if o.fault_class in FAULT_CLASS_NAME_TO_ID]
        unmatched = [o for o in valid_obs if o.module_id is None or o.mvt_id is None]
        matched = [o for o in valid_obs if o.module_id is not None and o.mvt_id is not None]

        tracks = _link_physical_defect_tracks(
            matched,
            track_link_radius_m=self.track_link_radius_m,
            max_frame_gap=self.max_frame_gap,
        )
        grouped, group_mvt, group_conflict, group_observed_mids, n_conflict_tracks = (
            self._group_tracks_by_key(tracks)
        )

        records: List[AggregatedFaultRecord] = []
        n_auto = 0
        n_pending = 0
        crop_image_cache: Optional[Dict[str, Optional[np.ndarray]]] = None
        if crop_output_dir is not None:
            crop_image_cache = dict(preloaded_images) if preloaded_images else {}
        try:
            for key in sorted(grouped.keys()):
                rec = self._build_aggregated_record(
                    key=key,
                    obs_list=grouped[key],
                    mvt_id=group_mvt[key],
                    has_conflict=bool(group_conflict[key]),
                    obs_mids=sorted(group_observed_mids[key]),
                    irradiance_wm2=irradiance_wm2,
                    crop_output_dir=crop_output_dir,
                    image_cache=crop_image_cache,
                )
                if rec.qc_status == "AUTO_VERIFIED":
                    n_auto += 1
                else:
                    n_pending += 1
                records.append(rec)
        finally:
            if crop_image_cache is not None:
                crop_image_cache.clear()

        n_matched_raw = len(matched)
        n_agg = len(records)
        n_dups = max(0, n_matched_raw - n_agg)
        dedup_pct = (100.0 * n_dups / n_matched_raw) if n_matched_raw > 0 else 0.0

        return MultiViewAggregationSummary(
            campaign_id=resolved_campaign,
            n_raw_observations=n_raw,
            n_matched_raw=n_matched_raw,
            n_unmatched_dropped=len(unmatched),
            n_physical_tracks=len(tracks),
            n_conflict_tracks=n_conflict_tracks,
            n_aggregated_records=n_agg,
            n_duplicates_removed=n_dups,
            deduplication_ratio_pct=round(dedup_pct, 2),
            n_auto_verified=n_auto,
            n_pending_qc=n_pending,
            records=records,
        )


# =============================================================================
# ĐỒNG BỘ AN TOÀN THỜI GIAN VỀ POSTGIS (`module_inspection_logs` -> `solar_modules`)
# =============================================================================

_UPSERT_INSPECTION_LOG_SQL = """
INSERT INTO module_inspection_logs (
    campaign_id,
    module_id,
    best_image_pair_id,
    observation_count,
    fault_class,
    iec_coa_class,
    om_priority,
    confidence,
    temp_max_c,
    temp_median_ref_c,
    temp_delta_measured_c,
    temp_delta_norm_1000wm2_c,
    spatial_iou,
    centroid_error_cm,
    hungarian_margin,
    anchoring_mode,
    qc_status,
    reviewer_note,
    crop_rgb_url,
    crop_thermal_url,
    bbox_thermal_px,
    hotspot_geom
)
VALUES (
    %s, %s, %s, %s,
    %s, %s, %s, %s,
    %s, %s, %s, %s,
    %s, %s, %s, %s,
    %s, %s, %s, %s,
    %s::jsonb,
    ST_GeomFromText(NULLIF(%s::text, ''), 32649)
)
ON CONFLICT (campaign_id, module_id, fault_class) DO UPDATE SET
    -- Bảo vệ ảnh đại diện Nadir khi 2 dải bay song song chồng lấn ngang (cross-strip overlap):
    -- chỉ thay ảnh minh chứng khi góc nhìn mới có spatial_iou cao hơn (hoặc bằng nhưng centroid_error_cm nhỏ hơn).
    best_image_pair_id = CASE
        WHEN module_inspection_logs.best_image_pair_id IS NULL
          OR COALESCE(EXCLUDED.spatial_iou, 0.0) > COALESCE(module_inspection_logs.spatial_iou, 0.0)
          OR (
              COALESCE(EXCLUDED.spatial_iou, 0.0) = COALESCE(module_inspection_logs.spatial_iou, 0.0)
              AND COALESCE(EXCLUDED.centroid_error_cm, 9999.0) <= COALESCE(module_inspection_logs.centroid_error_cm, 9999.0)
          )
            THEN COALESCE(EXCLUDED.best_image_pair_id, module_inspection_logs.best_image_pair_id)
        ELSE module_inspection_logs.best_image_pair_id
    END,
    observation_count = CASE
        WHEN %s::boolean THEN EXCLUDED.observation_count
        WHEN module_inspection_logs.best_image_pair_id IS NOT DISTINCT FROM EXCLUDED.best_image_pair_id
            THEN GREATEST(module_inspection_logs.observation_count, EXCLUDED.observation_count)
        ELSE (module_inspection_logs.observation_count + EXCLUDED.observation_count)::SMALLINT
    END,
    iec_coa_class = GREATEST(module_inspection_logs.iec_coa_class, EXCLUDED.iec_coa_class),
    om_priority = CASE
        WHEN module_inspection_logs.om_priority = 'HIGH' OR EXCLUDED.om_priority = 'HIGH' THEN 'HIGH'
        WHEN module_inspection_logs.om_priority = 'MEDIUM' OR EXCLUDED.om_priority = 'MEDIUM' THEN 'MEDIUM'
        ELSE 'LOW'
    END,
    confidence = GREATEST(module_inspection_logs.confidence, EXCLUDED.confidence),
    -- Cập nhật đồng bộ bộ 4 thông số nhiệt theo cùng 1 quan sát thắng cực đại ΔT_measured
    -- để luôn bảo toàn đẳng thức vật lý Tmax - Tref = ΔT_measured và tính nhất quán với ΔT_norm.
    temp_max_c = CASE
        WHEN EXCLUDED.temp_delta_measured_c > module_inspection_logs.temp_delta_measured_c
          OR (
              EXCLUDED.temp_delta_measured_c = module_inspection_logs.temp_delta_measured_c
              AND EXCLUDED.temp_max_c >= module_inspection_logs.temp_max_c
          )
            THEN EXCLUDED.temp_max_c
        ELSE module_inspection_logs.temp_max_c
    END,
    temp_median_ref_c = CASE
        WHEN EXCLUDED.temp_delta_measured_c > module_inspection_logs.temp_delta_measured_c
          OR (
              EXCLUDED.temp_delta_measured_c = module_inspection_logs.temp_delta_measured_c
              AND EXCLUDED.temp_max_c >= module_inspection_logs.temp_max_c
          )
            THEN EXCLUDED.temp_median_ref_c
        ELSE module_inspection_logs.temp_median_ref_c
    END,
    temp_delta_measured_c = CASE
        WHEN EXCLUDED.temp_delta_measured_c > module_inspection_logs.temp_delta_measured_c
          OR (
              EXCLUDED.temp_delta_measured_c = module_inspection_logs.temp_delta_measured_c
              AND EXCLUDED.temp_max_c >= module_inspection_logs.temp_max_c
          )
            THEN EXCLUDED.temp_delta_measured_c
        ELSE module_inspection_logs.temp_delta_measured_c
    END,
    temp_delta_norm_1000wm2_c = CASE
        WHEN EXCLUDED.temp_delta_measured_c > module_inspection_logs.temp_delta_measured_c
          OR (
              EXCLUDED.temp_delta_measured_c = module_inspection_logs.temp_delta_measured_c
              AND EXCLUDED.temp_max_c >= module_inspection_logs.temp_max_c
          )
            THEN EXCLUDED.temp_delta_norm_1000wm2_c
        ELSE module_inspection_logs.temp_delta_norm_1000wm2_c
    END,
    spatial_iou = GREATEST(COALESCE(module_inspection_logs.spatial_iou, 0.0), COALESCE(EXCLUDED.spatial_iou, 0.0)),
    centroid_error_cm = LEAST(
        COALESCE(module_inspection_logs.centroid_error_cm, 9999.0),
        COALESCE(EXCLUDED.centroid_error_cm, 9999.0)
    ),
    hungarian_margin = CASE
        WHEN EXCLUDED.qc_status = 'PENDING_QC'
            THEN LEAST(COALESCE(module_inspection_logs.hungarian_margin, 1.0), COALESCE(EXCLUDED.hungarian_margin, 1.0))
        ELSE GREATEST(COALESCE(module_inspection_logs.hungarian_margin, 0.0), COALESCE(EXCLUDED.hungarian_margin, 0.0))
    END,
    anchoring_mode = CASE
        WHEN module_inspection_logs.anchoring_mode = 'UNIDIRECTIONAL_RTK_CLAMPED'
          OR EXCLUDED.anchoring_mode = 'UNIDIRECTIONAL_RTK_CLAMPED'
            THEN 'UNIDIRECTIONAL_RTK_CLAMPED'
        ELSE 'BIDIRECTIONAL'
    END,
    qc_status = CASE
        -- Không bao giờ ghi đè quyết định đã duyệt của kỹ sư O&M
        WHEN module_inspection_logs.qc_status IN ('HUMAN_CONFIRMED', 'HUMAN_CORRECTED', 'QC_REJECTED')
            THEN module_inspection_logs.qc_status
        WHEN module_inspection_logs.qc_status = 'PENDING_QC' OR EXCLUDED.qc_status = 'PENDING_QC'
            THEN 'PENDING_QC'
        ELSE EXCLUDED.qc_status
    END,
    reviewer_note = COALESCE(module_inspection_logs.reviewer_note, EXCLUDED.reviewer_note),
    crop_rgb_url = CASE
        WHEN module_inspection_logs.crop_rgb_url IS NULL
          OR COALESCE(EXCLUDED.spatial_iou, 0.0) > COALESCE(module_inspection_logs.spatial_iou, 0.0)
          OR (
              COALESCE(EXCLUDED.spatial_iou, 0.0) = COALESCE(module_inspection_logs.spatial_iou, 0.0)
              AND COALESCE(EXCLUDED.centroid_error_cm, 9999.0) <= COALESCE(module_inspection_logs.centroid_error_cm, 9999.0)
          )
            THEN COALESCE(EXCLUDED.crop_rgb_url, module_inspection_logs.crop_rgb_url)
        ELSE module_inspection_logs.crop_rgb_url
    END,
    crop_thermal_url = CASE
        WHEN module_inspection_logs.crop_thermal_url IS NULL
          OR COALESCE(EXCLUDED.spatial_iou, 0.0) > COALESCE(module_inspection_logs.spatial_iou, 0.0)
          OR (
              COALESCE(EXCLUDED.spatial_iou, 0.0) = COALESCE(module_inspection_logs.spatial_iou, 0.0)
              AND COALESCE(EXCLUDED.centroid_error_cm, 9999.0) <= COALESCE(module_inspection_logs.centroid_error_cm, 9999.0)
          )
            THEN COALESCE(EXCLUDED.crop_thermal_url, module_inspection_logs.crop_thermal_url)
        ELSE module_inspection_logs.crop_thermal_url
    END,
    bbox_thermal_px = CASE
        WHEN COALESCE(EXCLUDED.spatial_iou, 0.0) > COALESCE(module_inspection_logs.spatial_iou, 0.0)
          OR (
              COALESCE(EXCLUDED.spatial_iou, 0.0) = COALESCE(module_inspection_logs.spatial_iou, 0.0)
              AND COALESCE(EXCLUDED.centroid_error_cm, 9999.0) <= COALESCE(module_inspection_logs.centroid_error_cm, 9999.0)
          )
            THEN EXCLUDED.bbox_thermal_px
        ELSE module_inspection_logs.bbox_thermal_px
    END,
    hotspot_geom = CASE
        WHEN module_inspection_logs.hotspot_geom IS NULL
          OR COALESCE(EXCLUDED.spatial_iou, 0.0) > COALESCE(module_inspection_logs.spatial_iou, 0.0)
          OR (
              COALESCE(EXCLUDED.spatial_iou, 0.0) = COALESCE(module_inspection_logs.spatial_iou, 0.0)
              AND COALESCE(EXCLUDED.centroid_error_cm, 9999.0) <= COALESCE(module_inspection_logs.centroid_error_cm, 9999.0)
          )
            THEN COALESCE(EXCLUDED.hotspot_geom, module_inspection_logs.hotspot_geom)
        ELSE module_inspection_logs.hotspot_geom
    END,
    updated_at = NOW();
"""


_SQL_CAMPAIGN_LATEST_STATUS = """
SELECT c.plant_id,
       (
           c.status NOT IN ('PENDING', 'FAILED')
           AND c.id = (
               SELECT fc.id
               FROM flight_campaigns fc
               WHERE fc.plant_id = c.plant_id
                 AND fc.status NOT IN ('PENDING', 'FAILED')
                 AND (
                     fc.status = 'COMPLETED'
                     OR fc.id = c.id
                     OR EXISTS (
                         SELECT 1 FROM module_inspection_logs l2 WHERE l2.campaign_id = fc.id
                     )
                 )
               ORDER BY fc.flight_date DESC, fc.created_at DESC
               LIMIT 1
           )
       )
FROM flight_campaigns c
WHERE c.id = %s
"""


def _query_campaign_latest_status(cur: Any, campaign_id: str) -> Tuple[Optional[int], bool]:
    """Truy vấn `(plant_id, is_latest_campaign)` thống nhất với logic Trigger `02_triggers.sql`."""
    cur.execute(_SQL_CAMPAIGN_LATEST_STATUS, (campaign_id,))
    row = cur.fetchone()
    if row is None:
        return None, True
    plant_id = int(row[0]) if row[0] is not None else None
    is_latest = bool(row[1]) if row[1] is not None else True
    return plant_id, is_latest


def upsert_aggregated_faults_to_postgis(
    conn: Any,
    records: Sequence[AggregatedFaultRecord],
    replace_observation_count: bool = False,
    commit: bool = True,
    campaign_id: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], bool]:
    """
    Bulk UPSERT danh sách bản ghi đã khử trùng lặp vào `module_inspection_logs`.
    Khi ghi vào `module_inspection_logs`, PostgreSQL Trigger `trg_sync_module_health_after_inspection`
    (`02_triggers.sql`) sẽ tự động kiểm tra:
      - `IF v_camp_date = MAX(flight_date)` của nhà máy -> mới đồng bộ về `solar_modules`.
      - Ưu tiên `iec_coa_class DESC`, độ nghiêm trọng `ModuleOpenCircuit > Bypass > MultiHotSpot > SingleHotSpot`
        và `temp_delta_measured_c DESC` khi 1 tấm pin mắc đồng thời nhiều lỗi.

    Trả về:
      - `updated_modules`: danh sách payload chuẩn `DATA_CONTRACT.md` Mục 4.3 (`pubsub:solargis:campaign_events`)
      - `is_latest_campaign`: cờ xác nhận đợt bay này có phải đợt bay mới nhất của nhà máy hay không.
    """
    if not records:
        if not campaign_id:
            return [], True
        with conn.cursor() as cur:
            _, is_latest_empty = _query_campaign_latest_status(cur, campaign_id)
        return [], is_latest_empty

    campaign_id = campaign_id or records[0].campaign_id
    params_batch: List[Tuple[Any, ...]] = []
    module_ids_needed = list({r.module_id for r in records})

    for rec in records:
        bbox_json = json.dumps(rec.bbox_thermal_px, ensure_ascii=False)
        params_batch.append(
            (
                rec.campaign_id,
                rec.module_id,
                rec.best_image_pair_id,
                int(rec.observation_count),
                rec.fault_class,
                int(rec.iec_coa_class),
                rec.om_priority,
                float(rec.confidence),
                float(rec.temp_max_c),
                float(rec.temp_median_ref_c),
                float(rec.temp_delta_measured_c),
                float(rec.temp_delta_norm_1000wm2_c),
                float(rec.spatial_iou),
                float(rec.centroid_error_cm),
                float(rec.hungarian_margin),
                rec.anchoring_mode,
                rec.qc_status,
                rec.reviewer_note,
                rec.crop_rgb_url,
                rec.crop_thermal_url,
                bbox_json,
                rec.hotspot_geom_wkt,
                bool(replace_observation_count),
            )
        )

    db_mvt_map: Dict[str, int] = {}

    with conn.cursor() as cur:
        cur.executemany(_UPSERT_INSPECTION_LOG_SQL, params_batch)
        _, is_latest = _query_campaign_latest_status(cur, campaign_id)

        # Tra cứu lại mvt_id thực tế trong PostGIS để đảm bảo 100% khớp khóa nguyên WebGL
        cur.execute(
            "SELECT module_id, mvt_id FROM solar_modules WHERE module_id = ANY(%s)",
            (module_ids_needed,),
        )
        for mid_db, mvt_db in cur.fetchall():
            db_mvt_map[str(mid_db)] = int(mvt_db)

    if commit:
        conn.commit()

    # Nếu 1 module có nhiều lớp lỗi trong cùng lô, trả về bản ghi nặng nhất cho sự kiện SSE
    updated_modules = _build_pubsub_module_items(records, db_mvt_map)
    return updated_modules, is_latest


def _build_pubsub_module_items(
    records: Sequence[AggregatedFaultRecord],
    db_mvt_map: Dict[str, int],
) -> List[Dict[str, Any]]:
    best_per_module: Dict[str, AggregatedFaultRecord] = {}
    for rec in records:
        prev = best_per_module.get(rec.module_id)
        if prev is None:
            best_per_module[rec.module_id] = rec
            continue
        rank_new = (rec.iec_coa_class, SEVERITY_RANK.get(rec.fault_class, 0), rec.temp_delta_measured_c)
        rank_old = (prev.iec_coa_class, SEVERITY_RANK.get(prev.fault_class, 0), prev.temp_delta_measured_c)
        if rank_new > rank_old:
            best_per_module[rec.module_id] = rec

    updated_modules: List[Dict[str, Any]] = []
    for rec in best_per_module.values():
        item = rec.to_pubsub_module_item()
        if rec.module_id in db_mvt_map:
            item["mvt_id"] = db_mvt_map[rec.module_id]
        updated_modules.append(item)
    return updated_modules


def reconcile_latest_campaign_solar_modules(
    conn: Any,
    campaign_id: str,
    commit: bool = True,
) -> int:
    """
    Vá triệt để Edge Case "Bóng ma cấp CSDL" (Đầu việc 4.3 & 5.2):
    Khi một đợt bay toàn trạm có `flight_date = MAX(flight_date)` chuyển sang `COMPLETED`,
    các tấm pin từng bị lỗi ở đợt bay cũ nhưng KHÔNG còn bản ghi lỗi hợp lệ (`qc_status <> 'QC_REJECTED'`)
    trong đợt bay mới nhất sẽ được tự động đưa về `'NORMAL'` và `current_coa_class = 1`.
    Trả về số lượng tấm pin đã được đặt lại về NORMAL.
    """
    reset_count = 0
    with conn.cursor() as cur:
        plant_id, is_latest = _query_campaign_latest_status(cur, campaign_id)
        if plant_id is None or not is_latest:
            return 0

        cur.execute(
            """
            UPDATE solar_modules m
            SET current_health_status = 'NORMAL',
                current_coa_class = 1
            WHERE m.plant_id = %s
              AND (m.current_health_status <> 'NORMAL' OR m.current_coa_class <> 1)
              AND NOT EXISTS (
                  SELECT 1
                  FROM module_inspection_logs l
                  WHERE l.campaign_id = %s
                    AND l.module_id = m.module_id
                    AND l.qc_status <> 'QC_REJECTED'
              )
            """,
            (plant_id, campaign_id),
        )
        reset_count = int(cur.rowcount or 0)

    if commit:
        conn.commit()
    return reset_count
