#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit & Integration Tests cho Đầu việc 5.2:
  - `hungarian_matcher.py` (Pruned Component Hungarian vs Dense/Greedy, Dual-Threshold Gating)
  - `multiview_agg.py` (Multi-View Observation Aggregation, Cross-Frame ID_CONFLICT, Nadir-Best, MAX(ΔT), PostGIS Sync)
  - `redis_consumer.py` (Dynamic Ironbow 16-bit reconstruction, radiometric fault temperature extraction)
  - PostGIS Trigger `trg_sync_module_health_after_inspection` (`MAX(flight_date)` safety, multi-fault priority,
    QC reassignment `OLD.module_id -> NEW.module_id`, `QC_REJECTED`/`DELETE` reversion, campaign reconciliation).
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import List

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
_SGI = REPO_ROOT / "packages" / "spatial_grid_index"
if str(_SGI) not in sys.path:
    sys.path.insert(0, str(_SGI))

from spatial_grid_index import ModuleCandidate, SpatialGridIndex

from modules.module2_uav_thermal_ai.mapping.hungarian_matcher import (
    DualThresholdHungarianMatcher,
    GreedyNearestMatcher,
    ProjectedDetectionUTM,
    solve_dense_hungarian_benchmark,
)
from modules.module2_uav_thermal_ai.mapping.multiview_agg import (
    MultiViewObservationAggregator,
    RawFaultObservation,
    bbox_dict_from_corners,
    reconcile_latest_campaign_solar_modules,
    upsert_aggregated_faults_to_postgis,
)
from modules.module2_uav_thermal_ai.worker.redis_consumer import (
    extract_fault_temperatures_from_map,
    render_dynamic_ironbow_from_celsius,
)


def _rect_corners(cx: float, cy: float, w: float = 1.00, h: float = 2.00) -> np.ndarray:
    hw, hh = w / 2.0, h / 2.0
    return np.array(
        [
            [cx - hw, cy + hh],  # TL
            [cx + hw, cy + hh],  # TR
            [cx + hw, cy - hh],  # BR
            [cx - hw, cy - hh],  # BL
        ],
        dtype=np.float64,
    )


class _SyntheticGridIndex(SpatialGridIndex):
    """Chỉ mục giả lập nhẹ trong RAM phục vụ unit test độc lập không cần đọc .gpkg lớn."""

    def __init__(self, candidates: List[ModuleCandidate]) -> None:
        self._source = "synthetic"
        self._cache = {}
        self._cands = candidates

    def get_candidates_in_radius(self, plant_code: str, x_utm: float, y_utm: float, radius_m: float = 0.524):
        out = []
        for c in self._cands:
            d = float(np.hypot(x_utm - c.centroid_utm[0], y_utm - c.centroid_utm[1]))
            if d <= radius_m + 1e-9:
                out.append(c)
        return out


def _make_grid_candidates(n_cols: int = 8, n_rows: int = 2, du: float = 1.04, dv: float = 2.05) -> List[ModuleCandidate]:
    cands: List[ModuleCandidate] = []
    mvt = 100
    for r in range(n_rows):
        for col in range(n_cols):
            cx = 265000.0 + col * du
            cy = 1265000.0 + r * dv
            mvt += 1
            cands.append(
                ModuleCandidate(
                    module_id=f"tn19_block1_string1_{r * n_cols + col + 1:05d}",
                    mvt_id=mvt,
                    block_code="block1",
                    string_code="string1",
                    row_id=r + 1,
                    pin_index=col + 1,
                    centroid_utm=(cx, cy),
                    corners_utm=_rect_corners(cx, cy, w=du * 0.96, h=dv * 0.96),
                )
            )
    return cands


