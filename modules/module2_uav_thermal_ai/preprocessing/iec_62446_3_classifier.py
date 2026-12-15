"""
Module 2 - Preprocessing (Đầu việc 1.5):
Chuẩn hóa Phân hạng Bất thường Nhiệt CoA 1 / CoA 2 / CoA 3, quy đổi ΔT_norm
và kiểm chứng ngưỡng độ phân giải GSD nhiệt 5x5 px/cell theo chuẩn quốc tế
IEC TS 62446-3:2017 & DATA_CONTRACT.md (V6.1 - Mục 1.3 & 2.1).
"""

import math
from dataclasses import dataclass
from typing import Dict, Optional

# Bảng ánh xạ chuẩn 4 lớp lỗi nhiệt YOLO-OBB (DATA_CONTRACT.md Mục 1.3)
FAULT_CLASS_ID_TO_NAME: Dict[int, str] = {
    0: "SingleHotSpot",
    1: "MultiHotSpot",
    2: "Bypass",
    3: "ModuleOpenCircuit",
}

FAULT_CLASS_NAME_TO_ID: Dict[str, int] = {v: k for k, v in FAULT_CLASS_ID_TO_NAME.items()}

SEVERITY_RANK: Dict[str, int] = {
    "NORMAL": 0,
    "SingleHotSpot": 1,
    "MultiHotSpot": 2,
    "Bypass": 3,
    "ModuleOpenCircuit": 4,
}

# Cấu hình cảm biến nhiệt đa camera (DATA_CONTRACT.md Mục 2.1)
THERMAL_CAMERA_PROFILES: Dict[str, Dict[str, float]] = {
    "DJI_ZH20T": {
        "thermal_focal_mm": 13.5,
        "thermal_pitch_um": 12.0,
        "iec_cell_level_max_alt_m": 35.0,
    },
    "DJI_M2EA": {
        "thermal_focal_mm": 9.0,
        "thermal_pitch_um": 12.0,
        "iec_cell_level_max_alt_m": 23.4,
    },
}

# Kích thước tiêu chuẩn 1 tế bào quang điện (cell) 156 mm x 156 mm
STANDARD_PV_CELL_MM = 156.0
IEC_MIN_PIXELS_PER_CELL = 5.0
IEC_MIN_IRRADIANCE_WM2 = 600.0
IEC_REF_IRRADIANCE_WM2 = 1000.0
HOTSPOT_COA3_DELTA_T_THRESHOLD_C = 20.0


@dataclass(frozen=True)
class IECCoAResult:
    """Kết quả phân hạng chuẩn IEC TS 62446-3:2017 cho một tấm pin / phát hiện lỗi."""

    fault_class: str
    class_id: Optional[int]
    severity_rank: int
    iec_coa_class: int  # 1 = Normal, 2 = Thermal abnormality, 3 = Safety-relevant abnormality
    om_priority: Optional[str]  # None (CoA 1), 'LOW', 'MEDIUM', 'HIGH'
    temp_max_c: float
    temp_median_ref_c: float
    temp_delta_measured_c: float
    temp_delta_norm_1000wm2_c: float
    irradiance_wm2: float
    low_irradiance_warning: bool


@dataclass(frozen=True)
class ThermalGSDAudit:
    """Kết quả kiểm chứng ngưỡng GSD nhiệt 5x5 px/cell (Phụ lục A.1 IEC TS 62446-3)."""

    uav_camera_model: str
    recorded_agl_m: float
    gsd_thermal_cm_px: float
    pixels_per_cell: float
    passes_iec_5x5_cell_level: bool
    assessment_level: str  # "CELL_LEVEL_COMPLIANT" | "MODULE_SUBSTRING_ONLY_SPOT_SIZE_EFFECT"


