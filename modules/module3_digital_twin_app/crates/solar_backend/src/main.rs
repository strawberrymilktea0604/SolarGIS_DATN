//! SolarGIS Digital Twin - Rust Axum Backend Server (Week 3 - Mock End-to-End Pipeline)
//! Phục vụ Vector Tiles động ST_AsMVT (khóa nguyên mvt_id), đẩy Job Redis Queue,
//! phát luồng thời gian thực SSE từ Redis Pub/Sub, duyệt QC & xuất PDF bằng Typst.

use axum::{
    extract::{DefaultBodyLimit, Multipart, Path, Query, Request, State},
    http::{header, HeaderMap, HeaderValue, Method, StatusCode},
    middleware::{self, Next},
    response::{
        sse::{Event, KeepAlive, Sse},
        IntoResponse, Response,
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
use tokio::{io::AsyncWriteExt, sync::broadcast};
use tokio_stream::wrappers::BroadcastStream;
use tower_http::{
    cors::{AllowOrigin, CorsLayer},
    services::ServeDir,
};
use uuid::Uuid;

mod errors;
mod report;

use errors::AppError;

/// Bộ đệm Vector Tiles trong RAM (giới hạn 2.048 tiles ~ 35 MB RAM) giúp chịu tải > 500 req/s với độ trễ < 2 ms
const MAX_TILE_CACHE_ENTRIES: usize = 2048;
/// Chỉ giữ tối đa 256 KB đầu mỗi ảnh trong RAM để bóc tách DJI XMP & JPEG SOF marker (tránh OOM khi upload batch lớn)
const MAX_XMP_HEAD_BYTES: usize = 262_144;
/// Giới hạn kích thước mỗi tệp ảnh tải lên (64 MB)
const MAX_UPLOAD_FILE_BYTES: usize = 64 * 1024 * 1024;

/// Tên kênh Redis cố định theo DATA_CONTRACT.md (Mục 4.1)
const QUEUE_STRIP_JOBS: &str = "queue:solargis:strip_inspection_jobs";
const PUBSUB_CAMPAIGN_EVENTS: &str = "pubsub:solargis:campaign_events";
const PUBSUB_ORTHO_EVENTS: &str = "pubsub:solargis:ortho_events";
const REDIS_QC_DIAG_KEY_PREFIX: &str = "solargis:qc_diag:";
const REDIS_QC_DIAG_TTL_SECS: u64 = 30 * 24 * 3600;

#[derive(Clone)]
pub struct CachedMvtTile {
    pub bytes: Vec<u8>,
    pub etag: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct CampaignStripQcDiagnostics {
    pub unmatched_observations_count: i32,
    pub mean_aisle_intrusion_rate: Option<f64>,
    pub aisle_intrusion_warning: bool,
    pub strip_qc_warning: Option<String>,
}

#[derive(Clone)]
pub struct AppState {
    pub db_pool: PgPool,
    pub redis_client: redis::Client,
    pub event_tx: broadcast::Sender<String>,
    pub tile_cache: Arc<RwLock<HashMap<String, CachedMvtTile>>>,
    pub plant_id_map: Arc<RwLock<HashMap<String, i32>>>,
    pub campaign_qc_diagnostics: Arc<RwLock<HashMap<Uuid, CampaignStripQcDiagnostics>>>,
    pub total_mvt_requests: Arc<AtomicU64>,
    pub cache_hits: Arc<AtomicU64>,
    pub pdf_export_semaphore: Arc<tokio::sync::Semaphore>,
}

fn fnv1a_64(data: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf29ce484222325;
    for &b in data {
        hash ^= b as u64;
        hash = hash.wrapping_mul(0x100000001b3);
    }
    hash
}

pub(crate) fn compute_mvt_etag(bytes: &[u8]) -> String {
    format!("\"mvt-{:016x}-{}\"", fnv1a_64(bytes), bytes.len())
}

pub(crate) fn etag_matches(if_none_match: Option<&str>, etag: &str) -> bool {
    let Some(header_val) = if_none_match else {
        return false;
    };
    let normalized_target = etag.trim().trim_start_matches("W/").trim();
    header_val.split(',').any(|part| {
        let candidate = part.trim();
        candidate == "*" || candidate.trim_start_matches("W/").trim() == normalized_target
    })
}

pub(crate) fn invalidate_plant_tile_cache(
    tile_cache: &Arc<RwLock<HashMap<String, CachedMvtTile>>>,
    plant_id_opt: Option<i32>,
) {
    if let Ok(mut guard) = tile_cache.write() {
        match plant_id_opt {
            Some(pid) => {
                let prefix = format!("{}:", pid);
                guard.retain(|k, _| !k.starts_with(&prefix));
            }
            None => guard.clear(),
        }
    }
}

fn extract_plant_id_from_pubsub_payload(payload: &str) -> Option<i32> {
    serde_json::from_str::<serde_json::Value>(payload)
        .ok()
        .and_then(|v| v.get("plant_id").and_then(|x| x.as_i64()))
        .and_then(|id| i32::try_from(id).ok())
}

pub(crate) fn record_strip_qc_diagnostics_from_payload(
    store: &Arc<RwLock<HashMap<Uuid, CampaignStripQcDiagnostics>>>,
    payload: &str,
) -> Option<(Uuid, CampaignStripQcDiagnostics)> {
    let val = serde_json::from_str::<serde_json::Value>(payload).ok()?;
    if val.get("event_type").and_then(|v| v.as_str()) != Some("STRIP_PROCESSED") {
        return None;
    }
    let cid_str = val.get("campaign_id").and_then(|v| v.as_str())?;
    let cid = Uuid::parse_str(cid_str).ok()?;
    let unmatched = val
        .get("unmatched_observations_count")
        .and_then(|v| v.as_i64())
        .unwrap_or(0)
        .max(0) as i32;
    let aisle_rate = val
        .get("mean_aisle_intrusion_rate")
        .and_then(|v| v.as_f64());
    let aisle_warn = val
        .get("aisle_intrusion_warning")
        .and_then(|v| v.as_bool())
        .unwrap_or_else(|| aisle_rate.map(|r| r > 0.08).unwrap_or(false));
    let warning_msg = val
        .get("strip_qc_warning")
        .and_then(|v| v.as_str())
        .map(str::to_string);

    let mut guard = store.write().ok()?;
    if guard.len() >= 512 && !guard.contains_key(&cid) {
        guard.clear();
    }
    let entry = guard.entry(cid).or_default();
    entry.unmatched_observations_count = entry.unmatched_observations_count.saturating_add(unmatched);
    if let Some(rate) = aisle_rate {
        entry.mean_aisle_intrusion_rate = Some(
            entry
                .mean_aisle_intrusion_rate
                .map(|prev| prev.max(rate))
                .unwrap_or(rate),
        );
    }
    entry.aisle_intrusion_warning = entry.aisle_intrusion_warning || aisle_warn;
    if let Some(msg) = warning_msg {
        entry.strip_qc_warning = Some(msg);
    }
    Some((cid, entry.clone()))
}

async fn persist_strip_qc_diagnostics_to_redis(
    redis_client: &redis::Client,
    campaign_id: Uuid,
    diag: &CampaignStripQcDiagnostics,
) {
    let Ok(serialized) = serde_json::to_string(diag) else {
        return;
    };
    let key = format!("{REDIS_QC_DIAG_KEY_PREFIX}{campaign_id}");
    if let Ok(mut conn) = redis_client.get_multiplexed_async_connection().await {
        let res: redis::RedisResult<()> = redis::cmd("SET")
            .arg(&key)
            .arg(&serialized)
            .arg("EX")
            .arg(REDIS_QC_DIAG_TTL_SECS)
            .query_async(&mut conn)
            .await;
        if let Err(err) = res {
            tracing::warn!("Không thể lưu chẩn đoán QC chiến dịch {} vào Redis: {}", campaign_id, err);
        }
    }
}

async fn load_strip_qc_diagnostics(
    state: &AppState,
    campaign_id: Uuid,
) -> CampaignStripQcDiagnostics {
    if let Some(cached) = state
        .campaign_qc_diagnostics
        .read()
        .ok()
        .and_then(|guard| guard.get(&campaign_id).cloned())
    {
        return cached;
    }

    let key = format!("{REDIS_QC_DIAG_KEY_PREFIX}{campaign_id}");
    let Ok(mut conn) = state.redis_client.get_multiplexed_async_connection().await else {
        return CampaignStripQcDiagnostics::default();
    };
    let raw: redis::RedisResult<Option<String>> = redis::cmd("GET")
        .arg(&key)
        .query_async(&mut conn)
        .await;
    let Ok(Some(json_str)) = raw else {
        return CampaignStripQcDiagnostics::default();
    };
    let Ok(diag) = serde_json::from_str::<CampaignStripQcDiagnostics>(&json_str) else {
        return CampaignStripQcDiagnostics::default();
    };
    if let Ok(mut guard) = state.campaign_qc_diagnostics.write() {
        guard.insert(campaign_id, diag.clone());
    }
    diag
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
    tile_cache: Arc<RwLock<HashMap<String, CachedMvtTile>>>,
    campaign_qc_diagnostics: Arc<RwLock<HashMap<Uuid, CampaignStripQcDiagnostics>>>,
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
                        // Xóa có chọn lọc cache Vector Tiles theo plant_id (tránh xóa sạch cache của các nhà máy khác)
                        let plant_id_opt = extract_plant_id_from_pubsub_payload(&payload);
                        invalidate_plant_tile_cache(&tile_cache, plant_id_opt);
                        if let Some((cid, diag)) =
                            record_strip_qc_diagnostics_from_payload(&campaign_qc_diagnostics, &payload)
                        {
                            persist_strip_qc_diagnostics_to_redis(&redis_client, cid, &diag).await;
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

fn main() -> anyhow::Result<()> {
    // Nạp .env trên luồng đơn TRƯỚC khi khởi tạo Tokio multi-thread runtime (an toàn Rust 2024 env::set_var)
    load_dotenv_file();
    tracing_subscriber::fmt::init();

    let runtime = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()?;
    runtime.block_on(async_main())
}

async fn async_main() -> anyhow::Result<()> {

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
    let campaign_qc_diagnostics = Arc::new(RwLock::new(HashMap::new()));

    // Khởi chạy cầu nối nền Redis Pub/Sub -> Broadcast SSE
    tokio::spawn(spawn_redis_pubsub_bridge(
        redis_client.clone(),
        event_tx.clone(),
        tile_cache.clone(),
        campaign_qc_diagnostics.clone(),
    ));

    let max_pdf_concurrent: usize = std::env::var("PDF_EXPORT_MAX_CONCURRENT")
        .ok()
        .and_then(|s| s.parse::<usize>().ok())
        .map(|n| n.clamp(1, 8))
        .unwrap_or(2);

    let state = AppState {
        db_pool,
        redis_client,
        event_tx,
        tile_cache,
        plant_id_map: Arc::new(RwLock::new(HashMap::new())),
        campaign_qc_diagnostics,
        total_mvt_requests: Arc::new(AtomicU64::new(0)),
        cache_hits: Arc::new(AtomicU64::new(0)),
        pdf_export_semaphore: Arc::new(tokio::sync::Semaphore::new(max_pdf_concurrent)),
    };

    // Phục vụ trực tiếp các file tĩnh `.pmtiles` tại route `/tiles` (ưu tiên `TILES_DIR` nếu tồn tại,
    // sau đó chọn thư mục thực sự có chứa ít nhất 1 file `.pmtiles` để tránh thư mục rỗng `.gitkeep`)
    let tiles_dir = match std::env::var("TILES_DIR").ok().filter(|v| !v.trim().is_empty() && std::path::Path::new(v.trim()).exists()) {
        Some(val) => val,
        None => {
            let mut chosen = "../../data/artifacts".to_string();
            for candidate in &[
                "../../data/artifacts",
                "data/artifacts",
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

    let mutating_routes = Router::new()
        .route("/api/plants/:plant_key/campaigns/empty", delete(delete_empty_campaigns))
        .route("/api/campaigns", post(create_campaign))
        .route("/api/campaigns/:campaign_id/upload", post(upload_campaign_images))
        .route("/api/campaigns/mock_run_10pairs", post(trigger_mock_run_10pairs))
        .route("/api/inspections/:log_id/qc", patch(patch_inspection_qc))
        .layer(middleware::from_fn(require_api_key_for_mutating));

    let app = Router::new()
        .route("/api/health", get(health_check))
        .route("/api/metrics", get(get_metrics))
        .route("/api/plants", get(list_plants))
        .route("/api/plants/:plant_key/campaigns", get(list_plant_campaigns))
        .route("/api/plants/:plant_key/blocks_summary", get(get_blocks_summary))
        .route("/api/plants/:plant_key/sample_fault_mvt_ids", get(get_sample_fault_mvt_ids))
        .route("/api/tiles/:plant_key/:z/:x/:y_mvt", get(get_mvt_tile))
        .route("/api/campaigns/:campaign_id/fault_states", get(get_campaign_fault_states))
        .route("/api/campaigns/:campaign_id/qc_queue", get(get_campaign_qc_queue))
        .route("/api/campaigns/:campaign_id/al_dataset_export", get(export_campaign_al_dataset))
        .route("/api/modules/search", get(search_modules))
        .route("/api/modules/:module_id/detail", get(get_module_detail))
        .route("/api/events/stream", get(sse_campaign_events))
        .route("/api/campaigns/:campaign_id/report.pdf", post(export_campaign_report_pdf))
        .route("/api/campaigns/:campaign_id/report.csv", get(export_campaign_report_csv))
        .merge(mutating_routes)
        .nest_service("/tiles", ServeDir::new(tiles_dir))
        .nest_service("/data/crops", ServeDir::new(crops_dir))
        .layer(DefaultBodyLimit::max(512 * 1024 * 1024))
        .layer(build_cors_layer())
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

fn verify_mutating_api_key(headers: &HeaderMap, expected_key: &str) -> bool {
    if expected_key.is_empty() {
        return true;
    }
    if let Some(auth_val) = headers.get(header::AUTHORIZATION).and_then(|v| v.to_str().ok()) {
        if let Some(token) = auth_val.strip_prefix("Bearer ").or_else(|| auth_val.strip_prefix("bearer ")) {
            if token.trim() == expected_key {
                return true;
            }
        }
    }
    if let Some(api_key_val) = headers.get("x-api-key").and_then(|v| v.to_str().ok()) {
        if api_key_val.trim() == expected_key {
            return true;
        }
    }
    false
}

/// Bảo vệ các API ghi/xóa (POST/PATCH/DELETE) bằng `SOLARGIS_API_KEY` khi triển khai công cộng (.id.vn).
/// Khi `SOLARGIS_API_KEY` để trống (dev nội bộ / CI), cho qua để bảo toàn tương thích ngược.
async fn require_api_key_for_mutating(req: Request, next: Next) -> Response {
    let expected = std::env::var("SOLARGIS_API_KEY").unwrap_or_default();
    let expected = expected.trim();
    if !verify_mutating_api_key(req.headers(), expected) {
        return (
            StatusCode::UNAUTHORIZED,
            Json(json!({
                "error": "Unauthorized: thiếu hoặc sai khóa xác thực (Authorization: Bearer <key> hoặc X-API-Key)."
            })),
        )
            .into_response();
    }
    next.run(req).await
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    tracing::info!("Ctrl+C received, shutting down gracefully...");
}

/// Cấu hình CORS an toàn theo mô hình Single-Origin (Tuần 7 - V6.3):
/// - Mặc định (khi đi qua NGINX Single-Origin): không mở wildcard Access-Control-Allow-Origin.
/// - Khi dev local khác cổng: đọc danh sách origin hợp lệ từ biến môi trường CORS_ALLOWED_ORIGINS.
fn build_cors_layer() -> CorsLayer {
    let raw = std::env::var("CORS_ALLOWED_ORIGINS").unwrap_or_default();
    let origins: Vec<HeaderValue> = raw
        .split(',')
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .filter_map(|s| HeaderValue::from_str(s).ok())
        .collect();

    if origins.is_empty() {
        tracing::info!("CORS: Single-Origin mode active (wildcard CORS disabled)");
        CorsLayer::new()
    } else {
        tracing::info!("CORS: Explicit allowed origins active ({} origins)", origins.len());
        CorsLayer::new()
            .allow_origin(AllowOrigin::list(origins))
            .allow_methods([
                Method::GET,
                Method::POST,
                Method::PATCH,
                Method::DELETE,
                Method::OPTIONS,
            ])
            .allow_headers([
                header::CONTENT_TYPE,
                header::AUTHORIZATION,
                header::ACCEPT,
                header::RANGE,
                header::IF_NONE_MATCH,
                header::HeaderName::from_static("x-api-key"),
            ])
            .expose_headers([
                header::CONTENT_RANGE,
                header::CONTENT_LENGTH,
                header::ACCEPT_RANGES,
                header::ETAG,
                header::CONTENT_DISPOSITION,
                header::HeaderName::from_static("x-report-compile-ms"),
                header::HeaderName::from_static("x-report-fault-count"),
            ])
    }
}

async fn health_check(State(state): State<AppState>) -> impl IntoResponse {
    let start = Instant::now();
    let db_ok = sqlx::query("SELECT 1").execute(&state.db_pool).await.is_ok();
    let ping_ms = start.elapsed().as_secs_f64() * 1000.0;

    let redis_ok = match state.redis_client.get_multiplexed_async_connection().await {
        Ok(mut conn) => redis::cmd("PING").query_async::<String>(&mut conn).await.is_ok(),
        Err(_) => false,
    };

    let status_code = if db_ok && redis_ok {
        StatusCode::OK
    } else {
        StatusCode::SERVICE_UNAVAILABLE
    };

    (
        status_code,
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
        })),
    )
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
        Err(e) => AppError::internal("list_plants", e).into_response(),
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

/// Truy vấn danh sách bản ghi theo `plant_key` (dùng chung để tránh lặp boilerplate resolve_plant_id + fetch_all)
async fn fetch_plant_rows(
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

fn pg_row_to_fault_json(r: &sqlx::postgres::PgRow, col_prefix: &str, include_module_id: bool) -> serde_json::Value {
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
async fn get_sample_fault_mvt_ids(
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

fn build_mvt_tile_response(
    if_none_match: Option<&str>,
    mvt_bytes: std::borrow::Cow<'_, [u8]>,
    etag: &str,
    cache_status: &'static str,
) -> axum::response::Response {
    let etag_val = HeaderValue::from_str(etag).unwrap_or_else(|_| HeaderValue::from_static("\"mvt\""));
    let base_headers = [
        (header::CONTENT_TYPE, HeaderValue::from_static("application/vnd.mapbox-vector-tile")),
        (header::CACHE_CONTROL, HeaderValue::from_static("public, max-age=0, must-revalidate")),
        (header::ETAG, etag_val),
        (
            header::HeaderName::from_static("x-tile-cache"),
            HeaderValue::from_static(cache_status),
        ),
    ];
    if etag_matches(if_none_match, etag) {
        return (StatusCode::NOT_MODIFIED, base_headers).into_response();
    }
    (StatusCode::OK, base_headers, mvt_bytes.into_owned()).into_response()
}

/// GET /api/tiles/{plant_key}/{z}/{x}/{y}.mvt
async fn get_mvt_tile(
    State(state): State<AppState>,
    Path((plant_key, z, x, y_mvt)): Path<(String, i32, i32, String)>,
    Query(params): Query<TileQueryParams>,
    headers: HeaderMap,
) -> impl IntoResponse {
    state.total_mvt_requests.fetch_add(1, Ordering::Relaxed);
    let Ok(y) = y_mvt.trim_end_matches(".mvt").parse::<i32>() else {
        return AppError::BadRequest(format!("Tọa độ mảnh y không hợp lệ: '{}'", y_mvt))
            .into_response();
    };
    let bypass_cache = params.nocache.unwrap_or(false);
    let if_none_match = headers
        .get(header::IF_NONE_MATCH)
        .and_then(|v| v.to_str().ok());

    let Some(plant_id) = resolve_plant_id(&state, &plant_key).await else {
        return AppError::NotFound("Plant not found".to_string()).into_response();
    };

    let cache_key = format!("{}:{}:{}:{}", plant_id, z, x, y);

    if !bypass_cache {
        if let Ok(cache_guard) = state.tile_cache.read() {
            if let Some(cached) = cache_guard.get(&cache_key) {
                state.cache_hits.fetch_add(1, Ordering::Relaxed);
                return build_mvt_tile_response(
                    if_none_match,
                    std::borrow::Cow::Borrowed(&cached.bytes),
                    &cached.etag,
                    "HIT",
                );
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
            let etag = compute_mvt_etag(&mvt_bytes);
            if !bypass_cache {
                if let Ok(mut cache_guard) = state.tile_cache.write() {
                    if cache_guard.len() >= MAX_TILE_CACHE_ENTRIES {
                        cache_guard.clear();
                    }
                    cache_guard.insert(
                        cache_key,
                        CachedMvtTile {
                            bytes: mvt_bytes.clone(),
                            etag: etag.clone(),
                        },
                    );
                }
            }
            build_mvt_tile_response(
                if_none_match,
                std::borrow::Cow::Owned(mvt_bytes),
                &etag,
                "MISS",
            )
        }
        Err(e) => AppError::internal("get_mvt_tile", e).into_response(),
    }
}

/// GET /api/campaigns/{campaign_id}/fault_states
/// Tính đúng cờ `is_latest` từ đợt bay hợp lệ mới nhất (bỏ qua đợt PENDING/FAILED rỗng)
/// và dùng `DISTINCT ON (m.mvt_id)` ưu tiên lỗi nghiêm trọng nhất.
async fn get_campaign_fault_states(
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
async fn list_plant_campaigns(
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
        let nums_part = raw.split(';').next_back().unwrap_or(&raw);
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

fn normalize_dji_pair_key(prefix: &str) -> String {
    // Ảnh DJI M30T/H20T thường lệch 1 giây giữa cảm biến Nhiệt & RGB:
    // VD: DJI_20260411093548_0689_T.JPG và DJI_20260411093549_0689_W.JPG.
    // Ghép theo ngày (YYYYMMDD) + số thứ tự chụp (0689) để không bị tách thành 2 cặp đơn lẻ.
    let parts: Vec<&str> = prefix.split('_').collect();
    if parts.len() == 3
        && parts[0] == "DJI"
        && parts[1].len() == 14
        && parts[1].bytes().all(|b| b.is_ascii_digit())
        && !parts[2].is_empty()
        && parts[2].bytes().all(|b| b.is_ascii_digit())
    {
        return format!("DJI_{}_{}", &parts[1][..8], parts[2]);
    }
    prefix.to_string()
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
        (normalize_dji_pair_key(prefix), true)
    } else if let Some(prefix) = upper.strip_suffix("_W").or_else(|| upper.strip_suffix("_V")) {
        (normalize_dji_pair_key(prefix), false)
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

pub(crate) fn is_valid_jpeg_magic(head: &[u8]) -> bool {
    head.len() >= 3 && head[0] == 0xFF && head[1] == 0xD8 && head[2] == 0xFF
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
async fn upload_campaign_images(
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

/// GET /api/plants/{plant_key}/blocks_summary — Cây phân cấp Block / String / Lỗi
/// Tách 2 CTE độc lập (`string_stats` và `module_stats`) để loại bỏ tích Đề-các SQL.
async fn get_blocks_summary(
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
async fn get_module_detail(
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

/// PATCH /api/inspections/{log_id}/qc — Cập nhật thật DB PostGIS, trigger đồng bộ solar_modules & xóa MVT cache
async fn patch_inspection_qc(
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

/// POST /api/campaigns/{campaign_id}/report.pdf — Kết xuất biên bản IEC TS 62446-3 bằng Typst trong `tokio::task::spawn_blocking`
async fn export_campaign_report_pdf(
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
async fn export_campaign_report_csv(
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

#[derive(Debug, Deserialize)]
struct AlDatasetExportQuery {
    format: Option<String>,
}

#[derive(Debug, Serialize)]
pub(crate) struct AlDatasetExportSample {
    pub log_id: Uuid,
    pub module_id: String,
    pub mvt_id: i64,
    pub fault_class: String,
    pub yolo_class_id: Option<u8>,
    pub iec_coa_class: i16,
    pub qc_status: String,
    pub confidence: f64,
    pub temp_delta_measured_c: f64,
    pub temp_delta_norm_1000wm2_c: f64,
    pub hungarian_margin: Option<f64>,
    pub anchoring_mode: String,
    pub crop_rgb_url: Option<String>,
    pub crop_thermal_url: Option<String>,
    pub raw_rgb_path: Option<String>,
    pub raw_thermal_path: Option<String>,
    pub thermal_filename: Option<String>,
    pub aisle_intrusion_rate: Option<f64>,
    pub bbox_thermal_px: serde_json::Value,
    pub yolo_label_line: Option<String>,
    pub reviewer_note: Option<String>,
    pub updated_at: chrono::DateTime<Utc>,
}

#[derive(Debug, Serialize)]
pub(crate) struct AlDatasetExportResponse {
    pub schema_version: &'static str,
    pub campaign_id: Uuid,
    pub campaign_name: String,
    pub plant_code: String,
    pub uav_camera_model: String,
    pub flight_date: chrono::DateTime<Utc>,
    pub irradiance_wm2: f64,
    pub export_format: String,
    pub included_qc_statuses: [&'static str; 2],
    pub class_map: [&'static str; 4],
    pub total_samples: usize,
    pub human_confirmed_count: usize,
    pub human_corrected_count: usize,
    pub mean_aisle_intrusion_rate: Option<f64>,
    pub samples: Vec<AlDatasetExportSample>,
}

fn extract_filename_from_path(raw: Option<&str>) -> Option<String> {
    let trimmed = raw?.trim();
    if trimmed.is_empty() {
        return None;
    }
    let name = trimmed.rsplit(['/', '\\']).next()?.trim();
    if name.is_empty() {
        None
    } else {
        Some(name.to_string())
    }
}

fn read_finite_json_num(obj: &serde_json::Map<String, serde_json::Value>, keys: &[&str]) -> Option<f64> {
    for key in keys {
        if let Some(val) = obj.get(*key).and_then(|v| v.as_f64()) {
            if val.is_finite() {
                return Some(val);
            }
        }
    }
    None
}

fn resolve_bbox_scale(
    obj: &serde_json::Map<String, serde_json::Value>,
    w_raw: Option<f64>,
    h_raw: Option<f64>,
) -> (f64, f64) {
    let is_norm = obj.get("normalized").and_then(|v| v.as_bool()).unwrap_or(false);
    let is_norm_pct = obj
        .get("normalized_pct")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);

    if is_norm {
        return (1.0_f64, 1.0_f64);
    }
    if is_norm_pct {
        return match (w_raw, h_raw) {
            (Some(w), Some(h)) if w <= 1.0 && h <= 1.0 => (1.0_f64, 1.0_f64),
            _ => (100.0_f64, 100.0_f64),
        };
    }
    let img_w = read_finite_json_num(obj, &["image_width", "img_w"])
        .filter(|&v| v > 0.0)
        .unwrap_or(640.0);
    let img_h = read_finite_json_num(obj, &["image_height", "img_h"])
        .filter(|&v| v > 0.0)
        .unwrap_or(512.0);
    (img_w, img_h)
}

fn resolve_obb_corner_scale(
    obj: &serde_json::Map<String, serde_json::Value>,
    corners: &[serde_json::Value],
    fallback_scale: (f64, f64),
) -> (f64, f64) {
    let is_norm_pct = obj
        .get("normalized_pct")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);
    let has_raw_px = obj.get("raw_px").is_some();
    let exceeds_pct = corners.iter().any(|pt| {
        pt.as_array()
            .map(|pair| pair.iter().filter_map(|v| v.as_f64()).any(|v| v > 100.0))
            .unwrap_or(false)
    });
    if is_norm_pct && (has_raw_px || exceeds_pct) {
        let img_w = read_finite_json_num(obj, &["image_width", "img_w"])
            .filter(|&v| v > 0.0)
            .unwrap_or(640.0);
        let img_h = read_finite_json_num(obj, &["image_height", "img_h"])
            .filter(|&v| v > 0.0)
            .unwrap_or(512.0);
        return (img_w, img_h);
    }
    fallback_scale
}

fn format_obb_yolo_label(
    yolo_class_id: u8,
    obj: &serde_json::Map<String, serde_json::Value>,
    scale_x: f64,
    scale_y: f64,
) -> Option<String> {
    let corners = obj.get("corners")?.as_array()?;
    if corners.len() != 4 {
        return None;
    }
    let (corner_scale_x, corner_scale_y) =
        resolve_obb_corner_scale(obj, corners, (scale_x, scale_y));
    let mut coords = [0.0_f64; 8];
    for (i, pt) in corners.iter().enumerate() {
        let pair = pt.as_array()?;
        if pair.len() < 2 {
            return None;
        }
        let x = pair[0].as_f64()?;
        let y = pair[1].as_f64()?;
        if !x.is_finite() || !y.is_finite() {
            return None;
        }
        coords[i * 2] = (x / corner_scale_x).clamp(0.0, 1.0);
        coords[i * 2 + 1] = (y / corner_scale_y).clamp(0.0, 1.0);
    }
    Some(format!(
        "{} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6} {:.6}",
        yolo_class_id,
        coords[0],
        coords[1],
        coords[2],
        coords[3],
        coords[4],
        coords[5],
        coords[6],
        coords[7]
    ))
}

/// Chuẩn hóa hộp bao `bbox_thermal_px` (JSONB) sang dòng nhãn YOLO.
/// Ưu tiên xuất YOLO-OBB 8 tọa độ khi có `corners` (4 đỉnh xoay);
/// fallback HBB 4 số `<class_id> <cx> <cy> <w> <h>` cho bản ghi cũ không có `corners`.
pub(crate) fn format_yolo_label_from_bbox_json(
    yolo_class_id: u8,
    bbox: &serde_json::Value,
) -> Option<String> {
    let obj = bbox.as_object()?;
    let w_opt = read_finite_json_num(obj, &["w", "width"]);
    let h_opt = read_finite_json_num(obj, &["h", "height"]);
    let (scale_x, scale_y) = resolve_bbox_scale(obj, w_opt, h_opt);

    if let Some(obb_line) = format_obb_yolo_label(yolo_class_id, obj, scale_x, scale_y) {
        return Some(obb_line);
    }

    let w_raw = w_opt?;
    let h_raw = h_opt?;
    if w_raw <= 0.0 || h_raw <= 0.0 {
        return None;
    }

    let (cx_raw, cy_raw) = match (
        read_finite_json_num(obj, &["cx"]),
        read_finite_json_num(obj, &["cy"]),
    ) {
        (Some(cx), Some(cy)) => (cx, cy),
        _ => {
            let x = read_finite_json_num(obj, &["x", "left"])?;
            let y = read_finite_json_num(obj, &["y", "top"])?;
            (x + w_raw * 0.5, y + h_raw * 0.5)
        }
    };

    let cx = (cx_raw / scale_x).clamp(0.0, 1.0);
    let cy = (cy_raw / scale_y).clamp(0.0, 1.0);
    let nw = (w_raw / scale_x).clamp(0.0, 1.0);
    let nh = (h_raw / scale_y).clamp(0.0, 1.0);
    if nw <= 0.0 || nh <= 0.0 {
        return None;
    }

    Some(format!(
        "{} {:.6} {:.6} {:.6} {:.6}",
        yolo_class_id, cx, cy, nw, nh
    ))
}

/// Kết xuất gói Active Learning thành định dạng văn bản YOLO chú thích nguồn theo từng mẫu.
pub(crate) fn build_al_yolo_txt_export(resp: &AlDatasetExportResponse) -> String {
    let mut out = String::new();
    out.push_str("# SolarGIS Active Learning Export (solargis.al_export.v1)\n");
    out.push_str(&format!(
        "# campaign_id={} plant_code={} camera={} total_samples={}\n",
        resp.campaign_id, resp.plant_code, resp.uav_camera_model, resp.total_samples
    ));
    out.push_str("# class_map: 0=SingleHotSpot 1=MultiHotSpot 2=Bypass 3=ModuleOpenCircuit\n");
    for sample in &resp.samples {
        let crop_ref = sample
            .crop_thermal_url
            .as_deref()
            .or(sample.raw_thermal_path.as_deref())
            .unwrap_or("-");
        out.push_str(&format!(
            "# module_id={} qc_status={} fault_class={} crop_thermal={}\n",
            sample.module_id, sample.qc_status, sample.fault_class, crop_ref
        ));
        if let Some(line) = &sample.yolo_label_line {
            out.push_str(line);
            out.push('\n');
        }
    }
    out
}

/// GET /api/campaigns/{campaign_id}/al_dataset_export — Điểm nối read-only cho nhánh 7.0B Active Learning
/// Xuất các bản ghi đã được kỹ sư thẩm định (HUMAN_CONFIRMED, HUMAN_CORRECTED) mà không sửa ERD 7 bảng.
async fn export_campaign_al_dataset(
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn jpeg_magic_validation_rejects_non_jpeg_headers() {
        assert!(is_valid_jpeg_magic(&[0xFF, 0xD8, 0xFF, 0xE1]));
        assert!(!is_valid_jpeg_magic(&[0x89, 0x50, 0x4E, 0x47])); // PNG
        assert!(!is_valid_jpeg_magic(b"%PDF-1.7"));
        assert!(!is_valid_jpeg_magic(&[0xFF, 0xD8]));
        assert!(!is_valid_jpeg_magic(&[]));
    }

    #[test]
    fn mvt_etag_is_deterministic_and_matches_if_none_match() {
        let etag_a = compute_mvt_etag(b"solargis-tile-payload");
        let etag_b = compute_mvt_etag(b"solargis-tile-payload");
        let etag_c = compute_mvt_etag(b"solargis-tile-other");
        assert_eq!(etag_a, etag_b);
        assert_ne!(etag_a, etag_c);

        assert!(etag_matches(Some(&etag_a), &etag_a));
        assert!(etag_matches(Some(&format!("W/{}", etag_a)), &etag_a));
        assert!(etag_matches(Some("\"other\", *"), &etag_a));
        assert!(!etag_matches(Some(&etag_c), &etag_a));
        assert!(!etag_matches(None, &etag_a));
    }

    #[test]
    fn selective_tile_cache_invalidation_preserves_other_plants() {
        let cache = Arc::new(RwLock::new(HashMap::new()));
        {
            let mut guard = cache.write().expect("lock write");
            guard.insert(
                "1:16:52580:30690".to_string(),
                CachedMvtTile {
                    bytes: vec![1, 2],
                    etag: "\"t1\"".to_string(),
                },
            );
            guard.insert(
                "2:16:52590:30692".to_string(),
                CachedMvtTile {
                    bytes: vec![3, 4],
                    etag: "\"t2\"".to_string(),
                },
            );
        }

        invalidate_plant_tile_cache(&cache, Some(1));
        let guard = cache.read().expect("lock read");
        assert!(!guard.contains_key("1:16:52580:30690"));
        assert!(guard.contains_key("2:16:52590:30692"));
    }

    #[tokio::test]
    async fn app_error_internal_never_leaks_sql_details() {
        let resp =
            AppError::Internal("sqlx error: relation secret_table does not exist".to_string())
                .into_response();
        assert_eq!(resp.status(), StatusCode::INTERNAL_SERVER_ERROR);
        let body = axum::body::to_bytes(resp.into_body(), 4096)
            .await
            .expect("read error body");
        let body_str = String::from_utf8_lossy(&body);
        assert!(!body_str.contains("secret_table"));
        assert!(!body_str.contains("sqlx"));
        assert!(body_str.contains("Lỗi hệ thống nội bộ"));
    }

    #[test]
    fn mutating_api_key_verification_works() {
        let test_token = "unit-test-key-123";
        let mut h = HeaderMap::new();
        assert!(verify_mutating_api_key(&h, ""));
        assert!(!verify_mutating_api_key(&h, test_token));
        let auth_val = HeaderValue::from_str(&format!("Bearer {test_token}")).unwrap();
        h.insert(header::AUTHORIZATION, auth_val);
        assert!(verify_mutating_api_key(&h, test_token));
        assert!(!verify_mutating_api_key(&h, "wrong-key"));

        let mut h2 = HeaderMap::new();
        h2.insert("x-api-key", HeaderValue::from_str(test_token).unwrap());
        assert!(verify_mutating_api_key(&h2, test_token));
    }

    #[test]
    fn strip_qc_diagnostics_records_tt12_unmatched_and_aisle_intrusion_warning() {
        let store = Arc::new(RwLock::new(HashMap::new()));
        let cid = Uuid::parse_str("2e913569-f1be-41e3-996c-8a0d85853192").unwrap();
        let payload = serde_json::json!({
            "event_type": "STRIP_PROCESSED",
            "campaign_id": cid.to_string(),
            "plant_id": 4,
            "unmatched_observations_count": 1,
            "mean_aisle_intrusion_rate": 0.1163,
            "aisle_intrusion_warning": true,
            "strip_qc_warning": "Cảnh báo QC dải bay: Aisle-Intrusion=11.6% (>8%) và 1 quan sát ngoài lưới CAD"
        })
        .to_string();

        record_strip_qc_diagnostics_from_payload(&store, &payload);
        let guard = store.read().expect("lock read");
        let diag = guard.get(&cid).expect("diagnostic entry present");
        assert_eq!(diag.unmatched_observations_count, 1);
        assert_eq!(diag.mean_aisle_intrusion_rate, Some(0.1163));
        assert!(diag.aisle_intrusion_warning);
        assert!(diag.strip_qc_warning.as_deref().unwrap().contains("11.6%"));
    }

    #[test]
    fn campaign_progress_event_is_backward_compatible_and_supports_tt12_qc_warning() {
        let legacy_json = r#"{
            "event_type": "STRIP_PROCESSED",
            "campaign_id": "2e913569-f1be-41e3-996c-8a0d85853192",
            "plant_id": 4,
            "is_latest_campaign": true,
            "strip_id": "STRIP_01",
            "progress": { "processed_pairs": 10, "total_pairs": 10 },
            "updated_modules": [],
            "timestamp": null
        }"#;
        let legacy: solar_shared::CampaignProgressEvent = serde_json::from_str(legacy_json).unwrap();
        assert_eq!(legacy.unmatched_observations_count, 0);
        assert!(!legacy.aisle_intrusion_warning);
        assert!(legacy.strip_qc_warning.is_none());

        let tt12_json = r#"{
            "event_type": "STRIP_PROCESSED",
            "campaign_id": "2e913569-f1be-41e3-996c-8a0d85853192",
            "plant_id": 4,
            "is_latest_campaign": true,
            "strip_id": "TT12_39M_STRIP_01",
            "progress": { "processed_pairs": 40, "total_pairs": 40 },
            "updated_modules": [],
            "timestamp": null,
            "unmatched_observations_count": 1,
            "mean_aisle_intrusion_rate": 0.1163,
            "aisle_intrusion_warning": true,
            "strip_qc_warning": "Cảnh báo QC dải bay: Aisle-Intrusion=11.6% (>8%)"
        }"#;
        let tt12: solar_shared::CampaignProgressEvent = serde_json::from_str(tt12_json).unwrap();
        assert_eq!(tt12.unmatched_observations_count, 1);
        assert!(tt12.aisle_intrusion_warning);
        assert!(tt12.strip_qc_warning.as_deref().unwrap().contains("11.6%"));
    }

    #[test]
    fn al_export_formats_yolo_bbox_from_pixels_and_normalized_pct() {
        let obb_bbox = serde_json::json!({
            "x": 160.0,
            "y": 128.0,
            "w": 64.0,
            "h": 128.0,
            "corners": [[160.0, 128.0], [224.0, 128.0], [224.0, 256.0], [160.0, 256.0]]
        });
        let line_obb = format_yolo_label_from_bbox_json(2, &obb_bbox).expect("obb bbox");
        assert_eq!(
            line_obb,
            "2 0.250000 0.250000 0.350000 0.250000 0.350000 0.500000 0.250000 0.500000"
        );

        let live_mixed_obb = serde_json::json!({
            "angle_deg": 1.63,
            "corners": [[135.31, 64.48], [166.76, 65.37], [168.57, 1.77], [137.12, 0.88]],
            "h": 73.29,
            "normalized_pct": true,
            "raw_px": { "h": 64.49, "w": 33.26, "x": 135.31, "y": 0.88 },
            "w": 57.35,
            "x": 21.23,
            "y": 1.0
        });
        let line_live_obb = format_yolo_label_from_bbox_json(2, &live_mixed_obb).expect("live obb");
        assert_eq!(
            line_live_obb,
            "2 0.211422 0.125938 0.260562 0.127676 0.263391 0.003457 0.214250 0.001719"
        );

        let px_bbox = serde_json::json!({ "x": 160.0, "y": 128.0, "w": 64.0, "h": 128.0 });
        let line_px = format_yolo_label_from_bbox_json(2, &px_bbox).expect("pixel bbox");
        assert_eq!(line_px, "2 0.300000 0.375000 0.100000 0.250000");

        let pct_bbox = serde_json::json!({
            "x": 20.6,
            "y": 20.6,
            "w": 58.8,
            "h": 58.8,
            "normalized_pct": true
        });
        let line_pct = format_yolo_label_from_bbox_json(0, &pct_bbox).expect("pct bbox");
        assert_eq!(line_pct, "0 0.500000 0.500000 0.588000 0.588000");

        let invalid_bbox = serde_json::json!({ "x": 10.0, "y": 10.0, "w": 0.0, "h": 12.0 });
        assert!(format_yolo_label_from_bbox_json(1, &invalid_bbox).is_none());
        assert_eq!(
            extract_filename_from_path(Some(r"data\raw\DJI_20260411_0001_T.JPG")),
            Some("DJI_20260411_0001_T.JPG".to_string())
        );
    }

    #[test]
    fn al_export_yolo_txt_contains_header_and_confirmed_samples() {
        let cid = Uuid::parse_str("9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d").unwrap();
        let sample = AlDatasetExportSample {
            log_id: Uuid::parse_str("019330a4-7c90-7b21-8812-9a1b2c3d4e5f").unwrap(),
            module_id: "tn19_block1_string4_00458".to_string(),
            mvt_id: 458,
            fault_class: "Bypass".to_string(),
            yolo_class_id: Some(2),
            iec_coa_class: 3,
            qc_status: "HUMAN_CORRECTED".to_string(),
            confidence: 0.78,
            temp_delta_measured_c: 24.5,
            temp_delta_norm_1000wm2_c: 28.99,
            hungarian_margin: Some(0.11),
            anchoring_mode: "BIDIRECTIONAL".to_string(),
            crop_rgb_url: Some("/data/crops/demo/rgb.jpg".to_string()),
            crop_thermal_url: Some("/data/crops/demo/th.jpg".to_string()),
            raw_rgb_path: None,
            raw_thermal_path: None,
            thermal_filename: Some("th.jpg".to_string()),
            aisle_intrusion_rate: Some(0.042),
            bbox_thermal_px: serde_json::json!({ "x": 160.0, "y": 128.0, "w": 64.0, "h": 128.0 }),
            yolo_label_line: Some("2 0.300000 0.375000 0.100000 0.250000".to_string()),
            reviewer_note: Some("Dịch 1 cột sang phải".to_string()),
            updated_at: Utc::now(),
        };
        let resp = AlDatasetExportResponse {
            schema_version: "solargis.al_export.v1",
            campaign_id: cid,
            campaign_name: "TN19_REAL_31M".to_string(),
            plant_code: "TN19".to_string(),
            uav_camera_model: "DJI_ZH20T".to_string(),
            flight_date: Utc::now(),
            irradiance_wm2: 845.0,
            export_format: "yolo_txt".to_string(),
            included_qc_statuses: ["HUMAN_CONFIRMED", "HUMAN_CORRECTED"],
            class_map: ["SingleHotSpot", "MultiHotSpot", "Bypass", "ModuleOpenCircuit"],
            total_samples: 1,
            human_confirmed_count: 0,
            human_corrected_count: 1,
            mean_aisle_intrusion_rate: Some(0.042),
            samples: vec![sample],
        };

        let txt = build_al_yolo_txt_export(&resp);
        assert!(txt.contains("solargis.al_export.v1"));
        assert!(txt.contains("class_map: 0=SingleHotSpot 1=MultiHotSpot 2=Bypass 3=ModuleOpenCircuit"));
        assert!(txt.contains("module_id=tn19_block1_string4_00458 qc_status=HUMAN_CORRECTED"));
        assert!(txt.contains("2 0.300000 0.375000 0.100000 0.250000"));
    }
}
