"""Parameter decomposition and Cross-Silo aggregation for FedAvg, FedPer, FedBN, and FedPer+FedBN."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import torch

from .config import (
    STRATEGY_FEDAVG,
    STRATEGY_FEDBN,
    STRATEGY_FEDPER,
    STRATEGY_FEDPER_BN,
    CommCostSummary,
)

HEAD_KEY_PREFIX = "model.23."
BN_KEY_TOKEN = ".bn."
CKPT_MODEL_KEY = "model"
BYTES_PER_MB = 1_000_000.0

PFL_STRATEGIES: Tuple[str, ...] = (
    STRATEGY_FEDAVG,
    STRATEGY_FEDPER,
    STRATEGY_FEDBN,
    STRATEGY_FEDPER_BN,
)


def is_head_key(param_key: str) -> bool:
    """Return True if the state_dict key belongs to the YOLO11s-OBB detection head (model.23)."""
    return param_key.startswith(HEAD_KEY_PREFIX)


def is_bn_key(param_key: str) -> bool:
    """Return True if the state_dict key belongs to any BatchNorm2d layer (weight/bias/running stats)."""
    return BN_KEY_TOKEN in param_key


def is_personalized_key(param_key: str, strategy: str) -> bool:
    """Decide whether a parameter belongs to local personalized subset phi_k or shared theta_shared."""
    if strategy == STRATEGY_FEDAVG:
        return False
    if strategy == STRATEGY_FEDPER:
        return is_head_key(param_key)
    if strategy == STRATEGY_FEDBN:
        return is_bn_key(param_key)
    if strategy == STRATEGY_FEDPER_BN:
        return is_head_key(param_key) or is_bn_key(param_key)
    raise ValueError(f"Unsupported PFL aggregation strategy: {strategy}")


def classify_parameter_keys(
    state_dict: Mapping[str, torch.Tensor],
    strategy: str,
) -> Tuple[List[str], List[str]]:
    """Split state_dict keys into (shared_keys, personalized_keys) for a PFL strategy."""
    shared_keys: List[str] = []
    personalized_keys: List[str] = []
    for key in state_dict:
        if is_personalized_key(key, strategy):
            personalized_keys.append(key)
        else:
            shared_keys.append(key)
    return shared_keys, personalized_keys


def normalize_client_weights(
    client_sample_counts: Mapping[str, int],
    weighting_exponent: float = 0.5,
) -> Dict[str, float]:
    """Compute normalized aggregation weights w_k proportional to (n_k)^alpha.

    Using alpha=0.5 (square-root smoothing) prevents the largest silo (TN19, 85.8% of images)
    from completely dominating small silos (TNDL, BIM2) under extreme Non-IID quantity skew.
    """
    raw_weights = {
        client: max(float(count), 1.0) ** weighting_exponent
        for client, count in client_sample_counts.items()
    }
    total = sum(raw_weights.values())
    if total <= 0.0:
        uniform = 1.0 / max(len(raw_weights), 1)
        return dict.fromkeys(raw_weights, uniform)
    return {client: val / total for client, val in raw_weights.items()}


def _average_shared_tensor(
    key: str,
    client_states: Mapping[str, Mapping[str, torch.Tensor]],
    weights: Mapping[str, float],
) -> torch.Tensor:
    """Compute weighted average for a single shared parameter/buffer tensor."""
    first_client = next(iter(client_states))
    ref_tensor = client_states[first_client][key]
    if not ref_tensor.is_floating_point():
        # Preserve integer buffers (e.g., BatchNorm num_batches_tracked) via max/int64.
        stacked = torch.stack([client_states[c][key].to(torch.int64) for c in client_states])
        return stacked.max(dim=0).values.to(dtype=ref_tensor.dtype)

    acc = torch.zeros_like(ref_tensor, dtype=torch.float32)
    for client_id, weight in weights.items():
        acc.add_(client_states[client_id][key].detach().to(torch.float32), alpha=float(weight))
    return acc.to(dtype=ref_tensor.dtype)


def aggregate_client_state_dicts(
    client_states: Mapping[str, Mapping[str, torch.Tensor]],
    client_sample_counts: Mapping[str, int],
    strategy: str,
    weighting_exponent: float = 0.5,
) -> Tuple[Dict[str, torch.Tensor], Dict[str, Dict[str, torch.Tensor]]]:
    """Aggregate shared parameters theta_shared across clients while preserving each client's phi_k.

    Returns:
        (global_shared_state, personalized_client_states)
        where each personalized_client_states[k] merges theta_shared^(r) with local phi_k^(r).
    """
    if not client_states:
        raise ValueError("client_states must not be empty")

    weights = normalize_client_weights(client_sample_counts, weighting_exponent=weighting_exponent)
    first_state = next(iter(client_states.values()))
    shared_keys, _ = classify_parameter_keys(first_state, strategy)

    global_shared: Dict[str, torch.Tensor] = {
        key: _average_shared_tensor(key, client_states, weights) for key in shared_keys
    }

    updated_clients: Dict[str, Dict[str, torch.Tensor]] = {}
    for client_id, local_state in client_states.items():
        merged: Dict[str, torch.Tensor] = {}
        for key, local_tensor in local_state.items():
            if key in global_shared:
                merged[key] = global_shared[key].clone()
            else:
                merged[key] = local_tensor.detach().clone()
        updated_clients[client_id] = merged

    return global_shared, updated_clients


def compute_communication_summary(
    state_dict: Mapping[str, torch.Tensor],
    strategy: str,
    num_clients: int,
    num_rounds: int,
    raw_uav_dataset_mb: float,
) -> CommCostSummary:
    """Compute exact uplink+downlink communication cost (MB) vs centralized raw UAV image upload."""
    shared_keys, pers_keys = classify_parameter_keys(state_dict, strategy)
    total_params = sum(int(t.numel()) for t in state_dict.values())
    shared_params = sum(int(state_dict[k].numel()) for k in shared_keys)
    pers_params = sum(int(state_dict[k].numel()) for k in pers_keys)

    shared_mb_fp32 = (shared_params * 4.0) / BYTES_PER_MB
    shared_mb_fp16 = (shared_params * 2.0) / BYTES_PER_MB
    # Each round: K clients upload theta_shared + K clients download aggregated theta_shared.
    per_round_mb_fp16 = shared_mb_fp16 * 2.0 * float(num_clients)
    total_rounds_mb_fp16 = per_round_mb_fp16 * float(num_rounds)
    reduction_pct = (
        (1.0 - (total_rounds_mb_fp16 / raw_uav_dataset_mb)) * 100.0
        if raw_uav_dataset_mb > 0.0
        else 0.0
    )

    return CommCostSummary(
        strategy=strategy,
        total_keys=len(state_dict),
        shared_keys=len(shared_keys),
        personalized_keys=len(pers_keys),
        total_params=total_params,
        shared_params=shared_params,
        personalized_params=pers_params,
        shared_mb_fp32_one_way=round(shared_mb_fp32, 3),
        shared_mb_fp16_one_way=round(shared_mb_fp16, 3),
        per_round_4clients_mb_fp16=round(per_round_mb_fp16, 3),
        total_rounds_mb_fp16=round(total_rounds_mb_fp16, 3),
        raw_uav_dataset_mb=round(raw_uav_dataset_mb, 2),
        bandwidth_reduction_pct=round(reduction_pct, 2),
    )


def _load_ultralytics_checkpoint(ckpt_path: Path) -> Dict[str, Any]:
    """Load an Ultralytics .pt checkpoint dict on CPU via Ultralytics' official loader."""
    from ultralytics.nn.tasks import torch_safe_load

    ckpt, _ = torch_safe_load(str(ckpt_path))
    return ckpt


