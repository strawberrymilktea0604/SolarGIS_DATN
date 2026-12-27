//! Endpoint chỉ đọc xuất mẫu đã thẩm định (`HUMAN_CONFIRMED`/`HUMAN_CORRECTED`) cho Active Learning.

use axum::{
    extract::{Path, Query, State},
    http::{header, StatusCode},
    response::IntoResponse,
    Json,
};
use solar_shared::ThermalFaultClass;
use sqlx::Row;
use uuid::Uuid;

use crate::cache::load_strip_qc_diagnostics;
use crate::domain::yolo_export::{
    build_al_yolo_txt_export, extract_filename_from_path, format_yolo_label_from_bbox_json,
    AlDatasetExportQuery, AlDatasetExportResponse, AlDatasetExportSample,
};
use crate::errors::AppError;
use crate::state::AppState;

/// GET /api/campaigns/{campaign_id}/al_dataset_export — Điểm nối read-only cho nhánh 7.0B Active Learning
/// Xuất các bản ghi đã được kỹ sư thẩm định (HUMAN_CONFIRMED, HUMAN_CORRECTED) mà không sửa ERD 7 bảng.
pub(crate) async fn export_campaign_al_dataset(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
    Query(query): Query<AlDatasetExportQuery>,
) -> impl IntoResponse {
    let fmt = query
        .format
        .as_deref()
        .map(|s| s.trim().to_ascii_lowercase())
        .filter(|s| !s.is_empty())
        .unwrap_or_else(|| "json".to_string());

    let camp_row = sqlx::query(
        r#"
        SELECT
            fc.campaign_name,
            fc.uav_camera_model,
            fc.flight_date,
            fc.irradiance_wm2,
            p.plant_code
        FROM flight_campaigns fc
        JOIN solar_plants p ON p.id = fc.plant_id
        WHERE fc.id = $1
        "#,
    )
    .bind(campaign_id)
    .fetch_optional(&state.db_pool)
    .await;

    let camp = match camp_row {
        Ok(Some(r)) => r,
        Ok(None) => {
            return AppError::NotFound("Campaign not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("export_campaign_al_dataset campaign", e).into_response();
        }
    };

    let rows = sqlx::query(
        r#"
        SELECT
            l.id AS log_id,
            l.module_id,
            m.mvt_id,
            l.fault_class,
            l.iec_coa_class,
            l.qc_status,
            l.confidence,
            l.temp_delta_measured_c,
            l.temp_delta_norm_1000wm2_c,
            l.hungarian_margin,
            l.anchoring_mode,
            l.crop_rgb_url,
            l.crop_thermal_url,
            rp.rgb_path AS raw_rgb_path,
            rp.thermal_path AS raw_thermal_path,
            l.bbox_thermal_px,
            l.reviewer_note,
            l.updated_at
        FROM module_inspection_logs l
        JOIN solar_modules m ON m.module_id = l.module_id
        LEFT JOIN raw_image_pairs rp ON rp.id = l.best_image_pair_id
        WHERE l.campaign_id = $1
          AND l.qc_status IN ('HUMAN_CONFIRMED', 'HUMAN_CORRECTED')
        ORDER BY l.updated_at DESC, l.id ASC
        "#,
    )
    .bind(campaign_id)
    .fetch_all(&state.db_pool)
    .await;

    let recs = match rows {
        Ok(v) => v,
        Err(e) => {
            return AppError::internal("export_campaign_al_dataset logs", e).into_response();
        }
    };

    let mean_aisle_intrusion_rate = load_strip_qc_diagnostics(&state, campaign_id)
        .await
        .mean_aisle_intrusion_rate;

    let mut human_confirmed_count = 0usize;
    let mut human_corrected_count = 0usize;
    let mut samples = Vec::with_capacity(recs.len());

    for r in recs {
        let fault_class: String = r.get("fault_class");
        let qc_status: String = r.get("qc_status");
        match qc_status.as_str() {
            "HUMAN_CONFIRMED" => human_confirmed_count += 1,
            "HUMAN_CORRECTED" => human_corrected_count += 1,
            _ => {}
        }
        let yolo_class_id = ThermalFaultClass::from_db_str(&fault_class).map(|c| c.yolo_class_id());
        let bbox_thermal_px: serde_json::Value = r.get("bbox_thermal_px");
        let yolo_label_line =
            yolo_class_id.and_then(|cid| format_yolo_label_from_bbox_json(cid, &bbox_thermal_px));
        let crop_thermal_url: Option<String> = r.get("crop_thermal_url");
        let raw_thermal_path: Option<String> = r.get("raw_thermal_path");
        let thermal_filename = extract_filename_from_path(raw_thermal_path.as_deref())
            .or_else(|| extract_filename_from_path(crop_thermal_url.as_deref()));

        samples.push(AlDatasetExportSample {
            log_id: r.get("log_id"),
            module_id: r.get("module_id"),
            mvt_id: r.get("mvt_id"),
            fault_class,
            yolo_class_id,
            iec_coa_class: r.get("iec_coa_class"),
            qc_status,
            confidence: r.get("confidence"),
            temp_delta_measured_c: r.get("temp_delta_measured_c"),
            temp_delta_norm_1000wm2_c: r.get("temp_delta_norm_1000wm2_c"),
            hungarian_margin: r.get("hungarian_margin"),
            anchoring_mode: r.get("anchoring_mode"),
            crop_rgb_url: r.get("crop_rgb_url"),
            crop_thermal_url,
            raw_rgb_path: r.get("raw_rgb_path"),
            raw_thermal_path,
            thermal_filename,
            aisle_intrusion_rate: mean_aisle_intrusion_rate,
            bbox_thermal_px,
            yolo_label_line,
            reviewer_note: r.get("reviewer_note"),
            updated_at: r.get("updated_at"),
        });
    }

    let plant_code: String = camp.get("plant_code");
    let export_format = if fmt == "yolo" || fmt == "yolo_txt" {
        "yolo_txt".to_string()
    } else {
        "json".to_string()
    };

    let resp = AlDatasetExportResponse {
        schema_version: "solargis.al_export.v1",
        campaign_id,
        campaign_name: camp.get("campaign_name"),
        plant_code: plant_code.clone(),
        uav_camera_model: camp.get("uav_camera_model"),
        flight_date: camp.get("flight_date"),
        irradiance_wm2: camp.get("irradiance_wm2"),
        export_format: export_format.clone(),
        included_qc_statuses: ["HUMAN_CONFIRMED", "HUMAN_CORRECTED"],
        class_map: [
            "SingleHotSpot",
            "MultiHotSpot",
            "Bypass",
            "ModuleOpenCircuit",
        ],
        total_samples: samples.len(),
        human_confirmed_count,
        human_corrected_count,
        mean_aisle_intrusion_rate,
        samples,
    };

    if export_format == "yolo_txt" {
        let short_id = campaign_id.to_string()[..8].to_string();
        let filename = format!("AL_YOLO_Labels_{}_{}.txt", plant_code, short_id);
        let body = build_al_yolo_txt_export(&resp);
        return (
            StatusCode::OK,
            [
                (header::CONTENT_TYPE, "text/plain; charset=utf-8".to_string()),
                (
                    header::CONTENT_DISPOSITION,
                    format!("attachment; filename=\"{}\"", filename),
                ),
                (
                    header::ACCESS_CONTROL_EXPOSE_HEADERS,
                    "Content-Disposition".to_string(),
                ),
            ],
            body,
        )
            .into_response();
    }

    (StatusCode::OK, Json(resp)).into_response()
}
