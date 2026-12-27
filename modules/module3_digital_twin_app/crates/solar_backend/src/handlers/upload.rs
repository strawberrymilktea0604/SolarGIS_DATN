//! Endpoint upload streaming đa luồng cặp ảnh RGB/Nhiệt và đẩy job sang Redis Queue.

use axum::{
    extract::{Multipart, Path, State},
    http::StatusCode,
    response::IntoResponse,
    Json,
};
use redis::AsyncCommands;
use serde_json::json;
use sqlx::{PgPool, Row};
use std::{sync::Arc, time::Instant};
use tokio::io::AsyncWriteExt;
use uuid::Uuid;

use crate::config::{MAX_UPLOAD_FILE_BYTES, MAX_XMP_HEAD_BYTES, QUEUE_STRIP_JOBS};
use crate::domain::xmp::{
    classify_uav_filename, is_valid_jpeg_magic, parse_bool_flag, parse_dji_xmp_metadata,
    sanitize_upload_filename, ProcessedUploadFile,
};
use crate::errors::AppError;
use crate::state::AppState;

struct CampaignUploadContext {
    plant_id: i32,
    plant_code: String,
    camera_model: String,
    default_agl: f64,
    irradiance_wm2: f64,
    wind_speed_ms: f64,
    ambient_temp_c: f64,
    relative_humidity_pct: f64,
    reflected_temp_c: f64,
    emissivity: f64,
    center_lon: f64,
    center_lat: f64,
}

type UploadPairMap =
    std::collections::BTreeMap<String, (Option<ProcessedUploadFile>, Option<ProcessedUploadFile>)>;

struct ParsedMultipartUpload {
    strip_id_opt: Option<String>,
    dispatch_redis: bool,
    is_final_strip: bool,
    uploaded_files: usize,
    pair_map: UploadPairMap,
    written_paths: Vec<std::path::PathBuf>,
}

async fn fetch_campaign_upload_context(
    pool: &PgPool,
    campaign_id: Uuid,
) -> Result<Option<CampaignUploadContext>, sqlx::Error> {
    let camp_row = sqlx::query(
        r#"
        SELECT
            fc.plant_id,
            p.plant_code,
            fc.uav_camera_model,
            COALESCE(fc.planned_altitude_m, 35.0) AS planned_altitude_m,
            fc.irradiance_wm2,
            fc.wind_speed_ms,
            fc.ambient_temp_c,
            fc.relative_humidity_pct,
            fc.reflected_temp_c,
            fc.emissivity,
            COALESCE(ST_X(ST_Transform(ST_Centroid(p.boundary_geom), 4326)), 108.851834) AS center_lon,
            COALESCE(ST_Y(ST_Transform(ST_Centroid(p.boundary_geom), 4326)), 11.424010) AS center_lat
        FROM flight_campaigns fc
        JOIN solar_plants p ON p.id = fc.plant_id
        WHERE fc.id = $1
        "#,
    )
    .bind(campaign_id)
    .fetch_optional(pool)
    .await?;

    Ok(camp_row.map(|camp_rec| CampaignUploadContext {
        plant_id: camp_rec.get("plant_id"),
        plant_code: camp_rec.get("plant_code"),
        camera_model: camp_rec.get("uav_camera_model"),
        default_agl: camp_rec.get("planned_altitude_m"),
        irradiance_wm2: camp_rec.get("irradiance_wm2"),
        wind_speed_ms: camp_rec.get("wind_speed_ms"),
        ambient_temp_c: camp_rec.get("ambient_temp_c"),
        relative_humidity_pct: camp_rec.get("relative_humidity_pct"),
        reflected_temp_c: camp_rec.get("reflected_temp_c"),
        emissivity: camp_rec.get("emissivity"),
        center_lon: camp_rec.get("center_lon"),
        center_lat: camp_rec.get("center_lat"),
    }))
}

