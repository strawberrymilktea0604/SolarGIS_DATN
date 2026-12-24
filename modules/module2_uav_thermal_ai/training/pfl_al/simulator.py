"""Cross-Silo PFL (FedPer / FedBN) + QC-Driven Active Learning simulation engine for AI 2B."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
import shutil
import time
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Set, Tuple

import pandas as pd
import torch
from ultralytics import YOLO

from .config import (
    DEFAULT_EXPERIMENTS,
    DEFAULT_PLANTS,
    DIR_IMAGES,
    DIR_LABELS,
    SAMPLER_ALL,
    STRATEGY_GLOBAL,
    STRATEGY_LOCAL,
    UTF8_ENCODING,
    CommCostSummary,
    ExperimentSpec,
    PflAlConfig,
)
from .federated_ops import (
    PFL_STRATEGIES,
    aggregate_client_state_dicts,
    compute_communication_summary,
    load_model_state_dict,
    save_ultralytics_checkpoint_with_state,
)
from .partitioner import (
    SPLIT_TEST,
    SPLIT_TRAIN,
    SPLIT_VALID,
    _list_image_files,
    estimate_raw_dataset_size_mb,
    prepare_cross_silo_partitions,
    refresh_eval_yamls,
    verify_zero_leakage,
    write_yolo_data_yaml,
)
from .plotting import (
    plot_4config_comparison,
    plot_communication_and_privacy,
    plot_non_iid_4clients,
)
from .qc_active_learning import (
    SampleAlScore,
    compute_label_savings_pct,
    export_al_scores_csv,
    load_al_export_signals,
    load_manifest_index,
    load_plant_e2e_qc_priors,
    score_unlabeled_pool,
    select_round_samples,
)

DIR_CLIENTS = "clients"
DIR_METRICS = "metrics"
KEY_MAP50 = "mAP50_pct"
KEY_MAP50_95 = "mAP50_95_pct"
KEY_MACRO_MAP50 = "macro_4plants_mAP50_pct"
KEY_DISPLAY_NAME = "display_name"
KEY_AGGREGATION = "aggregation"
KEY_SAMPLER = "sampler"
KEY_SELECTED_TOTAL = "selected_images_total"
KEY_POOL_TOTAL = "pool_images_total"
KEY_LABEL_SAVINGS = "label_savings_pct"
KEY_COMM_PER_ROUND = "comm_per_round_mb_fp16"
KEY_COMM_TOTAL = "comm_total_mb_fp16"
KEY_ELAPSED_S = "elapsed_s"


def resolve_device(requested: str) -> str:
    """Resolve execution device ('0' for CUDA GPU, 'cpu' otherwise)."""
    if requested != "auto":
        return requested
    return "0" if torch.cuda.is_available() else "cpu"


def _extract_val_metrics(val_result: object) -> Dict[str, float]:
    """Safely extract Precision, Recall, mAP@50, and mAP@50:95 (%) from Ultralytics val result."""
    box = getattr(val_result, "box", None)
    if box is None:
        return {"precision_pct": 0.0, "recall_pct": 0.0, KEY_MAP50: 0.0, KEY_MAP50_95: 0.0}
    prec = float(getattr(box, "mp", 0.0)) * 100.0
    rec = float(getattr(box, "mr", 0.0)) * 100.0
    map50 = float(getattr(box, "map50", 0.0)) * 100.0
    map50_95 = float(getattr(box, "map", 0.0)) * 100.0
    return {
        "precision_pct": round(prec, 2),
        "recall_pct": round(rec, 2),
        KEY_MAP50: round(map50, 2),
        KEY_MAP50_95: round(map50_95, 2),
    }


def evaluate_checkpoint_on_yaml(
    ckpt_path: Path,
    data_yaml: Path,
    imgsz: int,
    batch_size: int,
    device: str,
    workers: int,
) -> Dict[str, float]:
    """Run deterministic Ultralytics OBB validation on a specific dataset YAML."""
    model = YOLO(str(ckpt_path))
    result = model.val(
        data=str(data_yaml),
        imgsz=imgsz,
        batch=batch_size,
        device=device,
        workers=workers,
        plots=False,
        verbose=False,
        save_json=False,
    )
    return _extract_val_metrics(result)


def predict_pool_confidences(
    ckpt_path: Path,
    image_paths: Sequence[Path],
    imgsz: int,
    device: str,
) -> Dict[str, Tuple[List[float], List[int]]]:
    """Run inference over a client's unlabeled pool to collect (confidences, class_ids) per stem."""
    if not image_paths:
        return {}
    model = YOLO(str(ckpt_path))
    preds_map: Dict[str, Tuple[List[float], List[int]]] = {}
    chunk_size = 32
    for start in range(0, len(image_paths), chunk_size):
        chunk = image_paths[start : start + chunk_size]
        results = model.predict(
            [str(p) for p in chunk],
            imgsz=imgsz,
            conf=0.05,
            device=device,
            verbose=False,
        )
        for img_p, res in zip(chunk, results):
            obb = getattr(res, "obb", None)
            if obb is None or obb.conf is None or len(obb.conf) == 0:
                preds_map[img_p.stem] = ([], [])
            else:
                confs = [float(v) for v in obb.conf.detach().cpu().tolist()]
                cids = [int(v) for v in obb.cls.detach().cpu().tolist()]
                preds_map[img_p.stem] = (confs, cids)
    return preds_map


