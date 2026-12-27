//! Định dạng dữ liệu xuất Active Learning (`al_dataset_export`) sang JSON / nhãn YOLO-OBB.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use uuid::Uuid;

#[derive(Debug, Deserialize)]
pub(crate) struct AlDatasetExportQuery {
    pub(crate) format: Option<String>,
}

#[derive(Debug, Serialize)]
pub(crate) struct AlDatasetExportSample {
    pub log_id: Uuid,
    pub module_id: String,
    pub mvt_id: i64,
    pub fault_class: String,
    pub yolo_class_id: Option<u8>,
    pub iec_coa_class: i16,
    pub qc_status: String,
    pub confidence: f64,
    pub temp_delta_measured_c: f64,
    pub temp_delta_norm_1000wm2_c: f64,
    pub hungarian_margin: Option<f64>,
    pub anchoring_mode: String,
    pub crop_rgb_url: Option<String>,
    pub crop_thermal_url: Option<String>,
    pub raw_rgb_path: Option<String>,
    pub raw_thermal_path: Option<String>,
    pub thermal_filename: Option<String>,
    pub aisle_intrusion_rate: Option<f64>,
    pub bbox_thermal_px: serde_json::Value,
    pub yolo_label_line: Option<String>,
    pub reviewer_note: Option<String>,
    pub updated_at: chrono::DateTime<Utc>,
}

#[derive(Debug, Serialize)]
pub(crate) struct AlDatasetExportResponse {
    pub schema_version: &'static str,
    pub campaign_id: Uuid,
    pub campaign_name: String,
    pub plant_code: String,
    pub uav_camera_model: String,
    pub flight_date: chrono::DateTime<Utc>,
    pub irradiance_wm2: f64,
    pub export_format: String,
    pub included_qc_statuses: [&'static str; 2],
    pub class_map: [&'static str; 4],
    pub total_samples: usize,
    pub human_confirmed_count: usize,
    pub human_corrected_count: usize,
    pub mean_aisle_intrusion_rate: Option<f64>,
    pub samples: Vec<AlDatasetExportSample>,
}

pub(crate) fn extract_filename_from_path(raw: Option<&str>) -> Option<String> {
    let trimmed = raw?.trim();
    if trimmed.is_empty() {
        return None;
    }
    let name = trimmed.rsplit(['/', '\\']).next()?.trim();
    if name.is_empty() {
        None
    } else {
        Some(name.to_string())
    }
}

pub(crate) fn read_finite_json_num(obj: &serde_json::Map<String, serde_json::Value>, keys: &[&str]) -> Option<f64> {
    for key in keys {
        if let Some(val) = obj.get(*key).and_then(|v| v.as_f64()) {
            if val.is_finite() {
                return Some(val);
            }
        }
    }
    None
}

pub(crate) fn resolve_bbox_scale(
    obj: &serde_json::Map<String, serde_json::Value>,
    w_raw: Option<f64>,
    h_raw: Option<f64>,
) -> (f64, f64) {
    let is_norm = obj.get("normalized").and_then(|v| v.as_bool()).unwrap_or(false);
    let is_norm_pct = obj
        .get("normalized_pct")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);

    if is_norm {
        return (1.0_f64, 1.0_f64);
    }
    if is_norm_pct {
        return match (w_raw, h_raw) {
            (Some(w), Some(h)) if w <= 1.0 && h <= 1.0 => (1.0_f64, 1.0_f64),
            _ => (100.0_f64, 100.0_f64),
        };
    }
    let img_w = read_finite_json_num(obj, &["image_width", "img_w"])
        .filter(|&v| v > 0.0)
        .unwrap_or(640.0);
    let img_h = read_finite_json_num(obj, &["image_height", "img_h"])
        .filter(|&v| v > 0.0)
        .unwrap_or(512.0);
    (img_w, img_h)
}

pub(crate) fn resolve_obb_corner_scale(
    obj: &serde_json::Map<String, serde_json::Value>,
    corners: &[serde_json::Value],
    fallback_scale: (f64, f64),
) -> (f64, f64) {
    let is_norm_pct = obj
        .get("normalized_pct")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);
    let has_raw_px = obj.get("raw_px").is_some();
    let exceeds_pct = corners.iter().any(|pt| {
        pt.as_array()
            .map(|pair| pair.iter().filter_map(|v| v.as_f64()).any(|v| v > 100.0))
            .unwrap_or(false)
    });
    if is_norm_pct && (has_raw_px || exceeds_pct) {
        let img_w = read_finite_json_num(obj, &["image_width", "img_w"])
            .filter(|&v| v > 0.0)
            .unwrap_or(640.0);
        let img_h = read_finite_json_num(obj, &["image_height", "img_h"])
            .filter(|&v| v > 0.0)
            .unwrap_or(512.0);
        return (img_w, img_h);
    }
    fallback_scale
}

