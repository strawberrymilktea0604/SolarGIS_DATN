//! SolarGIS Digital Twin - Rust Axum Backend Server (Week 3 - Mock End-to-End Pipeline)
//! Phục vụ Vector Tiles động ST_AsMVT (khóa nguyên mvt_id), đẩy Job Redis Queue,
//! phát luồng thời gian thực SSE từ Redis Pub/Sub, duyệt QC & xuất PDF bằng Typst.

use axum::{
    extract::{DefaultBodyLimit, Multipart, Path, Query, State},
    http::{header, StatusCode},
    response::{
        sse::{Event, KeepAlive, Sse},
        IntoResponse,
    },
    routing::{delete, get, patch, post},
    Json, Router,
};
use chrono::Utc;
use futures_util::StreamExt;
use redis::AsyncCommands;
use serde::{Deserialize, Serialize};
use serde_json::json;
use solar_shared::{IecCoaClass, OmPriority, QcReviewRequest, QcStatus, ThermalFaultClass};
use sqlx::{postgres::PgPoolOptions, PgPool, Row};
use std::{
    collections::HashMap,
    convert::Infallible,
    net::SocketAddr,
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc, RwLock,
    },
    time::{Duration, Instant},
};
use tokio::sync::broadcast;
use tokio_stream::wrappers::BroadcastStream;
use tower_http::{cors::CorsLayer, services::ServeDir};
use uuid::Uuid;

mod report;

/// Bộ đệm Vector Tiles trong RAM (giới hạn 2.048 tiles ~ 35 MB RAM) giúp chịu tải > 500 req/s với độ trễ < 2 ms
const MAX_TILE_CACHE_ENTRIES: usize = 2048;

/// Tên kênh Redis cố định theo DATA_CONTRACT.md (Mục 4.1)
const QUEUE_STRIP_JOBS: &str = "queue:solargis:strip_inspection_jobs";
const PUBSUB_CAMPAIGN_EVENTS: &str = "pubsub:solargis:campaign_events";
const PUBSUB_ORTHO_EVENTS: &str = "pubsub:solargis:ortho_events";

#[derive(Clone)]
pub struct AppState {
    pub db_pool: PgPool,
    pub redis_client: redis::Client,
    pub event_tx: broadcast::Sender<String>,
    pub tile_cache: Arc<RwLock<HashMap<String, Vec<u8>>>>,
    pub plant_id_map: Arc<RwLock<HashMap<String, i32>>>,
    pub total_mvt_requests: Arc<AtomicU64>,
    pub cache_hits: Arc<AtomicU64>,
}

#[derive(Debug, Serialize)]
pub struct PlantItem {
    pub id: i32,
    pub plant_code: String,
    pub plant_name: String,
    pub capacity_mwp: Option<f64>,
    pub pmtiles_url: String,
    pub center_lon: f64,
    pub center_lat: f64,
    pub total_modules: i64,
}

#[derive(Debug, Deserialize)]
pub struct TileQueryParams {
    pub nocache: Option<bool>,
}

#[derive(Debug, Deserialize)]
pub struct MockRunRequest {
    pub plant_code: Option<String>,
    pub campaign_name: Option<String>,
    pub irradiance_wm2: Option<f64>,
    pub pair_count: Option<usize>,
}

#[derive(Debug, Deserialize)]
pub struct CreateCampaignRequest {
    pub plant_code: String,
    pub campaign_name: String,
    pub uav_camera_model: Option<String>,
    pub planned_altitude_m: Option<f64>,
    pub flight_date: Option<chrono::DateTime<Utc>>,
    pub irradiance_wm2: f64,
    pub ambient_temp_c: f64,
    pub wind_speed_ms: f64,
    pub relative_humidity_pct: f64,
    pub reflected_temp_c: f64,
    pub emissivity: f64,
}

#[derive(Debug, Deserialize)]
pub struct ModuleSearchQuery {
    pub plant_key: Option<String>,
    pub q: String,
}

#[derive(Debug, Deserialize)]
pub struct ModuleDetailQuery {
    pub campaign_id: Option<Uuid>,
}

/// Tự động nạp các biến môi trường từ file `.env` (ở thư mục hiện tại hoặc thư mục gốc repo)
fn load_dotenv_file() {
    for candidate in &[".env", "../../.env", "../../../.env"] {
        if let Ok(content) = std::fs::read_to_string(candidate) {
            for line in content.lines() {
                let trimmed = line.trim();
                if trimmed.is_empty() || trimmed.starts_with('#') {
                    continue;
                }
                if let Some((k, v)) = trimmed.split_once('=') {
                    let key = k.trim();
                    let val = v.trim().trim_matches('"').trim_matches('\'');
                    if std::env::var_os(key).is_none() {
                        std::env::set_var(key, val);
                    }
                }
            }
            break;
        }
    }
}

