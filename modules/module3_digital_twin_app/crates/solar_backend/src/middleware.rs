//! Middleware xác thực khóa `SOLARGIS_API_KEY` cho API ghi/xóa và cấu hình CORS Single-Origin.

use axum::{
    extract::Request,
    http::{header, HeaderMap, HeaderValue, Method, StatusCode},
    middleware::Next,
    response::{IntoResponse, Response},
    Json,
};
use serde_json::json;
use tower_http::cors::{AllowOrigin, CorsLayer};

pub(crate) fn verify_mutating_api_key(headers: &HeaderMap, expected_key: &str) -> bool {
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
pub(crate) async fn require_api_key_for_mutating(req: Request, next: Next) -> Response {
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

/// Cấu hình CORS an toàn theo mô hình Single-Origin (Tuần 7 - V6.3):
/// - Mặc định (khi đi qua NGINX Single-Origin): không mở wildcard Access-Control-Allow-Origin.
/// - Khi dev local khác cổng: đọc danh sách origin hợp lệ từ biến môi trường CORS_ALLOWED_ORIGINS.
pub(crate) fn build_cors_layer() -> CorsLayer {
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
