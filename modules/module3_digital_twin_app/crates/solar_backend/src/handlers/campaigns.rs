//! Endpoint quản lý chiến dịch bay, chạy thử mock 10 cặp ảnh và lấy trạng thái lỗi cho WebGL.

use axum::{
    extract::{Path, State},
    http::StatusCode,
    response::IntoResponse,
    Json,
};
use chrono::Utc;
use redis::AsyncCommands;
use serde_json::json;
use sqlx::Row;
use uuid::Uuid;

use crate::cache::load_strip_qc_diagnostics;
use crate::config::QUEUE_STRIP_JOBS;
use crate::errors::AppError;
use crate::handlers::plants::{fetch_plant_rows, pg_row_to_fault_json, resolve_plant_id};
use crate::state::{AppState, CreateCampaignRequest, MockRunRequest};

/// POST /api/campaigns/mock_run_10pairs (Tuần 3 - Đầu việc 3.3)
/// Tạo 1 chiến dịch bay mẫu trong PostGIS (`flight_campaigns` + 10 cặp ảnh trong `raw_image_pairs`)
/// rồi thực hiện `RPUSH queue:solargis:strip_inspection_jobs` đẩy Job sang Python Worker.
pub(crate) async fn trigger_mock_run_10pairs(
    State(state): State<AppState>,
    Json(req): Json<MockRunRequest>,
) -> impl IntoResponse {
    let plant_code = req.plant_code.unwrap_or_else(|| "TN19".to_string()).to_uppercase();
    let Some(plant_id) = resolve_plant_id(&state, &plant_code).await else {
        return (StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response();
    };

    let campaign_id = Uuid::new_v4();
    let job_id = Uuid::new_v4();
    let pair_count = req.pair_count.unwrap_or(10).clamp(1, 50);
    let irradiance = req.irradiance_wm2.unwrap_or(845.0);
    let campaign_name = req
        .campaign_name
        .unwrap_or_else(|| format!("Mock E2E {} ({} pairs)", plant_code, pair_count));
    let strip_id = format!("{}_MOCK_31M_STRIP_01", plant_code);

    // 1. Tạo bản ghi chiến dịch bay trong bảng `flight_campaigns`
    let insert_camp = sqlx::query(
        r#"
        INSERT INTO flight_campaigns (
            id, plant_id, campaign_name, flight_date, uav_camera_model,
            planned_altitude_m, recorded_altitude_m, gsd_rgb_cm, gsd_thermal_cm,
            irradiance_wm2, ambient_temp_c, wind_speed_ms,
            relative_humidity_pct, reflected_temp_c, emissivity, status
        )
        VALUES (
            $1, $2, $3, NOW(), 'DJI_ZH20T',
            31.0, 30.9, 0.92, 2.75,
            $4, 32.5, 2.8,
            68.0, 5.0, 0.85, 'PROCESSING'
        )
        "#,
    )
    .bind(campaign_id)
    .bind(plant_id)
    .bind(&campaign_name)
    .bind(irradiance)
    .execute(&state.db_pool)
    .await;

    if let Err(e) = insert_camp {
        return AppError::internal("trigger_mock_run_10pairs insert_campaign", e).into_response();
    }

    // 2. Tạo 10 cặp ảnh mẫu trong bảng `raw_image_pairs` & dựng payload JSON theo Mục 4.2 DATA_CONTRACT.md
    let mut image_pairs_json = Vec::with_capacity(pair_count);
    for idx in 1..=pair_count {
        let pair_id = Uuid::new_v4();
        let rgb_path = format!("/app/data/raw/{}/mock/DJI_20260411_{:04}_W.JPG", plant_code, idx);
        let thermal_path = format!("/app/data/raw/{}/mock/DJI_20260411_{:04}_T.JPG", plant_code, idx);
        let x_utm = 265429.0 + (idx as f64) * 4.5;
        let y_utm = 1263838.0;

        if let Err(e) = sqlx::query(
            r#"
            INSERT INTO raw_image_pairs (
                id, campaign_id, strip_id, strip_sequence_idx,
                rgb_path, thermal_path, recorded_agl_m, lrf_target_distance_m,
                gimbal_yaw, gimbal_pitch, rtk_fix_flag,
                dewarp_applied_in_camera, camera_center_geom
            )
            VALUES (
                $1, $2, $3, $4,
                $5, $6, 30.9, 31.1,
                -89.4, -90.0, 50,
                TRUE, ST_SetSRID(ST_MakePoint($7, $8), 32649)
            )
            "#,
        )
        .bind(pair_id)
        .bind(campaign_id)
        .bind(&strip_id)
        .bind(idx as i32)
        .bind(&rgb_path)
        .bind(&thermal_path)
        .bind(x_utm)
        .bind(y_utm)
        .execute(&state.db_pool)
        .await
        {
            return AppError::internal("trigger_mock_run_10pairs:insert_raw_pair", e).into_response();
        }

        image_pairs_json.push(json!({
            "image_pair_id": pair_id,
            "strip_sequence_idx": idx,
            "rgb_path": rgb_path,
            "thermal_path": thermal_path,
            "gps_x_utm": x_utm,
            "gps_y_utm": y_utm,
            "recorded_agl_m": 30.9,
            "lrf_target_distance_m": 31.1,
            "gimbal_yaw": -89.4,
            "gimbal_pitch": -90.0,
            "rtk_fix_flag": 50,
            "dewarp_applied_in_camera": true,
            "dewarp_params": null
        }));
    }

    let job_payload = json!({
        "job_id": job_id,
        "campaign_id": campaign_id,
        "plant_id": plant_id,
        "plant_code": plant_code,
        "uav_camera_model": "DJI_ZH20T",
        "strip_id": strip_id,
        "is_final_strip": true,
        "env_params": {
            "irradiance_wm2": irradiance,
            "wind_speed_ms": 2.8,
            "ambient_temp_c": 32.5,
            "relative_humidity_pct": 68.0,
            "reflected_temp_c": 5.0,
            "emissivity": 0.85
        },
        "image_pairs": image_pairs_json
    });

    // 3. Đẩy Job vào hàng đợi Redis `queue:solargis:strip_inspection_jobs`
    match state.redis_client.get_multiplexed_async_connection().await {
        Ok(mut conn) => {
            let push_res: redis::RedisResult<i64> =
                conn.rpush(QUEUE_STRIP_JOBS, job_payload.to_string()).await;
            match push_res {
                Ok(queue_len) => (
                    StatusCode::ACCEPTED,
                    Json(json!({
                        "status": "QUEUED",
                        "job_id": job_id,
                        "campaign_id": campaign_id,
                        "plant_code": plant_code,
                        "strip_id": strip_id,
                        "pair_count": pair_count,
                        "redis_queue": QUEUE_STRIP_JOBS,
                        "queue_length": queue_len,
                        "iec_irradiance_warning": irradiance < 600.0,
                        "queued_at": Utc::now()
                    })),
                )
                    .into_response(),
                Err(e) => AppError::internal("trigger_mock_run_10pairs redis RPUSH", e).into_response(),
            }
        }
        Err(e) => {
            tracing::warn!("Redis unavailable in mock_run_10pairs: {}", e);
            AppError::ServiceUnavailable("Dịch vụ hàng đợi Redis hiện chưa sẵn sàng.".to_string())
                .into_response()
        }
    }
}

/// GET /api/campaigns/{campaign_id}/fault_states
/// Tính đúng cờ `is_latest` từ đợt bay hợp lệ mới nhất (bỏ qua đợt PENDING/FAILED rỗng)
pub(crate) async fn get_campaign_fault_states(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    // 1. Lấy thông tin chiến dịch bay & xác định chính xác xem có phải đợt bay hợp lệ mới nhất không
    let camp_row = sqlx::query(
        r#"
        SELECT
            c.irradiance_wm2,
            COALESCE(
                c.id = (
                    SELECT fc.id
                    FROM flight_campaigns fc
                    WHERE fc.plant_id = c.plant_id
                      AND fc.status NOT IN ('PENDING', 'FAILED')
                      AND (
                          fc.status = 'COMPLETED'
                          OR EXISTS (
                              SELECT 1 FROM module_inspection_logs l WHERE l.campaign_id = fc.id
                          )
                      )
                    ORDER BY fc.flight_date DESC, fc.created_at DESC
                    LIMIT 1
                ),
                FALSE
            ) AS is_latest
        FROM flight_campaigns c
        WHERE c.id = $1
        "#,
    )
    .bind(campaign_id)
    .fetch_optional(&state.db_pool)
    .await;

    let (irradiance_wm2, is_latest) = match camp_row {
        Ok(Some(r)) => (
            r.try_get::<f64, _>("irradiance_wm2").unwrap_or(850.0),
            r.try_get::<bool, _>("is_latest").unwrap_or(false),
        ),
        Ok(None) => {
            return AppError::NotFound("Campaign not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("get_campaign_fault_states camp_row", e).into_response();
        }
    };

    // 2. Truy vấn DISTINCT ON (m.mvt_id) đảm bảo mỗi tấm pin chỉ trả về đúng 1 lỗi nghiêm trọng nhất
    let rows = sqlx::query(
        r#"
        SELECT DISTINCT ON (m.mvt_id)
            m.mvt_id,
            l.fault_class,
            l.iec_coa_class,
            l.om_priority,
            l.qc_status
        FROM module_inspection_logs l
        JOIN solar_modules m ON m.module_id = l.module_id
        WHERE l.campaign_id = $1 AND l.qc_status <> 'QC_REJECTED'
        ORDER BY
            m.mvt_id ASC,
            l.iec_coa_class DESC,
            CASE l.fault_class
                WHEN 'ModuleOpenCircuit' THEN 4
                WHEN 'Bypass' THEN 3
                WHEN 'MultiHotSpot' THEN 2
                ELSE 1
            END DESC,
            l.temp_delta_measured_c DESC
        "#,
    )
    .bind(campaign_id)
    .fetch_all(&state.db_pool)
    .await;

    let faults: Vec<serde_json::Value> = match rows {
        Ok(recs) => recs.iter().map(|r| pg_row_to_fault_json(r, "", false)).collect(),
        Err(e) => {
            return AppError::internal("get_campaign_fault_states query", e).into_response();
        }
    };

    let qc_diag = load_strip_qc_diagnostics(&state, campaign_id).await;

    (
        StatusCode::OK,
        Json(json!({
            "campaign_id": campaign_id,
            "is_latest": is_latest,
            "irradiance_wm2": irradiance_wm2,
            "faults": faults,
            "unmatched_observations_count": qc_diag.unmatched_observations_count,
            "mean_aisle_intrusion_rate": qc_diag.mean_aisle_intrusion_rate,
            "aisle_intrusion_warning": qc_diag.aisle_intrusion_warning,
            "strip_qc_warning": qc_diag.strip_qc_warning
        })),
    )
        .into_response()
}

/// DELETE /api/plants/{plant_key}/campaigns/empty — Dọn các đợt bay test trống (PENDING/PROCESSING, 0 lỗi)
pub(crate) async fn delete_empty_campaigns(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return (StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response();
    };

    let res = sqlx::query(
        r#"
        DELETE FROM flight_campaigns fc
        WHERE fc.plant_id = $1
          AND (
              fc.status = 'PENDING'
              OR (fc.status = 'PROCESSING' AND fc.created_at < NOW() - INTERVAL '60 minutes')
          )
          AND NOT EXISTS (
              SELECT 1 FROM module_inspection_logs l WHERE l.campaign_id = fc.id
          )
        "#,
    )
    .bind(plant_id)
    .execute(&state.db_pool)
    .await;

    match res {
        Ok(done) => Json(json!({
            "plant_key": plant_key,
            "deleted_count": done.rows_affected()
        }))
        .into_response(),
        Err(e) => AppError::internal("delete_empty_campaigns", e).into_response(),
    }
}

/// GET /api/plants/{plant_key}/campaigns
pub(crate) async fn list_plant_campaigns(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    const SQL: &str = r#"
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
            COUNT(l.id) FILTER (WHERE l.qc_status <> 'QC_REJECTED') AS fault_count,
            COUNT(l.id) FILTER (WHERE l.iec_coa_class = 2 AND l.qc_status <> 'QC_REJECTED') AS coa2_count,
            COUNT(l.id) FILTER (WHERE l.iec_coa_class = 3 AND l.qc_status <> 'QC_REJECTED') AS coa3_count,
            COUNT(l.id) FILTER (WHERE l.qc_status = 'PENDING_QC') AS pending_qc_count
        FROM flight_campaigns fc
        LEFT JOIN module_inspection_logs l ON l.campaign_id = fc.id
        WHERE fc.plant_id = $1
        GROUP BY fc.id
        ORDER BY fc.flight_date DESC
        LIMIT 30
    "#;
    let (_plant_id, recs) = match fetch_plant_rows(&state, &plant_key, SQL, "list_plant_campaigns").await {
        Ok(r) => r,
        Err(resp) => return *resp,
    };
    let items: Vec<serde_json::Value> = recs
        .into_iter()
        .map(|r| {
            let dt: chrono::DateTime<Utc> = r.get("flight_date");
            json!({
                "id": r.get::<Uuid, _>("id"),
                "campaign_name": r.get::<String, _>("campaign_name"),
                        "flight_date": dt.to_rfc3339(),
                        "uav_camera_model": r.get::<String, _>("uav_camera_model"),
                        "planned_altitude_m": r.get::<Option<f64>, _>("planned_altitude_m"),
                        "gsd_thermal_cm": r.get::<Option<f64>, _>("gsd_thermal_cm"),
                        "irradiance_wm2": r.get::<f64, _>("irradiance_wm2"),
                        "ambient_temp_c": r.get::<f64, _>("ambient_temp_c"),
                        "wind_speed_ms": r.get::<f64, _>("wind_speed_ms"),
                        "relative_humidity_pct": r.get::<f64, _>("relative_humidity_pct"),
                        "reflected_temp_c": r.get::<f64, _>("reflected_temp_c"),
                        "emissivity": r.get::<f64, _>("emissivity"),
                        "status": r.get::<String, _>("status"),
                        "fault_count": r.get::<i64, _>("fault_count"),
                        "coa2_count": r.get::<i64, _>("coa2_count"),
                        "coa3_count": r.get::<i64, _>("coa3_count"),
                        "pending_qc_count": r.get::<i64, _>("pending_qc_count"),
                    })
                })
                .collect();
    Json(json!({ "plant_key": plant_key, "campaigns": items })).into_response()
}

/// POST /api/campaigns — Khởi tạo đợt bay kiểm tra UAV mới kèm 4 tham số DJI Thermal SDK (dirp)
pub(crate) async fn create_campaign(
    State(state): State<AppState>,
    Json(payload): Json<CreateCampaignRequest>,
) -> impl IntoResponse {
    let Some(plant_id) = resolve_plant_id(&state, &payload.plant_code).await else {
        return (StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response();
    };

    let camera = match payload.uav_camera_model.as_deref() {
        Some("DJI_M2EA") => "DJI_M2EA",
        Some("DJI_P1") => "DJI_P1",
        _ => "DJI_ZH20T",
    };
    let altitude_m = payload.planned_altitude_m.unwrap_or(35.0).clamp(15.0, 200.0);
    // Tính GSD theo thông số quang học từng cảm biến (DATA_CONTRACT.md §2.1):
    // - DJI_ZH20T: f_th = 13.5mm, p = 12um -> 12/135 = 0.08889 cm/px/m; RGB ~ 0.0297 cm/px/m
    // - DJI_M2EA : f_th =  9.0mm, p = 12um -> 12/90  = 0.13333 cm/px/m; RGB ~ 0.0194 cm/px/m
    // - DJI_P1   : Chỉ chụp RGB trực giao (không có cảm biến nhiệt), RGB ~ 0.0125 cm/px/m
    let (gsd_thermal_cm, gsd_rgb_cm) = match camera {
        "DJI_M2EA" => (
            ((altitude_m * (12.0 / 90.0)) * 100.0).round() / 100.0,
            ((altitude_m * 0.0194) * 100.0).round() / 100.0,
        ),
        "DJI_P1" => (
            0.0,
            ((altitude_m * 0.0125) * 100.0).round() / 100.0,
        ),
        _ => (
            ((altitude_m * (12.0 / 135.0)) * 100.0).round() / 100.0,
            ((altitude_m * 0.0297) * 100.0).round() / 100.0,
        ),
    };
    let emissivity = payload.emissivity.clamp(0.10, 1.00);
    let humidity = payload.relative_humidity_pct.clamp(20.0, 100.0);
    if !payload.irradiance_wm2.is_finite() || payload.irradiance_wm2 <= 0.0 {
        return AppError::BadRequest(
            "Bức xạ mặt trời irradiance_wm2 phải là số thực dương hợp lệ (> 0).".to_string(),
        )
        .into_response();
    }
    let low_irradiance_warning = payload.irradiance_wm2 < 600.0;

    let campaign_id = Uuid::new_v4();
    let flight_date = payload.flight_date.unwrap_or_else(Utc::now);
    let res = sqlx::query(
        r#"
        INSERT INTO flight_campaigns (
            id, plant_id, campaign_name, flight_date, uav_camera_model,
            planned_altitude_m, gsd_rgb_cm, gsd_thermal_cm,
            irradiance_wm2, ambient_temp_c, wind_speed_ms,
            relative_humidity_pct, reflected_temp_c, emissivity, status
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, 'PENDING')
        "#,
    )
    .bind(campaign_id)
    .bind(plant_id)
    .bind(payload.campaign_name.trim())
    .bind(flight_date)
    .bind(camera)
    .bind(altitude_m)
    .bind(gsd_rgb_cm)
    .bind(gsd_thermal_cm)
    .bind(payload.irradiance_wm2)
    .bind(payload.ambient_temp_c)
    .bind(payload.wind_speed_ms)
    .bind(humidity)
    .bind(payload.reflected_temp_c)
    .bind(emissivity)
    .execute(&state.db_pool)
    .await;

    match res {
        Ok(_) => (
            StatusCode::CREATED,
            Json(json!({
                "campaign_id": campaign_id,
                "plant_code": payload.plant_code,
                "campaign_name": payload.campaign_name.trim(),
                "flight_date": flight_date.to_rfc3339(),
                "uav_camera_model": camera,
                "gsd_thermal_cm": gsd_thermal_cm,
                "low_irradiance_warning": low_irradiance_warning,
                "status": "PENDING"
            })),
        )
            .into_response(),
        Err(e) => AppError::internal("create_campaign", e).into_response(),
    }
}
