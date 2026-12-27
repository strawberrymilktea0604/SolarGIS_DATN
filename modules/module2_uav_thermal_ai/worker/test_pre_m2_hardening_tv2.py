"""
Unit tests cho Đầu việc 6.0 (TV2 — Module 2 & AI Worker):
Gia cố Tính Đúng đắn Dữ liệu, Hiệu năng & An toàn Runtime trước M2 (Contract-Preserving Hardening).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
import pytest

from modules.module2_uav_thermal_ai.mapping import dual_sensor_align, strip_homography
from modules.module2_uav_thermal_ai.mapping.multiview_agg import (
    MultiViewObservationAggregator,
    RawFaultObservation,
    bbox_dict_from_corners,
)
from modules.module2_uav_thermal_ai.preprocessing.iec_62446_3_classifier import (
    classify_iec_coa,
    compute_delta_t_normalized,
    evaluate_thermal_gsd,
)
from modules.module2_uav_thermal_ai.worker.redis_consumer import (
    extract_fault_temperatures_from_map,
    sanitize_strip_job_paths,
    validate_path_in_jail,
)


# ---------------------------------------------------------------------------
# 1. IEC 62446-3 Classifier: chặn NaN/Inf lọt xuống CoA 2
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_val", [float("nan"), float("inf"), float("-inf")])
def test_iec_classifier_rejects_non_finite_temperatures(bad_val: float) -> None:
    with pytest.raises(ValueError):
        classify_iec_coa("SingleHotSpot", temp_max_c=bad_val, temp_median_ref_c=40.0, irradiance_wm2=850.0)
    with pytest.raises(ValueError):
        classify_iec_coa("MultiHotSpot", temp_max_c=55.0, temp_median_ref_c=bad_val, irradiance_wm2=850.0)
    with pytest.raises(ValueError):
        classify_iec_coa("SingleHotSpot", temp_max_c=55.0, temp_median_ref_c=40.0, irradiance_wm2=bad_val)
    with pytest.raises(ValueError):
        compute_delta_t_normalized(bad_val, 850.0)
    with pytest.raises(ValueError):
        evaluate_thermal_gsd("DJI_ZH20T", bad_val)


def test_iec_classifier_preserves_valid_contract_behavior() -> None:
    res_coa2 = classify_iec_coa("SingleHotSpot", temp_max_c=55.0, temp_median_ref_c=40.0, irradiance_wm2=1000.0)
    assert res_coa2.iec_coa_class == 2
    assert res_coa2.om_priority == "MEDIUM"
    assert res_coa2.temp_delta_measured_c == 15.0
    assert res_coa2.temp_delta_norm_1000wm2_c == 15.0
    assert res_coa2.irradiance_exponent_x == 1.5
    assert res_coa2.low_delta_t_warning is False

    # Điều 7.4 IEC TS 62446-3: SingleHotSpot cục bộ dùng x=1.5 -> 25 * (1000/800)^1.5 = 34.94°C
    res_coa3_local = classify_iec_coa("SingleHotSpot", temp_max_c=65.0, temp_median_ref_c=40.0, irradiance_wm2=800.0)
    assert res_coa3_local.iec_coa_class == 3
    assert res_coa3_local.om_priority == "HIGH"
    assert res_coa3_local.irradiance_exponent_x == 1.5
    assert res_coa3_local.temp_delta_norm_1000wm2_c == 34.94

    # Bất thường diện rộng (Bypass / MultiHotSpot / ModuleOpenCircuit) dùng x=1.0 -> 25 * (1000/800)^1.0 = 31.25°C
    res_coa3_wide = classify_iec_coa("Bypass", temp_max_c=65.0, temp_median_ref_c=40.0, irradiance_wm2=800.0)
    assert res_coa3_wide.iec_coa_class == 3
    assert res_coa3_wide.om_priority == "HIGH"
    assert res_coa3_wide.irradiance_exponent_x == 1.0
    assert res_coa3_wide.temp_delta_norm_1000wm2_c == 31.25

    # Ngưỡng sàn ΔT < 2.0°C gắn cờ low_delta_t_warning để chuyển PENDING_QC
    res_low_dt = classify_iec_coa("SingleHotSpot", temp_max_c=41.5, temp_median_ref_c=40.0, irradiance_wm2=850.0)
    assert res_low_dt.low_delta_t_warning is True

    # Phân tách mức kiểm định theo AGL thực đo (Cell-Level >= 5x5 vs Screening-Level < 5x5)
    gsd_cell = evaluate_thermal_gsd("DJI_ZH20T", 31.0)
    assert gsd_cell.passes_iec_5x5_cell_level is True
    assert gsd_cell.inspection_tier == "CELL_LEVEL"
    gsd_screen = evaluate_thermal_gsd("DJI_ZH20T", 39.0)
    assert gsd_screen.passes_iec_5x5_cell_level is False
    assert gsd_screen.inspection_tier == "SCREENING_LEVEL"


def test_apply_along_track_shift_preserves_projective_composition() -> None:
    h_base = np.array(
        [[2.6, 0.02, 120.0], [-0.01, 2.6, 95.0], [1.5e-5, -2.0e-5, 1.0]],
        dtype=np.float64,
    )
    dcy_px = 18.5
    h_shifted = dual_sensor_align.apply_along_track_shift(h_base, dcy_px)
    t_shift = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, dcy_px], [0.0, 0.0, 1.0]], dtype=np.float64)
    np.testing.assert_allclose(h_shifted, t_shift @ h_base, rtol=1e-12, atol=1e-12)


# ---------------------------------------------------------------------------
# 2. Dual-sensor aligner: giá trị khởi tạo sạch khi không có điểm khớp
# ---------------------------------------------------------------------------


def test_dual_sensor_calibration_no_correspondences_is_finite_and_zero() -> None:
    profile = dual_sensor_align.calibrate_homography_from_correspondences(
        pair_records=[
            {
                "thermal_boxes_px": np.empty((0, 4, 2), dtype=np.float64),
                "rgb_panels_px": np.empty((0, 4, 2), dtype=np.float64),
                "d_along_m": 0.25,
                "recorded_agl_m": 31.0,
            }
        ],
        altitude_band="31M",
    )
    assert profile.n_ransac_inliers == 0
    assert profile.calibration_mean_skew_iou == 0.0
    assert profile.reprojection_rmse_px == 0.0
    assert math.isfinite(profile.calibration_mean_skew_iou)
    assert math.isfinite(profile.reprojection_rmse_px)
    # Bảo đảm tuần tự hóa JSON nghiêm ngặt (không chứa Infinity / NaN)
    json.dumps(profile.__dict__, allow_nan=False)

    beta, score = dual_sensor_align._optimize_motion_beta(
        pair_records=[],
        h_base=np.eye(3, dtype=np.float64),
        beta_grid=np.array([], dtype=np.float64),
        nominal_alt=31.0,
        camera_model="DJI_ZH20T",
        search_radius_px=100.0,
    )
    assert beta == 0.0
    assert score == 0.0


# ---------------------------------------------------------------------------
# 3. Strip Homography: cô lập SIFT context theo phiên & an toàn đa luồng
# ---------------------------------------------------------------------------


def test_strip_homography_has_no_unlocked_sift_globals() -> None:
    assert not hasattr(strip_homography, "_SIFT_FEATURE_CACHE")
    assert not hasattr(strip_homography, "_SIFT_PAIR_CACHE")
    assert not hasattr(strip_homography, "_SIFT_DETECTOR")


def test_strip_sift_session_isolated_and_thread_safe(tmp_path: Path) -> None:
    rng = np.random.default_rng(42)
    img1 = np.zeros((256, 256, 3), dtype=np.uint8)
    for _ in range(40):
        x, y = int(rng.integers(20, 236)), int(rng.integers(20, 236))
        cv2.circle(img1, (x, y), int(rng.integers(3, 10)), (255, 255, 255), -1)
    img2 = np.roll(img1, shift=12, axis=1)

    p1 = tmp_path / "frame_001_W.jpg"
    p2 = tmp_path / "frame_002_W.jpg"
    cv2.imwrite(str(p1), img1)
    cv2.imwrite(str(p2), img2)

    s1 = strip_homography.StripSiftSession()
    s2 = strip_homography.StripSiftSession()

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(s1.get_pair_matches, str(p1), str(p2)) for _ in range(8)]
        results = [f.result() for f in futs]

    assert all(r is not None for r in results)
    assert len(s1._feature_cache) == 2
    assert len(s2._feature_cache) == 0  # Cô lập hoàn toàn giữa các phiên

    s1.clear()
    assert len(s1._feature_cache) == 0
    assert len(s1._pair_cache) == 0


# ---------------------------------------------------------------------------
# 4. Nadir fault crops: đọc ảnh thô 1 lần trên RAM khi nhiều lỗi chung khung
# ---------------------------------------------------------------------------


def test_nadir_crops_reads_each_raw_image_once_per_aggregate(tmp_path: Path) -> None:
    rgb_path = tmp_path / "DJI_0001_W.jpg"
    therm_path = tmp_path / "DJI_0001_T.jpg"
    rgb_img = np.full((300, 400, 3), 120, dtype=np.uint8)
    therm_img = np.full((256, 320, 3), 200, dtype=np.uint8)
    cv2.imwrite(str(rgb_path), rgb_img)
    cv2.imwrite(str(therm_path), therm_img)

    crop_dir = tmp_path / "crops"
    observations = []
    for idx in range(3):
        x0 = 40.0 + idx * 80.0
        rgb_corners = np.array([[x0, 50.0], [x0 + 40.0, 50.0], [x0 + 40.0, 90.0], [x0, 90.0]], dtype=np.float64)
        therm_corners = np.array([[x0 * 0.5, 40.0], [x0 * 0.5 + 30.0, 40.0], [x0 * 0.5 + 30.0, 70.0], [x0 * 0.5, 70.0]], dtype=np.float64)
        utm_corners = np.array(
            [
                [268400.0 + idx * 2.0, 1265800.0],
                [268401.0 + idx * 2.0, 1265800.0],
                [268401.0 + idx * 2.0, 1265802.0],
                [268400.0 + idx * 2.0, 1265802.0],
            ],
            dtype=np.float64,
        )
        observations.append(
            RawFaultObservation(
                campaign_id="camp_test_01",
                image_pair_id="pair_001",
                strip_sequence_idx=1,
                fault_class="SingleHotSpot",
                confidence=0.92,
                temp_max_c=62.0,
                temp_median_ref_c=40.0,
                temp_delta_measured_c=22.0,
                dist_to_image_center_px=15.0,
                bbox_thermal_px=bbox_dict_from_corners(therm_corners),
                projected_centroid_utm=(268400.5 + idx * 2.0, 1265801.0),
                projected_corners_utm=utm_corners,
                module_id=f"tn19_block1_string1_{idx + 1:05d}",
                mvt_id=100 + idx,
                spatial_iou=0.88,
                centroid_error_cm=6.5,
                hungarian_margin=0.42,
                anchoring_mode="BIDIRECTIONAL",
                frame_qc_status="AUTO_VERIFIED",
                rgb_corners_px=rgb_corners,
                thermal_corners_px=therm_corners,
                rgb_path=str(rgb_path),
                thermal_path=str(therm_path),
                irradiance_wm2=850.0,
            )
        )

    agg = MultiViewObservationAggregator()
    real_imdecode = cv2.imdecode
    with mock.patch("modules.module2_uav_thermal_ai.mapping.multiview_agg.cv2.imdecode", wraps=real_imdecode) as spy:
        summary = agg.aggregate(observations, campaign_id="camp_test_01", irradiance_wm2=850.0, crop_output_dir=crop_dir)
        # 3 lỗi cùng nằm trên 1 cặp ảnh -> chỉ đọc đĩa đúng 2 lần (1 RGB + 1 Thermal), không phải 6 lần!
        assert spy.call_count == 2
        assert summary.n_aggregated_records == 3
        for rec in summary.records:
            assert rec.crop_rgb_url is not None
            assert rec.crop_thermal_url is not None

    # Khi truyền sẵn preloaded_images từ RAM -> 0 lần đọc đĩa
    preloaded = {str(rgb_path): rgb_img, str(therm_path): therm_img}
    with mock.patch("modules.module2_uav_thermal_ai.mapping.multiview_agg.cv2.imdecode", wraps=real_imdecode) as spy:
        agg.aggregate(
            observations,
            campaign_id="camp_test_02",
            irradiance_wm2=850.0,
            crop_output_dir=crop_dir,
            preloaded_images=preloaded,
        )
        assert spy.call_count == 0


# ---------------------------------------------------------------------------
# 5. Path Jail & NaN-safe temperature extraction & lightweight requirements
# ---------------------------------------------------------------------------


def test_path_jail_blocks_traversal_and_outside_paths(tmp_path: Path) -> None:
    allowed = tmp_path / "uploads"
    allowed.mkdir()
    good_file = allowed / "TN19" / "DJI_0001_W.JPG"
    good_file.parent.mkdir(parents=True)
    good_file.write_bytes(b"\xff\xd8\xff\xe0")

    resolved = validate_path_in_jail(str(good_file), [allowed])
    assert resolved == good_file.resolve()

    traversal = str(allowed / ".." / "secret.txt")
    with pytest.raises(ValueError, match="Path Jail"):
        validate_path_in_jail(traversal, [allowed])

    with pytest.raises(ValueError, match="Path Jail"):
        validate_path_in_jail(str(tmp_path / "outside.jpg"), [allowed])

    with pytest.raises(ValueError, match="Path Jail"):
        validate_path_in_jail(str(good_file) + "\x00.jpg", [allowed])

    bad_job = {
        "campaign_id": "c1",
        "plant_id": 1,
        "image_pairs": [{"image_pair_id": "p1", "rgb_path": traversal, "thermal_path": str(good_file)}],
    }
    with pytest.raises(ValueError, match="Path Jail"):
        sanitize_strip_job_paths(bad_job, allowed_roots=[allowed])


def test_mock_mode_skips_path_jail_for_linux_app_data_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    from modules.module2_uav_thermal_ai.worker import redis_consumer

    monkeypatch.setattr(redis_consumer, "WORKER_MODE", "MOCK")
    monkeypatch.setattr(
        redis_consumer,
        "_run_mock_strip_job",
        lambda _conn, _job, _cid: (
            [{"mvt_id": 1, "module_id": "tn19_b1_s1_00001", "iec_coa_class": 2}],
            True,
        ),
    )
    job = {
        "campaign_id": "c-mock-01",
        "plant_id": 1,
        "strip_id": "TN19_MOCK_31M_STRIP_01",
        "image_pairs": [
            {
                "image_pair_id": "p1",
                "rgb_path": "/app/data/raw/TN19/mock/DJI_20260411_0001_W.JPG",
                "thermal_path": "/app/data/raw/TN19/mock/DJI_20260411_0001_T.JPG",
            }
        ],
    }
    evt = redis_consumer.process_strip_job(conn=object(), job=job)
    assert evt["event_type"] == "STRIP_PROCESSED"
    assert len(evt["updated_modules"]) == 1


def test_mock_detect_uses_iec_clause_7_4_exponent_per_fault_class() -> None:
    from modules.module2_uav_thermal_ai.worker import redis_consumer

    class _FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def execute(self, _sql, _params=None):
            return None

        def fetchall(self):
            return [
                (1, "tn19_b1_s1_00001", "POLYGON((0 0,1 0,1 1,0 1,0 0))"),
                (2, "tn19_b1_s1_00002", "POLYGON((0 0,1 0,1 1,0 1,0 0))"),
                (3, "tn19_b1_s1_00003", "POLYGON((0 0,1 0,1 1,0 1,0 0))"),
                (4, "tn19_b1_s1_00004", "POLYGON((0 0,1 0,1 1,0 1,0 0))"),
                (5, "tn19_b1_s1_00005", "POLYGON((0 0,1 0,1 1,0 1,0 0))"),
            ]

    class _FakeConn:
        def cursor(self):
            return _FakeCursor()

        def commit(self):
            return None

    job = {
        "campaign_id": "c-mock-iec",
        "plant_id": 1,
        "env_params": {"irradiance_wm2": 845.0},
        "image_pairs": [{"image_pair_id": f"p{i}"} for i in range(5)],
    }
    rows = redis_consumer._mock_detect_faults_for_strip(_FakeConn(), job)
    by_idx = {r["mvt_id"]: r for r in rows}
    # SingleHotSpot (x = 1.5 theo Điều 7.4 IEC TS 62446-3) tại G_POA = 845 W/m²
    assert by_idx[1]["fault_class"] == "SingleHotSpot"
    assert by_idx[1]["temp_delta_norm_1000wm2_c"] == 15.96
    assert by_idx[5]["fault_class"] == "SingleHotSpot"
    assert by_idx[5]["temp_delta_norm_1000wm2_c"] == 11.33
    # Các lớp diện rộng (x = 1.0)
    assert by_idx[2]["temp_delta_norm_1000wm2_c"] == 25.8
    assert by_idx[3]["temp_delta_norm_1000wm2_c"] == 30.89
    assert by_idx[4]["temp_delta_norm_1000wm2_c"] == 23.08


def test_extract_fault_temperatures_handles_nan_pixels() -> None:
    temp_map = np.full((64, 64), 40.0, dtype=np.float32)
    temp_map[20:31, 20:31] = float("nan")
    temp_map[25, 25] = 62.5
    corners = np.array([[20.0, 20.0], [30.0, 20.0], [30.0, 30.0], [20.0, 30.0]], dtype=np.float64)
    t_max, t_med, dt = extract_fault_temperatures_from_map(temp_map, corners)
    assert math.isfinite(t_max)
    assert math.isfinite(t_med)
    assert math.isfinite(dt)
    assert t_max == 62.5
    assert t_med == 40.0
    assert dt == 22.5


def test_requirements_worker_is_lightweight_without_torch() -> None:
    req_path = Path(__file__).resolve().parents[1] / "requirements-worker.txt"
    content = req_path.read_text(encoding="utf-8").lower()
    assert "onnxruntime" in content
    assert "psycopg-pool" in content
    for forbidden in ("torch", "ultralytics"):
        assert not any(
            line.strip().startswith(forbidden)
            for line in content.splitlines()
            if line.strip() and not line.strip().startswith("#")
        )


def test_decode_single_pair_agc_saturated_uses_valid_ironbow_kwargs(tmp_path: Path) -> None:
    """Chặn hồi quy P0: nhánh is_agc_saturated=True phải gọi render_dynamic_ironbow_from_celsius(p_low=..., p_high=...)."""
    from modules.module2_uav_thermal_ai.worker.redis_consumer import RealAIStripPipeline

    rgb_path = tmp_path / "DJI_0001_W.JPG"
    therm_path = tmp_path / "DJI_0001_T.JPG"
    cv2.imwrite(str(rgb_path), np.full((64, 64, 3), 120, dtype=np.uint8))
    # Ảnh nhiệt bão hòa AGC sáng rực (median luma = 240 > 155)
    cv2.imwrite(str(therm_path), np.full((64, 64, 3), 240, dtype=np.uint8))

    pipeline = RealAIStripPipeline.__new__(RealAIStripPipeline)
    pipeline.allowed_data_roots = [tmp_path]
    pipeline.auto_dynamic_ironbow_on_saturated_agc = True
    pipeline.use_dynamic_ironbow_for_agc = False

    fake_temp_map = np.linspace(35.0, 65.0, 64 * 64, dtype=np.float32).reshape(64, 64)
    pipeline._decode_thermal_temp_map = mock.MagicMock(return_value=fake_temp_map)
    pipeline._extract_intershutter_displacement = mock.MagicMock(return_value=0.0)

    pkt = pipeline._decode_one_pair(
        {"image_pair_id": "p_agc", "rgb_path": str(rgb_path), "thermal_path": str(therm_path)},
        env_params={},
    )
    assert pkt.thermal_img is not None
    assert pkt.thermal_img.shape == (64, 64, 3)
    assert pkt.thermal_img.dtype == np.uint8
    # Sau khi tái tạo Ironbow động, ảnh không còn bão hòa phẳng 240 nữa
    assert float(np.std(pkt.thermal_img)) > 5.0


def test_decode_thermal_temp_map_accepts_native_sdk_backend_without_error_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Chặn hồi quy P0: decoder_backend='DJI_DIRP_NATIVE_SDK' không được spam log ERROR giả."""
    import logging
    from modules.module2_uav_thermal_ai.worker.redis_consumer import RealAIStripPipeline

    pipeline = RealAIStripPipeline.__new__(RealAIStripPipeline)
    fake_temp = np.full((16, 16), 42.0, dtype=np.float32)
    pipeline.dirp_decoder = mock.MagicMock()
    pipeline.dirp_decoder.measure_celsius.return_value = (
        fake_temp,
        {"decoder_backend": "DJI_DIRP_NATIVE_SDK"},
    )

    with caplog.at_level(logging.ERROR):
        out = pipeline._decode_thermal_temp_map("fake_T.JPG", {"recorded_agl_m": 31.0}, {})

    assert out is fake_temp
    assert not [rec for rec in caplog.records if rec.levelno >= logging.ERROR]


