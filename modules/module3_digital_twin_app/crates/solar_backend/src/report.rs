//! Module Kết xuất Báo cáo Kỹ thuật IEC TS 62446-3 (Typst + CSV) & Hàng đợi QC (CLO2)

use serde::Serialize;
use std::path::{Component, Path, PathBuf};
use std::process::Command;
use std::time::Instant;
use uuid::Uuid;

#[derive(Debug, Clone, Serialize)]
pub struct ReportPlantInfo {
    pub plant_code: String,
    pub plant_name: String,
    pub total_modules: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct ReportCampaignInfo {
    pub campaign_id: Uuid,
    pub campaign_name: String,
    pub flight_date: String,
    pub uav_camera_model: String,
    pub planned_altitude_m: String,
    pub gsd_thermal_cm: String,
    pub gsd_is_cell_level: Option<bool>,
    pub irradiance_wm2: f64,
    pub ambient_temp_c: f64,
    pub wind_speed_ms: f64,
    pub relative_humidity_pct: f64,
    pub reflected_temp_c: f64,
    pub emissivity: f64,
    pub status: String,
    pub low_irradiance_warning: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct ReportSummary {
    pub total_logs: i64,
    pub active_faults: i64,
    pub coa1_estimated: i64,
    pub coa2_count: i64,
    pub coa3_count: i64,
    pub coa2_log_count: i64,
    pub coa3_log_count: i64,
    pub active_faulty_modules_count: i64,
    pub pending_qc_count: i64,
    pub auto_verified_count: i64,
    pub human_confirmed_count: i64,
    pub human_corrected_count: i64,
    pub qc_rejected_count: i64,
    pub human_review_ratio_pct: f64,
    pub online_precision_pct: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ReportFaultRow {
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
    pub temp_max_c: f64,
    pub temp_median_ref_c: f64,
    pub temp_delta_measured_c: f64,
    pub temp_delta_norm_1000wm2_c: f64,
    pub spatial_iou_label: String,
    pub centroid_error_label: String,
    pub hungarian_margin_label: String,
    pub anchoring_mode: String,
    pub qc_status: String,
    pub reviewer_note: String,
    pub crop_thermal_url: Option<String>,
    pub crop_rgb_url: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct EvidenceCropItem {
    pub module_id: String,
    pub iec_coa_class: i16,
    pub fault_class: String,
    pub temp_delta_norm_1000wm2_c: f64,
    pub crop_thermal_rel: String,
    pub crop_rgb_rel: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct IecReportData {
    pub generated_at: String,
    pub plant: ReportPlantInfo,
    pub campaign: ReportCampaignInfo,
    pub summary: ReportSummary,
    pub faults: Vec<ReportFaultRow>,
    pub evidence_crops: Vec<EvidenceCropItem>,
}

#[derive(Debug, Clone, Serialize)]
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

#[derive(Debug, Clone, Serialize)]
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

#[derive(Debug, Clone, Serialize)]
pub struct QcQueueResponse {
    pub campaign_id: Uuid,
    pub summary: QcQueueSummary,
    pub items: Vec<QcQueueItem>,
}

struct TempDirGuard(PathBuf);

impl Drop for TempDirGuard {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

pub fn round_2(val: f64) -> f64 {
    (val * 100.0).round() / 100.0
}

fn round_4(val: f64) -> f64 {
    (val * 10_000.0).round() / 10_000.0
}

pub fn compute_qc_ratios(
    total_modules: i64,
    pending_qc_count: i64,
    _auto_verified_count: i64,
    human_confirmed_count: i64,
    human_corrected_count: i64,
    qc_rejected_count: i64,
) -> (f64, Option<f64>) {
    let reviewed_by_human =
        pending_qc_count + human_confirmed_count + human_corrected_count + qc_rejected_count;
    let ratio_pct = if total_modules > 0 {
        let raw_pct = (reviewed_by_human as f64 / total_modules as f64) * 100.0;
        if raw_pct > 0.0 && raw_pct < 0.01 {
            round_4(raw_pct)
        } else {
            round_2(raw_pct)
        }
    } else {
        0.0
    };
    // Precision thực địa chỉ tính trên các ca đã được con người xác nhận hoặc bác bỏ.
    // Không gộp AUTO_VERIFIED làm TP để tránh ảo giác "Precision 100%" khi chưa hậu kiểm.
    let tp = human_confirmed_count;
    let denom = tp + qc_rejected_count;
    let prec_pct = if denom > 0 {
        Some(round_2((tp as f64 / denom as f64) * 100.0))
    } else {
        None
    };
    (ratio_pct, prec_pct)
}

fn sanitize_crop_subpath(url_opt: Option<&str>) -> Option<PathBuf> {
    let raw = url_opt?.trim();
    if raw.is_empty() {
        return None;
    }
    let stripped = raw
        .trim_start_matches('/')
        .strip_prefix("data/crops/")
        .unwrap_or_else(|| raw.trim_start_matches('/'));
    let rel = Path::new(stripped);
    if rel.as_os_str().is_empty()
        || !rel
            .components()
            .all(|c| matches!(c, Component::Normal(_)))
    {
        return None;
    }
    Some(rel.to_path_buf())
}

fn copy_crop_into_workdir(
    crops_dir: &Path,
    workdir: &Path,
    url_opt: Option<&str>,
    slot_name: &str,
) -> String {
    let Some(rel) = sanitize_crop_subpath(url_opt) else {
        return String::new();
    };
    let src = crops_dir.join(&rel);
    if !src.is_file() {
        return String::new();
    }
    let ext = src
        .extension()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or("jpg");
    let rel_dest = format!("crops/{}.{}", slot_name, ext);
    let dest = workdir.join(&rel_dest);
    if let Some(parent) = dest.parent() {
        if std::fs::create_dir_all(parent).is_err() {
            return String::new();
        }
    }
    if std::fs::copy(&src, &dest).is_ok() {
        rel_dest
    } else {
        String::new()
    }
}

pub(crate) fn rank_evidence_crop_indices(faults: &[ReportFaultRow]) -> Vec<usize> {
    let mut indices: Vec<usize> = (0..faults.len()).collect();
    indices.sort_by(|&a, &b| {
        let fa = &faults[a];
        let fb = &faults[b];
        fb.iec_coa_class
            .cmp(&fa.iec_coa_class)
            .then_with(|| {
                fb.temp_delta_norm_1000wm2_c
                    .total_cmp(&fa.temp_delta_norm_1000wm2_c)
            })
            .then_with(|| fa.mvt_id.cmp(&fb.mvt_id))
    });
    indices
}

/// Biên dịch PDF chuẩn IEC TS 62446-3 bằng Typst CLI bên trong `tokio::task::spawn_blocking`.
/// Trả về `(pdf_bytes, compile_ms)`.
pub fn render_iec_report_pdf_blocking(
    mut data: IecReportData,
    template_path: PathBuf,
    crops_dir: PathBuf,
) -> Result<(Vec<u8>, f64), String> {
    if !template_path.is_file() {
        return Err(format!(
            "Không tìm thấy mẫu Typst tại '{}'",
            template_path.display()
        ));
    }

    let workdir = std::env::temp_dir().join(format!("solargis_typst_{}", Uuid::new_v4()));
    std::fs::create_dir_all(&workdir)
        .map_err(|e| format!("Không tạo được thư mục tạm Typst: {}", e))?;
    let _guard = TempDirGuard(workdir.clone());

    let dest_tpl = workdir.join("iec_62446_3_report.typ");
    std::fs::copy(&template_path, &dest_tpl)
        .map_err(|e| format!("Không sao chép được mẫu Typst: {}", e))?;

    // Ưu tiên chọn tối đa 6 cặp ảnh Dual-Crop đại diện nghiêm trọng nhất (CoA 3 & ΔT cao trước)
    let ranked_indices = rank_evidence_crop_indices(&data.faults);

    let mut crops = Vec::new();
    for idx in ranked_indices {
        if crops.len() >= 6 {
            break;
        }
        let row = &data.faults[idx];
        let th_rel = copy_crop_into_workdir(
            &crops_dir,
            &workdir,
            row.crop_thermal_url.as_deref(),
            &format!("crop_{}_th", idx),
        );
        let rgb_rel = copy_crop_into_workdir(
            &crops_dir,
            &workdir,
            row.crop_rgb_url.as_deref(),
            &format!("crop_{}_rgb", idx),
        );
        if !th_rel.is_empty() || !rgb_rel.is_empty() {
            crops.push(EvidenceCropItem {
                module_id: row.module_id.clone(),
                iec_coa_class: row.iec_coa_class,
                fault_class: row.fault_class.clone(),
                temp_delta_norm_1000wm2_c: row.temp_delta_norm_1000wm2_c,
                crop_thermal_rel: th_rel,
                crop_rgb_rel: rgb_rel,
            });
        }
    }
    data.evidence_crops = crops;

    let data_json = serde_json::to_vec(&data)
        .map_err(|e| format!("Lỗi tuần tự hóa dữ liệu báo cáo JSON: {}", e))?;
    std::fs::write(workdir.join("report_data.json"), data_json)
        .map_err(|e| format!("Không ghi được report_data.json: {}", e))?;

    let out_pdf = workdir.join("report.pdf");
    let typst_bin = std::env::var("TYPST_BIN").unwrap_or_else(|_| "typst".to_string());

    let t0 = Instant::now();
    let output = Command::new(&typst_bin)
        .arg("compile")
        .arg("--root")
        .arg(&workdir)
        .arg("--input")
        .arg("data_file=report_data.json")
        .arg(&dest_tpl)
        .arg(&out_pdf)
        .output()
        .map_err(|e| {
            format!(
                "Không thể chạy trình biên dịch Typst ('{}'): {}. Hãy chạy Backend trong Docker hoặc cài typst CLI.",
                typst_bin, e
            )
        })?;
    let compile_ms = round_2(t0.elapsed().as_secs_f64() * 1000.0);

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!("Typst biên dịch lỗi: {}", stderr.trim()));
    }

    let pdf_bytes = std::fs::read(&out_pdf)
        .map_err(|e| format!("Không đọc được tệp PDF đầu ra: {}", e))?;
    if pdf_bytes.is_empty() {
        return Err("Tệp PDF sinh ra bị rỗng (0 bytes).".to_string());
    }

    Ok((pdf_bytes, compile_ms))
}

fn csv_escape(field: &str) -> String {
    let trimmed = field.trim_start();
    let needs_formula_guard = trimmed
        .chars()
        .next()
        .is_some_and(|c| matches!(c, '=' | '+' | '-' | '@'))
        && trimmed.parse::<f64>().is_err();
    let safe = if needs_formula_guard {
        format!("'{}", field)
    } else {
        field.to_string()
    };
    if safe.contains([',', '"', '\n', '\r']) {
        format!("\"{}\"", safe.replace('"', "\"\""))
    } else {
        safe
    }
}

/// Tạo tệp CSV UTF-8 (kèm BOM để Excel hiển thị đúng tiếng Việt) cho danh sách bảo trì O&M
pub fn build_campaign_csv(data: &IecReportData) -> Vec<u8> {
    let mut out = String::from("\u{FEFF}");
    out.push_str(
        "stt,plant_code,campaign_name,module_id,block_code,string_code,row_id,pin_index,fault_class,iec_coa_class,om_priority,temp_max_c,temp_median_ref_c,temp_delta_measured_c,temp_delta_norm_1000wm2_c,confidence,spatial_iou,centroid_error_cm,hungarian_margin,anchoring_mode,qc_status,reviewer_note\n",
    );

    for (idx, row) in data.faults.iter().enumerate() {
        let cols = [
            (idx + 1).to_string(),
            csv_escape(&data.plant.plant_code),
            csv_escape(&data.campaign.campaign_name),
            csv_escape(&row.module_id),
            csv_escape(&row.block_code),
            csv_escape(&row.string_code),
            row.row_id.to_string(),
            row.pin_index.to_string(),
            csv_escape(&row.fault_class),
            row.iec_coa_class.to_string(),
            csv_escape(&row.om_priority),
            format!("{:.2}", row.temp_max_c),
            format!("{:.2}", row.temp_median_ref_c),
            format!("{:.2}", row.temp_delta_measured_c),
            format!("{:.2}", row.temp_delta_norm_1000wm2_c),
            format!("{:.3}", row.confidence),
            csv_escape(&row.spatial_iou_label),
            csv_escape(&row.centroid_error_label),
            csv_escape(&row.hungarian_margin_label),
            csv_escape(&row.anchoring_mode),
            csv_escape(&row.qc_status),
            csv_escape(&row.reviewer_note),
        ];
        out.push_str(&cols.join(","));
        out.push('\n');
    }

    out.into_bytes()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_compute_qc_ratios_clo2_target() {
        // 36.739 modules, 120 pending/reviewed -> 0.33% (< 1.5%)
        // Precision chỉ tính trên mẫu người duyệt: 10 confirmed / (10 + 5 rejected) = 66.67%
        let (ratio, prec) = compute_qc_ratios(36_739, 100, 90, 10, 5, 5);
        assert!(ratio < 1.5);
        assert_eq!(prec, Some(66.67));

        // Khi chưa có ca nào được con người xác nhận hoặc bác bỏ -> trả về None (N/A)
        let (_, prec_none) = compute_qc_ratios(36_739, 24, 94, 0, 0, 0);
        assert_eq!(prec_none, None);
        let (small_ratio, _) = compute_qc_ratios(36_739, 1, 6, 0, 0, 0);
        assert!((small_ratio - 0.0027).abs() < 1e-6);
    }

    #[test]
    fn test_rank_evidence_crop_indices_prioritizes_coa3() {
        let make_row = |mvt_id: i64, coa: i16, dt_norm: f64| ReportFaultRow {
            log_id: Uuid::nil(),
            mvt_id,
            module_id: format!("tn19_m_{mvt_id}"),
            block_code: "B1".to_string(),
            string_code: "S1".to_string(),
            row_id: 1,
            pin_index: 1,
            fault_class: "SingleHotSpot".to_string(),
            iec_coa_class: coa,
            om_priority: if coa == 3 { "HIGH" } else { "LOW" }.to_string(),
            confidence: 0.9,
            temp_max_c: 50.0,
            temp_median_ref_c: 40.0,
            temp_delta_measured_c: dt_norm,
            temp_delta_norm_1000wm2_c: dt_norm,
            spatial_iou_label: "0.800".to_string(),
            centroid_error_label: "10.0 cm".to_string(),
            hungarian_margin_label: "0.400".to_string(),
            anchoring_mode: "BIDIRECTIONAL".to_string(),
            qc_status: "AUTO_VERIFIED".to_string(),
            reviewer_note: String::new(),
            crop_thermal_url: None,
            crop_rgb_url: None,
        };
        let faults = vec![
            make_row(1, 2, 13.5),
            make_row(2, 3, 6.9),
            make_row(3, 3, 12.1),
        ];
        assert_eq!(rank_evidence_crop_indices(&faults), vec![2, 1, 0]);
    }

    #[test]
    fn test_sanitize_crop_subpath_blocks_traversal() {
        assert!(sanitize_crop_subpath(Some("../../etc/passwd")).is_none());
        assert!(sanitize_crop_subpath(Some("/data/crops/camp1/th.jpg")).is_some());
    }

    #[test]
    fn test_build_campaign_csv_has_bom_and_escaping() {
        let data = IecReportData {
            generated_at: "2026-12-14T00:00:00Z".to_string(),
            plant: ReportPlantInfo {
                plant_code: "TN19".to_string(),
                plant_name: "Thuan Nam 19".to_string(),
                total_modules: 36739,
            },
            campaign: ReportCampaignInfo {
                campaign_id: Uuid::nil(),
                campaign_name: "AUDIT_01".to_string(),
                flight_date: "2026-12-14".to_string(),
                uav_camera_model: "DJI_ZH20T".to_string(),
                planned_altitude_m: "31.0".to_string(),
                gsd_thermal_cm: "2.75".to_string(),
                gsd_is_cell_level: Some(true),
                irradiance_wm2: 850.0,
                ambient_temp_c: 32.0,
                wind_speed_ms: 2.5,
                relative_humidity_pct: 68.0,
                reflected_temp_c: 5.0,
                emissivity: 0.85,
                status: "COMPLETED".to_string(),
                low_irradiance_warning: false,
            },
            summary: ReportSummary {
                total_logs: 1,
                active_faults: 1,
                coa1_estimated: 36738,
                coa2_count: 0,
                coa3_count: 1,
                coa2_log_count: 0,
                coa3_log_count: 1,
                active_faulty_modules_count: 1,
                pending_qc_count: 0,
                auto_verified_count: 0,
                human_confirmed_count: 1,
                human_corrected_count: 0,
                qc_rejected_count: 0,
                human_review_ratio_pct: 0.0,
                online_precision_pct: Some(100.0),
            },
            faults: vec![ReportFaultRow {
                log_id: Uuid::nil(),
                mvt_id: 1,
                module_id: "TN19-B01-S01-R1-P01".to_string(),
                block_code: "B01".to_string(),
                string_code: "S01".to_string(),
                row_id: 1,
                pin_index: 1,
                fault_class: "Bypass".to_string(),
                iec_coa_class: 3,
                om_priority: "HIGH".to_string(),
                confidence: 0.95,
                temp_max_c: 72.4,
                temp_median_ref_c: 45.0,
                temp_delta_measured_c: 27.4,
                temp_delta_norm_1000wm2_c: 32.2,
                spatial_iou_label: "0.842".to_string(),
                centroid_error_label: "12.4".to_string(),
                hungarian_margin_label: "0.310".to_string(),
                anchoring_mode: "BIDIRECTIONAL".to_string(),
                qc_status: "HUMAN_CONFIRMED".to_string(),
                reviewer_note: "Xác nhận cháy diode, cần thay thế".to_string(),
                crop_thermal_url: None,
                crop_rgb_url: None,
            }],
            evidence_crops: Vec::new(),
        };

        let bytes = build_campaign_csv(&data);
        let text = String::from_utf8(bytes).expect("valid utf8");
        assert!(text.starts_with('\u{FEFF}'));
        assert!(text.contains("\"Xác nhận cháy diode, cần thay thế\""));
        assert_eq!(csv_escape("=CMD()"), "'=CMD()");
        assert_eq!(csv_escape("+SUM(A1)"), "'+SUM(A1)");
        assert_eq!(csv_escape("-12.5"), "-12.5");
    }

    #[test]
    fn test_temp_dir_guard_cleans_up() {
        let dir = std::env::temp_dir().join(format!("solargis_guard_test_{}", Uuid::new_v4()));
        std::fs::create_dir_all(&dir).unwrap();
        assert!(dir.exists());
        {
            let _g = TempDirGuard(dir.clone());
        }
        assert!(!dir.exists());
    }
}