def _materialize_selected_train_subset(
    client_root: Path,
    selected_stems: Sequence[str],
    subset_dir: Path,
) -> Path:
    """Create a clean YOLO train directory containing only the oracle-unlocked AL samples."""
    if subset_dir.exists():
        shutil.rmtree(subset_dir)
    img_out = subset_dir / DIR_IMAGES
    lbl_out = subset_dir / DIR_LABELS
    img_out.mkdir(parents=True, exist_ok=True)
    lbl_out.mkdir(parents=True, exist_ok=True)

    src_img_dir = client_root / SPLIT_TRAIN / DIR_IMAGES
    src_lbl_dir = client_root / SPLIT_TRAIN / DIR_LABELS
    stem_set = set(selected_stems)
    for img_p in _list_image_files(src_img_dir):
        if img_p.stem not in stem_set:
            continue
        shutil.copy2(img_p, img_out / img_p.name)
        src_lbl = src_lbl_dir / f"{img_p.stem}.txt"
        dst_lbl = lbl_out / f"{img_p.stem}.txt"
        if src_lbl.exists():
            shutil.copy2(src_lbl, dst_lbl)
        else:
            dst_lbl.write_text("", encoding=UTF8_ENCODING)

    val_imgs = client_root / SPLIT_VALID / DIR_IMAGES
    return write_yolo_data_yaml(subset_dir / "round_train.yaml", img_out, val_imgs)


def _train_local_client_round(
    start_ckpt: Path,
    round_yaml: Path,
    run_project: Path,
    run_name: str,
    cfg: PflAlConfig,
    device: str,
) -> Path:
    """Fine-tune one client silo for E local epochs starting from start_ckpt."""
    model = YOLO(str(start_ckpt))
    model.train(
        data=str(round_yaml),
        epochs=cfg.local_epochs,
        imgsz=cfg.imgsz,
        batch=cfg.batch_size,
        lr0=cfg.learning_rate,
        lrf=0.2,
        warmup_epochs=0.5,
        mosaic=0.0,
        close_mosaic=0,
        device=device,
        workers=cfg.workers,
        seed=cfg.seed,
        deterministic=True,
        project=str(run_project),
        name=run_name,
        exist_ok=True,
        val=False,
        plots=False,
        verbose=False,
    )
    last_pt = run_project / run_name / "weights" / "last.pt"
    best_pt = run_project / run_name / "weights" / "best.pt"
    return best_pt if best_pt.exists() else last_pt


def _compute_total_budget(pool_size: int, cfg: PflAlConfig) -> int:
    """Compute the strict total AL sample cap for one client (never exceeds pool_size * ratio)."""
    if pool_size <= 0 or cfg.al_budget_ratio <= 0.0:
        return 0
    capped = int(math.floor(pool_size * cfg.al_budget_ratio))
    if capped == 0:
        return min(pool_size, 1)
    return min(capped, pool_size)