def test_strip_qc_diagnostics_flags_tt12_unmatched_and_aisle_intrusion() -> None:
    """Ngăn kịch bản TT12_39M (0 log ghép được, 1 quan sát ngoài lưới CAD, Aisle-Intrusion 11.63%) biến mất im lặng."""
    from modules.module2_uav_thermal_ai.worker.redis_consumer import build_strip_qc_diagnostics

    tt12_diag = build_strip_qc_diagnostics(
        n_raw_observations=1,
        n_matched_raw=0,
        mean_aisle_intrusion_rate=0.1163,
    )
    assert tt12_diag["unmatched_observations_count"] == 1
    assert tt12_diag["mean_aisle_intrusion_rate"] == 0.1163
    assert tt12_diag["aisle_intrusion_warning"] is True
    assert tt12_diag["strip_qc_warning"] is not None
    assert "11.6%" in tt12_diag["strip_qc_warning"]
    assert "CAD" in tt12_diag["strip_qc_warning"]

    # Trường hợp bình thường (TN19_31M: 0 unmatched, Aisle-Intrusion 1.4%)
    tn19_diag = build_strip_qc_diagnostics(
        n_raw_observations=252,
        n_matched_raw=252,
        mean_aisle_intrusion_rate=0.014,
    )
    assert tn19_diag["unmatched_observations_count"] == 0
    assert tn19_diag["aisle_intrusion_warning"] is False
    assert tn19_diag["strip_qc_warning"] is None


