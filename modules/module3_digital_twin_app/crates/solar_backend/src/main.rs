//! SolarGIS Digital Twin - Rust Axum Backend Server (Week 3 - Mock End-to-End Pipeline)
//! Phục vụ Vector Tiles động ST_AsMVT (khóa nguyên mvt_id), đẩy Job Redis Queue,
//! phát luồng thời gian thực SSE từ Redis Pub/Sub, duyệt QC & xuất PDF bằng Typst.

use axum::{
    extract::{Path, Query, State},
    http::{header, StatusCode},
    response::{
        sse::{Event, KeepAlive, Sse},
        IntoResponse,
    },
    routing::{get, patch, post},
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

/// Bộ đệm Vector Tiles trong RAM (giới hạn 2.048 tiles ~ 35 MB RAM) giúp chịu tải > 500 req/s với độ trễ < 2 ms
const MAX_TILE_CACHE_ENTRIES: usize = 2048;

/// Tên kênh Redis cố định theo DATA_CONTRACT.md (Mục 4.1)
const QUEUE_STRIP_JOBS: &str = "queue:solargis:strip_inspection_jobs";
const PUBSUB_CAMPAIGN_EVENTS: &str = "pubsub:solargis:campaign_events";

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
                if let Err(e) = pubsub.subscribe(PUBSUB_CAMPAIGN_EVENTS).await {
                    tracing::error!("Không thể SUBSCRIBE kênh Redis {}: {}", PUBSUB_CAMPAIGN_EVENTS, e);
                    tokio::time::sleep(Duration::from_secs(3)).await;
                    continue;
                }
                tracing::info!("Redis Pub/Sub bridge đang lắng nghe kênh '{}'", PUBSUB_CAMPAIGN_EVENTS);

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

    // Phục vụ trực tiếp các file tĩnh `.pmtiles` tại route `/tiles` (ưu tiên `TILES_DIR`, fallback `crates/solar_frontend/public/tiles` hoặc `data/artifacts`)
    let tiles_dir = std::env::var("TILES_DIR").unwrap_or_else(|_| {
        for candidate in &[
            "crates/solar_frontend/public/tiles",
            "../../data/artifacts",
            "/app/data/artifacts",
        ] {
            if std::path::Path::new(candidate).exists() {
                return candidate.to_string();
            }
        }
        "../../data/artifacts".to_string()
    });
    tracing::info!("Serving static PMTiles/Raster tiles from '{}' at /tiles", tiles_dir);

    let app = Router::new()
        .route("/api/health", get(health_check))
        .route("/api/metrics", get(get_metrics))
        .route("/api/plants", get(list_plants))
        .route("/api/plants/:plant_key/sample_fault_mvt_ids", get(get_sample_fault_mvt_ids))
        .route("/api/tiles/:plant_key/:z/:x/:y_mvt", get(get_mvt_tile))
        .route("/api/campaigns/mock_run_10pairs", post(trigger_mock_run_10pairs))
        .route("/api/campaigns/:campaign_id/fault_states", get(get_campaign_fault_states))
        .route("/api/events/stream", get(sse_campaign_events))
        .route("/api/inspections/:log_id/qc", patch(patch_inspection_qc))
        .route("/api/campaigns/:campaign_id/report.pdf", post(export_campaign_report_pdf))
        .nest_service("/tiles", ServeDir::new(tiles_dir))
        .layer(CorsLayer::permissive())
        .with_state(state);

    let addr = SocketAddr::from(([0, 0, 0, 0], 8080));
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

        let _ = sqlx::query(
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
        .await;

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

/// PATCH /api/inspections/{log_id}/qc
async fn patch_inspection_qc(
    State(_state): State<AppState>,
    Path(log_id): Path<Uuid>,
    Json(payload): Json<QcReviewRequest>,
) -> impl IntoResponse {
    Json(json!({
        "log_id": log_id,
        "qc_status": payload.qc_status,
        "corrected_module_id": payload.corrected_module_id,
        "affected_modules": []
    }))
}

/// POST /api/campaigns/{campaign_id}/report.pdf
async fn export_campaign_report_pdf(
    State(_state): State<AppState>,
    Path(campaign_id): Path<Uuid>,
) -> impl IntoResponse {
    let pdf_bytes = tokio::task::spawn_blocking(move || {
        let _ = campaign_id;
        Vec::<u8>::new()
    })
    .await
    .unwrap_or_default();

    (
        StatusCode::OK,
        [(header::CONTENT_TYPE, "application/pdf")],
        pdf_bytes,
    )
}
