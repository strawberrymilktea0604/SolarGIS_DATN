//! Quản lý trạng thái tập trung cho SolarGIS Digital Twin (Leptos 0.6 RwSignals)

use leptos::{create_rw_signal, RwSignal};
use serde::{Deserialize, Serialize};
use solar_shared::{ModuleFaultStateItem, QcStatus, ThermalFaultClass};
use uuid::Uuid;

use crate::map_bridge::SelectedModuleInfo;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct PlantPreset {
    pub code: &'static str,
    pub name: &'static str,
    pub capacity_mwp: f64,
    pub module_count: usize,
    pub distorted_recovered: usize,
    pub center_lon: f64,
    pub center_lat: f64,
    pub default_zoom: f64,
    pub pmtiles_url: &'static str,
}

/// Thông số nhà máy V3 (Tổng cộng 145.979 tấm pin mặt trời trên 4 nhà máy)
pub const PLANTS_CATALOG: &[PlantPreset] = &[
    PlantPreset {
        code: "TN19",
        name: "Nhà máy Điện mặt trời Thuận Nam 19",
        capacity_mwp: 49.0,
        module_count: 36_739,
        distorted_recovered: 195,
        center_lon: 108.851834,
        center_lat: 11.424010,
        default_zoom: 16.5,
        pmtiles_url: "/tiles/tn19_ortho.pmtiles",
    },
    PlantPreset {
        code: "BIM2",
        name: "Nhà máy Điện mặt trời BIM 2",
        capacity_mwp: 250.0,
        module_count: 21_418,
        distorted_recovered: 282,
        center_lon: 108.874313,
        center_lat: 11.453177,
        default_zoom: 16.5,
        pmtiles_url: "/tiles/bim2_ortho.pmtiles",
    },
    PlantPreset {
        code: "TNDL",
        name: "Nhà máy Điện mặt trời Thuận Nam Đức Long",
        capacity_mwp: 50.0,
        module_count: 50_825,
        distorted_recovered: 259,
        center_lon: 108.855014,
        center_lat: 11.413183,
        default_zoom: 16.3,
        pmtiles_url: "/tiles/tndl_ortho.pmtiles",
    },
    PlantPreset {
        code: "TT12",
        name: "Nhà máy Điện mặt trời Thiên Tân 1.2",
        capacity_mwp: 100.0,
        module_count: 36_997,
        distorted_recovered: 5_219,
        center_lon: 108.778551,
        center_lat: 11.443612,
        default_zoom: 16.4,
        pmtiles_url: "/tiles/tt12_ortho.pmtiles",
    },
];

