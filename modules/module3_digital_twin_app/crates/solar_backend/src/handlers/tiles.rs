//! Endpoint Vector Tiles động `ST_AsMVT` có bộ đệm RAM, ETag và kiểm biên tọa độ Web Mercator.

use axum::{
    extract::{Path, Query, State},
    http::{header, HeaderMap, HeaderValue, StatusCode},
    response::IntoResponse,
};
use sqlx::Row;
use std::sync::atomic::Ordering;

use crate::cache::{compute_mvt_etag, etag_matches};
use crate::config::MAX_TILE_CACHE_ENTRIES;
use crate::errors::AppError;
use crate::handlers::plants::resolve_plant_id;
use crate::state::{AppState, CachedMvtTile, TileQueryParams};

pub(crate) fn build_mvt_tile_response(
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

pub(crate) fn validate_mvt_tile_coords(z: i32, x: i32, y: i32) -> Result<(), String> {
    if !(12..=22).contains(&z) {
        return Err(format!(
            "Mức zoom z không hợp lệ ({}), chỉ hỗ trợ 12..=22.",
            z
        ));
    }
    let max_coord = 1_i32 << z;
    if x < 0 || x >= max_coord || y < 0 || y >= max_coord {
        return Err(format!(
            "Tọa độ mảnh (x={}, y={}) ngoài phạm vi hợp lệ 0..={} ở mức zoom {}.",
            x,
            y,
            max_coord - 1,
            z
        ));
    }
    Ok(())
}

/// GET /api/tiles/{plant_key}/{z}/{x}/{y}.mvt
pub(crate) async fn get_mvt_tile(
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
    if let Err(msg) = validate_mvt_tile_coords(z, x, y) {
        return AppError::BadRequest(msg).into_response();
    }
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