async fn cleanup_saved_upload_files(paths: &[std::path::PathBuf]) {
    for p in paths {
        let _ = tokio::fs::remove_file(p).await;
    }
}

async fn stream_multipart_field_to_disk(
    mut field: axum::extract::multipart::Field<'_>,
    file_path: &std::path::Path,
) -> Result<(Vec<u8>, usize), String> {
    let mut file = tokio::fs::File::create(file_path)
        .await
        .map_err(|e| format!("Không thể tạo tệp lưu trữ: {}", e))?;
    let mut head_buf = Vec::with_capacity(MAX_XMP_HEAD_BYTES.min(65_536));
    let mut total_bytes: usize = 0;
    let mut magic_checked = false;

    while let Some(chunk) = field
        .chunk()
        .await
        .map_err(|e| format!("Lỗi đọc luồng multipart: {}", e))?
    {
        total_bytes = total_bytes.saturating_add(chunk.len());
        if total_bytes > MAX_UPLOAD_FILE_BYTES {
            drop(file);
            let _ = tokio::fs::remove_file(file_path).await;
            return Err(format!(
                "Tệp vượt quá giới hạn {} MB cho phép.",
                MAX_UPLOAD_FILE_BYTES / (1024 * 1024)
            ));
        }

        if head_buf.len() < MAX_XMP_HEAD_BYTES {
            let need = (MAX_XMP_HEAD_BYTES - head_buf.len()).min(chunk.len());
            head_buf.extend_from_slice(&chunk[..need]);
        }

        if !magic_checked && head_buf.len() >= 3 {
            magic_checked = true;
            if !is_valid_jpeg_magic(&head_buf) {
                drop(file);
                let _ = tokio::fs::remove_file(file_path).await;
                return Err("Không đúng chữ ký JPEG (yêu cầu 0xFF 0xD8 0xFF)".to_string());
            }
        }

        if let Err(e) = file.write_all(&chunk).await {
            drop(file);
            let _ = tokio::fs::remove_file(file_path).await;
            return Err(format!("Lỗi ghi đĩa khi stream ảnh: {}", e));
        }
    }

    if !is_valid_jpeg_magic(&head_buf) {
        drop(file);
        let _ = tokio::fs::remove_file(file_path).await;
        return Err("Tệp rỗng hoặc không đúng định dạng JPEG".to_string());
    }

    file.flush()
        .await
        .map_err(|e| format!("Lỗi flush tệp xuống đĩa: {}", e))?;
    Ok((head_buf, total_bytes))
}

