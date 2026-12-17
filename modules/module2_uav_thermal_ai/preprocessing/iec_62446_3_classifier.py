"""
Module 2 - Preprocessing (Đầu việc 1.5):
Chuẩn hóa Sàng lọc Phân hạng Bất thường Nhiệt sơ bộ CoA 1 / CoA 2 / CoA 3
(Preliminary CoA Screening), quy đổi ΔT_norm theo Điều 7.4 (số mũ x phân theo hình thái)
và kiểm chứng ngưỡng độ phân giải GSD nhiệt 5x5 px/cell (<= 3.12 cm/px) theo chuẩn
quốc tế IEC TS 62446-3:2017 & DATA_CONTRACT.md (V6.3 - Mục 1.3 & 2.1).
"""

import math
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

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

# Hệ số mũ quy đổi bức xạ x theo Điều 7.4 IEC TS 62446-3:2017:
# - Điểm nóng cục bộ trên 1 cell (SingleHotSpot): x ∈ [1.5, 1.8] (mặc định 1.5)
# - Bất thường diện rộng (MultiHotSpot, Bypass, ModuleOpenCircuit) / chuẩn tuyến tính: x = 1.0
IEC_LOCAL_HOTSPOT_EXPONENT_X = 1.5
IEC_WIDE_AREA_EXPONENT_X = 1.0
IEC_DEFECT_EXPONENT_X: Dict[str, float] = {
    "NORMAL": IEC_WIDE_AREA_EXPONENT_X,
    "SingleHotSpot": IEC_LOCAL_HOTSPOT_EXPONENT_X,
    "MultiHotSpot": IEC_WIDE_AREA_EXPONENT_X,
    "Bypass": IEC_WIDE_AREA_EXPONENT_X,
    "ModuleOpenCircuit": IEC_WIDE_AREA_EXPONENT_X,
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
# Ngưỡng 5x5 px/cell tương đương GSD_thermal <= 15.6 / 5 = 3.12 cm/px
STANDARD_PV_CELL_MM = 156.0
IEC_MIN_PIXELS_PER_CELL = 5.0
IEC_MIN_IRRADIANCE_WM2 = 600.0
IEC_REF_IRRADIANCE_WM2 = 1000.0
IEC_MIN_ANOMALY_DELTA_T_C = 2.0
HOTSPOT_COA2_MEDIUM_DELTA_T_C = 10.0
HOTSPOT_COA3_DELTA_T_THRESHOLD_C = 20.0

PRELIMINARY_COA_SCREENING_NOTE = (
    "Sàng lọc phân hạng CoA sơ bộ tự động (Preliminary CoA Screening — IEC TS 62446-3) — cần kỹ sư xác nhận"
)
ASSESSMENT_LEVEL_CELL = "CELL_LEVEL_COMPLIANT"
ASSESSMENT_LEVEL_SCREENING = "MODULE_SUBSTRING_ONLY_SPOT_SIZE_EFFECT"
INSPECTION_TIER_CELL = "CELL_LEVEL"
INSPECTION_TIER_SCREENING = "SCREENING_LEVEL"


def _validate_finite(value: float, label: str, *, strictly_positive: bool = False) -> float:
    """Kiểm tra tham số số thực hữu hạn (chặn NaN/Inf) và tùy chọn > 0."""
    if not math.isfinite(value):
        raise ValueError(f"{label} không hợp lệ (NaN/Inf): {value}")
    if strictly_positive and value <= 0.0:
        raise ValueError(f"{label} phải hữu hạn và > 0, nhận được: {value}")
    return float(value)


def get_iec_irradiance_exponent(fault_class: Optional[str]) -> float:
    """Trả về hệ số mũ x chuẩn Điều 7.4 IEC TS 62446-3:2017 theo hình thái khuyết tật."""
    if fault_class is None:
        return IEC_WIDE_AREA_EXPONENT_X
    return IEC_DEFECT_EXPONENT_X.get(fault_class, IEC_WIDE_AREA_EXPONENT_X)


@dataclass(frozen=True)
class IECCoAResult:
    """Kết quả sàng lọc phân hạng sơ bộ chuẩn IEC TS 62446-3:2017 cho một tấm pin / phát hiện lỗi."""

    fault_class: str
    class_id: Optional[int]
    severity_rank: int
    iec_coa_class: int  # 1 = Normal, 2 = Preliminary CoA 2, 3 = Preliminary CoA 3 (cần kỹ sư xác nhận)
    om_priority: Optional[str]  # None (CoA 1), 'LOW', 'MEDIUM', 'HIGH'
    temp_max_c: float
    temp_median_ref_c: float
    temp_delta_measured_c: float
    temp_delta_norm_1000wm2_c: float
    irradiance_wm2: float
    low_irradiance_warning: bool
    irradiance_exponent_x: float = IEC_WIDE_AREA_EXPONENT_X
    low_delta_t_warning: bool = False
    preliminary_screening_note: str = PRELIMINARY_COA_SCREENING_NOTE


@dataclass(frozen=True)
class ThermalGSDAudit:
    """Kết quả kiểm chứng ngưỡng GSD nhiệt 5x5 px/cell (<= 3.12 cm/px, Phụ lục A.1 IEC TS 62446-3)."""

    uav_camera_model: str
    recorded_agl_m: float
    gsd_thermal_cm_px: float
    pixels_per_cell: float
    passes_iec_5x5_cell_level: bool
    assessment_level: str  # "CELL_LEVEL_COMPLIANT" | "MODULE_SUBSTRING_ONLY_SPOT_SIZE_EFFECT"
    inspection_tier: str = INSPECTION_TIER_CELL  # "CELL_LEVEL" (>= 5x5) | "SCREENING_LEVEL" (< 5x5)


def compute_delta_t_normalized(
    temp_delta_measured_c: float,
    irradiance_wm2: float,
    exponent_x: float = IEC_WIDE_AREA_EXPONENT_X,
) -> float:
    """
    Quy đổi chênh lệch nhiệt độ về bức xạ chuẩn G_ref = 1000 W/m² theo Điều 7.4 IEC TS 62446-3:
      ΔT_norm = ΔT_measured * (1000.0 / G_POA)^x
    với x = 1.5 (thuộc [1.5, 1.8]) cho điểm nóng cục bộ (SingleHotSpot) và x = 1.0 cho bất thường diện rộng.
    """
    delta_val = _validate_finite(temp_delta_measured_c, "Chênh lệch nhiệt độ ΔT_measured")
    irr_val = _validate_finite(irradiance_wm2, "Cường độ bức xạ G_POA (W/m²)", strictly_positive=True)
    exp_val = _validate_finite(exponent_x, "Hệ số mũ exponent_x")
    delta_norm = float(delta_val * ((IEC_REF_IRRADIANCE_WM2 / irr_val) ** exp_val))
    return _validate_finite(delta_norm, "Kết quả quy đổi ΔT_norm")


def _resolve_preliminary_coa_and_priority(
    fault_class: str,
    delta_measured: float,
) -> Tuple[int, str]:
    """Xác định phân hạng CoA sơ bộ (2/3) và mức ưu tiên O&M cho các lớp khuyết tật hợp lệ."""
    if (
        fault_class in ("Bypass", "ModuleOpenCircuit")
        or delta_measured > HOTSPOT_COA3_DELTA_T_THRESHOLD_C
    ):
        return 3, "HIGH"
    if fault_class == "SingleHotSpot" and delta_measured <= HOTSPOT_COA2_MEDIUM_DELTA_T_C:
        return 2, "LOW"
    return 2, "MEDIUM"


def classify_iec_coa(
    fault_class: Optional[str],
    temp_max_c: float,
    temp_median_ref_c: float,
    irradiance_wm2: float = 850.0,
    exponent_x: Optional[float] = None,
) -> IECCoAResult:
    """
    Sàng lọc phân hạng sơ bộ (Preliminary CoA Screening) chuẩn IEC TS 62446-3:2017:
      - Không có hộp lỗi (`None` hoặc `'NORMAL'`) -> CoA 1 (Normal), om_priority=None
      - `SingleHotSpot` (class 0, x=1.5 theo Điều 7.4):
          + ΔT_measured > 20.0°C -> CoA 3, HIGH
          + 10.0°C < ΔT_measured <= 20.0°C -> CoA 2, MEDIUM
          + ΔT_measured <= 10.0°C -> CoA 2, LOW
      - `MultiHotSpot` (class 1, x=1.0):
          + ΔT_measured > 20.0°C -> CoA 3, HIGH
          + ΔT_measured <= 20.0°C -> CoA 2, MEDIUM
      - `Bypass` (class 2, x=1.0): luôn CoA 3, HIGH
      - `ModuleOpenCircuit` (class 3, x=1.0): luôn CoA 3, HIGH
      - Ngưỡng sàn nhiễu nhiệt: nếu có nhãn lỗi nhưng ΔT_measured < 2.0°C -> gắn cờ `low_delta_t_warning=True`
        để chuyển sang hàng đợi hậu kiểm `PENDING_QC` (tránh báo động giả).
    """
    t_max = _validate_finite(temp_max_c, "Nhiệt độ cực đại temp_max_c")
    t_ref = _validate_finite(temp_median_ref_c, "Nhiệt độ tham chiếu temp_median_ref_c")
    irr_val = _validate_finite(irradiance_wm2, "Cường độ bức xạ irradiance_wm2 (W/m²)", strictly_positive=True)

    delta_measured = _validate_finite(t_max - t_ref, "Chênh lệch nhiệt độ ΔT_measured")
    is_normal = fault_class is None or fault_class == "NORMAL"
    if not is_normal and fault_class not in FAULT_CLASS_NAME_TO_ID:
        raise ValueError(
            f"Tên lớp lỗi nhiệt không hợp lệ: '{fault_class}'. "
            f"Chỉ chấp nhận: {list(FAULT_CLASS_NAME_TO_ID.keys())} hoặc 'NORMAL'."
        )

    resolved_class = "NORMAL" if is_normal else str(fault_class)
    resolved_exponent = (
        _validate_finite(exponent_x, "Hệ số mũ exponent_x")
        if exponent_x is not None
        else get_iec_irradiance_exponent(resolved_class)
    )
    delta_norm = compute_delta_t_normalized(delta_measured, irr_val, exponent_x=resolved_exponent)
    low_irr_warn = bool(irr_val < IEC_MIN_IRRADIANCE_WM2)
    low_delta_warn = bool((not is_normal) and delta_measured < IEC_MIN_ANOMALY_DELTA_T_C)

    if is_normal:
        cls_id: Optional[int] = None
        coa = 1
        priority: Optional[str] = None
    else:
        cls_id = FAULT_CLASS_NAME_TO_ID[resolved_class]
        coa, priority = _resolve_preliminary_coa_and_priority(resolved_class, delta_measured)

    return IECCoAResult(
        fault_class=resolved_class,
        class_id=cls_id,
        severity_rank=SEVERITY_RANK[resolved_class],
        iec_coa_class=coa,
        om_priority=priority,
        temp_max_c=round(t_max, 2),
        temp_median_ref_c=round(t_ref, 2),
        temp_delta_measured_c=round(delta_measured, 2),
        temp_delta_norm_1000wm2_c=round(delta_norm, 2),
        irradiance_wm2=irr_val,
        low_irradiance_warning=low_irr_warn,
        irradiance_exponent_x=resolved_exponent,
        low_delta_t_warning=low_delta_warn,
        preliminary_screening_note=PRELIMINARY_COA_SCREENING_NOTE,
    )


def evaluate_thermal_gsd(
    uav_camera_model: str,
    recorded_agl_m: float,
    cell_size_mm: float = STANDARD_PV_CELL_MM,
) -> ThermalGSDAudit:
    """
    Tính độ phân giải mặt đất ảnh nhiệt (GSD_thermal, cm/px) và số pixel trên 1 cell pin
    (156 mm) để kiểm chứng ngưỡng tối thiểu 5x5 px/cell (<= 3.12 cm/px) theo Phụ lục A.1 IEC TS 62446-3:
      GSD_thermal (cm/px) = AGL (m) * pitch_um / (focal_mm * 10.0)
      pixels_per_cell = (cell_size_mm / 10.0) / GSD_thermal_cm_px
    Tách nhãn mức kiểm định theo AGL thực đo:
      - `CELL_LEVEL` (>= 5x5 px/cell)
      - `SCREENING_LEVEL` (< 5x5 px/cell, chỉ sàng lọc cấp module/substring)
    """
    agl_val = _validate_finite(recorded_agl_m, "Độ cao bay recorded_agl_m", strictly_positive=True)
    cell_val = _validate_finite(cell_size_mm, "Kích thước tế bào pin cell_size_mm", strictly_positive=True)

    profile = THERMAL_CAMERA_PROFILES.get(uav_camera_model, THERMAL_CAMERA_PROFILES["DJI_ZH20T"])
    focal_mm = profile["thermal_focal_mm"]
    pitch_um = profile["thermal_pitch_um"]

    gsd_cm_px = (agl_val * pitch_um) / (focal_mm * 10.0)
    px_per_cell = (cell_val / 10.0) / gsd_cm_px if gsd_cm_px > 0 else 0.0
    passes = bool(px_per_cell >= IEC_MIN_PIXELS_PER_CELL)
    level = ASSESSMENT_LEVEL_CELL if passes else ASSESSMENT_LEVEL_SCREENING
    tier = INSPECTION_TIER_CELL if passes else INSPECTION_TIER_SCREENING

    return ThermalGSDAudit(
        uav_camera_model=uav_camera_model,
        recorded_agl_m=round(agl_val, 2),
        gsd_thermal_cm_px=round(float(gsd_cm_px), 3),
        pixels_per_cell=round(float(px_per_cell), 2),
        passes_iec_5x5_cell_level=passes,
        assessment_level=level,
        inspection_tier=tier,
    )
