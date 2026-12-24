"""Hybrid QC-Driven Active Learning selector combining model uncertainty and 5 physical QC gates."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Set, Tuple

import cv2
import numpy as np
import pandas as pd

from .config import (
    CLASS_NAMES,
    SAMPLER_ALL,
    SAMPLER_QC_AL,
    SAMPLER_RANDOM,
    UTF8_ENCODING,
    QcUncertaintyWeights,
)
from .partitioner import infer_plant_code

AISLE_INTRUSION_THRESHOLD = 0.08
HUNGARIAN_MARGIN_THRESHOLD = 0.15
IEC_CELL_PIXELS_THRESHOLD = 5.0
HARD_AGC_CONTRAST_THRESHOLD = 38.0
HARD_AGC_FLAT_STD_THRESHOLD = 28.0
HUMAN_VERIFIED_STATUSES = frozenset({"HUMAN_CONFIRMED", "HUMAN_CORRECTED", "PENDING_QC"})
KEY_AISLE_INTRUSION_RATE = "aisle_intrusion_rate"
KEY_RECORDED_AGL_M = "recorded_agl_m"
KEY_RTK_FIX_FLAG = "rtk_fix_flag"
KEY_PIXELS_PER_CELL = "pixels_per_cell"


@dataclass(frozen=True)
class SampleAlScore:
    """Per-image uncertainty and physical QC gate breakdown for Active Learning ranking."""

    stem: str
    filename: str
    plant_code: str
    num_preds: int
    max_conf: float
    model_conf_uncertainty: float
    model_entropy_uncertainty: float
    model_uncertainty: float
    gate_hungarian_margin: float
    gate_id_conflict: float
    gate_aisle_intrusion: float
    gate_hard_agc: float
    gate_non_rtk_or_spot_size: float
    qc_uncertainty: float
    hybrid_score: float


@dataclass(frozen=True)
class AlExportSignal:
    """QC feedback signal parsed from GET /api/campaigns/{id}/al_dataset_export."""

    hungarian_margin: float
    has_id_conflict: bool
    aisle_intrusion_rate: float
    qc_status: str


def compute_normalized_entropy(confidences: Sequence[float], class_ids: Sequence[int]) -> float:
    """Compute normalized Shannon entropy H(p)/log(C) over predicted class confidence distribution."""
    num_classes = len(CLASS_NAMES)
    if not confidences or num_classes <= 1:
        return 0.0
    class_mass = np.zeros(num_classes, dtype=np.float64)
    for conf, cid in zip(confidences, class_ids):
        if 0 <= cid < num_classes and conf > 0.0:
            class_mass[cid] += float(conf)
    total = float(class_mass.sum())
    if total <= 1e-9:
        return 0.0
    probs = class_mass / total
    nonzero = probs[probs > 1e-12]
    entropy = -float(np.sum(nonzero * np.log(nonzero)))
    return float(np.clip(entropy / math.log(float(num_classes)), 0.0, 1.0))


def compute_model_uncertainty(
    confidences: Sequence[float],
    class_ids: Sequence[int],
    weights: QcUncertaintyWeights,
    has_physical_anomaly_hint: bool = False,
) -> Tuple[float, float, float, float]:
    """Compute (max_conf, u_conf, u_entropy, combined_model_uncertainty) for one image.

    When a model emits 0 predictions on a frame flagged with HardAGC or physical QC stress,
    u_conf is elevated to 0.85 so potential False Negatives are prioritized for O&M review.
    """
    if not confidences:
        u_conf = 0.85 if has_physical_anomaly_hint else 0.50
        return 0.0, u_conf, 0.0, round(u_conf * weights.conf_subweight, 6)

    max_conf = float(max(confidences))
    u_conf = float(np.clip(1.0 - max_conf, 0.0, 1.0))
    u_entropy = compute_normalized_entropy(confidences, class_ids)
    combined = weights.conf_subweight * u_conf + weights.entropy_subweight * u_entropy
    return round(max_conf, 6), round(u_conf, 6), round(u_entropy, 6), round(float(combined), 6)


def estimate_hard_agc_score(image_path: Path, plant_code: str, altitude_m: float) -> float:
    """Detect thermal AGC compression/saturation directly from 8-bit luminance histogram + tier."""
    if plant_code == "TT12" and altitude_m >= 38.0:
        return 1.0
    img = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if img is None or img.size == 0:
        return 0.0
    p10, p90 = np.percentile(img, [10.0, 90.0])
    spread = float(p90 - p10)
    std_val = float(np.std(img))
    if spread < HARD_AGC_CONTRAST_THRESHOLD or std_val < HARD_AGC_FLAT_STD_THRESHOLD:
        return 1.0
    if spread < HARD_AGC_CONTRAST_THRESHOLD * 1.4:
        return 0.5
    return 0.0


def _safe_float(value: object, default: float) -> float:
    """Convert value to a finite float, returning default for None or invalid inputs."""
    if value is None:
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _extract_export_stem(rec: Mapping[str, object]) -> str:
    """Extract normalized image stem from either legacy or TV3 al_dataset_export records."""
    for key in ("image_filename", "thermal_filename", "stem", "raw_thermal_path", "crop_thermal_url"):
        raw = rec.get(key)
        if raw:
            normalized = str(raw).replace("\\", "/")
            stem = Path(normalized).stem
            if stem:
                return stem
    return ""


def load_al_export_signals(al_export_json: Path | None) -> Dict[str, AlExportSignal]:
    """Parse optional JSON exported by TV3's GET /api/campaigns/{id}/al_dataset_export endpoint."""
    if al_export_json is None or not al_export_json.exists():
        return {}
    payload = json.loads(al_export_json.read_text(encoding=UTF8_ENCODING))
    records = payload.get("samples", payload) if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        return {}

    campaign_aisle_default = (
        _safe_float(payload.get("mean_aisle_intrusion_rate"), 0.0)
        if isinstance(payload, dict)
        else 0.0
    )

    signals: Dict[str, AlExportSignal] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        stem = _extract_export_stem(rec)
        if not stem:
            continue
        signals[stem] = AlExportSignal(
            hungarian_margin=_safe_float(rec.get("hungarian_margin"), 1.0),
            has_id_conflict=bool(rec.get("id_conflict", False) or "ID_CONFLICT" in str(rec.get("reviewer_note", ""))),
            aisle_intrusion_rate=_safe_float(rec.get(KEY_AISLE_INTRUSION_RATE), campaign_aisle_default),
            qc_status=str(rec.get("qc_status", "AUTO_VERIFIED")),
        )
    return signals


