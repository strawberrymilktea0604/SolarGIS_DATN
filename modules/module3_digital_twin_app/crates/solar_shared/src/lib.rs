//! SolarGIS Shared Domain Types, IEC TS 62446-3 Enums & Redis Contracts
//! Reference: DATA_CONTRACT.md (V6.1) — Dùng chung cho cả `solar_backend` và `solar_frontend` (WASM)

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use uuid::Uuid;

/// 4 lớp lỗi hình thái nhiệt cấp tấm pin (Module-level visual thermal-pattern labels)
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ThermalFaultClass {
    SingleHotSpot,
    MultiHotSpot,
    Bypass,
    ModuleOpenCircuit,
}

impl ThermalFaultClass {
    /// Mã lớp YOLO chuẩn theo DATA_CONTRACT.md §1.3 (0..=3)
    pub fn yolo_class_id(&self) -> u8 {
        match self {
            ThermalFaultClass::SingleHotSpot => 0,
            ThermalFaultClass::MultiHotSpot => 1,
            ThermalFaultClass::Bypass => 2,
            ThermalFaultClass::ModuleOpenCircuit => 3,
        }
    }

    pub fn as_str(&self) -> &'static str {
        match self {
            ThermalFaultClass::SingleHotSpot => "SingleHotSpot",
            ThermalFaultClass::MultiHotSpot => "MultiHotSpot",
            ThermalFaultClass::Bypass => "Bypass",
            ThermalFaultClass::ModuleOpenCircuit => "ModuleOpenCircuit",
        }
    }

    pub fn from_db_str(raw: &str) -> Option<Self> {
        match raw {
            "SingleHotSpot" => Some(ThermalFaultClass::SingleHotSpot),
            "MultiHotSpot" => Some(ThermalFaultClass::MultiHotSpot),
            "Bypass" => Some(ThermalFaultClass::Bypass),
            "ModuleOpenCircuit" => Some(ThermalFaultClass::ModuleOpenCircuit),
            _ => None,
        }
    }
}

/// Phân hạng bất thường nhiệt theo chuẩn quốc tế IEC TS 62446-3:2017
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[repr(i16)]
pub enum IecCoaClass {
    /// CoA 1: Không có bất thường nhiệt (Normal / Healthy)
    Coa1Normal = 1,
    /// CoA 2: Có bất thường nhiệt cần theo dõi / bảo trì định kỳ
    Coa2ThermalAbnormality = 2,
    /// CoA 3: Bất thường nhiệt nghiêm trọng ảnh hưởng an toàn, cần can thiệp sớm
    Coa3SafetyRelevant = 3,
}

/// Mức độ ưu tiên bảo trì O&M nội bộ
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum OmPriority {
    LOW,
    MEDIUM,
    HIGH,
}

/// Trạng thái kiểm duyệt QC
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum QcStatus {
    AutoVerified,
    PendingQc,
    HumanConfirmed,
    HumanCorrected,
    QcRejected,
}

impl QcStatus {
    pub fn as_str(&self) -> &'static str {
        match self {
            QcStatus::AutoVerified => "AUTO_VERIFIED",
            QcStatus::PendingQc => "PENDING_QC",
            QcStatus::HumanConfirmed => "HUMAN_CONFIRMED",
            QcStatus::HumanCorrected => "HUMAN_CORRECTED",
            QcStatus::QcRejected => "QC_REJECTED",
        }
    }
}

/// Gói tin trả về tại GET /api/campaigns/{campaign_id}/fault_states
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CampaignFaultStatesResponse {
    pub campaign_id: Uuid,
    pub is_latest: bool,
    pub irradiance_wm2: f64,
    pub faults: Vec<ModuleFaultStateItem>,
    #[serde(default)]
    pub unmatched_observations_count: i32,
    #[serde(default)]
    pub mean_aisle_intrusion_rate: Option<f64>,
    #[serde(default)]
    pub aisle_intrusion_warning: bool,
    #[serde(default)]
    pub strip_qc_warning: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ModuleFaultStateItem {
    pub mvt_id: i64,
    pub fault_class: ThermalFaultClass,
    pub iec_coa_class: i16,
    pub om_priority: OmPriority,
    pub qc_status: QcStatus,
}

/// Payload duyệt QC tại PATCH /api/inspections/{log_id}/qc
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct QcReviewRequest {
    pub qc_status: QcStatus,
    pub corrected_module_id: Option<String>,
    pub reviewer_note: Option<String>,
}

/// Tiến độ xử lý dải bay trong sự kiện Redis Pub/Sub (DATA_CONTRACT.md Mục 4.3)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct StripProgress {
    pub processed_pairs: i32,
    pub total_pairs: i32,
}

/// Thông tin từng tấm pin vừa được cập nhật lỗi nhiệt trong sự kiện SSE/Redis PubSub
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UpdatedModuleEventItem {
    pub mvt_id: i64,
    pub module_id: String,
    pub fault_class: ThermalFaultClass,
    pub iec_coa_class: i16,
    pub om_priority: OmPriority,
    pub temp_delta_measured_c: f64,
    pub temp_delta_norm_1000wm2_c: f64,
    pub qc_status: QcStatus,
}

/// Sự kiện SSE/Redis PubSub bắn về từ Python AI Worker (Khớp 100% DATA_CONTRACT.md Mục 4.3)
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CampaignProgressEvent {
    pub event_type: String,
    pub campaign_id: Uuid,
    pub plant_id: i32,
    pub is_latest_campaign: bool,
    pub strip_id: Option<String>,
    pub progress: StripProgress,
    pub updated_modules: Vec<UpdatedModuleEventItem>,
    pub timestamp: Option<DateTime<Utc>>,
    #[serde(default)]
    pub unmatched_observations_count: i32,
    #[serde(default)]
    pub mean_aisle_intrusion_rate: Option<f64>,
    #[serde(default)]
    pub aisle_intrusion_warning: bool,
    #[serde(default)]
    pub strip_qc_warning: Option<String>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn qc_status_as_str_matches_screaming_snake_case() {
        let cases = [
            (QcStatus::AutoVerified, "AUTO_VERIFIED"),
            (QcStatus::PendingQc, "PENDING_QC"),
            (QcStatus::HumanConfirmed, "HUMAN_CONFIRMED"),
            (QcStatus::HumanCorrected, "HUMAN_CORRECTED"),
            (QcStatus::QcRejected, "QC_REJECTED"),
        ];
        for (variant, expected) in cases {
            assert_eq!(variant.as_str(), expected);
        }
    }

    #[test]
    fn thermal_fault_class_yolo_ids_match_data_contract() {
        let cases = [
            (ThermalFaultClass::SingleHotSpot, "SingleHotSpot", 0),
            (ThermalFaultClass::MultiHotSpot, "MultiHotSpot", 1),
            (ThermalFaultClass::Bypass, "Bypass", 2),
            (ThermalFaultClass::ModuleOpenCircuit, "ModuleOpenCircuit", 3),
        ];
        for (variant, name, expected_id) in cases {
            assert_eq!(variant.yolo_class_id(), expected_id);
            assert_eq!(variant.as_str(), name);
            assert_eq!(ThermalFaultClass::from_db_str(name), Some(variant));
        }
        assert_eq!(ThermalFaultClass::from_db_str("NORMAL"), None);
    }
}