def test_pruned_hungarian_matches_dense_and_beats_greedy_on_competition():
    cands = _make_grid_candidates(n_cols=6, n_rows=2, du=1.00, dv=2.00)
    grid = _SyntheticGridIndex(cands)

    # Tạo tình huống cạnh tranh 2 phát hiện gần 2 tấm liên kề (c0 tại x=0.0, c1 tại x=1.0):
    # - det0 lệch phải 0.30m (gần c0=0.30m, xa c1=0.70m)
    # - det1 nằm tại x=0.49m (gần c0=0.49m hơn c1=0.51m một chút -> Greedy sẽ gán trùng cả 2 vào c0!)
    # - Hungarian 1-đối-1 phải phân det0 -> c0 và det1 -> c1!
    c0 = cands[0]
    c1 = cands[1]
    x0, y0 = c0.centroid_utm
    dets = [
        ProjectedDetectionUTM(det_idx=0, corners_utm=_rect_corners(x0 + 0.15, y0, 0.96, 1.92)),
        ProjectedDetectionUTM(det_idx=1, corners_utm=_rect_corners(x0 + 0.49, y0, 0.96, 1.92)),
        ProjectedDetectionUTM(det_idx=2, corners_utm=_rect_corners(cands[4].centroid_utm[0] + 0.05, cands[4].centroid_utm[1], 0.96, 1.92)),
    ]

    greedy = GreedyNearestMatcher(grid_index=grid, radius_m=0.524, allow_duplicate_assignment=True)
    g_sum = greedy.match_frame("TN19", dets)
    # Greedy gán trùng cả det0 và det1 vào cùng c0!
    assert g_sum.matches[0].module_id == c0.module_id
    assert g_sum.matches[1].module_id == c0.module_id

    hungarian = DualThresholdHungarianMatcher(grid_index=grid, radius_m=0.524)
    h_sum = hungarian.match_frame("TN19", dets)
    assert h_sum.matches[0].module_id == c0.module_id
    assert h_sum.matches[1].module_id == c1.module_id
    assert h_sum.matches[2].module_id == cands[4].module_id

    # Kiểm chứng nghiệm Pruned Component Hungarian trùng khít 100% với Dense Hungarian O(M^2 N)
    dense_ids, _ = solve_dense_hungarian_benchmark(dets, cands, d_max_m=0.524)
    assert [m.module_id for m in h_sum.matches] == dense_ids

    # det1 nằm đúng ranh giới giữa c0 và c1 -> hungarian_margin cực nhỏ (< 0.15) -> PHẢI gắn PENDING_QC!
    assert h_sum.matches[1].hungarian_margin < 0.15
    assert h_sum.matches[1].qc_status == "PENDING_QC"
    assert any("LOW_DECISION_MARGIN" in r for r in h_sum.matches[1].qc_reasons)

    # det0 & det2 rõ ràng -> AUTO_VERIFIED
    assert h_sum.matches[0].qc_status == "AUTO_VERIFIED"
    assert h_sum.matches[2].qc_status == "AUTO_VERIFIED"


def test_hungarian_dummy_columns_never_force_invalid_match_and_respect_qc_gates():
    cands = _make_grid_candidates(n_cols=1, n_rows=1)
    grid = _SyntheticGridIndex(cands)
    x0, y0 = cands[0].centroid_utm

    # 2 phát hiện cùng rơi vào 1 tấm duy nhất -> chỉ 1 được ghép, cái còn lại phải unmatched (PENDING_QC)
    dets = [
        ProjectedDetectionUTM(det_idx=0, corners_utm=_rect_corners(x0 + 0.04, y0, 1.00, 1.97)),
        ProjectedDetectionUTM(det_idx=1, corners_utm=_rect_corners(x0 + 0.30, y0, 1.00, 1.97)),
    ]
    matcher = DualThresholdHungarianMatcher(grid_index=grid)
    res = matcher.match_frame("TN19", dets)
    assert res.n_matched == 1
    assert res.n_unmatched == 1
    assert res.matches[0].is_matched
    assert res.matches[0].module_id == cands[0].module_id
    assert not res.matches[1].is_matched
    assert res.matches[1].qc_status == "PENDING_QC"

    # Kiểm tra cổng Aisle-Intrusion > 8% tự động đẩy toàn bộ khung sang PENDING_QC
    res_aisle = matcher.match_frame("TN19", [dets[0]], frame_aisle_intrusion_rate=0.11)
    assert res_aisle.matches[0].qc_status == "PENDING_QC"
    assert any("FRAME_AISLE_INTRUSION" in r for r in res_aisle.matches[0].qc_reasons)

    # Kiểm tra bức xạ thấp G_POA < 600 W/m2
    res_irr = matcher.match_frame("TN19", [dets[0]], irradiance_wm2=520.0, enforce_irradiance_qc=True)
    assert res_irr.matches[0].qc_status == "PENDING_QC"
    assert any("LOW_IRRADIANCE" in r for r in res_irr.matches[0].qc_reasons)


