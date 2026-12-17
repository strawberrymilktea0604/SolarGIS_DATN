import importlib.util
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = ROOT / "modules" / "module1_ortho_pipeline" / "scripts"
METRICS_DIR = (
    ROOT / "docs" / "report" / "module-1" / "task6_1_6_2_end_to_end_and_cross_audit" / "metrics"
)


def _load_script_module(module_name: str, filename: str):
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_iec_5x5_thermal_optics_physics():
    mod = _load_script_module("week6_optics", "13_week6_cross_altitude_sensor_audit.py")

    zh_31 = mod.compute_thermal_optics("DJI_ZH20T", 31.0)
    zh_35 = mod.compute_thermal_optics("DJI_ZH20T", 35.0)
    zh_42 = mod.compute_thermal_optics("DJI_ZH20T", 42.0)
    zh_87 = mod.compute_thermal_optics("DJI_ZH20T", 87.0)
    m2_20 = mod.compute_thermal_optics("DJI_M2EA", 20.0)
    m2_30 = mod.compute_thermal_optics("DJI_M2EA", 30.0)

    assert zh_31.passes_iec_5x5 is True
    assert zh_31.px_per_cell >= 5.5
    assert zh_35.passes_iec_5x5 is True
    assert zh_35.px_per_cell >= 5.0
    assert zh_42.passes_iec_5x5 is False
    assert zh_42.px_per_cell < 4.5
    assert zh_87.passes_iec_5x5 is False
    assert zh_87.px_per_cell < 2.5
    assert m2_20.passes_iec_5x5 is True
    assert m2_20.px_per_cell >= 5.5
    assert m2_30.passes_iec_5x5 is False
    assert m2_30.px_per_cell < 4.0


def test_failure_taxonomy_classification_rules():
    mod = _load_script_module("week6_fail", "14_week6_failure_cases_analysis.py")

    assert mod.classify_fn_case(True, 0.05, False) == "FN_SEAMLINE_SEVERE_DISTORTION"
    assert mod.classify_fn_case(True, 0.35, False) == "FN_SEAMLINE_LOW_IOU_DRIFT"
    assert mod.classify_fn_case(False, 0.0, True) == "FN_BOUNDARY_TRUNCATION"
    assert mod.classify_fn_case(False, 0.0, False) == "FN_INTERIOR_OCCLUSION_OR_CONTRAST"

    assert mod.classify_fp_case(0.05, True) == "FP_BOUNDARY_PARTIAL_BOX"
    assert mod.classify_fp_case(0.32, False) == "FP_LOCALIZATION_JITTER_NEAR_GT"
    assert mod.classify_fp_case(0.02, False) == "FP_BACKGROUND_STRUCTURAL_MIMICRY"


def test_week6_generated_metrics_and_m2_contract():
    alt_csv = METRICS_DIR / "week6_cross_altitude_iec_5x5_matrix.csv"
    sensor_csv = METRICS_DIR / "week6_cross_sensor_4plants_matrix.csv"
    fail_csv = METRICS_DIR / "week6_ai1_failure_taxonomy_breakdown.csv"
    m2_json = METRICS_DIR / "week6_e2e_4plants_m2_sla_summary.json"

    for p in (alt_csv, sensor_csv, fail_csv, m2_json):
        assert p.exists(), f"Thiếu tệp số liệu Tuần 6: {p}"

    df_sensor = pd.read_csv(sensor_csv)
    assert set(df_sensor["plant_code"].tolist()) == {"TN19", "TNDL", "TT12", "BIM2"}
    assert int(df_sensor["total_modules_v3"].sum()) == 145979

    df_fail = pd.read_csv(fail_csv)
    all_row = df_fail[df_fail["plant_code"] == "ALL_4PLANTS"].iloc[0]
    assert float(all_row["geometric_error_reduction_pct"]) >= 85.0

    m2_data = json.loads(m2_json.read_text(encoding="utf-8"))
    assert m2_data["matches_v3_contract_145979"] is True
    assert m2_data["postgis_verified_total_modules"] == 145979
    assert m2_data["postgis_verified_recovered_modules"] == 5955