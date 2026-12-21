import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
REPORT_DIR = REPO_ROOT / "docs" / "report" / "module-1" / "task7_0b_non_iid_and_visual_overlay"
SCRIPT_19 = REPO_ROOT / "modules" / "module1_ortho_pipeline" / "scripts" / "19_week7_warped_uav_over_ortho_z21.py"


def test_non_iid_4plants_profile_integrity():
    csv_path = REPORT_DIR / "metrics" / "non_iid_4plants_profile.csv"
    json_path = REPORT_DIR / "metrics" / "non_iid_and_tt12_summary.json"
    assert csv_path.exists()
    assert json_path.exists()

    df = pd.read_csv(csv_path)
    assert set(df["plant_code"]) == {"TN19", "BIM2", "TNDL", "TT12"}
    assert int(df["total_modules_v3"].sum()) == 145979
    assert int(df["pca_recovered_modules"].sum()) == 5955

    summary = json.loads(json_path.read_text(encoding="utf-8"))
    tt12 = summary["tt12_independent_visual_audit"]
    assert tt12["pca_v3_real_panels"] == 79
    assert tt12["pca_v3_total_sampled"] == 80
    assert tt12["pca_v3_visual_precision_pct"] == 98.75
    assert tt12["onnx_only_visual_precision_pct"] == 80.0


def test_visual_overlay_cases_and_checkerboard_helper():
    csv_path = REPORT_DIR / "metrics" / "visual_overlay_cases_summary.csv"
    assert csv_path.exists()

    df = pd.read_csv(csv_path)
    assert len(df) >= 6
    assert {"TN19", "BIM2", "TNDL"}.issubset(set(df["plant_code"]))
    assert (df["ecc_cc"] > 0.15).all()
    assert (REPORT_DIR / "figures" / "fig2_warped_uav_over_ortho_z21_gallery.png").exists()

    # Kiểm thử trực tiếp hàm build_checkerboard của script 19
    spec = importlib.util.spec_from_file_location("s19_test", SCRIPT_19)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    a = np.full((128, 128, 3), 200, dtype=np.uint8)
    b = np.full((128, 128, 3), 50, dtype=np.uint8)
    chk = mod.build_checkerboard(a, b, block_px=64)
    assert chk.shape == (128, 128, 3)
    assert int(chk[10, 10, 0]) == 200
    assert int(chk[10, 80, 0]) == 50
    assert int(chk[80, 80, 0]) == 200