def test_multiview_aggregation_nadir_selection_max_delta_t_and_conflict_detection():
    camp_id = str(uuid.uuid4())
    p1 = _rect_corners(265010.0, 1265010.0, 1.0, 2.0)
    p2 = _rect_corners(265011.0, 1265010.0, 1.0, 2.0)
    bbox_t = bbox_dict_from_corners(np.array([[100, 100], [140, 100], [140, 160], [100, 160]], dtype=np.float64))

    # Kịch bản A: 4 khung chồng lấn cùng nhìn 1 lỗi SingleHotSpot trên cùng module_id -> đồng thuận 100%
    # Frame 3 gần tâm quang học nhất (dist=142 px), Frame 2 có ΔT cao nhất (22.5°C -> CoA 3 HIGH)
    obs_clean = [
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-1", strip_sequence_idx=1,
            fault_class="SingleHotSpot", confidence=0.82,
            temp_max_c=60.0, temp_median_ref_c=42.0, temp_delta_measured_c=18.0,
            dist_to_image_center_px=980.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265010.05, 1265010.02), projected_corners_utm=p1,
            module_id="tn19_block1_string1_00010", mvt_id=1010,
            spatial_iou=0.78, centroid_error_cm=9.5, hungarian_margin=0.45, irradiance_wm2=800.0,
        ),
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-2", strip_sequence_idx=2,
            fault_class="SingleHotSpot", confidence=0.91,
            temp_max_c=64.5, temp_median_ref_c=42.0, temp_delta_measured_c=22.5,
            dist_to_image_center_px=420.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265010.02, 1265010.01), projected_corners_utm=p1,
            module_id="tn19_block1_string1_00010", mvt_id=1010,
            spatial_iou=0.81, centroid_error_cm=7.1, hungarian_margin=0.52, irradiance_wm2=800.0,
        ),
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-3", strip_sequence_idx=3,
            fault_class="SingleHotSpot", confidence=0.88,
            temp_max_c=61.0, temp_median_ref_c=42.0, temp_delta_measured_c=19.0,
            dist_to_image_center_px=142.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265010.01, 1265010.00), projected_corners_utm=p1,
            module_id="tn19_block1_string1_00010", mvt_id=1010,
            spatial_iou=0.86, centroid_error_cm=4.2, hungarian_margin=0.61, irradiance_wm2=800.0,
        ),
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-4", strip_sequence_idx=4,
            fault_class="SingleHotSpot", confidence=0.79,
            temp_max_c=59.5, temp_median_ref_c=42.0, temp_delta_measured_c=17.5,
            dist_to_image_center_px=810.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265010.04, 1265010.03), projected_corners_utm=p1,
            module_id="tn19_block1_string1_00010", mvt_id=1010,
            spatial_iou=0.74, centroid_error_cm=11.0, hungarian_margin=0.41, irradiance_wm2=800.0,
        ),
    ]

    # Kịch bản B: 3 khung nhìn cùng 1 lỗi Bypass nhưng khung giữa trượt sang tấm bên cạnh (ID_CONFLICT!)
    obs_conflict = [
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-10", strip_sequence_idx=10,
            fault_class="Bypass", confidence=0.90,
            temp_max_c=68.0, temp_median_ref_c=43.0, temp_delta_measured_c=25.0,
            dist_to_image_center_px=520.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265050.0, 1265010.0), projected_corners_utm=p2,
            module_id="tn19_block1_string2_00050", mvt_id=2050,
            spatial_iou=0.76, centroid_error_cm=10.2, hungarian_margin=0.42, irradiance_wm2=800.0,
        ),
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-11", strip_sequence_idx=11,
            fault_class="Bypass", confidence=0.88,
            temp_max_c=69.0, temp_median_ref_c=43.0, temp_delta_measured_c=26.0,
            dist_to_image_center_px=210.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265050.95, 1265010.0), projected_corners_utm=p2,
            module_id="tn19_block1_string2_00051", mvt_id=2051,
            spatial_iou=0.72, centroid_error_cm=14.0, hungarian_margin=0.31, irradiance_wm2=800.0,
        ),
        RawFaultObservation(
            campaign_id=camp_id, image_pair_id="pair-12", strip_sequence_idx=12,
            fault_class="Bypass", confidence=0.92,
            temp_max_c=67.5, temp_median_ref_c=43.0, temp_delta_measured_c=24.5,
            dist_to_image_center_px=480.0, bbox_thermal_px=bbox_t,
            projected_centroid_utm=(265050.05, 1265010.0), projected_corners_utm=p2,
            module_id="tn19_block1_string2_00050", mvt_id=2050,
            spatial_iou=0.79, centroid_error_cm=8.5, hungarian_margin=0.46, irradiance_wm2=800.0,
        ),
    ]

    agg = MultiViewObservationAggregator(track_link_radius_m=1.25)
    summary = agg.aggregate(obs_clean + obs_conflict, campaign_id=camp_id, irradiance_wm2=800.0)

    assert summary.n_raw_observations == 7
    assert summary.n_aggregated_records == 2
    assert summary.n_duplicates_removed == 5
    assert summary.n_conflict_tracks == 1

    rec_by_mid = {r.module_id: r for r in summary.records}

    # Kiểm tra Kịch bản A: Nadir-best = pair-3, MAX(ΔT) = 22.5°C,
    # SingleHotSpot dùng hệ số mũ x = 1.5 theo Điều 7.4 IEC TS 62446-3 -> ΔT_norm = 22.5 * (1000/800)^1.5 = 31.44°C, CoA 3 HIGH
    rec_a = rec_by_mid["tn19_block1_string1_00010"]
    assert rec_a.best_image_pair_id == "pair-3"
    assert rec_a.observation_count == 4
    assert abs(rec_a.temp_delta_measured_c - 22.5) < 1e-6
    assert abs(rec_a.temp_delta_norm_1000wm2_c - 31.44) < 0.05
    assert rec_a.iec_coa_class == 3
    assert rec_a.om_priority == "HIGH"
    assert rec_a.qc_status == "AUTO_VERIFIED"
    assert not rec_a.cross_frame_conflict

    # Kiểm tra Kịch bản B: đa số 2/3 thắng về _00050, không sinh bản ghi ma _00051, gắn cờ PENDING_QC!
    # Bypass diện rộng dùng x = 1.0 -> ΔT_norm = 26.0 * (1000/800)^1.0 = 32.50°C
    rec_b = rec_by_mid["tn19_block1_string2_00050"]
    assert "tn19_block1_string2_00051" not in rec_by_mid
    assert rec_b.observation_count == 3
    assert rec_b.cross_frame_conflict is True
    assert rec_b.qc_status == "PENDING_QC"
    assert any("CROSS_FRAME_ID_CONFLICT" in r for r in rec_b.qc_reasons)
    assert abs(rec_b.temp_delta_measured_c - 26.0) < 1e-6
    assert abs(rec_b.temp_delta_norm_1000wm2_c - 32.50) < 0.05