def _compute_round_quota(
    pool_size: int,
    cfg: PflAlConfig,
    round_idx: int = 1,
    already_selected: int = 0,
) -> int:
    """Allocate total_budget evenly across rounds without exceeding the hard total cap."""
    if pool_size <= 0:
        return 0
    rounds_total = max(cfg.rounds, 1)
    total_budget = _compute_total_budget(pool_size, cfg)
    remaining_budget = max(0, total_budget - already_selected)
    if remaining_budget == 0:
        return 0
    if round_idx >= rounds_total:
        return remaining_budget
    base = total_budget // rounds_total
    remainder = total_budget % rounds_total
    planned = base + (1 if round_idx <= remainder else 0)
    return min(planned, remaining_budget)


def _load_qc_context(cfg: PflAlConfig) -> Tuple[Dict[str, Dict[str, float]], Dict[str, Dict[str, float]], Dict[str, object]]:
    manifest_csv = cfg.thermal_split_dir / "thermal_split_manifest_15m.csv"
    if not manifest_csv.exists():
        manifest_csv = cfg.work_dir / "metadata" / "thermal_split_manifest_15m.csv"

    e2e_csv = cfg.repo_root / "docs/report/task6_1_real_ai_4plants_e2e/metrics/task6_1_e2e_4plants_summary.csv"
    if not e2e_csv.exists():
        e2e_csv = cfg.work_dir / "metadata" / "task6_1_e2e_4plants_summary.csv"

    return (
        load_manifest_index(manifest_csv),
        load_plant_e2e_qc_priors(e2e_csv),
        load_al_export_signals(cfg.al_export_json),
    )


def _weighted_metrics_from_per_plant(
    per_plant: Mapping[str, Mapping[str, float]],
    weights: Mapping[str, int],
) -> Dict[str, float]:
    """Compute image-count-weighted metrics across plants for client-routed evaluation."""
    total_w = sum(max(0, w) for w in weights.values())
    if total_w <= 0:
        return {KEY_MAP50: 0.0, KEY_MAP50_95: 0.0}
    all_keys = sorted({k for m in per_plant.values() for k in m.keys()})
    result: Dict[str, float] = {}
    for key in all_keys:
        weighted_sum = sum(float(per_plant[p].get(key, 0.0)) * max(0, weights.get(p, 0)) for p in per_plant)
        result[key] = round(weighted_sum / float(total_w), 2)
    return result


def _count_eval_images(plant_root: Path, split_name: str) -> int:
    """Count images inside a client evaluation split directory."""
    return len(_list_image_files(plant_root / split_name / DIR_IMAGES))


def _evaluate_client_routed_strict(
    client_ckpts: Mapping[str, Path],
    shared_eval_ckpt: Path,
    cfg: PflAlConfig,
    device: str,
) -> Dict[str, object]:
    """Evaluate strict test per client when per-client YAMLs exist, else fallback transparently."""
    strict_yamls = {
        plant: cfg.work_dir / DIR_CLIENTS / plant / "strict_test_eval.yaml"
        for plant in DEFAULT_PLANTS
    }
    if all(p.exists() for p in strict_yamls.values()):
        per_plant_strict: Dict[str, Dict[str, float]] = {}
        weights: Dict[str, int] = {}
        for plant in DEFAULT_PLANTS:
            per_plant_strict[plant] = evaluate_checkpoint_on_yaml(
                client_ckpts[plant], strict_yamls[plant], cfg.imgsz, cfg.batch_size, device, cfg.workers
            )
            weights[plant] = _count_eval_images(cfg.work_dir / DIR_CLIENTS / plant, "strict_test")
        agg = _weighted_metrics_from_per_plant(per_plant_strict, weights)
        agg["evaluation_mode"] = "client_routed_weighted"
        return agg

    fallback = evaluate_checkpoint_on_yaml(
        shared_eval_ckpt,
        cfg.work_dir / "global_eval" / "strict_untouched_test.yaml",
        cfg.imgsz,
        cfg.batch_size,
        device,
        cfg.workers,
    )
    fallback["evaluation_mode"] = "shared_checkpoint_fallback"
    return fallback


