//! Endpoint giám sát (`/api/health`, `/api/metrics`) và luồng SSE (`/api/events/stream`).

use axum::{
    extract::State,
    http::StatusCode,
    response::{
        sse::{Event, KeepAlive, Sse},
        IntoResponse,
    },
    Json,
};
use futures_util::StreamExt;
use serde_json::json;
use solar_shared::IecCoaClass;
use std::{convert::Infallible, sync::atomic::Ordering, time::{Duration, Instant}};
use tokio_stream::wrappers::BroadcastStream;

use crate::config::MAX_TILE_CACHE_ENTRIES;
use crate::state::AppState;

pub(crate) async fn health_check(State(state): State<AppState>) -> impl IntoResponse {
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

pub(crate) async fn get_metrics(State(state): State<AppState>) -> impl IntoResponse {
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

/// GET /api/events/stream (Server-Sent Events - SSE)
/// Giữ kết nối mở với trình duyệt, đẩy ngay sự kiện `STRIP_PROCESSED` kèm `mvt_id`
/// ngay khi Python AI Worker bắn lên kênh Redis `pubsub:solargis:campaign_events` (< 100 ms).
pub(crate) async fn sse_campaign_events(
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