def test_dynamic_ironbow_and_radiometric_fault_temperature_extraction():
    # Tạo ma trận nhiệt độ 512x640 mô phỏng nền nước lạnh 24°C, tấm pin lành 44°C và 1 điểm nóng 66°C
    t_map = np.full((512, 640), 44.0, dtype=np.float32)
    t_map[:120, :] = 24.0  # Vùng nước lạnh gây bão hòa AGC
    t_map[220:260, 300:340] = 66.0  # Điểm nóng lỗi

    ironbow = render_dynamic_ironbow_from_celsius(t_map)
    assert ironbow.shape == (512, 640, 3)
    assert ironbow.dtype == np.uint8
    assert float(ironbow[240, 320].mean()) > float(ironbow[300, 100].mean())

    corners = np.array([[300, 220], [340, 220], [340, 260], [300, 260]], dtype=np.float64)
    t_max, t_med, dt = extract_fault_temperatures_from_map(t_map, corners)
    assert abs(t_max - 66.0) < 0.5
    assert abs(t_med - 44.0) < 1.0
    assert abs(dt - 22.0) < 1.0


def _read_dsn_from_dotenv() -> str | None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return None
    kv: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip().strip('"').strip("'")
    if "POSTGRES_PASSWORD" not in kv:
        return None
    user = kv.get("POSTGRES_USER", "solargis")
    pw = kv["POSTGRES_PASSWORD"]
    port = kv.get("POSTGRES_PORT", "5433")
    db = kv.get("POSTGRES_DB", "solargis_db")
    return f"postgresql://{user}:{pw}@localhost:{port}/{db}"


