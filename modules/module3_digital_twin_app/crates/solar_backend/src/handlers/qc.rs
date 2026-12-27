//! Endpoint hàng đợi hậu kiểm QC (CLO2) và duyệt/điều chỉnh nhãn lỗi.

use axum::{
    extract::{Path, State},
    response::IntoResponse,
    Json,
};
use serde_json::json;
use solar_shared::{QcReviewRequest, QcStatus};
use sqlx::Row;
use uuid::Uuid;

use crate::cache::invalidate_plant_tile_cache;
use crate::errors::AppError;
use crate::handlers::plants::pg_row_to_fault_json;
use crate::report;
use crate::state::AppState;

/// PATCH /api/inspections/{log_id}/qc — Cập nhật thật DB PostGIS, trigger đồng bộ solar_modules & xóa MVT cache
pub(crate) async fn patch_inspection_qc(
    State(state): State<AppState>,
    Path(log_id): Path<Uuid>,
    Json(payload): Json<QcReviewRequest>,
) -> impl IntoResponse {
    // 1. Lấy thông tin log & plant_id trước khi sửa để biết old_module_id và xóa cache có chọn lọc
    let existing = sqlx::query(
        r#"
        SELECT l.module_id, l.campaign_id, fc.plant_id, l.om_priority, l.iec_coa_class, l.fault_class
        FROM module_inspection_logs l
        JOIN flight_campaigns fc ON fc.id = l.campaign_id
        WHERE l.id = $1
        "#,
    )
    .bind(log_id)
    .fetch_optional(&state.db_pool)
    .await;

    let existing_rec = match existing {
        Ok(Some(r)) => r,
        Ok(None) => {
            return AppError::NotFound("Inspection log not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("patch_inspection_qc lookup", e).into_response();
        }
    };

    let old_module_id: String = existing_rec.get("module_id");
    let campaign_id: Uuid = existing_rec.get("campaign_id");
    let plant_id: i32 = existing_rec.get("plant_id");
    let qc_status_str = serde_json::to_value(payload.qc_status)
        .ok()
        .and_then(|v| v.as_str().map(String::from))
        .unwrap_or_else(|| "AUTO_VERIFIED".to_string());

    let new_module_id = payload
        .corrected_module_id
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty() && matches!(payload.qc_status, QcStatus::HumanCorrected))
        .unwrap_or(&old_module_id)
        .to_string();

    if new_module_id != old_module_id {
        let same_plant = sqlx::query_scalar::<_, bool>(
            "SELECT EXISTS(SELECT 1 FROM solar_modules WHERE module_id = $1 AND plant_id = $2)",
        )
        .bind(&new_module_id)
        .bind(plant_id)
        .fetch_one(&state.db_pool)
        .await;

        match same_plant {
            Ok(true) => {}
            Ok(false) => {
                return AppError::BadRequest(format!(
                    "module_id '{}' không tồn tại hoặc không thuộc cùng nhà máy với chiến dịch hiện tại.",
                    new_module_id
                ))
                .into_response();
            }
            Err(e) => {
                tracing::error!("QC same-plant validation query failed: {}", e);
                return AppError::Internal("Lỗi kiểm tra hợp lệ module_id trên CSDL.".to_string())
                    .into_response();
            }
        }
    }

    let update_res = sqlx::query(
        r#"
        UPDATE module_inspection_logs
        SET module_id = $1,
            qc_status = $2,
            reviewer_note = COALESCE($3, reviewer_note),
            updated_at = NOW()
        WHERE id = $4
        "#,
    )
    .bind(&new_module_id)
    .bind(&qc_status_str)
    .bind(&payload.reviewer_note)
    .bind(log_id)
    .execute(&state.db_pool)
    .await;

    if let Err(e) = update_res {
        tracing::warn!("QC update validation error for log {}: {}", log_id, e);
        return AppError::BadRequest(
            "Không thể cập nhật QC: module_id không hợp lệ hoặc vi phạm ràng buộc dữ liệu."
                .to_string(),
        )
        .into_response();
    }

    // Xóa có chọn lọc cache Vector Tiles của đúng nhà máy vừa cập nhật
    invalidate_plant_tile_cache(&state.tile_cache, Some(plant_id));

    // Truy vấn trạng thái mới nhất của các module bị ảnh hưởng để client đồng bộ ngay feature-state WebGL
    let affected_ids: Vec<String> = if new_module_id != old_module_id {
        vec![old_module_id.clone(), new_module_id.clone()]
    } else {
        vec![new_module_id.clone()]
    };

    // Truy vấn trạng thái hiệu lực của các module bị ảnh hưởng TRONG CHÍNH `campaign_id` này
    // (đảm bảo đúng cả khi duyệt QC trên đợt bay lịch sử lẫn đợt bay mới nhất)
    let mod_rows = sqlx::query(
        r#"
        SELECT
            m.mvt_id,
            m.module_id,
            COALESCE(top_log.iec_coa_class, 1::SMALLINT) AS eff_coa_class,
            COALESCE(top_log.fault_class, 'NORMAL') AS eff_fault_class,
            COALESCE(top_log.om_priority, 'LOW') AS eff_om_priority,
            COALESCE(
                top_log.qc_status,
                CASE
                    WHEN m.module_id = $4 AND $4 <> $5 THEN 'AUTO_VERIFIED'
                    ELSE $3
                END
            ) AS eff_qc_status
        FROM solar_modules m
        LEFT JOIN LATERAL (
            SELECT l.iec_coa_class, l.fault_class, l.om_priority, l.qc_status
            FROM module_inspection_logs l
            WHERE l.campaign_id = $2
              AND l.module_id = m.module_id
              AND l.qc_status <> 'QC_REJECTED'
            ORDER BY l.iec_coa_class DESC,
                     CASE l.fault_class
                         WHEN 'ModuleOpenCircuit' THEN 4
                         WHEN 'Bypass' THEN 3
                         WHEN 'MultiHotSpot' THEN 2
                         ELSE 1
                     END DESC,
                     l.temp_delta_measured_c DESC
            LIMIT 1
        ) top_log ON TRUE
        WHERE m.module_id = ANY($1)
        "#,
    )
    .bind(&affected_ids)
    .bind(campaign_id)
    .bind(&qc_status_str)
    .bind(&old_module_id)
    .bind(&new_module_id)
    .fetch_all(&state.db_pool)
    .await
    .unwrap_or_default();

    let affected_modules: Vec<serde_json::Value> = mod_rows
        .iter()
        .map(|r| pg_row_to_fault_json(r, "eff_", true))
        .collect();

    Json(json!({
        "log_id": log_id,
        "qc_status": payload.qc_status,
        "corrected_module_id": payload.corrected_module_id,
        "affected_modules": affected_modules
    }))
    .into_response()
}

