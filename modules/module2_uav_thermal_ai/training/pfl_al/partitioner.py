"""Cross-Silo 4-Client Non-IID Dataset Partitioner for AI 2B (TN19, BIM2, TNDL, TT12)."""

from __future__ import annotations

from dataclasses import asdict
import json
import shutil
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Set, Tuple
import zipfile

import pandas as pd

from .config import (
    CLASS_NAMES,
    DEFAULT_PLANTS,
    DIR_IMAGES,
    DIR_LABELS,
    PLANT_PREFIX_MAP,
    UTF8_ENCODING,
    YAML_NAMES_KEY,
    ClientPartitionStats,
)

SPLIT_TRAIN = "train"
SPLIT_VALID = "valid"
SPLIT_TEST = "test"
SPLIT_STRICT_TEST = "strict_test"
DIR_GLOBAL_EVAL = "global_eval"
DIR_CLIENTS = "clients"
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")


def infer_plant_code(filename: str) -> str:
    """Resolve standardized plant code (TN19/BIM2/TNDL/TT12) from a thermal image filename."""
    prefix = filename.split("__", maxsplit=1)[0]
    if prefix in PLANT_PREFIX_MAP:
        return PLANT_PREFIX_MAP[prefix]
    upper = filename.upper()
    for code in DEFAULT_PLANTS:
        if upper.startswith(code):
            return code
    return "UNKNOWN"


def _list_image_files(img_dir: Path) -> List[Path]:
    if not img_dir.exists():
        return []
    return sorted(
        p for p in img_dir.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def _count_label_classes(lbl_path: Path) -> Dict[int, int]:
    counts: Dict[int, int] = {cid: 0 for cid in CLASS_NAMES}
    if not lbl_path.exists():
        return counts
    for line in lbl_path.read_text(encoding=UTF8_ENCODING).splitlines():
        parts = line.strip().split()
        if len(parts) >= 5:
            cid = int(parts[0])
            if cid in counts:
                counts[cid] += 1
    return counts


def _copy_image_and_label(
    src_img: Path,
    src_lbl_dir: Path,
    dst_split_dir: Path,
) -> None:
    dst_img_dir = dst_split_dir / DIR_IMAGES
    dst_lbl_dir = dst_split_dir / DIR_LABELS
    dst_img_dir.mkdir(parents=True, exist_ok=True)
    dst_lbl_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(src_img, dst_img_dir / src_img.name)
    src_lbl = src_lbl_dir / f"{src_img.stem}.txt"
    dst_lbl = dst_lbl_dir / f"{src_img.stem}.txt"
    if src_lbl.exists():
        shutil.copy2(src_lbl, dst_lbl)
    else:
        dst_lbl.write_text("", encoding=UTF8_ENCODING)


def write_yolo_data_yaml(
    yaml_path: Path,
    train_images_dir: Path,
    val_images_dir: Path,
    test_images_dir: Path | None = None,
) -> Path:
    """Write a standard Ultralytics OBB dataset YAML file."""
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"train: {train_images_dir.resolve().as_posix()}",
        f"val: {val_images_dir.resolve().as_posix()}",
    ]
    if test_images_dir is not None:
        lines.append(f"test: {test_images_dir.resolve().as_posix()}")
    lines.append(YAML_NAMES_KEY)
    lines.extend(f"  {cid}: {cname}" for cid, cname in CLASS_NAMES.items())
    yaml_path.write_text("\n".join(lines) + "\n", encoding=UTF8_ENCODING)
    return yaml_path


def _load_manifest_by_plant(manifest_csv: Path) -> Dict[str, pd.DataFrame]:
    if not manifest_csv.exists():
        return {}
    df = pd.read_csv(manifest_csv)
    return {
        str(plant): grp.copy()
        for plant, grp in df.groupby("plant_code")
    }


def _collect_subset_test_stems(subset30_test_dir: Path) -> Set[str]:
    img_dir = subset30_test_dir / DIR_IMAGES
    return {p.stem for p in _list_image_files(img_dir)}