/// Tác vụ nền (Background Task) lắng nghe Redis Pub/Sub `pubsub:solargis:campaign_events`.
/// Mỗi khi Python Worker ghi kết quả vào PostGIS và bắn sự kiện xong dải bay:
/// 1. Tự động xóa cache Vector Tiles cũ (để F5 tải lại trang luôn thấy trạng thái mới từ Trigger).
/// 2. Phát sự kiện JSON tức thì qua kênh `broadcast::Sender` tới mọi trình duyệt đang mở SSE (< 100 ms).
async fn spawn_redis_pubsub_bridge(
    redis_client: redis::Client,
    event_tx: broadcast::Sender<String>,
    tile_cache: Arc<RwLock<HashMap<String, Vec<u8>>>>,
) {
    loop {
        match redis_client.get_async_pubsub().await {
            Ok(mut pubsub) => {
                if let Err(e) = pubsub
                    .subscribe(&[PUBSUB_CAMPAIGN_EVENTS, PUBSUB_ORTHO_EVENTS])
                    .await
                {
                    tracing::error!(
                        "Không thể SUBSCRIBE kênh Redis ({}, {}): {}",
                        PUBSUB_CAMPAIGN_EVENTS,
                        PUBSUB_ORTHO_EVENTS,
                        e
                    );
                    tokio::time::sleep(Duration::from_secs(3)).await;
                    continue;
                }
                tracing::info!(
                    "Redis Pub/Sub bridge đang lắng nghe kênh '{}' & '{}'",
                    PUBSUB_CAMPAIGN_EVENTS,
                    PUBSUB_ORTHO_EVENTS
                );

                let mut msg_stream = pubsub.on_message();
                while let Some(msg) = msg_stream.next().await {
                    if let Ok(payload) = msg.get_payload::<String>() {
                        // Xóa cache Vector Tiles cũ để lần tải trang sau (F5) lấy ngay màu mới do Trigger cập nhật
                        if let Ok(mut guard) = tile_cache.write() {
                            guard.clear();
                        }
                        let _ = event_tx.send(payload);
                    }
                }
                tracing::warn!("Luồng Redis Pub/Sub bị ngắt, kết nối lại sau 2s...");
            }
            Err(e) => {
                tracing::warn!("Chưa kết nối được Redis Pub/Sub ({}). Thử lại sau 3s...", e);
            }
        }
        tokio::time::sleep(Duration::from_secs(3)).await;
    }
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    load_dotenv_file();
    tracing_subscriber::fmt::init();

    let db_url = std::env::var("DATABASE_URL").unwrap_or_else(|_| {
        let user = std::env::var("POSTGRES_USER").unwrap_or_else(|_| "solargis".to_string());
        let pass = std::env::var("POSTGRES_PASSWORD").unwrap_or_default();
        let host = std::env::var("POSTGRES_HOST").unwrap_or_else(|_| "localhost".to_string());
        let port = std::env::var("POSTGRES_PORT").unwrap_or_else(|_| "5432".to_string());
        let db = std::env::var("POSTGRES_DB").unwrap_or_else(|_| "solargis_db".to_string());
        format!("postgres://{}:{}@{}:{}/{}", user, pass, host, port, db)
    });
    let redis_url = std::env::var("REDIS_URL")
        .unwrap_or_else(|_| "redis://127.0.0.1:6379".to_string());

    tracing::info!("Connecting to PostGIS database pool...");
    let db_pool = PgPoolOptions::new()
        .max_connections(32)
        .min_connections(4)
        .connect_lazy(&db_url)?;

    let redis_client = redis::Client::open(redis_url.as_str())?;
    let (event_tx, _) = broadcast::channel::<String>(256);
    let tile_cache = Arc::new(RwLock::new(HashMap::with_capacity(MAX_TILE_CACHE_ENTRIES)));

    // Khởi chạy cầu nối nền Redis Pub/Sub -> Broadcast SSE
    tokio::spawn(spawn_redis_pubsub_bridge(
        redis_client.clone(),
        event_tx.clone(),
        tile_cache.clone(),
    ));

    let state = AppState {
        db_pool,
        redis_client,
        event_tx,
        tile_cache,
        plant_id_map: Arc::new(RwLock::new(HashMap::new())),
        total_mvt_requests: Arc::new(AtomicU64::new(0)),
        cache_hits: Arc::new(AtomicU64::new(0)),
    };

    // Phục vụ trực tiếp các file tĩnh `.pmtiles` tại route `/tiles` (ưu tiên `TILES_DIR`,
    // sau đó chọn thư mục thực sự có chứa ít nhất 1 file `.pmtiles` để tránh thư mục rỗng `.gitkeep`)
    let tiles_dir = match std::env::var("TILES_DIR") {
        Ok(val) => val,
        Err(_) => {
            let mut chosen = "../../data/artifacts".to_string();
            for candidate in &[
                "../../data/artifacts",
                "crates/solar_frontend/public/tiles",
                "/app/data/artifacts",
            ] {
                if let Ok(mut entries) = tokio::fs::read_dir(candidate).await {
                    let mut has_pmtiles = false;
                    while let Ok(Some(entry)) = entries.next_entry().await {
                        let is_pm = entry
                            .path()
                            .extension()
                            .and_then(|ext| ext.to_str())
                            .map(|ext| ext.eq_ignore_ascii_case("pmtiles"))
                            .unwrap_or(false);
                        if is_pm {
                            has_pmtiles = true;
                            break;
                        }
                    }
                    if has_pmtiles {
                        chosen = (*candidate).to_string();
                        break;
                    }
                }
            }
            chosen
        }
    };
    tracing::info!("Serving static PMTiles/Raster tiles from '{}' at /tiles", tiles_dir);

    // Phục vụ tĩnh ảnh cắt Nadir RGB/Nhiệt cho DualCropViewer (/data/crops/{campaign_id}/...)
    let crops_dir = resolve_crops_dir();
    let _ = tokio::fs::create_dir_all(&crops_dir).await;
    tracing::info!("Serving static Nadir fault crops from '{}' at /data/crops", crops_dir.display());

    let app = Router::new()
        .route("/api/health", get(health_check))
        .route("/api/metrics", get(get_metrics))
        .route("/api/plants", get(list_plants))
        .route("/api/plants/:plant_key/campaigns", get(list_plant_campaigns))
        .route("/api/plants/:plant_key/campaigns/empty", delete(delete_empty_campaigns))
        .route("/api/plants/:plant_key/blocks_summary", get(get_blocks_summary))
        .route("/api/plants/:plant_key/sample_fault_mvt_ids", get(get_sample_fault_mvt_ids))
        .route("/api/tiles/:plant_key/:z/:x/:y_mvt", get(get_mvt_tile))
        .route("/api/campaigns", post(create_campaign))
        .route("/api/campaigns/:campaign_id/upload", post(upload_campaign_images))
        .route("/api/campaigns/mock_run_10pairs", post(trigger_mock_run_10pairs))
        .route("/api/campaigns/:campaign_id/fault_states", get(get_campaign_fault_states))
        .route("/api/campaigns/:campaign_id/qc_queue", get(get_campaign_qc_queue))
        .route("/api/modules/search", get(search_modules))
        .route("/api/modules/:module_id/detail", get(get_module_detail))
        .route("/api/events/stream", get(sse_campaign_events))
        .route("/api/inspections/:log_id/qc", patch(patch_inspection_qc))
        .route("/api/campaigns/:campaign_id/report.pdf", post(export_campaign_report_pdf))
        .route("/api/campaigns/:campaign_id/report.csv", get(export_campaign_report_csv))
        .nest_service("/tiles", ServeDir::new(tiles_dir))
        .nest_service("/data/crops", ServeDir::new(crops_dir))
        .layer(DefaultBodyLimit::max(512 * 1024 * 1024))
        .layer(CorsLayer::permissive())
        .with_state(state);

    let port: u16 = std::env::var("BACKEND_PORT")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(8080);
    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    tracing::info!("SolarGIS Rust Axum Backend listening on http://{}", addr);

    let listener = tokio::net::TcpListener::bind(addr).await?;
    axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await?;

    tracing::info!("SolarGIS Rust Axum Backend stopped cleanly.");
    Ok(())
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    tracing::info!("Ctrl+C received, shutting down gracefully...");
}

