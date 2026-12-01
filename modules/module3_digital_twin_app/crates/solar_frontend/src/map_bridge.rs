//! Cầu nối mỏng `#[wasm_bindgen]` kết nối `Leptos (Rust WASM)` với `MapLibre GL JS (WebGL)`
//! Tham chiếu: DATA_CONTRACT.md (Mục 6.2 - Đúng 4 hàm FFI bậc cao)

use serde::{Deserialize, Serialize};
use solar_shared::{CampaignFaultStatesResponse, ModuleFaultStateItem};
use wasm_bindgen::prelude::*;

#[wasm_bindgen(module = "/js/maplibre_bridge.js")]
extern "C" {
    pub fn init_solargis_map(
        container_id: &str,
        pmtiles_url: &str,
        mvt_url_template: &str,
        center_lon: f64,
        center_lat: f64,
        zoom: f64,
        on_module_click: &Closure<dyn FnMut(f64, JsValue)>,
    );

    pub fn apply_campaign_fault_states(is_latest: bool, faults: JsValue) -> f64;

    pub fn apply_coa_or_fault_filter(
        matched_mvt_ids: &[f64],
        show_all: bool,
        filter_mode: &str,
        target_coa: i16,
    );

    pub fn upsert_single_module_state(
        mvt_id: f64,
        coa_class: i16,
        fault_class: &str,
        om_priority: &str,
    );
}

/// Dữ liệu thuộc tính tấm pin nhận về từ sự kiện click trên MapLibre GL JS
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SelectedModuleInfo {
    pub mvt_id: i64,
    pub module_id: String,
    pub row_id: i32,
    pub pin_index: i32,
    pub current_health_status: String,
    pub current_coa_class: i16,
    pub is_distorted_recovered: bool,
}

/// 1. Đồng bộ gói trạng thái lỗi đợt bay xuống WebGL (tự động gọi `removeFeatureState` chống Ghost State)
#[allow(dead_code)]
pub fn sync_campaign_to_webgl(resp: &CampaignFaultStatesResponse) -> f64 {
    let faults_js = serde_wasm_bindgen::to_value(&resp.faults).unwrap_or(JsValue::NULL);
    apply_campaign_fault_states(resp.is_latest, faults_js)
}

/// Đồng bộ trực tiếp danh sách lỗi `ModuleFaultStateItem` xuống WebGL
pub fn sync_fault_list_to_webgl(is_latest: bool, faults: &[ModuleFaultStateItem]) -> f64 {
    let faults_js = serde_wasm_bindgen::to_value(faults).unwrap_or(JsValue::NULL);
    apply_campaign_fault_states(is_latest, faults_js)
}

/// 2. Lọc mảng `mvt_id` trên bộ nhớ tuyến tính WASM (lách triệt để giới hạn MapLibre Issue #6213)
pub fn filter_modules_on_webgl(
    faults: &[ModuleFaultStateItem],
    has_feature_state_overlay: bool,
    filter_key: &str,
) {
    match filter_key {
        "ALL" => apply_coa_or_fault_filter(&[], true, "ALL", 0),
        "RECOVERED" => apply_coa_or_fault_filter(&[], false, "RECOVERED", 0),
        "COA2" | "COA3" => {
            let target_coa: i16 = if filter_key == "COA3" { 3 } else { 2 };
            if has_feature_state_overlay {
                let matched_ids: Vec<f64> = faults
                    .iter()
                    .filter(|f| f.iec_coa_class == target_coa)
                    .map(|f| f.mvt_id as f64) // Chính xác tuyệt đối trong miền integer 53-bit của JS Number
                    .collect();
                apply_coa_or_fault_filter(&matched_ids, false, "FEATURE_STATE_IDS", target_coa);
            } else {
                apply_coa_or_fault_filter(&[], false, "DB_PROP", target_coa);
            }
        }
        _ => apply_coa_or_fault_filter(&[], true, "ALL", 0),
    }
}
