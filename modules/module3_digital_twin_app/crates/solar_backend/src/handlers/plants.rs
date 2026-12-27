//! Endpoint nhà máy, thống kê phân cấp Block/String và truy vấn mẫu mã `mvt_id`.

use axum::{
    extract::{Path, State},
    http::StatusCode,
    response::{IntoResponse, Response},
    Json,
};
use serde_json::json;
use solar_shared::{IecCoaClass, OmPriority, QcStatus, ThermalFaultClass};
use sqlx::Row;

use crate::errors::AppError;
use crate::state::{AppState, PlantItem};

pub(crate) async fn list_plants(State(state): State<AppState>) -> impl IntoResponse {
    let rows = sqlx::query(
        r#"
        SELECT
            p.id,
            p.plant_code,
            p.plant_name,
            p.capacity_mwp,
            p.pmtiles_url,
            ST_X(ST_Transform(ST_Centroid(p.boundary_geom), 4326)) AS center_lon,
            ST_Y(ST_Transform(ST_Centroid(p.boundary_geom), 4326)) AS center_lat,
            (SELECT COUNT(*) FROM solar_modules m WHERE m.plant_id = p.id) AS total_modules
        FROM solar_plants p
        ORDER BY p.id
        "#,
    )
    .fetch_all(&state.db_pool)
    .await;

    match rows {
        Ok(records) => {
            let plants: Vec<PlantItem> = records
                .into_iter()
                .map(|r| PlantItem {
                    id: r.get("id"),
                    plant_code: r.get("plant_code"),
                    plant_name: r.get("plant_name"),
                    capacity_mwp: r.get("capacity_mwp"),
                    pmtiles_url: r.get("pmtiles_url"),
                    center_lon: r.try_get("center_lon").unwrap_or(108.851834),
                    center_lat: r.try_get("center_lat").unwrap_or(11.424010),
                    total_modules: r.try_get("total_modules").unwrap_or(0),
                })
                .collect();
            (StatusCode::OK, Json(json!({ "plants": plants }))).into_response()
        }
        Err(e) => AppError::internal("list_plants", e).into_response(),
    }
}

/// Giải mã nhanh `plant_key` ('TN19', 'BIM2', 'TNDL', 'TT12' hoặc số '1'..'4') sang `plant_id` số nguyên
pub(crate) async fn resolve_plant_id(state: &AppState, plant_key: &str) -> Option<i32> {
    if let Ok(num) = plant_key.parse::<i32>() {
        return Some(num);
    }
    let key_upper = plant_key.to_uppercase();
    if let Ok(guard) = state.plant_id_map.read() {
        if let Some(&id) = guard.get(&key_upper) {
            return Some(id);
        }
    }
    let row = sqlx::query("SELECT id FROM solar_plants WHERE UPPER(plant_code) = $1 LIMIT 1")
        .bind(&key_upper)
        .fetch_optional(&state.db_pool)
        .await
        .ok()??;
    let id: i32 = row.get("id");
    if let Ok(mut guard) = state.plant_id_map.write() {
        guard.insert(key_upper, id);
    }
    Some(id)
}

