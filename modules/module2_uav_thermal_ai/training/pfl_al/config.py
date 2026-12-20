"""Configuration dataclasses and shared constants for Task 7.0B-AI PFL + QC-Driven AL."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Tuple

UTF8_ENCODING = "utf-8"
DIR_IMAGES = "images"
DIR_LABELS = "labels"
YAML_NAMES_KEY = "names:"

DEFAULT_PLANTS: Tuple[str, ...] = ("TN19", "BIM2", "TNDL", "TT12")

PLANT_PREFIX_MAP: Dict[str, str] = {
    "ThuanNam19": "TN19",
    "BIM2": "BIM2",
    "ThuanNamDucLong": "TNDL",
    "ThienTan": "TT12",
}

CLASS_NAMES: Dict[int, str] = {
    0: "SingleHotSpot",
    1: "MultiHotSpot",
    2: "Bypass",
    3: "ModuleOpenCircuit",
}

STRATEGY_GLOBAL = "global_baseline"
STRATEGY_LOCAL = "local_only"
STRATEGY_FEDAVG = "fedavg"
STRATEGY_FEDPER = "fedper"
STRATEGY_FEDBN = "fedbn"
STRATEGY_FEDPER_BN = "fedper_bn"

SAMPLER_NONE = "none"
SAMPLER_ALL = "all"
SAMPLER_RANDOM = "random"
SAMPLER_QC_AL = "qc_driven_al"


@dataclass(frozen=True)
class QcUncertaintyWeights:
    """Weights combining model uncertainty and the 5 physical QC gates."""

    model_weight: float = 0.55
    qc_weight: float = 0.45
    conf_subweight: float = 0.65
    entropy_subweight: float = 0.35
    gate_hungarian_margin: float = 0.25
    gate_id_conflict: float = 0.25
    gate_aisle_intrusion: float = 0.20
    gate_hard_agc: float = 0.20
    gate_non_rtk_or_spot_size: float = 0.10


@dataclass(frozen=True)
class ExperimentSpec:
    """Definition of a single comparative configuration in the 7.0B-AI benchmark."""

    name: str
    display_name: str
    aggregation: str
    sampler: str
    use_federation: bool = True


DEFAULT_EXPERIMENTS: Tuple[ExperimentSpec, ...] = (
    ExperimentSpec(
        name="global_baseline",
        display_name="1. Global Baseline (theta_0)",
        aggregation=STRATEGY_GLOBAL,
        sampler=SAMPLER_NONE,
        use_federation=False,
    ),
    ExperimentSpec(
        name="local_only_ft",
        display_name="2. Local-Only Fine-tune",
        aggregation=STRATEGY_LOCAL,
        sampler=SAMPLER_ALL,
        use_federation=False,
    ),
    ExperimentSpec(
        name="fedavg_random",
        display_name="3. Standard FedAvg + Random AL",
        aggregation=STRATEGY_FEDAVG,
        sampler=SAMPLER_RANDOM,
        use_federation=True,
    ),
    ExperimentSpec(
        name="fedbn_qc_al",
        display_name="4a. SolarGIS PFL (FedBN) + QC-Driven AL",
        aggregation=STRATEGY_FEDBN,
        sampler=SAMPLER_QC_AL,
        use_federation=True,
    ),
    ExperimentSpec(
        name="fedper_qc_al",
        display_name="4b. SolarGIS PFL (FedPer) + QC-Driven AL",
        aggregation=STRATEGY_FEDPER,
        sampler=SAMPLER_QC_AL,
        use_federation=True,
    ),
    ExperimentSpec(
        name="fedper_bn_qc_al",
        display_name="4c. SolarGIS PFL (FedPer+FedBN) + QC-Driven AL",
        aggregation=STRATEGY_FEDPER_BN,
        sampler=SAMPLER_QC_AL,
        use_federation=True,
    ),
)


@dataclass
class PflAlConfig:
    """Top-level configuration for Cross-Silo PFL + QC-Driven AL simulation."""

    repo_root: Path
    init_weights: Path
    thermal_split_dir: Path
    subset30_test_dir: Path
    work_dir: Path
    report_dir: Path
    rounds: int = 5
    local_epochs: int = 4
    imgsz: int = 640
    batch_size: int = 16
    learning_rate: float = 0.001
    al_budget_ratio: float = 0.50
    min_samples_per_client_round: int = 4
    seed: int = 42
    device: str = "auto"
    workers: int = 2
    max_train_per_client: int = 0
    al_export_json: Path | None = None
    qc_weights: QcUncertaintyWeights = field(default_factory=QcUncertaintyWeights)
    weighting_exponent: float = 0.5


@dataclass(frozen=True)
class ClientPartitionStats:
    """Non-IID summary metrics for a single plant client silo."""

    plant_code: str
    camera_model: str
    mean_agl_m: float
    rtk_fix_rate: float
    mean_px_per_cell: float
    iec_5x5_pass_rate: float
    train_pool_images: int
    valid_images: int
    test_images: int
    strict_test_images: int
    train_boxes_total: int
    class_counts: Dict[int, int]


@dataclass(frozen=True)
class CommCostSummary:
    """Exact communication & Privacy-by-Design cost breakdown for one FL strategy."""

    strategy: str
    total_keys: int
    shared_keys: int
    personalized_keys: int
    total_params: int
    shared_params: int
    personalized_params: int
    shared_mb_fp32_one_way: float
    shared_mb_fp16_one_way: float
    per_round_4clients_mb_fp16: float
    total_rounds_mb_fp16: float
    raw_uav_dataset_mb: float
    bandwidth_reduction_pct: float
