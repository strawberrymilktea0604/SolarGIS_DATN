"""Cross-Silo Personalized Federated Learning (FedPer/FedBN) + QC-Driven Active Learning for AI 2B.

Additive PoC (Task 7.0B-AI) built strictly on top of Week 1-6 production weights (theta^(0))
without modifying any baseline checkpoints, metrics, or the 7-table PostGIS ERD.
"""

from .config import (
    CLASS_NAMES,
    DEFAULT_PLANTS,
    PLANT_PREFIX_MAP,
    ClientPartitionStats,
    CommCostSummary,
    PflAlConfig,
    QcUncertaintyWeights,
)
from .federated_ops import (
    PFL_STRATEGIES,
    aggregate_client_state_dicts,
    classify_parameter_keys,
    compute_communication_summary,
    is_personalized_key,
)

__all__ = [
    "CLASS_NAMES",
    "DEFAULT_PLANTS",
    "PFL_STRATEGIES",
    "PLANT_PREFIX_MAP",
    "ClientPartitionStats",
    "CommCostSummary",
    "PflAlConfig",
    "QcUncertaintyWeights",
    "aggregate_client_state_dicts",
    "classify_parameter_keys",
    "compute_communication_summary",
    "is_personalized_key",
]