pub fn find_plant_preset(code: &str) -> PlantPreset {
    PLANTS_CATALOG
        .iter()
        .copied()
        .find(|p| p.code == code)
        .unwrap_or(PLANTS_CATALOG[0])
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SidebarMode {
    Explorer,
    Pipeline,
    QcQueue,
    SlaSandbox,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExplorerTab {
    Overview,
    Filters,
    Tree,
    Layers,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum UiAsyncMode {
    Normal,
    Loading,
    Empty,
    Error,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct HealthResponse {
    pub status: String,
    pub postgis_connected: bool,
    pub redis_connected: bool,
    pub db_ping_ms: f64,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct PlantApiItem {
    pub id: i32,
    pub plant_code: String,
    pub plant_name: String,
    #[serde(default)]
    pub capacity_mwp: Option<f64>,
    #[serde(default)]
    pub pmtiles_url: Option<String>,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct CampaignSummary {
    pub id: Uuid,
    pub campaign_name: String,
    pub flight_date: String,
    pub uav_camera_model: String,
    pub planned_altitude_m: Option<f64>,
    pub gsd_thermal_cm: Option<f64>,
    pub irradiance_wm2: f64,
    pub ambient_temp_c: f64,
    pub wind_speed_ms: f64,
    pub relative_humidity_pct: f64,
    pub reflected_temp_c: f64,
    pub emissivity: f64,
    pub status: String,
    pub fault_count: i64,
    pub coa2_count: i64,
    pub coa3_count: i64,
    pub pending_qc_count: i64,
}

/// Chọn đợt bay hợp lệ mới nhất (khớp hoàn toàn với fn_get_latest_valid_campaign_id ở PostGIS):
/// Ưu tiên đợt không phải PENDING/FAILED và đã COMPLETED hoặc đã có ít nhất 1 log lỗi.
pub fn latest_valid_campaign_id(campaigns: &[CampaignSummary]) -> Option<Uuid> {
    campaigns
        .iter()
        .find(|c| {
            c.status != "PENDING"
                && c.status != "FAILED"
                && (c.status == "COMPLETED" || c.fault_count > 0)
        })
        .or_else(|| {
            campaigns
                .iter()
                .find(|c| c.status != "PENDING" && c.status != "FAILED")
        })
        .or_else(|| campaigns.first())
        .map(|c| c.id)
}

#[derive(Debug, Clone, Deserialize)]
pub struct BlockSummary {
    pub block_code: String,
    pub string_count: i64,
    pub module_count: i64,
    pub coa2_count: i64,
    pub coa3_count: i64,
    pub center_lon: f64,
    pub center_lat: f64,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct ModuleSearchItem {
    pub mvt_id: i64,
    pub module_id: String,
    pub plant_code: String,
    pub block_code: String,
    pub string_code: String,
    pub row_id: i16,
    pub pin_index: i32,
    pub current_health_status: String,
    pub current_coa_class: i16,
    pub lon: f64,
    pub lat: f64,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct ModuleMeta {
    pub mvt_id: i64,
    pub module_id: String,
    pub plant_code: String,
    pub block_code: String,
    pub string_code: String,
    pub row_id: i16,
    pub pin_index: i32,
    pub is_distorted_recovered: bool,
    pub current_health_status: String,
    pub current_coa_class: i16,
    pub lon: f64,
    pub lat: f64,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct InspectionLogDetail {
    pub log_id: Uuid,
    pub campaign_id: Uuid,
    pub campaign_name: String,
    pub irradiance_wm2: f64,
    pub emissivity: f64,
    pub wind_speed_ms: f64,
    pub ambient_temp_c: f64,
    pub relative_humidity_pct: f64,
    pub reflected_temp_c: f64,
    pub observation_count: i16,
    pub fault_class: String,
    pub iec_coa_class: i16,
    pub om_priority: String,
    pub confidence: f64,
    pub temp_max_c: f64,
    pub temp_median_ref_c: f64,
    pub temp_delta_measured_c: f64,
    pub temp_delta_norm_1000wm2_c: f64,
    pub spatial_iou: Option<f64>,
    pub centroid_error_cm: Option<f64>,
    pub hungarian_margin: Option<f64>,
    pub anchoring_mode: String,
    pub qc_status: String,
    pub reviewer_note: Option<String>,
    pub crop_rgb_url: Option<String>,
    pub crop_thermal_url: Option<String>,
    pub bbox_thermal_px: serde_json::Value,
    pub updated_at: String,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct InspectionHistoryItem {
    pub log_id: Uuid,
    pub campaign_id: Uuid,
    pub campaign_name: String,
    pub flight_date: String,
    pub fault_class: String,
    pub iec_coa_class: i16,
    pub temp_delta_norm_1000wm2_c: f64,
    pub qc_status: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ModuleDetailResponse {
    pub module: ModuleMeta,
    pub inspection: Option<InspectionLogDetail>,
    pub history: Vec<InspectionHistoryItem>,
}

#[derive(Debug, Clone, Serialize)]
pub struct CreateCampaignPayload {
    pub plant_code: String,
    pub campaign_name: String,
    pub uav_camera_model: String,
    pub planned_altitude_m: f64,
    pub irradiance_wm2: f64,
    pub ambient_temp_c: f64,
    pub wind_speed_ms: f64,
    pub relative_humidity_pct: f64,
    pub reflected_temp_c: f64,
    pub emissivity: f64,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct CreateCampaignResponse {
    pub campaign_id: Uuid,
    pub plant_code: String,
    pub campaign_name: String,
    pub gsd_thermal_cm: f64,
    pub low_irradiance_warning: bool,
    pub status: String,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct MockRunResponse {
    pub campaign_id: Uuid,
    pub plant_code: String,
    pub pair_count: usize,
    pub queue_length: Option<i64>,
    pub status: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[allow(dead_code)]
pub struct UploadCampaignResponse {
    pub campaign_id: Uuid,
    pub plant_code: String,
    pub strip_id: String,
    pub uploaded_files: usize,
    pub paired_count: usize,
    pub strips_dispatched: usize,
    pub dewarp_applied_count: usize,
    pub rtk_fixed_count: usize,
    pub low_irradiance_warning: bool,
    pub elapsed_ms: f64,
    pub throughput_pairs_per_sec: f64,
    pub status: String,
}

#[derive(Debug, Clone, Deserialize)]
#[allow(dead_code)]
pub struct QcQueueItem {
    pub log_id: Uuid,
    pub mvt_id: i64,
    pub module_id: String,
    pub block_code: String,
    pub string_code: String,
    pub row_id: i16,
    pub pin_index: i32,
    pub fault_class: String,
    pub iec_coa_class: i16,
    pub om_priority: String,
    pub confidence: f64,
    pub temp_delta_norm_1000wm2_c: f64,
    pub hungarian_margin: Option<f64>,
    pub anchoring_mode: String,
    pub qc_status: String,
    pub lon: f64,
    pub lat: f64,
}

#[derive(Debug, Clone, Deserialize)]
#[allow(dead_code)]
pub struct QcQueueSummary {
    pub total_logs: i64,
    pub total_modules: i64,
    pub pending_qc_count: i64,
    pub auto_verified_count: i64,
    pub human_confirmed_count: i64,
    pub human_corrected_count: i64,
    pub qc_rejected_count: i64,
    pub human_review_ratio_pct: f64,
    pub online_precision_pct: Option<f64>,
}

#[derive(Debug, Clone, Deserialize)]
#[allow(dead_code)]
pub struct QcQueueResponse {
    pub campaign_id: Uuid,
    pub summary: QcQueueSummary,
    pub items: Vec<QcQueueItem>,
}

#[derive(Debug, Clone)]
pub struct BinaryExportResult {
    pub bytes: Vec<u8>,
    pub filename: String,
    pub compile_ms: Option<f64>,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct AffectedModuleState {
    pub mvt_id: i64,
    pub module_id: String,
    pub iec_coa_class: i16,
    pub fault_class: String,
    pub om_priority: String,
    pub qc_status: String,
}

#[allow(dead_code)]
#[derive(Debug, Clone, Deserialize)]
pub struct QcPatchResponse {
    pub log_id: Uuid,
    pub qc_status: QcStatus,
    pub corrected_module_id: Option<String>,
    pub affected_modules: Vec<AffectedModuleState>,
}

#[derive(Debug, Clone)]
pub struct SseTimelineEntry {
    pub strip_id: String,
    pub processed: i32,
    pub total: i32,
    pub updated_count: usize,
    pub timestamp_label: String,
}

/// Ngữ cảnh tín hiệu toàn cục cung cấp qua `provide_context`
#[derive(Clone, Copy)]
pub struct AppSignals {
    // Health & Connectivity
    pub health: RwSignal<Option<HealthResponse>>,
    pub backend_error: RwSignal<Option<String>>,
    pub sse_connected: RwSignal<bool>,

    // Navigation & Selection
    pub selected_plant_code: RwSignal<String>,
    pub plant_db_id_map: RwSignal<Vec<(String, i32)>>,
    pub plant_capacity_map: RwSignal<Vec<(String, f64)>>,
    pub plant_pmtiles_map: RwSignal<Vec<(String, String)>>,
    pub plant_request_epoch: RwSignal<u64>,
    pub campaign_request_epoch: RwSignal<u64>,
    pub module_detail_epoch: RwSignal<u64>,
    pub campaigns: RwSignal<Vec<CampaignSummary>>,
    pub campaigns_loading: RwSignal<bool>,
    pub selected_campaign_id: RwSignal<Option<Uuid>>,
    pub is_latest_campaign: RwSignal<bool>,

    // Spatial Hierarchy & Map Layers
    pub blocks_summary: RwSignal<Vec<BlockSummary>>,
    pub blocks_loading: RwSignal<bool>,
    pub ortho_opacity: RwSignal<f64>,
    pub show_module_polygons: RwSignal<bool>,
    pub show_coa3_heatmap: RwSignal<bool>,
    pub cursor_lon: RwSignal<f64>,
    pub cursor_lat: RwSignal<f64>,
    pub map_zoom: RwSignal<f64>,

    // Fault Cache in WASM Linear Memory
    pub fault_cache: RwSignal<Vec<ModuleFaultStateItem>>,
    pub active_filter: RwSignal<String>,
    pub filtered_count: RwSignal<usize>,
    pub filter_latency_ms: RwSignal<f64>,
    pub sync_latency_ms: RwSignal<f64>,

    // Selected Module & Right Inspector Drawer
    pub selected_module: RwSignal<Option<SelectedModuleInfo>>,
    pub module_detail: RwSignal<Option<ModuleDetailResponse>>,
    pub module_detail_loading: RwSignal<bool>,
    pub module_detail_error: RwSignal<Option<String>>,

    // Pipeline / SSE Realtime State
    pub active_pipeline_campaign_id: RwSignal<Option<Uuid>>,
    pub pipeline_processed_pairs: RwSignal<i32>,
    pub pipeline_total_pairs: RwSignal<i32>,
    pub sse_logs: RwSignal<Vec<SseTimelineEntry>>,

    // Layout & Modals
    pub sidebar_mode: RwSignal<SidebarMode>,
    pub explorer_tab: RwSignal<ExplorerTab>,
    pub sidebar_collapsed: RwSignal<bool>,
    pub clean_map_mode: RwSignal<bool>,
    pub show_create_campaign_modal: RwSignal<bool>,
    pub show_iec_report_modal: RwSignal<bool>,

    // SLA Sandbox / Async UI States Test
    pub ui_async_mode: RwSignal<UiAsyncMode>,
    pub sla_irradiance_override: RwSignal<f64>,
    pub status_notice: RwSignal<Option<String>>,

    // CLO2 QC Triage Queue
    pub qc_queue: RwSignal<Vec<QcQueueItem>>,
    pub qc_summary: RwSignal<Option<QcQueueSummary>>,
    pub qc_only_pending: RwSignal<bool>,
    pub qc_auto_advance: RwSignal<bool>,

    // Strip-Level QC Diagnostics (unmatched & Aisle-Intrusion > 8% warning, e.g. TT12_39M)
    pub unmatched_observations_count: RwSignal<i32>,
    pub aisle_intrusion_warning: RwSignal<bool>,
    pub strip_qc_warning: RwSignal<Option<String>>,
}

impl AppSignals {
    pub fn new() -> Self {
        let initial = PLANTS_CATALOG[0];
        Self {
            health: create_rw_signal(None),
            backend_error: create_rw_signal(None),
            sse_connected: create_rw_signal(false),
            selected_plant_code: create_rw_signal(initial.code.to_string()),
            plant_db_id_map: create_rw_signal(vec![
                ("TN19".to_string(), 1),
                ("BIM2".to_string(), 2),
                ("TNDL".to_string(), 3),
                ("TT12".to_string(), 4),
            ]),
            plant_capacity_map: create_rw_signal(
                PLANTS_CATALOG
                    .iter()
                    .map(|p| (p.code.to_string(), p.capacity_mwp))
                    .collect(),
            ),
            plant_pmtiles_map: create_rw_signal(
                PLANTS_CATALOG
                    .iter()
                    .map(|p| (p.code.to_string(), p.pmtiles_url.to_string()))
                    .collect(),
            ),
            plant_request_epoch: create_rw_signal(0),
            campaign_request_epoch: create_rw_signal(0),
            module_detail_epoch: create_rw_signal(0),
            campaigns: create_rw_signal(Vec::new()),
            campaigns_loading: create_rw_signal(false),
            selected_campaign_id: create_rw_signal(None),
            is_latest_campaign: create_rw_signal(true),
            blocks_summary: create_rw_signal(Vec::new()),
            blocks_loading: create_rw_signal(false),
            ortho_opacity: create_rw_signal(0.88),
            show_module_polygons: create_rw_signal(true),
            show_coa3_heatmap: create_rw_signal(false),
            cursor_lon: create_rw_signal(initial.center_lon),
            cursor_lat: create_rw_signal(initial.center_lat),
            map_zoom: create_rw_signal(initial.default_zoom),
            fault_cache: create_rw_signal(Vec::new()),
            active_filter: create_rw_signal("ALL".to_string()),
            filtered_count: create_rw_signal(0),
            filter_latency_ms: create_rw_signal(0.0),
            sync_latency_ms: create_rw_signal(0.0),
            selected_module: create_rw_signal(None),
            module_detail: create_rw_signal(None),
            module_detail_loading: create_rw_signal(false),
            module_detail_error: create_rw_signal(None),
            active_pipeline_campaign_id: create_rw_signal(None),
            pipeline_processed_pairs: create_rw_signal(0),
            pipeline_total_pairs: create_rw_signal(0),
            sse_logs: create_rw_signal(Vec::new()),
            sidebar_mode: create_rw_signal(SidebarMode::Explorer),
            explorer_tab: create_rw_signal(ExplorerTab::Overview),
            sidebar_collapsed: create_rw_signal(false),
            clean_map_mode: create_rw_signal(false),
            show_create_campaign_modal: create_rw_signal(false),
            show_iec_report_modal: create_rw_signal(false),
            ui_async_mode: create_rw_signal(UiAsyncMode::Normal),
            sla_irradiance_override: create_rw_signal(850.0),
            status_notice: create_rw_signal(None),
            qc_queue: create_rw_signal(Vec::new()),
            qc_summary: create_rw_signal(None),
            qc_only_pending: create_rw_signal(false),
            qc_auto_advance: create_rw_signal(true),
            unmatched_observations_count: create_rw_signal(0),
            aisle_intrusion_warning: create_rw_signal(false),
            strip_qc_warning: create_rw_signal(None),
        }
    }
}

pub fn fault_class_from_str(s: &str) -> ThermalFaultClass {
    match s {
        "Bypass" => ThermalFaultClass::Bypass,
        "ModuleOpenCircuit" => ThermalFaultClass::ModuleOpenCircuit,
        "MultiHotSpot" => ThermalFaultClass::MultiHotSpot,
        _ => ThermalFaultClass::SingleHotSpot,
    }
}

pub fn now_hhmmss() -> String {
    let d = js_sys::Date::new_0();
    format!("{:02}{:02}{:02}", d.get_hours(), d.get_minutes(), d.get_seconds())
}