async fn health_check(State(state): State<AppState>) -> impl IntoResponse {
    let start = Instant::now();
    let db_ok = sqlx::query("SELECT 1").execute(&state.db_pool).await.is_ok();
    let ping_ms = start.elapsed().as_secs_f64() * 1000.0;

    let redis_ok = match state.redis_client.get_multiplexed_async_connection().await {
        Ok(mut conn) => redis::cmd("PING").query_async::<String>(&mut conn).await.is_ok(),
        Err(_) => false,
    };

    Json(json!({
        "status": if db_ok && redis_ok { "ok" } else { "degraded" },
        "service": "solargis-rust-backend",
        "postgis_connected": db_ok,
        "redis_connected": redis_ok,
        "db_ping_ms": (ping_ms * 100.0).round() / 100.0,
        "supported_coa_classes": [
            IecCoaClass::Coa1Normal as i16,
            IecCoaClass::Coa2ThermalAbnormality as i16,
            IecCoaClass::Coa3SafetyRelevant as i16
        ]
    }))
}

async fn get_metrics(State(state): State<AppState>) -> impl IntoResponse {
    let total = state.total_mvt_requests.load(Ordering::Relaxed);
    let hits = state.cache_hits.load(Ordering::Relaxed);
    let cached_tiles = state.tile_cache.read().map(|c| c.len()).unwrap_or(0);
    let hit_ratio_pct = if total > 0 {
        (hits as f64 / total as f64) * 100.0
    } else {
        0.0
    };

    Json(json!({
        "total_mvt_requests": total,
        "cache_hits": hits,
        "cache_misses": total.saturating_sub(hits),
        "cache_hit_ratio_pct": (hit_ratio_pct * 100.0).round() / 100.0,
        "cached_tiles_in_memory": cached_tiles,
        "max_tile_cache_entries": MAX_TILE_CACHE_ENTRIES
    }))
}

async fn list_plants(State(state): State<AppState>) -> impl IntoResponse {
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": e.to_string() })),
        )
            .into_response(),
    }
}

/// Giải mã nhanh `plant_key` ('TN19', 'BIM2', 'TNDL', 'TT12' hoặc số '1'..'4') sang `plant_id` số nguyên
async fn resolve_plant_id(state: &AppState, plant_key: &str) -> Option<i32> {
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

/// POST /api/campaigns/mock_run_10pairs (Tuần 3 - Đầu việc 3.3)
/// Tạo 1 chiến dịch bay mẫu trong PostGIS (`flight_campaigns` + 10 cặp ảnh trong `raw_image_pairs`)
/// rồi thực hiện `RPUSH queue:solargis:strip_inspection_jobs` đẩy Job sang Python Worker.
async fn trigger_mock_run_10pairs(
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
        return (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": format!("Failed to create campaign: {}", e) })),
        )
            .into_response();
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
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": format!("Failed to insert raw_image_pairs: {}", e) })),
            )
                .into_response();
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
                Err(e) => (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    Json(json!({ "error": format!("Redis RPUSH error: {}", e) })),
                )
                    .into_response(),
            }
        }
        Err(e) => (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(json!({ "error": format!("Redis unavailable: {}", e) })),
        )
            .into_response(),
    }
}

/// GET /api/events/stream (Server-Sent Events - SSE)
/// Giữ kết nối mở với trình duyệt, đẩy ngay sự kiện `STRIP_PROCESSED` kèm `mvt_id`
/// ngay khi Python AI Worker bắn lên kênh Redis `pubsub:solargis:campaign_events` (< 100 ms).
async fn sse_campaign_events(
    State(state): State<AppState>,
) -> Sse<impl futures_util::Stream<Item = Result<Event, Infallible>>> {
    let rx = state.event_tx.subscribe();
    let stream = BroadcastStream::new(rx).filter_map(|msg| async move {
        match msg {
            Ok(json_str) => Some(Ok(Event::default().event("campaign_event").data(json_str))),
            Err(_) => None,
        }
    });

    Sse::new(stream).keep_alive(
        KeepAlive::new()
            .interval(Duration::from_secs(15))
            .text("keep-alive"),
    )
}

