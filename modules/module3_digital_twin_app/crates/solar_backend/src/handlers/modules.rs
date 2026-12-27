//! Endpoint tìm kiếm nhanh tấm pin và hồ sơ chi tiết 5 phần cho Right Inspector Drawer.

use axum::{
    extract::{Path, Query, State},
    response::IntoResponse,
    Json,
};
use chrono::Utc;
use serde_json::json;
use sqlx::Row;
use uuid::Uuid;

use crate::errors::AppError;
use crate::handlers::plants::resolve_plant_id;
use crate::state::{AppState, ModuleDetailQuery, ModuleSearchQuery};

/// GET /api/modules/search?plant_key=...&q=... — Tìm kiếm nhanh module_id / block / string
pub(crate) async fn search_modules(
    State(state): State<AppState>,
    Query(params): Query<ModuleSearchQuery>,
) -> impl IntoResponse {
    let q_trimmed = params.q.trim();
    if q_trimmed.is_empty() {
        return Json(json!({ "items": [] })).into_response();
    }

    let pattern = format!("%{}%", q_trimmed);
    let plant_id_opt = match params.plant_key.as_deref() {
        Some(k) if !k.trim().is_empty() => resolve_plant_id(&state, k).await,
        _ => None,
    };

    let rows = sqlx::query(
        r#"
        WITH matched_modules AS (
            SELECT m.module_id
            FROM solar_modules m
            WHERE ($1::INT IS NULL OR m.plant_id = $1)
              AND m.module_id ILIKE $2
            UNION
            SELECT m.module_id
            FROM solar_modules m
            JOIN solar_blocks b ON b.id = m.block_id
            WHERE ($1::INT IS NULL OR m.plant_id = $1)
              AND b.block_code ILIKE $2
            UNION
            SELECT m.module_id
            FROM solar_modules m
            JOIN solar_strings s ON s.id = m.string_id
            WHERE ($1::INT IS NULL OR m.plant_id = $1)
              AND s.string_code ILIKE $2
        )
        SELECT
            m.mvt_id,
            m.module_id,
            m.plant_id,
            p.plant_code,
            b.block_code,
            s.string_code,
            m.row_id,
            m.pin_index,
            m.current_health_status,
            m.current_coa_class,
            ST_X(ST_Transform(m.centroid_geom, 4326)) AS lon,
            ST_Y(ST_Transform(m.centroid_geom, 4326)) AS lat
        FROM matched_modules mm
        JOIN solar_modules m ON m.module_id = mm.module_id
        JOIN solar_plants p ON p.id = m.plant_id
        JOIN solar_blocks b ON b.id = m.block_id
        JOIN solar_strings s ON s.id = m.string_id
        ORDER BY m.current_coa_class DESC, m.module_id
        LIMIT 25
        "#,
    )
    .bind(plant_id_opt)
    .bind(&pattern)
    .fetch_all(&state.db_pool)
    .await;

    match rows {
        Ok(recs) => {
            let items: Vec<serde_json::Value> = recs
                .into_iter()
                .map(|r| {
                    json!({
                        "mvt_id": r.get::<i64, _>("mvt_id"),
                        "module_id": r.get::<String, _>("module_id"),
                        "plant_code": r.get::<String, _>("plant_code"),
                        "block_code": r.get::<String, _>("block_code"),
                        "string_code": r.get::<String, _>("string_code"),
                        "row_id": r.get::<i16, _>("row_id"),
                        "pin_index": r.get::<i32, _>("pin_index"),
                        "current_health_status": r.get::<String, _>("current_health_status"),
                        "current_coa_class": r.get::<i16, _>("current_coa_class"),
                        "lon": r.get::<f64, _>("lon"),
                        "lat": r.get::<f64, _>("lat"),
                    })
                })
                .collect();
            Json(json!({ "items": items })).into_response()
        }
        Err(e) => AppError::internal("search_modules", e).into_response(),
    }
}