def _compute_plant_stats(
    plant_code: str,
    plant_root: Path,
    manifest_df: pd.DataFrame | None,
) -> ClientPartitionStats:
    train_imgs = _list_image_files(plant_root / SPLIT_TRAIN / DIR_IMAGES)
    valid_imgs = _list_image_files(plant_root / SPLIT_VALID / DIR_IMAGES)
    test_imgs = _list_image_files(plant_root / SPLIT_TEST / DIR_IMAGES)
    strict_imgs = _list_image_files(plant_root / SPLIT_STRICT_TEST / DIR_IMAGES)

    class_counts: Dict[int, int] = {cid: 0 for cid in CLASS_NAMES}
    for img_p in train_imgs:
        lbl_p = plant_root / SPLIT_TRAIN / DIR_LABELS / f"{img_p.stem}.txt"
        for cid, cnt in _count_label_classes(lbl_p).items():
            class_counts[cid] += cnt

    camera_model = "UNKNOWN"
    mean_agl = 0.0
    rtk_rate = 0.0
    mean_px_cell = 0.0
    iec_pass_rate = 0.0
    if manifest_df is not None and not manifest_df.empty:
        non_buf = manifest_df[manifest_df["split_15m"] != "buffer_15m_dropped"]
        ref_df = non_buf if not non_buf.empty else manifest_df
        camera_model = str(ref_df["uav_camera_model"].iloc[0])
        mean_agl = float(ref_df["recorded_agl_m"].mean())
        rtk_rate = float((ref_df["rtk_fix_flag"] == 50).mean())
        mean_px_cell = float(ref_df["pixels_per_cell"].mean())
        iec_pass_rate = float(ref_df["passes_iec_5x5_cell_level"].astype(bool).mean())

    return ClientPartitionStats(
        plant_code=plant_code,
        camera_model=camera_model,
        mean_agl_m=round(mean_agl, 2),
        rtk_fix_rate=round(rtk_rate, 4),
        mean_px_per_cell=round(mean_px_cell, 2),
        iec_5x5_pass_rate=round(iec_pass_rate, 4),
        train_pool_images=len(train_imgs),
        valid_images=len(valid_imgs),
        test_images=len(test_imgs),
        strict_test_images=len(strict_imgs),
        train_boxes_total=sum(class_counts.values()),
        class_counts=class_counts,
    )


def _prepare_global_eval_splits(
    thermal_split_dir: Path,
    subset_test_stems: Set[str],
    output_dir: Path,
) -> Tuple[Path, Path]:
    """Create shared Full Test (476 imgs) and Strict Untouched Test (329 imgs) mirrors."""
    global_eval_dir = output_dir / DIR_GLOBAL_EVAL
    full_test_dst = global_eval_dir / "full_test"
    strict_test_dst = global_eval_dir / "strict_untouched_test"

    src_test_imgs = _list_image_files(thermal_split_dir / SPLIT_TEST / DIR_IMAGES)
    src_test_lbls = thermal_split_dir / SPLIT_TEST / DIR_LABELS

    for img_p in src_test_imgs:
        _copy_image_and_label(img_p, src_test_lbls, full_test_dst)
        if img_p.stem not in subset_test_stems:
            _copy_image_and_label(img_p, src_test_lbls, strict_test_dst)

    write_yolo_data_yaml(
        global_eval_dir / "full_test.yaml",
        full_test_dst / DIR_IMAGES,
        full_test_dst / DIR_IMAGES,
        full_test_dst / DIR_IMAGES,
    )
    write_yolo_data_yaml(
        global_eval_dir / "strict_untouched_test.yaml",
        strict_test_dst / DIR_IMAGES,
        strict_test_dst / DIR_IMAGES,
        strict_test_dst / DIR_IMAGES,
    )
    return full_test_dst, strict_test_dst