/// GET /api/plants/{plant_key}/sample_fault_mvt_ids
async fn get_sample_fault_mvt_ids(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return (StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response();
    };

    let rows = sqlx::query(
        r#"
        SELECT mvt_id, module_id
        FROM solar_modules
        WHERE plant_id = $1 AND (pin_index % 37 = 0 OR is_distorted_recovered = TRUE)
        ORDER BY mvt_id
        LIMIT 120
        "#,
    )
    .bind(plant_id)
    .fetch_all(&state.db_pool)
    .await;

    match rows {
        Ok(recs) => {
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": e.to_string() })),
        )
            .into_response(),
    }
}

/// GET /api/tiles/{plant_key}/{z}/{x}/{y}.mvt
async fn get_mvt_tile(
    State(state): State<AppState>,
    Path((plant_key, z, x, y_mvt)): Path<(String, i32, i32, String)>,
    Query(params): Query<TileQueryParams>,
) -> impl IntoResponse {
    state.total_mvt_requests.fetch_add(1, Ordering::Relaxed);
    let y: i32 = y_mvt.trim_end_matches(".mvt").parse().unwrap_or(0);
    let bypass_cache = params.nocache.unwrap_or(false);

    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return (StatusCode::NOT_FOUND, "Plant not found").into_response();
    };

    let cache_key = format!("{}:{}:{}:{}", plant_id, z, x, y);

    if !bypass_cache {
        if let Ok(cache_guard) = state.tile_cache.read() {
            if let Some(cached_bytes) = cache_guard.get(&cache_key) {
                state.cache_hits.fetch_add(1, Ordering::Relaxed);
                return (
                    StatusCode::OK,
                    [
                        (header::CONTENT_TYPE, "application/vnd.mapbox-vector-tile"),
                        (header::CACHE_CONTROL, "public, max-age=3600"),
                        (header::HeaderName::from_static("x-tile-cache"), "HIT"),
                    ],
                    cached_bytes.clone(),
                )
                    .into_response();
            }
        }
    }

    let res = sqlx::query("SELECT get_solar_modules_mvt($1, $2, $3, $4) AS mvt")
        .bind(z)
        .bind(x)
        .bind(y)
        .bind(plant_id)
        .fetch_one(&state.db_pool)
        .await;

    match res {
        Ok(row) => {
            let mvt_bytes: Vec<u8> = row.try_get("mvt").unwrap_or_default();
            if !bypass_cache {
                if let Ok(mut cache_guard) = state.tile_cache.write() {
                    if cache_guard.len() >= MAX_TILE_CACHE_ENTRIES {
                        cache_guard.clear();
                    }
                    cache_guard.insert(cache_key, mvt_bytes.clone());
                }
            }
            (
                StatusCode::OK,
                [
                    (header::CONTENT_TYPE, "application/vnd.mapbox-vector-tile"),
                    (header::CACHE_CONTROL, "public, max-age=3600"),
                    (header::HeaderName::from_static("x-tile-cache"), "MISS"),
                ],
                mvt_bytes,
            )
                .into_response()
        }
        Err(e) => {
            tracing::error!("MVT query error: {}", e);
            (StatusCode::INTERNAL_SERVER_ERROR, e.to_string()).into_response()
        }
    }
}

/// GET /api/campaigns/{campaign_id}/fault_states
/// Tính đúng cờ `is_latest` từ `MAX(flight_date)` và dùng `DISTINCT ON (m.mvt_id)` ưu tiên
/// lỗi nghiêm trọng nhất (`iec_coa_class DESC`, `fault_severity DESC`, `temp_delta_measured_c DESC`)
/// để tránh tấm pin mắc đa lỗi bị ghi đè màu thấp hơn khi áp `map.setFeatureState`.
async fn get_campaign_fault_states(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    // 1. Lấy thông tin chiến dịch bay & xác định chính xác xem có phải đợt bay mới nhất của nhà máy không
    let camp_row = sqlx::query(
        r#"
        SELECT
            c.irradiance_wm2,
            (c.flight_date = (SELECT MAX(flight_date) FROM flight_campaigns WHERE plant_id = c.plant_id)) AS is_latest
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
            return (
                StatusCode::NOT_FOUND,
                Json(json!({ "error": "Campaign not found" })),
            )
                .into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e.to_string() })),
            )
                .into_response();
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
        Ok(recs) => recs
            .into_iter()
            .map(|r| {
                json!({
                    "mvt_id": r.get::<i64, _>("mvt_id"),
                    "fault_class": r.get::<String, _>("fault_class"),
                    "iec_coa_class": r.get::<i16, _>("iec_coa_class"),
                    "om_priority": r.get::<String, _>("om_priority"),
                    "qc_status": r.get::<String, _>("qc_status"),
                })
            })
            .collect(),
        Err(_) => Vec::new(),
    };

    (
        StatusCode::OK,
        Json(json!({
            "campaign_id": campaign_id,
            "is_latest": is_latest,
            "irradiance_wm2": irradiance_wm2,
            "faults": faults
        })),
    )
        .into_response()
}

/// DELETE /api/plants/{plant_key}/campaigns/empty — Dọn các đợt bay test trống (PENDING/PROCESSING, 0 lỗi)
async fn delete_empty_campaigns(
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
          AND fc.status IN ('PENDING', 'PROCESSING')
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": format!("Không thể dọn đợt bay rỗng: {}", e) })),
        )
            .into_response(),
    }
}

/// GET /api/plants/{plant_key}/campaigns
async fn list_plant_campaigns(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return (StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response();
    };

    let rows = sqlx::query(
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
        "#,
    )
    .bind(plant_id)
    .fetch_all(&state.db_pool)
    .await;

    match rows {
        Ok(recs) => {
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": e.to_string() })),
        )
            .into_response(),
    }
}