def _evaluate_experiment_clients(
    client_ckpts: Mapping[str, Path],
    shared_eval_ckpt: Path,
    cfg: PflAlConfig,
    device: str,
) -> Dict[str, object]:
    """Evaluate per-plant models with client-routed weighted Full Test and Strict Test."""
    per_plant: Dict[str, Dict[str, float]] = {}
    full_weights: Dict[str, int] = {}
    for plant in DEFAULT_PLANTS:
        plant_root = cfg.work_dir / DIR_CLIENTS / plant
        yaml_p = plant_root / "test_eval.yaml"
        per_plant[plant] = evaluate_checkpoint_on_yaml(
            client_ckpts[plant], yaml_p, cfg.imgsz, cfg.batch_size, device, cfg.workers
        )
        full_weights[plant] = _count_eval_images(plant_root, SPLIT_TEST)

    macro_map50 = sum(per_plant[p][KEY_MAP50] for p in DEFAULT_PLANTS) / float(len(DEFAULT_PLANTS))
    macro_map50_95 = sum(per_plant[p][KEY_MAP50_95] for p in DEFAULT_PLANTS) / float(len(DEFAULT_PLANTS))

    strict_metrics = _evaluate_client_routed_strict(client_ckpts, shared_eval_ckpt, cfg, device)
    full_metrics = _weighted_metrics_from_per_plant(per_plant, full_weights)
    full_metrics["evaluation_mode"] = "client_routed_weighted"

    return {
        "per_plant": per_plant,
        KEY_MACRO_MAP50: round(macro_map50, 2),
        "macro_4plants_mAP50_95_pct": round(macro_map50_95, 2),
        "strict_test": strict_metrics,
        "full_test": full_metrics,
    }


def run_baseline_and_audits(cfg: PflAlConfig) -> Dict[str, object]:
    """Prepare 4-client Non-IID splits, run Vòng 0 baseline, QC-AL pool audit, and Comm audit."""
    device = resolve_device(cfg.device)
    manifest_out = cfg.work_dir / "client_non_iid_manifest.csv"
    summary_out = cfg.work_dir / "non_iid_summary.json"
    if manifest_out.exists() and summary_out.exists():
        summary_data = json.loads(summary_out.read_text(encoding=UTF8_ENCODING))
        stats_dict = summary_data["per_client"]
    else:
        stats = prepare_cross_silo_partitions(
            cfg.thermal_split_dir,
            cfg.subset30_test_dir,
            cfg.work_dir,
            plants=DEFAULT_PLANTS,
        )
        stats_dict = {k: asdict(v) for k, v in stats.items()}
    overlaps = verify_zero_leakage(cfg.work_dir, plants=DEFAULT_PLANTS)
    refresh_eval_yamls(cfg.work_dir, plants=DEFAULT_PLANTS)

    init_sd = load_model_state_dict(cfg.init_weights)
    raw_uav_root = cfg.repo_root / "data/raw/Dataset gốc"
    raw_mb = estimate_raw_dataset_size_mb(
        cfg.thermal_split_dir, raw_uav_root=raw_uav_root, fallback_work_dir=cfg.work_dir
    )
    comm_list: List[CommCostSummary] = [
        compute_communication_summary(init_sd, strat, len(DEFAULT_PLANTS), cfg.rounds, raw_mb)
        for strat in PFL_STRATEGIES
    ]
    comm_csv = cfg.report_dir / DIR_METRICS / "task7_0b_communication_privacy_audit.csv"
    comm_csv.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([asdict(c) for c in comm_list]).to_csv(comm_csv, index=False)

    manifest_idx, plant_priors, export_sigs = _load_qc_context(cfg)
    all_pool_scores: List[SampleAlScore] = []
    for plant in DEFAULT_PLANTS:
        pool_imgs = _list_image_files(cfg.work_dir / DIR_CLIENTS / plant / SPLIT_TRAIN / DIR_IMAGES)
        if cfg.max_train_per_client > 0:
            pool_imgs = pool_imgs[: cfg.max_train_per_client]
        preds_map = predict_pool_confidences(cfg.init_weights, pool_imgs, cfg.imgsz, device)
        scores = score_unlabeled_pool(
            pool_imgs, preds_map, manifest_idx, plant_priors, export_sigs, cfg.qc_weights
        )
        all_pool_scores.extend(scores)
    export_al_scores_csv(all_pool_scores, cfg.report_dir / DIR_METRICS / "task7_0b_qc_al_pool_scores_round0.csv")

    client_ckpts = {plant: cfg.init_weights for plant in DEFAULT_PLANTS}
    baseline_eval = _evaluate_experiment_clients(client_ckpts, cfg.init_weights, cfg, device)

    fig_dir = cfg.report_dir / "figures"
    plot_non_iid_4clients(cfg.work_dir / "client_non_iid_manifest.csv", fig_dir / "fig1_non_iid_4clients.png")
    plot_communication_and_privacy(comm_list, fig_dir / "fig3_comm_privacy_cost.png")

    payload = {
        "device": device,
        "init_weights": str(cfg.init_weights),
        "zero_leakage_overlaps": overlaps,
        "non_iid_clients": stats_dict,
        "communication_audit": [asdict(c) for c in comm_list],
        "baseline_theta0_eval": baseline_eval,
    }
    out_json = cfg.report_dir / DIR_METRICS / "task7_0b_baseline_and_audits.json"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding=UTF8_ENCODING)
    return payload