def prepare_cross_silo_partitions(
    thermal_split_dir: Path,
    subset30_test_dir: Path,
    output_dir: Path,
    plants: Sequence[str] = DEFAULT_PLANTS,
) -> Dict[str, ClientPartitionStats]:
    """Partition DatasetThermal_15m_split into 4 isolated Non-IID plant silos.

    Guarantees 0% overlap between train pools and Valid / Test / Strict Untouched Test.
    """
    clients_dir = output_dir / DIR_CLIENTS
    if clients_dir.exists():
        shutil.rmtree(clients_dir)

    subset_test_stems = _collect_subset_test_stems(subset30_test_dir)
    manifest_by_plant = _load_manifest_by_plant(thermal_split_dir / "thermal_split_manifest_15m.csv")

    for split_name in (SPLIT_TRAIN, SPLIT_VALID, SPLIT_TEST):
        src_img_dir = thermal_split_dir / split_name / DIR_IMAGES
        src_lbl_dir = thermal_split_dir / split_name / DIR_LABELS
        for img_p in _list_image_files(src_img_dir):
            plant_code = infer_plant_code(img_p.name)
            if plant_code not in plants:
                continue
            dst_split = clients_dir / plant_code / split_name
            _copy_image_and_label(img_p, src_lbl_dir, dst_split)
            if split_name == SPLIT_TEST and img_p.stem not in subset_test_stems:
                _copy_image_and_label(img_p, src_lbl_dir, clients_dir / plant_code / SPLIT_STRICT_TEST)

    _prepare_global_eval_splits(thermal_split_dir, subset_test_stems, output_dir)

    stats: Dict[str, ClientPartitionStats] = {}
    rows: List[Dict[str, object]] = []
    for plant_code in plants:
        plant_root = clients_dir / plant_code
        write_yolo_data_yaml(
            plant_root / "test_eval.yaml",
            plant_root / SPLIT_TEST / DIR_IMAGES,
            plant_root / SPLIT_TEST / DIR_IMAGES,
            plant_root / SPLIT_TEST / DIR_IMAGES,
        )
        write_yolo_data_yaml(
            plant_root / "valid_eval.yaml",
            plant_root / SPLIT_VALID / DIR_IMAGES,
            plant_root / SPLIT_VALID / DIR_IMAGES,
            plant_root / SPLIT_VALID / DIR_IMAGES,
        )
        p_stats = _compute_plant_stats(plant_code, plant_root, manifest_by_plant.get(plant_code))
        stats[plant_code] = p_stats
        row = asdict(p_stats)
        row["c0_SingleHotSpot"] = p_stats.class_counts[0]
        row["c1_MultiHotSpot"] = p_stats.class_counts[1]
        row["c2_Bypass"] = p_stats.class_counts[2]
        row["c3_ModuleOpenCircuit"] = p_stats.class_counts[3]
        row.pop("class_counts", None)
        rows.append(row)

    output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(output_dir / "client_non_iid_manifest.csv", index=False)
    summary_payload = {
        "plants": list(plants),
        "total_train_pool_images": sum(s.train_pool_images for s in stats.values()),
        "total_valid_images": sum(s.valid_images for s in stats.values()),
        "total_test_images": sum(s.test_images for s in stats.values()),
        "total_strict_test_images": sum(s.strict_test_images for s in stats.values()),
        "quantity_imbalance_ratio_max_min": round(
            max(s.train_pool_images for s in stats.values())
            / max(min(s.train_pool_images for s in stats.values()), 1),
            2,
        ),
        "per_client": {k: asdict(v) for k, v in stats.items()},
    }
    (output_dir / "non_iid_summary.json").write_text(
        json.dumps(summary_payload, indent=2, ensure_ascii=False),
        encoding=UTF8_ENCODING,
    )
    return stats


def verify_zero_leakage(output_dir: Path, plants: Sequence[str] = DEFAULT_PLANTS) -> Dict[str, int]:
    """Assert strictly zero filename stem overlap between train pools and Valid/Test/Strict Test."""
    overlaps: Dict[str, int] = {}
    for plant_code in plants:
        plant_root = output_dir / DIR_CLIENTS / plant_code
        train_stems = {p.stem for p in _list_image_files(plant_root / SPLIT_TRAIN / DIR_IMAGES)}
        valid_stems = {p.stem for p in _list_image_files(plant_root / SPLIT_VALID / DIR_IMAGES)}
        test_stems = {p.stem for p in _list_image_files(plant_root / SPLIT_TEST / DIR_IMAGES)}
        strict_stems = {p.stem for p in _list_image_files(plant_root / SPLIT_STRICT_TEST / DIR_IMAGES)}
        overlap = len(train_stems & (valid_stems | test_stems | strict_stems))
        overlaps[plant_code] = overlap
        if overlap > 0:
            raise AssertionError(f"Data leakage detected for {plant_code}: {overlap} overlapping stems")
    return overlaps