def compute_delta_t_normalized(
    temp_delta_measured_c: float,
    irradiance_wm2: float,
    exponent_x: float = 1.0,
) -> float:
    """
    Quy đổi chênh lệch nhiệt độ về bức xạ chuẩn G_ref = 1000 W/m² theo IEC TS 62446-3:
      ΔT_norm = ΔT_measured * (1000.0 / G_POA)^x   (với x = 1.0)
    """
    if not math.isfinite(temp_delta_measured_c):
        raise ValueError(f"Chênh lệch nhiệt độ ΔT_measured không hợp lệ (NaN/Inf): {temp_delta_measured_c}")
    if not math.isfinite(irradiance_wm2) or irradiance_wm2 <= 0.0:
        raise ValueError(f"Cường độ bức xạ G_POA phải hữu hạn và > 0 W/m², nhận được: {irradiance_wm2}")
    if not math.isfinite(exponent_x):
        raise ValueError(f"Hệ số mũ exponent_x không hợp lệ (NaN/Inf): {exponent_x}")
    delta_norm = float(temp_delta_measured_c * ((IEC_REF_IRRADIANCE_WM2 / irradiance_wm2) ** exponent_x))
    if not math.isfinite(delta_norm):
        raise ValueError(f"Kết quả quy đổi ΔT_norm không hữu hạn (NaN/Inf): {delta_norm}")
    return delta_norm


def classify_iec_coa(
    fault_class: Optional[str],
    temp_max_c: float,
    temp_median_ref_c: float,
    irradiance_wm2: float = 850.0,
) -> IECCoAResult:
    """
    Phân hạng chuẩn IEC TS 62446-3:2017 & DATA_CONTRACT.md Mục 1.3:
      - Không có hộp lỗi (`None` hoặc `'NORMAL'`) -> CoA 1 (Normal), om_priority=None
      - `SingleHotSpot` (class 0):
          + ΔT_measured > 20.0°C -> CoA 3, HIGH
          + 10.0°C < ΔT_measured <= 20.0°C -> CoA 2, MEDIUM
          + ΔT_measured <= 10.0°C -> CoA 2, LOW
      - `MultiHotSpot` (class 1):
          + ΔT_measured > 20.0°C -> CoA 3, HIGH
          + ΔT_measured <= 20.0°C -> CoA 2, MEDIUM
      - `Bypass` (class 2): luôn CoA 3, HIGH
      - `ModuleOpenCircuit` (class 3): luôn CoA 3, HIGH
    """
    if not math.isfinite(temp_max_c):
        raise ValueError(f"Nhiệt độ cực đại temp_max_c không hợp lệ (NaN/Inf): {temp_max_c}")
    if not math.isfinite(temp_median_ref_c):
        raise ValueError(f"Nhiệt độ tham chiếu temp_median_ref_c không hợp lệ (NaN/Inf): {temp_median_ref_c}")
    if not math.isfinite(irradiance_wm2) or irradiance_wm2 <= 0.0:
        raise ValueError(f"Cường độ bức xạ irradiance_wm2 phải hữu hạn và > 0 W/m², nhận được: {irradiance_wm2}")

    delta_measured = float(temp_max_c - temp_median_ref_c)
    if not math.isfinite(delta_measured):
        raise ValueError(f"Chênh lệch nhiệt độ ΔT_measured không hữu hạn (NaN/Inf): {delta_measured}")
    delta_norm = compute_delta_t_normalized(delta_measured, irradiance_wm2)
    low_irr_warn = bool(irradiance_wm2 < IEC_MIN_IRRADIANCE_WM2)

    if fault_class is None or fault_class == "NORMAL":
        return IECCoAResult(
            fault_class="NORMAL",
            class_id=None,
            severity_rank=SEVERITY_RANK["NORMAL"],
            iec_coa_class=1,
            om_priority=None,
            temp_max_c=round(float(temp_max_c), 2),
            temp_median_ref_c=round(float(temp_median_ref_c), 2),
            temp_delta_measured_c=round(delta_measured, 2),
            temp_delta_norm_1000wm2_c=round(delta_norm, 2),
            irradiance_wm2=float(irradiance_wm2),
            low_irradiance_warning=low_irr_warn,
        )

    if fault_class not in FAULT_CLASS_NAME_TO_ID:
        raise ValueError(
            f"Tên lớp lỗi nhiệt không hợp lệ: '{fault_class}'. "
            f"Chỉ chấp nhận: {list(FAULT_CLASS_NAME_TO_ID.keys())} hoặc 'NORMAL'."
        )

    cls_id = FAULT_CLASS_NAME_TO_ID[fault_class]
    sev_rank = SEVERITY_RANK[fault_class]

    if (
        fault_class in ("Bypass", "ModuleOpenCircuit")
        or delta_measured > HOTSPOT_COA3_DELTA_T_THRESHOLD_C
    ):
        coa = 3
        priority = "HIGH"
    elif fault_class == "SingleHotSpot" and delta_measured <= 10.0:
        coa = 2
        priority = "LOW"
    else:
        coa = 2
        priority = "MEDIUM"

    return IECCoAResult(
        fault_class=fault_class,
        class_id=cls_id,
        severity_rank=sev_rank,
        iec_coa_class=coa,
        om_priority=priority,
        temp_max_c=round(float(temp_max_c), 2),
        temp_median_ref_c=round(float(temp_median_ref_c), 2),
        temp_delta_measured_c=round(delta_measured, 2),
        temp_delta_norm_1000wm2_c=round(delta_norm, 2),
        irradiance_wm2=float(irradiance_wm2),
        low_irradiance_warning=low_irr_warn,
    )