@dataclass(frozen=True)
class _SimulationContext:
    """Bundled read-only context passed into experiment runners (keeps parameter count low)."""

    cfg: PflAlConfig
    device: str
    manifest_idx: Mapping[str, Mapping[str, float]]
    plant_priors: Mapping[str, Mapping[str, float]]
    export_sigs: Mapping[str, object]
    raw_mb: float


def _build_global_baseline_result(
    spec: ExperimentSpec,
    ctx: _SimulationContext,
    t0: float,
) -> Dict[str, object]:
    client_ckpts = {p: ctx.cfg.init_weights for p in DEFAULT_PLANTS}
    eval_res = _evaluate_experiment_clients(client_ckpts, ctx.cfg.init_weights, ctx.cfg, ctx.device)
    return {
        "name": spec.name,
        KEY_DISPLAY_NAME: spec.display_name,
        KEY_AGGREGATION: spec.aggregation,
        KEY_SAMPLER: spec.sampler,
        KEY_SELECTED_TOTAL: 0,
        KEY_POOL_TOTAL: 0,
        KEY_LABEL_SAVINGS: 100.0,
        KEY_COMM_TOTAL: 0.0,
        KEY_COMM_PER_ROUND: 0.0,
        KEY_ELAPSED_S: round(time.perf_counter() - t0, 2),
        "eval": eval_res,
    }


def _select_and_train_one_client(
    plant: str,
    rnd: int,
    spec: ExperimentSpec,
    ctx: _SimulationContext,
    current_ckpt: Path,
    selected_stems: Set[str],
    round_dir: Path,
) -> Tuple[Path, Dict[str, torch.Tensor]]:
    plant_root = ctx.cfg.work_dir / DIR_CLIENTS / plant
    pool_imgs = _list_image_files(plant_root / SPLIT_TRAIN / DIR_IMAGES)
    if ctx.cfg.max_train_per_client > 0:
        pool_imgs = pool_imgs[: ctx.cfg.max_train_per_client]

    if spec.sampler == SAMPLER_ALL:
        selected_stems.update(p.stem for p in pool_imgs)
    else:
        preds_map = predict_pool_confidences(current_ckpt, pool_imgs, ctx.cfg.imgsz, ctx.device)
        scores = score_unlabeled_pool(
            pool_imgs, preds_map, ctx.manifest_idx, ctx.plant_priors, ctx.export_sigs, ctx.cfg.qc_weights
        )
        quota = _compute_round_quota(
            len(pool_imgs),
            ctx.cfg,
            round_idx=rnd,
            already_selected=len(selected_stems),
        )
        new_stems = select_round_samples(
            scores, selected_stems, quota, spec.sampler, seed=ctx.cfg.seed + rnd * 17
        )
        selected_stems.update(new_stems)

    round_yaml = _materialize_selected_train_subset(
        plant_root,
        sorted(selected_stems),
        round_dir / "subsets" / plant,
    )
    trained_ckpt = _train_local_client_round(
        current_ckpt,
        round_yaml,
        round_dir / "train_runs",
        f"{plant}_r{rnd}",
        ctx.cfg,
        ctx.device,
    )
    return trained_ckpt, load_model_state_dict(trained_ckpt)