def refresh_eval_yamls(
    work_dir: Path,
    plants: Sequence[str] = DEFAULT_PLANTS,
) -> None:
    """Rewrite all client and global eval YAML paths to match the current OS/work_dir.

    Ensures a Colab bundle zipped on Windows runs seamlessly after unzipping on Linux Colab.
    """
    global_eval_dir = work_dir / DIR_GLOBAL_EVAL
    for split_key, yaml_name in (
        ("full_test", "full_test.yaml"),
        ("strict_untouched_test", "strict_untouched_test.yaml"),
    ):
        img_dir = global_eval_dir / split_key / DIR_IMAGES
        if img_dir.exists():
            write_yolo_data_yaml(global_eval_dir / yaml_name, img_dir, img_dir, img_dir)

    for plant_code in plants:
        plant_root = work_dir / DIR_CLIENTS / plant_code
        for split_key, yaml_name in (
            (SPLIT_TEST, "test_eval.yaml"),
            (SPLIT_VALID, "valid_eval.yaml"),
        ):
            img_dir = plant_root / split_key / DIR_IMAGES
            if img_dir.exists():
                write_yolo_data_yaml(plant_root / yaml_name, img_dir, img_dir, img_dir)


DEFAULT_RAW_UAV_PAIR_MB = 11.19


def estimate_raw_dataset_size_mb(
    thermal_split_dir: Path,
    raw_uav_root: Path | None = None,
    fallback_work_dir: Path | None = None,
) -> float:
    """Measure raw UAV survey pair size (MB) for all training pairs across the 4 plants.

    Uses actual on-disk _W.JPG + 16-bit R-JPEG _T.JPG average pair size from Dataset gốc
    when available, falling back to the measured 11.19 MB/pair Ninh Thuận survey average.
    """
    train_imgs = _list_image_files(thermal_split_dir / SPLIT_TRAIN / DIR_IMAGES)
    n_pairs = len(train_imgs)
    if n_pairs == 0 and fallback_work_dir is not None:
        clients_dir = fallback_work_dir / DIR_CLIENTS
        if clients_dir.exists():
            n_pairs = sum(
                len(_list_image_files(clients_dir / p / SPLIT_TRAIN / DIR_IMAGES))
                for p in DEFAULT_PLANTS
            )
    if n_pairs == 0:
        return 0.0

    avg_pair_mb = DEFAULT_RAW_UAV_PAIR_MB
    if raw_uav_root is not None and raw_uav_root.exists():
        w_sample = list(raw_uav_root.rglob("*_W.JPG"))[:200]
        t_sample = list(raw_uav_root.rglob("*_T.JPG"))[:200]
        if w_sample and t_sample:
            avg_w = sum(p.stat().st_size for p in w_sample) / float(len(w_sample)) / 1_000_000.0
            avg_t = sum(p.stat().st_size for p in t_sample) / float(len(t_sample)) / 1_000_000.0
            avg_pair_mb = avg_w + avg_t
    return round(avg_pair_mb * float(n_pairs), 2)


def build_colab_bundle_zip(
    partition_dir: Path,
    manifest_csv: Path,
    e2e_summary_csv: Path,
    zip_output_path: Path,
) -> Path:
    """Package the 4-client Non-IID partition + metadata CSVs into a single zip for Google Colab GPU."""
    zip_output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(partition_dir.rglob("*")):
            if file_path.is_file() and file_path.suffix != ".zip":
                rel = file_path.relative_to(partition_dir)
                zf.write(file_path, arcname=rel.as_posix())
        if manifest_csv.exists():
            zf.write(manifest_csv, arcname="metadata/thermal_split_manifest_15m.csv")
        if e2e_summary_csv.exists():
            zf.write(e2e_summary_csv, arcname="metadata/task6_1_e2e_4plants_summary.csv")
    return zip_output_path