/// Truy vấn danh sách bản ghi theo `plant_key` (dùng chung để tránh lặp boilerplate resolve_plant_id + fetch_all)
pub(crate) async fn fetch_plant_rows(
    state: &AppState,
    plant_key: &str,
    sql: &str,
    ctx: &'static str,
) -> Result<(i32, Vec<sqlx::postgres::PgRow>), Box<Response>> {
    let Some(plant_id) = resolve_plant_id(state, plant_key).await else {
        return Err(Box::new((StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response()));
    };
    let rows = sqlx::query(sql)
        .bind(plant_id)
        .fetch_all(&state.db_pool)
        .await
        .map_err(|e| Box::new(AppError::internal(ctx, e).into_response()))?;
    Ok((plant_id, rows))
}

pub(crate) fn pg_row_to_fault_json(r: &sqlx::postgres::PgRow, col_prefix: &str, include_module_id: bool) -> serde_json::Value {
    let fault_col = if col_prefix.is_empty() { "fault_class".to_string() } else { format!("{col_prefix}fault_class") };
    let coa_col = if col_prefix.is_empty() { "iec_coa_class".to_string() } else { format!("{col_prefix}coa_class") };
    let prio_col = if col_prefix.is_empty() { "om_priority".to_string() } else { format!("{col_prefix}om_priority") };
    let qc_col = if col_prefix.is_empty() { "qc_status".to_string() } else { format!("{col_prefix}qc_status") };
    let mut obj = serde_json::Map::new();
    obj.insert("mvt_id".into(), json!(r.get::<i64, _>("mvt_id")));
    if include_module_id {
        obj.insert("module_id".into(), json!(r.get::<String, _>("module_id")));
    }
    obj.insert("fault_class".into(), json!(r.get::<String, _>(fault_col.as_str())));
    obj.insert("iec_coa_class".into(), json!(r.get::<i16, _>(coa_col.as_str())));
    obj.insert("om_priority".into(), json!(r.get::<String, _>(prio_col.as_str())));
    obj.insert("qc_status".into(), json!(r.get::<String, _>(qc_col.as_str())));
    serde_json::Value::Object(obj)
}

/// GET /api/plants/{plant_key}/sample_fault_mvt_ids
pub(crate) async fn get_sample_fault_mvt_ids(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    const SQL: &str = r#"
        SELECT mvt_id, module_id
        FROM solar_modules
        WHERE plant_id = $1 AND (pin_index % 37 = 0 OR is_distorted_recovered = TRUE)
        ORDER BY mvt_id
        LIMIT 120
    "#;
    let (plant_id, recs) = match fetch_plant_rows(&state, &plant_key, SQL, "get_sample_fault_mvt_ids").await {
        Ok(r) => r,
        Err(resp) => return *resp,
    };
    let faults: Vec<serde_json::Value> = recs
        .into_iter()
        .enumerate()
        .map(|(idx, r)| {
            let mvt_id: i64 = r.get("mvt_id");
            let module_id: String = r.get("module_id");
            let (fault_cls, coa, prio) = if idx % 3 == 0 {
                        (ThermalFaultClass::Bypass, IecCoaClass::Coa3SafetyRelevant as i16, OmPriority::HIGH)
                    } else if idx % 5 == 0 {
                        (ThermalFaultClass::ModuleOpenCircuit, IecCoaClass::Coa3SafetyRelevant as i16, OmPriority::HIGH)
                    } else {
                        (ThermalFaultClass::SingleHotSpot, IecCoaClass::Coa2ThermalAbnormality as i16, OmPriority::MEDIUM)
                    };
                    json!({
                        "mvt_id": mvt_id,
                        "module_id": module_id,
                        "fault_class": fault_cls,
                        "iec_coa_class": coa,
                        "om_priority": prio,
                        "qc_status": QcStatus::AutoVerified
                    })
                })
                .collect();

    (
        StatusCode::OK,
        Json(json!({
            "plant_key": plant_key.to_uppercase(),
            "plant_id": plant_id,
            "sample_count": faults.len(),
            "faults": faults
        })),
    )
        .into_response()
}

/// GET /api/plants/{plant_key}/blocks_summary — Cây phân cấp Block / String / Lỗi
/// Tách 2 CTE độc lập (`string_stats` và `module_stats`) để loại bỏ tích Đề-các SQL.
pub(crate) async fn get_blocks_summary(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return AppError::NotFound("Plant not found".to_string()).into_response();
    };

    let rows = sqlx::query(
        r#"
        WITH string_stats AS (
            SELECT
                s.block_id,
                COUNT(*)::BIGINT AS string_count
            FROM solar_strings s
            JOIN solar_blocks b ON b.id = s.block_id
            WHERE b.plant_id = $1
            GROUP BY s.block_id
        ),
        module_stats AS (
            SELECT
                m.block_id,
                COUNT(*)::BIGINT AS module_count,
                COUNT(*) FILTER (WHERE m.current_coa_class = 2)::BIGINT AS coa2_count,
                COUNT(*) FILTER (WHERE m.current_coa_class = 3)::BIGINT AS coa3_count
            FROM solar_modules m
            WHERE m.plant_id = $1
            GROUP BY m.block_id
        )
        SELECT
            b.block_code,
            COALESCE(ss.string_count, 0) AS string_count,
            COALESCE(ms.module_count, 0) AS module_count,
            COALESCE(ms.coa2_count, 0) AS coa2_count,
            COALESCE(ms.coa3_count, 0) AS coa3_count,
            COALESCE(ST_X(ST_Transform(ST_Centroid(b.geom), 4326)), 0.0) AS center_lon,
            COALESCE(ST_Y(ST_Transform(ST_Centroid(b.geom), 4326)), 0.0) AS center_lat
        FROM solar_blocks b
        LEFT JOIN string_stats ss ON ss.block_id = b.id
        LEFT JOIN module_stats ms ON ms.block_id = b.id
        WHERE b.plant_id = $1
        ORDER BY b.block_code
        "#,
    )
    .bind(plant_id)
    .fetch_all(&state.db_pool)
    .await;

    match rows {
        Ok(recs) => {
            let blocks: Vec<serde_json::Value> = recs
                .into_iter()
                .map(|r| {
                    json!({
                        "block_code": r.get::<String, _>("block_code"),
                        "string_count": r.get::<i64, _>("string_count"),
                        "module_count": r.get::<i64, _>("module_count"),
                        "coa2_count": r.get::<i64, _>("coa2_count"),
                        "coa3_count": r.get::<i64, _>("coa3_count"),
                        "center_lon": r.get::<f64, _>("center_lon"),
                        "center_lat": r.get::<f64, _>("center_lat"),
                    })
                })
                .collect();
            Json(json!({ "plant_key": plant_key, "blocks": blocks })).into_response()
        }
        Err(e) => AppError::internal("get_blocks_summary", e).into_response(),
    }
}