async fn parse_upload_multipart(
    mut multipart: Multipart,
    target_dir: &std::path::Path,
    default_agl: f64,
    camera_model: &str,
) -> Result<ParsedMultipartUpload, String> {
    let mut strip_id_opt: Option<String> = None;
    let mut dispatch_redis = true;
    let mut is_final_strip = true;
    let sem = Arc::new(tokio::sync::Semaphore::new(16));
    let mut handles = Vec::new();
    let mut written_paths: Vec<std::path::PathBuf> = Vec::new();
    let mut uploaded_files: usize = 0;

    loop {
        let field = match multipart.next_field().await {
            Ok(Some(f)) => f,
            Ok(None) => break,
            Err(e) => {
                cleanup_saved_upload_files(&written_paths).await;
                tracing::warn!("parse_upload_multipart stream error: {}", e);
                return Err("Lỗi đọc luồng multipart upload. Vui lòng kiểm tra kết nối và thử lại.".to_string());
            }
        };
        let field_name = field.name().unwrap_or("").to_string();
        if let Some(raw_fname) = field.file_name().map(str::to_string) {
            let safe_name = sanitize_upload_filename(&raw_fname);
            let file_path = target_dir.join(&safe_name);
            let (head_buf, _total_bytes) =
                match stream_multipart_field_to_disk(field, &file_path).await {
                    Ok(res) => res,
                    Err(reason) => {
                        cleanup_saved_upload_files(&written_paths).await;
                        tracing::warn!("parse_upload_multipart rejected file '{}': {}", safe_name, reason);
                        let client_msg = if reason.contains("JPEG") || reason.contains("rỗng") || reason.contains("giới hạn") {
                            format!("Tệp '{}' không hợp lệ: {}", safe_name, reason)
                        } else {
                            format!("Không thể lưu tệp '{}' lên máy chủ.", safe_name)
                        };
                        return Err(client_msg);
                    }
                };

            written_paths.push(file_path.clone());
            uploaded_files += 1;
            let permit = Arc::clone(&sem);
            let (stem, is_thermal) = classify_uav_filename(&safe_name);
            let cam_clone = camera_model.to_string();

            handles.push(tokio::spawn(async move {
                let _guard = permit.acquire().await.ok()?;
                let meta = parse_dji_xmp_metadata(&head_buf, default_agl, &cam_clone, is_thermal);
                let saved_path = file_path
                    .to_string_lossy()
                    .replace('\\', "/")
                    .trim_start_matches("//?/")
                    .to_string();
                Some(ProcessedUploadFile {
                    stem,
                    is_thermal,
                    saved_path,
                    meta,
                })
            }));
            continue;
        }

        let Ok(text) = field.text().await else {
            continue;
        };
        match field_name.as_str() {
            "strip_id" => {
                let trimmed = text.trim().to_string();
                if !trimmed.is_empty() {
                    strip_id_opt = Some(trimmed);
                }
            }
            "dispatch_redis" => dispatch_redis = parse_bool_flag(&text),
            "is_final_strip" => is_final_strip = parse_bool_flag(&text),
            _ => {}
        }
    }

    let mut pair_map = UploadPairMap::new();
    for h in handles {
        if let Ok(Some(item)) = h.await {
            let entry = pair_map.entry(item.stem.clone()).or_insert((None, None));
            if item.is_thermal {
                entry.1 = Some(item);
            } else {
                entry.0 = Some(item);
            }
        }
    }

    Ok(ParsedMultipartUpload {
        strip_id_opt,
        dispatch_redis,
        is_final_strip,
        uploaded_files,
        pair_map,
        written_paths,
    })
}