def save_ultralytics_checkpoint_with_state(
    template_ckpt_path: Path,
    new_state_dict: Mapping[str, torch.Tensor],
    dst_ckpt_path: Path,
) -> Path:
    """Write a clean Ultralytics-compatible .pt checkpoint with updated model weights."""
    ckpt = _load_ultralytics_checkpoint(template_ckpt_path)
    model_obj = copy.deepcopy(ckpt[CKPT_MODEL_KEY]).float()
    model_obj.load_state_dict(new_state_dict, strict=True)
    ckpt[CKPT_MODEL_KEY] = model_obj.half()
    ckpt["ema"] = None
    ckpt["updates"] = None
    ckpt["optimizer"] = None
    dst_ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(ckpt, str(dst_ckpt_path))
    return dst_ckpt_path


def load_model_state_dict(ckpt_path: Path) -> Dict[str, torch.Tensor]:
    """Load floating-point CPU state_dict from an Ultralytics .pt checkpoint."""
    ckpt = _load_ultralytics_checkpoint(ckpt_path)
    model_obj = ckpt.get("ema") or ckpt[CKPT_MODEL_KEY]
    return {k: v.detach().cpu().float() if v.is_floating_point() else v.detach().cpu() for k, v in model_obj.state_dict().items()}


def compute_weight_divergence_l2(
    state_a: Mapping[str, torch.Tensor],
    state_b: Mapping[str, torch.Tensor],
    keys: Sequence[str] | None = None,
) -> float:
    """Compute L2 norm of parameter difference across selected keys (measures personalization drift)."""
    target_keys = keys if keys is not None else list(state_a.keys())
    sq_sum = 0.0
    for key in target_keys:
        ta = state_a[key]
        tb = state_b[key]
        if ta.is_floating_point():
            diff = ta.detach().float() - tb.detach().float()
            sq_sum += float(torch.sum(diff * diff).item())
    return float(sq_sum ** 0.5)