def test_run_strip_pipelined_does_not_deadlock_when_stage2_raises() -> None:
    """Chặn hồi quy deadlock: Stage 2 lỗi khi dải bay > maxsize(q_decoded) phải thoát ngay và ném ngoại lệ."""
    from modules.module2_uav_thermal_ai.worker.redis_consumer import RealAIStripPipeline

    pipeline = RealAIStripPipeline.__new__(RealAIStripPipeline)
    pipeline.io_workers = 2
    pipeline.batch_size = 2
    pipeline._decode_one_pair = mock.MagicMock(side_effect=lambda p, _env: p)
    pipeline._infer_batch = mock.MagicMock(side_effect=RuntimeError("simulated stage2 inference boom"))
    pipeline._run_stage3_mapping_and_aggregation = mock.MagicMock()

    job = {
        "campaign_id": "deadlock-regression",
        "image_pairs": [{"image_pair_id": f"p{i}"} for i in range(20)],
        "env_params": {},
    }

    with pytest.raises(RuntimeError, match="simulated stage2 inference boom"):
        pipeline.run_strip_pipelined(job)

    pipeline._run_stage3_mapping_and_aggregation.assert_not_called()


def test_run_strip_pipelined_propagates_stage1_error_without_hanging() -> None:
    """Chặn hồi quy deadlock: Stage 1 lỗi giữa dải bay phải đánh thức Stage 2 và ném ngoại lệ."""
    from modules.module2_uav_thermal_ai.worker.redis_consumer import RealAIStripPipeline

    def _boom_on_second(pair: dict, _env: dict) -> dict:
        if pair["image_pair_id"] == "p1":
            raise ValueError("corrupt thermal frame")
        return pair

    pipeline = RealAIStripPipeline.__new__(RealAIStripPipeline)
    pipeline.io_workers = 1
    pipeline.batch_size = 4
    pipeline._decode_one_pair = _boom_on_second
    pipeline._infer_batch = mock.MagicMock(return_value=[])
    pipeline._run_stage3_mapping_and_aggregation = mock.MagicMock()

    job = {
        "campaign_id": "stage1-error-regression",
        "image_pairs": [{"image_pair_id": f"p{i}"} for i in range(6)],
        "env_params": {},
    }

    with pytest.raises(ValueError, match="corrupt thermal frame"):
        pipeline.run_strip_pipelined(job)

    pipeline._run_stage3_mapping_and_aggregation.assert_not_called()



