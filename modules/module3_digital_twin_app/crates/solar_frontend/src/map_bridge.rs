//! Thin FFI Binding giữa Rust WASM (Leptos) và MapLibre GL JS (WebGL Canvas)
//! Thực hiện lọc dữ liệu ngay trên RAM WASM để lách lỗi MapLibre Issue #6213

use js_sys::Array;
use serde::{Deserialize, Serialize};
use solar_shared::ModuleFaultStateItem;
use wasm_bindgen::prelude::*;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SelectedModuleInfo {
    pub mvt_id: i64,
    pub module_id: String,
    pub block_code: String,
    pub string_code: String,
    pub row_id: i16,
    pub pin_index: i32,
    pub coa_class: i16,
    pub fault_class: String,
    pub om_priority: String,
    pub qc_status: String,
    pub lng: f64,
    pub lat: f64,
}

#[wasm_bindgen(module = "/js/maplibre_bridge.js")]
extern "C" {
    #[wasm_bindgen(js_name = init_solargis_map)]
    pub fn init_solargis_map(
        container_id: &str,
        pmtiles_url: &str,
        mvt_url_template: &str,
        center_lon: f64,
        center_lat: f64,
        zoom: f64,
        on_module_click: &Closure<dyn FnMut(JsValue)>,
    );

    #[wasm_bindgen(js_name = apply_campaign_fault_states)]
    pub fn apply_campaign_fault_states(is_latest: bool, faults: JsValue) -> f64;

    #[wasm_bindgen(js_name = apply_coa_or_fault_filter)]
    pub fn apply_coa_or_fault_filter(
        matched_mvt_ids: Vec<f64>,
        show_all: bool,
        filter_mode: &str,
        target_coa: i16,
    );

    #[wasm_bindgen(js_name = upsert_single_module_state)]
    pub fn upsert_single_module_state(
        mvt_id: f64,
        coa_class: i16,
        fault_class: &str,
        om_priority: &str,
        qc_status: &str,
    );

    #[wasm_bindgen(js_name = fly_to_lng_lat)]
    pub fn fly_to_lng_lat(lon: f64, lat: f64, zoom: f64);

    #[wasm_bindgen(js_name = adjust_map_zoom)]
    pub fn adjust_map_zoom(delta: f64);

    #[wasm_bindgen(js_name = set_ortho_layer_opacity)]
    pub fn set_ortho_layer_opacity(opacity: f64);

    #[wasm_bindgen(js_name = set_module_layers_visibility)]
    pub fn set_module_layers_visibility(show_modules: bool, show_heatmap: bool);

    #[wasm_bindgen(js_name = clear_selected_module_highlight)]
    pub fn clear_selected_module_highlight();

    #[wasm_bindgen(js_name = highlight_module_mvt)]
    pub fn highlight_module_mvt(mvt_id: f64);

    #[wasm_bindgen(js_name = register_cursor_move_callback)]
    pub fn register_cursor_move_callback(callback: &Closure<dyn FnMut(f64, f64, f64)>);

    #[wasm_bindgen(js_name = copy_text_to_clipboard)]
    pub fn copy_text_to_clipboard(text: &str);

    #[wasm_bindgen(js_name = focus_element_by_id)]
    pub fn focus_element_by_id(elem_id: &str);

    #[wasm_bindgen(js_name = download_binary_file)]
    pub fn download_binary_file(bytes: &[u8], mime_type: &str, filename: &str);

    #[wasm_bindgen(js_name = sleep_ms)]
    pub fn sleep_ms(ms: u32) -> js_sys::Promise;
}

/// Đẩy danh sách lỗi từ Backend API lên WebGL thông qua feature-state (trả về thời gian sync ms)
pub fn sync_campaign_to_webgl(is_latest: bool, faults: &[ModuleFaultStateItem]) -> f64 {
    match serde_wasm_bindgen::to_value(faults) {
        Ok(js_faults) => apply_campaign_fault_states(is_latest, js_faults),
        Err(e) => {
            web_sys::console::error_1(&JsValue::from_str(&format!(
                "Lỗi tuần tự hóa WASM fault_states: {:?}",
                e
            )));
            0.0
        }
    }
}