/// POST /api/campaigns — Khởi tạo đợt bay kiểm tra UAV mới kèm 4 tham số DJI Thermal SDK (dirp)
async fn create_campaign(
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": format!("Không thể tạo đợt bay: {}", e) })),
        )
            .into_response(),
    }
}

#[derive(Debug, Clone)]
struct DjiXmpMeta {
    recorded_agl_m: f64,
    lrf_target_distance_m: Option<f64>,
    gimbal_yaw: f64,
    gimbal_pitch: f64,
    rtk_fix_flag: i16,
    dewarp_applied_in_camera: bool,
    dewarp_params: Option<serde_json::Value>,
    gps_lon: Option<f64>,
    gps_lat: Option<f64>,
}

fn extract_xmp_value(xml: &str, key: &str) -> Option<String> {
    let attr_pat = format!("drone-dji:{}=\"", key);
    if let Some(idx) = xml.find(&attr_pat) {
        let rest = &xml[idx + attr_pat.len()..];
        if let Some(end) = rest.find('"') {
            return Some(rest[..end].trim().to_string());
        }
    }
    let tag_open = format!("<drone-dji:{}>", key);
    let tag_close = format!("</drone-dji:{}>", key);
    if let Some(start) = xml.find(&tag_open) {
        let rest = &xml[start + tag_open.len()..];
        if let Some(end) = rest.find(&tag_close) {
            return Some(rest[..end].trim().to_string());
        }
    }
    None
}

/// Đọc kích thước (width, height) trực tiếp từ JPEG SOF marker để quy đổi chuẩn
/// `cx_opencv = W/2 + cx_dewarp`, `cy_opencv = H/2 + cy_dewarp` theo DATA_CONTRACT.md §2.2
fn extract_jpeg_dimensions(bytes: &[u8]) -> Option<(f64, f64)> {
    if bytes.len() < 4 || bytes[0] != 0xFF || bytes[1] != 0xD8 {
        return None;
    }
    let mut i = 2usize;
    while i + 3 < bytes.len() {
        if bytes[i] != 0xFF {
            i += 1;
            continue;
        }
        while i < bytes.len() && bytes[i] == 0xFF {
            i += 1;
        }
        if i >= bytes.len() {
            break;
        }
        let marker = bytes[i];
        i += 1;
        if marker == 0xD9 || marker == 0xDA {
            break;
        }
        if (0xD0..=0xD7).contains(&marker) || marker == 0x01 {
            continue;
        }
        if i + 1 >= bytes.len() {
            break;
        }
        let seg_len = u16::from_be_bytes([bytes[i], bytes[i + 1]]) as usize;
        if seg_len < 2 || i + seg_len > bytes.len() {
            break;
        }
        // SOF0..SOF3, SOF5..SOF7, SOF9..SOF11, SOF13..SOF15
        let is_sof = matches!(
            marker,
            0xC0..=0xC3 | 0xC5..=0xC7 | 0xC9..=0xCB | 0xCD..=0xCF
        );
        if is_sof && seg_len >= 7 {
            let h = u16::from_be_bytes([bytes[i + 3], bytes[i + 4]]) as f64;
            let w = u16::from_be_bytes([bytes[i + 5], bytes[i + 6]]) as f64;
            if w > 0.0 && h > 0.0 {
                return Some((w, h));
            }
        }
        i += seg_len;
    }
    None
}

fn default_rgb_dimensions_for_camera(camera_model: &str, is_thermal: bool) -> (f64, f64) {
    if is_thermal {
        return (640.0, 512.0);
    }
    match camera_model {
        "DJI_M2EA" => (8000.0, 6000.0),
        "DJI_P1" => (8192.0, 5460.0),
        _ => (4056.0, 3040.0),
    }
}

fn parse_dji_xmp_metadata(
    bytes: &[u8],
    default_agl: f64,
    camera_model: &str,
    is_thermal: bool,
) -> DjiXmpMeta {
    let head = &bytes[..bytes.len().min(262_144)];
    let xml_slice = if let Some(start) = head.windows(10).position(|w| w == b"<x:xmpmeta") {
        let tail = &head[start..];
        let end = tail
            .windows(12)
            .position(|w| w == b"</x:xmpmeta>")
            .map(|p| p + 12)
            .unwrap_or(tail.len());
        String::from_utf8_lossy(&tail[..end]).into_owned()
    } else if head.windows(10).any(|w| w == b"drone-dji:") {
        String::from_utf8_lossy(head).into_owned()
    } else {
        String::new()
    };

    let recorded_agl_m = extract_xmp_value(&xml_slice, "RelativeAltitude")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok())
        .unwrap_or(default_agl);
    let lrf_target_distance_m = extract_xmp_value(&xml_slice, "LRFTargetDistance")
        .and_then(|v| v.parse::<f64>().ok());
    let gimbal_yaw = extract_xmp_value(&xml_slice, "GimbalYawDegree")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok())
        .unwrap_or(-90.0);
    let gimbal_pitch = extract_xmp_value(&xml_slice, "GimbalPitchDegree")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok())
        .unwrap_or(-90.0);
    let rtk_fix_flag = extract_xmp_value(&xml_slice, "RtkFlag")
        .and_then(|v| v.parse::<i16>().ok())
        .unwrap_or(50);

    let dewarp_applied_in_camera = extract_xmp_value(&xml_slice, "DewarpFlag")
        .map(|v| v != "0" && !v.eq_ignore_ascii_case("false"))
        .unwrap_or(true);

    let (img_w, img_h) = extract_jpeg_dimensions(bytes)
        .unwrap_or_else(|| default_rgb_dimensions_for_camera(camera_model, is_thermal));

    let dewarp_params = extract_xmp_value(&xml_slice, "DewarpData").and_then(|raw| {
        let nums_part = raw.split(';').last().unwrap_or(&raw);
        let vals: Vec<f64> = nums_part
            .split(',')
            .filter_map(|s| s.trim().parse::<f64>().ok())
            .collect();
        if vals.len() >= 9 {
            // Quy đổi tâm quang học từ gốc tâm cảm biến DJI sang góc trên-trái OpenCV (DATA_CONTRACT.md §2.2)
            let cx_dewarp = vals[2];
            let cy_dewarp = vals[3];
            let cx_opencv = (img_w / 2.0) + cx_dewarp;
            let cy_opencv = (img_h / 2.0) + cy_dewarp;
            Some(json!({
                "fx": vals[0],
                "fy": vals[1],
                "cx_dewarp": cx_dewarp,
                "cy_dewarp": cy_dewarp,
                "cx_opencv": cx_opencv,
                "cy_opencv": cy_opencv,
                "image_width": img_w,
                "image_height": img_h,
                "k1": vals[4],
                "k2": vals[5],
                "p1": vals[6],
                "p2": vals[7],
                "k3": vals[8]
            }))
        } else {
            None
        }
    });

    let gps_lat = extract_xmp_value(&xml_slice, "GpsLatitude")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok());
    let gps_lon = extract_xmp_value(&xml_slice, "GpsLongitude")
        .and_then(|v| v.trim_start_matches('+').parse::<f64>().ok());

    DjiXmpMeta {
        recorded_agl_m,
        lrf_target_distance_m,
        gimbal_yaw,
        gimbal_pitch,
        rtk_fix_flag,
        dewarp_applied_in_camera,
        dewarp_params,
        gps_lon,
        gps_lat,
    }
}