def load_plant_e2e_qc_priors(e2e_summary_csv: Path | None) -> Dict[str, Dict[str, float]]:
    """Load real Week 6 per-plant QC gate priors (aisle intrusion, conflict rate, pending ratio)."""
    if e2e_summary_csv is None or not e2e_summary_csv.exists():
        return {}
    df = pd.read_csv(e2e_summary_csv)
    priors: Dict[str, Dict[str, float]] = {}
    for _, row in df.iterrows():
        code = str(row["plant_code"])
        n_agg = max(float(row.get("n_aggregated_records", 0)), 1.0)
        priors[code] = {
            KEY_AISLE_INTRUSION_RATE: float(row.get("mean_aisle_intrusion_rate", 0.0)),
            "conflict_rate": float(row.get("n_conflict_tracks", 0.0)) / n_agg,
            "pending_qc_rate": float(row.get("n_pending_qc", 0.0)) / n_agg,
        }
    return priors


def load_manifest_index(manifest_csv: Path | None) -> Dict[str, Dict[str, float]]:
    """Index thermal_split_manifest_15m.csv by image stem for physical QC gate evaluation."""
    if manifest_csv is None or not manifest_csv.exists():
        return {}
    df = pd.read_csv(manifest_csv)
    index: Dict[str, Dict[str, float]] = {}
    for _, row in df.iterrows():
        stem = Path(str(row["labeled_filename"])).stem
        index[stem] = {
            KEY_RECORDED_AGL_M: float(row.get(KEY_RECORDED_AGL_M, 31.0)),
            KEY_RTK_FIX_FLAG: float(row.get(KEY_RTK_FIX_FLAG, 50.0)),
            KEY_PIXELS_PER_CELL: float(row.get(KEY_PIXELS_PER_CELL, 5.66)),
            "num_fault_boxes": float(row.get("num_fault_boxes", 0.0)),
        }
    return index