/// Đẩy danh sách JSON thô lên WebGL (ví dụ từ `/sample_fault_mvt_ids`)
pub fn sync_fault_list_to_webgl(is_latest: bool, faults: &[serde_json::Value]) -> f64 {
    let arr = Array::new();
    for item in faults {
        if let Ok(js_val) = serde_wasm_bindgen::to_value(item) {
            arr.push(&js_val);
        }
    }
    apply_campaign_fault_states(is_latest, arr.into())
}

/// Lọc tuyến tính `Vec<f64>` ngay trong RAM WASM trước khi truyền vào `map.setFilter`
/// Khắc phục MapLibre Issue #6213 (không hỗ trợ feature-state bên trong map.setFilter)
/// Trả về (số lượng khớp, thời gian lọc + đẩy filter theo ms)
pub fn filter_modules_on_webgl(
    all_faults: &[ModuleFaultStateItem],
    is_latest: bool,
    filter_key: &str,
) -> (usize, f64) {
    let t0 = js_sys::Date::now();

    if filter_key == "ALL" {
        apply_coa_or_fault_filter(Vec::new(), true, "ALL", 0);
        let dt = js_sys::Date::now() - t0;
        return (all_faults.len(), (dt * 100.0).round() / 100.0);
    }

    // Lọc tấm pin khôi phục từ vùng méo ảnh trực giao (is_distorted_recovered = TRUE trên MVT)
    if filter_key == "DISTORTED_PCA" {
        apply_coa_or_fault_filter(Vec::new(), false, "DISTORTED_PCA", 0);
        let dt = js_sys::Date::now() - t0;
        return (0, (dt * 100.0).round() / 100.0);
    }

    // Nếu đang lọc CoA 1 (Bình thường) -> loại trừ các mvt_id đang lỗi trong RAM WASM (hoặc lọc DB_COA nếu chưa nạp overlay)
    if filter_key == "COA_1" {
        if all_faults.is_empty() && is_latest {
            apply_coa_or_fault_filter(Vec::new(), false, "DB_COA", 1);
            let dt = js_sys::Date::now() - t0;
            return (0, (dt * 100.0).round() / 100.0);
        }
        let fault_ids: Vec<f64> = all_faults
            .iter()
            .filter(|item| item.iec_coa_class >= 2)
            .map(|item| item.mvt_id as f64)
            .collect();
        let fault_cnt = fault_ids.len();
        apply_coa_or_fault_filter(fault_ids, false, "WASM_EXCLUDE_IDS", 1);
        let dt = js_sys::Date::now() - t0;
        return (fault_cnt, (dt * 100.0).round() / 100.0);
    }

    // Nếu không có fault cache và đang xem chiến dịch mới nhất & lọc theo CoA 2 hoặc CoA 3 -> fallback DB_COA
    if all_faults.is_empty() && is_latest && (filter_key == "COA_2" || filter_key == "COA_3") {
        let coa = if filter_key == "COA_3" { 3 } else { 2 };
        apply_coa_or_fault_filter(Vec::new(), false, "DB_COA", coa);
        let dt = js_sys::Date::now() - t0;
        return (0, (dt * 100.0).round() / 100.0);
    }

    // Lọc tuyến tính tốc độ gốc WASM trên Vec<f64>
    let mut matched: Vec<f64> = Vec::new();
    for item in all_faults {
        let ok = match filter_key {
            "COA_3" => item.iec_coa_class == 3,
            "COA_2" => item.iec_coa_class == 2,
            "FAULTS_ONLY" => item.iec_coa_class >= 2,
            "PENDING_QC" => matches!(item.qc_status, solar_shared::QcStatus::PendingQc),
            "Bypass" => matches!(item.fault_class, solar_shared::ThermalFaultClass::Bypass),
            "ModuleOpenCircuit" => {
                matches!(item.fault_class, solar_shared::ThermalFaultClass::ModuleOpenCircuit)
            }
            "SingleHotSpot" => {
                matches!(item.fault_class, solar_shared::ThermalFaultClass::SingleHotSpot)
            }
            "MultiHotSpot" => {
                matches!(item.fault_class, solar_shared::ThermalFaultClass::MultiHotSpot)
            }
            _ => true,
        };
        if ok {
            matched.push(item.mvt_id as f64);
        }
    }

    let count = matched.len();
    apply_coa_or_fault_filter(matched, false, "WASM_IDS", 0);
    let dt = js_sys::Date::now() - t0;
    (count, (dt * 100.0).round() / 100.0)
}