#[derive(Debug)]
struct ProcessedUploadFile {
    stem: String,
    is_thermal: bool,
    saved_path: String,
    meta: DjiXmpMeta,
}

fn classify_uav_filename(filename: &str) -> (String, bool) {
    let base = std::path::Path::new(filename)
        .file_name()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or(filename);
    let stem = std::path::Path::new(base)
        .file_stem()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or(base);
    let upper = stem.to_uppercase();
    if let Some(prefix) = upper.strip_suffix("_T").or_else(|| upper.strip_suffix("_IR")) {
        (prefix.to_string(), true)
    } else if let Some(prefix) = upper.strip_suffix("_W").or_else(|| upper.strip_suffix("_V")) {
        (prefix.to_string(), false)
    } else {
        (upper, false)
    }
}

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

fn sanitize_upload_filename(raw_fname: &str) -> String {
    std::path::Path::new(raw_fname)
        .file_name()
        .and_then(std::ffi::OsStr::to_str)
        .unwrap_or("frame.jpg")
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-') {
                c
            } else {
                '_'
            }
        })
        .collect()
}

fn parse_bool_flag(text: &str) -> bool {
    let t = text.trim();
    !(t.eq_ignore_ascii_case("false") || t == "0")
}

async fn parse_upload_multipart(
    mut multipart: Multipart,
    target_dir: &std::path::Path,
    default_agl: f64,
    camera_model: &str,
) -> ParsedMultipartUpload {
    let mut strip_id_opt: Option<String> = None;
    let mut dispatch_redis = true;
    let mut is_final_strip = true;
    let sem = Arc::new(tokio::sync::Semaphore::new(16));
    let mut handles = Vec::new();
    let mut uploaded_files: usize = 0;

    while let Ok(Some(field)) = multipart.next_field().await {
        let field_name = field.name().unwrap_or("").to_string();
        if let Some(raw_fname) = field.file_name().map(str::to_string) {
            let safe_name = sanitize_upload_filename(&raw_fname);
            let Ok(bytes) = field.bytes().await else {
                continue;
            };
            uploaded_files += 1;
            let file_path = target_dir.join(&safe_name);
            let permit = Arc::clone(&sem);
            let (stem, is_thermal) = classify_uav_filename(&safe_name);
            let cam_clone = camera_model.to_string();

            handles.push(tokio::spawn(async move {
                let _guard = permit.acquire().await.ok()?;
                let meta = parse_dji_xmp_metadata(&bytes, default_agl, &cam_clone, is_thermal);
                tokio::fs::write(&file_path, &bytes).await.ok()?;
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

    ParsedMultipartUpload {
        strip_id_opt,
        dispatch_redis,
        is_final_strip,
        uploaded_files,
        pair_map,
    }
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
    let mut image_pairs_json = Vec::with_capacity(pair_map.len());
    let mut dewarp_applied_count: usize = 0;
    let mut rtk_fixed_count: usize = 0;

    for (idx, (_stem, (rgb_opt, thm_opt))) in pair_map.into_iter().enumerate() {
        let seq_idx = (idx + 1) as i32;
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
async fn upload_campaign_images(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
    multipart: Multipart,
) -> impl IntoResponse {
    let t0 = Instant::now();

    let ctx = match fetch_campaign_upload_context(&state.db_pool, campaign_id).await {
        Ok(Some(c)) => c,
        Ok(None) => {
            return (
                StatusCode::NOT_FOUND,
                Json(json!({ "error": "Campaign not found" })),
            )
                .into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e.to_string() })),
            )
                .into_response();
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
        return (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": format!("Không tạo được thư mục upload: {}", e) })),
        )
            .into_response();
    }
    // Chuẩn hóa đường dẫn tuyệt đối (gỡ tiền tố verbatim Windows \\?\) để Python Worker đọc đúng dù khác CWD
    let target_dir = tokio::fs::canonicalize(&raw_target_dir)
        .await
        .unwrap_or(raw_target_dir);

    let parsed = parse_upload_multipart(
        multipart,
        &target_dir,
        ctx.default_agl,
        &ctx.camera_model,
    )
    .await;

    let strip_id = parsed.strip_id_opt.unwrap_or_else(|| {
        format!(
            "{}_{}_STRIP_01",
            ctx.plant_code,
            &campaign_id.to_string()[..8].to_uppercase()
        )
    });

    if parsed.pair_map.is_empty() {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({ "error": "Không có tệp ảnh hợp lệ nào được tải lên." })),
        )
            .into_response();
    }

    let new_status = if parsed.dispatch_redis {
        "PROCESSING"
    } else {
        "UPLOADED"
    };

    let (image_pairs_json, dewarp_applied_count, rtk_fixed_count) = match persist_image_pairs(
        &state.db_pool,
        campaign_id,
        &strip_id,
        new_status,
        ctx.center_lon,
        ctx.center_lat,
        parsed.pair_map,
    )
    .await
    {
        Ok(res) => res,
        Err(err_msg) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": err_msg })),
            )
                .into_response();
        }
    };

    let paired_count = image_pairs_json.len();
    let strips_dispatched = if parsed.dispatch_redis {
        dispatch_strip_job_to_redis(
            &state.redis_client,
            campaign_id,
            &ctx,
            &strip_id,
            parsed.is_final_strip,
            &image_pairs_json,
        )
        .await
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
            "status": new_status
        })),
    )
        .into_response()
}