def _run_federated_rounds(
    spec: ExperimentSpec,
    ctx: _SimulationContext,
    exp_dir: Path,
    selected_by_client: Dict[str, Set[str]],
) -> Tuple[Dict[str, Path], int]:
    client_ckpts: Dict[str, Path] = {p: ctx.cfg.init_weights for p in DEFAULT_PLANTS}
    rounds_to_run = 1 if spec.aggregation == STRATEGY_LOCAL else ctx.cfg.rounds

    for rnd in range(1, rounds_to_run + 1):
        round_dir = exp_dir / f"round_{rnd}"
        trained_states: Dict[str, Dict[str, torch.Tensor]] = {}
        trained_counts: Dict[str, int] = {}

        for plant in DEFAULT_PLANTS:
            trained_ckpt, state_dict = _select_and_train_one_client(
                plant, rnd, spec, ctx, client_ckpts[plant], selected_by_client[plant], round_dir
            )
            trained_states[plant] = state_dict
            trained_counts[plant] = len(selected_by_client[plant])
            client_ckpts[plant] = trained_ckpt

        if spec.use_federation:
            _, merged_clients = aggregate_client_state_dicts(
                trained_states,
                trained_counts,
                strategy=spec.aggregation,
                weighting_exponent=ctx.cfg.weighting_exponent,
            )
            for plant in DEFAULT_PLANTS:
                merged_path = round_dir / "merged_ckpts" / f"{plant}_round{rnd}.pt"
                client_ckpts[plant] = save_ultralytics_checkpoint_with_state(
                    ctx.cfg.init_weights, merged_clients[plant], merged_path
                )

    return client_ckpts, rounds_to_run


def _run_single_experiment(
    spec: ExperimentSpec,
    ctx: _SimulationContext,
) -> Dict[str, object]:
    """Execute one comparative configuration (Global, Local-Only, FedAvg+Rand, or PFL+QC-AL)."""
    exp_dir = ctx.cfg.work_dir / "experiments" / spec.name
    result_cache = exp_dir / "experiment_result.json"
    if result_cache.exists():
        return json.loads(result_cache.read_text(encoding=UTF8_ENCODING))

    t0 = time.perf_counter()
    if spec.aggregation == STRATEGY_GLOBAL:
        payload = _build_global_baseline_result(spec, ctx, t0)
        exp_dir.mkdir(parents=True, exist_ok=True)
        result_cache.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding=UTF8_ENCODING)
        return payload

    selected_by_client: Dict[str, Set[str]] = {p: set() for p in DEFAULT_PLANTS}
    pool_sizes: Dict[str, int] = {}
    for plant in DEFAULT_PLANTS:
        imgs = _list_image_files(ctx.cfg.work_dir / DIR_CLIENTS / plant / SPLIT_TRAIN / DIR_IMAGES)
        limit = ctx.cfg.max_train_per_client
        pool_sizes[plant] = min(len(imgs), limit) if limit > 0 else len(imgs)

    client_ckpts, rounds_to_run = _run_federated_rounds(spec, ctx, exp_dir, selected_by_client)
    primary_plant = DEFAULT_PLANTS[0]
    eval_res = _evaluate_experiment_clients(client_ckpts, client_ckpts[primary_plant], ctx.cfg, ctx.device)
    total_selected = sum(len(v) for v in selected_by_client.values())
    total_pool = sum(pool_sizes.values())

    comm_per_round = 0.0
    comm_total = 0.0
    if spec.use_federation:
        init_sd = load_model_state_dict(ctx.cfg.init_weights)
        comm_info = compute_communication_summary(
            init_sd, spec.aggregation, len(DEFAULT_PLANTS), rounds_to_run, ctx.raw_mb
        )
        comm_per_round = comm_info.per_round_4clients_mb_fp16
        comm_total = comm_info.total_rounds_mb_fp16

    payload = {
        "name": spec.name,
        KEY_DISPLAY_NAME: spec.display_name,
        KEY_AGGREGATION: spec.aggregation,
        KEY_SAMPLER: spec.sampler,
        "rounds": rounds_to_run,
        "local_epochs": ctx.cfg.local_epochs,
        KEY_SELECTED_TOTAL: total_selected,
        KEY_POOL_TOTAL: total_pool,
        KEY_LABEL_SAVINGS: compute_label_savings_pct(total_selected, total_pool),
        KEY_COMM_PER_ROUND: comm_per_round,
        KEY_COMM_TOTAL: comm_total,
        KEY_ELAPSED_S: round(time.perf_counter() - t0, 2),
        "eval": eval_res,
    }
    exp_dir.mkdir(parents=True, exist_ok=True)
    result_cache.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding=UTF8_ENCODING)
    return payload