def _get_live_postgis_dsn() -> str | None:
    dsn = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL") or _read_dsn_from_dotenv()
    if not dsn:
        return None
    try:
        import psycopg

        with psycopg.connect(dsn, connect_timeout=2) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_trigger WHERE tgname = 'trg_sync_module_health_after_inspection'")
            if cur.fetchone() is None:
                return None
        return dsn
    except Exception:
        return None


@pytest.mark.skipif(_get_live_postgis_dsn() is None, reason="PostGIS container chưa chạy hoặc chưa nạp 02_triggers.sql")
def test_postgis_trigger_time_safety_multifault_and_qc_lifecycle():
    """
    Kiểm thử tích hợp TRỰC TIẾP trên PostgreSQL/PostGIS (`02_triggers.sql`):
      1. Đợt bay mới nhất (Tháng 10) INSERT SingleHotSpot (CoA 2) -> cập nhật solar_modules.
      2. Cùng tấm đó thêm Bypass (CoA 3) -> solar_modules nâng lên Bypass / CoA 3 (ưu tiên lỗi nặng nhất).
      3. Re-upload đợt bay CŨ hơn (Tháng 4 < Tháng 10) ghi lỗi ModuleOpenCircuit vào tấm pin ->
         KHÔNG ĐƯỢC phép ghi đè solar_modules (an toàn thời gian MAX(flight_date)!).
      4. Kỹ sư QC chuyển `HUMAN_CORRECTED` từ module_1 sang module_2 -> module_1 hạ về SingleHotSpot (CoA 2),
         module_2 nhận Bypass (CoA 3).
      5. Đánh dấu `QC_REJECTED` hoặc `DELETE` bản ghi cuối cùng trên module_2 -> tự động trả về NORMAL / CoA 1.
      6. Đối soát `reconcile_latest_campaign_solar_modules` dọn sạch bóng ma CSDL khi đợt bay mới nhất hoàn tất.
    """
    import psycopg

    dsn = _get_live_postgis_dsn()
    assert dsn is not None

    agg = MultiViewObservationAggregator()
    bbox_t = bbox_dict_from_corners(np.array([[10, 10], [40, 10], [40, 50], [10, 50]], dtype=np.float64))
    poly = _rect_corners(265000.0, 1265000.0, 1.0, 2.0)

    with psycopg.connect(dsn) as conn:
        try:
            with conn.cursor() as cur:
                # Tạo 1 nhà máy / block / string / 2 tấm pin cô lập trong transaction test (cuối cùng rollback!)
                cur.execute("SELECT id FROM solar_plants WHERE plant_code = 'TN19' LIMIT 1")
                row = cur.fetchone()
                if row is None:
                    cur.execute(
                        """
                        INSERT INTO solar_plants (plant_code, plant_name, pmtiles_url, boundary_geom)
                        VALUES ('TN19', 'Test TN19', '/tiles/tn19.pmtiles',
                                ST_Multi(ST_GeomFromText('POLYGON((264990 1264990, 265020 1264990, 265020 1265020, 264990 1265020, 264990 1264990))', 32649)))
                        RETURNING id
                        """
                    )
                    plant_id = int(cur.fetchone()[0])
                else:
                    plant_id = int(row[0])

                tag = uuid.uuid4().hex[:8]
                cur.execute(
                    """
                    INSERT INTO solar_blocks (plant_id, block_code, geom)
                    VALUES (%s, %s, ST_Multi(ST_GeomFromText('POLYGON((264990 1264990, 265020 1264990, 265020 1265020, 264990 1265020, 264990 1264990))', 32649)))
                    RETURNING id
                    """,
                    (plant_id, f"blk_test_{tag}"),
                )
                block_id = int(cur.fetchone()[0])

                cur.execute(
                    """
                    INSERT INTO solar_strings (block_id, string_code, geom)
                    VALUES (%s, %s, ST_GeomFromText('POLYGON((264990 1264990, 265020 1264990, 265020 1265020, 264990 1265020, 264990 1264990))', 32649))
                    RETURNING id
                    """,
                    (block_id, f"str_test_{tag}"),
                )
                string_id = int(cur.fetchone()[0])

                m1 = f"tn19_t52_{tag}_00001"
                m2 = f"tn19_t52_{tag}_00002"
                m3 = f"tn19_t52_{tag}_00003"
                mvt_ids = {}
                for idx, mid in enumerate([m1, m2, m3], start=1):
                    cur.execute(
                        """
                        INSERT INTO solar_modules (module_id, plant_id, block_id, string_id, row_id, pin_index, centroid_geom, geom)
                        VALUES (%s, %s, %s, %s, 1, %s,
                                ST_GeomFromText('POINT(265000 1265000)', 32649),
                                ST_GeomFromText('POLYGON((264999.5 1264999, 265000.5 1264999, 265000.5 1265001, 264999.5 1265001, 264999.5 1264999))', 32649))
                        RETURNING mvt_id
                        """,
                        (mid, plant_id, block_id, string_id, idx),
                    )
                    mvt_ids[mid] = int(cur.fetchone()[0])

                # Tạo 2 chiến dịch bay: C_OLD (2026-04-11) và C_NEW (2099-10-15 — đảm bảo MAX(flight_date))
                c_old = str(uuid.uuid4())
                c_new = str(uuid.uuid4())
                cur.execute(
                    """
                    INSERT INTO flight_campaigns (id, plant_id, campaign_name, flight_date, uav_camera_model)
                    VALUES (%s, %s, 'Test Old Apr', '2026-04-11T09:00:00Z', 'DJI_ZH20T'),
                           (%s, %s, 'Test New Oct', '2099-10-15T09:00:00Z', 'DJI_ZH20T')
                    """,
                    (c_old, plant_id, c_new, plant_id),
                )

            # 1. UPSERT đợt bay mới nhất (C_NEW): m1 có SingleHotSpot (CoA 2, ΔT=12°C, spatial_iou=0.85)
            obs1 = RawFaultObservation(
                campaign_id=c_new, image_pair_id=None, strip_sequence_idx=1,  # type: ignore[arg-type]
                fault_class="SingleHotSpot", confidence=0.90,
                temp_max_c=54.0, temp_median_ref_c=42.0, temp_delta_measured_c=12.0,
                dist_to_image_center_px=150.0, bbox_thermal_px=bbox_t,
                projected_centroid_utm=(265000.0, 1265000.0), projected_corners_utm=poly,
                module_id=m1, mvt_id=mvt_ids[m1], spatial_iou=0.85, centroid_error_cm=5.0, hungarian_margin=0.50,
                crop_rgb_url="/data/crops/nadir_best_rgb.jpg",
                crop_thermal_url="/data/crops/nadir_best_thermal.jpg",
            )
            sum1 = agg.aggregate([obs1], campaign_id=c_new, irradiance_wm2=850.0)
            _, is_latest = upsert_aggregated_faults_to_postgis(conn, sum1.records, commit=False)
            assert is_latest is True

            # 1b. Cross-strip overlap protection: dải bay kế tiếp có góc nhìn rìa kém hơn (spatial_iou=0.62)
            # UPSERT cùng lỗi nhưng KHÔNG ĐƯỢC ghi đè ảnh minh chứng Nadir tốt hơn của dải trước!
            obs1_edge = RawFaultObservation(
                campaign_id=c_new, image_pair_id=None, strip_sequence_idx=2,  # type: ignore[arg-type]
                fault_class="SingleHotSpot", confidence=0.84,
                temp_max_c=55.5, temp_median_ref_c=42.0, temp_delta_measured_c=13.5,
                dist_to_image_center_px=1420.0, bbox_thermal_px={"x": 99, "y": 99, "w": 10, "h": 10},
                projected_centroid_utm=(265000.0, 1265000.0), projected_corners_utm=poly,
                module_id=m1, mvt_id=mvt_ids[m1], spatial_iou=0.62, centroid_error_cm=18.0, hungarian_margin=0.28,
                crop_rgb_url="/data/crops/edge_worse_rgb.jpg",
                crop_thermal_url="/data/crops/edge_worse_thermal.jpg",
            )
            sum1_edge = agg.aggregate([obs1_edge], campaign_id=c_new, irradiance_wm2=850.0)
            upsert_aggregated_faults_to_postgis(conn, sum1_edge.records, commit=False)

            with conn.cursor() as cur:
                cur.execute(
                    "SELECT crop_rgb_url, crop_thermal_url, temp_delta_measured_c FROM module_inspection_logs WHERE campaign_id = %s AND module_id = %s AND fault_class = 'SingleHotSpot'",
                    (c_new, m1),
                )
                row_nadir = cur.fetchone()
                assert row_nadir[0] == "/data/crops/nadir_best_rgb.jpg"
                assert row_nadir[1] == "/data/crops/nadir_best_thermal.jpg"
                assert abs(float(row_nadir[2]) - 13.5) < 1e-6  # Vẫn giữ MAX(ΔT)!

            with conn.cursor() as cur:
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m1,))
                assert cur.fetchone() == ("SingleHotSpot", 2)

            # 2. Đa lỗi trên cùng m1 ở C_NEW: thêm Bypass (CoA 3) -> solar_modules phải ưu tiên Bypass / CoA 3
            obs2 = RawFaultObservation(
                campaign_id=c_new, image_pair_id=None, strip_sequence_idx=2,  # type: ignore[arg-type]
                fault_class="Bypass", confidence=0.93,
                temp_max_c=67.0, temp_median_ref_c=42.0, temp_delta_measured_c=25.0,
                dist_to_image_center_px=120.0, bbox_thermal_px=bbox_t,
                projected_centroid_utm=(265000.0, 1265000.0), projected_corners_utm=poly,
                module_id=m1, mvt_id=mvt_ids[m1], spatial_iou=0.84, centroid_error_cm=6.0, hungarian_margin=0.48,
            )
            sum2 = agg.aggregate([obs2], campaign_id=c_new, irradiance_wm2=850.0)
            upsert_aggregated_faults_to_postgis(conn, sum2.records, commit=False)

            with conn.cursor() as cur:
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m1,))
                assert cur.fetchone() == ("Bypass", 3)

            # 3. Re-upload đợt bay CŨ (C_OLD < C_NEW) ghi ModuleOpenCircuit vào m1 và m2 -> KHÔNG ghi đè solar_modules!
            obs_old = [
                RawFaultObservation(
                    campaign_id=c_old, image_pair_id=None, strip_sequence_idx=1,  # type: ignore[arg-type]
                    fault_class="ModuleOpenCircuit", confidence=0.95,
                    temp_max_c=65.0, temp_median_ref_c=42.0, temp_delta_measured_c=23.0,
                    dist_to_image_center_px=100.0, bbox_thermal_px=bbox_t,
                    projected_centroid_utm=(265000.0, 1265000.0), projected_corners_utm=poly,
                    module_id=m1, mvt_id=mvt_ids[m1], spatial_iou=0.88, centroid_error_cm=4.0, hungarian_margin=0.55,
                ),
                RawFaultObservation(
                    campaign_id=c_old, image_pair_id=None, strip_sequence_idx=1,  # type: ignore[arg-type]
                    fault_class="ModuleOpenCircuit", confidence=0.95,
                    temp_max_c=65.0, temp_median_ref_c=42.0, temp_delta_measured_c=23.0,
                    dist_to_image_center_px=100.0, bbox_thermal_px=bbox_t,
                    projected_centroid_utm=(265000.0, 1265000.0), projected_corners_utm=poly,
                    module_id=m2, mvt_id=mvt_ids[m2], spatial_iou=0.88, centroid_error_cm=4.0, hungarian_margin=0.55,
                ),
            ]
            sum_old = agg.aggregate(obs_old, campaign_id=c_old, irradiance_wm2=850.0)
            _, is_latest_old = upsert_aggregated_faults_to_postgis(conn, sum_old.records, commit=False)
            assert is_latest_old is False

            with conn.cursor() as cur:
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m1,))
                assert cur.fetchone() == ("Bypass", 3)  # Không bị ghi đè thành ModuleOpenCircuit!
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m2,))
                assert cur.fetchone() == ("NORMAL", 1)  # Vẫn là NORMAL / CoA 1!

                # 4. QC HUMAN_CORRECTED: chuyển Bypass từ m1 -> m2
                cur.execute(
                    """
                    UPDATE module_inspection_logs
                    SET module_id = %s, qc_status = 'HUMAN_CORRECTED'
                    WHERE campaign_id = %s AND module_id = %s AND fault_class = 'Bypass'
                    """,
                    (m2, c_new, m1),
                )
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m1,))
                assert cur.fetchone() == ("SingleHotSpot", 2)  # m1 tự hạ xuống lỗi nhẹ còn lại!
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m2,))
                assert cur.fetchone() == ("Bypass", 3)  # m2 nhận Bypass / CoA 3!

                # 5. QC_REJECTED trên m2 -> tự động trả về NORMAL / CoA 1
                cur.execute(
                    """
                    UPDATE module_inspection_logs
                    SET qc_status = 'QC_REJECTED'
                    WHERE campaign_id = %s AND module_id = %s AND fault_class = 'Bypass'
                    """,
                    (c_new, m2),
                )
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m2,))
                assert cur.fetchone() == ("NORMAL", 1)

                # 6. Giả lập "bóng ma cấp CSDL" trên m3 (từng lỗi đợt cũ, lành ở đợt mới) -> reconcile phải reset về NORMAL
                cur.execute(
                    "UPDATE solar_modules SET current_health_status = 'Bypass', current_coa_class = 3 WHERE module_id = %s",
                    (m3,),
                )
            reset_cnt = reconcile_latest_campaign_solar_modules(conn, c_new, commit=False)
            assert reset_cnt >= 1
            with conn.cursor() as cur:
                cur.execute("SELECT current_health_status, current_coa_class FROM solar_modules WHERE module_id = %s", (m3,))
                assert cur.fetchone() == ("NORMAL", 1)
        finally:
            conn.rollback()