def _compute_export_qc_gates(export_sig: AlExportSignal) -> Tuple[float, float, float]:
    """Compute (margin, conflict, aisle) QC gates from explicit AL export signals."""
    g_margin = 1.0 if export_sig.hungarian_margin < HUNGARIAN_MARGIN_THRESHOLD else 0.0
    g_conflict = 1.0 if export_sig.has_id_conflict else 0.0
    g_aisle = 1.0 if export_sig.aisle_intrusion_rate > AISLE_INTRUSION_THRESHOLD else 0.0
    if export_sig.qc_status in HUMAN_VERIFIED_STATUSES:
        g_margin = max(g_margin, 0.75)
    return g_margin, g_conflict, g_aisle


def _compute_prior_qc_gates(
    plant_prior: Mapping[str, float],
    rtk_flag: float,
    low_conf_density: float,
) -> Tuple[float, float, float]:
    """Compute fallback (margin, conflict, aisle) QC gates from plant-level priors."""
    prior_pending = float(plant_prior.get("pending_qc_rate", 0.0))
    prior_conflict = float(plant_prior.get("conflict_rate", 0.0))
    prior_aisle = float(plant_prior.get(KEY_AISLE_INTRUSION_RATE, 0.0))
    g_margin = float(np.clip(0.5 * prior_pending + 0.5 * low_conf_density, 0.0, 1.0))
    g_conflict = float(np.clip(prior_conflict + (0.25 if rtk_flag < 50.0 else 0.0), 0.0, 1.0))
    g_aisle = (
        1.0
        if prior_aisle > AISLE_INTRUSION_THRESHOLD
        else float(np.clip(prior_aisle / AISLE_INTRUSION_THRESHOLD, 0.0, 0.5))
    )
    return g_margin, g_conflict, g_aisle


def _compute_five_qc_gates(
    image_path: Path,
    plant_code: str,
    manifest_meta: Mapping[str, float],
    plant_prior: Mapping[str, float],
    export_sig: AlExportSignal | None,
    low_conf_density: float,
) -> Tuple[float, float, float, float, float]:
    """Evaluate the 5 physical QC gates in [0, 1] for one thermal frame."""
    agl_m = float(manifest_meta.get(KEY_RECORDED_AGL_M, 31.0))
    rtk_flag = float(manifest_meta.get(KEY_RTK_FIX_FLAG, 50.0))
    px_per_cell = float(manifest_meta.get(KEY_PIXELS_PER_CELL, 5.66))

    if export_sig is not None:
        g_margin, g_conflict, g_aisle = _compute_export_qc_gates(export_sig)
    else:
        g_margin, g_conflict, g_aisle = _compute_prior_qc_gates(plant_prior, rtk_flag, low_conf_density)

    g_hard_agc = estimate_hard_agc_score(image_path, plant_code, agl_m)
    g_non_rtk_spot = 1.0 if (rtk_flag < 50.0 or px_per_cell < IEC_CELL_PIXELS_THRESHOLD) else 0.0
    return (
        round(g_margin, 4),
        round(g_conflict, 4),
        round(g_aisle, 4),
        round(g_hard_agc, 4),
        round(g_non_rtk_spot, 4),
    )