/// GET /api/modules/{module_id}/detail — Hồ sơ chi tiết 5 phần cho Right Inspector Drawer
pub(crate) async fn get_module_detail(
    State(state): State<AppState>,
    Path(module_id): Path<String>,
    Query(params): Query<ModuleDetailQuery>,
) -> impl IntoResponse {
    let mod_row = if let Ok(parsed_mvt_id) = module_id.parse::<i64>() {
        sqlx::query(
            r#"
            SELECT
                m.mvt_id,
                m.module_id,
                m.plant_id,
                p.plant_code,
                b.block_code,
                s.string_code,
                m.row_id,
                m.pin_index,
                m.is_distorted_recovered,
                m.current_health_status,
                m.current_coa_class,
                ST_X(ST_Transform(m.centroid_geom, 4326)) AS lon,
                ST_Y(ST_Transform(m.centroid_geom, 4326)) AS lat
            FROM solar_modules m
            JOIN solar_plants p ON p.id = m.plant_id
            JOIN solar_blocks b ON b.id = m.block_id
            JOIN solar_strings s ON s.id = m.string_id
            WHERE m.mvt_id = $1
            LIMIT 1
            "#,
        )
        .bind(parsed_mvt_id)
        .fetch_optional(&state.db_pool)
        .await
    } else {
        sqlx::query(
            r#"
            SELECT
                m.mvt_id,
                m.module_id,
                m.plant_id,
                p.plant_code,
                b.block_code,
                s.string_code,
                m.row_id,
                m.pin_index,
                m.is_distorted_recovered,
                m.current_health_status,
                m.current_coa_class,
                ST_X(ST_Transform(m.centroid_geom, 4326)) AS lon,
                ST_Y(ST_Transform(m.centroid_geom, 4326)) AS lat
            FROM solar_modules m
            JOIN solar_plants p ON p.id = m.plant_id
            JOIN solar_blocks b ON b.id = m.block_id
            JOIN solar_strings s ON s.id = m.string_id
            WHERE m.module_id = $1
            LIMIT 1
            "#,
        )
        .bind(&module_id)
        .fetch_optional(&state.db_pool)
        .await
    };

    let mod_rec = match mod_row {
        Ok(Some(r)) => r,
        Ok(None) => {
            return AppError::NotFound("Module not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("get_module_detail", e).into_response();
        }
    };

    let resolved_module_id: String = mod_rec.get("module_id");
    let resolved_plant_id: i32 = mod_rec.get("plant_id");

    // Truy vấn log kiểm tra tương ứng campaign_id (hoặc khóa chặt về đợt bay mới nhất MAX(flight_date)
    // của nhà máy khi campaign_id = NULL để tránh rò rỉ lỗi lịch sử của tấm đã lành),
    // ưu tiên bản ghi chưa bị QC_REJECTED và sắp xếp theo đúng thứ tự mức độ nghiêm trọng của 02_triggers.sql.
    let log_row = sqlx::query(
        r#"
        SELECT
            l.id AS log_id,
            l.campaign_id,
            fc.campaign_name,
            fc.irradiance_wm2,
            fc.emissivity,
            fc.wind_speed_ms,
            fc.ambient_temp_c,
            fc.relative_humidity_pct,
            fc.reflected_temp_c,
            l.observation_count,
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
            l.reviewer_note,
            l.crop_rgb_url,
            l.crop_thermal_url,
            l.bbox_thermal_px,
            l.updated_at
        FROM module_inspection_logs l
        JOIN flight_campaigns fc ON fc.id = l.campaign_id
        WHERE l.module_id = $1
          AND (
              ($2::UUID IS NOT NULL AND l.campaign_id = $2)
              OR (
                  $2::UUID IS NULL
                  AND l.campaign_id = (
                      SELECT fc_latest.id
                      FROM flight_campaigns fc_latest
                      WHERE fc_latest.plant_id = $3
                        AND fc_latest.status NOT IN ('PENDING', 'FAILED')
                        AND (
                            fc_latest.status = 'COMPLETED'
                            OR EXISTS (
                                SELECT 1 FROM module_inspection_logs l2 WHERE l2.campaign_id = fc_latest.id
                            )
                        )
                      ORDER BY fc_latest.flight_date DESC, fc_latest.created_at DESC
                      LIMIT 1
                  )
              )
          )
        ORDER BY
            CASE WHEN l.qc_status = 'QC_REJECTED' THEN 1 ELSE 0 END ASC,
            l.iec_coa_class DESC,
            CASE l.fault_class
                WHEN 'ModuleOpenCircuit' THEN 4
                WHEN 'Bypass' THEN 3
                WHEN 'MultiHotSpot' THEN 2
                ELSE 1
            END DESC,
            l.temp_delta_measured_c DESC,
            l.updated_at DESC
        LIMIT 1
        "#,
    )
    .bind(&resolved_module_id)
    .bind(params.campaign_id)
    .bind(resolved_plant_id)
    .fetch_optional(&state.db_pool)
    .await
    .ok()
    .flatten();

    let latest_log = log_row.map(|r| {
        let updated_at: chrono::DateTime<Utc> = r.get("updated_at");
        json!({
            "log_id": r.get::<Uuid, _>("log_id"),
            "campaign_id": r.get::<Uuid, _>("campaign_id"),
            "campaign_name": r.get::<String, _>("campaign_name"),
            "irradiance_wm2": r.get::<f64, _>("irradiance_wm2"),
            "emissivity": r.get::<f64, _>("emissivity"),
            "wind_speed_ms": r.get::<f64, _>("wind_speed_ms"),
            "ambient_temp_c": r.get::<f64, _>("ambient_temp_c"),
            "relative_humidity_pct": r.get::<f64, _>("relative_humidity_pct"),
            "reflected_temp_c": r.get::<f64, _>("reflected_temp_c"),
            "observation_count": r.get::<i16, _>("observation_count"),
            "fault_class": r.get::<String, _>("fault_class"),
            "iec_coa_class": r.get::<i16, _>("iec_coa_class"),
            "om_priority": r.get::<String, _>("om_priority"),
            "confidence": r.get::<f64, _>("confidence"),
            "temp_max_c": r.get::<f64, _>("temp_max_c"),
            "temp_median_ref_c": r.get::<f64, _>("temp_median_ref_c"),
            "temp_delta_measured_c": r.get::<f64, _>("temp_delta_measured_c"),
            "temp_delta_norm_1000wm2_c": r.get::<f64, _>("temp_delta_norm_1000wm2_c"),
            "spatial_iou": r.get::<Option<f64>, _>("spatial_iou"),
            "centroid_error_cm": r.get::<Option<f64>, _>("centroid_error_cm"),
            "hungarian_margin": r.get::<Option<f64>, _>("hungarian_margin"),
            "anchoring_mode": r.get::<String, _>("anchoring_mode"),
            "qc_status": r.get::<String, _>("qc_status"),
            "reviewer_note": r.get::<Option<String>, _>("reviewer_note"),
            "crop_rgb_url": r.get::<Option<String>, _>("crop_rgb_url"),
            "crop_thermal_url": r.get::<Option<String>, _>("crop_thermal_url"),
            "bbox_thermal_px": r.get::<serde_json::Value, _>("bbox_thermal_px"),
            "updated_at": updated_at.to_rfc3339(),
        })
    });

    // Lịch sử lỗi qua các đợt bay của module này
    let history_rows = sqlx::query(
        r#"
        SELECT
            l.id AS log_id,
            l.campaign_id,
            fc.campaign_name,
            fc.flight_date,
            l.fault_class,
            l.iec_coa_class,
            l.temp_delta_norm_1000wm2_c,
            l.qc_status
        FROM module_inspection_logs l
        JOIN flight_campaigns fc ON fc.id = l.campaign_id
        WHERE l.module_id = $1
        ORDER BY fc.flight_date DESC
        LIMIT 10
        "#,
    )
    .bind(&resolved_module_id)
    .fetch_all(&state.db_pool)
    .await
    .unwrap_or_default();

    let history: Vec<serde_json::Value> = history_rows
        .into_iter()
        .map(|r| {
            let dt: chrono::DateTime<Utc> = r.get("flight_date");
            json!({
                "log_id": r.get::<Uuid, _>("log_id"),
                "campaign_id": r.get::<Uuid, _>("campaign_id"),
                "campaign_name": r.get::<String, _>("campaign_name"),
                "flight_date": dt.to_rfc3339(),
                "fault_class": r.get::<String, _>("fault_class"),
                "iec_coa_class": r.get::<i16, _>("iec_coa_class"),
                "temp_delta_norm_1000wm2_c": r.get::<f64, _>("temp_delta_norm_1000wm2_c"),
                "qc_status": r.get::<String, _>("qc_status"),
            })
        })
        .collect();

    Json(json!({
        "module": {
            "mvt_id": mod_rec.get::<i64, _>("mvt_id"),
            "module_id": resolved_module_id,
            "plant_code": mod_rec.get::<String, _>("plant_code"),
            "block_code": mod_rec.get::<String, _>("block_code"),
            "string_code": mod_rec.get::<String, _>("string_code"),
            "row_id": mod_rec.get::<i16, _>("row_id"),
            "pin_index": mod_rec.get::<i32, _>("pin_index"),
            "is_distorted_recovered": mod_rec.get::<bool, _>("is_distorted_recovered"),
            "current_health_status": mod_rec.get::<String, _>("current_health_status"),
            "current_coa_class": mod_rec.get::<i16, _>("current_coa_class"),
            "lon": mod_rec.get::<f64, _>("lon"),
            "lat": mod_rec.get::<f64, _>("lat"),
        },
        "inspection": latest_log,
        "history": history
    }))
    .into_response()
}