/// GET /api/campaigns/{campaign_id}/qc_queue — Hàng đợi hậu kiểm QC (CLO2) kèm tọa độ bay tới từng tấm
pub(crate) async fn get_campaign_qc_queue(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    let camp_row = sqlx::query(
        r#"
        SELECT
            (SELECT COUNT(*) FROM solar_modules m WHERE m.plant_id = fc.plant_id) AS total_modules
        FROM flight_campaigns fc
        WHERE fc.id = $1
        "#,
    )
    .bind(campaign_id)
    .fetch_optional(&state.db_pool)
    .await;

    let total_modules: i64 = match camp_row {
        Ok(Some(r)) => r.get("total_modules"),
        Ok(None) => {
            return AppError::NotFound("Campaign not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("get_campaign_qc_queue camp_row", e).into_response();
        }
    };

    let rows = sqlx::query(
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
            l.temp_delta_norm_1000wm2_c,
            l.hungarian_margin,
            l.anchoring_mode,
            l.qc_status,
            ST_X(ST_Transform(m.centroid_geom, 4326)) AS lon,
            ST_Y(ST_Transform(m.centroid_geom, 4326)) AS lat
        FROM module_inspection_logs l
        JOIN solar_modules m ON m.module_id = l.module_id
        JOIN solar_blocks b ON b.id = m.block_id
        JOIN solar_strings s ON s.id = m.string_id
        WHERE l.campaign_id = $1
        ORDER BY
            CASE l.qc_status
                WHEN 'PENDING_QC' THEN 0
                WHEN 'AUTO_VERIFIED' THEN 1
                WHEN 'HUMAN_CORRECTED' THEN 2
                WHEN 'HUMAN_CONFIRMED' THEN 3
                ELSE 4
            END ASC,
            l.iec_coa_class DESC,
            l.temp_delta_norm_1000wm2_c DESC
        "#,
    )
    .bind(campaign_id)
    .fetch_all(&state.db_pool)
    .await;

    let recs = match rows {
        Ok(v) => v,
        Err(e) => {
            return AppError::internal("get_campaign_qc_queue logs", e).into_response();
        }
    };

    let mut total_logs: i64 = 0;
    let mut pending_qc_count: i64 = 0;
    let mut auto_verified_count: i64 = 0;
    let mut human_confirmed_count: i64 = 0;
    let mut human_corrected_count: i64 = 0;
    let mut qc_rejected_count: i64 = 0;
    let mut items = Vec::with_capacity(recs.len());

    for r in recs {
        total_logs += 1;
        let qc: String = r.get("qc_status");
        match qc.as_str() {
            "PENDING_QC" => pending_qc_count += 1,
            "HUMAN_CONFIRMED" => human_confirmed_count += 1,
            "HUMAN_CORRECTED" => human_corrected_count += 1,
            "QC_REJECTED" => qc_rejected_count += 1,
            _ => auto_verified_count += 1,
        }
        items.push(report::QcQueueItem {
            log_id: r.get("log_id"),
            mvt_id: r.get("mvt_id"),
            module_id: r.get("module_id"),
            block_code: r.get("block_code"),
            string_code: r.get("string_code"),
            row_id: r.get("row_id"),
            pin_index: r.get("pin_index"),
            fault_class: r.get("fault_class"),
            iec_coa_class: r.get("iec_coa_class"),
            om_priority: r.get("om_priority"),
            confidence: r.get("confidence"),
            temp_delta_norm_1000wm2_c: r.get("temp_delta_norm_1000wm2_c"),
            hungarian_margin: r.get("hungarian_margin"),
            anchoring_mode: r.get("anchoring_mode"),
            qc_status: qc,
            lon: r.get("lon"),
            lat: r.get("lat"),
        });
    }

    let (human_review_ratio_pct, online_precision_pct) = report::compute_qc_ratios(
        total_modules,
        pending_qc_count,
        auto_verified_count,
        human_confirmed_count,
        human_corrected_count,
        qc_rejected_count,
    );

    Json(report::QcQueueResponse {
        campaign_id,
        summary: report::QcQueueSummary {
            total_logs,
            total_modules,
            pending_qc_count,
            auto_verified_count,
            human_confirmed_count,
            human_corrected_count,
            qc_rejected_count,
            human_review_ratio_pct,
            online_precision_pct,
        },
        items,
    })
    .into_response()
}
