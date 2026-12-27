//! SolarGIS Digital Twin - Rust Axum Backend Server
//! Phục vụ Vector Tiles động ST_AsMVT (khóa nguyên mvt_id), đẩy Job Redis Queue,
//! phát luồng thời gian thực SSE từ Redis Pub/Sub, duyệt QC & xuất PDF bằng Typst.
//!
//! Cấu trúc module theo hướng Rust Modular Layered:
//! - `config`: Hằng số cấu hình, nạp `.env`, giải quyết đường dẫn
//! - `state`: `AppState` và các DTO/Query struct
//! - `cache`: Bộ đệm MVT RAM, ETag, invalidation theo `plant_id` và QC diagnostics Redis
//! - `middleware`: Xác thực `SOLARGIS_API_KEY` và cấu hình CORS Single-Origin
//! - `domain`: Logic thuần (`xmp`, `yolo_export`)
//! - `infra`: Tác vụ nền `redis_pubsub`
//! - `handlers`: Nhóm endpoint REST & SSE (`system`, `plants`, `tiles`, `campaigns`, `upload`, `modules`, `qc`, `reports`, `al_export`)
//! - `errors`, `report`: Chuẩn hóa lỗi HTTP và bộ biên dịch Typst/CSV

use axum::{
    extract::DefaultBodyLimit,
    middleware as axum_middleware,
    routing::{delete, get, patch, post},
    Router,
};
use sqlx::postgres::PgPoolOptions;
use std::{
    collections::HashMap,
    net::SocketAddr,
    sync::{atomic::AtomicU64, Arc, RwLock},
};
use tokio::sync::broadcast;
use tower_http::services::ServeDir;

mod cache;
mod config;
mod domain;
mod errors;
mod handlers;
mod infra;
mod middleware;
mod report;
mod state;

use crate::middleware::{build_cors_layer, require_api_key_for_mutating};
use config::{load_dotenv_file, resolve_crops_dir, MAX_TILE_CACHE_ENTRIES};
use handlers::{
    al_export::export_campaign_al_dataset,
    campaigns::{
        create_campaign, delete_empty_campaigns, get_campaign_fault_states, list_plant_campaigns,
        trigger_mock_run_10pairs,
    },
    modules::{get_module_detail, search_modules},
    plants::{get_blocks_summary, get_sample_fault_mvt_ids, list_plants},
    qc::{get_campaign_qc_queue, patch_inspection_qc},
    reports::{export_campaign_report_csv, export_campaign_report_pdf},
    system::{get_metrics, health_check, sse_campaign_events},
    tiles::get_mvt_tile,
    upload::upload_campaign_images,
};
use infra::redis_pubsub::spawn_redis_pubsub_bridge;
use state::AppState;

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

    let upload_route = Router::new()
        .route("/api/campaigns/:campaign_id/upload", post(upload_campaign_images))
        .layer(DefaultBodyLimit::max(512 * 1024 * 1024));

    let mutating_routes = Router::new()
        .route("/api/plants/:plant_key/campaigns/empty", delete(delete_empty_campaigns))
        .route("/api/campaigns", post(create_campaign))
        .merge(upload_route)
        .route("/api/campaigns/mock_run_10pairs", post(trigger_mock_run_10pairs))
        .route("/api/inspections/:log_id/qc", patch(patch_inspection_qc))
        .layer(axum_middleware::from_fn(require_api_key_for_mutating));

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

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    tracing::info!("Ctrl+C received, shutting down gracefully...");
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::middleware::verify_mutating_api_key;
    use crate::cache::{
        compute_mvt_etag, etag_matches, invalidate_plant_tile_cache,
        record_strip_qc_diagnostics_from_payload,
    };
    use crate::domain::xmp::is_valid_jpeg_magic;
    use crate::domain::yolo_export::{
        build_al_yolo_txt_export, extract_filename_from_path, format_yolo_label_from_bbox_json,
        AlDatasetExportResponse, AlDatasetExportSample,
    };
    use crate::errors::AppError;
    use crate::handlers::tiles::validate_mvt_tile_coords;
    use crate::state::CachedMvtTile;
    use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
    use axum::response::IntoResponse;
    use chrono::Utc;
    use uuid::Uuid;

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

    #[test]
    fn validate_mvt_tile_coords_accepts_demo_zooms_and_rejects_out_of_bounds() {
        assert!(validate_mvt_tile_coords(16, 52584, 30674).is_ok());
        assert!(validate_mvt_tile_coords(18, 210335, 122697).is_ok());
        assert!(validate_mvt_tile_coords(19, 420668, 245393).is_ok());
        assert!(validate_mvt_tile_coords(12, 0, 4095).is_ok());
        assert!(validate_mvt_tile_coords(22, 4_194_303, 0).is_ok());

        assert!(validate_mvt_tile_coords(0, 0, 0).is_err());
        assert!(validate_mvt_tile_coords(11, 0, 0).is_err());
        assert!(validate_mvt_tile_coords(23, 0, 0).is_err());
        assert!(validate_mvt_tile_coords(12, -1, 0).is_err());
        assert!(validate_mvt_tile_coords(12, 4096, 0).is_err());
        assert!(validate_mvt_tile_coords(12, 0, 4096).is_err());
    }
}
