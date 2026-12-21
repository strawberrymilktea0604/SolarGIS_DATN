#!/usr/bin/env python3
"""CLI entrypoint for Task 7.0B-AI: Cross-Silo FedPer/FedBN + QC-Driven AL on AI 2B.

Usage examples:
    # 1. Prepare 4-client Non-IID splits, Colab bundle zip, Vòng 0 baseline & Privacy/Comm audit:
    python modules/module2_uav_thermal_ai/training/04_run_task7_0b_pfl_al_ai2b.py --mode baseline

    # 2. Full 4-config benchmark on Google Colab Pro GPU (R=5 rounds, E=4 local epochs):
    python modules/module2_uav_thermal_ai/training/04_run_task7_0b_pfl_al_ai2b.py \
        --mode simulate --rounds 5 --local-epochs 4 --al-budget-ratio 0.50 --device 0

    # 3. Quick local CPU smoke test (1 round, 1 epoch, 4 samples/client):
    python modules/module2_uav_thermal_ai/training/04_run_task7_0b_pfl_al_ai2b.py \
        --mode simulate --rounds 1 --local-epochs 1 --max-train-per-client 4 --device cpu \
        --experiments global_baseline,fedbn_qc_al,fedper_qc_al
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import List, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
TRAINING_DIR = Path(__file__).resolve().parent
if str(TRAINING_DIR) not in sys.path:
    sys.path.insert(0, str(TRAINING_DIR))

from pfl_al.config import PflAlConfig
from pfl_al.partitioner import build_colab_bundle_zip, prepare_cross_silo_partitions, verify_zero_leakage
from pfl_al.simulator import run_baseline_and_audits, run_full_benchmark

MODE_PREPARE = "prepare"
MODE_BASELINE = "baseline"
MODE_SIMULATE = "simulate"
MODE_ALL = "all"


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Task 7.0B-AI: Cross-Silo FedPer/FedBN + QC-Driven Active Learning on AI 2B"
    )
    parser.add_argument(
        "--mode",
        choices=(MODE_PREPARE, MODE_BASELINE, MODE_SIMULATE, MODE_ALL),
        default=MODE_BASELINE,
        help="Execution stage: prepare (partitions+zip), baseline (Vòng 0+audits), simulate (4 configs), or all.",
    )
    parser.add_argument(
        "--init-weights",
        type=Path,
        default=REPO_ROOT / "data/artifacts/weights/module2/ai2b_thermal_4class_yolo11s_obb_best.pt",
        help="Path to Round-0 production weights theta^(0) (never overwritten).",
    )
    parser.add_argument(
        "--thermal-split-dir",
        type=Path,
        default=REPO_ROOT / "data/raw/DatasetThermal_15m_split",
        help="Path to DatasetThermal_15m_split containing train/valid/test and manifest CSV.",
    )
    parser.add_argument(
        "--subset30-test-dir",
        type=Path,
        default=REPO_ROOT / "data/artifacts/colab_module2_week2/ai2b_thermal_subset30/test",
        help="Path to Subset30 test split used to isolate Strict Untouched Test (329 images).",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=REPO_ROOT / "data/artifacts/task7_0b_pfl_al_ai2b",
        help="Working directory for 4-client partitions, checkpoints, and round runs.",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=REPO_ROOT / "docs/report/task7_0b_pfl_al_ai2b",
        help="Output directory for CSV metrics, JSON audits, and PNG figures.",
    )
    parser.add_argument("--rounds", type=int, default=5, help="Number of federated rounds R (3-5).")
    parser.add_argument("--local-epochs", type=int, default=4, help="Local epochs E per round (3-5).")
    parser.add_argument("--imgsz", type=int, default=640, help="Thermal OBB input resolution.")
    parser.add_argument("--batch-size", type=int, default=16, help="Batch size per local training/val step.")
    parser.add_argument("--lr", type=float, default=0.001, help="Local fine-tuning learning rate.")
    parser.add_argument(
        "--al-budget-ratio",
        type=float,
        default=0.50,
        help="Fraction of each client's unlabeled pool unlocked across all rounds (e.g., 0.50 = 50% label savings).",
    )
    parser.add_argument("--seed", type=int, default=42, help="Fixed random seed for reproducibility.")
    parser.add_argument("--device", type=str, default="auto", help="Execution device: auto, 0, cpu.")
    parser.add_argument("--workers", type=int, default=2, help="Dataloader workers.")
    parser.add_argument(
        "--max-train-per-client",
        type=int,
        default=0,
        help="Optional cap on training pool images per client (0 = full pool; >0 for smoke test).",
    )
    parser.add_argument(
        "--al-export-json",
        type=Path,
        default=None,
        help="Optional JSON exported from TV3 GET /api/campaigns/{id}/al_dataset_export.",
    )
    parser.add_argument(
        "--experiments",
        type=str,
        default="",
        help="Comma-separated experiment names to run (empty = all default configs).",
    )
    parser.add_argument(
        "--zip-bundle",
        action="store_true",
        help="Create task7_0b_pfl_al_colab_bundle.zip ready for Google Colab Pro GPU.",
    )
    return parser.parse_args(argv)


def _resolve_required_path(raw_path: Path, label: str) -> Path:
    if "\x00" in str(raw_path):
        raise ValueError(f"Invalid null byte in {label} path: {raw_path!r}")
    resolved = raw_path.resolve()
    cwd_root = Path.cwd().resolve()
    colab_root = Path("/content").resolve() if Path("/content").exists() else REPO_ROOT
    if not (
        resolved.is_relative_to(REPO_ROOT)
        or resolved.is_relative_to(cwd_root)
        or resolved.is_relative_to(colab_root)
    ):
        raise ValueError(f"Path for {label} escapes allowed workspace roots: {resolved}")
    return resolved


def _resolve_optional_path(raw_path: Path | None, label: str) -> Path | None:
    if raw_path is None:
        return None
    return _resolve_required_path(raw_path, label)


def _build_config(args: argparse.Namespace) -> PflAlConfig:
    return PflAlConfig(
        repo_root=REPO_ROOT,
        init_weights=_resolve_required_path(args.init_weights, "init-weights"),
        thermal_split_dir=_resolve_required_path(args.thermal_split_dir, "thermal-split-dir"),
        subset30_test_dir=_resolve_required_path(args.subset30_test_dir, "subset30-test-dir"),
        work_dir=_resolve_required_path(args.work_dir, "work-dir"),
        report_dir=_resolve_required_path(args.report_dir, "report-dir"),
        rounds=args.rounds,
        local_epochs=args.local_epochs,
        imgsz=args.imgsz,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        al_budget_ratio=args.al_budget_ratio,
        seed=args.seed,
        device=args.device,
        workers=args.workers,
        max_train_per_client=args.max_train_per_client,
        al_export_json=_resolve_optional_path(args.al_export_json, "al-export-json"),
    )


def _parse_experiment_list(raw: str) -> List[str] | None:
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items if items else None


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    cfg = _build_config(args)

    if args.mode in (MODE_PREPARE, MODE_ALL):
        stats = prepare_cross_silo_partitions(
            cfg.thermal_split_dir, cfg.subset30_test_dir, cfg.work_dir
        )
        verify_zero_leakage(cfg.work_dir)
        print(f"[PREPARE] Partitioned 4 Non-IID clients: {list(stats.keys())}")

    if args.zip_bundle or args.mode == MODE_PREPARE:
        bundle_path = cfg.work_dir / "task7_0b_pfl_al_colab_bundle.zip"
        build_colab_bundle_zip(
            cfg.work_dir,
            cfg.thermal_split_dir / "thermal_split_manifest_15m.csv",
            REPO_ROOT / "docs/report/task6_1_real_ai_4plants_e2e/metrics/task6_1_e2e_4plants_summary.csv",
            bundle_path,
        )
        print(f"[BUNDLE] Created Colab GPU bundle: {bundle_path}")

    if args.mode in (MODE_BASELINE, MODE_ALL):
        audit = run_baseline_and_audits(cfg)
        ev = audit["baseline_theta0_eval"]
        print(
            f"[BASELINE theta_0] Macro-4P mAP@50={ev['macro_4plants_mAP50_pct']:.2f}% | "
            f"Strict Test={ev['strict_test']['mAP50_pct']:.2f}% | "
            f"Full Test={ev['full_test']['mAP50_pct']:.2f}%"
        )

    if args.mode in (MODE_SIMULATE, MODE_ALL):
        exp_list = _parse_experiment_list(args.experiments)
        df = run_full_benchmark(cfg, experiment_names=exp_list)
        print("\n=== Task 7.0B-AI Cross-Silo PFL + QC-Driven AL Comparison ===")
        print(df.to_string(index=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