pub(crate) fn format_obb_yolo_label(
    yolo_class_id: u8,
    obj: &serde_json::Map<String, serde_json::Value>,
    scale_x: f64,
    scale_y: f64,
) -> Option<String> {
    let corners = obj.get("corners")?.as_array()?;
    if corners.len() != 4 {
        return None;
    }
    let (corner_scale_x, corner_scale_y) =
        resolve_obb_corner_scale(obj, corners, (scale_x, scale_y));
    let mut coords = [0.0_f64; 8];
    for (i, pt) in corners.iter().enumerate() {
        let pair = pt.as_array()?;
        if pair.len() < 2 {
            return None;
        }
        let x = pair[0].as_f64()?;
        let y = pair[1].as_f64()?;
        if !x.is_finite() || !y.is_finite() {
            return None;
        }
        coords[i * 2] = (x / corner_scale_x).clamp(0.0, 1.0);
        coords[i * 2 + 1] = (y / corner_scale_y).clamp(0.0, 1.0);
    }
    Some(format!(
        "{} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6}",
        yolo_class_id,
        coords[0],
        coords[1],
        coords[2],
        coords[3],
        coords[4],
        coords[5],
        coords[6],
        coords[7]
    ))
}

/// Chuẩn hóa hộp bao `bbox_thermal_px` (JSONB) sang dòng nhãn YOLO.
/// Ưu tiên xuất YOLO-OBB 8 tọa độ khi có `corners` (4 đỉnh xoay);
/// fallback HBB 4 số `<class_id> <cx> <cy> <w> <h>` cho bản ghi cũ không có `corners`.
pub(crate) fn format_yolo_label_from_bbox_json(
    yolo_class_id: u8,
    bbox: &serde_json::Value,
) -> Option<String> {
    let obj = bbox.as_object()?;
    let w_opt = read_finite_json_num(obj, &["w", "width"]);
    let h_opt = read_finite_json_num(obj, &["h", "height"]);
    let (scale_x, scale_y) = resolve_bbox_scale(obj, w_opt, h_opt);

    if let Some(obb_line) = format_obb_yolo_label(yolo_class_id, obj, scale_x, scale_y) {
        return Some(obb_line);
    }

    let w_raw = w_opt?;
    let h_raw = h_opt?;
    if w_raw <= 0.0 || h_raw <= 0.0 {
        return None;
    }

    let (cx_raw, cy_raw) = match (
        read_finite_json_num(obj, &["cx"]),
        read_finite_json_num(obj, &["cy"]),
    ) {
        (Some(cx), Some(cy)) => (cx, cy),
        _ => {
            let x = read_finite_json_num(obj, &["x", "left"])?;
            let y = read_finite_json_num(obj, &["y", "top"])?;
            (x + w_raw * 0.5, y + h_raw * 0.5)
        }
    };

    let cx = (cx_raw / scale_x).clamp(0.0, 1.0);
    let cy = (cy_raw / scale_y).clamp(0.0, 1.0);
    let nw = (w_raw / scale_x).clamp(0.0, 1.0);
    let nh = (h_raw / scale_y).clamp(0.0, 1.0);
    if nw <= 0.0 || nh <= 0.0 {
        return None;
    }

    Some(format!(
        "{} {:.6} {:.6} {:.6} {:.6}",
        yolo_class_id, cx, cy, nw, nh
    ))
}

/// Kết xuất gói Active Learning thành định dạng văn bản YOLO chú thích nguồn theo từng mẫu.
pub(crate) fn build_al_yolo_txt_export(resp: &AlDatasetExportResponse) -> String {
    let mut out = String::new();
    out.push_str("# SolarGIS Active Learning Export (solargis.al_export.v1)\n");
    out.push_str(&format!(
        "# campaign_id={} plant_code={} camera={} total_samples={}\n",
        resp.campaign_id, resp.plant_code, resp.uav_camera_model, resp.total_samples
    ));
    out.push_str("# class_map: 0=SingleHotSpot 1=MultiHotSpot 2=Bypass 3=ModuleOpenCircuit\n");
    for sample in &resp.samples {
        let crop_ref = sample
            .crop_thermal_url
            .as_deref()
            .or(sample.raw_thermal_path.as_deref())
            .unwrap_or("-");
        out.push_str(&format!(
            "# module_id={} qc_status={} fault_class={} crop_thermal={}\n",
            sample.module_id, sample.qc_status, sample.fault_class, crop_ref
        ));
        if let Some(line) = &sample.yolo_label_line {
            out.push_str(line);
            out.push('\n');
        }
    }
    out
}
