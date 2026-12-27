//! Trạng thái chia sẻ (`AppState`) và các DTO/Query struct dùng chung nội bộ backend.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use sqlx::PgPool;
use std::{
    collections::HashMap,
    sync::{atomic::AtomicU64, Arc, RwLock},
};
use tokio::sync::broadcast;
use uuid::Uuid;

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