async fn persist_image_pairs(
    pool: &PgPool,
    campaign_id: Uuid,
    strip_id: &str,
    new_status: &str,
    center_lon: f64,
    center_lat: f64,
    pair_map: UploadPairMap,
) -> Result<(Vec<serde_json::Value>, usize, usize), String> {
    let mut tx = pool.begin().await.map_err(|e| e.to_string())?;
    // Nối tiếp strip_sequence_idx cho các lô thuộc cùng 01 strip_id duy nhất
    let seq_offset: i32 = sqlx::query_scalar(
        "SELECT COALESCE(MAX(strip_sequence_idx), 0) FROM raw_image_pairs WHERE campaign_id = $1 AND strip_id = $2",
    )
    .bind(campaign_id)
    .bind(strip_id)
    .fetch_one(&mut *tx)
    .await
    .map_err(|e| format!("Lỗi đọc strip_sequence_idx offset: {}", e))?;

    let mut image_pairs_json = Vec::with_capacity(pair_map.len());
    let mut dewarp_applied_count: usize = 0;
    let mut rtk_fixed_count: usize = 0;

    for (idx, (_stem, (rgb_opt, thm_opt))) in pair_map.into_iter().enumerate() {
        let seq_idx = seq_offset + (idx as i32) + 1;
        let pair_id = Uuid::new_v4();
        let ref_meta = rgb_opt
            .as_ref()
            .map(|f| &f.meta)
            .or_else(|| thm_opt.as_ref().map(|f| &f.meta))
            .expect("pair has at least one file");

        let rgb_path = rgb_opt
            .as_ref()
            .map(|f| f.saved_path.clone())
            .or_else(|| thm_opt.as_ref().map(|f| f.saved_path.clone()))
            .unwrap_or_default();
        let thermal_path = thm_opt.as_ref().map(|f| f.saved_path.clone());

        let lon = ref_meta.gps_lon.unwrap_or(center_lon + (idx as f64) * 0.00004);
        let lat = ref_meta.gps_lat.unwrap_or(center_lat);
        if ref_meta.dewarp_applied_in_camera {
            dewarp_applied_count += 1;
        }
        if ref_meta.rtk_fix_flag == 50 {
            rtk_fixed_count += 1;
        }

        let row = sqlx::query(
            r#"
            INSERT INTO raw_image_pairs (
                id, campaign_id, strip_id, strip_sequence_idx,
                rgb_path, thermal_path, recorded_agl_m, lrf_target_distance_m,
                gimbal_yaw, gimbal_pitch, rtk_fix_flag,
                dewarp_applied_in_camera, dewarp_params, camera_center_geom
            )
            VALUES (
                $1, $2, $3, $4,
                $5, $6, $7, $8,
                $9, $10, $11,
                $12, $13, ST_Transform(ST_SetSRID(ST_MakePoint($14, $15), 4326), 32649)
            )
            RETURNING ST_X(camera_center_geom) AS gps_x_utm, ST_Y(camera_center_geom) AS gps_y_utm
            "#,
        )
        .bind(pair_id)
        .bind(campaign_id)
        .bind(strip_id)
        .bind(seq_idx)
        .bind(&rgb_path)
        .bind(&thermal_path)
        .bind(ref_meta.recorded_agl_m)
        .bind(ref_meta.lrf_target_distance_m)
        .bind(ref_meta.gimbal_yaw)
        .bind(ref_meta.gimbal_pitch)
        .bind(ref_meta.rtk_fix_flag)
        .bind(ref_meta.dewarp_applied_in_camera)
        .bind(&ref_meta.dewarp_params)
        .bind(lon)
        .bind(lat)
        .fetch_one(&mut *tx)
        .await
        .map_err(|e| format!("Lỗi ghi raw_image_pairs: {}", e))?;

        let gps_x_utm: f64 = row.get("gps_x_utm");
        let gps_y_utm: f64 = row.get("gps_y_utm");

        image_pairs_json.push(json!({
            "image_pair_id": pair_id,
            "strip_sequence_idx": seq_idx,
            "rgb_path": rgb_path,
            "thermal_path": thermal_path,
            "gps_x_utm": gps_x_utm,
            "gps_y_utm": gps_y_utm,
            "recorded_agl_m": ref_meta.recorded_agl_m,
            "lrf_target_distance_m": ref_meta.lrf_target_distance_m,
            "gimbal_yaw": ref_meta.gimbal_yaw,
            "gimbal_pitch": ref_meta.gimbal_pitch,
            "rtk_fix_flag": ref_meta.rtk_fix_flag,
            "dewarp_applied_in_camera": ref_meta.dewarp_applied_in_camera,
            "dewarp_params": ref_meta.dewarp_params
        }));
    }

    sqlx::query("UPDATE flight_campaigns SET status = $1 WHERE id = $2")
        .bind(new_status)
        .bind(campaign_id)
        .execute(&mut *tx)
        .await
        .map_err(|e| e.to_string())?;

    tx.commit().await.map_err(|e| e.to_string())?;
    Ok((image_pairs_json, dewarp_applied_count, rtk_fixed_count))
}