/// GET /api/plants/{plant_key}/blocks_summary — Cây phân cấp Block / String / Lỗi
async fn get_blocks_summary(
    State(state): State<AppState>,
    Path(plant_key): Path<String>,
) -> impl IntoResponse {
    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return (StatusCode::NOT_FOUND, Json(json!({ "error": "Plant not found" }))).into_response();
    };

    let rows = sqlx::query(
        r#"
        SELECT
            b.block_code,
            COUNT(DISTINCT s.id) AS string_count,
            COUNT(m.module_id) AS module_count,
            COUNT(m.module_id) FILTER (WHERE m.current_coa_class = 2) AS coa2_count,
            COUNT(m.module_id) FILTER (WHERE m.current_coa_class = 3) AS coa3_count,
            COALESCE(ST_X(ST_Transform(ST_Centroid(b.geom), 4326)), 0.0) AS center_lon,
            COALESCE(ST_Y(ST_Transform(ST_Centroid(b.geom), 4326)), 0.0) AS center_lat
        FROM solar_blocks b
        LEFT JOIN solar_strings s ON s.block_id = b.id
        LEFT JOIN solar_modules m ON m.block_id = b.id
        WHERE b.plant_id = $1
        GROUP BY b.id, b.block_code, b.geom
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": e.to_string() })),
        )
            .into_response(),
    }
}

/// GET /api/modules/search?plant_key=...&q=... — Tìm kiếm nhanh module_id / block / string
async fn search_modules(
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
        FROM solar_modules m
        JOIN solar_plants p ON p.id = m.plant_id
        JOIN solar_blocks b ON b.id = m.block_id
        JOIN solar_strings s ON s.id = m.string_id
        WHERE ($1::INT IS NULL OR m.plant_id = $1)
          AND (m.module_id ILIKE $2 OR b.block_code ILIKE $2 OR s.string_code ILIKE $2)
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
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": e.to_string() })),
        )
            .into_response(),
    }
}

/// GET /api/modules/{module_id}/detail — Hồ sơ chi tiết 5 phần cho Right Inspector Drawer
async fn get_module_detail(
    State(state): State<AppState>,
    Path(module_id): Path<String>,
    Query(params): Query<ModuleDetailQuery>,
) -> impl IntoResponse {
    let mod_row = sqlx::query(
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
        WHERE m.module_id = $1 OR m.mvt_id::TEXT = $1
        LIMIT 1
        "#,
    )
    .bind(&module_id)
    .fetch_optional(&state.db_pool)
    .await;

    let mod_rec = match mod_row {
        Ok(Some(r)) => r,
        Ok(None) => {
            return (StatusCode::NOT_FOUND, Json(json!({ "error": "Module not found" }))).into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e.to_string() })),
            )
                .into_response();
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

/// PATCH /api/inspections/{log_id}/qc — Cập nhật thật DB PostGIS, trigger đồng bộ solar_modules & xóa MVT cache
async fn patch_inspection_qc(
    State(state): State<AppState>,
    Path(log_id): Path<Uuid>,
    Json(payload): Json<QcReviewRequest>,
) -> impl IntoResponse {
    // 1. Lấy thông tin log trước khi sửa để biết old_module_id (phòng trường hợp gán lại sang module khác)
    let existing = sqlx::query(
        "SELECT module_id, campaign_id, om_priority, iec_coa_class, fault_class FROM module_inspection_logs WHERE id = $1",
    )
    .bind(log_id)
    .fetch_optional(&state.db_pool)
    .await;

    let existing_rec = match existing {
        Ok(Some(r)) => r,
        Ok(None) => {
            return (
                StatusCode::NOT_FOUND,
                Json(json!({ "error": "Inspection log not found" })),
            )
                .into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e.to_string() })),
            )
                .into_response();
        }
    };

    let old_module_id: String = existing_rec.get("module_id");
    let campaign_id: Uuid = existing_rec.get("campaign_id");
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
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({ "error": format!("Không thể cập nhật QC: {}", e) })),
        )
            .into_response();
    }

    // Xóa cache Vector Tiles cũ do trigger PostGIS vừa cập nhật solar_modules
    if let Ok(mut guard) = state.tile_cache.write() {
        guard.clear();
    }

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
            COALESCE(top_log.qc_status, $3) AS eff_qc_status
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
    .fetch_all(&state.db_pool)
    .await
    .unwrap_or_default();

    let affected_modules: Vec<serde_json::Value> = mod_rows
        .into_iter()
        .map(|r| {
            json!({
                "mvt_id": r.get::<i64, _>("mvt_id"),
                "module_id": r.get::<String, _>("module_id"),
                "iec_coa_class": r.get::<i16, _>("eff_coa_class"),
                "fault_class": r.get::<String, _>("eff_fault_class"),
                "om_priority": r.get::<String, _>("eff_om_priority"),
                "qc_status": r.get::<String, _>("eff_qc_status"),
            })
        })
        .collect();

    Json(json!({
        "log_id": log_id,
        "qc_status": payload.qc_status,
        "corrected_module_id": payload.corrected_module_id,
        "affected_modules": affected_modules
    }))
    .into_response()
}