def score_unlabeled_pool(
    image_paths: Sequence[Path],
    predictions_by_stem: Mapping[str, Tuple[List[float], List[int]]],
    manifest_index: Mapping[str, Mapping[str, float]],
    plant_priors: Mapping[str, Mapping[str, float]],
    export_signals: Mapping[str, AlExportSignal],
    weights: QcUncertaintyWeights,
) -> List[SampleAlScore]:
    """Score every candidate image in a client's unlabeled pool with Hybrid QC-Driven AL."""
    scored: List[SampleAlScore] = []
    for img_p in image_paths:
        stem = img_p.stem
        plant_code = infer_plant_code(img_p.name)
        confs, cids = predictions_by_stem.get(stem, ([], []))
        m_meta = manifest_index.get(stem, {})
        p_prior = plant_priors.get(plant_code, {})
        exp_sig = export_signals.get(stem)

        low_conf_density = (
            float(sum(1 for c in confs if c < 0.45)) / float(len(confs))
            if confs
            else 0.5
        )
        g_margin, g_conflict, g_aisle, g_hard_agc, g_rtk_spot = _compute_five_qc_gates(
            img_p, plant_code, m_meta, p_prior, exp_sig, low_conf_density
        )
        qc_u = (
            weights.gate_hungarian_margin * g_margin
            + weights.gate_id_conflict * g_conflict
            + weights.gate_aisle_intrusion * g_aisle
            + weights.gate_hard_agc * g_hard_agc
            + weights.gate_non_rtk_or_spot_size * g_rtk_spot
        )
        has_hint = (g_hard_agc >= 0.5) or (g_aisle >= 0.8) or (exp_sig is not None)
        max_conf, u_conf, u_ent, model_u = compute_model_uncertainty(
            confs, cids, weights, has_physical_anomaly_hint=has_hint
        )
        hybrid = weights.model_weight * model_u + weights.qc_weight * qc_u

        scored.append(
            SampleAlScore(
                stem=stem,
                filename=img_p.name,
                plant_code=plant_code,
                num_preds=len(confs),
                max_conf=max_conf,
                model_conf_uncertainty=u_conf,
                model_entropy_uncertainty=u_ent,
                model_uncertainty=model_u,
                gate_hungarian_margin=g_margin,
                gate_id_conflict=g_conflict,
                gate_aisle_intrusion=g_aisle,
                gate_hard_agc=g_hard_agc,
                gate_non_rtk_or_spot_size=g_rtk_spot,
                qc_uncertainty=round(float(qc_u), 6),
                hybrid_score=round(float(hybrid), 6),
            )
        )
    scored.sort(key=lambda item: (-item.hybrid_score, item.stem))
    return scored


def select_round_samples(
    pool_scores: Sequence[SampleAlScore],
    already_selected: Set[str],
    round_quota: int,
    sampler: str,
    seed: int,
) -> List[str]:
    """Select up to round_quota new image stems from the remaining unlabeled pool."""
    remaining = [s for s in pool_scores if s.stem not in already_selected]
    if not remaining or round_quota <= 0:
        return []

    if sampler == SAMPLER_ALL:
        return [s.stem for s in remaining]

    quota = min(round_quota, len(remaining))
    if sampler == SAMPLER_QC_AL:
        return [s.stem for s in remaining[:quota]]

    if sampler == SAMPLER_RANDOM:
        rng = np.random.default_rng(seed)
        indices = rng.choice(len(remaining), size=quota, replace=False)
        return [remaining[int(i)].stem for i in sorted(indices)]

    raise ValueError(f"Unsupported AL sampler: {sampler}")


def compute_label_savings_pct(selected_count: int, total_pool_count: int) -> float:
    """Return percentage of O&M labeling budget saved relative to labeling 100% of the pool."""
    if total_pool_count <= 0:
        return 0.0
    return round((1.0 - float(selected_count) / float(total_pool_count)) * 100.0, 2)


def export_al_scores_csv(scores: Sequence[SampleAlScore], dst_csv: Path) -> Path:
    """Persist per-image QC-Driven AL scores for thesis audit and plotting."""
    dst_csv.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([asdict(s) for s in scores]).to_csv(dst_csv, index=False)
    return dst_csv
