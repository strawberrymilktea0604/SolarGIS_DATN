"""Unit tests for Task 7.0B-AI: Cross-Silo FedPer/FedBN + QC-Driven AL on AI 2B."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest

torch = pytest.importorskip("torch")

TRAINING_DIR = Path(__file__).resolve().parent
if str(TRAINING_DIR) not in sys.path:
    sys.path.insert(0, str(TRAINING_DIR))

from pfl_al.config import (
    DIR_IMAGES,
    STRATEGY_FEDAVG,
    STRATEGY_FEDBN,
    STRATEGY_FEDPER,
    STRATEGY_FEDPER_BN,
    QcUncertaintyWeights,
)
from pfl_al.federated_ops import (
    aggregate_client_state_dicts,
    classify_parameter_keys,
    compute_communication_summary,
    compute_weight_divergence_l2,
    is_personalized_key,
    normalize_client_weights,
)
from pfl_al.partitioner import infer_plant_code, prepare_cross_silo_partitions, verify_zero_leakage
from pfl_al.qc_active_learning import (
    compute_label_savings_pct,
    compute_model_uncertainty,
    compute_normalized_entropy,
    load_al_export_signals,
    score_unlabeled_pool,
    select_round_samples,
)

KEY_BACKBONE_CONV = "model.0.conv.weight"
KEY_BN_MEAN = "model.0.bn.running_mean"
KEY_BN_TRACKED = "model.0.bn.num_batches_tracked"
KEY_HEAD_CONV = "model.23.cv2.0.0.conv.weight"
KEY_HEAD_BN = "model.23.cv2.0.0.bn.weight"


def _make_synthetic_yolo_state(scale: float, bn_shift: float, head_shift: float, tracked: int) -> dict[str, torch.Tensor]:
    """Create a minimal YOLO11-OBB-like state_dict covering backbone, BN, neck, and model.23 head."""
    return {
        KEY_BACKBONE_CONV: torch.full((4, 3, 3, 3), scale, dtype=torch.float32),
        "model.0.bn.weight": torch.full((4,), 1.0 + bn_shift, dtype=torch.float32),
        KEY_BN_MEAN: torch.full((4,), bn_shift, dtype=torch.float32),
        KEY_BN_TRACKED: torch.tensor(tracked, dtype=torch.int64),
        "model.16.cv1.conv.weight": torch.full((4, 4, 1, 1), scale * 2.0, dtype=torch.float32),
        KEY_HEAD_CONV: torch.full((4, 4, 3, 3), head_shift, dtype=torch.float32),
        KEY_HEAD_BN: torch.full((4,), 1.0 + head_shift, dtype=torch.float32),
    }


def test_parameter_partitioning_strategies() -> None:
    sd = _make_synthetic_yolo_state(1.0, 0.1, 0.5, 10)

    shared_avg, pers_avg = classify_parameter_keys(sd, STRATEGY_FEDAVG)
    assert len(shared_avg) == len(sd)
    assert len(pers_avg) == 0

    shared_per, pers_per = classify_parameter_keys(sd, STRATEGY_FEDPER)
    assert set(pers_per) == {KEY_HEAD_CONV, KEY_HEAD_BN}
    assert KEY_BACKBONE_CONV in shared_per

    shared_bn, pers_bn = classify_parameter_keys(sd, STRATEGY_FEDBN)
    assert set(pers_bn) == {
        "model.0.bn.weight",
        KEY_BN_MEAN,
        KEY_BN_TRACKED,
        KEY_HEAD_BN,
    }
    assert KEY_HEAD_CONV in shared_bn

    shared_both, pers_both = classify_parameter_keys(sd, STRATEGY_FEDPER_BN)
    assert set(shared_both) == {KEY_BACKBONE_CONV, "model.16.cv1.conv.weight"}
    assert len(pers_both) == 5

    with pytest.raises(ValueError):
        is_personalized_key(KEY_BACKBONE_CONV, "unknown_strategy")


def test_fedper_and_fedbn_preserve_local_phi_k_and_average_shared() -> None:
    states = {
        "TN19": _make_synthetic_yolo_state(scale=1.0, bn_shift=0.1, head_shift=1.0, tracked=100),
        "BIM2": _make_synthetic_yolo_state(scale=3.0, bn_shift=0.9, head_shift=5.0, tracked=20),
    }
    counts = {"TN19": 100, "BIM2": 100}

    # FedPer: Backbone/Neck averaged to 2.0, Head stays strictly local (1.0 vs 5.0)
    _, merged_per = aggregate_client_state_dicts(states, counts, strategy=STRATEGY_FEDPER, weighting_exponent=1.0)
    assert torch.allclose(merged_per["TN19"][KEY_BACKBONE_CONV], torch.full((4, 3, 3, 3), 2.0))
    assert torch.allclose(merged_per["BIM2"][KEY_BACKBONE_CONV], torch.full((4, 3, 3, 3), 2.0))
    assert torch.allclose(merged_per["TN19"][KEY_HEAD_CONV], torch.full((4, 4, 3, 3), 1.0))
    assert torch.allclose(merged_per["BIM2"][KEY_HEAD_CONV], torch.full((4, 4, 3, 3), 5.0))
    assert merged_per["TN19"][KEY_BN_TRACKED].dtype == torch.int64
    assert int(merged_per["TN19"][KEY_BN_TRACKED].item()) == 100

    # FedBN: Conv + Head Conv averaged, BN stats stay strictly local (0.1 vs 0.9)
    _, merged_bn = aggregate_client_state_dicts(states, counts, strategy=STRATEGY_FEDBN, weighting_exponent=1.0)
    assert torch.allclose(merged_bn["TN19"][KEY_HEAD_CONV], torch.full((4, 4, 3, 3), 3.0))
    assert torch.allclose(merged_bn["TN19"][KEY_BN_MEAN], torch.full((4,), 0.1))
    assert torch.allclose(merged_bn["BIM2"][KEY_BN_MEAN], torch.full((4,), 0.9))
    assert compute_weight_divergence_l2(merged_bn["TN19"], merged_bn["BIM2"], [KEY_BN_MEAN]) > 0.0


def test_sqrt_weighting_mitigates_extreme_quantity_skew() -> None:
    counts = {"TN19": 1191, "TT12": 141, "BIM2": 45, "TNDL": 11}
    w_linear = normalize_client_weights(counts, weighting_exponent=1.0)
    w_sqrt = normalize_client_weights(counts, weighting_exponent=0.5)
    assert pytest.approx(sum(w_sqrt.values()), abs=1e-6) == 1.0
    assert w_sqrt["TNDL"] > w_linear["TNDL"]
    assert w_sqrt["TN19"] < w_linear["TN19"]


def test_communication_cost_and_privacy_accounting() -> None:
    sd = _make_synthetic_yolo_state(1.0, 0.1, 0.5, 10)
    comm_avg = compute_communication_summary(sd, STRATEGY_FEDAVG, num_clients=4, num_rounds=5, raw_uav_dataset_mb=500.0)
    comm_per = compute_communication_summary(sd, STRATEGY_FEDPER, num_clients=4, num_rounds=5, raw_uav_dataset_mb=500.0)
    assert comm_per.shared_params < comm_avg.shared_params
    assert comm_per.total_rounds_mb_fp16 <= comm_avg.total_rounds_mb_fp16
    assert comm_per.bandwidth_reduction_pct > 99.0


def test_hybrid_qc_driven_al_scoring_and_selection(tmp_path: Path) -> None:
    # Create two synthetic thermal images: one normal high-contrast, one flat HardAGC
    img_easy = tmp_path / "ThuanNam19__31M__DJI_0001_T.jpg"
    img_hard = tmp_path / "ThienTan__39M__DJI_0002_T.jpg"
    easy_arr = np.tile(np.linspace(10, 240, 64, dtype=np.uint8), (64, 1))
    hard_arr = np.full((64, 64), 120, dtype=np.uint8)
    cv2.imwrite(str(img_easy), easy_arr)
    cv2.imwrite(str(img_hard), hard_arr)

    export_json = tmp_path / "al_export.json"
    export_json.write_text(
        json.dumps(
            {
                "samples": [
                    {
                        "image_filename": img_hard.name,
                        "hungarian_margin": 0.08,
                        "id_conflict": True,
                        "aisle_intrusion_rate": 0.116,
                        "qc_status": "PENDING_QC",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    export_signals = load_al_export_signals(export_json)
    assert img_hard.stem in export_signals

    weights = QcUncertaintyWeights()
    preds = {
        img_easy.stem: ([0.95], [0]),
        img_hard.stem: ([0.35, 0.34], [0, 1]),
    }
    manifest = {
        img_easy.stem: {"recorded_agl_m": 31.0, "rtk_fix_flag": 50.0, "pixels_per_cell": 5.66},
        img_hard.stem: {"recorded_agl_m": 39.0, "rtk_fix_flag": 50.0, "pixels_per_cell": 4.50},
    }
    scores = score_unlabeled_pool(
        [img_easy, img_hard], preds, manifest, {}, export_signals, weights
    )
    assert scores[0].stem == img_hard.stem
    assert scores[0].hybrid_score > scores[1].hybrid_score
    assert scores[0].gate_hard_agc == 1.0
    assert scores[0].gate_hungarian_margin == 1.0
    assert scores[0].gate_id_conflict == 1.0
    assert scores[0].gate_aisle_intrusion == 1.0

    selected = select_round_samples(scores, set(), round_quota=1, sampler="qc_driven_al", seed=42)
    assert selected == [img_hard.stem]
    assert compute_label_savings_pct(len(selected), len(scores)) == 50.0

    ent = compute_normalized_entropy([0.5, 0.5, 0.5, 0.5], [0, 1, 2, 3])
    assert pytest.approx(ent, abs=1e-6) == 1.0
    _, u_conf_empty, _, _ = compute_model_uncertainty([], [], weights, has_physical_anomaly_hint=True)
    assert u_conf_empty == 0.85


def test_cross_silo_partitioner_zero_leakage(tmp_path: Path) -> None:
    assert infer_plant_code("ThuanNam19__31M__DJI_0001_T.jpg") == "TN19"
    assert infer_plant_code("BIM2__30M__DJI_0002_T.jpg") == "BIM2"
    assert infer_plant_code("ThuanNamDucLong__34M__DJI_0003_T.jpg") == "TNDL"
    assert infer_plant_code("ThienTan__39M__DJI_0004_T.jpg") == "TT12"

    src_dir = tmp_path / "thermal_split"
    sub30_test = tmp_path / "sub30_test"
    out_dir = tmp_path / "partitions"

    sample_names = {
        "train": [
            "ThuanNam19__31M__tr1.jpg",
            "BIM2__30M__tr1.jpg",
            "ThuanNamDucLong__34M__tr1.jpg",
            "ThienTan__39M__tr1.jpg",
        ],
        "valid": [
            "ThuanNam19__31M__va1.jpg",
            "BIM2__30M__va1.jpg",
            "ThuanNamDucLong__34M__va1.jpg",
            "ThienTan__39M__va1.jpg",
        ],
        "test": [
            "ThuanNam19__31M__te1.jpg",
            "ThuanNam19__31M__te2.jpg",
            "BIM2__30M__te1.jpg",
            "ThuanNamDucLong__34M__te1.jpg",
            "ThienTan__39M__te1.jpg",
        ],
    }
    dummy_img = np.zeros((32, 32, 3), dtype=np.uint8)
    for split, names in sample_names.items():
        (src_dir / split / DIR_IMAGES).mkdir(parents=True, exist_ok=True)
        (src_dir / split / "labels").mkdir(parents=True, exist_ok=True)
        for name in names:
            cv2.imwrite(str(src_dir / split / DIR_IMAGES / name), dummy_img)
            (src_dir / split / "labels" / f"{Path(name).stem}.txt").write_text(
                "0 0.1 0.1 0.2 0.1 0.2 0.2 0.1 0.2\n", encoding="utf-8"
            )

    (sub30_test / DIR_IMAGES).mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(sub30_test / DIR_IMAGES / "ThuanNam19__31M__te1.jpg"), dummy_img)

    stats = prepare_cross_silo_partitions(src_dir, sub30_test, out_dir)
    overlaps = verify_zero_leakage(out_dir)
    assert all(v == 0 for v in overlaps.values())
    assert stats["TN19"].test_images == 2
    assert stats["TN19"].strict_test_images == 1
    assert (out_dir / "client_non_iid_manifest.csv").exists()
    assert (out_dir / "global_eval" / "strict_untouched_test.yaml").exists()


def test_load_al_export_signals_tv3_schema_with_null_margin(tmp_path: Path) -> None:
    export_json = tmp_path / "al_export_tv3.json"
    export_json.write_text(
        json.dumps(
            {
                "schema_version": "solargis.al_export.v1",
                "mean_aisle_intrusion_rate": 0.1163,
                "samples": [
                    {
                        "raw_thermal_path": r"data\raw\ThienTan__39M__DJI_0004_T.JPG",
                        "hungarian_margin": None,
                        "qc_status": "HUMAN_CORRECTED",
                        "reviewer_note": "ID_CONFLICT shifted 1 col",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    signals = load_al_export_signals(export_json)
    sig = signals["ThienTan__39M__DJI_0004_T"]
    assert sig.hungarian_margin == 1.0
    assert sig.has_id_conflict is True
    assert pytest.approx(sig.aisle_intrusion_rate, abs=1e-6) == 0.1163
    assert sig.qc_status == "HUMAN_CORRECTED"


def test_simulator_round_quota_respects_50pct_cap_and_weighted_metrics() -> None:
    from pfl_al.config import PflAlConfig
    from pfl_al.simulator import _compute_round_quota, _weighted_metrics_from_per_plant

    cfg = PflAlConfig(
        repo_root=Path("."),
        thermal_split_dir=Path("."),
        subset30_test_dir=Path("."),
        init_weights=Path("."),
        work_dir=Path("."),
        report_dir=Path("."),
        rounds=5,
        al_budget_ratio=0.50,
    )
    for pool_size, max_allowed in ((1191, 595), (45, 22), (11, 5), (141, 70)):
        selected = 0
        for rnd in range(1, cfg.rounds + 1):
            selected += _compute_round_quota(pool_size, cfg, round_idx=rnd, already_selected=selected)
        assert selected == max_allowed
        assert selected <= pool_size * 0.50

    weighted = _weighted_metrics_from_per_plant(
        {
            "TN19": {"mAP50_pct": 80.0, "mAP50_95_pct": 50.0},
            "BIM2": {"mAP50_pct": 40.0, "mAP50_95_pct": 20.0},
        },
        {"TN19": 30, "BIM2": 10},
    )
    assert pytest.approx(weighted["mAP50_pct"], abs=1e-6) == 70.0
    assert pytest.approx(weighted["mAP50_95_pct"], abs=1e-6) == 42.5
