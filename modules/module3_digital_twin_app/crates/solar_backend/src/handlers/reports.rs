//! Endpoint kết xuất biên bản bảo trì PDF (Typst trong `spawn_blocking`) và xuất CSV O&M.

use axum::{
    extract::{Path, State},
    http::{header, StatusCode},
    response::IntoResponse,
};
use chrono::Utc;
use sqlx::{PgPool, Row};
use uuid::Uuid;

use crate::config::{resolve_crops_dir, resolve_templates_dir};
use crate::errors::AppError;
use crate::report;
use crate::state::AppState;

pub(crate) async fn load_campaign_report_data(
    pool: &PgPool,
    campaign_id: Uuid,
) -> Result<Option<report::IecReportData>, String> {
    let camp_row = sqlx::query(
        r#"
        SELECT
            fc.id,
            fc.campaign_name,
            fc.flight_date,
            fc.uav_camera_model,
            fc.planned_altitude_m,
            fc.gsd_thermal_cm,
            fc.irradiance_wm2,
            fc.ambient_temp_c,
            fc.wind_speed_ms,
            fc.relative_humidity_pct,
            fc.reflected_temp_c,
            fc.emissivity,
            fc.status,
            p.plant_code,
            p.plant_name,
            (SELECT COUNT(*) FROM solar_modules m WHERE m.plant_id = p.id) AS total_modules
        FROM flight_campaigns fc
        JOIN solar_plants p ON p.id = fc.plant_id
        WHERE fc.id = $1
        "#,
    )
    .bind(campaign_id)
    .fetch_optional(pool)
    .await
    .map_err(|e| e.to_string())?;

    let Some(c) = camp_row else {
        return Ok(None);
    };

    let total_modules: i64 = c.get("total_modules");
    let flight_date: chrono::DateTime<Utc> = c.get("flight_date");
    let irradiance_wm2: f64 = c.get("irradiance_wm2");

    let log_rows = sqlx::query(
        r#"
        SELECT
            l.id AS log_id,
            m.mvt_id,
            m.module_id,
            b.block_code,
            s.string_code,
            m.row_id,
            m.pin_index,
            l.fault_class,
            l.iec_coa_class,
            l.om_priority,
            l.confidence,
            l.temp_max_c,
            l.temp_median_ref_c,
            l.temp_delta_measured_c,
            l.temp_delta_norm_1000wm2_c,
            l.spatial_iou,
            l.centroid_error_cm,
            l.hungarian_margin,
            l.anchoring_mode,
            l.qc_status,
            COALESCE(l.reviewer_note, '') AS reviewer_note,
            l.crop_thermal_url,
            l.crop_rgb_url
        FROM module_inspection_logs l
        JOIN solar_modules m ON m.module_id = l.module_id
        JOIN solar_blocks b ON b.id = m.block_id
        JOIN solar_strings s ON s.id = m.string_id
        WHERE l.campaign_id = $1
        ORDER BY
            CASE WHEN l.qc_status = 'PENDING_QC' THEN 0 ELSE 1 END ASC,
            l.iec_coa_class DESC,
            l.temp_delta_norm_1000wm2_c DESC,
            m.mvt_id ASC
        "#,
    )
    .bind(campaign_id)
    .fetch_all(pool)
    .await
    .map_err(|e| e.to_string())?;

    let mut total_logs: i64 = 0;
    let mut coa2_log_count: i64 = 0;
    let mut coa3_log_count: i64 = 0;
    let mut pending_qc_count: i64 = 0;
    let mut auto_verified_count: i64 = 0;
    let mut human_confirmed_count: i64 = 0;
    let mut human_corrected_count: i64 = 0;
    let mut qc_rejected_count: i64 = 0;
    let mut module_max_coa = std::collections::HashMap::<String, i16>::new();
    let mut faults = Vec::with_capacity(log_rows.len());

    for r in log_rows {
        total_logs += 1;
        let coa: i16 = r.get("iec_coa_class");
        let qc: String = r.get("qc_status");
        let mod_id: String = r.get("module_id");
        match qc.as_str() {
            "PENDING_QC" => pending_qc_count += 1,
            "HUMAN_CONFIRMED" => human_confirmed_count += 1,
            "HUMAN_CORRECTED" => human_corrected_count += 1,
            "QC_REJECTED" => qc_rejected_count += 1,
            _ => auto_verified_count += 1,
        }
        if qc == "QC_REJECTED" {
            // Không đưa bản ghi lỗi giả đã bị kỹ sư QC bác bỏ vào danh mục bảo trì O&M
            continue;
        }
        module_max_coa
            .entry(mod_id.clone())
            .and_modify(|prev| {
                if coa > *prev {
                    *prev = coa;
                }
            })
            .or_insert(coa);
        if coa == 3 {
            coa3_log_count += 1;
        } else if coa == 2 {
            coa2_log_count += 1;
        }

        faults.push(report::ReportFaultRow {
            log_id: r.get("log_id"),
            mvt_id: r.get("mvt_id"),
            module_id: mod_id,
            block_code: r.get("block_code"),
            string_code: r.get("string_code"),
            row_id: r.get("row_id"),
            pin_index: r.get("pin_index"),
            fault_class: r.get("fault_class"),
            iec_coa_class: coa,
            om_priority: r.get("om_priority"),
            confidence: report::round_2(r.get::<f64, _>("confidence")),
            temp_max_c: report::round_2(r.get::<f64, _>("temp_max_c")),
            temp_median_ref_c: report::round_2(r.get::<f64, _>("temp_median_ref_c")),
            temp_delta_measured_c: report::round_2(r.get::<f64, _>("temp_delta_measured_c")),
            temp_delta_norm_1000wm2_c: report::round_2(r.get::<f64, _>("temp_delta_norm_1000wm2_c")),
            spatial_iou_label: r
                .get::<Option<f64>, _>("spatial_iou")
                .map(|v| format!("{:.3}", v))
                .unwrap_or_else(|| "N/A".to_string()),
            centroid_error_label: r
                .get::<Option<f64>, _>("centroid_error_cm")
                .map(|v| format!("{:.1} cm", v))
                .unwrap_or_else(|| "N/A".to_string()),
            hungarian_margin_label: r
                .get::<Option<f64>, _>("hungarian_margin")
                .map(|v| format!("{:.3}", v))
                .unwrap_or_else(|| "N/A".to_string()),
            anchoring_mode: r.get("anchoring_mode"),
            qc_status: qc,
            reviewer_note: r.get("reviewer_note"),
            crop_thermal_url: r.get("crop_thermal_url"),
            crop_rgb_url: r.get("crop_rgb_url"),
        });
    }

    let active_faults = coa2_log_count + coa3_log_count;
    let coa3_count = module_max_coa.values().filter(|&&v| v == 3).count() as i64;
    let coa2_count = module_max_coa.values().filter(|&&v| v == 2).count() as i64;
    let active_faulty_modules_count = module_max_coa.len() as i64;
    let coa1_estimated = (total_modules - active_faulty_modules_count).max(0);
    let (human_review_ratio_pct, online_precision_pct) = report::compute_qc_ratios(
        total_modules,
        pending_qc_count,
        auto_verified_count,
        human_confirmed_count,
        human_corrected_count,
        qc_rejected_count,
    );
    let gsd_thermal_opt: Option<f64> = c.get("gsd_thermal_cm");

    Ok(Some(report::IecReportData {
        generated_at: Utc::now().format("%Y-%m-%d %H:%M UTC").to_string(),
        plant: report::ReportPlantInfo {
            plant_code: c.get("plant_code"),
            plant_name: c.get("plant_name"),
            total_modules,
        },
        campaign: report::ReportCampaignInfo {
            campaign_id,
            campaign_name: c.get("campaign_name"),
            flight_date: flight_date.format("%Y-%m-%d %H:%M UTC").to_string(),
            uav_camera_model: c.get("uav_camera_model"),
            planned_altitude_m: c
                .get::<Option<f64>, _>("planned_altitude_m")
                .map(|v| format!("{:.1}", v))
                .unwrap_or_else(|| "N/A".to_string()),
            gsd_thermal_cm: gsd_thermal_opt
                .map(|v| format!("{:.2}", v))
                .unwrap_or_else(|| "N/A".to_string()),
            gsd_is_cell_level: gsd_thermal_opt.map(|v| v <= 3.12),
            irradiance_wm2,
            ambient_temp_c: c.get("ambient_temp_c"),
            wind_speed_ms: c.get("wind_speed_ms"),
            relative_humidity_pct: c.get("relative_humidity_pct"),
            reflected_temp_c: c.get("reflected_temp_c"),
            emissivity: c.get("emissivity"),
            status: c.get("status"),
            low_irradiance_warning: irradiance_wm2 < 600.0,
        },
        summary: report::ReportSummary {
            total_logs,
            active_faults,
            coa1_estimated,
            coa2_count,
            coa3_count,
            coa2_log_count,
            coa3_log_count,
            active_faulty_modules_count,
            pending_qc_count,
            auto_verified_count,
            human_confirmed_count,
            human_corrected_count,
            qc_rejected_count,
            human_review_ratio_pct,
            online_precision_pct,
        },
        faults,
        evidence_crops: Vec::new(),
    }))
}