def evaluate_thermal_gsd(
    uav_camera_model: str,
    recorded_agl_m: float,
    cell_size_mm: float = STANDARD_PV_CELL_MM,
) -> ThermalGSDAudit:
    """
    Tính độ phân giải mặt đất ảnh nhiệt (GSD_thermal, cm/px) và số pixel trên 1 cell pin
    (156 mm) để kiểm chứng ngưỡng tối thiểu 5x5 px/cell theo Phụ lục A.1 IEC TS 62446-3:
      GSD_thermal (m/px) = AGL (m) * (pitch_um * 1e-6) / (focal_mm * 1e-3)
      GSD_thermal (cm/px) = AGL (m) * pitch_um / (focal_mm * 10.0)
      pixels_per_cell = (cell_size_mm / 10.0) / GSD_thermal_cm_px
    """
    if not math.isfinite(recorded_agl_m) or recorded_agl_m <= 0.0:
        raise ValueError(f"Độ cao bay recorded_agl_m phải hữu hạn và > 0, nhận được: {recorded_agl_m}")
    if not math.isfinite(cell_size_mm) or cell_size_mm <= 0.0:
        raise ValueError(f"Kích thước tế bào pin cell_size_mm phải hữu hạn và > 0, nhận được: {cell_size_mm}")

    profile = THERMAL_CAMERA_PROFILES.get(uav_camera_model, THERMAL_CAMERA_PROFILES["DJI_ZH20T"])
    focal_mm = profile["thermal_focal_mm"]
    pitch_um = profile["thermal_pitch_um"]

    gsd_cm_px = (recorded_agl_m * pitch_um) / (focal_mm * 10.0)
    px_per_cell = (cell_size_mm / 10.0) / gsd_cm_px if gsd_cm_px > 0 else 0.0
    passes = bool(px_per_cell >= IEC_MIN_PIXELS_PER_CELL)
    level = (
        "CELL_LEVEL_COMPLIANT"
        if passes
        else "MODULE_SUBSTRING_ONLY_SPOT_SIZE_EFFECT"
    )

    return ThermalGSDAudit(
        uav_camera_model=uav_camera_model,
        recorded_agl_m=round(float(recorded_agl_m), 2),
        gsd_thermal_cm_px=round(float(gsd_cm_px), 3),
        pixels_per_cell=round(float(px_per_cell), 2),
        passes_iec_5x5_cell_level=passes,
        assessment_level=level,
    )