async fn fetch_all_strip_pairs_json(
    pool: &PgPool,
    campaign_id: Uuid,
    strip_id: &str,
) -> Result<Vec<serde_json::Value>, sqlx::Error> {
    let rows = sqlx::query(
        r#"
        SELECT
            id,
            strip_sequence_idx,
            rgb_path,
            thermal_path,
            ST_X(camera_center_geom) AS gps_x_utm,
            ST_Y(camera_center_geom) AS gps_y_utm,
            recorded_agl_m,
            lrf_target_distance_m,
            gimbal_yaw,
            gimbal_pitch,
            rtk_fix_flag,
            dewarp_applied_in_camera,
            dewarp_params
        FROM raw_image_pairs
        WHERE campaign_id = $1 AND strip_id = $2
        ORDER BY strip_sequence_idx ASC
        "#,
    )
    .bind(campaign_id)
    .bind(strip_id)
    .fetch_all(pool)
    .await?;

    Ok(rows
        .into_iter()
        .map(|r| {
            json!({
                "image_pair_id": r.get::<Uuid, _>("id"),
                "strip_sequence_idx": r.get::<i32, _>("strip_sequence_idx"),
                "rgb_path": r.get::<String, _>("rgb_path"),
                "thermal_path": r.get::<Option<String>, _>("thermal_path"),
                "gps_x_utm": r.get::<f64, _>("gps_x_utm"),
                "gps_y_utm": r.get::<f64, _>("gps_y_utm"),
                "recorded_agl_m": r.get::<Option<f64>, _>("recorded_agl_m"),
                "lrf_target_distance_m": r.get::<Option<f64>, _>("lrf_target_distance_m"),
                "gimbal_yaw": r.get::<Option<f64>, _>("gimbal_yaw"),
                "gimbal_pitch": r.get::<Option<f64>, _>("gimbal_pitch"),
                "rtk_fix_flag": r.get::<Option<i16>, _>("rtk_fix_flag"),
                "dewarp_applied_in_camera": r.get::<bool, _>("dewarp_applied_in_camera"),
                "dewarp_params": r.get::<Option<serde_json::Value>, _>("dewarp_params")
            })
        })
        .collect())
}

async fn dispatch_strip_job_to_redis(
    redis_client: &redis::Client,
    campaign_id: Uuid,
    ctx: &CampaignUploadContext,
    strip_id: &str,
    is_final_strip: bool,
    image_pairs_json: &[serde_json::Value],
) -> usize {
    let job_payload = json!({
        "job_id": Uuid::new_v4(),
        "campaign_id": campaign_id,
        "plant_id": ctx.plant_id,
        "plant_code": ctx.plant_code,
        "uav_camera_model": ctx.camera_model,
        "strip_id": strip_id,
        "is_final_strip": is_final_strip,
        "env_params": {
            "irradiance_wm2": ctx.irradiance_wm2,
            "wind_speed_ms": ctx.wind_speed_ms,
            "ambient_temp_c": ctx.ambient_temp_c,
            "relative_humidity_pct": ctx.relative_humidity_pct,
            "reflected_temp_c": ctx.reflected_temp_c,
            "emissivity": ctx.emissivity
        },
        "image_pairs": image_pairs_json
    });

    if let Ok(mut conn) = redis_client.get_multiplexed_async_connection().await {
        let push_res: redis::RedisResult<i64> =
            conn.rpush(QUEUE_STRIP_JOBS, job_payload.to_string()).await;
        if push_res.is_ok() {
            return 1;
        }
    }
    0
}