fn resolve_crops_dir() -> std::path::PathBuf {
    let raw = std::env::var("SOLARGIS_CROPS_DIR").unwrap_or_else(|_| {
        for candidate in &["../../data/crops", "/app/data/crops", "data/crops"] {
            if std::path::Path::new(candidate).exists() {
                return (*candidate).to_string();
            }
        }
        "../../data/crops".to_string()
    });
    std::path::PathBuf::from(raw)
}

fn resolve_templates_dir() -> std::path::PathBuf {
    let raw = std::env::var("TEMPLATES_DIR").unwrap_or_else(|_| {
        for candidate in &[
            "templates",
            "/app/templates",
            "modules/module3_digital_twin_app/templates",
        ] {
            if std::path::Path::new(candidate).exists() {
                return (*candidate).to_string();
            }
        }
        "templates".to_string()
    });
    std::path::PathBuf::from(raw)
}

async fn load_campaign_report_data(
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
    let mut coa2_count: i64 = 0;
    let mut coa3_count: i64 = 0;
    let mut pending_qc_count: i64 = 0;
    let mut auto_verified_count: i64 = 0;
    let mut human_confirmed_count: i64 = 0;
    let mut human_corrected_count: i64 = 0;
    let mut qc_rejected_count: i64 = 0;
    let mut faults = Vec::with_capacity(log_rows.len());

    for r in log_rows {
        total_logs += 1;
        let coa: i16 = r.get("iec_coa_class");
        let qc: String = r.get("qc_status");
        match qc.as_str() {
            "PENDING_QC" => pending_qc_count += 1,
            "HUMAN_CONFIRMED" => human_confirmed_count += 1,
            "HUMAN_CORRECTED" => human_corrected_count += 1,
            "QC_REJECTED" => qc_rejected_count += 1,
            _ => auto_verified_count += 1,
        }
        if qc != "QC_REJECTED" {
            if coa == 3 {
                coa3_count += 1;
            } else if coa == 2 {
                coa2_count += 1;
            }
        }

        faults.push(report::ReportFaultRow {
            log_id: r.get("log_id"),
            mvt_id: r.get("mvt_id"),
            module_id: r.get("module_id"),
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

    let active_faults = coa2_count + coa3_count;
    let coa1_estimated = (total_modules - active_faults).max(0);
    let (human_review_ratio_pct, online_precision_pct) = report::compute_qc_ratios(
        total_modules,
        pending_qc_count,
        auto_verified_count,
        human_confirmed_count,
        human_corrected_count,
        qc_rejected_count,
    );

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
            gsd_thermal_cm: c
                .get::<Option<f64>, _>("gsd_thermal_cm")
                .map(|v| format!("{:.2}", v))
                .unwrap_or_else(|| "N/A".to_string()),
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

/// GET /api/campaigns/{campaign_id}/qc_queue — Hàng đợi hậu kiểm QC (CLO2) kèm tọa độ bay tới từng tấm
async fn get_campaign_qc_queue(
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
            return (
                StatusCode::NOT_FOUND,
                Json(json!({ "error": "Campaign not found" })),
            )
                .into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e.to_string() })),
            )
                .into_response();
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
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e.to_string() })),
            )
                .into_response();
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

/// POST /api/campaigns/{campaign_id}/report.pdf — Kết xuất biên bản IEC TS 62446-3 bằng Typst trong `tokio::task::spawn_blocking`
async fn export_campaign_report_pdf(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    let data = match load_campaign_report_data(&state.db_pool, campaign_id).await {
        Ok(Some(d)) => d,
        Ok(None) => {
            return (
                StatusCode::NOT_FOUND,
                Json(json!({ "error": "Campaign not found" })),
            )
                .into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e })),
            )
                .into_response();
        }
    };

    let fault_count = data.faults.len();
    let plant_code = data.plant.plant_code.clone();
    let short_id = campaign_id.to_string()[..8].to_string();
    let filename = format!("IEC_62446_3_{}_{}.pdf", plant_code, short_id);

    let template_path = resolve_templates_dir().join("iec_62446_3_report.typ");
    let crops_dir = resolve_crops_dir();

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
        Ok(Err(e)) => (
            StatusCode::SERVICE_UNAVAILABLE,
            Json(json!({ "error": e })),
        )
            .into_response(),
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "error": format!("spawn_blocking join error: {}", e) })),
        )
            .into_response(),
    }
}

/// GET /api/campaigns/{campaign_id}/report.csv — Xuất danh mục bảo trì O&M chuẩn CSV (UTF-8 BOM)
async fn export_campaign_report_csv(
    State(state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    let data = match load_campaign_report_data(&state.db_pool, campaign_id).await {
        Ok(Some(d)) => d,
        Ok(None) => {
            return (
                StatusCode::NOT_FOUND,
                Json(json!({ "error": "Campaign not found" })),
            )
                .into_response();
        }
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "error": e })),
            )
                .into_response();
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