def run_full_benchmark(
    cfg: PflAlConfig,
    experiment_names: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Run all selected comparative PFL + QC-Driven AL experiments and export summary tables/charts."""
    device = resolve_device(cfg.device)
    if not (cfg.work_dir / DIR_CLIENTS).exists():
        prepare_cross_silo_partitions(
            cfg.thermal_split_dir,
            cfg.subset30_test_dir,
            cfg.work_dir,
            plants=DEFAULT_PLANTS,
        )
        verify_zero_leakage(cfg.work_dir, plants=DEFAULT_PLANTS)
    refresh_eval_yamls(cfg.work_dir, plants=DEFAULT_PLANTS)

    manifest_idx, plant_priors, export_sigs = _load_qc_context(cfg)
    raw_uav_root = cfg.repo_root / "data/raw/Dataset gốc"
    raw_mb = estimate_raw_dataset_size_mb(
        cfg.thermal_split_dir, raw_uav_root=raw_uav_root, fallback_work_dir=cfg.work_dir
    )
    ctx = _SimulationContext(
        cfg=cfg,
        device=device,
        manifest_idx=manifest_idx,
        plant_priors=plant_priors,
        export_sigs=export_sigs,
        raw_mb=raw_mb,
    )

    selected_specs = [
        s for s in DEFAULT_EXPERIMENTS
        if experiment_names is None or s.name in experiment_names
    ]

    rows: List[Dict[str, object]] = []
    all_results: List[Dict[str, object]] = []
    for spec in selected_specs:
        res = _run_single_experiment(spec, ctx)
        all_results.append(res)
        ev = res["eval"]
        row: Dict[str, object] = {
            "name": res["name"],
            KEY_DISPLAY_NAME: res[KEY_DISPLAY_NAME],
            KEY_AGGREGATION: res[KEY_AGGREGATION],
            KEY_SAMPLER: res[KEY_SAMPLER],
            "selected_images": res[KEY_SELECTED_TOTAL],
            "pool_images": res[KEY_POOL_TOTAL],
            KEY_LABEL_SAVINGS: res[KEY_LABEL_SAVINGS],
            KEY_COMM_PER_ROUND: res[KEY_COMM_PER_ROUND],
            KEY_COMM_TOTAL: res[KEY_COMM_TOTAL],
            KEY_MACRO_MAP50: ev[KEY_MACRO_MAP50],
            "strict_test_mAP50_pct": ev["strict_test"][KEY_MAP50],
            "full_test_mAP50_pct": ev["full_test"][KEY_MAP50],
            KEY_ELAPSED_S: res[KEY_ELAPSED_S],
        }
        for plant in DEFAULT_PLANTS:
            row[f"{plant}_mAP50_pct"] = ev["per_plant"][plant][KEY_MAP50]
        rows.append(row)

    df = pd.DataFrame(rows)
    metrics_dir = cfg.report_dir / DIR_METRICS
    metrics_dir.mkdir(parents=True, exist_ok=True)
    summary_csv = metrics_dir / "task7_0b_pfl_al_4configs_comparison.csv"
    df.to_csv(summary_csv, index=False)
    (metrics_dir / "task7_0b_pfl_al_full_results.json").write_text(
        json.dumps(all_results, indent=2, ensure_ascii=False),
        encoding=UTF8_ENCODING,
    )
    plot_4config_comparison(summary_csv, cfg.report_dir / "figures" / "fig2_pfl_al_comparison_4configs.png")
    return df