/// POST /api/campaigns/{campaign_id}/upload — Luồng tải lên đa luồng cặp ảnh _W.JPG & _T.JPG
/// Bóc tách bất đồng bộ EXIF/XMP bằng Tokio, ghi bảng `raw_image_pairs` & đẩy Job sang Redis Queue
pub(crate) async fn upload_campaign_images(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
    multipart: Multipart,
) -> impl IntoResponse {
    let t0 = Instant::now();

    let ctx = match fetch_campaign_upload_context(&state.db_pool, campaign_id).await {
        Ok(Some(c)) => c,
        Ok(None) => {
            return AppError::NotFound("Campaign not found".to_string()).into_response();
        }
        Err(e) => {
            return AppError::internal("upload_campaign_images fetch_ctx", e).into_response();
        }
    };

    let upload_root = std::env::var("UPLOAD_DIR").unwrap_or_else(|_| {
        if std::path::Path::new("/app/data").exists() {
            "/app/data/uploads".to_string()
        } else {
            "../../data/uploads".to_string()
        }
    });
    let raw_target_dir = std::path::PathBuf::from(&upload_root)
        .join(&ctx.plant_code)
        .join(campaign_id.to_string());
    if let Err(e) = tokio::fs::create_dir_all(&raw_target_dir).await {
        return AppError::internal("upload_campaign_images create_dir_all", e).into_response();
    }
    // Chuẩn hóa đường dẫn tuyệt đối (gỡ tiền tố verbatim Windows \\?\) để Python Worker đọc đúng dù khác CWD
    let target_dir = tokio::fs::canonicalize(&raw_target_dir)
        .await
        .unwrap_or(raw_target_dir);

    let parsed = match parse_upload_multipart(
        multipart,
        &target_dir,
        ctx.default_agl,
        &ctx.camera_model,
    )
    .await
    {
        Ok(p) => p,
        Err(reason) => return AppError::BadRequest(reason).into_response(),
    };

    let strip_id = parsed.strip_id_opt.unwrap_or_else(|| {
        format!(
            "{}_{}_STRIP_01",
            ctx.plant_code,
            campaign_id.to_string()[..8].to_uppercase()
        )
    });

    if parsed.pair_map.is_empty() {
        return AppError::BadRequest("Không có tệp ảnh hợp lệ nào được tải lên.".to_string())
            .into_response();
    }

    let (image_pairs_json, dewarp_applied_count, rtk_fixed_count) = match persist_image_pairs(
        &state.db_pool,
        campaign_id,
        &strip_id,
        "UPLOADED",
        ctx.center_lon,
        ctx.center_lat,
        parsed.pair_map,
    )
    .await
    {
        Ok(res) => res,
        Err(err_msg) => {
            cleanup_saved_upload_files(&parsed.written_paths).await;
            return AppError::internal("upload_campaign_images persist_image_pairs", err_msg)
                .into_response();
        }
    };

    let paired_count = image_pairs_json.len();
    let mut final_status = "UPLOADED";
    let strips_dispatched = if parsed.dispatch_redis {
        // Truy vấn toàn bộ ảnh đã nạp của strip_id (qua mọi lô upload) để bắn 01 job dải bay hoàn chỉnh
        let full_strip_pairs = fetch_all_strip_pairs_json(&state.db_pool, campaign_id, &strip_id)
            .await
            .unwrap_or(image_pairs_json);
        let dispatched = dispatch_strip_job_to_redis(
            &state.redis_client,
            campaign_id,
            &ctx,
            &strip_id,
            parsed.is_final_strip,
            &full_strip_pairs,
        )
        .await;
        if dispatched > 0 {
            let _ = sqlx::query("UPDATE flight_campaigns SET status = 'PROCESSING' WHERE id = $1")
                .bind(campaign_id)
                .execute(&state.db_pool)
                .await;
            final_status = "PROCESSING";
        }
        dispatched
    } else {
        0
    };

    let elapsed_ms = (t0.elapsed().as_secs_f64() * 1000.0 * 100.0).round() / 100.0;
    let secs = t0.elapsed().as_secs_f64().max(0.001);
    let throughput_pairs_per_sec = ((paired_count as f64 / secs) * 10.0).round() / 10.0;

    (
        StatusCode::CREATED,
        Json(json!({
            "campaign_id": campaign_id,
            "plant_code": ctx.plant_code,
            "strip_id": strip_id,
            "uploaded_files": parsed.uploaded_files,
            "paired_count": paired_count,
            "strips_dispatched": strips_dispatched,
            "dewarp_applied_count": dewarp_applied_count,
            "rtk_fixed_count": rtk_fixed_count,
            "low_irradiance_warning": ctx.irradiance_wm2 < 600.0,
            "elapsed_ms": elapsed_ms,
            "throughput_pairs_per_sec": throughput_pairs_per_sec,
            "status": final_status
        })),
    )
        .into_response()
}