/// POST /api/campaigns/{campaign_id}/report.pdf — Kết xuất biên bản IEC TS 62446-3 bằng Typst trong `tokio::task::spawn_blocking`
pub(crate) async fn export_campaign_report_pdf(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    let data = match load_campaign_report_data(&state.db_pool, campaign_id).await {
        Ok(Some(d)) => d,
        Ok(None) => {
            return AppError::NotFound("Campaign not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("export_campaign_report_pdf load_data", e).into_response();
        }
    };

    let fault_count = data.faults.len();
    let plant_code = data.plant.plant_code.clone();
    let short_id = campaign_id.to_string()[..8].to_string();
    let filename = format!("IEC_62446_3_{}_{}.pdf", plant_code, short_id);

    let template_path = resolve_templates_dir().join("iec_62446_3_report.typ");
    let crops_dir = resolve_crops_dir();

    // Giới hạn song song tiến trình OS Typst (chống DoS CPU/RAM trên VPS)
    let _pdf_permit = match state.pdf_export_semaphore.clone().acquire_owned().await {
        Ok(permit) => permit,
        Err(_) => {
            return AppError::ServiceUnavailable(
                "Hệ thống kết xuất PDF đang bận. Vui lòng thử lại sau.".to_string(),
            )
            .into_response();
        }
    };

    let render_res = tokio::task::spawn_blocking(move || {
        report::render_iec_report_pdf_blocking(data, template_path, crops_dir)
    })
    .await;

    match render_res {
        Ok(Ok((pdf_bytes, compile_ms))) => (
            StatusCode::OK,
            [
                (header::CONTENT_TYPE, "application/pdf".to_string()),
                (
                    header::CONTENT_DISPOSITION,
                    format!("attachment; filename=\"{}\"", filename),
                ),
                (
                    header::HeaderName::from_static("x-report-compile-ms"),
                    format!("{:.2}", compile_ms),
                ),
                (
                    header::HeaderName::from_static("x-report-fault-count"),
                    fault_count.to_string(),
                ),
                (
                    header::ACCESS_CONTROL_EXPOSE_HEADERS,
                    "Content-Disposition, X-Report-Compile-Ms, X-Report-Fault-Count".to_string(),
                ),
            ],
            pdf_bytes,
        )
            .into_response(),
        Ok(Err(e)) => {
            tracing::error!("export_campaign_report_pdf typst error: {}", e);
            AppError::ServiceUnavailable(
                "Không thể kết xuất báo cáo PDF lúc này. Vui lòng thử lại sau.".to_string(),
            )
            .into_response()
        }
        Err(e) => AppError::internal("export_campaign_report_pdf spawn_blocking", e).into_response(),
    }
}

/// GET /api/campaigns/{campaign_id}/report.csv — Xuất danh mục bảo trì O&M chuẩn CSV (UTF-8 BOM)
pub(crate) async fn export_campaign_report_csv(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    let data = match load_campaign_report_data(&state.db_pool, campaign_id).await {
        Ok(Some(d)) => d,
        Ok(None) => {
            return AppError::NotFound("Campaign not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("export_campaign_report_csv load_data", e).into_response();
        }
    };

    let short_id = campaign_id.to_string()[..8].to_string();
    let filename = format!("IEC_62446_3_{}_{}.csv", data.plant.plant_code, short_id);
    let csv_bytes = report::build_campaign_csv(&data);

    (
        StatusCode::OK,
        [
            (header::CONTENT_TYPE, "text/csv; charset=utf-8".to_string()),
            (
                header::CONTENT_DISPOSITION,
                format!("attachment; filename=\"{}\"", filename),
            ),
            (
                header::ACCESS_CONTROL_EXPOSE_HEADERS,
                "Content-Disposition".to_string(),
            ),
        ],
        csv_bytes,
    )
        .into_response()
}
